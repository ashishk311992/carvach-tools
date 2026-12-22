// Copyright 2026 CarVach
// SPDX-License-Identifier: Apache-2.0
//! candump `-l` reader: `(1700000000.123456) can0 123#DEADBEEF`.
//!
//! Matches the Python reader line for line: the same lines are accepted, line numbers
//! count every line (universal newlines), remote frames and odd-length payloads give an
//! empty payload, and times are rounded to microseconds the same way.

use std::collections::HashMap;
use std::fmt::Write as _;
use std::io::{self, Read};
use std::path::Path;
use std::sync::Arc;

use arrow_array::builder::StringBuilder;
use arrow_array::{ArrayRef, Float64Array, Int64Array, RecordBatch};
use arrow_buffer::{BooleanBuffer, Buffer, NullBuffer, ScalarBuffer};
use arrow_schema::{ArrowError, DataType, Field, Schema};
use flate2::read::MultiGzDecoder;

use crate::decode::Layouts;

pub const SIG_PREFIX: &str = "sig::";

/// Read a file, un-gzipping it when its name ends in `.gz` (as the Python readers do).
/// Shared by the candump and DLT readers.
pub fn read_file(path: &Path) -> io::Result<Vec<u8>> {
    let raw = std::fs::read(path)?;
    if path.extension().is_some_and(|e| e == "gz") {
        let mut out = Vec::with_capacity(raw.len() * 6);
        MultiGzDecoder::new(&raw[..]).read_to_end(&mut out)?;
        return Ok(out);
    }
    Ok(raw)
}

/// Whitespace as Python's `str.strip()` and regex `\s` see it, for ASCII bytes.
#[inline]
fn is_ws(b: u8) -> bool {
    matches!(b, b' ' | b'\t'..=b'\r' | 0x1c..=0x1f)
}

#[inline]
fn strip(mut s: &[u8]) -> &[u8] {
    while let [first, rest @ ..] = s {
        if !is_ws(*first) {
            break;
        }
        s = rest;
    }
    while let [rest @ .., last] = s {
        if !is_ws(*last) {
            break;
        }
        s = rest;
    }
    s
}

#[inline]
fn hex_val(b: u8) -> Option<u8> {
    match b {
        b'0'..=b'9' => Some(b - b'0'),
        b'a'..=b'f' => Some(b - b'a' + 10),
        b'A'..=b'F' => Some(b - b'A' + 10),
        _ => None,
    }
}

struct Frame<'a> {
    time: &'a [u8],
    channel: &'a [u8],
    can_id: u32,
    /// Hex payload text, empty for remote frames and odd lengths.
    payload: &'a [u8],
}

/// Parse one stripped line, or None if it is not a candump frame.
fn parse_line(s: &[u8]) -> Option<Frame<'_>> {
    let rest = s.strip_prefix(b"(")?;
    let close = memchr::memchr(b')', rest)?;
    let time = &rest[..close];
    let dot = memchr::memchr(b'.', time)?;
    let (int_part, frac_part) = (&time[..dot], &time[dot + 1..]);
    if int_part.is_empty() || frac_part.is_empty() {
        return None;
    }
    if !int_part.iter().chain(frac_part).all(u8::is_ascii_digit) {
        return None;
    }
    let mut rest = &rest[close + 1..];

    // One or more spaces, the channel, one or more spaces.
    let skip_ws = |s: &mut &[u8]| -> bool {
        let n = s.iter().take_while(|b| is_ws(**b)).count();
        *s = &s[n..];
        n > 0
    };
    if !skip_ws(&mut rest) {
        return None;
    }
    let n = rest.iter().take_while(|b| !is_ws(**b)).count();
    let channel = &rest[..n];
    rest = &rest[n..];
    if channel.is_empty() || !skip_ws(&mut rest) {
        return None;
    }
    // The rest is one token: the line is stripped, so any space left means no match.
    if rest.iter().any(|b| is_ws(*b)) {
        return None;
    }

    let id_len = rest.iter().take_while(|b| hex_val(**b).is_some()).count();
    if id_len == 0 || id_len > 8 || rest.get(id_len) != Some(&b'#') {
        return None;
    }
    let can_id = rest[..id_len]
        .iter()
        .fold(0u32, |acc, b| (acc << 4) | u32::from(hex_val(*b).unwrap()));
    let mut j = id_len + 1;
    if rest.get(j) == Some(&b'#') {
        // CAN FD: '##' then one flags digit.
        rest.get(j + 1).and_then(|b| hex_val(*b))?;
        j += 2;
    }
    let payload = &rest[j..];
    let payload = if let Some(after) = payload.strip_prefix(b"R") {
        // Remote frame, optionally with a length digit.
        if after.len() > 1 || after.first().is_some_and(|b| !b.is_ascii_digit()) {
            return None;
        }
        &payload[..0]
    } else {
        if payload.iter().any(|b| hex_val(*b).is_none()) {
            return None;
        }
        if payload.len() % 2 == 1 {
            &payload[..0]
        } else {
            payload
        }
    };
    Some(Frame {
        time,
        channel,
        can_id,
        payload,
    })
}

