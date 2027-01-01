"""Tests for pure scrimmage transition rules."""

from __future__ import annotations

from nfl_manager.interfaces.play import SnapState
from nfl_manager.rules.scoring import SAFETY_POINTS, TOUCHDOWN_POINTS
from nfl_manager.rules.transition import apply_transition

EXPECTED_OPPONENT_YARDLINE = 54
TURNOVER_SPOT = 40


def test_transition_resets_down_on_conversion_and_changes_possession_on_fourth_down() -> None:
    """A snap transition applies line-to-gain and turnover rules."""
    # GIVEN a third-down state and a fourth-down state
    third_down = SnapState(3, 3, 50, 2, 500, 0)
    fourth_down = SnapState(4, 5, 50, 2, 500, 0)

    # WHEN each state receives the same four-yard gain
    converted = apply_transition(third_down, yards_gained=4, turnover=False, touchdown=False)
    failed = apply_transition(fourth_down, yards_gained=4, turnover=False, touchdown=False)

    # THEN the first resets and the second flips possession
    converted_state = converted["next_state"]
    failed_state = failed["next_state"]
    assert converted_state is not None
    assert failed_state is not None
    assert converted_state["down"] == 1
    assert converted["possession_changed"] is False
    assert failed["terminal"] is False
    assert failed["possession_changed"] is True
    assert failed_state["yardline_100"] == EXPECTED_OPPONENT_YARDLINE


def test_transition_marks_touchdown_terminal() -> None:
    """A sampled touchdown ends the snap transition without inventing a try."""
    # GIVEN an offensive snap close to the goal
    state = SnapState(1, 2, 2, 4, 10, 0)

    # WHEN the whole-play sample is a touchdown
    result = apply_transition(state, yards_gained=2, turnover=False, touchdown=True)

    # THEN it is terminal and awards only the touchdown
    assert result["terminal"] is True
    assert result["points"] == TOUCHDOWN_POINTS
    assert result["next_state"] is None


def test_transition_derives_touchdown_and_safety_from_current_field_and_gain() -> None:
    """The current state determines scoring, regardless of a donor label."""
    # GIVEN plays near either goal line
    near_opponent_goal = SnapState(1, 3, 2, 4, 10, 0)
    near_own_goal = SnapState(2, 5, 99, 2, 500, 0)

    # WHEN gains cross the opponent goal or losses reach the offense's own goal
    touchdown = apply_transition(near_opponent_goal, yards_gained=3, turnover=False, touchdown=False)
    safety = apply_transition(near_own_goal, yards_gained=-1, turnover=False, touchdown=True)

    # THEN rule scoring overrides donor labels and names the scoring side
    assert touchdown["terminal"] is True
    assert touchdown["points"] == TOUCHDOWN_POINTS
    assert touchdown["scoring_side"] == "offense"
    assert safety["terminal"] is True
    assert safety["points"] == SAFETY_POINTS
    assert safety["scoring_side"] == "defense"


def test_transition_requires_turnover_spot_and_accepts_explicit_spot() -> None:
    """Turnovers without a known recovery spot stop instead of guessing."""
    # GIVEN a state with an ordinary signed gain
    state = SnapState(1, 10, 50, 2, 500, 0)

    # WHEN a turnover omits or supplies its new-possession spot
    stopped = apply_transition(state, yards_gained=4, turnover=True)
    result = apply_transition(state, yards_gained=4, turnover=True, turnover_spot=TURNOVER_SPOT)

    # THEN the explicit spot is honored for the new offense
    next_state = result["next_state"]
    assert next_state is not None
    assert result["possession_changed"] is True
    assert next_state["yardline_100"] == TURNOVER_SPOT
    assert stopped["stopped"] is True
    assert stopped["next_state"] is None
    assert stopped["possession_changed"] is True
    assert "explicit new-possession" in (stopped["reason"] or "")
