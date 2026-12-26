# Reconstruct dated roster membership

Start with Seattle in 2026. Replay a small set of manually sourced records
from the [opening evidence](../research/opening.md), then repeat for 2018.
Use the [weekly importer](../app/schedule-data.md) for comparison only.

1. Accept a local JSON file with scoped baseline lists and changes. Record
   source URL, revision digest, locator, retrieval time, publication time,
   effective time, time precision, club, list, action and stable event ID.
   Retain the source name and verified GSIS mapping with its evidence.
   Queue unresolved identities for review.
2. Require both effective and publication times at or before the cutoff.
   Use the latest possible instant for bounded dates. Quarantine missing
   times, ambiguous ordering and conflicting evidence with reason codes.
   Retrieval time alone cannot establish earlier publication.
3. Start each list at its latest eligible complete baseline. Replay subsequent
   changes by effective time, using documented order for ties. Apply linked
   moves together. Deduplicate repeated evidence by event ID. Preserve
   waivers pending outcome. Track elevations separately from permanent moves.
4. Emit deterministic JSON with last known membership, supporting event IDs,
   excluded evidence and gaps per list. Without a baseline, report individual
   events only. Require continuous coverage before marking a list complete.

## Acceptance

- At the 2026 cutoff, exclude the September 9 announcement. After both times
  are established, Finley's signing leaves the practice squad and the two
  elevations preserve underlying membership.
- In 2018, apply the September 3 claim and reserve move. Exclude the later
  activation. Verify equal headcounts can yield different player sets.
- Replay shuffled and duplicated records identically. Flag a same-day move
  without a time, a late report of an earlier move and a name-only match.
- Compare by player and list against weekly observations. Report differences
  without changing the reconstructed state.

Before using live downloads, fix the weekly fetcher's handling of GitHub
release redirects and verify both audited seasons from an empty cache.
