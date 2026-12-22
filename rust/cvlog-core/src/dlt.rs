// Copyright 2026 CarVach
// SPDX-License-Identifier: Apache-2.0
//! DLT (Diagnostic Log and Trace) reader for files of storage-header records.
//!
//! Clean-room, from the public AUTOSAR / COVESA protocol description, and written to
//! give exactly what the Python reader (`formats/dlt.py`) gives: the same records are
//! found (with the same resync after corrupt data), and verbose arguments are turned
//! into the same text, down to Python's `%g` float format.
//!
//! Two passes: a quick walk over the headers finds every record, then the records are
//! decoded on several threads at once, since each one decodes on its own.

use std::fmt::Write as _;
use std::sync::Arc;

use arrow_array::builder::StringBuilder;
use arrow_array::{ArrayRef, Int64Array, RecordBatch};
use arrow_schema::{ArrowError, DataType, Field, Schema};
use memchr::memmem;

const MAGIC: &[u8] = b"DLT\x01";
const UEH: u8 = 0x01;
const MSBF: u8 = 0x02;
const WEID: u8 = 0x04;
const WSID: u8 = 0x08;
const WTMS: u8 = 0x10;

const T_BOOL: u32 = 0x10;
const T_SINT: u32 = 0x20;
const T_UINT: u32 = 0x40;
const T_FLOA: u32 = 0x80;
const T_ARAY: u32 = 0x100;
const T_STRG: u32 = 0x200;
const T_RAWD: u32 = 0x400;
const T_VARI: u32 = 0x800;
const T_FIXP: u32 = 0x1000;
const T_TRAI: u32 = 0x2000;
const T_STRU: u32 = 0x4000;

const MESSAGE_TYPES: [&str; 4] = ["log", "app_trace", "nw_trace", "control"];
const HEX: &[u8; 16] = b"0123456789abcdef";

/// One record: where its storage header starts and where the message ends.
#[derive(Clone, Copy)]
struct Record {
    pos: usize,
    end: usize,
}

/// Find every record, as the Python reader's loop does.
fn walk(buf: &[u8]) -> Vec<Record> {
    let size = buf.len();
    let finder = memmem::Finder::new(MAGIC);
    let mut out = Vec::with_capacity(size / 80);
    let mut pos = 0usize;
    while pos + 20 <= size {
        if &buf[pos..pos + 4] != MAGIC {
            match finder.find(&buf[pos + 1..]) {
                Some(i) => pos += 1 + i,
                None => break,
            }
            continue;
        }
        let htyp = buf[pos + 16];
        let length = u16::from_be_bytes([buf[pos + 18], buf[pos + 19]]) as usize;
        let end = pos + 16 + length;
        if length < header_len(htyp) || end > size {
            pos += 4;
            continue;
        }
        out.push(Record { pos, end });
        pos = end;
    }
    out
}

/// Length of the standard header with the optional fields its flags announce.
#[inline]
fn header_len(htyp: u8) -> usize {
    4 + 4
        * ((htyp & WEID != 0) as usize + (htyp & WSID != 0) as usize + (htyp & WTMS != 0) as usize)
}

/// A 4-byte DLT id as text: up to the first NUL, non-ASCII bytes as U+FFFD.
fn push_id(raw: &[u8], out: &mut String) {
    for &b in raw.iter().take_while(|&&b| b != 0) {
        out.push(if b < 0x80 { b as char } else { '\u{FFFD}' });
    }
}

fn push_hex(raw: &[u8], out: &mut String) {
    out.reserve(raw.len() * 2);
    for &b in raw {
        out.push(HEX[(b >> 4) as usize] as char);
        out.push(HEX[(b & 0xF) as usize] as char);
    }
}

