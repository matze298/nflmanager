# Play model evaluation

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

Yards to go use bins `1`, `2–3`, `4–6`, `7–10`, `11+`. Field position
uses yards to the opponent goal in bins `1–10`, `11–20`, `21–50`, `51–80`,
`81–99`. Late half means at most 120 seconds remaining. Score state is
trailing, tied or leading.

For a context cell with `n` plays and local event probability `p_local`, the
contextual estimate is:

```text
p_context = (n × p_local + 50 × p_parent) / (n + 50)
```

The call model uses the down-only rate as its parent. The event model uses
the call-only class frequencies as its parent. `k=50` is fixed in this first
comparison. It was not tuned on a validation set.

The five outcome classes are mutually exclusive, in this precedence order:
turnover, touchdown, sack on a dropback, gain of at least 20 yards, other.
Outcome scores condition on the call actually observed in the data. The
evaluator does not estimate what would have happened under the other call.

## Scores and limits

Binary call Brier score is the mean squared error of the predicted dropback
probability. The event Brier score is the mean, over plays, of the sum of
squared errors across all five class probabilities. Lower is better.

Each target season is scored against models fitted only on earlier seasons.
The current 2026 season may be incomplete; its score describes the downloaded
snapshot, not a final season total. Results and input hashes are in the
[evaluation record](../research/play-model-evaluation.md).

These are predictions of observed play calls and event classes. They do not
estimate causal call effects, yardage distributions, player ability, personnel,
scheme fit or defensive alignment.
