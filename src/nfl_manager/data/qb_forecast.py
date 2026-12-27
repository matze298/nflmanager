"""Import and evaluate historical quarterback passing forecasts."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Never, TypedDict, cast

import duckdb

if TYPE_CHECKING:
    from pathlib import Path

REQUIRED_COLUMNS = frozenset(
    {
        "season",
        "player_id",
        "position",
        "week",
        "team",
        "attempts",
        "sacks_suffered",
        "passing_yards",
        "passing_tds",
        "passing_interceptions",
        "sack_yards_lost",
    }
)
K_VALUES = (25, 100, 250, 500)


class SeasonRow(TypedDict):
    """One QB's pooled regular season passing counts."""

    season: int
    player_id: str
    attempts: int
    sacks: int
    passing_yards: int
    passing_tds: int
    interceptions: int
    sack_yards_lost: int
    n: int
    y: int
    any_a: float | None
    weekly_rows: int


class ForecastRow(TypedDict):
    """One pre-season forecast and observed target outcome."""

    player_id: str
    target_season: int
    previous_attempts_and_sacks: int
    league_prior: float
    previous_any_a: float
    league_mean_forecast: float
    individual_forecast: float
    weighted_forecast: float
    weighted_k: int
    actual_any_a: float | None
    played_target_season: bool


class QbForecastError(ValueError):
    """Raised when quarterback statistics cannot support a forecast."""


def _fail(message: str) -> Never:
    raise QbForecastError(message)


def _read_source(source: Path) -> tuple[str, int, list[tuple[object, ...]]]:
    """Read source bytes and pooled QB rows from Parquet.

    Returns:
        Source digest, duplicate-key count and aggregate database rows.
    """
    raw = source.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    try:
        duplicate_count, rows = _inspect_parquet(source)
    except duckdb.Error as error:
        _fail(f"Cannot read QB stats Parquet: {error}")
    return digest, int(duplicate_count), rows


def _inspect_parquet(source: Path) -> tuple[int, list[tuple[object, ...]]]:
    columns = {row[0] for row in duckdb.execute("DESCRIBE SELECT * FROM read_parquet(?)", [str(source)]).fetchall()}
    missing = sorted(REQUIRED_COLUMNS - columns)
    if missing:
        _fail(f"Stats file lacks columns: {', '.join(missing)}.")
    duplicate_count = duckdb.execute(
        """SELECT count(*) FROM (
             SELECT season, week, player_id, team FROM read_parquet(?)
             WHERE position = 'QB' GROUP BY season, week, player_id, team HAVING count(*) > 1
           )""",
        [str(source)],
    ).fetchall()[0][0]
    if duplicate_count:
        _fail(f"Stats file contains {duplicate_count} duplicate QB season/week/player/team keys.")
    missing_identity = duckdb.execute(
        "SELECT count(*) FROM read_parquet(?) WHERE position = 'QB' AND (season IS NULL OR player_id IS NULL)",
        [str(source)],
    ).fetchall()[0][0]
    if missing_identity:
        _fail(f"Stats file contains {missing_identity} QB rows without season or player ID.")
    rows = duckdb.execute(
        """SELECT season, player_id, sum(attempts), sum(sacks_suffered),
                  sum(passing_yards), sum(passing_tds), sum(passing_interceptions),
                  sum(sack_yards_lost), count(*)
           FROM read_parquet(?) WHERE position = 'QB'
           GROUP BY season, player_id ORDER BY season, player_id""",
        [str(source)],
    ).fetchall()
    return int(duplicate_count), cast("list[tuple[object, ...]]", rows)


def _counts(raw: tuple[object, ...], player: str, season: int) -> tuple[int, int, int, int, int, int]:
    values = raw[2:8]
    if any(value is None for value in values):
        _fail(f"QB stats contain missing counts for {player} in {season}.")
    counts = tuple(cast("int", value) for value in values)
    attempts, sacks, _yards, touchdowns, interceptions, sack_yards = counts
    if min(attempts, sacks, touchdowns, interceptions) < 0:
        _fail(f"QB stats contain a negative attempt, sack or scoring count for {player} in {season}.")
    if sack_yards > 0:
        _fail(f"QB stats use an unsupported positive sack_yards_lost value for {player} in {season}.")
    return cast("tuple[int, int, int, int, int, int]", counts)


def _season_row(raw: tuple[object, ...]) -> SeasonRow:
    season, player, weeks = raw[0], raw[1], raw[8]
    if not isinstance(player, str) or not isinstance(season, int):
        _fail("QB stats contain a missing season or player ID.")
    a, s, y, td, ints, lost = _counts(raw, player, season)
    denominator = a + s
    net_yards = y + 20 * td - 45 * ints + lost
    return {
        "season": int(season),
        "player_id": str(player),
        "attempts": a,
        "sacks": s,
        "passing_yards": y,
        "passing_tds": td,
        "interceptions": ints,
        "sack_yards_lost": lost,
        "n": denominator,
        "y": net_yards,
        "any_a": net_yards / denominator if denominator else None,
        "weekly_rows": cast("int", weeks),
    }


def _read_seasons(source: Path) -> tuple[list[SeasonRow], dict[str, object]]:
    """Read and validate a local weekly player statistics Parquet file.

    Returns:
        Validated QB season rows and a source quality summary.
    """
    digest, duplicate_count, raw_rows = _read_source(source)
    seasons = [_season_row(row) for row in raw_rows]
    if not seasons:
        _fail("Stats file contains no QB rows.")
    audit = {
        "source_path": str(source),
        "source_sha256": digest,
        "qb_seasons": len(seasons),
        "target_years": sorted({row["season"] for row in seasons}),
        "zero_volume_qb_seasons": sum(row["n"] == 0 for row in seasons),
        "positive_volume_qb_seasons": sum(row["n"] > 0 for row in seasons),
        "duplicate_weekly_keys": int(duplicate_count),
    }
    return seasons, audit


