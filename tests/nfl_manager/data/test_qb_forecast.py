"""Tests for the historical QB passing forecast."""

from typing import TYPE_CHECKING, cast

import duckdb
import pytest

from nfl_manager.data.qb_forecast import QbForecastError, forecast_file

if TYPE_CHECKING:
    from pathlib import Path

DIAGNOSTIC_SCORED_SEASONS = 12
FINAL_SCORED_SEASONS = 4


def _stats_file(path: Path, *, duplicate: bool = False) -> Path:
    connection = duckdb.connect()
    connection.execute(
        """CREATE TABLE weekly (
           season INTEGER, player_id VARCHAR, position VARCHAR, week INTEGER, team VARCHAR,
           attempts INTEGER, sacks_suffered INTEGER, passing_yards INTEGER,
           passing_tds INTEGER, passing_interceptions INTEGER, sack_yards_lost INTEGER
        )"""
    )
    rows = [
        (year, player, "QB", 1, "SEA", 100, 10, 1000 + (year - 2000) * 10, 10, 5, -50)
        for year in range(2000, 2026)
        for player in ("gsis:q1", "gsis:q2")
    ]
    if duplicate:
        rows.append(rows[0])
    connection.executemany("INSERT INTO weekly VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    connection.execute("COPY weekly TO ? (FORMAT PARQUET)", [str(path)]).fetchall()
    connection.close()
    return path


def test_forecast_audits_and_scores_three_baselines(tmp_path: Path) -> None:
    """Emit reproducible baseline forecasts and held-out scores."""
    # GIVEN weekly QB stats with two players across the forecast window
    source = _stats_file(tmp_path / "stats.parquet")

    # WHEN the file is audited and forecasts are generated
    report = forecast_file(source)

    # THEN the audit, tuned prior, and separated evaluation windows are present
    audit = cast("dict[str, object]", report["audit"])
    tuning = cast("dict[str, object]", report["tuning"])
    evaluation = cast("dict[str, dict[str, object]]", report["evaluation"])
    assert audit["source_sha256"]
    assert audit["duplicate_weekly_keys"] == 0
    assert tuning["tuned_k"] in {25, 100, 250, 500}
    assert evaluation["diagnostics_2018_2023"]["scored_qb_seasons"] == DIAGNOSTIC_SCORED_SEASONS
    assert evaluation["final_2024_2025"]["scored_qb_seasons"] == FINAL_SCORED_SEASONS
    forecasts = cast("list[dict[str, object]]", report["forecasts"])
    first_target_season = 2001
    first_forecast = next(row for row in forecasts if row["target_season"] == first_target_season)
    assert first_forecast["previous_any_a"] == pytest.approx(925 / 110)


def test_duplicate_weekly_rows_fail_audit(tmp_path: Path) -> None:
    """Reject duplicated weekly player/team observations."""
    # GIVEN a duplicated weekly player/team key
    source = _stats_file(tmp_path / "duplicate.parquet", duplicate=True)

    # WHEN the source is processed
    # THEN the duplicate key is reported as an input error
    with pytest.raises(QbForecastError, match="duplicate QB"):
        forecast_file(source)
