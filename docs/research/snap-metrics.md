# Football interpretation metrics for snap outcomes

## Result

The rolling held-out evaluator reports football outcomes alongside its
cumulative gain distribution score. The cohort is the same supported 2018–2026
sample described in the [full-play sampler evaluation](play-snap-model.md):
284,384 plays, trained only on seasons before each held-out year, with
shrinkage `k=200` selected on 2016–2017. The 2026 archive snapshot is
provisional.

Across all held-out plays, play-weighted predicted and observed mean gain were
5.414 and 5.545 yards. Mean absolute error of the predicted mean was 5.595
yards. The predicted and observed rates were 29.24% and 29.60% for conversion,
3.75% and 3.90% for sacks, 1.30% and 1.16% for turnovers, 5.81% and 5.95% for
explosive gains, and 3.01% and 3.99% for touchdowns. Among 4,630 exact
third-and-six snaps, predicted and observed conversion rates were 39.58% and
42.03%.

| Held-out season | Plays | Mean gain predicted / observed (yd) | Mean-gain MAE (yd) | Conversion predicted / observed | TD predicted / observed | Third-and-six n | Conversion predicted / observed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2018 | 30,645 | 5.431 / 5.719 | 5.811 | 28.60% / 30.23% | 2.92% / 4.12% | 519 | 40.09% / 41.23% |
| 2019 | 31,100 | 5.433 / 5.607 | 5.768 | 28.47% / 29.43% | 2.91% / 3.92% | 464 | 39.57% / 43.75% |
| 2020 | 31,570 | 5.396 / 5.721 | 5.575 | 29.49% / 31.38% | 3.19% / 4.37% | 507 | 39.43% / 45.17% |
| 2021 | 32,880 | 5.410 / 5.536 | 5.505 | 29.52% / 29.89% | 3.07% / 3.97% | 527 | 38.83% / 39.47% |
| 2022 | 32,608 | 5.412 / 5.523 | 5.562 | 29.28% / 29.32% | 2.94% / 3.70% | 518 | 39.62% / 40.73% |
| 2023 | 32,912 | 5.450 / 5.379 | 5.587 | 29.50% / 28.41% | 2.91% / 3.69% | 580 | 39.54% / 42.07% |
| 2024 | 32,414 | 5.401 / 5.539 | 5.556 | 29.28% / 29.51% | 3.10% / 4.04% | 525 | 39.86% / 41.71% |
| 2025 | 31,891 | 5.391 / 5.457 | 5.489 | 29.58% / 29.28% | 3.07% / 4.09% | 516 | 39.83% / 41.67% |
| 2026* | 28,364 | 5.395 / 5.422 | 5.509 | 29.42% / 28.91% | 3.10% / 4.03% | 474 | 39.45% / 42.83% |

*2026 uses the current in-season source snapshot and may change as the archive
is updated. Rates use every supported held-out play in the season as the
denominator except the third-and-six rates, which use only that exact subset.

## Definitions

Each predicted value is the exact expectation under the evaluator's
call-conditioned, nested context mixture, using the same fitted training data
and shrinkage `k` as its gain-distribution score. Mixture components are
empirical historical outcome pools blended by `n / (n + k)` at each available
context level.

| Metric | Prediction | Observation |
| --- | --- | --- |
| Mean gain | Expected signed `yards_gained` | Mean signed `yards_gained` |
| Mean-gain MAE | Mean of `abs(predicted mean gain - observed yards_gained)` | — |
| Conversion | Gain at least `yards_to_go`, excluding turnovers | Same threshold, excluding turnovers |
| Sack | Historical sack label | PBP sack label |
| Turnover | Interception or lost fumble | Same labels |
| Explosive | Raw gain of at least 20 yards | Same gain threshold |
| Touchdown | Raw gain reaching current `yardline_100`, excluding turnovers | PBP touchdown label, excluding turnovers |
| Third-and-six | Conversion probability for `down == 3` and `yards_to_go == 6` | Same subset and conversion rule |

Gain thresholds use the raw signed gain, before any field-position cap in a
future simulator. Thus touchdown probability is an estimate that the gain
reaches the current goal distance, not a fully modeled scoring probability.
An absent exact third-and-six cohort is reported with null conversion rates.

## Limits

These are retrospective calibration summaries, not causal estimates of a
different play call. The mean-gain MAE scores the conditional mean only; it is
not a prediction interval or a per-play sampled-outcome error. Conversion and
touchdown exclude turnovers, while sack, turnover, and explosive rates keep
the full supported-play denominator. Individual play labels have not all been
certified against official records. The supported cohort excludes returns,
safeties, multiple-turnover plays, and turnover touchdowns. Historical call
classification, gain labels, and the 2026 snapshot inherit the limitations
documented in the parent evaluation.
