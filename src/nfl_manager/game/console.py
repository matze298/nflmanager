"""Interactive terminal adapter for the full matchup mode."""

from __future__ import annotations

from typing import TYPE_CHECKING

from nfl_manager.game.matchup import PlayedFieldGoal, PlayedPunt
from nfl_manager.game.presentation import (
    format_drive_end,
    format_field_goal,
    format_halftime,
    format_intro,
    format_matchup_result,
    format_play,
    format_prompt,
    format_punt,
    format_restart_note,
    format_score,
    format_two_minute_warning,
)
from nfl_manager.game.replay import build_replay_identity, format_replay_identity
from nfl_manager.rules.clock import (
    BETWEEN_PLAY_SECONDS,
    FIRST_HALF_FINAL_QUARTER,
    SECOND_HALF_OPENING_QUARTER,
    SNAP_SECONDS,
    TWO_MINUTE_WARNING_SECONDS,
)
from nfl_manager.rules.kicking import field_goal_is_available
from nfl_manager.rules.transition import FOURTH_DOWN

if TYPE_CHECKING:
    from collections.abc import Callable

    from nfl_manager.game.matchup import MatchupResult, MatchupSession, MatchupTurn, PlayedSnap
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
            answer = (
                ask(
                    format_prompt(
                        state,
                        session.score,
                        session.timeouts_remaining("Manager"),
                        session.timeouts_remaining("Opponent"),
                    )
                )
                .strip()
                .lower()
            )
        except EOFError:
            break
        if answer == "q":
            break
        allowed = {"r", "rush", "d", "dropback"}
        if state.down == FOURTH_DOWN:
            allowed.add("p")
        can_attempt_field_goal = field_goal_is_available(state.yardline_100, state.down, state.seconds_remaining)
        if can_attempt_field_goal:
            allowed.add("f")
        if answer not in allowed:
            write("Choose r, d or q; punt [p] is only on fourth down, field goal [f] is shown when available.")
            continue
        if answer == "p":
            turn = session.step("punt")
            shown_score = _write_turn(turn, shown_score, write)
            continue
        if answer == "f":
            turn = session.step("field_goal")
            shown_score = _write_turn(turn, shown_score, write)
            continue
        timeout_after_play = False
        timeout_prompt_window = TWO_MINUTE_WARNING_SECONDS + SNAP_SECONDS + BETWEEN_PLAY_SECONDS
        if state.seconds_remaining <= timeout_prompt_window and session.timeouts_remaining("Manager") > 0:
            timeout_after_play = ask("Use a timeout after this snap if it would otherwise run 30 seconds? [y/N]: ")
            timeout_after_play = timeout_after_play.strip().lower() in {"y", "yes"}
        turn = session.step("rush" if answer in {"r", "rush"} else "dropback", timeout_after_play=timeout_after_play)
        shown_score = _write_turn(turn, shown_score, write)
    result = session.finish()
    write(format_matchup_result(result))
    replay = build_replay_identity(result, setup, seed)
    write(format_replay_identity(replay))
    return result


def _write_turn(  # ruff: ignore[complex-structure] -- orders scrimmage, punt and field-goal events.
    turn: MatchupTurn, shown_score: tuple[int, int], write: Callable[[str], None]
) -> tuple[int, int]:
    """Render the plays, drive endings and final score from one turn.

    Returns:
        The score snapshot emitted for this turn.
    """
    opponent_header_shown = False
    drive_end = [(owner, drive_result.reason) for owner, drive_result in turn.completed_drives]
    prior_owner: str | None = None
    prior_quarter: int | None = None
    for played in turn.events:
        if isinstance(played, PlayedPunt | PlayedFieldGoal):
            state = played.punt.state if isinstance(played, PlayedPunt) else played.field_goal.state
        else:
            state = played.play.state
        _write_turn_boundary(
            prior_owner,
            played.owner,
            prior_quarter,
            state.quarter,
            turn.halftime_score,
            drive_end,
            write,
        )
        if played.owner == "Opponent" and not opponent_header_shown:
            write("Opponent plays:")
            opponent_header_shown = True
        if isinstance(played, PlayedPunt):
            write(format_punt(played.owner, played.punt))
            if played.warning_after:
                write(format_two_minute_warning(state.quarter))
        elif isinstance(played, PlayedFieldGoal):
            write(format_field_goal(played.owner, played.field_goal))
            if played.warning_after:
                write(format_two_minute_warning(state.quarter))
        else:
            _write_played_snap(played, write)
        prior_owner = played.owner
        prior_quarter = state.quarter
    if prior_owner is not None:
        _write_next_drive_end(prior_owner, drive_end, write)
    for owner, reason in drive_end:
        write(format_drive_end(owner, reason))
    score = (turn.manager_score, turn.opponent_score)
    if score != shown_score:
        write(format_score(*score))
    return score


def _write_turn_boundary(  # ruff: ignore[too-many-parameters,too-many-positional-parameters] -- ordered event context.
    prior_owner: str | None,
    owner: str,
    prior_quarter: int | None,
    quarter: int,
    halftime_score: tuple[int, int] | None,
    drive_ends: list[tuple[str, str]],
    write: Callable[[str], None],
) -> None:
    """Print drive ends and halftime before the next game event."""
    if (
        prior_quarter == FIRST_HALF_FINAL_QUARTER
        and quarter == SECOND_HALF_OPENING_QUARTER
        and halftime_score is not None
    ):
        if prior_owner is not None:
            _write_next_drive_end(prior_owner, drive_ends, write)
        write(format_halftime(*halftime_score))
    elif prior_owner is not None and owner != prior_owner:
        _write_next_drive_end(prior_owner, drive_ends, write)


def _write_played_snap(played: PlayedSnap, write: Callable[[str], None]) -> None:
    """Render a play and any clock event immediately after it."""
    write(format_play(played.play, played.seconds_remaining_after))
    if played.warning_after:
        write(format_two_minute_warning(played.play.state.quarter))
    if played.timeout_used_after:
        clock = f"{played.seconds_remaining_after // 60}:{played.seconds_remaining_after % 60:02}"
        write(f"{played.owner} timeout used · {clock} remaining.")


def _write_next_drive_end(owner: str, drive_ends: list[tuple[str, str]], write: Callable[[str], None]) -> None:
    """Print and remove the earliest pending drive end for an owner."""
    for index, (drive_owner, _reason) in enumerate(drive_ends):
        if drive_owner == owner:
            write(format_drive_end(*drive_ends.pop(index)))
            return
