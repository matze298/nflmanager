# Historical snap transition replay

## Replay result

`nflmanager data snap-replay` applies the current one-play rules to local
regular-season rushes and dropbacks, then checks the exact next PBP row in each
game. It never jumps over a penalty, timeout, or other intervening row. The
replay ran against the pinned 2018-2026 files with:

```sh
uv run nflmanager data snap-replay \
  --source-dir data/raw/pbp \
  --output data/derived/pbp/snap-replay.json \
  --first-year 2018 --last-year 2026
```

| Measure | Count |
| --- | ---: |
| Source PBP rows in the season files | 430,954 |
| Eligible rush/dropback rows | 286,768 |
| Unsupported turnovers | 5,592 |
| Modeled terminal transitions | 11,411 |
| Terminal flag comparisons | 11,440 |
| Terminal flags matching derived TD/safety | 11,411 |
| Ordinary transitions with an immediate clean next snap | 206,649 |
| Ordinary transition disagreements | 1,211 |
| Rows with an intervening non-snap event | 63,086 |
| Rows at end of game | 1 |

Before transition replay, exclusions were counted across the source rows:
17,560 non-regular-season rows, 2,841 overtime/non-regulation rows, 51,584
penalty/deleted/no-play/spike/kneel rows, 66,131 rows with missing or invalid
snap state, and 71,511 plays outside rush/dropback support. These reason counts
overlap and are not additive.

The 29 extra terminal comparisons are observed TD/safety flags where the rule
calculation did not predict a terminal score. Total disagreements are 1,240
(1,211 next-state disagreements plus 29 terminal-flag disagreements). A
disagreement is an audit item, not by itself proof that PBP is wrong: the rules
do not model penalties enforced after a play, clock effects, returns, or every
special possession change. For example, `2018_01_BUF_BAL`, play 2616 predicts
the next offense state at down 1, 10 to go, yardline 39; the immediately next
clean row (play 2646) is down 1, 10 to go, yardline 14 with possession changed.
That pattern needs return/possession context beyond the current simple rules.
An independent DuckDB query found that all 29 terminal flag disagreements had
`fumble=1` (17 touchdown flags and 12 safety flags). This is descriptive of
these rows; the replay does not establish why the PBP flags and simplified rule
result differ.
Ordinary mismatches overlap by field: 258 differed in down, 745 in yards to go,
1,192 in yardline, and 139 in possession change. The most common differences
are field-position consequences, often coupled to the down/distance result.

The report includes every disagreement's season, game and play IDs, expected
state, observed state, and a SHA-256 digest for every input season file. The
2018 file digest is `f7094b6b7e823a7fbd77702200a96596ca8ae838764eb43237df2b4f2f3006dc`;
the 2026 file digest is
`c44cb1be824c7fb4e5596af51c8429508f6d2a8b90bb5ff53902e29291bb7e51`. Digests
for the other seasons are recorded in the JSON report and the repository's
[PBP hash lists](pbp.sha256) and [expanded 2026 hash list](pbp-expanded-2026.sha256).
The 2026 season is provisional.

## Official gamebook spot check

An independent spot check compared local `2024_01_DEN_SEA` rows to the [official
NFL gamebook](https://static.www.nfl.com/image/upload/v1725883318/gamecenter/7d4037fc-1312-11ef-afd1-646009f18b2e.pdf).
All four touchdowns matched play type and gain: play 1816, Smith scramble for
34; play 2807, Walker rush for 23; play 3553, Smith pass for 30; and play 4408,
Nix scramble for 4. The 1995 Charbonnet rush for -1 was the safety; play 1386
was a holding no-play associated with a safety; and a penalty nullified Walker's
touchdown on play 3163, so the local PBP row has no touchdown flag. This was a
deliberately selected single-game label check, not a random sample or a complete
season validation.

## Limits

The replay only compares a modeled terminal score to TD/safety flags and an
ordinary rule result to the next PBP row when that next row is itself a clean
scrimmage snap. It excludes turnover transitions because recovery/return spots
are not inferred. It excludes postseason, overtime, kicks, two-point plays,
penalties and nullified plays from the modeled current-row set. Quarter and
clock movement are not checked. A clean next snap can still follow an unusual
event whose handling is not represented in the simple rules. Therefore the
disagreement rate is diagnostic and should not be read as a direct error rate
for the data or model.
