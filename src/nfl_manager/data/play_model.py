"""Fit and evaluate historical play call and outcome baselines."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, TypedDict, cast

import duckdb

if TYPE_CHECKING:
    from pathlib import Path

type PlayRow = tuple[Any, ...]
type CallKey = tuple[int, str, str, str, str]
type EventKey = tuple[str, int, str, str]

FIRST_EVALUATION_YEAR = 2018
LATE_HALF_SECONDS = 120
SHRINKAGE_K = 50
EXPLOSIVE_YARDS = 20
DISTANCE_SHORT = 3
DISTANCE_MEDIUM = 6
DISTANCE_LONG = 10
FIELD_RED_ZONE = 10
FIELD_20 = 20
FIELD_MIDFIELD = 50
FIELD_OWN_TERRITORY = 80
EVENTS = ("turnover", "touchdown", "sack", "explosive", "other")


class SeasonReport(TypedDict):
    """Brier scores for one held-out season."""

    season: int
    plays: int
    call_brier_down: float
    call_brier_context: float
    outcome_brier_call: float
    outcome_brier_context: float


class EvaluationReport(TypedDict):
    """Output written by the historical evaluator."""

    method: str
    training_start: int
    evaluation_years: list[SeasonReport]
    limitations: list[str]


class PlayModelError(ValueError):
    """Raised when play model inputs cannot be evaluated."""


def _distance(value: int) -> str:
    if value == 1:
        return "1"
    if value <= DISTANCE_SHORT:
        return "2-3"
    if value <= DISTANCE_MEDIUM:
        return "4-6"
    if value <= DISTANCE_LONG:
        return "7-10"
    return "11+"


def _field(value: int) -> str:
    if value <= FIELD_RED_ZONE:
        return "1-10"
    if value <= FIELD_20:
        return "11-20"
    if value <= FIELD_MIDFIELD:
        return "21-50"
    if value <= FIELD_OWN_TERRITORY:
        return "51-80"
    return "81-99"


def _context(row: PlayRow) -> CallKey:
    down, distance, field, seconds, score = int(row[3]), int(row[4]), int(row[5]), float(row[7]), int(row[8])
    state = "trail" if score < 0 else "ahead" if score > 0 else "tied"
    half = "late" if seconds <= LATE_HALF_SECONDS else "early"
    return down, _distance(distance), _field(field), half, state


def _call(row: PlayRow) -> str:
    return cast("str", row[10])


def _event(row: PlayRow) -> str:
    call, gain, sack, interception, fumble, touchdown = row[10], row[11], row[12], row[13], row[14], row[15]
    if bool(interception) or bool(fumble):
        return "turnover"
    if bool(touchdown):
        return "touchdown"
    if call == "dropback" and bool(sack):
        return "sack"
    if isinstance(gain, (int, float)) and gain >= EXPLOSIVE_YARDS:
        return "explosive"
    return "other"


def _load_rows(source_dir: Path, first_year: int, last_year: int) -> list[PlayRow]:
    files = [source_dir / f"play_by_play_{year}.parquet" for year in range(first_year, last_year + 1)]
    missing = [path.name for path in files if not path.is_file()]
    if missing:
        names = ", ".join(missing)
        message = f"Missing play files: {names}"
        raise PlayModelError(message)
    rows = duckdb.execute(
        """SELECT season, game_id, play_id, down, ydstogo, yardline_100,
                  qtr, half_seconds_remaining, score_differential,
                  posteam, CASE WHEN qb_dropback = 1 THEN 'dropback' ELSE 'rush' END,
                  coalesce(yards_gained, 0), coalesce(sack, 0), coalesce(interception, 0),
                  coalesce(fumble_lost, 0), coalesce(touchdown, 0)
           FROM read_parquet(?) WHERE season_type='REG' AND qtr BETWEEN 1 AND 4
             AND down BETWEEN 1 AND 4 AND ydstogo > 0 AND yardline_100 BETWEEN 1 AND 99
             AND posteam IS NOT NULL AND game_seconds_remaining IS NOT NULL
             AND coalesce(play_type, '') <> 'no_play' AND coalesce(penalty, 0)=0
             AND coalesce(play_deleted, 0)=0 AND coalesce(qb_spike, 0)=0
             AND coalesce(qb_kneel, 0)=0
             AND (qb_dropback=1 OR (rush_attempt=1 AND coalesce(qb_dropback,0)=0))""",
        [[str(path) for path in files]],
    ).fetchall()
    if not rows:
        message = "No eligible plays were found."
        raise PlayModelError(message)
    return cast("list[PlayRow]", rows)


def _fit(
    rows: list[PlayRow],
) -> tuple[dict[int, Counter[str]], dict[CallKey, Counter[str]], dict[str, Counter[str]], dict[EventKey, Counter[str]]]:
    down_calls: dict[int, Counter[str]] = defaultdict(Counter)
    context_calls: dict[CallKey, Counter[str]] = defaultdict(Counter)
    call_events: dict[str, Counter[str]] = defaultdict(Counter)
    context_events: dict[EventKey, Counter[str]] = defaultdict(Counter)
    for row in rows:
        down = int(row[3])
        call = _call(row)
        context = _context(row)
        event = _event(row)
        down_calls[down][call] += 1
        context_calls[context][call] += 1
        call_events[call][event] += 1
        context_events[call, down, context[1], context[2]][event] += 1
    return down_calls, context_calls, call_events, context_events


def _distribution(counts: Counter[str]) -> dict[str, float]:
    total = sum(counts.values())
    return {event: counts[event] / total if total else 1 / len(EVENTS) for event in EVENTS}


def _call_scores(
    row: PlayRow, down_calls: dict[int, Counter[str]], context_calls: dict[CallKey, Counter[str]]
) -> tuple[float, float]:
    down, context = int(row[3]), _context(row)
    down_count = down_calls[down]
    down_total = sum(down_count.values())
    base_probability = down_count["dropback"] / down_total if down_total else 0.5
    local_calls = context_calls[context]
    local_total = sum(local_calls.values())
    context_probability = (local_calls["dropback"] + SHRINKAGE_K * base_probability) / (local_total + SHRINKAGE_K)
    truth = float(_call(row) == "dropback")
    return (base_probability - truth) ** 2, (context_probability - truth) ** 2


def _event_scores(
    row: PlayRow, call_events: dict[str, Counter[str]], context_events: dict[EventKey, Counter[str]]
) -> tuple[float, float]:
    down, context, call = int(row[3]), _context(row), _call(row)
    baseline = _distribution(call_events[call])
    local = context_events[call, down, context[1], context[2]]
    local_total = sum(local.values())
    base_score = context_score = 0.0
    for event in EVENTS:
        truth = float(_event(row) == event)
        probability = (local[event] + SHRINKAGE_K * baseline[event]) / (local_total + SHRINKAGE_K)
        base_score += (baseline[event] - truth) ** 2
        context_score += (probability - truth) ** 2
    return base_score, context_score


def _scores(
    rows: list[PlayRow],
    counts: tuple[
        dict[int, Counter[str]], dict[CallKey, Counter[str]], dict[str, Counter[str]], dict[EventKey, Counter[str]]
    ],
) -> SeasonReport:
    down_calls, context_calls, call_events, context_events = counts
    call_base_score = call_context_score = event_base_score = event_context_score = 0.0
    for row in rows:
        call_base, call_context = _call_scores(row, down_calls, context_calls)
        event_base, event_context = _event_scores(row, call_events, context_events)
        call_base_score += call_base
        call_context_score += call_context
        event_base_score += event_base
        event_context_score += event_context
    plays = len(rows)
    return {
        "season": int(rows[0][0]),
        "plays": plays,
        "call_brier_down": call_base_score / plays,
        "call_brier_context": call_context_score / plays,
        "outcome_brier_call": event_base_score / plays,
        "outcome_brier_context": event_context_score / plays,
    }


def evaluate(
    source_dir: Path,
    output: Path,
    *,
    first_year: int = 1999,
    last_year: int | None = None,
) -> EvaluationReport:
    """Evaluate down-only baselines against contextual estimates by season.

    Args:
        source_dir: Directory containing one Parquet file per requested season.
        output: JSON report destination.
        first_year: First season eligible for training.
        last_year: Final season eligible for evaluation. Defaults to the current season.

    Returns:
        The report written to ``output``.

    """
    final_year = datetime.now(UTC).year if last_year is None else last_year
    rows = _load_rows(source_dir, first_year, final_year)
    report: EvaluationReport = {
        "method": f"rolling empirical multinomial shrinkage, k={SHRINKAGE_K}",
        "training_start": first_year,
        "evaluation_years": [],
        "limitations": [
            "Scores describe observed coach choices, not causal call effects.",
            "Outcome target is a five-class summary, not a full yardage distribution.",
            "Context effects are predictive and not player or scheme effects.",
        ],
    }
    for test_year in range(max(first_year + 1, FIRST_EVALUATION_YEAR), final_year + 1):
        train = [row for row in rows if first_year <= int(row[0]) < test_year]
        test = [row for row in rows if int(row[0]) == test_year]
        if test:
            report["evaluation_years"].append(_scores(test, _fit(train)))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report
