"""Audit and project historical play-by-play data for the first game model."""

from __future__ import annotations

import hashlib
import json
import tempfile
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Never, cast
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

import duckdb

FIRST_PBP_YEAR = 1999
PBP_RELEASE_URL = "https://github.com/nflverse/nflverse-data/releases/download/pbp/play_by_play_{year}.parquet"
HTTP_TIMEOUT_SECONDS = 120
type PbpFetcher = Callable[[str], bytes]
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


def _fetch_pbp(url: str) -> bytes:
    """Fetch one nflverse Parquet release over HTTPS.

    Returns:
        The downloaded Parquet bytes.

    Raises:
        PlayDataError: The URL is outside the expected source or the request fails.
    """
    parsed_url = urlsplit(url)
    if parsed_url.scheme != "https" or parsed_url.netloc != "github.com":
        message = "Play-by-play source must use the nflverse HTTPS release host."
        raise PlayDataError(message)
    try:
        with urlopen(url, timeout=HTTP_TIMEOUT_SECONDS) as response:  # ruff: ignore[suspicious-url-open-usage] -- host is validated above
            return cast("bytes", response.read())
    except (OSError, URLError) as error:
        message = f"Could not download play-by-play source: {error}"
        raise PlayDataError(message) from error


def _current_season() -> int:
    return datetime.now(UTC).year


def download_pbp(
    source_dir: Path,
    *,
    first_year: int = FIRST_PBP_YEAR,
    last_year: int | None = None,
    fetcher: PbpFetcher = _fetch_pbp,
) -> dict[str, object]:
    """Download and validate every nflverse season from the requested range.

    Args:
        source_dir: Destination for season Parquet files and the local manifest.
        first_year: First season to download. nflverse play data starts in 1999.
        last_year: Final season to download. Defaults to the current calendar year.
        fetcher: Injectable HTTP boundary for tests.

    Returns:
        Provider details, season hashes, and the manifest path.

    Raises:
        PlayDataError: A year range or downloaded Parquet file is invalid.
    """
    final_year = _current_season() if last_year is None else last_year
    if first_year < FIRST_PBP_YEAR or final_year < first_year or final_year > _current_season():
        message = f"Season range must be between {FIRST_PBP_YEAR} and {_current_season()}."
        raise PlayDataError(message)
    source_dir.mkdir(parents=True, exist_ok=True)
    files: list[dict[str, object]] = []
    for year in range(first_year, final_year + 1):
        url = PBP_RELEASE_URL.format(year=year)
        try:
            raw = fetcher(url)
        except (OSError, URLError) as error:
            message = f"Season {year} download failed: {error}"
            raise PlayDataError(message) from error
        destination = source_dir / f"play_by_play_{year}.parquet"
        digest = hashlib.sha256(raw).hexdigest()
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=source_dir, prefix=f".{destination.name}.", suffix=".part", delete=False
            ) as handle:
                temporary_path = Path(handle.name)
                handle.write(raw)
            audit_file(temporary_path, year)
            temporary_path.replace(destination)
        except (OSError, PlayDataError) as error:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
            message = f"Season {year} file failed validation: {error}"
            raise PlayDataError(message) from error
        files.append({"season": year, "url": url, "sha256": digest, "bytes": len(raw)})
    manifest_path = source_dir / "manifest.json"
    manifest = {
        "provider": "nflverse/nflverse-data",
        "retrieved_at": datetime.now(UTC).isoformat(),
        "first_year": first_year,
        "last_year": final_year,
        "files": files,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"manifest": str(manifest_path), "first_year": first_year, "last_year": final_year, "files": files}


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

    def value(item: float | None) -> int:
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
    years: tuple[int, ...] | None = None,
    stats_source: Path | None = None,
) -> dict[str, object]:
    """Audit each requested season file that is present in a directory.

    Returns:
        Season reports and totals.
    """
    requested_years = years or tuple(range(FIRST_PBP_YEAR, _current_season() + 1))
    reports = []
    missing = []
    for year in requested_years:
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
        "requested_years": list(requested_years),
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
    years: tuple[int, ...] | None = None,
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
