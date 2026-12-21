# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Fleet simulation: plan days, run physics, inject faults, collect ground truth."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import numpy as np

from carvach_synthdata.canmap import CAN_SIGNALS, columns_for_frame
from carvach_synthdata.drive import plan_trip_starts, speed_profile, trip_duration_s
from carvach_synthdata.dtc import CATALOGUE
from carvach_synthdata.faults import Episode, FaultInstance, plan_faults, poisson_windows
from carvach_synthdata.physics import (
    KEY_ON_S,
    FaultEffects,
    VehicleState,
    ambient_at,
    simulate_charge,
    simulate_drive,
)
from carvach_synthdata.scenario import TRIP_KINDS, Scenario

FRAME_NAMES = {
    0x101: "VCU_VehicleStatus",
    0x102: "ABS_WheelSpeeds",
    0x201: "MCU_MotorStatus",
    0x301: "BMS_PackStatus",
}


@dataclass
class LogEvent:
    """A fault-driven log line, rendered into the DLT output."""

    t: float
    ecu: str
    app: str
    ctx: str
    level: str  # fatal, error, warn, info, debug
    args: tuple[object, ...]


@dataclass
class Segment:
    """One drive cycle or charging session of one vehicle."""

    vehicle_id: str
    segment_id: str
    mode: str  # "drive" or "charge"
    trip_kind: str  # city / highway / traffic_jam / home_charge / fast_charge
    signals: dict[str, np.ndarray]
    can_gaps: list[tuple[float, float, str]] = field(default_factory=list)  # (start, end, "0x101"|"bus")
    dropouts: list[tuple[float, float, str]] = field(default_factory=list)  # (start, end, wheel)
    dtcs: list[tuple[float, str]] = field(default_factory=list)
    log_events: list[LogEvent] = field(default_factory=list)

    @property
    def start(self) -> float:
        return float(self.signals["t"][0])

    @property
    def end(self) -> float:
        return float(self.signals["t"][-1])


@dataclass
class FleetRun:
    scenario: Scenario
    seed: int
    run_start: float
    vehicle_ids: list[str]
    faults: list[FaultInstance]
    episodes: list[Episode]
    segments: list[Segment]

    @property
    def logged_vehicles(self) -> list[str]:
        return self.vehicle_ids[: max(0, self.scenario.log_vehicles)]


def run_start_epoch(scenario: Scenario) -> float:
    """Local midnight of the scenario start date, as UTC epoch seconds."""
    midnight = dt.datetime.combine(scenario.start_date, dt.time(0, 0), tzinfo=dt.UTC)
    return midnight.timestamp() - scenario.utc_offset_hours * 3600.0


def simulate_fleet(scenario: Scenario, seed: int) -> FleetRun:
    root = np.random.SeedSequence(seed)
    fault_seq, *vehicle_seqs = root.spawn(scenario.vehicles + 1)
    vehicle_ids = [f"V{i + 1:04d}" for i in range(scenario.vehicles)]
    start = run_start_epoch(scenario)
    faults = plan_faults(scenario, vehicle_ids, start, np.random.default_rng(fault_seq))

    episodes: list[Episode] = []
    segments: list[Segment] = []
    for vid, seq in zip(vehicle_ids, vehicle_seqs, strict=True):
        sim = _VehicleSim(scenario, vid, start, [f for f in faults if f.vehicle_id == vid], seq)
        sim.run()
        segments.extend(sim.segments)
        episodes.extend(sim.episodes)
    episodes.sort(key=lambda e: (e.start_time, e.vehicle_id))
    return FleetRun(scenario, seed, start, vehicle_ids, faults, episodes, segments)


