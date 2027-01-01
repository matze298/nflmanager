"""Validate simple single-play rules against consecutive local PBP observations."""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, TypedDict

import duckdb

from nfl_manager.data.play_config import DEFAULT_CONFIG
from nfl_manager.interfaces.play import SnapError, SnapState
from nfl_manager.rules.transition import apply_transition

if TYPE_CHECKING:
    from pathlib import Path


class ReplayReport(TypedDict):
    """Summary of observed transition replay and source provenance."""

    first_year: int
    last_year: int
    source_files: list[dict[str, object]]
    counts: dict[str, int]
    disagreements: list[dict[str, object]]
    disagreement_count: int
    disagreement_fields: dict[str, int]
    source_rows: int
    exclusion_counts: dict[str, int]


def replay_transitions(  # ruff: ignore[complex-structure, too-many-branches, too-many-locals, too-many-statements] -- one ordered replay pass avoids materializing intermediate snapshots.
    source_dir: Path, *, first_year: int = DEFAULT_CONFIG.first_season, last_year: int = 2026
) -> ReplayReport:
    """Replay supported ordinary transitions against the immediately following PBP row.

    Rows are ordered by game and play id before any eligibility filtering. Thus penalties,
    timeouts, special teams, and other intervening rows prevent a later state from being
    mistaken for the immediate next snap.

    Returns:
        Counts, source hashes, and IDs and states for every disagreement.

    Raises:
        SnapError: The year range is invalid, files are missing, or PBP cannot be read.
    """
    if first_year < DEFAULT_CONFIG.first_season or last_year < first_year:
        message = f"Season range must begin at {DEFAULT_CONFIG.first_season} and be ordered."
        raise SnapError(message)
    paths = [source_dir / f"play_by_play_{year}.parquet" for year in range(first_year, last_year + 1)]
    missing = [path.name for path in paths if not path.is_file()]
    if missing:
        message = f"Missing play files: {', '.join(missing)}."
        raise SnapError(message)
    source_files: list[dict[str, object]] = [
        {"season": first_year + index, "file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        for index, path in enumerate(paths)
    ]
    try:
        excluded_rows = duckdb.execute(
            """SELECT count(*),
                      count(*) FILTER (WHERE season_type <> 'REG'),
                      count(*) FILTER (WHERE season_type = 'REG' AND NOT (qtr BETWEEN 1 AND 4)),
                      count(*) FILTER (WHERE season_type = 'REG' AND
                        (coalesce(penalty, 0) <> 0 OR coalesce(play_deleted, 0) <> 0 OR
                         coalesce(play_type, '') = 'no_play' OR coalesce(qb_spike, 0) <> 0 OR
                         coalesce(qb_kneel, 0) <> 0)),
                      count(*) FILTER (WHERE season_type = 'REG' AND qtr BETWEEN 1 AND 4 AND
                        (down IS NULL OR down NOT BETWEEN 1 AND 4 OR ydstogo IS NULL OR ydstogo <= 0 OR
                         yardline_100 IS NULL OR yardline_100 NOT BETWEEN 1 AND 99 OR
                         posteam IS NULL OR defteam IS NULL OR yards_gained IS NULL)),
                      count(*) FILTER (WHERE season_type = 'REG' AND qtr BETWEEN 1 AND 4 AND
                        coalesce(play_type, '') <> 'no_play' AND coalesce(penalty, 0) = 0 AND
                        coalesce(play_deleted, 0) = 0 AND coalesce(qb_spike, 0) = 0 AND
                        coalesce(qb_kneel, 0) = 0 AND NOT
                        ((coalesce(qb_dropback, 0) = 1 AND
                          (coalesce(rush_attempt, 0) = 0 OR coalesce(qb_scramble, 0) = 1)) OR
                         (coalesce(rush_attempt, 0) = 1 AND coalesce(qb_dropback, 0) = 0)))
               FROM read_parquet(?) WHERE season BETWEEN ? AND ?""",
            [[str(path) for path in paths], first_year, last_year],
        ).fetchone()
        if excluded_rows is None:
            message = "Cannot count source play rows."
            raise SnapError(message)
        rows = duckdb.execute(
            """WITH all_rows AS (
                 SELECT season, game_id, play_id, season_type, qtr, down, ydstogo, yardline_100,
                        half_seconds_remaining, score_differential, posteam, defteam, yards_gained,
                        coalesce(interception, 0) AS interception, coalesce(fumble_lost, 0) AS fumble_lost,
                        coalesce(touchdown, 0) AS touchdown, coalesce(safety, 0) AS safety,
                        coalesce(penalty, 0) AS penalty, coalesce(play_deleted, 0) AS play_deleted,
                        coalesce(play_type, '') AS play_type, coalesce(qb_spike, 0) AS qb_spike,
                        coalesce(qb_kneel, 0) AS qb_kneel, coalesce(qb_dropback, 0) AS qb_dropback,
                        coalesce(rush_attempt, 0) AS rush_attempt, coalesce(qb_scramble, 0) AS qb_scramble,
                        lead(play_id) OVER (PARTITION BY game_id ORDER BY play_id) AS next_play_id,
                        lead(qtr) OVER (PARTITION BY game_id ORDER BY play_id) AS next_qtr,
                        lead(down) OVER (PARTITION BY game_id ORDER BY play_id) AS next_down,
                        lead(ydstogo) OVER (PARTITION BY game_id ORDER BY play_id) AS next_ydstogo,
                        lead(yardline_100) OVER (PARTITION BY game_id ORDER BY play_id) AS next_yardline,
                        lead(posteam) OVER (PARTITION BY game_id ORDER BY play_id) AS next_posteam,
                        lead(score_differential) OVER (PARTITION BY game_id ORDER BY play_id) AS next_score,
                        lead(CASE WHEN season_type = 'REG' AND qtr BETWEEN 1 AND 4 AND down BETWEEN 1 AND 4
                                  AND ydstogo > 0 AND yardline_100 BETWEEN 1 AND 99
                                  AND posteam IS NOT NULL AND yards_gained IS NOT NULL
                                  AND coalesce(play_type, '') <> 'no_play' AND coalesce(penalty, 0) = 0
                                  AND coalesce(play_deleted, 0) = 0 AND coalesce(qb_spike, 0) = 0
                                  AND coalesce(qb_kneel, 0) = 0
                                  AND ((coalesce(qb_dropback, 0) = 1 AND
                                        (coalesce(rush_attempt, 0) = 0 OR coalesce(qb_scramble, 0) = 1))
                                    OR (coalesce(rush_attempt, 0) = 1 AND coalesce(qb_dropback, 0) = 0))
                                  THEN 1 ELSE 0 END)
                          OVER (PARTITION BY game_id ORDER BY play_id) AS next_is_clean_snap
                 FROM read_parquet(?) WHERE season BETWEEN ? AND ?
               ) SELECT * FROM all_rows WHERE season_type = 'REG' AND qtr BETWEEN 1 AND 4
                 AND down BETWEEN 1 AND 4 AND ydstogo > 0 AND yardline_100 BETWEEN 1 AND 99
                 AND posteam IS NOT NULL AND defteam IS NOT NULL AND yards_gained IS NOT NULL
                 AND play_type <> 'no_play' AND penalty = 0 AND play_deleted = 0
                 AND qb_spike = 0 AND qb_kneel = 0
                 AND ((qb_dropback = 1 AND (rush_attempt = 0 OR qb_scramble = 1))
                   OR (rush_attempt = 1 AND qb_dropback = 0))
               ORDER BY season, game_id, play_id""",
            [[str(path) for path in paths], first_year, last_year],
        ).fetchall()
    except duckdb.Error as error:
        message = f"Cannot replay local play files: {error}"
        raise SnapError(message) from error

    counts = dict.fromkeys(
        (
            "eligible",
            "ordinary",
            "terminal",
            "unsupported",
            "no_next_row",
            "intervening_row",
            "compared",
            "matched",
            "disagreed",
            "terminal_compared",
            "terminal_matched",
            "touchdown_observed",
            "safety_observed",
        ),
        0,
    )
    disagreements: list[dict[str, object]] = []
    disagreement_fields = dict.fromkeys(
        ("down", "yards_to_go", "yardline_100", "possession_changed", "terminal_flag"), 0
    )
    for row in rows:
        counts["eligible"] += 1
        season, game_id, play_id = int(row[0]), str(row[1]), int(row[2])
        down, distance, yardline = int(row[5]), int(row[6]), int(row[7])
        turnover = bool(row[13] or row[14])
        touchdown, safety = bool(row[15]), bool(row[16])
        if touchdown:
            counts["touchdown_observed"] += 1
        if safety:
            counts["safety_observed"] += 1
        if turnover:
            counts["unsupported"] += 1
            continue
        try:
            transition = apply_transition(
                SnapState(down, distance, yardline, int(row[4]), int(row[8] or 0), int(row[9] or 0)),
                yards_gained=int(row[12]),
                turnover=turnover,
                touchdown=touchdown,
            )
        except SnapError:
            counts["unsupported"] += 1
            continue
        if transition["terminal"]:
            counts["terminal"] += 1
            terminal_matches = (transition["scoring_side"] == "offense" and touchdown) or (
                transition["scoring_side"] == "defense" and safety
            )
            counts["terminal_compared"] += 1
            counts["terminal_matched"] += int(terminal_matches)
            counts["matched" if terminal_matches else "disagreed"] += 1
            if not terminal_matches:
                disagreement_fields["terminal_flag"] += 1
                disagreements.append(
                    {
                        "season": season,
                        "game_id": game_id,
                        "play_id": play_id,
                        "expected": {"terminal": True, "scoring_side": transition["scoring_side"]},
                        "observed": {"touchdown": touchdown, "safety": safety},
                    }
                )
            continue
        if touchdown or safety:
            counts["terminal_compared"] += 1
            counts["disagreed"] += 1
            disagreement_fields["terminal_flag"] += 1
            disagreements.append(
                {
                    "season": season,
                    "game_id": game_id,
                    "play_id": play_id,
                    "expected": {"terminal": False},
                    "observed": {"touchdown": touchdown, "safety": safety},
                }
            )
            continue
        counts["ordinary"] += 1
        if row[25] is None:
            counts["no_next_row"] += 1
            continue
        # A non-adjacent eligible snap is never substituted for an intervening PBP event.
        next_is_snap = bool(row[32]) and row[27] is not None and row[28] is not None and row[29] is not None
        if not next_is_snap:
            counts["intervening_row"] += 1
            continue
        predicted = transition["next_state"]
        if predicted is None:
            counts["unsupported"] += 1
            continue
        possession_changed = str(row[10]) != str(row[30])
        actual_down = int(row[27])
        actual_distance = int(row[28])
        # Compare down, distance, field position, and possession; clock and score are not modeled.
        actual_yardline = int(row[29])
        expected_possession_changed = bool(transition["possession_changed"])
        agrees = (
            actual_down == predicted["down"]
            and actual_distance == predicted["yards_to_go"]
            and actual_yardline == predicted["yardline_100"]
            and possession_changed == expected_possession_changed
        )
        counts["compared"] += 1
        counts["matched" if agrees else "disagreed"] += 1
        if not agrees:
            disagreement_fields["down"] += int(actual_down != predicted["down"])
            disagreement_fields["yards_to_go"] += int(actual_distance != predicted["yards_to_go"])
            disagreement_fields["yardline_100"] += int(actual_yardline != predicted["yardline_100"])
            disagreement_fields["possession_changed"] += int(possession_changed != expected_possession_changed)
            disagreements.append(
                {
                    "season": season,
                    "game_id": game_id,
                    "play_id": play_id,
                    "next_play_id": int(row[25]),
                    "expected": dict(predicted),
                    "observed": {
                        "down": actual_down,
                        "yards_to_go": actual_distance,
                        "yardline_100": actual_yardline,
                        "possession_changed": possession_changed,
                    },
                }
            )
    return {
        "first_year": first_year,
        "last_year": last_year,
        "source_files": source_files,
        "counts": counts,
        "disagreements": disagreements,
        "disagreement_count": len(disagreements),
        "disagreement_fields": disagreement_fields,
        "source_rows": int(excluded_rows[0]),
        "exclusion_counts": {
            "non_regular_season": int(excluded_rows[1]),
            "overtime_or_non_regulation": int(excluded_rows[2]),
            "penalty_deleted_no_play_spike_or_kneel": int(excluded_rows[3]),
            "missing_or_invalid_snap_state": int(excluded_rows[4]),
            "not_supported_rush_or_dropback": int(excluded_rows[5]),
        },
    }


def write_replay_report(
    source_dir: Path,
    output: Path,
    *,
    first_year: int = DEFAULT_CONFIG.first_season,
    last_year: int = 2026,
) -> ReplayReport:
    """Write a deterministic JSON report for a local transition replay.

    Returns:
        The report written to ``output``.
    """
    report = replay_transitions(source_dir, first_year=first_year, last_year=last_year)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report
