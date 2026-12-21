# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Mapping between signal-table columns and the demo DBC, plus COVESA VSS names."""

from __future__ import annotations

from importlib import resources
from pathlib import Path

# frame id -> list of (DBC signal name, table column)
CAN_SIGNALS: dict[int, list[tuple[str, str]]] = {
    0x101: [
        ("VehicleSpeed", "speed_kph"),
        ("AccelPedalPos", "accel_pedal_pct"),
        ("BrakePedalPos", "brake_pedal_pct"),
        ("VehicleMode", "vehicle_mode"),
        ("AliveCounter", "alive_counter"),
    ],
    0x102: [
        ("WheelSpeedFL", "wheel_speed_fl_kph"),
        ("WheelSpeedFR", "wheel_speed_fr_kph"),
        ("WheelSpeedRL", "wheel_speed_rl_kph"),
        ("WheelSpeedRR", "wheel_speed_rr_kph"),
    ],
    0x201: [
        ("MotorTorque", "motor_torque_nm"),
        ("MotorSpeed", "motor_speed_rpm"),
        ("MotorTemp", "motor_temp_c"),
    ],
    0x301: [
        ("PackVoltage", "pack_voltage_v"),
        ("PackCurrent", "pack_current_a"),
        ("StateOfCharge", "soc_pct"),
    ],
    0x302: [
        ("CellVoltageMin", "cell_voltage_min_v"),
        ("CellVoltageMax", "cell_voltage_max_v"),
        ("CellTempAvg", "cell_temp_avg_c"),
        ("CellTempMax", "cell_temp_max_c"),
    ],
    0x401: [("LvBatteryVoltage", "lv_battery_v"), ("DcdcActive", "dcdc_active")],
    0x501: [("Odometer", "odometer_km"), ("AmbientTemp", "ambient_temp_c")],
}

DTC_FRAME_ID = 0x601

# Table column -> COVESA VSS (v4.x) signal path. Columns without a clear VSS
# equivalent are left out of the VSS export rather than given invented paths.
VSS_NAMES: dict[str, str] = {
    "speed_kph": "Vehicle.Speed",
    "wheel_speed_fl_kph": "Vehicle.Chassis.Axle.Row1.Wheel.Left.Speed",
    "wheel_speed_fr_kph": "Vehicle.Chassis.Axle.Row1.Wheel.Right.Speed",
    "wheel_speed_rl_kph": "Vehicle.Chassis.Axle.Row2.Wheel.Left.Speed",
    "wheel_speed_rr_kph": "Vehicle.Chassis.Axle.Row2.Wheel.Right.Speed",
    "accel_pedal_pct": "Vehicle.Chassis.Accelerator.PedalPosition",
    "brake_pedal_pct": "Vehicle.Chassis.Brake.PedalPosition",
    "pack_voltage_v": "Vehicle.Powertrain.TractionBattery.CurrentVoltage",
    "pack_current_a": "Vehicle.Powertrain.TractionBattery.CurrentCurrent",
    "soc_pct": "Vehicle.Powertrain.TractionBattery.StateOfCharge.Current",
    "cell_temp_avg_c": "Vehicle.Powertrain.TractionBattery.Temperature.Average",
    "cell_temp_max_c": "Vehicle.Powertrain.TractionBattery.Temperature.Max",
    "lv_battery_v": "Vehicle.LowVoltageBattery.CurrentVoltage",
    "odometer_km": "Vehicle.TraveledDistance",
    "ambient_temp_c": "Vehicle.Exterior.AirTemperature",
}


def demo_dbc_path() -> Path:
    """Filesystem path of the bundled demo DBC."""
    return Path(str(resources.files("carvach_synthdata") / "data" / "demo.dbc"))


def columns_for_frame(frame_id: int) -> list[str]:
    return [col for _, col in CAN_SIGNALS.get(frame_id, [])]
