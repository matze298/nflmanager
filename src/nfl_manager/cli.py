"""Command-line entry point for NFL Manager."""

from argparse import ArgumentParser
from importlib.metadata import version


def main() -> None:
    """Display available commands or the installed version."""
    parser = ArgumentParser(prog="nflmanager", description="NFL Manager simulation tools")
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('nfl-manager')}")
    parser.parse_args()
    parser.print_help()
