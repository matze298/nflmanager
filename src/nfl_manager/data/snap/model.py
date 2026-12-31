"""Fit, validate, and sample complete historical NFL snaps."""

from __future__ import annotations

import hashlib
import importlib
import json
import operator
import random
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

import duckdb

from nfl_manager.data.play_config import DEFAULT_CONFIG, PlayModelConfig, SnapModelVersion
from nfl_manager.data.play_interfaces import (  # ruff: ignore[unused-import] -- preserve snap module compatibility exports.
    BootstrapGameCount,
    CandidateScore,
    DataQualityReport,
    DeltaInterval,
    Donor,
    GameBootstrap,
    Outcome,
    PlayRecord,
    QualitySeason,
    SampleMetadata,
    SeasonEvaluation,
    SnapError,
    SnapEvaluationReport,
    SnapResult,
    SnapState,
    StateRecord,
    SupportEntry,
    Transition,
    ValidationFold,
    ValidationScores,
)
from nfl_manager.data.snap.kaplan_meier import conditional_continuation, survival_by_threshold
from nfl_manager.data.snap.rules import FOURTH_DOWN, GOAL_LINE, SAFETY_POINTS, TOUCHDOWN_POINTS

if TYPE_CHECKING:
    from pathlib import Path

GAIN_THRESHOLDS = tuple(range(-99, 100))

type GameLoss = tuple[int, str, int, float, float]


