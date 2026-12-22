// Copyright 2026 CarVach
// SPDX-License-Identifier: Apache-2.0
//! Fast readers for carvach-log-analyser (`cvlog`), written in Rust.
//!
//! `cvlog` uses this module when it is installed and falls back to its Python readers
//! when it is not. Both give identical event tables; the test suite checks that.

mod candump;
mod decode;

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

#[pymodule]
fn carvach_log_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(read_candump, m)?)?;
    m.add("__version__", env!("CARGO_PKG_VERSION"))?;
    Ok(())
}
