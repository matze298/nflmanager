"""Behavior tests for the censored touchdown gain estimator."""

from __future__ import annotations

import itertools
from typing import TYPE_CHECKING

import pytest

from nfl_manager.data.play_interfaces import PlayRecord
from nfl_manager.interfaces.play import SnapState
from nfl_manager.research.snap import censored_td_gain_calibration as calibration

if TYPE_CHECKING:
    from pathlib import Path

RECIPIENT_YARDLINE = 15
RECIPIENT_LOWER_BOUND = RECIPIENT_YARDLINE - 100


def _record(
    play_id: int,
    yards_gained: int,
    *,
    yardline_100: int = 10,
    touchdown: bool = False,
    interception: bool = False,
) -> PlayRecord:
    """Build a fixed historical play for estimator tests.

    Returns:
        A complete historical play record with explicit outcome labels.
    """
    return PlayRecord(
        season=2015,
        game_id="2015_test",
        play_id=play_id,
        down=1,
        yards_to_go=5,
        yardline_100=yardline_100,
        quarter=1,
        half_seconds_remaining=900,
        score_differential=0,
        call="dropback",
        yards_gained=yards_gained,
        complete_pass=not interception,
        sack=False,
        scramble=False,
        interception=interception,
        fumble_lost=False,
        touchdown=touchdown,
    )


def test_kaplan_meier_keeps_td_donors_at_risk_until_their_goal_line() -> None:
    """A touchdown donor supplies a lower bound, then leaves the risk set."""
    # GIVEN one right-censored touchdown and three observed non-touchdown gains
    records = [
        _record(1, 10, yardline_100=10, touchdown=True),
        _record(2, 4),
        _record(3, 10),
        _record(4, 20),
    ]

    # WHEN survival probabilities are evaluated around the donor goal line
    survival = calibration._kaplan_meier(records)  # ruff: ignore[private-member-access] -- test censoring tie behavior.

    # THEN the TD donor remains evidence through ten yards and is censored after it
    assert survival[10] == pytest.approx(3 / 4)
    assert survival[11] == pytest.approx(1 / 2)
    assert survival[21] == pytest.approx(0)


def test_censored_pool_uses_survival_for_td_and_caps_recipient_gain() -> None:
    """The same censored tail drives TD probability and physical gain mass."""
    # GIVEN a pool with one TD at ten yards and observed gains of four and twenty
    records = [
        _record(1, 10, yardline_100=10, touchdown=True),
        _record(2, 4),
        _record(3, 20),
    ]

    # WHEN the recipient is fifteen yards from the goal
    score_cache = calibration._new_score_cache()  # ruff: ignore[private-member-access] -- initialize estimator caches.
    tails, touchdown_probability = calibration._pool_prediction(  # ruff: ignore[private-member-access] -- test the censored score projection.
        records, RECIPIENT_YARDLINE, censored=True, cache=score_cache
    )
    baseline_tails, baseline_touchdown = calibration._pool_prediction(  # ruff: ignore[private-member-access] -- compare with the empirical projection.
        records, RECIPIENT_YARDLINE, censored=False, cache=score_cache
    )
    threshold_index = RECIPIENT_YARDLINE + 99

    # THEN a single survival estimate sets TD probability while output gains stop at the line
    assert touchdown_probability == pytest.approx(2 / 3)
    assert baseline_touchdown == pytest.approx(1 / 3)
    assert tails[threshold_index] == pytest.approx(touchdown_probability)
    assert tails[threshold_index + 1] == pytest.approx(0)
    assert baseline_tails[threshold_index] == pytest.approx(baseline_touchdown)
    assert all(left >= right for left, right in itertools.pairwise(tails))


