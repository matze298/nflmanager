# First quarterback forecast

At each season opening, predict [ANY/A](../research/qb-passing.md) for
every quarterback with at least one attempt or sack in the preceding
regular season. This first experiment covers returning passers. Rookies
and players returning after a full year away need a separate prior.

## Implemented

- Import a local weekly Parquet file, sum passing counts by QB and season,
  and record source SHA-256, seasons, volume and unplayed follow-up.
- Reject missing required fields, invalid counts and duplicate weekly
  season/player/team keys.
- Tune the league weighted prior over 2005–2017 and emit league mean,
  previous individual and weighted forecasts. Score diagnostic and final
  windows separately.

## Next data validation

1. Pin nflverse weekly stats for 1999–2025. Record release URL, digest,
   retrieval time and any known publication history. Audit weeks, position,
   IDs and season coverage. Reconcile team attempts and sacks with
   independent team totals before trusting the forecasts.
2. Reproduce the 2017 Wilson example from the pinned weekly source. Retain
   team splits alongside player-season sums and keep missing evidence
   separate from confirmed zeros.
3. Report positive-volume, zero-volume and unknown follow-up rates by target
   year. Score efficiency only for positive target volume. A player with no
   target season pass attempt or sack has no observed efficiency.

## Baselines and candidate

For target year t, let m be the previous season's pooled QB yards Y divided
by pooled N. Compare m, the player's previous ANY/A and a weighted average.

```text
forecast = (Y_previous + k × m) / (N_previous + k)
```

Choose k in {25, 100, 250, 500} by lowest mean absolute error across
2005–2017 target years, breaking ties toward smaller k. Each year's m and
player history use only earlier seasons. Publish all three baselines first.

Next fit a regularized regression on the weighted forecast's residual using
opening age, age squared, observed experience and prior workload. Evaluate
each addition separately. Estimate 80% prediction intervals from the 10th
and 90th percentiles of earlier out-of-sample residuals by prior N
(1–99, 100–299, 300+). Pool sparse groups and disclose counts. Residuals
include measurement noise. Sampling them as permanent ability changes would
compound noise across a career.

## Evaluation and later context

Follow the [evaluation windows](architecture.md). Freeze parameters before
2018. For each 2018–2023 diagnostic forecast, refresh inputs through the
previous season only. The current report has MAE by window, while uncertainty
intervals, yearly summaries and paired career bootstraps remain future work.
This annual exercise uses real history and cannot measure eight years of
simulated careers. Label revised files retrospective. Keep 2024–2025 sealed
until the model and scoring rules are frozen.

Report mean absolute error in yards per attempt per QB-season, annual
results, interval coverage and width, and error by prior workload and age.
Compare paired errors with a bootstrap that resamples whole QB careers.
Retain the simpler forecast if improvement over the best baseline is
unclear. Check changes of team separately before claiming portability.

Later compare prior injury report burden and team passing tendencies
such as early down pass rate and target depth. Require dated team assignment
and report coverage. Never use target season playing time, injury outcomes
or realized scheme as inputs. Treat a team change as a diagnostic until
the model can distinguish scheme, teammates and player selection.
