"""Reconcile a dated club salary cap ledger."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from operator import itemgetter
from typing import TYPE_CHECKING, Never, cast

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

REQUIRED_CATEGORIES = frozenset({"active_inactive", "reserve", "practice_squad", "bonus", "incentive", "former_player"})


class ClubCapError(ValueError):
    """Raised when club cap evidence has invalid structure or values."""


def _fail(message: str) -> Never:
    raise ClubCapError(message)


def _time(value: object, field: str) -> datetime | None:
    """Parse a UTC evidence timestamp.

    Returns:
        A normalized timestamp or None when unknown.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        _fail(f"{field} must be a timezone-aware ISO timestamp or null.")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        _fail(f"{field} must be a timezone-aware ISO timestamp or null.")
    if parsed.tzinfo is None:
        _fail(f"{field} must include a timezone.")
    return parsed.astimezone(UTC)


def _amount(value: object, field: str) -> int:
    """Validate an integer USD amount.

    Returns:
        The validated amount.
    """
    if not isinstance(value, int) or isinstance(value, bool):
        _fail(f"{field} must be integer USD.")
    return value


def _required_text(raw: Mapping[str, object], key: str, field: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value:
        _fail(f"{field} is required.")
    return value


def _event(raw: object, index: int) -> dict[str, object]:
    """Validate one evidence event and normalize its fields.

    Returns:
        A normalized event record.
    """
    if not isinstance(raw, dict):
        _fail(f"events[{index}] must be an object.")
    _required_text(raw, "event_id", f"events[{index}].event_id")
    effective = _time(raw.get("effective_at_utc"), f"events[{index}].effective_at_utc")
    published = _time(raw.get("published_at_utc"), f"events[{index}].published_at_utc")
    _required_text(raw, "obligation_id", f"events[{index}].obligation_id")
    _required_text(raw, "club", f"events[{index}].club")
    side = raw.get("side")
    year, player = raw.get("league_year"), raw.get("player_id")
    if side not in {"limit", "salary"}:
        _fail(f"events[{index}].side must be limit or salary.")
    _required_text(raw, "category", f"events[{index}].category")
    if not isinstance(year, int) or isinstance(year, bool):
        _fail(f"events[{index}].league_year must be an integer.")
    _required_text(raw, "component", f"events[{index}].component")
    if player is not None and not isinstance(player, str):
        _fail(f"events[{index}].player_id must be a string or null.")
    _required_text(raw, "source_url", f"events[{index}].source_url")
    amount = raw.get("amount_usd")
    if amount is not None:
        amount = _amount(amount, f"events[{index}].amount_usd")
    return {str(key): value for key, value in raw.items()} | {
        "effective": effective,
        "published": published,
        "amount": amount,
    }


def _eligible_events(
    raw_events: list[object], cutoff: datetime
) -> tuple[list[dict[str, object]], list[dict[str, str]]]:
    """Filter evidence by both timestamps and report unavailable evidence.

    Returns:
        Eligible event records and unresolved evidence reasons.
    """
    eligible: list[dict[str, object]] = []
    unresolved: list[dict[str, str]] = []
    seen: dict[str, dict[str, object]] = {}
    conflicted_ids: set[str] = set()
    for index, raw in enumerate(raw_events):
        event = _event(raw, index)
        event_id = str(event["event_id"])
        if event_id in seen:
            if seen[event_id] != raw:
                unresolved.append({"event_id": event_id, "reason": "conflicting_duplicate_event_id"})
                conflicted_ids.add(event_id)
            continue
        seen[event_id] = cast("dict[str, object]", raw)
        effective, published = event["effective"], event["published"]
        if not isinstance(effective, datetime) or not isinstance(published, datetime):
            unresolved.append({"event_id": event_id, "reason": "missing_effective_or_publication_time"})
        elif effective <= cutoff and published <= cutoff:
            if event["amount"] is None:
                unresolved.append({"event_id": event_id, "reason": "missing_amount"})
                continue
            eligible.append(event)
    return [event for event in eligible if str(event["event_id"]) not in conflicted_ids], unresolved


def _latest_events(events: list[dict[str, object]]) -> tuple[list[dict[str, object]], list[dict[str, str]]]:
    """Select latest obligation revisions and detect equal-time conflicts.

    Returns:
        Selected events and unresolved tie descriptions.
    """
    groups: dict[str, list[dict[str, object]]] = {}
    for event in events:
        groups.setdefault(str(event["obligation_id"]), []).append(event)
    selected: list[dict[str, object]] = []
    unresolved: list[dict[str, str]] = []
    for obligation, revisions in sorted(groups.items()):
        latest = max(cast("datetime", event["effective"]) for event in revisions)
        candidates = [event for event in revisions if cast("datetime", event["effective"]) == latest]
        signatures = {
            (
                event["club"],
                event["side"],
                event["category"],
                event["league_year"],
                event["component"],
                event["player_id"],
                event["amount"],
            )
            for event in candidates
        }
        if len(signatures) != 1:
            unresolved.append({"obligation_id": obligation, "reason": "conflicting_latest_revision"})
            continue
        selected.append(max(candidates, key=itemgetter("published")))
    return selected, unresolved


def _totals(
    events: list[dict[str, object]],
) -> tuple[dict[str, dict[str, int]], list[dict[str, object]], int, int]:
    categories: dict[str, dict[str, int]] = {}
    rows: list[dict[str, object]] = []
    limit = salary = 0
    for event in events:
        side, amount, category = str(event["side"]), cast("int", event["amount"]), str(event["category"])
        totals = categories.setdefault(category, {"limit_usd": 0, "salary_usd": 0})
        totals[f"{side}_usd"] += amount
        if side == "limit":
            limit += amount
        else:
            salary += amount
        rows.append({key: value for key, value in event.items() if key not in {"effective", "published", "amount"}})
    return categories, rows, limit, salary


def _comparison(
    raw: object, expected: dict[str, object], cutoff: datetime, totals: tuple[int, int]
) -> dict[str, object]:
    result: dict[str, object] = {"valid": False, "limit_difference_usd": None, "salary_difference_usd": None}
    if not isinstance(raw, dict):
        return result
    effective = _time(raw.get("effective_at_utc"), "comparison.effective_at_utc")
    published = _time(raw.get("published_at_utc"), "comparison.published_at_utc")
    if effective != cutoff or published is None or published > cutoff:
        return result
    if (
        raw.get("club") != expected["club"]
        or raw.get("league_year") != expected["league_year"]
        or raw.get("phase") != expected["phase"]
    ):
        return result
    if not isinstance(raw.get("source_url"), str) or not raw["source_url"]:
        return result
    result["valid"] = True
    result["limit_difference_usd"] = totals[0] - _amount(raw.get("adjusted_limit_usd"), "comparison.adjusted_limit_usd")
    result["salary_difference_usd"] = totals[1] - _amount(
        raw.get("counted_salary_usd"), "comparison.counted_salary_usd"
    )
    return result


def _phase_is_verified(document: dict[str, object], phase: str, cutoff: datetime) -> bool:
    raw = document.get("phase_evidence")
    if not isinstance(raw, dict) or raw.get("phase") != phase or raw.get("verified") is not True:
        return False
    effective = _time(raw.get("effective_at_utc"), "phase_evidence.effective_at_utc")
    published = _time(raw.get("published_at_utc"), "phase_evidence.published_at_utc")
    source = raw.get("source_url")
    return (
        effective is not None
        and effective <= cutoff
        and published is not None
        and published <= cutoff
        and isinstance(source, str)
        and bool(source)
    )


def _coverage(document: dict[str, object], cutoff: datetime) -> tuple[list[str], list[dict[str, str]]]:
    """Verify category coverage records against the cutoff and their sources.

    Returns:
        Missing categories and unresolved coverage evidence.
    """
    raw_coverage = document.get("coverage", [])
    if not isinstance(raw_coverage, list):
        _fail("coverage must be an array of evidence records.")
    covered: set[str] = set()
    unresolved: list[dict[str, str]] = []
    for index, record in enumerate(raw_coverage):
        if not isinstance(record, dict):
            _fail(f"coverage[{index}] must be an object.")
        category, source = record.get("category"), record.get("source_url")
        if not isinstance(category, str) or not category or not isinstance(source, str) or not source:
            _fail(f"coverage[{index}] needs a category and source_url.")
        effective = _time(record.get("effective_at_utc"), f"coverage[{index}].effective_at_utc")
        published = _time(record.get("published_at_utc"), f"coverage[{index}].published_at_utc")
        if effective is None or published is None:
            unresolved.append({"category": category, "reason": "missing_coverage_time"})
        elif effective <= cutoff and published <= cutoff:
            covered.add(category)
    return sorted(REQUIRED_CATEGORIES - covered), unresolved


def _select_club_events(
    raw_events: list[object], year: int, club: str, cutoff: datetime
) -> tuple[list[dict[str, object]], list[dict[str, str]]]:
    events, unresolved = _eligible_events(raw_events, cutoff)
    year_events = [event for event in events if event["league_year"] == year]
    selected, conflicts = _latest_events(year_events)
    unresolved.extend(conflicts)
    return [event for event in selected if event["club"] == club], unresolved


def _room_is_verified(unresolved: list[dict[str, str]], missing: list[str], comparison: dict[str, object]) -> bool:
    return (
        not unresolved
        and not missing
        and comparison["valid"] is True
        and comparison["limit_difference_usd"] == 0
        and comparison["salary_difference_usd"] == 0
    )


def reconcile(document: dict[str, object], cutoff: datetime) -> dict[str, object]:
    """Build a club ledger and publish room only after full reconciliation.

    Returns:
        Dated component totals, differences, unresolved evidence and room.

    """
    if cutoff.tzinfo is None:
        _fail("cutoff must include a timezone.")
    cutoff = cutoff.astimezone(UTC)
    club = _required_text(document, "club", "Evidence club")
    phase = _required_text(document, "phase", "Evidence phase")
    year = document.get("league_year")
    if not isinstance(year, int) or isinstance(year, bool):
        _fail("Evidence league_year must be an integer.")
    raw_events = document.get("events")
    if not isinstance(raw_events, list):
        _fail("Evidence must contain an events array.")
    selected, unresolved = _select_club_events(raw_events, year, club, cutoff)
    categories, rows, limit, salary = _totals(selected)
    missing, coverage_conflicts = _coverage(document, cutoff)
    unresolved.extend(coverage_conflicts)
    comparison = _comparison(
        document.get("comparison"), {"club": club, "league_year": year, "phase": phase}, cutoff, (limit, salary)
    )
    publishable = _room_is_verified(unresolved, missing, comparison)
    publishable = publishable and _phase_is_verified(document, phase, cutoff)
    return {
        "schema_version": 1,
        "club": club,
        "league_year": year,
        "phase": phase,
        "cutoff_utc": cutoff.isoformat(),
        "rows": rows,
        "categories": categories,
        "known_adjusted_limit_usd": limit,
        "known_counted_salary_usd": salary,
        "comparison": comparison,
        "missing_coverage_categories": missing,
        "unresolved": unresolved,
        "room_usd": limit - salary if publishable else None,
    }


def reconcile_file(source: Path, cutoff: str) -> dict[str, object]:
    """Read and reconcile a local club evidence JSON file.

    Returns:
        The dated club ledger report.
    """
    try:
        document = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        _fail(f"Cannot read club cap evidence: {error}")
    if not isinstance(document, dict):
        _fail("Club cap evidence root must be an object.")
    return reconcile(document, _time(cutoff, "cutoff") or datetime.min.replace(tzinfo=UTC))
