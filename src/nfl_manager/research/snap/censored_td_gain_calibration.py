"""Evaluate a right-censored touchdown gain distribution on validation data."""

from __future__ import annotations

import argparse
import hashlib
import json
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict, cast

from nfl_manager.data.play_config import DEFAULT_CONFIG
from nfl_manager.data.play_interfaces import GameBootstrap, PlayRecord, SnapState
from nfl_manager.data.snap.model import GAIN_THRESHOLDS, WholePlayOutcomeModel, load_play_records, paired_game_bootstrap

if TYPE_CHECKING:
    from collections.abc import Callable

FIRST_YEAR = DEFAULT_CONFIG.first_season
VALIDATION_YEARS = DEFAULT_CONFIG.validation_seasons
FIRST_EVALUATION_YEAR = DEFAULT_CONFIG.first_evaluation_season
LAST_EVALUATION_YEAR = DEFAULT_CONFIG.provisional_season
SHRINKAGE_K = 200
DISTANCE_BANDS = ((21, 50), (51, 80), (81, 99))
CALLS = ("rush", "dropback")
type GameLoss = tuple[int, str, int, float, float]
type PoolPrediction = tuple[list[float], float]
type PoolSummary = tuple[int, int, list[int], list[int], dict[int, float] | None]
type ScoreCache = dict[str, dict[object, object]]


class ScoreReport(TypedDict):
    """Pooled scores and bootstrap inputs for one estimator."""

    plays: int
    outside_20_touchdown_brier: float
    outside_20_cumulative_gain_brier: float
    predicted_touchdown_rate: float
    observed_touchdown_rate: float
    game_losses: list[GameLoss]


def calibrate(source_dir: Path) -> dict[str, object]:
    """Fit the censored candidate on rolling validation, then conditionally evaluate it.

    Validation uses 2016 and 2017, with training ending in the prior season.
    Later seasons are opened only if the censored candidate wins validation and
    passes the cumulative-gain guardrail.

    Returns:
        Validation metrics, uncertainty, selected candidate, and optional held-out results.
    """
    validation_records = load_play_records(source_dir, first_year=FIRST_YEAR, last_year=VALIDATION_YEARS[-1])
    validation = _validate(validation_records)
    report: dict[str, object] = {
        "method": (
            "whole-play distribution with a Kaplan-Meier gain tail; touchdown gains are "
            "right-censored at donor goal distance"
        ),
        "censoring_assumption": (
            "within each existing call/down/distance/field/time/score pool, donor goal-distance "
            "censoring is independent of latent gain length"
        ),
        "support_limitation": (
            "continuation beyond the donor goal line is not observed; field position may make "
            "censoring informative within broad outside-20 bins, so the estimate is exploratory"
        ),
        "training_start": FIRST_YEAR,
        "validation_years": list(VALIDATION_YEARS),
        "shrinkage_k": SHRINKAGE_K,
        "selection_metric": "pooled outside-20 touchdown Brier",
        "gain_guardrail": "physically capped outside-20 cumulative gain Brier must not exceed the same baseline metric",
        "gain_metric_definition": (
            "both models score non-turnover gains clamped to the recipient field bounds; "
            "turnover gains remain unchanged"
        ),
        "input_sha256": {
            str(year): hashlib.sha256((source_dir / f"play_by_play_{year}.parquet").read_bytes()).hexdigest()
            for year in range(FIRST_YEAR, VALIDATION_YEARS[-1] + 1)
        },
        **validation,
    }
    if validation["selected_candidate"] == "censored_kaplan_meier":
        evaluation_records = load_play_records(source_dir, first_year=FIRST_YEAR, last_year=LAST_EVALUATION_YEAR)
        report["evaluation_input_sha256"] = {
            str(year): hashlib.sha256((source_dir / f"play_by_play_{year}.parquet").read_bytes()).hexdigest()
            for year in range(FIRST_YEAR, LAST_EVALUATION_YEAR + 1)
        }
        report["evaluation"] = _evaluate_selected(evaluation_records)
    else:
        report["evaluation"] = {
            "status": "not_run",
            "reason": "the censored candidate did not win validation and pass the gain guardrail",
            "seasons": [FIRST_EVALUATION_YEAR, LAST_EVALUATION_YEAR],
        }
    return report


