"""Console-ready matchup text built from recorded game state."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nfl_manager.game.labels import down_distance_label, field_position_label
from nfl_manager.rules.clock import QUARTER_SECONDS, TIMEOUTS_PER_HALF
from nfl_manager.rules.kicking import field_goal_distance_yards, field_goal_is_available
from nfl_manager.rules.scoring import TOUCHDOWN_POINTS
from nfl_manager.rules.transition import FOURTH_DOWN

if TYPE_CHECKING:
    from nfl_manager.game.drive import DrivePlay, FieldGoalResult, PuntResult
    from nfl_manager.game.matchup import MatchupResult
    from nfl_manager.game.setup import MatchupSetup
    from nfl_manager.interfaces.play import SnapState


def format_intro(seed: int, setup: MatchupSetup) -> str:
    """Format the regulation matchup reproducibility summary.

    Returns:
        Introductory matchup text.
    """
    return (
        f"Regulation matchup · seed {seed} · 60:00 total · training through {setup.training_cutoff} · "
        f"snapshot {setup.snapshot_sha256[:12]}"
    )


def format_prompt(
    state: SnapState,
    score: tuple[int, int],
    manager_timeouts: int = TIMEOUTS_PER_HALF,
    opponent_timeouts: int = TIMEOUTS_PER_HALF,
) -> str:
    """Format the manager's next decision prompt.

    Returns:
        A prompt showing current time, score and call choices.
    """
    quarter_clock = state.seconds_remaining - QUARTER_SECONDS if state.quarter % 2 == 1 else state.seconds_remaining
    calls = "Rush [r] / Dropback [d]"
    if state.down == FOURTH_DOWN:
        calls += " / Punt [p]"
    if field_goal_is_available(state.yardline_100, state.down, state.seconds_remaining):
        calls += f" / Field goal [f] ({field_goal_distance_yards(state.yardline_100)} yd)"
    return (
        f"Q{state.quarter} {quarter_clock // 60}:{quarter_clock % 60:02} · Score {score[0]}-{score[1]} · "
        f"Timeouts {manager_timeouts}-{opponent_timeouts} · "
        f"{down_distance_label(state)} · {field_position_label(state.yardline_100)} · "
        f"{calls} / Quit [q]: "
    )


def format_play(play: DrivePlay, seconds_remaining_after: int) -> str:
    """Format a sampled play using its recorded post-snap clock.

    Returns:
        One play summary line.
    """
    outcome = play.result["outcome"]
    detail = play.call.capitalize()
    if outcome["complete_pass"]:
        detail += ", complete"
    elif play.call == "dropback" and not outcome["sack"] and not outcome["interception"] and not outcome["scramble"]:
        detail += ", incomplete"
    if outcome["sack"]:
        detail += ", sack"
    if outcome["scramble"]:
        detail += ", scramble"
    if outcome["interception"]:
        detail += ", interception"
    if outcome["fumble_lost"]:
        detail += ", lost fumble"
    if play.result["transition"]["terminal"]:
        detail += ", " + str(play.result["transition"]["scoring_side"] or "")
        detail += " touchdown" if play.result["transition"]["points"] == TOUCHDOWN_POINTS else " safety"
    quarter = play.state.quarter
    if play.state.seconds_remaining > QUARTER_SECONDS and seconds_remaining_after <= QUARTER_SECONDS:
        quarter += 1
    clock = seconds_remaining_after - QUARTER_SECONDS if quarter % 2 == 1 else seconds_remaining_after
    return (
        f"Play {play.index + 1}: {down_distance_label(play.state)} · {field_position_label(play.state.yardline_100)} · "
        f"{detail}, {outcome['yards_gained']:+} yd · Q{quarter} {clock // 60}:{clock % 60:02}"
    )


def format_restart_note() -> str:
    """Explain the simplified possession restart spots.

    Returns:
        The possession restart explanation.
    """
    return (
        "After a score or a turnover without a known spot, the next possession starts at own 25; "
        "known turnover and failed fourth-down spots carry over."
    )


def format_drive_end(owner: str, reason: str) -> str:
    """Format a completed possession summary.

    Returns:
        A possession-ending line.
    """
    return f"{owner} possession ended: {reason}."


def format_score(manager_score: int, opponent_score: int) -> str:
    """Format the current scoreboard.

    Returns:
        A scoreboard line.
    """
    return f"Score: Manager {manager_score} · Opponent {opponent_score}"


def format_halftime(manager_score: int, opponent_score: int) -> str:
    """Format the regulation halftime score and transition.

    Returns:
        The score at halftime and second-half possession note.
    """
    return f"Halftime: Manager {manager_score} · Opponent {opponent_score}. Q3 starts with Opponent at own 25."


def format_matchup_result(result: MatchupResult) -> str:
    """Format the regulation outcome or an incomplete session summary.

    Returns:
        The final matchup result line.
    """
    if not result.complete:
        return (
            f"Matchup incomplete: {result.reason}. Manager {result.manager_score} · Opponent {result.opponent_score}."
        )
    outcome = (
        "Tie"
        if result.manager_score == result.opponent_score
        else ("Manager wins" if result.manager_score > result.opponent_score else "Opponent wins")
    )
    return f"Regulation complete: {outcome}. Manager {result.manager_score} · Opponent {result.opponent_score}."


def format_two_minute_warning(quarter: int) -> str:
    """Format the automatic two-minute warning.

    Returns:
        The warning line for the current quarter.
    """
    return f"Two-minute warning, Q{quarter}."


def format_punt(owner: str, punt: PuntResult) -> str:
    """Format a provisional punt and the receiving team's starting spot.

    Returns:
        A concise punt and field-position summary.
    """
    spot = field_position_label(punt.receiving_yardline_100)
    touchback = "; touchback" if punt.touchback else ""
    return f"{owner} punts {punt.net_yards} net yards{touchback}. Receiver starts {spot}."


def format_field_goal(owner: str, field_goal: FieldGoalResult) -> str:
    """Format a provisional field-goal result and receiving spot.

    Returns:
        A concise result line.
    """
    outcome = "good" if field_goal.made else "missed"
    spot = field_position_label(field_goal.receiving_yardline_100)
    return f"{owner} field goal from {field_goal.attempt_distance_yards} yards: {outcome}. Receiver starts {spot}."
