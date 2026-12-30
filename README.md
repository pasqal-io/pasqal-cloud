# pasqal-cloud

`pasqal-cloud` is a Python package to run quantum sequences on [Pasqal](https://www.pasqal.com/) neutral atom quantum computers.

It implements the Pulser [`RemoteConnection`](https://docs.pasqal.com/pulser/) interface so any sequence written with Pulser can be submitted to Pasqal QPUs and emulators.

## Version Support & Deprecation Timeline

| Version | Release Date | End of Support |
|---------|--------------|----------------|
| 0.20.7  | 2026-01-13   | 2027-01-13     |
| 0.20.8  | 2026-01-30   | 2027-01-30     |
| 0.21.0  | 2026-02-25   | 2027-02-25     |
| 0.22.0  | 2026-03-17   | 2027-03-17     |
| 0.23.0  | 2026-06-30   | 2027-03-30     |
| 0.24.0  | 2026-09-07   | 2027-09-07     |
| 0.25.0  | 2026-12-01   | 2027-12-01     |

## Getting started

To install the latest release of the `pasqal-cloud` (formerly pasqal-sdk), have Python 3.11 or higher installed, then
use pip:

```bash
pip install pasqal-cloud
```

### Development

This project uses [`uv`](https://docs.astral.sh/uv/) (0.13.6 or higher) to manage dependencies and environments.
After cloning this repository, install the package in editable mode with its development requirements:

```bash
uv sync
```

Run the test suite and the type checker:

```bash
uv run pytest
uv run mypy
```

We use pre-commit hooks to enforce some code linting, install them with:

```bash
uv run pre-commit install
```

### Releasing

The version is computed from the git tags. Every merge to `main` publishes a development version to TestPyPI.
To release a new version:

1. In a pull request, rename the `Next release` section of `CHANGELOG.md` to the new version, e.g. `[1.2.3]`.
2. Once merged, tag the commit on `main` to publish to PyPI and create the GitHub release:

```bash
git tag 1.2.3
git push origin 1.2.3
```

## Basic usage

For an overview of how to use each library, please refer to

- [The `pasqal-cloud` README](https://pasqal-io.github.io/pasqal-cloud/latest/getting-started/)
