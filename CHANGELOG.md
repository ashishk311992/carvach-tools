# Changelog

All notable changes to this project are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/). Both packages share one version number while they live in this repository.

## [Unreleased]

### Added

- `cvlog findings` and `cvlog report`: `--min-severity` filters findings and their counts by a minimum severity.
- `scripts/ci_local.sh` runs the CI checks locally.
- README terminal GIF and report screenshots, rendered from the real quick start by `scripts/make_readme_media.py`.
- Documentation and a live sample report on GitHub Pages, rebuilt from `main` by the `pages.yml` workflow.
- `datasets/ev-fleet-faults/`: scenario files, build script and dataset card for the published "Synthetic EV fleet faults" dataset.
- `scripts/bench_speed.py`: reproducible speed benchmark for `cvlog`. The Performance section in the docs now has measured figures, replacing an earlier estimate that was too high.
- Rust readers for `cvlog` (preview, `rust/cvlog-core`): candump parsing and DBC decoding in Rust, used automatically when built and installed. They give exactly the same event table as the Python readers (tested), and files are read in parallel. Set `CVLOG_PURE_PYTHON=1` to force the Python readers.
- Rust DLT reader (preview): the same event table as the Python reader (tested on fuzzed files with every argument type, both byte orders and corrupt records), with one file's records decoded on several cores.
- `cvlog ingest` no longer re-sorts tables that are already in order, and writes Parquet with Polars, which is faster and gives smaller files. Event tables written by 0.1.0 still open.
- Fixed: a DLT record too short for the header fields its flags announce made the whole file fail; it is now skipped like other corrupt records.
- Fixed: `.dlt.gz` files were recognised but not unzipped, so they gave no messages.
- Fixed: unsigned 64-bit signals with the top bit set decoded as negative numbers; they now match cantools.
- Benchmark for the dataset: two tasks (daily fault detection, early warning before the first DTC), fixed splits, a scoring script, rule and gradient-boosting baselines, and a starter notebook.
- `bench/blog/`: the three lab benchmarks quoted in the CarVach engineering blog posts (Parquet storage layout, ClickHouse layout with embedded ClickHouse, cost of decoding once), with the result files from the run of 23 December 2026. They run on `cvsynth` data only.

## [0.1.0] - 2026-12-21

First alpha release of both packages.

### Added

- Repository scaffold: Apache 2.0 licence and NOTICE, workspace `pyproject.toml` with uv lockfile, Ruff, mypy, pytest and coverage configuration, MkDocs site, ADRs, CLAUDE.md, contribution and security policies, issue and PR templates, and a CI workflow (lint, types, tests on Python 3.11 to 3.13 on Linux and on Windows, coverage gate, docs build, licence headers, CLI reference freshness, secret scan, confidential-term scan, package build).
- `carvach-synthdata` 0.1.0 (`cvsynth`):
  - YAML scenarios with seeds; three templates (`city-ev`, `highway-ev`, `two-wheeler-fleet`); 4W, 3W and 2W EV presets.
  - Drive-cycle generator for city, highway and traffic-jam trips; daily trip plans; home and fast charging.
  - Physics: road load, regenerative braking, battery OCV and resistance, lumped thermal model, 12 V system with DC-DC, wheel speeds, odometer.
  - Six labelled fault types: `lv_battery_decline`, `brake_pad_wear`, `cell_imbalance`, `sensor_dropout`, `can_loss`, `hu_app_crash`, with `labels.csv`, `fault_events.csv` and `dtc_events.csv`.
  - Outputs: Parquet, CSV, COVESA VSS JSON Lines, candump and Vector ASC CAN logs encoded with a new demo DBC, DLT head-unit logs, `manifest.json` with file hashes.
  - `cvsynth validate`: file integrity, physics consistency, label and log checks.
- `carvach-log-analyser` 0.1.0 (`cvlog`):
  - Ingest of DLT (clean-room reader), candump, ASC, BLF, TRC and MF4 (through python-can) and text logs (logcat, syslog, ISO-timestamped), with gzip support and DBC decoding, into one Parquet event table.
  - `summary`, `findings` (built-in detectors plus YAML rules; `builtin` and `demo-dbc` rule sets), `clusters` (Drain-style template mining), `diff` and a self-contained HTML `report`.
  - Integration test that scores findings against the generator's ground truth.
