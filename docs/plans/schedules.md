# Next task — reproducible schedules

Prove that the same importer can serve a 2026 franchise and a historical replay.
Limit this change to schedules. See [source limitations](../research/nfl-data.md).

1. Fetch a published schedule into a temporary file. Validate required columns,
   then store immutable bytes under data/raw by checksum. Preserve earlier revisions.
2. Record the URL, provider, license, retrieval time in UTC, source revision when
   available, byte count and checksum. Track publication evidence separately.
3. Select a season from the pinned input. Separate fixtures from results. Flag
   later schedule changes and playoff pairings unknown at the cutoff.
4. Report missing seasons, duplicate game IDs, team counts and games per team.
   Compare against season-specific expectations.

## Acceptance checks

- Use synthetic fixtures and a fake transport to test interrupted downloads,
  corrupt files, missing columns, new optional columns and changed upstream data.
- A pinned read reproduces the same output offline or fails explicitly.
- Run separate live checks for 2026 and 2018. Verify 2018 has 32 teams, 256
  regular-season games and 16 games per team. Verify 2026 against its own fixture
  list. Report missing publication evidence and any unavailable files.
- Changing final scores must leave the opening fixture projection unchanged.
  A retrospective schedule alone cannot prove the original kickoff times.

Next, reconcile plays with scores, then audit team rosters and cap obligations.
