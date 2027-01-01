"""Football interpretation metrics for held-out snap predictions."""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from typing import TYPE_CHECKING

from nfl_manager.data.snap.kaplan_meier import survival_by_threshold
from nfl_manager.data.snap.model import GAIN_THRESHOLDS
from nfl_manager.interfaces.play import SnapState

if TYPE_CHECKING:
    from nfl_manager.data.play_interfaces import FootballMetrics, PlayRecord
    from nfl_manager.data.snap.model import WholePlayOutcomeModel

EXPLOSIVE_YARDS = 20
THIRD_DOWN = 3
THIRD_AND_SIX = 6


@dataclass(frozen=True)
class _Summary:
    """Outcome moments used by the exact nested empirical mixture."""

    count: int
    yards: float
    sacks: float
    turnovers: float
    explosive: float
    non_turnover_gains: tuple[int, ...]
    turnover_gains: tuple[int, ...]
    survival: dict[int, float] | None


def score_football_metrics(  # ruff: ignore[too-many-locals] -- one-pass accumulators avoid rescanning held-out plays.
    model: WholePlayOutcomeModel,
    records: list[PlayRecord],
    shrinkage_k: int,
) -> FootballMetrics:
    """Summarize predicted and observed football outcomes on held-out snaps.

    Predictions use the same nested empirical mixture and shrinkage as the
    cumulative gain evaluator. Conversion and explosive predictions are
    derived from gain support at each snap's line-to-gain and 20-yard cutoffs.
    Predicted touchdowns use gain reaching the goal line; observed touchdowns
    use the play-by-play touchdown label.

    Returns:
        Rates and yards summaries on the supplied held-out cohort.
    """
    pool_cache: dict[tuple[int, bool], _Summary] = {}
    prediction_cache: dict[tuple[object, ...], _Prediction] = {}
    predicted_yards = observed_yards = predicted_conversion = observed_conversion = 0.0
    predicted_mae = 0.0
    touchdown_brier = 0.0
    predicted_sack = observed_sack = predicted_turnover = observed_turnover = 0.0
    predicted_explosive = observed_explosive = predicted_td = observed_td = 0.0
    third_six_n = third_six_converted = third_six_predicted = 0
    for record in records:
        state = SnapState(
            record.down,
            record.yards_to_go,
            record.yardline_100,
            record.quarter,
            record.half_seconds_remaining,
            record.score_differential,
        )
        key = (
            record.call,
            state.down,
            state.yards_to_go,
            state.yardline_100,
            state.quarter,
            state.seconds_remaining,
            state.score_differential,
        )
        summaries = prediction_cache.get(key)
        if summaries is None:
            summaries = _mixture_summary(model, state, record.call, shrinkage_k, pool_cache)
            prediction_cache[key] = summaries
        predicted_yards += summaries.yards
        predicted_mae += abs(summaries.yards - record.yards_gained)
        observed_yards += record.yards_gained
        predicted_conversion += summaries.conversion
        observed_conversion += record.yards_gained >= record.yards_to_go and not (
            record.interception or record.fumble_lost
        )
        predicted_sack += summaries.sacks
        observed_sack += record.sack
        predicted_turnover += summaries.turnovers
        observed_turnover += record.interception or record.fumble_lost
        predicted_explosive += summaries.explosive
        observed_explosive += record.yards_gained >= EXPLOSIVE_YARDS
        predicted_td += summaries.touchdowns
        observed_touchdown = record.touchdown and not (record.interception or record.fumble_lost)
        observed_td += observed_touchdown
        touchdown_brier += (summaries.touchdowns - observed_touchdown) ** 2
        if record.down == THIRD_DOWN and record.yards_to_go == THIRD_AND_SIX:
            third_six_n += 1
            third_six_converted += record.yards_gained >= record.yards_to_go and not (
                record.interception or record.fumble_lost
            )
            third_six_predicted += summaries.conversion
    count = len(records)
    third_six_predicted_rate: float | None = third_six_predicted / third_six_n if third_six_n else None
    third_six_observed_rate: float | None = third_six_converted / third_six_n if third_six_n else None
    return {
        "predicted_mean_yards": predicted_yards / count,
        "observed_mean_yards": observed_yards / count,
        "predicted_mean_yards_mae": predicted_mae / count,
        "predicted_conversion_rate": predicted_conversion / count,
        "observed_conversion_rate": observed_conversion / count,
        "predicted_sack_rate": predicted_sack / count,
        "observed_sack_rate": observed_sack / count,
        "predicted_turnover_rate": predicted_turnover / count,
        "observed_turnover_rate": observed_turnover / count,
        "predicted_explosive_rate": predicted_explosive / count,
        "observed_explosive_rate": observed_explosive / count,
        "predicted_touchdown_rate": predicted_td / count,
        "observed_touchdown_rate": observed_td / count,
        "touchdown_brier": touchdown_brier / count,
        "third_and_six_plays": float(third_six_n),
        "third_and_six_predicted_conversion_rate": third_six_predicted_rate,
        "third_and_six_observed_conversion_rate": third_six_observed_rate,
    }


