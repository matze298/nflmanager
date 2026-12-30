"""Typer commands for schedule data."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from nfl_manager.data.cap_ledger import CapLedgerError, replay_file
from nfl_manager.data.club_cap import ClubCapError, reconcile_file
from nfl_manager.data.play_config import DEFAULT_CONFIG
from nfl_manager.data.play_data import PlayDataError, download_pbp, write_audit
from nfl_manager.data.play_interfaces import SnapError, SnapState
from nfl_manager.data.play_model import PlayModelError, evaluate
from nfl_manager.data.qb_forecast import QbForecastError, write_forecast
from nfl_manager.data.rosters import RosterError, download_roster, validate_manifest
from nfl_manager.data.schedules import (
    ScheduleError,
    download_schedules,
    list_snapshots,
    read_snapshot,
    validate_seasons,
    write_fixtures,
)
from nfl_manager.data.snap.model import evaluate_snap_outcomes, load_play_records, sample_snap
from nfl_manager.data.snap.replay import write_replay_report
from nfl_manager.data.timeline import TimelineError, replay_timeline

app = typer.Typer(help="Download and inspect historical NFL data", no_args_is_help=True)


def _report_error(
    error: (
        OSError
        | ScheduleError
        | RosterError
        | TimelineError
        | CapLedgerError
        | ClubCapError
        | QbForecastError
        | PlayDataError
        | PlayModelError
        | SnapError
    ),
) -> NoReturn:
    """Print a command error and exit with a failure status.

    Raises:
        typer.Exit: The command failed.
    """
    typer.echo(f"Error: {error}", err=True)
    raise typer.Exit(1) from error


@app.command()
def download(
    seasons: Annotated[list[int], typer.Option(help="Regular seasons to validate and project.")],
    data_dir: Annotated[Path, typer.Option(help="Local data directory.")] = Path("data"),
) -> None:
    """Download, validate, and project selected schedule seasons."""
    try:
        snapshot = download_schedules(data_dir)
        _, rows = read_snapshot(data_dir, snapshot.sha256)
        summaries = validate_seasons(rows, seasons)
        projections = {
            str(season): str(write_fixtures(data_dir, snapshot.sha256, season, rows))
            for season in dict.fromkeys(seasons)
        }
    except (OSError, ScheduleError) as error:
        _report_error(error)
    typer.echo(
        json.dumps(
            {
                "snapshot_sha256": snapshot.sha256,
                "manifest": str(snapshot.manifest_path),
                "summaries": summaries,
                "fixtures": projections,
            },
            indent=2,
            sort_keys=True,
        )
    )


@app.command()
def validate(
    snapshot: Annotated[str, typer.Option(help="SHA-256 digest of a local snapshot.")],
    seasons: Annotated[list[int], typer.Option(help="Regular seasons to validate and project.")],
    data_dir: Annotated[Path, typer.Option(help="Local data directory.")] = Path("data"),
) -> None:
    """Validate a pinned snapshot and regenerate selected fixture projections."""
    try:
        stored_snapshot, rows = read_snapshot(data_dir, snapshot)
        summaries = validate_seasons(rows, seasons)
        projections = {
            str(season): str(write_fixtures(data_dir, snapshot, season, rows)) for season in dict.fromkeys(seasons)
        }
    except (OSError, ScheduleError) as error:
        _report_error(error)
    typer.echo(
        json.dumps(
            {
                "snapshot_sha256": stored_snapshot.sha256,
                "summaries": summaries,
                "fixtures": projections,
            },
            indent=2,
        )
    )


@app.command()
def status(
    data_dir: Annotated[Path, typer.Option(help="Local data directory.")] = Path("data"),
) -> None:
    """Print verified local schedule manifests."""
    try:
        snapshots = list_snapshots(data_dir)
    except OSError as error:
        _report_error(error)
    typer.echo(json.dumps(snapshots, indent=2, sort_keys=True))


rosters_app = typer.Typer(help="Download and validate weekly roster snapshots", no_args_is_help=True)


@rosters_app.command("download")
def rosters_download(
    season: Annotated[int, typer.Option(help="Supported season, 2018 or 2026.")],
    data_dir: Annotated[Path, typer.Option(help="Local data directory.")] = Path("data"),
) -> None:
    """Download pinned player and roster sources and project Week 1."""
    try:
        result = download_roster(data_dir, season)
    except (OSError, RosterError) as error:
        _report_error(error)
    typer.echo(json.dumps(result, indent=2, sort_keys=True))


@rosters_app.command("validate")
def rosters_validate(
    manifest: Annotated[Path, typer.Option(help="Path to a local roster manifest.")],
) -> None:
    """Verify cached source bytes and regenerate the Week 1 projection."""
    try:
        result = validate_manifest(manifest)
    except (OSError, RosterError) as error:
        _report_error(error)
    typer.echo(json.dumps(result, indent=2, sort_keys=True))


app.add_typer(rosters_app, name="rosters")


@app.command("timeline")
def timeline(
    evidence: Annotated[Path, typer.Option(help="Local roster evidence JSON.")],
    cutoff: Annotated[str, typer.Option(help="ISO timestamp with timezone.")],
) -> None:
    """Replay dated roster evidence through a historical cutoff."""
    try:
        result = replay_timeline(evidence, datetime.fromisoformat(cutoff))
    except (OSError, TimelineError) as error:
        _report_error(error)
    except ValueError as error:
        _report_error(TimelineError(str(error)))
    typer.echo(json.dumps(result, indent=2, sort_keys=True))


@app.command("cap-ledger")
def cap_ledger(
    evidence: Annotated[Path, typer.Option(help="Local signing bonus and trade evidence JSON.")],
    cutoff: Annotated[str, typer.Option(help="UTC cutoff timestamp with timezone.")],
) -> None:
    """Replay signing bonus charges through a dated trade cutoff."""
    try:
        result = replay_file(evidence, cutoff)
    except (OSError, CapLedgerError) as error:
        _report_error(error)
    typer.echo(json.dumps(result, indent=2, sort_keys=True))


@app.command("cap-report")
def cap_report(
    evidence: Annotated[Path, typer.Option(help="Local dated club cap evidence JSON.")],
    cutoff: Annotated[str, typer.Option(help="UTC cutoff timestamp with timezone.")],
) -> None:
    """Reconcile a dated club ledger and report room when evidence is complete."""
    try:
        result = reconcile_file(evidence, cutoff)
    except (OSError, ClubCapError) as error:
        _report_error(error)
    typer.echo(json.dumps(result, indent=2, sort_keys=True))


@app.command("qb-forecast")
def qb_forecast(
    source: Annotated[Path, typer.Option(help="Local weekly QB stats Parquet file.")],
    output: Annotated[Path, typer.Option(help="Output JSON report path.")],
) -> None:
    """Audit QB stats and emit returning passer baseline forecasts."""
    try:
        result = write_forecast(source, output)
    except (OSError, QbForecastError) as error:
        _report_error(error)
    typer.echo(json.dumps(result, indent=2, sort_keys=True))


@app.command("pbp-audit")
def pbp_audit(
    source_dir: Annotated[Path, typer.Option(help="Directory containing pinned play_by_play_YEAR.parquet files.")],
    output: Annotated[Path, typer.Option(help="Output JSON audit path.")],
    stats_source: Annotated[
        Path,
        typer.Option(help="Optional weekly player stats Parquet for totals comparison."),
    ] = Path("data/raw/stats_player_reg.parquet"),
) -> None:
    """Audit local play-by-play files and count first-model plays."""
    try:
        result = write_audit(source_dir, output, stats_source=stats_source if stats_source.is_file() else None)
    except (OSError, PlayDataError) as error:
        _report_error(error)
    typer.echo(
        json.dumps(
            {"output": str(output), "totals": result["totals"], "missing_years": result["missing_years"]},
            indent=2,
        )
    )


@app.command("pbp-download")
def pbp_download(
    source_dir: Annotated[Path, typer.Option(help="Destination for season Parquet files and the download manifest.")],
    first_year: Annotated[int, typer.Option(help="First season to download, starting with 1999.")] = 1999,
    last_year: Annotated[
        int | None,
        typer.Option(help="Last season to download. Defaults to the current season."),
    ] = None,
) -> None:
    """Download and validate every nflverse play-by-play season in the range."""
    try:
        result = download_pbp(source_dir, first_year=first_year, last_year=last_year)
    except (OSError, PlayDataError) as error:
        _report_error(error)
    typer.echo(json.dumps(result, indent=2, sort_keys=True))


@app.command("play-model-evaluate")
def play_model_evaluate(
    source_dir: Annotated[Path, typer.Option(help="Directory containing play_by_play_YEAR.parquet files.")],
    output: Annotated[Path, typer.Option(help="Output JSON evaluation report path.")],
    first_year: Annotated[int, typer.Option(help="First training season.")] = DEFAULT_CONFIG.first_season,
    last_year: Annotated[
        int | None, typer.Option(help="Last evaluation season. Defaults to the current season.")
    ] = None,
) -> None:
    """Select shrinkage on validation data and report rolling scores with paired game intervals."""
    try:
        result = evaluate(source_dir, output, first_year=first_year, last_year=last_year)
    except (OSError, PlayModelError) as error:
        _report_error(error)
    typer.echo(json.dumps({"output": str(output), "evaluation_years": len(result["evaluation_years"])}, indent=2))


@app.command("snap-evaluate")
def snap_evaluate(
    source_dir: Annotated[Path, typer.Option(help="Directory containing local play_by_play_YEAR.parquet files.")],
    output: Annotated[Path, typer.Option(help="Output JSON outcome evaluation path.")],
    first_year: Annotated[
        int, typer.Option(help="First training year; the validation protocol starts in 1999.")
    ] = DEFAULT_CONFIG.first_season,
    last_year: Annotated[int, typer.Option(help="Last season to score; the 2026 snapshot is provisional.")] = 2026,
) -> None:
    """Tune full-play outcome shrinkage on 2016-2017 and score 2018 onward."""
    try:
        result = evaluate_snap_outcomes(
            source_dir,
            output,
            first_year=first_year,
            last_year=last_year,
        )
    except (OSError, SnapError) as error:
        _report_error(error)
    typer.echo(json.dumps({"output": str(output), "selected_outcome_k": result["selected_outcome_k"]}, indent=2))


@app.command("snap-replay")
def snap_replay(
    source_dir: Annotated[Path, typer.Option(help="Directory containing local play_by_play_YEAR.parquet files.")],
    output: Annotated[Path, typer.Option(help="Output JSON transition replay report path.")],
    first_year: Annotated[int, typer.Option(help="First season to replay.")] = DEFAULT_CONFIG.first_season,
    last_year: Annotated[int, typer.Option(help="Last season to replay.")] = 2026,
) -> None:
    """Validate supported rule transitions against adjacent historical PBP rows."""
    try:
        result = write_replay_report(source_dir, output, first_year=first_year, last_year=last_year)
    except (OSError, SnapError) as error:
        _report_error(error)
    typer.echo(json.dumps({"output": str(output), "counts": result["counts"]}, indent=2, sort_keys=True))


@app.command("snap")
def snap(  # ruff: ignore[too-many-parameters, too-many-positional-parameters] -- each field is a direct command input.
    source_dir: Annotated[Path, typer.Option(help="Directory containing local play_by_play_YEAR.parquet files.")],
    call: Annotated[str, typer.Option(help="Chosen play call: rush or dropback.")],
    down: Annotated[int, typer.Option(help="Pre-snap down, 1 through 4.")],
    yards_to_go: Annotated[int, typer.Option(help="Pre-snap distance to the line to gain.")],
    yardline_100: Annotated[int, typer.Option(help="Pre-snap yards to the opponent goal line.")],
    quarter: Annotated[int, typer.Option(help="Regulation quarter, 1 through 4.")],
    seconds_remaining: Annotated[int, typer.Option(help="Seconds remaining in the half.")],
    score_differential: Annotated[int, typer.Option(help="Offense score minus defense score.")],
    seed: Annotated[int, typer.Option(help="Explicit deterministic sampling seed.")],
    shrinkage_k: Annotated[int, typer.Option(help="Outcome shrinkage selected by snap-evaluate.")],
    first_year: Annotated[int, typer.Option(help="First local training season.")] = 1999,
    last_year: Annotated[int, typer.Option(help="Last local training season.")] = 2026,
) -> None:
    """Sample one supported whole-play outcome and apply the basic snap transition."""
    try:
        records = load_play_records(source_dir, first_year=first_year, last_year=last_year)
        result = sample_snap(
            records,
            SnapState(down, yards_to_go, yardline_100, quarter, seconds_remaining, score_differential),
            call=call,
            seed=seed,
            k=shrinkage_k,
        )
    except (OSError, SnapError) as error:
        _report_error(error)
    typer.echo(json.dumps(result, indent=2, sort_keys=True))
