"""Shared domain and serialized interfaces for play models."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TypedDict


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
            message = "Down must be between 1 and 4."
            raise SnapError(message)
        if self.yards_to_go < 1:
            message = "Yards to go must be positive."
            raise SnapError(message)
        if self.yardline_100 not in range(1, 100):
            message = "Field position must be between the 1 and 99."
            raise SnapError(message)
        if self.quarter not in range(1, 5):
            message = "The first snap model supports regulation quarters 1 through 4."
            raise SnapError(message)
        if self.seconds_remaining < 0:
            message = "Seconds remaining cannot be negative."
            raise SnapError(message)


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
    scoring_side: str | None
    stopped: bool
    reason: str | None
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


class FootballMetrics(TypedDict):
    """Predicted and observed rates for one held-out snap cohort."""

    predicted_mean_yards: float
    observed_mean_yards: float
    predicted_mean_yards_mae: float
    predicted_conversion_rate: float
    observed_conversion_rate: float
    predicted_sack_rate: float
    observed_sack_rate: float
    predicted_turnover_rate: float
    observed_turnover_rate: float
    predicted_explosive_rate: float
    observed_explosive_rate: float
    predicted_touchdown_rate: float
    observed_touchdown_rate: float
    touchdown_brier: float
    third_and_six_plays: float
    third_and_six_predicted_conversion_rate: float | None
    third_and_six_observed_conversion_rate: float | None


class SeasonEvaluation(FootballMetrics):
    """Annual held-out gain scores and football interpretation metrics."""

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
    donor_outcome: Outcome
    transition: Transition
    metadata: SampleMetadata
