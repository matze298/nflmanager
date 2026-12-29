"""Tests for historical play model evaluation."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, TypedDict, cast

import duckdb
import pytest

from nfl_manager.data import play_model
from nfl_manager.data.play_config import DEFAULT_CONFIG
from nfl_manager.data.play_model import PlayModelError, evaluate

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

FIRST_YEAR = 2010
LAST_TRAINING_YEAR = 2017
TEST_YEAR = 2018
K_SMALL = 10
K_MEDIUM = 50
K_LARGE = 200
VALIDATION_FIRST_YEAR = 2016
VALIDATION_SECOND_YEAR = 2017
THREE_PLAYS = 3
EXPECTED_CALL_BRIER = 0.2
EXPECTED_OUTCOME_BRIER = 0.1
BOOTSTRAP_YEAR = 2018


class BootstrapCase(TypedDict):
    """Unequal paired game losses used to check the bootstrap interval."""

    game_sizes: dict[str, int]
    game_seasons: dict[str, int]
    call_losses: dict[str, tuple[float, float]]
    outcome_losses: dict[str, tuple[float, float]]


def _play_file(path: Path, year: int, call: str) -> None:
    connection = duckdb.connect()
    connection.execute(
        """CREATE TABLE plays (
           season INTEGER, season_type VARCHAR, game_id VARCHAR, play_id INTEGER,
           down INTEGER, ydstogo INTEGER, yardline_100 INTEGER, qtr INTEGER,
           half_seconds_remaining DOUBLE, score_differential INTEGER, posteam VARCHAR,
           qb_dropback INTEGER, yards_gained DOUBLE, sack INTEGER, interception INTEGER,
           fumble_lost INTEGER, touchdown INTEGER, game_seconds_remaining DOUBLE,
           play_type VARCHAR, penalty INTEGER, play_deleted INTEGER, qb_spike INTEGER,
           qb_kneel INTEGER, rush_attempt INTEGER
        )"""
    )
    is_pass = int(call == "dropback")
    connection.execute(
        "INSERT INTO plays VALUES (?, 'REG', 'game', 1, 1, 10, 70, 1, 800, 0, 'A', ?, 5, "
        "0, 0, 0, 0, 800, ?, 0, 0, 0, 0, ?)",
        [year, is_pass, "pass" if is_pass else "run", 1 - is_pass],
    )
    connection.execute("COPY plays TO ? (FORMAT PARQUET)", [str(path)])
    connection.close()


def test_evaluate_writes_rolling_season_report(tmp_path: Path) -> None:
    """The evaluator scores each held-out season and writes its JSON report."""
    # GIVEN one observed call in the training season and one in the evaluation season
    source_dir = tmp_path / "pbp"
    source_dir.mkdir()
    for year in range(FIRST_YEAR, TEST_YEAR + 1):
        call = "dropback" if year <= LAST_TRAINING_YEAR else "rush"
        _play_file(source_dir / f"play_by_play_{year}.parquet", year, call)
    output = tmp_path / "derived" / "model.json"

    # WHEN the evaluator processes those local Parquet files
    report = evaluate(source_dir, output, first_year=FIRST_YEAR, last_year=TEST_YEAR)

    # THEN it reports only the held-out season and writes the same report to disk
    assert report["training_start"] == FIRST_YEAR
    assert report["evaluation_years"] == [
        {
            "season": TEST_YEAR,
            "plays": 1,
            "call_brier_down": 1.0,
            "call_brier_context": 1.0,
            "outcome_brier_call": 0.8000000000000002,
            "outcome_brier_context": 0.8000000000000002,
        }
    ]
    assert json.loads(output.read_text(encoding="utf-8")) == report


def _row(year: int, game_id: str = "g") -> tuple[object, ...]:
    return (year, game_id, 1, 1, 10, 70, 1, 800.0, 0, "A", "rush", 1, 0, 0, 0, 0)


def _patched_rows(monkeypatch: pytest.MonkeyPatch, rows: list[tuple[object, ...]]) -> None:
    monkeypatch.setattr(play_model, "_load_rows", lambda *_args: rows)


def test_evaluate_selects_call_and_outcome_k_independently(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The two scoring paths select their own pooled validation winner."""
    # GIVEN folds where the call and outcome candidate minima differ
    _patched_rows(monkeypatch, [_row(year) for year in range(1999, 2019)])
    fit_sizes: list[int] = []

    def fit(rows: list[tuple[object, ...]]) -> tuple[dict[object, object], ...]:
        fit_sizes.append(len(rows))
        return ({}, {}, {}, {})

    monkeypatch.setattr(play_model, "_fit", fit)
    monkeypatch.setattr(
        play_model, "_call_scores", lambda _row, _d, _c, k: (0.0, {K_SMALL: 0.4, K_MEDIUM: 0.2, K_LARGE: 0.3}[k])
    )
    monkeypatch.setattr(
        play_model, "_event_scores", lambda _row, _c, _x, k: (0.0, {K_SMALL: 0.1, K_MEDIUM: 0.3, K_LARGE: 0.2}[k])
    )

    # WHEN evaluation scores both validation folds
    report = evaluate(tmp_path, tmp_path / "report.json", first_year=1999, last_year=2018)

    # THEN scores, cutoffs, counts, and independent winners are reported
    assert report["validation"]["seasons"] == [
        {"season": 2016, "training_through": 2015, "plays": 1},
        {"season": 2017, "training_through": 2016, "plays": 1},
    ]
    assert report["validation"]["candidate_ks"] == [10, 50, 200]
    assert report["validation"]["call_candidates"] == [
        {"k": K_SMALL, "brier": 0.4},
        {"k": K_MEDIUM, "brier": 0.2},
        {"k": K_LARGE, "brier": 0.3},
    ]
    assert report["validation"]["outcome_candidates"] == [
        {"k": K_SMALL, "brier": 0.1},
        {"k": K_MEDIUM, "brier": 0.3},
        {"k": K_LARGE, "brier": 0.2},
    ]
    assert report["selected_call_k"] == K_MEDIUM
    assert report["selected_outcome_k"] == K_SMALL
    assert fit_sizes == [17, 18, 19]
    assert report["evaluation_years"][0]["call_brier_context"] == pytest.approx(EXPECTED_CALL_BRIER)
    assert report["evaluation_years"][0]["outcome_brier_context"] == pytest.approx(EXPECTED_OUTCOME_BRIER)


