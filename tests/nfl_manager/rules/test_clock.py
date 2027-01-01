"""Tests for provisional timed-half clock rules."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nfl_manager.rules.clock import HALF_SECONDS, QUARTER_SECONDS, advance_half_clock, snap_clock_runoff

if TYPE_CHECKING:
    from nfl_manager.interfaces.play import Outcome, SnapResult


def _snap_result(
    *, complete: bool = False, sack: bool = False, scramble: bool = False, terminal: bool = False
) -> SnapResult:
    """Create the rule fields used to decide clock runoff.

    Returns:
        The fields used by the runoff rule.
    """
    outcome: Outcome = {
        "yards_gained": 0,
        "complete_pass": complete,
        "sack": sack,
        "scramble": scramble,
        "interception": False,
        "fumble_lost": False,
        "touchdown": terminal,
    }
    return {
        "outcome": outcome,
        "donor_outcome": outcome,
        "transition": {
            "terminal": terminal,
            "points": 6 if terminal else 0,
            "scoring_side": "offense" if terminal else None,
            "stopped": False,
            "reason": None,
            "possession_changed": False,
            "next_state": None
            if terminal
            else {
                "down": 2,
                "yards_to_go": 10,
                "yardline_100": 75,
                "quarter": 1,
                "seconds_remaining": HALF_SECONDS,
                "score_differential": 0,
            },
        },
        "metadata": {
            "model_version": "test",
            "seed": 1,
            "shrinkage_k": 10,
            "selected_support_level": "call",
            "support_path": [],
            "donor": {"season": 1999, "game_id": "test", "play_id": 1},
        },
    }


def test_runoff_categories_distinguish_continuing_and_stopping_plays() -> None:
    """Runoff follows the simplified in-bounds/continuation rules."""
    # GIVEN continuing runs and dropback outcomes plus plays that stop the clock
    rush = _snap_result()
    completion = _snap_result(complete=True)
    sack = _snap_result(sack=True)
    scramble = _snap_result(scramble=True)
    incomplete = _snap_result()
    touchdown = _snap_result(terminal=True)
    turnover = _snap_result()
    turnover["transition"]["possession_changed"] = True

    # WHEN each outcome is charged
    costs = [
        snap_clock_runoff("rush", rush),
        snap_clock_runoff("dropback", completion),
        snap_clock_runoff("dropback", sack),
        snap_clock_runoff("dropback", scramble),
        snap_clock_runoff("dropback", incomplete),
        snap_clock_runoff("rush", touchdown),
        snap_clock_runoff("dropback", turnover),
    ]

    # THEN continuing clock-running plays use 36 seconds and others use six
    assert costs == [36, 36, 36, 36, 6, 6, 6]


def test_half_clock_clamps_at_quarter_boundary_and_zero() -> None:
    """Runoff cannot cross the Q1 or halftime boundary."""
    # GIVEN a full half, a short Q1 remainder, a Q2 state, and final seconds
    values = (HALF_SECONDS, QUARTER_SECONDS + 10, QUARTER_SECONDS, 6)
    costs = (36, 36, 36, 36)

    # WHEN each runoff is applied
    remaining = list(map(advance_half_clock, values, costs, strict=True))

    # THEN Q1 stops at Q2 15:00 and the half stops at zero
    assert remaining == [HALF_SECONDS - 36, QUARTER_SECONDS, QUARTER_SECONDS - 36, 0]
