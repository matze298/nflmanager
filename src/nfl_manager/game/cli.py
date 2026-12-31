"""Interactive commands for headless game simulation."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Annotated

import typer

from nfl_manager.data.play_config import DEFAULT_CONFIG
from nfl_manager.data.play_interfaces import SnapError, SnapState
from nfl_manager.data.snap.model import WholePlayOutcomeModel, load_play_records
from nfl_manager.data.snap.rules import GOAL_LINE, TOUCHDOWN_POINTS
from nfl_manager.game.drive import DriveError, DrivePlay, DriveSession

app = typer.Typer(help="Play headless NFL drives", no_args_is_help=True)


def _spot_label(yardline_100: int) -> str:
    """Format offense-relative field position for a prompt.

    Returns:
        A human-readable field location.
    """
    if yardline_100 == DEFAULT_CONFIG.field_midfield:
        return "midfield"
    side = "own" if yardline_100 > DEFAULT_CONFIG.field_midfield else "opponent"
    spot = GOAL_LINE - yardline_100 if side == "own" else yardline_100
    return f"{side} {spot}"


def _distance_label(state: SnapState) -> str:
    """Format down and distance, including goal-to-go situations.

    Returns:
        The user-facing down and distance.
    """
    ordinal = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}[state.down]
    if state.yards_to_go >= state.yardline_100:
        return f"{ordinal} & goal"
    return f"{ordinal} & {state.yards_to_go}"


def _show_play(play: DrivePlay) -> None:
    """Print the sampled gain and salient outcome flags."""
    outcome = play.result["outcome"]
    detail = play.call.capitalize()
    if outcome["complete_pass"]:
        detail += ", complete"
    elif play.call == "dropback" and not outcome["sack"] and not outcome["interception"]:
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
    typer.echo(f"Play {play.index + 1}: {detail}, {outcome['yards_gained']:+} yd")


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
        prompt = f"{_distance_label(state)} · {_spot_label(state.yardline_100)} · Rush [r] / Dropback [d] / Quit [q]: "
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