def _validate(records: list[PlayRecord]) -> dict[str, object]:  # ruff: ignore[too-many-locals] -- one-pass fold aggregation keeps paired metrics aligned.
    """Compare current and censored distributions on the prescribed folds.

    Returns:
        Fold scores, selection, paired game uncertainty, and training support.

    Raises:
        ValueError: A validation season lacks training or held-out plays.
    """
    by_season: dict[int, list[PlayRecord]] = defaultdict(list)
    for record in records:
        by_season[record.season].append(record)
    baseline_losses: list[GameLoss] = []
    censored_losses: list[GameLoss] = []
    fold_reports: list[dict[str, object]] = []
    train_censored_donors = 0
    train_nonturnover_records = 0
    for season in VALIDATION_YEARS:
        training = [record for year in range(FIRST_YEAR, season) for record in by_season[year]]
        held_out = [record for record in by_season[season] if record.yardline_100 > DEFAULT_CONFIG.field_twenty]
        if not training or not held_out:
            msg = f"Validation season {season} lacks training or outside-20 held-out plays."
            raise ValueError(msg)
        model = WholePlayOutcomeModel.fit(training)
        score_cache = _new_score_cache()
        baseline = _score(model, held_out, censored=False, cache=score_cache)
        censored = _score(model, held_out, censored=True, cache=score_cache)
        baseline_losses.extend(baseline["game_losses"])
        censored_losses.extend(censored["game_losses"])
        train_censored_donors += sum(
            record.touchdown and not (record.interception or record.fumble_lost) for record in training
        )
        train_nonturnover_records += sum(not (record.interception or record.fumble_lost) for record in training)
        fold_reports.append(
            {
                "season": season,
                "training_through": season - 1,
                "outside_20_plays": len(held_out),
                "baseline": _strip_game_losses(baseline),
                "censored_kaplan_meier": _strip_game_losses(censored),
                "distance_bands": _score_slices(model, held_out, score_cache),
                "calls": _score_slices(model, held_out, score_cache, lambda r: r.call),
            }
        )
    baseline_summary = _aggregate_fold_scores(fold_reports, "baseline")
    censored_summary = _aggregate_fold_scores(fold_reports, "censored_kaplan_meier")
    selected, td_pass, gain_pass = _select_candidate(baseline_summary, censored_summary)
    return {
        "selected_candidate": selected,
        "folds": fold_reports,
        "pooled_validation": {
            "baseline": baseline_summary,
            "censored_kaplan_meier": censored_summary,
            "censored_candidate_passes_touchdown_and_gain_guardrails": td_pass and gain_pass,
            "touchdown_brier_pass": td_pass,
            "gain_brier_pass": gain_pass,
            "selected_candidate": selected,
        },
        "uncertainty": {
            "touchdown_brier_candidate_minus_baseline": _bootstrap_delta(
                _paired_losses(baseline_losses, censored_losses, "touchdown")
            ),
            "cumulative_gain_brier_candidate_minus_baseline": _bootstrap_delta(
                _paired_losses(baseline_losses, censored_losses, "gain")
            ),
        },
        "training_support": {
            "rolling_fold_censored_touchdown_donors": train_censored_donors,
            "rolling_fold_nonturnover_records": train_nonturnover_records,
        },
    }


