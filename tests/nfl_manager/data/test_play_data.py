"""Tests for the historical play-by-play audit."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import duckdb
import pytest

from nfl_manager.data.play_data import PlayDataError, audit_directory

if TYPE_CHECKING:
    from pathlib import Path

EXPECTED_ELIGIBLE_PLAYS = 2


def _play_file(path: Path, year: int, *, duplicate: bool = False) -> Path:
    connection = duckdb.connect()
    connection.execute(
        """CREATE TABLE plays (
           game_id VARCHAR, play_id INTEGER, season INTEGER, season_type VARCHAR,
           posteam VARCHAR, defteam VARCHAR, qtr INTEGER, down INTEGER, ydstogo INTEGER,
           yardline_100 DOUBLE, game_seconds_remaining DOUBLE, score_differential INTEGER,
           qb_dropback INTEGER, rush_attempt INTEGER, no_play INTEGER, penalty INTEGER,
           play_deleted INTEGER, qb_spike INTEGER, qb_kneel INTEGER, yards_gained DOUBLE,
           interception INTEGER, fumble_lost INTEGER, touchdown INTEGER, play_type VARCHAR
        )"""
    )
    connection.executemany(
        "INSERT INTO plays VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("game", 1, year, "REG", "A", "B", 1, 1, 10, 70, 800, 0, 1, 0, 0, 0, 0, 0, 0, 8, 0, 0, 0, "pass"),
            ("game", 2, year, "REG", "A", "B", 1, 2, 2, 62, 760, 0, 0, 1, 0, 0, 0, 0, 0, 4, 0, 0, 0, "run"),
            ("game", 3, year, "REG", "A", "B", 1, 3, 5, 58, 720, 0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 0, 0, "no_play"),
        ],
    )
    if duplicate:
        connection.execute("INSERT INTO plays SELECT * FROM plays WHERE play_id = 1")
    connection.execute(f"COPY plays TO '{path}' (FORMAT PARQUET)")
    connection.close()
    return path


def test_audit_counts_dropbacks_runs_and_exclusions(tmp_path: Path) -> None:
    """The audit separates model calls and excludes penalty plays."""
    source = _play_file(tmp_path / "play_by_play_2017.parquet", 2017)
    # GIVEN one dropback, one designed run and one penalized dropback
    # WHEN auditing the season file
    report = audit_directory(tmp_path, (2017,))
    # THEN only the clean regulation calls enter the first model
    totals = cast("dict[str, int]", report["totals"])
    seasons = cast("list[dict[str, object]]", report["seasons"])
    assert totals["eligible_scrimmage_plays"] == EXPECTED_ELIGIBLE_PLAYS
    assert totals["eligible_dropbacks"] == 1
    assert totals["eligible_designed_runs"] == 1
    assert seasons[0]["source_sha256"]
    assert source.is_file()


def test_duplicate_game_play_keys_fail(tmp_path: Path) -> None:
    """Reject duplicated play keys before modeling."""
    _play_file(tmp_path / "play_by_play_2017.parquet", 2017, duplicate=True)
    # GIVEN duplicate game and play IDs
    # WHEN the source is audited
    # THEN the duplicate key is reported
    with pytest.raises(PlayDataError, match="duplicate game/play keys"):
        audit_directory(tmp_path, (2017,))
