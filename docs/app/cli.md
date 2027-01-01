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

After [downloading the play archive](play-data.md), run a timed first half
between league-average teams. You start at your own 25, first-and-10, at 0–0.
Enter `r` for a rush or `d` for a dropback. Watch the computer's response
after your drive. Both teams go for it on fourth down.

```console
uv run nflmanager play matchup --seed 42
```

The half begins in Q1 at 15:00 and continues through Q2 to 0:00. Possession,
down, distance, field position and score carry across the quarter break. The
half ends at zero, even during a drive; a snap that starts with time remaining
still resolves, including a score or turnover. Enter `q` on your turn to leave
early. The result reports the halftime leader or a tie.

| How a drive ends | Points | Next starting spot |
| --- | --- | --- |
| Touchdown | Six to the offense | New offense's 25 |
| Safety | Two to the defense | New offense's 25 |
| Failed fourth down | None | Where the play ended, viewed from the new offense |
| Interception or lost fumble | None | Recovery spot if known, otherwise the new offense's 25 |

Each snap costs six seconds. Continuing in-bounds rushes, completions, sacks
and scrambles also use 30 seconds between plays. Incompletions, scores and
possession changes use only the six-second snap cost. A play crossing the
quarter boundary or end of the half is clamped to that boundary. These are
provisional clock assumptions; there is no two-minute warning, timeout use,
kicking or special end-of-half decision. The 25-yard restarts stand in for
kicks and missing recovery spots; there are no returns or extra points. The
computer estimates how often to drop back from historical calls in similar
situations. The score differential is relative to the team currently on
offense.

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
