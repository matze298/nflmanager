"""Command-line entry point for NFL Manager."""

from __future__ import annotations

import argparse
import json
import sys
from importlib.metadata import version
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

from nfl_manager.data.schedules import (
    ScheduleError,
    download_schedules,
    list_snapshots,
    read_snapshot,
    validate_seasons,
    write_fixtures,
)


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line parser.

    Returns:
        The configured parser.
    """
    parser = argparse.ArgumentParser(prog="nflmanager", description="NFL Manager simulation tools")
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('nfl-manager')}")
    commands = parser.add_subparsers(dest="command")

    data_parser = commands.add_parser("data", help="Download and inspect historical NFL data")
    data_commands = data_parser.add_subparsers(dest="data_command", required=True)

    download_parser = data_commands.add_parser("download", help="Download a schedule snapshot")
    download_parser.add_argument("--seasons", type=int, nargs="+", required=True)
    download_parser.add_argument("--data-dir", type=Path, default=Path("data"))

    validate_parser = data_commands.add_parser("validate", help="Validate a pinned schedule snapshot")
    validate_parser.add_argument("--snapshot", required=True)
    validate_parser.add_argument("--seasons", type=int, nargs="+", required=True)
    validate_parser.add_argument("--data-dir", type=Path, default=Path("data"))

    status_parser = data_commands.add_parser("status", help="List locally cached schedule snapshots")
    status_parser.add_argument("--data-dir", type=Path, default=Path("data"))
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    """Run the command-line application."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        _dispatch(parser, args)
    except (OSError, ScheduleError) as error:
        parser.error(str(error))


def _dispatch(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Run the selected command."""
    if args.command == "data" and args.data_command == "download":
        _download(args.data_dir, args.seasons)
    elif args.command == "data" and args.data_command == "validate":
        _validate(args.data_dir, args.snapshot, args.seasons)
    elif args.command == "data" and args.data_command == "status":
        _status(args.data_dir)
    else:
        parser.print_help()


def _download(data_dir: Path, seasons: list[int]) -> None:
    """Download, validate, and project selected schedule seasons."""
    snapshot = download_schedules(data_dir)
    _, rows = read_snapshot(data_dir, snapshot.sha256)
    summaries = validate_seasons(rows, seasons)
    projections = {
        str(season): str(write_fixtures(data_dir, snapshot.sha256, season, rows)) for season in dict.fromkeys(seasons)
    }
    output = json.dumps(
        {
            "snapshot_sha256": snapshot.sha256,
            "manifest": str(snapshot.manifest_path),
            "summaries": summaries,
            "fixtures": projections,
        },
        indent=2,
        sort_keys=True,
    )
    sys.stdout.write(f"{output}\n")


def _validate(data_dir: Path, digest: str, seasons: list[int]) -> None:
    """Validate a pinned snapshot and regenerate selected fixture projections."""
    snapshot, rows = read_snapshot(data_dir, digest)
    summaries = validate_seasons(rows, seasons)
    projections = {
        str(season): str(write_fixtures(data_dir, digest, season, rows)) for season in dict.fromkeys(seasons)
    }
    output = json.dumps(
        {
            "snapshot_sha256": snapshot.sha256,
            "summaries": summaries,
            "fixtures": projections,
        },
        indent=2,
    )
    sys.stdout.write(f"{output}\n")


def _status(data_dir: Path) -> None:
    """Print verified local schedule manifests."""
    output = json.dumps(list_snapshots(data_dir), indent=2, sort_keys=True)
    sys.stdout.write(f"{output}\n")


if __name__ == "__main__":
    main()
