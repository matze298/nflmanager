"""Tests for the auditable single-snap sampler."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from typing import TYPE_CHECKING

import duckdb
import pytest

from nfl_manager.data.play_config import DEFAULT_CONFIG, SnapModelVersion
from nfl_manager.data.play_interfaces import PlayRecord, SnapState
from nfl_manager.data.snap.metrics import score_football_metrics
from nfl_manager.data.snap.model import (
    GAIN_THRESHOLDS,
    WholePlayOutcomeModel,
    apply_transition,
    audit_snap_coverage,
    evaluate_snap_outcomes,
    load_play_records,
    paired_game_bootstrap,
    sample_snap,
)
from nfl_manager.data.snap.rules import SAFETY_POINTS, TOUCHDOWN_POINTS
from nfl_manager.research.snap.calibrate_touchdown_distance import validate_candidates

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path


EXPECTED_OPPONENT_YARDLINE = 54
EXPECTED_GAIN = 6
EXPECTED_SEED = 17
TURNOVER_SPOT = 40
BOUNDARY_GAIN = 2
RAW_DONOR_GAIN = 30
EVALUATION_SEASON = 2018
THREE_SUPPORTED_PLAYS = 3
BOOTSTRAP_REPLICATES = 10_000
BOOTSTRAP_SEED = 20261228
KM_DONOR_DISTANCE = 10
KM_RECIPIENT_DISTANCE = 25


def _play_rows(path: Path, year: int = 2015) -> None:
    connection = duckdb.connect()
    connection.execute(
        """CREATE TABLE plays (
           season INTEGER, season_type VARCHAR, game_id VARCHAR, play_id INTEGER,
           down INTEGER, ydstogo INTEGER, yardline_100 INTEGER, qtr INTEGER,
           half_seconds_remaining DOUBLE, score_differential INTEGER, posteam VARCHAR,
           qb_dropback INTEGER, rush_attempt INTEGER, yards_gained INTEGER,
           complete_pass INTEGER, sack INTEGER, qb_scramble INTEGER,
           interception INTEGER, fumble_lost INTEGER, touchdown INTEGER,
           return_yards INTEGER, return_touchdown INTEGER, safety INTEGER,
           game_seconds_remaining DOUBLE, play_type VARCHAR, penalty INTEGER,
           play_deleted INTEGER, qb_spike INTEGER, qb_kneel INTEGER
        )"""
    )
    statement = (
        "INSERT INTO plays VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
        "?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
    )
    rows = [
        (year, "REG", "g1", 1, 3, 3, 50, 2, 500, 0, "A", 0, 1, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 500, "run", 0, 0, 0, 0),
        (year, "REG", "g1", 2, 3, 3, 50, 2, 500, 0, "A", 0, 1, -2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 500, "run", 0, 0, 0, 0),
        (year, "REG", "g1", 3, 3, 3, 50, 2, 500, 0, "A", 1, 0, 6, 1, 0, 0, 0, 0, 0, 0, 0, 0, 500, "pass", 0, 0, 0, 0),
        (
            year,
            "REG",
            "g1",
            4,
            3,
            3,
            50,
            2,
            500,
            0,
            "A",
            1,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            500,
            "pass",
            0,
            0,
            0,
            0,
        ),
        (
            year,
            "REG",
            "g1",
            5,
            3,
            3,
            50,
            2,
            500,
            0,
            "A",
            0,
            1,
            50,
            0,
            0,
            0,
            1,
            0,
            1,
            0,
            0,
            0,
            500,
            "run",
            0,
            0,
            0,
            0,
        ),
    ]
    connection.executemany(statement, rows)
    connection.execute("COPY plays TO ? (FORMAT PARQUET)", [str(path)])
    connection.close()


def test_transition_resets_down_on_conversion_and_changes_possession_on_fourth_down() -> None:
    """A snap transition applies line-to-gain and turnover rules."""
    # GIVEN a third-down state and a fourth-down state
    third_down = SnapState(
        down=3, yards_to_go=3, yardline_100=50, quarter=2, seconds_remaining=500, score_differential=0
    )
    fourth_down = SnapState(
        down=4, yards_to_go=5, yardline_100=50, quarter=2, seconds_remaining=500, score_differential=0
    )

    # WHEN each state receives the same four-yard gain
    converted = apply_transition(third_down, yards_gained=4, turnover=False, touchdown=False)
    failed = apply_transition(fourth_down, yards_gained=4, turnover=False, touchdown=False)

    # THEN the first resets and the second flips possession
    converted_state = converted["next_state"]
    failed_state = failed["next_state"]
    assert converted_state is not None
    assert failed_state is not None
    assert converted_state["down"] == 1
    assert converted["possession_changed"] is False
    assert failed["terminal"] is False
    assert failed["possession_changed"] is True
    assert failed_state["yardline_100"] == EXPECTED_OPPONENT_YARDLINE


def test_sample_preserves_whole_play_and_replays_with_explicit_seed(tmp_path: Path) -> None:
    """Sampling returns a complete observed outcome and is seed-reproducible."""
    # GIVEN training rows with correlated completion and gain outcomes
    source = tmp_path / "play_by_play_2015.parquet"
    _play_rows(source)
    records: Sequence[PlayRecord] = load_play_records(tmp_path, first_year=2015, last_year=2015)
    state = SnapState(down=3, yards_to_go=3, yardline_100=50, quarter=2, seconds_remaining=500, score_differential=0)

    # WHEN one fitted model samples multiple calls and the wrapper repeats a sample
    model = WholePlayOutcomeModel.fit(records)
    first = model.sample(state, call="dropback", seed=17, k=50)
    second = model.sample(state, call="dropback", seed=17, k=50)
    rush = model.sample(state, call="rush", seed=18, k=50)
    wrapped = sample_snap(records, state, call="dropback", seed=17, k=50)

    # THEN the fitted model replays, supports another call, and matches the wrapper
    assert first == second
    assert wrapped == first
    assert rush["outcome"]["yards_gained"] in {4, -2}
    assert first["outcome"]["yards_gained"] == EXPECTED_GAIN
    assert first["outcome"]["complete_pass"] is True
    assert first["metadata"]["seed"] == EXPECTED_SEED


def test_goal_line_context_uses_exact_spot_at_every_backoff_level(tmp_path: Path) -> None:
    """Near-goal support keeps the exact field position through all context levels."""
    # GIVEN near-goal records split across context levels and an adjacent yardline
    source = tmp_path / "play_by_play_2015.parquet"
    _play_rows(source)
    base = next(
        record for record in load_play_records(tmp_path, first_year=2015, last_year=2015) if record.call == "rush"
    )
    records = [
        replace(base, yardline_100=2, down=1, yards_to_go=3, score_differential=0, yards_gained=1),
        replace(base, yardline_100=2, down=1, yards_to_go=3, score_differential=1, yards_gained=2),
        replace(base, yardline_100=2, down=1, yards_to_go=7, score_differential=0, yards_gained=3),
        replace(base, yardline_100=2, down=2, yards_to_go=3, score_differential=0, yards_gained=4),
        replace(base, yardline_100=3, down=1, yards_to_go=3, score_differential=0, yards_gained=50),
    ]
    state = SnapState(1, 3, 2, 2, 500, 0)
    model = WholePlayOutcomeModel.fit(records)
    legacy_config = replace(DEFAULT_CONFIG, snap_model_version=SnapModelVersion.FIELD_BINS)
    legacy_model = WholePlayOutcomeModel.fit(records, config=legacy_config)

    # WHEN each model resolves the state and the new model samples it
    groups = model.outcome_pools_for(state, "rush")
    legacy_groups = legacy_model.outcome_pools_for(state, "rush")
    result = model.sample(state, call="rush", seed=17, k=50)

    # THEN every near-goal level keeps exact spot, while legacy mode retains v1
    assert [name for name, _ in groups] == ["goal_context", "goal_distance", "goal_down", "goal_spot", "call"]
    assert [len(pool) for _, pool in groups] == [1, 2, 3, 4, 5]
    assert [name for name, _ in legacy_groups] == ["context", "field", "distance", "down", "call"]
    assert model.has_context(state, "rush") is True
    assert model.has_context(replace(state, yardline_100=4), "rush") is False
    assert model.model_version == SnapModelVersion.CENSORED_TD_GAIN.value
    assert result["metadata"]["model_version"] == model.model_version
    legacy_result = legacy_model.sample(state, call="rush", seed=17, k=50)
    assert legacy_result["metadata"]["model_version"] == legacy_model.model_version


def test_exact_goal_line_candidates_extend_only_the_exact_spot_hierarchy(tmp_path: Path) -> None:
    """Wider calibration candidates switch to exact pools at their configured limits."""
    # GIVEN supported training records and candidate versions through 50 and 99
    source = tmp_path / "play_by_play_2015.parquet"
    _play_rows(source)
    records = load_play_records(tmp_path, first_year=2015, last_year=2015)
    through_50 = WholePlayOutcomeModel.fit(
        records,
        config=replace(DEFAULT_CONFIG, snap_model_version=SnapModelVersion.EXACT_GOAL_LINE_50),
    )
    through_99 = WholePlayOutcomeModel.fit(
        records,
        config=replace(DEFAULT_CONFIG, snap_model_version=SnapModelVersion.EXACT_GOAL_LINE_99),
    )

    # WHEN each model resolves a state beyond the production 20-yard limit
    state_at_30 = SnapState(1, 3, 30, 2, 500, 0)
    state_at_90 = replace(state_at_30, yardline_100=90)

    # THEN only candidates whose limits include the state use exact-yardline pools
    assert [name for name, _ in through_50.outcome_pools_for(state_at_30, "rush")] == [
        "goal_context",
        "goal_distance",
        "goal_down",
        "goal_spot",
        "call",
    ]
    assert [name for name, _ in through_50.outcome_pools_for(state_at_90, "rush")] == [
        "context",
        "field",
        "distance",
        "down",
        "call",
    ]
    assert next(name for name, _ in through_99.outcome_pools_for(state_at_90, "rush")) == "goal_context"


def test_touchdown_calibration_selection_is_limited_to_2016_and_2017(tmp_path: Path) -> None:
    """The candidate selector reports only the prescribed rolling validation folds."""
    # GIVEN the same small historical outcome pattern in training and both validation seasons
    source = tmp_path / "play_by_play_2015.parquet"
    _play_rows(source)
    base = load_play_records(tmp_path, first_year=2015, last_year=2015)
    records = [
        replace(record, season=year, game_id=f"game-{year}", yardline_100=50)
        for year in (1999, 2016, 2017)
        for record in base
    ]

    # WHEN candidate limits are scored for calibration
    report, selected = validate_candidates(records)

    # THEN selection uses only the two rolling folds and honors the gain guardrail
    assert report["folds"] == [
        {"season": 2016, "training_through": 2015, "outside_20_plays": len(base)},
        {"season": 2017, "training_through": 2016, "outside_20_plays": len(base)},
    ]
    candidate_scores = report["candidate_scores"]
    assert isinstance(candidate_scores, list)
    selected_row = next(
        row for row in candidate_scores if isinstance(row, dict) and row.get("model_version") == selected.value
    )
    assert selected_row.get("passes_gain_guardrail") is True


def test_coverage_audit_reports_quarantined_play_types(tmp_path: Path) -> None:
    """The audit separates admitted plays from unsupported outcomes."""
    # GIVEN a season file with supported plays
    source = tmp_path / "play_by_play_2015.parquet"
    _play_rows(source)

    # WHEN the snap-specific coverage audit runs
    report = audit_snap_coverage(tmp_path, first_year=2015, last_year=2015)

    # THEN it reports eligible and admitted counts without claiming labels are certified
    assert report == [
        {
            "season": 2015,
            "eligible": 5,
            "missing_gain": 0,
            "unsupported_return": 0,
            "multiple_turnover": 0,
            "turnover_touchdown": 1,
            "ambiguous_call": 1,
            "safety": 0,
            "supported": 3,
        }
    ]


def test_evaluator_tunes_before_held_out_years_and_marks_2026_provisional(tmp_path: Path) -> None:
    """Outcome shrinkage is selected on rolling validation, then frozen."""
    # GIVEN local records for both validation folds and the first held-out season
    source_dir = tmp_path / "pbp"
    source_dir.mkdir()
    for year in range(1999, 2019):
        _play_rows(source_dir / f"play_by_play_{year}.parquet", year)

    # WHEN the full-play shrinkage evaluation runs through 2018
    report = evaluate_snap_outcomes(
        source_dir,
        tmp_path / "evaluation.json",
        first_year=1999,
        last_year=2018,
    )

    # THEN only 2016-2017 choose k and 2018 is reported as held out
    assert report["validation"]["seasons"] == [
        {"season": 2016, "training_through": 2015, "plays": 3},
        {"season": 2017, "training_through": 2016, "plays": 3},
    ]
    assert report["selected_outcome_k"] in {10, 50, 200}
    assert set(report["input_sha256"]) == {str(year) for year in range(1999, 2019)}
    assert len(report["evaluation"]) == 1
    score = report["evaluation"][0]
    assert score["season"] == EVALUATION_SEASON
    assert score["plays"] == THREE_SUPPORTED_PLAYS
    assert score["cumulative_gain_brier"] > 0
    assert score["full_context_coverage"] == pytest.approx(1.0)
    assert score["provisional"] is False
    bootstrap = report["paired_game_bootstrap"]
    assert bootstrap["method"] == "paired season-stratified game bootstrap with replacement"
    assert bootstrap["games_by_season"] == [{"season": 2018, "games": 1}]
    interval = bootstrap["interval"]
    assert interval is not None
    assert interval["estimate"] == pytest.approx(score["context_minus_call_only"])


def test_transition_marks_touchdown_terminal() -> None:
    """A sampled touchdown ends the snap transition without inventing a try."""
    # GIVEN an offensive snap close to the goal
    state = SnapState(down=1, yards_to_go=2, yardline_100=2, quarter=4, seconds_remaining=10, score_differential=0)

    # WHEN the whole-play sample is a touchdown
    result = apply_transition(state, yards_gained=2, turnover=False, touchdown=True)

    # THEN it is terminal and awards only the touchdown
    assert result["terminal"] is True
    assert result["points"] == TOUCHDOWN_POINTS
    assert result["next_state"] is None


def test_transition_derives_touchdown_and_safety_from_current_field_and_gain() -> None:
    """The current state determines scoring, regardless of a donor label."""
    # GIVEN plays near either goal line
    near_opponent_goal = SnapState(1, 3, 2, 4, 10, 0)
    near_own_goal = SnapState(2, 5, 99, 2, 500, 0)

    # WHEN gains cross the opponent goal or losses reach the offense's own goal
    touchdown = apply_transition(near_opponent_goal, yards_gained=3, turnover=False, touchdown=False)
    safety = apply_transition(near_own_goal, yards_gained=-1, turnover=False, touchdown=True)

    # THEN rule scoring overrides donor labels and names the scoring side
    assert touchdown["terminal"] is True
    assert touchdown["points"] == TOUCHDOWN_POINTS
    assert touchdown["scoring_side"] == "offense"
    assert safety["terminal"] is True
    assert safety["points"] == SAFETY_POINTS
    assert safety["scoring_side"] == "defense"


def test_transition_requires_turnover_spot_and_accepts_explicit_spot() -> None:
    """Turnovers without a known recovery spot stop instead of guessing."""
    # GIVEN a state with an ordinary signed gain
    state = SnapState(1, 10, 50, 2, 500, 0)

    # WHEN a turnover omits or supplies its new-possession spot
    stopped = apply_transition(state, yards_gained=4, turnover=True)
    result = apply_transition(state, yards_gained=4, turnover=True, turnover_spot=TURNOVER_SPOT)

    # THEN the explicit spot is honored for the new offense
    next_state = result["next_state"]
    assert next_state is not None
    assert result["possession_changed"] is True
    assert next_state["yardline_100"] == TURNOVER_SPOT
    assert stopped["stopped"] is True
    assert stopped["next_state"] is None
    assert stopped["possession_changed"] is True
    assert "explicit new-possession" in (stopped["reason"] or "")


def test_sample_bounds_nonturnover_gain_and_preserves_raw_donor_gain(tmp_path: Path) -> None:
    """The effective gain respects field boundaries while donor data stays intact."""
    # GIVEN a donor gain that runs beyond the opponent goal
    source = tmp_path / "play_by_play_2015.parquet"
    _play_rows(source)
    records = load_play_records(tmp_path, first_year=2015, last_year=2015)
    run_record = next(record for record in records if record.call == "rush")
    model = WholePlayOutcomeModel.fit([replace(run_record, yards_gained=30)])
    state = SnapState(1, 10, 2, 2, 500, 0)

    # WHEN the model samples at the two-yard line
    result = model.sample(state, call="rush", seed=17, k=50)

    # THEN effective yards stop at the goal while raw donor yards remain unchanged
    assert result["outcome"]["yards_gained"] == BOUNDARY_GAIN
    assert result["donor_outcome"]["yards_gained"] == RAW_DONOR_GAIN
    assert result["outcome"]["touchdown"] is True


def test_censored_td_sampler_and_scores_share_the_capped_km_tail() -> None:
    """An outside-20 touchdown donor continues to the same tail scored by metrics."""
    # GIVEN a censored model whose only non-turnover donor is a touchdown ten yards out
    donor = PlayRecord(
        season=2015,
        game_id="g1",
        play_id=1,
        down=1,
        yards_to_go=5,
        yardline_100=KM_DONOR_DISTANCE,
        quarter=1,
        half_seconds_remaining=900,
        score_differential=0,
        call="rush",
        yards_gained=10,
        complete_pass=False,
        sack=False,
        scramble=False,
        interception=False,
        fumble_lost=False,
        touchdown=True,
    )
    config = replace(DEFAULT_CONFIG, snap_model_version=SnapModelVersion.CENSORED_TD_GAIN)
    model = WholePlayOutcomeModel.fit([donor], config=config)
    state = SnapState(1, 5, KM_RECIPIENT_DISTANCE, 1, 900, 0)

    # WHEN the sampler selects that donor and the same state is scored
    seed = next(
        value
        for value in range(100)
        if model.sample(state, call="rush", seed=value, k=1)["metadata"]["donor"]["play_id"] == 1
    )
    result = model.sample(state, call="rush", seed=seed, k=1)
    cdf = model._cdf(state, "rush", None)  # ruff: ignore[private-member-access] -- compare public sampler/scorer distribution.
    metrics = score_football_metrics(model, [replace(donor, yardline_100=25)], 200)

    # THEN raw donor metadata stays intact while the capped KM tail reaches the recipient line
    assert result["donor_outcome"]["yards_gained"] == KM_DONOR_DISTANCE
    assert result["outcome"]["yards_gained"] == KM_RECIPIENT_DISTANCE
    assert result["outcome"]["touchdown"] is True
    assert cdf[KM_RECIPIENT_DISTANCE - min(GAIN_THRESHOLDS)] == pytest.approx(metrics["predicted_touchdown_rate"])
    assert metrics["predicted_touchdown_rate"] == pytest.approx(1.0)


def test_paired_game_bootstrap_keeps_unequal_games_paired_within_season() -> None:
    """Bootstrap resamples the same unequal games for both scores by season."""
    # GIVEN two seasons with unequal game counts and play counts
    game_losses = [
        (2018, "a", 1, 4.0, 3.1),
        (2018, "b", 3, 12.0, 10.8),
        (2019, "c", 2, 8.0, 7.4),
        (2019, "d", 4, 20.0, 17.6),
        (2019, "e", 1, 1.0, 0.8),
    ]

    # WHEN the fixed-seed paired game bootstrap runs twice
    first = paired_game_bootstrap(game_losses)
    second = paired_game_bootstrap(game_losses)
    seasons = {
        season: [loss for loss in game_losses if loss[0] == season]
        for season in sorted({loss[0] for loss in game_losses})
    }
    expected_samples: list[float] = []
    draw_index = 0
    for _replicate in range(BOOTSTRAP_REPLICATES):
        baseline = context = 0.0
        plays = 0
        for games in seasons.values():
            for _game in games:
                digest = hashlib.sha256(f"{BOOTSTRAP_SEED}:{draw_index}".encode()).digest()
                selected = games[int.from_bytes(digest[:8], "big") % len(games)]
                baseline += selected[3]
                context += selected[4]
                plays += selected[2]
                draw_index += 1
        expected_samples.append((context - baseline) / plays)

    def percentile(value: float) -> float:
        ordered = sorted(expected_samples)
        position = (len(ordered) - 1) * value
        lower = int(position)
        upper = min(lower + 1, len(ordered) - 1)
        weight = position - lower
        return ordered[lower] * (1 - weight) + ordered[upper] * weight

    expected_interval = {
        "estimate": pytest.approx(
            sum(game[4] - game[3] for game in game_losses) / sum(game[2] for game in game_losses)
        ),
        "lower": pytest.approx(percentile(0.025)),
        "upper": pytest.approx(percentile(0.975)),
    }

    # THEN unequal season game counts are retained and paired deltas are exact
    assert first == second
    assert first["games_by_season"] == [
        {"season": 2018, "games": 2},
        {"season": 2019, "games": 3},
    ]
    assert first["replicates"] == BOOTSTRAP_REPLICATES
    assert first["seed"] == BOOTSTRAP_SEED
    interval = first["interval"]
    assert interval is not None
    assert interval["estimate"] == expected_interval["estimate"]
    assert interval["lower"] == expected_interval["lower"]
    assert interval["upper"] == expected_interval["upper"]
