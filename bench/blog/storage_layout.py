# Copyright 2026 CarVach
# SPDX-License-Identifier: Apache-2.0
"""How much of a telemetry store's size comes from representation, row order, value type and codec.

    pip install carvach-synthdata polars pyarrow numpy
    cvsynth generate datasets/ev-fleet-faults/fleet-4w-city.yaml --seed 2027 --out data/
    python storage_layout.py data/signals.parquet WORKDIR

Writes the same 4.03 million signal rows (40 synthetic electric cars, 14 days) as:

* gzip-compressed JSON lines in arrival order: a stand-in for text-encoded message files
* Parquet with 64-bit floats, in arrival order (sorted by time) and vehicle order (vehicle, then time)
* Parquet with every signal stored at its own resolution as a scaled integer, delta-encoded,
  in both row orders
* a ZSTD level sweep on the last layout

and reports bytes on disk, CPU-seconds to write and CPU-seconds to read everything back
(one thread). The scaled-integer tables are checked to give back the original values.
Everything is synthetic. Results are printed as Markdown and saved to WORKDIR/storage_layout.json.
"""

from __future__ import annotations

import gzip
import json
import os
import platform
import shutil
import sys
from pathlib import Path

import numpy as np
import polars as pl
import pyarrow as pa
import pyarrow.parquet as pq

ROW_GROUP = 1 << 20
ARRIVAL = ["timestamp", "vehicle_id"]
VEHICLE = ["vehicle_id", "timestamp"]


def cpu() -> float:
    t = os.times()
    return t.user + t.system + t.children_user + t.children_system


def write_parquet(table: pa.Table, path: Path, codec: str, level: int | None, **kw) -> float:
    c0 = cpu()
    pq.write_table(table, path, compression=codec, compression_level=level, row_group_size=ROW_GROUP, **kw)
    return cpu() - c0


def read_parquet(path: Path) -> float:
    best = float("inf")
    for _ in range(3):
        c0 = cpu()
        pq.read_table(path, use_threads=False)
        best = min(best, cpu() - c0)
    return best


def decimals(df: pl.DataFrame) -> dict[str, int]:
    """Smallest number of decimal places that reproduces every value of each float column."""
    out = {}
    for name, dtype in df.schema.items():
        if dtype != pl.Float64:
            continue
        x = df[name].to_numpy()
        x = x[~np.isnan(x)]
        out[name] = next(d for d in range(9) if np.allclose(np.round(x, d), x, atol=1e-9, rtol=0))
    return out


def to_native(df: pl.DataFrame, dec: dict[str, int]) -> pl.DataFrame:
    """Each signal as the narrowest integer that holds value * 10^decimals; invalid readings as null."""
    cols = []
    for name, d in dec.items():
        peak = float(df[name].fill_nan(None).abs().max()) * 10**d
        dtype = pl.Int16 if peak < 32_000 else pl.Int32 if peak < 2e9 else pl.Int64
        cols.append((pl.col(name).fill_nan(None) * 10**d).round(0).cast(dtype).alias(name))
    return df.with_columns(cols)


def check_native(df: pl.DataFrame, native: pl.DataFrame, dec: dict[str, int]) -> None:
    for name, d in dec.items():
        a = df[name].to_numpy()
        b = native[name].cast(pl.Float64).to_numpy() / 10**d
        assert np.allclose(a, b, atol=1e-9, rtol=0, equal_nan=True), name