@dataclass(frozen=True)
class WholePlayOutcomeModel:
    """One fitted whole-play distribution using the shared model config.

    The shared default config uses its configured exact-yardline limit. The
    field-bin baseline and wider exact-yardline candidates share this sampler.
    """

    _by_call: dict[str, list[PlayRecord]]
    _by_down: dict[tuple[str, int], list[PlayRecord]]
    _by_distance: dict[tuple[str, int, str], list[PlayRecord]]
    _by_field: dict[tuple[str, int, str, str], list[PlayRecord]]
    _by_context: dict[tuple[str, int, str, str, str, str], list[PlayRecord]]
    _by_goal_spot: dict[tuple[str, int], list[PlayRecord]]
    _by_goal_down: dict[tuple[str, int, int], list[PlayRecord]]
    _by_goal_distance: dict[tuple[str, int, int, str], list[PlayRecord]]
    _by_goal_context: dict[tuple[str, int, int, str, str, str], list[PlayRecord]]
    _sorted_gains: dict[tuple[str, object], list[int]]
    _sorted_turnover_gains: dict[tuple[str, object], list[int]]
    _km_survival: dict[tuple[str, object], dict[int, float]]
    _config: PlayModelConfig

    @property
    def model_version(self) -> str:
        """Model version selected when fitting."""
        return self._config.snap_model_version.value

    @property
    def config(self) -> PlayModelConfig:
        """Shared immutable configuration used to fit this model."""
        return self._config

    @classmethod
    def fit(  # ruff: ignore[too-many-locals] -- build stable pool indexes and optional survival summaries together.
        cls, records: list[PlayRecord], *, config: PlayModelConfig = DEFAULT_CONFIG
    ) -> WholePlayOutcomeModel:
        """Index whole-play outcomes by progressively finer pre-snap context.

        The shared default selects the current exact-goal-line model version.
        Research comparisons can pass another typed model version explicitly.

        Returns:
            A fitted lookup of call and context-specific historical records.
        """
        by_call: dict[str, list[PlayRecord]] = defaultdict(list)
        by_down: dict[tuple[str, int], list[PlayRecord]] = defaultdict(list)
        by_distance: dict[tuple[str, int, str], list[PlayRecord]] = defaultdict(list)
        by_field: dict[tuple[str, int, str, str], list[PlayRecord]] = defaultdict(list)
        by_context: dict[tuple[str, int, str, str, str, str], list[PlayRecord]] = defaultdict(list)
        by_goal_spot: dict[tuple[str, int], list[PlayRecord]] = defaultdict(list)
        by_goal_down: dict[tuple[str, int, int], list[PlayRecord]] = defaultdict(list)
        by_goal_distance: dict[tuple[str, int, int, str], list[PlayRecord]] = defaultdict(list)
        by_goal_context: dict[tuple[str, int, int, str, str, str], list[PlayRecord]] = defaultdict(list)
        for record in records:
            distance = _distance_bin(record.yards_to_go, config)
            field = _field_bin(record.yardline_100, config)
            half, score = _game_context(record.half_seconds_remaining, record.score_differential, config)
            by_call[record.call].append(record)
            by_down[record.call, record.down].append(record)
            by_distance[record.call, record.down, distance].append(record)
            by_field[record.call, record.down, distance, field].append(record)
            by_context[record.call, record.down, distance, field, half, score].append(record)
            if _uses_exact_goal_line(config.snap_model_version, record.yardline_100):
                by_goal_spot[record.call, record.yardline_100].append(record)
                by_goal_down[record.call, record.yardline_100, record.down].append(record)
                by_goal_distance[record.call, record.yardline_100, record.down, distance].append(record)
                by_goal_context[record.call, record.yardline_100, record.down, distance, half, score].append(record)
        all_groups: dict[tuple[str, object], list[PlayRecord]] = {}
        all_groups.update({("call", key): value for key, value in by_call.items()})
        all_groups.update({("down", key): value for key, value in by_down.items()})
        all_groups.update({("distance", key): value for key, value in by_distance.items()})
        all_groups.update({("field", key): value for key, value in by_field.items()})
        all_groups.update({("context", key): value for key, value in by_context.items()})
        all_groups.update({("goal_spot", key): value for key, value in by_goal_spot.items()})
        all_groups.update({("goal_down", key): value for key, value in by_goal_down.items()})
        all_groups.update({("goal_distance", key): value for key, value in by_goal_distance.items()})
        all_groups.update({("goal_context", key): value for key, value in by_goal_context.items()})
        sorted_gains = {key: sorted(record.yards_gained for record in value) for key, value in all_groups.items()}
        sorted_turnover_gains = {
            key: sorted(record.yards_gained for record in value if record.interception or record.fumble_lost)
            for key, value in all_groups.items()
        }
        km_survival = (
            {
                key: survival_by_threshold(
                    [record for record in value if not (record.interception or record.fumble_lost)],
                    GAIN_THRESHOLDS,
                )
                for key, value in all_groups.items()
            }
            if config.snap_model_version.uses_censored_td_gain
            else {}
        )
        return cls(
            by_call,
            by_down,
            by_distance,
            by_field,
            by_context,
            by_goal_spot,
            by_goal_down,
            by_goal_distance,
            by_goal_context,
            sorted_gains,
            sorted_turnover_gains,
            km_survival,
            config,
        )

    def outcome_pools_for(self, state: SnapState, call: str) -> list[tuple[str, list[PlayRecord]]]:
        """Return full-context through call-only groups in backoff order."""
        if _uses_exact_goal_line(self._config.snap_model_version, state.yardline_100):
            distance = _distance_bin(state.yards_to_go, self._config)
            half, score = _game_context(state.seconds_remaining, state.score_differential, self._config)
            spot = state.yardline_100
            return [
                (
                    "goal_context",
                    self._by_goal_context.get((call, spot, state.down, distance, half, score), []),
                ),
                ("goal_distance", self._by_goal_distance.get((call, spot, state.down, distance), [])),
                ("goal_down", self._by_goal_down.get((call, spot, state.down), [])),
                ("goal_spot", self._by_goal_spot.get((call, spot), [])),
                ("call", self._by_call.get(call, [])),
            ]
        distance = _distance_bin(state.yards_to_go, self._config)
        field = _field_bin(state.yardline_100, self._config)
        half, score = _game_context(state.seconds_remaining, state.score_differential, self._config)
        return [
            ("context", self._by_context.get((call, state.down, distance, field, half, score), [])),
            ("field", self._by_field.get((call, state.down, distance, field), [])),
            ("distance", self._by_distance.get((call, state.down, distance), [])),
            ("down", self._by_down.get((call, state.down), [])),
            ("call", self._by_call.get(call, [])),
        ]

    def has_context(self, state: SnapState, call: str) -> bool:
        """Return whether the exact state and call have observed support."""
        if _uses_exact_goal_line(self._config.snap_model_version, state.yardline_100):
            distance = _distance_bin(state.yards_to_go, self._config)
            half, score = _game_context(state.seconds_remaining, state.score_differential, self._config)
            key = call, state.yardline_100, state.down, distance, half, score
            return bool(self._by_goal_context.get(key))
        return bool(self._by_context.get(_context_key(state, call, self._config)))

    def sample(self, state: SnapState, *, call: str, seed: int, k: int) -> SnapResult:
        """Sample a joint play outcome and its rule transition.

        Returns:
            The outcome, transition, and sampling metadata.
        """
        return _sample_model(self, state, call=call, seed=seed, k=k)

    def _cdf(self, state: SnapState, call: str, k: int | None) -> list[float]:
        """Return the exact mixture CDF over signed gains at all thresholds.

        Returns:
            One cumulative probability for each configured gain threshold.

        Raises:
            SnapError: The selected call has no historical support.
        """
        groups = self.outcome_pools_for(state, call)
        call_gains = self._sorted_gains.get(("call", call), [])
        if not call_gains:
            message = f"No historical support for the {call} call."
            raise SnapError(message)
        if self._config.snap_model_version.uses_censored_td_gain and state.yardline_100 > self._config.field_twenty:
            cdf = self._pool_cdf(groups[-1][1], "call", call, state)
        else:
            cdf = [bisect_right(call_gains, threshold) / len(call_gains) for threshold in GAIN_THRESHOLDS]
        if k is None:
            return cdf
        for group_name, group_records in reversed(groups[:-1]):
            if not group_records:
                continue
            if self._config.snap_model_version.uses_censored_td_gain and state.yardline_100 > self._config.field_twenty:
                child_cdf = self._pool_cdf(
                    group_records, group_name, _group_key(state, call, group_name, self._config), state
                )
                n = len(group_records)
                cdf = [(n * child + k * parent) / (n + k) for child, parent in zip(child_cdf, cdf, strict=True)]
                continue
            gains = self._sorted_gains[group_name, _group_key(state, call, group_name, self._config)]
            n = len(gains)
            cdf = [
                (bisect_right(gains, threshold) + k * parent) / (n + k)
                for threshold, parent in zip(GAIN_THRESHOLDS, cdf, strict=True)
            ]
        return cdf

    def _pool_cdf(self, records: list[PlayRecord], group_name: str, key: object, state: SnapState) -> list[float]:
        """Return the physically capped empirical/KM CDF for one outcome pool."""
        if not records:
            return [0.0] * len(GAIN_THRESHOLDS)
        turnovers = self._sorted_turnover_gains[group_name, key]
        nonturnover_count = len(records) - len(turnovers)
        survival = self._km_survival[group_name, key]
        yardline = state.yardline_100
        lower = yardline - 100
        result: list[float] = []
        for threshold in GAIN_THRESHOLDS:
            turnover_cdf = bisect_right(turnovers, threshold) / len(records)
            if threshold < lower:
                nonturnover_cdf = 0.0
            elif threshold == lower or threshold >= yardline:
                nonturnover_cdf = nonturnover_count / len(records)
            else:
                nonturnover_cdf = nonturnover_count * (1 - survival.get(threshold + 1, 0.0)) / len(records)
            result.append(turnover_cdf + nonturnover_cdf)
        return result


