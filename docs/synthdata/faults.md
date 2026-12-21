# Faults and labels

`cvsynth faults` lists the fault types. Each fault starts on a vehicle at a set time and stays active for the rest of the run. Its visible effects are **episodes**: a CAN gap, a sensor dropout, a crash, a DTC or a warning.

| Type | What changes | Episodes | DTC |
|---|---|---|---|
| `lv_battery_decline` | 12 V battery rest voltage drops day by day; voltage dips below 12 V at key-on | `warning` (low supply voltage log), `dtc` | P0562 System voltage low (a public SAE code) |
| `brake_pad_wear` | braking effectiveness falls, so the driver presses harder | `warning` (telltale), `dtc` | C1B01 (demo code) |
| `cell_imbalance` | gap between highest and lowest cell voltage grows | `warning` ("Battery service required"), `dtc` | P1A10 (demo code) |
| `sensor_dropout` | one wheel speed sensor sends the invalid value (0xFFFF) for 0.5 to 6 s, more often each day | `dropout`, `dtc` | C1A20 (demo code) |
| `can_loss` | frames of one message (or the whole bus, about 1 in 5) are missing for 0.4 to 3 s | `can_gap` | none |
| `hu_app_crash` | a head-unit app (media player, navigation or voice) crashes and restarts | `crash` | none |

DTC codes beginning with `C1`/`P1` here are invented demo codes for the demo DBC. Only P0562 is a real generic code.

## Parameters

Scenario `params` override the seeded defaults:

| Type | Parameter | Default |
|---|---|---|
| `lv_battery_decline`, `brake_pad_wear`, `cell_imbalance` | `days_to_symptom` | random 0.5 to 1.5 |
| `sensor_dropout` | `wheel` (FL, FR, RL, RR), `episodes_per_hour`, `growth_per_day`, `duration_s` | random wheel, 6.0, 1.0, [0.5, 6.0] |
| `can_loss` | `target` (`bus` or a CAN id), `episodes_per_hour`, `duration_s` | random, 6.0, [0.4, 3.0] |
| `hu_app_crash` | `process`, `episodes_per_hour` | random, 3.0 |

## Label files

* **`labels.csv`**: one row per fault: `fault_id`, `vehicle_id`, `fault_type`, `start_time`, `first_symptom_time`, `observable` (whether any episode happened), `in_logs` (whether the vehicle has CAN and DLT logs), `params` (JSON).
* **`fault_events.csv`**: one row per episode: `fault_id`, `vehicle_id`, `fault_type`, `kind`, `start_time`, `end_time`, `detail`.
* **`dtc_events.csv`**: `vehicle_id`, `time`, `code`, `description`, `segment_id`.

Times are ISO 8601 UTC with a `Z`. Episodes only happen while the vehicle is on, so a fault can be present but not yet observable.
