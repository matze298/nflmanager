"""Schedule data CLI tests."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Never

from typer.testing import CliRunner

from nfl_manager import cli
from nfl_manager.data import cli as data_cli
from nfl_manager.data.schedules import download_schedules

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_validate_command_reads_pinned_snapshot_offline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The validation command reports a local pinned snapshot."""
    # GIVEN a local snapshot and a download function that must not run
    raw = (
        b"game_id,season,game_type,week,gameday,weekday,gametime,away_team,home_team,location\n"
        b"2017_01_A_B,2017,REG,1,2017-09-10,Sunday,13:00,A,B,Home\n"
    )
    snapshot = download_schedules(tmp_path, fetcher=lambda _url: (raw, {}))

    def fail_if_called(_data_dir: Path) -> Never:
        raise AssertionError

    monkeypatch.setattr(data_cli, "download_schedules", fail_if_called)
    # WHEN validating the known local digest
    result = CliRunner().invoke(
        cli.app,
        [
            "data",
            "validate",
            "--snapshot",
            snapshot.sha256,
            "--seasons",
            "2017",
            "--data-dir",
            str(tmp_path),
        ],
    )
    # THEN the command reports the pinned digest and schedule
    assert result.exit_code == 0, result.output
    output = json.loads(result.stdout)
    assert output["snapshot_sha256"] == snapshot.sha256
    assert output["summaries"][0]["regular_season_games"] == 1


def test_version_option_prints_installed_version(monkeypatch: pytest.MonkeyPatch) -> None:
    """The root CLI prints package version information."""
    # GIVEN an installed package version
    monkeypatch.setattr(cli, "version", lambda _name: "0.1.0")
    # WHEN requesting the version
    result = CliRunner().invoke(cli.app, ["--version"])
    # THEN the version is printed without an error
    assert result.exit_code == 0
    assert result.stdout.strip() == "nflmanager 0.1.0"