def _distance_bin(value: int, config: PlayModelConfig = DEFAULT_CONFIG) -> str:
    return config.distance_bin(value)


def _uses_exact_goal_line(version: SnapModelVersion, yardline_100: int) -> bool:
    """Return whether the model version uses exact pools at this yardline."""
    limit = version.exact_goal_line_limit
    return limit is not None and yardline_100 <= limit


def _field_bin(value: int, config: PlayModelConfig = DEFAULT_CONFIG) -> str:
    return config.field_bin(value)


def _game_context(seconds: int, score: int, config: PlayModelConfig = DEFAULT_CONFIG) -> tuple[str, str]:
    half = "late" if seconds <= config.late_half_seconds else "early"
    score_state = "trailing" if score < 0 else "leading" if score > 0 else "tied"
    return half, score_state


def _group_key(  # ruff: ignore[too-many-return-statements] -- maps each hierarchy level to its fitted key.
    state: SnapState,
    call: str,
    group: str,
    config: PlayModelConfig = DEFAULT_CONFIG,
) -> object:
    distance = _distance_bin(state.yards_to_go, config)
    field = _field_bin(state.yardline_100, config)
    half, score = _game_context(state.seconds_remaining, state.score_differential, config)
    if group == "goal_context":
        return call, state.yardline_100, state.down, distance, half, score
    if group == "goal_distance":
        return call, state.yardline_100, state.down, distance
    if group == "goal_down":
        return call, state.yardline_100, state.down
    if group == "goal_spot":
        return call, state.yardline_100
    if group == "context":
        return call, state.down, distance, field, half, score
    if group == "field":
        return call, state.down, distance, field
    if group == "distance":
        return call, state.down, distance
    if group == "down":
        return call, state.down
    return call


def _context_key(
    state: SnapState,
    call: str,
    config: PlayModelConfig = DEFAULT_CONFIG,
) -> tuple[str, int, str, str, str, str]:
    distance = _distance_bin(state.yards_to_go, config)
    field = _field_bin(state.yardline_100, config)
    half, score = _game_context(state.seconds_remaining, state.score_differential, config)
    return call, state.down, distance, field, half, score


def _state_record(state: SnapState) -> StateRecord:
    """Serialize a state with a statically checked field shape.

    Returns:
        The state's fields as a TypedDict.
    """
    return {
        "down": state.down,
        "yards_to_go": state.yards_to_go,
        "yardline_100": state.yardline_100,
        "quarter": state.quarter,
        "seconds_remaining": state.seconds_remaining,
        "score_differential": state.score_differential,
    }


