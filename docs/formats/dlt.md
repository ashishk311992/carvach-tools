# DLT support

DLT (Diagnostic Log and Trace) is the AUTOSAR log protocol used by many head units and ECUs. Both tools include a small, independent implementation written from the public protocol description ([ADR 0005](../adr/0005-own-dlt-codec.md)).

## Reading (`cvlog`)

| Feature | Support |
|---|---|
| Storage header (`DLT\x01`, seconds, microseconds, ECU ID) | yes; used for `ts` |
| Standard header: ECU ID, session ID, timestamp, big and little endian | yes |
| Extended header: message type, log level, app and context IDs | yes |
| Verbose arguments: string, bool, signed and unsigned integers, floats | yes; joined into `message` |
| Verbose raw data | shown as hex |
| Verbose arrays, structs, fixed-point and trace-info arguments | not decoded: `<undecoded>` from that argument on |
| Non-verbose messages | payload shown as hex with the message ID; decoding needs a FIBEX or ARXML file (not supported yet) |
| Trace and control messages | kept, with level `app_trace`, `nw_trace` or `control` |
| Corrupt or truncated records | skipped; the reader resynchronises on the next storage header |
| Serial header or live TCP stream | no; save to a `.dlt` file first |

`level` is taken from the DLT log level (fatal, error, warn, info, debug, verbose). `ecu`, `app` and `context` hold the DLT IDs.

## Writing (`cvsynth`)

Generated `.dlt` files use storage headers, standard headers with ECU ID, session ID and timestamp (time since boot), extended headers and verbose arguments. They follow the public file format; checking them in third-party DLT viewers is on the release checklist.
