# Opening roster evidence

Use GSIS IDs to link players. Treat Week 1 as a set of observations.
The files alone cannot establish opening membership or cap space.

## Coverage measured on 26 December 2026

Filter [weekly rosters](https://nflreadr.nflverse.com/reference/load_rosters_weekly.html)
to week 1 and game_type REG. Include all statuses. Both seasons cover 32 teams.
The [player directory](https://nflreadr.nflverse.com/reference/load_players.html)
has 26,514 distinct, non-null GSIS IDs in 26,514 rows.

| Measure | 2026 | 2018 |
| --- | ---: | ---: |
| Week 1 rows | 2,963 | 3,114 |
| Unique directory matches | 2,962 (99.97%) | 3,113 (99.97%) |
| Missing ID (status) | 1 (DEV) | 1 (RSN) |
| Ambiguous directory matches | 0 | 0 |
| ACT / INA / CUT | 1,536 / 200 / 417 | 1,696 / 0 / 854 |
| ACT per club | 48 | 52–54 |
| ACT plus INA per club | 53–56 | 52–54 |

Each populated GSIS ID occurs once per sample. In 2018 Atlanta had 54 ACT
rows and San Francisco had 52. In 2026 seven ACT rows carry P01 or P07
detail codes. Preserve both fields. Neither filter yields a reliable opening
roster. Use season-specific club aliases, including OAK and LV for the
[Raiders](https://www.raiders.com/news/las-vegas-raiders-silver-and-black-officially-welcomed-to-the-silver-state).

## Opening evidence

Use midnight in America/New_York on [6 September 2018](nfl-data.md)
and provisionally on [9 September 2026](https://media.nfl.com/news-and-releases/2026-nfl-regular-season-to-kick-off-wednesday--sept--9-in-seattl).
The latter is a proposed save time on kickoff day. Verify the cap transition
separately. Start from dated club lists, apply confirmed moves through the
cutoff and flag same-day moves without times. [Sunday inactive reports](https://www.nfl.com/news/inactive-reports-sunday-week-1-2026-nfl-season)
arrive too late for the opener. Neither weekly file supplies per-row effective
and publication timestamps. Strict forecasts need independent evidence.

## Contract coverage

Of 54,330 [contract rows](https://nflreadr.nflverse.com/articles/dictionary_contracts.html),
3,546 lack GSIS IDs. Join on GSIS, restrict year_signed to 1 through the
sample year, expand season_history and require a matching year and non-null
cap_number. Count each roster row once if any candidate exists.

| Annual cap candidates | 2026 | 2018 |
| --- | ---: | ---: |
| ACT | 1,517/1,536 (98.8%) | 1,631/1,696 (96.2%) |
| INA | 193/200 | No INA rows |
| DEV | 429/516 | 284/323 |
| RES | 222/266 | 144/181 |

One 2018 ACT row matched multiple OTC IDs and one had multiple team/charge
pairs. Neither conflict appeared for 2026 ACT rows. A signing year can include
later deals. Verify dates, units, revisions and club liability before using
a charge. Keep missing charges unknown. See [cap reconciliation](nfl-data.md#measuring-the-cap-discrepancy).

## Input revisions

DuckDB 2.0.1 read [nflverse release assets](https://github.com/nflverse/nflverse-data/releases).
SHA-256 digests identify the bytes even if a release changes.

```text
players/players.parquet c809498636392056b7fdb15216f67ea634e0eb07119fb4e2564abbf8c0b42309
contracts/historical_contracts.parquet 6c053d4a1cae7af4d2330f36106fcba04f5248470b6786daf57433beb53e6300
weekly_rosters/roster_weekly_2018.parquet 3ee24a6f0ebd241c74eac6c9bfb4de159848d1410cd412bcf1b60cf9941c87a7
weekly_rosters/roster_weekly_2026.parquet fe68f21c55ff42349255bf98742ae3e77083db68ef83df9c1432f666bc65107a
```
