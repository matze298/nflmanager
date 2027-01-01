"""Tests for provisional punt field position."""

from __future__ import annotations

import pytest

from nfl_manager.rules.kicking import (
    PUNT_NET_YARDS,
    TOUCHBACK_YARDLINE_100,
    field_goal_distance_yards,
    field_goal_is_available,
    field_goal_is_made,
    field_goal_make_probability,
    missed_field_goal_receiving_yardline_100,
    punt_is_touchback,
    receiving_yardline_100,
)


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


@pytest.mark.parametrize(
    ("position", "distance", "probability"),
    [(22, 39, 0.95), (23, 40, 0.80), (32, 49, 0.80), (33, 50, 0.60), (43, 60, 0.60)],
)
def test_field_goal_distance_and_make_probability_boundaries(position: int, distance: int, probability: float) -> None:
    """The provisional field-goal rates change at the documented distances."""
    # GIVEN a valid kicking position
    # WHEN distance and make probability are calculated
    result = field_goal_distance_yards(position)
    # THEN the attempt uses the end-zone offset and its distance band
    assert result == distance
    assert field_goal_make_probability(result) == probability


def test_field_goal_eligibility_allows_fourth_down_or_final_six_seconds() -> None:
    """The manager can attempt only on fourth down or at half expiration."""
    # GIVEN supported, too-long and late-half attempts
    eligible_fourth = field_goal_is_available(23, 4, 600)
    eligible_final_snap = field_goal_is_available(23, 1, 6)
    unavailable_early = field_goal_is_available(23, 1, 7)
    unavailable_too_long = field_goal_is_available(44, 4, 600)
    # WHEN the eligibility rule is applied
    # THEN only the supported opportunities are available
    assert (eligible_fourth, eligible_final_snap, unavailable_early, unavailable_too_long) == (True, True, False, False)


@pytest.mark.parametrize(("position", "expected"), [(43, 50), (23, 70), (1, 80)])
def test_missed_field_goal_receiving_spot(position: int, expected: int) -> None:
    """A miss hands off at the kick spot or receiving own 20, whichever is better."""
    # GIVEN a valid kicking field position
    # WHEN a field goal misses
    result = missed_field_goal_receiving_yardline_100(position)
    # THEN the receiving spot is capped at own 20
    assert result == expected


def test_field_goal_make_sample_repeats_for_same_seed_and_distance() -> None:
    """A field-goal draw is deterministic and reflects the distance bands."""
    # GIVEN an attempt seed and a 40-yard attempt
    first = field_goal_is_made(1, 40)
    replay = field_goal_is_made(1, 40)
    # WHEN the same attempt is sampled again
    # THEN the result repeats and a different seed can produce a miss
    assert first is replay
    assert field_goal_is_made(0, 40) is False
