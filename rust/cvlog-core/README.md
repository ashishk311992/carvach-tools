# carvach-log-core (preview)

Fast readers for `cvlog`, written in Rust. Optional: `cvlog` uses them when they are installed and
falls back to its Python readers when they are not. Both give identical event tables; the tests in
`packages/log-analyser/tests/test_core_parity.py` check that.

What is in Rust so far:

* candump `-l` parsing (plain or `.gz`), with the same line rules as the Python reader
* DLT files of storage-header records (plain or `.gz`): verbose arguments of every
  supported type decoded to the same text as the Python reader, non-verbose messages as id
  plus hex, the same resync after corrupt data. One file's records are decoded on several
  cores.
* DBC decoding of integer signals in non-multiplexed messages: both byte orders, signed, up to
  64 bits, CAN FD frames longer than 8 bytes. Python passes the signal layouts that cantools has
  parsed, so both sides read a DBC the same way. Multiplexed messages and float signals are
  still decoded by cantools.

The Python lock is released while a file is read, so `cvlog ingest` reads files on all cores.

## Build it into your development environment

```bash
cd rust/cvlog-core
VIRTUAL_ENV=../../.venv uvx maturin develop --release --uv
```

The Rust version is pinned in `rust-toolchain.toml`; rustup installs it on first use, alongside
(not instead of) your default toolchain.

To compare with the Python readers, set `CVLOG_PURE_PYTHON=1`.
