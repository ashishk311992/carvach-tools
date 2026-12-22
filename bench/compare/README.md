# cvlog compared with other log tools

`run.py` generates logs with cvsynth (fixed seed), then runs each tool on the same files on the
same machine, three times, and keeps the fastest run. Times cover the work only: start-up and
imports are left out for every tool alike. Peak memory is the whole process.

```bash
sudo apt-get install dlt-tools     # optional: COVESA dlt-convert
uv run --with asammdf python bench/compare/run.py /tmp/cmp --vehicles 4 --days 2 --dlt-mb 200
```

## Results, 22 December 2026

Linux x86_64 cloud VM, 4 cores (Xeon 2.1 GHz), 15 GB, Python 3.13, nothing else running.
CAN: 106 MB of candump from 4 vehicles × 2 days, 2.3 million frames, decoded with the generated DBC.
DLT: one 200 MB file, 2.4 million messages. All rows are from the same run.

| Input | Tool | Language | Items | Time | Items/s | Peak memory |
|---|---|---|---|---|---|---|
| CAN + DBC | cantools 46 + python-can 4.7 (candump) | Python | 2,305,497 | 11.62 s | 198,000 | 42 MB |
| CAN + DBC | asammdf 8.8 (same frames as MF4) | Python + NumPy | 2,305,497 | 1.85 s | 1,244,000 | 277 MB |
| CAN + DBC | cvlog 0.1 readers (candump) | Python | 2,305,497 | 7.77 s | 297,000 | 1,211 MB |
| CAN + DBC | **cvlog + Rust readers (candump)** | Rust + Python | 2,305,497 | **0.40 s** | **5,758,000** | 943 MB |
| DLT | cvlog 0.1 readers | Python | 2,400,398 | 18.12 s | 133,000 | 1,907 MB |
| DLT | **cvlog + Rust readers** | Rust + Python | 2,400,398 | **0.43 s** | **5,552,000** | 521 MB |
| DLT | COVESA dlt-convert 2.18 `-a` (to text) | C | same file | 12.43 s | about 193,000 | 39 MB |
| DLT | dlt-core 0.20 (parse only, keeps nothing) | Rust | 2,400,398 | 0.85 s | 2,818,000 | 14 MB |

Rust DLT reader alone (`read_dlt`, best of 3) by number of threads:

| Threads | Time | Messages/s |
|---|---|---|
| 1 | 0.89 s | 2.69 M |
| 2 | 0.61 s | 3.94 M |
| 4 | 0.37 s | 6.46 M |

## How to read this honestly

* **CAN:** with the Rust readers, cvlog turned 2.3 M frames into a decoded table about 4.6×
  faster than asammdf and 29× faster than the usual cantools loop. cvlog reads files on all 4
  cores; cantools and asammdf use one. On one core the Rust reader does about 2.6 M frames/s
  with DBC decoding (measured on an M-series Mac), still ahead of both.
* **DLT:** 42× faster than cvlog 0.1 and 29× faster than COVESA's dlt-convert. Against
  dlt-core, the fastest Rust DLT parser we know of, it is level on one core (0.89 s against
  0.85 s) while doing more: dlt-core parses and keeps nothing, cvlog decodes every argument to
  text and builds the table. With 4 cores cvlog is twice as fast, because it splits a file's
  records across cores.
* The tools do different amounts of work. cantools decodes each frame and keeps nothing.
  asammdf returns arrays per message. cvlog builds the full event table (time, ECU, ID,
  payload or text, every signal) ready for findings. That table is why cvlog uses more memory.
* asammdf reads MF4, its native format, converted from the same frames; the others read candump.
* dlt-convert's time includes formatting text, which goes to `/dev/null`. It prints no count,
  so its rate is the file's 2.4 M messages divided by its time.
* Runs on a shared cloud VM vary by about 20% between sessions; compare rows from one run.
