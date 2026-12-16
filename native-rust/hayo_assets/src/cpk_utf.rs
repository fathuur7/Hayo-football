//! Pure-Rust CriWare CPK / `@UTF` binary table reader & writer, WESYS XOR+zlib codec,
//! and `filenameConvTable.csv` player portrait alias parser.
//!
//! Provenance (100% verified against `decrypted_modules/editor_image_aliases.pyc`
//! and `decrypted_modules/diy_native.pyc`):
//! - `@UTF` XOR key stream: `key = 0x655F`, step `key = (key * 0x4115) & 0xFFFFFFFF`
//! - WESYS header: 16 bytes (`[..3]` flags/variant, `[3..8] == b"WESYS"`, `<II` packed/expanded)
//!   - `flags = data[2]`: bit `0x01` = zlib compressed, bit `0x02` = `crypt_words` XOR encrypted
//!   - `variant = data[1] & 0x0F`: `1` or `2` (ARM64 decoder VA `0x8212c44` in `libUE4.so`)

use std::collections::BTreeMap;
use std::path::Path;

use hayo_native::zlib_codec::{zlib_compress_fast, zlib_decompress_exact_into};

pub const CPK_PLAYER_BIN: &str = "common/etc/pesdb/Player.bin";
pub const CPK_VARIATION_BIN: &str = "common/etc/pesdb/PlayerVariationDetail.bin";
pub const CPK_APPEARANCE_BIN: &str = "common/etc/appearance/PlayerAppearance.bin";
pub const CPK_FILENAME_CONV_CSV: &str = "common/etc/playercard/filenameConvTable.csv";

const UTF_XOR_INIT: u32 = 0x655F;
const UTF_XOR_MUL: u32 = 0x4115;

const MAX_CPK_TABLE_SIZE: usize = 8 * 1024 * 1024;
const MAX_CPK_MEMBER_SIZE: usize = 64 * 1024 * 1024;

#[inline]
fn rd_u16_be(b: &[u8], off: usize) -> Result<u16, String> {
    let s = b.get(off..off + 2).ok_or_else(|| format!("EOF reading u16 BE at {}", off))?;
    Ok(u16::from_be_bytes([s[0], s[1]]))
}

#[inline]
fn rd_u32_be(b: &[u8], off: usize) -> Result<u32, String> {
    let s = b.get(off..off + 4).ok_or_else(|| format!("EOF reading u32 BE at {}", off))?;
    Ok(u32::from_be_bytes([s[0], s[1], s[2], s[3]]))
}

#[inline]
fn rd_u64_be(b: &[u8], off: usize) -> Result<u64, String> {
    let s = b.get(off..off + 8).ok_or_else(|| format!("EOF reading u64 BE at {}", off))?;
    Ok(u64::from_be_bytes([s[0], s[1], s[2], s[3], s[4], s[5], s[6], s[7]]))
}

#[inline]
fn rd_u32_le(b: &[u8], off: usize) -> Result<u32, String> {
    let s = b.get(off..off + 4).ok_or_else(|| format!("EOF reading u32 LE at {}", off))?;
    Ok(u32::from_le_bytes([s[0], s[1], s[2], s[3]]))
}

#[inline]
fn rd_u64_le(b: &[u8], off: usize) -> Result<u64, String> {
    let s = b.get(off..off + 8).ok_or_else(|| format!("EOF reading u64 LE at {}", off))?;
    Ok(u64::from_le_bytes([s[0], s[1], s[2], s[3], s[4], s[5], s[6], s[7]]))
}

/// Apply the CriWare `@UTF` XOR keystream (`0x655F`, `* 0x4115 mod 2^32`).
fn xor_utf_stream(src: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(src.len());
    let mut key = UTF_XOR_INIT;
    for &b in src {
        out.push(b ^ (key & 0xFF) as u8);
        key = key.wrapping_mul(UTF_XOR_MUL);
    }
    out
}

