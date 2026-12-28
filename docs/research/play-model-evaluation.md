# Historical play model evaluation

## Result

The first rolling evaluation ran on the local files
`data/raw/pbp/play_by_play_YEAR.parquet`, using 2010–2017 for the first fit and
testing each season from 2018 through 2023 on prior seasons only. It included
193,415 eligible regular-season plays across the six test seasons. All
2010–2023 inputs match the recorded per-season hashes in
[`pbp.sha256`](pbp.sha256). nflverse also publishes the current 2026 season;
it was not part of this evaluation because it was not present in the local
input set at the time.

| Season | Plays | Call Brier: down | Call Brier: context | Event Brier: call | Event Brier: context |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 2018 | 30,922 | 0.2236 | 0.1956 | 0.2685 | 0.2545 |
| 2019 | 31,387 | 0.2209 | 0.1917 | 0.2627 | 0.2488 |
| 2020 | 31,839 | 0.2262 | 0.1962 | 0.2569 | 0.2402 |
| 2021 | 33,168 | 0.2257 | 0.1950 | 0.2525 | 0.2377 |
| 2022 | 32,902 | 0.2282 | 0.1978 | 0.2512 | 0.2379 |
| 2023 | 33,197 | 0.2249 | 0.1959 | 0.2571 | 0.2440 |

Lower Brier scores are better. The contextual estimates scored lower in every
test season for both targets. The call model adds down, distance, field zone,
late-half status and score state. The event model adds down, distance and field
zone. Both shrink local rates toward their baseline with fixed `k=50`.

## Limits and next checks

This is predictive evidence about observed calls and outcomes. It does not
estimate the causal effect of changing a call, and it does not account for
players, personnel, scheme or defensive alignment. The outcome target combines
turnover, touchdown, sack, explosive gain and other into five classes. It is
not a yardage distribution. The shrinkage value was not selected on a separate
validation period, and no uncertainty intervals are reported.

Next, pin the input files and record their provenance, compare several `k`
values on a dedicated validation period, and add yardage distribution scores.
Only then should these estimates be considered for play simulation.