def main() -> None:
    src, work = Path(sys.argv[1]), Path(sys.argv[2])
    work.mkdir(parents=True, exist_ok=True)
    pa.set_cpu_count(1)
    pa.set_io_thread_count(1)
    df = pl.read_parquet(src)
    rows = df.height
    dec = decimals(df)
    native = to_native(df, dec)
    check_native(df, native, dec)
    results: list[dict] = []

    def record(name: str, path: Path, write_cpu: float, **extra) -> None:
        row = {"name": name, "bytes": path.stat().st_size, "write_cpu_s": round(write_cpu, 2), **extra}
        if path.suffix == ".parquet":
            row["read_cpu_s"] = round(read_parquet(path), 2)
        results.append(row)
        print(row, flush=True)

    # A. Text-encoded messages in arrival order, gzip level 6 (the gzip default).
    raw = work / "arrival.jsonl"
    c0 = cpu()
    df.sort(ARRIVAL).write_ndjson(raw)
    with open(raw, "rb") as fin, gzip.open(work / "A.jsonl.gz", "wb", compresslevel=6) as fout:
        shutil.copyfileobj(fin, fout, 1 << 24)
    record("A. JSON lines + gzip, arrival order", work / "A.jsonl.gz", cpu() - c0, raw_bytes=raw.stat().st_size)
    raw.unlink()

    # B to D. Typed columns, 64-bit floats.
    t = df.sort(ARRIVAL).to_arrow()
    record(
        "B. Parquet, floats, arrival order, Snappy",
        work / "B.parquet",
        write_parquet(t, work / "B.parquet", "snappy", None),
    )
    record(
        "C. Parquet, floats, arrival order, ZSTD-3", work / "C.parquet", write_parquet(t, work / "C.parquet", "zstd", 3)
    )
    t = df.sort(VEHICLE).to_arrow()
    record(
        "D. Parquet, floats, vehicle order, ZSTD-3", work / "D.parquet", write_parquet(t, work / "D.parquet", "zstd", 3)
    )
    del t, df

    # E to G. Signals at their own resolution as scaled integers, delta-encoded.
    ints = [*dec, "timestamp"]
    enc = {
        "use_dictionary": [c for c in native.columns if c not in ints],
        "column_encoding": dict.fromkeys(ints, "DELTA_BINARY_PACKED"),
    }
    t = native.sort(ARRIVAL).to_arrow()
    record(
        "E. Parquet, scaled integers + delta, arrival order, ZSTD-3",
        work / "E.parquet",
        write_parquet(t, work / "E.parquet", "zstd", 3, **enc),
    )
    t = native.sort(VEHICLE).to_arrow()
    record(
        "F. Parquet, scaled integers + delta, vehicle order, ZSTD-3",
        work / "F.parquet",
        write_parquet(t, work / "F.parquet", "zstd", 3, **enc),
    )
    record(
        "G. Parquet, scaled integers + delta, vehicle order, ZSTD-19",
        work / "G.parquet",
        write_parquet(t, work / "G.parquet", "zstd", 19, **enc),
    )

    # ZSTD level sweep on layout F/G.
    sweep = []
    for level in (1, 3, 6, 9, 12, 15, 19, 22):
        path = work / f"sweep-{level}.parquet"
        wc = write_parquet(t, path, "zstd", level, **enc)
        sweep.append(
            {
                "level": level,
                "bytes": path.stat().st_size,
                "write_cpu_s": round(wc, 2),
                "read_cpu_s": round(read_parquet(path), 2),
            }
        )
        print(sweep[-1], flush=True)
        path.unlink()

    out = {
        "rows": rows,
        "decimals": dec,
        "machine": {"platform": platform.platform(), "cpus": os.cpu_count(), "python": platform.python_version()},
        "versions": {"polars": pl.__version__, "pyarrow": pa.__version__},
        "layouts": results,
        "zstd_sweep": sweep,
    }
    (work / "storage_layout.json").write_text(json.dumps(out, indent=2))

    print(f"\n{rows:,} rows\n")
    print("| Representation | On disk | Bytes per row | Write CPU-s | Full read CPU-s |")
    print("|---|---|---|---|---|")
    for r in results:
        rd = f"{r['read_cpu_s']:.2f}" if "read_cpu_s" in r else ""
        print(f"| {r['name']} | {r['bytes'] / 1e6:.1f} MB | {r['bytes'] / rows:.1f} | {r['write_cpu_s']:.1f} | {rd} |")
    print("\n| ZSTD level | On disk | Write CPU-s | Full read CPU-s |")
    print("|---|---|---|---|")
    for s in sweep:
        print(f"| {s['level']} | {s['bytes'] / 1e6:.1f} MB | {s['write_cpu_s']:.1f} | {s['read_cpu_s']:.2f} |")


if __name__ == "__main__":
    main()
