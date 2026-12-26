# Product vision

Build a single-player NFL management game starting with real teams, players and
contracts at the opening of the **2026 regular season**. Each save develops its
own history through roster decisions, player development and generated draft classes.

## What should a manager decide?

Consider an expensive veteran quarterback behind a weak offensive line. Extending
his deal may free cap space to sign a tackle but increase future obligations.
Drafting a successor uses a scarce pick. Calling quicker passes changes how much
time the line must protect him. The game should expose each tradeoff.

- Scout uncertain abilities. Separate production from role, teammates and opponents.
- Manage cash, guarantees, cap charges and release costs across seasons. Rival teams
  compete for players under the same rules.
- Develop players through coaching and opportunity. Model injuries, breakouts and
  declines by age and position, with individual variation.
- Delegate games, set tendencies or call plays on offense and defense. Show the
  range of expected outcomes so a single unlucky result does not define a decision.

## How will we judge realism?

Compare many simulated seasons with real distributions of scores, career lengths,
salaries and team success. Also test whether decisions change outcomes plausibly.
For example, measure sack rates after losing a tackle across different backups,
opponents and play calls.

Use [historical replays](architecture.md) to test the models. Start with play logs
and 2D plots. Explore 3D matches and direct player control later.
