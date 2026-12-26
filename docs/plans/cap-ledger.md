# Reconcile one 2026 club ledger

The [bonus ledger](../app/cap-ledger.md) already handles ordinary trade
acceleration. Its cutoff checks trade effectiveness only. Add a read-only
Seattle report using the [opening evidence](../research/club-cap.md).
Start with explicit regular season charges in local JSON. Defer offseason
ranking, special releases and 2018 rules.

1. Record club, league year, phase, cutoff and source revision. Require
   effective and publication times for charges, trades and adjustments.
   Filter both times before choosing the latest effective revision of each
   obligation. Quarantine unknown times and conflicting revisions.
2. Keep signed integer USD by liable club, player, component, obligation
   and triggering event. Retain the winning revision and source locator.
   A correction replaces its predecessor. A new bonus has its own ID.
   Preserve former-player charges. Keep cash and published totals separate.
3. Sum known components by category. Report missing amounts, disputed
   owners and uncovered categories with counts and reasons. Compute the
   adjusted limit from base plus signed limit adjustments. Compare both
   limit and salary with an independent statement for the same club, year,
   phase and instant. Report each difference in USD.
4. Return null room until coverage is complete, the phase is verified,
   all conflicts are resolved and both differences are zero. Then compute
   room as adjusted limit minus counted salary. Preserve negative results.

## Acceptance

- A later publication correcting an earlier salary changes only subsequent
  reports. Shuffling or duplicating identical records leaves results unchanged.
- For synthetic Seattle data, $301,200,000 plus $2,000,000 carryover minus
  $200,000 in limit adjustments gives $303,000,000. Verified counted salary
  of $300,000,000 gives $3,000,000 room. A $1 mismatch blocks publication.
- A missing reserve amount keeps known subtotals visible. A conflicting
  owner contributes to neither club until resolved. A published total adds
  no charge. Reject the Pittsburgh projection as an opening benchmark.
- At the real Seattle cutoff, expose the provisional phase and missing
  statement. Keep room unknown while those gaps remain.