class _VehicleSim:
    def __init__(
        self,
        scenario: Scenario,
        vehicle_id: str,
        run_start: float,
        faults: list[FaultInstance],
        seq: np.random.SeedSequence,
    ) -> None:
        self.sc = scenario
        self.vid = vehicle_id
        self.run_start = run_start
        self.faults = faults
        self.rng = np.random.default_rng(seq)
        self.vehicle = scenario.vehicle
        self.segments: list[Segment] = []
        self.episodes: list[Episode] = []
        self.dtc_set: set[str] = set()
        self.day_offsets = self.rng.normal(0.0, 1.2, scenario.days + 2)
        amb0 = float(self.ambient(run_start))
        self.base_lv_rest = float(self.rng.uniform(12.55, 12.75))
        self.state = VehicleState(
            soc_pct=float(self.rng.uniform(*scenario.start_soc_pct)),
            odometer_km=float(self.rng.uniform(3000, 40000)),
            cell_temp_c=amb0,
            motor_temp_c=amb0,
            last_time=run_start,
            tyre_factors=tuple(float(x) for x in self.rng.normal(0, 0.003, 4)),  # type: ignore[arg-type]
        )

    # -------------------------------------------------------------- helpers
    def ambient(self, t: float | np.ndarray) -> np.ndarray:
        hours = (np.asarray(t) - self.run_start) / 3600.0
        day = np.clip((hours // 24).astype(int), 0, len(self.day_offsets) - 1)
        return ambient_at(hours % 24, self.sc.ambient_mean_c, self.sc.ambient_daily_swing_c) + self.day_offsets[day]

    def fault(self, ftype: str) -> FaultInstance | None:
        for f in self.faults:
            if f.type == ftype:
                return f
        return None

    def effects_at(self, t: float) -> FaultEffects:
        eff = FaultEffects(lv_rest_v=self.base_lv_rest + float(self.rng.normal(0, 0.02)))
        f = self.fault("lv_battery_decline")
        if f and f.active(t):
            days_to = float(f.params["days_to_symptom"])
            rate = (self.base_lv_rest - 0.30 - 11.8 + 0.15) / days_to
            eff.lv_rest_v = max(10.8, eff.lv_rest_v - rate * f.days_since_start(t))
        f = self.fault("brake_pad_wear")
        if f and f.active(t):
            days_to = float(f.params["days_to_symptom"])
            eff.brake_effectiveness = max(0.5, 1.0 - 0.3 * f.days_since_start(t) / days_to)
        f = self.fault("cell_imbalance")
        if f and f.active(t):
            days_to = float(f.params["days_to_symptom"])
            eff.imbalance_v = min(0.2, 0.008 + (0.09 - 0.008) * f.days_since_start(t) / days_to)
        return eff

    def episode(self, f: FaultInstance, kind: str, t0: float, t1: float, detail: str) -> None:
        self.episodes.append(Episode(f.fault_id, self.vid, f.type, kind, t0, t1, detail))

    def set_dtc(self, seg: Segment, f: FaultInstance, t: float, code: str) -> None:
        first = code not in self.dtc_set
        self.dtc_set.add(code)
        seg.dtcs.append((t, code))
        text = f"DTC {code} {'confirmed' if first else 'active'}: {CATALOGUE[code]}"
        seg.log_events.append(LogEvent(t, "HU01", "DIAG", "DTC", "error", (text,)))
        self.episode(f, "dtc", t, t, code)

    # ------------------------------------------------------------------ run
    def run(self) -> None:
        sc, rng = self.sc, self.rng
        kinds = [k for k in TRIP_KINDS if sc.trip_mix.get(k, 0) > 0]
        weights = np.array([sc.trip_mix[k] for k in kinds], dtype=float)
        weights /= weights.sum()
        dt_drive = 1.0 / sc.drive_sample_hz
        seg_no = 0
        for day in range(sc.days):
            day_start = self.run_start + day * 86400.0
            n_trips = int(rng.integers(sc.trips_per_day[0], sc.trips_per_day[1] + 1))
            for start_h in plan_trip_starts(rng, n_trips):
                t_start = max(day_start + start_h * 3600.0, self.state.last_time + 600.0)
                if self.state.soc_pct < 20.0 and sc.fast_charge_kw > 0:
                    seg_no += 1
                    self.charge(t_start, sc.fast_charge_kw, 80.0, 3600.0, f"S{seg_no:04d}", fast=True)
                    t_start = self.state.last_time + 300.0
                if self.state.soc_pct < 8.0 or t_start >= day_start + 86400.0:
                    continue
                kind = str(rng.choice(kinds, p=weights))
                speed = speed_profile(kind, trip_duration_s(kind, rng), self.vehicle, rng, dt_drive)
                seg_no += 1
                self.drive(t_start, kind, speed, dt_drive, f"S{seg_no:04d}")
            if self.state.soc_pct < sc.charge_below_soc_pct and sc.home_charge_kw > 0:
                t_start = max(day_start + float(rng.uniform(21.8, 23.5)) * 3600.0, self.state.last_time + 1800.0)
                if t_start < day_start + 86400.0:
                    limit = day_start + 86400.0 + 7.0 * 3600.0 - t_start
                    seg_no += 1
                    self.charge(t_start, sc.home_charge_kw, 100.0, limit, f"S{seg_no:04d}")

    def charge(self, t0: float, kw: float, target: float, limit: float, seg_id: str, fast: bool = False) -> None:
        self.state.rest(t0, float(self.ambient(t0)), self.vehicle)
        sig = simulate_charge(
            t0,
            kw,
            target,
            limit,
            self.ambient,
            self.vehicle,
            self.state,
            self.effects_at(t0),
            self.rng,
            self.sc.charge_sample_period_s,
            fast=fast,
        )
        if sig:
            kind = "fast_charge" if fast else "home_charge"
            self.segments.append(Segment(self.vid, seg_id, "charge", kind, sig))

    def drive(self, t0: float, kind: str, speed: np.ndarray, dt_s: float, seg_id: str) -> None:
        rng = self.rng
        n = len(speed)
        t_axis = t0 + np.arange(n) * dt_s
        ambient = self.ambient(t_axis)
        self.state.rest(t0, float(ambient[0]), self.vehicle)
        effects = self.effects_at(t0)
        sig = simulate_drive(speed, t0, ambient, self.vehicle, self.state, effects, rng, dt_s)
        seg = Segment(self.vid, seg_id, "drive", kind, sig)
        t1 = float(sig["t"][-1])

        # Slow-developing faults: checked once per drive cycle at key-on.
        f = self.fault("lv_battery_decline")
        key_on_v = float(np.min(sig["lv_battery_v"][: max(1, int(KEY_ON_S / dt_s))]))
        if key_on_v < 12.0:
            seg.log_events.append(
                LogEvent(
                    t0 + 1.0, "HU01", "PWR", "SUPV", "warn", ("Low supply voltage at startup:", round(key_on_v, 2), "V")
                )
            )
            if f:
                self.episode(f, "warning", t0, t0 + KEY_ON_S, f"key-on {key_on_v:.2f} V")
        if f and key_on_v < 11.8:
            self.set_dtc(seg, f, t0 + 2.0, "P0562")

        f = self.fault("brake_pad_wear")
        if f and effects.brake_effectiveness < 0.75:
            seg.log_events.append(LogEvent(t0 + 6.0, "HU01", "HMI", "TELL", "warn", ("Telltale ON: brake pad wear",)))
            self.episode(f, "warning", t0 + 6.0, t0 + 6.0, f"brake effectiveness {effects.brake_effectiveness:.2f}")
            self.set_dtc(seg, f, t0 + 5.0, "C1B01")

        f = self.fault("cell_imbalance")
        if f and effects.imbalance_v > 0.08:
            seg.log_events.append(LogEvent(t0 + 8.0, "HU01", "HMI", "TELL", "warn", ("Battery service required",)))
            self.episode(f, "warning", t0 + 8.0, t0 + 8.0, f"cell spread {effects.imbalance_v * 1000:.0f} mV")
            self.set_dtc(seg, f, t0 + 7.0, "P1A10")

        # Intermittent faults: episodes inside the drive cycle.
        f = self.fault("sensor_dropout")
        if f and f.active(t0):
            p = f.params
            rate = float(p["episodes_per_hour"]) * (1.0 + float(p["growth_per_day"]) * f.days_since_start(t0))
            wheel = str(p["wheel"])
            col = f"wheel_speed_{wheel.lower()}_kph"
            for w0, w1 in poisson_windows(rng, max(t0, f.start_time), t1, rate, tuple(p["duration_s"])):
                seg.dropouts.append((w0, w1, wheel))
                sig[col][(sig["t"] >= w0) & (sig["t"] <= w1)] = np.nan
                self.episode(f, "dropout", w0, w1, f"WheelSpeed{wheel}")
                seg.log_events.append(LogEvent(w0 + 0.2, "HU01", "HMI", "TELL", "warn", ("Telltale ON: ABS",)))
                seg.log_events.append(LogEvent(w1 + 0.5, "HU01", "HMI", "TELL", "info", ("Telltale OFF: ABS",)))
                if "C1A20" not in self.dtc_set:
                    self.set_dtc(seg, f, w0 + 0.3, "C1A20")

        f = self.fault("can_loss")
        if f and f.active(t0):
            p = f.params
            target = p["target"]
            for w0, w1 in poisson_windows(
                rng, max(t0, f.start_time), t1, float(p["episodes_per_hour"]), tuple(p["duration_s"])
            ):
                label = "bus" if target == "bus" else f"0x{int(target):03X}"
                seg.can_gaps.append((w0, w1, label))
                frames = list(CAN_SIGNALS) if target == "bus" else [int(target)]
                mask = (sig["t"] >= w0) & (sig["t"] <= w1)
                for fid in frames:
                    for col in columns_for_frame(fid):
                        if col in sig:
                            sig[col][mask] = np.nan
                self.episode(f, "can_gap", w0, w1, label)
                gap_ms = round((w1 - w0) * 1000)
                if target == "bus":
                    seg.log_events.append(
                        LogEvent(w0 + 0.3, "GW01", "CANG", "BUS", "error", ("CAN1 no frames received for 300 ms",))
                    )
                    seg.log_events.append(
                        LogEvent(w1 + 0.05, "GW01", "CANG", "BUS", "info", ("CAN1 traffic resumed after", gap_ms, "ms"))
                    )
                    continue
                for fid in frames:
                    seg.log_events.append(
                        LogEvent(
                            w0 + 0.3,
                            "GW01",
                            "CANG",
                            "RX",
                            "warn",
                            (f"Rx timeout id=0x{fid:03X} ({FRAME_NAMES[fid]}) after 300 ms",),
                        )
                    )
                    seg.log_events.append(
                        LogEvent(
                            w1 + 0.05, "GW01", "CANG", "RX", "info", (f"Rx resumed id=0x{fid:03X} after", gap_ms, "ms")
                        )
                    )

        f = self.fault("hu_app_crash")
        if f and f.active(t0):
            proc = str(f.params["process"])
            for w0, w1 in poisson_windows(
                rng, max(t0, f.start_time) + 30, t1, float(f.params["episodes_per_hour"]), (1.2, 3.5)
            ):
                pid = int(rng.integers(1200, 4800))
                restart_ms = int((w1 - w0) * 1000)
                seg.log_events += [
                    LogEvent(
                        w0,
                        "HU01",
                        "SYS",
                        "PROC",
                        "error",
                        (f"Process {proc} (pid {pid}) exited on signal 11 (SIGSEGV)",),
                    ),
                    LogEvent(w0 + 0.1, "HU01", "SYS", "WDOG", "fatal", (f"Watchdog: restarting {proc}",)),
                    LogEvent(w1, "HU01", "SYS", "PROC", "info", (f"{proc} restarted in", restart_ms, "ms")),
                ]
                self.episode(f, "crash", w0, w1, proc)

        seg.log_events.sort(key=lambda e: e.t)
        self.segments.append(seg)
