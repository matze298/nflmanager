"""Tests for the interactive matchup command."""

from __future__ import annotations

from typing import TYPE_CHECKING

from typer.testing import CliRunner

from nfl_manager import cli
from nfl_manager.data.play_interfaces import PlayRecord
from nfl_manager.game import setup as game_setup

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _records() -> list[PlayRecord]:
    return [
        PlayRecord(
            season=1999,
            game_id="fixture",
            play_id=1,
            down=1,
            yards_to_go=10,
            yardline_100=75,
            quarter=1,
            half_seconds_remaining=1800,
            score_differential=0,
            call=call,
            yards_gained=80,
            complete_pass=call == "dropback",
            sack=False,
            scramble=False,
            interception=False,
            fumble_lost=False,
            touchdown=True,
        )
        for call in ("rush", "dropback")
    ]


def test_matchup_cli_reprompts_invalid_input_and_reports_replay_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An invalid choice does not consume a snap before the completed matchup."""
    # GIVEN a tiny fitted training fixture and one local source file identity
    source_dir = tmp_path / "pbp"
    source_dir.mkdir()
    (source_dir / "play_by_play_1999.parquet").write_bytes(b"fixture snapshot")
    monkeypatch.setattr(game_setup, "load_play_records", lambda *_args, **_kwargs: _records())
    # WHEN invalid input is followed by a rush call
    result = CliRunner().invoke(
        cli.app,
        ["play", "matchup", "--seed", "42", "--source-dir", str(source_dir)],
        input="x\nr\n",
    )
    # THEN the command prompts again and records the touchdown and replay metadata
    assert result.exit_code == 0, result.output
    assert (
        "Q1 15:00 · Score 0-0 · Timeouts 3-3 · 1st & 10 · own 25 · Rush [r] / Dropback [d] / Quit [q]"
    ) in result.output
    assert "punt [p] is only on fourth down, field goal [f] is shown when available." in result.output
    assert "Matchup incomplete:" in result.output
    assert "training_cutoff=1999" in result.output
    assert "model_version=whole-play-hierarchical-v3-censored-td-gain" in result.output
    assert '"calls": ["rush"]' in result.output


def test_matchup_cli_quit_returns_incomplete_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Quit before the first snap returns an incomplete matchup summary."""
    # GIVEN an available local fixture archive
    source_dir = tmp_path / "pbp"
    source_dir.mkdir()
    (source_dir / "play_by_play_1999.parquet").write_bytes(b"fixture snapshot")
    monkeypatch.setattr(game_setup, "load_play_records", lambda *_args, **_kwargs: _records())
    # WHEN the manager quits at the opening prompt
    result = CliRunner().invoke(
        cli.app,
        ["play", "matchup", "--seed", "42", "--source-dir", str(source_dir)],
        input="q\n",
    )
    # THEN the command says the matchup is incomplete and contains no calls
    assert result.exit_code == 0, result.output
    assert "Matchup incomplete: manager quit or input ended" in result.output
    assert " wins." not in result.output
    assert "Tie." not in result.output
    assert '"calls": []' in result.output


def test_matchup_cli_eof_returns_incomplete_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """End of input before the first snap returns an incomplete summary."""
    # GIVEN an available local fixture archive
    source_dir = tmp_path / "pbp"
    source_dir.mkdir()
    (source_dir / "play_by_play_1999.parquet").write_bytes(b"fixture snapshot")
    monkeypatch.setattr(game_setup, "load_play_records", lambda *_args, **_kwargs: _records())
    # WHEN standard input ends at the opening prompt
    result = CliRunner().invoke(
        cli.app,
        ["play", "matchup", "--seed", "42", "--source-dir", str(source_dir)],
        input="",
    )
    # THEN the command reports an incomplete matchup without a verdict
    assert result.exit_code == 0, result.output
    assert "Matchup incomplete: manager quit or input ended" in result.output
    assert " wins." not in result.output
    assert "Tie." not in result.output


def test_matchup_cli_runs_opponent_and_reports_tie(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The automated opponent plays immediately and the final tie is valid."""
    # GIVEN an available local fixture archive with a touchdown donor
    source_dir = tmp_path / "pbp"
    source_dir.mkdir()
    (source_dir / "play_by_play_1999.parquet").write_bytes(b"fixture snapshot")
    monkeypatch.setattr(game_setup, "load_play_records", lambda *_args, **_kwargs: _records())
    # WHEN one manager call completes a one-possession-per-side matchup
    result = CliRunner().invoke(
        cli.app,
        ["play", "matchup", "--seed", "42", "--source-dir", str(source_dir)],
        input="r\n",
    )
    # THEN the opponent's play, tied result, and replay identity are displayed
    assert result.exit_code == 0, result.output
    assert "Opponent plays:" in result.output
    assert "Matchup incomplete:" in result.output
    assert '"owner": "Opponent"' in result.output
    manager_play = result.output.index("Play 1:")
    opponent_header = result.output.index("Opponent plays:")
    opponent_play = result.output.index("Play 1:", opponent_header)
    final_score = result.output.index("Score: Manager")
    assert manager_play < opponent_header < opponent_play < final_score
