"""Tests for dated club salary cap reconciliation."""

from datetime import UTC, datetime
from typing import cast

from nfl_manager.data.club_cap import REQUIRED_CATEGORIES, reconcile

CATEGORIES = sorted(REQUIRED_CATEGORIES)
EXPECTED_LIMIT_USD = 303_000_000
EXPECTED_ROOM_USD = 3_000_000
ORIGINAL_SALARY_USD = 300_000_000
CORRECTED_SALARY_USD = 299_000_000
CORRECTED_ROOM_USD = 4_000_000


def _document(
    *,
    salary: int = 300_000_000,
    comparison_salary: int = 300_000_000,
    covered_categories: list[str] | None = None,
) -> dict[str, object]:
    return {
        "club": "SEA",
        "league_year": 2026,
        "phase": "regular_season",
        "phase_evidence": {
            "phase": "regular_season",
            "verified": True,
            "effective_at_utc": "2026-09-09T04:00:00Z",
            "published_at_utc": "2026-09-08T20:00:00-04:00",
            "source_url": "https://example.test/phase-notice",
        },
        "coverage": [
            {
                "category": category,
                "source_url": f"https://example.test/coverage/{category}",
                "effective_at_utc": "2026-09-09T04:00:00Z",
                "published_at_utc": "2026-09-08T20:00:00-04:00",
            }
            for category in (CATEGORIES if covered_categories is None else covered_categories)
        ],
        "events": [
            {
                "event_id": "limit-2026",
                "obligation_id": "league-limit-2026",
                "league_year": 2026,
                "component": "league_limit",
                "player_id": None,
                "club": "SEA",
                "side": "limit",
                "category": "base_limit",
                "amount_usd": 301_200_000,
                "effective_at_utc": "2026-03-11T00:00:00Z",
                "published_at_utc": "2026-03-11T00:00:00Z",
                "source_url": "https://example.test/limit",
            },
            {
                "event_id": "carryover-2026",
                "obligation_id": "carryover-2026",
                "league_year": 2026,
                "component": "carryover",
                "player_id": None,
                "club": "SEA",
                "side": "limit",
                "category": "carryover",
                "amount_usd": 2_000_000,
                "effective_at_utc": "2026-03-11T00:00:00Z",
                "published_at_utc": "2026-03-11T00:00:00Z",
                "source_url": "https://example.test/carryover",
            },
            {
                "event_id": "adjustment-2026",
                "obligation_id": "adjustment-2026",
                "league_year": 2026,
                "component": "adjustment",
                "player_id": None,
                "club": "SEA",
                "side": "limit",
                "category": "adjustment",
                "amount_usd": -200_000,
                "effective_at_utc": "2026-03-11T00:00:00Z",
                "published_at_utc": "2026-03-11T00:00:00Z",
                "source_url": "https://example.test/adjustment",
            },
            {
                "event_id": "salary-2026",
                "obligation_id": "salary-2026",
                "league_year": 2026,
                "component": "base_salary",
                "player_id": "player-1",
                "club": "SEA",
                "side": "salary",
                "category": "active_inactive",
                "amount_usd": salary,
                "effective_at_utc": "2026-09-09T04:00:00Z",
                "published_at_utc": "2026-09-08T20:00:00-04:00",
                "source_url": "https://example.test/salary",
            },
        ],
        "comparison": {
            "club": "SEA",
            "effective_at_utc": "2026-09-09T04:00:00Z",
            "published_at_utc": "2026-09-08T20:00:00-04:00",
            "phase": "regular_season",
            "league_year": 2026,
            "adjusted_limit_usd": 303_000_000,
            "counted_salary_usd": comparison_salary,
            "source_url": "https://example.test/independent-club-statement",
        },
    }


def test_complete_matching_ledger_publishes_room() -> None:
    """Publish room when all components reconcile with a dated statement."""
    # GIVEN complete synthetic evidence with matching independent totals
    document = _document()

    # WHEN replayed at the stated regular season cutoff
    result = reconcile(document, datetime(2026, 9, 9, 4, tzinfo=UTC))

    # THEN adjusted limit minus counted salary is reported
    assert result["known_adjusted_limit_usd"] == EXPECTED_LIMIT_USD
    assert result["room_usd"] == EXPECTED_ROOM_USD


def test_one_dollar_mismatch_blocks_room() -> None:
    """Keep room unavailable when either independent total differs."""
    # GIVEN a one dollar difference in the independent salary statement
    document = _document(comparison_salary=299_999_999)

    # WHEN reconciled
    result = reconcile(document, datetime(2026, 9, 9, 4, tzinfo=UTC))

    # THEN the difference is visible and room remains unknown
    comparison = cast("dict[str, object]", result["comparison"])
    assert comparison["salary_difference_usd"] == 1
    assert result["room_usd"] is None


def test_missing_time_or_coverage_keeps_room_unknown() -> None:
    """Report incomplete evidence while keeping known subtotals."""
    # GIVEN a missing publication date and an uncovered reserve category
    document = _document(covered_categories=["active_inactive"])
    events = cast("list[dict[str, object]]", document["events"])
    events[0]["published_at_utc"] = None
    coverage = cast("list[dict[str, object]]", document["coverage"])
    coverage[0]["published_at_utc"] = None

    # WHEN reconciled at the cutoff
    result = reconcile(document, datetime(2026, 9, 9, 4, tzinfo=UTC))

    # THEN the event is unresolved and no room is published
    assert result["room_usd"] is None
    assert "reserve" in cast("list[str]", result["missing_coverage_categories"])
    assert result["unresolved"]


