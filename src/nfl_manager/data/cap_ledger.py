"""Replay signing bonus cap charges through a dated trade cutoff."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Never, cast

if TYPE_CHECKING:
    from pathlib import Path


class CapLedgerError(ValueError):
    """Raised when cap evidence is malformed or internally inconsistent."""


def _fail(message: str) -> Never:
    raise CapLedgerError(message)


def _time(value: object, field: str) -> datetime:
    """Parse a timezone-aware ISO timestamp.

    Returns:
        The timestamp normalized to UTC.

    """
    message = f"{field} must be an ISO timestamp with a timezone."
    if not isinstance(value, str):
        _fail(message)
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        _fail(message)
    if parsed.tzinfo is None:
        _fail(message)
    return parsed.astimezone(UTC)


def _integer(value: object, field: str) -> int:
    """Validate a non-negative integer USD amount.

    Returns:
        The validated amount.
    """
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        _fail(f"{field} must be a non-negative integer USD amount.")
    return value


def _trade_events(raw_trades: list[object]) -> dict[str, tuple[datetime, str]]:
    """Validate and index trade events by their stable IDs.

    Returns:
        A mapping from event ID to effective time and player ID.
    """
    events: dict[str, tuple[datetime, str]] = {}
    for index, raw in enumerate(raw_trades):
        if not isinstance(raw, dict):
            _fail(f"trades[{index}] must be an object.")
        event_id, player = raw.get("event_id"), raw.get("player_id")
        if not isinstance(event_id, str) or not event_id or event_id in events:
            _fail(f"trades[{index}] needs a unique event_id.")
        if not isinstance(player, str) or not player:
            _fail(f"trades[{index}].player_id is required.")
        events[event_id] = (
            _time(raw.get("effective_at_utc"), f"trades[{index}].effective_at_utc"),
            player,
        )
    return events


def _allocations(raw: dict[str, object], index: int) -> dict[int, int]:
    """Read the explicit annual allocation schedule for one bonus.

    Returns:
        A mapping from league year to allocated integer USD.
    """
    value = raw.get("allocations")
    if not isinstance(value, dict) or not value:
        _fail(f"bonuses[{index}].allocations must map years to USD amounts.")
    try:
        return {int(year): _integer(amount, f"bonuses[{index}].allocations[{year}]") for year, amount in value.items()}
    except ValueError as error:
        _fail(f"bonuses[{index}].allocations keys must be league years: {error}")


def _row(identity: tuple[str, str, str], year: int, amount: int, reason: str) -> dict[str, object]:
    bonus_id, player, club = identity
    return {
        "bonus_id": bonus_id,
        "player_id": player,
        "club": club,
        "league_year": year,
        "amount_usd": amount,
        "reason": reason,
    }


def _scheduled_rows(identity: tuple[str, str, str], amounts: dict[int, int]) -> list[dict[str, object]]:
    return [_row(identity, year, amount, "scheduled") for year, amount in sorted(amounts.items())]


def _traded_rows(
    identity: tuple[str, str, str],
    amounts: dict[int, int],
    trade_year: int,
    *,
    late: bool,
) -> list[dict[str, object]]:
    current = amounts.get(trade_year, 0)
    future = sum(amount for year, amount in amounts.items() if year > trade_year)
    rows = [_row(identity, year, amount, "historical") for year, amount in sorted(amounts.items()) if year < trade_year]
    reason = "current_allocation" if late else "early_trade_acceleration"
    rows.append(_row(identity, trade_year, current + (future if not late else 0), reason))
    if late and future:
        rows.append(_row(identity, trade_year + 1, future, "late_trade_acceleration"))
    return rows


def _bonus_rows(
    raw_bonuses: list[object],
    events: dict[str, tuple[datetime, str]],
    cutoff: datetime,
) -> tuple[list[dict[str, object]], list[str]]:
    """Validate bonuses and create their dated ledger rows.

    Returns:
        Ledger rows and IDs of trades outside the cutoff.
    """
    rows: list[dict[str, object]] = []
    excluded: list[str] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_bonuses):
        if not isinstance(raw, dict):
            _fail(f"bonuses[{index}] must be an object.")
        bonus_id, player, club = raw.get("bonus_id"), raw.get("player_id"), raw.get("paying_club")
        if not isinstance(bonus_id, str) or not bonus_id or bonus_id in seen:
            _fail(f"bonuses[{index}] needs a unique bonus_id.")
        seen.add(bonus_id)
        if not isinstance(player, str) or not player or not isinstance(club, str) or not club:
            _fail(f"bonuses[{index}] needs player_id and paying_club.")
        identity = bonus_id, player, club
        amounts = _allocations(raw, index)
        event_id = raw.get("trade_event_id")
        trade = events.get(event_id) if isinstance(event_id, str) else None
        if isinstance(event_id, str) and trade is None:
            _fail(f"Bonus {bonus_id} references unknown trade {event_id}.")
        if trade is None:
            rows.extend(_scheduled_rows(identity, amounts))
            continue
        trade_time, trade_player = trade
        if trade_player != player:
            _fail(f"Trade {event_id} player does not match bonus {bonus_id}.")
        if trade_time > cutoff:
            excluded.append(cast("str", event_id))
            rows.extend(_scheduled_rows(identity, amounts))
            continue
        late = (trade_time.month, trade_time.day) > (6, 1)
        rows.extend(_traded_rows(identity, amounts, trade_time.year, late=late))
    return rows, excluded


def replay(document: dict[str, object], cutoff: datetime) -> dict[str, object]:
    """Replay original signing bonus liabilities through a cutoff.

    Bonus allocations are explicit integer USD amounts by league year. A trade
    leaves the obligation with the paying club. Before or on June 1, all
    unamortized amounts accelerate in the trade year. After June 1, current-year
    allocation remains and future amounts accelerate into the next year.

    Returns:
        A deterministic ledger and IDs of trades outside the cutoff.

    """
    cutoff = cutoff.astimezone(UTC)
    bonuses, trades = document.get("bonuses"), document.get("trades")
    if not isinstance(bonuses, list) or not isinstance(trades, list):
        _fail("Evidence must contain bonuses and trades arrays.")
    rows, excluded = _bonus_rows(bonuses, _trade_events(trades), cutoff)
    rows.sort(key=lambda row: (str(row["club"]), int(cast("int", row["league_year"])), str(row["bonus_id"])))
    return {
        "schema_version": 1,
        "cutoff_utc": cutoff.isoformat(),
        "rows": rows,
        "excluded_trade_event_ids": sorted(excluded),
    }


def replay_file(source: Path, cutoff: str) -> dict[str, object]:
    """Read and replay a local cap evidence JSON file.

    Returns:
        The deterministic ledger projection.

    """
    try:
        document = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        _fail(f"Cannot read cap evidence: {error}")
    if not isinstance(document, dict):
        _fail("Cap evidence root must be an object.")
    return replay(document, _time(cutoff, "cutoff"))
