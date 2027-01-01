"""Typed replay identity and call history for a matchup."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from nfl_manager.game.matchup import MatchupResult
    from nfl_manager.game.setup import MatchupSetup


class ReplayPossession(TypedDict):
    """Owner and calls recorded for one possession."""

    owner: str
    calls: list[str]


class ReplayTimeout(TypedDict):
    """One timeout event in a reproducible matchup."""

    owner: str
    half: int
    seconds_remaining: int


class ReplayFieldGoal(TypedDict):
    """One field-goal attempt and recorded outcome in a reproducible matchup."""

    owner: str
    attempt_distance_yards: int
    made: bool
    seed: int
    receiving_yardline_100: int


@dataclass(frozen=True)
class ReplayIdentity:
    """Inputs needed to identify a reproducible matchup replay."""

    training_cutoff: int
    snapshot_sha256: str
    model_version: str
    seed: int
    calls: tuple[ReplayPossession, ...]
    timeouts: tuple[ReplayTimeout, ...]
    field_goals: tuple[ReplayFieldGoal, ...]


def build_replay_identity(result: MatchupResult, setup: MatchupSetup, seed: int) -> ReplayIdentity:
    """Build replay identity from the setup and completed or partial game result.

    Returns:
        The archive, model, seed and call history identifying the replay.
    """
    calls = tuple(
        ReplayPossession(
            owner=owner,
            calls=[play.call for play in drive_result.plays]
            + (["punt"] if drive_result.punt is not None else [])
            + (["field_goal"] if drive_result.field_goal is not None else []),
        )
        for owner, drive_result in result.drives
    )
    return ReplayIdentity(
        training_cutoff=setup.training_cutoff,
        snapshot_sha256=setup.snapshot_sha256,
        model_version=setup.model_version,
        seed=seed,
        calls=calls,
        timeouts=tuple(
            ReplayTimeout(owner=event.owner, half=event.half, seconds_remaining=event.seconds_remaining)
            for event in result.timeouts
        ),
        field_goals=tuple(
            ReplayFieldGoal(
                owner=owner,
                attempt_distance_yards=drive_result.field_goal.attempt_distance_yards,
                made=drive_result.field_goal.made,
                seed=drive_result.field_goal.seed,
                receiving_yardline_100=drive_result.field_goal.receiving_yardline_100,
            )
            for owner, drive_result in result.drives
            if drive_result.field_goal is not None
        ),
    )


def format_replay_identity(identity: ReplayIdentity) -> str:
    """Format the replay identity shown by the command line.

    Returns:
        A replay identity line with JSON-encoded call history.
    """
    return (
        f"Replay: training_cutoff={identity.training_cutoff}, snapshot_sha256={identity.snapshot_sha256}, "
        f"model_version={identity.model_version}, seed={identity.seed}, calls={json.dumps(identity.calls)}, "
        f"timeouts={json.dumps(identity.timeouts)}, field_goals={json.dumps(identity.field_goals)}"
    )
