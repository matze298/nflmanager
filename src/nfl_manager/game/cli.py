"""Command definition and composition root for the full game mode."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from nfl_manager.game.console import run_matchup_terminal
from nfl_manager.game.matchup import MatchupSession
from nfl_manager.game.setup import load_matchup_setup
from nfl_manager.interfaces.play import SnapError

app = typer.Typer(help="Play a timed first-half NFL matchup", no_args_is_help=True)


@app.command()
def matchup(
    seed: Annotated[int, typer.Option(help="Explicit seed for reproducible simulation.")],
    source_dir: Annotated[
        Path, typer.Option(help="Directory containing local play_by_play_YEAR.parquet files.")
    ] = Path("data/raw/pbp"),
    training_cutoff: Annotated[int | None, typer.Option(help="Latest season admitted to model fitting.")] = None,
) -> None:
    """Start the single supported game mode: a full timed first-half matchup.

    Raises:
        typer.Exit: Local play data is missing or a game component fails.
    """
    try:
        setup = load_matchup_setup(source_dir, training_cutoff)
        session = MatchupSession(
            setup.sampler,
            setup.call_policy,
            seed=seed,
        )
        run_matchup_terminal(session, setup, seed=seed, ask=input, write=typer.echo)
    except (OSError, SnapError, ValueError) as error:
        typer.echo(f"Error: {error}", err=True)
        raise typer.Exit(1) from error
