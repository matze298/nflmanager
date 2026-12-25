# NFL Manager

NFL Manager is a research-first NFL franchise simulator. See the [vision](docs/vision.md) and [architecture](docs/architecture.md). This initial package provides a CLI and development tooling.

## Setup


Install uv 0.12.3 or newer, then bootstrap the environment and local Git hooks:

```console
uv run --script setup.py
```

Check the installation with `uv run nflmanager --version`.

## Template updates

The `template-update` workflow checks for a newer tagged template release each Monday and can also be started from the Actions tab. When Copier produces changes, it opens or updates a pull request on `automation/copier-template-update`; review and merge that PR yourself.

In repository settings, enable **Allow GitHub Actions to create and approve pull requests**. The workflow uses `GITHUB_TOKEN` by default. To have update PR checks start automatically, add a repository secret named `COPIER_UPDATE_TOKEN` containing a fine-grained personal access token or GitHub App token with contents and pull-request write access. GitHub may hold checks from the built-in token for approval, depending on repository policy.


## Development

```console
uv run prek run --all-files
uv run pytest --cov
uv lock --check
uv run import-linter lint

```

The project uses Python 3.14 or newer. The selected project structure is `package`. Use `uv tree` to inspect the resolved dependency tree. `ty` checks undeclared direct imports when the dependency check is enabled.

## Project-specific guidance

Keep project architecture, data handling, deployment, and agent policies in `AGENTS.md` and the relevant package README. Optional packages and platform-specific package sources belong in this project's `pyproject.toml`.
