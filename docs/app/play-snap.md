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

Both `snap` and `snap-evaluate` use the shared default model. Within 20
yards of the goal it uses exact yardline pools. Farther out, a historical
touchdown tells us the play reached its original goal line. If the new
goal line is farther away, the sampler draws a possible continuation from
the selected pool's Kaplan–Meier gain distribution using the snap seed.
For example, a 25-yard touchdown replayed from the 40 can end short of
the end zone or reach it. The original play remains in `donor_outcome`.
The adjusted gain determines the new score and field position.

See the [scoring comparison](../research/snap-scoring-comparison.md#right-censored-touchdown-gains)
for the estimate's assumptions and measured touchdown bias.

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
down short of the line to gain changes possession at the derived endpoint.
Touchdowns and safeties are derived from current field position and signed gain,
not the donor's touchdown label. Touchdowns add six points for the offense;
safeties add two for the defense; tries are outside this model. A turnover with
no known recovery spot returns a stopped transition with its sampled outcome and
donor provenance intact. A known simple turnover can supply an explicit
new-offense yardline spot. Nonturnover simulated gains are bounded at the goal
lines for the current field position; `outcome.yards_gained` is the bounded gain
and `donor_outcome.yards_gained` preserves the donor's raw gain. Return plays,
multiple turnovers and turnovers marked as touchdowns are quarantined.
If the selected call has no historical support, the command fails explicitly.

The coverage audit checks missing gain values, ambiguous call flags, returns,
safeties and multiple turnover flags. `nflmanager data snap-replay` compares
supported rule transitions to the immediate next PBP row and checks terminal
touchdown/safety flags. It does not skip an intervening administrative or
special-teams row. The 2018-2026 replay and a small official-gamebook label
spot check are documented in the [replay record](../research/snap-replay.md).
The model describes historical outcomes conditional on calls that coaches
actually made; it does not estimate what would happen if a coach changed the
call. See the [outcome evaluation](../research/play-snap-model.md).

The evaluation score is a sum of Brier losses over 199 binary questions about
whether the gain is at most each integer threshold from -99 through 99. It
scores the predicted gain distribution; it is not measured in yards or an
accuracy percentage. The evaluation record gives the mean per-threshold score
and explains which yardage measures have not been calculated.