def _evaluate_selected(records: list[PlayRecord]) -> dict[str, object]:
    """Evaluate the selected censored estimator on later rolling seasons.

    Returns:
        Per-season paired metrics and game-bootstrap intervals.
    """
    by_season: dict[int, list[PlayRecord]] = defaultdict(list)
    for record in records:
        by_season[record.season].append(record)
    seasons: list[dict[str, object]] = []
    baseline_losses: list[GameLoss] = []
    censored_losses: list[GameLoss] = []
    for season in range(FIRST_EVALUATION_YEAR, LAST_EVALUATION_YEAR + 1):
        training = [record for year in range(FIRST_YEAR, season) for record in by_season[year]]
        held_out = [record for record in by_season[season] if record.yardline_100 > DEFAULT_CONFIG.field_twenty]
        if not held_out:
            continue
        model = WholePlayOutcomeModel.fit(training)
        score_cache = _new_score_cache()
        baseline = _score(model, held_out, censored=False, cache=score_cache)
        censored = _score(model, held_out, censored=True, cache=score_cache)
        baseline_losses.extend(baseline["game_losses"])
        censored_losses.extend(censored["game_losses"])
        seasons.append(
            {
                "season": season,
                "training_through": season - 1,
                "provisional": season == LAST_EVALUATION_YEAR,
                "baseline": _strip_game_losses(baseline),
                "censored_kaplan_meier": _strip_game_losses(censored),
                "distance_bands": _score_slices(model, held_out, score_cache),
                "calls": _score_slices(model, held_out, score_cache, lambda r: r.call),
            }
        )
    return {
        "seasons": seasons,
        "paired_game_bootstrap": {
            "touchdown_brier": _bootstrap_delta(_paired_losses(baseline_losses, censored_losses, "touchdown")),
            "cumulative_gain_brier": _bootstrap_delta(_paired_losses(baseline_losses, censored_losses, "gain")),
        },
    }


def _score(  # ruff: ignore[too-many-locals] -- aggregate paired metrics in one pass.
    model: WholePlayOutcomeModel,
    records: list[PlayRecord],
    *,
    censored: bool,
    cache: ScoreCache,
) -> ScoreReport:
    """Score paired touchdown and physically capped gain probabilities.

    Returns:
        Pooled scores and per-game loss sums.
    """
    sums = {"td_brier": 0.0, "gain_brier": 0.0, "predicted_td": 0.0, "observed_td": 0.0}
    by_game: dict[str, list[float]] = defaultdict(lambda: [0.0, 0.0, 0.0])
    predictions = cast("dict[tuple[object, ...], tuple[list[float], float]]", cache["state_predictions"])
    for record in records:
        state = _state(record)
        key = (*_state_key(record), censored)
        if key not in predictions:
            probabilities = _mixture_tails(model, state, record.call, censored=censored, cache=cache)
            td_probability = _mixture_touchdown(model, state, record.call, censored=censored, cache=cache)
            predictions[key] = probabilities, td_probability
        tails, predicted_td = predictions[key]
        observed_td = float(record.touchdown and not (record.interception or record.fumble_lost))
        actual_gain = _physical_gain(record, state)
        td_loss = (predicted_td - observed_td) ** 2
        gain_loss = sum(
            (probability - float(actual_gain >= threshold)) ** 2
            for probability, threshold in zip(tails, GAIN_THRESHOLDS, strict=True)
        )
        sums["td_brier"] += td_loss
        sums["gain_brier"] += gain_loss
        sums["predicted_td"] += predicted_td
        sums["observed_td"] += observed_td
        per_game = by_game[record.game_id]
        per_game[0] += td_loss
        per_game[1] += gain_loss
        per_game[2] += 1
    count = len(records)
    season = records[0].season if records else 0
    return {
        "plays": count,
        "outside_20_touchdown_brier": sums["td_brier"] / count,
        "outside_20_cumulative_gain_brier": sums["gain_brier"] / count,
        "predicted_touchdown_rate": sums["predicted_td"] / count,
        "observed_touchdown_rate": sums["observed_td"] / count,
        "game_losses": [
            (season, game_id, int(values[2]), values[0], values[1]) for game_id, values in sorted(by_game.items())
        ],
    }


