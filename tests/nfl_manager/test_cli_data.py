"""Schedule data CLI tests."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Never

from nfl_manager import cli
from nfl_manager.data.schedules import download_schedules

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_validate_command_reads_pinned_snapshot_offline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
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

    monkeypatch.setattr(cli, "download_schedules", fail_if_called)
    monkeypatch.setattr(cli, "version", lambda _name: "0.1.0")
    # WHEN validating the known local digest
    cli.main(
        [
            "data",
            "validate",
            "--snapshot",
            snapshot.sha256,
            "--seasons",
            "2017",
            "--data-dir",
            str(tmp_path),
        ]
    )
    # THEN the command reports the pinned digest and schedule
    result = json.loads(capsys.readouterr().out)
    assert result["snapshot_sha256"] == snapshot.sha256
    assert result["summaries"][0]["regular_season_games"] == 1
