# Play data audit

Download all nflverse seasons from 1999 through the current season, including
the current season's latest release:

```console
uv run nflmanager data pbp-download --source-dir data/raw/pbp
```

The command validates every Parquet file before replacing its local season
file. It writes `data/raw/pbp/manifest.json` with the retrieval time, source
URL, byte count and SHA-256 for each downloaded season. The raw files and
manifest stay local and out of Git.

`nflmanager data pbp-audit` checks local nflverse play-by-play Parquet files
for required columns, duplicate game/play keys and regular-season coverage.
It counts regulation scrimmage plays that have a known game state and are not
flagged as penalties, deleted plays, spikes or kneels. Dropbacks include sacks
and scrambles. Designed runs exclude dropbacks.

```console
uv run nflmanager data pbp-audit --source-dir data/raw/pbp --output data/derived/pbp/audit.json
```

The audit records a SHA-256 per season and lists missing seasons. When weekly
player stats are present, it adjusts pass attempts for sacks and two-point
plays, rush attempts for two-point runs, and rushing yards for laterals before
comparing them with weekly totals. It records both source fields and adjusted
differences. Aggregate agreement does not establish that every play label is
correct.
See the [research record](../research/play-outcomes.md).
