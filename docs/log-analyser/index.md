# Log analyser (`cvlog`)

`cvlog` helps validation and diagnostics engineers get through large piles of head-unit and ECU logs quickly. It works in two steps:

1. **Ingest** every log once into a Parquet [event table](../formats/event-table.md) (`cvlog ingest`).
2. **Analyse** the table as often as needed: `summary`, `findings`, `clusters`, `diff`, `report`.

```bash
cvlog ingest logs/ --dbc vehicle.dbc --out events.parquet
cvlog summary events.parquet
cvlog findings events.parquet --rules my-rules.yaml
cvlog clusters events.parquet --top 20
cvlog diff baseline.parquet candidate.parquet
cvlog report events.parquet --rules my-rules.yaml --out report.html
```

Everything runs locally. Nothing is uploaded, and the HTML report has no external links to scripts or fonts.

## Pages

* [Ingest](ingest.md): supported formats, DBC decoding, time zones.
* [Findings and rules](findings-and-rules.md): built-in detectors and writing your own YAML rules.
* [Clusters, diff and report](clusters-diff-report.md).
* Full option list: [cvlog reference](../reference/cvlog.md).

## Exit codes

`0` success, `2` user error (unreadable input, bad rule file, missing table). `cvlog ingest` still writes a table when some files fail, lists the failures and records them in the table metadata.
