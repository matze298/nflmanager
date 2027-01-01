"""Tests for reproducible drive transitions."""

from __future__ import annotations

import pytest

from nfl_manager.game.drive import INITIAL_STATE, DriveError, DriveSession, play_drive, snap_seed
from nfl_manager.interfaces.play import Outcome, SnapResult, SnapState, StateRecord
from nfl_manager.rules.kicking import (
    FIELD_GOAL_MADE_RECEIVING_YARDLINE_100,
    FIELD_GOAL_SHORT_MAX_YARDS,
    PUNT_NET_YARDS,
    TOUCHBACK_YARDLINE_100,
    field_goal_is_made,
)
from nfl_manager.rules.scoring import TOUCHDOWN_POINTS
from tests.nfl_manager.game.samplers import fixed_sampler

INITIAL_GAIN_TOTAL = 10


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


def test_drive_carries_conversion_and_ends_on_failed_fourth_down() -> None:
    """A drive carries next state until a failed fourth down changes possession."""
    # GIVEN a conversion followed by a failed fourth-down transition
    continued = SnapState(4, 10, 68, 1, 1800, 0)
    sampler = fixed_sampler(
        [
            _result(gain=7, next_state=continued),
            _result(gain=3, possession_changed=True, next_state=SnapState(1, 7, 35, 1, 1800, 0)),
        ]
    )
    session = DriveSession(sampler, seed=42)
    # WHEN calls are applied one at a time
    first = session.step("rush")
    second = session.step("dropback")
    result = session.finish()
    # THEN the original state and deterministic per-snap seeds are retained
    assert first.state == INITIAL_STATE
    assert second.state == continued
    assert [first.seed, second.seed] == [snap_seed(42, 0), snap_seed(42, 1)]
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
    session = DriveSession(fixed_sampler([result]), seed=10)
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
    first_sampler = fixed_sampler(results)
    second_sampler = fixed_sampler(results)
    # WHEN the same incomplete call sequence is replayed
    first = play_drive(first_sampler, seed=5, calls=["rush"])
    second = play_drive(second_sampler, seed=5, calls=["rush"])
    # THEN state, call, seed and result are identical
    assert first == second
    assert first.complete is False


def test_punt_ends_fourth_down_without_sampling_or_adding_net_yards() -> None:
    """A punt is recorded as a drive event rather than a sampled scrimmage play."""
    # GIVEN a fourth-down drive at the opponent's 35
    session = DriveSession(
        fixed_sampler([]),
        seed=17,
        initial_state=SnapState(4, 8, 35, 2, 400, 0),
    )
    # WHEN the offense punts
    punt = session.punt()
    result = session.finish()
    # THEN no sampler play or offensive yardage is recorded
    assert punt.net_yards == PUNT_NET_YARDS
    assert punt.receiving_yardline_100 == TOUCHBACK_YARDLINE_100
    assert punt.touchback is True
    assert result.punt == punt
    assert result.plays == ()
    assert result.net_yards == 0
    assert result.reason == "punt"


def test_punt_before_fourth_down_is_rejected_without_using_a_snap() -> None:
    """Punts cannot consume a play or sampler result before fourth down."""
    # GIVEN a first-down drive
    session = DriveSession(fixed_sampler([]), seed=18)
    # WHEN the offense attempts an early punt
    # THEN the drive rejects it without sampling
    with pytest.raises(DriveError, match="only allowed on fourth down"):
        session.punt()
    assert session.play_count == 0
    assert session.state == INITIAL_STATE


@pytest.mark.parametrize(
    ("outcome", "expected_spot", "expected_points"),
    [("made", FIELD_GOAL_MADE_RECEIVING_YARDLINE_100, 3), ("missed", 70, 0)],
)
def test_field_goal_records_seeded_result_without_sampling_or_net_yards(
    outcome: str, expected_spot: int, expected_points: int
) -> None:
    """A field goal is an explicit kicking event, separate from scrimmage data."""
    # GIVEN a fourth-down 40-yard attempt with a seed for the requested result
    made = outcome == "made"
    drive_seed = next(
        candidate
        for candidate in range(1000)
        if field_goal_is_made(snap_seed(candidate, 0), FIELD_GOAL_SHORT_MAX_YARDS + 1) is made
    )
    state = SnapState(4, 5, 23, 4, 600, 0)
    session = DriveSession(fixed_sampler([]), seed=drive_seed, initial_state=state)
    # WHEN the offense attempts the field goal
    attempt = session.field_goal()
    result = session.finish()
    # THEN the seeded outcome records points and receiving spot without a sampled play
    assert attempt.made is made
    assert attempt.attempt_distance_yards == FIELD_GOAL_SHORT_MAX_YARDS + 1
    assert attempt.seed == snap_seed(drive_seed, 0)
    assert attempt.receiving_yardline_100 == expected_spot
    assert result.offense_points == expected_points
    assert result.field_goal == attempt
    assert result.plays == ()
    assert result.net_yards == 0


def test_unavailable_field_goal_is_rejected_without_consuming_a_seed() -> None:
    """An early or over-60-yard attempt leaves the drive untouched."""
    # GIVEN a first-down state with more than six seconds and a 61-yard attempt
    session = DriveSession(fixed_sampler([]), seed=19, initial_state=SnapState(1, 10, 44, 2, 20, 0))
    # WHEN a field goal is requested
    # THEN it is rejected before sampling or recording an event
    with pytest.raises(DriveError, match="unavailable"):
        session.field_goal()
    assert session.play_count == 0
    assert session.state == SnapState(1, 10, 44, 2, 20, 0)
