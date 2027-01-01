"""Measure touchdown label and raw-gain disagreement on fixed validation seasons."""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING

from nfl_manager.data.play_config import PlayModelConfig, SnapModelVersion
from nfl_manager.data.snap.model import WholePlayOutcomeModel, load_play_records
from nfl_manager.interfaces.play import SnapState

if TYPE_CHECKING:
    from nfl_manager.data.play_interfaces import PlayRecord

K = 200
BASELINE_CONFIG = PlayModelConfig(snap_model_version=SnapModelVersion.EXACT_GOAL_LINE)
TRAIN_LAST = {2016: 2015, 2017: 2016}
type PoolSummary = tuple[int, tuple[int, ...], tuple[int, ...]]


def components(pool: list[PlayRecord], target: int, cache: dict[int, PoolSummary]) -> tuple[float, float, float]:
    """Return TD label, short-label TD, and non-label reaching-goal masses."""
    total = len(pool)
    key = id(pool)
    if key not in cache:
        cache[key] = (
            sum(r.touchdown for r in pool),
            tuple(sorted(r.yards_gained for r in pool if r.touchdown)),
            tuple(sorted(r.yards_gained for r in pool if not r.touchdown and not (r.interception or r.fumble_lost))),
        )
    td_count, td_gains, other_gains = cache[key]
    return (
        td_count / total,
        bisect_left(td_gains, target) / total,
        (len(other_gains) - bisect_left(other_gains, target)) / total,
    )


def mixture(
    model: WholePlayOutcomeModel,
    state: SnapState,
    call: str,
    target: int,
    cache: dict[int, PoolSummary],
) -> tuple[float, ...]:
    """Return probabilities under the model's exact nested backoff mixture."""
    groups = model.outcome_pools_for(state, call)
    current = components(groups[-1][1], target, cache)
    for _, pool in reversed(groups[:-1]):
        if not pool:
            continue
        child = components(pool, target, cache)
        weight = len(pool) / (len(pool) + K)
        current = tuple(weight * a + (1 - weight) * b for a, b in zip(child, current, strict=True))
    return current


def state_for(record: PlayRecord) -> SnapState:
    """Build the pre-snap key expected by the hierarchical model.

    Returns:
        The record's state values in the model's state type.
    """
    return SnapState(
        record.down,
        record.yards_to_go,
        record.yardline_100,
        record.quarter,
        record.half_seconds_remaining,
        record.score_differential,
    )


def main() -> None:
    """Print per-season held-out decomposition; no post-2017 data is read."""
    all_records = load_play_records(Path("data/raw/pbp"), first_year=1999, last_year=2017)
    by_season: dict[int, list[PlayRecord]] = defaultdict(list)
    for record in all_records:
        by_season[record.season].append(record)
    print(  # ruff: ignore[print] -- research output is the reproducible result.
        "season plays observed_td raw_gain_td donor_label_td donor_td_short donor_td_short_share nonlabel_gain_reaches"
    )
    for season, train_last in TRAIN_LAST.items():
        model = WholePlayOutcomeModel.fit(
            [record for year in range(1999, train_last + 1) for record in by_season[year]], config=BASELINE_CONFIG
        )
        validation = by_season[season]
        totals = [0.0, 0.0, 0.0, 0.0]
        cache: dict[int, PoolSummary] = {}
        observed = 0
        for record in validation:
            label, short, other = mixture(model, state_for(record), record.call, record.yardline_100, cache)
            totals[0] += label - short + other
            totals[1] += label
            totals[2] += short
            totals[3] += other
            observed += record.touchdown and not (record.interception or record.fumble_lost)
        n = len(validation)
        print(  # ruff: ignore[print] -- research output is the reproducible result.
            f"{season} {n} {observed / n:.6f} {totals[0] / n:.6f} {totals[1] / n:.6f} "
            f"{totals[2] / n:.6f} {totals[2] / totals[1]:.6f} {totals[3] / n:.6f}"
        )
    td = [r for r in all_records if r.touchdown]
    short = [r for r in td if r.yards_gained < r.yardline_100]
    print(  # ruff: ignore[print] -- research output is the reproducible result.
        f"archive_1999_2017_td={len(td)} td_gain_short={len(short)} fraction={len(short) / len(td):.6f}"
    )


if __name__ == "__main__":
    main()
