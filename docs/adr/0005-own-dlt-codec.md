# 0005. Our own DLT reader and writer

* Status: Accepted
* Date: 2026-12-21

## Context

DLT (AUTOSAR Diagnostic Log and Trace) is the main log format of head units. Existing Python options are either unmaintained, tied to C libraries (the GENIVI dlt-daemon, MPL-2.0), or carry licences outside our policy.

## Decision

Implement a small clean-room DLT codec from the public AUTOSAR protocol description:

* **Writer** (`carvach_synthdata.writers.dlt`): storage header, standard header with ECU ID, session and timestamp, extended header, and verbose arguments (string, bool, signed and unsigned integers, float).
* **Reader** (`carvach_log_analyser.formats.dlt`): reads storage-header files, decodes verbose arguments, shows non-verbose payloads as hex, and resynchronises on the `DLT\x01` pattern after a corrupt record instead of stopping.

The writer and reader live in separate packages and share no code, so the round-trip test checks two independent implementations against each other.

## Consequences

* No native dependencies; works on Windows.
* Non-verbose messages need a FIBEX or ARXML description to decode. That is out of scope for now and listed in the roadmap.
* Big-endian payloads and the less common argument types (raw, fixed point, trace info) are read but only partly decoded.
