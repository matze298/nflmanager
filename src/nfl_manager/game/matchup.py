"""Untimed alternating-possession manager matchups."""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

from nfl_manager.data.play_config import DEFAULT_CONFIG
from nfl_manager.data.play_interfaces import PlayRecord, SnapState
from nfl_manager.game.drive import INITIAL_STATE, DrivePlay, DriveResult, DriveSession

if TYPE_CHECKING:
    from nfl_manager.data.snap.model import WholePlayOutcomeModel


class TrainingCallPolicy:
    """Historical contextual play-call probabilities with down-level shrinkage."""

    def __init__(self, records: list[PlayRecord], *, k: int | None = None) -> None:
        """Fit call counts from the supplied training records only."""
        self._down: dict[int, Counter[str]] = defaultdict(Counter)
        self._context: dict[tuple[int, str, str, str, str], Counter[str]] = defaultdict(Counter)
        self._global: Counter[str] = Counter()
        self._k = DEFAULT_CONFIG.call_shrinkage_k if k is None else k
        for record in records:
            self._down[record.down][record.call] += 1
            half = "late" if record.half_seconds_remaining <= DEFAULT_CONFIG.late_half_seconds else "early"
            score = "trail" if record.score_differential < 0 else "ahead" if record.score_differential > 0 else "tied"
            key = (
                record.down,
                DEFAULT_CONFIG.distance_bin(record.yards_to_go),
                DEFAULT_CONFIG.field_bin(record.yardline_100),
                half,
                score,
            )
            self._context[key][record.call] += 1
            self._global[record.call] += 1

    def dropback_probability(self, state: SnapState) -> float:
        """Return contextual dropback probability shrunk toward the down rate."""
        base = self._down[state.down]
        base_total = sum(base.values())
        global_total = sum(self._global.values())
        global_rate = self._global["dropback"] / global_total if global_total else 0.5
        down_rate = base["dropback"] / base_total if base_total else global_rate
        half = "late" if state.seconds_remaining <= DEFAULT_CONFIG.late_half_seconds else "early"
        score = "trail" if state.score_differential < 0 else "ahead" if state.score_differential > 0 else "tied"
        local = self._context[
            state.down,
            DEFAULT_CONFIG.distance_bin(state.yards_to_go),
            DEFAULT_CONFIG.field_bin(state.yardline_100),
            half,
            score,
        ]
        return (local["dropback"] + self._k * down_rate) / (sum(local.values()) + self._k)


def _stream_seed(seed: int, stream: str, index: int = 0) -> int:
    digest = hashlib.sha256(f"nfl-manager-matchup:{seed}:{stream}:{index}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def _unit(seed: int) -> float:
    return (seed >> 11) / (1 << 53)


@dataclass(frozen=True)
class MatchupResult:
    """Completed matchup summary with possession logs and final score."""

    seed: int
    possessions_per_side: int
    drives: tuple[tuple[str, DriveResult], ...]
    manager_score: int
    opponent_score: int
    complete: bool
    reason: str


class MatchupSession:
    """Alternate manager and automated possessions until the game or input ends."""

    def __init__(
        self,
        sampler: WholePlayOutcomeModel,
        policy: TrainingCallPolicy,
        *,
        seed: int,
        k: int,
        possessions_per_side: int = 2,
    ) -> None:
        """Start the manager's first possession.

        Raises:
            ValueError: Possessions per side is less than one.
        """
        if possessions_per_side < 1:
            message = "possessions_per_side must be positive"
            raise ValueError(message)
        self._sampler, self._policy, self._seed, self._k = sampler, policy, seed, k
        self._limit = possessions_per_side
        self._manager_score = self._opponent_score = 0
        self._drives: list[tuple[str, DriveResult]] = []
        self._owner = "Manager"
        self._session = self._new_drive(0)
        self._complete = True
        self._reason = "matchup complete"

    @property
    def state(self) -> SnapState | None:
        """Current manager decision state, or None while opponent runs / game ended."""
        return self._session.state if self._owner == "Manager" and self._session else None

    @property
    def owner(self) -> str:
        """Current possession owner."""
        return self._owner

    @property
    def score(self) -> tuple[int, int]:
        """Manager and opponent score."""
        return self._manager_score, self._opponent_score

    @property
    def drives(self) -> tuple[tuple[str, DriveResult], ...]:
        """Recorded finished possessions."""
        return tuple(self._drives)

    def step(self, call: str) -> DrivePlay:
        """Apply one manager call, then run the opponent's response automatically.

        Returns:
            The manager's sampled play.

        Raises:
            ValueError: No manager call is available in the current matchup state.
        """
        if self._owner != "Manager" or self._session is None or self._session.state is None:
            message = "No manager call is currently available."
            raise ValueError(message)
        play = self._session.step(call)
        if self._session.state is None:
            self._finish_drive()
            if self._complete:
                self._run_opponent()
        return play

    def finish(self, reason: str = "manager quit or input ended") -> MatchupResult:
        """Return an incomplete result if the manager stopped mid-possession."""
        if self._owner == "Manager" and self._session is not None and self._session.state is not None:
            result = self._session.finish(reason)
            self._drives.append((self._owner, result))
            self._complete = False
            self._reason = reason
        return MatchupResult(
            self._seed,
            self._limit,
            tuple(self._drives),
            self._manager_score,
            self._opponent_score,
            self._complete,
            self._reason,
        )

    def _new_drive(self, possession_index: int, known_state: SnapState | None = None) -> DriveSession:
        manager_margin = self._manager_score - self._opponent_score
        differential = manager_margin if possession_index % 2 == 0 else -manager_margin
        base = INITIAL_STATE if known_state is None else known_state
        state = SnapState(
            base.down, base.yards_to_go, base.yardline_100, base.quarter, base.seconds_remaining, differential
        )
        return DriveSession(
            self._sampler, seed=_stream_seed(self._seed, "outcome", possession_index), k=self._k, initial_state=state
        )

    def _finish_drive(self) -> None:
        session = self._session
        if session is None:
            message = "No possession is active."
            raise RuntimeError(message)
        result = session.finish()
        self._drives.append((self._owner, result))
        known_state = None
        if result.plays and result.plays[-1].result["transition"]["possession_changed"]:
            record = result.plays[-1].result["transition"]["next_state"]
            if record is not None:
                known_state = SnapState(**record)
        if self._owner == "Manager":
            self._manager_score += result.offense_points
            self._opponent_score += result.defense_points
        else:
            self._opponent_score += result.offense_points
            self._manager_score += result.defense_points
        if not result.complete:
            self._complete, self._reason = False, result.reason
            return
        manager_possessions = sum(owner == "Manager" for owner, _ in self._drives)
        opponent_possessions = sum(owner == "Opponent" for owner, _ in self._drives)
        if manager_possessions >= self._limit and opponent_possessions >= self._limit:
            self._session = None
            return
        self._owner = "Opponent" if self._owner == "Manager" else "Manager"
        # A known new-possession spot is retained; scores and unknown spots restart at own 25.
        self._session = self._new_drive(len(self._drives), known_state)

    def _run_opponent(self) -> None:
        while self._owner == "Opponent" and self._session is not None and self._session.state is not None:
            state = self._session.state
            probability = self._policy.dropback_probability(state)
            seed = _stream_seed(self._seed, f"call:{len(self._drives)}", self._session.play_count)
            call = "dropback" if _unit(seed) < probability else "rush"
            self._session.step(call)
        if self._owner == "Opponent" and self._session is not None:
            self._finish_drive()
