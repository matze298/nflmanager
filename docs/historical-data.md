# Historical NFL data and the 2018 opening state

Research proposal for the [simulation architecture](architecture.md). Coverage below
comes from publisher documentation. No season files have been profiled yet. Verify
actual years, columns, permissions and missingness before promoting any source.

## First decision

Start with one question. Can we reproduce the information a GM could use at the
start of the 2018 regular season? Target midnight Eastern on September 6, immediately
after the offseason Top 51 period. This follows final cuts and the first waiver
claims in the [NFL calendar](https://www.nfl.com/news/2018-2019-national-football-league-important-dates-0ap3000000937798).
Hold out September 6 transactions with no reliable time.

Maintain two views. A strict view admits only evidence available by the cutoff.
A reconstructed view also allows documented estimates such as a Week 1 roster
corrected with dated moves. Show the difference in player counts and cap exposure
per team. Never use the reconstructed view to claim a leakage-free forecast.

Use 2011–2017 as the initial research window where coverage permits. Freeze a
baseline before evaluating 2018. Use 2018–2023 for replay diagnostics and reserve
2024–2025 for final evaluation. Check file integrity across all years without
tuning models on reserved outcomes.

## Source inventory

Prefer published [nflverse releases](https://github.com/nflverse/nflverse-data/releases)
for reproducible bulk imports. [nflreadpy](https://nflreadpy.nflverse.com/) is useful
for exploratory Polars queries. Its software license does not establish rights to
redistribute a dataset. Record provider, attribution, terms and revision per artifact.
Keep downloads local. Check individual terms before sharing derivatives, especially
FTN and participation data under CC BY-SA 4.0.

| Evidence | Intended use and limits |
| --- | --- |
| [Schedules](https://nflreadr.nflverse.com/reference/load_schedules.html) and [plays](https://nflreadr.nflverse.com/reference/load_pbp.html) | Plays from 1999. Join on game_id. Separate announced fixtures from scores, actual starters and eventual playoff pairings. Retrospective EPA and win probabilities are evaluation aids until their training windows are known. |
| [Weekly stats](https://nflreadr.nflverse.com/reference/load_player_stats.html) and [snaps](https://nflreadr.nflverse.com/reference/load_snap_counts.html) | Measure production alongside opportunity. PFR snaps start in 2012. Leave 2011 exposure unknown. Reconcile weekly totals against plays with explicit stat definitions. |
| [Players](https://nflreadr.nflverse.com/reference/load_players.html) and [weekly rosters](https://nflreadr.nflverse.com/reference/load_rosters_weekly.html) | Weekly coverage from 2002. A roster entry establishes an association for that week. Check opening membership against dated [NFL moves](https://www.nfl.com/transactions/league/signings/2018/9). |
| [Injuries](https://nflreadr.nflverse.com/reference/load_injuries.html) and [depth charts](https://nflreadr.nflverse.com/reference/load_depth_charts.html) | Weekly injury reports from 2009 measure reported availability. Verify gaps season by season. Depth charts switch from week labels to timestamps in 2025. |
| [Combine](https://nflreadr.nflverse.com/reference/load_combine.html) and [draft](https://nflreadr.nflverse.com/reference/load_draft_picks.html) | Combine from 2000, selections from 1980. Exclude eventual team, pick and career totals from prospect features. Draft records miss undrafted entrants. Track those separately from first roster appearances. |
| [Next Gen Stats](https://nflreadr.nflverse.com/reference/load_nextgen_stats.html) and [participation](https://nflreadr.nflverse.com/reference/load_participation.html) | Both start in 2016, leaving only two pre-replay seasons. Thresholds censor NGS aggregates. Participation switches from NGS to FTN in 2023, with postseason publication under FTN. |
| [FTN charting](https://nflreadr.nflverse.com/reference/load_ftn_charting.html) and [PFR advanced stats](https://nflreadr.nflverse.com/reference/load_pfr_advstats.html) | FTN begins in 2022. Use later for tactical analysis. Check PFR traded-player totals against team splits before aggregation, particularly from 2024. |

### Financial reconstruction

Start with [Over The Cap via nflverse](https://nflreadr.nflverse.com/articles/dictionary_contracts.html).
Inspect the delivered format for annual history and contract revisions. Preserve
each source row and its units. A player may sign several deals. Average annual
value, guarantees, cash paid and annual cap charges answer different questions.
Exclude later earnings, renegotiations and present-day contract status from the opener.

The [NFL league cap](https://operations.nfl.com/calendar-events/nfl-free-agency/nfl-salary-cap)
was $177.2 million in 2018. For each club, reconcile the league amount plus carryover
and signed adjustments against known obligations and independently dated cap space.
Include reserve and practice squad costs and dead money. Report unexplained dollars
only when both sides are observed. Otherwise mark the reconciliation unavailable.
Missing obligations must remain unknown. An exact opening ledger is unproven.

Use [2011 CBA Article 13](https://dickinsonlaw.psu.edu/assets/uploads/documents/NFL-CBA-2011.pdf#page=105)
for 2018 and version later rules separately. Audit [trades](https://www.nfl.com/transactions/league/trades/2018/9)
for player movement. Verify pick compensation and retained obligations independently.

## Data flow

1. **Acquire.** Store immutable source bytes by content digest under ignored
   data/raw. Record source URL, provider revision when available, retrieval time
   in UTC, license, byte count and checksum. Download to a temporary file and
   publish only after validation. A refresh appends a revision. A pinned run
   reads the original bytes offline or fails explicitly.
2. **Normalize.** Write typed Parquet by dataset and season. Use Polars for
   transformations and DuckDB for local cross-table audits when needed. Retain
   original keys and link outputs to input digests and transformation version.
   Reject missing required fields and report new optional fields.
3. **Resolve identities.** Maintain internal player IDs with dated mappings to
   GSIS, PFR, OTC and college IDs. Map pfr_player_id to the PFR namespace.
   Keep unresolved prospects and ambiguous matches in the report. Never merge
   on name alone. Map team codes by season to stable franchises across relocations.
4. **Build dated views.** Track effective time, earliest evidenced availability
   and retrieval separately. A backfilled row can describe an old event with
   newer information. Enforce availability per field or source revision. Exclude
   unknown publication times from strict features. Keep labels separate.
   [Corrections and release timing](https://nflreadr.nflverse.com/articles/nflverse_data_schedule.html)
   vary by feed. Pin the exact revisions used for every experiment.
5. **Export.** Produce a local snapshot with cutoff, mode, input manifest,
   mappings, exclusions and quality report. Only approved inputs enter the
   simulation. Do not refresh simulated rosters from later seasons.

## First implementation slice

Limit the next PR to acquiring a schedule artifact and producing a reproducible
manifest. Use a tiny synthetic fixture and a fake transport for offline tests.
No player or finance abstractions are needed yet.

- Confirm a repeat read of a pinned snapshot makes no network request.
- Exercise interrupted downloads, corrupt cache entries, schema drift and an
  upstream revision. The prior snapshot must remain reproducible.
- Smoke-test a real 2018 schedule separately. Verify 32 teams, 256 regular-season
  games, 16 per team, unique game IDs and no results in the fixture projection.
  Report whether the historical publication time is evidenced.
- Follow with play reconciliation by game, checking duplicate play keys,
  administrative rows, nullified plays and final scores. Then audit roster
  identities and contract coverage for all clubs.

Before expanding to 2011–2025, publish a coverage report with row counts, absent
partitions, unresolved joins, conflicting records and exclusions by reason. Review
which questions the evidence can support before fitting player or financial models.