def test_validation_uses_pooled_play_weighting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Candidate scores weight each fold by its eligible play count."""
    # GIVEN unequal fold sizes and candidate scores
    _patched_rows(
        monkeypatch, [_row(VALIDATION_FIRST_YEAR)] + [_row(VALIDATION_SECOND_YEAR, f"g{i}") for i in range(THREE_PLAYS)]
    )
    monkeypatch.setattr(play_model, "_fit", lambda _rows: ({}, {}, {}, {}))
    # k=10 has fold scores .1 and .5; k=50 has .3 in both folds.
    monkeypatch.setattr(
        play_model,
        "_call_scores",
        lambda row, _d, _c, k: (
            0.0,
            (
                {K_SMALL: 0.1, K_MEDIUM: 0.3, K_LARGE: 0.4}[k]
                if row[0] == VALIDATION_FIRST_YEAR
                else {K_SMALL: 0.5, K_MEDIUM: 0.3, K_LARGE: 0.4}[k]
            ),
        ),
    )
    monkeypatch.setattr(play_model, "_event_scores", lambda _row, _c, _x, _k: (0.0, 0.2))

    # WHEN validation scores are aggregated
    report = evaluate(tmp_path, tmp_path / "report.json", first_year=1999, last_year=2017)

    # THEN the three-play fold receives three times the weight
    scores = {item["k"]: item["brier"] for item in report["validation"]["call_candidates"]}
    assert report["validation"]["seasons"][1]["plays"] == THREE_PLAYS
    assert scores == {K_SMALL: 0.4, K_MEDIUM: 0.3, K_LARGE: 0.4}


def test_validation_ties_choose_larger_k(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An exact pooled score tie selects the larger candidate."""
    # GIVEN equal candidate scores in both folds
    _patched_rows(monkeypatch, [_row(VALIDATION_FIRST_YEAR), _row(VALIDATION_SECOND_YEAR)])
    monkeypatch.setattr(play_model, "_fit", lambda _rows: ({}, {}, {}, {}))
    monkeypatch.setattr(play_model, "_call_scores", lambda _row, _d, _c, _k: (0.0, 0.2))
    monkeypatch.setattr(play_model, "_event_scores", lambda _row, _c, _x, _k: (0.0, 0.2))

    # WHEN both models select their candidate
    report = evaluate(tmp_path, tmp_path / "report.json", first_year=1999, last_year=2017)

    # THEN both ties resolve to the largest candidate
    assert report["selected_call_k"] == K_LARGE
    assert report["selected_outcome_k"] == K_LARGE