def test_candidate_must_improve_touchdown_brier_without_gain_regression() -> None:
    """The incumbent wins ties and any candidate that fails the gain guardrail."""
    # GIVEN the incumbent's validation scores and a slightly improved TD score
    baseline = {"outside_20_touchdown_brier": 0.01, "outside_20_cumulative_gain_brier": 4.0}
    candidate = {"outside_20_touchdown_brier": 0.009, "outside_20_cumulative_gain_brier": 4.001}

    # WHEN the validation guardrail selects a candidate
    selected, td_pass, gain_pass = calibration._select_candidate(baseline, candidate)  # ruff: ignore[private-member-access] -- test candidate selection guardrail.

    # THEN a gain regression keeps the incumbent selected
    assert selected == "through_20_baseline"
    assert td_pass is True
    assert gain_pass is False

    # WHEN touchdown and gain scores tie exactly
    tied = {"outside_20_touchdown_brier": 0.01, "outside_20_cumulative_gain_brier": 4.0}
    tied_selected, tied_td_pass, tied_gain_pass = calibration._select_candidate(baseline, tied)  # ruff: ignore[private-member-access] -- test tie-breaking.

    # THEN the simpler incumbent wins the tie
    assert tied_selected == "through_20_baseline"
    assert tied_td_pass is False
    assert tied_gain_pass is True


def test_validation_failure_does_not_load_post_validation_seasons(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed candidate leaves 2018 onward unread."""
    # GIVEN local validation files and a baseline selection
    for season in range(1999, 2018):
        (tmp_path / f"play_by_play_{season}.parquet").write_bytes(b"validation")
    calls: list[tuple[int, int]] = []

    def fake_load(source_dir: Path, *, first_year: int, last_year: int) -> list[PlayRecord]:
        del source_dir
        calls.append((first_year, last_year))
        return []

    monkeypatch.setattr(calibration, "load_play_records", fake_load)
    monkeypatch.setattr(
        calibration,
        "_validate",
        lambda _records: {"selected_candidate": "through_20_baseline"},
    )

    # WHEN the complete calibration workflow runs
    report = calibration.calibrate(tmp_path)

    # THEN it opens only years through 2017 and does not evaluate later seasons
    assert calls == [(1999, 2017)]
    evaluation = report["evaluation"]
    assert isinstance(evaluation, dict)
    assert evaluation["status"] == "not_run"


def test_selected_candidate_records_later_input_hashes_after_validation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Held-out hashes are recorded only after the validation candidate wins."""
    # GIVEN local archive files and a candidate selected by validation
    for season in range(1999, 2027):
        (tmp_path / f"play_by_play_{season}.parquet").write_bytes(str(season).encode())
    calls: list[tuple[int, int]] = []

    def fake_load(source_dir: Path, *, first_year: int, last_year: int) -> list[PlayRecord]:
        del source_dir
        calls.append((first_year, last_year))
        return []

    monkeypatch.setattr(calibration, "load_play_records", fake_load)
    monkeypatch.setattr(
        calibration,
        "_validate",
        lambda _records: {"selected_candidate": "censored_kaplan_meier"},
    )
    monkeypatch.setattr(calibration, "_evaluate_selected", lambda _records: {"status": "evaluated"})

    # WHEN the selected candidate is evaluated after validation
    report = calibration.calibrate(tmp_path)

    # THEN evaluation data loads and input hashes cover the later seasons
    assert calls == [(1999, 2017), (1999, 2026)]
    hashes = report["evaluation_input_sha256"]
    assert isinstance(hashes, dict)
    assert set(hashes) == {str(season) for season in range(1999, 2027)}


def test_physical_gain_respects_recipient_bounds() -> None:
    """Non-turnover outcomes cannot travel beyond the recipient field limits."""
    # GIVEN non-turnover records with gains beyond the bounds
    long_gain = _record(1, 30, yardline_100=15)
    deep_loss = _record(2, -90, yardline_100=15)

    # WHEN outcomes are mapped to the recipient field
    upper = calibration._physical_gain(long_gain, _state(long_gain))  # ruff: ignore[private-member-access] -- test field capping.
    lower = calibration._physical_gain(deep_loss, _state(deep_loss))  # ruff: ignore[private-member-access] -- test field capping.

    # THEN both gains stay inside the field bounds
    assert upper == RECIPIENT_YARDLINE
    assert lower == RECIPIENT_LOWER_BOUND


def _state(record: PlayRecord) -> SnapState:
    """Build the pre-snap state for one test record.

    Returns:
        A state with the test record's pre-snap values.
    """
    return SnapState(
        record.down,
        record.yards_to_go,
        record.yardline_100,
        record.quarter,
        record.half_seconds_remaining,
        record.score_differential,
    )
