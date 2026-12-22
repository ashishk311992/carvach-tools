// Copyright 2026 CarVach
// SPDX-License-Identifier: Apache-2.0
//! Fast readers for carvach-log-analyser (`cvlog`), written in Rust.
//!
//! `cvlog` uses this module when it is installed and falls back to its Python readers
//! when it is not. Both give identical event tables; the test suite checks that.

mod candump;
mod decode;
mod dlt;

use std::path::PathBuf;

use pyo3::exceptions::{PyOSError, PyValueError};
use pyo3::prelude::*;
use pyo3_arrow::PyRecordBatch;

use crate::decode::{Layouts, SignalSpec};

/// Read a candump `-l` file (optionally `.gz`) into a pyarrow RecordBatch.
///
/// `layouts` lists, per CAN id, the signals to decode as
/// `(name, start_bit, length, little_endian, signed, scale, offset)`.
/// The Python lock is released while the file is read and decoded.
#[pyfunction]
#[pyo3(signature = (path, layouts=None))]
fn read_candump(
    py: Python<'_>,
    path: PathBuf,
    layouts: Option<Vec<(u32, Vec<SignalSpec>)>>,
) -> PyResult<Py<PyAny>> {
    let layouts = Layouts::new(layouts.unwrap_or_default());
    let bytes = py
        .detach(|| candump::read_file(&path))
        .map_err(|e| PyOSError::new_err(format!("{}: {e}", path.display())))?;
    let batch = py
        .detach(|| candump::parse(&bytes, &layouts))
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    Ok(PyRecordBatch::new(batch).into_pyarrow(py)?.unbind())
}

/// Read a DLT file (storage-header records, optionally `.gz`) into pyarrow RecordBatches.
///
/// Columns: ts (microseconds), record, ecu, app, context, level, message. Records are
/// decoded on up to `threads` threads; the batches come back in record order. The Python
/// lock is released meanwhile.
#[pyfunction]
#[pyo3(signature = (path, threads=1))]
fn read_dlt(py: Python<'_>, path: PathBuf, threads: usize) -> PyResult<Vec<Py<PyAny>>> {
    let bytes = py
        .detach(|| candump::read_file(&path))
        .map_err(|e| PyOSError::new_err(format!("{}: {e}", path.display())))?;
    let batches = py
        .detach(|| dlt::parse(&bytes, threads))
        .map_err(|e| PyValueError::new_err(e.to_string()))?;
    batches
        .into_iter()
        .map(|b| Ok(PyRecordBatch::new(b).into_pyarrow(py)?.unbind()))
        .collect()
}

#[pymodule]
fn carvach_log_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(read_candump, m)?)?;
    m.add_function(wrap_pyfunction!(read_dlt, m)?)?;
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    Ok(())
}
