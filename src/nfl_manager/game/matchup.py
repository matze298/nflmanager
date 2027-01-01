"""Four-quarter alternating-possession manager matchups."""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

from nfl_manager.game.drive import INITIAL_STATE, DrivePlay, DriveResult, DriveSession, FieldGoalResult, PuntResult
from nfl_manager.game.policies import opponent_should_attempt_field_goal, opponent_should_punt
from nfl_manager.interfaces.play import SnapResult, SnapState
from nfl_manager.rules.clock import (
    BETWEEN_PLAY_SECONDS,
    HALF_SECONDS,
    QUARTER_SECONDS,
    SNAP_SECONDS,
    TIMEOUTS_PER_HALF,
    TWO_MINUTE_WARNING_SECONDS,
    advance_half_clock,
    between_play_runoff,
    snap_clock_runoff,
)
from nfl_manager.rules.transition import FOURTH_DOWN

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
    timeouts: tuple[TimeoutEvent, ...] = ()


@dataclass(frozen=True)
class TimeoutEvent:
    """One offensive timeout charged after a continuing snap."""

    owner: str
    half: int
    seconds_remaining: int


@dataclass(frozen=True)
class PlayedSnap:
    """One sampled snap in the order it occurred during a manager turn."""

    owner: str
    play: DrivePlay
    seconds_remaining_after: int
    warning_after: bool = False
    timeout_used_after: bool = False


@dataclass(frozen=True)
class PlayedPunt:
    """One punt in the order it occurred during a manager turn."""

    owner: str
    punt: PuntResult
    seconds_remaining_after: int
    warning_after: bool = False


@dataclass(frozen=True)
class PlayedFieldGoal:
    """One field-goal attempt in the order it occurred during a manager turn."""

    owner: str
    field_goal: FieldGoalResult
    seconds_remaining_after: int
    warning_after: bool = False


