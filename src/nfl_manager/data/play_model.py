"""Fit and evaluate historical play call and outcome baselines."""

from __future__ import annotations

import hashlib
import json
import operator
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
PROVISIONAL_EVALUATION_YEAR = 2026
LATE_HALF_SECONDS = 120
SHRINKAGE_K = 50
CANDIDATE_KS = (10, 50, 200)
VALIDATION_YEARS = (2016, 2017)
EXPLOSIVE_YARDS = 20
DISTANCE_SHORT = 3
DISTANCE_MEDIUM = 6
DISTANCE_LONG = 10
FIELD_RED_ZONE = 10
FIELD_20 = 20
FIELD_MIDFIELD = 50
FIELD_OWN_TERRITORY = 80
EVENTS = ("turnover", "touchdown", "sack", "explosive", "other")
BOOTSTRAP_REPLICATES = 10_000
BOOTSTRAP_SEED = 20261228
type GameLoss = tuple[int, str, int, float, float, float, float]


class SeasonReport(TypedDict):
    """Brier scores for one held-out season."""

    season: int
    plays: int
    call_brier_down: float
    call_brier_context: float
    outcome_brier_call: float
    outcome_brier_context: float


class ValidationSeasonReport(TypedDict):
    """Eligible play count and training cutoff for one validation fold."""

    season: int
    training_through: int
    plays: int


class CandidateScore(TypedDict):
    """Pooled Brier score for one shrinkage candidate."""

    k: int
    brier: float


class ValidationReport(TypedDict):
    """Candidate scores and fold details used to select shrinkage."""

    seasons: list[ValidationSeasonReport]
    candidate_ks: list[int]
    call_candidates: list[CandidateScore]
    outcome_candidates: list[CandidateScore]


class PooledEvaluationReport(TypedDict):
    """Play pooled Brier scores for the held-out evaluation period."""

    plays: int
    call_brier_down: float | None
    call_brier_context: float | None
    outcome_brier_call: float | None
    outcome_brier_context: float | None


class DeltaInterval(TypedDict):
    """Point estimate and percentile interval for a paired score delta."""

    estimate: float
    lower: float
    upper: float


class BootstrapReport(TypedDict):
    """Configuration and nullable paired bootstrap summaries."""

    replicates: int
    seed: int
    delta_definition: str
    call_delta: DeltaInterval | None
    outcome_delta: DeltaInterval | None


class EvaluationReport(TypedDict):
    """Output written by the historical evaluator."""

    method: str
    training_start: int
    validation: ValidationReport
    selected_call_k: int
    selected_outcome_k: int
    evaluation_years: list[SeasonReport]
    evaluation_pooled: PooledEvaluationReport
    paired_game_bootstrap: BootstrapReport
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
    row: PlayRow, down_calls: dict[int, Counter[str]], context_calls: dict[CallKey, Counter[str]], k: int = SHRINKAGE_K
) -> tuple[float, float]:
    down, context = int(row[3]), _context(row)
    down_count = down_calls[down]
    down_total = sum(down_count.values())
    base_probability = down_count["dropback"] / down_total if down_total else 0.5
    local_calls = context_calls[context]
    local_total = sum(local_calls.values())
    context_probability = (local_calls["dropback"] + k * base_probability) / (local_total + k)
    truth = float(_call(row) == "dropback")
    return (base_probability - truth) ** 2, (context_probability - truth) ** 2


def _event_scores(
    row: PlayRow,
    call_events: dict[str, Counter[str]],
    context_events: dict[EventKey, Counter[str]],
    k: int = SHRINKAGE_K,
) -> tuple[float, float]:
    down, context, call = int(row[3]), _context(row), _call(row)
    baseline = _distribution(call_events[call])
    local = context_events[call, down, context[1], context[2]]
    local_total = sum(local.values())
    base_score = context_score = 0.0
    for event in EVENTS:
        truth = float(_event(row) == event)
        probability = (local[event] + k * baseline[event]) / (local_total + k)
        base_score += (baseline[event] - truth) ** 2
        context_score += (probability - truth) ** 2
    return base_score, context_score