def load_play_records(source_dir: Path, *, first_year: int, last_year: int) -> list[PlayRecord]:
    """Load clean regulation rush and dropback outcomes from local PBP files.

    Returns:
        Sorted play records admitted to the current single-snap support.

    Raises:
        SnapError: The season range, files, or supported play sample is invalid.
    """
    if first_year < DEFAULT_CONFIG.first_season or last_year < first_year:
        message = f"Season range must begin at {DEFAULT_CONFIG.first_season} and be ordered."
        raise SnapError(message)
    paths = [source_dir / f"play_by_play_{year}.parquet" for year in range(first_year, last_year + 1)]
    missing = [path.name for path in paths if not path.is_file()]
    if missing:
        message = f"Missing play files: {', '.join(missing)}."
        raise SnapError(message)
    try:
        rows = duckdb.execute(
            """SELECT season, game_id, play_id, down, ydstogo, yardline_100, qtr,
                      half_seconds_remaining, score_differential,
                      CASE WHEN qb_dropback = 1 THEN 'dropback' ELSE 'rush' END,
                      yards_gained, complete_pass, sack, qb_scramble, interception,
                      fumble_lost, touchdown, coalesce(return_yards, 0), return_touchdown,
                      safety
               FROM read_parquet(?) WHERE season_type = 'REG' AND qtr BETWEEN 1 AND 4
                 AND down BETWEEN 1 AND 4 AND ydstogo > 0 AND yardline_100 BETWEEN 1 AND 99
                 AND posteam IS NOT NULL AND game_seconds_remaining IS NOT NULL
                 AND yards_gained IS NOT NULL
                 AND coalesce(play_type, '') <> 'no_play' AND coalesce(penalty, 0) = 0
                 AND coalesce(play_deleted, 0) = 0 AND coalesce(qb_spike, 0) = 0
                 AND coalesce(qb_kneel, 0) = 0
                 AND (qb_dropback = 1 OR (rush_attempt = 1 AND coalesce(qb_dropback, 0) = 0))
                 AND NOT (coalesce(qb_dropback, 0) = 1 AND coalesce(rush_attempt, 0) = 1
                   AND coalesce(qb_scramble, 0) = 0)
                 AND NOT (coalesce(interception, 0) = 1 AND coalesce(fumble_lost, 0) = 1)
                 AND NOT ((coalesce(interception, 0) = 1 OR coalesce(fumble_lost, 0) = 1)
                   AND coalesce(touchdown, 0) = 1)
                 AND coalesce(return_yards, 0) = 0 AND coalesce(return_touchdown, 0) = 0
                 AND coalesce(safety, 0) = 0""",
            [[str(path) for path in paths]],
        ).fetchall()
    except duckdb.Error as error:
        message = f"Cannot load supported snap records: {error}"
        raise SnapError(message) from error
    records = [
        PlayRecord(
            season=int(row[0]),
            game_id=str(row[1]),
            play_id=int(row[2]),
            down=int(row[3]),
            yards_to_go=int(row[4]),
            yardline_100=int(row[5]),
            quarter=int(row[6]),
            half_seconds_remaining=int(row[7]),
            score_differential=int(row[8]),
            call=str(row[9]),
            yards_gained=int(row[10]),
            complete_pass=bool(row[11]),
            sack=bool(row[12]),
            scramble=bool(row[13]),
            interception=bool(row[14]),
            fumble_lost=bool(row[15]),
            touchdown=bool(row[16]),
        )
        for row in rows
    ]
    if not records:
        message = "No supported whole-play outcomes were found."
        raise SnapError(message)
    return records


