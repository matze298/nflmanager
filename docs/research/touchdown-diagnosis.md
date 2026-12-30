# Touchdown underprediction diagnosis

The v1 raw-gain estimator underpredicts held-out touchdowns because the
hierarchical donor pools transfer touchdown labels across different goal
distances. A donor label estimate nearly matches observed touchdowns, while
the same mixture's raw-gain threshold estimate is lower by about 0.8–0.9
percentage points in both validation seasons.

## Fixed validation

The reproducible analysis in
[`diagnose_touchdown_underprediction.py`](../../src/nfl_manager/research/snap/diagnose_touchdown_underprediction.py)
uses only 2016 and 2017 as validation. The 2016 model trains on 1999–2015;
the 2017 model trains on 1999–2016. Both use the v1 outcome hierarchy with
shrinkage `k=200`, fixed before this diagnosis. Records use the supported
single-snap cohort and exclude turnover touchdowns.

For each held-out state, the script combines historical plays from progressively
broader context pools. Each historical play in a pool is a **donor**: it is a
play the model could reuse when estimating that held-out state. The script
evaluates three probabilities under the same nested donor mixture:

- **Donor-label TD:** probability that a sampled donor's play-by-play record
  has its touchdown flag set.
- **TD-labeled donor too short:** probability that a donor has that touchdown
  flag set, but its recorded gain is shorter than the held-out state's
  `yardline_100`. The flag describes a touchdown at the donor play's original
  goal distance. When the model reuses that play for a state at a different
  goal distance, its recorded gain may not reach the held-out goal line.
- **Non-label gain reaches:** probability that a non-TD, non-turnover donor's
  gain reaches that goal distance.

The v1 raw-gain touchdown probability is `donor-label TD - TD-labeled donor
too short + non-label gain reaches`. The table reports rates per eligible
held-out play.

| Season | Plays | Observed TD | Raw-gain TD | Donor-label TD | Donor TD short | Short share of donor-label TD | Other gains reach |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 2016 | 31,255 | 3.801% | 2.923% | 3.760% | 1.674% | 44.53% | 0.838% |
| 2017 | 30,915 | 3.552% | 2.668% | 3.467% | 1.576% | 45.46% | 0.777% |

The raw-gain estimate is 0.878 percentage points below observed in 2016 and
0.884 points below in 2017. The donor-label estimates are 0.041 and 0.085
points below observed. For example, 2016 raw-gain TD is
`3.760% - 1.674% + 0.838% = 2.923%`.

## Interpretation

This is mainly a field-bin and backoff mismatch, rather than broad censoring
of touchdown donor gains. In the descriptive supported archive cohort from
1999–2017, only 42 of 20,999 touchdown donor records (0.20%) have a gain
shorter than their own pre-snap goal distance. But when those donors are
reused for a held-out state at another exact goal distance inside the same
field bin or a broader backoff pool, 44–45% of the predicted TD-label mass
comes from gains that do not reach the held-out goal distance. That mass is
large enough to explain the raw-gain shortfall after the smaller contribution
from other non-TD gains reaching the target is added back.

The evidence favors conditioning goal-line outcomes on the exact goal spot,
or estimating scoring probability directly from touchdown labels with a
goal-distance-aware context. Keep the two targets distinct: raw gain crossing
the goal line is not interchangeable with the historical touchdown label
when context backoff pools contain plays from different yardlines.

This note uses no 2018 or later season to select a correction. The figures
describe the fixed 2016–17 validation only; later seasons should be reported
as retrospective diagnostics after the correction is specified. The existing
2018–2026 report is consistent with the same gap: the fixed `k=200` raw-gain
estimate is 3.01% versus 3.99% observed overall, and is below the observed TD
rate in each held-out season. Those seasons are retrospective context only;
they do not enter the diagnosis or correction choice. See
[`snap-metrics.md`](snap-metrics.md) for the full results.

## Reproduction

From the repository root, run:

```sh
uv run python -m nfl_manager.research.snap.diagnose_touchdown_underprediction
```
