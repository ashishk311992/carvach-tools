// Copyright 2026 CarVach
// SPDX-License-Identifier: Apache-2.0
//! Rust DLT reference for bench/compare: dlt-core's own `file_parser` example, unchanged
//! except that it prints JSON for run.py. Parses every message in full, keeps nothing.

use dlt_core::{
    parse::DltParseError,
    read::{read_message, DltMessageReader},
};
use std::{env, fs::File, path::PathBuf, time::Instant};

fn main() {
    let path = PathBuf::from(env::args().nth(1).expect("no filename given"));
    let file = File::open(&path).expect("open input file");
    let mut reader = DltMessageReader::new(file, true);
    let mut count = 0usize;
    let start = Instant::now();
    loop {
        match read_message(&mut reader, None) {
            Ok(Some(_)) => count += 1,
            Ok(None) => break,
            Err(DltParseError::ParsingHickup(_)) => continue,
            Err(e) => panic!("{e}"),
        }
    }
    let secs = start.elapsed().as_secs_f64();
    println!("{{\"tool\": \"dlt-core\", \"items\": {count}, \"work_s\": {secs}}}");
}
