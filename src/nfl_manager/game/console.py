"""Interactive terminal adapter for the full matchup mode."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nfl_manager.game.presentation import (
    format_drive_end,
    format_intro,
    format_matchup_result,
    format_play,
    format_prompt,
    format_restart_note,
    format_score,
)
from nfl_manager.game.replay import build_replay_identity, format_replay_identity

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
    drive_end = {owner: drive_result.reason for owner, drive_result in turn.completed_drives}
    prior_owner: str | None = None
    for played in turn.plays:
        if prior_owner is not None and played.owner != prior_owner and prior_owner in drive_end:
            write(format_drive_end(prior_owner, drive_end.pop(prior_owner)))
        if played.owner == "Opponent" and not opponent_header_shown:
            write("Opponent plays:")
            opponent_header_shown = True
        write(format_play(played.play, played.seconds_remaining_after))
        prior_owner = played.owner
    if prior_owner is not None and prior_owner in drive_end:
        write(format_drive_end(prior_owner, drive_end.pop(prior_owner)))
    for owner, reason in drive_end.items():
        write(format_drive_end(owner, reason))
    score = (turn.manager_score, turn.opponent_score)
    if score != shown_score:
        write(format_score(*score))
    return score
