"""Tests for dated signing bonus cap ledger replay."""

from datetime import UTC, datetime
from typing import cast

import pytest

from nfl_manager.data.cap_ledger import CapLedgerError, replay

START_YEAR = 2026
SCHEDULED_ROWS_THROUGH_2028 = 5


def _evidence(date: str) -> dict[str, object]:
    return {
        "bonuses": [
            {
                "bonus_id": "moore-2024",
                "player_id": "gsis:00-0031234",
                "paying_club": "CHI",
                "allocations": {
                    "2024": 4_000_000,
                    "2025": 4_000_000,
                    "2026": 4_000_000,
                    "2027": 4_000_000,
                    "2028": 4_000_000,
                },
                "trade_event_id": "trade-1",
            }
        ],
        "trades": [
            {
                "event_id": "trade-1",
                "player_id": "gsis:00-0031234",
                "effective_at_utc": f"{date}T12:00:00-04:00",
            }
        ],
    }


def _charges(result: dict[str, object]) -> dict[int, int]:
    rows = cast("list[dict[str, object]]", result["rows"])
    charges: dict[int, int] = {}
    for row in rows:
        year, amount = row["league_year"], row["amount_usd"]
        assert isinstance(year, int)
        assert isinstance(amount, int)
        if year >= START_YEAR:
            charges[year] = amount
    return charges


def test_early_trade_accelerates_future_bonus_to_trade_year() -> None:
    """Keep all remaining bonus allocations with the old club in March."""
    # GIVEN an allocated signing bonus and a March trade
    evidence = _evidence("2026-03-11")

    # WHEN replayed after the trade
    result = replay(evidence, datetime(2026, 12, 31, tzinfo=UTC))

    # THEN the original club retains all remaining allocation in 2026
    assert _charges(result) == {2026: 12_000_000}


def test_june_first_is_early_and_june_second_moves_future_charge() -> None:
    """Apply the CBA acceleration boundary around June 1."""
    # GIVEN trades on the two sides of the CBA date boundary
    early = _evidence("2026-06-01")
    late = _evidence("2026-06-02")

    # WHEN each trade is replayed
    early_result = replay(early, datetime(2026, 12, 31, tzinfo=UTC))
    late_result = replay(late, datetime(2026, 12, 31, tzinfo=UTC))

    # THEN June 1 accelerates immediately and June 2 shifts future allocation
    assert _charges(early_result) == {2026: 12_000_000}
    assert _charges(late_result) == {2026: 4_000_000, 2027: 8_000_000}


def test_future_trade_is_excluded_at_earlier_cutoff() -> None:
    """Preserve scheduled allocations before the trade becomes effective."""
    # GIVEN a trade later than the information cutoff
    evidence = _evidence("2026-03-11")

    # WHEN replayed at the prior year end
    result = replay(evidence, datetime(2025, 12, 31, tzinfo=UTC))

    # THEN scheduled allocations remain and the event is excluded
    assert "trade-1" in cast("list[str]", result["excluded_trade_event_ids"])
    assert _charges(result) == {2026: 4_000_000, 2027: 4_000_000, 2028: 4_000_000}
    assert len(cast("list[dict[str, object]]", result["rows"])) == SCHEDULED_ROWS_THROUGH_2028


def test_unknown_trade_reference_fails_closed() -> None:
    """Reject bonuses that reference missing trade evidence."""
    # GIVEN bonus evidence with an unresolved event reference
    evidence = _evidence("2026-03-11")
    cast("list[dict[str, object]]", evidence["bonuses"])[0]["trade_event_id"] = "missing"

    # WHEN replayed
    # THEN malformed cross-references are rejected
    with pytest.raises(CapLedgerError, match="unknown trade"):
        replay(evidence, datetime(2026, 12, 31, tzinfo=UTC))
