# 0006. One Parquet event table for every input

* Status: Accepted
* Date: 2026-12-21

## Context

The analyser reads very different inputs: text logs, DLT and CAN traces. Later stages (findings, clusters, diff, report) should not care where an event came from.

## Decision

`cvlog ingest` converts every input into one Parquet table with a fixed base schema: `ts` (UTC, microseconds), `source_file`, `record`, `source_type`, `ecu`, `app`, `context`, `level`, `message`, `can_id`, and `signals`, a struct column holding decoded DBC signals. Ingest settings (root folder, DBC files and signal limits, version, file errors) are stored in Parquet key-value metadata under `carvach.ingest`. The schema is documented in `docs/formats/event-table.md`.

## Consequences

* Ingest once, analyse many times. Parquet is compact and readable by many tools.
* The `signals` struct grows with the DBC. Signal columns use the DBC signal name, and rules refer to signals by that name.
* Very large raw CAN traces produce large tables. Downsampling is a later option.