def test_later_published_revision_changes_only_later_cutoffs() -> None:
    """Apply a correction only after its effective and publication dates."""
    # GIVEN a salary correction published after the original report cutoff
    document = _document(salary=300_000_000, comparison_salary=300_000_000)
    events = cast("list[dict[str, object]]", document["events"])
    corrected = dict(events[-1])
    corrected.update(
        {
            "event_id": "salary-2026-correction",
            "amount_usd": 299_000_000,
            "effective_at_utc": "2026-09-10T00:00:00Z",
            "published_at_utc": "2026-09-11T00:00:00Z",
        }
    )
    events.append(corrected)
    document["comparison"] = {
        "club": "SEA",
        "effective_at_utc": "2026-09-11T00:00:00Z",
        "published_at_utc": "2026-09-11T00:00:00Z",
        "phase": "regular_season",
        "league_year": 2026,
        "adjusted_limit_usd": 303_000_000,
        "counted_salary_usd": 299_000_000,
        "source_url": "https://example.test/corrected-statement",
    }

    # WHEN reports are replayed before and after the correction was published
    original = reconcile(document, datetime(2026, 9, 9, 4, tzinfo=UTC))
    corrected_result = reconcile(document, datetime(2026, 9, 11, tzinfo=UTC))

    # THEN only the later report uses the corrected salary
    assert original["known_counted_salary_usd"] == ORIGINAL_SALARY_USD
    assert original["room_usd"] is None
    assert corrected_result["known_counted_salary_usd"] == CORRECTED_SALARY_USD
    assert corrected_result["room_usd"] == CORRECTED_ROOM_USD


def test_duplicate_identical_event_is_idempotent() -> None:
    """Ignore an identical duplicate source event."""
    # GIVEN one repeated record with the same stable event ID
    document = _document()
    events = cast("list[dict[str, object]]", document["events"])
    events.append(dict(events[0]))

    # WHEN the ledger is reconciled
    result = reconcile(document, datetime(2026, 9, 9, 4, tzinfo=UTC))

    # THEN totals are unchanged and room remains publishable
    assert result["known_adjusted_limit_usd"] == EXPECTED_LIMIT_USD
    assert result["room_usd"] == EXPECTED_ROOM_USD


def test_conflicting_owner_revision_blocks_room() -> None:
    """Quarantine an obligation that has conflicting same-time owners."""
    # GIVEN a same-time correction that assigns an existing charge elsewhere
    document = _document()
    events = cast("list[dict[str, object]]", document["events"])
    disputed = dict(events[-1])
    disputed.update({"event_id": "salary-dispute", "club": "PIT"})
    events.append(disputed)

    # WHEN the ledger is reconciled
    result = reconcile(document, datetime(2026, 9, 9, 4, tzinfo=UTC))

    # THEN the obligation is excluded and its conflict is reported
    assert result["room_usd"] is None
    assert result["known_counted_salary_usd"] == 0
    assert result["unresolved"] == [{"obligation_id": "salary-2026", "reason": "conflicting_latest_revision"}]


def test_missing_amount_is_reported_without_counting_it() -> None:
    """Keep a missing charge visible without inventing a value."""
    # GIVEN a dated salary event with no reported amount
    document = _document()
    events = cast("list[dict[str, object]]", document["events"])
    events[-1]["amount_usd"] = None

    # WHEN the ledger is reconciled
    result = reconcile(document, datetime(2026, 9, 9, 4, tzinfo=UTC))

    # THEN the amount is excluded, named in unresolved evidence, and room is unknown
    assert result["known_counted_salary_usd"] == 0
    assert result["room_usd"] is None
    assert {"event_id": "salary-2026", "reason": "missing_amount"} in cast("list[dict[str, str]]", result["unresolved"])


def test_comparison_requires_same_club_and_instant() -> None:
    """Reject a same-year statement from another club or an earlier instant."""
    # GIVEN matching totals with a wrong club, then an earlier effective instant
    document = _document()
    comparison = cast("dict[str, object]", document["comparison"])
    comparison["club"] = "PIT"

    # WHEN each statement is reconciled
    wrong_club = reconcile(document, datetime(2026, 9, 9, 4, tzinfo=UTC))
    comparison["club"] = "SEA"
    comparison["effective_at_utc"] = "2026-09-09T03:59:59Z"
    old_instant = reconcile(document, datetime(2026, 9, 9, 4, tzinfo=UTC))

    # THEN neither statement can support room
    assert wrong_club["room_usd"] is None
    assert old_instant["room_usd"] is None


def test_unverified_phase_blocks_room() -> None:
    """Require dated phase evidence before publishing room."""
    # GIVEN complete totals and a provisional phase label
    document = _document()
    phase_evidence = cast("dict[str, object]", document["phase_evidence"])
    phase_evidence["verified"] = False

    # WHEN reconciled
    result = reconcile(document, datetime(2026, 9, 9, 4, tzinfo=UTC))

    # THEN numeric totals remain available but room is unknown
    assert result["known_adjusted_limit_usd"] == EXPECTED_LIMIT_USD
    assert result["room_usd"] is None
