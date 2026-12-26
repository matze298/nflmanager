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
