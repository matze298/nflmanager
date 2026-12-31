"""Tests for reproducible drive transitions."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from nfl_manager.data.play_interfaces import Outcome, SnapResult, SnapState, StateRecord
from nfl_manager.data.snap.rules import TOUCHDOWN_POINTS
from nfl_manager.game.drive import INITIAL_STATE, DriveError, DriveSession, play_drive, snap_seed

if TYPE_CHECKING:
    from collections.abc import Sequence

INITIAL_GAIN_TOTAL = 10
TEST_SHRINKAGE = 200


def _result(  # ruff: ignore[too-many-parameters] -- compact fixture builder exposes transition fields.
    *,
    gain: int,
    next_state: SnapState | None = None,
    terminal: bool = False,
    points: int = 0,
    scoring_side: str | None = None,
    possession_changed: bool = False,
    stopped: bool = False,
    reason: str | None = None,
    interception: bool = False,
    fumble_lost: bool = False,
) -> SnapResult:
    state_record: StateRecord | None = None
    if next_state is not None:
        state_record = {
            "down": next_state.down,
            "yards_to_go": next_state.yards_to_go,
            "yardline_100": next_state.yardline_100,
            "quarter": next_state.quarter,
            "seconds_remaining": next_state.seconds_remaining,
            "score_differential": next_state.score_differential,
        }
    outcome: Outcome = {
        "yards_gained": gain,
        "complete_pass": False,
        "sack": False,
        "scramble": False,
        "interception": interception,
        "fumble_lost": fumble_lost,
        "touchdown": terminal and points == TOUCHDOWN_POINTS,
    }
    return {
        "outcome": outcome,
        "donor_outcome": outcome,
        "transition": {
            "terminal": terminal,
            "points": points,
            "scoring_side": scoring_side,
            "stopped": stopped,
            "reason": reason,
            "possession_changed": possession_changed,
            "next_state": state_record,
        },
        "metadata": {
            "model_version": "test",
            "seed": 1,
            "shrinkage_k": 200,
            "selected_support_level": "call",
            "support_path": [],
            "donor": {"season": 2000, "game_id": "g", "play_id": 1},
        },
    }


class StubSampler:
    """Return prescribed transitions while recording calls."""

    def __init__(self, results: Sequence[SnapResult]) -> None:
        """Store the transitions this test sampler returns."""
        self.results = iter(results)
        self.calls: list[tuple[SnapState, str, int]] = []

    def sample(self, state: SnapState, *, call: str, seed: int, k: int) -> SnapResult:
        """Return the next fixed transition after recording its inputs."""
        assert k == TEST_SHRINKAGE
        self.calls.append((state, call, seed))
        return next(self.results)


def test_drive_carries_conversion_and_ends_on_failed_fourth_down() -> None:
    """A drive carries next state until a failed fourth down changes possession."""
    # GIVEN a conversion followed by a failed fourth-down transition
    continued = SnapState(4, 10, 68, 1, 1800, 0)
    sampler = StubSampler(
        [
            _result(gain=7, next_state=continued),
            _result(gain=3, possession_changed=True, next_state=SnapState(1, 7, 35, 1, 1800, 0)),
        ]
    )
    session = DriveSession(sampler, seed=42, k=TEST_SHRINKAGE)
    # WHEN calls are applied one at a time
    first = session.step("rush")
    second = session.step("dropback")
    result = session.finish()
    # THEN the original state and deterministic per-snap seeds are retained
    assert first.state == INITIAL_STATE
    assert second.state == continued
    assert [entry[2] for entry in sampler.calls] == [snap_seed(42, 0), snap_seed(42, 1)]
    assert result.complete is True
    assert result.reason == "failed fourth down"
    assert result.net_yards == INITIAL_GAIN_TOTAL
    with pytest.raises(DriveError, match="drive has ended"):
        session.step("rush")


@pytest.mark.parametrize(
    ("result", "reason", "complete", "offense_points", "defense_points"),
    [
        (_result(gain=2, terminal=True, points=6, scoring_side="offense"), "touchdown", True, 6, 0),
        (_result(gain=-1, terminal=True, points=2, scoring_side="defense"), "safety", True, 0, 2),
        (
            _result(gain=4, possession_changed=True, stopped=True, interception=True),
            "turnover",
            True,
            0,
            0,
        ),
        (
            _result(gain=4, possession_changed=True, stopped=True, reason="unsupported stop"),
            "unsupported stop",
            False,
            0,
            0,
        ),
        (_result(gain=4, stopped=True, reason="no continuation"), "no continuation", False, 0, 0),
    ],
)
def test_drive_terminal_and_unsupported_transitions(
    result: SnapResult,
    reason: str,
    complete: bool,  # ruff: ignore[boolean-annotated-positional-parameter] -- parameterized expected result.
    offense_points: int,
    defense_points: int,
) -> None:
    """Scoring and unsupported transitions produce the appropriate summary."""
    # GIVEN one terminal or unsupported play result
    session = DriveSession(StubSampler([result]), seed=10, k=TEST_SHRINKAGE)
    # WHEN the first call is sampled
    session.step("rush")
    summary = session.finish()
    # THEN the drive status and scoring match the transition
    assert summary.reason == reason
    assert summary.complete is complete
    assert summary.offense_points == offense_points
    assert summary.defense_points == defense_points


def test_play_drive_replays_identical_seeded_calls() -> None:
    """The same drive seed and call sequence reproduce the logged seeds."""
    # GIVEN two samplers with equivalent fixed outcomes
    results = [_result(gain=4, next_state=SnapState(2, 6, 71, 1, 1800, 0))]
    first_sampler = StubSampler(results)
    second_sampler = StubSampler(results)
    # WHEN the same incomplete call sequence is replayed
    first = play_drive(first_sampler, seed=5, calls=["rush"], k=TEST_SHRINKAGE)
    second = play_drive(second_sampler, seed=5, calls=["rush"], k=TEST_SHRINKAGE)
    # THEN state, call, seed and result are identical
    assert first == second
    assert first.complete is False
