# Play Model Shrinkage Validation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Select call and outcome shrinkage independently on 2016–2017, then report 2018–2026 scores and paired game-bootstrap uncertainty.

**Architecture:** Keep `evaluate` as the orchestration and JSON-report entry point. Parameterize the existing scoring functions by `k`, reuse each training fit across candidates, and retain paired per-game losses for deterministic season-stratified bootstrap intervals.

**Tech Stack:** Python, DuckDB, pytest, uv, prek.

**Spec:** [docs/superpowers/specs/2026-12-28-play-model-shrinkage-validation-design.md](../specs/2026-12-28-play-model-shrinkage-validation-design.md)

## Global Constraints

- Compare `k = 10, 50, 200` using validation seasons 2016 and 2017.
- Fit 2016 with 1999–2015, then 2017 with 1999–2016.
- Select call and outcome `k` independently by total Brier loss divided by total scored plays; break exact ties toward larger `k`.
- Freeze selected values before evaluating 2018–2026; 2026 is provisional.
- Define paired deltas as context minus baseline; use 10,000 bootstrap replicates, seed `20261228`, sorted `(season, game_id)` keys, and 95% percentile intervals stratified by season.
- Keep eligibility, features, event precedence, parent rates, score definitions and raw-data Git exclusions unchanged.

## Review Focus

- An empty or missing 2016 or 2017 fold must fail clearly; test the empty validation fold.
- Exact candidate-score ties must select larger `k`; test tied candidates.
- Unequal fold play counts must yield pooled-play weighting; test a known pooled score.
- Call and outcome winners can differ; test independent selection.
- Paired bootstrap must keep game losses paired and be reproducible; test fixed-seed output and context-minus-baseline sign.

---

### Task 1: Tune call and outcome shrinkage on rolling validation folds

**Files:**
- Modify: `src/nfl_manager/data/play_model.py`
- Test: `tests/nfl_manager/data/test_play_model.py`

**Interfaces:**
- Consumes: `evaluate(source_dir, output, *, first_year, last_year)` and current row/filter/model definitions.
- Produces: the existing `EvaluationReport` entry point with validation details, separate selected `k` values, and evaluation scoring using the selected values.

- [ ] **Step 1: Write tests** named `test_evaluate_selects_call_and_outcome_k_independently`, `test_validation_uses_pooled_play_weighting`, `test_validation_ties_choose_larger_k`, and `test_evaluate_requires_both_validation_folds`. Assert the exact validation seasons, training cutoffs, candidate set, selected values, counts, and tie behavior.
- [ ] **Step 2: Run the focused tests** with `uv run pytest tests/nfl_manager/data/test_play_model.py -q`; confirm the new expectations fail against the current evaluator.
- [ ] **Step 3: Parameterize call and outcome scoring by `k`** and add independent pooled candidate selection for 2016 and 2017. Fit each fold once and reuse its counts across candidates.
- [ ] **Step 4: Run the focused tests** and confirm all validation-selection expectations pass.

### Task 2: Report selected-model scores and paired game uncertainty

**Files:**
- Modify: `src/nfl_manager/data/play_model.py`
- Modify: `tests/nfl_manager/data/test_play_model.py`
- Modify: `docs/app/play-model.md`
- Modify: `docs/research/play-model-evaluation.md`

**Interfaces:**
- Consumes: Task 1's selected call and outcome shrinkage values and existing per-season scoring path.
- Produces: season and pooled scores for baselines and selected contextual models, plus paired uncertainty summaries for call and outcome Brier deltas.

- [ ] **Step 1: Write tests** named `test_evaluate_reports_paired_game_bootstrap_intervals` and `test_game_bootstrap_is_deterministic_and_paired`. Assert negative deltas favor context, fixed-seed repeatability, 10,000 replicates, and one paired resampling of game-level call and outcome loss sums.
- [ ] **Step 2: Run the focused tests** and confirm bootstrap/report assertions fail before implementation.
- [ ] **Step 3: Add paired per-game loss aggregation and season-stratified percentile bootstrap** with 10,000 replicates and seed `20261228`; sort game keys before sampling and preserve play-weighted pooled deltas.
- [ ] **Step 4: Add pooled baseline/selected-context scores and uncertainty summaries** to JSON; update the CLI description if needed and document selection, score interpretation, provisional 2026, and the interval's conditioning limits.
- [ ] **Step 5: Run focused tests** and confirm report shape, interval determinism and documentation values align with the protocol.
- [ ] **Step 6: Run the evaluator on the local 1999–2026 archive** with `uv run nflmanager data play-model-evaluate --source-dir data/raw/pbp --output data/derived/pbp/model-evaluation.json`; confirm it reports the selected values, all 2018–2026 seasons, pooled scores, and paired uncertainty. Keep the generated report ignored with the raw data.

### Task 3: Full project verification

**Files:**
- Verify all changed files; no additional files expected.

**Interfaces:**
- Consumes: completed implementation and updated documentation.
- Produces: passing configured hooks, coverage suite, lock check, and import-linter check if imports changed.

- [ ] **Step 1: Run** `uv run prek run --all-files` and fix failures.
- [ ] **Step 2: Run** `uv run pytest --cov` and fix failures.
- [ ] **Step 3: Run** `uv lock --check`.
- [ ] **Step 4: If imports changed, run** `PYTHONPATH=src uv run import-linter lint`.
- [ ] **Step 5: Inspect** `git diff --check` and `git status --short`; do not commit unless all required checks pass.
