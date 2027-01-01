"""Tests for timed alternating matchup possessions."""

from __future__ import annotations

import pytest

from nfl_manager.data.play_interfaces import PlayRecord
from nfl_manager.game.console import run_matchup_terminal
from nfl_manager.game.drive import snap_seed
from nfl_manager.game.matchup import (
    MatchupSession,
    PlayedFieldGoal,
    PlayedPunt,
)
from nfl_manager.game.policies import TrainingCallPolicy, opponent_should_attempt_field_goal
from nfl_manager.game.presentation import format_matchup_result
from nfl_manager.game.replay import build_replay_identity, format_replay_identity
from nfl_manager.game.setup import MatchupSetup
from nfl_manager.interfaces.play import Outcome, SnapResult, SnapState, StateRecord
from nfl_manager.rules.clock import (
    HALF_SECONDS,
    QUARTER_SECONDS,
    REGULATION_QUARTERS,
    SECOND_HALF_OPENING_QUARTER,
    SNAP_SECONDS,
    TIMEOUTS_PER_HALF,
    TWO_MINUTE_WARNING_SECONDS,
    snap_clock_runoff,
)
from nfl_manager.rules.kicking import (
    FIELD_GOAL_MADE_RECEIVING_YARDLINE_100,
    FIELD_GOAL_SHORT_MAX_YARDS,
    PUNT_NET_YARDS,
    TOUCHBACK_YARDLINE_100,
    field_goal_is_made,
)
from nfl_manager.rules.scoring import TOUCHDOWN_POINTS
from tests.nfl_manager.game.samplers import fixed_sampler

OWN_25_YARDLINE = 75
OPPONENT_OWN_30_YARDLINE = 70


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


class AlwaysRushPolicy(TrainingCallPolicy):
    """Use a deterministic rush for automated possession fixtures."""

    @staticmethod
    def dropback_probability(state: SnapState) -> float:
        """Return a zero dropback chance for deterministic fixtures."""
        del state
        return 0.0


class PromptRecorder:
    """Return scripted console answers while recording each prompt."""

    def __init__(self, answers: tuple[str, ...]) -> None:
        """Store the answers to return for subsequent prompts."""
        self._answers = iter(answers)
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        """Record one prompt and return its scripted answer.

        Returns:
            The next scripted answer.
        """
        self.prompts.append(prompt)
        return next(self._answers)


def test_matchup_scores_both_sides_without_possession_quota() -> None:
    """A score starts the other side and the clock continues."""
    # GIVEN a sampler that scores a touchdown on both possessions
    sampler = fixed_sampler([_play_result(points=6, side="offense"), _play_result(points=6, side="offense")])
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=42)
    # WHEN the manager calls a play
    turn = session.step("rush")
    result = session.finish()
    # THEN ordered play and drive results include both offenses and final time/score
    assert [played.owner for played in turn.plays] == ["Manager", "Opponent"]
    assert [owner for owner, _ in turn.completed_drives] == ["Manager", "Opponent"]
    assert (turn.manager_score, turn.opponent_score) == (6, 6)
    assert turn.seconds_remaining == HALF_SECONDS - 12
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
    first_session = MatchupSession(first_sampler, TrainingCallPolicy([]), seed=42)
    second_session = MatchupSession(second_sampler, TrainingCallPolicy([]), seed=42)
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
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=3)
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
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=12)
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
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=13)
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


def test_q1_boundary_clamps_and_updates_continuation_state() -> None:
    """A snap that crosses the quarter boundary leaves the next snap at Q2 15:00."""
    # GIVEN a continuing rush with only three seconds before the Q1 boundary
    sampler = fixed_sampler([_play_result()])
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=7)
    session._seconds_remaining = QUARTER_SECONDS + 3  # ruff: ignore[private-member-access] -- place the session at the quarter boundary.
    # WHEN the rush runs past the boundary
    turn = session.step("rush")
    play = turn.plays[0].play
    # THEN the quarter changes in timed state while raw model output stays intact
    state = session.state
    assert state is not None
    assert (state.quarter, state.seconds_remaining) == (2, QUARTER_SECONDS)
    sampled_next_state = play.result["transition"]["next_state"]
    assert sampled_next_state is not None
    assert sampled_next_state["seconds_remaining"] == HALF_SECONDS
    assert play.continuation_state is not None
    assert play.continuation_state.seconds_remaining == QUARTER_SECONDS


