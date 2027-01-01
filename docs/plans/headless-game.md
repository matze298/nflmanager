# First headless game

Build toward one reproducible regulation game between league-average teams.
The first decision is whether to rush or drop back. Show the chance of
converting, losing possession and scoring for each choice. Let a manager
override the automated call. Defer player ratings and scheme effects until
the league baseline works. See the [evidence and download](../research/play-outcomes.md).

## Implemented milestone — timed regulation game

The [matchup](../app/cli.md#play-a-matchup) now runs four quarters with a
continuous 30-minute clock in each half. Each snap costs six seconds; selected
continuing plays also add a provisional 30-second between-play runoff. The game
resolves a snap that starts before expiration, then ends the half or regulation
at zero without granting a reply possession. Quarter, score and drive state
continue across quarter boundaries. At halftime the opponent starts Q3 at its
own 25 as a provisional kickoff. Each half has a two-minute warning and three
offensive timeouts per team. The manager can pre-commit to a timeout after a
call near the warning when an eligible continuing play would incur the
30-second runoff. The opponent spends one when tied or trailing inside two
minutes. The manager can punt on fourth down; the opponent punts on fourth-and-
two or longer in its own half, except when trailing late in Q4. Punts use a
fixed 40-yard net distance and are not sampled as scrimmage plays. Field goals
are available on fourth down or in the last six seconds of a half, up to 60
yards. Their provisional make rates use three distance bands; makes score three
and misses hand off at the kick spot or the receiving 20. Defensive timeouts,
tries, kickoffs, returns, blocks, overtime and end-of-half strategy remain gaps.

### Deferred calibration

Defer calibration work until we can measure how often
these gaps affect decisions or scoring across possessions.

- Track outside-20 touchdown rates by call and distance. The [censored gain model](../research/snap-scoring-comparison.md#right-censored-touchdown-gains)
  slightly overpredicts them on average.
- Check how often the estimated gain tail extends beyond observed support.
  Check whether simulated continuations preserve realistic combinations
  of yardage, completions and scoring.
- Compare drive lengths, turnovers and touchdown rates with historical
  drives under comparable starting conditions and fourth-down choices.

## Playable milestones after regulation

1. Add kickoffs and returns to the regulation game.
2. Introduce team and player differences once league-average games work.
3. Connect games to the schedule, standings and roster decisions for a season.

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

The sampler's coverage audit and the 2018-2026 historical transition replay
are implemented. The replay compares 206,649 ordinary transitions to their
immediate clean next PBP row and checks terminal TD/safety flags; 1,211
ordinary transitions and 29 terminal checks disagreed. It does not infer
turnover return spots. A limited official-gamebook label spot check is also
recorded, with its sample limitations, in the
[snap replay report](../research/snap-replay.md).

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
progress. The call and five-class event models each selected k=10 on
2016-2017 validation. The separate full-play outcome sampler selected k=200.
Model definitions and results are in the
[five-class evaluation](../research/play-model-evaluation.md) and
[full-play evaluation](../research/play-snap-model.md).

Use Python for fitting and sampling. Fit the automated dropback probability
separately from the outcome distribution given the chosen call. The call
evaluator uses one contextual cell shrunk directly toward the down baseline.
The [single-snap sampler](../app/play-snap.md) is now implemented and samples
one whole historical outcome through nested context groups, preserving linked
gain, completion, sack, scramble, turnover and touchdown fields. It accepts a
chosen rush or dropback and applies basic down, field-position, first-down,
possession and terminal touchdown rules. It does not simulate time, drives or
returns.

1. Down and yards to go (1, 2–3, 4–6, 7–10, 11+).
2. Yards to the opponent goal (1–10, 11–20, 21–50, 51–80, 81–99).
3. Half, final two minutes of the half, and offense trailing, tied or ahead.

At each level mix the local empirical distribution with its parent:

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

The earlier comparison fixed k=50. The call and five-class event evaluator now
selects k separately from 10, 50, 200 using pooled 2016 and 2017 errors,
training through the previous year; both selected 10. The full-play sampler
independently selects outcome k=200 by cumulative gain Brier score. Keep
annual diagnostics through the latest available season, and label an in-season
target provisional. Record prior exposure to QB results for those years in
the [architecture record](architecture.md).

Score calls with mean squared probability error (Brier score). Score gain
distributions by summing Brier scores for gain at most each integer yard
threshold from -99 to 99, averaged over plays. Use exact mixture probabilities
for scoring. The full-play outcome sampler selects k=200 on pooled 2016-2017
validation and scores lower than the call-only baseline in every season from
2018 through 2026. See the [full-play evaluation record](../research/play-snap-model.md).
This retrospective evaluation does not erase the earlier exposure of those
seasons during five-class model selection. Compare only identical supported
plays and report coverage.
Check calibration of conversions, turnovers, sacks, touchdowns and gains
of 20+ yards by call, down and field zone. Exclude post-snap features,
including realized yards, expected points added and final scores, from inputs.

For the full-play scores, a paired season-stratified game bootstrap now uses
10,000 replicates and seed 20261228. The pooled context-minus-call-only
cumulative gain Brier delta is -0.07224 with 95% interval [-0.07425, -0.07026].
The interval conditions on the selected k and fitted predictions. Report
annual regressions and sparse groups. A win supports single-play prediction
only.

## 5. Advance from snaps to games

Extend the fixed drive opening to observed starts for historical comparisons.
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
