# NFL Manager

Build a single-player NFL management game in which roster construction, coaching and
financial decisions have credible consequences across many seasons. Start with real
teams, players and contracts. As careers unfold and new draft classes enter the league,
each save develops its own history.

## The decisions that should matter

Imagine inheriting a team with an expensive veteran quarterback and a weak offensive
line. You can extend the quarterback to free cap space, sign a tackle, draft a successor
or change the offense to get the ball out faster. Each choice should change what you
can do on Sunday and what you can afford two years later.

- **Build a roster under uncertainty.** Scout players, draft, trade, negotiate and
  manage depth. Teams see estimates of ability. A receiver's production depends on
  targets, teammates, opponents and role. A change of scheme can reveal hidden value.
- **Manage commitments across seasons.** Compare cash, guarantees, annual cap charges
  and the cost of moving on. Rival teams operate under the same rules and compete
  for the same players.
- **Develop players.** Position, age, opportunity, health and individual variation
  shape careers. Breakouts and early declines should occur at credible rates.
- **Coach at the level you enjoy.** Delegate a season, set situational tendencies
  or call every play on both sides of the ball. A good decision can fail on a
  single snap. Over many snaps its expected benefits and risks should be visible.

## What realism means

A believable league needs plausible outcomes and plausible responses to decisions.
Check both. For example, measure sack rates across the league, then examine how they
change when a team loses a starting tackle. Account for the quality of the backup,
the opponent and adjustments to playcalling. Flag effects that available evidence
cannot identify reliably.

The long-term validation scenario starts just before the 2018 regular season and
runs through the 2025 season. Compare many simulated histories with observed NFL
distributions. Reproducing a particular champion is never a success criterion.

In historical evaluation, introduce real prospects with information available at
the time. Simulated teams make their own picks. In ordinary franchise play, generated
classes gradually replace the original players. Both modes need credible talent
supply, career lengths and positional salaries over time.

## First playable steps

1. Reconstruct the 2018 opening state and document gaps, especially contract terms.
   Establish historical benchmarks for games, roster turnover and cap commitments.
2. Simulate a game between league-average teams. Inspect drives, field position,
   clock and scoring through a play log and simple 2D plots.
3. Add team and player differences. Let a manager compare two legal roster choices
   across repeated games, including the future cap impact of each choice.
4. Connect games to seasons, player development, rival management and the offseason.
   Expand tactical detail as evidence and validation improve.

A polished management interface, high-quality 3D matches and optional direct player
control are longer-term goals. The [architecture](architecture.md) describes how
to evaluate the simulation before investing in those features.
