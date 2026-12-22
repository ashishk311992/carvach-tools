# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""Compare cvlog with the best-known tools on the same files, on the same machine.

    uv run --with asammdf python bench/compare/run.py WORKDIR [--vehicles N] [--days N] [--dlt-mb N]

Steps:

1. Generate CAN (candump + DBC) and DLT logs with cvsynth at a fixed seed.
2. Convert the CAN logs to MF4 with python-can, for asammdf (MF4 is its native format).
3. Build a large DLT file by repeating the generated ones.
4. Run every tool in its own process, three times, and keep the fastest run.
   Peak memory is read from the operating system for each process.

Tools that are not installed are skipped and listed as such: `dlt-convert` comes from
COVESA's dlt-daemon (Ubuntu package `dlt-tools`); the dlt-core reference needs cargo.
Results are printed as Markdown and saved to WORKDIR/results.json.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

SCENARIO = """\
name: compare-bench
description: Synthetic fleet used only to compare log tools.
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
"""

# Measures one command: wall time and the child's peak memory, as JSON on stdout.
MEASURE = r"""
import json, resource, subprocess, sys, time
t = time.perf_counter()
p = subprocess.run(sys.argv[1:], capture_output=True, text=True)
wall = time.perf_counter() - t
rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
rss_mb = rss / 1e6 if sys.platform == "darwin" else rss / 1e3
tail = {"out": p.stdout[-2000:], "err": p.stderr[-2000:]}
print(json.dumps({"wall_s": wall, "peak_mb": rss_mb, "rc": p.returncode, **tail}))
"""


def measure(cmd: list[str], env: dict[str, str] | None = None) -> dict:
    out = subprocess.run(
        [sys.executable, "-c", MEASURE, *cmd], capture_output=True, text=True, env={**os.environ, **(env or {})}
    )
    return json.loads(out.stdout)


