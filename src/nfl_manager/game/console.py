"""Interactive terminal adapter for the full matchup mode."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nfl_manager.game.presentation import (
    format_drive_end,
    format_halftime,
    format_intro,
    format_matchup_result,
    format_play,
    format_prompt,
    format_restart_note,
    format_score,
)
from nfl_manager.game.replay import build_replay_identity, format_replay_identity
from nfl_manager.rules.clock import FIRST_HALF_FINAL_QUARTER, SECOND_HALF_OPENING_QUARTER

if TYPE_CHECKING:
    from collections.abc import Callable

    from nfl_manager.game.matchup import MatchupResult, MatchupSession, MatchupTurn
    from nfl_manager.game.setup import MatchupSetup


def run_matchup_terminal(
    session: MatchupSession,
    setup: MatchupSetup,
    *,
    seed: int,
    ask: Callable[[str], str],
    write: Callable[[str], None],
) -> MatchupResult:
    """Run one complete matchup interaction and print its summaries.

    Returns:
        The final or interrupted matchup result.
    """
    write(format_intro(seed, setup))
    write(format_restart_note())
    shown_score = session.score
    while (state := session.state) is not None:
        try:
            answer = ask(format_prompt(state, session.score)).strip().lower()
        except EOFError:
            break
        if answer == "q":
            break
        if answer not in {"r", "rush", "d", "dropback"}:
            write("Choose r, d, or q.")
            continue
        turn = session.step("rush" if answer in {"r", "rush"} else "dropback")
        shown_score = _write_turn(turn, shown_score, write)
    result = session.finish()
    write(format_matchup_result(result))
    replay = build_replay_identity(result, setup, seed)
    write(format_replay_identity(replay))
    return result


def _write_turn(turn: MatchupTurn, shown_score: tuple[int, int], write: Callable[[str], None]) -> tuple[int, int]:
    """Render the plays, drive endings and final score from one turn.

    Returns:
        The score snapshot emitted for this turn.
    """
    opponent_header_shown = False
    drive_end = [(owner, drive_result.reason) for owner, drive_result in turn.completed_drives]
    prior_owner: str | None = None
    prior_quarter: int | None = None
    for played in turn.plays:
        if (
            prior_quarter == FIRST_HALF_FINAL_QUARTER
            and played.play.state.quarter == SECOND_HALF_OPENING_QUARTER
            and turn.halftime_score is not None
        ):
            if prior_owner is not None:
                _write_next_drive_end(prior_owner, drive_end, write)
            write(format_halftime(*turn.halftime_score))
        elif prior_owner is not None and played.owner != prior_owner:
            _write_next_drive_end(prior_owner, drive_end, write)
        if played.owner == "Opponent" and not opponent_header_shown:
            write("Opponent plays:")
            opponent_header_shown = True
        write(format_play(played.play, played.seconds_remaining_after))
        prior_owner = played.owner
        prior_quarter = played.play.state.quarter
    if prior_owner is not None:
        _write_next_drive_end(prior_owner, drive_end, write)
    for owner, reason in drive_end:
        write(format_drive_end(owner, reason))
    score = (turn.manager_score, turn.opponent_score)
    if score != shown_score:
        write(format_score(*score))
    return score


def _write_next_drive_end(owner: str, drive_ends: list[tuple[str, str]], write: Callable[[str], None]) -> None:
    """Print and remove the earliest pending drive end for an owner."""
    for index, (drive_owner, _reason) in enumerate(drive_ends):
        if drive_owner == owner:
            write(format_drive_end(*drive_ends.pop(index)))
            return
