#!/usr/bin/env bash
# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
#
# Builds the "Synthetic EV fleet faults" dataset from the scenario files in this
# folder. Same code version + same seeds = identical files.
#
#   bash datasets/ev-fleet-faults/build.sh OUT_DIR
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:?usage: build.sh OUT_DIR}"
mkdir -p "$OUT"

uv run cvsynth generate "$HERE/fleet-4w-city.yaml"     --seed 2027 --out "$OUT/fleet-4w-city"
uv run cvsynth generate "$HERE/fleet-2w-delivery.yaml" --seed 2027 --out "$OUT/fleet-2w-delivery"
uv run cvsynth generate "$HERE/logs-4w-city.yaml"      --seed 42   --out "$OUT/logs-4w-city"

for d in fleet-4w-city fleet-2w-delivery logs-4w-city; do
  uv run cvsynth validate "$OUT/$d"
done

# CAN text logs compress about 8x; cvlog reads .gz directly. Hashes in
# manifest.json are of the uncompressed files.
gzip -9 -n "$OUT"/logs-4w-city/can/*.log

# Benchmark task files (splits and labels) and the scripts that use them.
uv run python "$HERE/benchmark/make_tasks.py" "$OUT"
cp "$HERE"/benchmark/*.py "$OUT/benchmark/"
mkdir -p "$OUT/notebooks"
cp "$HERE/notebooks/starter.ipynb" "$OUT/notebooks/"

cp "$HERE/README.md" "$OUT/README.md"
cp "$HERE/dataset-metadata.json" "$OUT/dataset-metadata.json"
cp "$HERE/../../LICENSE" "$OUT/LICENSE"
echo "Dataset written to $OUT"