/// Decode a CriWare `@UTF` table buffer (handles both plain and XOR-obfuscated tables).
pub fn decode_utf(data: &[u8]) -> Result<Vec<u8>, String> {
    if data.len() < 32 {
        return Err(format!("@UTF buffer too short ({} < 32 bytes)", data.len()));
    }
    if &data[0..4] == b"@UTF" {
        return Ok(data.to_vec());
    }
    let out = xor_utf_stream(data);
    if &out[0..4] != b"@UTF" {
        return Err("Invalid CriWare @UTF signature after XOR decode".to_string());
    }
    Ok(out)
}

/// Re-encode a patched `@UTF` table matching whether `original` was encrypted or plain.
pub fn encode_utf_like(original: &[u8], plain: &[u8]) -> Result<Vec<u8>, String> {
    if original.len() >= 4 && &original[0..4] == b"@UTF" {
        return Ok(plain.to_vec());
    }
    let encoded = xor_utf_stream(plain);
    let check = decode_utf(&encoded)?;
    if check != plain {
        return Err("UTF re-encode check failed".to_string());
    }
    Ok(encoded)
}

#[derive(Debug, Clone, PartialEq)]
pub enum UtfValue {
    U8(u8),
    I8(i8),
    U16(u16),
    I16(i16),
    U32(u32),
    I32(i32),
    U64(u64),
    I64(i64),
    F32(f32),
    F64(f64),
    Str(String),
    Data(Vec<u8>),
    Zero,
}

impl UtfValue {
    pub fn as_u64(&self) -> Option<u64> {
        match *self {
            UtfValue::U8(v) => Some(v as u64),
            UtfValue::I8(v) if v >= 0 => Some(v as u64),
            UtfValue::U16(v) => Some(v as u64),
            UtfValue::I16(v) if v >= 0 => Some(v as u64),
            UtfValue::U32(v) => Some(v as u64),
            UtfValue::I32(v) if v >= 0 => Some(v as u64),
            UtfValue::U64(v) => Some(v),
            UtfValue::I64(v) if v >= 0 => Some(v as u64),
            UtfValue::Zero => Some(0),
            _ => None,
        }
    }

    pub fn as_str(&self) -> Option<&str> {
        match self {
            UtfValue::Str(s) => Some(s.as_str()),
            _ => None,
        }
    }
}

#[derive(Debug, Clone)]
pub struct UtfTable {
    pub table_name: String,
    pub rows: Vec<BTreeMap<String, UtfValue>>,
    pub plain: Vec<u8>,
}

fn utf_kind_size(kind: u8) -> Result<usize, String> {
    match kind {
        0 | 1 => Ok(1),
        2 | 3 => Ok(2),
        4 | 5 | 8 | 10 => Ok(4),
        6 | 7 | 9 | 11 => Ok(8),
        _ => Err(format!("Unsupported @UTF column kind {}", kind)),
    }
}

fn read_utf_cstr(data: &[u8], strings_offset: usize, index: u32) -> Result<String, String> {
    let begin = strings_offset
        .checked_add(index as usize)
        .ok_or_else(|| "UTF string offset overflow".to_string())?;
    if begin >= data.len() {
        return Err(format!("UTF string offset {} out of bounds", begin));
    }
    let rel_end = data[begin..]
        .iter()
        .position(|&b| b == 0)
        .ok_or_else(|| format!("Unterminated UTF string at {}", begin))?;
    Ok(String::from_utf8_lossy(&data[begin..begin + rel_end]).into_owned())
}

