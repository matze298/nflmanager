# Documentation guide

Use this index to find the current behavior, supporting evidence or proposed work.

| Question | Where to look |
| --- | --- |
| What works today? | [CLI](docs/app/cli.md), [schedule data](docs/app/schedule-data.md), [QB forecast](docs/app/qb-forecast.md), [play model evaluation](docs/app/play-model.md), [play-data audit](docs/app/play-data.md), [bonus ledger](docs/app/cap-ledger.md), [club cap report](docs/app/club-cap.md) and [setup](README.md) |
| What do we know, and how certain is it? | [NFL sources](docs/research/nfl-data.md), [roster audit](docs/research/rosters.md), [opening evidence](docs/research/opening.md), [trade charges](docs/research/trade-cap.md), [club accounting](docs/research/club-cap.md), [QB passing](docs/research/qb-passing.md), [play model evaluation](docs/research/play-model-evaluation.md), [snap outcome evaluation](docs/research/play-snap-model.md), [snap football metrics](docs/research/snap-metrics.md) and [exact-yardline scoring comparison](docs/research/snap-scoring-comparison.md) |
| What do we want to build? | [Vision](docs/plans/vision.md) and [proposed architecture](docs/plans/architecture.md) |
| What should we implement next? | [Data readiness](docs/plans/data-readiness.md) · [QB forecast follow-up](docs/plans/qb-passing.md) · [Dated rosters](docs/plans/timeline.md) · [Cap ledger](docs/plans/cap-ledger.md) · [Schedule follow-up](docs/plans/schedules.md) |

For the first game simulation, see [play data and findings](docs/research/play-outcomes.md)
and the [headless game plan](docs/plans/headless-game.md).

## Writing rules

- Write concise, descriptive technical English for people and language models.
  Give each page one purpose. State the answer or decision first.
- Define unfamiliar terms, units, dates and assumptions. Use the same names
  as the code. Give an example when two interpretations are plausible.
- Use a formula for a precise relationship, a table for comparisons, a diagram
  for a process or a plot for a pattern when it explains more than prose.
  Define symbols, label axes and units, cite data and summarize the takeaway in text.
- Keep one authoritative description of each fact. Link to it from other pages.

## Updating docs

Keep evidence and limitations in docs/research. Put proposals, decisions about
future work and acceptance checks in docs/plans. Describe only shipped behavior
in docs/app. When behavior changes, update the application docs in the same PR,
remove completed steps from active plans and check links and examples.
