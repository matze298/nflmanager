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

## Implemented validation before importing Seattle

The comparison now checks club, year, phase and exact effective UTC instant.
It also checks that the statement was published by the cutoff. The report
requires dated phase evidence marked verified before it can publish room.

Tests reject a Pittsburgh statement, a Seattle statement one second early
and a provisional phase. The [partial Seattle input](../app/club-cap.md)
preserves unknown timestamps, missing amounts and coverage gaps.
