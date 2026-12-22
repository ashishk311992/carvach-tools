# CarVach open-source automotive tools

Free, offline command-line tools for automotive engineers. This repository holds the first two:

| Tool | Command | What it does |
|---|---|---|
| **Synthetic Vehicle Data** | `cvsynth` | Generates realistic, labelled EV fleet data: signal time series (Parquet, CSV, COVESA VSS JSON), CAN logs encoded with a demo DBC (candump, ASC) and head-unit DLT logs, with injected faults and a ground-truth label file for each one. |
| **Log Analyser** | `cvlog` | Reads many DLT, CAN (candump, ASC, BLF, TRC, MF4) and text logs at once, flags issues (crashes, error lines, CAN gaps, out-of-range signals, rule hits), groups failures that share a cause, compares two runs, and writes one self-contained HTML report. |

Both tools run fully offline and send no usage data. Everything in this repository (DBC, logs, examples, test data) is synthetic.

> **Status:** first alpha release, `0.1.0`, on [PyPI](https://pypi.org/project/carvach-log-analyser/). Interfaces may still change. Feedback and issues are welcome. See [ROADMAP.md](ROADMAP.md) and [docs/STATUS.md](docs/STATUS.md).

![The quick start in a terminal: generate a synthetic fleet, ingest 1.1 million CAN and DLT events, list findings and failure clusters, write the HTML report](docs/assets/quickstart.gif)

**See the output without installing anything:** [live sample report](https://itsjungleee.github.io/carvach-tools/demo/report.html) (made by the quick start below, seed 42) · [documentation](https://itsjungleee.github.io/carvach-tools/)

## Quick start (5 minutes)

You need Python 3.11 or later.

```bash
# 1. Install both tools
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install carvach-synthdata carvach-log-analyser

# 2. Generate a small synthetic fleet with injected faults
cvsynth new-scenario city-ev --out scenarios/city.yaml
cvsynth generate scenarios/city.yaml --seed 42 --out data/
cvsynth validate data/

# 3. Analyse the generated logs
cvlog ingest data/can data/dlt --dbc data/demo.dbc --out events.parquet
cvlog summary events.parquet
cvlog findings events.parquet --rules demo-dbc
cvlog clusters events.parquet --top 20
cvlog report events.parquet --rules demo-dbc --out report.html
```

Open `report.html` in a browser. Then compare what the analyser found with the ground truth in `data/labels.csv` and `data/fault_events.csv`.

To work from a checkout instead: `pip install -e packages/synthdata -e packages/log-analyser`, or with [uv](https://docs.astral.sh/uv/) `uv sync --all-packages` and prefix commands with `uv run`.

## What you get

**`cvsynth generate`** writes:

```
data/
  manifest.json        seed, scenario fingerprint, file hashes
  scenario.yaml        the resolved scenario (re-run it to get identical output)
  labels.csv           one row per injected fault: vehicle, type, start, first symptom
  fault_events.csv     every fault episode with exact start and end (CAN gaps, dropouts, crashes, DTCs)
  dtc_events.csv       diagnostic trouble codes set during the run
  signals.parquet      1 Hz drive and 0.1 Hz charge signals for every vehicle
  vss/V0001.jsonl      the same signals under COVESA VSS names
  can/V0001_<day>.log  candump log, encoded with demo.dbc (ASC on request)
  dlt/V0001_<day>.dlt  head-unit and gateway DLT log
  demo.dbc             the demo DBC used for encoding
```

**`cvlog`** commands:

| Command | Purpose |
|---|---|
| `cvlog ingest PATHS --dbc FILE` | Normalise all logs into one Parquet event table |
| `cvlog summary` | Counts by file, level, ECU/app and time window; first and last error per file |
| `cvlog findings` | Flag issues; add your own YAML rules with `--rules` and filter with `--min-severity` |
| `cvlog clusters` | Template-mine warning and error lines and rank failure clusters by spread and size |
| `cvlog diff A B` | New, missing and changed clusters, findings and CAN message periods between two runs |
| `cvlog report` | One self-contained HTML report with summary, findings, timeline, clusters and links to source lines; supports `--min-severity` |

On a laptop, `cvlog` ingests about 110,000 CAN frames per second with DBC decoding (8.3 million frames in 73 s); findings, clusters and the report then take seconds. The optional Rust readers (preview) make ingest 20 to 40 times faster; see [Performance](docs/log-analyser/ingest.md#performance) and [the comparison with other tools](bench/compare/README.md).

**`cvlog report`** output, from the quick start ([open the live version](https://itsjungleee.github.io/carvach-tools/demo/report.html)):

![Report header and findings: 1,147,855 events from 8 files, 152 findings grouped by severity, with first and last seen times and a link to an example source line](docs/assets/report-findings.png)

![Failure clusters: warning and error lines grouped by template, ranked by how many files they appear in](docs/assets/report-clusters.png)

## Documentation

* [Getting started](docs/getting-started.md)
* Synthetic data: [overview](docs/synthdata/index.md), [scenarios](docs/synthdata/scenarios.md), [faults and labels](docs/synthdata/faults.md), [outputs](docs/synthdata/outputs.md)
* Log analyser: [overview](docs/log-analyser/index.md), [ingest](docs/log-analyser/ingest.md), [findings and rules](docs/log-analyser/findings-and-rules.md), [clusters, diff and report](docs/log-analyser/clusters-diff-report.md)
* Formats: [event table](docs/formats/event-table.md), [demo DBC](docs/formats/demo-dbc.md), [DLT support](docs/formats/dlt.md)
* CLI reference: [cvsynth](docs/reference/cvsynth.md), [cvlog](docs/reference/cvlog.md)
* [Architecture](ARCHITECTURE.md), [decision records](docs/adr/README.md), [roadmap](ROADMAP.md), [changelog](CHANGELOG.md)

Build the docs site locally with `mkdocs serve` (after `uv sync --group dev` or `pip install mkdocs-material`).

## Ready-made dataset

Don't want to generate data yourself? **Synthetic EV fleet faults** is a ready-made dataset made with `cvsynth`. It has 40 electric cars and 60 electric scooters over 14 days, plus raw CAN and DLT logs, with 40 labelled faults and healthy vehicles kept as negatives. You can download it from [Hugging Face](https://huggingface.co/datasets/CarVach/synthetic-ev-fleet-faults) or [Kaggle](https://www.kaggle.com/datasets/ashishkumar3132/synthetic-ev-fleet-faults). The recipe that rebuilds it byte for byte is in [`datasets/ev-fleet-faults/`](datasets/ev-fleet-faults/).

## A note on synthetic data

Synthetic data is useful for testing tools, building demos and training models, but it does not replace real vehicle testing. Do not treat results on synthetic data as evidence that a vehicle or ECU is safe.

## Support and limits

These are community tools, maintained on a best-effort basis. Bug reports with a synthetic or redacted reproduction are welcome; please do not attach real vehicle logs, DBC files or anything covered by an NDA. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md).

## Licence

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). Third-party dependencies and their licences are listed in [DEPENDENCIES.md](DEPENDENCIES.md).