def _season_report(season: int, game_losses: list[GameLoss]) -> SeasonReport:
    plays = sum(game[2] for game in game_losses)
    return {
        "season": season,
        "plays": plays,
        "call_brier_down": sum(game[3] for game in game_losses) / plays,
        "call_brier_context": sum(game[4] for game in game_losses) / plays,
        "outcome_brier_call": sum(game[5] for game in game_losses) / plays,
        "outcome_brier_context": sum(game[6] for game in game_losses) / plays,
    }


def _game_losses(
    rows: list[PlayRow],
    counts: tuple[
        dict[int, Counter[str]], dict[CallKey, Counter[str]], dict[str, Counter[str]], dict[EventKey, Counter[str]]
    ],
    *,
    call_k: int,
    outcome_k: int,
) -> list[GameLoss]:
    """Return sorted per-game baseline and selected-model loss sums."""
    grouped: dict[tuple[int, str], list[float | int]] = {}
    down_calls, context_calls, call_events, context_events = counts
    for row in rows:
        season, game_id = int(row[0]), str(row[1])
        values = grouped.setdefault((season, game_id), [0, 0.0, 0.0, 0.0, 0.0])
        call_base, call_context = _call_scores(row, down_calls, context_calls, call_k)
        event_base, event_context = _event_scores(row, call_events, context_events, outcome_k)
        values[0] += 1
        values[1] += call_base
        values[2] += call_context
        values[3] += event_base
        values[4] += event_context
    return [
        (season, game_id, int(values[0]), float(values[1]), float(values[2]), float(values[3]), float(values[4]))
        for (season, game_id), values in sorted(grouped.items())
    ]


