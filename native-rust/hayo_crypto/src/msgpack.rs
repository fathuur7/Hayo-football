//! Pure-Rust full MsgPack encoder/decoder (`MsgValue`) with JSON conversion.
//!
//! Handles all MsgPack specification markers including non-string map keys
//! (such as `Nil` keys present in real eFootball `CMD_LOGIN` responses).

use hayo_native::json_mini::{parse_json, JsonValue};
use hayo_native::zlib_codec::base64_encode;

const MAX_DEPTH: usize = 128;

#[derive(Debug, Clone, PartialEq)]
pub enum MsgValue {
    Nil,
    Bool(bool),
    Int(i64),
    Uint(u64),
    Float32(f32),
    Float64(f64),
    Str(String),
    Bin(Vec<u8>),
    Array(Vec<MsgValue>),
    Map(Vec<(MsgValue, MsgValue)>),
    Ext(i8, Vec<u8>),
}

impl MsgValue {
    pub fn to_json_value(&self) -> JsonValue {
        match self {
            MsgValue::Nil => JsonValue::Null,
            MsgValue::Bool(b) => JsonValue::Bool(*b),
            MsgValue::Int(i) => JsonValue::Int(*i),
            MsgValue::Uint(u) => JsonValue::Uint(*u),
            MsgValue::Float32(f) => JsonValue::Float(*f as f64),
            MsgValue::Float64(f) => JsonValue::Float(*f),
            MsgValue::Str(s) => JsonValue::Str(s.clone()),
            MsgValue::Bin(b) => JsonValue::Object(vec![(
                "__b64__".to_string(),
                JsonValue::Str(base64_encode(b)),
            )]),
            MsgValue::Array(items) => {
                JsonValue::Array(items.iter().map(MsgValue::to_json_value).collect())
            }
            MsgValue::Map(entries) => {
                let mut out = Vec::with_capacity(entries.len());
                for (k, v) in entries {
                    let ks = match k {
                        MsgValue::Str(s) => s.clone(),
                        MsgValue::Int(i) => i.to_string(),
                        MsgValue::Uint(u) => u.to_string(),
                        MsgValue::Bool(b) => b.to_string(),
                        MsgValue::Nil => "null".to_string(),
                        MsgValue::Float32(f) => f.to_string(),
                        MsgValue::Float64(f) => f.to_string(),
                        MsgValue::Bin(b) => base64_encode(b),
                        other => other.to_json_value().to_json_string(),
                    };
                    out.push((ks, v.to_json_value()));
                }
                JsonValue::Object(out)
            }
            MsgValue::Ext(ty, data) => JsonValue::Object(vec![
                ("__ext_type__".to_string(), JsonValue::Int(*ty as i64)),
                ("__b64__".to_string(), JsonValue::Str(base64_encode(data))),
            ]),
        }
    }

    pub fn from_json_value(v: &JsonValue) -> Result<Self, String> {
        match v {
            JsonValue::Null => Ok(MsgValue::Nil),
            JsonValue::Bool(b) => Ok(MsgValue::Bool(*b)),
            JsonValue::Int(i) => Ok(MsgValue::Int(*i)),
            JsonValue::Uint(u) => Ok(MsgValue::Uint(*u)),
            JsonValue::Float(f) => Ok(MsgValue::Float64(*f)),
            JsonValue::Str(s) => Ok(MsgValue::Str(s.clone())),
            JsonValue::Array(items) => {
                let mut out = Vec::with_capacity(items.len());
                for item in items {
                    out.push(Self::from_json_value(item)?);
                }
                Ok(MsgValue::Array(out))
            }
            JsonValue::Object(entries) => {
                if entries.len() == 1 && entries[0].0 == "__b64__" {
                    if let JsonValue::Str(b64) = &entries[0].1 {
                        return Ok(MsgValue::Bin(base64_decode(b64)?));
                    }
                }
                if entries.len() == 2
                    && entries[0].0 == "__ext_type__"
                    && entries[1].0 == "__b64__"
                {
                    if let (Some(ty), Some(b64)) = (entries[0].1.as_i64(), entries[1].1.as_str()) {
                        let ty_i8 = i8::try_from(ty)
                            .map_err(|_| format!("MsgPack ext type out of i8 range: {}", ty))?;
                        return Ok(MsgValue::Ext(ty_i8, base64_decode(b64)?));
                    }
                }
                let mut out = Vec::with_capacity(entries.len());
                for (k, val) in entries {
                    out.push((MsgValue::Str(k.clone()), Self::from_json_value(val)?));
                }
                Ok(MsgValue::Map(out))
            }
        }
    }

