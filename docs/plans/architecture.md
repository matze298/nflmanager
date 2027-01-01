# Proposed architecture

Run the simulation headlessly from a versioned local snapshot. Keep research,
simulation and presentation independent so the same model can power batch tests
and interactive games.

```text
Dated source files ──> opening snapshot ──┐
Historical research ─> fitted models ─────┼─> simulation ─> events ─> views
Manager or AI ───────> legal actions ─────┘                   └───> evaluation
```

## Starting dates

Select the season and cutoff as inputs. Use that season's rules, schedule,
franchise mappings, cap and roster limits. Never assume a fixed game count.

| Scenario | Question | Information allowed |
| --- | --- | --- |
| 2026 franchise | Can a manager start with a credible league? | Opening records with explicit estimates for gaps. Simulate all later decisions. |
| 2018–2025 replay | Do careers, salaries and rosters evolve plausibly over eight seasons? | Opening evidence plus declared external inputs such as rule changes and incoming prospects. Simulated teams draft and sign players. |
| Rolling forecasts | Does the model work under recent rules? | Rebuild at each cutoff using only information then available. Evaluate against later outcomes. |

For a strict forecast, both the effective time of a state change and the earliest
verified availability of its evidence must be at or before the cutoff. Exclude
unknown dates. Apply the same restriction to model training. A reconstructed save
may use estimated values if it records their source and uncertainty.

Fit the first replay baseline on pre-2018 evidence. Use 2018–2023 for diagnostics.
Reserve 2024–2025 for final evaluation and record any use that compromises this
holdout. After evaluation, a separate 2026 model can use newer eligible evidence.
Never overwrite a running franchise with later real rosters.

## Responsibilities

- **Data** — Preserve source revisions and original IDs. Map player IDs across
  providers and franchise codes across relocations. Report ambiguous matches.
- **Research** — Compare simple baselines with richer models on unseen outcomes.
  Publish training windows, uncertainty and model versions.
- **League** — Own rosters, contracts, player development and the calendar.
  Preview a transaction in exact monetary units. Apply roster and ledger changes
  together only if legal.
- **Match** — Sample play outcomes from calls, personnel and game state. Apply
  rules for penalties, possession, time and scoring separately. Add detailed
  matchups when they improve predictions or enable decisions.
- **Controllers** — Give human and AI managers the same legal actions and access
  to scouting estimates. Keep true abilities hidden.
- **Presentation** — Render recorded events. Direct control would require a
  real-time movement and contact model beyond a play log.

## Code package direction

- **Interfaces** — Own stable play-state, result and sampler/policy contracts
  shared across packages. Keep this package free of data loading and game rules.
- **Rules** — Own pure field, scoring, clock and transition definitions. Rules
  depend on interfaces only; they do not depend on fitted models or game flow.
- **Data** — Load historical records and fit statistical samplers. A sampler may
  apply the pure rules package to produce its transition result.
- **Game** — Orchestrate drives and matchups against injected sampler and call
  policy contracts. Archive fitting and terminal presentation stay at the game
  boundary; the CLI wires these adapters and exposes the supported game mode.

Dependencies point inward from adapters and orchestration to stable interfaces
and rules. Rules must not import data or game modules, and data must not import
game orchestration.

Record inputs, code and rule versions, configuration and seeds. Use separate random
streams for games, development and personnel. Compare decisions across matched
starting states and seeds. Test rule invariants separately from statistical fit.

## Technology

Start with Python for research. Evaluate Parquet, Polars and DuckDB for local data
work. Measure seasons per second, memory and interactive latency before choosing a
runtime. Benchmark Rust or C++ including data transfer if needed. Evaluate Unreal
with a visual prototype for animation quality, responsiveness and integration cost.