@dataclass(frozen=True)
class MatchupTurn:
    """Ordered work and score/clock snapshot produced by one manager decision."""

    events: tuple[PlayedSnap | PlayedPunt | PlayedFieldGoal, ...]
    completed_drives: tuple[tuple[str, DriveResult], ...]
    manager_score: int
    opponent_score: int
    seconds_remaining: int
    halftime_score: tuple[int, int] | None = None

    @property
    def plays(self) -> tuple[PlayedSnap, ...]:
        """Sampled scrimmage plays in the turn."""
        return tuple(event for event in self.events if isinstance(event, PlayedSnap))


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
        self._timeouts_remaining = {"Manager": TIMEOUTS_PER_HALF, "Opponent": TIMEOUTS_PER_HALF}
        self._timeouts: list[TimeoutEvent] = []
        self._warning_announced_half: int | None = None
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

    def timeouts_remaining(self, owner: str) -> int:
        """Return the active half's remaining timeouts for one team."""
        return self._timeouts_remaining[owner]

    def step(self, call: str, *, timeout_after_play: bool = False) -> MatchupTurn:
        """Apply one manager call, then run the opponent's response automatically.

        Returns:
            Ordered sampled plays and the final score/clock snapshot for this turn.

        Raises:
            ValueError: No manager call is available or a kick is unavailable.
        """
        if self._owner != "Manager" or self._session is None or self._session.state is None:
            message = "No manager call is currently available."
            raise ValueError(message)
        first_new_drive = len(self._drives)
        owner = self._owner
        halftime_score = None
        if call == "punt":
            if self._session.state.down != FOURTH_DOWN:
                message = "A punt is only allowed on fourth down."
                raise ValueError(message)
            punt = self._session.punt()
            warning = self._advance_kick_clock()
            played: list[PlayedSnap | PlayedPunt | PlayedFieldGoal] = [
                PlayedPunt(owner, punt, self._seconds_remaining, warning)
            ]
        elif call == "field_goal":
            field_goal = self._session.field_goal()
            warning = self._advance_kick_clock()
            played = [PlayedFieldGoal(owner, field_goal, self._seconds_remaining, warning)]
        else:
            play, warning, timeout_used = self._advance_clock(
                self._session.step(call), timeout_after_play=timeout_after_play
            )
            played = [PlayedSnap(owner, play, self._seconds_remaining, warning, timeout_used)]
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
            tuple(self._timeouts),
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
        if result.punt is not None:
            known_state = SnapState(
                down=1,
                yards_to_go=10,
                yardline_100=result.punt.receiving_yardline_100,
                quarter=result.punt.state.quarter,
                seconds_remaining=self._seconds_remaining,
                score_differential=0,
            )
        elif result.field_goal is not None:
            known_state = SnapState(
                down=1,
                yards_to_go=10,
                yardline_100=result.field_goal.receiving_yardline_100,
                quarter=result.field_goal.state.quarter,
                seconds_remaining=self._seconds_remaining,
                score_differential=0,
            )
        elif result.plays and result.plays[-1].result["transition"]["possession_changed"]:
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
        self._timeouts_remaining = {"Manager": TIMEOUTS_PER_HALF, "Opponent": TIMEOUTS_PER_HALF}
        self._warning_announced_half = None
        self._owner = "Opponent"
        self._session = self._new_drive()

    def _run_opponent(self, played: list[PlayedSnap | PlayedPunt | PlayedFieldGoal]) -> tuple[int, int] | None:
        halftime_score = None
        while self._owner == "Opponent" and self._session is not None:
            while self._session is not None and self._session.state is not None:
                state = self._session.state
                if opponent_should_attempt_field_goal(state):
                    field_goal = self._session.field_goal()
                    warning = self._advance_kick_clock()
                    played.append(PlayedFieldGoal(self._owner, field_goal, self._seconds_remaining, warning))
                    break
                if opponent_should_punt(state):
                    punt = self._session.punt()
                    warning = self._advance_kick_clock()
                    played.append(PlayedPunt(self._owner, punt, self._seconds_remaining, warning))
                    break
                probability = self._policy.dropback_probability(state)
                call = "dropback" if self._call_rng.random() < probability else "rush"
                sampled_play = self._session.step(call)
                timeout_after_play = self._opponent_should_timeout(call, sampled_play.result)
                play, warning, timeout_used = self._advance_clock(sampled_play, timeout_after_play=timeout_after_play)
                played.append(PlayedSnap(self._owner, play, self._seconds_remaining, warning, timeout_used))
                if self._seconds_remaining == 0 and self._session.state is not None:
                    self._session.end("halftime" if self._half == 1 else "regulation complete")
            if self._session is None:
                return halftime_score
            self._finish_drive()
            if self._half == 1 and self._seconds_remaining == 0 and self._complete:
                halftime_score = (self._manager_score, self._opponent_score)
                self._start_second_half()
                continue
            return halftime_score
        return halftime_score

    def _advance_kick_clock(self) -> bool:
        """Apply kick clock cost.

        Returns:
            Whether the punt triggers the two-minute warning.
        """
        before = self._seconds_remaining
        self._seconds_remaining = advance_half_clock(before, SNAP_SECONDS)
        return self._mark_two_minute_warning(before, self._seconds_remaining)

    def _opponent_should_timeout(self, call: str, result: SnapResult) -> bool:
        """Save the clock when the opponent is tied or trailing late in a half.

        Returns:
            Whether the sampled play is eligible for an opponent timeout.
        """
        after_snap = advance_half_clock(self._seconds_remaining, SNAP_SECONDS)
        snap_crosses_warning = (
            self._seconds_remaining > TWO_MINUTE_WARNING_SECONDS and after_snap == TWO_MINUTE_WARNING_SECONDS
        )
        return (
            self._owner == "Opponent"
            and after_snap <= TWO_MINUTE_WARNING_SECONDS + BETWEEN_PLAY_SECONDS
            and not snap_crosses_warning
            and between_play_runoff(call, result) > 0
            and self._opponent_score <= self._manager_score
            and self._timeouts_remaining["Opponent"] > 0
        )

    def _advance_clock(self, play: DrivePlay, *, timeout_after_play: bool = False) -> tuple[DrivePlay, bool, bool]:
        """Apply game clock runoff and rewrite the recorded continuation state.

        Returns:
            The play with exact post-snap clock metadata.
        """
        transition = play.result["transition"]
        before_snap = self._seconds_remaining
        snap_remaining = advance_half_clock(before_snap, snap_clock_runoff(play.call, play.result))
        warning = self._mark_two_minute_warning(before_snap, snap_remaining)
        crossed_quarter = before_snap > QUARTER_SECONDS and snap_remaining == QUARTER_SECONDS
        self._seconds_remaining = snap_remaining
        between_runoff = between_play_runoff(play.call, play.result)
        timeout_used = False
        if between_runoff and not warning and not crossed_quarter:
            if (
                timeout_after_play
                and self._seconds_remaining <= TWO_MINUTE_WARNING_SECONDS + between_runoff
                and self._timeouts_remaining[self._owner] > 0
            ):
                self._timeouts_remaining[self._owner] -= 1
                self._timeouts.append(TimeoutEvent(self._owner, self._half, self._seconds_remaining))
                timeout_used = True
            else:
                before_runoff = self._seconds_remaining
                self._seconds_remaining = advance_half_clock(before_runoff, between_runoff)
                warning = self._mark_two_minute_warning(before_runoff, self._seconds_remaining) or warning
        remaining = self._seconds_remaining
        play = DrivePlay(play.index, play.state, play.call, play.seed, play.result, remaining)
        if self._session is not None:
            self._session.update_last_play(play)
        next_state = transition["next_state"]
        if next_state is None or self._session is None:
            return play, warning, timeout_used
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
        return self._session.set_timed_next_state(state), warning, timeout_used

    def _mark_two_minute_warning(self, before: int, after: int) -> bool:
        """Record a single two-minute warning when clock runoff crosses 2:00.

        Returns:
            Whether the warning should be announced.
        """
        if (
            before > TWO_MINUTE_WARNING_SECONDS
            and after == TWO_MINUTE_WARNING_SECONDS
            and self._warning_announced_half != self._half
        ):
            self._warning_announced_half = self._half
            return True
        return False

    def _quarter_for_clock(self, seconds_remaining: int) -> int:
        """Return the regulation quarter for the active half clock."""
        return (1 if self._half == 1 else 3) + int(seconds_remaining <= QUARTER_SECONDS)