def test_q3_boundary_clamps_and_updates_continuation_state() -> None:
    """The second-half clock changes from Q3 to Q4 at 15:00."""
    # GIVEN a continuing rush with three seconds before the Q3 boundary
    session = MatchupSession(fixed_sampler([_play_result()]), TrainingCallPolicy([]), seed=8)
    session._half = 2  # ruff: ignore[private-member-access] -- place the session in the second half.
    session._seconds_remaining = QUARTER_SECONDS + 3  # ruff: ignore[private-member-access] -- test Q3 runoff.
    session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed Q3 state.
    # WHEN the rush runs past the quarter boundary
    turn = session.step("rush")
    # THEN Q4 starts at 15:00 without resetting the second-half clock
    assert turn.plays[0].play.state.quarter == SECOND_HALF_OPENING_QUARTER
    assert session.state is not None
    assert (session.state.quarter, session.state.seconds_remaining) == (4, QUARTER_SECONDS)


def test_halftime_opens_q3_for_opponent_and_uses_actual_owner_for_margin() -> None:
    """The Q3 kickoff abstraction may give the opponent consecutive possessions."""
    # GIVEN a manager turnover, an opponent rush to halftime, and a Q3 opponent touchdown
    session = MatchupSession(
        fixed_sampler(
            [
                _play_result(turnover=True),
                _play_result(),
                _play_result(points=TOUCHDOWN_POINTS, side="offense"),
            ]
        ),
        AlwaysRushPolicy([]),
        seed=15,
    )
    session._opponent_score = 1  # ruff: ignore[private-member-access] -- keep opponent ahead during Q2 possession.
    session._seconds_remaining = 42  # ruff: ignore[private-member-access] -- leave one opponent snap before halftime.
    # WHEN the manager turns it over and the opponent plays through halftime
    turn = session.step("dropback")
    # THEN Q3 starts on the opponent's own 25, even after its Q2 possession
    assert [played.owner for played in turn.plays] == ["Manager", "Opponent", "Opponent"]
    assert turn.halftime_score == (0, 1)
    assert [owner for owner, _ in turn.completed_drives] == ["Manager", "Opponent", "Opponent"]
    q3_opening = turn.plays[2].play.state
    assert (q3_opening.quarter, q3_opening.seconds_remaining, q3_opening.yardline_100) == (
        SECOND_HALF_OPENING_QUARTER,
        HALF_SECONDS,
        OWN_25_YARDLINE,
    )
    assert session.state is not None
    assert session.state.score_differential == -(TOUCHDOWN_POINTS + 1)


def test_console_reports_halftime_in_order_for_both_expiration_paths() -> None:
    """The console emits halftime before Q3 whether a Q2 manager or opponent snap expires."""
    # GIVEN a Q2 manager expiration and an opponent expiration after a manager turnover
    cases = (
        (6, [_play_result(), _play_result(points=TOUCHDOWN_POINTS, side="offense")]),
        (42, [_play_result(turnover=True), _play_result(), _play_result(points=TOUCHDOWN_POINTS, side="offense")]),
    )
    for seconds_remaining, outcomes in cases:
        sampler = fixed_sampler(outcomes)
        policy = AlwaysRushPolicy([])
        session = MatchupSession(sampler, policy, seed=18)
        session._seconds_remaining = seconds_remaining  # ruff: ignore[private-member-access] -- position Q2 expiration.
        session._opponent_score = 7  # ruff: ignore[private-member-access] -- keep opponent ahead in this chronology fixture.
        session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed Q2 state.
        setup = MatchupSetup(sampler, policy, 2026, "0" * 64, "test")
        answers = iter(("d", "n", "q"))
        lines: list[str] = []
        # WHEN the console plays one call across halftime and then the manager quits
        run_matchup_terminal(
            session,
            setup,
            seed=18,
            ask=lambda _prompt, answers=answers: next(answers),
            write=lines.append,
        )
        # THEN the halftime score appears before the first Q3 play
        halftime_index = next(index for index, line in enumerate(lines) if line.startswith("Halftime:"))
        q3_index = next(index for index, line in enumerate(lines) if "Q3 " in line and line.startswith("Play "))
        assert halftime_index < q3_index


def test_two_minute_warning_is_announced_once_per_half() -> None:
    """The warning occurs at 2:00 whether crossed by snap or between-play runoff."""
    # GIVEN continuing rushes that cross 2:00 through the 30-second runoff
    session = MatchupSession(
        fixed_sampler([_play_result(), _play_result(), _play_result()]), TrainingCallPolicy([]), seed=21
    )
    session._seconds_remaining = TWO_MINUTE_WARNING_SECONDS + 36  # ruff: ignore[private-member-access] -- cross on runoff.
    session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed state.
    # WHEN the first rush crosses the warning and a second one follows
    first = session.step("rush")
    second = session.step("rush")
    # THEN the warning is emitted once at exactly 2:00
    assert first.plays[0].warning_after is True
    assert first.plays[0].seconds_remaining_after == TWO_MINUTE_WARNING_SECONDS
    assert second.plays[0].warning_after is False
    # GIVEN the second half starts with a fresh warning clock
    session._start_second_half()  # ruff: ignore[private-member-access] -- apply the halftime reset.
    session._owner = "Manager"  # ruff: ignore[private-member-access] -- return control for the focused warning test.
    session._seconds_remaining = TWO_MINUTE_WARNING_SECONDS + 36  # ruff: ignore[private-member-access] -- cross Q4 warning.
    session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed Q4 state.
    # WHEN runoff reaches the second-half warning
    second_half = session.step("rush")
    # THEN the warning is announced again in the new half
    assert second_half.plays[0].warning_after is True


