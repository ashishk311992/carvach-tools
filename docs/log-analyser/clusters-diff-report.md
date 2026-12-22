# Clusters, diff and report

## Clusters

```bash
cvlog clusters events.parquet [--top 20] [--min-level warn] [--sort spread|size|score] [--similarity 0.5]
```

Error and warning lines that differ only in numbers, IDs or addresses are grouped into one **template**. For example `Rx timeout id=0x101 after 412 ms` and `Rx timeout id=0x102 after 87 ms` both become `Rx timeout id=<*> after <*> ms`.

How it works (see [ADR 0007](../adr/0007-drain-clustering.md)):

1. Mask variable parts: numbers, hex values, UUIDs and IP addresses become `<*>`. Codes like `P0562` and words with digits are kept.
2. Group lines with the same number of tokens and the same first token, then join a line to the most similar template if at least `--similarity` of its tokens match.
3. Give each template a stable ID (a hash of the template text), so the same cluster has the same ID in another run.

Each cluster shows its size, how many files it appears in, the apps that logged it, first and last time, the worst level, and an example line. `--sort spread` (default) puts clusters that appear in the most files first: a problem that shows up on many vehicles or test runs is usually the one to look at. `score` combines size, spread and severity.

## Diff

```bash
cvlog diff baseline.parquet candidate.parquet [--factor 2.0] [--show-same] [--json]
```

Compares two event tables, for example two software builds or two test runs:

* **Clusters and findings**: `new`, `missing`, `more` or `fewer`. Counts are normalised to events per log hour, so runs of different length can be compared; `--factor` sets how big a change counts as more or fewer.
* **CAN timing**: the median period of each CAN message in both runs, flagged `new`, `missing` or `changed` when the period moves by more than 10%.

## Report

```bash
cvlog report events.parquet [--rules FILE_OR_SET ...] [--min-severity error] --out report.html
```

One self-contained HTML file with:

* a summary of files, events, levels and time span;
* findings grouped by severity, with links to the source line (paths are relative to the report, so keep the report next to the logs or adjust links);
* a timeline of findings per file;
* the top clusters;
* the list of ingested files and any errors.

Use `--min-severity info|warning|error|critical` to filter the findings counts, tables and timeline. It does not change the event summary or failure clusters. By default all findings are included.

The report has no JavaScript or external resources, so it opens offline and can be attached to a ticket.
