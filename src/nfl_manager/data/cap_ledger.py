"""Replay signing bonus cap charges through a dated trade cutoff."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import cast


class CapLedgerError(ValueError):
    """Raised when cap evidence is malformed or internally inconsistent."""


def _time(value: object, field: str) -> datetime:
    if not isinstance(value, str):
        raise CapLedgerError(f"{field} must be an ISO timestamp with a timezone.")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as error:
        raise CapLedgerError(
            f"{field} must be an ISO timestamp with a timezone."
        ) from error
    if parsed.tzinfo is None:
        raise CapLedgerError(f"{field} must include a timezone.")
    return parsed.astimezone(UTC)


def _integer(value: object, field: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise CapLedgerError(f"{field} must be a non-negative integer USD amount.")
    return value


def replay(document: dict[str, object], cutoff: datetime) -> dict[str, object]:
    """Replay original signing bonus liabilities through a cutoff.

    Bonus allocations are explicit integer USD amounts by league year. A trade
    leaves the obligation with the paying club. Before or on June 1, all
    unamortized amounts accelerate in the trade year. After June 1, current-year
    allocation remains and future amounts accelerate into the next year.
    """
    cutoff = cutoff.astimezone(UTC)
    bonuses = document.get("bonuses")
    trades = document.get("trades")
    if not isinstance(bonuses, list) or not isinstance(trades, list):
        raise CapLedgerError("Evidence must contain bonuses and trades arrays.")
    events: dict[str, tuple[datetime, str]] = {}
    for index, raw in enumerate(trades):
        if not isinstance(raw, dict):
            raise CapLedgerError(f"trades[{index}] must be an object.")
        event_id, player = raw.get("event_id"), raw.get("player_id")
        if not isinstance(event_id, str) or not event_id or event_id in events:
            raise CapLedgerError(f"trades[{index}] needs a unique event_id.")
        if not isinstance(player, str) or not player:
            raise CapLedgerError(f"trades[{index}].player_id is required.")
        events[event_id] = (
            _time(raw.get("effective_at_utc"), f"trades[{index}].effective_at_utc"),
            player,
        )

    rows: list[dict[str, object]] = []
    excluded: list[str] = []
    seen_bonus_ids: set[str] = set()
    for index, raw in enumerate(bonuses):
        if not isinstance(raw, dict):
            raise CapLedgerError(f"bonuses[{index}] must be an object.")
        bonus_id, player, club = (
            raw.get("bonus_id"),
            raw.get("player_id"),
            raw.get("paying_club"),
        )
        if not isinstance(bonus_id, str) or not bonus_id or bonus_id in seen_bonus_ids:
            raise CapLedgerError(f"bonuses[{index}] needs a unique bonus_id.")
        seen_bonus_ids.add(bonus_id)
        if (
            not isinstance(player, str)
            or not player
            or not isinstance(club, str)
            or not club
        ):
            raise CapLedgerError(f"bonuses[{index}] needs player_id and paying_club.")
        allocations = raw.get("allocations")
        if not isinstance(allocations, dict) or not allocations:
            raise CapLedgerError(
                f"bonuses[{index}].allocations must map years to USD amounts."
            )
        amounts = {
            int(year): _integer(amount, f"bonuses[{index}].allocations[{year}]")
            for year, amount in allocations.items()
        }
        event_id = raw.get("trade_event_id")
        trade = events.get(event_id) if isinstance(event_id, str) else None
        if isinstance(event_id, str) and trade is None:
            raise CapLedgerError(
                f"Bonus {bonus_id} references unknown trade {event_id}."
            )
        if trade is None:
            rows.extend(
                {
                    "bonus_id": bonus_id,
                    "player_id": player,
                    "club": club,
                    "league_year": year,
                    "amount_usd": amount,
                    "reason": "scheduled",
                }
                for year, amount in sorted(amounts.items())
            )
            continue
        trade_time, trade_player = trade
        if trade_player != player:
            raise CapLedgerError(
                f"Trade {event_id} player does not match bonus {bonus_id}."
            )
        if trade_time > cutoff:
            excluded.append(event_id)
            rows.extend(
                {
                    "bonus_id": bonus_id,
                    "player_id": player,
                    "club": club,
                    "league_year": year,
                    "amount_usd": amount,
                    "reason": "scheduled",
                }
                for year, amount in sorted(amounts.items())
            )
            continue
        trade_year = trade_time.year
        late = (trade_time.month, trade_time.day) > (6, 1)
        current = amounts.get(trade_year, 0)
        future = sum(amount for year, amount in amounts.items() if year > trade_year)
        for year, amount in sorted(amounts.items()):
            if year < trade_year:
                rows.append(
                    {
                        "bonus_id": bonus_id,
                        "player_id": player,
                        "club": club,
                        "league_year": year,
                        "amount_usd": amount,
                        "reason": "historical",
                    }
                )
        rows.append(
            {
                "bonus_id": bonus_id,
                "player_id": player,
                "club": club,
                "league_year": trade_year,
                "amount_usd": current + (0 if late else future),
                "reason": "current_allocation" if late else "early_trade_acceleration",
            }
        )
        if late and future:
            rows.append(
                {
                    "bonus_id": bonus_id,
                    "player_id": player,
                    "club": club,
                    "league_year": trade_year + 1,
                    "amount_usd": future,
                    "reason": "late_trade_acceleration",
                }
            )
    rows.sort(
        key=lambda row: (
            str(row["club"]),
            int(cast(int, row["league_year"])),
            str(row["bonus_id"]),
        )
    )
    return {
        "schema_version": 1,
        "cutoff_utc": cutoff.isoformat(),
        "rows": rows,
        "excluded_trade_event_ids": sorted(excluded),
    }


def replay_file(source: Path, cutoff: str) -> dict[str, object]:
    """Read and replay a local cap evidence JSON file."""
    try:
        document = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise CapLedgerError(f"Cannot read cap evidence: {error}") from error
    if not isinstance(document, dict):
        raise CapLedgerError("Cap evidence root must be an object.")
    return replay(document, _time(cutoff, "cutoff"))
