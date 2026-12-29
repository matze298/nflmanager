# Single-snap sampler

The sampler draws one complete eligible historical play conditional on a chosen
rush or dropback and the pre-snap situation. It retains linked gain, completion,
sack, scramble, turnover and touchdown fields. It then applies basic down,
field-position and possession rules. It does not simulate time, a drive, a try,
or a return.

The outcome model backs off from context (down, distance, field zone, late-half
and score state) through field, distance and down groups to the call-only
distribution. At each level it mixes the local empirical distribution with its
parent using shrinkage k. Sampling follows the same mixture and draws one donor
play, so relationships between outcome fields remain intact. The result records
the seed, model version, donor, support at each level and the selected level.

For repeated sampling, fit `WholePlayOutcomeModel` once from eligible
`PlayRecord` values, then call `model.sample(state, call=..., seed=..., k=...)`
for each snap. `sample_snap(records, ...)` remains a convenience wrapper that
fits and samples in one call. `SnapState` and the other play-facing types are
available from `nfl_manager.data.play_interfaces`; the shared frozen
`PlayModelConfig` and `DEFAULT_CONFIG` are in `nfl_manager.data.play_config`.
The model itself uses those shared defaults unless a config is supplied at fit
time.

Tune full-play outcome shrinkage on 2016 and 2017, with each fold trained only
on earlier seasons. Choose among 10, 50 and 200 by pooled cumulative Brier score
for signed-gain thresholds from -99 through 99, breaking exact ties toward the
larger k. Score the frozen selection on later seasons. The selected full-play
outcome value is 200; it is separate from the 10 selected earlier for
five-class event prediction.

Run the evaluation and one snap from the repository root:

    uv run nflmanager data snap-evaluate \
      --source-dir data/raw/pbp \
      --output data/derived/pbp/snap-evaluation.json

    uv run nflmanager data snap \
      --source-dir data/raw/pbp \
      --call dropback --down 3 --yards-to-go 6 --yardline-100 42 \
      --quarter 2 --seconds-remaining 500 --score-differential -3 \
      --seed 20261229 --shrinkage-k 200

The input clock is seconds remaining in the half. The transition keeps that
input clock unchanged because this slice does not model elapsed time. A fourth
down short of the line to gain and a supported turnover change possession.
Touchdowns end the snap and add six points; tries are outside this model.
Return plays, safeties, multiple turnovers and turnovers marked as touchdowns
are quarantined.
If the selected call has no historical support, the command fails explicitly.

The coverage audit checks missing gain values, ambiguous call flags, returns,
safeties and multiple turnover flags. These internal checks do not certify
individual labels. No official-gamebook sample has yet been reconciled for
this sampler. The model describes historical outcomes conditional on calls
that coaches actually made; it does not estimate what would happen if a coach
changed the call. See the [evaluation record](../research/play-snap-model.md).

The evaluation score is a sum of Brier losses over 199 binary questions about
whether the gain is at most each integer threshold from -99 through 99. It
scores the predicted gain distribution; it is not measured in yards or an
accuracy percentage. The evaluation record gives the mean per-threshold score
and explains which yardage measures have not been calculated.
