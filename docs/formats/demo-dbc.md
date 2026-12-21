# Demo DBC

`carvach-synthdata` ships `demo.dbc`, an invented CAN database for a simple electric vehicle. It is used to encode the synthetic CAN logs and is copied next to them as `data/demo.dbc`. It is not based on any real vehicle. All signals are little-endian (Intel byte order).

| ID | Message | Cycle | Signals |
|---|---|---|---|
| 0x101 | `VCU_VehicleStatus` | 100 ms | `VehicleSpeed` km/h, `AccelPedalPos` %, `BrakePedalPos` %, `VehicleMode`, `AliveCounter` |
| 0x102 | `ABS_WheelSpeeds` | 100 ms | `WheelSpeedFL`, `WheelSpeedFR`, `WheelSpeedRL`, `WheelSpeedRR` km/h (raw 0xFFFF = invalid) |
| 0x201 | `MCU_MotorStatus` | 100 ms | `MotorTorque` Nm, `MotorSpeed` rpm, `MotorTemp` °C |
| 0x301 | `BMS_PackStatus` | 100 ms | `PackVoltage` V, `PackCurrent` A (positive = discharge), `StateOfCharge` % |
| 0x302 | `BMS_CellStatus` | 1000 ms | `CellVoltageMin`, `CellVoltageMax` V, `CellTempAvg`, `CellTempMax` °C |
| 0x401 | `PWR_LvStatus` | 1000 ms | `LvBatteryVoltage` V, `DcdcActive` |
| 0x501 | `IC_Odometer` | 1000 ms | `Odometer` km, `AmbientTemp` °C |
| 0x601 | `DIAG_DtcEvent` | on event | `DtcCode` (2-byte SAE J2012 DTC plus a failure-type byte), `DtcStatus` |

The wheel speed range in the DBC is 0 to 300 km/h, so the invalid raw value (655.35 km/h) is flagged by `cvlog`'s DBC range check. That is how sensor dropouts show up in the analyser.

The matching example rules are in the `demo-dbc` rule set (`cvlog rules`).
