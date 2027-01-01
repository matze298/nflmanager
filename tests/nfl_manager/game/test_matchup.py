"""Tests for timed alternating matchup possessions."""

from __future__ import annotations

from nfl_manager.data.play_interfaces import Outcome, PlayRecord, SnapResult, SnapState, StateRecord
from nfl_manager.data.snap.rules import TOUCHDOWN_POINTS
from nfl_manager.game.matchup import (
    HALF_SECONDS,
    QUARTER_SECONDS,
    MatchupSession,
    TrainingCallPolicy,
    snap_clock_runoff,
)
from tests.nfl_manager.game.samplers import fixed_sampler

OWN_25_YARDLINE = 75


def _play_result(
    *, points: int = 0, side: str | None = None, turnover: bool = False, next_state: SnapState | None = None
) -> SnapResult:
    if next_state is None and not points and not turnover:
        next_state = SnapState(2, 10, 75, 1, 1800, 0)
    state: StateRecord | None = None
    if next_state is not None:
        state = {
            "down": next_state.down,
            "yards_to_go": next_state.yards_to_go,
            "yardline_100": next_state.yardline_100,
            "quarter": next_state.quarter,
            "seconds_remaining": next_state.seconds_remaining,
            "score_differential": next_state.score_differential,
        }
    outcome: Outcome = {
        "yards_gained": 0,
        "complete_pass": False,
        "sack": False,
        "scramble": False,
        "interception": turnover,
        "fumble_lost": False,
        "touchdown": points == TOUCHDOWN_POINTS,
    }
    return {
        "outcome": outcome,
        "donor_outcome": outcome,
        "transition": {
            "terminal": points > 0,
            "points": points,
            "scoring_side": side,
            "stopped": False,
            "reason": None,
            "possession_changed": turnover,
            "next_state": state,
        },
        "metadata": {
            "model_version": "test",
            "seed": 1,
            "shrinkage_k": 10,
            "selected_support_level": "call",
            "support_path": [],
            "donor": {"season": 2000, "game_id": "g", "play_id": 1},
        },
    }


def _record(call: str, *, down: int = 1, distance: int = 10, field: int = 75, score: int = 0) -> PlayRecord:
    return PlayRecord(
        season=2000,
        game_id="g",
        play_id=1,
        down=down,
        yards_to_go=distance,
        yardline_100=field,
        quarter=1,
        half_seconds_remaining=1800,
        score_differential=score,
        call=call,
        yards_gained=0,
        complete_pass=False,
        sack=False,
        scramble=False,
        interception=False,
        fumble_lost=False,
        touchdown=False,
    )


def test_matchup_scores_both_sides_without_possession_quota() -> None:
    """A score starts the other side and the clock continues."""
    # GIVEN a sampler that scores a touchdown on both possessions
    sampler = fixed_sampler([_play_result(points=6, side="offense"), _play_result(points=6, side="offense")])
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=42, k=10)
    # WHEN the manager calls a play
    session.step("rush")
    result = session.finish()
    # THEN the opponent runs automatically and the score is retained
    assert result.complete is False
    assert (result.manager_score, result.opponent_score) == (6, 6)
    assert [owner for owner, _ in result.drives[:2]] == ["Manager", "Opponent"]
    assert session.seconds_remaining == 1800 - 12


def test_matchup_replays_identical_seeded_possessions() -> None:
    """The same seed and manager call reproduce the same opponent call seed stream."""
    # GIVEN two matchups with equivalent fixed outcomes
    result = _play_result(points=TOUCHDOWN_POINTS, side="offense")
    first_sampler = fixed_sampler([result, result])
    second_sampler = fixed_sampler([result, result])
    first_session = MatchupSession(first_sampler, TrainingCallPolicy([]), seed=42, k=10)
    second_session = MatchupSession(second_sampler, TrainingCallPolicy([]), seed=42, k=10)
    # WHEN the same first call is played
    first_session.step("rush")
    second_session.step("rush")
    # THEN logs and opponent states match exactly
    assert first_session.finish() == second_session.finish()


def test_matchup_uses_known_turnover_spot_for_opponent() -> None:
    """A turnover with a known spot gives the opponent that recorded state."""
    # GIVEN a turnover with a known new-possession state followed by a touchdown
    spot = SnapState(1, 6, 42, 1, 1800, 0)
    sampler = fixed_sampler([_play_result(turnover=True, next_state=spot), _play_result(points=6, side="offense")])
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=3, k=10)
    # WHEN the manager turns the ball over
    session.step("dropback")
    result = session.finish()
    # THEN the opponent begins at the known spot with manager-relative margin reversed
    assert session.drives[1][1].plays[0].state.yardline_100 == spot.yardline_100
    assert session.drives[1][1].plays[0].state.yards_to_go == spot.yards_to_go
    assert session.drives[1][1].plays[0].state.seconds_remaining == HALF_SECONDS - 6
    assert session.drives[1][1].plays[0].state.quarter == 1
    assert result.opponent_score == TOUCHDOWN_POINTS