def _mixture_tails(
    model: WholePlayOutcomeModel,
    state: SnapState,
    call: str,
    *,
    censored: bool,
    cache: ScoreCache,
) -> list[float]:
    """Mix per-pool tail estimates with the sampler's fixed-k hierarchy.

    Returns:
        One predicted gain-reaching probability for each configured threshold.
    """
    pools = model.outcome_pools_for(state, call)
    # The call-only pool is the parent's empirical tail distribution.
    parent, _ = _pool_prediction(pools[-1][1], state.yardline_100, censored=censored, cache=cache)
    for _, pool in reversed(pools[:-1]):
        if not pool:
            continue
        child, _ = _pool_prediction(pool, state.yardline_100, censored=censored, cache=cache)
        weight = len(pool) / (len(pool) + SHRINKAGE_K)
        parent = [weight * left + (1 - weight) * right for left, right in zip(child, parent, strict=True)]
    return parent


def _mixture_touchdown(
    model: WholePlayOutcomeModel,
    state: SnapState,
    call: str,
    *,
    censored: bool,
    cache: ScoreCache,
) -> float:
    """Mix the same non-turnover tail at the recipient goal line.

    Returns:
        Predicted touchdown probability from the non-turnover gain tail.
    """
    pools = model.outcome_pools_for(state, call)
    parent = _pool_prediction(pools[-1][1], state.yardline_100, censored=censored, cache=cache)[1]
    for _, pool in reversed(pools[:-1]):
        if pool:
            child = _pool_prediction(pool, state.yardline_100, censored=censored, cache=cache)[1]
            weight = len(pool) / (len(pool) + SHRINKAGE_K)
            parent = weight * child + (1 - weight) * parent
    return parent


def _pool_prediction(  # ruff: ignore[too-many-locals] -- compute one cached pool distribution and tail.
    records: list[PlayRecord],
    yardline: int,
    *,
    censored: bool,
    cache: ScoreCache,
) -> PoolPrediction:
    """Return physically capped gain tails and TD probability for one pool.

    Returns:
        Gain-reaching probabilities and touchdown probability for this pool.

    Raises:
        ValueError: A censored prediction is requested without a survival table.
    """
    summary_cache = cast("dict[tuple[int, bool], PoolSummary]", cache["pool_summaries"])
    prediction_cache = cast("dict[tuple[int, int, bool], PoolPrediction]", cache["pool_predictions"])
    prediction_key = id(records), yardline, censored
    if prediction_key in prediction_cache:
        return prediction_cache[prediction_key]
    summary_key = id(records), censored
    if summary_key in summary_cache:
        count, n_nonturnover, turnover_gains, nonturnover_gains, survival = summary_cache[summary_key]
    else:
        count = len(records)
        turnover_gains = sorted(r.yards_gained for r in records if r.interception or r.fumble_lost)
        nonturnover = [r for r in records if not (r.interception or r.fumble_lost)]
        n_nonturnover = len(nonturnover)
        nonturnover_gains = sorted(record.yards_gained for record in nonturnover)
        survival = _kaplan_meier(nonturnover) if censored else None
        summary_cache[summary_key] = (count, n_nonturnover, turnover_gains, nonturnover_gains, survival)
    lower_bound = yardline - 100
    result: list[float] = []
    for threshold in GAIN_THRESHOLDS:
        turnover_mass = (len(turnover_gains) - bisect_left(turnover_gains, threshold)) / count
        if threshold <= lower_bound:
            nonturnover_mass = n_nonturnover / count
        elif threshold > yardline:
            nonturnover_mass = 0.0
        elif censored:
            if survival is None:
                msg = "Censored gain estimates require a Kaplan-Meier survival table."
                raise ValueError(msg)
            nonturnover_mass = n_nonturnover * survival[threshold] / count
        else:
            nonturnover_mass = (n_nonturnover - bisect_left(nonturnover_gains, threshold)) / count
        result.append(turnover_mass + nonturnover_mass)
    if censored:
        if survival is None:
            msg = "Censored touchdown estimates require a Kaplan-Meier survival table."
            raise ValueError(msg)
        td_probability = n_nonturnover * survival[yardline] / count
    else:
        td_probability = (n_nonturnover - bisect_left(nonturnover_gains, yardline)) / count
    prediction_cache[prediction_key] = result, td_probability
    return prediction_cache[prediction_key]


