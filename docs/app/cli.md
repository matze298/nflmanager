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

After [downloading the play archive](play-data.md), run an untimed matchup
between league-average teams. You start at your own 25. Enter `r` for a
rush or `d` for a dropback. Watch the computer's response after your drive.
Both teams go for it on fourth down.

```console
uv run nflmanager play matchup --seed 42
```

Each side gets two possessions by default. Add `--possessions-per-side 1`
for one drive each. The higher score wins once both sides have played all
their possessions. Ties stand. Enter `q` on your turn to leave early.

| How a drive ends | Points | Next starting spot |
| --- | --- | --- |
| Touchdown | Six to the offense | New offense's 25 |
| Safety | Two to the defense | New offense's 25 |
| Failed fourth down | None | Where the play ended, viewed from the new offense |
| Interception or lost fumble | None | Recovery spot if known, otherwise the new offense's 25 |

The 25-yard restarts stand in for kicks and missing recovery spots. There
are no returns, extra points or clock management. The computer estimates
how often to drop back from historical calls in similar situations. The
score differential is relative to the team currently on offense.

Use the [drive replay settings](#play-an-offensive-drive) and the same
possession count to replay a matchup. Only your offensive calls need to
be entered again. The computer's choices use a separate random stream
from the play outcomes.

## Play an offensive drive

Start first-and-ten at your own 25. Choose a rush or dropback on every
down, including fourth down. The drive is untimed. The [snap model](play-snap.md)
uses a tied game at the start of the first quarter throughout the drive.

After [downloading the play archive](play-data.md), run this command offline.

```console
uv run nflmanager play drive --seed 42
```

Enter `r` to rush, `d` to drop back or `q` to quit. The next prompt shows
the updated down, distance and field position. A touchdown scores six for
the offense and a safety scores two for the defense. A turnover or failed
fourth down ends the drive without a score. The simulation stops before
any return, extra point or opposing possession.

The default archive is `data/raw/pbp`. Use `--source-dir` to select another
directory or `--training-cutoff 2025` to exclude later seasons. The final
summary includes the play log, net yards, points and a replay record.
Quitting or reaching the end of input leaves the drive incomplete.

To replay a drive, use the same seed, model version, local data and training
seasons, then enter the same calls in order. A refreshed archive can change
the result even with the same seed.
