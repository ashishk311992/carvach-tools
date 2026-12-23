# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""What one question costs on text-encoded messages and on typed columns, with the same engine.

    pip install chdb
    python storage_layout.py data/signals.parquet WORKDIR      # writes A.jsonl.gz and G.parquet
    python decode_once.py WORKDIR

Uses embedded ClickHouse (chdb) for both paths, so the only difference is the format:

* text path:  every question reads WORKDIR/A.jsonl.gz (gzip-compressed JSON lines, 4.03 M messages)
* typed path: decode A.jsonl.gz once into Parquet, then every question reads the Parquet file

Reports CPU-seconds (user + system, all threads) and wall time, best of three.
Everything is synthetic. Results are saved to WORKDIR/decode_once.json.
"""

from __future__ import annotations

import json
import os
import platform
import sys
import time
from pathlib import Path

import chdb

QUESTIONS = {
    "Lowest 12 V reading per vehicle per day": (
        "SELECT vehicle_id, toDate(timestamp) AS d, min(lv_battery_v) FROM {src} "
        "WHERE mode = 'drive' GROUP BY vehicle_id, d"
    ),
    "When each vehicle last reported": "SELECT vehicle_id, max(timestamp) FROM {src} GROUP BY vehicle_id",
    "Mean speed and energy use per trip kind": (
        "SELECT trip_kind, avg(speed_kph), sum(pack_voltage_v * pack_current_a) / 3.6e6 FROM {src} "
        "WHERE mode = 'drive' GROUP BY trip_kind"
    ),
}


def cpu() -> float:
    t = os.times()
    return t.user + t.system


def timed(sql: str, repeats: int = 3) -> dict:
    best_cpu, best_wall = float("inf"), float("inf")
    for _ in range(repeats):
        c0, w0 = cpu(), time.perf_counter()
        chdb.query(sql, "Null")
        best_cpu, best_wall = min(best_cpu, cpu() - c0), min(best_wall, time.perf_counter() - w0)
    return {"cpu_s": round(best_cpu, 3), "wall_s": round(best_wall, 3)}


def main() -> None:
    work = Path(sys.argv[1]).resolve()
    text = f"file('{work / 'A.jsonl.gz'}', JSONEachRow)"
    typed_path = work / "decoded.parquet"
    typed = f"file('{typed_path}', Parquet)"
    rows = int(chdb.query(f"SELECT count() FROM file('{work / 'G.parquet'}', Parquet)", "CSV").data().strip())

    def decode() -> None:
        typed_path.unlink(missing_ok=True)
        chdb.query(
            f"INSERT INTO FUNCTION file('{typed_path}', Parquet) SELECT * FROM {text} "
            "SETTINGS output_format_parquet_compression_method = 'zstd'",
            "Null",
        )

    best_cpu, best_wall = float("inf"), float("inf")
    for _ in range(3):
        c0, w0 = cpu(), time.perf_counter()
        decode()
        best_cpu, best_wall = min(best_cpu, cpu() - c0), min(best_wall, time.perf_counter() - w0)
    out = {
        "rows": rows,
        "machine": {"platform": platform.platform(), "cpus": os.cpu_count(), "python": platform.python_version()},
        "versions": {"chdb": chdb.__version__, "clickhouse": chdb.engine_version},
        "decode_once": {"cpu_s": round(best_cpu, 3), "wall_s": round(best_wall, 3)},
        "questions": [],
    }
    for name, sql in QUESTIONS.items():
        out["questions"].append(
            {"question": name, "text": timed(sql.format(src=text)), "typed": timed(sql.format(src=typed))}
        )
        print(out["questions"][-1], flush=True)
    (work / "decode_once.json").write_text(json.dumps(out, indent=2))

    d = out["decode_once"]
    rate = rows / d["cpu_s"] / 1e6
    print(f"\n{rows:,} messages. Decode once: {d['cpu_s']} CPU-s, {d['wall_s']} s wall")
    print(f"({rate:.2f} M messages per CPU-second)\n")
    print("| Question | Text: CPU-s | Typed: CPU-s | Ratio | Text: wall | Typed: wall |")
    print("|---|---|---|---|---|---|")
    for q in out["questions"]:
        t, p = q["text"], q["typed"]
        ratio = t["cpu_s"] / max(p["cpu_s"], 1e-3)
        print(f"| {q['question']} | {t['cpu_s']} | {p['cpu_s']} | {ratio:.0f}x | {t['wall_s']} s | {p['wall_s']} s |")


if __name__ == "__main__":
    main()
