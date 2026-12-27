# What can we measure about quarterback passing?

Forecast next season's regular season passing efficiency conditional on
playing. A change in that number can reflect protection, receivers, play
selection, opponents or chance. Treat it as an observation of performance.
A personnel decision such as trading for a quarterback needs additional
evidence about how his performance transfers between teams.

## A reproducible outcome

Use [adjusted net yards per attempt (ANY/A)](https://www.pro-football-reference.com/about/glossary.htm).
It charges sacks to the passing game and uses fixed yard values for
touchdowns and interceptions. It excludes scrambles and designed runs.

```text
N = pass attempts + sacks suffered
Y = passing yards + 20 × passing TDs − 45 × interceptions thrown − yards lost on sacks
ANY/A = Y / N   when N > 0
```

For nflverse, `sack_yards_lost` is already negative, so compute the same
numerator as passing yards + 20 × touchdowns − 45 × interceptions + the
signed `sack_yards_lost`. Passing yards may also be negative in a row.

[Seattle's 2017 passing table](https://www.seahawks.com/team/stats/2017/REG)
gives Russell Wilson 553 attempts, 43 sacks, 3,983 yards, 34 touchdowns,
11 interceptions and 322 yards lost. That yields 3,846 / 596 = 6.45 ANY/A.
A signed loss entered as −322 would inflate the result by 1.08 yards per
attempt if subtracted again. Keep full precision until display.

## Evidence and limits

| Source | Use and limitation |
| --- | --- |
| [nflverse weekly player stats](https://nflreadr.nflverse.com/reference/load_player_stats.html) | The `stats_player` release provides season files with attempts, sacks, passing yards, touchdowns, interceptions and signed sack loss. The 1999–2025 weekly Parquet files were combined after filtering `season_type = REG`. |
| [Player records](https://nflreadr.nflverse.com/articles/dictionary_players.html) | Derive age from birth date at the forecast date. Use prior seasons with attempts or sacks for observed experience. Careers starting before the sample have incomplete histories. |
| [Injury reports](https://nflreadr.nflverse.com/reference/load_injuries.html) and [update schedule](https://nflreadr.nflverse.com/articles/nflverse_data_schedule.html) | A reported injury is an observation. Missing reports cannot establish health. Corrections can change historical files. |
| [Quarterback aging analysis](https://www.advancedfootballanalytics.com/2011/08/how-quarterbacks-age.html) | Older players who keep playing are selected survivors. An average by age cannot establish individual development. Track exits alongside changes among returners. |

## First measured result

The first local run used the 1999–2025 `stats_player` release. The filtered
combined file SHA-256 was
`4d187f4184dfc9c25dc14a2b45cee16d350e05f97e1e284ebb0607fb90194b92`.
It contained 2,078 QB seasons, including 74 with zero attempts and sacks.
There were no duplicate weekly player/team keys. The 2017 Wilson ANY/A from
these files is 6.453, matching the independently calculated 6.45 above.

The weighted baseline selected `k = 500`. Errors are yards per attempt.

| Target seasons | Scored QB seasons | League mean MAE | Previous individual MAE | Weighted MAE |
| --- | ---: | ---: | ---: | ---: |
| 2018–2023 diagnostics | 334 | 1.920 | 2.353 | 1.849 |
| 2024–2025 final | 120 | 1.693 | 2.248 | 1.589 |

The weighted prior beat both comparisons in each window. The final window was
scored once with `k` fixed by 2005–2017. Do not tune against those final
seasons. These MAEs score only returning quarterbacks with an observed target
season attempt or sack. The model has no age, injury, scheme or uncertainty
terms, and team attempt reconciliation and year-by-year error checks remain
open. This is a useful baseline result, not a validation of causal player
ability or future career development. See the [forecast experiment](../plans/qb-passing.md).
