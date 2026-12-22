---
license: apache-2.0
pretty_name: Synthetic EV fleet faults (CAN, DLT, labelled)
language:
  - en
size_categories:
  - 10M<n<100M
task_categories:
  - tabular-classification
  - time-series-forecasting
tags:
  - automotive
  - electric-vehicles
  - synthetic
  - predictive-maintenance
  - anomaly-detection
  - fault-detection
  - can-bus
  - dlt
  - battery
  - time-series
configs:
  - config_name: fleet-4w-city
    data_files: fleet-4w-city/signals.parquet
  - config_name: fleet-2w-delivery
    data_files: fleet-2w-delivery/signals.parquet
  - config_name: logs-4w-city
    data_files: logs-4w-city/signals.parquet
  - config_name: labels
    data_files:
      - split: fleet_4w_city
        path: fleet-4w-city/labels.csv
      - split: fleet_2w_delivery
        path: fleet-2w-delivery/labels.csv
      - split: logs_4w_city
        path: logs-4w-city/labels.csv
  - config_name: benchmark-task1
    data_files: benchmark/task1_labels.csv
  - config_name: benchmark-task2
    data_files: benchmark/task2_faults.csv
---

# Synthetic EV fleet faults

This dataset is labelled, physics-based vehicle data from synthetic electric-car and electric-scooter fleets, with faults injected on purpose. Every fault comes with ground truth: when it started, when the first symptom appeared, and every episode it caused.

You can use it to build and score fault detectors, predictive-maintenance models and log-analysis tools without needing real vehicle data.

