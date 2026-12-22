# Findings and rules

```bash
cvlog findings events.parquet [--rules FILE_OR_SET ...] [--no-builtin] [--min-severity error] [--all] [--json] [--out findings.csv]
```

A **finding** is something worth a look: one row with `ts`, `end_ts`, `source_file`, `record` (line or index), `category`, `rule_id`, `severity` (critical, error, warning, info), `title`, `detail`, `ecu`, `app` and `count`. By default `cvlog findings` prints them grouped by title; `--all` lists each one. `--out` writes `.csv`, `.json` or `.parquet`.

Use `--min-severity info|warning|error|critical` to include only findings at or above the given severity. For example, `--min-severity error` keeps error and critical findings. The default includes all severities. The filter applies to grouped and detailed views, JSON and exported files.

## Built-in detectors

These always run:

| Detector | Finds |
|---|---|
| Log level (`log-level`) | every `error` or `fatal` log line not already matched by a rule |
| CAN gaps (`can-gap`) | a cyclic message missing for longer than `--gap-factor` (default 3) times its normal period. When most cyclic messages stop at once it is reported as one whole-bus gap (`can_bus_gap`). Periods are measured from the log itself, so no DBC is needed. |
| DBC range (`dbc-range`) | decoded signal values outside the DBC minimum and maximum, for example an invalid `0xFFFF` sensor value |

## Built-in rules

The `builtin` rule set (`cvlog rules` lists it) looks for crashes, watchdog actions, timeouts, CAN bus problems, out-of-memory, DTCs mentioned in logs, telltales and low supply voltage. Turn it off with `--no-builtin`.

## Writing rules

Rules are YAML. Pass a file with `--rules my-rules.yaml`, or the name of a packaged set (`--rules demo-dbc`).

```yaml
rules:
  - id: nav-reroute-loop            # unique id
    type: log_pattern               # regex on the log message
    pattern: 'Reroute #(?P<n>\d+)'  # Python regex; named groups can be used in the title
    category: navigation
    severity: warning               # critical, error, warning or info (default warning)
    title: 'Navigation reroute {n}'

  - id: pack-hot
    type: signal_threshold          # a decoded DBC signal compared with a value
    signal: CellTempMax             # signal name as in the DBC
    op: ">"                         # <, <=, >, >=, ==, !=
    value: 55
    merge_gap_s: 30                 # hits closer than this become one finding
    severity: error
    title: Cell temperature above 55 degC

  - id: cell-spread
    type: signal_spread             # signal minus another signal, compared with a value
    signal: CellVoltageMax
    minus: CellVoltageMin
    op: ">"
    value: 0.06
    title: Cell voltage spread above 60 mV

  - id: dtc-on-can
    type: signal_event              # every frame where the signal is non-zero
    signal: DtcCode
    format: dtc                     # render 24-bit values as DTC codes, e.g. P0562
    title: 'DTC {value} reported on CAN'
```

A rule file with a mistake is rejected with exit code 2 and a message naming the rule and the problem.

Keep rules that mention your own signal names or suppliers in your own private files. The packaged sets only use generic patterns and the invented demo DBC.
