# First quarterback forecast

At each season opening, predict [ANY/A](../research/qb-passing.md) for
every quarterback with at least one attempt or sack in the preceding
regular season. This first experiment covers returning passers. Rookies
and players returning after a full year away need a separate prior.

## First deliverable

1. Pin nflverse weekly stats for 1999–2023. Record source, digest, retrieval
   time and available publication history. Audit seasons, weeks, position,
   player IDs, duplicate player/team/week keys and missing fields. Reconcile
   team attempts and sacks across all passers with independent team totals.
   Resolve discrepancies before scoring affected seasons.
2. Select regular season QB rows. Sum counts across teams before division.
   Reproduce the 2017 Wilson example. Retain player, team splits, season,
   N and Y. Keep missing evidence distinct from a confirmed zero.
3. Freeze the cohort before joining outcomes. Report the fractions with
   positive N, zero N and unknown follow-up. Score efficiency only for
   positive N. Report observed change as next ANY/A minus previous ANY/A.
   A player who loses his job has no observed efficiency if he never plays.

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
previous season only. This annual exercise uses real history and cannot
measure eight years of simulated careers. Label revised files retrospective.
Keep 2024–2025 sealed until the model and scoring rules are frozen.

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
