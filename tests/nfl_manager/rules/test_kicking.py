"""Tests for provisional punt field position."""

from __future__ import annotations

import pytest

from nfl_manager.rules.kicking import PUNT_NET_YARDS, TOUCHBACK_YARDLINE_100, punt_is_touchback, receiving_yardline_100


@pytest.mark.parametrize(
    ("kicking_yardline_100", "expected"),
    [(75, 65), (60, TOUCHBACK_YARDLINE_100), (50, 90), (40, TOUCHBACK_YARDLINE_100), (25, TOUCHBACK_YARDLINE_100)],
)
def test_punt_spot_is_relative_to_receiving_offense(kicking_yardline_100: int, expected: int) -> None:
    """The fixed net distance moves the ball toward the receiving team's goal."""
    # GIVEN a punt from a valid field position
    # WHEN the fixed net punt spot is calculated
    result = receiving_yardline_100(kicking_yardline_100)
    # THEN the receiving offense gets the correct coordinate and touchbacks use own 20
    assert result == expected


def test_punt_touchback_depends_on_crossing_goal_line_not_receiving_spot() -> None:
    """A regular punt can land at the own 20 without being a touchback."""
    # GIVEN punts from 40 and 60 yards away from the goal line
    # WHEN touchback status is calculated
    touchback = punt_is_touchback(40)
    regular_punt = punt_is_touchback(60)
    # THEN only the punt reaching the goal line is a touchback
    assert touchback is True
    assert regular_punt is False


@pytest.mark.parametrize(("position", "distance"), [(0, PUNT_NET_YARDS), (100, PUNT_NET_YARDS), (50, -1)])
def test_punt_spot_rejects_invalid_inputs(position: int, distance: int) -> None:
    """Punt field position and distance must be physically valid."""
    # GIVEN an invalid field position or net distance
    # WHEN a punt spot is requested
    # THEN the rules reject the input
    with pytest.raises(ValueError, match=r"field position|distance"):
        receiving_yardline_100(position, distance)
