"""Pure transition rules for supported scrimmage plays."""

from nfl_manager.interfaces.play import SnapError, SnapState, StateRecord, Transition
from nfl_manager.rules.scoring import SAFETY_POINTS, TOUCHDOWN_POINTS

FOURTH_DOWN = 4
GOAL_LINE = 100


def _state_record(state: SnapState) -> StateRecord:
    """Return a typed serialized copy of a pre-snap state."""
    return {
        "down": state.down,
        "yards_to_go": state.yards_to_go,
        "yardline_100": state.yardline_100,
        "quarter": state.quarter,
        "seconds_remaining": state.seconds_remaining,
        "score_differential": state.score_differential,
    }


def apply_transition(
    state: SnapState,
    *,
    yards_gained: int,
    turnover: bool,
    touchdown: bool | None = None,
    turnover_spot: int | None = None,
) -> Transition:
    """Apply first-down, field-position, possession, and terminal-score rules.

    Returns:
        Terminal status, points, possession change, and the next state when any.

    Note:
        The optional touchdown argument is retained for call compatibility. It is ignored
        because touchdown status is derived from the current field position and gain.

    Raises:
        SnapError: An explicit turnover spot falls outside the supported field.
    """
    del touchdown
    if turnover and turnover_spot is not None and turnover_spot not in range(1, 100):
        message = "A turnover spot must be between the 1 and 99."
        raise SnapError(message)
    offense_yardline = state.yardline_100 - yards_gained
    if not turnover and offense_yardline <= 0:
        return {
            "terminal": True,
            "points": TOUCHDOWN_POINTS,
            "scoring_side": "offense",
            "stopped": False,
            "reason": None,
            "possession_changed": False,
            "next_state": None,
        }
    if not turnover and offense_yardline >= GOAL_LINE:
        return {
            "terminal": True,
            "points": SAFETY_POINTS,
            "scoring_side": "defense",
            "stopped": False,
            "reason": None,
            "possession_changed": False,
            "next_state": None,
        }
    if turnover or (state.down == FOURTH_DOWN and yards_gained < state.yards_to_go):
        if turnover:
            if turnover_spot is None:
                return {
                    "terminal": False,
                    "points": 0,
                    "scoring_side": None,
                    "stopped": True,
                    "reason": "A turnover needs an explicit new-possession yardline spot.",
                    "possession_changed": True,
                    "next_state": None,
                }
            opponent_yardline = turnover_spot
        else:
            opponent_yardline = max(1, min(99, 100 - offense_yardline))
        next_state = SnapState(
            down=1,
            yards_to_go=min(10, opponent_yardline),
            yardline_100=opponent_yardline,
            quarter=state.quarter,
            seconds_remaining=state.seconds_remaining,
            score_differential=-state.score_differential,
        )
        return {
            "terminal": False,
            "points": 0,
            "scoring_side": None,
            "stopped": False,
            "reason": None,
            "possession_changed": True,
            "next_state": _state_record(next_state),
        }
    if yards_gained >= state.yards_to_go:
        down, distance = 1, min(10, max(1, offense_yardline))
    else:
        down, distance = state.down + 1, state.yards_to_go - yards_gained
    next_state = SnapState(
        down=down,
        yards_to_go=max(1, distance),
        yardline_100=max(1, min(99, offense_yardline)),
        quarter=state.quarter,
        seconds_remaining=state.seconds_remaining,
        score_differential=state.score_differential,
    )
    return {
        "terminal": False,
        "points": 0,
        "scoring_side": None,
        "stopped": False,
        "reason": None,
        "possession_changed": False,
        "next_state": _state_record(next_state),
    }
