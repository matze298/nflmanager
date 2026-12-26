# Schedule data

The CLI downloads the public nflverse schedule CSV, validates required columns
and game IDs, and stores each byte revision under its SHA-256 digest. It writes
a JSON manifest with retrieval time, source URL, response revision when present,
license, checksum, byte count and source columns.

Run commands from the repository root.

```console
uv run nflmanager data download --seasons 2018 --seasons 2026
uv run nflmanager data status
uv run nflmanager data validate --snapshot <sha256> --seasons 2018 --seasons 2026
```

Raw snapshots live under data/raw/schedules. Manifests live under
data/manifests/schedules. Deterministic regular-season fixture projections live
under data/derived/schedules/<season>/<sha256>.json. Projections exclude scores
and postseason pairings. Each one records its source digest.

Validation checks duplicate IDs, required values, selected-season presence and
known schedule sizes. It expects 256 regular games with 16 per team in 2018 and
272 regular games with 17 per team in 2026. Other seasons get structural counts
without a hard-coded size.

The source does not prove when each schedule field was published. Current game
times can include later changes. A snapshot is reproducible after retrieval, but
it is not evidence of the original preseason fixture list.


## Weekly rosters

Week 1 observations include every source status. The projection preserves raw
team and status codes, maps season aliases to a franchise ID, and resolves
players only by exact GSIS ID. Missing and ambiguous matches stay visible.

```console
uv run nflmanager data rosters download --season 2026
uv run nflmanager data rosters validate --manifest data/manifests/rosters/<manifest>.json
```

The importer verifies pinned source checksums before projection. It records
effective and publication timestamps as unknown because these files do not
provide per-row dates. Week 1 data is an observation file, not proof of an
opening-day roster.

The importer stores player and weekly roster Parquet inputs by digest under
data/raw/players and data/raw/rosters. Its manifest records both source URLs
and checksums. The JSON projection retains the source row index and original
GSIS ID, and adds a stable `gsis:<id>` identity only for unique exact matches.
It reports unmatched, missing, ambiguous, duplicate membership, multi-team,
unknown team code and per-team status counts. Raiders OAK/LV and Rams LA/LAR
map to stable franchise codes; Chargers LAC remain separate.

These release files do not provide row-level effective or publication dates.
The timestamps stay null, so these Week 1 observations cannot by themselves
establish an opening roster or strict historical information set.


## Dated roster evidence

The timeline command replays a local JSON evidence file through an explicit
cutoff. Records require stable event IDs, list IDs, effective and publication
timestamps, source evidence, and a resolved player ID for changes. A baseline
must declare whether it is complete. Untimed or late evidence is excluded and
reported. Changes without a baseline remain gaps.

```console
uv run nflmanager data timeline --evidence data/evidence/seattle-2026.json --cutoff 2026-09-09T04:00:00Z
```

Record fields use `kind: baseline` with `players`, or a change `action`
of `add`, `sign`, `claim`, `activate`, `remove`, `waive`, `release`,
or `place_ir`. Dates with uncertainty can use `*_latest_utc`. The latest
possible instant must be at or before the cutoff.
