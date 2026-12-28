# Play model evaluation

## Executive summary

This evaluator asks whether simple game context improves predictions of what
NFL teams did and what happened on those plays. Shrinkage was selected
independently for calls and outcomes on 2016–2017; both selected `k=10`.
Across 286,768 plays from 2018–2026, the call Brier score was 0.1953 versus
0.2260 for the down baseline, and the event Brier score was 0.2422 versus
0.2566 for the call-only baseline.

The paired game bootstrap 95% intervals for pooled context-minus-baseline
deltas are [−0.0314, −0.0301] for calls and [−0.0149, −0.0139] for events.
They use 10,000 season-stratified replicates with seed `20261228`. The
intervals condition on the fitted predictions and selected `k`; they do not
include refitting or selection uncertainty. The results remain predictive,
not causal, and do not make this a game simulator. The five-class result
should be replaced with a full play outcome model before drive simulation.

Run the rolling historical comparison with the full local archive. Defaults
cover 1999 through the current season and report held-out seasons from 2018.

```console
uv run nflmanager data play-model-evaluate \
  --source-dir data/raw/pbp \
  --output data/derived/pbp/model-evaluation.json
```

## Models compared

| Target | Baseline | Contextual estimate |
| --- | --- | --- |
| Call: dropback or designed rush | Dropback rate by down | Down, yards-to-go bin, field-zone bin, late-half flag and score state; shrunk toward the down rate |
| Outcome, conditional on observed call | Five-class event frequencies by call | Call, down, yards-to-go bin and field-zone bin; shrunk toward the call-only frequencies |

Only regular-season plays in quarters 1–4 with downs 1–4, positive yards to
go, field position from 1 to 99, a known offense and game clock enter. The
sample excludes no-plays, penalties, deleted plays, spikes and kneels. A play
is labeled dropback when `qb_dropback=1`, or designed rush when
`rush_attempt=1` and `qb_dropback=0`.

Yards to go use bins `1`, `2–3`, `4–6`, `7–10`, `11+`. Field position
uses yards to the opponent goal in bins `1–10`, `11–20`, `21–50`, `51–80`,
`81–99`. Late half means at most 120 seconds remaining. Score state is
trailing, tied or leading.

For a context cell with `n` plays and local probability `p_local`, the
contextual call probability or event-class probability is:

```text
p_context = (n × p_local + k × p_parent) / (n + k)
```

The call model uses the down-only dropback rate as its parent. The event model
uses the call-only class frequency as its parent. This implementation has one
context level before the parent. Candidate values `10`, `50` and `200` were
compared on pooled Brier loss over 2016–2017; call and outcome values are
selected independently, with exact ties resolved toward larger `k`. Both
selected values are `10`. The 2018–2026 seasons were held out from shrinkage
selection; they had previously been inspected under `k=50`.

The five outcome classes are mutually exclusive, in this precedence order:
turnover, touchdown, sack on a dropback, gain of at least 20 yards, other.
Outcome scores condition on the call actually observed in the data. The
evaluator does not estimate what would have happened under the other call.

## Scores and limits

Binary call Brier score is the mean squared error of the predicted dropback
probability. The event Brier score is the mean, over plays, of the sum of
squared errors across all five class probabilities. For `N` plays, dropback
labels `yᵢ ∈ {0, 1}`, call probabilities `pᵢ`, and event-class probabilities
`qᵢc`:

```text
Brier_call  = (1/N) Σᵢ (pᵢ − yᵢ)²
Brier_event = (1/N) Σᵢ Σ_c (qᵢc − I[eventᵢ = c])²
```

`I` is 1 when the event matches class `c`, otherwise 0. Lower is better.

Each target season is scored against models fitted only on earlier seasons.
The current 2026 season may be incomplete; its score describes the downloaded
snapshot, not a final season total. Results and input hashes are in the
[evaluation record](../research/play-model-evaluation.md).

These are predictions of observed play calls and event classes. They do not
estimate causal call effects, yardage distributions, player ability, personnel,
scheme fit or defensive alignment.
