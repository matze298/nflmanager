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

[Seattle's 2017 passing table](https://www.seahawks.com/team/stats/2017/REG)
gives Russell Wilson 553 attempts, 43 sacks, 3,983 yards, 34 touchdowns,
11 interceptions and 322 yards lost. That yields 3,846 / 596 = 6.45 ANY/A.
A signed loss entered as −322 would inflate the result by 1.08 yards per
attempt if subtracted again. Keep full precision until display.

## Evidence and limits

| Source | Use and limitation |
| --- | --- |
| [nflverse weekly player stats](https://nflreadr.nflverse.com/reference/load_player_stats.html) | Sum `attempts`, `sacks_suffered`, `passing_yards`, `passing_tds`, `passing_interceptions` and `sack_yards_lost` by `player_id` across clubs. Confirm loss sign, null semantics and coverage in each release. |
| [Player records](https://nflreadr.nflverse.com/articles/dictionary_players.html) | Derive age from birth date at the forecast date. Use prior seasons with attempts or sacks for observed experience. Careers starting before the sample have incomplete histories. |
| [Injury reports](https://nflreadr.nflverse.com/reference/load_injuries.html) and [update schedule](https://nflreadr.nflverse.com/articles/nflverse_data_schedule.html) | A reported injury is an observation. Missing reports cannot establish health. Corrections can change historical files. |
| [Quarterback aging analysis](https://www.advancedfootballanalytics.com/2011/08/how-quarterbacks-age.html) | Older players who keep playing are selected survivors. An average by age cannot establish individual development. Track exits alongside changes among returners. |

The Wilson example checks the arithmetic against a club source. League-wide
file coverage and forecast accuracy remain unmeasured. Current downloads
support retrospective analysis until historical availability is established.
See the [forecast experiment](../plans/qb-passing.md).
