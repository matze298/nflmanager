# NFL Manager

The current package provides a [command-line interface](docs/app/cli.md).
The [documentation guide](DOCS.md) separates current behavior, research and plans.

## Setup

Install uv 0.12.3 or newer. From a Git checkout, set up Python 3.14 and local hooks.

```console
uv run --script setup.py
uv run nflmanager --version
```

## Development

```console
uv run prek run --all-files
uv run pytest --cov
uv lock --check
uv run import-linter lint
```

## Template updates

The weekly Copier workflow can also run manually. Enable pull request creation
for GitHub Actions. To trigger checks automatically, configure COPIER_UPDATE_TOKEN
with repository contents and pull request write access. Otherwise, checks may need
manual approval. Review template changes before merging.
