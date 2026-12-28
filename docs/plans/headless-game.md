# First headless game

Build toward one reproducible regulation game between league-average teams.
The first decision is whether to rush or drop back. Show the chance of
converting, losing possession and scoring for each choice. Let a manager
override the automated call. Defer player ratings and scheme effects until
the league baseline works. See the [evidence and download](../research/play-outcomes.md).

## 1. Data audit implemented

`nflmanager data pbp-audit` checks local schemas and game/play keys, counts
eligible plays and compares selected totals with weekly player stats. It
reports adjusted attempts, carries and rushing yards using their NFL stat
definitions. Aggregate agreement does not independently certify play labels.

## 2. Audit before fitting

Read the pinned Parquet files with DuckDB. For each regular season, check
game IDs against the schedule, uniqueness of (game_id, play_id), missing
fields, flag conflicts and field bounds. Compare credited stats by team and
week against weekly player sums, then independently check a sample against
official gamebooks. Explain differences by play ID before admitting a season.
Keep official stats separate from the filtered modeling sample.

Start with regulation downs 1–4 with a known offense, clock, score, field
position and positive yards to go. Exclude tries, kicks, administrative
events, penalties, nullified plays, spikes and kneels. Count exclusions by
season and reason. Use qb_dropback including sacks and scrambles, then
rush_attempt without a dropback for designed runs. Audit ambiguous flags
against descriptions. Quarantine unresolved plays. A fourth-down call
probability here is conditional on going for it.

## 3. Compare two models on observed situations

The initial evaluator is implemented as `nflmanager data play-model-evaluate`.
It compares a down-only call estimate with a contextual estimate, and a
call-only event estimate with a contextual event estimate. It uses rolling
prior seasons from 1999 and reports held-out Brier scores from 2018 through
the current season. The 2026 score is provisional because the season is in
progress. The current shrinkage value is fixed at 50. Model definitions and
the 2018–2026 results are in the [evaluation record](../research/play-model-evaluation.md).

Use Python for fitting and sampling. Fit the automated dropback probability
separately from the outcome distribution given the chosen call. The baseline
uses down alone for calls and call alone for outcomes. The candidate adds
context through nested groups, from coarse to fine. This nested sampler is the
planned next model; the shipped evaluator currently uses one contextual cell
shrunk directly toward the baseline. Its exact features and scores are in the
[application guide](../app/play-model.md) and [evaluation record](../research/play-model-evaluation.md).

1. Down and yards to go (1, 2–3, 4–6, 7–10, 11+).
2. Yards to the opponent goal (1–10, 11–20, 21–50, 51–80, 81–99).
3. Half, final two minutes of the half, and offense trailing, tied or ahead.

At each level mix the local empirical distribution with its parent.

```text
P(event | group) = (count(event in group) + k × P(event | parent)) / (n + k)
```

Here n counts eligible plays in the group. For outcomes, condition every
level on the call. Sample a level with local probability n/(n+k), otherwise
continue to its parent. Draw one whole play there to preserve dependencies
among completion, sack, scramble, interception, yards and fumble recovery.
Log support counts and fallback level. Flag choices absent locally.

Use signed gains and return distances relative to possession. Apply the
new field boundaries and line to gain in the rules engine. Never copy a
donor's first down, score, next state or elapsed time to the next snap.
For a clean four-yard gain on third and three, reset to first down. On
fourth and five the same gain gives the opponent possession. Keep complex
returns and multiple changes of possession outside the first sampler and
report their frequency. Stop unsupported transitions explicitly.

## 4. Decide whether context helps

Keep the initial reported comparison at fixed `k=50`. Next select k separately
for calls and outcomes from 10, 50, 200 using pooled 2016 and 2017 errors,
training through the previous year. Break ties toward larger k. Then freeze
the specification and report annual diagnostics for 2018 through the latest
available season. Keep any in-season target provisional. Record prior
exposure to QB results for those years in the [architecture record](architecture.md).

Score calls with mean squared probability error (Brier score). Score gain
distributions by summing Brier scores for gain at most each integer yard
threshold from −99 to 99, averaged over plays. Use exact mixture probabilities
for scoring. Compare on identical supported plays, reporting coverage.
Check calibration of conversions, turnovers, sacks, touchdowns and gains
of 20+ yards by call, down and field zone. Exclude post-snap features,
including realized yards, expected points added and final scores, from inputs.

Resample games within season 2,000 times with seed 42. Prefer each candidate
only if the paired 95% interval for its mean score minus baseline lies below
zero. Report annual regressions and sparse groups. A win here supports
single-play prediction only.

## 5. Advance from snaps to games

First replay known transitions and simulate drives from observed starts.
Then add penalty enforcement, clock stops and runoff, timeouts, end-of-half
calls, fourth-down decisions, punts, field goals, tries, kickoffs and returns.
Version rules by season. End tied regulation games as ties and compare
against scores at the end of regulation.

Record initial state, model and rule versions, seed, calls, sampled events
and resulting states. Separate call and outcome random streams. Require
identical logs on replay, legal downs and field positions, nonincreasing
half clocks, consistent possession and scores, and zero unsupported events
before claiming complete games. Compare simulated and observed distributions
of plays per drive, points per drive, possessions, turnovers, scores and
margins by season. Report uncertainty and compare against resampling whole
historical drives. League averages cannot validate team or player effects.
