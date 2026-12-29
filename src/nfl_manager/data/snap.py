"""Fit, validate, and sample complete historical NFL snaps."""

from __future__ import annotations

import hashlib
import json
import operator
import random
from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING, TypedDict

import duckdb

if TYPE_CHECKING:
    from pathlib import Path

FIRST_SEASON = 1999
VALIDATION_SEASONS = (2016, 2017)
FIRST_EVALUATION_SEASON = 2018
PROVISIONAL_SEASON = 2026
SHRINKAGE_CANDIDATES = (10, 50, 200)
GAIN_THRESHOLDS = tuple(range(-99, 100))
MODEL_VERSION = "whole-play-hierarchical-v1"
BOOTSTRAP_REPLICATES = 10_000
BOOTSTRAP_SEED = 20261228
MAX_DOWN = 4
FOURTH_DOWN = 4
MIN_FIELD = 1
MAX_FIELD = 99
LATE_HALF_SECONDS = 120
DISTANCE_SHORT = 3
DISTANCE_MEDIUM = 6
DISTANCE_LONG = 10
FIELD_RED_ZONE = 10
FIELD_TWENTY = 20
FIELD_MIDFIELD = 50
FIELD_OWN_TERRITORY = 80
ERROR_DOWN = "Down must be between 1 and 4."
ERROR_DISTANCE = "Yards to go must be positive."
ERROR_FIELD = "Field position must be between the 1 and 99."
ERROR_QUARTER = "The first snap model supports regulation quarters 1 through 4."
ERROR_CLOCK = "Seconds remaining cannot be negative."
ERROR_CALL = "Call must be 'rush' or 'dropback'."
ERROR_SHRINKAGE = "Shrinkage k must be positive."
ERROR_TURNOVER_TD = "A turnover-return touchdown needs an unsupported return transition."
ERROR_NO_OUTCOMES = "No supported whole-play outcomes were found."
ERROR_EVALUATION_RANGE = "Evaluation requires training from 1999 and held-out seasons from 2018."


class SnapError(ValueError):
    """Raised when a snap model or transition cannot be used."""


@dataclass(frozen=True)
class SnapState:
    """Explicit pre-snap state, relative to the offense."""

    down: int
    yards_to_go: int
    yardline_100: int
    quarter: int
    seconds_remaining: int
    score_differential: int

    def __post_init__(self) -> None:
        """Validate supported regulation scrimmage states.

        Raises:
            SnapError: A state field falls outside the supported snap domain.
        """
        if self.down not in range(1, 5):
            raise SnapError(ERROR_DOWN)
        if self.yards_to_go < 1:
            raise SnapError(ERROR_DISTANCE)
        if self.yardline_100 not in range(1, 100):
            raise SnapError(ERROR_FIELD)
        if self.quarter not in range(1, 5):
            raise SnapError(ERROR_QUARTER)
        if self.seconds_remaining < 0:
            raise SnapError(ERROR_CLOCK)


@dataclass(frozen=True)
class PlayRecord:
    """One eligible historical play with linked outcome fields."""

    season: int
    game_id: str
    play_id: int
    down: int
    yards_to_go: int
    yardline_100: int
    quarter: int
    half_seconds_remaining: int
    score_differential: int
    call: str
    yards_gained: int
    complete_pass: bool
    sack: bool
    scramble: bool
    interception: bool
    fumble_lost: bool
    touchdown: bool


class Outcome(TypedDict):
    """The sampled joint play outcome."""

    yards_gained: int
    complete_pass: bool
    sack: bool
    scramble: bool
    interception: bool
    fumble_lost: bool
    touchdown: bool


class StateRecord(TypedDict):
    """Pre-snap state serialized for the next transition."""

    down: int
    yards_to_go: int
    yardline_100: int
    quarter: int
    seconds_remaining: int
    score_differential: int


class Transition(TypedDict):
    """Rule effects produced by a sampled play."""

    terminal: bool
    points: int
    possession_changed: bool
    next_state: StateRecord | None


class SupportEntry(TypedDict):
    """Observed sample count at one context level."""

    level: str
    records: int


class Donor(TypedDict):
    """Stable source identity of one sampled play."""

    season: int
    game_id: str
    play_id: int


class SampleMetadata(TypedDict):
    """Model, random seed, shrinkage, and donor support information."""

    model_version: str
    seed: int
    shrinkage_k: int
    selected_support_level: str
    support_path: list[SupportEntry]
    donor: Donor


class DeltaInterval(TypedDict):
    """Point estimate and paired percentile limits."""

    estimate: float
    lower: float
    upper: float


class BootstrapGameCount(TypedDict):
    """Number of held-out games in one season."""

    season: int
    games: int


