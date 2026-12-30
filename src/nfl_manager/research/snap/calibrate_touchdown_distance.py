"""Select and evaluate wider exact-yardline touchdown context."""

from __future__ import annotations

import argparse
import hashlib
import json
import operator
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import nfl_manager.data.snap.model as _snap_model
from nfl_manager.data.play_config import DEFAULT_CONFIG, SnapModelVersion
from nfl_manager.data.snap.metrics import score_football_metrics, score_touchdown_brier_by_game
from nfl_manager.data.snap.model import WholePlayOutcomeModel, load_play_records, paired_game_bootstrap

if TYPE_CHECKING:
    from nfl_manager.data.play_interfaces import GameBootstrap, PlayRecord

FIRST_YEAR = DEFAULT_CONFIG.first_season
VALIDATION_YEARS = DEFAULT_CONFIG.validation_seasons
EVALUATION_YEARS = tuple(range(DEFAULT_CONFIG.first_evaluation_season, DEFAULT_CONFIG.provisional_season + 1))
CALIBRATION_K = 200
BASELINE_VERSION = SnapModelVersion.EXACT_GOAL_LINE
CANDIDATE_VERSIONS = (
    SnapModelVersion.EXACT_GOAL_LINE,
    SnapModelVersion.EXACT_GOAL_LINE_50,
    SnapModelVersion.EXACT_GOAL_LINE_99,
)
DISTANCE_BANDS = ((21, 50), (51, 80), (81, 99))


def calibrate(source_dir: Path) -> dict[str, object]:
    """Select an exact-yardline limit on validation, then evaluate held-out seasons.

    Selection uses only 2016 and 2017, with each model trained on earlier
    seasons. Held-out 2018-2026 results are calculated only after selection.

    Returns:
        Validation selection, rolling held-out metrics, and paired bootstrap intervals.
    """
    last_year = EVALUATION_YEARS[-1]
    records = load_play_records(source_dir, first_year=FIRST_YEAR, last_year=last_year)
    validation, selected_version = validate_candidates(records)
    evaluation, td_losses, gain_losses = _evaluate_selected(records, selected_version)
    return {
        "method": "rolling whole-play outcome model; exact-yardline limit selected on validation only",
        "training_start": FIRST_YEAR,
        "validation_years": list(VALIDATION_YEARS),
        "evaluation_years": list(EVALUATION_YEARS),
        "shrinkage_k": CALIBRATION_K,
        "selection_metric": "pooled outside-20 touchdown Brier",
        "guardrail": "pooled outside-20 cumulative gain Brier must not exceed the through-20 candidate",
        "tie_break": "prefer the smaller exact-yardline limit (the current through-20 version wins ties)",
        "input_sha256": {
            str(year): hashlib.sha256((source_dir / f"play_by_play_{year}.parquet").read_bytes()).hexdigest()
            for year in range(FIRST_YEAR, last_year + 1)
        },
        "validation": validation,
        "selected_model_version": selected_version.value,
        "evaluation": evaluation,
        "paired_game_bootstrap": {
            "outside_20_touchdown_brier": _bootstrap_report(td_losses, "selected minus through-20"),
            "outside_20_cumulative_gain_brier": _bootstrap_report(gain_losses, "selected minus through-20"),
        },
    }


