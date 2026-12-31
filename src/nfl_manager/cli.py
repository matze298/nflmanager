"""Command-line entry point for NFL Manager."""

from __future__ import annotations

from importlib.metadata import version
from typing import Annotated

import typer

from nfl_manager.data.cli import app as data_app
from nfl_manager.game.cli import app as play_app

app = typer.Typer(name="nflmanager", help="NFL Manager simulation tools", no_args_is_help=True)


def _show_version(
    value: bool,  # ruff: ignore[boolean-annotated-positional-parameter] - Typer callbacks receive a boolean.
) -> bool:
    """Print the installed version when requested.

    Returns:
        The option value when no version was requested.

    Raises:
        typer.Exit: The installed version was printed.
    """
    if value:
        typer.echo(f"nflmanager {version('nfl-manager')}")
        raise typer.Exit
    return value


@app.callback()
def root(
    _version: Annotated[  # ruff: ignore[boolean-positional-parameter-default] - Typer options use a boolean default.
        bool,
        typer.Option(
            "--version",
            callback=_show_version,
            is_eager=True,
            help="Show the installed version and exit.",
        ),
    ] = False,
) -> None:
    """Run NFL Manager data and simulation commands."""


app.add_typer(data_app, name="data")
app.add_typer(play_app, name="play")


def main() -> None:
    """Run the command-line application."""
    app()