class GameBootstrap(TypedDict):
    """Paired season-stratified game bootstrap report."""

    method: str
    replicates: int
    seed: int
    confidence_level: float
    delta_definition: str
    games_by_season: list[BootstrapGameCount]
    interval: DeltaInterval | None


class ValidationFold(TypedDict):
    """One rolling shrinkage validation fold."""

    season: int
    training_through: int
    plays: int


class CandidateScore(TypedDict):
    """Pooled cumulative gain Brier score for a shrinkage candidate."""

    k: int
    brier: float


class ValidationScores(TypedDict):
    """Fold and candidate-score details used to select shrinkage."""

    seasons: list[ValidationFold]
    candidate_ks: list[int]
    pooled_cumulative_gain_brier: list[CandidateScore]


class QualitySeason(TypedDict):
    """Per-season admitted and quarantined snap counts."""

    season: int
    eligible: int
    missing_gain: int
    unsupported_return: int
    multiple_turnover: int
    turnover_touchdown: int
    ambiguous_call: int
    safety: int
    supported: int


class DataQualityReport(TypedDict):
    """Internal consistency quarantine counts."""

    description: str
    seasons: list[QualitySeason]


class SeasonEvaluation(TypedDict):
    """Annual held-out cumulative gain scores and support."""

    season: int
    plays: int
    call_only_cumulative_gain_brier: float
    cumulative_gain_brier: float
    context_minus_call_only: float
    full_context_coverage: float
    provisional: bool


class SnapEvaluationReport(TypedDict):
    """Shrinkage validation, rolling evaluation, and provenance report."""

    method: str
    model_version: str
    training_start: int
    input_sha256: dict[str, str]
    validation: ValidationScores
    selected_outcome_k: int
    data_quality: DataQualityReport
    paired_game_bootstrap: GameBootstrap
    evaluation: list[SeasonEvaluation]
    limitations: list[str]


class SnapResult(TypedDict):
    """One sampled outcome and its rule transition."""

    outcome: Outcome
    transition: Transition
    metadata: SampleMetadata


type GameLoss = tuple[int, str, int, float, float]


@dataclass
class _WholePlayOutcomeModel:
    """Fitted context-indexed distribution used to score and sample whole plays."""

    by_call: dict[str, list[PlayRecord]]
    by_down: dict[tuple[str, int], list[PlayRecord]]
    by_distance: dict[tuple[str, int, str], list[PlayRecord]]
    by_field: dict[tuple[str, int, str, str], list[PlayRecord]]
    by_context: dict[tuple[str, int, str, str, str, str], list[PlayRecord]]
    sorted_gains: dict[tuple[str, object], list[int]]

    @classmethod
    def fit(cls, records: list[PlayRecord]) -> _WholePlayOutcomeModel:
        """Index whole-play outcomes by progressively finer pre-snap context.

        Returns:
            A fitted lookup of call and context-specific historical records.
        """
        by_call: dict[str, list[PlayRecord]] = defaultdict(list)
        by_down: dict[tuple[str, int], list[PlayRecord]] = defaultdict(list)
        by_distance: dict[tuple[str, int, str], list[PlayRecord]] = defaultdict(list)
        by_field: dict[tuple[str, int, str, str], list[PlayRecord]] = defaultdict(list)
        by_context: dict[tuple[str, int, str, str, str, str], list[PlayRecord]] = defaultdict(list)
        for record in records:
            distance = _distance_bin(record.yards_to_go)
            field = _field_bin(record.yardline_100)
            half, score = _game_context(record.half_seconds_remaining, record.score_differential)
            by_call[record.call].append(record)
            by_down[record.call, record.down].append(record)
            by_distance[record.call, record.down, distance].append(record)
            by_field[record.call, record.down, distance, field].append(record)
            by_context[record.call, record.down, distance, field, half, score].append(record)
        all_groups: dict[tuple[str, object], list[PlayRecord]] = {}
        all_groups.update({("call", key): value for key, value in by_call.items()})
        all_groups.update({("down", key): value for key, value in by_down.items()})
        all_groups.update({("distance", key): value for key, value in by_distance.items()})
        all_groups.update({("field", key): value for key, value in by_field.items()})
        all_groups.update({("context", key): value for key, value in by_context.items()})
        sorted_gains = {key: sorted(record.yards_gained for record in value) for key, value in all_groups.items()}
        return cls(by_call, by_down, by_distance, by_field, by_context, sorted_gains)

    def groups_for(self, state: SnapState, call: str) -> list[tuple[str, list[PlayRecord]]]:
        """Return full-context through call-only groups in backoff order."""
        distance = _distance_bin(state.yards_to_go)
        field = _field_bin(state.yardline_100)
        half, score = _game_context(state.seconds_remaining, state.score_differential)
        return [
            ("context", self.by_context.get((call, state.down, distance, field, half, score), [])),
            ("field", self.by_field.get((call, state.down, distance, field), [])),
            ("distance", self.by_distance.get((call, state.down, distance), [])),
            ("down", self.by_down.get((call, state.down), [])),
            ("call", self.by_call.get(call, [])),
        ]

    def cdf(self, state: SnapState, call: str, k: int | None) -> list[float]:
        """Return the exact mixture CDF over signed gains at all thresholds.

        Returns:
            One cumulative probability for each configured gain threshold.

        Raises:
            SnapError: The selected call has no historical support.
        """
        groups = self.groups_for(state, call)
        call_gains = self.sorted_gains.get(("call", call), [])
        if not call_gains:
            message = f"No historical support for the {call} call."
            raise SnapError(message)
        cdf = [bisect_right(call_gains, threshold) / len(call_gains) for threshold in GAIN_THRESHOLDS]
        if k is None:
            return cdf
        for group_name, group_records in reversed(groups[:-1]):
            if not group_records:
                continue
            gains = self.sorted_gains[group_name, _group_key(state, call, group_name)]
            n = len(gains)
            cdf = [
                (bisect_right(gains, threshold) + k * parent) / (n + k)
                for threshold, parent in zip(GAIN_THRESHOLDS, cdf, strict=True)
            ]
        return cdf


