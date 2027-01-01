"""Adapters that expose statistical outcome models to the game sampler contract."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from nfl_manager.data.snap.model import WholePlayOutcomeModel
    from nfl_manager.interfaces.play import SnapResult, SnapState


@dataclass(frozen=True)
class WholePlayOutcomeSampler:
    """Bind the fitted model's configured shrinkage into the game sampler interface."""

    model: WholePlayOutcomeModel

    def sample(self, state: SnapState, *, call: str, seed: int) -> SnapResult:
        """Sample one outcome with the model's configured shrinkage.

        Returns:
            The sampled outcome and raw transition.
        """
        return self.model.sample(state, call=call, seed=seed, k=self.model.config.outcome_shrinkage_k)