def _kaplan_meier(records: list[PlayRecord]) -> dict[int, float]:
    """Estimate P(latent gain >= threshold) with touchdown gains right-censored.

    A non-touchdown non-turnover gain is an observed event. A touchdown is
    censored at its donor yardline, because its uncapped continuation is unknown.
    At threshold t, only events strictly before t reduce survival, so an event
    exactly at t remains in the P(Y >= t) tail. The estimate is conditional on
    the supplied hierarchy pool and assumes censoring is non-informative there.

    Returns:
        Survival probability at every configured integer gain threshold.
    """
    events: dict[int, int] = defaultdict(int)
    censors: dict[int, int] = defaultdict(int)
    for record in records:
        if record.touchdown:
            censors[record.yardline_100] += 1
        else:
            events[record.yards_gained] += 1
    risk = len(records)
    survival = 1.0
    result: dict[int, float] = {}
    times = sorted(events.keys() | censors.keys())
    cursor = 0
    for threshold in GAIN_THRESHOLDS:
        while cursor < len(times) and times[cursor] < threshold:
            time = times[cursor]
            event_count = events.get(time, 0)
            censor_count = censors.get(time, 0)
            if event_count and risk:
                survival *= (risk - event_count) / risk
            risk -= event_count + censor_count
            cursor += 1
        result[threshold] = max(0.0, survival)
    return result


def _score_slices(
    model: WholePlayOutcomeModel,
    records: list[PlayRecord],
    cache: ScoreCache,
    group: Callable[[PlayRecord], str] | None = None,
) -> dict[str, object]:
    """Report baseline and censored scores by distance or call.

    Returns:
        Paired reports for each populated distance band or call type.
    """
    if group is None:
        groups = {
            f"{lower}_{upper}": [record for record in records if lower <= record.yardline_100 <= upper]
            for lower, upper in DISTANCE_BANDS
        }
    else:
        groups = {call: [record for record in records if group(record) == call] for call in CALLS}
    return {
        key: {
            "baseline": _strip_game_losses(_score(model, subset, censored=False, cache=cache)),
            "censored_kaplan_meier": _strip_game_losses(_score(model, subset, censored=True, cache=cache)),
        }
        for key, subset in groups.items()
        if subset
    }


def _new_score_cache() -> ScoreCache:
    """Create bounded-by-validation caches shared by every score slice.

    Returns:
        State predictions, fitted pool summaries, and pool/goal-line predictions.
    """
    return {"state_predictions": {}, "pool_summaries": {}, "pool_predictions": {}}


def _aggregate_fold_scores(folds: list[dict[str, object]], candidate_key: str) -> dict[str, float]:
    """Pool per-play validation losses without averaging fold rates equally.

    Returns:
        Pooled Brier scores and touchdown rates for one candidate.
    """
    plays = sum(cast("int", fold["outside_20_plays"]) for fold in folds)
    reports = [cast("ScoreReport", fold[candidate_key]) for fold in folds]
    return {
        "outside_20_plays": plays,
        "outside_20_touchdown_brier": sum(report["outside_20_touchdown_brier"] * report["plays"] for report in reports)
        / plays,
        "outside_20_cumulative_gain_brier": sum(
            report["outside_20_cumulative_gain_brier"] * report["plays"] for report in reports
        )
        / plays,
        "predicted_touchdown_rate": sum(report["predicted_touchdown_rate"] * report["plays"] for report in reports)
        / plays,
        "observed_touchdown_rate": sum(report["observed_touchdown_rate"] * report["plays"] for report in reports)
        / plays,
    }


