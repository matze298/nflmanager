"""User-facing labels for field position and down-and-distance."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nfl_manager.data.snap.rules import GOAL_LINE

if TYPE_CHECKING:
    from nfl_manager.data.play_interfaces import SnapState

ORDINALS = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}
FIELD_MIDPOINT = GOAL_LINE // 2


def field_position_label(yardline_100: int) -> str:
    """Format the offense-relative field position.

    Returns:
        A human-readable field location.
    """
    if yardline_100 == FIELD_MIDPOINT:
        return "midfield"
    side = "own" if yardline_100 > FIELD_MIDPOINT else "opponent"
    spot = GOAL_LINE - yardline_100 if side == "own" else yardline_100
    return f"{side} {spot}"


def down_distance_label(state: SnapState) -> str:
    """Format down and distance, including goal-to-go situations.

    Returns:
        The user-facing down and distance.
    """
    ordinal = ORDINALS[state.down]
    if state.yards_to_go >= state.yardline_100:
        return f"{ordinal} & goal"
    return f"{ordinal} & {state.yards_to_go}"