fn read_utf_value(
    data: &[u8],
    kind: u8,
    offset: usize,
    strings_offset: usize,
    binary_offset: usize,
) -> Result<(UtfValue, usize), String> {
    let sz = utf_kind_size(kind)?;
    if offset + sz > data.len() {
        return Err(format!("UTF value EOF at offset {} (kind {})", offset, kind));
    }
    let val = match kind {
        0 => UtfValue::U8(data[offset]),
        1 => UtfValue::I8(data[offset] as i8),
        2 => UtfValue::U16(rd_u16_be(data, offset)?),
        3 => UtfValue::I16(rd_u16_be(data, offset)? as i16),
        4 => UtfValue::U32(rd_u32_be(data, offset)?),
        5 => UtfValue::I32(rd_u32_be(data, offset)? as i32),
        6 => UtfValue::U64(rd_u64_be(data, offset)?),
        7 => UtfValue::I64(rd_u64_be(data, offset)? as i64),
        8 => UtfValue::F32(f32::from_bits(rd_u32_be(data, offset)?)),
        9 => UtfValue::F64(f64::from_bits(rd_u64_be(data, offset)?)),
        10 => {
            let idx = rd_u32_be(data, offset)?;
            UtfValue::Str(read_utf_cstr(data, strings_offset, idx)?)
        }
        11 => {
            let start = rd_u32_be(data, offset)? as usize;
            let len = rd_u32_be(data, offset + 4)? as usize;
            let abs = binary_offset
                .checked_add(start)
                .ok_or_else(|| "UTF binary offset overflow".to_string())?;
            let end = abs
                .checked_add(len)
                .ok_or_else(|| "UTF binary end overflow".to_string())?;
            if end > data.len() {
                return Err("UTF binary slice out of bounds".to_string());
            }
            UtfValue::Data(data[abs..end].to_vec())
        }
        _ => return Err(format!("Unsupported @UTF kind {}", kind)),
    };
    Ok((val, offset + sz))
}

/// Parse a CriWare `@UTF` table into `(table_name, rows, plain_bytes)`.
pub fn utf_rows(raw: &[u8]) -> Result<UtfTable, String> {
    let data = decode_utf(raw)?;
    let _table_size = rd_u32_be(&data, 4)? as usize;
    let rows_offset = rd_u32_be(&data, 8)? as usize + 8;
    let strings_offset = rd_u32_be(&data, 12)? as usize + 8;
    let binary_offset = rd_u32_be(&data, 16)? as usize + 8;
    let table_name_idx = rd_u32_be(&data, 20)?;
    let columns = rd_u16_be(&data, 24)? as usize;
    let row_width = rd_u16_be(&data, 26)? as usize;
    let row_count = rd_u32_be(&data, 28)? as usize;

    if rows_offset > data.len() || strings_offset > data.len() || binary_offset > data.len() {
        return Err("@UTF section offset out of bounds".to_string());
    }
    let rows_end = rows_offset
        .checked_add(
            row_count
                .checked_mul(row_width)
                .ok_or_else(|| "@UTF rows size overflow".to_string())?,
        )
        .ok_or_else(|| "@UTF rows end overflow".to_string())?;
    if rows_end > data.len() {
        return Err("@UTF rows exceed buffer length".to_string());
    }

    let mut pos = 32usize;
    let mut descriptors: Vec<(String, u8, u8, UtfValue)> = Vec::with_capacity(columns);
    for _ in 0..columns {
        if pos + 5 > data.len() {
            return Err("@UTF column descriptor truncated".to_string());
        }
        let flags = data[pos];
        let name_idx = rd_u32_be(&data, pos + 1)?;
        pos += 5;
        let name = read_utf_cstr(&data, strings_offset, name_idx)?;
        let storage = flags & 0xF0;
        let kind = flags & 0x0F;
        let constant = match storage {
            0x30 => {
                let (v, next_pos) =
                    read_utf_value(&data, kind, pos, strings_offset, binary_offset)?;
                pos = next_pos;
                v
            }
            0x50 | 0x10 => UtfValue::Zero,
            _ => return Err(format!("Unsupported @UTF storage flags 0x{:02x}", flags)),
        };
        descriptors.push((name, storage, kind, constant));
    }

    let mut rows = Vec::with_capacity(row_count);
    for idx in 0..row_count {
        let start = rows_offset + idx * row_width;
        let mut off = start;
        let mut row = BTreeMap::new();
        for (name, storage, kind, constant) in &descriptors {
            if *storage == 0x50 {
                let (val, next_off) =
                    read_utf_value(&data, *kind, off, strings_offset, binary_offset)?;
                off = next_off;
                row.insert(name.clone(), val);
            } else {
                row.insert(name.clone(), constant.clone());
            }
        }
        if off > start + row_width {
            return Err("UTF row overflow".to_string());
        }
        rows.push(row);
    }

    let table_name = read_utf_cstr(&data, strings_offset, table_name_idx)?;
    Ok(UtfTable {
        table_name,
        rows,
        plain: data,
    })
}

