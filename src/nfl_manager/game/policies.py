"""Opponent call policies for headless game simulation."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import TYPE_CHECKING

from nfl_manager.data.play_config import DEFAULT_CONFIG
from nfl_manager.rules.clock import REGULATION_QUARTERS, TWO_MINUTE_WARNING_SECONDS
from nfl_manager.rules.kicking import (
    MIDFIELD_YARDLINE_100,
    field_goal_is_available,
)
from nfl_manager.rules.transition import FOURTH_DOWN

OPPONENT_PUNT_MIN_YARDS_TO_GO = 2
OPPONENT_FIELD_GOAL_LATE_DEFICIT_POINTS = 3

if TYPE_CHECKING:
    from nfl_manager.data.play_interfaces import PlayRecord
    from nfl_manager.interfaces.play import SnapState


class TrainingCallPolicy:
    """Historical contextual play-call probabilities with down-level shrinkage."""

    def __init__(self, records: list[PlayRecord], *, k: int | None = None) -> None:
        """Fit call counts from the supplied training records only."""
        self._down: dict[int, Counter[str]] = defaultdict(Counter)
        self._context: dict[tuple[int, str, str, str, str], Counter[str]] = defaultdict(Counter)
        self._global: Counter[str] = Counter()
        self._k = DEFAULT_CONFIG.call_shrinkage_k if k is None else k
        for record in records:
            self._down[record.down][record.call] += 1
            half = "late" if record.half_seconds_remaining <= DEFAULT_CONFIG.late_half_seconds else "early"
            score = "trail" if record.score_differential < 0 else "ahead" if record.score_differential > 0 else "tied"
            key = (
                record.down,
                DEFAULT_CONFIG.distance_bin(record.yards_to_go),
                DEFAULT_CONFIG.field_bin(record.yardline_100),
                half,
                score,
            )
            self._context[key][record.call] += 1
            self._global[record.call] += 1

    def dropback_probability(self, state: SnapState) -> float:
        """Return contextual dropback probability shrunk toward the down rate."""
        base = self._down[state.down]
        base_total = sum(base.values())
        global_total = sum(self._global.values())
        global_rate = self._global["dropback"] / global_total if global_total else 0.5
        down_rate = base["dropback"] / base_total if base_total else global_rate
        half = "late" if state.seconds_remaining <= DEFAULT_CONFIG.late_half_seconds else "early"
        score = "trail" if state.score_differential < 0 else "ahead" if state.score_differential > 0 else "tied"
        local = self._context[
            state.down,
            DEFAULT_CONFIG.distance_bin(state.yards_to_go),
            DEFAULT_CONFIG.field_bin(state.yardline_100),
            half,
            score,
        ]
        return (local["dropback"] + self._k * down_rate) / (sum(local.values()) + self._k)


def opponent_should_punt(state: SnapState) -> bool:
    """Use the provisional fourth-down punt policy for automated possessions.

    The opponent punts from its own half on fourth-and-two or longer, unless
    trailing during the final two minutes of Q4.

    Returns:
        Whether the opponent should punt in the current state.
    """
    return (
        state.down == FOURTH_DOWN
        and state.yards_to_go >= OPPONENT_PUNT_MIN_YARDS_TO_GO
        and state.yardline_100 >= MIDFIELD_YARDLINE_100
        and not (
            state.quarter == REGULATION_QUARTERS
            and state.seconds_remaining <= TWO_MINUTE_WARNING_SECONDS
            and state.score_differential < 0
        )
    )


def opponent_should_attempt_field_goal(state: SnapState) -> bool:
    """Use a field goal when eligible, except for a large late Q4 deficit.

    Returns:
        Whether the opponent should attempt a field goal.
    """
    if not field_goal_is_available(state.yardline_100, state.down, state.seconds_remaining):
        return False
    return not (
        state.quarter == REGULATION_QUARTERS
        and state.seconds_remaining <= TWO_MINUTE_WARNING_SECONDS
        and state.score_differential < -OPPONENT_FIELD_GOAL_LATE_DEFICIT_POINTS
    )
