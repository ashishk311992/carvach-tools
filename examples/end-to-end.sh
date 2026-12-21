#!/usr/bin/env bash
# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
#
# The getting-started walk-through in one script: generate two synthetic runs,
# analyse them, compare them and write a report. Output goes to examples/output/.
# Run from the repository root with both packages installed (or under `uv run`).
set -euo pipefail

OUT="${1:-examples/output}"
mkdir -p "$OUT"

cvsynth new-scenario city-ev --out "$OUT/city.yaml" --force
cvsynth generate "$OUT/city.yaml" --seed 42 --out "$OUT/run-a"
cvsynth validate "$OUT/run-a"
cvsynth generate "$OUT/city.yaml" --seed 7 --out "$OUT/run-b"

for run in run-a run-b; do
  cvlog ingest "$OUT/$run/can" "$OUT/$run/dlt" --dbc "$OUT/$run/demo.dbc" --out "$OUT/$run.parquet"
done

cvlog summary "$OUT/run-a.parquet"
cvlog findings "$OUT/run-a.parquet" --rules demo-dbc --out "$OUT/findings-a.csv"
cvlog clusters "$OUT/run-a.parquet" --top 10
cvlog diff "$OUT/run-a.parquet" "$OUT/run-b.parquet"
cvlog report "$OUT/run-a.parquet" --rules demo-dbc --out "$OUT/report.html"

echo
echo "Report:        $OUT/report.html"
echo "Ground truth:  $OUT/run-a/labels.csv and $OUT/run-a/fault_events.csv"