def _distance_bin(value: int) -> str:
    if value == 1:
        return "1"
    if value <= DISTANCE_SHORT:
        return "2-3"
    if value <= DISTANCE_MEDIUM:
        return "4-6"
    if value <= DISTANCE_LONG:
        return "7-10"
    return "11+"


def _field_bin(value: int) -> str:
    if value <= FIELD_RED_ZONE:
        return "1-10"
    if value <= FIELD_TWENTY:
        return "11-20"
    if value <= FIELD_MIDFIELD:
        return "21-50"
    if value <= FIELD_OWN_TERRITORY:
        return "51-80"
    return "81-99"


def _game_context(seconds: int, score: int) -> tuple[str, str]:
    half = "late" if seconds <= LATE_HALF_SECONDS else "early"
    score_state = "trailing" if score < 0 else "leading" if score > 0 else "tied"
    return half, score_state


def _group_key(state: SnapState, call: str, group: str) -> object:
    distance = _distance_bin(state.yards_to_go)
    field = _field_bin(state.yardline_100)
    half, score = _game_context(state.seconds_remaining, state.score_differential)
    if group == "context":
        return call, state.down, distance, field, half, score
    if group == "field":
        return call, state.down, distance, field
    if group == "distance":
        return call, state.down, distance
    if group == "down":
        return call, state.down
    return call


def _context_key(state: SnapState, call: str) -> tuple[str, int, str, str, str, str]:
    distance = _distance_bin(state.yards_to_go)
    field = _field_bin(state.yardline_100)
    half, score = _game_context(state.seconds_remaining, state.score_differential)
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
    if first_year < FIRST_SEASON or last_year < first_year:
        message = f"Season range must begin at {FIRST_SEASON} and be ordered."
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
        raise SnapError(ERROR_NO_OUTCOMES)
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


def apply_transition(state: SnapState, *, yards_gained: int, turnover: bool, touchdown: bool) -> Transition:
    """Apply first-down, field-position, possession, and terminal-score rules.

    Returns:
        Terminal status, points, possession change, and the next state when any.

    Raises:
        SnapError: A turnover-return touchdown requires unsupported return rules.
    """
    if turnover and touchdown:
        raise SnapError(ERROR_TURNOVER_TD)
    offense_yardline = max(0, min(100, state.yardline_100 - yards_gained))
    if touchdown:
        return {
            "terminal": True,
            "points": 6,
            "possession_changed": False,
            "next_state": None,
        }
    if turnover or (state.down == FOURTH_DOWN and yards_gained < state.yards_to_go):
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
            "possession_changed": True,
            "next_state": _state_record(next_state),
        }
    if yards_gained >= state.yards_to_go:
        down, distance = 1, min(10, offense_yardline)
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
        "possession_changed": False,
        "next_state": _state_record(next_state),
    }


def sample_snap(records: list[PlayRecord], state: SnapState, *, call: str, seed: int, k: int) -> SnapResult:
    """Sample one linked historical outcome and apply its simple transition.

    Returns:
        A complete joint play outcome, transition, support path, and donor ID.

    Raises:
        SnapError: Call, shrinkage, or historical call support is invalid.
    """
    if call not in {"rush", "dropback"}:
        raise SnapError(ERROR_CALL)
    if k <= 0:
        raise SnapError(ERROR_SHRINKAGE)
    model = _WholePlayOutcomeModel.fit(records)
    groups = model.groups_for(state, call)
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
    outcome: Outcome = {
        "yards_gained": selected.yards_gained,
        "complete_pass": selected.complete_pass,
        "sack": selected.sack,
        "scramble": selected.scramble,
        "interception": selected.interception,
        "fumble_lost": selected.fumble_lost,
        "touchdown": selected.touchdown,
    }
    transition = apply_transition(
        state,
        yards_gained=selected.yards_gained,
        turnover=selected.interception or selected.fumble_lost,
        touchdown=selected.touchdown,
    )
    return {
        "outcome": outcome,
        "transition": transition,
        "metadata": {
            "model_version": MODEL_VERSION,
            "seed": seed,
            "shrinkage_k": k,
            "selected_support_level": selected_level,
            "support_path": support_path,
            "donor": {"season": selected.season, "game_id": selected.game_id, "play_id": selected.play_id},
        },
    }


