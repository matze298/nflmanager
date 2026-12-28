"""Tests for historical play model evaluation."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import duckdb

from nfl_manager.data.play_model import evaluate

if TYPE_CHECKING:
    from pathlib import Path

FIRST_YEAR = 2010
LAST_TRAINING_YEAR = 2017
TEST_YEAR = 2018


def _play_file(path: Path, year: int, call: str) -> None:
    connection = duckdb.connect()
    connection.execute(
        """CREATE TABLE plays (
           season INTEGER, season_type VARCHAR, game_id VARCHAR, play_id INTEGER,
           down INTEGER, ydstogo INTEGER, yardline_100 INTEGER, qtr INTEGER,
           half_seconds_remaining DOUBLE, score_differential INTEGER, posteam VARCHAR,
           qb_dropback INTEGER, yards_gained DOUBLE, sack INTEGER, interception INTEGER,
           fumble_lost INTEGER, touchdown INTEGER, game_seconds_remaining DOUBLE,
           play_type VARCHAR, penalty INTEGER, play_deleted INTEGER, qb_spike INTEGER,
           qb_kneel INTEGER, rush_attempt INTEGER
        )"""
    )
    is_pass = int(call == "dropback")
    connection.execute(
        "INSERT INTO plays VALUES (?, 'REG', 'game', 1, 1, 10, 70, 1, 800, 0, 'A', ?, 5, "
        "0, 0, 0, 0, 800, ?, 0, 0, 0, 0, ?)",
        [year, is_pass, "pass" if is_pass else "run", 1 - is_pass],
    )
    connection.execute("COPY plays TO ? (FORMAT PARQUET)", [str(path)])
    connection.close()


def test_evaluate_writes_rolling_season_report(tmp_path: Path) -> None:
    """The evaluator scores each held-out season and writes its JSON report."""
    # GIVEN one observed call in the training season and one in the evaluation season
    source_dir = tmp_path / "pbp"
    source_dir.mkdir()
    for year in range(FIRST_YEAR, TEST_YEAR + 1):
        call = "dropback" if year <= LAST_TRAINING_YEAR else "rush"
        _play_file(source_dir / f"play_by_play_{year}.parquet", year, call)
    output = tmp_path / "derived" / "model.json"

    # WHEN the evaluator processes those local Parquet files
    report = evaluate(source_dir, output, first_year=FIRST_YEAR, last_year=TEST_YEAR)

    # THEN it reports only the held-out season and writes the same report to disk
    assert report["training_start"] == FIRST_YEAR
    assert report["evaluation_years"] == [
        {
            "season": TEST_YEAR,
            "plays": 1,
            "call_brier_down": 1.0,
            "call_brier_context": 1.0,
            "outcome_brier_call": 0.8000000000000002,
            "outcome_brier_context": 0.8000000000000002,
        }
    ]
    assert json.loads(output.read_text(encoding="utf-8")) == report