def prepare(work: Path, vehicles: int, days: int, dlt_mb: int) -> dict[str, Path]:
    data = work / "data"
    if not (data / "manifest.json").exists():
        (work / "scenario.yaml").write_text(SCENARIO.format(vehicles=vehicles, days=days), encoding="utf-8")
        subprocess.run(
            ["cvsynth", "generate", str(work / "scenario.yaml"), "--seed", "7", "--out", str(data)], check=True
        )
    mf4 = work / "mf4"
    if not mf4.exists():
        import can

        mf4.mkdir()
        for log in sorted((data / "can").glob("*.log")):
            with can.MF4Writer(str(mf4 / f"{log.stem}.mf4")) as writer:
                for msg in can.LogReader(str(log)):
                    writer.on_message_received(msg)
    big = work / "dlt" / "big.dlt"
    if not big.exists():
        big.parent.mkdir(exist_ok=True)
        parts = [p.read_bytes() for p in sorted((data / "dlt").glob("*.dlt"))]
        chunk = b"".join(parts)
        with open(big, "wb") as fh:
            for _ in range(max(1, dlt_mb * 1_000_000 // len(chunk))):
                fh.write(chunk)
    return {"can": data / "can", "dbc": next(data.glob("*.dbc")), "mf4": mf4, "dlt": big.parent, "dlt_file": big}


def build_dlt_core(work: Path) -> Path | None:
    """dlt-core's own file_parser example, built as the Rust DLT reference."""
    if not shutil.which("cargo"):
        return None
    crate = work / "dlt-core-ref"
    if not crate.exists():
        subprocess.run(["cargo", "new", "-q", "--vcs", "none", str(crate)], check=True)
        subprocess.run(["cargo", "add", "-q", "dlt-core@0.20"], cwd=crate, check=True)
        (crate / "src" / "main.rs").write_text((HERE / "dlt_core_ref.rs").read_text(), encoding="utf-8")
    subprocess.run(["cargo", "build", "-q", "--release"], cwd=crate, check=True)
    return crate / "target" / "release" / "dlt-core-ref"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("workdir", type=Path)
    ap.add_argument("--vehicles", type=int, default=4)
    ap.add_argument("--days", type=int, default=2)
    ap.add_argument("--dlt-mb", type=int, default=200)
    ap.add_argument("--runs", type=int, default=3)
    args = ap.parse_args()
    work = args.workdir.resolve()
    work.mkdir(parents=True, exist_ok=True)
    paths = prepare(work, args.vehicles, args.days, args.dlt_mb)
    py = [sys.executable, str(HERE / "tools.py")]
    can_mb = sum(f.stat().st_size for f in paths["can"].glob("*.log")) / 1e6
    dlt_mb = paths["dlt_file"].stat().st_size / 1e6

    cases: list[tuple[str, str, str, list[str], dict[str, str]]] = [
        (
            "CAN + DBC",
            "cantools + python-can (candump)",
            "Python",
            [*py, "cantools", str(paths["can"]), str(paths["dbc"])],
            {},
        ),
        ("CAN + DBC", "asammdf (MF4)", "Python + NumPy", [*py, "asammdf", str(paths["mf4"]), str(paths["dbc"])], {}),
        (
            "CAN + DBC",
            "cvlog 0.1 readers (candump)",
            "Python",
            [*py, "cvlog", str(paths["can"]), str(paths["dbc"])],
            {"CVLOG_PURE_PYTHON": "1"},
        ),
        (
            "CAN + DBC",
            "cvlog + Rust readers (candump)",
            "Rust + Python",
            [*py, "cvlog", str(paths["can"]), str(paths["dbc"])],
            {},
        ),
        ("DLT", "cvlog 0.1 readers", "Python", [*py, "cvlog", str(paths["dlt"])], {"CVLOG_PURE_PYTHON": "1"}),
        ("DLT", "cvlog + Rust readers", "Rust + Python", [*py, "cvlog", str(paths["dlt"])], {}),
    ]
    if shutil.which("dlt-convert"):
        # Text output goes to /dev/null so capturing it does not cost memory or time.
        to_null = f"dlt-convert -a '{paths['dlt_file']}' > /dev/null"
        cases.append(("DLT", "COVESA dlt-convert -a (to text)", "C", ["sh", "-c", to_null], {}))
    ref = build_dlt_core(work)
    if ref:
        cases.append(("DLT", "dlt-core (parse only)", "Rust", [str(ref), str(paths["dlt_file"])], {}))

    results = []
    for group, name, lang, cmd, env in cases:
        runs = [measure(cmd, env) for _ in range(args.runs)]
        ok = [r for r in runs if r["rc"] == 0]
        if not ok:
            print(f"!! {name} failed: {runs[-1]['err'][-500:]}", file=sys.stderr)
            continue
        best = min(ok, key=lambda r: r["wall_s"])
        info = {}
        for line in reversed(best["out"].splitlines()):
            if line.startswith("{"):
                info = json.loads(line)
                break
        items = info.get("items")
        work_s = info.get("work_s", best["wall_s"])
        size = can_mb if group.startswith("CAN") else dlt_mb
        results.append(
            {
                "group": group,
                "tool": name,
                "language": lang,
                "items": items,
                "work_s": work_s,
                "wall_s": best["wall_s"],
                "peak_mb": best["peak_mb"],
                "input_mb": size,
            }
        )
        print(f"done: {name} {work_s:.2f}s", file=sys.stderr)

    cpu = platform.processor() or platform.machine()
    header = (
        f"{platform.system()} {platform.machine()} ({cpu}), {os.cpu_count()} cores, Python {platform.python_version()}"
    )
    (work / "results.json").write_text(json.dumps({"machine": header, "results": results}, indent=2), encoding="utf-8")
    print(f"Machine: {header}")
    print(
        f"CAN input: {can_mb:.0f} MB candump, {args.vehicles} vehicles x {args.days} days (seed 7). "
        f"DLT input: {dlt_mb:.0f} MB.\n"
    )
    print("| Input | Tool | Language | Items | Time | Items/s | MB/s | Peak memory |")
    print("|---|---|---|---|---|---|---|---|")
    for r in results:
        rate = f"{r['items'] / r['work_s']:,.0f}" if r["items"] else "n/a"
        items = f"{r['items']:,}" if r["items"] else "n/a"
        print(
            f"| {r['group']} | {r['tool']} | {r['language']} | {items} | {r['work_s']:.2f} s | {rate} | "
            f"{r['input_mb'] / r['work_s']:.0f} | {r['peak_mb']:,.0f} MB |"
        )


if __name__ == "__main__":
    main()
