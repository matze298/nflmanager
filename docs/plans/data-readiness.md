# Data readiness

This matrix separates data needed to try a first playable slice from evidence
needed to claim realistic historical results. It summarizes status; linked
research and plans own the detailed evidence. The game simulation and manager
interface are not implemented yet ([current CLI](../app/cli.md)).

| Area | First playable slice | Historical realism | Evidence and next step |
| --- | --- | --- | --- |
| Schedule and rules | Ready for 2018 and 2026 schedules. | Partial: season-specific rule coverage still needs validation. | [Schedule data](../app/schedule-data.md); validate rule changes before replay. |
| Opening rosters and moves | Partial: use an explicit baseline and label date gaps. | Blocked: no complete dated opening baseline and transaction history. | [Roster research](../research/rosters.md), [timeline plan](timeline.md); establish continuous membership by list. |
| Contracts and cap | Estimates are usable if marked as estimates. | Blocked: no dated Seattle opening comparison or complete charge-category coverage. | [Cap research](../research/club-cap.md), [cap plan](cap-ledger.md); keep room unknown until evidence reconciles. |
| Player performance | Partial: QB passing baseline is available. | Partial: reconcile team totals, check errors by year, and add other positions. | [QB research](../research/qb-passing.md), [forecast plan](qb-passing.md). |
| Availability and development | Missing values can be explicit for an initial slice. | Not validated: injury coverage and progression or decline models need historical checks. | [NFL data coverage](../research/nfl-data.md); measure source coverage before fitting. |
| Play outcomes and calls | Partial: a one-snap rush/dropback sampler and basic transitions are available. | Partial: full-play gain distributions score better than call-only baselines on 2018-2026 with paired game-level uncertainty; independent label audit remains. | [Snap guide](../app/play-snap.md), [evaluation](../research/play-snap-model.md), [headless-game plan](headless-game.md); audit a gamebook sample, then advance to drives. |
| Source terms and provenance | Track provider, revision and uncertainty for every input. | Required before sharing a data package or making reproducible claims. | [NFL data coverage](../research/nfl-data.md); keep raw data out of Git and verify redistribution terms. |

Prototype estimates do not count as historical validation. Promote a row only
when its linked evidence or acceptance check changes; do not copy source
details into this matrix.
