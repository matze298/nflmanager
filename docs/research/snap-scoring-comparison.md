# Snap scoring comparison: exact goal-line distance

The exact-yardline goal context (v2) improved held-out gain and touchdown scores with fixed `k=200` in both validation seasons and all nine rolling seasons, 2018–2026. Mean-yards MAE improved in eight of nine rolling seasons; the only regression was a negligible 0.00002 yards in 2022. The complete per-season output and input file hashes are in `data/derived/pbp/snap-scoring-comparison.json`.

## Method

The comparison uses clean regulation rush and dropback records loaded from local `data/raw/pbp/play_by_play_YEAR.parquet` files. For every held-out year, both versions are fitted only on seasons before that year. The training range begins in 1999. Validation uses 2016 and 2017, then rolling evaluation covers 2018–2026; the 2026 result is provisional. Both versions use `k=200` without retuning.

V1 uses the existing field-position hierarchy for touchdown probability. V2 splits the field-position context into exact yardline groups for every snap with 20 yards or fewer to the goal line, with the same nested empirical shrinkage and fallback hierarchy. Outside that range, the prior context hierarchy remains in place.

V1 and v2 are settings of the same `WholePlayOutcomeModel`, using one sampler and one scoring implementation. Production uses the version in the shared `DEFAULT_CONFIG`, which is v2. The research comparison creates the field-bin baseline by replacing only that typed config value; production APIs and CLI commands have no model-version switch.

Cumulative gain Brier is the mean per-play sum of squared errors over the 199 cumulative thresholds from -99 through 99; smaller is better. Touchdown Brier is the mean per-play squared error between the predicted probability of a gain reaching the goal line and the observed play-by-play touchdown label. Turnovers remain in the cohort and count as non-touchdowns; predicted touchdown probability is based on non-turnover gains reaching the goal line. Predicted and observed rates are play weighted. MAE is the absolute error of the predicted mean yards gained.

## Validation, 2016–2017

| Held-out season | Plays | Gain Brier v1 | Gain Brier v2 | TD Brier v1 | TD Brier v2 | Predicted TD rate v1 | Predicted TD rate v2 | Observed TD rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2016 | 31,255 | 3.95668 | 3.95039 | 0.02932 | 0.02848 | 2.92% | 3.49% | 3.80% |
| 2017 | 30,915 | 3.94857 | 3.94294 | 0.02777 | 0.02697 | 2.67% | 3.18% | 3.55% |

## Rolling held-out evaluation, 2018–2026

| Season | Plays | Gain Brier Δ | TD Brier Δ | Mean-yards MAE Δ | Predicted TD rate v1 | Predicted TD rate v2 | Observed TD rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2018 | 30,645 | -0.00671 | -0.00098 | -0.00027 | 2.91% | 3.47% | 4.13% |
| 2019 | 31,100 | -0.00754 | -0.00101 | -0.00396 | 2.92% | 3.47% | 3.95% |
| 2020 | 31,570 | -0.00809 | -0.00111 | -0.00202 | 3.21% | 3.80% | 4.40% |
| 2021 | 32,880 | -0.00696 | -0.00082 | -0.00370 | 3.11% | 3.69% | 4.01% |
| 2022 | 32,608 | -0.00542 | -0.00071 | +0.00002 | 2.86% | 3.44% | 3.73% |
| 2023 | 32,912 | -0.00666 | -0.00077 | -0.00258 | 2.87% | 3.46% | 3.66% |
| 2024 | 32,414 | -0.00537 | -0.00079 | -0.00102 | 3.07% | 3.68% | 3.99% |
| 2025 | 31,891 | -0.00554 | -0.00081 | -0.00032 | 3.09% | 3.69% | 4.05% |
| 2026* | 28,364 | -0.00667 | -0.00096 | -0.00123 | 3.10% | 3.66% | 4.03% |
| **Pooled** | **284,384** | **-0.00654** | **-0.00088** | **-0.00168** | **3.01%** | **3.60%** | **3.99%** |

Δ is v2 minus v1, so negative values are improvements. The exact-yardline version lowers pooled gain Brier by 0.17% relative to v1 and touchdown Brier by 2.88%. It raises the predicted touchdown rate by 0.58 percentage points, reducing the pooled difference from observed rate from 0.98 to 0.39 points. Conversion forecasts also move upward: pooled predicted conversion is 29.24% for v1 and 29.55% for v2, against 29.60% observed. These results quantify the change on the shared held-out sample; they do not establish statistical significance or causal value.

