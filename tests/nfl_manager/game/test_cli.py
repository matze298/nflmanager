"""Tests for the interactive drive command."""

from __future__ import annotations

from typing import TYPE_CHECKING

from typer.testing import CliRunner

from nfl_manager import cli
from nfl_manager.data.play_config import DEFAULT_CONFIG
from nfl_manager.data.play_interfaces import PlayRecord
from nfl_manager.game import cli as game_cli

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


def test_drive_cli_reprompts_invalid_input_and_reports_replay_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An invalid choice does not consume a snap before the completed drive."""
    # GIVEN a tiny fitted training fixture and one local source file identity
    source_dir = tmp_path / "pbp"
    source_dir.mkdir()
    (source_dir / "play_by_play_1999.parquet").write_bytes(b"fixture snapshot")
    monkeypatch.setattr(game_cli, "load_play_records", lambda *_args, **_kwargs: _records())
    # WHEN invalid input is followed by a rush call
    result = CliRunner().invoke(
        cli.app,
        ["play", "drive", "--seed", "42", "--source-dir", str(source_dir)],
        input="x\nr\n",
    )
    # THEN the command prompts again and records the touchdown and replay metadata
    assert result.exit_code == 0, result.output
    assert "1st & 10 · own 25 · Rush [r] / Dropback [d] / Quit [q]" in result.output
    assert "Choose r, d, or q." in result.output
    assert "Drive complete: touchdown" in result.output
    assert "training_cutoff=1999" in result.output
    assert "model_version=whole-play-hierarchical-v3-censored-td-gain" in result.output
    assert 'calls=["rush"]' in result.output


def test_drive_cli_quit_returns_incomplete_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Quit before the first snap returns an incomplete drive summary."""
    # GIVEN an available local fixture archive
    source_dir = tmp_path / "pbp"
    source_dir.mkdir()
    (source_dir / "play_by_play_1999.parquet").write_bytes(b"fixture snapshot")
    monkeypatch.setattr(game_cli, "load_play_records", lambda *_args, **_kwargs: _records())
    # WHEN the manager quits at the opening prompt
    result = CliRunner().invoke(
        cli.app,
        ["play", "drive", "--seed", "42", "--source-dir", str(source_dir)],
        input="q\n",
    )
    # THEN the command says the drive is incomplete and contains no calls
    assert result.exit_code == 0, result.output
    assert "Drive incomplete: manager quit or input ended" in result.output
    assert "calls=[]" in result.output


def test_spot_label_uses_offense_relative_field_position() -> None:
    """Prompts distinguish own territory, midfield, and opponent territory."""
    # GIVEN yardlines on both sides of midfield and at midfield
    # WHEN prompt spot labels are formatted
    labels = [game_cli._spot_label(value) for value in (75, DEFAULT_CONFIG.field_midfield, 2)]  # ruff: ignore[private-member-access] -- test both field sides.
    # THEN each label uses the correct offense-relative distance
    assert labels == ["own 25", "midfield", "opponent 2"]
