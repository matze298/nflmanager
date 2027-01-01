"""Build the default archive-backed components for a matchup session."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from nfl_manager.data.play_config import DEFAULT_CONFIG
from nfl_manager.data.snap.model import WholePlayOutcomeModel, load_play_records
from nfl_manager.game.policies import TrainingCallPolicy
from nfl_manager.game.samplers import WholePlayOutcomeSampler
from nfl_manager.interfaces.play import SnapError

if TYPE_CHECKING:
    from pathlib import Path

    from nfl_manager.game.interfaces import CallPolicy, OutcomeSampler


@dataclass(frozen=True)
class MatchupSetup:
    """Fitted matchup components and their training-data identity."""

    sampler: OutcomeSampler
    call_policy: CallPolicy
    training_cutoff: int
    snapshot_sha256: str
    model_version: str


def load_matchup_setup(source_dir: Path, training_cutoff: int | None = None) -> MatchupSetup:
    """Fit the default outcome sampler and call policy from a local PBP archive.

    The historical records are loaded and fitted once for a matchup. The
    snapshot hash includes only admitted seasons at or after the configured
    model start year.

    Returns:
        Fitted defaults and an identity for the admitted archive snapshot.

    Raises:
        SnapError: No local play data matches the requested cutoff.
    """
    files = sorted(source_dir.glob("play_by_play_*.parquet"))
    seasons = {
        int(path.stem.removeprefix("play_by_play_")): path
        for path in files
        if path.stem.removeprefix("play_by_play_").isdigit()
    }
    if training_cutoff is not None:
        seasons = {year: path for year, path in seasons.items() if year <= training_cutoff}
    if not seasons:
        message = f"no local play data found in {source_dir} at the requested cutoff"
        raise SnapError(message)
    cutoff = max(seasons)
    records = load_play_records(source_dir, first_year=DEFAULT_CONFIG.first_season, last_year=cutoff)
    sampler = WholePlayOutcomeModel.fit(records, config=DEFAULT_CONFIG)
    call_policy = TrainingCallPolicy(records, k=DEFAULT_CONFIG.call_shrinkage_k)
    input_hashes = {
        str(year): hashlib.sha256(path.read_bytes()).hexdigest()
        for year, path in sorted(seasons.items())
        if year >= DEFAULT_CONFIG.first_season
    }
    snapshot_sha256 = hashlib.sha256(json.dumps(input_hashes, sort_keys=True).encode()).hexdigest()
    return MatchupSetup(
        sampler=WholePlayOutcomeSampler(sampler),
        call_policy=call_policy,
        training_cutoff=cutoff,
        snapshot_sha256=snapshot_sha256,
        model_version=sampler.model_version,
    )
