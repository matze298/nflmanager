"""Compare hierarchical snap scoring with exact-yardline goal context."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import nfl_manager.data.snap.model as _snap_model
from nfl_manager.data.play_config import DEFAULT_CONFIG, SnapModelVersion
from nfl_manager.data.snap.metrics import score_football_metrics
from nfl_manager.data.snap.model import WholePlayOutcomeModel, load_play_records

if TYPE_CHECKING:
    from collections.abc import Sequence

    from nfl_manager.data.play_interfaces import PlayRecord

FIRST_YEAR = 1999
VALIDATION_YEARS = (2016, 2017)
EVALUATION_YEARS = tuple(range(2018, 2027))
SHRINKAGE_K = 200


def compare(source_dir: Path) -> dict[str, object]:
    """Return validation and rolling held-out v1/v2 scoring comparisons."""
    last_year = EVALUATION_YEARS[-1]
    records = load_play_records(source_dir, first_year=FIRST_YEAR, last_year=last_year)
    report: dict[str, object] = {
        "training_start": FIRST_YEAR,
        "validation_years": list(VALIDATION_YEARS),
        "evaluation_years": list(EVALUATION_YEARS),
        "shrinkage_k": SHRINKAGE_K,
        "source_sha256": {
            str(year): hashlib.sha256((source_dir / f"play_by_play_{year}.parquet").read_bytes()).hexdigest()
            for year in range(FIRST_YEAR, last_year + 1)
        },
        "validation": _score_years(records, VALIDATION_YEARS),
        "rolling_evaluation": _score_years(records, EVALUATION_YEARS),
    }
    return report


def _score_years(records: list[PlayRecord], years: Sequence[int]) -> list[dict[str, object]]:
    """Fit each prior-year model and score its next held-out season.

    Returns:
        Season rows with v1 and v2 metrics.
    """
    results: list[dict[str, object]] = []
    field_bin_config = replace(DEFAULT_CONFIG, snap_model_version=SnapModelVersion.FIELD_BINS)
    for season in years:
        training = [record for record in records if record.season < season]
        held_out = [record for record in records if record.season == season]
        v1 = WholePlayOutcomeModel.fit(training, config=field_bin_config)
        v2 = WholePlayOutcomeModel.fit(
            training,
            config=replace(DEFAULT_CONFIG, snap_model_version=SnapModelVersion.EXACT_GOAL_LINE),
        )
        v1_metrics = _metrics(v1, held_out)
        v2_metrics = _metrics(v2, held_out)
        results.append(
            {
                "season": season,
                "training_through": season - 1,
                "plays": len(held_out),
                "v1": v1_metrics,
                "v2": v2_metrics,
                "v2_touchdown_by_goal_distance": _touchdown_by_goal_distance(v2, held_out),
            }
        )
    return results


def _metrics(model: WholePlayOutcomeModel, records: list[PlayRecord]) -> dict[str, float]:
    """Compute play-weighted metrics using shared hierarchy and prediction caches.

    Returns:
        Mean cumulative gain Brier, touchdown Brier and football outcome rates.
    """
    cache: dict[tuple[object, ...], tuple[list[float], list[float]]] = {}
    cumulative_gain_brier = sum(
        _snap_model._yard_brier(model, record, SHRINKAGE_K, cache)  # ruff: ignore[private-member-access] -- reuse the evaluator's scoring implementation.
        for record in records
    ) / len(records)
    football = score_football_metrics(model, records, SHRINKAGE_K)
    return {
        "cumulative_gain_brier": cumulative_gain_brier,
        "touchdown_brier": football["touchdown_brier"],
        "predicted_touchdown_rate": football["predicted_touchdown_rate"],
        "observed_touchdown_rate": football["observed_touchdown_rate"],
        "predicted_mean_yards_mae": football["predicted_mean_yards_mae"],
        "predicted_conversion_rate": football["predicted_conversion_rate"],
        "observed_conversion_rate": football["observed_conversion_rate"],
    }


def _touchdown_by_goal_distance(
    model: WholePlayOutcomeModel,
    records: list[PlayRecord],
) -> dict[str, dict[str, float | int]]:
    """Return v2 touchdown rates inside and outside the exact-yardline range."""
    return {
        "inside_20": _touchdown_rates(
            model,
            [record for record in records if record.yardline_100 <= DEFAULT_CONFIG.field_twenty],
        ),
        "outside_20": _touchdown_rates(
            model,
            [record for record in records if record.yardline_100 > DEFAULT_CONFIG.field_twenty],
        ),
    }


def _touchdown_rates(
    model: WholePlayOutcomeModel,
    records: list[PlayRecord],
) -> dict[str, float | int]:
    """Score predicted and observed touchdown rates for one goal-distance band.

    Returns:
        Play count and play-weighted predicted and observed touchdown rates.
    """
    football = score_football_metrics(model, records, SHRINKAGE_K)
    return {
        "plays": len(records),
        "predicted_touchdown_rate": football["predicted_touchdown_rate"],
        "observed_touchdown_rate": football["observed_touchdown_rate"],
    }


def main() -> None:
    """Print the complete local archive comparison as JSON."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, default=Path("data/raw/pbp"))
    args = parser.parse_args()
    print(json.dumps(compare(args.source_dir), indent=2, sort_keys=True))  # ruff: ignore[print] -- CLI emits its report to stdout.


if __name__ == "__main__":
    main()
