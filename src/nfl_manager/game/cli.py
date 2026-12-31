"""Interactive commands for headless game simulation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Annotated

import typer

from nfl_manager.data.play_config import DEFAULT_CONFIG
from nfl_manager.data.play_interfaces import PlayRecord, SnapError
from nfl_manager.data.snap.model import WholePlayOutcomeModel, load_play_records
from nfl_manager.data.snap.rules import TOUCHDOWN_POINTS
from nfl_manager.game.drive import DriveError, DrivePlay, DriveSession
from nfl_manager.game.labels import down_distance_label, field_position_label
from nfl_manager.game.matchup import MatchupSession, TrainingCallPolicy

app = typer.Typer(help="Play headless NFL drives", no_args_is_help=True)


def _training_data(
    source_dir: Path, training_cutoff: int | None
) -> tuple[WholePlayOutcomeModel, list[PlayRecord], int, str]:
    """Fit once from local seasons.

    Returns:
        The fitted model, admitted records, final season, and input snapshot hash.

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
    input_hashes = {
        str(year): hashlib.sha256(path.read_bytes()).hexdigest()
        for year, path in sorted(seasons.items())
        if year >= DEFAULT_CONFIG.first_season
    }
    snapshot_sha256 = hashlib.sha256(json.dumps(input_hashes, sort_keys=True).encode()).hexdigest()
    return model, records, cutoff, snapshot_sha256


def _show_play(play: DrivePlay) -> None:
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
    typer.echo(
        f"Play {play.index + 1}: {down_distance_label(play.state)} · {field_position_label(play.state.yardline_100)} · "
        f"{detail}, {outcome['yards_gained']:+} yd"
    )


@app.command()
def drive(  # ruff: ignore[complex-structure] -- terminal setup, input, and summary stay in one command boundary.
    seed: Annotated[int, typer.Option(help="Explicit seed for reproducible snap outcomes.")],
    source_dir: Annotated[
        Path, typer.Option(help="Directory containing local play_by_play_YEAR.parquet files.")
    ] = Path("data/raw/pbp"),
    training_cutoff: Annotated[int | None, typer.Option(help="Latest season admitted to model fitting.")] = None,
) -> None:
    """Play one untimed offensive drive from the offense's 25.

    Raises:
        typer.Exit: Local data is unavailable or a sampled call fails.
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
        typer.echo(f"Error: no local play data found in {source_dir} at the requested cutoff.", err=True)
        raise typer.Exit(1)
    cutoff = max(seasons)
    try:
        records = load_play_records(source_dir, first_year=DEFAULT_CONFIG.first_season, last_year=cutoff)
        model = WholePlayOutcomeModel.fit(records, config=DEFAULT_CONFIG)
    except (OSError, SnapError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from error
    input_hashes = {
        str(year): hashlib.sha256(path.read_bytes()).hexdigest()
        for year, path in sorted(seasons.items())
        if year >= DEFAULT_CONFIG.first_season
    }
    snapshot_sha256 = hashlib.sha256(json.dumps(input_hashes, sort_keys=True).encode()).hexdigest()
    session = DriveSession(model, seed=seed, k=model.config.outcome_shrinkage_k)
    typer.echo(f"Untimed drive · seed {seed} · training through {cutoff} · snapshot {snapshot_sha256[:12]}")
    while True:
        state = session.state
        if state is None:
            break
        prompt = (
            f"{down_distance_label(state)} · {field_position_label(state.yardline_100)} · "
            "Rush [r] / Dropback [d] / Quit [q]: "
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
        except (DriveError, SnapError) as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(1) from error
        _show_play(play)
    summary = session.finish()
    typer.echo("\nPlay log:")
    for play in summary.plays:
        _show_play(play)
    typer.echo(
        f"Drive {'complete' if summary.complete else 'incomplete'}: {summary.reason}; "
        f"net {summary.net_yards:+} yd; points offense {summary.offense_points}, "
        f"defense {summary.defense_points}."
    )
    typer.echo(
        f"Replay: training_cutoff={cutoff}, snapshot_sha256={snapshot_sha256}, "
        f"model_version={model.model_version}, seed={seed}, "
        f"calls={json.dumps([play.call for play in summary.plays])}"
    )


@app.command()
def matchup(  # ruff: ignore[complex-structure,too-many-locals] -- one command owns the interactive terminal lifecycle.
    seed: Annotated[int, typer.Option(help="Explicit seed for reproducible simulation.")],
    possessions_per_side: Annotated[
        int, typer.Option("--possessions-per-side", min=1, help="Equal untimed possessions for each offense.")
    ] = 2,
    source_dir: Annotated[
        Path, typer.Option(help="Directory containing local play_by_play_YEAR.parquet files.")
    ] = Path("data/raw/pbp"),
    training_cutoff: Annotated[int | None, typer.Option(help="Latest season admitted to model fitting.")] = None,
) -> None:
    """Play an untimed matchup against a training-only automated opponent.

    Raises:
        typer.Exit: Local data is unavailable or a sampled call fails.
    """
    try:
        model, records, cutoff, snapshot_sha256 = _training_data(source_dir, training_cutoff)
        policy = TrainingCallPolicy(records, k=DEFAULT_CONFIG.call_shrinkage_k)
        session = MatchupSession(
            model, policy, seed=seed, k=model.config.outcome_shrinkage_k, possessions_per_side=possessions_per_side
        )
    except (OSError, SnapError, ValueError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from error
    typer.echo(
        f"Untimed matchup · seed {seed} · {possessions_per_side} possessions per side · "
        f"training through {cutoff} · snapshot {snapshot_sha256[:12]}"
    )
    typer.echo(
        "After a score or a turnover without a known spot, the next possession starts at own 25; "
        "known turnover and failed fourth-down spots carry over."
    )
    shown_drives = 0
    shown_score = session.score
    while session.state is not None:
        state = session.state
        prompt = (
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
        _show_play(play)
        for owner, drive_result in session.drives[shown_drives:]:
            if owner == "Opponent":
                typer.echo("Opponent plays:")
                for opponent_play in drive_result.plays:
                    _show_play(opponent_play)
            typer.echo(f"{owner} possession ended: {drive_result.reason}.")
            shown_drives += 1
        if session.score != shown_score:
            typer.echo(f"Score: Manager {session.score[0]} · Opponent {session.score[1]}")
            shown_score = session.score
    result = session.finish()
    outcome = (
        "Tie"
        if result.manager_score == result.opponent_score
        else ("Manager wins" if result.manager_score > result.opponent_score else "Opponent wins")
    )
    status = "complete" if result.complete else f"incomplete: {result.reason}"
    typer.echo(f"Matchup {status}: {outcome}. Manager {result.manager_score} · Opponent {result.opponent_score}.")
    calls = [
        {"owner": owner, "calls": [play.call for play in drive_result.plays]} for owner, drive_result in result.drives
    ]
    typer.echo(
        f"Replay: training_cutoff={cutoff}, snapshot_sha256={snapshot_sha256}, "
        f"model_version={model.model_version}, seed={seed}, "
        f"possessions_per_side={possessions_per_side}, calls={json.dumps(calls)}"
    )