def _yard_brier(
    model: _WholePlayOutcomeModel,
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
    game_context = _game_context(state.seconds_remaining, state.score_differential)
    key = (record.call, state.down, state.yards_to_go, state.yardline_100, game_context, k)
    if key not in cache:
        cdf = model.cdf(state, record.call, k)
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
        for _replicate in range(BOOTSTRAP_REPLICATES):
            sample, draw_index = _bootstrap_delta_sample(seasons, draw_index)
            samples.append(sample)
        interval = {
            "estimate": estimate,
            "lower": _percentile(samples, 0.025),
            "upper": _percentile(samples, 0.975),
        }
    return {
        "method": "paired season-stratified game bootstrap with replacement",
        "replicates": BOOTSTRAP_REPLICATES,
        "seed": BOOTSTRAP_SEED,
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
            sampled = games[_bootstrap_draw_index(BOOTSTRAP_SEED, draw_index, len(games))]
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
    model = _WholePlayOutcomeModel.fit(training)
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
        bool(
            model.by_context.get(
                _context_key(
                    SnapState(
                        record.down,
                        record.yards_to_go,
                        record.yardline_100,
                        record.quarter,
                        record.half_seconds_remaining,
                        record.score_differential,
                    ),
                    record.call,
                ),
                [],
            )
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
            "provisional": season == PROVISIONAL_SEASON,
        },
        game_losses,
    )


def evaluate_snap_outcomes(
    source_dir: Path,
    destination: Path,
    *,
    first_year: int = FIRST_SEASON,
    last_year: int = 2026,
) -> SnapEvaluationReport:
    """Tune full-play shrinkage on 2016-2017 and score later seasons.

    Returns:
        Validation selection, rolling held-out scores, and data-quality counts.

    Raises:
        SnapError: The requested range omits the required training or evaluation years.
    """
    if first_year != FIRST_SEASON or last_year < FIRST_EVALUATION_SEASON:
        raise SnapError(ERROR_EVALUATION_RANGE)
    records = load_play_records(source_dir, first_year=first_year, last_year=last_year)
    validation: dict[int, float] = dict.fromkeys(SHRINKAGE_CANDIDATES, 0.0)
    validation_plays = 0
    validation_folds: list[ValidationFold] = []
    for season in VALIDATION_SEASONS:
        training = [record for record in records if first_year <= record.season < season]
        held_out = [record for record in records if record.season == season]
        if not training or not held_out:
            message = f"Validation season {season} lacks training or eligible held-out plays."
            raise SnapError(message)
        model = _WholePlayOutcomeModel.fit(training)
        cache: dict[tuple[object, ...], tuple[list[float], list[float]]] = {}
        validation_folds.append({"season": season, "training_through": season - 1, "plays": len(held_out)})
        validation_plays += len(held_out)
        for k in SHRINKAGE_CANDIDATES:
            validation[k] += sum(_yard_brier(model, record, k, cache) for record in held_out)
    selected_k = min(SHRINKAGE_CANDIDATES, key=lambda value: (validation[value] / validation_plays, -value))
    evaluation: list[SeasonEvaluation] = []
    game_losses: list[GameLoss] = []
    for season in range(FIRST_EVALUATION_SEASON, last_year + 1):
        training = [record for record in records if record.season < season]
        held_out = [record for record in records if record.season == season]
        if not held_out:
            continue
        season_report, season_losses = _score_evaluation_season(season, training, held_out, selected_k)
        evaluation.append(season_report)
        game_losses.extend(season_losses)
    report: SnapEvaluationReport = {
        "method": "rolling whole-play outcome model with nested context backoff",
        "model_version": MODEL_VERSION,
        "training_start": first_year,
        "input_sha256": {
            str(year): hashlib.sha256((source_dir / f"play_by_play_{year}.parquet").read_bytes()).hexdigest()
            for year in range(first_year, last_year + 1)
        },
        "validation": {
            "seasons": validation_folds,
            "candidate_ks": list(SHRINKAGE_CANDIDATES),
            "pooled_cumulative_gain_brier": [
                {"k": k, "brier": validation[k] / validation_plays} for k in SHRINKAGE_CANDIDATES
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
