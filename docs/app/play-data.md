# Play data audit

`nflmanager data pbp-audit` checks local nflverse play-by-play Parquet files
for required columns, duplicate game/play keys and regular-season coverage.
It counts regulation scrimmage plays that have a known game state and are not
flagged as penalties, deleted plays, spikes or kneels. Dropbacks include sacks
and scrambles. Designed runs exclude dropbacks.

```console
uv run nflmanager data pbp-audit --source-dir data/raw/pbp --output data/derived/pbp/audit.json
```

The audit records a SHA-256 per season and lists missing seasons. When weekly
player stats are present, it reports raw totals and differences for selected
statistics. The pass-attempt flag has a different definition from official
attempts, so do not read that difference as an error count. The audit does not
establish that every play label is correct or reconcile play-level exceptions.
See the [research record](../research/play-outcomes.md).
