"""Narrow contracts between game orchestration and replaceable components."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from nfl_manager.interfaces.play import SnapResult, SnapState


class OutcomeSampler(Protocol):
    """Provide one complete sampled play outcome for a scrimmage state."""

    def sample(self, state: SnapState, *, call: str, seed: int) -> SnapResult:
        """Sample one outcome with explicit replay inputs."""


class CallPolicy(Protocol):
    """Choose an offense call from its current observable game state."""

    def dropback_probability(self, state: SnapState) -> float:
        """Return the probability of calling a dropback in the given state."""