/// Patch numeric integer cells in an already-decoded `@UTF` table (`diy_native.patch_utf`).
pub fn patch_utf(plain: &[u8], updates: &[((usize, &str), u64)]) -> Result<Vec<u8>, String> {
    if plain.len() < 32 || &plain[0..4] != b"@UTF" {
        return Err("patch_utf requires decoded @UTF bytes".to_string());
    }
    let mut b = plain.to_vec();
    let ro = rd_u32_be(&b, 8)? as usize + 8;
    let so = rd_u32_be(&b, 12)? as usize + 8;
    let cols = rd_u16_be(&b, 24)? as usize;
    let width = rd_u16_be(&b, 26)? as usize;
    let count = rd_u32_be(&b, 28)? as usize;

    let mut pos = 32usize;
    let mut delta = 0usize;
    let mut cells: BTreeMap<(usize, String), (usize, u8)> = BTreeMap::new();

    for _ in 0..cols {
        if pos + 5 > b.len() {
            return Err("Truncated @UTF descriptor in patch_utf".to_string());
        }
        let flags = b[pos];
        let name_idx = rd_u32_be(&b, pos + 1)?;
        pos += 5;
        let name = read_utf_cstr(&b, so, name_idx)?;
        let storage = flags & 0xF0;
        let kind = flags & 0x0F;
        let size = utf_kind_size(kind)?;
        match storage {
            0x30 => {
                for row in 0..count {
                    cells.insert((row, name.clone()), (pos, kind));
                }
                pos += size;
            }
            0x50 => {
                for row in 0..count {
                    cells.insert((row, name.clone()), (ro + row * width + delta, kind));
                }
                delta += size;
            }
            0x10 => {}
            _ => return Err(format!("Unsupported @UTF storage 0x{:02x}", storage)),
        }
    }

    let mut written: BTreeMap<usize, u64> = BTreeMap::new();
    for &((row, col_name), val) in updates {
        let &(offset, kind) = cells
            .get(&(row, col_name.to_string()))
            .ok_or_else(|| format!("@UTF cell ({}, {}) not found", row, col_name))?;
        if kind >= 10 {
            return Err(format!("UTF numeric/constant conflict on non-numeric kind {}", kind));
        }
        if let Some(&prev) = written.get(&offset) {
            if prev != val {
                return Err("UTF numeric/constant conflict on shared constant cell".to_string());
            }
        }
        match kind {
            0 => b[offset] = u8::try_from(val).map_err(|_| "u8 overflow")?,
            1 => b[offset] = (i8::try_from(val as i64).map_err(|_| "i8 overflow")?) as u8,
            2 => b[offset..offset + 2]
                .copy_from_slice(&u16::try_from(val).map_err(|_| "u16 overflow")?.to_be_bytes()),
            3 => b[offset..offset + 2]
                .copy_from_slice(&i16::try_from(val as i64).map_err(|_| "i16 overflow")?.to_be_bytes()),
            4 => b[offset..offset + 4]
                .copy_from_slice(&u32::try_from(val).map_err(|_| "u32 overflow")?.to_be_bytes()),
            5 => b[offset..offset + 4]
                .copy_from_slice(&i32::try_from(val as i64).map_err(|_| "i32 overflow")?.to_be_bytes()),
            6 => b[offset..offset + 8].copy_from_slice(&val.to_be_bytes()),
            7 => b[offset..offset + 8].copy_from_slice(&(val as i64).to_be_bytes()),
            _ => return Err(format!("Cannot patch float/string/data kind {}", kind)),
        }
        written.insert(offset, val);
    }
    Ok(b)
}

