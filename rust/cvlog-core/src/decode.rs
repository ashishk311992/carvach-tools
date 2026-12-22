// Copyright 2026 CarVach
// SPDX-License-Identifier: Apache-2.0
//! DBC signal decoding for integer, non-multiplexed signals.
//!
//! The layouts come from Python, where cantools has already parsed the DBC, so both
//! sides interpret a database the same way. Messages with multiplexed or float
//! signals are not passed in; Python decodes those with cantools.

use std::collections::HashMap;

/// One signal as Python passes it: name, start bit (DBC numbering), length in bits,
/// little endian, signed, scale, offset.
pub type SignalSpec = (String, u32, u32, bool, bool, f64, f64);

pub struct Signal {
    /// Index of the output column (signals with the same name share a column).
    pub column: usize,
    start: u32,
    length: u32,
    little_endian: bool,
    signed: bool,
    scale: f64,
    offset: f64,
}

#[derive(Default)]
pub struct Layouts {
    pub names: Vec<String>,
    pub by_id: HashMap<u32, Vec<Signal>>,
}

impl Layouts {
    pub fn new(specs: Vec<(u32, Vec<SignalSpec>)>) -> Self {
        let mut names: Vec<String> = Vec::new();
        let mut column_of: HashMap<String, usize> = HashMap::new();
        let mut by_id = HashMap::new();
        for (frame_id, signals) in specs {
            let mut out = Vec::with_capacity(signals.len());
            for (name, start, length, little_endian, signed, scale, offset) in signals {
                if length == 0 || length > 64 {
                    continue;
                }
                let column = *column_of.entry(name.clone()).or_insert_with(|| {
                    names.push(name);
                    names.len() - 1
                });
                out.push(Signal {
                    column,
                    start,
                    length,
                    little_endian,
                    signed,
                    scale,
                    offset,
                });
            }
            by_id.insert(frame_id, out);
        }
        Layouts { names, by_id }
    }
}

#[inline]
fn mask(length: u32) -> u64 {
    if length == 64 {
        u64::MAX
    } else {
        (1u64 << length) - 1
    }
}

/// Little-endian (Intel) raw value, or None if the frame is too short to hold it.
#[inline]
fn raw_little(data: &[u8], start: u32, length: u32) -> Option<u64> {
    let end = start as usize + length as usize;
    if data.len() * 8 < end {
        return None;
    }
    if end <= 64 {
        let mut word = [0u8; 8];
        let n = data.len().min(8);
        word[..n].copy_from_slice(&data[..n]);
        return Some((u64::from_le_bytes(word) >> start) & mask(length));
    }
    let mut raw = 0u64;
    for i in 0..length as usize {
        let pos = start as usize + i;
        raw |= u64::from((data[pos / 8] >> (pos % 8)) & 1) << i;
    }
    Some(raw)
}

/// Big-endian (Motorola) raw value. `start` is the DBC start bit, which names the most
/// significant bit; the signal then runs towards bit 0 of that byte and on into the next byte.
#[inline]
fn raw_big(data: &[u8], start: u32, length: u32) -> Option<u64> {
    // Position counted from the most significant bit of byte 0.
    let first = (start as usize / 8) * 8 + (7 - start as usize % 8);
    let last = first + length as usize - 1;
    if last / 8 >= data.len() {
        return None;
    }
    if last < 64 {
        let mut word = [0u8; 8];
        let n = data.len().min(8);
        word[..n].copy_from_slice(&data[..n]);
        return Some((u64::from_be_bytes(word) >> (63 - last)) & mask(length));
    }
    let mut raw = 0u64;
    for pos in first..=last {
        raw = (raw << 1) | u64::from((data[pos / 8] >> (7 - pos % 8)) & 1);
    }
    Some(raw)
}

impl Signal {
    /// Physical value, or None when the frame is too short for this signal.
    #[inline]
    pub fn decode(&self, data: &[u8]) -> Option<f64> {
        let raw = if self.little_endian {
            raw_little(data, self.start, self.length)?
        } else {
            raw_big(data, self.start, self.length)?
        };
        let value = if !self.signed {
            raw as f64
        } else if self.length == 64 {
            raw as i64 as f64
        } else if (raw >> (self.length - 1)) & 1 == 1 {
            (raw as i64 - (1i64 << self.length)) as f64
        } else {
            raw as f64
        };
        Some(value * self.scale + self.offset)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sig(start: u32, length: u32, little_endian: bool, signed: bool) -> Signal {
        Signal {
            column: 0,
            start,
            length,
            little_endian,
            signed,
            scale: 1.0,
            offset: 0.0,
        }
    }

    #[test]
    fn little_endian_fields() {
        let data = [0x34, 0x12, 0xFF];
        assert_eq!(sig(0, 16, true, false).decode(&data), Some(0x1234 as f64));
        assert_eq!(sig(16, 8, true, true).decode(&data), Some(-1.0));
        assert_eq!(sig(16, 16, true, false).decode(&data), None);
    }

    #[test]
    fn big_endian_fields() {
        // Motorola 16-bit signal with start bit 7 covers bytes 0 and 1, MSB first.
        let data = [0x12, 0x34];
        assert_eq!(sig(7, 16, false, false).decode(&data), Some(0x1234 as f64));
        // 4 bits starting at bit 3 of byte 0: the low nibble of 0x12.
        assert_eq!(sig(3, 4, false, false).decode(&data), Some(2.0));
        assert_eq!(sig(15, 16, false, false).decode(&data), None);
    }

    #[test]
    fn long_frames_use_the_bit_loop() {
        let mut data = [0u8; 16];
        data[9] = 0xAB;
        assert_eq!(sig(72, 8, true, false).decode(&data), Some(0xAB as f64));
        assert_eq!(sig(79, 8, false, false).decode(&data), Some(0xAB as f64));
    }
}
