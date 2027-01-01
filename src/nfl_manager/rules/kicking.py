"""Provisional punt field-position rules."""

PUNT_NET_YARDS = 40
TOUCHBACK_YARDLINE_100 = 80
MAX_YARDLINE_100 = 99
MIDFIELD_YARDLINE_100 = 50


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
