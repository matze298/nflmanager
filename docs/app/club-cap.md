# Dated club cap report

`nflmanager data cap-report` replays local club accounting evidence at a UTC
cutoff. It reports signed integer USD totals by category and publishes
`room_usd` only when category coverage is complete and both totals match a
dated independent statement for the same phase. Otherwise `room_usd` is null.

Each event is one revision of a cap obligation:

```json
{
  "event_id": "player-1-base-2026-v1",
  "obligation_id": "player-1-base-2026",
  "league_year": 2026,
  "club": "SEA",
  "player_id": "gsis:00-0031234",
  "component": "base_salary",
  "category": "active_inactive",
  "side": "salary",
  "amount_usd": 1200000,
  "effective_at_utc": "2026-09-09T04:00:00Z",
  "published_at_utc": "2026-09-08T20:00:00-04:00",
  "source_url": "https://example.test/source"
}
```

`side` is `limit` or `salary`. Limit events include the league limit,
carryover and adjustments; salary events include player charges, including
former players. Amounts may be negative for adjustments. Revisions share an
`obligation_id` and use a new `event_id`. At a cutoff, both the effective and
publication times must be at or before that cutoff. The latest eligible
effective revision wins. Equal-time conflicting revisions are unresolved and
are excluded from totals. Identical duplicate event IDs are ignored.

The document also contains `club`, `league_year`, `phase`, dated `phase_evidence`,
category `coverage` records and an independent `comparison` with `club`,
`league_year`, `effective_at_utc`, `published_at_utc` and `phase`. The comparison
must be effective exactly at the report cutoff. Phase evidence must verify the
phase by that cutoff.
The comparison also supplies `adjusted_limit_usd`, `counted_salary_usd` and
`source_url`. Every required
category must have a dated coverage record. A missing event amount is retained
as an unresolved reason. Coverage or comparison evidence after the cutoff is
not used.

```console
uv run nflmanager data cap-report --evidence data/evidence/club-cap.json --cutoff 2026-09-09T04:00:00Z
```

The report is an evidence reconciliation, not a projection. The current
2026 Seattle opening evidence lacks a verified independent statement and
complete category coverage, so its room remains unknown. See the [research
record](../research/club-cap.md) and [implementation plan](../plans/cap-ledger.md).
The [partial Seattle input](../../examples/club-cap/seattle-2026-opening.json)
keeps unknown publication times and the missing comparison explicit.
