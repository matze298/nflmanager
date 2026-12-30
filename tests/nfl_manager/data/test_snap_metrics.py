"""Tests for held-out football interpretation metrics."""

from __future__ import annotations

from dataclasses import replace

import pytest

from nfl_manager.data.play_interfaces import PlayRecord
from nfl_manager.data.snap.metrics import score_football_metrics, score_touchdown_brier_by_game
from nfl_manager.data.snap.model import WholePlayOutcomeModel

TWO_THIRD_AND_SIX_PLAYS = 2.0


def _record(
    play_id: int,
    gain: int,
    *,
    turnover: bool = False,
    sack: bool = False,
    touchdown: bool = False,
) -> PlayRecord:
    return PlayRecord(
        season=2017,
        game_id="training",
        play_id=play_id,
        down=3,
        yards_to_go=6,
        yardline_100=5,
        quarter=2,
        half_seconds_remaining=500,
        score_differential=0,
        call="rush",
        yards_gained=gain,
        complete_pass=False,
        sack=sack,
        scramble=False,
        interception=turnover,
        fumble_lost=False,
        touchdown=touchdown,
    )


def test_metrics_use_goal_distance_and_exclude_turnovers_for_conversion_and_touchdown() -> None:
    """The rate predictions and labels follow football outcomes at the snap."""
    # GIVEN one context pool with a clean explosive conversion and a turnover gain
    training = [_record(1, 0, sack=True), _record(2, 8), _record(3, 8, turnover=True, touchdown=True)]
    held_out = [_record(4, 8, turnover=True), _record(5, 0)]
    model = WholePlayOutcomeModel.fit(training)

    # WHEN metrics score both held-out plays at the same state
    metrics = score_football_metrics(model, held_out, shrinkage_k=50)

    # THEN mean, yard thresholds, turnover, sack, and exact third-and-six rates agree
    assert metrics["predicted_mean_yards"] == pytest.approx(16 / 3)
    assert metrics["observed_mean_yards"] == pytest.approx(4)
    assert metrics["predicted_mean_yards_mae"] == pytest.approx(4)
    assert metrics["predicted_conversion_rate"] == pytest.approx(1 / 3)
    assert metrics["observed_conversion_rate"] == pytest.approx(0)
    assert metrics["predicted_touchdown_rate"] == pytest.approx(1 / 3)
    assert metrics["observed_touchdown_rate"] == pytest.approx(0)
    assert metrics["predicted_sack_rate"] == pytest.approx(1 / 3)
    assert metrics["predicted_turnover_rate"] == pytest.approx(1 / 3)
    assert metrics["predicted_explosive_rate"] == pytest.approx(0)
    assert metrics["third_and_six_plays"] == TWO_THIRD_AND_SIX_PLAYS
    assert metrics["third_and_six_predicted_conversion_rate"] == pytest.approx(1 / 3)


def test_third_and_six_rates_are_null_when_cohort_has_no_exact_third_and_six() -> None:
    """A missing exact third-and-six cohort is represented as unavailable."""
    # GIVEN supported training and held-out records on fourth down
    train = [_record(1, 0), _record(2, 8)]
    held_out = [replace(_record(3, 1), down=4)]
    model = WholePlayOutcomeModel.fit(train)

    # WHEN football metrics are calculated
    metrics = score_football_metrics(model, held_out, shrinkage_k=10)

    # THEN the split reports no sample and nullable rates
    assert metrics["third_and_six_plays"] == 0
    assert metrics["third_and_six_predicted_conversion_rate"] is None
    assert metrics["third_and_six_observed_conversion_rate"] is None


def test_touchdown_brier_grouping_preserves_game_counts_and_scores() -> None:
    """Game grouped touchdown scores retain pairing inputs for bootstrap reports."""
    # GIVEN supported training and held-out records from two games
    training = [_record(1, 0), _record(2, 8, touchdown=True)]
    held_out = [
        replace(_record(3, 0), game_id="game-a"),
        replace(_record(4, 8, touchdown=True), game_id="game-b"),
    ]
    model = WholePlayOutcomeModel.fit(training)

    # WHEN touchdown Brier losses are grouped for paired resampling
    grouped = score_touchdown_brier_by_game(model, held_out, shrinkage_k=200)

    # THEN each game has one play and a finite Brier loss
    assert set(grouped) == {"game-a", "game-b"}
    assert all(plays == 1 and score >= 0 for plays, score in grouped.values())