def audit_snap_coverage(source_dir: Path, *, first_year: int, last_year: int) -> list[QualitySeason]:
    """Count eligible, quarantined, and supported snap outcomes by season.

    Returns:
        Per-season eligible, excluded-reason, and admitted counts.

    Raises:
        SnapError: A requested season file is absent.
    """
    paths = [source_dir / f"play_by_play_{year}.parquet" for year in range(first_year, last_year + 1)]
    missing = [path.name for path in paths if not path.is_file()]
    if missing:
        message = f"Missing play files: {', '.join(missing)}."
        raise SnapError(message)
    rows = duckdb.execute(
        """SELECT season, count(*) AS eligible,
                  count(*) FILTER (WHERE yards_gained IS NULL) AS missing_gain,
                  count(*) FILTER (WHERE coalesce(return_yards, 0) <> 0 OR
                    coalesce(return_touchdown, 0) = 1) AS unsupported_return,
                  count(*) FILTER (WHERE coalesce(interception, 0) = 1 AND
                    coalesce(fumble_lost, 0) = 1) AS multiple_turnover,
                  count(*) FILTER (WHERE (coalesce(interception, 0) = 1 OR
                    coalesce(fumble_lost, 0) = 1) AND coalesce(touchdown, 0) = 1)
                    AS turnover_touchdown,
                  count(*) FILTER (WHERE coalesce(qb_dropback, 0) = 1 AND
                    coalesce(rush_attempt, 0) = 1 AND coalesce(qb_scramble, 0) = 0)
                    AS ambiguous_call,
                  count(*) FILTER (WHERE coalesce(safety, 0) = 1) AS safety,
                  count(*) FILTER (WHERE yards_gained IS NOT NULL AND
                    NOT (coalesce(qb_dropback, 0) = 1 AND coalesce(rush_attempt, 0) = 1
                      AND coalesce(qb_scramble, 0) = 0) AND
                    coalesce(return_yards, 0) = 0 AND
                    coalesce(return_touchdown, 0) = 0 AND coalesce(safety, 0) = 0 AND
                    NOT (coalesce(interception, 0) = 1 AND coalesce(fumble_lost, 0) = 1) AND
                    NOT ((coalesce(interception, 0) = 1 OR coalesce(fumble_lost, 0) = 1) AND
                      coalesce(touchdown, 0) = 1))
                    AS supported
           FROM read_parquet(?) WHERE season_type = 'REG' AND qtr BETWEEN 1 AND 4
             AND down BETWEEN 1 AND 4 AND ydstogo > 0 AND yardline_100 BETWEEN 1 AND 99
             AND posteam IS NOT NULL AND game_seconds_remaining IS NOT NULL
             AND coalesce(play_type, '') <> 'no_play' AND coalesce(penalty, 0) = 0
             AND coalesce(play_deleted, 0) = 0 AND coalesce(qb_spike, 0) = 0
             AND coalesce(qb_kneel, 0) = 0
             AND (qb_dropback = 1 OR (rush_attempt = 1 AND coalesce(qb_dropback, 0) = 0))
           GROUP BY season ORDER BY season""",
        [[str(path) for path in paths]],
    ).fetchall()
    return [
        {
            "season": int(row[0]),
            "eligible": int(row[1]),
            "missing_gain": int(row[2]),
            "unsupported_return": int(row[3]),
            "multiple_turnover": int(row[4]),
            "turnover_touchdown": int(row[5]),
            "ambiguous_call": int(row[6]),
            "safety": int(row[7]),
            "supported": int(row[8]),
        }
        for row in rows
    ]


def apply_transition(
    state: SnapState,
    *,
    yards_gained: int,
    turnover: bool,
    touchdown: bool | None = None,
    turnover_spot: int | None = None,
) -> Transition:
    """Apply first-down, field-position, possession, and terminal-score rules.

    Returns:
        Terminal status, points, possession change, and the next state when any.

    Note:
        The optional touchdown argument is retained for call compatibility. It is ignored
        because touchdown status is derived from the current field position and gain.

    Raises:
        SnapError: An explicit turnover spot falls outside the supported field.
    """
    del touchdown  # The donor label is preserved separately and cannot determine this snap's score.
    if turnover and turnover_spot is not None and turnover_spot not in range(1, 100):
        message = "A turnover spot must be between the 1 and 99."
        raise SnapError(message)
    offense_yardline = state.yardline_100 - yards_gained
    if not turnover and offense_yardline <= 0:
        return {
            "terminal": True,
            "points": TOUCHDOWN_POINTS,
            "scoring_side": "offense",
            "stopped": False,
            "reason": None,
            "possession_changed": False,
            "next_state": None,
        }
    if not turnover and offense_yardline >= GOAL_LINE:
        return {
            "terminal": True,
            "points": SAFETY_POINTS,
            "scoring_side": "defense",
            "stopped": False,
            "reason": None,
            "possession_changed": False,
            "next_state": None,
        }
    if turnover or (state.down == FOURTH_DOWN and yards_gained < state.yards_to_go):
        if turnover:
            if turnover_spot is None:
                return {
                    "terminal": False,
                    "points": 0,
                    "scoring_side": None,
                    "stopped": True,
                    "reason": "A turnover needs an explicit new-possession yardline spot.",
                    "possession_changed": True,
                    "next_state": None,
                }
            opponent_yardline = turnover_spot
        else:
            opponent_yardline = max(1, min(99, 100 - offense_yardline))
        next_state = SnapState(
            down=1,
            yards_to_go=min(10, opponent_yardline),
            yardline_100=opponent_yardline,
            quarter=state.quarter,
            seconds_remaining=state.seconds_remaining,
            score_differential=-state.score_differential,
        )
        return {
            "terminal": False,
            "points": 0,
            "scoring_side": None,
            "stopped": False,
            "reason": None,
            "possession_changed": True,
            "next_state": _state_record(next_state),
        }
    if yards_gained >= state.yards_to_go:
        down, distance = 1, min(10, max(1, offense_yardline))
    else:
        down, distance = state.down + 1, state.yards_to_go - yards_gained
    next_state = SnapState(
        down=down,
        yards_to_go=max(1, distance),
        yardline_100=max(1, min(99, offense_yardline)),
        quarter=state.quarter,
        seconds_remaining=state.seconds_remaining,
        score_differential=state.score_differential,
    )
    return {
        "terminal": False,
        "points": 0,
        "scoring_side": None,
        "stopped": False,
        "reason": None,
        "possession_changed": False,
        "next_state": _state_record(next_state),
    }


