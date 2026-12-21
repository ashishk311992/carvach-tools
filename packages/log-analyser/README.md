# carvach-log-analyser

Bulk analysis of automotive head-unit and ECU logs, fully offline. `cvlog` reads many logs at once, flags issues, groups failures that share a cause, compares runs and writes one self-contained HTML report.

**Inputs**: DLT (built-in reader), CAN logs (candump, Vector ASC, BLF, TRC, and MF4 with the `mf4` extra) decoded with your DBC files, and text logs (Android logcat, syslog, ISO-timestamped and plain text). Gzip files are read directly.

## Install

```bash
pip install carvach-log-analyser
pip install "carvach-log-analyser[mf4]"     # optional: MF4 (ASAM MDF) CAN logs
```

Python 3.11 or later.

## Quick start

```bash
cvlog ingest logs/ --dbc vehicle.dbc --out events.parquet   # one Parquet event table
cvlog summary events.parquet                                # counts by file, level, ECU/app, time
cvlog findings events.parquet --rules my-rules.yaml         # crashes, errors, CAN gaps, range and rule hits
cvlog clusters events.parquet --top 20                      # failure templates ranked by spread
cvlog diff baseline.parquet candidate.parquet               # new, missing and changed issues
cvlog report events.parquet --out report.html               # self-contained HTML report
cvlog rules                                                 # packaged rule sets
```

Rules are short YAML files: regex patterns on log messages, thresholds on DBC signals, signal differences and signal events. Built-in detectors find error and fatal lines, missing cyclic CAN messages (periods measured from the log) and signal values outside DBC limits.

No test data? Generate a labelled synthetic fleet with [carvach-synthdata](https://pypi.org/project/carvach-synthdata/) and check `cvlog`'s findings against its ground truth:

```bash
pip install carvach-synthdata
cvsynth new-scenario city-ev --out city.yaml && cvsynth generate city.yaml --seed 42 --out data/
cvlog ingest data/can data/dlt --dbc data/demo.dbc --out events.parquet
cvlog report events.parquet --rules demo-dbc --out report.html
```

## Privacy

`cvlog` makes no network connections and sends no usage data. The HTML report has no scripts or external resources.

## Licence

Apache License 2.0. Copyright 2026 CarVach, a brand of Yaanpedia Technology Private Limited. See LICENSE and NOTICE. python-can (LGPL-3.0) is used as an unmodified dependency.