def test_snap_crossing_two_minutes_stops_before_charging_timeout_or_runoff() -> None:
    """A snap that reaches 2:00 triggers the warning without spending a timeout."""
    # GIVEN a continuing snap with 2:04 remaining and a timeout request
    session = MatchupSession(fixed_sampler([_play_result()]), TrainingCallPolicy([]), seed=25)
    session._seconds_remaining = TWO_MINUTE_WARNING_SECONDS + 4  # ruff: ignore[private-member-access] -- cross on snap.
    session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed state.
    # WHEN the six-second snap reaches 2:00
    turn = session.step("rush", timeout_after_play=True)
    # THEN the warning stops the clock before runoff and no timeout is charged
    assert turn.plays[0].warning_after is True
    assert turn.plays[0].seconds_remaining_after == TWO_MINUTE_WARNING_SECONDS
    assert turn.plays[0].timeout_used_after is False
    assert session.timeouts_remaining("Manager") == TIMEOUTS_PER_HALF


def test_manager_timeout_stops_continuation_runoff_and_is_recorded() -> None:
    """A selected timeout preserves 30 seconds only for an eligible continuation."""
    # GIVEN a manager with timeouts and 1:50 remaining
    session = MatchupSession(fixed_sampler([_play_result()]), TrainingCallPolicy([]), seed=22)
    session._seconds_remaining = 110  # ruff: ignore[private-member-access] -- enter late-game clock.
    session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed state.
    # WHEN the manager pre-commits to a timeout
    turn = session.step("rush", timeout_after_play=True)
    result = session.finish()
    # THEN the snap costs six seconds, no 30-second runoff applies, and the event is replayable
    assert turn.seconds_remaining == 110 - SNAP_SECONDS
    assert session.timeouts_remaining("Manager") == TIMEOUTS_PER_HALF - 1
    assert [(event.owner, event.half, event.seconds_remaining) for event in result.timeouts] == [
        ("Manager", 1, 110 - SNAP_SECONDS)
    ]
    setup = MatchupSetup(session._sampler, session._policy, 2026, "0" * 64, "test")  # ruff: ignore[private-member-access] -- reuse fixed test inputs.
    replay = format_replay_identity(build_replay_identity(result, setup, 22))
    assert 'timeouts=[{"owner": "Manager", "half": 1, "seconds_remaining": 104}]' in replay


def test_manager_timeout_can_stop_pending_runoff_at_two_minutes_eight_seconds() -> None:
    """A timeout can preserve clock after a snap just before the warning."""
    # GIVEN 2:08 remaining before an eligible continuing snap
    session = MatchupSession(fixed_sampler([_play_result()]), TrainingCallPolicy([]), seed=26)
    session._seconds_remaining = TWO_MINUTE_WARNING_SECONDS + 8  # ruff: ignore[private-member-access] -- test near warning.
    session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed state.
    # WHEN the manager pre-commits to a timeout
    turn = session.step("rush", timeout_after_play=True)
    # THEN the snap ends at 2:02 and the 30-second runoff is prevented
    assert turn.plays[0].seconds_remaining_after == TWO_MINUTE_WARNING_SECONDS + 2
    assert turn.plays[0].timeout_used_after is True