The dataset was made with [`cvsynth`](https://github.com/itsjungleee/carvach-tools), the free, open-source synthetic vehicle data generator from CarVach (Apache 2.0). You can regenerate every file exactly from the scenario files and seeds below.

> **Everything here is synthetic.** It does not describe any real vehicle, manufacturer or fleet. It is for testing tools, pipelines and people, and it is not safety evidence.

## What's inside

| Subset | Vehicles | Days | Signal rows | Faults | Raw logs |
|---|---|---|---|---|---|
| `fleet-4w-city` | 40 electric cars, hot congested city | 14 | 4.0 M | 16 | none |
| `fleet-2w-delivery` | 60 electric scooters, delivery duty | 14 | 7.0 M | 18 | none |
| `logs-4w-city` | 5 electric cars, hot congested city | 2 | 78 k | 6 | CAN (candump, gzip) and DLT for 2 vehicles, plus `demo.dbc` |

The two fleet subsets keep their healthy vehicles: 25 of the 40 cars and 44 of the 60 scooters have no fault (a few vehicles carry two faults), so they serve as negatives.

Each subset folder contains:

```
signals.parquet      1 Hz drive and 0.1 Hz charge signals, all vehicles
labels.csv           one row per injected fault (the answer key)
fault_events.csv     every episode each fault caused, with exact start and end
dtc_events.csv       diagnostic trouble codes set during the run
scenario.yaml        the resolved scenario
manifest.json        seed, generator version, SHA-256 of every file
```

At the top level, `benchmark/` holds the task files, splits, scoring script and baselines (see [Benchmark](#benchmark)), and `notebooks/starter.ipynb` is a starter notebook.

`logs-4w-city` adds `can/*.log.gz` (candump format, encoded with `demo.dbc`) and `dlt/*.dlt` (AUTOSAR DLT head-unit logs).

## Fault types

| `fault_type` | What happens | Where it shows |
|---|---|---|
| `lv_battery_decline` | The 12 V battery loses capacity: resting voltage falls day by day until key-on voltage drops below 11.8 V and DTC P0562 sets | `lv_battery_v`, DTCs |
| `brake_pad_wear` | Pads wear faster than normal: more brake pedal for the same deceleration, then a wear warning and DTC | `brake_pedal_pct` vs deceleration, DTCs |
| `cell_imbalance` | One weak cell group: the min–max cell voltage spread grows, worst under load | `cell_voltage_max_v - cell_voltage_min_v` |
| `sensor_dropout` | An intermittent wheel speed sensor gives bursts of invalid readings | `wheel_speed_*_kph` |
| `can_loss` | Intermittent CAN reception loss (`logs-4w-city` only) | gaps in the CAN logs |
| `hu_app_crash` | Head-unit app crashes and watchdog restarts (`logs-4w-city` only) | DLT logs |

## Columns

**`signals.parquet`**:

| Columns | Meaning |
|---|---|
| `timestamp` (UTC), `vehicle_id`, `segment_id` | When, which vehicle, which drive or charge segment |
| `mode` | `drive` or `charge` |
| `trip_kind` | `city`, `highway` or `traffic_jam` |
| `speed_kph`, `wheel_speed_{fl,fr,rl,rr}_kph` | Vehicle and wheel speeds |
| `accel_pedal_pct`, `brake_pedal_pct` | Pedal positions |
| `motor_torque_nm`, `motor_speed_rpm`, `motor_temp_c` | Motor |
| `pack_voltage_v`, `pack_current_a`, `soc_pct` | High-voltage battery |
| `cell_voltage_min_v`, `cell_voltage_max_v`, `cell_temp_avg_c`, `cell_temp_max_c` | Battery cells |
| `lv_battery_v`, `dcdc_active` | 12 V system |
| `odometer_km`, `ambient_temp_c` | Odometer and ambient temperature |

**`labels.csv`**:

| Column | Meaning |
|---|---|
| `fault_id`, `vehicle_id`, `fault_type` | Which fault, on which vehicle |
| `start_time` | When the fault began |
| `first_symptom_time` | When it first became visible in the data |
| `observable` | Whether it is visible in the signals |
| `in_logs` | Whether it is visible in the raw logs |
| `params` | Fault parameters, as JSON |

**`fault_events.csv`**: one row per episode, with `kind`, `start_time`, `end_time` and `detail`.

## Quick start

```python
import polars as pl  # or pandas

signals = pl.read_parquet("fleet-4w-city/signals.parquet")
labels = pl.read_csv("fleet-4w-city/labels.csv")

# Key-on 12 V voltage (first sample of each drive), lowest per vehicle per day.
# A simple feature for lv_battery_decline: healthy cars stay near 12.25 V,
# a declining battery drops towards 10.5 V.
key_on = (
    signals.filter(pl.col("mode") == "drive")
    .sort("timestamp")
    .group_by("vehicle_id", "segment_id")
    .agg(pl.col("timestamp").first(), pl.col("lv_battery_v").first().alias("key_on_v"))
    .group_by("vehicle_id", pl.col("timestamp").dt.date().alias("day"))
    .agg(pl.col("key_on_v").min())
)
```

You can analyse the raw logs with [`cvlog`](https://github.com/itsjungleee/carvach-tools), which reads `.gz` files directly:

```bash
pip install carvach-log-analyser
cvlog ingest logs-4w-city/can logs-4w-city/dlt --dbc logs-4w-city/demo.dbc --out events.parquet
cvlog report events.parquet --rules demo-dbc --out report.html
```

## Benchmark

There are two tasks on the two fleet subsets. The vehicles are split 70/30 into train and test (`benchmark/splits.csv`, by vehicle, stratified by fault type), which gives 30 test vehicles: 21 healthy and 9 with faults.

**Rules:** use only `signals.parquet` as model input, not `labels.csv`, `fault_events.csv` or `dtc_events.csv`. Fit on train vehicles only, and report scores on the test vehicles with `benchmark/score.py`.

### Task 1: fault detection per vehicle and day

For each vehicle and UTC day with driving, say which fault types are present. A day counts as positive from the day the fault **started**, so the onset day, with only partly degraded signals and usually no DTC yet, is included. The labels are in `benchmark/task1_labels.csv` (1,400 vehicle-days).

The metrics are AUROC and F1 per fault type, plus **onset-day recall**: the share of faults detected on their first day.

| Baseline | Macro AUROC | Macro F1 | Onset-day recall |
|---|---|---|---|
| Rules (one feature per fault, threshold from healthy training days) | 0.976 | 0.973 | 0.50 |
| Gradient boosting (4 daily features + day-to-day change) | 0.956 | 0.866 | 0.25 |

Once a fault has developed it is easy to see, which is why the AUROC is high. The open problem is the onset day.

### Task 2: early warning before the first DTC

Raise at most one alarm per vehicle and fault type, using only data up to the alarm time. An alarm counts as early if it falls between fault start and the first DTC. In the test set, faults start between 5 and 37 hours before their first DTC (median about 20 hours). The faults and their DTC times are in `benchmark/task2_faults.csv`.

The metrics are: the share of test faults alarmed early, the median hours of warning, and false alarms on vehicle/fault-type pairs without that fault (92 pairs in test).

| Baseline | Caught before DTC | Median warning | False alarms |
|---|---|---|---|
| Rules (2 drives in a row beyond threshold) | 3 of 10 | 19.0 h | 0 of 92 |

This is the hard task. A cautious threshold avoids false alarms but fires after most DTCs. Per-vehicle baselines, trend features or sequence models should do better.

The test set is small (10 faults), so differences of one or two faults are within noise. Please report counts, not just rates.

To reproduce the baselines:

```bash
pip install polars numpy scikit-learn
python benchmark/baseline.py .        # writes benchmark/baselines/*.csv and prints the tables
python benchmark/score.py . --task1 my_task1.csv --task2 my_task2.csv
```

To submit, share a notebook on Kaggle or open an issue on GitHub with your scores and code, and we'll add good results to this table.

## Ideas for use

- Compare 4W and 2W fleets: does a detector trained on one transfer to the other?
- Score anomaly detection on `fault_events.csv` intervals.
- Test a CAN or DLT log pipeline against known ground truth (`logs-4w-city`).

## How it was made

`cvsynth` simulates each vehicle with a physics model that covers:

- road load and regenerative braking
- battery open-circuit voltage and internal resistance
- a lumped thermal model
- the 12 V system with DC-DC converter
- wheel speeds

Trips and charging sessions follow daily plans with Indian city and highway driving patterns. Faults are injected on top, and every change they make is logged as ground truth. `cvsynth validate` checks file integrity, physics consistency and labels; all checks passed for this release.

To rebuild the dataset byte for byte (generator version 0.1.0):

```bash
git clone https://github.com/itsjungleee/carvach-tools && cd carvach-tools
bash datasets/ev-fleet-faults/build.sh out/
```

The seeds are 2027 for the two fleet subsets and 42 for `logs-4w-city`. The SHA-256 hashes in each `manifest.json` are of the uncompressed files.

## Limits

- The data is simulated. Real vehicles have more noise, more sensor quirks and more kinds of failure.
- Faults are injected one or two per vehicle, and each fault type follows one model.
- The signals and DBC are made up for this project and follow no manufacturer's naming or encoding.

## Licence and citation

Apache License 2.0. CarVach is a brand of Yaanpedia Technology Private Limited.

```
@misc{carvach_ev_fleet_faults_2026,
  title  = {Synthetic EV fleet faults (CAN, DLT, labelled)},
  author = {CarVach},
  year   = {2026},
  note   = {Generated with carvach-synthdata 0.1.0},
  url    = {https://github.com/itsjungleee/carvach-tools}
}
```

Questions, bugs or ideas: [open an issue](https://github.com/itsjungleee/carvach-tools/issues).
