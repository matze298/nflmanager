# Next task — player identity and weekly rosters

Import 2026 first and use 2018 as a regression case. The [audit](../research/rosters.md)
defines the reference counts. This slice produces weekly observations only.

1. Extend the Typer CLI with `nflmanager data rosters download --season 2026`
   and `nflmanager data rosters validate --manifest PATH`. Reuse the schedule
   snapshot conventions. Pin both Parquet digests in one manifest. Verify bytes
   on offline reads and record provider, URL, terms, retrieval time and revision.
2. Select regular Week 1. Keep one observation per source row, including cuts.
   Record source digest and row index, season, week, raw team, raw status,
   status detail, position, original GSIS ID and nullable resolved IDs.
3. Use a stable internal player ID with a unique external key (provider, ID).
   Match real players by exact GSIS string. Preserve leading zeros. Leave
   missing or conflicting matches unresolved. Never merge by name. Fictional
   players can later exist without external IDs.
4. Map (provider, season, team code) to a stable franchise. Use one Raiders ID
   for OAK in 2018 and LV in 2026. Keep LA and LAC separate. Reconcile all 32
   codes against the pinned schedule for that season. Report unknown aliases.
5. Emit deterministic JSON counts by team and status, unmatched and ambiguous
   rows, duplicate memberships and players associated with multiple teams.
   Keep effective time and earliest verified publication time nullable.
   Exclude undated observations from strict opening snapshots.

## Acceptance

- Reproduce the audit counts on matching digests. Report differences on newer
  revisions. Never hard-code active counts as roster limits.
- Cover conflicting IDs, missing IDs, relocation, unknown codes, corrupt bytes,
  offline replay and exclusion of late evidence with small synthetic fixtures.
- Document commands and limitations in docs/app. Keep real data local.

Next, reconcile dated transactions and roster lists. Build the cap ledger in
a separate PR after resolving annual charge ownership and timing.