def test_console_offers_timeout_and_renders_timeout_or_warning_after_play() -> None:
    """The late-game prompt is ordered before the play's timeout or warning event."""
    # GIVEN one manager snap at 2:08 where yes spends a timeout and at 2:10 where no reaches the warning
    cases = ((128, "y", "timeout used"), (130, "n", "Two-minute warning, Q2."))
    for seconds_remaining, timeout_answer, expected_event in cases:
        sampler = fixed_sampler([_play_result()])
        policy = AlwaysRushPolicy([])
        session = MatchupSession(sampler, policy, seed=27)
        session._seconds_remaining = seconds_remaining  # ruff: ignore[private-member-access] -- position before 2:00.
        session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed state.
        setup = MatchupSetup(sampler, policy, 2026, "0" * 64, "test")
        ask = PromptRecorder(("r", timeout_answer, "q"))
        lines: list[str] = []

        # WHEN the manager calls a rush, answers the timeout prompt, then quits
        run_matchup_terminal(
            session,
            setup,
            seed=27,
            ask=ask,
            write=lines.append,
        )

        # THEN timeout choice is asked between the call and the next call, and the event follows its play
        timeout_prompt_index = next(
            index for index, prompt in enumerate(ask.prompts) if prompt.startswith("Use a timeout")
        )
        play_index = next(index for index, line in enumerate(lines) if line.startswith("Play 1:"))
        event_index = next(index for index, line in enumerate(lines) if expected_event in line)
        assert timeout_prompt_index == 1
        assert play_index < event_index


def test_timeout_depletion_never_goes_negative_and_resets_at_halftime() -> None:
    """Timeouts stop at zero and return to three for both teams after halftime."""
    # GIVEN four manager continuing snaps inside two minutes
    session = MatchupSession(fixed_sampler([_play_result() for _ in range(4)]), TrainingCallPolicy([]), seed=23)
    session._seconds_remaining = 100  # ruff: ignore[private-member-access] -- enter late-game clock.
    session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed state.
    # WHEN the manager requests a timeout after every snap
    for _ in range(4):
        session.step("rush", timeout_after_play=True)
    # THEN exactly three timeouts are charged and halftime resets both counts
    assert session.timeouts_remaining("Manager") == 0
    assert len(session._timeouts) == TIMEOUTS_PER_HALF  # ruff: ignore[private-member-access] -- inspect recorded timeout count.
    session._start_second_half()  # ruff: ignore[private-member-access] -- exercise the halftime reset.
    assert session.timeouts_remaining("Manager") == TIMEOUTS_PER_HALF
    assert session.timeouts_remaining("Opponent") == TIMEOUTS_PER_HALF


def test_opponent_uses_timeout_when_tied_inside_two_minutes() -> None:
    """The opponent preserves clock after an eligible snap when tied late."""
    # GIVEN a manager turnover and an opponent with a continuing rush at 1:34
    session = MatchupSession(
        fixed_sampler([_play_result(turnover=True), _play_result(), _play_result(turnover=True)]),
        AlwaysRushPolicy([]),
        seed=24,
    )
    session._seconds_remaining = 100  # ruff: ignore[private-member-access] -- enter late-game clock.
    session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed state.
    # WHEN the opponent's continuing play follows the turnover
    turn = session.step("dropback")
    # THEN it uses a timeout only after the eligible opponent play
    assert [played.owner for played in turn.plays] == ["Manager", "Opponent", "Opponent"]
    assert session.timeouts_remaining("Opponent") == TIMEOUTS_PER_HALF - 1
    assert session._timeouts[-1].owner == "Opponent"  # ruff: ignore[private-member-access] -- inspect policy decision.
    assert turn.plays[1].seconds_remaining_after == 100 - 2 * SNAP_SECONDS
    assert turn.plays[-1].seconds_remaining_after == 100 - 3 * SNAP_SECONDS


def test_manager_punt_uses_only_six_seconds_and_records_replay_call() -> None:
    """A manager punt starts the opponent at the fixed receiving spot without runoff."""
    # GIVEN a fourth-down punt and a deterministic opponent turnover
    sampler = fixed_sampler([_play_result(turnover=True)])
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=31)
    session._seconds_remaining = 300  # ruff: ignore[private-member-access] -- set a visible punt clock.
    session._session = session._new_drive(SnapState(4, 4, 60, 2, 300, 0))  # ruff: ignore[private-member-access] -- set fourth down.
    # WHEN the manager punts
    turn = session.step("punt", timeout_after_play=True)
    result = session.finish()
    # THEN the punt costs only six seconds, does not consume a timeout, and replays as a punt call
    assert isinstance(turn.events[0], PlayedPunt)
    punt = turn.events[0]
    assert (punt.punt.net_yards, punt.punt.receiving_yardline_100, punt.punt.touchback) == (
        PUNT_NET_YARDS,
        TOUCHBACK_YARDLINE_100,
        False,
    )
    assert punt.seconds_remaining_after == 300 - SNAP_SECONDS
    assert session.timeouts_remaining("Manager") == TIMEOUTS_PER_HALF
    assert result.drives[0][1].net_yards == 0
    setup = MatchupSetup(sampler, TrainingCallPolicy([]), 2026, "0" * 64, "test")
    replay = build_replay_identity(result, setup, 31)
    assert replay.calls[0]["calls"] == ["punt"]


