# NFL Manager

The current package provides a [command-line interface](docs/app/cli.md).
The [documentation guide](DOCS.md) separates current behavior, research and plans.

## Setup

Install uv 0.12.3 or newer. From a Git checkout, set up Python 3.14 and local hooks.

```console
uv run --script setup.py
uv run nflmanager --version
```

## Play against the computer

With the [play archive](docs/app/play-data.md) downloaded, run
`uv run nflmanager play matchup --seed 42`. You call the offense and
the computer responds. Each side gets two untimed possessions by default.
See the [matchup guide](docs/app/cli.md#play-a-matchup) for rules and replay.

## Play an offensive drive

With the [play archive](docs/app/play-data.md) downloaded, run
`uv run nflmanager play drive --seed 42`. Choose a rush or dropback on
each down. See the [drive guide](docs/app/cli.md#play-an-offensive-drive)
for controls and replay.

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
