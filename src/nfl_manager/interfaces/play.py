"""Shared domain records and sampler results for play simulation."""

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


class SnapResult(TypedDict):
    """One sampled outcome and its rule transition."""

    outcome: Outcome
    donor_outcome: Outcome
    transition: Transition
    metadata: SampleMetadata