def test_evaluate_requires_both_validation_folds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing eligible validation plays fail with the missing season named."""
    # GIVEN only one of the required validation seasons is present
    _patched_rows(monkeypatch, [_row(VALIDATION_FIRST_YEAR)])

    # WHEN evaluation begins
    # THEN the absent fold is identified in the error
    with pytest.raises(PlayModelError, match="2017"):
        evaluate(tmp_path, tmp_path / "report.json", first_year=1999, last_year=2017)


def _expected_percentile(values: list[float], percentile: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] * (1 - weight) + ordered[upper] * weight


def _bootstrap_case() -> BootstrapCase:
    return {
        "game_sizes": {"a": 1, "b": 3, "c": 2, "d": 1, "e": 4},
        "game_seasons": {"a": 2018, "b": 2018, "c": 2019, "d": 2019, "e": 2019},
        "call_losses": {"a": (0.5, 0.1), "b": (2.4, 0.6), "c": (0.4, 0.8), "d": (0.9, 0.2), "e": (3.2, 1.6)},
        "outcome_losses": {
            "a": (2.0, 0.4),
            "b": (1.5, 2.4),
            "c": (2.2, 0.6),
            "d": (0.3, 0.8),
            "e": (2.8, 1.2),
        },
    }


def _bootstrap_rows(case: BootstrapCase) -> list[tuple[object, ...]]:
    rows = [_row(year, f"train-{year}") for year in range(1999, 2018)]
    for game_id, size in case["game_sizes"].items():
        rows.extend(_row(case["game_seasons"][game_id], game_id) for _ in range(size))
    return rows


def _patch_bootstrap_scores(monkeypatch: pytest.MonkeyPatch, case: BootstrapCase) -> None:
    def scores(row: tuple[object, ...], losses: dict[str, tuple[float, float]]) -> tuple[float, float]:
        if row[1] not in losses:
            return 0.0, 0.0
        baseline, context = losses[str(row[1])]
        size = case["game_sizes"][str(row[1])]
        return baseline / size, context / size

    monkeypatch.setattr(play_model, "_call_scores", lambda row, *_args: scores(row, case["call_losses"]))
    monkeypatch.setattr(play_model, "_event_scores", lambda row, *_args: scores(row, case["outcome_losses"]))


def _record_bootstrap_schedule(monkeypatch: pytest.MonkeyPatch, season_games: dict[int, list[str]]) -> list[str]:
    draw_index_function = cast("Callable[[int, int, int], int]", vars(play_model)["_bootstrap_draw_index"])
    keys_per_replicate = [game_id for games in season_games.values() for game_id in games]
    selected_game_ids: list[str] = []

    def recording_draw_index(seed: int, draw_index: int, population_size: int) -> int:
        selected_index = draw_index_function(seed, draw_index, population_size)
        season_slot = draw_index % len(keys_per_replicate)
        first_season_size = len(season_games[2018])
        games = season_games[2018] if season_slot < first_season_size else season_games[2019]
        selected_game_ids.append(games[selected_index])
        return selected_index

    monkeypatch.setattr(play_model, "_bootstrap_draw_index", recording_draw_index)
    return selected_game_ids


def _expected_bootstrap_intervals(case: BootstrapCase, schedule: list[str]) -> dict[str, dict[str, float]]:
    game_sizes = case["game_sizes"]
    total_plays = sum(game_sizes.values())
    expected: dict[str, dict[str, float]] = {}
    for field in ("call_losses", "outcome_losses"):
        losses = case[field]
        samples: list[float] = []
        for offset in range(0, len(schedule), 5):
            sampled_games = schedule[offset : offset + 5]
            sampled_plays = sum(game_sizes[game_id] for game_id in sampled_games)
            samples.append(sum(losses[game_id][1] - losses[game_id][0] for game_id in sampled_games) / sampled_plays)
        key = "call_delta" if field == "call_losses" else "outcome_delta"
        expected[key] = {
            "estimate": sum(context - baseline for baseline, context in losses.values()) / total_plays,
            "lower": _expected_percentile(samples, 0.025),
            "upper": _expected_percentile(samples, 0.975),
        }
    return expected


def test_game_bootstrap_is_deterministic_and_paired(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The bootstrap resamples distinct paired game losses within each season."""
    # GIVEN unequal game counts and play counts with distinct per-game losses
    case = _bootstrap_case()
    _patched_rows(monkeypatch, _bootstrap_rows(case))
    monkeypatch.setattr(play_model, "_fit", lambda _rows: ({}, {}, {}, {}))
    _patch_bootstrap_scores(monkeypatch, case)
    season_games = {2018: ["a", "b"], 2019: ["c", "d", "e"]}
    selected_game_ids = _record_bootstrap_schedule(monkeypatch, season_games)

    # WHEN the fixed-seed evaluation runs twice
    first = evaluate(tmp_path, tmp_path / "first.json", first_year=1999, last_year=2019)
    first_schedule = selected_game_ids.copy()
    selected_game_ids.clear()
    second = evaluate(tmp_path, tmp_path / "second.json", first_year=1999, last_year=2019)

    # THEN the same paired schedules reproduce exact independently calculated intervals
    bootstrap = first["paired_game_bootstrap"]
    expected_intervals = _expected_bootstrap_intervals(case, first_schedule)
    assert first == second
    assert selected_game_ids == first_schedule
    assert bootstrap["replicates"] == DEFAULT_CONFIG.bootstrap_replicates
    assert bootstrap["seed"] == DEFAULT_CONFIG.bootstrap_seed
    assert bootstrap["delta_definition"] == "context minus baseline"
    assert len(first_schedule) == DEFAULT_CONFIG.bootstrap_replicates * 5
    call_interval = bootstrap["call_delta"]
    outcome_interval = bootstrap["outcome_delta"]
    assert call_interval is not None
    assert outcome_interval is not None
    assert call_interval == pytest.approx(expected_intervals["call_delta"])
    assert outcome_interval == pytest.approx(expected_intervals["outcome_delta"])


