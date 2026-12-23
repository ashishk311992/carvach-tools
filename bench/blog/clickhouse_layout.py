# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""What sort key, value types and a coverage table do to ClickHouse storage, reads and memory.

    pip install carvach-synthdata chdb
    for s in 2027 2028 2029 2030 2031; do
      cvsynth generate datasets/ev-fleet-faults/fleet-4w-city.yaml --seed $s --out fleets/s$s
    done
    python clickhouse_layout.py fleets WORKDIR

Loads five independently seeded 40-car synthetic fleets (200 vehicles, 14 days, about 20 million
rows) into embedded ClickHouse (chdb) three ways:

* sig_time    floats, ORDER BY (timestamp, vehicle_id), default LZ4: rows as they arrive
* sig_veh     floats, ORDER BY (vehicle_id, timestamp), default LZ4
* sig_shaped  fixed-point decimals at each signal's resolution, Delta + ZSTD(3),
              LowCardinality strings, ORDER BY (vehicle_id, timestamp)

plus `coverage`, one row per vehicle and hour, built from the data.

Then runs four questions against each table: rows and bytes read, best time of five warm
runs, and the peak memory of a fresh process that runs the query once (minus an idle engine).
Everything is synthetic. Results are printed as Markdown and saved to WORKDIR/clickhouse_layout.json.
"""

from __future__ import annotations

import json
import os
import platform
import resource
import subprocess
import sys
from pathlib import Path

FLOATS = {  # signal -> decimal places in the source data
    "speed_kph": 2, "wheel_speed_fl_kph": 3, "wheel_speed_fr_kph": 3, "wheel_speed_rl_kph": 3,
    "wheel_speed_rr_kph": 3, "accel_pedal_pct": 1, "brake_pedal_pct": 1, "motor_torque_nm": 1,
    "motor_speed_rpm": 0, "motor_temp_c": 1, "pack_voltage_v": 2, "pack_current_a": 2, "soc_pct": 3,
    "cell_voltage_min_v": 4, "cell_voltage_max_v": 4, "cell_temp_avg_c": 2, "cell_temp_max_c": 2,
    "lv_battery_v": 3, "odometer_km": 3, "ambient_temp_c": 1,
}  # fmt: skip
STRINGS = ["vehicle_id", "segment_id", "mode", "trip_kind"]
ORDER = ["timestamp", *STRINGS, *list(FLOATS)[:18], "dcdc_active", "odometer_km", "ambient_temp_c"]
TABLES = {
    "sig_time": "floats, time order, LZ4",
    "sig_veh": "floats, vehicle order, LZ4",
    "sig_shaped": "fixed-point + Delta + ZSTD, vehicle order",
}
DAY = "2027-01-10"
QUERIES = {
    "Q1 one vehicle, one day, four signals": (
        "SELECT timestamp, speed_kph, soc_pct, lv_battery_v FROM {t} "
        f"WHERE vehicle_id = 'C-V0017' AND timestamp >= '{DAY} 00:00:00' AND timestamp < '{DAY} 24:00:00'"
    ),
    "Q2 when each vehicle last reported": "SELECT vehicle_id, max(timestamp) FROM {t} GROUP BY vehicle_id",
    "Q3 lowest 12 V reading per vehicle per day": (
        "SELECT vehicle_id, toDate(timestamp) AS d, min(lv_battery_v) FROM {t} "
        "WHERE mode = 'drive' GROUP BY vehicle_id, d"
    ),
    "Q4 largest one-step drop in state of charge per vehicle": (
        "SELECT vehicle_id, min(step) FROM (SELECT vehicle_id, soc_pct - lagInFrame(soc_pct, 1, soc_pct) OVER "
        "(PARTITION BY vehicle_id ORDER BY timestamp ROWS BETWEEN 1 PRECEDING AND CURRENT ROW) AS step FROM {t}) "
        "GROUP BY vehicle_id"
    ),
}
Q2_COVERAGE = "SELECT vehicle_id, max(last_seen) FROM coverage GROUP BY vehicle_id"


def columns(shaped: bool) -> str:
    out = []
    for name in ORDER:
        if name == "timestamp":
            out.append("timestamp DateTime64(6, 'UTC')" + (" CODEC(Delta, ZSTD(3))" if shaped else ""))
        elif name in STRINGS:
            out.append(f"{name} {'LowCardinality(String)' if shaped else 'String'}")
        elif name == "dcdc_active":
            out.append("dcdc_active Int8" + (" CODEC(ZSTD(3))" if shaped else ""))
        elif shaped:
            d = FLOATS[name]
            kind = "Decimal64" if name == "odometer_km" else "Decimal32"
            out.append(f"{name} Nullable({kind}({d})) CODEC(Delta, ZSTD(3))")
        else:
            out.append(f"{name} Float64")
    return ", ".join(out)


def build(fleets: Path, db: Path) -> None:
    from chdb import session

    s = session.Session(str(db))
    s.query(f"CREATE TABLE sig_time ({columns(False)}) ENGINE = MergeTree ORDER BY (timestamp, vehicle_id)")
    s.query(f"CREATE TABLE sig_veh ({columns(False)}) ENGINE = MergeTree ORDER BY (vehicle_id, timestamp)")
    s.query(f"CREATE TABLE sig_shaped ({columns(True)}) ENGINE = MergeTree ORDER BY (vehicle_id, timestamp)")
    for i, folder in enumerate(sorted(p for p in fleets.iterdir() if (p / "signals.parquet").exists())):
        prefix = "ABCDEFGH"[i]
        src = f"file('{(folder / 'signals.parquet').resolve()}', Parquet)"
        plain, shaped = [], []
        for name in ORDER:
            if name == "vehicle_id":
                expr = f"concat('{prefix}-', assumeNotNull(vehicle_id))"
                plain.append(expr)
                shaped.append(expr)
            elif name in FLOATS:
                plain.append(f"assumeNotNull({name})")
                d = FLOATS[name]
                kind = "Decimal64" if name == "odometer_km" else "Decimal32"
                shaped.append(f"if(isNaN({name}), NULL, toDecimal{kind[7:]}(round(assumeNotNull({name}), {d}), {d}))")
            else:
                plain.append(f"assumeNotNull({name})")
                shaped.append(f"assumeNotNull({name})")
        for table, exprs in (("sig_time", plain), ("sig_veh", plain), ("sig_shaped", shaped)):
            s.query(f"INSERT INTO {table} SELECT {', '.join(exprs)} FROM {src}")
        print("loaded", folder.name, flush=True)
    for table in TABLES:
        s.query(f"OPTIMIZE TABLE {table} FINAL")
    s.query(
        "CREATE TABLE coverage ENGINE = MergeTree ORDER BY (hour, vehicle_id) AS "
        "SELECT toStartOfHour(timestamp) AS hour, vehicle_id, count() AS records, "
        "min(timestamp) AS first_seen, max(timestamp) AS last_seen FROM sig_shaped GROUP BY hour, vehicle_id"
    )
    s.close()


def run_one(db: str, sql: str, repeats: int) -> None:
    """Child process: run one query, print ClickHouse's own statistics and this process's peak memory."""
    from chdb import session

    s = session.Session(db)
    best, stats = float("inf"), {}
    for _ in range(repeats):
        stats = json.loads(s.query(sql + " FORMAT JSON").data())
        best = min(best, stats["statistics"]["elapsed"])
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e3
    read = stats["statistics"]
    print(
        json.dumps(
            {
                "best_s": best,
                "read_rows": read["rows_read"],
                "read_bytes": read["bytes_read"],
                "result_rows": stats["rows"],
                "peak_mb": peak,
            }
        )
    )


def child(db: Path, sql: str, repeats: int) -> dict:
    out = subprocess.run(
        [sys.executable, __file__, "--one", str(db), sql, str(repeats)], capture_output=True, text=True
    )
    if out.returncode:
        raise RuntimeError(out.stderr[-2000:])
    return json.loads(out.stdout.strip().splitlines()[-1])


def measure(db: Path) -> dict:
    idle = min(child(db, "SELECT 1", 1)["peak_mb"] for _ in range(3))
    results = []
    for label, sql in QUERIES.items():
        targets = [(t, sql.format(t=t)) for t in TABLES]
        if label.startswith("Q2"):
            targets.append(("coverage", Q2_COVERAGE))
        for table, q in targets:
            timed = child(db, q, 5)
            once = child(db, q, 1)
            results.append(
                {
                    "query": label,
                    "table": table,
                    "best_ms": round(timed["best_s"] * 1e3, 2),
                    "read_rows": timed["read_rows"],
                    "read_mb": round(timed["read_bytes"] / 1e6, 2),
                    "result_rows": timed["result_rows"],
                    "peak_above_idle_mb": round(max(once["peak_mb"] - idle, 0), 1),
                }
            )
            print(results[-1], flush=True)
    return {"idle_mb": round(idle, 1), "queries": results}


def sizes(db: Path) -> list[dict]:
    sql = (
        "SELECT table, sum(rows) AS rows, sum(data_compressed_bytes) AS disk, sum(data_uncompressed_bytes) AS raw, "
        "sum(primary_key_bytes_in_memory_allocated) AS pk, sum(marks) AS marks FROM system.parts "
        "WHERE active AND database = currentDatabase() GROUP BY table ORDER BY table FORMAT JSONEachRow"
    )
    code = "import sys; from chdb import session; s = session.Session(sys.argv[1]); print(s.query(sys.argv[2]).data())"
    out = subprocess.run([sys.executable, "-c", code, str(db), sql], capture_output=True, text=True, check=True)
    return [json.loads(line) for line in out.stdout.strip().splitlines() if line.startswith("{")]


def main() -> None:
    if sys.argv[1] == "--one":
        run_one(sys.argv[2], sys.argv[3], int(sys.argv[4]))
        return
    fleets, work = Path(sys.argv[1]), Path(sys.argv[2])
    work.mkdir(parents=True, exist_ok=True)
    db = work / "ch"
    if not db.exists():
        subprocess.run([sys.executable, __file__, "--build", str(fleets), str(db)], check=True)
    table_sizes = sizes(db)
    measured = measure(db)
    import chdb

    out = {
        "machine": {"platform": platform.platform(), "cpus": os.cpu_count(), "python": platform.python_version()},
        "versions": {"chdb": chdb.__version__, "clickhouse": chdb.engine_version},
        "tables": table_sizes,
        **measured,
    }
    (work / "clickhouse_layout.json").write_text(json.dumps(out, indent=2))

    print("\n| Table | Rows | On disk | Uncompressed | Primary index in memory |")
    print("|---|---|---|---|---|")
    for t in table_sizes:
        disk, raw, pk = int(t["disk"]) / 1e6, int(t["raw"]) / 1e6, int(t["pk"]) / 1e3
        print(f"| {t['table']} | {int(t['rows']):,} | {disk:.1f} MB | {raw:.0f} MB | {pk:.1f} kB |")
    print(f"\nIdle engine: {measured['idle_mb']} MB\n")
    print("| Query | Table | Rows read | Data read | Best of 5 | Peak memory above idle |")
    print("|---|---|---|---|---|---|")
    for r in measured["queries"]:
        cells = [r["query"], r["table"], f"{r['read_rows']:,}", f"{r['read_mb']} MB", f"{r['best_ms']} ms"]
        print("| " + " | ".join(cells) + f" | {r['peak_above_idle_mb']} MB |")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--build":
        build(Path(sys.argv[2]), Path(sys.argv[3]))
    else:
        main()