def test_safety_scores_for_defense_and_unknown_turnover_restarts_at_own_25() -> None:
    """Defensive safety credit goes to the opponent and unknown spots restart simply."""
    # GIVEN a safety on manager possession and a touchdown on opponent possession
    safety = _play_result(points=2, side="defense")
    touchdown = _play_result(points=TOUCHDOWN_POINTS, side="offense")
    sampler = fixed_sampler([safety, touchdown])
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=12, k=10)
    # WHEN manager safety ends the first possession
    session.step("rush")
    result = session.finish()
    # THEN opponent receives both scores and starts the next possession at own 25
    assert session.drives[1][1].plays[0].state.yardline_100 == OWN_25_YARDLINE
    assert (result.manager_score, result.opponent_score) == (0, 8)


def test_unknown_turnover_spot_restarts_at_own_25() -> None:
    """An unknown turnover spot uses the documented own-25 restart."""
    # GIVEN a turnover with no recorded new-possession state
    sampler = fixed_sampler([_play_result(turnover=True), _play_result(points=TOUCHDOWN_POINTS, side="offense")])
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=13, k=10)
    # WHEN the manager turns the ball over
    session.step("dropback")
    # THEN the opponent starts at the own 25
    assert session.drives[1][1].plays[0].state.yardline_100 == OWN_25_YARDLINE


def test_training_call_policy_shrinks_context_to_down_rate() -> None:
    """Sparse contextual call counts are pulled toward the observed down rate."""
    # GIVEN a down pool and a single sparse context record
    policy = TrainingCallPolicy([_record("dropback"), _record("rush"), _record("rush", field=25)])
    # WHEN the context only contains rush calls
    probability = policy.dropback_probability(SnapState(1, 10, 25, 1, 1800, 0))
    # THEN the estimate remains between the down prior and local rate
    assert 0.0 < probability < (1 / 3)


def test_snap_clock_runoff_categories() -> None:
    """Only continuing in-bounds rush and completed/dropback outcomes use 36 seconds."""
    # GIVEN continuing rush, completion, sack, scramble, and clock stopping outcomes
    rush = _play_result()
    completion = _play_result()
    completion["outcome"]["complete_pass"] = True
    sack = _play_result()
    sack["outcome"]["sack"] = True
    scramble = _play_result()
    scramble["outcome"]["scramble"] = True
    incomplete = _play_result()
    touchdown = _play_result(points=6, side="offense")
    turnover = _play_result(turnover=True)
    # WHEN each category is charged
    costs = [
        snap_clock_runoff("rush", rush),
        snap_clock_runoff("dropback", completion),
        snap_clock_runoff("dropback", sack),
        snap_clock_runoff("dropback", scramble),
        snap_clock_runoff("dropback", incomplete),
        snap_clock_runoff("rush", touchdown),
        snap_clock_runoff("dropback", turnover),
    ]
    # THEN continuing clock-running plays cost 36 and other plays cost 6
    assert costs == [36, 36, 36, 36, 6, 6, 6]


def test_q1_boundary_clamps_and_updates_continuation_state() -> None:
    """A snap that crosses the quarter boundary leaves the next snap at Q2 15:00."""
    # GIVEN a continuing rush with only three seconds before the Q1 boundary
    sampler = fixed_sampler([_play_result()])
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=7, k=10)
    session._seconds_remaining = QUARTER_SECONDS + 3  # ruff: ignore[private-member-access] -- place the session at the quarter boundary.
    # WHEN the rush runs past the boundary
    play = session.step("rush")
    # THEN the quarter changes in timed state while raw model output stays intact
    state = session.state
    assert state is not None
    assert (state.quarter, state.seconds_remaining) == (2, QUARTER_SECONDS)
    sampled_next_state = play.result["transition"]["next_state"]
    assert sampled_next_state is not None
    assert sampled_next_state["seconds_remaining"] == HALF_SECONDS
    assert play.continuation_state is not None
    assert play.continuation_state.seconds_remaining == QUARTER_SECONDS


def test_last_snap_touchdown_and_safety_score_at_expiration() -> None:
    """Terminal scoring on the final six seconds counts before halftime ends."""
    # GIVEN a touchdown or safety on a final snap
    for scoring_side, points, expected in (("offense", 6, (6, 0)), ("defense", 2, (0, 2))):
        session = MatchupSession(
            fixed_sampler([_play_result(points=points, side=scoring_side)]), TrainingCallPolicy([]), seed=9, k=10
        )
        session._seconds_remaining = 6  # ruff: ignore[private-member-access] -- place the session on its final snap.
        # WHEN the manager runs the final snap
        session.step("rush")
        result = session.finish()
        # THEN the terminal score is included and no reply possession starts
        assert result.complete is True
        assert (result.manager_score, result.opponent_score) == expected
        assert len(result.drives) == 1


