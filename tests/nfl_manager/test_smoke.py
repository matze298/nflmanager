"""CLI smoke tests."""

import runpy
import sys
from importlib.metadata import version

import pytest

HELP_EXIT_CODE = 2


@pytest.mark.parametrize("args", [[], ["--version"]])
def test_cli(args: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """The CLI shows help by default and reports the installed version on request."""
    # GIVEN a module invocation
    monkeypatch.setattr(sys, "argv", ["nflmanager", *args])
    # WHEN running the CLI
    if args:
        with pytest.raises(SystemExit) as exit_info:
            runpy.run_module("nfl_manager", run_name="__main__")
        assert exit_info.value.code == 0
    else:
        with pytest.raises(SystemExit) as exit_info:
            runpy.run_module("nfl_manager", run_name="__main__")
        assert exit_info.value.code == HELP_EXIT_CODE
    # THEN the requested information is shown
    output = capsys.readouterr().out
    if args:
        assert output.startswith(f"nflmanager {version('nfl-manager')}")
    else:
        assert "NFL Manager simulation tools" in output
