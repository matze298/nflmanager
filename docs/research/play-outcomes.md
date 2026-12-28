# What can we infer from NFL plays?

Start with the distribution of outcomes for a designed rush or dropback in
the same situation. A defense may expect a pass on third and long. Comparing
all passes to all runs would mix the effect of the call with the situations
where coaches chose it. Even within a situation, personnel and defensive
intent can differ. These estimates describe observed choices. They cannot
establish what would have happened had a coach switched calls.

## Real data checked

I summed regular season weekly player stats across all positions and teams
in the [QB study file](qb-passing.md#first-measured-result). Each season
below has 32 team codes. These are reconciliation targets before exclusions.

| Season | Attempts | Completions | Sacks suffered | Interceptions thrown | Carries | Rush yards |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2017 | 17,488 | 10,856 | 1,196 | 430 | 13,753 | 56,172 |
| 2018 | 17,670 | 11,461 | 1,281 | 419 | 13,269 | 58,594 |
| 2023 | 18,315 | 11,808 | 1,410 | 430 | 14,606 | 61,287 |

For example, 2017 sacks divided by attempts plus sacks give 6.40%.
That denominator excludes scrambles. A simulated dropback can end in a
scramble, which also counts toward official rushing stats. Keep separate
call and scoring labels. See [nflfastR play definitions](https://nflfastr.com/reference/clean_pbp.html)
for how inferred calls include penalty plays and treat scrambles.

## Acquire the plays

The [nflverse play release](https://github.com/nflverse/nflverse-data/releases/tag/pbp)
has 14 development files for 2010–2023 (299 MB). The [checksums](pbp.sha256)
come from GitHub release metadata. The local audit found 3,631 regular-season
games, 643,377 regular-season plays and 445,898 eligible scrimmage calls.
Those included 271,936 dropbacks and 173,962 designed runs. It found no
duplicate game/play keys or missing seasons. Weekly player totals reconcile
with the play data in all 14 seasons after aligning stat definitions.

## Reconcile credited totals

The PBP fields count events differently from official player totals:

```text
pass attempts = pass_attempt flags - sacks - two-point pass attempts
carries = rush_attempt flags - two-point rush attempts
rushing yards = rushing_yards + lateral_rushing_yards
```

Applying these adjustments makes attempts, carries and rushing yards match
weekly player totals exactly in every season from 2010 through 2023. For 2017,
the raw PBP totals were 18,747 pass flags, 13,776 rush flags and 56,123 rushing
yards; the weekly totals were 17,488 attempts, 13,753 carries and 56,172 yards.
The 1,259 pass-flag gap is 1,196 sacks plus 63 two-point pass attempts. The
23 extra rush flags are two-point runs. The 49-yard rushing gap is lateral
yardage: 32 yards on Alex Smith's aborted snap and recovery in Washington–Kansas
City, and 17 yards lateraled to Mike Davis in Philadelphia–Seattle. The game
books report Smith at 7 carries for 56 yards and Davis at 16 for 64 yards
([Washington–Kansas City](https://www.huddle.org/wp-content/uploads/2017/12/GR-2017-16-KC.pdf),
[Philadelphia–Seattle](https://www.huddle.org/wp-content/uploads/2017/12/gamebook_007.pdf));
the [Seahawks recap](https://www.seahawks.com/news/by-the-numbers-seahawks-vs-eagles-201546)
also confirms Davis's 64-yard game.

This verifies aggregate accounting definitions, not every play label or source
accuracy. The weekly stats and PBP are from the same provider. Predictive
performance remains unmeasured.

Run from the repository root in Bash. A checksum mismatch requires reviewing
the upstream revision. The download time records when we obtained a file.
Historical availability remains unknown, so label this study retrospective.

```bash
(
  set -eu
  mkdir -p data/raw/pbp
  cd data/raw/pbp
  while read -r digest file; do
    url="https://github.com/nflverse/nflverse-data/releases/download/pbp/$file"
    if [ ! -f "$file" ]; then
      curl -fL --retry 3 "$url" -o "$file.part"
      printf '%s  %s\n' "$digest" "$file.part" | sha256sum -c -
      date -u +"%FT%TZ $url $digest" >> retrievals.log
      mv "$file.part" "$file"
    fi
  done < ../../../docs/research/pbp.sha256
  sha256sum -c ../../../docs/research/pbp.sha256
)
```

Use the [play dictionary](https://nflreadr.nflverse.com/articles/dictionary_pbp.html)
to audit the [first model](../plans/headless-game.md). Defer personnel,
coverage and route effects until their availability and join rates are
measured by season. See the [provider update schedule](https://nflreadr.nflverse.com/articles/nflverse_data_schedule.html).
