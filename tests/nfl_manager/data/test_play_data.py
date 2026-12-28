"""Tests for the historical play-by-play audit."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, cast

import duckdb
import pytest

from nfl_manager.data import play_data
from nfl_manager.data.play_data import PlayDataError, audit_directory, download_pbp, reconcile_season

if TYPE_CHECKING:
    from pathlib import Path

EXPECTED_ELIGIBLE_PLAYS = 3
EXPECTED_ELIGIBLE_DROPBACKS = 2
EXPECTED_PASS_ATTEMPT_FLAGS = 3
EXPECTED_RUSH_ATTEMPT_FLAGS = 2
EXPECTED_LATERAL_RUSHING_YARDS = 2


def _play_file(path: Path, year: int, *, duplicate: bool = False) -> Path:
    connection = duckdb.connect()
    connection.execute(
        """CREATE TABLE plays (
           game_id VARCHAR, play_id INTEGER, season INTEGER, season_type VARCHAR,
           posteam VARCHAR, defteam VARCHAR, qtr INTEGER, down INTEGER, ydstogo INTEGER,
           yardline_100 DOUBLE, game_seconds_remaining DOUBLE, score_differential INTEGER,
           qb_dropback INTEGER, rush_attempt INTEGER, no_play INTEGER, penalty INTEGER,
           play_deleted INTEGER, qb_spike INTEGER, qb_kneel INTEGER, yards_gained DOUBLE,
           interception INTEGER, fumble_lost INTEGER, touchdown INTEGER, play_type VARCHAR,
           pass_attempt INTEGER, sack INTEGER, two_point_attempt INTEGER,
           rushing_yards DOUBLE, lateral_rushing_yards DOUBLE, complete_pass INTEGER,
           passing_yards DOUBLE
        )"""
    )
    connection.executemany(
        "INSERT INTO plays VALUES ("
        "?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?"
        ")",
        [
            (
                "game",
                1,
                year,
                "REG",
                "A",
                "B",
                1,
                1,
                10,
                70,
                800,
                0,
                1,
                0,
                0,
                0,
                0,
                0,
                0,
                8,
                0,
                0,
                0,
                "pass",
                1,
                0,
                0,
                None,
                None,
                1,
                0,
            ),
            (
                "game",
                2,
                year,
                "REG",
                "A",
                "B",
                1,
                2,
                2,
                62,
                760,
                0,
                0,
                1,
                0,
                0,
                0,
                0,
                0,
                4,
                0,
                0,
                0,
                "run",
                0,
                0,
                0,
                4,
                2,
                0,
                0,
            ),
            (
                "game",
                3,
                year,
                "REG",
                "A",
                "B",
                1,
                3,
                5,
                58,
                720,
                0,
                0,
                0,
                1,
                1,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                "no_play",
                0,
                0,
                0,
                0,
                0,
                0,
                0,
            ),
            (
                "game",
                4,
                year,
                "REG",
                "A",
                "B",
                1,
                1,
                10,
                70,
                700,
                0,
                1,
                0,
                0,
                0,
                0,
                0,
                0,
                -7,
                0,
                0,
                0,
                "pass",
                1,
                1,
                0,
                0,
                0,
                0,
                0,
            ),
            (
                "game",
                5,
                year,
                "REG",
                "A",
                "B",
                4,
                0,
                0,
                1,
                20,
                0,
                1,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                "pass",
                1,
                0,
                1,
                None,
                None,
                0,
                0,
            ),
            (
                "game",
                6,
                year,
                "REG",
                "A",
                "B",
                4,
                0,
                0,
                1,
                10,
                0,
                0,
                1,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                0,
                "run",
                0,
                0,
                1,
                None,
                None,
                0,
                0,
            ),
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
    # GIVEN two dropbacks, one designed run and one penalized dropback
    # WHEN auditing the season file
    report = audit_directory(tmp_path, (2017,))
    # THEN only the clean regulation calls enter the first model
    totals = cast("dict[str, int]", report["totals"])
    seasons = cast("list[dict[str, object]]", report["seasons"])
    assert totals["eligible_scrimmage_plays"] == EXPECTED_ELIGIBLE_PLAYS
    assert totals["eligible_dropbacks"] == EXPECTED_ELIGIBLE_DROPBACKS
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


def test_reconciliation_adjusts_sacks_two_point_plays_and_laterals(tmp_path: Path) -> None:
    """Align PBP counting fields with weekly official statistic definitions."""
    source = _play_file(tmp_path / "play_by_play_2017.parquet", 2017)
    stats_path = tmp_path / "weekly_stats.parquet"
    connection = duckdb.connect()
    connection.execute(
        """CREATE TABLE stats (
           season INTEGER, season_type VARCHAR, completions INTEGER, attempts INTEGER,
           passing_yards INTEGER, passing_interceptions INTEGER, sacks_suffered INTEGER,
           carries INTEGER, rushing_yards INTEGER
        )"""
    )
    connection.execute("INSERT INTO stats VALUES (2017, 'REG', 1, 1, 0, 0, 1, 1, 6)")
    connection.execute(f"COPY stats TO '{stats_path}' (FORMAT PARQUET)")
    connection.close()

    # GIVEN PBP flags include a sack and two-point plays, plus a lateral yard gain
    # WHEN comparing PBP with weekly player statistics
    report = reconcile_season(source, stats_path, 2017)
    # THEN adjusted attempts, carries and rushing yards match the official totals
    audit = cast("dict[str, dict[str, int]]", report)
    assert audit["pass_attempts"]["play_by_play_flags"] == EXPECTED_PASS_ATTEMPT_FLAGS
    assert audit["pass_attempts"]["sacks_in_flags"] == 1
    assert audit["pass_attempts"]["two_point_attempts"] == 1
    assert audit["pass_attempts"]["adjusted_play_by_play"] == 1
    assert audit["pass_attempts"]["difference"] == 0
    assert audit["rush_attempts"]["play_by_play_flags"] == EXPECTED_RUSH_ATTEMPT_FLAGS
    assert audit["rush_attempts"]["two_point_attempts"] == 1
    assert audit["rush_attempts"]["difference"] == 0
    assert audit["rushing_yards"]["lateral_rushing_yards"] == EXPECTED_LATERAL_RUSHING_YARDS
    assert audit["rushing_yards"]["difference"] == 0


def test_download_pbp_defaults_to_and_records_current_season(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The download range includes the current NFL season and records its hash."""
    # GIVEN a valid current-season Parquet response from the nflverse release
    season = 2026
    source = _play_file(tmp_path / "source.parquet", season)
    raw = source.read_bytes()
    monkeypatch.setattr(play_data, "_current_season", lambda: season)
    requested_urls: list[str] = []

    def fetch(url: str) -> bytes:
        requested_urls.append(url)
        return raw

    # WHEN downloading the current season with no explicit end year
    destination = tmp_path / "data" / "pbp"
    result = download_pbp(destination, first_year=season, fetcher=fetch)

    # THEN the season file and provenance manifest include the current year
    assert requested_urls == [play_data.PBP_RELEASE_URL.format(year=season)]
    assert result["last_year"] == season
    assert (destination / f"play_by_play_{season}.parquet").read_bytes() == raw
    manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
    files = cast("list[dict[str, object]]", manifest["files"])
    assert files[0]["season"] == season
    assert files[0]["sha256"] == hashlib.sha256(raw).hexdigest()
