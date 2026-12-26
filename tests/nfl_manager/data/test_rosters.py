"""Weekly roster snapshot behavior tests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import cast

import duckdb
import pytest

from nfl_manager.data import rosters
from nfl_manager.data.rosters import RosterError, validate_manifest

SYNTHETIC_ROW_COUNT = 3
LAST_SOURCE_ROW = 2


def _write_parquet(query: str, path: Path) -> None:
    """Write a small Parquet fixture."""
    relation = duckdb.sql(query)
    assert relation is not None
    relation.write_parquet(str(path))


def test_validate_manifest_projects_week_one_with_exact_player_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Pinned source files produce deterministic identity and franchise counts."""
    roster_path = tmp_path / "roster.parquet"
    players_path = tmp_path / "players.parquet"
    _write_parquet(
        """SELECT 2018 AS season, 1 AS "week", 'REG' game_type, 'OAK' team,
        'QB' position, 'ACT' status, 'A01' status_description_abbr,
        '00-0000001' gsis_id UNION ALL
        SELECT 2018, 1, 'REG', 'OAK', 'RB', 'RSN', NULL, '00-0000001' UNION ALL
        SELECT 2018, 1, 'REG', 'XYZ', 'WR', 'CUT', 'C01', NULL""",
        roster_path,
    )
    _write_parquet("SELECT '00-0000001' gsis_id", players_path)
    roster_digest = hashlib.sha256(roster_path.read_bytes()).hexdigest()
    players_digest = hashlib.sha256(players_path.read_bytes()).hexdigest()
    monkeypatch.setitem(rosters.ROSTER_SHA256, 2018, roster_digest)
    monkeypatch.setattr(rosters, "PLAYER_SHA256", players_digest)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "season": 2018,
                "roster": {"path": str(roster_path), "sha256": roster_digest},
                "players": {"path": str(players_path), "sha256": players_digest},
            }
        ),
        encoding="utf-8",
    )
    result = validate_manifest(manifest_path)
    projection = json.loads(Path(cast("str", result["projection"])).read_text(encoding="utf-8"))
    assert result["rows"] == SYNTHETIC_ROW_COUNT
    assert result["missing_ids"] == 1
    assert result["duplicate_memberships"] == 1
    assert result["unknown_team_codes"] == ["XYZ"]
    assert projection["rows"][0]["player_id"] == "gsis:00-0000001"
    assert projection["rows"][0]["franchise_id"] == "LV"
    assert projection["rows"][LAST_SOURCE_ROW]["source_row"] == LAST_SOURCE_ROW

    roster_path.write_bytes(b"corrupt")
    with pytest.raises(RosterError, match="checksum mismatch"):
        validate_manifest(manifest_path)


def test_validate_manifest_leaves_duplicate_directory_ids_ambiguous(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Duplicate player directory keys do not create an arbitrary identity match."""
    roster_path = tmp_path / "roster.parquet"
    players_path = tmp_path / "players.parquet"
    _write_parquet(
        """SELECT 2018 AS season, 1 AS "week", 'REG' game_type, 'LA' team,
        'QB' position, 'ACT' status, 'A01' status_description_abbr,
        '00-0000002' gsis_id""",
        roster_path,
    )
    _write_parquet("SELECT '00-0000002' gsis_id UNION ALL SELECT '00-0000002'", players_path)
    roster_digest = hashlib.sha256(roster_path.read_bytes()).hexdigest()
    players_digest = hashlib.sha256(players_path.read_bytes()).hexdigest()
    monkeypatch.setitem(rosters.ROSTER_SHA256, 2018, roster_digest)
    monkeypatch.setattr(rosters, "PLAYER_SHA256", players_digest)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "season": 2018,
                "roster": {"path": str(roster_path), "sha256": roster_digest},
                "players": {"path": str(players_path), "sha256": players_digest},
            }
        ),
        encoding="utf-8",
    )

    result = validate_manifest(manifest_path)
    projection = json.loads(Path(cast("str", result["projection"])).read_text(encoding="utf-8"))
    assert result["ambiguous_ids"] == 1
    assert projection["rows"][0]["player_id"] is None
    assert projection["rows"][0]["identity_status"] == "ambiguous"
    assert projection["rows"][0]["franchise_id"] == "LAR"