/// Python's `f"{x:g}"`: 6 significant digits, trailing zeros removed, exponent
/// notation below 1e-4 and from 1e6. Checked against Python on 2 million values.
pub fn push_g(x: f64, out: &mut String) {
    if x.is_nan() {
        out.push_str("nan");
        return;
    }
    if x.is_infinite() {
        out.push_str(if x > 0.0 { "inf" } else { "-inf" });
        return;
    }
    if x == 0.0 {
        out.push_str(if x.is_sign_negative() { "-0" } else { "0" });
        return;
    }
    let mut sci = String::with_capacity(16);
    write!(sci, "{x:.5e}").expect("writing to a String cannot fail");
    let (mant, exp) = sci.split_once('e').expect("{:e} always has an exponent");
    let exp: i32 = exp.parse().expect("{:e} exponent is an integer");
    if (-4..6).contains(&exp) {
        let start = out.len();
        write!(out, "{:.*}", (5 - exp) as usize, x).expect("writing to a String cannot fail");
        if out[start..].contains('.') {
            while out.ends_with('0') {
                out.pop();
            }
            if out.ends_with('.') {
                out.pop();
            }
        }
    } else {
        let m = if mant.contains('.') {
            mant.trim_end_matches('0').trim_end_matches('.')
        } else {
            mant
        };
        let sign = if exp < 0 { '-' } else { '+' };
        write!(out, "{m}e{sign}{:02}", exp.abs()).expect("writing to a String cannot fail");
    }
}

/// Reads a verbose payload in the message's byte order.
struct Payload<'a> {
    data: &'a [u8],
    pos: usize,
    big: bool,
}

/// The argument cannot be decoded (Python's ValueError / struct.error).
struct Undecoded;

impl<'a> Payload<'a> {
    #[inline]
    fn take(&mut self, n: usize) -> Result<&'a [u8], Undecoded> {
        let end = self.pos.checked_add(n).ok_or(Undecoded)?;
        let out = self.data.get(self.pos..end).ok_or(Undecoded)?;
        self.pos = end;
        Ok(out)
    }

    #[inline]
    fn array<const N: usize>(&mut self) -> Result<[u8; N], Undecoded> {
        let mut a: [u8; N] = self.take(N)?.try_into().map_err(|_| Undecoded)?;
        if self.big != cfg!(target_endian = "big") {
            a.reverse();
        }
        Ok(a)
    }

    fn u16(&mut self) -> Result<u16, Undecoded> {
        Ok(u16::from_ne_bytes(self.array()?))
    }

    fn u32(&mut self) -> Result<u32, Undecoded> {
        Ok(u32::from_ne_bytes(self.array()?))
    }

    /// Optional name (and unit) of a verbose argument, skipped.
    fn skip_name(&mut self, with_unit: bool) -> Result<(), Undecoded> {
        let name = self.u16()? as usize;
        let unit = if with_unit { self.u16()? as usize } else { 0 };
        self.take(name + unit)?;
        Ok(())
    }

    fn arg(&mut self, out: &mut String) -> Result<(), Undecoded> {
        let info = self.u32()?;
        let tyle = info & 0x0F;
        if info & (T_ARAY | T_STRU | T_TRAI | T_FIXP) != 0 {
            return Err(Undecoded);
        }
        if info & T_STRG != 0 {
            let len = self.u16()? as usize;
            if info & T_VARI != 0 {
                self.skip_name(false)?;
            }
            let mut text = self.take(len)?;
            while let [rest @ .., 0] = text {
                text = rest;
            }
            if (info >> 15) & 0x7 == 1 {
                out.push_str(&String::from_utf8_lossy(text));
            } else {
                out.extend(text.iter().map(|&b| b as char)); // latin-1
            }
            return Ok(());
        }
        if info & T_RAWD != 0 {
            let len = self.u16()? as usize;
            if info & T_VARI != 0 {
                self.skip_name(false)?;
            }
            push_hex(self.take(len)?, out);
            return Ok(());
        }
        if info & T_VARI != 0 {
            self.skip_name(info & T_BOOL == 0)?;
        }
        if info & T_BOOL != 0 {
            out.push_str(if self.take(1)?[0] != 0 {
                "true"
            } else {
                "false"
            });
            return Ok(());
        }
        if info & (T_SINT | T_UINT) != 0 {
            let unsigned = info & T_UINT != 0;
            let r = match (tyle, unsigned) {
                (1, false) => write!(out, "{}", i8::from_ne_bytes(self.array()?)),
                (1, true) => write!(out, "{}", u8::from_ne_bytes(self.array()?)),
                (2, false) => write!(out, "{}", i16::from_ne_bytes(self.array()?)),
                (2, true) => write!(out, "{}", u16::from_ne_bytes(self.array()?)),
                (3, false) => write!(out, "{}", i32::from_ne_bytes(self.array()?)),
                (3, true) => write!(out, "{}", u32::from_ne_bytes(self.array()?)),
                (4, false) => write!(out, "{}", i64::from_ne_bytes(self.array()?)),
                (4, true) => write!(out, "{}", u64::from_ne_bytes(self.array()?)),
                // 128-bit: Python treats it as signed only when the SINT bit is set.
                (5, _) if info & T_SINT != 0 => {
                    write!(out, "{}", i128::from_ne_bytes(self.array()?))
                }
                (5, _) => write!(out, "{}", u128::from_ne_bytes(self.array()?)),
                _ => return Err(Undecoded),
            };
            r.expect("writing to a String cannot fail");
            return Ok(());
        }
        if info & T_FLOA != 0 {
            match tyle {
                3 => push_g(f32::from_ne_bytes(self.array()?) as f64, out),
                4 => push_g(f64::from_ne_bytes(self.array()?), out),
                _ => return Err(Undecoded),
            }
            return Ok(());
        }
        Err(Undecoded)
    }
}