def score_touchdown_brier_by_game(
    model: WholePlayOutcomeModel,
    records: list[PlayRecord],
    shrinkage_k: int,
) -> dict[str, tuple[int, float]]:
    """Return play counts and touchdown Brier sums grouped by game.

    The grouped sums support paired game-level uncertainty estimates while
    reusing the whole-play model's touchdown probability calculation.
    """
    pool_cache: dict[tuple[int, bool], _Summary] = {}
    prediction_cache: dict[tuple[object, ...], _Prediction] = {}
    games: dict[str, tuple[int, float]] = {}
    for record in records:
        state = SnapState(
            record.down,
            record.yards_to_go,
            record.yardline_100,
            record.quarter,
            record.half_seconds_remaining,
            record.score_differential,
        )
        key = (
            record.call,
            state.down,
            state.yards_to_go,
            state.yardline_100,
            state.quarter,
            state.seconds_remaining,
            state.score_differential,
        )
        prediction = prediction_cache.get(key)
        if prediction is None:
            prediction = _mixture_summary(model, state, record.call, shrinkage_k, pool_cache)
            prediction_cache[key] = prediction
        observed_touchdown = record.touchdown and not (record.interception or record.fumble_lost)
        plays, brier_sum = games.get(record.game_id, (0, 0.0))
        games[record.game_id] = (
            plays + 1,
            brier_sum + (prediction.touchdowns - observed_touchdown) ** 2,
        )
    return games


def _mixture_summary(
    model: WholePlayOutcomeModel,
    state: SnapState,
    call: str,
    k: int,
    pool_cache: dict[tuple[int, bool], _Summary],
) -> _Prediction:
    """Return empirical mixture summaries for mean and three gain cutoffs."""
    groups = model.outcome_pools_for(state, call)
    call_records = groups[-1][1]
    censored = model.config.snap_model_version.uses_censored_td_gain and state.yardline_100 > model.config.field_twenty
    parent = _Prediction.from_pool(_cached_summary(call_records, pool_cache, censored=censored), state)
    for _, records in reversed(groups[:-1]):
        if records:
            child = _cached_summary(records, pool_cache, censored=censored)
            parent = _blend(child, parent, k, state)
    return parent


def _cached_summary(records: list[PlayRecord], cache: dict[tuple[int, bool], _Summary], *, censored: bool) -> _Summary:
    """Aggregate a stable hierarchy pool once for all held-out states.

    Returns:
        Cached moments and sorted non-turnover gains for the pool.
    """
    key = id(records), censored
    if key not in cache:
        count = len(records)
        good_gains = tuple(sorted(r.yards_gained for r in records if not (r.interception or r.fumble_lost)))
        cache[key] = _Summary(
            count=count,
            yards=sum(r.yards_gained for r in records) / count,
            sacks=sum(r.sack for r in records) / count,
            turnovers=sum(r.interception or r.fumble_lost for r in records) / count,
            explosive=sum(r.yards_gained >= EXPLOSIVE_YARDS for r in records) / count,
            non_turnover_gains=good_gains,
            turnover_gains=tuple(sorted(r.yards_gained for r in records if r.interception or r.fumble_lost)),
            survival=(
                survival_by_threshold([r for r in records if not (r.interception or r.fumble_lost)], GAIN_THRESHOLDS)
                if censored
                else None
            ),
        )
    return cache[key]


def _at_threshold(summary: _Summary, threshold: int, state: SnapState, *, include_turnovers: bool = False) -> float:
    """Return the non-turnover tail, optionally including turnover gains."""
    turnover = (len(summary.turnover_gains) - bisect_left(summary.turnover_gains, threshold)) / summary.count
    if summary.survival is None:
        nonturnover = len(summary.non_turnover_gains) - bisect_left(summary.non_turnover_gains, threshold)
    elif threshold <= state.yardline_100 - 100:
        nonturnover = len(summary.non_turnover_gains)
    elif threshold > state.yardline_100:
        nonturnover = 0
    else:
        nonturnover = len(summary.non_turnover_gains) * summary.survival.get(threshold, 0.0)
    return nonturnover / summary.count + (turnover if include_turnovers else 0.0)


def _mean_yards(summary: _Summary, state: SnapState) -> float:
    """Return the mean gain after the recipient field cap for the KM model."""
    if summary.survival is None:
        return summary.yards
    lower = state.yardline_100 - 100
    nonturnover_count = len(summary.non_turnover_gains)
    capped_nonturnover_sum = lower * nonturnover_count + sum(
        nonturnover_count * summary.survival.get(threshold, 0.0)
        for threshold in range(lower + 1, state.yardline_100 + 1)
    )
    return (capped_nonturnover_sum + sum(summary.turnover_gains)) / summary.count


@dataclass(frozen=True)
class _Prediction:
    """One state's exact mixture moments and threshold probabilities."""

    count: int
    yards: float
    conversion: float
    sacks: float
    turnovers: float
    explosive: float
    touchdowns: float

    @classmethod
    def from_pool(cls, pool: _Summary, state: SnapState) -> _Prediction:
        return cls(
            count=pool.count,
            yards=_mean_yards(pool, state),
            conversion=_at_threshold(pool, state.yards_to_go, state),
            sacks=pool.sacks,
            turnovers=pool.turnovers,
            explosive=_at_threshold(pool, EXPLOSIVE_YARDS, state, include_turnovers=True),
            touchdowns=_at_threshold(pool, state.yardline_100, state),
        )


def _blend(child: _Summary, parent: _Prediction, k: int, state: SnapState) -> _Prediction:
    """Blend scalar moments with the sampler's n/(n+k) shrinkage weight.

    Returns:
        The combined state-conditioned outcome prediction.
    """
    weight = child.count / (child.count + k)
    child_prediction = _Prediction.from_pool(child, state)
    return _Prediction(
        count=child.count,
        yards=weight * child_prediction.yards + (1 - weight) * parent.yards,
        conversion=weight * child_prediction.conversion + (1 - weight) * parent.conversion,
        sacks=weight * child_prediction.sacks + (1 - weight) * parent.sacks,
        turnovers=weight * child_prediction.turnovers + (1 - weight) * parent.turnovers,
        explosive=weight * child_prediction.explosive + (1 - weight) * parent.explosive,
        touchdowns=weight * child_prediction.touchdowns + (1 - weight) * parent.touchdowns,
    )
