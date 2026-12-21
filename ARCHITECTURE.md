# Architecture

This repository is a workspace with two independently installable Python packages that share tooling, docs and CI. Neither package imports the other at runtime. The analyser's tests use the generator to produce test data.

```
carvach-tools/
├── packages/
│   ├── synthdata/            carvach-synthdata  → cvsynth
│   │   ├── src/carvach_synthdata/
│   │   └── tests/
│   └── log-analyser/         carvach-log-analyser → cvlog
│       ├── src/carvach_log_analyser/
│       └── tests/
├── docs/                     MkDocs site, ADRs, STATUS
├── scripts/                  repo checks (licence headers, CLI docs, confidential terms)
├── examples/                 end-to-end demo script
└── .github/                  CI, issue and PR templates
```

## Synthetic Vehicle Data (`carvach_synthdata`)

```
scenario.yaml + seed
      │
      ▼
 scenario.py ──► simulate.py ───────────────────────────────► generate.py
 (validate)      │  per vehicle (own seeded RNG stream):        │
                 │   drive.py    day plan + speed profiles      ├─ signals.parquet / .csv
                 │   physics.py  road load, battery, thermal,   ├─ vss/*.jsonl         (canmap.VSS_NAMES)
                 │               12 V, wheel speeds             ├─ can/*.log / *.asc   (writers/can.py + demo.dbc)
                 │   faults.py   fault instances and episodes   ├─ dlt/*.dlt           (hulog.py + writers/dlt.py)
                 │               (labels and log events)        ├─ labels.csv, fault_events.csv, dtc_events.csv
                 ▼                                              └─ manifest.json (hashes)
             FleetRun (segments, faults, episodes)
                                                   validate.py ◄── cvsynth validate
```

Key points:

* **Reproducibility.** `numpy.random.SeedSequence(seed)` spawns one stream for fault planning and one per vehicle. Log rendering uses streams keyed by (seed, vehicle, segment), so asking for more or fewer output formats never changes the data. Same scenario and seed give byte-identical text outputs (tested).
* **Physics first.** Each drive cycle starts from a speed profile; every other signal is derived from it through simple, documented models, so relationships hold (`cvsynth validate` checks them).
* **Faults as data.** A fault changes model inputs (12 V resting voltage, brake effectiveness, cell imbalance) or produces episodes (dropouts, CAN gaps, crashes). Every episode is written to `fault_events.csv`, and the log lines it causes are generated from the same episode, so ground truth and logs cannot drift apart.
* **Encoding.** CAN frames are packed with a vectorised little-endian packer (tested byte for byte against cantools). DLT records are written by a small clean-room encoder.

## Log Analyser (`carvach_log_analyser`)

```
files/folders ──► ingest.py ──────────────► events.parquet ──┬─► summary.py   cvlog summary
                   detect_kind()             (schema.py,      ├─► detect.py    cvlog findings  ◄── rules/*.yaml
                   formats/dlt.py            DBC metadata      ├─► cluster.py   cvlog clusters
                   formats/can_text.py       in file meta)     ├─► diff.py      cvlog diff (two tables)
                   formats/pycan.py (BLF/TRC/MF4)              └─► report.py    cvlog report (HTML)
                   formats/text.py
                   dbc.py (vectorised decode)
```

* **One event table.** Every input becomes rows of the same schema (see [docs/formats/event-table.md](docs/formats/event-table.md)). CAN rows carry decoded DBC signals in a `signals` struct column. Ingest metadata (root folder, DBC signal ranges, per-file errors) is stored in the Parquet file's key-value metadata, so later commands don't need the DBC again.
* **Detectors.** Built-in detectors work for any DBC and any log: error/fatal lines, CAN gaps relative to each message's observed period (merged into "bus silent" when most messages stop together), and values outside DBC ranges. YAML rules add regex log patterns and signal thresholds, spreads and events. `demo-dbc` is an example rule set for the demo DBC.
* **Clustering.** A compact implementation of fixed-depth template mining (the Drain approach) turns warning and error lines into templates. Clusters are ranked by spread (files), size (lines) or a combined score.
* **Robust bulk runs.** A file that fails to parse is recorded in the metadata and shown in the report; the run continues.
* **Offline.** No network calls anywhere, enforced by a test that blocks sockets while running every command.

## Data flow between the tools

```
cvsynth generate ──► can/*.log, dlt/*.dlt, demo.dbc ──► cvlog ingest ──► cvlog findings
        │                                                                     │
        └──────────► labels.csv, fault_events.csv ◄──── scored against ───────┘
                                  (packages/log-analyser/tests/test_integration.py)
```

The integration test requires at least 95% recall per fault-episode type, and no CAN-gap, range, crash, DTC or power findings on a healthy fleet. When either tool changes, this test shows whether they still agree.

## Where to change things

| To… | Edit |
|---|---|
| add a vehicle preset | `synthdata/vehicles.py` |
| add a fault type | `synthdata/faults.py` (type and defaults) and `synthdata/simulate.py` (effect, episodes, log lines); add a label mapping in the analyser integration test |
| add a signal | `synthdata/physics.py`, `synthdata/canmap.py`, `synthdata/data/demo.dbc` |
| add an input format | `log-analyser/formats/`, then `ingest.detect_kind` and `ingest._ingest_file` |
| add a detector | `log-analyser/detect.py` (built-in) or a rule type in `Rule` |
| change the report | `log-analyser/report.py` |

Record any significant design change as an ADR in [docs/adr](docs/adr/README.md).