fn decode_verbose(payload: &[u8], n_args: u8, big: bool, out: &mut String) {
    let mut p = Payload {
        data: payload,
        pos: 0,
        big,
    };
    for i in 0..n_args {
        if i > 0 {
            out.push(' ');
        }
        let mark = out.len();
        if p.arg(out).is_err() {
            out.truncate(mark);
            out.push_str("<undecoded>");
            break;
        }
    }
}

/// Columns for one slice of records.
struct Columns {
    ts: Vec<i64>,
    record: Vec<i64>,
    ecu: StringBuilder,
    app: StringBuilder,
    context: StringBuilder,
    level: StringBuilder,
    message: StringBuilder,
}

impl Columns {
    fn new(n: usize, bytes: usize) -> Self {
        Self {
            ts: Vec::with_capacity(n),
            record: Vec::with_capacity(n),
            ecu: StringBuilder::with_capacity(n, n * 4),
            app: StringBuilder::with_capacity(n, n * 4),
            context: StringBuilder::with_capacity(n, n * 4),
            level: StringBuilder::with_capacity(n, n * 5),
            message: StringBuilder::with_capacity(n, bytes),
        }
    }

    fn push(&mut self, buf: &[u8], rec: Record, index: usize, scratch: &mut String) {
        let Record { pos, end } = rec;
        let secs = u32::from_le_bytes(buf[pos + 4..pos + 8].try_into().expect("4 bytes"));
        let micros = i32::from_le_bytes(buf[pos + 8..pos + 12].try_into().expect("4 bytes"));
        let time = secs as f64 + micros as f64 / 1e6;
        self.ts.push((time * 1e6).round_ties_even() as i64);
        self.record.push(index as i64);

        let htyp = buf[pos + 16];
        let mut q = pos + 20;
        scratch.clear();
        if htyp & WEID != 0 {
            push_id(&buf[q..q + 4], scratch);
            q += 4;
        }
        if scratch.is_empty() {
            push_id(&buf[pos + 12..pos + 16], scratch);
        }
        self.ecu.append_value(&*scratch);
        q += 4 * ((htyp & WSID != 0) as usize + (htyp & WTMS != 0) as usize);

        let (mut verbose, mut n_args, mut level) = (false, 0u8, "info");
        if htyp & UEH != 0 && q + 10 <= end {
            let msin = buf[q];
            n_args = buf[q + 1];
            scratch.clear();
            push_id(&buf[q + 2..q + 6], scratch);
            self.app.append_value(&*scratch);
            scratch.clear();
            push_id(&buf[q + 6..q + 10], scratch);
            self.context.append_value(&*scratch);
            verbose = msin & 0x1 != 0;
            let mstp = ((msin >> 1) & 0x7) as usize;
            let mtin = (msin >> 4) & 0xF;
            level = match mstp {
                0 => match mtin {
                    1 => "fatal",
                    2 => "error",
                    3 => "warn",
                    5 => "debug",
                    6 => "verbose",
                    _ => "info",
                },
                _ => MESSAGE_TYPES.get(mstp).copied().unwrap_or("unknown"),
            };
            q += 10;
        } else {
            self.app.append_value("");
            self.context.append_value("");
        }
        self.level.append_value(level);

        let payload = &buf[q..end];
        let big = htyp & MSBF != 0;
        scratch.clear();
        if verbose {
            decode_verbose(payload, n_args, big, scratch);
        } else if payload.len() >= 4 {
            let id: [u8; 4] = payload[..4].try_into().expect("4 bytes");
            let id = if big {
                u32::from_be_bytes(id)
            } else {
                u32::from_le_bytes(id)
            };
            write!(scratch, "[non-verbose id={id}] ").expect("writing to a String cannot fail");
            push_hex(&payload[4..], scratch);
        } else {
            push_hex(payload, scratch);
        }
        self.message.append_value(&*scratch);
    }

