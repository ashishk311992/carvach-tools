# Scenarios

A scenario is a YAML file. Start from a template:

```bash
cvsynth templates
cvsynth new-scenario city-ev --out scenarios/city.yaml
```

| Template | What it simulates |
|---|---|
| `city-ev` | 5 cars, 2 days, hot congested city, CAN and DLT logs for 2 vehicles, all six fault types |
| `highway-ev` | cars on longer highway trips, with a whole-bus CAN loss fault |
| `two-wheeler-fleet` | electric scooters, signals only (no logs) |

## Fields

```yaml
name: city-ev
description: Small fleet of electric cars commuting in a hot, congested city.
start_date: 2027-01-04          # first simulated day
utc_offset_hours: 5.5           # local time of the fleet; trips follow local daily patterns, files use UTC
vehicle:
  preset: ev-4w                 # ev-4w, ev-3w or ev-2w
  overrides: {}                 # e.g. {battery_kwh: 40}
fleet:
  vehicles: 5                   # vehicle ids V0001..V0005
  days: 2
climate:
  ambient_mean_c: 31
  ambient_daily_swing_c: 8
driving:
  trips_per_day: [2, 3]         # range, inclusive
  mix: {city: 0.7, highway: 0.1, traffic_jam: 0.2}
  start_soc_pct: [60, 95]
charging:
  home_kw: 3.3
  fast_kw: 30
  charge_below_soc_pct: 45
sampling:
  drive_hz: 1
  charge_period_s: 10
outputs:
  formats: [parquet, vss, candump, dlt]   # also: csv, asc
  log_vehicles: 2               # only V0001..V0002 get CAN and DLT logs
faults:
  - type: can_loss
    vehicles: [V0001]           # explicit ids...
    start_day: 0
  - type: cell_imbalance
    vehicles: 1                 # ...or a count picked by the seed
    start_day: [0, 1]           # a fixed day or a range
    params: {}                  # optional overrides, see Faults
```

`cvsynth generate` rejects an invalid scenario with exit code 2 and a message naming the field, for example a fault that names a vehicle outside the fleet.

## Overrides on the command line

```bash
cvsynth generate city.yaml --seed 42 --vehicles 50 --days 7 --formats parquet,candump --log-vehicles 5 --out data/
```

The resolved scenario (after overrides) is written to `data/scenario.yaml`. Generating from it with the same seed gives identical output.
