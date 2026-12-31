"""Tests for alternating untimed matchup possessions."""

from __future__ import annotations

from nfl_manager.data.play_interfaces import Outcome, PlayRecord, SnapResult, SnapState, StateRecord
from nfl_manager.data.snap.rules import TOUCHDOWN_POINTS
from nfl_manager.game.matchup import MatchupSession, TrainingCallPolicy
from tests.nfl_manager.game.samplers import fixed_sampler

OWN_25_YARDLINE = 75


def _play_result(
    *, points: int = 0, side: str | None = None, turnover: bool = False, next_state: SnapState | None = None
) -> SnapResult:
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


def test_matchup_runs_equal_possessions_and_can_finish_tied() -> None:
    """Each side receives one possession and a tied final score is complete."""
    # GIVEN a sampler that scores a touchdown on both possessions
    sampler = fixed_sampler([_play_result(points=6, side="offense"), _play_result(points=6, side="offense")])
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=42, k=10, possessions_per_side=1)
    # WHEN the manager calls a play
    session.step("rush")
    result = session.finish()
    # THEN the opponent runs automatically and the tie is final
    assert result.complete is True
    assert (result.manager_score, result.opponent_score) == (6, 6)
    assert [owner for owner, _ in result.drives] == ["Manager", "Opponent"]


def test_matchup_replays_identical_seeded_possessions() -> None:
    """The same seed and manager call reproduce the same opponent call seed stream."""
    # GIVEN two matchups with equivalent fixed outcomes
    result = _play_result(points=TOUCHDOWN_POINTS, side="offense")
    first_sampler = fixed_sampler([result, result])
    second_sampler = fixed_sampler([result, result])
    first_session = MatchupSession(first_sampler, TrainingCallPolicy([]), seed=42, k=10, possessions_per_side=1)
    second_session = MatchupSession(second_sampler, TrainingCallPolicy([]), seed=42, k=10, possessions_per_side=1)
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
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=3, k=10, possessions_per_side=1)
    # WHEN the manager turns the ball over
    session.step("dropback")
    result = session.finish()
    # THEN the opponent begins at the known spot with manager-relative margin reversed
    assert session.drives[1][1].plays[0].state.yardline_100 == spot.yardline_100
    assert session.drives[1][1].plays[0].state.yards_to_go == spot.yards_to_go
    assert result.opponent_score == TOUCHDOWN_POINTS


def test_safety_scores_for_defense_and_unknown_turnover_restarts_at_own_25() -> None:
    """Defensive safety credit goes to the opponent and unknown spots restart simply."""
    # GIVEN a safety on manager possession and a touchdown on opponent possession
    safety = _play_result(points=2, side="defense")
    touchdown = _play_result(points=TOUCHDOWN_POINTS, side="offense")
    sampler = fixed_sampler([safety, touchdown])
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=12, k=10, possessions_per_side=1)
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
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=13, k=10, possessions_per_side=1)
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