def test_manager_punt_before_fourth_down_is_rejected_without_sampling() -> None:
    """An early punt does not consume a sampler result or play seed."""
    # GIVEN the manager on first down
    session = MatchupSession(fixed_sampler([]), TrainingCallPolicy([]), seed=32)
    # WHEN the manager tries to punt
    # THEN the decision is rejected without advancing the drive
    with pytest.raises(ValueError, match="only allowed on fourth down"):
        session.step("punt")
    assert session._session is not None  # ruff: ignore[private-member-access] -- inspect unchanged drive state.
    assert session._session.play_count == 0  # ruff: ignore[private-member-access] -- prove no sampler call occurred.


def test_opponent_punts_on_fourth_down_in_own_half() -> None:
    """The automated opponent punts rather than sampling on fourth and two."""
    # GIVEN a manager turnover that gives the opponent fourth and two in its own half
    opponent_fourth = SnapState(4, 2, OPPONENT_OWN_30_YARDLINE, 2, 1800, 0)
    session = MatchupSession(
        fixed_sampler([_play_result(turnover=True, next_state=opponent_fourth)]),
        TrainingCallPolicy([]),
        seed=33,
    )
    # WHEN the opponent's turn is simulated
    turn = session.step("dropback")
    # THEN the opponent punts and the manager gets the ball at the receiving spot
    punt = next(event for event in turn.events if isinstance(event, PlayedPunt))
    assert punt.owner == "Opponent"
    assert punt.punt.receiving_yardline_100 == OPPONENT_OWN_30_YARDLINE
    assert session.state is not None
    assert (session.state.down, session.state.yardline_100) == (1, OPPONENT_OWN_30_YARDLINE)


def test_late_q4_trailing_opponent_goes_for_fourth_down() -> None:
    """The opponent does not punt while trailing late in Q4."""
    # GIVEN the opponent trails on fourth and two in its own half under two minutes
    opponent_fourth = SnapState(4, 2, OPPONENT_OWN_30_YARDLINE, 4, 100, -7)
    session = MatchupSession(
        fixed_sampler([_play_result(turnover=True, next_state=opponent_fourth), _play_result(turnover=True)]),
        AlwaysRushPolicy([]),
        seed=34,
    )
    session._half = 2  # ruff: ignore[private-member-access] -- place the game in Q4.
    session._seconds_remaining = 106  # ruff: ignore[private-member-access] -- leave under two minutes after turnover.
    session._manager_score = 7  # ruff: ignore[private-member-access] -- make opponent trail.
    session._session = session._new_drive(SnapState(1, 10, 75, 4, 106, 7))  # ruff: ignore[private-member-access] -- refresh Q4 state.
    # WHEN the opponent reaches fourth down
    turn = session.step("dropback")
    # THEN it samples a scrimmage play instead of punting
    opponent_events = [event for event in turn.events if event.owner == "Opponent"]
    assert len(opponent_events) == 1
    assert not isinstance(opponent_events[0], PlayedPunt)


def test_punt_crosses_two_minute_warning_and_q4_expiration_ends_without_reply() -> None:
    """Punts honor the warning boundary and a last Q4 punt gets no reply."""
    # GIVEN a manager fourth-down punt at 2:06 in Q4
    warning_session = MatchupSession(fixed_sampler([_play_result(turnover=True)]), TrainingCallPolicy([]), seed=35)
    warning_session._half = 2  # ruff: ignore[private-member-access] -- place the game in Q4.
    warning_session._seconds_remaining = TWO_MINUTE_WARNING_SECONDS + SNAP_SECONDS  # ruff: ignore[private-member-access] -- cross warning on punt.
    warning_session._session = warning_session._new_drive(SnapState(4, 4, 70, 4, 126, 0))  # ruff: ignore[private-member-access] -- set fourth down.
    # WHEN the punt consumes the six-second snap cost
    warning_turn = warning_session.step("punt")
    # THEN it stops at 2:00 for the warning and charges no timeout
    warning_punt = warning_turn.events[0]
    assert isinstance(warning_punt, PlayedPunt)
    assert warning_punt.warning_after is True
    assert warning_punt.seconds_remaining_after == TWO_MINUTE_WARNING_SECONDS
    assert warning_session.timeouts_remaining("Manager") == TIMEOUTS_PER_HALF

    # GIVEN a fourth-down punt at 0:06 in Q4
    final_session = MatchupSession(fixed_sampler([]), TrainingCallPolicy([]), seed=36)
    final_session._half = 2  # ruff: ignore[private-member-access] -- place the game in Q4.
    final_session._seconds_remaining = SNAP_SECONDS  # ruff: ignore[private-member-access] -- leave one final punt.
    final_session._session = final_session._new_drive(SnapState(4, 4, 70, 4, SNAP_SECONDS, 0))  # ruff: ignore[private-member-access] -- set fourth down.
    # WHEN the punt expires regulation
    final_turn = final_session.step("punt")
    result = final_session.finish()
    # THEN regulation ends without an opponent possession
    assert len(final_turn.events) == 1
    assert result.reason == "regulation complete"
    assert [owner for owner, _drive in result.drives] == ["Manager"]


