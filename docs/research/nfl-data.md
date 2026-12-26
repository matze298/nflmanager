# NFL data coverage and limits

Publisher documentation supports a historical replay. The first schedule importer
uses the public nflverse CSV. Exact opening rosters and cap balances remain
unverified for both 2018 and 2026. We have not profiled all season files. The [evaluation design](../plans/architecture.md) distinguishes
forecast inputs from estimates.

## First schedule snapshot check

On 2026-12-26, the public [nflverse schedule CSV](https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv)
was downloaded and parsed with SHA-256
`16f793eb4aa8b251dd50bb451ac44e5a5150e09ebdef6a11f00c31cfd817a94b`.
It contains 256 regular-season games for 2018 and 272 for 2026, with 32 teams
playing 16 and 17 games per team, respectively. This confirms file structure and
season counts. The current snapshot does not establish when its fixture fields
were first published.

## What was known on opening day?

For 2026, look for dated roster cuts, waiver claims, contracts and schedule
revisions. Preserve observed publication times. A file downloaded after kickoff
may include later corrections. Compare [release schedules](https://nflreadr.nflverse.com/articles/nflverse_data_schedule.html)
with each field's provenance.

For the 2018 replay, use midnight Eastern on September 6, immediately
after the offseason Top 51 period. This follows final cuts and the first waiver
claims in the [NFL calendar](https://www.nfl.com/news/2018-2019-national-football-league-important-dates-0ap3000000937798).
Hold out September 6 transactions with no reliable time.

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

## Measuring the cap discrepancy

For one club at one cutoff, use dollars throughout.

```text
adjusted cap = league cap + carryover + net adjustments
unexplained amount = adjusted cap − known charges − reported space
```

A positive difference can indicate missing charges or mismatched dates. If
reported space or adjustments are unavailable, the difference is unknown.
A zero difference alone cannot establish that individual contracts are correct.
