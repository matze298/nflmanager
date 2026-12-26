"""Pinned weekly roster and player identity snapshots."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from http.client import HTTPSConnection
from pathlib import Path
from typing import Never, cast
from urllib.parse import urlsplit

import duckdb

type JsonObject = dict[str, object]
PLAYER_SHA256 = "c809498636392056b7fdb15216f67ea634e0eb07119fb4e2564abbf8c0b42309"
ROSTER_SHA256 = {
    2018: "3ee24a6f0ebd241c74eac6c9bfb4de159848d1410cd412bcf1b60cf9941c87a7",
    2026: "fe68f21c55ff42349255bf98742ae3e77083db68ef83df9c1432f666bc65107a",
}
RELEASES = "https://github.com/nflverse/nflverse-data/releases/download"
HTTP_OK = 200
TEAM_CODES = frozenset(
    {
        "ARI",
        "ATL",
        "BAL",
        "BUF",
        "CAR",
        "CHI",
        "CIN",
        "CLE",
        "DAL",
        "DEN",
        "DET",
        "GB",
        "HOU",
        "IND",
        "JAX",
        "KC",
        "LAC",
        "LAR",
        "LV",
        "MIA",
        "MIN",
        "NE",
        "NO",
        "NYG",
        "NYJ",
        "PHI",
        "PIT",
        "SEA",
        "SF",
        "TB",
        "TEN",
        "WAS",
    }
)
ALIASES = {2018: {"OAK": "LV", "LA": "LAR"}, 2026: {"LA": "LAR"}}
ROSTER_COLUMNS = frozenset(
    {"season", "week", "game_type", "team", "position", "status", "status_description_abbr", "gsis_id"}
)


class RosterError(ValueError):
    """Raised when a pinned roster snapshot is missing or invalid."""


def _fail(message: str) -> Never:
    """Raise one roster validation error.

    Raises:
        RosterError: The supplied validation message.
    """
    raise RosterError(message)


def _fetch(url: str) -> bytes:
    """Download a public source artifact over HTTPS.

    Returns:
        The complete source artifact.
    """
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc != "github.com":
        _fail("Roster source URL is outside the pinned nflverse release host.")
    connection = HTTPSConnection(parsed.netloc, timeout=60)
    try:
        connection.request("GET", parsed.path, headers={"User-Agent": "nfl-manager/0.1"})
        response = connection.getresponse()
        if response.status != HTTP_OK:
            _fail(f"Roster source returned HTTP {response.status}.")
        return response.read()
    finally:
        connection.close()


def _store(root: Path, group: str, expected: str, url: str) -> Path:
    """Download and verify one content-addressed Parquet artifact.

    Returns:
        The verified local artifact path.

    """
    path = root / "raw" / group / f"{expected}.parquet"
    raw = path.read_bytes() if path.exists() else _fetch(url)
    actual = hashlib.sha256(raw).hexdigest()
    if actual != expected:
        _fail(f"Checksum mismatch for {url}: got {actual}, expected {expected}.")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".parquet.tmp")
        try:
            temporary.write_bytes(raw)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    return path


def download_roster(root: Path, season: int) -> JsonObject:
    """Download pinned player and weekly roster sources and project Week 1.

    Returns:
        A compact summary with manifest and projection paths.

    """
    if season not in ROSTER_SHA256:
        _fail(f"Unsupported roster season {season}.")
    roster_url = f"{RELEASES}/weekly_rosters/roster_weekly_{season}.parquet"
    players_url = f"{RELEASES}/players/players.parquet"
    roster = _store(root, "rosters", ROSTER_SHA256[season], roster_url)
    players = _store(root, "players", PLAYER_SHA256, players_url)
    manifest = {
        "schema_version": 1,
        "dataset": "weekly_rosters",
        "provider": "nflverse",
        "license": "CC-BY-4.0",
        "season": season,
        "week": 1,
        "game_type": "REG",
        "retrieved_at_utc": datetime.now(UTC).isoformat(),
        "roster": {"url": roster_url, "sha256": ROSTER_SHA256[season], "path": str(roster.relative_to(root))},
        "players": {"url": players_url, "sha256": PLAYER_SHA256, "path": str(players.relative_to(root))},
        "effective_at_utc": None,
        "published_at_utc": None,
    }
    directory = root / "manifests" / "rosters"
    directory.mkdir(parents=True, exist_ok=True)
    manifest_path = directory / f"{season}-{ROSTER_SHA256[season]}.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return validate_manifest(manifest_path)


def _source_path(manifest_path: Path, value: str) -> Path:
    """Resolve absolute paths and paths relative to the data root.

    Returns:
        Resolved source path.
    """
    path = Path(value)
    return path if path.is_absolute() else manifest_path.parent.parent.parent / path


def _read_manifest_object(manifest_path: Path) -> JsonObject:
    """Read one JSON object from a roster manifest.

    Returns:
        Parsed manifest object.
    """
    try:
        value = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        _fail(f"Roster manifest is not valid JSON: {manifest_path}.")
    if not isinstance(value, dict):
        _fail(f"Roster manifest must contain a JSON object: {manifest_path}.")
    return cast("JsonObject", value)


def _read_manifest(manifest_path: Path) -> tuple[int, JsonObject, JsonObject]:
    """Read manifest fields needed for source verification.

    Returns:
        Season and the two source descriptors.
    """
    manifest = _read_manifest_object(manifest_path)
    season_value = manifest.get("season")
    roster_value = manifest.get("roster")
    players_value = manifest.get("players")
    if not isinstance(season_value, (int, str)):
        _fail("Roster manifest season must be an integer.")
    if not isinstance(roster_value, dict) or not isinstance(players_value, dict):
        _fail("Roster manifest is missing the player or roster descriptor.")
    season = int(season_value)
    roster_info = cast("JsonObject", roster_value)
    players_info = cast("JsonObject", players_value)
    if season not in ROSTER_SHA256:
        _fail(f"Unsupported roster season {season}.")
    if roster_info.get("sha256") != ROSTER_SHA256[season] or players_info.get("sha256") != PLAYER_SHA256:
        _fail("Roster manifest does not reference the pinned source revisions.")
    roster_path = _source_path(manifest_path, str(roster_info.get("path", "")))
    players_path = _source_path(manifest_path, str(players_info.get("path", "")))
    for item, path in ((roster_info, roster_path), (players_info, players_path)):
        if hashlib.sha256(path.read_bytes()).hexdigest() != item.get("sha256"):
            _fail(f"Cached source checksum mismatch: {path}")
    return season, roster_info, players_info


def _parquet_columns(path: Path) -> set[str]:
    """Return column names from one Parquet source."""
    rows = duckdb.execute("DESCRIBE SELECT * FROM read_parquet(?)", [str(path)]).fetchall()
    return {str(row[0]) for row in rows}


def _query_week_one(roster_path: Path, players_path: Path, season: int) -> list[tuple[object, ...]]:
    """Join Week 1 roster rows to unique exact player IDs.

    Returns:
        Joined rows in source order.
    """
    try:
        rows = duckdb.execute(
            """
            WITH directory AS (
                SELECT gsis_id, count(*) AS matches
                FROM read_parquet(?)
                WHERE gsis_id IS NOT NULL
                GROUP BY gsis_id
            ), selected AS (
                SELECT r.file_row_number AS source_row,
                       r.season, r.week, r.game_type, r.team, r.position,
                       r.status, r.status_description_abbr, r.gsis_id,
                       d.matches
                FROM read_parquet(?, file_row_number = true) AS r
                LEFT JOIN directory AS d USING (gsis_id)
                WHERE r.season = ? AND r.week = 1 AND r.game_type = 'REG'
            )
            SELECT source_row, season, week, game_type, team,
                   position, status, status_description_abbr, gsis_id,
                   CASE WHEN matches = 1 THEN 'gsis:' || gsis_id END AS player_id,
                   CASE WHEN gsis_id IS NULL THEN 'missing'
                        WHEN matches IS NULL THEN 'unmatched'
                        WHEN matches > 1 THEN 'ambiguous'
                        ELSE 'matched' END AS identity_status
            FROM selected ORDER BY source_row
            """,
            [str(players_path), str(roster_path), season],
        ).fetchall()
    except duckdb.Error as error:
        _fail(f"Could not read roster Parquet inputs: {error}")
    return cast("list[tuple[object, ...]]", rows)


def _read_week_one(roster_path: Path, players_path: Path, season: int) -> list[tuple[object, ...]]:
    """Read Week 1 rows and preserve each Parquet source row number.

    Returns:
        Source rows in physical Parquet order.
    """
    roster_columns = _parquet_columns(roster_path)
    player_columns = _parquet_columns(players_path)
    missing_roster = ROSTER_COLUMNS - roster_columns
    if missing_roster:
        _fail(f"Roster source is missing columns: {', '.join(sorted(missing_roster))}.")
    if "gsis_id" not in player_columns:
        _fail("Player source is missing the gsis_id column.")
    return _query_week_one(roster_path, players_path, season)


def _project_rows(rows: list[tuple[object, ...]], season: int) -> tuple[list[JsonObject], JsonObject]:
    """Add franchise IDs and summarize identity, team, and status quality.

    Returns:
        Projected rows and their quality summary.
    """
    columns = [
        "source_row",
        "season",
        "week",
        "game_type",
        "team",
        "position",
        "status",
        "status_detail",
        "gsis_id",
        "player_id",
        "identity_status",
    ]
    games = [dict(zip(columns, row, strict=True)) for row in rows]
    franchise_counts: dict[str, dict[str, int]] = {}
    status_counts: dict[str, int] = {}
    unknown_codes: list[str] = []
    player_teams: dict[str, set[str]] = {}
    player_ids = [str(row["player_id"]) for row in games if row["player_id"]]
    for row in games:
        team = str(row["team"])
        code = ALIASES[season].get(team, team)
        if code not in TEAM_CODES:
            unknown_codes.append(team)
        row["franchise_id"] = code
        status = str(row["status"] or "UNKNOWN")
        status_counts[status] = status_counts.get(status, 0) + 1
        counts = franchise_counts.setdefault(code, {})
        counts[status] = counts.get(status, 0) + 1
        if row["player_id"]:
            player_teams.setdefault(str(row["player_id"]), set()).add(code)
    summary: JsonObject = {
        "rows": len(games),
        "statuses": status_counts,
        "teams": franchise_counts,
        "team_count": len(franchise_counts),
        "unknown_team_codes": sorted(set(unknown_codes)),
        "unmatched_ids": sum(row["identity_status"] == "unmatched" for row in games),
        "ambiguous_ids": sum(row["identity_status"] == "ambiguous" for row in games),
        "missing_ids": sum(row["identity_status"] == "missing" for row in games),
        "duplicate_memberships": len(player_ids) - len(set(player_ids)),
        "multi_team_players": sum(len(teams) > 1 for teams in player_teams.values()),
    }
    return games, summary


def validate_manifest(manifest_path: Path) -> JsonObject:
    """Verify pinned source bytes and emit a deterministic Week 1 projection.

    Returns:
        Paths and row-quality summaries for the regenerated projection.

    """
    season, roster_info, players_info = _read_manifest(manifest_path)
    root = manifest_path.parent.parent.parent
    roster_path = _source_path(manifest_path, str(roster_info["path"]))
    players_path = _source_path(manifest_path, str(players_info["path"]))
    games, summary = _project_rows(_read_week_one(roster_path, players_path, season), season)
    output = {
        "schema_version": 1,
        "season": season,
        "week": 1,
        "game_type": "REG",
        "roster_sha256": roster_info["sha256"],
        "players_sha256": players_info["sha256"],
        "effective_at_utc": None,
        "published_at_utc": None,
        "summary": summary,
        "rows": games,
    }
    output_path = root / "derived" / "rosters" / str(season) / f"{roster_info['sha256']}.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"manifest": str(manifest_path), "projection": str(output_path), **summary}
