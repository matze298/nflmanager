"""Dated roster replay tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast

from nfl_manager.data.timeline import replay_timeline

if TYPE_CHECKING:
    from pathlib import Path


def test_replay_excludes_late_evidence_and_applies_dated_moves(tmp_path: Path) -> None:
    """Only evidence public and effective by the cutoff changes membership."""
    path = tmp_path / "evidence.json"
    path.write_text(
        json.dumps(
            {
                "records": [
                    {
                        "event_id": "base",
                        "kind": "baseline",
                        "list": "SEA:53",
                        "published_at_utc": "2026-08-31T12:00:00Z",
                        "effective_at_utc": "2026-08-31T12:00:00Z",
                        "players": ["gsis:a", "gsis:b"],
                        "complete": True,
                    },
                    {
                        "event_id": "move",
                        "kind": "change",
                        "action": "remove",
                        "list": "SEA:53",
                        "player_id": "gsis:b",
                        "published_at_utc": "2026-09-08T10:00:00Z",
                        "effective_at_utc": "2026-09-09T12:00:00Z",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    result = replay_timeline(path, datetime(2026, 9, 9, 4, tzinfo=UTC))
    lists = cast("dict[str, dict[str, object]]", result["lists"])
    excluded = cast("list[dict[str, object]]", result["excluded"])
    assert lists["SEA:53"]["members"] == ["gsis:a", "gsis:b"]
    assert excluded[0]["reason"] == "after_cutoff"