def _evaluate_selected(
    records: list[PlayRecord],
    selected_version: SnapModelVersion,
) -> tuple[list[dict[str, object]], list[tuple[int, str, int, float, float]], list[tuple[int, str, int, float, float]]]:
    """Score the selected version against through-20 on later held-out seasons.

    Returns:
        Season metrics and paired touchdown and gain game losses.
    """
    selected_config = replace(DEFAULT_CONFIG, snap_model_version=selected_version)
    baseline_config = replace(DEFAULT_CONFIG, snap_model_version=BASELINE_VERSION)
    evaluation: list[dict[str, object]] = []
    td_losses: list[tuple[int, str, int, float, float]] = []
    gain_losses: list[tuple[int, str, int, float, float]] = []
    for season in EVALUATION_YEARS:
        training = [record for record in records if record.season < season]
        held_out = [record for record in records if record.season == season]
        if not held_out:
            continue
        baseline = WholePlayOutcomeModel.fit(training, config=baseline_config)
        selected = WholePlayOutcomeModel.fit(training, config=selected_config)
        outside = [record for record in held_out if record.yardline_100 > DEFAULT_CONFIG.field_twenty]
        td_losses.extend(
            _paired_losses(
                season,
                score_touchdown_brier_by_game(baseline, outside, CALIBRATION_K),
                score_touchdown_brier_by_game(selected, outside, CALIBRATION_K),
            )
        )
        gain_losses.extend(
            _paired_losses(season, _game_gain_brier(baseline, outside), _game_gain_brier(selected, outside))
        )
        evaluation.append(_season_metrics(season, outside, baseline, selected))
    return evaluation, td_losses, gain_losses


def _season_metrics(
    season: int,
    outside: list[PlayRecord],
    baseline: WholePlayOutcomeModel,
    selected: WholePlayOutcomeModel,
) -> dict[str, object]:
    """Score aggregate and distance-band outcomes for one evaluation season.

    Returns:
        Paired baseline and selected outcome metrics by band.
    """
    bands = {
        f"{lower}_{upper}": {
            "plays": len(band_records),
            "baseline": _band_metrics(baseline, band_records),
            "selected": _band_metrics(selected, band_records),
        }
        for lower, upper in DISTANCE_BANDS
        if (band_records := [r for r in outside if lower <= r.yardline_100 <= upper])
    }
    return {
        "season": season,
        "training_through": season - 1,
        "provisional": season == DEFAULT_CONFIG.provisional_season,
        "outside_20_plays": len(outside),
        "baseline": _band_metrics(baseline, outside),
        "selected": _band_metrics(selected, outside),
        "distance_bands": bands,
    }


def validate_candidates(records: list[PlayRecord]) -> tuple[dict[str, object], SnapModelVersion]:
    """Score all limits on rolling validation folds and choose one.

    Returns:
        Candidate scores and the selected typed model version.

    Raises:
        ValueError: A validation season lacks eligible training or held-out plays.
    """
    sums = {version: {"touchdown": 0.0, "gain": 0.0, "plays": 0} for version in CANDIDATE_VERSIONS}
    folds: list[dict[str, int]] = []
    for season in VALIDATION_YEARS:
        training = [record for record in records if record.season < season]
        held_out = [record for record in records if record.season == season]
        if not training or not held_out:
            msg = f"Validation season {season} lacks training or eligible held-out plays."
            raise ValueError(msg)
        outside = [record for record in held_out if record.yardline_100 > DEFAULT_CONFIG.field_twenty]
        folds.append({"season": season, "training_through": season - 1, "outside_20_plays": len(outside)})
        for version in CANDIDATE_VERSIONS:
            config = replace(DEFAULT_CONFIG, snap_model_version=version)
            model = WholePlayOutcomeModel.fit(training, config=config)
            gain_cache: dict[tuple[object, ...], tuple[list[float], list[float]]] = {}
            sums[version]["gain"] += sum(
                _snap_model._yard_brier(model, record, CALIBRATION_K, gain_cache)  # ruff: ignore[private-member-access] -- reuse the evaluator's production gain score.
                for record in outside
            )
            metrics = score_football_metrics(model, outside, CALIBRATION_K)
            sums[version]["touchdown"] += metrics["touchdown_brier"] * len(outside)
            sums[version]["plays"] += len(outside)
    candidate_scores = []
    for version in CANDIDATE_VERSIONS:
        count = sums[version]["plays"]
        candidate_scores.append(
            {
                "model_version": version.value,
                "exact_yardline_limit": version.exact_goal_line_limit,
                "outside_20_touchdown_brier": sums[version]["touchdown"] / count,
                "outside_20_cumulative_gain_brier": sums[version]["gain"] / count,
                "passes_gain_guardrail": sums[version]["gain"] <= sums[BASELINE_VERSION]["gain"],
            }
        )
    eligible = [row for row in candidate_scores if row["passes_gain_guardrail"]]
    selected = min(
        eligible,
        key=operator.itemgetter("outside_20_touchdown_brier", "exact_yardline_limit"),
    )
    selected_version = next(version for version in CANDIDATE_VERSIONS if version.value == selected["model_version"])
    return (
        {
            "folds": folds,
            "candidate_scores": candidate_scores,
            "pooled_outside_20_plays": sum(int(row["outside_20_plays"]) for row in folds),
        },
        selected_version,
    )


