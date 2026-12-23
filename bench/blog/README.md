# Lab benchmarks behind the engineering blog posts

Three scripts that measure, on open synthetic data from `cvsynth`, the effects the blog posts describe.
Everything here is synthetic. Nothing is sent anywhere.

| Script | Post | What it measures |
|---|---|---|
| `storage_layout.py` | 1 (storage), 4 (ETL) | Bytes on disk for the same 4.03 M rows as gzipped JSON lines and as Parquet in two row orders, two value types and eight ZSTD levels; CPU-seconds to write and read |
| `clickhouse_layout.py` | 2 (ClickHouse) | 20 M rows in embedded ClickHouse (chdb) under three layouts plus a coverage table: size, rows and bytes read, time and peak memory for four questions |
| `decode_once.py` | 4 (ETL) | CPU-seconds for three questions on gzipped JSON lines against Parquet, with the same engine, and the cost of decoding once |

## Run

```bash
pip install carvach-synthdata polars pyarrow numpy chdb

# Posts 1 and 4
cvsynth generate datasets/ev-fleet-faults/fleet-4w-city.yaml --seed 2027 --out data/
python bench/blog/storage_layout.py data/signals.parquet out/
python bench/blog/decode_once.py out/

# Post 2
for s in 2027 2028 2029 2030 2031; do
  cvsynth generate datasets/ev-fleet-faults/fleet-4w-city.yaml --seed $s --out fleets/s$s
done
python bench/blog/clickhouse_layout.py fleets out/
```

Each script prints Markdown tables and writes a JSON file of the same numbers.

## Results, 23 December 2026

`results/` holds the JSON from the run quoted in the posts: Linux x86_64 cloud VM, 2 cores
(Xeon 2.3 GHz), 8 GB, Python 3.13, polars 2.2, pyarrow 27, chdb 4.6 (ClickHouse 26.12).

Notes on method:

* CPU-seconds are user plus system time. Parquet writes and reads use one thread; reads are the best of three.
* ClickHouse times are the best of five warm runs as ClickHouse reports them; rows and bytes read are its own statistics.
* Peak memory is the peak resident memory of a fresh process that runs one query once, minus an idle engine.
* The scaled-integer Parquet layouts are checked to return every original value.
* Results on synthetic data show how the mechanisms behave. They are not a forecast for any real fleet.
