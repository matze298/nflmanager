"""Timed alternating-possession manager matchups."""

from __future__ import annotations

import random
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import TYPE_CHECKING

from nfl_manager.data.play_config import DEFAULT_CONFIG
from nfl_manager.data.play_interfaces import PlayRecord, SnapResult, SnapState
from nfl_manager.game.drive import INITIAL_STATE, DrivePlay, DriveResult, DriveSession

if TYPE_CHECKING:
    from nfl_manager.data.snap.model import WholePlayOutcomeModel

QUARTER_SECONDS = 900
HALF_SECONDS = 1800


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


@dataclass(frozen=True)
class MatchupResult:
    """Completed matchup summary with possession logs and final score."""

    seed: int
    drives: tuple[tuple[str, DriveResult], ...]
    manager_score: int
    opponent_score: int
    complete: bool
    reason: str


class MatchupSession:
    """Alternate manager and automated possessions through the first half."""

    def __init__(
        self,
        sampler: WholePlayOutcomeModel,
        policy: TrainingCallPolicy,
        *,
        seed: int,
        k: int,
    ) -> None:
        """Start the manager at own 25 with 30 minutes remaining in the half."""
        self._sampler, self._policy, self._seed, self._k = sampler, policy, seed, k
        self._outcome_rng = random.Random(  # ruff: ignore[suspicious-non-cryptographic-random-usage] -- deterministic game replay.
            f"nfl-manager-matchup:outcome:{seed}"
        )
        self._call_rng = random.Random(  # ruff: ignore[suspicious-non-cryptographic-random-usage] -- deterministic game replay.
            f"nfl-manager-matchup:call:{seed}"
        )
        self._seconds_remaining = HALF_SECONDS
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
    def seconds_remaining(self) -> int:
        """Total first-half seconds remaining, from 1800 through zero."""
        return self._seconds_remaining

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
        play = self._advance_clock(play)
        if self._seconds_remaining == 0 and self._session.state is not None:
            self._session.end("halftime")
        if self._session.state is None:
            self._finish_drive()
            if self._complete and self._seconds_remaining > 0:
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
            base.down,
            base.yards_to_go,
            base.yardline_100,
            1 if self._seconds_remaining > QUARTER_SECONDS else 2,
            self._seconds_remaining,
            differential,
        )
        return DriveSession(self._sampler, seed=self._outcome_rng.getrandbits(64), k=self._k, initial_state=state)

    def _finish_drive(self) -> None:
        session = self._session
        if session is None:
            message = "No possession is active."
            raise RuntimeError(message)
        result = session.finish()
        self._drives.append((self._owner, result))
        known_state = None
        if result.plays and result.plays[-1].result["transition"]["possession_changed"]:
            last_play = result.plays[-1]
            record = last_play.result["transition"]["next_state"]
            if last_play.continuation_state is not None:
                known_state = last_play.continuation_state
            elif record is not None:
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
        if self._seconds_remaining == 0:
            self._session = None
            self._reason = "halftime"
            return
        self._owner = "Opponent" if self._owner == "Manager" else "Manager"
        # A known new-possession spot is retained; scores and unknown spots restart at own 25.
        self._session = self._new_drive(len(self._drives), known_state)

    def _run_opponent(self) -> None:
        while self._owner == "Opponent" and self._session is not None and self._session.state is not None:
            state = self._session.state
            probability = self._policy.dropback_probability(state)
            call = "dropback" if self._call_rng.random() < probability else "rush"
            play = self._session.step(call)
            self._advance_clock(play)
            if self._seconds_remaining == 0 and self._session.state is not None:
                self._session.end("halftime")
        if self._owner == "Opponent" and self._session is not None:
            self._finish_drive()

    def _advance_clock(self, play: DrivePlay) -> DrivePlay:
        """Apply game clock runoff and rewrite the recorded continuation state.

        Returns:
            The play with exact post-snap clock metadata.
        """
        transition = play.result["transition"]
        runoff = snap_clock_runoff(play.call, play.result)
        remaining = max(0, self._seconds_remaining - runoff)
        if self._seconds_remaining > QUARTER_SECONDS and remaining < QUARTER_SECONDS:
            remaining = QUARTER_SECONDS
        self._seconds_remaining = remaining
        play = DrivePlay(play.index, play.state, play.call, play.seed, play.result, remaining)
        if self._session is not None:
            self._session.update_last_play(play)
        next_state = transition["next_state"]
        if next_state is None or self._session is None:
            return play
        margin = self._manager_score - self._opponent_score
        differential = margin if self._owner == "Manager" else -margin
        state = SnapState(
            next_state["down"],
            next_state["yards_to_go"],
            next_state["yardline_100"],
            1 if remaining > QUARTER_SECONDS else 2,
            remaining,
            differential,
        )
        return self._session.set_timed_next_state(state)


def snap_clock_runoff(call: str, result: SnapResult) -> int:
    """Return the simplified first-half clock cost for one sampled snap."""
    transition = result["transition"]
    outcome = result["outcome"]
    continuing = not transition["terminal"] and not transition["possession_changed"]
    if continuing and (call == "rush" or outcome["complete_pass"] or outcome["sack"] or outcome["scramble"]):
        return 36
    return 6
