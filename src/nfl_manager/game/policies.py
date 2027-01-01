"""Opponent call policies for headless game simulation."""

from __future__ import annotations

from collections import Counter, defaultdict
from typing import TYPE_CHECKING

from nfl_manager.data.play_config import DEFAULT_CONFIG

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
