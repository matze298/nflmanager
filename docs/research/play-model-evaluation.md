# Historical play model evaluation

## Compared models

The evaluation predicts observed play calls and event classes. It does not
estimate counterfactual results for a different call.

| Target | Baseline | Contextual estimate |
| --- | --- | --- |
| Dropback vs. designed rush | Dropback frequency by down | Down, yards-to-go bin, field-zone bin, late-half flag and score state |
| Event class, conditional on observed call | Five-class frequencies by call | Call, down, yards-to-go bin and field-zone bin |

The event classes are turnover, touchdown, dropback sack, gain of at least 20
yards and other, in that precedence order. A turnover takes precedence over a
touchdown. Every group estimate is shrunk toward its baseline:

```text
p_context = (n × p_local + k × p_parent) / (n + k)
```

Here `n` is the number of training plays in the context cell. The call model's
parent is the down-only dropback rate. The event model's parent is the
call-only class distribution. Candidate values `10`, `50` and `200` were
compared independently for calls and outcomes using pooled Brier loss in 2016
and 2017. The 2016 fold used training data through 2015; the 2017 fold used
data through 2016. The selected values were `k=10` for both targets (call
candidate scores: 0.193648, 0.193832, 0.194863; event candidate scores:
0.233869, 0.233909, 0.234210, in candidate order). Exact ties select the
larger `k`.

Calls are scored with mean squared error for the dropback probability. Events
are scored with the multiclass Brier score: sum the squared errors across all
five event probabilities, then average over plays. Lower scores are better.
For each target season, training includes only earlier seasons.

## Results through the current season

The local nflverse archive contained all 28 season files from 1999 through
2026. Every file passed the PBP audit: 7,203 regular-season games and 878,180
eligible scrimmage plays across the archive. The rolling evaluation used
2018–2026 as held-out seasons, with training starting in 1999. It scored
286,768 eligible plays. The 2026 file is an in-season snapshot retrieved on
2026-12-28 and contributes 28,585 eligible plays; its result is provisional.

| Season | Plays | Call Brier: down | Call Brier: selected context | Event Brier: call | Event Brier: selected context |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 2018 | 30,922 | 0.2243 | 0.1956 | 0.2685 | 0.2543 |
| 2019 | 31,387 | 0.2218 | 0.1917 | 0.2627 | 0.2487 |
| 2020 | 31,839 | 0.2267 | 0.1959 | 0.2570 | 0.2399 |
| 2021 | 33,168 | 0.2260 | 0.1950 | 0.2525 | 0.2377 |
| 2022 | 32,902 | 0.2282 | 0.1974 | 0.2512 | 0.2378 |
| 2023 | 33,197 | 0.2251 | 0.1960 | 0.2571 | 0.2440 |
| 2024 | 32,652 | 0.2265 | 0.1954 | 0.2547 | 0.2402 |
| 2025 | 32,116 | 0.2283 | 0.1964 | 0.2525 | 0.2387 |
| 2026 | 28,585 | 0.2275 | 0.1939 | 0.2535 | 0.2386 |
| **All test plays** | **286,768** | **0.2260** | **0.1953** | **0.2566** | **0.2422** |

Context lowers both scores in every held-out season. Pooled context-minus-baseline
deltas are −0.030751 for calls and −0.014415 for events. Paired game-level,
season-stratified bootstrap 95% percentile intervals are [−0.031417, −0.030106]
for calls and [−0.014877, −0.013949] for events, using 10,000 replicates and
seed `20261228`. Games are sorted by `(season, game_id)` before sampling, and
both targets use the same sampled games. The interval conditions on fitted
predictions and selected shrinkage; it does not include uncertainty from
refitting or selection. These results support keeping context variables in a
predictive baseline, but do not establish causal call value or validate a game
simulator. The 2018–2026 seasons were held out from shrinkage selection, though
they had previously been inspected under fixed `k=50`. The 2026 result is
provisional for the current archive snapshot.

## Data provenance and limits

The downloaded archive and generated reports stay outside Git. The 1999–2009
and 2024–2026 source hashes are in [`pbp-expanded-2026.sha256`](pbp-expanded-2026.sha256);
the 2010–2023 hashes are in [`pbp.sha256`](pbp.sha256). The local download
manifest records all source URLs and the retrieval timestamp.

This comparison does not model player ability, personnel, scheme or defensive
alignment. Its outcome target is five classes, not a yardage distribution.
The current-season result may change as nflverse updates its 2026 file.