def test_console_offers_punt_only_on_fourth_down_and_prints_receiving_spot() -> None:
    """The console only offers punts on fourth down and prints their field spot."""
    # GIVEN a manager on fourth down with the clock about to expire
    session = MatchupSession(fixed_sampler([]), TrainingCallPolicy([]), seed=37)
    session._half = 2  # ruff: ignore[private-member-access] -- place the game in Q4.
    session._seconds_remaining = SNAP_SECONDS  # ruff: ignore[private-member-access] -- prevent an opponent reply.
    session._session = session._new_drive(SnapState(4, 4, 60, 4, SNAP_SECONDS, 0))  # ruff: ignore[private-member-access] -- set fourth down.
    setup = MatchupSetup(session._sampler, session._policy, 2026, "0" * 64, "test")  # ruff: ignore[private-member-access] -- reuse fixtures.
    prompts: list[str] = []
    answers = iter(("p",))
    lines: list[str] = []
    # WHEN the manager chooses punt
    run_matchup_terminal(
        session,
        setup,
        seed=37,
        ask=lambda prompt: (prompts.append(prompt), next(answers))[1],
        write=lines.append,
    )
    # THEN punt is shown as an available call and the receiving spot is printed
    assert "Punt [p]" in prompts[0]
    assert any("Manager punts 40 net yards. Receiver starts own 20." in line for line in lines)


def test_manager_field_goal_scores_on_final_snap_and_has_no_reply() -> None:
    """A made field goal at Q4 expiration counts before regulation ends."""
    # GIVEN a last-snap attempt whose derived seed makes a 37-yard kick
    seed = next(candidate for candidate in range(1000) if field_goal_is_made(snap_seed(candidate, 0), 37))
    session = MatchupSession(fixed_sampler([]), TrainingCallPolicy([]), seed=seed)
    session._half = 2  # ruff: ignore[private-member-access] -- place the game in Q4.
    session._seconds_remaining = SNAP_SECONDS  # ruff: ignore[private-member-access] -- leave one final kick.
    session._session = session._new_drive(SnapState(1, 10, 20, 4, SNAP_SECONDS, 0))  # ruff: ignore[private-member-access] -- set a short kick.
    # WHEN the manager attempts the field goal with six seconds left
    turn = session.step("field_goal", timeout_after_play=True)
    result = session.finish()
    # THEN the kick scores three, consumes no timeout and starts no reply drive
    event = turn.events[0]
    assert isinstance(event, PlayedFieldGoal)
    assert event.field_goal.made is True
    assert event.field_goal.receiving_yardline_100 == FIELD_GOAL_MADE_RECEIVING_YARDLINE_100
    assert turn.seconds_remaining == 0
    assert (result.manager_score, result.opponent_score) == (3, 0)
    assert result.reason == "regulation complete"
    assert [owner for owner, _drive in result.drives] == ["Manager"]
    assert session.timeouts_remaining("Manager") == TIMEOUTS_PER_HALF


def test_opponent_field_goal_policy_obeys_eligibility_and_late_deficit() -> None:
    """The automated opponent kicks when eligible unless a late deficit demands it."""
    # GIVEN a supported fourth-down attempt and a late Q4 deficit
    fourth_down = SnapState(4, 10, 23, 2, 600, 0)
    late_large_deficit = SnapState(4, 10, 23, 4, TWO_MINUTE_WARNING_SECONDS, -4)
    late_three_point_deficit = SnapState(4, 10, 23, 4, TWO_MINUTE_WARNING_SECONDS, -3)
    too_long = SnapState(4, 10, 44, 2, 600, 0)
    # WHEN the provisional opponent rule is applied
    # THEN it attempts supported kicks except when down more than three late in Q4
    assert opponent_should_attempt_field_goal(fourth_down) is True
    assert opponent_should_attempt_field_goal(late_large_deficit) is False
    assert opponent_should_attempt_field_goal(late_three_point_deficit) is True
    assert opponent_should_attempt_field_goal(too_long) is False


