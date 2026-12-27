# Quarterback passing forecast

`nflmanager data qb-forecast` reads a local nflverse weekly player stats
Parquet file, checks its QB rows and writes a JSON report. It groups traded
players across teams by player and season, then computes passing ANY/A as

```text
(passing yards + 20 × touchdowns − 45 × interceptions + sack yards lost)
/ (attempts + sacks suffered)
```

In nflverse, `sack_yards_lost` is signed and negative. Keep its source sign
when adding it to net passing yards. Passing yards can also be negative in
individual rows. Attempts, sacks, touchdowns and interceptions must be
nonnegative.

Rows with no attempts or sacks have no efficiency value. Missing counts,
negative counts, absent required fields, missing player IDs and duplicate
season/week/player/team keys fail the audit. The report records the source
SHA-256, observed seasons, row counts, tuning scores, forecasts and separate
2018–2023 diagnostic and 2024–2025 final MAE.

The league mean, previous individual ANY/A and workload-weighted forecast are
compared. The weight `k` comes from `{25, 100, 250, 500}`. It minimizes
2005–2017 rolling forecast MAE, with smaller `k` winning ties. Each historical
forecast uses only data available before its target season. Players who do not
record a target season attempt or sack have no target efficiency and are
reported separately.

```console
uv run nflmanager data qb-forecast --source data/raw/stats_player_reg.parquet --output data/derived/qb/forecast.json
```

The command reads local Parquet only. It does not download the file. The
current implementation uses historical season statistics and does not model
injuries, age, scheme, play selection, ability or development. See the
[research](../research/qb-passing.md) and [forecast plan](../plans/qb-passing.md).
