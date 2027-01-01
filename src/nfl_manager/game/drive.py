"""Reproducible offensive drive simulation."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from nfl_manager.interfaces.play import SnapState
from nfl_manager.rules.clock import HALF_SECONDS
from nfl_manager.rules.kicking import (
    FIELD_GOAL_MADE_RECEIVING_YARDLINE_100,
    FIELD_GOAL_POINTS,
    PUNT_NET_YARDS,
    field_goal_distance_yards,
    field_goal_is_available,
    field_goal_is_made,
    field_goal_make_probability,
    missed_field_goal_receiving_yardline_100,
    punt_is_touchback,
    receiving_yardline_100,
)
from nfl_manager.rules.transition import FOURTH_DOWN

if TYPE_CHECKING:
    from collections.abc import Iterable, Iterator

    from nfl_manager.game.interfaces import OutcomeSampler
    from nfl_manager.interfaces.play import SnapResult

INITIAL_STATE = SnapState(
    down=1,
    yards_to_go=10,
    yardline_100=75,
    quarter=1,
    seconds_remaining=HALF_SECONDS,
    score_differential=0,
)


class DriveError(ValueError):
    """Raised when a drive call sequence or state is invalid."""


@dataclass(frozen=True)
class DrivePlay:
    """One reproducible play with its pre-snap state and sampled result."""

    index: int
    state: SnapState
    call: str
    seed: int
    result: SnapResult
    seconds_remaining_after: int | None = None
    continuation_state: SnapState | None = None


@dataclass(frozen=True)
class PuntResult:
    """One fixed-distance punt and its receiving spot."""

    state: SnapState
    net_yards: int
    receiving_yardline_100: int

    @property
    def touchback(self) -> bool:
        """Whether the punt reaches the goal line and becomes a touchback."""
        return punt_is_touchback(self.state.yardline_100, self.net_yards)


@dataclass(frozen=True)
class FieldGoalResult:
    """One provisional field-goal attempt and its receiving spot."""

    state: SnapState
    attempt_distance_yards: int
    make_probability: float
    made: bool
    seed: int
    receiving_yardline_100: int


@dataclass(frozen=True)
class DriveResult:
    """A complete or interrupted drive and its recorded play log."""

    seed: int
    plays: tuple[DrivePlay, ...]
    final_state: SnapState | None
    reason: str
    complete: bool
    offense_points: int
    defense_points: int
    punt: PuntResult | None = None
    field_goal: FieldGoalResult | None = None

    @property
    def net_yards(self) -> int:
        """Signed yards gained by the offense across recorded plays."""
        return sum(play.result["outcome"]["yards_gained"] for play in self.plays)


class DriveSession:
    """Stateful drive runner that accepts exactly one call per step."""

    def __init__(self, sampler: OutcomeSampler, *, seed: int, initial_state: SnapState = INITIAL_STATE) -> None:
        """Create a drive at the supplied state, defaulting to first and ten on the offense's 25."""
        self._sampler = sampler
        self._seed = seed
        self._state: SnapState | None = initial_state
        self._final_state: SnapState | None = None
        self._plays: list[DrivePlay] = []
        self._reason = "drive is still in progress"
        self._complete = False
        self._offense_points = 0
        self._defense_points = 0
        self._punt: PuntResult | None = None
        self._field_goal: FieldGoalResult | None = None

    @property
    def state(self) -> SnapState | None:
        """State awaiting a call, or None after the drive ends."""
        return self._state

    @property
    def play_count(self) -> int:
        """Number of sampled plays so far."""
        return len(self._plays)

    def step(self, call: str) -> DrivePlay:  # ruff: ignore[too-many-branches] -- applies ordered transition end rules.
        """Apply one manager call and return its recorded play.

        Returns:
            The pre-snap state, call, seed, and sampled result.

        Raises:
            DriveError: The drive has ended or the call is not supported.
        """
        if self._state is None:
            message = "The drive has ended; no more calls are allowed."
            raise DriveError(message)
        if call not in {"rush", "dropback"}:
            message = "Call must be 'rush' or 'dropback'."
            raise DriveError(message)
        index = len(self._plays)
        current_seed = snap_seed(self._seed, index)
        result = self._sampler.sample(self._state, call=call, seed=current_seed)
        play = DrivePlay(index=index, state=self._state, call=call, seed=current_seed, result=result)
        self._plays.append(play)
        transition = result["transition"]
        if transition["points"]:
            if transition["scoring_side"] == "offense":
                self._offense_points += transition["points"]
            else:
                self._defense_points += transition["points"]
        if transition["terminal"]:
            self._end("touchdown" if transition["scoring_side"] == "offense" else "safety")
        elif transition["possession_changed"]:
            turnover = result["outcome"]["interception"] or result["outcome"]["fumble_lost"]
            if transition["stopped"] and not turnover:
                self._end(transition["reason"] or "unsupported possession change", complete=False)
            else:
                reason = "turnover" if turnover else "failed fourth down"
                if not turnover and self._state.down != FOURTH_DOWN:
                    reason = transition["reason"] or "unsupported possession change"
                    self._end(reason, complete=False)
                else:
                    self._end(reason)
        elif transition["next_state"] is None:
            self._end(transition["reason"] or "transition has no continuation state", complete=False)
        else:
            self._state = SnapState(**transition["next_state"])
        return play

    def finish(self, reason: str = "manager quit or input ended") -> DriveResult:
        """Return a summary, marking an unfinished drive incomplete."""
        if self._state is not None:
            self._end(reason, complete=False)
        return DriveResult(
            seed=self._seed,
            plays=tuple(self._plays),
            final_state=self._final_state,
            reason=self._reason,
            complete=self._complete,
            offense_points=self._offense_points,
            defense_points=self._defense_points,
            punt=self._punt,
            field_goal=self._field_goal,
        )

    def punt(self) -> PuntResult:
        """Punt from fourth down and end the possession.

        Returns:
            The fixed net distance and receiving team's starting field position.

        Raises:
            DriveError: The drive is over or the offense is not on fourth down.
        """
        if self._state is None:
            message = "The drive has ended; no punt is allowed."
            raise DriveError(message)
        if self._state.down != FOURTH_DOWN:
            message = "A punt is only allowed on fourth down."
            raise DriveError(message)
        self._punt = PuntResult(
            state=self._state,
            net_yards=PUNT_NET_YARDS,
            receiving_yardline_100=receiving_yardline_100(self._state.yardline_100),
        )
        self._end("punt")
        return self._punt

    def field_goal(self) -> FieldGoalResult:
        """Attempt a field goal when the provisional distance and down allow it.

        Returns:
            The seeded attempt result and receiving spot.

        Raises:
            DriveError: The drive ended or this state cannot attempt a field goal.
        """
        state = self._state
        if state is None:
            message = "The drive has ended; no field goal is allowed."
            raise DriveError(message)
        if not field_goal_is_available(state.yardline_100, state.down, state.seconds_remaining):
            message = "A field goal is unavailable from this down, clock, or distance."
            raise DriveError(message)
        index = len(self._plays)
        distance = field_goal_distance_yards(state.yardline_100)
        probability = field_goal_make_probability(distance)
        seed = snap_seed(self._seed, index)
        made = field_goal_is_made(seed, distance)
        receiving_spot = (
            FIELD_GOAL_MADE_RECEIVING_YARDLINE_100
            if made
            else missed_field_goal_receiving_yardline_100(state.yardline_100)
        )
        self._field_goal = FieldGoalResult(state, distance, probability, made, seed, receiving_spot)
        if made:
            self._offense_points += FIELD_GOAL_POINTS
        self._end("field goal made" if made else "field goal missed")
        return self._field_goal

    def set_timed_next_state(self, state: SnapState) -> DrivePlay:
        """Record the game-adjusted next state without changing the sampled result.

        Returns:
            The latest play with its game-adjusted continuation state.

        Raises:
            DriveError: The latest sampled transition has no next state.
        """
        if not self._plays or self._plays[-1].result["transition"]["next_state"] is None:
            message = "No sampled next state is available for a game clock update."
            raise DriveError(message)
        if self._state is not None:
            self._state = state
        self._plays[-1] = replace(self._plays[-1], continuation_state=state)
        return self._plays[-1]

    def update_last_play(self, play: DrivePlay) -> None:
        """Replace the latest log entry with game-level timing metadata.

        Raises:
            DriveError: The play is not the latest entry.
        """
        if not self._plays or self._plays[-1].index != play.index:
            message = "No matching latest play is available for an update."
            raise DriveError(message)
        self._plays[-1] = play

    def end(self, reason: str) -> None:
        """End a drive because the game clock expired."""
        self._end(reason)

    def _end(self, reason: str, *, complete: bool = True) -> None:
        self._reason = reason
        self._complete = complete
        self._final_state = None if complete else self._state
        self._state = None


def snap_seed(drive_seed: int, index: int) -> int:
    """Derive a stable independent sampler seed for one drive snap.

    Returns:
        A nonnegative integer seed for the snap sampler.
    """
    digest = hashlib.sha256(f"nfl-manager-drive:{drive_seed}:{index}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def play_drive(
    sampler: OutcomeSampler,
    *,
    seed: int,
    calls: Iterable[str],
) -> DriveResult:
    """Play one untimed drive using one manager call for each snap.

    Calls may be supplied in advance for deterministic replay. The returned
    session API can be used for interactive play and rejects calls after end.

    Returns:
        The final drive summary, complete or incomplete.
    """
    session = DriveSession(sampler, seed=seed)
    call_iterator: Iterator[str] = iter(calls)
    while session.state is not None:
        try:
            session.step(next(call_iterator))
        except StopIteration:
            break
    return session.finish("input ended before the drive finished")
