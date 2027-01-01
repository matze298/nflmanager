"""Interactive commands for headless game simulation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Annotated

import typer

from nfl_manager.data.play_config import DEFAULT_CONFIG
from nfl_manager.data.play_interfaces import SnapError
from nfl_manager.data.snap.model import WholePlayOutcomeModel, load_play_records
from nfl_manager.data.snap.rules import TOUCHDOWN_POINTS
from nfl_manager.game.drive import DriveError, DrivePlay
from nfl_manager.game.labels import down_distance_label, field_position_label
from nfl_manager.game.matchup import QUARTER_SECONDS, MatchupSession, TrainingCallPolicy, snap_clock_runoff

app = typer.Typer(help="Play a timed first-half NFL matchup", no_args_is_help=True)


def _training_data(
    source_dir: Path, training_cutoff: int | None
) -> tuple[WholePlayOutcomeModel, TrainingCallPolicy, int, str]:
    """Fit the archive-backed outcome and call models once for this launch.

    The outcome sampler needs eligible historical plays as donors so it can keep
    each play's gain and outcome fields together. The package does not include a
    fitted archive model. Build the pools from the selected local seasons once,
    then reuse them across both offenses and all snaps.

    Returns:
        The fitted outcome sampler, fitted call policy, final season, and input snapshot hash.

    Raises:
        SnapError: No local play data matches the requested cutoff.
    """
    files = sorted(source_dir.glob("play_by_play_*.parquet"))
    seasons = {
        int(path.stem.removeprefix("play_by_play_")): path
        for path in files
        if path.stem.removeprefix("play_by_play_").isdigit()
    }
    if training_cutoff is not None:
        seasons = {year: path for year, path in seasons.items() if year <= training_cutoff}
    if not seasons:
        message = f"no local play data found in {source_dir} at the requested cutoff"
        raise SnapError(message)
    cutoff = max(seasons)
    records = load_play_records(source_dir, first_year=DEFAULT_CONFIG.first_season, last_year=cutoff)
    model = WholePlayOutcomeModel.fit(records, config=DEFAULT_CONFIG)
    policy = TrainingCallPolicy(records, k=DEFAULT_CONFIG.call_shrinkage_k)
    input_hashes = {
        str(year): hashlib.sha256(path.read_bytes()).hexdigest()
        for year, path in sorted(seasons.items())
        if year >= DEFAULT_CONFIG.first_season
    }
    snapshot_sha256 = hashlib.sha256(json.dumps(input_hashes, sort_keys=True).encode()).hexdigest()
    return model, policy, cutoff, snapshot_sha256


def _show_play(play: DrivePlay, seconds_remaining: int) -> None:
    """Print the sampled gain and salient outcome flags."""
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
    quarter = 1 if seconds_remaining > QUARTER_SECONDS else 2
    clock = seconds_remaining - QUARTER_SECONDS if quarter == 1 else seconds_remaining
    typer.echo(
        f"Play {play.index + 1}: {down_distance_label(play.state)} · {field_position_label(play.state.yardline_100)} · "
        f"{detail}, {outcome['yards_gained']:+} yd · Q{quarter} {clock // 60}:{clock % 60:02}"
    )


@app.command()
def matchup(  # ruff: ignore[complex-structure] -- one command owns the interactive terminal lifecycle.
    seed: Annotated[int, typer.Option(help="Explicit seed for reproducible simulation.")],
    source_dir: Annotated[
        Path, typer.Option(help="Directory containing local play_by_play_YEAR.parquet files.")
    ] = Path("data/raw/pbp"),
    training_cutoff: Annotated[int | None, typer.Option(help="Latest season admitted to model fitting.")] = None,
) -> None:
    """Call your offense against a computer opponent.

    Raises:
        typer.Exit: Local data is unavailable or a sampled call fails.
    """
    try:
        model, policy, cutoff, snapshot_sha256 = _training_data(source_dir, training_cutoff)
        session = MatchupSession(model, policy, seed=seed, k=model.config.outcome_shrinkage_k)
    except (OSError, SnapError, ValueError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(
        f"First-half matchup · seed {seed} · 30:00 total · training through {cutoff} · snapshot {snapshot_sha256[:12]}"
    )
    typer.echo(
        "After a score or a turnover without a known spot, the next possession starts at own 25; "
        "known turnover and failed fourth-down spots carry over."
    )
    shown_drives = 0
    shown_score = session.score
    while session.state is not None:
        state = session.state
        quarter_clock = state.seconds_remaining - QUARTER_SECONDS if state.quarter == 1 else state.seconds_remaining
        prompt = (
            f"Q{state.quarter} {quarter_clock // 60}:{quarter_clock % 60:02} · "
            f"Score {session.score[0]}-{session.score[1]} · {down_distance_label(state)} · "
            f"{field_position_label(state.yardline_100)} · Rush [r] / Dropback [d] / Quit [q]: "
        )
        try:
            answer = input(prompt).strip().lower()
        except EOFError:
            break
        if answer == "q":
            break
        if answer not in {"r", "rush", "d", "dropback"}:
            typer.echo("Choose r, d, or q.")
            continue
        try:
            play = session.step("rush" if answer in {"r", "rush"} else "dropback")
        except (DriveError, SnapError, ValueError) as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(1) from error
        _show_play(play, play.seconds_remaining_after or 0)
        for owner, drive_result in session.drives[shown_drives:]:
            if owner == "Opponent":
                typer.echo(f"Opponent plays · Score Manager {session.score[0]} · Opponent {session.score[1]}:")
                for opponent_play in drive_result.plays:
                    _show_play(opponent_play, _play_clock_after(opponent_play))
            typer.echo(f"{owner} possession ended: {drive_result.reason}.")
            shown_drives += 1
        if session.score != shown_score:
            typer.echo(f"Score: Manager {session.score[0]} · Opponent {session.score[1]}")
            shown_score = session.score
    result = session.finish()
    if result.complete:
        outcome = (
            "Tie"
            if result.manager_score == result.opponent_score
            else ("Manager wins" if result.manager_score > result.opponent_score else "Opponent wins")
        )
        typer.echo(f"Halftime: {outcome}. Manager {result.manager_score} · Opponent {result.opponent_score}.")
    else:
        typer.echo(
            f"Matchup incomplete: {result.reason}. Manager {result.manager_score} · Opponent {result.opponent_score}."
        )
    calls = [
        {"owner": owner, "calls": [play.call for play in drive_result.plays]} for owner, drive_result in result.drives
    ]
    typer.echo(
        f"Replay: training_cutoff={cutoff}, snapshot_sha256={snapshot_sha256}, "
        f"model_version={model.model_version}, seed={seed}, calls={json.dumps(calls)}"
    )


def _play_clock_after(play: DrivePlay) -> int:
    """Return the exact post-snap matchup clock for a recorded play."""
    if play.seconds_remaining_after is not None:
        return play.seconds_remaining_after
    next_state = play.result["transition"]["next_state"]
    if next_state is not None:
        return next_state["seconds_remaining"]
    remaining = max(0, play.state.seconds_remaining - snap_clock_runoff(play.call, play.result))
    if play.state.seconds_remaining > QUARTER_SECONDS and remaining < QUARTER_SECONDS:
        return QUARTER_SECONDS
    return remaining
