# Event table

`cvlog ingest` writes one Parquet file (zstd-compressed). Every other `cvlog` command reads it, and so can pandas, DuckDB, Spark or any Parquet reader.

## Columns

| Column | Type | Meaning |
|---|---|---|
| `ts` | timestamp (µs, UTC) | event time; null when the source has none |
| `source_file` | string | path relative to the common folder of the inputs |
| `record` | int64 | line number (text, candump, ASC) or message index (DLT, binary CAN) |
| `source_type` | string | `dlt`, `can` or `text` |
| `ecu` | string | DLT ECU ID, CAN channel, or syslog host |
| `app` | string | DLT application ID, log tag or process, or CAN message name from the DBC |
| `context` | string | DLT context ID, pid/tid, or CAN ID in hex |
| `level` | string | `fatal`, `error`, `warn`, `info`, `debug`, `verbose` for log lines; `data` for CAN frames; `app_trace`, `nw_trace` or `control` for DLT non-log messages |
| `message` | string | log text, or the CAN payload as hex |
| `can_id` | int64, nullable | CAN arbitration ID (CAN rows only) |
| `signals` | struct of float64 | decoded DBC signals, one field per signal name; present only when a DBC was given |

## Metadata

The Parquet key-value metadata key `carvach.ingest` holds JSON with:

* `tool` and `version`: the package and version that wrote the table;
* `root`: the common folder that `source_file` paths are relative to;
* `dbc`: the DBC files used;
* `signals`: minimum, maximum and unit of each DBC signal;
* `cycle_times`: DBC message cycle times;
* `files`: each file with its detected kind, row count and any error;
* `tz_offset_hours`: the time-zone offset applied.

Read it with:

```python
import json, pyarrow.parquet as pq

meta = json.loads(pq.read_schema("events.parquet").metadata[b"carvach.ingest"])
```

## Stability

The base columns are stable within a minor version. New columns may be added; readers should select columns by name.
