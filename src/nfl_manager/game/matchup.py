"""Four-quarter alternating-possession manager matchups."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

from nfl_manager.game.drive import INITIAL_STATE, DrivePlay, DriveResult, DriveSession
from nfl_manager.interfaces.play import SnapState
from nfl_manager.rules.clock import HALF_SECONDS, QUARTER_SECONDS, advance_half_clock, snap_clock_runoff

if TYPE_CHECKING:
    from nfl_manager.game.interfaces import CallPolicy, OutcomeSampler


@dataclass(frozen=True)
class MatchupResult:
    """Completed matchup summary with possession logs and final score."""

    seed: int
    drives: tuple[tuple[str, DriveResult], ...]
    manager_score: int
    opponent_score: int
    complete: bool
    reason: str


@dataclass(frozen=True)
class PlayedSnap:
    """One sampled snap in the order it occurred during a manager turn."""

    owner: str
    play: DrivePlay
    seconds_remaining_after: int


@dataclass(frozen=True)
class MatchupTurn:
    """Ordered work and score/clock snapshot produced by one manager decision."""

    plays: tuple[PlayedSnap, ...]
    completed_drives: tuple[tuple[str, DriveResult], ...]
    manager_score: int
    opponent_score: int
    seconds_remaining: int
    halftime_score: tuple[int, int] | None = None


class MatchupSession:
    """Alternate manager and automated possessions through regulation."""

    def __init__(
        self,
        sampler: OutcomeSampler,
        policy: CallPolicy,
        *,
        seed: int,
    ) -> None:
        """Start the manager at own 25 with 30 minutes remaining in Q1/Q2."""
        self._sampler, self._policy, self._seed = sampler, policy, seed
        self._outcome_rng = random.Random(  # ruff: ignore[suspicious-non-cryptographic-random-usage] -- deterministic game replay.
            f"nfl-manager-matchup:outcome:{seed}"
        )
        self._call_rng = random.Random(  # ruff: ignore[suspicious-non-cryptographic-random-usage] -- deterministic game replay.
            f"nfl-manager-matchup:call:{seed}"
        )
        self._seconds_remaining = HALF_SECONDS
        self._half = 1
        self._manager_score = self._opponent_score = 0
        self._drives: list[tuple[str, DriveResult]] = []
        self._owner = "Manager"
        self._session = self._new_drive()
        self._complete = True
        self._reason = "regulation complete"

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
        """Seconds remaining in the current half, from 1800 through zero."""
        return self._seconds_remaining

    @property
    def drives(self) -> tuple[tuple[str, DriveResult], ...]:
        """Recorded finished possessions."""
        return tuple(self._drives)

    def step(self, call: str) -> MatchupTurn:
        """Apply one manager call, then run the opponent's response automatically.

        Returns:
            Ordered sampled plays and the final score/clock snapshot for this turn.

        Raises:
            ValueError: No manager call is available in the current matchup state.
        """
        if self._owner != "Manager" or self._session is None or self._session.state is None:
            message = "No manager call is currently available."
            raise ValueError(message)
        first_new_drive = len(self._drives)
        owner = self._owner
        halftime_score = None
        play = self._advance_clock(self._session.step(call))
        played = [PlayedSnap(owner, play, self._seconds_remaining)]
        if self._seconds_remaining == 0 and self._session.state is not None:
            self._session.end("halftime" if self._half == 1 else "regulation complete")
        if self._session.state is None:
            self._finish_drive()
            if self._half == 1 and self._seconds_remaining == 0 and self._complete:
                halftime_score = (self._manager_score, self._opponent_score)
                self._start_second_half()
            if self._complete and self._seconds_remaining > 0:
                halftime_score = self._run_opponent(played) or halftime_score
        return MatchupTurn(
            tuple(played),
            tuple(self._drives[first_new_drive:]),
            self._manager_score,
            self._opponent_score,
            self._seconds_remaining,
            halftime_score,
        )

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

    def _new_drive(self, known_state: SnapState | None = None) -> DriveSession:
        manager_margin = self._manager_score - self._opponent_score
        differential = manager_margin if self._owner == "Manager" else -manager_margin
        base = INITIAL_STATE if known_state is None else known_state
        quarter = self._quarter_for_clock(self._seconds_remaining)
        state = SnapState(
            base.down,
            base.yards_to_go,
            base.yardline_100,
            quarter,
            self._seconds_remaining,
            differential,
        )
        return DriveSession(self._sampler, seed=self._outcome_rng.getrandbits(64), initial_state=state)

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
            self._reason = "halftime" if self._half == 1 else "regulation complete"
            return
        self._owner = "Opponent" if self._owner == "Manager" else "Manager"
        # A known new-possession spot is retained; scores and unknown spots restart at own 25.
        self._session = self._new_drive(known_state)

    def _start_second_half(self) -> None:
        """Apply the provisional halftime kickoff and give the opponent Q3 possession."""
        self._half = 2
        self._seconds_remaining = HALF_SECONDS
        self._owner = "Opponent"
        self._session = self._new_drive()

    def _run_opponent(self, played: list[PlayedSnap]) -> tuple[int, int] | None:
        halftime_score = None
        while self._owner == "Opponent" and self._session is not None:
            while self._session is not None and self._session.state is not None:
                state = self._session.state
                probability = self._policy.dropback_probability(state)
                call = "dropback" if self._call_rng.random() < probability else "rush"
                play = self._advance_clock(self._session.step(call))
                played.append(PlayedSnap(self._owner, play, self._seconds_remaining))
                if self._seconds_remaining == 0 and self._session.state is not None:
                    self._session.end("halftime" if self._half == 1 else "regulation complete")
            if self._session is None:
                return halftime_score
            self._finish_drive()
            if self._half == 1 and self._seconds_remaining == 0 and self._complete:
                halftime_score = (self._manager_score, self._opponent_score)
                self._start_second_half()
            else:
                return halftime_score
        return halftime_score

    def _advance_clock(self, play: DrivePlay) -> DrivePlay:
        """Apply game clock runoff and rewrite the recorded continuation state.

        Returns:
            The play with exact post-snap clock metadata.
        """
        transition = play.result["transition"]
        runoff = snap_clock_runoff(play.call, play.result)
        remaining = advance_half_clock(self._seconds_remaining, runoff)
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
            self._quarter_for_clock(remaining),
            remaining,
            differential,
        )
        return self._session.set_timed_next_state(state)

    def _quarter_for_clock(self, seconds_remaining: int) -> int:
        """Return the regulation quarter for the active half clock."""
        return (1 if self._half == 1 else 3) + int(seconds_remaining <= QUARTER_SECONDS)
