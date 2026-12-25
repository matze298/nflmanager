# High-level architecture

This design supports the [project vision](vision.md). Start with a headless,
single-process simulation and offline research in one repository. The boundaries
below describe responsibilities. Introduce modules as the first experiments need them.

## From historical evidence to a running game

```text
Historical snapshots ──> dated datasets ──> initial league state
                              │                       │
                              └──> fitted models ──> simulation <── manager or AI
                                                       │
Historical benchmarks ──> evaluation <── game and league events ──> views
```

| Component | Responsibility |
| --- | --- |
| Data | Preserve source snapshots, reconcile player and team identifiers, validate coverage and produce records available at a given date. |
| Research | Estimate distributions, fit models and publish versioned parameters with assumptions and evaluation results. |
| League | Own the calendar, rosters, contracts, cap ledger, player development and transactions. |
| Match | Resolve calls and execution, enforce game rules and report outcomes including usage and injuries. |
| Controllers | Choose legal actions from information available to the decision maker. Human and AI decisions use the same validation. |
| Presentation | Show scouting reports, finances and match events. Submit commands without changing state directly. |

The simulation runs from local inputs. A save can continue without fetching historical
data or retraining models. Once a franchise starts, simulated transactions and outcomes
determine its state. Importing the next year's real rosters would erase those decisions.

## State and decisions

Separate hidden player skills, observed production and team-specific scouting estimates.
Controllers receive only the appropriate observations. Estimate scheme fit through the
tasks a role demands and the player's ability to perform them. Check for double counting
when replacing a team strength estimate with individual contributions.

Keep rules explicit and versioned by season. Use exact monetary units for contracts.
For example, a release request goes to the league rules, which calculate roster
eligibility, remaining guarantees and cap charges by year. The manager can preview
the result. On acceptance, apply the roster and ledger changes together and record
the transaction. Rejected requests leave state unchanged.

For each snap, controllers select calls from game context. A model samples execution
outcomes. Rules apply possession, field position, penalties, clock and scoring changes.
Record the call, outcome and resulting situation for inspection. Start with conditional
play distributions. Add interacting processes such as time to pressure and receiver
separation only when they improve relevant predictions or support a specific decision.

## Historical evaluation

- Start with schedules and play-by-play for game benchmarks. Audit rosters, snaps,
  draft records and contracts for the opening league state. Track source revision,
  event date, when information became available, missing fields and inferred values.
  A retrospective contract total alone cannot establish opening-day cap charges.
- Fit and tune the first baseline on pre-2018 information using chronological splits.
  Exclude later revisions, future career totals and ratings trained on future outcomes.
  Mark unverifiable historical inputs and report sensitivity to estimates.
- Separate a rolling forecast, which can use newly observed history before each
  forecast, from a continuous franchise run. In the latter, admit only declared
  external inputs such as season rules and incoming prospect information.
- Compare repeated runs with historical distributions for scoring, drives, explosive
  plays and turnovers. Add career survival, draft outcomes, positional spending and
  competitive balance as those systems arrive. Report uncertainty and compare against
  a simple baseline. Reserve untouched seasons for final evaluation and label any
  seasons used for tuning as development data.
- Test rules independently from statistical fit. Check possession transitions, roster
  legality and ledger reconciliation. For decision tests, vary one choice across
  matched starting states and seeds. Treat observational associations cautiously.

Record the starting snapshot, code revision, model and rule versions, configuration
and random seed for each experiment. Separate random streams for games, development
and personnel decisions so unrelated changes do not perturb every result. Target
repeatability within a pinned environment. Preserve events for playback across builds.

## Technology decisions

Use the sibling Python Copier template in package mode for the initial research
library and CLI during repository setup. Start with uv and the template's checks.
Evaluate Parquet, Polars and DuckDB for local data work. Keep exploratory plots and
notebooks outside the simulation core.

Measure seasons per second, memory per run and interactive latency on representative
workloads before choosing a production runtime. If profiling justifies native code,
benchmark a complete workload including data transfer. Rust or C++ could own the
simulation loop. Python can remain useful for training and evaluation. Compare new
implementations against rule fixtures and statistical benchmarks.

Choose the renderer through a visual prototype when match presentation becomes a
priority. Unreal is an early candidate. Judge animation quality, visual fidelity,
input responsiveness and integration cost. Start with 2D views of recorded events.
A play log cannot recover exact player trajectories. Direct control will require a
real-time spatial simulation with movement, contact and input handling. Validate it
against the same football benchmarks before using it for franchise outcomes.