def test_empty_evaluation_has_nullable_scores_and_no_provisional_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An evaluation run ending before 2026 reports absent scores as null."""
    # GIVEN eligible validation folds with no held-out evaluation plays
    _patched_rows(monkeypatch, [_row(2016), _row(2017)])
    monkeypatch.setattr(play_model, "_fit", lambda _rows: ({}, {}, {}, {}))
    monkeypatch.setattr(play_model, "_call_scores", lambda *_args: (0.0, 0.0))
    monkeypatch.setattr(play_model, "_event_scores", lambda *_args: (0.0, 0.0))

    # WHEN evaluation ends before the first held-out season
    report = evaluate(tmp_path, tmp_path / "report.json", first_year=1999, last_year=2017)

    # THEN pooled scores are null and 2026 is not mentioned as included
    assert report["evaluation_pooled"] == {
        "plays": 0,
        "call_brier_down": None,
        "call_brier_context": None,
        "outcome_brier_call": None,
        "outcome_brier_context": None,
    }
    assert "The 2026 evaluation describes the current archive snapshot and is provisional." not in report["limitations"]


def test_evaluate_reports_paired_game_bootstrap_intervals(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The report includes selected scores and paired context-minus-baseline intervals."""
    # GIVEN validation folds and unequal held-out season play counts
    _patched_rows(
        monkeypatch,
        [_row(year, f"game-{year}") for year in range(1999, 2019)]
        + [_row(2019, f"game-2019-{index}") for index in range(3)],
    )
    monkeypatch.setattr(play_model, "_fit", lambda _rows: ({}, {}, {}, {}))
    monkeypatch.setattr(
        play_model,
        "_call_scores",
        lambda row, _d, _c, _k: (0.4, 0.2) if row[0] == BOOTSTRAP_YEAR else (0.6, 0.4),
    )
    monkeypatch.setattr(
        play_model,
        "_event_scores",
        lambda row, _c, _x, _k: (0.8, 0.4) if row[0] == BOOTSTRAP_YEAR else (0.5, 0.3),
    )

    # WHEN evaluation scores seasons and computes paired game uncertainty
    report = evaluate(tmp_path, tmp_path / "report.json", first_year=1999, last_year=2019)

    # THEN context-favoring deltas are negative and the bootstrap protocol is reported
    assert report["evaluation_pooled"] == pytest.approx(
        {
            "plays": 4,
            "call_brier_down": 0.55,
            "call_brier_context": 0.35,
            "outcome_brier_call": 0.575,
            "outcome_brier_context": 0.325,
        }
    )
    assert report["paired_game_bootstrap"]["replicates"] == DEFAULT_CONFIG.bootstrap_replicates
    assert report["paired_game_bootstrap"]["seed"] == DEFAULT_CONFIG.bootstrap_seed
    call_delta = report["paired_game_bootstrap"]["call_delta"]
    outcome_delta = report["paired_game_bootstrap"]["outcome_delta"]
    assert call_delta is not None
    assert outcome_delta is not None
    assert call_delta["estimate"] < 0
    assert outcome_delta["estimate"] < 0
