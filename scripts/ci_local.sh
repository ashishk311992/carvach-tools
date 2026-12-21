#!/usr/bin/env bash
# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
#
# Run the same checks as .github/workflows/ci.yml on this machine, for when
# GitHub Actions is unavailable. Needs uv. Usage: scripts/ci_local.sh [python versions...]
# Default versions: 3.11 3.12 3.13. Set CARVACH_BLOCKED_TERMS to run the
# confidential-term scan; install gitleaks to run the secret scan.
set -euo pipefail
cd "$(dirname "$0")/.."
export UV_FROZEN=1 NO_MKDOCS_2_WARNING=1
versions=("${@:-3.11 3.12 3.13}")
read -r -a versions <<< "${versions[*]}"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

step() { printf '\n== %s\n' "$*"; }

step "Lint, types, headers, CLI docs"
uv sync -q --all-packages --group dev
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run python scripts/check_headers.py
uv run python scripts/gen_cli_docs.py --check

for v in "${versions[@]}"; do
  step "Tests on Python $v"
  UV_PROJECT_ENVIRONMENT="$tmp/venv-$v" uv run -q --all-packages --group dev --python "$v" \
    pytest -q -p no:cacheprovider --cov --cov-fail-under=80
done

step "Docs build"
uv run mkdocs build --strict -q --site-dir "$tmp/site"

step "Build packages and run the quick start from the wheels"
uv build -q --all-packages --out-dir "$tmp/dist"
uv venv -q "$tmp/wheeltest"
uv pip install -q --python "$tmp/wheeltest" "$tmp"/dist/*.whl
bin="$tmp/wheeltest/bin"
[ -d "$bin" ] || bin="$tmp/wheeltest/Scripts"
(
  cd "$tmp"
  "$bin/cvsynth" new-scenario city-ev --out city.yaml
  "$bin/cvsynth" generate city.yaml --seed 1 --vehicles 2 --days 1 --out data > /dev/null
  "$bin/cvsynth" validate data > /dev/null
  "$bin/cvlog" ingest data/can data/dlt --dbc data/demo.dbc --out events.parquet
  "$bin/cvlog" report events.parquet --rules demo-dbc --out report.html
)

step "Secret scan"
if command -v gitleaks > /dev/null; then
  gitleaks git --redact --no-banner --exit-code 1 .
else
  echo "gitleaks not installed; skipped"
fi

step "Confidential-term scan"
uv run python scripts/check_confidential.py

step "All checks passed"