def test_turnover_on_final_snap_does_not_start_reply_possession() -> None:
    """A turnover on the last snap ends the half without a new possession."""
    # GIVEN a turnover at six seconds remaining
    session = MatchupSession(fixed_sampler([_play_result(turnover=True)]), TrainingCallPolicy([]), seed=10, k=10)
    session._seconds_remaining = 6  # ruff: ignore[private-member-access] -- place the session on its final snap.
    # WHEN the final snap turns the ball over
    session.step("dropback")
    # THEN halftime ends without running the opponent
    result = session.finish()
    assert result.complete is True
    assert [owner for owner, _ in result.drives] == ["Manager"]


def test_expiration_mid_drive_ends_both_manager_and_cpu_possessions() -> None:
    """Either offense can run out the clock before completing its drive."""
    # GIVEN the manager turns it over with 42 seconds left and the CPU rushes
    session = MatchupSession(
        fixed_sampler([_play_result(turnover=True), _play_result()]), TrainingCallPolicy([]), seed=11, k=10
    )
    session._seconds_remaining = 42  # ruff: ignore[private-member-access] -- leave one CPU rush before expiration.
    # WHEN the manager turnover advances time and the opponent snap expires it
    session.step("dropback")
    # THEN both recorded drives end at halftime, with no manager reply
    result = session.finish()
    assert result.complete is True
    assert [owner for owner, _ in result.drives] == ["Manager", "Opponent"]
    assert result.drives[-1][1].reason == "halftime"


def test_manager_expiration_ends_continuing_snap_mid_drive() -> None:
    """The manager's continuing play can expire the half in the middle of a drive."""
    # GIVEN a continuing rush with six seconds left
    session = MatchupSession(fixed_sampler([_play_result()]), TrainingCallPolicy([]), seed=12, k=10)
    session._seconds_remaining = 6  # ruff: ignore[private-member-access] -- expire during the manager's snap.
    # WHEN the rush consumes more time than remains
    session.step("rush")
    # THEN the unfinished field position is not followed by another drive
    result = session.finish()
    assert result.complete is True
    assert result.drives[0][1].reason == "halftime"
    assert len(result.drives) == 1


def test_cpu_crosses_late_clock_context_and_scores_stay_relative() -> None:
    """CPU policy sees the post-runoff late context and score differential stays offense-relative."""

    class RecordingPolicy(TrainingCallPolicy):
        def __init__(self) -> None:
            super().__init__([])
            self.states: list[SnapState] = []

        def dropback_probability(self, state: SnapState) -> float:
            self.states.append(state)
            return 0.0

    # GIVEN a manager turnover at 130 seconds and CPU rush then touchdown
    policy = RecordingPolicy()
    session = MatchupSession(
        fixed_sampler([_play_result(turnover=True), _play_result(), _play_result(points=6, side="offense")]),
        policy,
        seed=13,
        k=10,
    )
    session._seconds_remaining = 130  # ruff: ignore[private-member-access] -- cross the 120 second policy boundary.
    # WHEN the turnover launches the CPU possession
    session.step("dropback")
    # THEN the CPU observes clocks on both sides of 120 with its score differential reversed
    assert [state.seconds_remaining for state in policy.states] == [124, 88]
    assert [state.score_differential for state in policy.states] == [0, 0]


def test_clock_and_score_differential_continue_across_scoring_restart() -> None:
    """A score restart carries the half clock and recalculates offense-relative margin."""
    # GIVEN manager touchdown, an opponent continuation, and opponent touchdown
    session = MatchupSession(
        fixed_sampler([_play_result(points=6, side="offense"), _play_result(), _play_result(points=6, side="offense")]),
        TrainingCallPolicy([]),
        seed=14,
        k=10,
    )
    # WHEN the manager scores and the opponent finishes its response
    session.step("rush")
    # THEN the opponent starts at the continuous clock with a reversed margin
    opponent = session.drives[1][1]
    assert opponent.plays[0].state.seconds_remaining == 1800 - 6
    assert opponent.plays[0].state.score_differential == -TOUCHDOWN_POINTS
    assert session.state is not None
    opponent_runoff = sum(snap_clock_runoff(play.call, play.result) for play in opponent.plays)
    assert session.state.seconds_remaining == 1800 - 6 - opponent_runoff
    assert session.state.score_differential == 0
