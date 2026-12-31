"""Fixed outcomes for drive and matchup tests."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import create_autospec

from nfl_manager.data.snap.model import WholePlayOutcomeModel

if TYPE_CHECKING:
    from collections.abc import Sequence

    from nfl_manager.data.play_interfaces import SnapResult


def fixed_sampler(results: Sequence[SnapResult]) -> WholePlayOutcomeModel:
    """Create a model-shaped sampler with fixed transitions.

    Returns:
        An autospecced sampler that yields the supplied transitions.
    """
    sampler = create_autospec(WholePlayOutcomeModel, instance=True, spec_set=True)
    sampler.sample.side_effect = results
    assert isinstance(sampler, WholePlayOutcomeModel)
    return sampler