    pub fn to_json_string(&self) -> String {
        self.to_json_value().to_json_string()
    }

    pub fn from_json_str(s: &str) -> Result<Self, String> {
        let jv = parse_json(s)?;
        Self::from_json_value(&jv)
    }
}

pub fn base64_decode(input: &str) -> Result<Vec<u8>, String> {
    let bytes: Vec<u8> = input
        .bytes()
        .filter(|b| !matches!(b, b' ' | b'\t' | b'\r' | b'\n'))
        .collect();
    if bytes.len() % 4 != 0 {
        return Err(format!("Invalid base64 length {}", bytes.len()));
    }
    let mut out = Vec::with_capacity((bytes.len() / 4) * 3);
    for chunk in bytes.chunks_exact(4) {
        let v0 = b64_val(chunk[0])?;
        let v1 = b64_val(chunk[1])?;
        if chunk[2] == b'=' {
            if chunk[3] != b'=' {
                return Err("Invalid base64 padding".to_string());
            }
            out.push((v0 << 2) | (v1 >> 4));
        } else if chunk[3] == b'=' {
            let v2 = b64_val(chunk[2])?;
            out.push((v0 << 2) | (v1 >> 4));
            out.push(((v1 & 0x0F) << 4) | (v2 >> 2));
        } else {
            let v2 = b64_val(chunk[2])?;
            let v3 = b64_val(chunk[3])?;
            out.push((v0 << 2) | (v1 >> 4));
            out.push(((v1 & 0x0F) << 4) | (v2 >> 2));
            out.push(((v2 & 0x03) << 6) | v3);
        }
    }
    Ok(out)
}

#[inline]
fn b64_val(b: u8) -> Result<u8, String> {
    match b {
        b'A'..=b'Z' => Ok(b - b'A'),
        b'a'..=b'z' => Ok(b - b'a' + 26),
        b'0'..=b'9' => Ok(b - b'0' + 52),
        b'+' | b'-' => Ok(62),
        b'/' | b'_' => Ok(63),
        _ => Err(format!("Invalid base64 byte 0x{:02x}", b)),
    }
}

// ---------------------------------------------------------------------------
// MsgPack Decoder
// ---------------------------------------------------------------------------

struct Reader<'a> {
    buf: &'a [u8],
    pos: usize,
}

impl<'a> Reader<'a> {
    fn new(buf: &'a [u8]) -> Self {
        Self { buf, pos: 0 }
    }

    #[inline]
    fn read_u8(&mut self) -> Result<u8, String> {
        let b = *self
            .buf
            .get(self.pos)
            .ok_or_else(|| format!("Unexpected EOF in MsgPack at {}", self.pos))?;
        self.pos += 1;
        Ok(b)
    }

