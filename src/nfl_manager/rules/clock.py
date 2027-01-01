"""Provisional regulation clock rules."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from nfl_manager.interfaces.play import SnapResult

QUARTER_SECONDS = 900
HALF_SECONDS = 2 * QUARTER_SECONDS
FIRST_HALF_FINAL_QUARTER = 2
SECOND_HALF_OPENING_QUARTER = 3
REGULATION_QUARTERS = 4
SNAP_SECONDS = 6
BETWEEN_PLAY_SECONDS = 30
TWO_MINUTE_WARNING_SECONDS = 2 * 60
TIMEOUTS_PER_HALF = 3


def snap_clock_runoff(call: str, result: SnapResult) -> int:
    """Return only the time charged for the snap itself.

    Returns:
        Six seconds, independent of between-play runoff.
    """
    del call, result
    return SNAP_SECONDS


def between_play_runoff(call: str, result: SnapResult) -> int:
    """Return provisional between-play runoff for a continuing play.

    Returns:
        Thirty seconds for selected continuing plays, otherwise zero.
    """
    transition = result["transition"]
    outcome = result["outcome"]
    continuing = not transition["terminal"] and not transition["possession_changed"]
    if continuing and (call == "rush" or outcome["complete_pass"] or outcome["sack"] or outcome["scramble"]):
        return BETWEEN_PLAY_SECONDS
    return 0


def advance_half_clock(seconds_remaining: int, runoff: int) -> int:
    """Apply runoff, stopping at quarter, warning, or half boundaries.

    Returns:
        The half clock after the clamped runoff.
    """
    remaining = max(0, seconds_remaining - runoff)
    if seconds_remaining > QUARTER_SECONDS and remaining < QUARTER_SECONDS:
        return QUARTER_SECONDS
    if seconds_remaining > TWO_MINUTE_WARNING_SECONDS and remaining < TWO_MINUTE_WARNING_SECONDS:
        return TWO_MINUTE_WARNING_SECONDS
    return remaining