def _percentile(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _bootstrap_draw_index(seed: int, draw_index: int, population_size: int) -> int:
    """Return a deterministic pseudorandom index for a bootstrap draw."""
    seed_material = f"{seed}:{draw_index}".encode()
    digest = hashlib.sha256(seed_material).digest()
    return int.from_bytes(digest[:8], "big") % population_size


def _game_bootstrap(game_losses: list[GameLoss]) -> BootstrapReport:
    """Bootstrap paired per-game context-minus-baseline deltas within season.

    Returns:
        Bootstrap configuration and percentile summaries for both paired deltas.
    """
    by_season: dict[int, list[GameLoss]] = defaultdict(list)
    for game in sorted(game_losses, key=operator.itemgetter(0, 1)):
        by_season[game[0]].append(game)
    plays = sum(game[2] for game in game_losses)
    call_delta = sum(game[4] - game[3] for game in game_losses) / plays
    outcome_delta = sum(game[6] - game[5] for game in game_losses) / plays
    call_samples: list[float] = []
    outcome_samples: list[float] = []
    draw_index = 0
    for _ in range(BOOTSTRAP_REPLICATES):
        sampled = []
        for games in by_season.values():
            for _ in games:
                sampled.append(games[_bootstrap_draw_index(BOOTSTRAP_SEED, draw_index, len(games))])
                draw_index += 1
        sampled_plays = sum(game[2] for game in sampled)
        call_samples.append(sum(game[4] - game[3] for game in sampled) / sampled_plays)
        outcome_samples.append(sum(game[6] - game[5] for game in sampled) / sampled_plays)

    def summary(estimate: float, samples: list[float]) -> DeltaInterval:
        return {"estimate": estimate, "lower": _percentile(samples, 0.025), "upper": _percentile(samples, 0.975)}

    return {
        "replicates": BOOTSTRAP_REPLICATES,
        "seed": BOOTSTRAP_SEED,
        "delta_definition": "context minus baseline",
        "call_delta": summary(call_delta, call_samples),
        "outcome_delta": summary(outcome_delta, outcome_samples),
    }


def _select_k(scores: dict[int, float]) -> int:
    return min(scores, key=lambda k: (scores[k], -k))


def _validate_shrinkage(rows: list[PlayRow], first_year: int) -> tuple[ValidationReport, int, int]:
    validation_rows = {year: [row for row in rows if int(row[0]) == year] for year in VALIDATION_YEARS}
    missing_validation = [str(year) for year, fold in validation_rows.items() if not fold]
    if missing_validation:
        years = ", ".join(missing_validation)
        message = f"Missing eligible validation plays for season(s): {years}"
        raise PlayModelError(message)

    call_loss = dict.fromkeys(CANDIDATE_KS, 0.0)
    outcome_loss = dict.fromkeys(CANDIDATE_KS, 0.0)
    validation_seasons: list[ValidationSeasonReport] = []
    for validation_year, fold in validation_rows.items():
        train = [row for row in rows if first_year <= int(row[0]) < validation_year]
        counts = _fit(train)
        validation_seasons.append(
            {"season": validation_year, "training_through": validation_year - 1, "plays": len(fold)}
        )
        for k in CANDIDATE_KS:
            for row in fold:
                call_loss[k] += _call_scores(row, counts[0], counts[1], k)[1]
                outcome_loss[k] += _event_scores(row, counts[2], counts[3], k)[1]
    validation_plays = sum(item["plays"] for item in validation_seasons)
    call_candidates: list[CandidateScore] = [{"k": k, "brier": call_loss[k] / validation_plays} for k in CANDIDATE_KS]
    outcome_candidates: list[CandidateScore] = [
        {"k": k, "brier": outcome_loss[k] / validation_plays} for k in CANDIDATE_KS
    ]
    validation: ValidationReport = {
        "seasons": validation_seasons,
        "candidate_ks": list(CANDIDATE_KS),
        "call_candidates": call_candidates,
        "outcome_candidates": outcome_candidates,
    }
    selected_call_k = _select_k({int(item["k"]): item["brier"] for item in call_candidates})
    selected_outcome_k = _select_k({int(item["k"]): item["brier"] for item in outcome_candidates})
    return validation, selected_call_k, selected_outcome_k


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
    validation, selected_call_k, selected_outcome_k = _validate_shrinkage(rows, first_year)
    report: EvaluationReport = {
        "method": "rolling empirical multinomial shrinkage with validation-selected k",
        "training_start": first_year,
        "validation": validation,
        "selected_call_k": selected_call_k,
        "selected_outcome_k": selected_outcome_k,
        "evaluation_years": [],
        "evaluation_pooled": {
            "plays": 0,
            "call_brier_down": None,
            "call_brier_context": None,
            "outcome_brier_call": None,
            "outcome_brier_context": None,
        },
        "paired_game_bootstrap": {
            "replicates": BOOTSTRAP_REPLICATES,
            "seed": BOOTSTRAP_SEED,
            "delta_definition": "context minus baseline",
            "call_delta": None,
            "outcome_delta": None,
        },
        "limitations": [
            "Scores describe observed coach choices, not causal call effects.",
            "Outcome target is a five-class summary, not a full yardage distribution.",
            "Context effects are predictive and not player or scheme effects.",
            "Bootstrap intervals condition on fitted predictions and selected shrinkage.",
        ],
    }
    all_game_losses: list[GameLoss] = []
    for test_year in range(max(first_year + 1, FIRST_EVALUATION_YEAR), final_year + 1):
        train = [row for row in rows if first_year <= int(row[0]) < test_year]
        test = [row for row in rows if int(row[0]) == test_year]
        if test:
            counts = _fit(train)
            game_losses = _game_losses(test, counts, call_k=selected_call_k, outcome_k=selected_outcome_k)
            report["evaluation_years"].append(_season_report(test_year, game_losses))
            all_game_losses.extend(game_losses)
    if any(season["season"] == PROVISIONAL_EVALUATION_YEAR for season in report["evaluation_years"]):
        report["limitations"].append("The 2026 evaluation describes the current archive snapshot and is provisional.")
    total_plays = sum(season["plays"] for season in report["evaluation_years"])
    report["evaluation_pooled"]["plays"] = total_plays
    for field in ("call_brier_down", "call_brier_context", "outcome_brier_call", "outcome_brier_context"):
        report["evaluation_pooled"][field] = (
            sum(season[field] * season["plays"] for season in report["evaluation_years"]) / total_plays
            if total_plays
            else None
        )
    if all_game_losses:
        report["paired_game_bootstrap"] = _game_bootstrap(all_game_losses)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report