    #[inline]
    fn read_exact(&mut self, n: usize) -> Result<&'a [u8], String> {
        let end = self
            .pos
            .checked_add(n)
            .ok_or_else(|| "MsgPack length overflow".to_string())?;
        let s = self
            .buf
            .get(self.pos..end)
            .ok_or_else(|| format!("Unexpected EOF reading {} bytes at {}", n, self.pos))?;
        self.pos = end;
        Ok(s)
    }

    #[inline]
    fn read_u16(&mut self) -> Result<u16, String> {
        let b = self.read_exact(2)?;
        Ok(u16::from_be_bytes([b[0], b[1]]))
    }

    #[inline]
    fn read_u32(&mut self) -> Result<u32, String> {
        let b = self.read_exact(4)?;
        Ok(u32::from_be_bytes([b[0], b[1], b[2], b[3]]))
    }

    #[inline]
    fn read_u64(&mut self) -> Result<u64, String> {
        let b = self.read_exact(8)?;
        Ok(u64::from_be_bytes([
            b[0], b[1], b[2], b[3], b[4], b[5], b[6], b[7],
        ]))
    }

    fn read_str(&mut self, len: usize) -> Result<MsgValue, String> {
        let raw = self.read_exact(len)?;
        match std::str::from_utf8(raw) {
            Ok(s) => Ok(MsgValue::Str(s.to_string())),
            Err(_) => Ok(MsgValue::Bin(raw.to_vec())),
        }
    }

    fn read_array(&mut self, len: usize, depth: usize) -> Result<MsgValue, String> {
        if len > self.buf.len() - self.pos {
            return Err(format!("MsgPack array length {} exceeds remaining bytes", len));
        }
        let mut out = Vec::with_capacity(len.min(4096));
        for _ in 0..len {
            out.push(self.read_value(depth + 1)?);
        }
        Ok(MsgValue::Array(out))
    }

    fn read_map(&mut self, len: usize, depth: usize) -> Result<MsgValue, String> {
        if len.saturating_mul(2) > self.buf.len() - self.pos {
            return Err(format!("MsgPack map length {} exceeds remaining bytes", len));
        }
        let mut out = Vec::with_capacity(len.min(4096));
        for _ in 0..len {
            let k = self.read_value(depth + 1)?;
            let v = self.read_value(depth + 1)?;
            out.push((k, v));
        }
        Ok(MsgValue::Map(out))
    }

    fn read_ext(&mut self, len: usize) -> Result<MsgValue, String> {
        let ty = self.read_u8()? as i8;
        let data = self.read_exact(len)?.to_vec();
        Ok(MsgValue::Ext(ty, data))
    }

    fn read_value(&mut self, depth: usize) -> Result<MsgValue, String> {
        if depth > MAX_DEPTH {
            return Err("MsgPack nesting depth exceeded".to_string());
        }
        let m = self.read_u8()?;
        match m {
            0x00..=0x7F => Ok(MsgValue::Uint(m as u64)),
            0x80..=0x8F => self.read_map((m & 0x0F) as usize, depth),
            0x90..=0x9F => self.read_array((m & 0x0F) as usize, depth),
            0xA0..=0xBF => self.read_str((m & 0x1F) as usize),
            0xC0 => Ok(MsgValue::Nil),
            0xC1 => Err("Reserved MsgPack marker 0xC1".to_string()),
            0xC2 => Ok(MsgValue::Bool(false)),
            0xC3 => Ok(MsgValue::Bool(true)),
            0xC4 => {
                let n = self.read_u8()? as usize;
                Ok(MsgValue::Bin(self.read_exact(n)?.to_vec()))
            }
            0xC5 => {
                let n = self.read_u16()? as usize;
                Ok(MsgValue::Bin(self.read_exact(n)?.to_vec()))
            }
            0xC6 => {
                let n = self.read_u32()? as usize;
                Ok(MsgValue::Bin(self.read_exact(n)?.to_vec()))
            }
            0xC7 => {
                let n = self.read_u8()? as usize;
                self.read_ext(n)
            }
            0xC8 => {
                let n = self.read_u16()? as usize;
                self.read_ext(n)
            }
            0xC9 => {
                let n = self.read_u32()? as usize;
                self.read_ext(n)
            }
            0xCA => Ok(MsgValue::Float32(f32::from_bits(self.read_u32()?))),
            0xCB => Ok(MsgValue::Float64(f64::from_bits(self.read_u64()?))),
            0xCC => Ok(MsgValue::Uint(self.read_u8()? as u64)),
            0xCD => Ok(MsgValue::Uint(self.read_u16()? as u64)),
            0xCE => Ok(MsgValue::Uint(self.read_u32()? as u64)),
            0xCF => Ok(MsgValue::Uint(self.read_u64()?)),
            0xD0 => Ok(MsgValue::Int((self.read_u8()? as i8) as i64)),
            0xD1 => Ok(MsgValue::Int((self.read_u16()? as i16) as i64)),
            0xD2 => Ok(MsgValue::Int((self.read_u32()? as i32) as i64)),
            0xD3 => Ok(MsgValue::Int(self.read_u64()? as i64)),
            0xD4 => self.read_ext(1),
            0xD5 => self.read_ext(2),
            0xD6 => self.read_ext(4),
            0xD7 => self.read_ext(8),
            0xD8 => self.read_ext(16),
            0xD9 => {
                let n = self.read_u8()? as usize;
                self.read_str(n)
            }
            0xDA => {
                let n = self.read_u16()? as usize;
                self.read_str(n)
            }
            0xDB => {
                let n = self.read_u32()? as usize;
                self.read_str(n)
            }
            0xDC => {
                let n = self.read_u16()? as usize;
                self.read_array(n, depth)
            }
            0xDD => {
                let n = self.read_u32()? as usize;
                self.read_array(n, depth)
            }
            0xDE => {
                let n = self.read_u16()? as usize;
                self.read_map(n, depth)
            }
            0xDF => {
                let n = self.read_u32()? as usize;
                self.read_map(n, depth)
            }
            0xE0..=0xFF => Ok(MsgValue::Int((m as i8) as i64)),
        }
    }
}

