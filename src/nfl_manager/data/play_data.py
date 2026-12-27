"""Audit and project historical play-by-play data for the first game model."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Never, cast

import duckdb

if TYPE_CHECKING:
    from pathlib import Path

YEARS = tuple(range(2010, 2024))
REQUIRED_COLUMNS = frozenset(
    {
        "game_id",
        "play_id",
        "season",
        "season_type",
        "posteam",
        "defteam",
        "qtr",
        "down",
        "ydstogo",
        "yardline_100",
        "game_seconds_remaining",
        "score_differential",
        "qb_dropback",
        "rush_attempt",
        "pass_attempt",
        "sack",
        "two_point_attempt",
        "complete_pass",
        "play_type",
        "penalty",
        "play_deleted",
        "qb_spike",
        "qb_kneel",
        "yards_gained",
        "rushing_yards",
        "lateral_rushing_yards",
        "interception",
        "fumble_lost",
        "touchdown",
    }
)


class PlayDataError(ValueError):
    """Raised when play-by-play data cannot be audited."""


def _fail(message: str) -> Never:
    raise PlayDataError(message)


def audit_file(path: Path, year: int) -> dict[str, object]:
    """Audit one season file and count eligible regulation scrimmage plays.

    Returns:
        Counts, source digest and coverage for the season.
    """
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    try:
        columns = {row[0] for row in duckdb.execute("DESCRIBE SELECT * FROM read_parquet(?)", [str(path)]).fetchall()}
    except duckdb.Error as error:
        _fail(f"Cannot read {path}: {error}")
    missing = sorted(REQUIRED_COLUMNS - columns)
    if missing:
        _fail(f"{path.name} lacks required columns: {', '.join(missing)}.")
    duplicate_keys = duckdb.execute(
        """SELECT count(*) FROM (
             SELECT game_id, play_id FROM read_parquet(?)
             GROUP BY game_id, play_id HAVING count(*) > 1
           )""",
        [str(path)],
    ).fetchall()[0][0]
    if duplicate_keys:
        _fail(f"{path.name} contains {duplicate_keys} duplicate game/play keys.")
    counts = duckdb.execute(
        """SELECT count(DISTINCT game_id) FILTER (WHERE season_type = 'REG'), count(*),
                  count(*) FILTER (WHERE season_type = 'REG'),
                  count(*) FILTER (WHERE season_type = 'REG' AND qtr BETWEEN 1 AND 4
                    AND down BETWEEN 1 AND 4 AND ydstogo > 0
                    AND yardline_100 BETWEEN 1 AND 99
                    AND game_seconds_remaining IS NOT NULL AND score_differential IS NOT NULL
                    AND posteam IS NOT NULL
                    AND coalesce(play_type, '') <> 'no_play' AND coalesce(penalty, 0) = 0
                    AND coalesce(play_deleted, 0) = 0 AND coalesce(qb_spike, 0) = 0
                    AND coalesce(qb_kneel, 0) = 0
                    AND (coalesce(qb_dropback, 0) = 1 OR
                         (coalesce(rush_attempt, 0) = 1 AND coalesce(qb_dropback, 0) = 0))),
                  count(*) FILTER (WHERE season_type = 'REG' AND qtr BETWEEN 1 AND 4
                    AND down BETWEEN 1 AND 4 AND ydstogo > 0 AND yardline_100 BETWEEN 1 AND 99
                    AND coalesce(play_type, '') <> 'no_play' AND coalesce(penalty, 0) = 0
                    AND coalesce(play_deleted, 0) = 0 AND coalesce(qb_spike, 0) = 0
                    AND coalesce(qb_kneel, 0) = 0 AND coalesce(qb_dropback, 0) = 1),
                  count(*) FILTER (WHERE season_type = 'REG' AND qtr BETWEEN 1 AND 4
                    AND down BETWEEN 1 AND 4 AND ydstogo > 0 AND yardline_100 BETWEEN 1 AND 99
                    AND coalesce(play_type, '') <> 'no_play' AND coalesce(penalty, 0) = 0
                    AND coalesce(play_deleted, 0) = 0 AND coalesce(qb_spike, 0) = 0
                    AND coalesce(qb_kneel, 0) = 0 AND coalesce(rush_attempt, 0) = 1
                    AND coalesce(qb_dropback, 0) = 0)
           FROM read_parquet(?) WHERE season = ?""",
        [str(path), year],
    ).fetchall()[0]
    if counts[0] == 0 or counts[2] == 0:
        _fail(f"{path.name} has no regular-season games for {year}.")
    return {
        "season": year,
        "source_path": str(path),
        "source_sha256": digest,
        "regular_season_games": int(counts[0]),
        "all_plays": int(counts[1]),
        "regular_season_plays": int(counts[2]),
        "eligible_scrimmage_plays": int(counts[3]),
        "eligible_dropbacks": int(counts[4]),
        "eligible_designed_runs": int(counts[5]),
    }


def reconcile_season(path: Path, stats_path: Path, year: int) -> dict[str, object]:
    """Compare broad PBP totals with weekly player-stat totals.

    Returns:
        Raw totals and their differences by statistic.
    """
    pbp = duckdb.execute(
        """SELECT sum(complete_pass), sum(sack), sum(interception), sum(passing_yards),
                  sum(pass_attempt),
                  sum(pass_attempt) FILTER (WHERE coalesce(two_point_attempt, 0) = 1),
                  sum(rush_attempt),
                  sum(rush_attempt) FILTER (WHERE coalesce(two_point_attempt, 0) = 1),
                  sum(rushing_yards), sum(lateral_rushing_yards)
           FROM read_parquet(?) WHERE season_type = 'REG' AND season = ?""",
        [str(path), year],
    ).fetchall()[0]
    stats = duckdb.execute(
        """SELECT sum(completions), sum(sacks_suffered), sum(passing_interceptions),
                  sum(passing_yards), sum(carries), sum(rushing_yards), sum(attempts)
           FROM read_parquet(?) WHERE season = ? AND season_type = 'REG'""",
        [str(stats_path), year],
    ).fetchall()[0]
    def value(item: int | float | None) -> int:
        return 0 if item is None else int(item)

    pass_flags = value(pbp[4])
    two_point_passes = value(pbp[5])
    pass_sacks = value(pbp[1])
    rush_flags = value(pbp[6])
    two_point_runs = value(pbp[7])
    rushing_yards = value(pbp[8])
    lateral_rushing_yards = value(pbp[9])
    return {
        "completions": {
            "play_by_play": value(pbp[0]),
            "weekly_players": value(stats[0]),
            "difference": value(pbp[0]) - value(stats[0]),
        },
        "sacks": {
            "play_by_play": pass_sacks,
            "weekly_players": value(stats[1]),
            "difference": pass_sacks - value(stats[1]),
        },
        "interceptions": {
            "play_by_play": value(pbp[2]),
            "weekly_players": value(stats[2]),
            "difference": value(pbp[2]) - value(stats[2]),
        },
        "passing_yards": {
            "play_by_play": value(pbp[3]),
            "weekly_players": value(stats[3]),
            "difference": value(pbp[3]) - value(stats[3]),
        },
        "pass_attempts": {
            "play_by_play_flags": pass_flags,
            "sacks_in_flags": pass_sacks,
            "two_point_attempts": two_point_passes,
            "adjusted_play_by_play": pass_flags - pass_sacks - two_point_passes,
            "weekly_players": value(stats[6]),
            "difference": pass_flags - pass_sacks - two_point_passes - value(stats[6]),
        },
        "rush_attempts": {
            "play_by_play_flags": rush_flags,
            "two_point_attempts": two_point_runs,
            "adjusted_play_by_play": rush_flags - two_point_runs,
            "weekly_players": value(stats[4]),
            "difference": rush_flags - two_point_runs - value(stats[4]),
        },
        "rushing_yards": {
            "play_by_play_rushing_yards": rushing_yards,
            "lateral_rushing_yards": lateral_rushing_yards,
            "adjusted_play_by_play": rushing_yards + lateral_rushing_yards,
            "weekly_players": value(stats[5]),
            "difference": rushing_yards + lateral_rushing_yards - value(stats[5]),
        },
    }


def audit_directory(
    source_dir: Path,
    years: tuple[int, ...] = YEARS,
    stats_source: Path | None = None,
) -> dict[str, object]:
    """Audit each requested season file that is present in a directory.

    Returns:
        Season reports and totals.
    """
    reports = []
    missing = []
    for year in years:
        path = source_dir / f"play_by_play_{year}.parquet"
        if not path.is_file():
            missing.append(year)
            continue
        report = audit_file(path, year)
        if stats_source is not None and stats_source.is_file():
            report["weekly_stat_reconciliation"] = reconcile_season(path, stats_source, year)
        reports.append(report)
    if not reports:
        _fail(f"No play-by-play Parquet files found in {source_dir}.")
    return {
        "provider": "nflverse/nflverse-data",
        "source_dir": str(source_dir),
        "requested_years": list(years),
        "missing_years": missing,
        "seasons": reports,
        "totals": {
            key: sum(cast("int", row[key]) for row in reports)
            for key in (
                "regular_season_games",
                "all_plays",
                "regular_season_plays",
                "eligible_scrimmage_plays",
                "eligible_dropbacks",
                "eligible_designed_runs",
            )
        },
    }


def write_audit(
    source_dir: Path,
    destination: Path,
    years: tuple[int, ...] = YEARS,
    stats_source: Path | None = None,
) -> dict[str, object]:
    """Write a JSON audit of local play-by-play files.

    Returns:
        The serialized audit report.
    """
    report = audit_directory(source_dir, years, stats_source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report
