"""Tests for historical adjacent-row snap transition replay."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import duckdb

from nfl_manager.data.snap.replay import replay_transitions

EXPECTED_COMPARED = 4
EXPECTED_MATCHED = 2
EXPECTED_DISAGREEMENTS = 2
EXPECTED_SOURCE_ROWS = 7
ONE_INTERRUPTING_ROW = 1

if TYPE_CHECKING:
    from pathlib import Path


def _write_pbp(path: Path) -> None:
    connection = duckdb.connect()
    connection.execute(
        """CREATE TABLE plays (
           season INTEGER, game_id VARCHAR, play_id INTEGER, season_type VARCHAR,
           qtr INTEGER, down INTEGER, ydstogo INTEGER, yardline_100 INTEGER,
           half_seconds_remaining INTEGER, score_differential INTEGER,
           posteam VARCHAR, defteam VARCHAR, yards_gained INTEGER,
           interception INTEGER, fumble_lost INTEGER, touchdown INTEGER, safety INTEGER,
           penalty INTEGER, play_deleted INTEGER, play_type VARCHAR, qb_spike INTEGER,
           qb_kneel INTEGER, qb_dropback INTEGER, rush_attempt INTEGER, qb_scramble INTEGER
        )"""
    )
    connection.executemany(
        "INSERT INTO plays VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (2018, "g", 1, "REG", 1, 1, 3, 50, 900, 0, "A", "B", 4, 0, 0, 0, 0, 0, 0, "run", 0, 0, 0, 1, 0),
            (2018, "g", 2, "REG", 1, 1, 10, 46, 850, 0, "A", "B", 0, 0, 0, 0, 0, 0, 0, "run", 0, 0, 0, 1, 0),
            (2018, "g", 3, "REG", 1, 2, 10, 46, 800, 0, "A", "B", 2, 0, 0, 0, 0, 0, 0, "run", 0, 0, 0, 1, 0),
            (
                2018,
                "g",
                4,
                "REG",
                1,
                None,
                None,
                None,
                780,
                0,
                None,
                None,
                None,
                0,
                0,
                0,
                0,
                0,
                0,
                "timeout",
                0,
                0,
                0,
                0,
                0,
            ),
            (2018, "g", 5, "REG", 1, 3, 8, 48, 700, 0, "A", "B", 0, 0, 0, 0, 0, 0, 0, "run", 0, 0, 0, 1, 0),
            (2018, "g", 6, "REG", 1, 3, 8, 48, 650, 0, "A", "B", 2, 0, 0, 0, 0, 0, 0, "run", 0, 0, 1, 1, 1),
            (2018, "g", 7, "REG", 1, 1, 10, 46, 600, 0, "A", "B", 0, 0, 0, 0, 0, 0, 0, "pass", 0, 0, 1, 0, 0),
        ],
    )
    connection.execute("COPY plays TO ? (FORMAT PARQUET)", [str(path)])
    connection.close()


def test_replay_compares_only_immediate_clean_next_snap_and_records_hash(tmp_path: Path) -> None:
    """The replay verifies adjacent states without skipping an intervening timeout."""
    # GIVEN consecutive supported plays and a timeout between two later plays
    source = tmp_path / "play_by_play_2018.parquet"
    _write_pbp(source)

    # WHEN transition validation runs for the local season
    report = replay_transitions(tmp_path, first_year=2018, last_year=2018)

    # THEN only the immediate clean successor is compared and source bytes are pinned
    assert report["counts"]["compared"] == EXPECTED_COMPARED
    assert report["counts"]["matched"] == EXPECTED_MATCHED
    assert report["counts"]["disagreed"] == EXPECTED_DISAGREEMENTS
    assert report["counts"]["intervening_row"] == ONE_INTERRUPTING_ROW
    assert report["disagreement_count"] == EXPECTED_DISAGREEMENTS
    assert report["source_files"][0]["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert report["source_rows"] == EXPECTED_SOURCE_ROWS
    assert report["exclusion_counts"] == {
        "non_regular_season": 0,
        "overtime_or_non_regulation": 0,
        "penalty_deleted_no_play_spike_or_kneel": 0,
        "missing_or_invalid_snap_state": 1,
        "not_supported_rush_or_dropback": 1,
    }
