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
DLT: one 200 MB file, 2.4 million messages.

| Input | Tool | Language | Items | Time | Items/s | Peak memory |
|---|---|---|---|---|---|---|
| CAN + DBC | cantools 46 + python-can 4.7 (candump) | Python | 2,305,497 | 14.40 s | 160,000 | 42 MB |
| CAN + DBC | asammdf 8.8 (same frames as MF4) | Python + NumPy | 2,305,497 | 2.39 s | 965,000 | 282 MB |
| CAN + DBC | cvlog 0.1 readers (candump) | Python | 2,305,497 | 10.35 s | 223,000 | 1,212 MB |
| CAN + DBC | **cvlog + Rust readers (candump)** | Rust + Python | 2,305,497 | **0.48 s** | **4,800,000** | 940 MB |
| DLT | cvlog 0.1 readers | Python | 2,400,398 | 23.17 s | 104,000 | 1,907 MB |
| DLT | COVESA dlt-convert 2.18 `-a` (to text) | C | same file | 18.55 s | about 129,000 | 39 MB |
| DLT | dlt-core 0.20 (parse only, keeps nothing) | Rust | 2,400,398 | 1.02 s | 2,350,000 | 14 MB |

## How to read this honestly

* **CAN:** with the Rust readers, cvlog turned 2.3 M frames into a decoded table 5× faster than
  asammdf and 30× faster than the usual cantools loop. cvlog reads files on all 4 cores; cantools
  and asammdf use one. On one core the Rust reader does about 2.6 M frames/s with DBC decoding
  (measured on an M-series Mac), which is still well ahead.
* The tools do different amounts of work. cantools decodes each frame and keeps nothing.
  asammdf returns arrays per message. cvlog builds the full event table (time, ECU, ID, payload,
  every signal) ready for findings. That table is why cvlog uses more memory.
* asammdf reads MF4, its native format, converted from the same frames; the others read candump.
* **DLT is the gap:** cvlog's DLT reader is still Python. dlt-core shows a Rust parser can be
  about 20× faster. A Rust DLT reader is the next step.
* dlt-convert's time includes formatting text, which goes to `/dev/null`. It prints no count, so its rate is the file's 2.4 M messages divided by its time.
