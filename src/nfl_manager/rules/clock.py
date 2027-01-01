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


def snap_clock_runoff(call: str, result: SnapResult) -> int:
    """Return the simplified game-clock cost for one sampled snap.

    Returns:
        Six seconds plus the 30-second continuation runoff when applicable.
    """
    transition = result["transition"]
    outcome = result["outcome"]
    continuing = not transition["terminal"] and not transition["possession_changed"]
    if continuing and (call == "rush" or outcome["complete_pass"] or outcome["sack"] or outcome["scramble"]):
        return SNAP_SECONDS + BETWEEN_PLAY_SECONDS
    return SNAP_SECONDS


def advance_half_clock(seconds_remaining: int, runoff: int) -> int:
    """Apply runoff, stopping at the Q1 boundary or half expiration.

    Returns:
        The half clock after the clamped runoff.
    """
    remaining = max(0, seconds_remaining - runoff)
    if seconds_remaining > QUARTER_SECONDS and remaining < QUARTER_SECONDS:
        return QUARTER_SECONDS
    return remaining