def _band_metrics(model: WholePlayOutcomeModel, records: list[PlayRecord]) -> dict[str, float]:
    """Return calibrated outcome metrics for a goal-distance band."""
    metrics = score_football_metrics(model, records, CALIBRATION_K)
    cache: dict[tuple[object, ...], tuple[list[float], list[float]]] = {}
    gain_brier = sum(
        _snap_model._yard_brier(model, record, CALIBRATION_K, cache)  # ruff: ignore[private-member-access] -- reuse the evaluator's production gain score.
        for record in records
    ) / len(records)
    return {
        "touchdown_brier": metrics["touchdown_brier"],
        "predicted_touchdown_rate": metrics["predicted_touchdown_rate"],
        "observed_touchdown_rate": metrics["observed_touchdown_rate"],
        "cumulative_gain_brier": gain_brier,
        "predicted_mean_yards_mae": metrics["predicted_mean_yards_mae"],
        "predicted_conversion_rate": metrics["predicted_conversion_rate"],
        "observed_conversion_rate": metrics["observed_conversion_rate"],
    }


def _game_gain_brier(
    model: WholePlayOutcomeModel,
    records: list[PlayRecord],
) -> dict[str, tuple[int, float]]:
    """Return cumulative gain Brier counts and sums by game."""
    cache: dict[tuple[object, ...], tuple[list[float], list[float]]] = {}
    games: dict[str, tuple[int, float]] = {}
    for record in records:
        loss = _snap_model._yard_brier(model, record, CALIBRATION_K, cache)  # ruff: ignore[private-member-access] -- reuse the evaluator's production gain score.
        plays, score = games.get(record.game_id, (0, 0.0))
        games[record.game_id] = (plays + 1, score + loss)
    return games


def _paired_losses(
    season: int,
    baseline: dict[str, tuple[int, float]],
    selected: dict[str, tuple[int, float]],
) -> list[tuple[int, str, int, float, float]]:
    """Pair each game's baseline and selected score sums.

    Returns:
        Paired game rows in the input format expected by the bootstrap helper.

    Raises:
        ValueError: A game's baseline and selected play counts differ.
    """
    losses = []
    for game_id, (plays, baseline_sum) in baseline.items():
        selected_plays, selected_sum = selected[game_id]
        if plays != selected_plays:
            msg = f"Paired game {game_id} has different play counts."
            raise ValueError(msg)
        losses.append((season, game_id, plays, baseline_sum, selected_sum))
    return losses


def _bootstrap_report(
    losses: list[tuple[int, str, int, float, float]],
    delta_definition: str,
) -> GameBootstrap:
    """Return a paired, season-stratified 95% game bootstrap report."""
    report = paired_game_bootstrap(losses)
    report["delta_definition"] = delta_definition
    return report


def main() -> None:
    """Print the complete local archive calibration as JSON."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=Path("data/raw/pbp"))
    args = parser.parse_args()
    print(json.dumps(calibrate(args.source_dir), indent=2, sort_keys=True))  # ruff: ignore[print] -- CLI emits its report to stdout.


if __name__ == "__main__":
    main()
