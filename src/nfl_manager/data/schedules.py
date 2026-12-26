"""Download, validate, and project immutable NFL schedule snapshots."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from http.client import HTTPSConnection
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from pathlib import Path

SCHEDULES_URL = "https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
PROVIDER = "nflverse/nfldata"
LICENSE = "CC-BY-4.0"
HTTP_OK = 200
SHA256_HEX_LENGTH = hashlib.sha256().digest_size * 2
NFL_TEAM_COUNT = 32
REQUIRED_COLUMNS = frozenset(
    {
        "game_id",
        "season",
        "game_type",
        "week",
        "gameday",
        "weekday",
        "gametime",
        "away_team",
        "home_team",
        "location",
    }
)
FIXTURE_COLUMNS = (
    "game_id",
    "season",
    "game_type",
    "week",
    "gameday",
    "weekday",
    "gametime",
    "away_team",
    "home_team",
    "location",
)
type Fetcher = Callable[[str], tuple[bytes, Mapping[str, str]]]


class ScheduleError(ValueError):
    """Raised when a schedule snapshot is missing or invalid."""


@dataclass(frozen=True)
class Snapshot:
    """A downloaded schedule source revision."""

    sha256: str
    raw_path: Path
    manifest_path: Path
    manifest: Mapping[str, object]


def _fetch(url: str) -> tuple[bytes, Mapping[str, str]]:
    """Fetch a complete URL over HTTPS.

    Returns:
        The complete response bytes and response headers.

    Raises:
        ScheduleError: The URL or response is invalid.
    """
    parsed_url = urlsplit(url)
    if parsed_url.scheme != "https" or parsed_url.netloc != "raw.githubusercontent.com":
        message = "Schedule source must use the nflverse HTTPS host."
        raise ScheduleError(message)

    connection = HTTPSConnection(parsed_url.netloc, timeout=60)
    try:
        connection.request("GET", parsed_url.path, headers={"User-Agent": "nfl-manager/0.1"})
        response = connection.getresponse()
        if response.status != HTTP_OK:
            message = f"Schedule source returned HTTP {response.status}."
            raise ScheduleError(message)
        return response.read(), dict(response.getheaders())
    finally:
        connection.close()


def _parse_csv(raw: bytes) -> list[dict[str, str]]:
    """Parse and validate the source CSV without dropping its raw representation.

    Returns:
        Validated source rows.

    Raises:
        ScheduleError: The response cannot be parsed or validated.
    """
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        message = "Schedule source is not valid UTF-8."
        raise ScheduleError(message) from error

    reader = csv.DictReader(io.StringIO(text, newline=""))
    fieldnames = reader.fieldnames or []
    if len(fieldnames) != len(set(fieldnames)):
        message = "Schedule source has duplicate column names."
        raise ScheduleError(message)
    missing = REQUIRED_COLUMNS - set(fieldnames)
    if missing:
        message = f"Schedule source is missing required columns: {', '.join(sorted(missing))}."
        raise ScheduleError(message)

    rows: list[dict[str, str]] = []
    for source_row in reader:
        if None in source_row:
            message = "Schedule source contains rows with more fields than the header."
            raise ScheduleError(message)
        clean_row: dict[str, str] = {}
        for column in fieldnames:
            value: str | None = source_row.get(column)
            clean_row[column] = "" if value is None else value
        rows.append(clean_row)
    if not rows:
        message = "Schedule source contains no games."
        raise ScheduleError(message)
    _validate_rows(rows)
    return rows


def _validate_rows(rows: list[dict[str, str]]) -> None:
    """Check game identifiers, season values, and participating teams.

    Raises:
        ScheduleError: A row has invalid values or a duplicate game ID.
    """
    seen_game_ids: set[str] = set()
    for line_number, row in enumerate(rows, start=2):
        game_id = (row.get("game_id") or "").strip()
        if not game_id:
            message = f"Row {line_number} has no game_id."
            raise ScheduleError(message)
        if game_id in seen_game_ids:
            message = f"Duplicate game_id {game_id!r}."
            raise ScheduleError(message)
        seen_game_ids.add(game_id)

        try:
            int(row["season"])
        except (KeyError, TypeError, ValueError) as error:
            message = f"Row {line_number} has an invalid season."
            raise ScheduleError(message) from error
        for column in ("game_type", "away_team", "home_team"):
            if not (row.get(column) or "").strip():
                message = f"Row {line_number} has no {column}."
                raise ScheduleError(message)
        if row.get(None) is not None:
            message = f"Row {line_number} has more fields than the header."
            raise ScheduleError(message)
        if row["away_team"] == row["home_team"]:
            message = f"Row {line_number} has the same home and away team."
            raise ScheduleError(message)


def download_schedules(
    root: Path,
    *,
    url: str = SCHEDULES_URL,
    fetcher: Fetcher = _fetch,
    retrieved_at: datetime | None = None,
) -> Snapshot:
    """Download and store one immutable schedule source snapshot.

    Args:
        root: Data directory root, usually data.
        url: Public schedule source URL.
        fetcher: Transport that returns source bytes and response headers.
        retrieved_at: UTC retrieval time, injectable for deterministic tests.

    Returns:
        The snapshot digest, raw path, and manifest path.

    Raises:
        ScheduleError: The response cannot be parsed or validated.
    """
    raw, headers = fetcher(url)
    rows = _parse_csv(raw)
    digest = hashlib.sha256(raw).hexdigest()

    raw_dir = root / "raw" / "schedules"
    manifest_dir = root / "manifests" / "schedules"
    raw_path = raw_dir / f"{digest}.csv"
    manifest_path = manifest_dir / f"{digest}.json"

    timestamp = retrieved_at or datetime.now(UTC)
    if timestamp.tzinfo is None:
        message = "retrieved_at must include a timezone."
        raise ScheduleError(message)
    raw_dir.mkdir(parents=True, exist_ok=True)
    manifest_dir.mkdir(parents=True, exist_ok=True)
    if raw_path.exists() and hashlib.sha256(raw_path.read_bytes()).hexdigest() != digest:
        message = f"Existing snapshot file is corrupt: {raw_path}."
        raise ScheduleError(message)
    if not raw_path.exists():
        temporary = raw_path.with_suffix(".csv.tmp")
        try:
            temporary.write_bytes(raw)
            temporary.replace(raw_path)
        finally:
            temporary.unlink(missing_ok=True)

    if not manifest_path.exists():
        manifest = {
            "schema_version": 1,
            "dataset": "schedules",
            "provider": PROVIDER,
            "source_url": url,
            "license": LICENSE,
            "retrieved_at_utc": timestamp.astimezone(UTC).isoformat(),
            "provider_revision": headers.get("ETag") or headers.get("Last-Modified"),
            "byte_count": len(raw),
            "sha256": digest,
            "row_count": len(rows),
            "columns": list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))).fieldnames or []),
            "publication_time_evidence": "not provided by this source",
        }
        temporary = manifest_path.with_suffix(".json.tmp")
        try:
            temporary.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            temporary.replace(manifest_path)
        finally:
            temporary.unlink(missing_ok=True)

    return read_snapshot(root, digest)[0]


def read_snapshot(root: Path, digest: str) -> tuple[Snapshot, list[dict[str, str]]]:
    """Read and revalidate a previously downloaded snapshot without network access.

    Returns:
        The validated snapshot and parsed source rows.

    Raises:
        ScheduleError: The digest, source bytes or manifest is invalid or missing.
    """
    if len(digest) != SHA256_HEX_LENGTH or any(character not in "0123456789abcdef" for character in digest):
        message = "Snapshot must be a lowercase SHA-256 digest."
        raise ScheduleError(message)
    raw_path = root / "raw" / "schedules" / f"{digest}.csv"
    manifest_path = root / "manifests" / "schedules" / f"{digest}.json"
    try:
        raw = raw_path.read_bytes()
        manifest_text = manifest_path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        message = f"Snapshot {digest} is not present under {root}."
        raise ScheduleError(message) from error
    try:
        manifest = json.loads(manifest_text)
    except json.JSONDecodeError as error:
        message = f"Snapshot manifest is corrupt: {manifest_path}."
        raise ScheduleError(message) from error

    if not isinstance(manifest, dict):
        message = f"Snapshot manifest is corrupt: {manifest_path}."
        raise ScheduleError(message)
    actual_digest = hashlib.sha256(raw).hexdigest()
    if actual_digest != digest:
        message = f"Snapshot checksum mismatch: expected {digest}, found {actual_digest}."
        raise ScheduleError(message)
    if manifest.get("sha256") != digest or manifest.get("byte_count") != len(raw):
        message = f"Snapshot manifest does not match {digest}."
        raise ScheduleError(message)
    return Snapshot(digest, raw_path, manifest_path, manifest), _parse_csv(raw)


def select_seasons(rows: Iterable[Mapping[str, str]], seasons: Iterable[int]) -> list[dict[str, str]]:
    """Return records for requested seasons, preserving source row order."""
    selected = set(seasons)
    return [dict(row) for row in rows if int(row["season"]) in selected]


def fixture_projection(rows: Iterable[Mapping[str, str]], season: int) -> list[dict[str, str]]:
    """Project a season schedule without final scores or other outcome fields.

    Returns:
        Regular-season fixture records for the selected season.
    """
    season_rows = select_seasons(rows, [season])
    return [{column: row[column] for column in FIXTURE_COLUMNS} for row in season_rows if row["game_type"] == "REG"]


def validate_seasons(rows: Iterable[Mapping[str, str]], seasons: Iterable[int]) -> list[dict[str, object]]:
    """Summarize schedule integrity and regular-season game counts by season.

    Returns:
        One integrity summary per selected season.

    Raises:
        ScheduleError: A season is absent or has an invalid known schedule size.
    """
    rows = list(rows)
    selected_seasons = list(dict.fromkeys(seasons))
    summaries: list[dict[str, object]] = []
    for season in selected_seasons:
        season_rows = [row for row in rows if int(row["season"]) == season]
        if not season_rows:
            message = f"No games found for season {season}."
            raise ScheduleError(message)
        regular = [row for row in season_rows if row["game_type"] == "REG"]
        team_counts = Counter(team for row in regular for team in (row["away_team"], row["home_team"]))
        summary: dict[str, object] = {
            "season": season,
            "total_games": len(season_rows),
            "regular_season_games": len(regular),
            "regular_season_teams": len(team_counts),
            "regular_season_games_per_team": dict(sorted(team_counts.items())),
        }

        expected_games = {2018: 256, 2026: 272}.get(season)
        expected_per_team = {2018: 16, 2026: 17}.get(season)
        if expected_games is not None and len(regular) != expected_games:
            message = f"Season {season} has {len(regular)} regular-season games, expected {expected_games}."
            raise ScheduleError(message)
        if expected_per_team is not None and (
            len(team_counts) != NFL_TEAM_COUNT or set(team_counts.values()) != {expected_per_team}
        ):
            message = (
                f"Season {season} does not have {NFL_TEAM_COUNT} teams with "
                f"{expected_per_team} regular-season games each."
            )
            raise ScheduleError(message)
        summaries.append(summary)
    return summaries


def write_fixtures(root: Path, snapshot_sha256: str, season: int, rows: Iterable[Mapping[str, str]]) -> Path:
    """Write a deterministic fixture projection linked to its source snapshot.

    Returns:
        Path to the generated fixture JSON.

    Raises:
        ScheduleError: The season has no regular-season fixtures.
    """
    fixtures = fixture_projection(rows, season)
    if not fixtures:
        message = f"No games found for season {season}."
        raise ScheduleError(message)
    output = root / "derived" / "schedules" / str(season) / f"{snapshot_sha256}.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "season": season,
        "source_sha256": snapshot_sha256,
        "columns": list(FIXTURE_COLUMNS),
        "games": fixtures,
    }
    output.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return output


def list_snapshots(root: Path) -> list[Mapping[str, object]]:
    """Return valid snapshot manifests sorted by retrieval time."""
    directory = root / "manifests" / "schedules"
    if not directory.exists():
        return []
    manifests = []
    for path in directory.glob("*.json"):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except OSError, json.JSONDecodeError:
            manifests.append(
                {
                    "manifest_path": str(path),
                    "manifest_integrity": "corrupt",
                    "raw_integrity": "unknown",
                }
            )
            continue
        if not isinstance(manifest, dict):
            manifests.append(
                {
                    "manifest_path": str(path),
                    "manifest_integrity": "corrupt",
                    "raw_integrity": "unknown",
                }
            )
            continue
        digest = manifest.get("sha256")
        raw_path = root / "raw" / "schedules" / f"{digest}.csv"
        if not raw_path.exists():
            integrity = "missing"
        elif hashlib.sha256(raw_path.read_bytes()).hexdigest() == digest:
            integrity = "valid"
        else:
            integrity = "corrupt"
        manifests.append({**manifest, "manifest_integrity": "valid", "raw_integrity": integrity})
    return sorted(manifests, key=lambda manifest: str(manifest.get("retrieved_at_utc", "")))
