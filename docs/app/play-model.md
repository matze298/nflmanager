# Play model evaluation

Run the first historical call and outcome comparison with local play data:

```console
uv run nflmanager data play-model-evaluate --source-dir data/raw/pbp --output data/derived/pbp/model-evaluation.json
```

Each target season uses only prior seasons for training. The call baseline
estimates dropback probability by down. Its candidate shrinks local estimates
for down, distance, field zone, late-half status and score state toward the
down-only rate with `k=50`.

The outcome baseline estimates five event classes by call. Its candidate adds
down, distance and field zone, with the same shrinkage. Classes are turnover,
touchdown, sack, gain of at least 20 yards, and other. The report scores calls
and events with Brier scores for 2018–2023. It does not estimate a yardage
distribution or causal effects of changing a coach's call.