pub fn decode(data: &[u8]) -> Result<MsgValue, String> {
    let mut r = Reader::new(data);
    let val = r.read_value(0)?;
    if r.pos != data.len() {
        return Err(format!(
            "Trailing {} bytes in MsgPack stream (parsed {} of {})",
            data.len() - r.pos,
            r.pos,
            data.len()
        ));
    }
    Ok(val)
}

// ---------------------------------------------------------------------------
// MsgPack Encoder
// ---------------------------------------------------------------------------

fn encode_uint(out: &mut Vec<u8>, u: u64) {
    if u <= 0x7F {
        out.push(u as u8);
    } else if u <= 0xFF {
        out.push(0xCC);
        out.push(u as u8);
    } else if u <= 0xFFFF {
        out.push(0xCD);
        out.extend_from_slice(&(u as u16).to_be_bytes());
    } else if u <= 0xFFFF_FFFF {
        out.push(0xCE);
        out.extend_from_slice(&(u as u32).to_be_bytes());
    } else {
        out.push(0xCF);
        out.extend_from_slice(&u.to_be_bytes());
    }
}

fn encode_int(out: &mut Vec<u8>, i: i64) {
    if i >= 0 {
        encode_uint(out, i as u64);
    } else if i >= -32 {
        out.push((i as i8) as u8);
    } else if i >= i8::MIN as i64 {
        out.push(0xD0);
        out.push((i as i8) as u8);
    } else if i >= i16::MIN as i64 {
        out.push(0xD1);
        out.extend_from_slice(&(i as i16).to_be_bytes());
    } else if i >= i32::MIN as i64 {
        out.push(0xD2);
        out.extend_from_slice(&(i as i32).to_be_bytes());
    } else {
        out.push(0xD3);
        out.extend_from_slice(&i.to_be_bytes());
    }
}

fn encode_str(out: &mut Vec<u8>, s: &str) -> Result<(), String> {
    let b = s.as_bytes();
    let n = b.len();
    if n <= 31 {
        out.push(0xA0 | (n as u8));
    } else if n <= 0xFF {
        out.push(0xD9);
        out.push(n as u8);
    } else if n <= 0xFFFF {
        out.push(0xDA);
        out.extend_from_slice(&(n as u16).to_be_bytes());
    } else if n <= u32::MAX as usize {
        out.push(0xDB);
        out.extend_from_slice(&(n as u32).to_be_bytes());
    } else {
        return Err("MsgPack string exceeds 4 GiB".to_string());
    }
    out.extend_from_slice(b);
    Ok(())
}

fn encode_bin(out: &mut Vec<u8>, b: &[u8]) -> Result<(), String> {
    let n = b.len();
    if n <= 0xFF {
        out.push(0xC4);
        out.push(n as u8);
    } else if n <= 0xFFFF {
        out.push(0xC5);
        out.extend_from_slice(&(n as u16).to_be_bytes());
    } else if n <= u32::MAX as usize {
        out.push(0xC6);
        out.extend_from_slice(&(n as u32).to_be_bytes());
    } else {
        return Err("MsgPack bin exceeds 4 GiB".to_string());
    }
    out.extend_from_slice(b);
    Ok(())
}

