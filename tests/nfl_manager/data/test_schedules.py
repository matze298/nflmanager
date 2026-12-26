"""Schedule snapshot behavior tests."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from pathlib import Path

from nfl_manager.data import schedules
from nfl_manager.data.schedules import (
    ScheduleError,
    download_schedules,
    fixture_projection,
    list_snapshots,
    read_snapshot,
    validate_seasons,
    write_fixtures,
)

COLUMNS = [
    "game_id",
    "season",
    "game_type",
    "week",
    "gameday",
    "weekday",
    "gametime",
    "away_team",
    "away_score",
    "home_team",
    "home_score",
    "location",
    "total",
]
TEAM_COUNT = 32
REGULAR_GAMES_2018 = 256
HTTP_TIMEOUT_SECONDS = 60
TEAMS = [f"T{index:02}" for index in range(TEAM_COUNT)]


class InterruptedTransferError(OSError):
    """Simulated failed source transfer."""


def _schedule_csv(*, regular_games_per_team: int = 16, extra_column: bool = False) -> bytes:
    """Build a balanced schedule fixture with optional retrospective fields.

    Returns:
        The schedule fixture as CSV bytes.
    """
    columns = COLUMNS + (["new_source_field"] if extra_column else [])
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=columns)
    writer.writeheader()
    for week in range(regular_games_per_team):
        for pair in range(TEAM_COUNT // 2):
            away = TEAMS[(pair * 2 + week) % len(TEAMS)]
            home = TEAMS[(pair * 2 + week + 1) % len(TEAMS)]
            values = {
                "game_id": f"2018_{week + 1:02}_{away}_{home}",
                "season": "2018",
                "game_type": "REG",
                "week": str(week + 1),
                "gameday": f"2018-09-{week + 1:02}",
                "weekday": "Sunday",
                "gametime": "13:00",
                "away_team": away,
                "away_score": "17",
                "home_team": home,
                "home_score": "20",
                "location": "Home",
                "total": "37",
            }
            if extra_column:
                values["new_source_field"] = "accepted"
            writer.writerow(values)
    return output.getvalue().encode()


def _fetcher(raw: bytes, headers: Mapping[str, str] | None = None) -> Callable[[str], tuple[bytes, Mapping[str, str]]]:
    """Return a deterministic fetcher for fixed bytes."""
    response_headers: Mapping[str, str] = {} if headers is None else headers

    def fetch(_url: str) -> tuple[bytes, Mapping[str, str]]:
        return raw, response_headers

    return fetch


def test_download_stores_content_addressed_snapshot_and_manifest(
    tmp_path: Path,
) -> None:
    """The snapshot retains the exact source bytes and provenance."""
    raw = _schedule_csv()
    # GIVEN a valid schedule source
    snapshot = download_schedules(
        tmp_path,
        fetcher=_fetcher(raw, {"ETag": '"revision-1"'}),
        retrieved_at=datetime(2026, 12, 26, tzinfo=UTC),
    )
    # WHEN inspecting the snapshot
    manifest = json.loads(snapshot.manifest_path.read_text())
    # THEN its name, checksum, revision and byte count describe the saved bytes
    assert snapshot.raw_path.name == f"{hashlib.sha256(raw).hexdigest()}.csv"
    assert snapshot.raw_path.read_bytes() == raw
    assert manifest["provider_revision"] == '"revision-1"'
    assert manifest["byte_count"] == len(raw)
    assert manifest["license"] == "CC-BY-4.0"


def test_repeated_download_preserves_first_retrieval_manifest(tmp_path: Path) -> None:
    """Identical input reuses the same immutable snapshot and manifest."""
    # GIVEN two downloads return identical bytes
    raw = _schedule_csv()
    first_time = datetime(2026, 12, 26, tzinfo=UTC)
    # WHEN both downloads are stored
    first = download_schedules(tmp_path, fetcher=_fetcher(raw), retrieved_at=first_time)
    second = download_schedules(
        tmp_path,
        fetcher=_fetcher(raw, {"ETag": '"revision-2"'}),
        retrieved_at=datetime(2026, 12, 27, tzinfo=UTC),
    )
    # THEN the original content and retrieval metadata remain pinned
    assert second.sha256 == first.sha256
    assert second.manifest_path.read_bytes() == first.manifest_path.read_bytes()
    assert json.loads(second.manifest_path.read_text())["retrieved_at_utc"] == first_time.isoformat()


def test_changed_upstream_data_adds_snapshot_and_keeps_old_one(tmp_path: Path) -> None:
    """A changed source revision gets a new immutable content path."""
    # GIVEN a source whose bytes change and gain a column
    first = download_schedules(tmp_path, fetcher=_fetcher(_schedule_csv()))
    second_bytes = _schedule_csv(extra_column=True)
    # WHEN the changed source is downloaded
    second = download_schedules(tmp_path, fetcher=_fetcher(second_bytes))
    # THEN both versions remain available and the new schema is recorded
    assert first.sha256 != second.sha256
    assert first.raw_path.exists()
    assert second.raw_path.read_bytes() == second_bytes
    assert second.manifest["columns"] == [*COLUMNS, "new_source_field"]


def test_failed_fetch_does_not_publish_snapshot(tmp_path: Path) -> None:
    """A failed transfer leaves no partial raw file or manifest."""

    def fail(_url: str) -> tuple[bytes, Mapping[str, str]]:
        raise InterruptedTransferError

    # GIVEN a transport that fails before returning bytes
    # WHEN a download is attempted
    with pytest.raises(InterruptedTransferError):
        download_schedules(tmp_path, fetcher=fail)
    # THEN no snapshot files are published
    assert not list(tmp_path.rglob("*.csv"))
    assert not list(tmp_path.rglob("*.json"))


def test_invalid_schema_is_rejected_before_publication(tmp_path: Path) -> None:
    """Required columns are checked before a source is stored."""
    # GIVEN a source with no schedule columns
    raw = b"game_id,season\n2018_01_A_B,2018\n"
    # WHEN it is downloaded
    with pytest.raises(ScheduleError, match="missing required columns"):
        download_schedules(tmp_path, fetcher=_fetcher(raw))
    # THEN validation rejects it before publishing raw bytes
    assert not list(tmp_path.rglob("*.csv"))


def test_corrupt_pinned_bytes_fail_offline_read(tmp_path: Path) -> None:
    """A cached object is checked against its content digest."""
    # GIVEN a pinned snapshot is changed after download
    snapshot = download_schedules(tmp_path, fetcher=_fetcher(_schedule_csv()))
    snapshot.raw_path.write_bytes(b"corrupt")
    # WHEN it is read offline
    with pytest.raises(ScheduleError, match="checksum mismatch"):
        read_snapshot(tmp_path, snapshot.sha256)
    # THEN its bytes cannot be mistaken for the original object


def test_fixtures_exclude_scores_and_non_regular_postseason_games(
    tmp_path: Path,
) -> None:
    """The opening fixture projection contains regular-season fields only."""
    # GIVEN historical rows include scores and a playoff pairing
    raw_text = _schedule_csv().decode()
    playoff_fields = {
        "game_id": "2018_POST_01",
        "season": "2018",
        "game_type": "POST",
        "week": "Wildcard",
        "gameday": "2019-01-05",
        "weekday": "Saturday",
        "gametime": "16:30",
        "away_team": "T00",
        "away_score": "10",
        "home_team": "T01",
        "home_score": "20",
        "location": "Home",
        "total": "30",
    }
    playoff_row = io.StringIO(newline="")
    csv.DictWriter(playoff_row, fieldnames=COLUMNS).writerow(playoff_fields)
    raw = (raw_text + playoff_row.getvalue()).encode()
    snapshot = download_schedules(tmp_path, fetcher=_fetcher(raw))
    _, rows = read_snapshot(tmp_path, snapshot.sha256)
    # WHEN the opening fixture projection is generated
    projection = fixture_projection(rows, 2018)
    path = write_fixtures(tmp_path, snapshot.sha256, 2018, rows)
    payload = json.loads(path.read_text())
    # THEN score and future playoff fields are absent
    assert len(projection) == REGULAR_GAMES_2018
    assert "away_score" not in projection[0]
    assert "home_score" not in projection[0]
    assert payload["source_sha256"] == snapshot.sha256
    assert payload["games"] == projection


@pytest.mark.parametrize(("season", "games_per_team", "games"), [(2018, 16, 256), (2026, 17, 272)])
def test_season_validation_checks_known_regular_season_sizes(season: int, games_per_team: int, games: int) -> None:
    """The known historical and current season formats have balanced counts."""
    # GIVEN the expected schedule format for a selected season
    rows = [
        {
            "game_id": f"{season}_{week + 1}_{pair}",
            "season": str(season),
            "game_type": "REG",
            "away_team": TEAMS[pair * 2],
            "home_team": TEAMS[pair * 2 + 1],
        }
        for week in range(games_per_team)
        for pair in range(TEAM_COUNT // 2)
    ]
    # WHEN schedule counts are validated
    summary = validate_seasons(rows, [season])[0]
    # THEN every club has the season's expected game count
    assert summary["regular_season_games"] == games
    assert summary["regular_season_teams"] == TEAM_COUNT
    assert summary["regular_season_games_per_team"] == dict.fromkeys(TEAMS, games_per_team)


def test_status_marks_corrupt_snapshot(tmp_path: Path) -> None:
    """Status reports a damaged cache object instead of hiding it."""
    # GIVEN a raw cache object is modified
    snapshot = download_schedules(tmp_path, fetcher=_fetcher(_schedule_csv()))
    snapshot.raw_path.write_bytes(b"damaged")
    # WHEN status scans local snapshots
    manifests = list_snapshots(tmp_path)
    # THEN it reports the damaged object
    assert manifests[0]["raw_integrity"] == "corrupt"


def test_invalid_season_count_is_rejected() -> None:
    """Known league schedule sizes fail when source records are incomplete."""
    # GIVEN an incomplete 2018 schedule
    rows = [
        {
            "game_id": "2018_01",
            "season": "2018",
            "game_type": "REG",
            "away_team": "A",
            "home_team": "B",
        }
    ]
    # WHEN it is checked against the known schedule size
    # WHEN it is checked against the known schedule size
    # THEN validation reports the expected count
    with pytest.raises(ScheduleError, match="expected 256"):
        validate_seasons(rows, [2018])


def test_corrupt_manifest_is_reported_by_status(tmp_path: Path) -> None:
    """A damaged manifest produces a useful error and remains visible in status."""
    # GIVEN a manifest is damaged after download
    snapshot = download_schedules(tmp_path, fetcher=_fetcher(_schedule_csv()))
    snapshot.manifest_path.write_text("[]", encoding="utf-8")
    # WHEN the snapshot is read and status is queried
    with pytest.raises(ScheduleError, match="manifest is corrupt"):
        read_snapshot(tmp_path, snapshot.sha256)
    status = list_snapshots(tmp_path)
    # THEN the damaged manifest stays visible in status
    assert status[0]["manifest_integrity"] == "corrupt"
    assert status[0]["raw_integrity"] == "unknown"


def test_download_uses_https_source_and_records_response_headers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The public downloader records metadata from its HTTPS response."""

    class FakeResponse:
        status = 200

        @staticmethod
        def read() -> bytes:
            return (
                b"game_id,season,game_type,week,gameday,weekday,gametime,away_team,home_team,location\n"
                b"2017_01_A_B,2017,REG,1,2017-09-10,Sunday,13:00,A,B,Home\n"
            )

        @staticmethod
        def getheaders() -> list[tuple[str, str]]:
            return [("ETag", '"source-1"')]

    class FakeConnection:
        def __init__(self) -> None:
            self.closed = False
            self.requested_host = ""
            self.requested_path = ""

        def request(self, method: str, path: str, *, headers: Mapping[str, str]) -> None:
            assert method == "GET"
            assert headers["User-Agent"] == "nfl-manager/0.1"
            self.requested_path = path

        @staticmethod
        def getresponse() -> FakeResponse:
            return FakeResponse()

        def close(self) -> None:
            self.closed = True

    connection = FakeConnection()

    def fake_connection(host: str, *, timeout: int) -> FakeConnection:
        assert host == "raw.githubusercontent.com"
        assert timeout == HTTP_TIMEOUT_SECONDS
        return connection

    monkeypatch.setattr(schedules, "HTTPSConnection", fake_connection)
    # GIVEN a stub HTTPS response from the public schedule host
    # WHEN the public downloader retrieves it
    snapshot = download_schedules(tmp_path)
    # THEN it stores the response bytes and ETag in the manifest
    assert snapshot.manifest["provider_revision"] == '"source-1"'
    assert snapshot.raw_path.exists()
    assert connection.requested_path == "/nflverse/nfldata/master/data/games.csv"
    assert connection.closed


def test_downloader_rejects_non_https_sources(tmp_path: Path) -> None:
    """The downloader rejects a non-HTTPS schedule URL before connecting."""
    # GIVEN a URL with an untrusted scheme
    # WHEN the public downloader validates its source
    # THEN it fails before opening a connection
    with pytest.raises(ScheduleError, match="HTTPS host"):
        download_schedules(
            tmp_path,
            url="http://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv",
        )