def sample_snap(
    records: list[PlayRecord],
    state: SnapState,
    *,
    call: str,
    seed: int,
    k: int,
) -> SnapResult:
    """Sample one linked historical outcome and apply its simple transition.

    Returns:
        The outcome, transition, and sampling metadata.
    """
    return WholePlayOutcomeModel.fit(records).sample(state, call=call, seed=seed, k=k)


def _sample_model(model: WholePlayOutcomeModel, state: SnapState, *, call: str, seed: int, k: int) -> SnapResult:
    if call not in {"rush", "dropback"}:
        message = "Call must be 'rush' or 'dropback'."
        raise SnapError(message)
    if k <= 0:
        message = "Shrinkage k must be positive."
        raise SnapError(message)
    groups = model.outcome_pools_for(state, call)
    if not groups[-1][1]:
        message = f"No historical support for the {call} call."
        raise SnapError(message)
    rng = random.Random(seed)  # ruff: ignore[suspicious-non-cryptographic-random-usage] -- deterministic game draws.
    selected: PlayRecord | None = None
    selected_level = "call"
    support_path: list[SupportEntry] = []
    for level, candidates in groups:
        support_path.append({"level": level, "records": len(candidates)})
        if candidates and rng.random() < len(candidates) / (len(candidates) + k):
            selected = rng.choice(candidates)
            selected_level = level
            break
    if selected is None:
        selected = rng.choice(groups[-1][1])
    if selected.interception and selected.fumble_lost:
        message = "Sampled a multiple-turnover play that this snap model does not support."
        raise SnapError(message)
    donor_outcome: Outcome = {
        "yards_gained": selected.yards_gained,
        "complete_pass": selected.complete_pass,
        "sack": selected.sack,
        "scramble": selected.scramble,
        "interception": selected.interception,
        "fumble_lost": selected.fumble_lost,
        "touchdown": selected.touchdown,
    }
    effective_yards_gained = selected.yards_gained
    if not (selected.interception or selected.fumble_lost):
        if (
            model.config.snap_model_version.uses_censored_td_gain
            and state.yardline_100 > model.config.field_twenty
            and selected.touchdown
        ):
            pool_key = _group_key(state, call, selected_level, model.config)
            effective_yards_gained = conditional_continuation(
                model._km_survival[selected_level, pool_key],  # ruff: ignore[private-member-access] -- reuse selected pool KM cache.
                selected.yardline_100,
                state.yardline_100,
                rng,
            )
        effective_yards_gained = max(
            state.yardline_100 - GOAL_LINE,
            min(state.yardline_100, effective_yards_gained),
        )
    transition = apply_transition(
        state,
        yards_gained=effective_yards_gained,
        turnover=selected.interception or selected.fumble_lost,
    )
    outcome: Outcome = {
        **donor_outcome,
        "yards_gained": effective_yards_gained,
        "touchdown": transition["scoring_side"] == "offense",
    }
    return {
        "outcome": outcome,
        "donor_outcome": donor_outcome,
        "transition": transition,
        "metadata": {
            "model_version": model.model_version,
            "seed": seed,
            "shrinkage_k": k,
            "selected_support_level": selected_level,
            "support_path": support_path,
            "donor": {"season": selected.season, "game_id": selected.game_id, "play_id": selected.play_id},
        },
    }


