# Command-line interface

The installed package provides help and version information. Schedule downloads,
validation, QB forecasts, play-by-play downloads and audits, play-model
evaluation, the one-snap sampler, and historical transition replay are available
through the [data command guides](schedule-data.md), [play-data guide](play-data.md),
and [snap guide](play-snap.md). Roster management and full-game simulation remain
planned in the [product vision](../plans/vision.md).

Run commands from the repository root after [setup](../../README.md).

| Command | Result |
| --- | --- |
| `uv run nflmanager` or `uv run nflmanager --help` | Print usage and options. |
| `uv run nflmanager --version` | Print the installed package version. |

Signing bonus charge replay is documented in [cap-ledger.md](cap-ledger.md).
Historical snap transition replay is documented in [snap-replay.md](../research/snap-replay.md).

## Play a matchup

After [downloading the play archive](play-data.md), run a timed regulation game
between league-average teams. You start at your own 25, first-and-10, at 0–0.
Enter `r` for a rush or `d` for a dropback. Watch the computer's response
after your drive. On fourth down, enter `p` to punt; the computer punts from its
own half on fourth-and-two or longer unless it trails late in Q4. A field-goal
choice appears on fourth down or in the final six seconds of a half, when the
attempt is 60 yards or shorter.

```console
uv run nflmanager play matchup --seed 42
```

The game begins in Q1 at 15:00 and plays four 15-minute quarters. Q1 and Q2
share a 30-minute first-half clock; Q3 starts with a reset 30-minute second-half
clock. Possession, down, distance, field position and score carry across quarter
breaks. At halftime the score is preserved and the opponent starts Q3 at its own
25 as a provisional kickoff. Each half ends at zero, even during a drive; a
snap that starts with time remaining still resolves, including a score or
turnover. Enter `q` on your turn to leave early. The final result reports a
regulation winner or tie; there is no overtime.

| How a drive ends | Points | Next starting spot |
| --- | --- | --- |
| Touchdown | Six to the offense | New offense's 25 |
| Safety | Two to the defense | New offense's 25 |
| Failed fourth down | None | Where the play ended, viewed from the new offense |
| Interception or lost fumble | None | Recovery spot if known, otherwise the new offense's 25 |
| Punt | None | Fixed 40-yard net spot, with a touchback to the receiving 20 if it reaches the goal line |
| Field goal made | Three to the offense | New offense's 25 |
| Field goal missed | None | Kick spot or receiving 20, whichever is closer to the receiver's goal |

Each snap costs six seconds. Continuing in-bounds rushes, completions, sacks
and scrambles also use 30 seconds between plays. Incompletions, scores,
possession changes and kicks use only the six-second snap cost. Runoff stops at
quarter boundaries, half expiration and the automatic two-minute warning in Q2 and Q4.
Each team gets three offensive timeouts per half; they reset at halftime and
carry across quarter breaks. Near the warning, the manager can pre-commit to
spending a timeout if the snap continues and would otherwise take the 30-second
runoff. Kicks do not offer a timeout choice. Stopped-clock plays and
warning-crossing snaps do not use one. The opponent saves timeouts when tied or
trailing and spends one after an eligible continuing play. Timeouts and their
half and clock are included in the replay record.

Clock and kicking rules are provisional. Punt distance is fixed at 40 net
yards. Field-goal attempt distance is `yardline_100 + 17`; makes use provisional
95% / 80% / 60% bands for up to 39 / 40–49 / 50–60 yards. Defensive timeouts,
tries, kickoffs, returns, blocks, overtime and special end-of-half strategy
remain gaps. The halftime Q3 opening
and 25-yard score restarts stand in for kicks; missing recovery spots also
restart at own 25. The computer estimates how often to drop back from
historical calls in similar situations. Score differential is relative to the
team currently on offense.

### Local data and replay

The package ships without a fitted model. At launch the game reads the
local archive to build [snap outcome pools](play-snap.md) for both teams
and call probabilities for the computer. These stay fixed for the entire
matchup. A new launch rebuilds them from the selected seasons.

Use `--source-dir` to change the default archive directory (`data/raw/pbp`)
or `--training-cutoff 2025` to exclude later seasons. To replay a matchup,
use the same archive, model version, cutoff and seed.
Enter the manager's calls from the replay record in order. The computer's
choices use a separate random stream from the play outcomes. Check the
snapshot hash if results differ after an archive refresh.