/// Split into lines the way Python's universal-newline mode does: `\n`, `\r\n` or `\r`.
fn lines(buf: &[u8]) -> impl Iterator<Item = &[u8]> {
    let mut pos = 0;
    std::iter::from_fn(move || {
        if pos >= buf.len() {
            return None;
        }
        let start = pos;
        match memchr::memchr2(b'\n', b'\r', &buf[pos..]) {
            Some(i) => {
                let end = pos + i;
                pos = end + 1;
                if buf[end] == b'\r' && buf.get(pos) == Some(&b'\n') {
                    pos += 1;
                }
                Some(&buf[start..end])
            }
            None => {
                pos = buf.len();
                Some(&buf[start..])
            }
        }
    })
}

/// Parse a whole candump file into the columns cvlog needs.
///
/// Two passes: the first parses every line and keeps the raw payload bytes; the second
/// decodes signals straight into their final, zero-initialised columns, so each decoded
/// value is written to memory once.
pub fn parse(buf: &[u8], layouts: &Layouts) -> Result<RecordBatch, ArrowError> {
    let estimate = memchr::memchr_iter(b'\n', buf).count() + 1;
    let mut ts: Vec<i64> = Vec::with_capacity(estimate);
    let mut record: Vec<i64> = Vec::with_capacity(estimate);
    let mut can_id: Vec<i64> = Vec::with_capacity(estimate);
    let mut ecu = StringBuilder::with_capacity(estimate, estimate * 4);
    let mut context = StringBuilder::with_capacity(estimate, estimate * 6);
    let mut message = StringBuilder::with_capacity(estimate, estimate * 16);
    let decode = !layouts.names.is_empty();
    // Payload bytes of every frame, end offsets per frame (only kept when decoding).
    let mut payloads: Vec<u8> = Vec::with_capacity(if decode { estimate * 8 } else { 0 });
    let mut ends: Vec<usize> = Vec::with_capacity(if decode { estimate } else { 0 });
    let mut contexts: HashMap<u32, String> = HashMap::new();
    let mut upper: Vec<u8> = Vec::with_capacity(128);

    for (lineno, line) in lines(buf).enumerate() {
        let Some(frame) = parse_line(strip(line)) else {
            continue;
        };
        // ASCII digits and one dot, so this is valid UTF-8 and a valid float.
        let seconds: f64 = std::str::from_utf8(frame.time)
            .ok()
            .and_then(|t| t.parse().ok())
            .unwrap_or(f64::NAN);
        ts.push((seconds * 1e6).round_ties_even() as i64);
        record.push(lineno as i64 + 1);
        can_id.push(i64::from(frame.can_id));
        ecu.append_value(String::from_utf8_lossy(frame.channel));
        let ctx = contexts.entry(frame.can_id).or_insert_with(|| {
            let mut s = String::with_capacity(10);
            let _ = write!(s, "0x{:X}", frame.can_id);
            s
        });
        context.append_value(ctx.as_str());
        upper.clear();
        upper.extend(frame.payload.iter().map(u8::to_ascii_uppercase));
        message.append_value(std::str::from_utf8(&upper).expect("hex digits are ASCII"));
        if decode {
            payloads.extend(
                frame
                    .payload
                    .chunks_exact(2)
                    .map(|p| (hex_val(p[0]).unwrap() << 4) | hex_val(p[1]).unwrap()),
            );
            ends.push(payloads.len());
        }
    }

    let rows = ts.len();
    let mut values: Vec<Vec<f64>> = (0..layouts.names.len()).map(|_| vec![0.0; rows]).collect();
    let mut valid: Vec<Vec<u8>> = (0..layouts.names.len())
        .map(|_| vec![0u8; rows.div_ceil(8)])
        .collect();
    if decode {
        let mut start = 0;
        for (row, (&end, &id)) in ends.iter().zip(&can_id).enumerate() {
            let data = &payloads[start..end];
            start = end;
            let Some(signals) = layouts.by_id.get(&(id as u32)) else {
                continue;
            };
            for s in signals {
                if let Some(v) = s.decode(data) {
                    values[s.column][row] = v;
                    valid[s.column][row / 8] |= 1 << (row % 8);
                }
            }
        }
    }

    let mut fields = vec![
        Field::new("ts", DataType::Int64, false),
        Field::new("record", DataType::Int64, false),
        Field::new("ecu", DataType::Utf8, false),
        Field::new("context", DataType::Utf8, false),
        Field::new("message", DataType::Utf8, false),
        Field::new("can_id", DataType::Int64, false),
    ];
    let mut arrays: Vec<ArrayRef> = vec![
        Arc::new(Int64Array::from(ts)),
        Arc::new(Int64Array::from(record)),
        Arc::new(ecu.finish()),
        Arc::new(context.finish()),
        Arc::new(message.finish()),
        Arc::new(Int64Array::from(can_id)),
    ];
    for ((name, vals), bits) in layouts.names.iter().zip(values).zip(valid) {
        fields.push(Field::new(
            format!("{SIG_PREFIX}{name}"),
            DataType::Float64,
            true,
        ));
        let nulls = NullBuffer::new(BooleanBuffer::new(Buffer::from_vec(bits), 0, rows));
        arrays.push(Arc::new(Float64Array::new(
            ScalarBuffer::from(vals),
            Some(nulls),
        )));
    }
    RecordBatch::try_new(Arc::new(Schema::new(fields)), arrays)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_and_rejects_like_the_python_regex() {
        let ok = |s: &str| {
            parse_line(strip(s.as_bytes()))
                .map(|f| (f.can_id, String::from_utf8_lossy(f.payload).into_owned()))
        };
        assert_eq!(
            ok("(1.5) can0 123#DEADBEEF"),
            Some((0x123, "DEADBEEF".into()))
        );
        assert_eq!(
            ok("  (1.5)  vcan0\t1ABCDEF0#00  "),
            Some((0x1ABC_DEF0, "00".into()))
        );
        assert_eq!(ok("(1.5) can0 123##1AABB"), Some((0x123, "AABB".into())));
        assert_eq!(ok("(1.5) can0 123#R"), Some((0x123, String::new())));
        assert_eq!(ok("(1.5) can0 123#R8"), Some((0x123, String::new())));
        assert_eq!(ok("(1.5) can0 123#ABC"), Some((0x123, String::new())));
        assert_eq!(ok("(1.5) can0 123#"), Some((0x123, String::new())));
        assert_eq!(ok("(1.5) can0 123##00"), Some((0x123, String::new())));
        for bad in [
            "(1) can0 123#00",
            "(1.5)can0 123#00",
            "(1.5) can0 123456789#00",
            "(1.5) can0 123#R12",
            "(1.5) can0 123##",
            "(1.5) can0 123##G0",
            "(1.5) can0 123#00 11",
            "(1.5) can0 12G#00",
            "(1.5) can0",
            "hello",
        ] {
            assert!(ok(bad).is_none(), "{bad}");
        }
    }

    #[test]
    fn counts_lines_with_universal_newlines() {
        let got: Vec<&[u8]> = lines(b"a\r\nb\rc\n\nd").collect();
        assert_eq!(got, vec![&b"a"[..], b"b", b"c", b"", b"d"]);
    }
}
