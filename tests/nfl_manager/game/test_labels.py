"""Tests for user-facing field and down labels."""

from __future__ import annotations

import pytest

from nfl_manager.data.play_interfaces import SnapState
from nfl_manager.game.labels import down_distance_label, field_position_label


@pytest.mark.parametrize(
    ("yardline_100", "expected"),
    [(75, "own 25"), (50, "midfield"), (2, "opponent 2")],
)
def test_field_position_label(yardline_100: int, expected: str) -> None:
    """Field positions are labeled from the offense's perspective."""
    # GIVEN a valid offense-relative yardline
    # WHEN its field label is formatted
    actual = field_position_label(yardline_100)
    # THEN the side and distance are clear
    assert actual == expected


@pytest.mark.parametrize(
    ("down", "yards_to_go", "yardline_100", "expected"),
    [(1, 10, 75, "1st & 10"), (3, 5, 5, "3rd & goal"), (4, 1, 1, "4th & goal")],
)
def test_down_distance_label(
    down: int,
    yards_to_go: int,
    yardline_100: int,
    expected: str,
) -> None:
    """Down and distance labels use ordinal and goal-to-go wording."""
    # GIVEN a valid pre-snap state
    state = SnapState(down, yards_to_go, yardline_100, 1, 1800, 0)
    # WHEN its down and distance are formatted
    actual = down_distance_label(state)
    # THEN the down ordinal and distance are present
    assert actual == expected
