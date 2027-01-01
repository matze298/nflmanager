"""Fixed outcomes for drive and matchup tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from nfl_manager.game.interfaces import OutcomeSampler
    from nfl_manager.interfaces.play import SnapResult, SnapState


class FixedSampler:
    """Yield fixed transitions through the game sampler contract."""

    def __init__(self, results: Sequence[SnapResult]) -> None:
        """Store the transitions in call order."""
        self._results = iter(results)

    def sample(self, state: SnapState, *, call: str, seed: int) -> SnapResult:
        """Return the next fixed transition."""
        del state, call, seed
        return next(self._results)


def fixed_sampler(results: Sequence[SnapResult]) -> OutcomeSampler:
    """Create a sampler that yields the supplied transitions in order.

    Returns:
        A sampler implementation for game tests.
    """
    return FixedSampler(results)