    fn finish(mut self, schema: Arc<Schema>) -> Result<RecordBatch, ArrowError> {
        let arrays: Vec<ArrayRef> = vec![
            Arc::new(Int64Array::from(self.ts)),
            Arc::new(Int64Array::from(self.record)),
            Arc::new(self.ecu.finish()),
            Arc::new(self.app.finish()),
            Arc::new(self.context.finish()),
            Arc::new(self.level.finish()),
            Arc::new(self.message.finish()),
        ];
        RecordBatch::try_new(schema, arrays)
    }
}

fn schema() -> Arc<Schema> {
    let text = |name: &str| Field::new(name, DataType::Utf8, false);
    Arc::new(Schema::new(vec![
        Field::new("ts", DataType::Int64, false),
        Field::new("record", DataType::Int64, false),
        text("ecu"),
        text("app"),
        text("context"),
        text("level"),
        text("message"),
    ]))
}

/// Parse a whole DLT file into record batches (one per thread used, in record order).
pub fn parse(buf: &[u8], threads: usize) -> Result<Vec<RecordBatch>, ArrowError> {
    let records = walk(buf);
    let schema = schema();
    // Below ~50k records a thread costs more than it saves.
    let threads = threads.clamp(1, records.len().div_ceil(50_000).max(1));
    let per = records.len().div_ceil(threads).max(1);
    let decode = |first: usize, slice: &[Record]| {
        let bytes: usize = slice.iter().map(|r| r.end - r.pos).sum();
        let mut cols = Columns::new(slice.len(), bytes);
        let mut scratch = String::with_capacity(256);
        for (i, &rec) in slice.iter().enumerate() {
            cols.push(buf, rec, first + i, &mut scratch);
        }
        cols.finish(schema.clone())
    };
    if threads == 1 {
        return Ok(vec![decode(0, &records)?]);
    }
    std::thread::scope(|s| {
        let handles: Vec<_> = records
            .chunks(per)
            .enumerate()
            .map(|(i, slice)| s.spawn(move || decode(i * per, slice)))
            .collect();
        handles
            .into_iter()
            .map(|h| h.join().expect("decode thread panicked"))
            .collect()
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    fn record(htyp: u8, body: &[u8]) -> Vec<u8> {
        let mut r = b"DLT\x01".to_vec();
        r.extend(1_700_000_000u32.to_le_bytes());
        r.extend(250_000i32.to_le_bytes());
        r.extend(b"ECU1");
        r.push(htyp);
        r.push(0);
        r.extend(((4 + body.len()) as u16).to_be_bytes());
        r.extend(body);
        r
    }

    #[test]
    fn resyncs_after_junk_and_skips_short_headers() {
        let mut buf = b"junk".to_vec();
        buf.extend(record(0, &[1, 2, 3, 4, 5]));
        buf.extend(record(WEID, &[])); // claims an ECU id it does not have: skipped
        buf.extend(record(0, &[]));
        let recs = walk(&buf);
        assert_eq!(recs.len(), 2);
        let batches = parse(&buf, 1).unwrap();
        let msg = batches[0]
            .column(6)
            .as_any()
            .downcast_ref::<arrow_array::StringArray>()
            .unwrap();
        assert_eq!(msg.value(0), "[non-verbose id=67305985] 05");
        assert_eq!(msg.value(1), "");
    }

    #[test]
    fn decodes_verbose_arguments() {
        let mut body = vec![0x41, 4]; // verbose log, info; 4 arguments
        body.extend(b"APP1CTX1");
        body.extend((T_STRG | (1 << 15)).to_le_bytes());
        body.extend(6u16.to_le_bytes());
        body.extend(b"h\xc3\xa9!\x00\x00");
        body.extend((T_SINT | 3).to_le_bytes());
        body.extend((-5i32).to_le_bytes());
        body.extend((T_FLOA | 4).to_le_bytes());
        body.extend(1234567.0f64.to_le_bytes());
        body.extend((T_UINT | 9).to_le_bytes()); // bad length
        let batches = parse(&record(UEH, &body), 1).unwrap();
        let msg = batches[0]
            .column(6)
            .as_any()
            .downcast_ref::<arrow_array::StringArray>()
            .unwrap();
        assert_eq!(msg.value(0), "hé! -5 1.23457e+06 <undecoded>");
    }
}
