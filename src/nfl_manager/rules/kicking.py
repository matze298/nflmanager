"""Provisional punt and field-goal rules."""

import random

from nfl_manager.rules.clock import SNAP_SECONDS
from nfl_manager.rules.transition import FOURTH_DOWN

PUNT_NET_YARDS = 40
TOUCHBACK_YARDLINE_100 = 80
MAX_YARDLINE_100 = 99
MIDFIELD_YARDLINE_100 = 50
FIELD_GOAL_POINTS = 3
FIELD_GOAL_KICK_OFFSET_YARDS = 17
FIELD_GOAL_MADE_RECEIVING_YARDLINE_100 = 75
MAX_FIELD_GOAL_DISTANCE_YARDS = 60
FIELD_GOAL_SHORT_MAX_YARDS = 39
FIELD_GOAL_MEDIUM_MAX_YARDS = 49
FIELD_GOAL_SHORT_MAKE_PROBABILITY = 0.95
FIELD_GOAL_MEDIUM_MAKE_PROBABILITY = 0.80
FIELD_GOAL_LONG_MAKE_PROBABILITY = 0.60


def receiving_yardline_100(kicking_yardline_100: int, net_yards: int = PUNT_NET_YARDS) -> int:
    """Return the receiving offense's field position after a net punt.

    A punt that reaches the goal line is a touchback to the receiving team's
    own 20. Other punts use the fixed net distance to find the return spot.

    Args:
        kicking_yardline_100: Yards from the kicking offense to the opponent goal.
        net_yards: Provisional net punt distance.

    Returns:
        Receiving offense's ``yardline_100`` coordinate.

    Raises:
        ValueError: Field position or distance is outside the supported range.
    """
    if not 1 <= kicking_yardline_100 <= MAX_YARDLINE_100:
        message = "Kicking field position must be between the 1 and 99."
        raise ValueError(message)
    if net_yards < 0:
        message = "Net punt distance cannot be negative."
        raise ValueError(message)
    if kicking_yardline_100 <= net_yards:
        return TOUCHBACK_YARDLINE_100
    return 100 - (kicking_yardline_100 - net_yards)


def punt_is_touchback(kicking_yardline_100: int, net_yards: int = PUNT_NET_YARDS) -> bool:
    """Return whether the net punt reaches or crosses the goal line.

    Raises:
        ValueError: Field position or distance is outside the supported range.
    """
    if not 1 <= kicking_yardline_100 <= MAX_YARDLINE_100:
        message = "Kicking field position must be between the 1 and 99."
        raise ValueError(message)
    if net_yards < 0:
        message = "Net punt distance cannot be negative."
        raise ValueError(message)
    return kicking_yardline_100 <= net_yards


def field_goal_distance_yards(yardline_100: int) -> int:
    """Return attempt distance, including the end-zone offset.

    Raises:
        ValueError: Field position is outside the supported range.
    """
    if not 1 <= yardline_100 <= MAX_YARDLINE_100:
        message = "Kicking field position must be between the 1 and 99."
        raise ValueError(message)
    return yardline_100 + FIELD_GOAL_KICK_OFFSET_YARDS


def field_goal_is_available(yardline_100: int, down: int, seconds_remaining: int) -> bool:
    """Return whether the provisional rules allow an attempt at this state.

    Returns:
        Whether down, clock and distance allow a field goal.
    """
    return (down == FOURTH_DOWN or seconds_remaining <= SNAP_SECONDS) and (
        field_goal_distance_yards(yardline_100) <= MAX_FIELD_GOAL_DISTANCE_YARDS
    )


def field_goal_make_probability(distance_yards: int) -> float:
    """Return the provisional make rate for one supported attempt distance.

    Raises:
        ValueError: Attempt distance is outside the supported range.
    """
    if not 1 <= distance_yards <= MAX_FIELD_GOAL_DISTANCE_YARDS:
        message = "Supported field goals must be between 1 and 60 yards."
        raise ValueError(message)
    if distance_yards <= FIELD_GOAL_SHORT_MAX_YARDS:
        return FIELD_GOAL_SHORT_MAKE_PROBABILITY
    if distance_yards <= FIELD_GOAL_MEDIUM_MAX_YARDS:
        return FIELD_GOAL_MEDIUM_MAKE_PROBABILITY
    return FIELD_GOAL_LONG_MAKE_PROBABILITY


def field_goal_is_made(seed: int, distance_yards: int) -> bool:
    """Sample a reproducible field-goal result from its derived attempt seed.

    Returns:
        Whether the attempt is good.
    """
    probability = field_goal_make_probability(distance_yards)
    rng = random.Random(seed)  # ruff: ignore[suspicious-non-cryptographic-random-usage] -- deterministic game replay.
    return rng.random() < probability


def missed_field_goal_receiving_yardline_100(kicking_yardline_100: int) -> int:
    """Return the receiver's spot after a miss, capped at its own 20.

    Raises:
        ValueError: Field position is outside the supported range.
    """
    if not 1 <= kicking_yardline_100 <= MAX_YARDLINE_100:
        message = "Kicking field position must be between the 1 and 99."
        raise ValueError(message)
    return min(TOUCHBACK_YARDLINE_100, 100 - (kicking_yardline_100 + 7))
