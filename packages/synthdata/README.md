# carvach-synthdata

Reproducible, labelled synthetic EV fleet data for automotive engineers. `cvsynth` simulates a fleet of electric vehicles and writes:

* signal time series (Parquet, CSV, COVESA VSS JSON Lines),
* CAN logs encoded with an included demo DBC (candump, Vector ASC),
* head-unit DLT logs,
* ground-truth labels for every injected fault (`labels.csv`, `fault_events.csv`, `dtc_events.csv`),
* a `manifest.json` with the seed and file hashes. The same scenario and seed always give identical output.

Six fault types can be injected: `lv_battery_decline`, `brake_pad_wear`, `cell_imbalance`, `sensor_dropout`, `can_loss`, `hu_app_crash`.

It runs fully offline and sends no usage data. All data is synthetic: the demo DBC and every signal, ECU and app name are invented.

## Install

```bash
pip install carvach-synthdata
```

Python 3.11 or later.

## Quick start

```bash
cvsynth templates                                   # city-ev, highway-ev, two-wheeler-fleet
cvsynth new-scenario city-ev --out city.yaml        # editable YAML scenario
cvsynth generate city.yaml --seed 42 --out data/    # 5 cars, 2 days, a few seconds
cvsynth validate data/                              # integrity and physics checks
cvsynth faults                                      # fault types and their parameters
```

Override size on the command line: `cvsynth generate city.yaml --vehicles 50 --days 7 --seed 42 --out data/`.

Analyse the output with the companion package [carvach-log-analyser](https://pypi.org/project/carvach-log-analyser/) (`cvlog`).

## Limits

The physical models (road load, battery, thermal, 12 V system) aim for plausible behaviour, not a calibrated digital twin. Use the data to test tools, pipelines and people. It is not evidence that a real vehicle is safe.

## Licence

Apache License 2.0. Copyright 2026 CarVach, a brand of Yaanpedia Technology Private Limited. See LICENSE and NOTICE.
