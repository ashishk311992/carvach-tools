# Ingest

```bash
cvlog ingest PATHS... [--dbc FILE ...] [--out events.parquet] [--year YYYY] [--tz-offset HOURS]
```

`PATHS` are files or folders; folders are searched recursively. Gzip-compressed files (`.gz`) are read directly.

## Supported inputs

| Input | Detected by | Notes |
|---|---|---|
| DLT | `.dlt`, or files starting with `DLT\x01` | storage-header files; verbose payloads decoded, non-verbose shown as hex. See [DLT support](../formats/dlt.md). |
| candump | text file whose first line looks like `(1700000000.123456) can0 123#...` | Linux can-utils `candump -l` format |
| Vector ASC | `.asc` | absolute time from the `date` header; local time, so use `--tz-offset` |
| BLF, TRC, MF4 | `.blf`, `.trc`, `.mf4` | read through python-can; MF4 needs the `mf4` extra |
| Android logcat | `MM-DD HH:MM:SS.mmm pid tid L tag: message` | `threadtime` format |
| syslog | `Mon DD HH:MM:SS host app[pid]: message` | |
| ISO-timestamped text | `2027-01-04T10:00:00.123Z LEVEL [tag] message` and close variants | |
| other text | `.log`, `.txt`, `.out`, ... | one event per line, no time; level guessed from keywords such as ERROR or WARN |

Files with data or document extensions (`.parquet`, `.csv`, `.json`, `.dbc`, `.yaml`, `.html`, `.md`, `.zip`) are skipped. A file that cannot be read is listed with its error; the rest are still ingested.

## DBC decoding

Give one or more `--dbc` files. Every CAN frame whose ID is in a DBC is decoded into the `signals` struct column, one field per signal name. Little-endian, non-multiplexed messages use a fast vectorised path; everything else goes through cantools. Signal minimum, maximum, unit and message cycle times are stored in the table metadata and used by the range and CAN-gap detectors.

If two DBC files define the same CAN ID, the first file given wins.

## Time

All times in the table are UTC. DLT and candump carry epoch times. Text and ASC logs usually carry local time: pass `--tz-offset 5.5` (for example) to convert. Formats without a year (logcat, syslog) take it from `--year`, or else from the file's modification date.

## Performance

These figures are for the Python readers that the published 0.1.0 package uses. Measured on an Apple laptop (M-series, 10 cores, Python 3.13) with `scripts/bench_speed.py`, on 10 vehicles × 3 days of synthetic logs (seed 7):

| Input | Step | Events | Time | Events per second |
|---|---|---|---|---|
| CAN, candump + DBC (383 MB, 30 files) | ingest | 8,328,076 | 72.8 s | 114,000 |
| CAN + DLT | findings | 8,331,457 | 7.9 s | 1,050,000 |
| CAN + DLT | clusters | 8,331,457 | 2.0 s | 4,270,000 |
| CAN + DLT | report | 8,331,457 | 8.7 s | 960,000 |

So a day of CAN traffic from ten cars takes about a minute to ingest, and every step after that takes seconds, because it works on the Parquet table. Ingest time grows linearly with the number of frames: a smaller run (3 vehicles, 1 day) ran at about 100,000 events per second. Memory use also grows with the number of events, because the table is built in memory before it is written.

To measure on your own machine:

```bash
uv run python scripts/bench_speed.py --vehicles 10 --days 3
```

Ingest spends most of its time parsing candump lines in Python. The optional Rust readers in [`rust/cvlog-core`](https://github.com/itsjungleee/carvach-tools/tree/main/rust/cvlog-core) (preview, built from source for now) remove most of that time: on a 4-core Linux VM they read and decoded 2.3 million CAN frames in 0.40 s and 2.4 million DLT messages in 0.43 s, against 7.8 s and 18.1 s for the Python readers. The comparison with other tools is in [`bench/compare`](https://github.com/itsjungleee/carvach-tools/tree/main/bench/compare).