def _yard_brier(
    model: WholePlayOutcomeModel,
    record: PlayRecord,
    k: int | None,
    cache: dict[tuple[object, ...], tuple[list[float], list[float]]],
) -> float:
    state = SnapState(
        record.down,
        record.yards_to_go,
        record.yardline_100,
        record.quarter,
        record.half_seconds_remaining,
        record.score_differential,
    )
    game_context = _game_context(state.seconds_remaining, state.score_differential, model.config)
    key = (record.call, state.down, state.yards_to_go, state.yardline_100, game_context, k)
    if key not in cache:
        cdf = model._cdf(state, record.call, k)  # ruff: ignore[private-member-access] -- evaluation implementation uses its private index.
        prefix_probability = [0.0]
        prefix_square = [0.0]
        for probability in cdf:
            prefix_probability.append(prefix_probability[-1] + probability)
            prefix_square.append(prefix_square[-1] + probability * probability)
        cache[key] = prefix_probability, prefix_square
    prefix_probability, prefix_square = cache[key]
    cut = max(0, min(len(GAIN_THRESHOLDS), record.yards_gained - GAIN_THRESHOLDS[0]))
    count = len(GAIN_THRESHOLDS)
    probability_sum = prefix_probability[-1] - prefix_probability[cut]
    square_sum = prefix_square[-1] - prefix_square[cut]
    return prefix_square[cut] + (count - cut) - 2 * probability_sum + square_sum


def _bootstrap_draw_index(seed: int, draw_index: int, population_size: int) -> int:
    """Return a deterministic pseudorandom game index for a bootstrap draw."""
    seed_material = f"{seed}:{draw_index}".encode()
    digest = hashlib.sha256(seed_material).digest()
    return int.from_bytes(digest[:8], "big") % population_size


def _percentile(values: list[float], percentile: float) -> float:
    """Interpolate a percentile from sorted bootstrap estimates.

    Returns:
        The linearly interpolated percentile.
    """
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def paired_game_bootstrap(game_losses: list[GameLoss]) -> GameBootstrap:
    """Estimate a paired, season-stratified context-minus-baseline interval.

    Returns:
        Bootstrap method, configuration, per-season game counts, and interval.
    """
    by_season: dict[int, list[GameLoss]] = defaultdict(list)
    for game_loss in game_losses:
        by_season[game_loss[0]].append(game_loss)
    seasons = {season: sorted(games, key=operator.itemgetter(1)) for season, games in sorted(by_season.items())}
    total_plays = sum(game[2] for games in seasons.values() for game in games)
    interval: DeltaInterval | None
    if not total_plays:
        interval = None
    else:
        baseline_total = sum(game[3] for games in seasons.values() for game in games)
        context_total = sum(game[4] for games in seasons.values() for game in games)
        estimate = (context_total - baseline_total) / total_plays
        samples: list[float] = []
        draw_index = 0
        for _replicate in range(DEFAULT_CONFIG.bootstrap_replicates):
            sample, draw_index = _bootstrap_delta_sample(seasons, draw_index)
            samples.append(sample)
        interval = {
            "estimate": estimate,
            "lower": _percentile(samples, 0.025),
            "upper": _percentile(samples, 0.975),
        }
    return {
        "method": "paired season-stratified game bootstrap with replacement",
        "replicates": DEFAULT_CONFIG.bootstrap_replicates,
        "seed": DEFAULT_CONFIG.bootstrap_seed,
        "confidence_level": 0.95,
        "delta_definition": "context minus call-only",
        "games_by_season": [{"season": season, "games": len(games)} for season, games in seasons.items()],
        "interval": interval,
    }


def _bootstrap_delta_sample(seasons: dict[int, list[GameLoss]], starting_draw_index: int) -> tuple[float, int]:
    """Draw paired games within each season and return the pooled score delta.

    Returns:
        Pooled context-minus-baseline loss and the next deterministic draw index.
    """
    baseline_total = 0.0
    context_total = 0.0
    play_total = 0
    draw_index = starting_draw_index
    for games in seasons.values():
        for _game in games:
            sampled = games[_bootstrap_draw_index(DEFAULT_CONFIG.bootstrap_seed, draw_index, len(games))]
            baseline_total += sampled[3]
            context_total += sampled[4]
            play_total += sampled[2]
            draw_index += 1
    return (context_total - baseline_total) / play_total, draw_index