// ---------------------------------------------------------------------------
// WESYS Container Codec (ARM64 decoder VA 0x8212c44)
// ---------------------------------------------------------------------------

/// Symmetric xorshift128 word-stream XOR cipher matching `editor_image_aliases.crypt_words`.
pub fn crypt_words(
    payload: &[u8],
    variant: u8,
    compressed_size: usize,
    expanded_size: usize,
) -> Result<Vec<u8>, String> {
    let (mut a, mut b, mut c): (u32, u32, u32) = match variant {
        2 => (3_982_174_560, 1_246_903_118, 4_087_552_941),
        1 => (378_445_824, 774_547_186, 214_490_323),
        _ => return Err(format!("unsupported encrypted WESYS variant {}", variant)),
    };
    let mut d: u32 = (compressed_size as u32) | ((expanded_size as u32) << 16);
    let mut result = payload.to_vec();
    let limit = (compressed_size / 4) * 4;
    if limit > result.len() {
        return Err("WESYS payload shorter than compressed_size".to_string());
    }
    let mut off = 0usize;
    while off < limit {
        let t = a ^ (a << 11);
        let n = d ^ (d >> 19) ^ t ^ (t >> 8);
        a = b;
        b = c;
        c = d;
        d = n;
        let w = u32::from_le_bytes([
            result[off],
            result[off + 1],
            result[off + 2],
            result[off + 3],
        ]) ^ n;
        result[off..off + 4].copy_from_slice(&w.to_le_bytes());
        off += 4;
    }
    Ok(result)
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WesysMeta {
    pub is_wesys: bool,
    pub variant: u8,
    pub flags: u8,
    pub encrypted: bool,
    pub compressed: bool,
    pub packed_size: usize,
    pub expanded_size: usize,
}

/// Decode a WESYS-wrapped (or plain) CPK member payload.
pub fn decode_wesys(data: &[u8]) -> Result<(Vec<u8>, WesysMeta), String> {
    if data.len() < 16 || &data[3..8] != b"WESYS" {
        return Ok((
            data.to_vec(),
            WesysMeta {
                is_wesys: false,
                variant: 0,
                flags: 0,
                encrypted: false,
                compressed: false,
                packed_size: data.len(),
                expanded_size: data.len(),
            },
        ));
    }
    let packed_size = rd_u32_le(data, 8)? as usize;
    let expanded_size = rd_u32_le(data, 12)? as usize;
    if data.len() != packed_size + 16 {
        return Err(format!("WESYS length {} != {}+16", data.len(), packed_size));
    }
    let variant = data[1] & 0x0F;
    let flags = data[2];
    let compressed = (flags & 1) != 0;
    let encrypted = (flags & 2) != 0;

    let mut payload = data[16..].to_vec();
    if encrypted {
        payload = crypt_words(&payload, variant, packed_size, expanded_size)?;
    }
    let output = if compressed {
        let mut out = Vec::with_capacity(expanded_size);
        zlib_decompress_exact_into(&payload, expanded_size, &mut out)?;
        out
    } else {
        payload
    };
    if output.len() != expanded_size {
        return Err(format!(
            "WESYS expanded length {} != {}",
            output.len(),
            expanded_size
        ));
    }
    Ok((
        output,
        WesysMeta {
            is_wesys: true,
            variant,
            flags,
            encrypted,
            compressed,
            packed_size,
            expanded_size,
        },
    ))
}

/// Re-encode `plain` with the same WESYS variant/flags as `original` (`diy_native.wesys_like`).
pub fn wesys_like(original: &[u8], plain: &[u8]) -> Result<Vec<u8>, String> {
    if original.len() < 16 || &original[3..8] != b"WESYS" {
        return Ok(plain.to_vec());
    }
    let variant = original[1] & 0x0F;
    let flags = original[2];
    let mut payload = if (flags & 1) != 0 {
        zlib_compress_fast(plain)
    } else {
        plain.to_vec()
    };
    if (flags & 2) != 0 {
        payload = crypt_words(&payload, variant, payload.len(), plain.len())?;
    }
    let mut result = Vec::with_capacity(16 + payload.len());
    result.extend_from_slice(&original[0..8]);
    result.extend_from_slice(&(payload.len() as u32).to_le_bytes());
    result.extend_from_slice(&(plain.len() as u32).to_le_bytes());
    result.extend_from_slice(&payload);

    let (check, _) = decode_wesys(&result)?;
    if check != plain {
        return Err("WESYS re-encode check failed".to_string());
    }
    Ok(result)
}

// ---------------------------------------------------------------------------
// CriWare CPK Archive Reader & Compacting Writer
// ---------------------------------------------------------------------------

#[derive(Debug, Clone)]
pub struct CpkMemberInfo {
    pub row_index: usize,
    pub path: String,
    pub abs_offset: usize,
    pub file_size: usize,
    pub extract_size: usize,
}

#[derive(Debug, Clone)]
pub struct CpkArchive {
    pub raw: Vec<u8>,
    pub header_row: BTreeMap<String, UtfValue>,
    pub header_plain: Vec<u8>,
    pub toc_rows: Vec<BTreeMap<String, UtfValue>>,
    pub toc_plain: Vec<u8>,
    pub members: BTreeMap<String, CpkMemberInfo>,
    pub toc_offset: usize,
    pub toc_size: usize,
    pub content_offset: usize,
    pub align: usize,
}

fn read_cpk_table(raw: &[u8], offset: usize) -> Result<UtfTable, String> {
    if offset + 16 > raw.len() {
        return Err(format!("CPK table offset {} out of bounds", offset));
    }
    let size = rd_u64_le(raw, offset + 8)? as usize;
    if size == 0 || size > MAX_CPK_TABLE_SIZE || offset + 16 + size > raw.len() {
        return Err(format!("CPK table length {} invalid at offset {}", size, offset));
    }
    utf_rows(&raw[offset + 16..offset + 16 + size])
}

impl CpkArchive {
    pub fn from_file(path: &Path) -> Result<Self, String> {
        let raw = std::fs::read(path)
            .map_err(|e| format!("Failed reading CPK {}: {}", path.display(), e))?;
        Self::parse(raw)
    }

    pub fn parse(raw: Vec<u8>) -> Result<Self, String> {
        if raw.len() < 32 || &raw[0..4] != b"CPK " {
            return Err("Invalid CPK header magic".to_string());
        }
        let hdr_tbl = read_cpk_table(&raw, 0)?;
        if hdr_tbl.rows.len() != 1 {
            return Err(format!("CPK header count {} != 1", hdr_tbl.rows.len()));
        }
        let h = hdr_tbl.rows[0].clone();

        for forbidden in [
            "HtocOffset",
            "EtocOffset",
            "ItocOffset",
            "GtocOffset",
            "HgtocOffset",
            "TocCrc",
            "EnableTocCrc",
            "EnableFileCrc",
        ] {
            if h.get(forbidden).and_then(UtfValue::as_u64).unwrap_or(0) != 0 {
                return Err(format!("Unsupported indexed/CRC CPK ({} != 0)", forbidden));
            }
        }

        let align = h
            .get("Align")
            .and_then(UtfValue::as_u64)
            .ok_or_else(|| "CPK missing Align".to_string())? as usize;
        if align == 0 || align > 65536 || (align & (align - 1)) != 0 {
            return Err(format!("Invalid CPK alignment {}", align));
        }
        let toc_offset = h
            .get("TocOffset")
            .and_then(UtfValue::as_u64)
            .ok_or_else(|| "CPK missing TocOffset".to_string())? as usize;
        let toc_size = h
            .get("TocSize")
            .and_then(UtfValue::as_u64)
            .unwrap_or(0) as usize;
        let content_offset = h
            .get("ContentOffset")
            .and_then(UtfValue::as_u64)
            .ok_or_else(|| "CPK missing ContentOffset".to_string())? as usize;

        let toc_tbl = read_cpk_table(&raw, toc_offset)?;
        let base = toc_offset.min(content_offset);
        let mut members = BTreeMap::new();

        for (i, row) in toc_tbl.rows.iter().enumerate() {
            let dir = row.get("DirName").and_then(UtfValue::as_str).unwrap_or("");
            let file = row.get("FileName").and_then(UtfValue::as_str).unwrap_or("");
            let path = if dir.is_empty() {
                file.to_string()
            } else {
                format!("{}/{}", dir, file)
            };
            let rel_off = row
                .get("FileOffset")
                .and_then(UtfValue::as_u64)
                .ok_or_else(|| "CPK row missing FileOffset".to_string())? as usize;
            let file_size = row
                .get("FileSize")
                .and_then(UtfValue::as_u64)
                .ok_or_else(|| "CPK row missing FileSize".to_string())? as usize;
            let extract_size = row
                .get("ExtractSize")
                .and_then(UtfValue::as_u64)
                .unwrap_or(file_size as u64) as usize;
            let abs_offset = base
                .checked_add(rel_off)
                .ok_or_else(|| "CPK member offset overflow".to_string())?;
            if members.contains_key(&path)
                || abs_offset < content_offset
                || file_size == 0
                || file_size > MAX_CPK_MEMBER_SIZE
                || abs_offset + file_size > raw.len()
            {
                return Err(format!("CPK member dimensions invalid for {}", path));
            }
            members.insert(
                path.clone(),
                CpkMemberInfo {
                    row_index: i,
                    path,
                    abs_offset,
                    file_size,
                    extract_size,
                },
            );
        }

        Ok(Self {
            raw,
            header_row: h,
            header_plain: hdr_tbl.plain,
            toc_rows: toc_tbl.rows,
            toc_plain: toc_tbl.plain,
            members,
            toc_offset,
            toc_size,
            content_offset,
            align,
        })
    }

    pub fn read_member_raw(&self, path: &str) -> Option<&[u8]> {
        let m = self.members.get(path)?;
        Some(&self.raw[m.abs_offset..m.abs_offset + m.file_size])
    }

    pub fn read_member_decoded(&self, path: &str) -> Result<Vec<u8>, String> {
        let packed = self
            .read_member_raw(path)
            .ok_or_else(|| format!("CPK member not found: {}", path))?;
        let (plain, _) = decode_wesys(packed)?;
        Ok(plain)
    }

    /// Rebuild the CPK replacing any member in `plain_updates` (re-encoded via `wesys_like`)
    /// and updating TOC/header `@UTF` offsets and sizes (`diy_native.Native.build`).
    pub fn repack_with_updates(
        &self,
        plain_updates: &BTreeMap<String, Vec<u8>>,
    ) -> Result<Vec<u8>, String> {
        if self.toc_offset + self.toc_size > self.content_offset {
            return Err("CPK layout not compactable".to_string());
        }
        let mut out = self.raw[..self.content_offset].to_vec();
        let base = self.toc_offset.min(self.content_offset);
        let mut total: u64 = 0;
        let mut toc_updates: Vec<((usize, &'static str), u64)> =
            Vec::with_capacity(self.toc_rows.len() * 3);

        for (i, row) in self.toc_rows.iter().enumerate() {
            let dir = row.get("DirName").and_then(UtfValue::as_str).unwrap_or("");
            let file = row.get("FileName").and_then(UtfValue::as_str).unwrap_or("");
            let path = if dir.is_empty() {
                file.to_string()
            } else {
                format!("{}/{}", dir, file)
            };
            let orig_packed = self
                .read_member_raw(&path)
                .ok_or_else(|| format!("Missing CPK member {}", path))?;
            let payload: Vec<u8> = if let Some(new_plain) = plain_updates.get(&path) {
                wesys_like(orig_packed, new_plain)?
            } else {
                orig_packed.to_vec()
            };

            let pad = (self.align - (out.len() % self.align)) % self.align;
            if pad > 0 {
                out.resize(out.len() + pad, 0);
            }
            let rel_off = (out.len() - base) as u64;
            let plen = payload.len() as u64;
            toc_updates.push(((i, "FileOffset"), rel_off));
            toc_updates.push(((i, "FileSize"), plen));
            toc_updates.push(((i, "ExtractSize"), plen));
            out.extend_from_slice(&payload);
            total += plen;
        }

        // Patch TOC table
        let toc_tbl_len = rd_u64_le(&self.raw, self.toc_offset + 8)? as usize;
        let patched_toc_plain = patch_utf(&self.toc_plain, &toc_updates)?;
        let patched_toc_enc = encode_utf_like(
            &self.raw[self.toc_offset + 16..self.toc_offset + 16 + toc_tbl_len],
            &patched_toc_plain,
        )?;
        out[self.toc_offset + 16..self.toc_offset + 16 + toc_tbl_len]
            .copy_from_slice(&patched_toc_enc);

        // Patch Header table
        let hdr_tbl_len = rd_u64_le(&self.raw, 8)? as usize;
        let content_size = (out.len() - self.content_offset) as u64;
        let hdr_updates = [
            ((0usize, "ContentSize"), content_size),
            ((0usize, "EnabledPackedSize"), total),
            ((0usize, "EnabledDataSize"), total),
        ];
        let patched_hdr_plain = patch_utf(&self.header_plain, &hdr_updates)?;
        let patched_hdr_enc =
            encode_utf_like(&self.raw[16..16 + hdr_tbl_len], &patched_hdr_plain)?;
        out[16..16 + hdr_tbl_len].copy_from_slice(&patched_hdr_enc);

        Ok(out)
    }
}

/// Validate `^[0-9]{1,18}_$` matching `editor_image_aliases.aliases`.
fn is_alias_token(s: &str) -> bool {
    let b = s.as_bytes();
    if b.len() < 2 || b.len() > 19 || b[b.len() - 1] != b'_' {
        return false;
    }
    b[..b.len() - 1].iter().all(|c| c.is_ascii_digit())
}

/// Parse `filenameConvTable.csv` text into `src_id -> dst_id` portrait alias map.
pub fn parse_alias_csv(text: &str) -> BTreeMap<String, String> {
    let mut map = BTreeMap::new();
    for line in text.lines() {
        let trimmed = line.trim();
        if trimmed.is_empty() {
            continue;
        }
        let mut parts = trimmed.split(',');
        let a = match parts.next() {
            Some(v) => v.trim(),
            None => continue,
        };
        let b = match parts.next() {
            Some(v) => v.trim(),
            None => continue,
        };
        if parts.next().is_some() {
            continue;
        }
        if is_alias_token(a) && is_alias_token(b) {
            map.insert(a[..a.len() - 1].to_string(), b[..b.len() - 1].to_string());
        }
    }
    map
}

/// Read and decode `common/etc/playercard/filenameConvTable.csv` aliases from a CPK file.
pub fn read_cpk_aliases(cpk_path: &Path) -> Result<BTreeMap<String, String>, String> {
    let cpk = CpkArchive::from_file(cpk_path)?;
    let csv_bytes = cpk.read_member_decoded(CPK_FILENAME_CONV_CSV)?;
    let text = String::from_utf8_lossy(&csv_bytes);
    Ok(parse_alias_csv(&text))
}