## Where the remaining touchdown gap sits

The comparison output reports v2 predicted and observed touchdown rates by goal distance. The rows below pool the season-level rates with each play weighted equally. “Gap contribution” is the band's predicted-minus-observed difference multiplied by its share of held-out plays; the two bands sum to the overall rate gap.

| Period | Goal distance | Plays | Predicted TD rate | Observed TD rate | Gap contribution | Share of total gap |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2016–2017 validation | 1–20 yards | 8,669 | 19.49263% | 19.78314% | -0.04051 pp | 12% |
| 2016–2017 validation | 21–99 yards | 53,501 | 0.71758% | 1.06727% | -0.30093 pp | 88% |
| 2018–2026 rolling | 1–20 yards | 42,999 | 19.53551% | 20.29815% | -0.11531 pp | 29% |
| 2018–2026 rolling | 21–99 yards | 241,385 | 0.75681% | 1.08582% | -0.27926 pp | 71% |

Most of the remaining shortfall is outside the 20, where v2 still uses the original field-position bins. Inside the 20, the predicted rate is also slightly low, but that band contributes less to the overall gap because it contains fewer plays. These measurements locate the residual; they do not identify the cause of the smaller inside-20 difference.

## Outside-20 calibration

The next calibration compared exact-yardline outcome pools through the 20, 50, and 99, all with `k=200`. Candidate selection used only 2016–17: each season was scored from a model trained on 1999 through the prior season. The primary metric was pooled outside-20 touchdown Brier. A candidate had to keep pooled outside-20 cumulative gain Brier at or below the current through-20 model; ties preferred the smaller exact-yardline range.

| Exact-yardline limit | Outside-20 TD Brier | Outside-20 cumulative gain Brier | Gain guardrail | Decision |
| ---: | ---: | ---: | --- | --- |
| 20 | 0.01040023 | 4.22930500 | Pass | Selected baseline |
| 50 | 0.01039444 | 4.22944040 | Fail | TD Brier lower by 0.00000579; gain Brier regressed by 0.00013540 |
| 99 | 0.01039763 | 4.23383699 | Fail | TD Brier lower by 0.00000260; gain Brier regressed by 0.00453199 |

The through-50 candidate had the lowest validation touchdown Brier, but it failed the gain guardrail. Through-99 also failed that guardrail. The selected model therefore remains the current through-20 version. No production default or sampling behavior changed.

The selected version was then scored on 2018–26, with 2026 provisional. It produces the same predictions as the through-20 comparison model: pooled outside-20 touchdown Brier 0.01056808, predicted touchdown rate 0.75681% versus 1.08582% observed, and mean-yards MAE 5.98883 yards. The paired season-stratified 95% game bootstrap therefore has a zero delta and a zero-width interval for both outside-20 touchdown Brier and cumulative gain Brier. That interval is degenerate because the selected and reference versions are identical; it does not imply certainty about touchdown calibration generally.

The outside-20 region still accounts for 88% of the 2016–17 validation residual and 71% of the pooled 2018–26 residual. Finer exact-yardline pools alone did not pass the joint validation criteria. **TODO:** improve touchdown estimation outside the 20 by testing approaches that preserve cumulative gain accuracy, such as goal-distance-aware hierarchical pooling or a coherent whole-play outcome model. Select the next change using only 2016–17 validation; keep 2018–26 as held-out reporting data.

## Reproduction

Run the source-package research module from the repository root:

```sh
uv run python -m nfl_manager.research.snap.compare_snap_scoring > data/derived/pbp/snap-scoring-comparison.json
uv run python -m nfl_manager.research.snap.calibrate_touchdown_distance > data/derived/pbp/outside20-touchdown-calibration.json
```

The script records SHA-256 hashes for every input season file. It uses the sampler's cumulative-gain Brier implementation and the shared football metrics helper, including touchdown Brier, so the comparison follows the production hierarchy and scoring rules. Each held-out season's model sees only earlier seasons, beginning with 1999; no held-out outcomes enter that season's fit.

*2026 is marked provisional because the local archive's current-year coverage may be incomplete.*