def _score_evaluation_season(
    season: int,
    training: list[PlayRecord],
    held_out: list[PlayRecord],
    selected_k: int,
) -> tuple[SeasonEvaluation, list[GameLoss]]:
    """Score one held-out season and aggregate paired game losses.

    Returns:
        Annual score report and paired game loss sums.
    """
    score_football_metrics = importlib.import_module("nfl_manager.data.snap.metrics").score_football_metrics
    model = WholePlayOutcomeModel.fit(training)
    cache: dict[tuple[object, ...], tuple[list[float], list[float]]] = {}
    games: dict[str, list[float | int]] = {}
    for record in held_out:
        baseline_loss = _yard_brier(model, record, None, cache)
        context_loss = _yard_brier(model, record, selected_k, cache)
        losses = games.setdefault(record.game_id, [0, 0.0, 0.0])
        losses[0] += 1
        losses[1] += baseline_loss
        losses[2] += context_loss
    game_losses = [
        (season, game_id, int(losses[0]), float(losses[1]), float(losses[2]))
        for game_id, losses in sorted(games.items())
    ]
    plays = len(held_out)
    baseline = sum(losses[3] for losses in game_losses)
    context = sum(losses[4] for losses in game_losses)
    full_context = sum(
        model.has_context(
            SnapState(
                record.down,
                record.yards_to_go,
                record.yardline_100,
                record.quarter,
                record.half_seconds_remaining,
                record.score_differential,
            ),
            record.call,
        )
        for record in held_out
    )
    return (
        {
            "season": season,
            "plays": plays,
            "call_only_cumulative_gain_brier": baseline / plays,
            "cumulative_gain_brier": context / plays,
            "context_minus_call_only": (context - baseline) / plays,
            "full_context_coverage": full_context / plays,
            "provisional": season == DEFAULT_CONFIG.provisional_season,
            **score_football_metrics(model, held_out, selected_k),
        },
        game_losses,
    )


def evaluate_snap_outcomes(
    source_dir: Path,
    destination: Path,
    *,
    first_year: int = DEFAULT_CONFIG.first_season,
    last_year: int = 2026,
) -> SnapEvaluationReport:
    """Tune full-play shrinkage on 2016-2017 and score later seasons.

    Returns:
        Validation selection, rolling held-out scores, and data-quality counts.

    Raises:
        SnapError: The requested range omits the required training or evaluation years.
    """
    if first_year != DEFAULT_CONFIG.first_season or last_year < DEFAULT_CONFIG.first_evaluation_season:
        message = "Evaluation requires training from 1999 and held-out seasons from 2018."
        raise SnapError(message)
    records = load_play_records(source_dir, first_year=first_year, last_year=last_year)
    validation: dict[int, float] = dict.fromkeys(DEFAULT_CONFIG.shrinkage_candidates, 0.0)
    validation_plays = 0
    validation_folds: list[ValidationFold] = []
    for season in DEFAULT_CONFIG.validation_seasons:
        training = [record for record in records if first_year <= record.season < season]
        held_out = [record for record in records if record.season == season]
        if not training or not held_out:
            message = f"Validation season {season} lacks training or eligible held-out plays."
            raise SnapError(message)
        model = WholePlayOutcomeModel.fit(training)
        cache: dict[tuple[object, ...], tuple[list[float], list[float]]] = {}
        validation_folds.append({"season": season, "training_through": season - 1, "plays": len(held_out)})
        validation_plays += len(held_out)
        for k in DEFAULT_CONFIG.shrinkage_candidates:
            validation[k] += sum(_yard_brier(model, record, k, cache) for record in held_out)
    selected_k = min(
        DEFAULT_CONFIG.shrinkage_candidates,
        key=lambda value: (validation[value] / validation_plays, -value),
    )
    evaluation: list[SeasonEvaluation] = []
    game_losses: list[GameLoss] = []
    for season in range(DEFAULT_CONFIG.first_evaluation_season, last_year + 1):
        training = [record for record in records if record.season < season]
        held_out = [record for record in records if record.season == season]
        if not held_out:
            continue
        season_report, season_losses = _score_evaluation_season(
            season,
            training,
            held_out,
            selected_k,
        )
        evaluation.append(season_report)
        game_losses.extend(season_losses)
    report: SnapEvaluationReport = {
        "method": "rolling whole-play outcome model with nested context backoff",
        "model_version": DEFAULT_CONFIG.snap_model_version.value,
        "training_start": first_year,
        "input_sha256": {
            str(year): hashlib.sha256((source_dir / f"play_by_play_{year}.parquet").read_bytes()).hexdigest()
            for year in range(first_year, last_year + 1)
        },
        "validation": {
            "seasons": validation_folds,
            "candidate_ks": list(DEFAULT_CONFIG.shrinkage_candidates),
            "pooled_cumulative_gain_brier": [
                {"k": k, "brier": validation[k] / validation_plays} for k in DEFAULT_CONFIG.shrinkage_candidates
            ],
        },
        "selected_outcome_k": selected_k,
        "data_quality": {
            "description": "Internal consistency quarantine counts; no individual labels are certified by this report.",
            "seasons": audit_snap_coverage(source_dir, first_year=first_year, last_year=last_year),
        },
        "paired_game_bootstrap": paired_game_bootstrap(game_losses),
        "evaluation": evaluation,
        "limitations": [
            "Historical call-conditioned outcomes do not estimate causal effects of changing a coach's call.",
            "Aggregate stat reconciliation does not certify individual play labels.",
            "The sampler excludes returns, safeties, and multiple-turnover plays.",
        ],
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report
