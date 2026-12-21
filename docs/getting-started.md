# Getting started

This walk-through takes about five minutes. You need Python 3.11 or later. No network access is needed after installation.

## Install

Packages are not published yet, so install from a checkout:

```bash
git clone <repository> carvach-tools && cd carvach-tools
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e packages/synthdata -e packages/log-analyser
cvsynth --version && cvlog --version
```

For MF4 (ASAM MDF) CAN logs also install the optional extra: `pip install -e "packages/log-analyser[mf4]"`.

## 1. Make a scenario

```bash
cvsynth templates                                     # list templates
cvsynth new-scenario city-ev --out scenarios/city.yaml
```

The scenario is a short YAML file: fleet size, days, climate, driving mix, charging, output formats and the faults to inject. See [Scenarios](synthdata/scenarios.md).

## 2. Generate data

```bash
cvsynth generate scenarios/city.yaml --seed 42 --out data/
cvsynth validate data/
```

The `city-ev` template simulates 5 cars for 2 days and takes a few seconds. The same scenario and seed always give byte-identical output. `--vehicles` and `--days` override the scenario for a quick bigger or smaller run.

`validate` checks file hashes, physics consistency (wheel speeds against vehicle speed, state of charge against current, temperatures), value ranges, labels, and that CAN and DLT logs decode.

## 3. Analyse the logs

```bash
cvlog ingest data/can data/dlt --dbc data/demo.dbc --out events.parquet
cvlog summary events.parquet
cvlog findings events.parquet --rules demo-dbc
cvlog clusters events.parquet --top 20
cvlog report events.parquet --rules demo-dbc --out report.html
```

* `ingest` turns every log into one Parquet [event table](formats/event-table.md).
* `findings` lists crashes, error lines, CAN gaps, out-of-range signals and rule hits. `--rules demo-dbc` adds signal rules for the demo DBC.
* `clusters` groups warning and error lines into templates.
* `report` writes one HTML file you can open offline or send to a colleague.

## 4. Check against the ground truth

`data/labels.csv` lists each injected fault and `data/fault_events.csv` every fault episode, with exact times. Compare them with the findings. The project's own integration test does exactly this and requires at least 95% recall per episode kind.

## 5. Compare two runs

```bash
cvsynth generate scenarios/city.yaml --seed 7 --out data-b/
cvlog ingest data-b/can data-b/dlt --dbc data-b/demo.dbc --out events-b.parquet
cvlog diff events.parquet events-b.parquet
```

The repository's `examples/end-to-end.sh` runs this whole walk-through.