def test_cpu_field_goal_is_explicit_and_enters_replay_history() -> None:
    """The opponent's field-goal choice is recorded without sampler play data."""
    # GIVEN a manager turnover that leaves the opponent in field-goal range on fourth down
    opponent_kick = SnapState(4, 10, 23, 2, 600, 0)
    sampler = fixed_sampler([_play_result(turnover=True, next_state=opponent_kick)])
    session = MatchupSession(sampler, TrainingCallPolicy([]), seed=44)
    # WHEN the automated opponent responds
    turn = session.step("dropback")
    result = session.finish()
    # THEN it records a field goal separately and includes the call in replay
    kick = next(event for event in turn.events if isinstance(event, PlayedFieldGoal))
    assert kick.owner == "Opponent"
    assert kick.field_goal.attempt_distance_yards == FIELD_GOAL_SHORT_MAX_YARDS + 1
    assert result.drives[-2][1].field_goal == kick.field_goal
    setup = MatchupSetup(sampler, TrainingCallPolicy([]), 2026, "0" * 64, "test")
    replay = build_replay_identity(result, setup, 44)
    assert replay.calls[-2]["calls"] == ["field_goal"]
    assert replay.field_goals[-1]["made"] == kick.field_goal.made
    assert replay.field_goals[-1]["attempt_distance_yards"] == FIELD_GOAL_SHORT_MAX_YARDS + 1


def test_console_exposes_short_clock_field_goal_and_skips_timeout_prompt() -> None:
    """The CLI offers a late-half kick without asking for a timeout decision."""
    # GIVEN six seconds left on first down and a possible short attempt
    sampler = fixed_sampler([])
    policy = TrainingCallPolicy([])
    session = MatchupSession(sampler, policy, seed=45)
    session._half = 2  # ruff: ignore[private-member-access] -- place the game in Q4.
    session._seconds_remaining = SNAP_SECONDS  # ruff: ignore[private-member-access] -- enter final six seconds.
    session._session = session._new_drive(SnapState(1, 10, 20, 4, SNAP_SECONDS, 0))  # ruff: ignore[private-member-access] -- set short kick.
    setup = MatchupSetup(sampler, policy, 2026, "0" * 64, "test")
    prompts: list[str] = []
    lines: list[str] = []
    # WHEN the manager chooses a field goal
    run_matchup_terminal(
        session,
        setup,
        seed=45,
        ask=lambda prompt: (prompts.append(prompt), "f")[1],
        write=lines.append,
    )
    # THEN it sees the distance, no timeout prompt is made, and the result is printed
    assert "Field goal [f] (37 yd)" in prompts[0]
    assert not any(prompt.startswith("Use a timeout") for prompt in prompts)
    assert any("Manager field goal from 37 yards:" in line for line in lines)


def test_q4_last_snap_scores_and_ends_regulation_without_reply() -> None:
    """A terminal score on the last Q4 snap counts and ends the game."""
    # GIVEN a final Q4 snap with a touchdown result
    session = MatchupSession(
        fixed_sampler([_play_result(points=TOUCHDOWN_POINTS, side="offense")]), TrainingCallPolicy([]), seed=16
    )
    session._half = 2  # ruff: ignore[private-member-access] -- place the session in Q4.
    session._seconds_remaining = 6  # ruff: ignore[private-member-access] -- leave one final snap.
    session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed Q4 state.
    # WHEN the manager scores on the final snap
    turn = session.step("rush")
    result = session.finish()
    # THEN Q4 ends with the score and no opponent reply
    assert turn.plays[0].play.state.quarter == REGULATION_QUARTERS
    assert result.complete is True
    assert result.reason == "regulation complete"
    assert (result.manager_score, result.opponent_score) == (TOUCHDOWN_POINTS, 0)
    assert len(result.drives) == 1


def test_tied_q4_finish_is_complete_without_overtime() -> None:
    """A tie at 0:00 is a completed regulation result."""
    # GIVEN a one-score manager lead and a turnover followed by an opponent touchdown
    session = MatchupSession(
        fixed_sampler([_play_result(turnover=True), _play_result(points=TOUCHDOWN_POINTS, side="offense")]),
        TrainingCallPolicy([]),
        seed=17,
    )
    session._half = 2  # ruff: ignore[private-member-access] -- place the session in the second half.
    session._manager_score = TOUCHDOWN_POINTS  # ruff: ignore[private-member-access] -- set a tied-game fixture.
    session._seconds_remaining = 12  # ruff: ignore[private-member-access] -- allow one play per possession.
    session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed Q4 state.
    # WHEN the opponent ties the score on the last snap
    session.step("dropback")
    result = session.finish()
    # THEN regulation ends as a tie without an overtime possession
    assert result.complete is True
    assert result.reason == "regulation complete"
    assert (result.manager_score, result.opponent_score) == (TOUCHDOWN_POINTS, TOUCHDOWN_POINTS)
    assert [owner for owner, _ in result.drives] == ["Manager", "Opponent"]
    assert "Regulation complete: Tie." in format_matchup_result(result)


