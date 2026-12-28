# Play model shrinkage validation design

## Intent

Choose shrinkage independently for the observed-call and call-conditioned
five-class outcome models, then estimate how the selected contextual models
compare with their existing baselines on later seasons. The result remains a
predictive evaluation, not a causal call-value estimate or simulator.

## Goals and limits

- Compare `k = 10, 50, 200` using rolling validation seasons 2016 and 2017.
- Select one `k` for calls and one for outcomes by pooled validation Brier
  score; break exact ties toward larger `k`.
- Evaluate the frozen selections on 2018–2026 and report paired game-level
  uncertainty. Treat 2026 as provisional.
- Keep eligibility, features, event precedence, parent rates and score
  definitions unchanged. Keep all raw PBP data outside Git.
- Do not use 2018–2026 to select `k`. These years were previously inspected
  with fixed `k=50`, so describe them as held out from shrinkage selection.

## Protocol

For 2016, fit using 1999–2015. For 2017, fit using 1999–2016. Score each
candidate on the identical eligible plays in both folds. For each model type,
pool the folds as total Brier loss divided by total scored plays, and choose
the smallest unrounded score; an exact tie chooses the larger `k`. Require
both validation folds to have eligible plays. Record each fold's play count,
each candidate's pooled score and the independent call and outcome selections.

Freeze both selections before evaluating each of 2018–2026, fitting only on
earlier seasons for each target year. Report season and pooled baseline and
selected-context Brier scores. Define paired deltas as context minus baseline,
so negative values favor context.

For each target, form paired per-game loss sums and play counts. Estimate a
95% percentile interval for pooled delta with 10,000 paired bootstrap
replicates: resample the observed number of games with replacement within
each season, keep both model losses paired, and divide the resampled summed
loss differences by resampled play counts. Use sorted `(season, game_id)`
keys and seed `20261228` for reproducibility. The interval conditions on the
fitted predictions and does not include uncertainty from refitting or
selection.

## Approaches considered

- Pool validation Brier by scored play and bootstrap paired games within
  season. This follows the stated pooled score and preserves season mix;
  selected.
- Average fold scores equally. This gives a smaller fold equal weight even
  when eligible-play counts differ, which does not match pooled Brier.
- Use game-clustered standard errors for uncertainty. This is less direct for
  paired bounded losses than resampling paired games, so use the paired
  percentile bootstrap.

## Implementation calls

Parameterize shrinkage for the call and outcome scoring paths separately,
reuse each fold's fitted counts across candidates, and retain game identity
for paired loss aggregation. Extend the evaluator's JSON report and update
the application and research documentation. Do not change the command's
existing data eligibility filters.
