# Copyright 2026 Yaanpedia Technology Private Limited (CarVach)
# SPDX-License-Identifier: Apache-2.0
"""Time cvlog on a reproducible synthetic log set and print a Markdown table.

    uv run python scripts/bench_speed.py [WORKDIR] [--vehicles N] [--days N]

Generates CAN (candump + DBC) and DLT logs with cvsynth at a fixed seed, then times
`cvlog ingest`, `findings`, `clusters` and `report` on them. Everything stays in WORKDIR
(default: a temporary folder). Nothing is sent anywhere.
"""

from __future__ import annotations

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import polars as pl

SCENARIO = """\
name: speed-bench
description: Synthetic fleet used only to time cvlog.
start_date: 2027-01-04
utc_offset_hours: 5.5
vehicle: {{preset: ev-4w, overrides: {{}}}}
fleet: {{vehicles: {vehicles}, days: {days}}}
climate: {{ambient_mean_c: 31, ambient_daily_swing_c: 8}}
driving:
  trips_per_day: [2, 3]
  mix: {{city: 0.7, highway: 0.1, traffic_jam: 0.2}}
  start_soc_pct: [60, 95]
charging: {{home_kw: 3.3, fast_kw: 30, charge_below_soc_pct: 45}}
sampling: {{drive_hz: 1, charge_period_s: 10}}
outputs:
  formats: [parquet, candump, dlt]
  log_vehicles: {vehicles}
faults:
  - {{type: can_loss, vehicles: 1, start_day: 0}}
  - {{type: hu_app_crash, vehicles: 1, start_day: 0}}
  - {{type: sensor_dropout, vehicles: 1, start_day: 0}}
"""


def run(cmd: list[str], cwd: Path) -> float:
    start = time.perf_counter()
    subprocess.run(cmd, cwd=cwd, check=True, stdout=subprocess.DEVNULL)
    return time.perf_counter() - start


def size_mb(path: Path) -> float:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1e6


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workdir", nargs="?", type=Path)
    ap.add_argument("--vehicles", type=int, default=10)
    ap.add_argument("--days", type=int, default=3)
    args = ap.parse_args()
    work = args.workdir or Path(tempfile.mkdtemp(prefix="cvlog-bench-"))
    work.mkdir(parents=True, exist_ok=True)
    cvsynth, cvlog = shutil.which("cvsynth"), shutil.which("cvlog")
    if not cvsynth or not cvlog:
        sys.exit("cvsynth and cvlog must be on PATH (run with `uv run`).")

    (work / "scenario.yaml").write_text(SCENARIO.format(vehicles=args.vehicles, days=args.days), encoding="utf-8")
    shutil.rmtree(work / "data", ignore_errors=True)
    gen = run([cvsynth, "generate", "scenario.yaml", "--seed", "7", "--out", "data"], work)
    data = work / "data"
    dbc = next(data.glob("*.dbc"))

    rows: list[tuple[str, str, float, int]] = []
    for name, src, extra in [("CAN (candump + DBC)", data / "can", ["--dbc", str(dbc)]), ("DLT", data / "dlt", [])]:
        out = work / f"events-{src.name}.parquet"
        t = run([cvlog, "ingest", str(src), "-o", str(out), *extra], work)
        n = pl.scan_parquet(out).select(pl.len()).collect().item()
        rows.append((name, f"ingest {size_mb(src):.0f} MB", t, n))
    both = work / "events-all.parquet"
    t = run([cvlog, "ingest", str(data / "can"), str(data / "dlt"), "--dbc", str(dbc), "-o", str(both)], work)
    n = pl.scan_parquet(both).select(pl.len()).collect().item()
    rows.append(("CAN + DLT", "ingest", t, n))
    for cmd in (["findings", str(both), "--json"], ["clusters", str(both)], ["report", str(both), "-o", "report.html"]):
        rows.append(("CAN + DLT", cmd[0], run([cvlog, *cmd], work), n))

    cpu = platform.processor() or platform.machine()
    system = f"{platform.system()} {platform.release()}"
    print(f"Machine: {system}, {cpu}, {os.cpu_count()} cores, Python {platform.python_version()}")
    print(f"Data: {args.vehicles} vehicles x {args.days} days, seed 7, generated in {gen:.1f} s, in {work}\n")
    print("| Input | Step | Events | Time | Events per second |")
    print("|---|---|---|---|---|")
    for name, step, secs, events in rows:
        print(f"| {name} | {step} | {events:,} | {secs:.1f} s | {events / secs:,.0f} |")


if __name__ == "__main__":
    main()