fn encode_ext(out: &mut Vec<u8>, ty: i8, data: &[u8]) -> Result<(), String> {
    let n = data.len();
    match n {
        1 => out.push(0xD4),
        2 => out.push(0xD5),
        4 => out.push(0xD6),
        8 => out.push(0xD7),
        16 => out.push(0xD8),
        0..=0xFF => {
            out.push(0xC7);
            out.push(n as u8);
        }
        0x100..=0xFFFF => {
            out.push(0xC8);
            out.extend_from_slice(&(n as u16).to_be_bytes());
        }
        _ if n <= u32::MAX as usize => {
            out.push(0xC9);
            out.extend_from_slice(&(n as u32).to_be_bytes());
        }
        _ => return Err("MsgPack ext exceeds 4 GiB".to_string()),
    }
    out.push(ty as u8);
    out.extend_from_slice(data);
    Ok(())
}

pub fn encode_into(val: &MsgValue, out: &mut Vec<u8>) -> Result<(), String> {
    match val {
        MsgValue::Nil => out.push(0xC0),
        MsgValue::Bool(false) => out.push(0xC2),
        MsgValue::Bool(true) => out.push(0xC3),
        MsgValue::Int(i) => encode_int(out, *i),
        MsgValue::Uint(u) => encode_uint(out, *u),
        MsgValue::Float32(f) => {
            out.push(0xCA);
            out.extend_from_slice(&f.to_bits().to_be_bytes());
        }
        MsgValue::Float64(f) => {
            out.push(0xCB);
            out.extend_from_slice(&f.to_bits().to_be_bytes());
        }
        MsgValue::Str(s) => encode_str(out, s)?,
        MsgValue::Bin(b) => encode_bin(out, b)?,
        MsgValue::Array(items) => {
            let n = items.len();
            if n <= 15 {
                out.push(0x90 | (n as u8));
            } else if n <= 0xFFFF {
                out.push(0xDC);
                out.extend_from_slice(&(n as u16).to_be_bytes());
            } else if n <= u32::MAX as usize {
                out.push(0xDD);
                out.extend_from_slice(&(n as u32).to_be_bytes());
            } else {
                return Err("MsgPack array exceeds 4G items".to_string());
            }
            for item in items {
                encode_into(item, out)?;
            }
        }
        MsgValue::Map(entries) => {
            let n = entries.len();
            if n <= 15 {
                out.push(0x80 | (n as u8));
            } else if n <= 0xFFFF {
                out.push(0xDE);
                out.extend_from_slice(&(n as u16).to_be_bytes());
            } else if n <= u32::MAX as usize {
                out.push(0xDF);
                out.extend_from_slice(&(n as u32).to_be_bytes());
            } else {
                return Err("MsgPack map exceeds 4G entries".to_string());
            }
            for (k, v) in entries {
                encode_into(k, out)?;
                encode_into(v, out)?;
            }
        }
        MsgValue::Ext(ty, data) => encode_ext(out, *ty, data)?,
    }
    Ok(())
}

pub fn encode(val: &MsgValue) -> Result<Vec<u8>, String> {
    let mut out = Vec::with_capacity(256);
    encode_into(val, &mut out)?;
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_msgpack_roundtrip_all_types() {
        let v = MsgValue::Map(vec![
            (MsgValue::Str("nil".into()), MsgValue::Nil),
            (MsgValue::Str("bools".into()), MsgValue::Array(vec![MsgValue::Bool(true), MsgValue::Bool(false)])),
            (
                MsgValue::Str("ints".into()),
                MsgValue::Array(vec![
                    MsgValue::Int(-1),
                    MsgValue::Int(-32),
                    MsgValue::Int(-33),
                    MsgValue::Int(-200),
                    MsgValue::Int(-40000),
                    MsgValue::Int(-5_000_000_000),
                    MsgValue::Uint(0),
                    MsgValue::Uint(127),
                    MsgValue::Uint(200),
                    MsgValue::Uint(50000),
                    MsgValue::Uint(5_000_000_000),
                ]),
            ),
            (MsgValue::Str("f64".into()), MsgValue::Float64(3.14159265)),
            (MsgValue::Str("bin".into()), MsgValue::Bin(vec![0, 1, 2, 255])),
            (MsgValue::Nil, MsgValue::Str("nil_key_val".into())),
            (MsgValue::Ext(5, vec![0xDE, 0xAD]), MsgValue::Uint(42)),
        ]);
        let enc = encode(&v).unwrap();
        let dec = decode(&enc).unwrap();
        assert_eq!(dec, v);
    }
}