def _index_years(seasons: list[SeasonRow]) -> dict[int, list[SeasonRow]]:
    by_year: dict[int, list[SeasonRow]] = {}
    for row in seasons:
        by_year.setdefault(row["season"], []).append(row)
    return by_year


def _league_rates(by_year: dict[int, list[SeasonRow]]) -> dict[int, float]:
    league_rates: dict[int, float] = {}
    for year, rows in by_year.items():
        denominator = sum(row["n"] for row in rows)
        if denominator:
            league_rates[year] = sum(row["y"] for row in rows) / denominator
    return league_rates


def _score_k(k: int, by_year: dict[int, list[SeasonRow]], league_rates: dict[int, float]) -> float | None:
    errors: list[float] = []
    for target in range(2005, 2018):
        prior = league_rates.get(target - 1)
        if prior is None:
            continue
        target_by_player = {row["player_id"]: row for row in by_year.get(target, [])}
        for row in by_year.get(target - 1, []):
            n = row["n"]
            if n == 0 or row["player_id"] not in target_by_player:
                continue
            actual = target_by_player[row["player_id"]]["any_a"]
            if actual is not None:
                prediction = (row["y"] + k * prior) / (n + k)
                errors.append(abs(actual - prediction))
    return sum(errors) / len(errors) if errors else None


def _select_k(
    by_year: dict[int, list[SeasonRow]], league_rates: dict[int, float]
) -> tuple[int, dict[str, float | None]]:
    scores = {str(k): _score_k(k, by_year, league_rates) for k in K_VALUES}
    candidates = [(float(value), int(key)) for key, value in scores.items() if value is not None]
    if not candidates:
        _fail("No 2005-2017 QB transitions are available to tune the prior.")
    best_error = min(item[0] for item in candidates)
    best_k = min(k for error, k in candidates if error == best_error)
    return best_k, scores


def _build_forecasts(by_year: dict[int, list[SeasonRow]], league_rates: dict[int, float], k: int) -> list[ForecastRow]:
    outputs: list[ForecastRow] = []
    for target in sorted(by_year):
        previous_year = target - 1
        if previous_year not in league_rates:
            continue
        for row in by_year[previous_year]:
            n = row["n"]
            if n == 0:
                continue
            previous_any_a = row["any_a"]
            if previous_any_a is None:
                continue
            target_by_player = {item["player_id"]: item for item in by_year.get(target, [])}
            actual = target_by_player.get(row["player_id"], {}).get("any_a")
            prior = league_rates[previous_year]
            outputs.append(
                {
                    "player_id": row["player_id"],
                    "target_season": target,
                    "previous_attempts_and_sacks": n,
                    "league_prior": prior,
                    "previous_any_a": previous_any_a,
                    "league_mean_forecast": prior,
                    "individual_forecast": previous_any_a,
                    "weighted_forecast": (row["y"] + k * prior) / (n + k),
                    "weighted_k": k,
                    "actual_any_a": actual,
                    "played_target_season": actual is not None,
                }
            )
    return outputs


def _forecasts(seasons: list[SeasonRow]) -> tuple[list[ForecastRow], dict[str, object]]:
    by_year = _index_years(seasons)
    league_rates = _league_rates(by_year)
    best_k, scores = _select_k(by_year, league_rates)
    return _build_forecasts(by_year, league_rates, best_k), {"tuned_k": best_k, "tuning_mae_by_k": scores}


def forecast_file(source: Path) -> dict[str, object]:
    """Audit a weekly stats file and emit returning QB forecasts.

    Returns:
        Audits, tuning values, forecasts and evaluation summaries.
    """
    seasons, audit = _read_seasons(source)
    forecasts, tuning = _forecasts(seasons)
    audit["forecast_rows"] = len(forecasts)
    audit["players_without_target_efficiency"] = sum(row["actual_any_a"] is None for row in forecasts)
    evaluation: dict[str, object] = {}
    for label, first, last in (("diagnostics_2018_2023", 2018, 2023), ("final_2024_2025", 2024, 2025)):
        rows = [row for row in forecasts if first <= row["target_season"] <= last]
        scored: list[tuple[float, float, float, float]] = []
        for row in rows:
            actual_value = row["actual_any_a"]
            if actual_value is None:
                continue
            scored.append(
                (
                    actual_value,
                    row["league_mean_forecast"],
                    row["individual_forecast"],
                    row["weighted_forecast"],
                )
            )
        evaluation[label] = {
            "scored_qb_seasons": len(scored),
            "mae_any_a": {
                name: sum(abs(values[0] - values[index + 1]) for values in scored) / len(scored) if scored else None
                for index, name in enumerate(("league_mean_forecast", "individual_forecast", "weighted_forecast"))
            },
        }
    return {"schema_version": 1, "audit": audit, "tuning": tuning, "evaluation": evaluation, "forecasts": forecasts}


def write_forecast(source: Path, destination: Path) -> dict[str, object]:
    """Write the forecast report to a local JSON file.

    Returns:
        Output path and summary fields.
    """
    report = forecast_file(source)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"output": str(destination), "audit": report["audit"], "tuning": report["tuning"]}
