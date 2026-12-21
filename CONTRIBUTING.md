# Contributing

Thank you for helping improve the CarVach open-source tools. This guide covers setup, the change workflow and the rules every contribution must follow.

## Ground rules

* **No real vehicle data.** Do not add, attach or paste real logs, DBC/ARXML files, VINs, locations or anything under an NDA, in code, tests, issues or pull requests. Use `cvsynth` to generate data, or write a small fixture by hand.
* **Offline.** The tools must not make network calls or collect usage data.
* **Licence.** Contributions are made under the Apache License 2.0. Every source file starts with the licence header shown in [CLAUDE.md](CLAUDE.md). New dependencies should be MIT, BSD or Apache 2.0; open an issue first for anything else.
* **Contributor licence agreement.** A CLA will be required before outside contributions are accepted (it lets CarVach keep offering paid editions of code that outsiders contribute to). Until it is published, outside pull requests cannot be merged.

## Setup

```bash
git clone <repository> && cd carvach-tools
uv sync --all-packages --group dev
uv run pytest
```

Without uv: create a virtual environment, then `pip install -e packages/synthdata -e packages/log-analyser pytest pytest-cov ruff mypy types-PyYAML mkdocs-material`.

## Making a change

1. Open or pick an issue describing the change.
2. Create a branch from `main`: `feature/<short-name>` or `fix/<short-name>`.
3. Write the code and tests. Run the checks:
   ```bash
   uv run ruff check . && uv run ruff format --check .
   uv run mypy
   uv run pytest --cov
   uv run python scripts/check_headers.py
   uv run python scripts/gen_cli_docs.py --check
   uv run mkdocs build --strict
   ```
4. Update the docs that describe the change, add a line under **Unreleased** in [CHANGELOG.md](CHANGELOG.md), and record significant design decisions as an ADR in [docs/adr](docs/adr/README.md).
5. Open a pull request using the template. A maintainer reviews and merges.

## Code style

* Python 3.11+, type hints on every function, Ruff formatting (line length 120).
* Keep randomness seeded and outputs deterministic.
* Prefer small, readable functions and plain names. Comments explain why, not what.
* User-facing text in British English.

## Reporting bugs

Use the bug report template. Include the command you ran, the tool version (`cvsynth --version`, `cvlog --version`) and a synthetic or redacted reproduction. Security issues: see [SECURITY.md](SECURITY.md).
