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
touchdown. Every group estimate is shrunk toward its baseline with fixed
`k=50`:

```text
p_context = (n × p_local + 50 × p_parent) / (n + 50)
```

Here `n` is the number of training plays in the context cell. The call model's
parent is the down-only dropback rate. The event model's parent is the
call-only class distribution. The value 50 was not tuned on a validation set.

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

| Season | Plays | Call Brier: down | Call Brier: context | Event Brier: call | Event Brier: context |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 2018 | 30,922 | 0.2243 | 0.1959 | 0.2685 | 0.2544 |
| 2019 | 31,387 | 0.2218 | 0.1919 | 0.2627 | 0.2487 |
| 2020 | 31,839 | 0.2267 | 0.1962 | 0.2570 | 0.2400 |
| 2021 | 33,168 | 0.2260 | 0.1952 | 0.2525 | 0.2378 |
| 2022 | 32,902 | 0.2282 | 0.1976 | 0.2512 | 0.2379 |
| 2023 | 33,197 | 0.2251 | 0.1960 | 0.2571 | 0.2440 |
| 2024 | 32,652 | 0.2265 | 0.1956 | 0.2547 | 0.2403 |
| 2025 | 32,116 | 0.2283 | 0.1967 | 0.2525 | 0.2387 |
| 2026 | 28,585 | 0.2275 | 0.1941 | 0.2535 | 0.2386 |
| **All test plays** | **286,768** | **0.2260** | **0.1955** | **0.2566** | **0.2422** |

Context lowers both scores in every held-out season. This supports keeping
these context variables in a first predictive baseline. It does not establish
causal call value or validate a game simulator.

## Data provenance and limits

The downloaded archive and generated reports stay outside Git. The 1999–2009
and 2024–2026 source hashes are in [`pbp-expanded-2026.sha256`](pbp-expanded-2026.sha256);
the 2010–2023 hashes are in [`pbp.sha256`](pbp.sha256). The local download
manifest records all source URLs and the retrieval timestamp.

This comparison does not model player ability, personnel, scheme or defensive
alignment. Its outcome target is five classes, not a yardage distribution.
`k=50` remains untuned, and the report has no uncertainty intervals. The
current-season result may change as nflverse updates its 2026 file.
