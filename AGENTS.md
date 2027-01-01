# Agent instructions

## Project context

- Model NFL roster, financial and game decisions using the [architecture](docs/plans/architecture.md).
- Keep simulation headless and random seeds explicit. Separate observations from hidden abilities.
- Record data provenance and enforce historical cutoffs. Keep raw datasets out of Git.

## Documentation

Follow [DOCS.md](DOCS.md). Keep package code in src/nfl_manager and tests in tests/nfl_manager.

## Game entry points

- Until distinct game modes are supported, expose only the complete game mode as a user-facing entry point. Keep drive-level play-through as an internal simulation building block, not a separate CLI mode.

## Development

- Before committing or pushing, verify the checkout has the repository's `pyproject.toml` and lockfile and an installed pre-commit hook. If the supplied workspace is incomplete, restore a writable Git worktree from the repository remote or an available bundle, then fetch the current branch through an available connected source. Run the configured hooks and fix all failures. If a check depends on an external service that is unreachable, report the failure and confirm CI runs that check before pushing.

- Use uv to manage the environment and dependencies. Update `pyproject.toml` first and use uv to update `uv.lock`; do not edit the lockfile by hand.
- Use type hints, Ruff, and ty. Keep intentional Ruff and ty suppressions inline beside the affected code with a short reason; avoid broad ignores that hide unrelated findings.
- Use Google-style docstrings for public functions and classes.
- Use pytest for behavior implemented by this project. Mirror source paths under `tests/`, prefer fixed local fixtures at external boundaries, and do not test third-party or standard-library behavior.
- Structure behavior tests with separate `# GIVEN`, `# WHEN`, and `# THEN` comments; keep each comment concise and specific.
- Keep comments concise and focused on why the code or decision needs explanation.
- Prefer tests of this project's behavior over tests that restate dependency behavior.
- Run `uv run prek run --all-files`, `uv run pytest --cov`, and `uv lock --check` before committing.
- Run `uv run import-linter lint` when changing imports; in application mode, prefix it with `PYTHONPATH=src`.
- Use `uv tree` to inspect resolved dependencies. Declare direct runtime imports in the owning project's dependencies.
- Keep Import Linter contracts and workspace cycle checks aligned with the package structure and allowed dependency direction.
- Keep generated artifacts, credentials, downloaded datasets, and private model files out of Git.
- Do not merge template update PRs automatically; review their diff and run project checks first.
