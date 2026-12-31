"""Shared configuration for historical play models."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class SnapModelVersion(StrEnum):
    """Supported whole-play model versions used by the shared config."""

    FIELD_BINS = "whole-play-hierarchical-v1"
    EXACT_GOAL_LINE = "whole-play-hierarchical-v2"
    EXACT_GOAL_LINE_50 = "whole-play-hierarchical-v2-through-50"
    EXACT_GOAL_LINE_99 = "whole-play-hierarchical-v2-through-99"
    CENSORED_TD_GAIN = "whole-play-hierarchical-v3-censored-td-gain"

    @property
    def exact_goal_line_limit(self) -> int | None:
        """Farthest yardline using exact-yardline outcome pools, if enabled."""
        return {
            SnapModelVersion.FIELD_BINS: None,
            SnapModelVersion.EXACT_GOAL_LINE: 20,
            SnapModelVersion.EXACT_GOAL_LINE_50: 50,
            SnapModelVersion.EXACT_GOAL_LINE_99: 99,
            SnapModelVersion.CENSORED_TD_GAIN: 20,
        }[self]

    @property
    def uses_censored_td_gain(self) -> bool:
        """Whether touchdown gains use the right-censored KM tail."""
        return self is SnapModelVersion.CENSORED_TD_GAIN


@dataclass(frozen=True, slots=True)
class PlayModelConfig:
    """Protocol and model-version settings shared by play models."""

    first_season: int = 1999
    validation_seasons: tuple[int, ...] = (2016, 2017)
    first_evaluation_season: int = 2018
    provisional_season: int = 2026
    shrinkage_candidates: tuple[int, ...] = (10, 50, 200)
    call_shrinkage_k: int = 10
    outcome_shrinkage_k: int = 200
    bootstrap_replicates: int = 10_000
    bootstrap_seed: int = 20261228
    late_half_seconds: int = 120
    distance_short: int = 3
    distance_medium: int = 6
    distance_long: int = 10
    field_red_zone: int = 10
    field_twenty: int = 20
    field_midfield: int = 50
    field_own_territory: int = 80
    snap_model_version: SnapModelVersion = SnapModelVersion.CENSORED_TD_GAIN

    def distance_bin(self, value: int) -> str:
        """Return the yards to go category used by both models."""
        if value == 1:
            return "1"
        if value <= self.distance_short:
            return "2-3"
        if value <= self.distance_medium:
            return "4-6"
        if value <= self.distance_long:
            return "7-10"
        return "11+"

    def field_bin(self, value: int) -> str:
        """Return the offense-relative field position category."""
        if value <= self.field_red_zone:
            return "1-10"
        if value <= self.field_twenty:
            return "11-20"
        if value <= self.field_midfield:
            return "21-50"
        if value <= self.field_own_territory:
            return "51-80"
        return "81-99"


DEFAULT_CONFIG = PlayModelConfig()
