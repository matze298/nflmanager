# Full-play outcome sampler evaluation

## Result

The local 1999-2026 archive selected shrinkage k=200 for the whole-play outcome
distribution. Selection used only rolling 2016 and 2017 validation. Across
284,384 eligible held-out snaps from 2018-2026, the contextual model's pooled
cumulative gain Brier score was 3.9332, compared with 4.0055 for the call-only
baseline (context minus baseline: -0.0722). The 2026 result is provisional.
The generated JSON report records each input season file's SHA-256 digest.
The paired season-stratified game bootstrap 95% interval for the pooled delta
is [-0.07425, -0.07026], from 10,000 replicates with seed 20261228.

The score sums binary Brier losses for each event yards_gained <= threshold,
for integer thresholds -99 through 99, then averages over plays. Lower is
better. The target is the full conditional distribution of signed yards gained
for a snap, given the observed call and pre-snap context. At each threshold,
the model predicts the probability that the gain is at most that threshold;
the observed play supplies a zero-or-one answer for that question.

These totals are sums across 199 thresholds, not yards and not an accuracy
percentage. Dividing by 199 gives mean Brier loss per threshold: 0.01977 for
the contextual model and 0.02013 for the call-only baseline, a difference of
-0.000363 per threshold. This measures the quality of the predicted gain
distribution. It does not say the model's yardage predictions miss by 0.072
yards, nor does it report the percentage of snaps predicted exactly. The
separate [football metrics report](snap-metrics.md) now reports mean-gain MAE
and predicted versus observed football rates; it does not report
prediction-interval coverage.

Annual values are:

| Season | Plays | Call-only Brier | Context Brier | Delta | Full-context coverage |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2018 | 30,645 | 4.1788 | 4.1060 | -0.0728 | 99.99% |
| 2019 | 31,100 | 4.1186 | 4.0482 | -0.0704 | 99.99% |
| 2020 | 31,570 | 4.0166 | 3.9399 | -0.0767 | 99.99% |
| 2021 | 32,880 | 3.9439 | 3.8688 | -0.0751 | 99.99% |
| 2022 | 32,608 | 3.9770 | 3.9075 | -0.0695 | 99.99% |
| 2023 | 32,912 | 3.9796 | 3.9115 | -0.0681 | 100.00% |
| 2024 | 32,414 | 3.9886 | 3.9124 | -0.0762 | 100.00% |
| 2025 | 31,891 | 3.9231 | 3.8518 | -0.0712 | 100.00% |
| 2026 | 28,364 | 3.9280 | 3.8580 | -0.0700 | 100.00% |

Validation Brier scores were 3.9543 for k=10, 3.9532 for k=50, and 3.9527
for k=200. The training cutoff was 2015 for 2016 validation and 2016 for
2017 validation. Context coverage is the share of held-out records with an
exact full-context training group; groups with no exact support still use the
documented coarser backoff.
Bootstrap sampling resamples the same games for both models within each
season, with replacement and the original number of games in each season.
The interval is weighted by sampled play counts and conditions on the fitted
predictions and selected k.

## Data support and limits

The snap-specific audit found 878,180 eligible pre-snap records across
1999-2026, of which 868,892 were admitted to the current sampler. It reports
8,968 return records, 71 multiple-turnover records, 1,853 turnover touchdowns,
307 safeties, two non-scramble call-flag conflicts and no missing gains.
Exclusion categories can overlap. QB scrambles with both dropback and rush
flags remain dropbacks.

This audit checks source consistency and supported transition shape. The
adjacent-row transition replay and limited official-gamebook spot check are
recorded separately in the [snap replay report](snap-replay.md). They provide
some independent label evidence but do not certify every PBP label. The
held-out seasons were previously inspected by the five-class evaluation, so
this is a retrospective extension rather than a pristine untouched holdout.

The sampler excludes returns, safeties, multi-turnover outcomes and turnovers
marked as touchdowns because their return transition is unsupported. It retains
the observed joint fields for gain, completion, sack, scramble, interception,
fumble lost and touchdown. The basic transition does not model elapsed time,
clock stops, tries or scoring after a return. Outcomes are conditional on the
call observed in historical data and do not estimate causal effects of
changing the call.

Reproduce the local report with:

    uv run nflmanager data snap-evaluate \
      --source-dir data/raw/pbp \
      --output data/derived/pbp/snap-evaluation.json
