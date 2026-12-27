# Club cap ledger follow-up

The first read-only club report is implemented in [club cap report](../app/club-cap.md).
It accepts local evidence and reports room only when coverage and an independent
comparison reconcile. The [2026 Seattle opening evidence](../research/club-cap.md)
does not yet meet those conditions.

## Next steps

1. Add retained evidence ingestion and provenance checks for source bytes.
2. Expand phase rules beyond the regular-season scope supported by local
   evidence, including offseason roster ranking and June 1 release treatment.
3. Validate 2018 accounting separately before using the report across seasons.
4. Add a sourced Seattle opening ledger only after category coverage and an
   independent exact-scope statement are available.

## Acceptance

- The current synthetic fixture demonstrates timestamped revision selection,
  idempotent duplicates, missing evidence, ownership conflicts and exact
  comparison. A one-dollar difference blocks room publication.
- Keep 2026 Seattle room unknown until the evidence listed above is available.
- Do not use the Pittsburgh projection as a Seattle opening benchmark.

## Before importing Seattle

The current comparison checks year and phase but accepts an earlier
statement and ignores club. Require the statement club and effective UTC
instant to match the report exactly. Keep publication at or before cutoff.
Require explicit verification of the regular season phase before publishing
room. A matching phase label alone cannot establish the transition time.

Use identical totals with a Pittsburgh statement, a Seattle statement one
second early and a provisional phase as separate rejection cases. Each must
leave room null. Preserve the [opening gaps](../research/club-cap.md#seattle-at-2026-09-09-0400-utc)
in a partial Seattle report, including missing timestamps and unknown amounts.
