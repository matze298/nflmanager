"""Dated roster evidence replay."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Never, cast

if TYPE_CHECKING:
    from pathlib import Path

type Record = dict[str, object]


class TimelineError(ValueError):
    """Raised when roster evidence cannot be replayed."""


def _fail(message: str) -> Never:
    raise TimelineError(message)


def _time(value: object, field: str) -> datetime:
    """Parse an ISO timestamp with an explicit UTC offset.

    Returns:
        Timestamp normalized to UTC.
    """
    if not isinstance(value, str):
        _fail(f"Evidence is missing {field}.")
    try:
        result = datetime.fromisoformat(value)
    except ValueError:
        _fail(f"Evidence has an invalid {field}.")
    if result.tzinfo is None:
        _fail(f"Evidence {field} must include a timezone.")
    return result.astimezone(UTC)


def _eligible_records(records: list[Record], cutoff: datetime) -> tuple[list[tuple[datetime, Record]], list[Record]]:
    """Partition evidence by timestamp eligibility and deduplicate event IDs.

    Returns:
        Eligible ordered records and excluded record reasons.
    """
    eligible: list[tuple[datetime, Record]] = []
    excluded: list[Record] = []
    seen: set[str] = set()
    for record in records:
        event_id = str(record.get("event_id", ""))
        if not event_id:
            _fail("Every evidence record needs an event_id.")
        if event_id in seen:
            continue
        seen.add(event_id)
        try:
            effective = _time(record.get("effective_at_utc"), "effective_at_utc")
            _time(record.get("published_at_utc"), "published_at_utc")
            latest_effective = _time(
                record.get("effective_latest_utc", record.get("effective_at_utc")), "effective_latest_utc"
            )
            latest_published = _time(
                record.get("published_latest_utc", record.get("published_at_utc")), "published_latest_utc"
            )
        except TimelineError as error:
            excluded.append({"event_id": event_id, "reason": str(error)})
            continue
        if latest_effective > cutoff or latest_published > cutoff:
            excluded.append({"event_id": event_id, "reason": "after_cutoff"})
            continue
        eligible.append((effective, record))
    eligible.sort(key=lambda item: (item[0], str(item[1]["event_id"])))
    return eligible, excluded


def _apply_record(record: Record, lists: dict[str, Record], gaps: list[Record]) -> bool:
    """Apply one eligible event to a list.

    Returns:
        Whether the event was applied.
    """
    list_id = str(record.get("list", ""))
    kind = record.get("kind")
    if not list_id:
        _fail(f"Evidence {record['event_id']} has no list.")
    if kind == "baseline":
        members = record.get("players")
        if not isinstance(members, list):
            _fail(f"Baseline {record['event_id']} needs players.")
        lists[list_id] = {
            "members": sorted({str(player) for player in members}),
            "complete": bool(record.get("complete", False)),
            "events": [record["event_id"]],
        }
        return True
    if list_id not in lists:
        gaps.append({"list": list_id, "event_id": str(record["event_id"]), "reason": "no_baseline"})
        return False
    player_id = record.get("player_id")
    action = record.get("action")
    if not isinstance(player_id, str) or not player_id:
        gaps.append({"list": list_id, "event_id": str(record["event_id"]), "reason": "unresolved_player"})
        return False
    members = cast("list[str]", lists[list_id]["members"])
    if action in {"add", "sign", "claim", "activate"}:
        if player_id not in members:
            members.append(player_id)
    elif action in {"remove", "waive", "release", "place_ir"}:
        if player_id in members:
            members.remove(player_id)
    else:
        gaps.append({"list": list_id, "event_id": str(record["event_id"]), "reason": "unknown_action"})
        return False
    lists[list_id]["members"] = sorted(members)
    cast("list[str]", lists[list_id]["events"]).append(str(record["event_id"]))
    return True


def replay_timeline(path: Path, cutoff: datetime) -> Record:
    """Replay eligible, dated roster evidence through a UTC cutoff.

    Returns:
        Final list membership, applied evidence IDs, exclusions, and gaps.
    """
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        _fail(f"Evidence file is invalid JSON: {path}")
    if not isinstance(document, dict) or not isinstance(document.get("records"), list):
        _fail("Evidence file must contain a records list.")
    if cutoff.tzinfo is None:
        _fail("Cutoff must include a timezone.")
    cutoff = cutoff.astimezone(UTC)
    eligible, excluded = _eligible_records(cast("list[Record]", document["records"]), cutoff)
    lists: dict[str, Record] = {}
    gaps: list[Record] = []
    applied = [str(record["event_id"]) for _, record in eligible if _apply_record(record, lists, gaps)]
    return {
        "schema_version": 1,
        "cutoff_utc": cutoff.isoformat(),
        "lists": lists,
        "applied_event_ids": applied,
        "excluded": excluded,
        "gaps": gaps,
    }
