# Outputs

Choose formats with `outputs.formats` in the scenario or `--formats` on the command line.

| Format | Files | Content |
|---|---|---|
| `parquet` | `signals.parquet` | all signals, all vehicles |
| `csv` | `signals.csv` | the same as CSV |
| `vss` | `vss/<vehicle>.jsonl` | signals under COVESA VSS names, one JSON object per sample |
| `candump` | `can/<vehicle>_<date>.log` | Linux can-utils `candump -l` format, encoded with `demo.dbc` |
| `asc` | `can/<vehicle>_<date>.asc` | Vector ASC text format |
| `dlt` | `dlt/<vehicle>_<date>.dlt` | DLT with storage headers and verbose payloads |

Always written: `manifest.json` (tool version, seed, scenario fingerprint, SHA-256 of every file), `scenario.yaml`, `labels.csv`, `fault_events.csv`, `dtc_events.csv` and a copy of `demo.dbc` when CAN output is on.

## Signal table

Columns: `timestamp` (UTC, microseconds), `vehicle_id`, `segment_id`, `mode` (`drive` or `charge`), `trip_kind`, then:

`speed_kph`, `wheel_speed_fl_kph`, `wheel_speed_fr_kph`, `wheel_speed_rl_kph`, `wheel_speed_rr_kph`, `accel_pedal_pct`, `brake_pedal_pct`, `motor_torque_nm`, `motor_speed_rpm`, `motor_temp_c`, `pack_voltage_v`, `pack_current_a` (positive = discharge), `soc_pct`, `cell_voltage_min_v`, `cell_voltage_max_v`, `cell_temp_avg_c`, `cell_temp_max_c`, `lv_battery_v`, `dcdc_active`, `odometer_km`, `ambient_temp_c`.

The signal table shows true physical values. Sensor dropouts and CAN losses appear only in the CAN logs, as they would in a real recording.

## CAN logs

Frames follow the cycle times in [the demo DBC](../formats/demo-dbc.md): 100 ms for vehicle, wheel, motor and pack status; 1000 ms for cell, 12 V and odometer messages; DTC reports as events. Values between 1 Hz signal samples are interpolated. Timestamps have small jitter.

## DLT logs

The head-unit ECU `HU01` logs app start-up, navigation, media and connectivity chatter, with occasional benign warnings, plus messages caused by faults (crashes, telltales, low voltage, DTCs). A gateway ECU `GW01` logs CAN timeouts and bus silence. See [DLT support](../formats/dlt.md).