def test_last_snap_touchdown_and_safety_score_at_regulation_expiration() -> None:
    """Terminal scoring on the final six seconds counts before regulation ends."""
    # GIVEN a touchdown or safety on a final Q4 snap
    for scoring_side, points, expected in (("offense", 6, (6, 0)), ("defense", 2, (0, 2))):
        session = MatchupSession(
            fixed_sampler([_play_result(points=points, side=scoring_side)]), TrainingCallPolicy([]), seed=9
        )
        session._half = 2  # ruff: ignore[private-member-access] -- place the session in the second half.
        session._seconds_remaining = 6  # ruff: ignore[private-member-access] -- place the session on its final snap.
        session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed Q4 state.
        # WHEN the manager runs the final snap
        session.step("rush")
        result = session.finish()
        # THEN the terminal score is included and no reply possession starts
        assert result.complete is True
        assert (result.manager_score, result.opponent_score) == expected
        assert len(result.drives) == 1


def test_turnover_on_final_snap_does_not_start_reply_possession() -> None:
    """A turnover on the last Q4 snap ends regulation without a new possession."""
    # GIVEN a turnover at six seconds remaining in Q4
    session = MatchupSession(fixed_sampler([_play_result(turnover=True)]), TrainingCallPolicy([]), seed=10)
    session._half = 2  # ruff: ignore[private-member-access] -- place the session in the second half.
    session._seconds_remaining = 6  # ruff: ignore[private-member-access] -- place the session on its final snap.
    session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed Q4 state.
    # WHEN the final snap turns the ball over
    session.step("dropback")
    # THEN regulation ends without running the opponent
    result = session.finish()
    assert result.complete is True
    assert [owner for owner, _ in result.drives] == ["Manager"]


def test_expiration_mid_drive_ends_both_manager_and_cpu_possessions() -> None:
    """Either offense can run out the clock before completing its drive."""
    # GIVEN the manager turns it over with 42 seconds left in Q4 and the CPU rushes
    session = MatchupSession(
        fixed_sampler([_play_result(turnover=True), _play_result()]), AlwaysRushPolicy([]), seed=11
    )
    session._opponent_score = 7  # ruff: ignore[private-member-access] -- prevent an opponent timeout in this expiration fixture.
    session._half = 2  # ruff: ignore[private-member-access] -- place the session in the second half.
    session._seconds_remaining = 42  # ruff: ignore[private-member-access] -- leave one CPU rush before expiration.
    session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed Q4 state.
    # WHEN the manager turnover advances time and the opponent snap expires it
    session.step("dropback")
    # THEN both recorded drives end at regulation, with no manager reply
    result = session.finish()
    assert result.complete is True
    assert [owner for owner, _ in result.drives] == ["Manager", "Opponent"]
    assert result.drives[-1][1].reason == "regulation complete"


def test_manager_expiration_ends_continuing_snap_mid_drive() -> None:
    """The manager's continuing play can expire regulation in the middle of a drive."""
    # GIVEN a continuing rush with six seconds left in Q4
    session = MatchupSession(fixed_sampler([_play_result()]), TrainingCallPolicy([]), seed=12)
    session._half = 2  # ruff: ignore[private-member-access] -- place the session in the second half.
    session._seconds_remaining = 6  # ruff: ignore[private-member-access] -- expire during the manager's snap.
    session._session = session._new_drive()  # ruff: ignore[private-member-access] -- refresh timed Q4 state.
    # WHEN the rush consumes more time than remains
    session.step("rush")
    # THEN the unfinished field position is not followed by another drive
    result = session.finish()
    assert result.complete is True
    assert result.drives[0][1].reason == "regulation complete"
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
    )
    session._seconds_remaining = 130  # ruff: ignore[private-member-access] -- cross the 120 second policy boundary.
    # WHEN the turnover launches the CPU possession
    session.step("dropback")
    # THEN the CPU observes clocks on both sides of 120 with its score differential reversed
    assert [state.seconds_remaining for state in policy.states] == [124, TWO_MINUTE_WARNING_SECONDS]
    assert [state.score_differential for state in policy.states] == [0, 0]


def test_clock_and_score_differential_continue_across_scoring_restart() -> None:
    """A score restart carries the half clock and recalculates offense-relative margin."""
    # GIVEN manager touchdown, an opponent continuation, and opponent touchdown
    session = MatchupSession(
        fixed_sampler([_play_result(points=6, side="offense"), _play_result(), _play_result(points=6, side="offense")]),
        TrainingCallPolicy([]),
        seed=14,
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