def _select_candidate(
    baseline: dict[str, float],
    candidate: dict[str, float],
) -> tuple[str, bool, bool]:
    """Select the censored estimator only on a strict TD win within the gain guardrail.

    Returns:
        Selected model name, touchdown pass flag, and gain guardrail flag.
    """
    td_pass = candidate["outside_20_touchdown_brier"] < baseline["outside_20_touchdown_brier"]
    gain_pass = candidate["outside_20_cumulative_gain_brier"] <= baseline["outside_20_cumulative_gain_brier"]
    selected = "censored_kaplan_meier" if td_pass and gain_pass else "through_20_baseline"
    return selected, td_pass, gain_pass


def _strip_game_losses(report: ScoreReport) -> dict[str, object]:
    """Remove internal bootstrap rows from a public score report.

    Returns:
        The score report without internal per-game loss sums.
    """
    return {key: value for key, value in report.items() if key != "game_losses"}


def _paired_losses(baseline: list[GameLoss], candidate: list[GameLoss], metric: str) -> list[GameLoss]:
    """Build paired game sums for the existing stratified bootstrap helper.

    Returns:
        One baseline and candidate loss pair per season and game.
    """
    baseline_by_game = {
        (season, game_id): (plays, td_sum, gain_sum) for season, game_id, plays, td_sum, gain_sum in baseline
    }
    candidate_by_game = {
        (season, game_id): (plays, td_sum, gain_sum) for season, game_id, plays, td_sum, gain_sum in candidate
    }
    return [
        (
            season,
            game_id,
            baseline_values[0],
            baseline_values[1 if metric == "touchdown" else 2],
            candidate_by_game[season, game_id][1 if metric == "touchdown" else 2],
        )
        for (season, game_id), baseline_values in sorted(baseline_by_game.items())
    ]


def _bootstrap_delta(losses: list[GameLoss]) -> GameBootstrap:
    """Return a paired bootstrap with the candidate-minus-baseline meaning.

    Returns:
        A season-stratified 95% game bootstrap report with a clear delta label.
    """
    report = paired_game_bootstrap(losses)
    report["delta_definition"] = "right-censored Kaplan-Meier minus through-20 baseline"
    return report


def _state(record: PlayRecord) -> SnapState:
    """Create the model state corresponding to a historical play.

    Returns:
        The historical play's pre-snap state.
    """
    return SnapState(
        record.down,
        record.yards_to_go,
        record.yardline_100,
        record.quarter,
        record.half_seconds_remaining,
        record.score_differential,
    )


def _state_key(record: PlayRecord) -> tuple[object, ...]:
    """Return the state dimensions used by the outcome hierarchy.

    Returns:
        A cache key that also distinguishes recipient goal distances.
    """
    half = "late" if record.half_seconds_remaining <= DEFAULT_CONFIG.late_half_seconds else "early"
    score = "trailing" if record.score_differential < 0 else "leading" if record.score_differential > 0 else "tied"
    return (
        record.call,
        record.down,
        DEFAULT_CONFIG.distance_bin(record.yards_to_go),
        DEFAULT_CONFIG.field_bin(record.yardline_100),
        half,
        score,
        record.yardline_100,
    )


def _physical_gain(record: PlayRecord, state: SnapState) -> int:
    """Cap non-turnover gain at the recipient field boundaries.

    Returns:
        The gain after applying the same field caps as the sampler.
    """
    if record.interception or record.fumble_lost:
        return record.yards_gained
    return max(state.yardline_100 - 100, min(state.yardline_100, record.yards_gained))


def main() -> None:
    """Print the rolling validation report as JSON."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=Path("data/raw/pbp"))
    args = parser.parse_args()
    print(json.dumps(calibrate(args.source_dir), indent=2, sort_keys=True))  # ruff: ignore[print] -- CLI emits a reproducible report.


if __name__ == "__main__":
    main()
