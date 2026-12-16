//! Pure-Rust UE 4.27 IoStore v2 reader, Zen SkeletalMesh/Texture2D parser,
//! Khronos ETC2_RGB8 + ETC2_RGBA8 (EAC alpha) decoder, and F3D1 binary extractor.
//!
//! Verified 1:1 against `face_editor_backend.py` and `PREVIEW_3D_CONTRACT.md`
//! on `pc3700_mobile_and.{utoc,ucas}`.

use std::collections::HashMap;
use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Instant, UNIX_EPOCH};

use crate::json_mini::JsonValue;
use crate::zlib_codec::{
    base64_encode, encode_png, io_chunk_hash, zlib_compress_fast, zlib_decompress_exact_into,
};

pub const TOC_MAGIC: &[u8; 16] = b"-==--==--==--==-";
pub const TOC_HEADER_SIZE: usize = 144;
pub const FLAG_ENCRYPTED: u8 = 0x02;
pub const FLAG_SIGNED: u8 = 0x04;
pub const NONE_INDEX: u32 = 0xFFFF_FFFF;

pub const REALFACE_PREFIX: &str = "PesMobile/Content/Assets/character/RealFace";

pub const F3D1_MAGIC: &[u8; 4] = b"F3D1";
pub const F3D1_VERSION: u32 = 1;
pub const F3D1_FLAG_COOKED_NORMALS: u32 = 0x01;
pub const F3D1_FLAG_LOD1: u32 = 0x02;
pub const F3D1_FLAG_ATLAS_2048_BUG: u32 = 0x04;

// ---------------------------------------------------------------------------
// Primitive Little/Big-Endian Readers (overflow-safe, panic-free)
// ---------------------------------------------------------------------------

#[inline]
fn rd_u16_le(b: &[u8], off: usize) -> Result<u16, String> {
    let s = b
        .get(off..off + 2)
        .ok_or_else(|| format!("Unexpected EOF reading u16 LE at {}", off))?;
    Ok(u16::from_le_bytes([s[0], s[1]]))
}

#[inline]
fn rd_u16_be(b: &[u8], off: usize) -> Result<u16, String> {
    let s = b
        .get(off..off + 2)
        .ok_or_else(|| format!("Unexpected EOF reading u16 BE at {}", off))?;
    Ok(u16::from_be_bytes([s[0], s[1]]))
}

#[inline]
fn rd_u32_le(b: &[u8], off: usize) -> Result<u32, String> {
    let s = b
        .get(off..off + 4)
        .ok_or_else(|| format!("Unexpected EOF reading u32 LE at {}", off))?;
    Ok(u32::from_le_bytes([s[0], s[1], s[2], s[3]]))
}

#[inline]
fn rd_i32_le(b: &[u8], off: usize) -> Result<i32, String> {
    Ok(rd_u32_le(b, off)? as i32)
}

#[inline]
fn rd_u64_le(b: &[u8], off: usize) -> Result<u64, String> {
    let s = b
        .get(off..off + 8)
        .ok_or_else(|| format!("Unexpected EOF reading u64 LE at {}", off))?;
    Ok(u64::from_le_bytes([
        s[0], s[1], s[2], s[3], s[4], s[5], s[6], s[7],
    ]))
}

#[inline]
fn rd_i64_le(b: &[u8], off: usize) -> Result<i64, String> {
    Ok(rd_u64_le(b, off)? as i64)
}

#[inline]
fn rd_f32_le(b: &[u8], off: usize) -> Result<f32, String> {
    Ok(f32::from_bits(rd_u32_le(b, off)?))
}

#[inline]
fn rd_u40_be(b: &[u8], off: usize) -> Result<u64, String> {
    let s = b
        .get(off..off + 5)
        .ok_or_else(|| format!("Unexpected EOF reading u40 BE at {}", off))?;
    Ok(((s[0] as u64) << 32)
        | ((s[1] as u64) << 24)
        | ((s[2] as u64) << 16)
        | ((s[3] as u64) << 8)
        | (s[4] as u64))
}

#[inline]
fn rd_u40_le(b: &[u8], off: usize) -> Result<u64, String> {
    let s = b
        .get(off..off + 5)
        .ok_or_else(|| format!("Unexpected EOF reading u40 LE at {}", off))?;
    Ok((s[0] as u64)
        | ((s[1] as u64) << 8)
        | ((s[2] as u64) << 16)
        | ((s[3] as u64) << 24)
        | ((s[4] as u64) << 32))
}

#[inline]
fn rd_u24_le(b: &[u8], off: usize) -> Result<u32, String> {
    let s = b
        .get(off..off + 3)
        .ok_or_else(|| format!("Unexpected EOF reading u24 LE at {}", off))?;
    Ok((s[0] as u32) | ((s[1] as u32) << 8) | ((s[2] as u32) << 16))
}

/// Exact IEEE-754 binary16 -> binary32 conversion (matches Python `struct.unpack("<e", ...)`).
#[inline(always)]
pub fn f16_to_f32(h: u16) -> f32 {
    let sign = ((h as u32) & 0x8000) << 16;
    let exp = ((h >> 10) & 0x1F) as u32;
    let frac = (h & 0x03FF) as u32;
    if exp == 0 {
        if frac == 0 {
            f32::from_bits(sign)
        } else {
            // Subnormal half-float
            let mut m = frac;
            let mut e: i32 = -14;
            while (m & 0x0400) == 0 {
                m <<= 1;
                e -= 1;
            }
            m &= 0x03FF;
            let f_exp = ((e + 127) as u32) << 23;
            let f_frac = m << 13;
            f32::from_bits(sign | f_exp | f_frac)
        }
    } else if exp == 31 {
        if frac == 0 {
            f32::from_bits(sign | 0x7F80_0000)
        } else {
            f32::from_bits(sign | 0x7FC0_0000 | (frac << 13))
        }
    } else {
        let f_exp = (exp + 112) << 23;
        let f_frac = frac << 13;
        f32::from_bits(sign | f_exp | f_frac)
    }
}

fn find_subslice(haystack: &[u8], needle: &[u8], start: usize) -> Option<usize> {
    if needle.is_empty() || start + needle.len() > haystack.len() {
        return None;
    }
    let first = needle[0];
    let last_idx = haystack.len() - needle.len();
    let mut i = start;
    while i <= last_idx {
        if haystack[i] == first && &haystack[i..i + needle.len()] == needle {
            return Some(i);
        }
        i += 1;
    }
    None
}

// ---------------------------------------------------------------------------
// Stream-Backed UE 4.27 IoStore v2 Container
// ---------------------------------------------------------------------------

#[derive(Debug, Clone)]
pub struct TocHeader {
    pub version: u8,
    pub header_size: u32,
    pub entry_count: u32,
    pub compressed_block_count: u32,
    pub compressed_block_entry_size: u32,
    pub compression_method_count: u32,
    pub compression_method_name_len: u32,
    pub compression_block_size: u32,
    pub directory_index_size: u32,
    pub partition_count: u32,
    pub container_id: u64,
    pub container_flags: u8,
    pub partition_size: u64,
}

impl TocHeader {
    pub fn parse(buf: &[u8]) -> Result<Self, String> {
        if buf.len() < TOC_HEADER_SIZE {
            return Err(format!(
                "utoc buffer too short: {} < {}",
                buf.len(),
                TOC_HEADER_SIZE
            ));
        }
        if &buf[0..16] != TOC_MAGIC {
            return Err("Invalid IoStore TOC magic".to_string());
        }
        let version = buf[16];
        let header_size = rd_u32_le(buf, 20)?;
        let entry_count = rd_u32_le(buf, 24)?;
        let compressed_block_count = rd_u32_le(buf, 28)?;
        let compressed_block_entry_size = rd_u32_le(buf, 32)?;
        let compression_method_count = rd_u32_le(buf, 36)?;
        let compression_method_name_len = rd_u32_le(buf, 40)?;
        let compression_block_size = rd_u32_le(buf, 44)?;
        let directory_index_size = rd_u32_le(buf, 48)?;
        let partition_count = rd_u32_le(buf, 52)?;
        let container_id = rd_u64_le(buf, 56)?;
        let container_flags = buf[80];
        let partition_size = rd_u64_le(buf, 88)?;

        if version != 2 {
            return Err(format!("Unsupported IoStore TOC version: {}", version));
        }
        if header_size as usize != TOC_HEADER_SIZE {
            return Err(format!("Unexpected TocHeaderSize: {}", header_size));
        }
        if compressed_block_entry_size != 12 {
            return Err(format!(
                "Unexpected TocCompressedBlockEntrySize: {}",
                compressed_block_entry_size
            ));
        }
        if partition_count != 1 {
            return Err(format!(
                "Multi-partition containers unsupported: {}",
                partition_count
            ));
        }
        if (container_flags & FLAG_ENCRYPTED) != 0 {
            return Err(format!(
                "Encrypted IoStore container unsupported (0x{:02x})",
                container_flags
            ));
        }
        if (container_flags & FLAG_SIGNED) != 0 {
            return Err(format!(
                "Signed IoStore container unsupported (0x{:02x})",
                container_flags
            ));
        }
        if compression_block_size == 0 {
            return Err("Invalid CompressionBlockSize: 0".to_string());
        }
        Ok(Self {
            version,
            header_size,
            entry_count,
            compressed_block_count,
            compressed_block_entry_size,
            compression_method_count,
            compression_method_name_len,
            compression_block_size,
            directory_index_size,
            partition_count,
            container_id,
            container_flags,
            partition_size,
        })
    }
}

#[derive(Debug, Clone, Copy)]
pub struct CompressionBlock {
    pub offset: u64,
    pub compressed_size: u32,
    pub uncompressed_size: u32,
    pub compression_method: u8,
}

fn read_fstring(buf: &[u8], pos: &mut usize) -> Result<String, String> {
    let n = rd_i32_le(buf, *pos)?;
    *pos += 4;
    if n > 0 {
        let len = n as usize;
        let end = pos
            .checked_add(len)
            .ok_or_else(|| "FString length overflow".to_string())?;
        if end > buf.len() {
            return Err("Truncated UTF-8 FString".to_string());
        }
        let s = String::from_utf8_lossy(&buf[*pos..end - 1]).into_owned();
        *pos = end;
        Ok(s)
    } else if n < 0 {
        let cnt = (-n) as usize;
        let byte_len = cnt
            .checked_mul(2)
            .ok_or_else(|| "UTF-16 FString overflow".to_string())?;
        let end = pos
            .checked_add(byte_len)
            .ok_or_else(|| "UTF-16 FString offset overflow".to_string())?;
        if end > buf.len() {
            return Err("Truncated UTF-16 FString".to_string());
        }
        let units: Vec<u16> = buf[*pos..end - 2]
            .chunks_exact(2)
            .map(|c| u16::from_le_bytes([c[0], c[1]]))
            .collect();
        *pos = end;
        Ok(String::from_utf16_lossy(&units))
    } else {
        Ok(String::new())
    }
}

#[derive(Debug)]
enum BasenameTarget {
    Single(usize),
    Multiple(Vec<usize>),
}

#[derive(Debug)]
pub struct IoStoreContainer {
    pub header: TocHeader,
    pub ucas_path: PathBuf,
    pub ucas_size: u64,
    pub offset_lengths: Vec<(u64, u64)>,
    pub blocks: Vec<CompressionBlock>,
    pub compression_methods: Vec<String>,
    pub mount_point: String,
    pub path_to_toc_idx: HashMap<String, usize>,
    basename_to_idx: HashMap<String, BasenameTarget>,
    pub chunk_hashes: Vec<[u8; 32]>,
}

impl IoStoreContainer {
    pub fn from_files(utoc_path: &Path, ucas_path: &Path) -> Result<Self, String> {
        let utoc_bytes = std::fs::read(utoc_path)
            .map_err(|e| format!("Failed reading utoc {}: {}", utoc_path.display(), e))?;
        let ucas_meta = std::fs::metadata(ucas_path)
            .map_err(|e| format!("Failed stat ucas {}: {}", ucas_path.display(), e))?;
        Self::parse(&utoc_bytes, ucas_path.to_path_buf(), ucas_meta.len())
    }

    pub fn parse(utoc_bytes: &[u8], ucas_path: PathBuf, ucas_size: u64) -> Result<Self, String> {
        let header = TocHeader::parse(utoc_bytes)?;
        let entry_cnt = header.entry_count as usize;
        let blk_cnt = header.compressed_block_count as usize;
        let mut pos = header.header_size as usize;

        // Skip ChunkIds (entry_count * 12)
        let cids_bytes = entry_cnt
            .checked_mul(12)
            .ok_or_else(|| "ChunkIds size overflow".to_string())?;
        pos = pos
            .checked_add(cids_bytes)
            .ok_or_else(|| "ChunkIds offset overflow".to_string())?;
        if pos > utoc_bytes.len() {
            return Err("utoc truncated in ChunkIds".to_string());
        }

        // ChunkOffsetLengths (entry_count * 10, big-endian 5B + 5B)
        let ol_bytes = entry_cnt
            .checked_mul(10)
            .ok_or_else(|| "OffsetLengths size overflow".to_string())?;
        if pos + ol_bytes > utoc_bytes.len() {
            return Err("utoc truncated in ChunkOffsetLengths".to_string());
        }
        let mut offset_lengths = Vec::with_capacity(entry_cnt);
        for i in 0..entry_cnt {
            let p = pos + i * 10;
            offset_lengths.push((rd_u40_be(utoc_bytes, p)?, rd_u40_be(utoc_bytes, p + 5)?));
        }
        pos += ol_bytes;

        // CompressionBlocks (compressed_block_count * 12)
        let blk_bytes = blk_cnt
            .checked_mul(12)
            .ok_or_else(|| "CompressionBlocks size overflow".to_string())?;
        if pos + blk_bytes > utoc_bytes.len() {
            return Err("utoc truncated in CompressionBlocks".to_string());
        }
        let mut blocks = Vec::with_capacity(blk_cnt);
        for i in 0..blk_cnt {
            let p = pos + i * 12;
            let offset = rd_u40_le(utoc_bytes, p)?;
            let compressed_size = rd_u24_le(utoc_bytes, p + 5)?;
            let uncompressed_size = rd_u24_le(utoc_bytes, p + 8)?;
            let compression_method = utoc_bytes[p + 11];
            if offset
                .checked_add(compressed_size as u64)
                .map_or(true, |end| end > ucas_size)
            {
                return Err(format!(
                    "CompressionBlock[{}] exceeds ucas size: {}+{} > {}",
                    i, offset, compressed_size, ucas_size
                ));
            }
            blocks.push(CompressionBlock {
                offset,
                compressed_size,
                uncompressed_size,
                compression_method,
            });
        }
        pos += blk_bytes;

        // CompressionMethods
        let m_cnt = header.compression_method_count as usize;
        let m_len = header.compression_method_name_len as usize;
        let m_bytes = m_cnt
            .checked_mul(m_len)
            .ok_or_else(|| "CompressionMethods size overflow".to_string())?;
        if pos + m_bytes > utoc_bytes.len() {
            return Err("utoc truncated in CompressionMethods".to_string());
        }
        let mut compression_methods = Vec::with_capacity(m_cnt);
        for i in 0..m_cnt {
            let slice = &utoc_bytes[pos + i * m_len..pos + (i + 1) * m_len];
            let end = slice.iter().position(|&b| b == 0).unwrap_or(slice.len());
            compression_methods.push(String::from_utf8_lossy(&slice[..end]).into_owned());
        }
        pos += m_bytes;

        // DirectoryIndex
        let dir_sz = header.directory_index_size as usize;
        if pos + dir_sz > utoc_bytes.len() {
            return Err("DirectoryIndex exceeds utoc size".to_string());
        }
        let dir_buf = &utoc_bytes[pos..pos + dir_sz];
        pos += dir_sz;

        let mut mount_point = String::new();
        let mut path_to_toc_idx = HashMap::with_capacity(entry_cnt);
        let mut basename_to_idx: HashMap<String, BasenameTarget> =
            HashMap::with_capacity(entry_cnt);
        if dir_sz > 0 {
            parse_directory_index(
                dir_buf,
                &mut mount_point,
                &mut path_to_toc_idx,
                &mut basename_to_idx,
            )?;
        }

        // ChunkMetas (optional: entry_count * 33)
        let rem = utoc_bytes.len() - pos;
        let expected_meta = entry_cnt
            .checked_mul(33)
            .ok_or_else(|| "ChunkMetas size overflow".to_string())?;
        let mut chunk_hashes = Vec::new();
        if rem == expected_meta {
            chunk_hashes.reserve(entry_cnt);
            for i in 0..entry_cnt {
                let mut h = [0u8; 32];
                h.copy_from_slice(&utoc_bytes[pos + i * 33..pos + i * 33 + 32]);
                chunk_hashes.push(h);
            }
        } else if rem != 0 {
            return Err(format!(
                "Unexpected trailing bytes after DirectoryIndex: {} (expected 0 or {})",
                rem, expected_meta
            ));
        }

        // Validate chunk block invariants
        let cb_sz = header.compression_block_size as u64;
        let mut seen_count = 0usize;
        for (toc_idx, &(off, length)) in offset_lengths.iter().enumerate() {
            if off % cb_sz != 0 {
                return Err(format!(
                    "Entry {} logical offset {} not aligned to {}",
                    toc_idx, off, cb_sz
                ));
            }
            if length == 0 {
                continue;
            }
            let first_blk = (off / cb_sz) as usize;
            let last_blk = ((off + length - 1) / cb_sz) as usize;
            if last_blk >= blocks.len() {
                return Err(format!(
                    "Entry {} block range {}..{} >= {}",
                    toc_idx,
                    first_blk,
                    last_blk,
                    blocks.len()
                ));
            }
            seen_count += last_blk - first_blk + 1;
        }
        if seen_count != blocks.len() {
            return Err(format!(
                "Block count invariant mismatch: referenced {} != {}",
                seen_count,
                blocks.len()
            ));
        }

        Ok(Self {
            header,
            ucas_path,
            ucas_size,
            offset_lengths,
            blocks,
            compression_methods,
            mount_point,
            path_to_toc_idx,
            basename_to_idx,
            chunk_hashes,
        })
    }

    pub fn resolve_entry(&self, key: &str) -> Option<usize> {
        let norm = key.replace('\\', "/");
        let norm = norm.trim_start_matches('/');
        if let Some(&idx) = self.path_to_toc_idx.get(norm) {
            return Some(idx);
        }
        if !norm.contains('/') {
            if let Some(BasenameTarget::Single(idx)) = self.basename_to_idx.get(norm) {
                return Some(*idx);
            }
        }
        let suffix = format!("/{}", norm);
        let mut found: Option<usize> = None;
        for (p, &idx) in &self.path_to_toc_idx {
            if p == norm || p.ends_with(&suffix) {
                if found.is_some() {
                    return None; // ambiguous
                }
                found = Some(idx);
            }
        }
        found
    }

    pub fn read_chunk_by_idx(&self, toc_idx: usize) -> Result<Vec<u8>, String> {
        let &(off, length) = self
            .offset_lengths
            .get(toc_idx)
            .ok_or_else(|| format!("toc_idx out of range: {}", toc_idx))?;
        if length == 0 {
            return Ok(Vec::new());
        }
        let cb_sz = self.header.compression_block_size as u64;
        let first_blk = (off / cb_sz) as usize;
        let last_blk = ((off + length - 1) / cb_sz) as usize;
        let mut fp = File::open(&self.ucas_path)
            .map_err(|e| format!("Failed opening ucas {}: {}", self.ucas_path.display(), e))?;

        let total_uncomp: usize = self.blocks[first_blk..=last_blk]
            .iter()
            .map(|b| b.uncompressed_size as usize)
            .sum();
        let mut out = Vec::with_capacity(total_uncomp);
        let mut raw_buf = Vec::new();

        for bi in first_blk..=last_blk {
            let blk = self.blocks[bi];
            let csz = blk.compressed_size as usize;
            let usz = blk.uncompressed_size as usize;
            raw_buf.resize(csz, 0);
            fp.seek(SeekFrom::Start(blk.offset))
                .map_err(|e| format!("Seek error in ucas at {}: {}", blk.offset, e))?;
            fp.read_exact(&mut raw_buf)
                .map_err(|e| format!("Short read in ucas at {}: {}", blk.offset, e))?;

            if blk.compression_method == 0 {
                if csz != usz {
                    return Err(format!(
                        "Uncompressed block {} size mismatch: {} != {}",
                        bi, csz, usz
                    ));
                }
                out.extend_from_slice(&raw_buf);
            } else {
                let m_idx = (blk.compression_method - 1) as usize;
                let m_name = self.compression_methods.get(m_idx).ok_or_else(|| {
                    format!(
                        "Unknown compression method {} in block {}",
                        blk.compression_method, bi
                    )
                })?;
                if m_name != "Zlib" {
                    return Err(format!("Unsupported compression method {:?}", m_name));
                }
                zlib_decompress_exact_into(&raw_buf, usz, &mut out)?;
            }
        }

        let start = (off % cb_sz) as usize;
        let len = length as usize;
        if start + len > out.len() {
            return Err(format!(
                "Entry {} slice {}..{} exceeds decoded {}",
                toc_idx,
                start,
                start + len,
                out.len()
            ));
        }
        if start == 0 && len == out.len() {
            Ok(out)
        } else {
            Ok(out[start..start + len].to_vec())
        }
    }

    pub fn read_chunk(&self, key: &str) -> Result<Vec<u8>, String> {
        let idx = self
            .resolve_entry(key)
            .ok_or_else(|| format!("Asset not found in IoStore DirectoryIndex: {:?}", key))?;
        self.read_chunk_by_idx(idx)
    }

    /// Read at most `max_bytes` from the start of a chunk (only decompresses leading blocks).
    pub fn read_chunk_prefix(&self, key: &str, max_bytes: usize) -> Result<Vec<u8>, String> {
        let toc_idx = self
            .resolve_entry(key)
            .ok_or_else(|| format!("Asset not found in IoStore DirectoryIndex: {:?}", key))?;
        let &(off, length) = self
            .offset_lengths
            .get(toc_idx)
            .ok_or_else(|| format!("toc_idx out of range: {}", toc_idx))?;
        if length == 0 || max_bytes == 0 {
            return Ok(Vec::new());
        }
        let want = (length as usize).min(max_bytes);
        let cb_sz = self.header.compression_block_size as u64;
        let first_blk = (off / cb_sz) as usize;
        let last_blk = ((off + want as u64 - 1) / cb_sz) as usize;
        let mut fp = File::open(&self.ucas_path)
            .map_err(|e| format!("Failed opening ucas {}: {}", self.ucas_path.display(), e))?;
        let mut out = Vec::with_capacity(want + 64);
        let mut raw_buf = Vec::new();
        for bi in first_blk..=last_blk {
            let blk = self.blocks[bi];
            let csz = blk.compressed_size as usize;
            let usz = blk.uncompressed_size as usize;
            raw_buf.resize(csz, 0);
            fp.seek(SeekFrom::Start(blk.offset))
                .map_err(|e| format!("Seek error in ucas at {}: {}", blk.offset, e))?;
            fp.read_exact(&mut raw_buf)
                .map_err(|e| format!("Short read in ucas at {}: {}", blk.offset, e))?;
            if blk.compression_method == 0 {
                out.extend_from_slice(&raw_buf);
            } else {
                let m_idx = (blk.compression_method - 1) as usize;
                let m_name = self.compression_methods.get(m_idx).ok_or_else(|| {
                    format!("Unknown compression method {}", blk.compression_method)
                })?;
                if m_name != "Zlib" {
                    return Err(format!("Unsupported compression method {:?}", m_name));
                }
                zlib_decompress_exact_into(&raw_buf, usz, &mut out)?;
            }
        }
        let start = (off % cb_sz) as usize;
        let end = (start + want).min(out.len());
        Ok(out[start..end].to_vec())
    }

    pub fn verify_chunk_hash(&self, key: &str, data: &[u8]) -> Result<bool, String> {
        let idx = self
            .resolve_entry(key)
            .ok_or_else(|| format!("Asset not found: {:?}", key))?;
        if self.chunk_hashes.is_empty() {
            return Ok(true);
        }
        Ok(io_chunk_hash(data) == self.chunk_hashes[idx])
    }
}

fn parse_directory_index(
    buf: &[u8],
    mount_point: &mut String,
    path_to_toc_idx: &mut HashMap<String, usize>,
    basename_to_idx: &mut HashMap<String, BasenameTarget>,
) -> Result<(), String> {
    let mut dpos = 0usize;
    *mount_point = read_fstring(buf, &mut dpos)?;

    let dir_cnt = rd_u32_le(buf, dpos)? as usize;
    dpos += 4;
    let dir_bytes = dir_cnt
        .checked_mul(16)
        .ok_or_else(|| "DirectoryEntries overflow".to_string())?;
    if dpos + dir_bytes > buf.len() {
        return Err("Truncated DirectoryEntries".to_string());
    }
    let mut dir_entries = Vec::with_capacity(dir_cnt);
    for i in 0..dir_cnt {
        let p = dpos + i * 16;
        dir_entries.push((
            rd_u32_le(buf, p)?,
            rd_u32_le(buf, p + 4)?,
            rd_u32_le(buf, p + 8)?,
            rd_u32_le(buf, p + 12)?,
        ));
    }
    dpos += dir_bytes;

    let file_cnt = rd_u32_le(buf, dpos)? as usize;
    dpos += 4;
    let file_bytes = file_cnt
        .checked_mul(12)
        .ok_or_else(|| "FileEntries overflow".to_string())?;
    if dpos + file_bytes > buf.len() {
        return Err("Truncated FileEntries".to_string());
    }
    let mut file_entries = Vec::with_capacity(file_cnt);
    for i in 0..file_cnt {
        let p = dpos + i * 12;
        file_entries.push((
            rd_u32_le(buf, p)?,
            rd_u32_le(buf, p + 4)?,
            rd_u32_le(buf, p + 8)?,
        ));
    }
    dpos += file_bytes;

    let str_cnt = rd_u32_le(buf, dpos)? as usize;
    dpos += 4;
    let mut strings = Vec::with_capacity(str_cnt);
    for _ in 0..str_cnt {
        strings.push(read_fstring(buf, &mut dpos)?);
    }
    if dpos != buf.len() {
        return Err(format!(
            "DirectoryIndex parse mismatch: consumed {} != {}",
            dpos,
            buf.len()
        ));
    }

    if dir_cnt == 0 {
        return Ok(());
    }

    // Iterative DFS over directory tree (bounded by dir_cnt to prevent cycles)
    let mut stack: Vec<(usize, String)> = vec![(0, String::new())];
    let mut visited = 0usize;
    while let Some((dir_idx, prefix)) = stack.pop() {
        visited += 1;
        if visited > dir_cnt {
            return Err("Cycle detected in IoStore DirectoryIndex".to_string());
        }
        let &(name_idx, first_child, _next_sib, first_file) = dir_entries
            .get(dir_idx)
            .ok_or_else(|| format!("Invalid dir_idx {}", dir_idx))?;
        let dname = if name_idx != NONE_INDEX {
            strings
                .get(name_idx as usize)
                .map(|s| s.as_str())
                .ok_or_else(|| format!("Invalid dir name_idx {}", name_idx))?
        } else {
            ""
        };
        let cur = if dname.is_empty() {
            prefix
        } else if prefix.is_empty() {
            dname.to_string()
        } else {
            format!("{}/{}", prefix, dname)
        };

        let mut f_idx = first_file;
        let mut f_guard = 0usize;
        while f_idx != NONE_INDEX {
            f_guard += 1;
            if f_guard > file_cnt {
                return Err("Cycle detected in IoStore file chain".to_string());
            }
            let &(fn_idx, next_f, toc_idx) = file_entries
                .get(f_idx as usize)
                .ok_or_else(|| format!("Invalid file_idx {}", f_idx))?;
            let fname = strings
                .get(fn_idx as usize)
                .ok_or_else(|| format!("Invalid file name_idx {}", fn_idx))?;
            let full = if cur.is_empty() {
                fname.clone()
            } else {
                format!("{}/{}", cur, fname)
            };
            let tidx = toc_idx as usize;
            path_to_toc_idx.insert(full, tidx);
            match basename_to_idx.get_mut(fname) {
                None => {
                    basename_to_idx.insert(fname.clone(), BasenameTarget::Single(tidx));
                }
                Some(entry) => match entry {
                    BasenameTarget::Single(prev) => {
                        let p = *prev;
                        *entry = BasenameTarget::Multiple(vec![p, tidx]);
                    }
                    BasenameTarget::Multiple(v) => v.push(tidx),
                },
            }
            f_idx = next_f;
        }

        let mut c_idx = first_child;
        let mut c_guard = 0usize;
        while c_idx != NONE_INDEX {
            c_guard += 1;
            if c_guard > dir_cnt {
                return Err("Cycle detected in IoStore child dir chain".to_string());
            }
            stack.push((c_idx as usize, cur.clone()));
            c_idx = dir_entries
                .get(c_idx as usize)
                .ok_or_else(|| format!("Invalid child dir_idx {}", c_idx))?
                .2;
        }
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Thread-Safe Cached Container Loader (matches _get_cached_container)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, PartialEq, Eq)]
struct FileSig {
    utoc_mtime_ns: u128,
    utoc_size: u64,
    ucas_size: u64,
}

fn container_cache() -> &'static Mutex<HashMap<(PathBuf, PathBuf), (FileSig, Arc<IoStoreContainer>)>> {
    static CACHE: OnceLock<Mutex<HashMap<(PathBuf, PathBuf), (FileSig, Arc<IoStoreContainer>)>>> =
        OnceLock::new();
    CACHE.get_or_init(|| Mutex::new(HashMap::new()))
}

pub fn get_cached_container(
    utoc_path: &Path,
    ucas_path: &Path,
) -> Result<(Arc<IoStoreContainer>, bool), String> {
    let st_u = std::fs::metadata(utoc_path)
        .map_err(|e| format!("Failed stat utoc {}: {}", utoc_path.display(), e))?;
    let st_c = std::fs::metadata(ucas_path)
        .map_err(|e| format!("Failed stat ucas {}: {}", ucas_path.display(), e))?;
    let mtime_ns = st_u
        .modified()
        .ok()
        .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let sig = FileSig {
        utoc_mtime_ns: mtime_ns,
        utoc_size: st_u.len(),
        ucas_size: st_c.len(),
    };
    let key = (utoc_path.to_path_buf(), ucas_path.to_path_buf());
    if let Ok(guard) = container_cache().lock() {
        if let Some((cached_sig, arc)) = guard.get(&key) {
            if *cached_sig == sig {
                return Ok((Arc::clone(arc), true));
            }
        }
    }
    let container = Arc::new(IoStoreContainer::from_files(utoc_path, ucas_path)?);
    if let Ok(mut guard) = container_cache().lock() {
        guard.insert(key, (sig, Arc::clone(&container)));
    }
    Ok((container, false))
}

pub fn clear_container_cache() {
    if let Ok(mut guard) = container_cache().lock() {
        guard.clear();
    }
}

// ---------------------------------------------------------------------------
// Khronos ETC2_RGB8 & ETC2_RGBA8 (EAC 8-bit unsigned alpha) Decoder
// ---------------------------------------------------------------------------

const EXP4: [u8; 16] = [
    0x00, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88, 0x99, 0xAA, 0xBB, 0xCC, 0xDD, 0xEE, 0xFF,
];
const EXP5: [u8; 32] = [
    0, 8, 16, 24, 33, 41, 49, 57, 66, 74, 82, 90, 99, 107, 115, 123, 132, 140, 148, 156, 165, 173,
    181, 189, 198, 206, 214, 222, 231, 239, 247, 255,
];
const EXP6: [u8; 64] = {
    let mut a = [0u8; 64];
    let mut i = 0usize;
    while i < 64 {
        a[i] = ((i << 2) | (i >> 4)) as u8;
        i += 1;
    }
    a
};
const EXP7: [u8; 128] = {
    let mut a = [0u8; 128];
    let mut i = 0usize;
    while i < 128 {
        a[i] = ((i << 1) | (i >> 6)) as u8;
        i += 1;
    }
    a
};
const SEXT3: [i32; 8] = [0, 1, 2, 3, -4, -3, -2, -1];
const ETC_MOD: [[i32; 4]; 8] = [
    [2, 8, -2, -8],
    [5, 17, -5, -17],
    [9, 29, -9, -29],
    [13, 42, -13, -42],
    [18, 60, -18, -60],
    [24, 80, -24, -80],
    [33, 106, -33, -106],
    [47, 183, -47, -183],
];
const ETC_DIST: [i32; 8] = [3, 6, 11, 16, 23, 32, 41, 64];
const EAC_MOD: [[i32; 8]; 16] = [
    [-3, -6, -9, -15, 2, 5, 8, 14],
    [-3, -7, -10, -13, 2, 6, 9, 12],
    [-2, -5, -8, -13, 1, 4, 7, 12],
    [-2, -4, -6, -13, 1, 3, 5, 12],
    [-3, -6, -8, -12, 2, 5, 7, 11],
    [-3, -7, -9, -11, 2, 6, 8, 10],
    [-4, -7, -8, -11, 3, 6, 7, 10],
    [-3, -5, -8, -11, 2, 4, 7, 10],
    [-2, -6, -8, -10, 1, 5, 7, 9],
    [-2, -5, -8, -10, 1, 4, 7, 9],
    [-2, -4, -8, -10, 1, 3, 7, 9],
    [-2, -5, -7, -10, 1, 4, 6, 9],
    [-3, -4, -7, -10, 2, 3, 6, 9],
    [-1, -2, -3, -10, 0, 1, 2, 9],
    [-4, -6, -8, -9, 3, 5, 7, 8],
    [-3, -5, -7, -9, 2, 4, 6, 8],
];

#[inline(always)]
fn clamp_u8(v: i32) -> u8 {
    v.clamp(0, 255) as u8
}

#[inline(always)]
fn decode_etc2_rgb_block_into(
    hi32: u32,
    lo32: u32,
    out: &mut [u8],
    base_off: usize,
    row_stride: usize,
    w_lim: usize,
    h_lim: usize,
    channels: usize,
) {
    let b0 = ((hi32 >> 24) & 0xFF) as usize;
    let b1 = ((hi32 >> 16) & 0xFF) as usize;
    let b2 = ((hi32 >> 8) & 0xFF) as usize;
    let b3 = (hi32 & 0xFF) as usize;

    let (r0, g0, b0c, r1, g1, b1c): (i32, i32, i32, i32, i32, i32);
    if (b3 & 2) != 0 {
        let r5 = (b0 >> 3) as i32;
        let r1_5 = r5 + SEXT3[b0 & 7];
        if !(0..=31).contains(&r1_5) {
            // T mode
            let r1a = ((((hi32 >> 27) & 3) << 2) | ((hi32 >> 24) & 3)) as usize;
            let g1a = ((hi32 >> 20) & 0xF) as usize;
            let b1a = ((hi32 >> 16) & 0xF) as usize;
            let r2a = ((hi32 >> 12) & 0xF) as usize;
            let g2a = ((hi32 >> 8) & 0xF) as usize;
            let b2a = ((hi32 >> 4) & 0xF) as usize;
            let d = ETC_DIST[((((hi32 >> 2) & 3) << 1) | (hi32 & 1)) as usize];
            let c0r = EXP4[r1a];
            let c0g = EXP4[g1a];
            let c0b = EXP4[b1a];
            let c2r = EXP4[r2a] as i32;
            let c2g = EXP4[g2a] as i32;
            let c2b = EXP4[b2a] as i32;
            let pal: [[u8; 3]; 4] = [
                [c0r, c0g, c0b],
                [clamp_u8(c2r + d), clamp_u8(c2g + d), clamp_u8(c2b + d)],
                [c2r as u8, c2g as u8, c2b as u8],
                [clamp_u8(c2r - d), clamp_u8(c2g - d), clamp_u8(c2b - d)],
            ];
            let msb_w = (lo32 >> 16) & 0xFFFF;
            let lsb_w = lo32 & 0xFFFF;
            for x in 0..w_lim {
                let p0 = x << 2;
                let mut o = base_off + x * channels;
                for y in 0..h_lim {
                    let p = p0 + y;
                    let ci = ((((msb_w >> p) & 1) << 1) | ((lsb_w >> p) & 1)) as usize;
                    let c = pal[ci];
                    out[o] = c[0];
                    out[o + 1] = c[1];
                    out[o + 2] = c[2];
                    o += row_stride;
                }
            }
            return;
        }

        let g5 = (b1 >> 3) as i32;
        let g1_5 = g5 + SEXT3[b1 & 7];
        if !(0..=31).contains(&g1_5) {
            // H mode
            let r1a = ((hi32 >> 27) & 0xF) as usize;
            let g1a = ((((hi32 >> 24) & 7) << 1) | ((hi32 >> 23) & 1)) as usize;
            let b1a = ((((hi32 >> 22) & 1) << 3) | ((hi32 >> 17) & 7)) as usize;
            let r2a = ((hi32 >> 13) & 0xF) as usize;
            let g2a = ((hi32 >> 9) & 0xF) as usize;
            let b2a = ((hi32 >> 5) & 0xF) as usize;
            let v1 = (r1a << 8) | (g1a << 4) | b1a;
            let v2 = (r2a << 8) | (g2a << 4) | b2a;
            let da = ((((hi32 >> 2) & 1) << 2) | ((hi32 & 1) << 1) | u32::from(v1 >= v2)) as usize;
            let d = ETC_DIST[da];
            let c1r = EXP4[r1a] as i32;
            let c1g = EXP4[g1a] as i32;
            let c1b = EXP4[b1a] as i32;
            let c2r = EXP4[r2a] as i32;
            let c2g = EXP4[g2a] as i32;
            let c2b = EXP4[b2a] as i32;
            let pal: [[u8; 3]; 4] = [
                [clamp_u8(c1r + d), clamp_u8(c1g + d), clamp_u8(c1b + d)],
                [clamp_u8(c1r - d), clamp_u8(c1g - d), clamp_u8(c1b - d)],
                [clamp_u8(c2r + d), clamp_u8(c2g + d), clamp_u8(c2b + d)],
                [clamp_u8(c2r - d), clamp_u8(c2g - d), clamp_u8(c2b - d)],
            ];
            let msb_w = (lo32 >> 16) & 0xFFFF;
            let lsb_w = lo32 & 0xFFFF;
            for x in 0..w_lim {
                let p0 = x << 2;
                let mut o = base_off + x * channels;
                for y in 0..h_lim {
                    let p = p0 + y;
                    let ci = ((((msb_w >> p) & 1) << 1) | ((lsb_w >> p) & 1)) as usize;
                    let c = pal[ci];
                    out[o] = c[0];
                    out[o + 1] = c[1];
                    out[o + 2] = c[2];
                    o += row_stride;
                }
            }
            return;
        }

        let b5 = (b2 >> 3) as i32;
        let b1_5 = b5 + SEXT3[b2 & 7];
        if !(0..=31).contains(&b1_5) {
            // Planar mode
            let ro = EXP6[((hi32 >> 25) & 0x3F) as usize] as i32;
            let go = EXP7[((((hi32 >> 24) & 1) << 6) | ((hi32 >> 17) & 0x3F)) as usize] as i32;
            let bo = EXP6[((((hi32 >> 16) & 1) << 5)
                | (((hi32 >> 11) & 3) << 3)
                | ((hi32 >> 7) & 7)) as usize] as i32;
            let rh = EXP6[((((hi32 >> 2) & 0x1F) << 1) | (hi32 & 1)) as usize] as i32;
            let gh = EXP7[((lo32 >> 25) & 0x7F) as usize] as i32;
            let bh = EXP6[((lo32 >> 19) & 0x3F) as usize] as i32;
            let rv = EXP6[((lo32 >> 13) & 0x3F) as usize] as i32;
            let gv = EXP7[((lo32 >> 6) & 0x7F) as usize] as i32;
            let bv = EXP6[(lo32 & 0x3F) as usize] as i32;

            let drh = rh - ro;
            let dgh = gh - go;
            let dbh = bh - bo;
            let drv = rv - ro;
            let dgv = gv - go;
            let dbv = bv - bo;
            let ro4 = (ro << 2) + 2;
            let go4 = (go << 2) + 2;
            let bo4 = (bo << 2) + 2;
            for x in 0..w_lim {
                let xi = x as i32;
                let rx = xi * drh + ro4;
                let gx = xi * dgh + go4;
                let bxv = xi * dbh + bo4;
                let mut o = base_off + x * channels;
                for y in 0..h_lim {
                    let yi = y as i32;
                    out[o] = clamp_u8((rx + yi * drv) >> 2);
                    out[o + 1] = clamp_u8((gx + yi * dgv) >> 2);
                    out[o + 2] = clamp_u8((bxv + yi * dbv) >> 2);
                    o += row_stride;
                }
            }
            return;
        }

        // Differential mode
        r0 = EXP5[r5 as usize] as i32;
        g0 = EXP5[g5 as usize] as i32;
        b0c = EXP5[b5 as usize] as i32;
        r1 = EXP5[r1_5 as usize] as i32;
        g1 = EXP5[g1_5 as usize] as i32;
        b1c = EXP5[b1_5 as usize] as i32;
    } else {
        // Individual mode
        r0 = EXP4[b0 >> 4] as i32;
        g0 = EXP4[b1 >> 4] as i32;
        b0c = EXP4[b2 >> 4] as i32;
        r1 = EXP4[b0 & 0xF] as i32;
        g1 = EXP4[b1 & 0xF] as i32;
        b1c = EXP4[b2 & 0xF] as i32;
    }

    let flip = b3 & 1;
    let m0 = ETC_MOD[(b3 >> 5) & 7];
    let m1 = ETC_MOD[(b3 >> 2) & 7];
    let p0: [[u8; 3]; 4] = [
        [clamp_u8(r0 + m0[0]), clamp_u8(g0 + m0[0]), clamp_u8(b0c + m0[0])],
        [clamp_u8(r0 + m0[1]), clamp_u8(g0 + m0[1]), clamp_u8(b0c + m0[1])],
        [clamp_u8(r0 + m0[2]), clamp_u8(g0 + m0[2]), clamp_u8(b0c + m0[2])],
        [clamp_u8(r0 + m0[3]), clamp_u8(g0 + m0[3]), clamp_u8(b0c + m0[3])],
    ];
    let p1: [[u8; 3]; 4] = [
        [clamp_u8(r1 + m1[0]), clamp_u8(g1 + m1[0]), clamp_u8(b1c + m1[0])],
        [clamp_u8(r1 + m1[1]), clamp_u8(g1 + m1[1]), clamp_u8(b1c + m1[1])],
        [clamp_u8(r1 + m1[2]), clamp_u8(g1 + m1[2]), clamp_u8(b1c + m1[2])],
        [clamp_u8(r1 + m1[3]), clamp_u8(g1 + m1[3]), clamp_u8(b1c + m1[3])],
    ];

    let msb_w = (lo32 >> 16) & 0xFFFF;
    let lsb_w = lo32 & 0xFFFF;
    if flip == 0 {
        for x in 0..w_lim {
            let p_base = x << 2;
            let mut o = base_off + x * channels;
            let pal = if x < 2 { &p0 } else { &p1 };
            for y in 0..h_lim {
                let p = p_base + y;
                let ci = ((((msb_w >> p) & 1) << 1) | ((lsb_w >> p) & 1)) as usize;
                let c = pal[ci];
                out[o] = c[0];
                out[o + 1] = c[1];
                out[o + 2] = c[2];
                o += row_stride;
            }
        }
    } else {
        for x in 0..w_lim {
            let p_base = x << 2;
            let mut o = base_off + x * channels;
            for y in 0..h_lim {
                let p = p_base + y;
                let ci = ((((msb_w >> p) & 1) << 1) | ((lsb_w >> p) & 1)) as usize;
                let c = if y < 2 { p0[ci] } else { p1[ci] };
                out[o] = c[0];
                out[o + 1] = c[1];
                out[o + 2] = c[2];
                o += row_stride;
            }
        }
    }
}

#[inline(always)]
fn decode_eac_alpha_block_into(
    a_hi: u32,
    a_lo: u32,
    out: &mut [u8],
    base_off: usize,
    row_stride: usize,
    w_lim: usize,
    h_lim: usize,
) {
    let base = ((a_hi >> 24) & 0xFF) as i32;
    let b1 = ((a_hi >> 16) & 0xFF) as usize;
    let mul = (b1 >> 4) as i32;
    if mul == 0 {
        let bv = base as u8;
        for x in 0..w_lim {
            let mut o = base_off + (x << 2) + 3;
            for _ in 0..h_lim {
                out[o] = bv;
                o += row_stride;
            }
        }
        return;
    }
    let mtbl = EAC_MOD[b1 & 0xF];
    let mut pal = [0u8; 8];
    for j in 0..8 {
        pal[j] = clamp_u8(base + mtbl[j] * mul);
    }
    let idx48 = (((a_hi & 0xFFFF) as u64) << 32) | (a_lo as u64);
    for x in 0..w_lim {
        let mut o = base_off + (x << 2) + 3;
        let mut sh = 45 - ((x << 2) * 3);
        for _ in 0..h_lim {
            out[o] = pal[((idx48 >> sh) & 7) as usize];
            sh = sh.saturating_sub(3);
            o += row_stride;
        }
    }
}

pub fn decode_etc2_rgb(raw: &[u8], w: usize, h: usize) -> Result<Vec<u8>, String> {
    if w == 0 || h == 0 || w > 8192 || h > 8192 {
        return Err(format!("Invalid ETC2_RGB dimensions: {}x{}", w, h));
    }
    let bx = ((w + 3) >> 2).max(1);
    let by = ((h + 3) >> 2).max(1);
    let expected = bx * by * 8;
    if raw.len() != expected {
        return Err(format!(
            "ETC2_RGB buffer size mismatch: {} != {} for {}x{}",
            raw.len(),
            expected,
            w,
            h
        ));
    }
    let row_stride = w * 3;
    let mut out = vec![0u8; row_stride * h];
    let mut pos = 0usize;
    for blk_y in 0..by {
        let py0 = blk_y << 2;
        let h_lim = if py0 + 4 <= h { 4 } else { h - py0 };
        let row_base = py0 * row_stride;
        for blk_x in 0..bx {
            let hi32 = u32::from_be_bytes([raw[pos], raw[pos + 1], raw[pos + 2], raw[pos + 3]]);
            let lo32 = u32::from_be_bytes([raw[pos + 4], raw[pos + 5], raw[pos + 6], raw[pos + 7]]);
            pos += 8;
            let px0 = blk_x << 2;
            let w_lim = if px0 + 4 <= w { 4 } else { w - px0 };
            decode_etc2_rgb_block_into(
                hi32,
                lo32,
                &mut out,
                row_base + px0 * 3,
                row_stride,
                w_lim,
                h_lim,
                3,
            );
        }
    }
    Ok(out)
}

pub fn decode_etc2_rgba(raw: &[u8], w: usize, h: usize) -> Result<Vec<u8>, String> {
    if w == 0 || h == 0 || w > 8192 || h > 8192 {
        return Err(format!("Invalid ETC2_RGBA dimensions: {}x{}", w, h));
    }
    let bx = ((w + 3) >> 2).max(1);
    let by = ((h + 3) >> 2).max(1);
    let expected = bx * by * 16;
    if raw.len() != expected {
        return Err(format!(
            "ETC2_RGBA buffer size mismatch: {} != {} for {}x{}",
            raw.len(),
            expected,
            w,
            h
        ));
    }
    let row_stride = w * 4;
    let mut out = vec![0u8; row_stride * h];
    let mut pos = 0usize;
    for blk_y in 0..by {
        let py0 = blk_y << 2;
        let h_lim = if py0 + 4 <= h { 4 } else { h - py0 };
        let row_base = py0 * row_stride;
        for blk_x in 0..bx {
            let a_hi = u32::from_be_bytes([raw[pos], raw[pos + 1], raw[pos + 2], raw[pos + 3]]);
            let a_lo = u32::from_be_bytes([raw[pos + 4], raw[pos + 5], raw[pos + 6], raw[pos + 7]]);
            let c_hi =
                u32::from_be_bytes([raw[pos + 8], raw[pos + 9], raw[pos + 10], raw[pos + 11]]);
            let c_lo =
                u32::from_be_bytes([raw[pos + 12], raw[pos + 13], raw[pos + 14], raw[pos + 15]]);
            pos += 16;
            let px0 = blk_x << 2;
            let w_lim = if px0 + 4 <= w { 4 } else { w - px0 };
            let boff = row_base + (px0 << 2);
            decode_etc2_rgb_block_into(c_hi, c_lo, &mut out, boff, row_stride, w_lim, h_lim, 4);
            decode_eac_alpha_block_into(a_hi, a_lo, &mut out, boff, row_stride, w_lim, h_lim);
        }
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// UE 4.27 Zen Package, Texture2D, and SkeletalMesh Parsers
// ---------------------------------------------------------------------------

pub struct ZenExport<'a> {
    pub name: String,
    pub foff: usize,
    pub data: &'a [u8],
}

pub struct ZenPackage<'a> {
    pub names: Vec<String>,
    pub exports: Vec<ZenExport<'a>>,
}

pub fn parse_zen_uasset<'a>(data: &'a [u8]) -> Result<ZenPackage<'a>, String> {
    if data.len() < 64 {
        return Err("Zen uasset too short (<64 bytes)".to_string());
    }
    let cooked_hdr_sz = rd_u32_le(data, 20)? as u64;
    let nm_off = rd_i32_le(data, 24)? as usize;
    let nm_sz = rd_i32_le(data, 28)? as usize;
    let exp_off = rd_i32_le(data, 44)? as usize;
    let eb_off = rd_i32_le(data, 48)? as usize;
    let gd_off = rd_i32_le(data, 52)? as usize;
    let gd_sz = rd_i32_le(data, 56)? as usize;

    let nm_end = nm_off
        .checked_add(nm_sz)
        .ok_or_else(|| "NameMap overflow".to_string())?;
    if nm_end > data.len() || eb_off < exp_off || eb_off > data.len() {
        return Err("Invalid Zen PackageSummary offsets".to_string());
    }

    let mut names = Vec::new();
    let mut p = nm_off;
    while p < nm_end {
        let hdr = rd_u16_be(data, p)?;
        p += 2;
        let ln = (hdr & 0x7FFF) as usize;
        if (hdr & 0x8000) != 0 {
            let blen = ln * 2;
            if p + blen > nm_end {
                return Err("Truncated UTF-16 Zen name".to_string());
            }
            let units: Vec<u16> = data[p..p + blen]
                .chunks_exact(2)
                .map(|c| u16::from_le_bytes([c[0], c[1]]))
                .collect();
            names.push(String::from_utf16_lossy(&units));
            p += blen;
        } else {
            if p + ln > nm_end {
                return Err("Truncated UTF-8 Zen name".to_string());
            }
            names.push(String::from_utf8_lossy(&data[p..p + ln]).into_owned());
            p += ln;
        }
    }

    let data_start = gd_off
        .checked_add(gd_sz)
        .ok_or_else(|| "Zen data_start overflow".to_string())?;
    let exp_cnt = (eb_off - exp_off) / 72;
    let mut exports = Vec::with_capacity(exp_cnt);
    for i in 0..exp_cnt {
        let epos = exp_off + i * 72;
        let cso = rd_u64_le(data, epos)?;
        let css = rd_u64_le(data, epos + 8)? as usize;
        let obj_name = rd_u64_le(data, epos + 16)?;
        let name_idx = (obj_name & 0xFFFF_FFFF) as usize;
        let oname = names
            .get(name_idx)
            .cloned()
            .ok_or_else(|| format!("Zen export name_idx {} out of range", name_idx))?;
        let rel = cso
            .checked_sub(cooked_hdr_sz)
            .ok_or_else(|| "Zen export cso < cooked_hdr_sz".to_string())? as usize;
        let foff = data_start
            .checked_add(rel)
            .ok_or_else(|| "Zen export foff overflow".to_string())?;
        let fend = foff
            .checked_add(css)
            .ok_or_else(|| "Zen export fend overflow".to_string())?;
        if fend > data.len() {
            return Err(format!(
                "Zen export {} slice {}..{} exceeds uasset len {}",
                oname,
                foff,
                fend,
                data.len()
            ));
        }
        exports.push(ZenExport {
            name: oname,
            foff,
            data: &data[foff..fend],
        });
    }
    Ok(ZenPackage { names, exports })
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PixelFormat {
    Etc2Rgb,
    Etc2Rgba,
}

impl PixelFormat {
    pub fn as_str(&self) -> &'static str {
        match self {
            PixelFormat::Etc2Rgb => "PF_ETC2_RGB",
            PixelFormat::Etc2Rgba => "PF_ETC2_RGBA",
        }
    }
}

pub struct Tex2DMip<'a> {
    pub w: u32,
    pub h: u32,
    pub raw: &'a [u8],
}

pub struct ParsedTex2D<'a> {
    pub pixel_format: PixelFormat,
    pub sx: u32,
    pub sy: u32,
    pub num_mips: usize,
    pub mips: Vec<Tex2DMip<'a>>,
}

pub fn parse_tex2d_uasset<'a>(data: &'a [u8]) -> Result<ParsedTex2D<'a>, String> {
    if data.len() < 64 {
        return Err("Texture2D uasset too short".to_string());
    }
    let cooked_hdr_sz = rd_u32_le(data, 20)? as u64;
    let exp_off = rd_i32_le(data, 44)? as usize;
    let gd_off = rd_i32_le(data, 52)? as usize;
    let gd_sz = rd_i32_le(data, 56)? as usize;
    let data_start = gd_off
        .checked_add(gd_sz)
        .ok_or_else(|| "Texture2D data_start overflow".to_string())?;
    let cso = rd_u64_le(data, exp_off)?;
    let css = rd_u64_le(data, exp_off + 8)? as usize;
    let foff = data_start + (cso.checked_sub(cooked_hdr_sz).ok_or("cso < hdr")? as usize);
    let exp = data
        .get(foff..foff + css)
        .ok_or_else(|| "Texture2D export out of range".to_string())?;

    const TAG_RGB: &[u8] = b"\x0c\x00\x00\x00PF_ETC2_RGB\x00";
    const TAG_RGBA: &[u8] = b"\x0d\x00\x00\x00PF_ETC2_RGBA\x00";
    let (p_fmt, pixel_format, fmt_tag_len) = if let Some(idx) = find_subslice(exp, TAG_RGB, 0) {
        (idx, PixelFormat::Etc2Rgb, TAG_RGB.len())
    } else if let Some(idx) = find_subslice(exp, TAG_RGBA, 0) {
        (idx, PixelFormat::Etc2Rgba, TAG_RGBA.len())
    } else {
        return Err("Texture2D export does not contain PF_ETC2_RGB or PF_ETC2_RGBA".to_string());
    };

    if p_fmt < 20 {
        return Err("Invalid PF_ETC2 tag offset".to_string());
    }
    let sx = rd_u32_le(exp, p_fmt - 12)?;
    let sy = rd_u32_le(exp, p_fmt - 8)?;
    let _skip_off = rd_i64_le(exp, p_fmt - 20)?;
    let _first_mip = rd_i32_le(exp, p_fmt + fmt_tag_len)?;
    let num_mips_i = rd_i32_le(exp, p_fmt + fmt_tag_len + 4)?;
    if num_mips_i <= 0 || num_mips_i > 20 {
        return Err(format!("Invalid Texture2D num_mips: {}", num_mips_i));
    }
    let num_mips = num_mips_i as usize;

    let mut pos = p_fmt + fmt_tag_len + 8;
    let mut mips = Vec::with_capacity(num_mips);
    for _ in 0..num_mips {
        let _cooked = rd_i32_le(exp, pos)?;
        pos += 4;
        let _bflags = rd_i32_le(exp, pos)?;
        let _elem_cnt = rd_i32_le(exp, pos + 4)?;
        let bulk_sz_i = rd_i32_le(exp, pos + 8)?;
        let _bulk_off = rd_i64_le(exp, pos + 12)?;
        pos += 20;
        if bulk_sz_i < 0 {
            return Err("Negative mip bulk_sz".to_string());
        }
        let bulk_sz = bulk_sz_i as usize;
        let raw = exp
            .get(pos..pos + bulk_sz)
            .ok_or_else(|| "Truncated Texture2D mip payload".to_string())?;
        pos += bulk_sz;
        let mw = rd_i32_le(exp, pos)? as u32;
        let mh = rd_i32_le(exp, pos + 4)? as u32;
        let _mz = rd_i32_le(exp, pos + 8)?;
        pos += 12;
        mips.push(Tex2DMip { w: mw, h: mh, raw });
    }

    Ok(ParsedTex2D {
        pixel_format,
        sx,
        sy,
        num_mips,
        mips,
    })
}

pub struct DecodedTexture {
    pub width: u32,
    pub height: u32,
    pub channels: u8,
    pub pixels: Vec<u8>,
    pub full_width: u32,
    pub full_height: u32,
    pub num_mips: usize,
    pub decoded_mip: usize,
    pub pixel_format: PixelFormat,
}

pub fn decode_tex2d_mip(
    uasset_bytes: &[u8],
    max_dim: u32,
    mip_index: Option<usize>,
) -> Result<DecodedTexture, String> {
    let t = parse_tex2d_uasset(uasset_bytes)?;
    let chosen = match mip_index {
        Some(idx) => {
            if idx >= t.mips.len() {
                return Err(format!("mip_index {} out of range", idx));
            }
            idx
        }
        None => {
            let mut c = 0usize;
            for (idx, m) in t.mips.iter().enumerate() {
                if m.w.max(m.h) >= max_dim {
                    c = idx;
                } else {
                    break;
                }
            }
            c
        }
    };
    let m = &t.mips[chosen];
    let (pixels, channels) = match t.pixel_format {
        PixelFormat::Etc2Rgb => (decode_etc2_rgb(m.raw, m.w as usize, m.h as usize)?, 3u8),
        PixelFormat::Etc2Rgba => (decode_etc2_rgba(m.raw, m.w as usize, m.h as usize)?, 4u8),
    };
    Ok(DecodedTexture {
        width: m.w,
        height: m.h,
        channels,
        pixels,
        full_width: t.sx,
        full_height: t.sy,
        num_mips: t.num_mips,
        decoded_mip: chosen,
        pixel_format: t.pixel_format,
    })
}

// ---------------------------------------------------------------------------
// Structural UE 4.27 FSkeletalMeshRenderData Walker & F3D1 Extractor
// ---------------------------------------------------------------------------

#[derive(Debug, Clone)]
pub struct SkelSection {
    pub mat_idx: u16,
    pub base_idx: u32,
    pub num_tris: u32,
}

#[derive(Debug, Clone)]
pub struct SkelLod {
    pub lod_index: usize,
    pub secs: Vec<SkelSection>,
    pub iesz: usize,
    pub icnt: usize,
    pub idx_exp_off: usize,
    pub nv: usize,
    pub pos_exp_off: usize,
    pub num_uv: usize,
    pub full_uv: u32,
    pub hi_tan: u32,
    pub tesz: usize,
    pub tcnt: usize,
    pub tan_exp_off: usize,
    pub uv_exp_off: usize,
}

const PAT_BONES_8: [u8; 16] = [0, 0, 1, 0, 2, 0, 3, 0, 4, 0, 5, 0, 6, 0, 7, 0];

pub fn parse_skeletal_lods(exp: &[u8]) -> Vec<SkelLod> {
    let exp_len = exp.len();
    let mut cur = 0usize;
    while let Some(h) = find_subslice(exp, &PAT_BONES_8, cur) {
        if h < 22 {
            cur = h + 2;
            continue;
        }
        let b_cooked = rd_u32_le(exp, h - 22).unwrap_or(0);
        let num_lods = rd_u32_le(exp, h - 18).unwrap_or(0);
        let sg0 = exp[h - 14];
        let sc0 = exp[h - 13];
        let u1_0 = rd_u32_le(exp, h - 12).unwrap_or(99);
        let u2_0 = rd_u32_le(exp, h - 8).unwrap_or(99);
        let rb_cnt0 = rd_u32_le(exp, h - 4).unwrap_or(0);
        if !(b_cooked == 1
            && (1..=6).contains(&num_lods)
            && sg0 <= 3
            && sc0 <= 7
            && u1_0 <= 1
            && u2_0 <= 2
            && (8..=512).contains(&rb_cnt0))
        {
            cur = h + 2;
            continue;
        }

        let mut pos = h - 14;
        let mut lods = Vec::new();
        let mut ok = true;

        for lod_idx in 0..(num_lods as usize) {
            if pos + 14 > exp_len {
                ok = false;
                break;
            }
            let sc = exp[pos + 1];
            pos += 10; // sg, sc, u1, u2
            let rb_cnt = rd_u32_le(exp, pos).unwrap_or(9999) as usize;
            pos += 4;
            if rb_cnt > 512 || pos + rb_cnt * 2 > exp_len {
                ok = false;
                break;
            }
            pos += rb_cnt * 2;
            if (sc & 0x02) != 0 {
                // Stripped/streamed LOD
                continue;
            }

            if pos + 4 > exp_len {
                ok = false;
                break;
            }
            let num_sec = rd_u32_le(exp, pos).unwrap_or(0) as usize;
            pos += 4;
            if !(1..=64).contains(&num_sec) {
                ok = false;
                break;
            }
            let mut secs = Vec::with_capacity(num_sec);
            for _ in 0..num_sec {
                if pos + 33 > exp_len {
                    ok = false;
                    break;
                }
                pos += 2; // FStripDataFlags
                let mat_idx = rd_u16_le(exp, pos).unwrap_or(0);
                let base_idx = rd_u32_le(exp, pos + 2).unwrap_or(0);
                let num_tris = rd_u32_le(exp, pos + 6).unwrap_or(0);
                pos += 10 + 17; // + mid17
                let bc = rd_u32_le(exp, pos).unwrap_or(9999) as usize;
                pos += 4;
                if bc > 512 || pos + bc * 2 + 34 > exp_len {
                    ok = false;
                    break;
                }
                pos += bc * 2 + 34; // BoneMap + nv(4) + max_infl(4) + tail(26)
                secs.push(SkelSection {
                    mat_idx,
                    base_idx,
                    num_tris,
                });
            }
            if !ok {
                break;
            }

            if pos + 4 > exp_len {
                ok = false;
                break;
            }
            let ac = rd_u32_le(exp, pos).unwrap_or(9999) as usize;
            pos += 4;
            if ac > 512 || pos + ac * 2 + 16 > exp_len {
                ok = false;
                break;
            }
            pos += ac * 2;

            let buf_sz = rd_u32_le(exp, pos).unwrap_or(0) as usize;
            pos += 4;
            let buf_start = pos;
            pos += 3; // FStripDataFlags(2) + DataTypeSize(1)

            if pos + 8 > exp_len {
                ok = false;
                break;
            }
            let iesz = rd_u32_le(exp, pos).unwrap_or(0) as usize;
            let icnt = rd_u32_le(exp, pos + 4).unwrap_or(0) as usize;
            pos += 8;
            let idx_exp_off = pos;
            let idx_bytes = match iesz.checked_mul(icnt) {
                Some(v) => v,
                None => {
                    ok = false;
                    break;
                }
            };
            pos = match pos.checked_add(idx_bytes) {
                Some(v) if v + 16 <= exp_len => v,
                _ => {
                    ok = false;
                    break;
                }
            };

            let p_st = rd_u32_le(exp, pos).unwrap_or(0);
            let p_nv = rd_u32_le(exp, pos + 4).unwrap_or(0) as usize;
            let p_besz = rd_u32_le(exp, pos + 8).unwrap_or(0) as usize;
            let p_bcnt = rd_u32_le(exp, pos + 12).unwrap_or(0) as usize;
            pos += 16;
            let pos_exp_off = pos;
            let pos_bytes = match p_besz.checked_mul(p_bcnt) {
                Some(v) => v,
                None => {
                    ok = false;
                    break;
                }
            };
            pos = match pos.checked_add(pos_bytes) {
                Some(v) if v + 26 <= exp_len => v,
                _ => {
                    ok = false;
                    break;
                }
            };

            pos += 2; // FStripDataFlags for FStaticMeshVertexBuffer
            let num_uv = rd_u32_le(exp, pos).unwrap_or(0) as usize;
            let sm_nv = rd_u32_le(exp, pos + 4).unwrap_or(0) as usize;
            let full_uv = rd_u32_le(exp, pos + 8).unwrap_or(99);
            let hi_tan = rd_u32_le(exp, pos + 12).unwrap_or(99);
            pos += 16;
            let tesz = rd_u32_le(exp, pos).unwrap_or(0) as usize;
            let tcnt = rd_u32_le(exp, pos + 4).unwrap_or(0) as usize;
            pos += 8;
            let tan_exp_off = pos;
            let tan_bytes = match tesz.checked_mul(tcnt) {
                Some(v) => v,
                None => {
                    ok = false;
                    break;
                }
            };
            pos = match pos.checked_add(tan_bytes) {
                Some(v) if v + 8 <= exp_len => v,
                _ => {
                    ok = false;
                    break;
                }
            };

            let uesz = rd_u32_le(exp, pos).unwrap_or(0) as usize;
            let ucnt = rd_u32_le(exp, pos + 4).unwrap_or(0) as usize;
            pos += 8;
            let uv_exp_off = pos;
            let uv_bytes = match uesz.checked_mul(ucnt) {
                Some(v) => v,
                None => {
                    ok = false;
                    break;
                }
            };
            if pos.checked_add(uv_bytes).map_or(true, |v| v > exp_len) {
                ok = false;
                break;
            }

            if !(p_st == 12
                && p_besz == 12
                && p_nv == p_bcnt
                && p_bcnt == sm_nv
                && (1..=65535).contains(&sm_nv)
                && (1..=4).contains(&num_uv)
                && (full_uv == 0 || full_uv == 1)
                && (iesz == 2 || iesz == 4))
            {
                ok = false;
                break;
            }

            lods.push(SkelLod {
                lod_index: lod_idx,
                secs,
                iesz,
                icnt,
                idx_exp_off,
                nv: sm_nv,
                pos_exp_off,
                num_uv,
                full_uv,
                hi_tan,
                tesz,
                tcnt,
                tan_exp_off,
                uv_exp_off,
            });
            pos = buf_start.saturating_add(buf_sz);
        }

        if ok && !lods.is_empty() {
            return lods;
        }
        cur = h + 2;
    }
    Vec::new()
}

fn find_lod1_material_map(names: &[String], exp: &[u8]) -> Option<Vec<i32>> {
    let lmm_idx = names.iter().position(|n| n == "LODMaterialMap")? as u32;
    let mut pat = [0u8; 8];
    pat[0..4].copy_from_slice(&lmm_idx.to_le_bytes());
    let h0 = find_subslice(exp, &pat, 0)?;
    let h1 = find_subslice(exp, &pat, h0 + 4)?;
    let cnt = rd_u32_le(exp, h1 + 33).ok()? as usize;
    if cnt == 0 || cnt > 16 {
        return None;
    }
    let mut vals = Vec::with_capacity(cnt);
    for i in 0..cnt {
        vals.push(rd_i32_le(exp, h1 + 37 + i * 4).ok()?);
    }
    Some(vals)
}

pub struct F3D1MeshResult {
    pub lod_used: usize,
    pub vertex_count: usize,
    pub face_triangle_count: usize,
    pub hair_triangle_count: usize,
    pub eyelash_triangle_count: usize,
    pub has_hair_mesh: bool,
    pub lod1_hair_bug: bool,
    pub bounds_center: [f64; 3],
    pub bounds_radius: f64,
    pub flags: u32,
    pub raw_blob: Vec<u8>,
}

/// Extract normalized OpenGL ES 2.0 right-handed F3D1 binary mesh from `SK_*_Face.uasset`.
pub fn extract_skeletal_mesh_f3d1(
    sk_uasset_bytes: &[u8],
    atlas_2048_bug: bool,
) -> Result<F3D1MeshResult, String> {
    let pkg = parse_zen_uasset(sk_uasset_bytes)?;
    let sk_exp = pkg
        .exports
        .iter()
        .find(|e| e.name.starts_with("SK_"))
        .ok_or_else(|| "No SK_ SkeletalMesh export found in .uasset".to_string())?;
    let exp = sk_exp.data;
    let lods = parse_skeletal_lods(exp);
    let lod = lods
        .first()
        .ok_or_else(|| format!("No inline LOD found in {}", sk_exp.name))?;

    let nv = lod.nv;
    let icnt = lod.icnt;
    if !(1..=65535).contains(&nv) {
        return Err(format!("Vertex count out of uint16 F3D1 range: {}", nv));
    }

    // 1. Positions (<fff, UE4 space -> bounds in f64 for exact Python parity)
    let pos_bytes = exp
        .get(lod.pos_exp_off..lod.pos_exp_off + nv * 12)
        .ok_or_else(|| "Truncated PositionVertexBuffer".to_string())?;
    let mut pos_xyz = Vec::with_capacity(nv * 3);
    let mut min_x = f64::INFINITY;
    let mut max_x = f64::NEG_INFINITY;
    let mut min_y = f64::INFINITY;
    let mut max_y = f64::NEG_INFINITY;
    let mut min_z = f64::INFINITY;
    let mut max_z = f64::NEG_INFINITY;

    for i in 0..nv {
        let px = rd_f32_le(pos_bytes, i * 12)? as f64;
        let py = rd_f32_le(pos_bytes, i * 12 + 4)? as f64;
        let pz = rd_f32_le(pos_bytes, i * 12 + 8)? as f64;
        if !px.is_finite() || !py.is_finite() || !pz.is_finite() {
            return Err("Non-finite vertex position in SkeletalMesh".to_string());
        }
        if px < min_x { min_x = px; }
        if px > max_x { max_x = px; }
        if py < min_y { min_y = py; }
        if py > max_y { max_y = py; }
        if pz < min_z { min_z = pz; }
        if pz > max_z { max_z = pz; }
        pos_xyz.push(px);
        pos_xyz.push(py);
        pos_xyz.push(pz);
    }
    let max_abs = min_x
        .abs()
        .max(max_x.abs())
        .max(min_y.abs())
        .max(max_y.abs())
        .max(min_z.abs())
        .max(max_z.abs());
    if !(max_abs < 1e6) {
        return Err("Out-of-range vertex positions in SkeletalMesh".to_string());
    }

    let cx = 0.5 * (min_x + max_x);
    let cy = 0.5 * (min_y + max_y);
    let cz = 0.5 * (min_z + max_z);

    let mut max_r2 = 0.0f64;
    for i in 0..nv {
        let dx = pos_xyz[i * 3] - cx;
        let dy = pos_xyz[i * 3 + 1] - cy;
        let dz = pos_xyz[i * 3 + 2] - cz;
        let r2 = dx * dx + dy * dy + dz * dz;
        if r2 > max_r2 {
            max_r2 = r2;
        }
    }
    let radius = if max_r2 > 1e-12 { max_r2.sqrt() } else { 1.0 };
    let inv_r = 1.0 / radius;

    // 2. Indices split by mat_idx (0=Face, 1=Hair, 2=Eyelash), verbatim uint16 LE
    let idx_bytes = exp
        .get(lod.idx_exp_off..lod.idx_exp_off + icnt * lod.iesz)
        .ok_or_else(|| "Truncated IndexBuffer".to_string())?;
    let mut face_idx: Vec<u16> = Vec::new();
    let mut hair_idx: Vec<u16> = Vec::new();
    let mut eyelash_idx: Vec<u16> = Vec::new();

    for sec in &lod.secs {
        if sec.num_tris == 0 {
            continue;
        }
        let base_idx = sec.base_idx as usize;
        let count = (sec.num_tris as usize)
            .checked_mul(3)
            .ok_or_else(|| "Section triangle count overflow".to_string())?;
        let end_idx = base_idx
            .checked_add(count)
            .ok_or_else(|| "Section end_idx overflow".to_string())?;
        if end_idx > icnt {
            return Err(format!(
                "Section index range [{}..{}] exceeds icnt={}",
                base_idx, end_idx, icnt
            ));
        }
        let dst = match sec.mat_idx {
            0 => &mut face_idx,
            1 => &mut hair_idx,
            2 => &mut eyelash_idx,
            _ => continue,
        };
        dst.reserve(count);
        if lod.iesz == 2 {
            for k in base_idx..end_idx {
                let idx = u16::from_le_bytes([idx_bytes[k * 2], idx_bytes[k * 2 + 1]]);
                if (idx as usize) >= nv {
                    return Err(format!("Section index {} >= vcount {}", idx, nv));
                }
                dst.push(idx);
            }
        } else {
            for k in base_idx..end_idx {
                let idx = rd_u32_le(idx_bytes, k * 4)?;
                if (idx as usize) >= nv {
                    return Err(format!("Section index {} >= vcount {}", idx, nv));
                }
                dst.push(idx as u16);
            }
        }
    }

    let face_icount = face_idx.len();
    let hair_icount = hair_idx.len();
    let eyelash_icount = eyelash_idx.len();
    if face_icount == 0 && hair_icount == 0 {
        return Err("SkeletalMesh has no Face or Hair triangles".to_string());
    }

    // 3. Interleaved UV0 (no V-flip)
    let uv_elem_bytes = if lod.full_uv == 0 { 4 } else { 8 };
    let uv_stride_bytes = lod.num_uv * uv_elem_bytes;
    let uv_bytes = exp
        .get(lod.uv_exp_off..lod.uv_exp_off + nv * uv_stride_bytes)
        .ok_or_else(|| "Truncated UV buffer".to_string())?;

    // 4. Normals: cooked UE 4.27 SNORM8 TangentZ (<4xbbb1x), fallback smooth geometric normals
    let used_cooked_normals = lod.hi_tan == 0
        && lod.tesz == 8
        && lod.tcnt == nv
        && lod.tan_exp_off + nv * 8 <= exp.len();

    let total_bytes = 32 + nv * 32 + (face_icount + hair_icount + eyelash_icount) * 2;
    let mut raw_blob = Vec::with_capacity(total_bytes);

    let mut flags: u32 = 0;
    if used_cooked_normals {
        flags |= F3D1_FLAG_COOKED_NORMALS;
    }
    if lod.lod_index == 1 {
        flags |= F3D1_FLAG_LOD1;
    }
    if atlas_2048_bug {
        flags |= F3D1_FLAG_ATLAS_2048_BUG;
    }

    // 32-byte header
    raw_blob.extend_from_slice(F3D1_MAGIC);
    raw_blob.extend_from_slice(&F3D1_VERSION.to_le_bytes());
    raw_blob.extend_from_slice(&(nv as u32).to_le_bytes());
    raw_blob.extend_from_slice(&(face_icount as u32).to_le_bytes());
    raw_blob.extend_from_slice(&(hair_icount as u32).to_le_bytes());
    raw_blob.extend_from_slice(&(eyelash_icount as u32).to_le_bytes());
    raw_blob.extend_from_slice(&flags.to_le_bytes());
    raw_blob.extend_from_slice(&0u32.to_le_bytes());

    if used_cooked_normals {
        let tan_bytes = &exp[lod.tan_exp_off..lod.tan_exp_off + nv * 8];
        for i in 0..nv {
            let p3 = i * 3;
            let gl_x = ((pos_xyz[p3] - cx) * inv_r) as f32;
            let gl_y = ((pos_xyz[p3 + 2] - cz) * inv_r) as f32;
            let gl_z = ((pos_xyz[p3 + 1] - cy) * inv_r) as f32;

            let tnx = (tan_bytes[i * 8 + 4] as i8) as f64;
            let tny = (tan_bytes[i * 8 + 5] as i8) as f64;
            let tnz = (tan_bytes[i * 8 + 6] as i8) as f64;
            let nlen = (tnx * tnx + tny * tny + tnz * tnz).sqrt();
            let (gl_nx, gl_ny, gl_nz) = if nlen > 1e-4 {
                let inv_n = 1.0 / nlen;
                ((tnx * inv_n) as f32, (tnz * inv_n) as f32, (tny * inv_n) as f32)
            } else {
                (0.0f32, 0.0f32, 1.0f32)
            };

            let uo = i * uv_stride_bytes;
            let (mut u, mut v) = if lod.full_uv == 0 {
                (
                    f16_to_f32(u16::from_le_bytes([uv_bytes[uo], uv_bytes[uo + 1]])),
                    f16_to_f32(u16::from_le_bytes([uv_bytes[uo + 2], uv_bytes[uo + 3]])),
                )
            } else {
                (rd_f32_le(uv_bytes, uo)?, rd_f32_le(uv_bytes, uo + 4)?)
            };
            if !u.is_finite() { u = 0.0; }
            if !v.is_finite() { v = 0.0; }

            raw_blob.extend_from_slice(&gl_x.to_le_bytes());
            raw_blob.extend_from_slice(&gl_y.to_le_bytes());
            raw_blob.extend_from_slice(&gl_z.to_le_bytes());
            raw_blob.extend_from_slice(&gl_nx.to_le_bytes());
            raw_blob.extend_from_slice(&gl_ny.to_le_bytes());
            raw_blob.extend_from_slice(&gl_nz.to_le_bytes());
            raw_blob.extend_from_slice(&u.to_le_bytes());
            raw_blob.extend_from_slice(&v.to_le_bytes());
        }
    } else {
        let mut gx = Vec::with_capacity(nv);
        let mut gy = Vec::with_capacity(nv);
        let mut gz = Vec::with_capacity(nv);
        for i in 0..nv {
            gx.push((pos_xyz[i * 3] - cx) * inv_r);
            gy.push((pos_xyz[i * 3 + 2] - cz) * inv_r);
            gz.push((pos_xyz[i * 3 + 1] - cy) * inv_r);
        }
        let mut acc_x = vec![0.0f64; nv];
        let mut acc_y = vec![0.0f64; nv];
        let mut acc_z = vec![0.0f64; nv];
        for sub in [&face_idx, &hair_idx, &eyelash_idx] {
            for tri in sub.chunks_exact(3) {
                let i0 = tri[0] as usize;
                let i1 = tri[1] as usize;
                let i2 = tri[2] as usize;
                let e1x = gx[i1] - gx[i0];
                let e1y = gy[i1] - gy[i0];
                let e1z = gz[i1] - gz[i0];
                let e2x = gx[i2] - gx[i0];
                let e2y = gy[i2] - gy[i0];
                let e2z = gz[i2] - gz[i0];
                let fnx = e1y * e2z - e1z * e2y;
                let fny = e1z * e2x - e1x * e2z;
                let fnz = e1x * e2y - e1y * e2x;
                acc_x[i0] += fnx; acc_y[i0] += fny; acc_z[i0] += fnz;
                acc_x[i1] += fnx; acc_y[i1] += fny; acc_z[i1] += fnz;
                acc_x[i2] += fnx; acc_y[i2] += fny; acc_z[i2] += fnz;
            }
        }
        for i in 0..nv {
            let nlen = (acc_x[i] * acc_x[i] + acc_y[i] * acc_y[i] + acc_z[i] * acc_z[i]).sqrt();
            let (gl_nx, gl_ny, gl_nz) = if nlen > 1e-12 {
                let inv_n = 1.0 / nlen;
                (
                    (acc_x[i] * inv_n) as f32,
                    (acc_y[i] * inv_n) as f32,
                    (acc_z[i] * inv_n) as f32,
                )
            } else {
                (0.0f32, 0.0f32, 1.0f32)
            };
            let uo = i * uv_stride_bytes;
            let (mut u, mut v) = if lod.full_uv == 0 {
                (
                    f16_to_f32(u16::from_le_bytes([uv_bytes[uo], uv_bytes[uo + 1]])),
                    f16_to_f32(u16::from_le_bytes([uv_bytes[uo + 2], uv_bytes[uo + 3]])),
                )
            } else {
                (rd_f32_le(uv_bytes, uo)?, rd_f32_le(uv_bytes, uo + 4)?)
            };
            if !u.is_finite() { u = 0.0; }
            if !v.is_finite() { v = 0.0; }

            raw_blob.extend_from_slice(&(gx[i] as f32).to_le_bytes());
            raw_blob.extend_from_slice(&(gy[i] as f32).to_le_bytes());
            raw_blob.extend_from_slice(&(gz[i] as f32).to_le_bytes());
            raw_blob.extend_from_slice(&gl_nx.to_le_bytes());
            raw_blob.extend_from_slice(&gl_ny.to_le_bytes());
            raw_blob.extend_from_slice(&gl_nz.to_le_bytes());
            raw_blob.extend_from_slice(&u.to_le_bytes());
            raw_blob.extend_from_slice(&v.to_le_bytes());
        }
    }

    for &idx in &face_idx {
        raw_blob.extend_from_slice(&idx.to_le_bytes());
    }
    for &idx in &hair_idx {
        raw_blob.extend_from_slice(&idx.to_le_bytes());
    }
    for &idx in &eyelash_idx {
        raw_blob.extend_from_slice(&idx.to_le_bytes());
    }

    debug_assert_eq!(raw_blob.len(), total_bytes);

    let lmm = find_lod1_material_map(&pkg.names, exp);
    let lod1_hair_bug = hair_icount > 0
        && lmm
            .as_ref()
            .map_or(false, |v| v.len() >= 2 && v[0] == 3 && v[1] == 3);

    Ok(F3D1MeshResult {
        lod_used: lod.lod_index,
        vertex_count: nv,
        face_triangle_count: face_icount / 3,
        hair_triangle_count: hair_icount / 3,
        eyelash_triangle_count: eyelash_icount / 3,
        has_hair_mesh: hair_icount > 0,
        lod1_hair_bug,
        bounds_center: [
            (cx * 10000.0).round() / 10000.0,
            (cy * 10000.0).round() / 10000.0,
            (cz * 10000.0).round() / 10000.0,
        ],
        bounds_radius: (radius * 10000.0).round() / 10000.0,
        flags,
        raw_blob,
    })
}

pub fn validate_face_key_strict(face_key: &str) -> Result<String, String> {
    let fk = face_key.trim();
    if fk.is_empty()
        || fk.len() > 22
        || !fk
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b == b'_')
    {
        return Err(format!(
            "Invalid face_key {:?}: must be 1..22 ASCII [A-Za-z0-9_] characters.",
            face_key
        ));
    }
    Ok(fk.to_string())
}

/// Lightweight header-only Texture2D dimension check (reads only leading block, no mip decode).
pub fn parse_tex2d_header_dims(data: &[u8]) -> Option<(u32, u32, i32)> {
    if data.len() < 64 {
        return None;
    }
    let cooked_hdr_sz = rd_u32_le(data, 20).ok()? as u64;
    let exp_off = rd_i32_le(data, 44).ok()? as usize;
    let gd_off = rd_i32_le(data, 52).ok()? as usize;
    let gd_sz = rd_i32_le(data, 56).ok()? as usize;
    let data_start = gd_off.checked_add(gd_sz)?;
    let cso = rd_u64_le(data, exp_off).ok()?;
    let foff = data_start + (cso.checked_sub(cooked_hdr_sz)? as usize);
    let exp = data.get(foff..)?;
    const TAG_RGB: &[u8] = b"\x0c\x00\x00\x00PF_ETC2_RGB\x00";
    const TAG_RGBA: &[u8] = b"\x0d\x00\x00\x00PF_ETC2_RGBA\x00";
    let (p_fmt, tag_len) = if let Some(idx) = find_subslice(exp, TAG_RGB, 0) {
        (idx, TAG_RGB.len())
    } else if let Some(idx) = find_subslice(exp, TAG_RGBA, 0) {
        (idx, TAG_RGBA.len())
    } else {
        return None;
    };
    if p_fmt < 12 {
        return None;
    }
    let sx = rd_u32_le(exp, p_fmt - 12).ok()?;
    let sy = rd_u32_le(exp, p_fmt - 8).ok()?;
    let num_mips = rd_i32_le(exp, p_fmt + tag_len + 4).ok()?;
    Some((sx, sy, num_mips))
}

/// Fast single-call F3D1 byte extractor (used by `nativeExtractFace3D`).
/// `quality_mode`: `0` = raw uncompressed `F3D1` bytes, `1` = RFC-1950 zlib-compressed `F3D1` bytes.
pub fn extract_face_f3d1_bytes(
    utoc_path: &Path,
    ucas_path: &Path,
    face_key: &str,
    quality_mode: i32,
) -> Result<Vec<u8>, String> {
    let fk = validate_face_key_strict(face_key)?;
    let (container, _hit) = get_cached_container(utoc_path, ucas_path)?;

    let sk_path = format!("{}/SK_{}_Face.uasset", REALFACE_PREFIX, fk);
    let sk_raw = match container.read_chunk(&sk_path) {
        Ok(b) => b,
        Err(_) => container.read_chunk(&format!("SK_{}_Face.uasset", fk))?,
    };

    // Detect 2048x2048 atlas bug from ONLY the first 4 KiB (1 block max) of Face_D header!
    let face_d_path = format!("{}/T_{}_Face_D.uasset", REALFACE_PREFIX, fk);
    let atlas_2048_bug = container
        .read_chunk_prefix(&face_d_path, 4096)
        .ok()
        .and_then(|b| parse_tex2d_header_dims(&b))
        .map_or(false, |(sx, sy, nm)| sx == 2048 && sy == 2048 && nm == 12);

    let mesh = extract_skeletal_mesh_f3d1(&sk_raw, atlas_2048_bug)?;
    if quality_mode == 1 {
        Ok(zlib_compress_fast(&mesh.raw_blob))
    } else {
        Ok(mesh.raw_blob)
    }
}

pub struct FullPreview3DResult {
    pub json: JsonValue,
    pub mesh: F3D1MeshResult,
    pub face_tex: Option<DecodedTexture>,
    pub hair_tex: Option<DecodedTexture>,
    pub cache_hit: bool,
    pub open_ms: f64,
    pub mesh_ms: f64,
    pub face_tex_ms: f64,
    pub hair_tex_ms: f64,
    pub png_encode_ms: f64,
    pub total_ms: f64,
}

/// Complete `PREVIEW_3D_CONTRACT.md` extractor: F3D1 (zlib+b64) + decoded Face/Hair ETC2->PNG (b64) + JSON.
pub fn extract_face_preview_3d_full(
    utoc_path: &Path,
    ucas_path: &Path,
    face_key: &str,
    max_tex_dim: u32,
    include_hair: bool,
    encode_pngs: bool,
) -> Result<FullPreview3DResult, String> {
    let t_total = Instant::now();
    let fk = validate_face_key_strict(face_key)?;
    let max_dim = max_tex_dim.clamp(64, 512);

    let t_open = Instant::now();
    let (container, cache_hit) = get_cached_container(utoc_path, ucas_path)?;
    let open_ms = t_open.elapsed().as_secs_f64() * 1000.0;

    let stem = utoc_path
        .file_stem()
        .and_then(|s| s.to_str())
        .unwrap_or("pc3700_mobile_and")
        .to_string();

    let sk_path = format!("{}/SK_{}_Face.uasset", REALFACE_PREFIX, fk);
    let face_d_path = format!("{}/T_{}_Face_D.uasset", REALFACE_PREFIX, fk);
    let hair_d_path = format!("{}/T_{}_Hair_D.uasset", REALFACE_PREFIX, fk);

    let mut atlas_2048_bug = false;
    let mut face_tex: Option<DecodedTexture> = None;
    let mut hair_tex: Option<DecodedTexture> = None;
    let mut face_png_b64: Option<String> = None;
    let mut hair_png_b64: Option<String> = None;
    let mut texture_container: Option<String> = None;
    let mut png_encode_ms = 0.0f64;

    let t_ft = Instant::now();
    if let Ok(uasset_f) = container.read_chunk(&face_d_path) {
        if let Ok(dt) = decode_tex2d_mip(&uasset_f, max_dim, None) {
            if dt.full_width == 2048 && dt.full_height == 2048 && dt.num_mips == 12 {
                atlas_2048_bug = true;
            }
            if encode_pngs {
                let tp = Instant::now();
                if let Ok(png) = encode_png(&dt.pixels, dt.width, dt.height, dt.channels) {
                    face_png_b64 = Some(base64_encode(&png));
                }
                png_encode_ms += tp.elapsed().as_secs_f64() * 1000.0;
            }
            texture_container = Some(stem.clone());
            face_tex = Some(dt);
        }
    }
    let face_tex_ms = t_ft.elapsed().as_secs_f64() * 1000.0 - png_encode_ms;

    let mut hair_png_ms = 0.0f64;
    let t_ht = Instant::now();
    if include_hair {
        if let Ok(uasset_h) = container.read_chunk(&hair_d_path) {
            if let Ok(dt) = decode_tex2d_mip(&uasset_h, max_dim, None) {
                if encode_pngs {
                    let tp = Instant::now();
                    if let Ok(png) = encode_png(&dt.pixels, dt.width, dt.height, dt.channels) {
                        hair_png_b64 = Some(base64_encode(&png));
                    }
                    hair_png_ms = tp.elapsed().as_secs_f64() * 1000.0;
                    png_encode_ms += hair_png_ms;
                }
                if texture_container.is_none() {
                    texture_container = Some(stem.clone());
                }
                hair_tex = Some(dt);
            }
        }
    }
    let hair_tex_ms = t_ht.elapsed().as_secs_f64() * 1000.0 - hair_png_ms;

    let t_mesh = Instant::now();
    let sk_raw = match container.read_chunk(&sk_path) {
        Ok(b) => b,
        Err(_) => container.read_chunk(&format!("SK_{}_Face.uasset", fk))?,
    };
    let mesh = extract_skeletal_mesh_f3d1(&sk_raw, atlas_2048_bug)?;
    let mesh_zlib = zlib_compress_fast(&mesh.raw_blob);
    let mesh_zlib_b64 = base64_encode(&mesh_zlib);
    let mesh_ms = t_mesh.elapsed().as_secs_f64() * 1000.0;

    let has_face_texture = face_tex.is_some();
    let has_hair_texture = hair_tex.is_some();
    let health_status = if !has_face_texture {
        "mesh_only"
    } else if atlas_2048_bug || mesh.lod1_hair_bug {
        "needs_autofix"
    } else {
        "ok"
    };

    let (lg_mode, uv_scale) = if atlas_2048_bug {
        ("broken_2048_atlas", [2.0, 2.0])
    } else if has_face_texture {
        ("standard_1024", [1.0, 1.0])
    } else {
        ("mesh_only", [1.0, 1.0])
    };

    let total_ms = t_total.elapsed().as_secs_f64() * 1000.0;
    let total_ms_r = (total_ms * 10.0).round() / 10.0;

    let json = JsonValue::Object(vec![
        ("ok".into(), JsonValue::Bool(true)),
        ("face_key".into(), JsonValue::Str(fk)),
        ("source_container".into(), JsonValue::Str(stem)),
        (
            "texture_container".into(),
            texture_container.map_or(JsonValue::Null, JsonValue::Str),
        ),
        ("lod_used".into(), JsonValue::Uint(mesh.lod_used as u64)),
        (
            "vertex_count".into(),
            JsonValue::Uint(mesh.vertex_count as u64),
        ),
        (
            "face_triangle_count".into(),
            JsonValue::Uint(mesh.face_triangle_count as u64),
        ),
        (
            "hair_triangle_count".into(),
            JsonValue::Uint(mesh.hair_triangle_count as u64),
        ),
        (
            "eyelash_triangle_count".into(),
            JsonValue::Uint(mesh.eyelash_triangle_count as u64),
        ),
        (
            "has_face_texture".into(),
            JsonValue::Bool(has_face_texture),
        ),
        (
            "has_hair_texture".into(),
            JsonValue::Bool(has_hair_texture),
        ),
        ("has_hair_mesh".into(), JsonValue::Bool(mesh.has_hair_mesh)),
        (
            "health_status".into(),
            JsonValue::Str(health_status.to_string()),
        ),
        ("atlas_2048_bug".into(), JsonValue::Bool(atlas_2048_bug)),
        ("lod1_hair_bug".into(), JsonValue::Bool(mesh.lod1_hair_bug)),
        (
            "bounds".into(),
            JsonValue::Object(vec![
                (
                    "center".into(),
                    JsonValue::Array(vec![
                        JsonValue::Float(mesh.bounds_center[0]),
                        JsonValue::Float(mesh.bounds_center[1]),
                        JsonValue::Float(mesh.bounds_center[2]),
                    ]),
                ),
                ("radius".into(), JsonValue::Float(mesh.bounds_radius)),
            ]),
        ),
        (
            "lowgfx_uv_mode".into(),
            JsonValue::Object(vec![
                ("mode".into(), JsonValue::Str(lg_mode.to_string())),
                ("hide_hair".into(), JsonValue::Bool(true)),
                ("hide_eyelash".into(), JsonValue::Bool(true)),
                (
                    "uv_scale".into(),
                    JsonValue::Array(vec![
                        JsonValue::Float(uv_scale[0]),
                        JsonValue::Float(uv_scale[1]),
                    ]),
                ),
                (
                    "uv_offset".into(),
                    JsonValue::Array(vec![JsonValue::Float(0.0), JsonValue::Float(0.0)]),
                ),
            ]),
        ),
        ("mesh_zlib_b64".into(), JsonValue::Str(mesh_zlib_b64)),
        (
            "face_png_b64".into(),
            face_png_b64.map_or(JsonValue::Null, JsonValue::Str),
        ),
        (
            "hair_png_b64".into(),
            hair_png_b64.map_or(JsonValue::Null, JsonValue::Str),
        ),
        (
            "face_tex_size".into(),
            face_tex.as_ref().map_or(JsonValue::Null, |t| {
                JsonValue::Array(vec![
                    JsonValue::Uint(t.width as u64),
                    JsonValue::Uint(t.height as u64),
                ])
            }),
        ),
        (
            "hair_tex_size".into(),
            hair_tex.as_ref().map_or(JsonValue::Null, |t| {
                JsonValue::Array(vec![
                    JsonValue::Uint(t.width as u64),
                    JsonValue::Uint(t.height as u64),
                ])
            }),
        ),
        ("elapsed_ms".into(), JsonValue::Float(total_ms_r)),
    ]);

    Ok(FullPreview3DResult {
        json,
        mesh,
        face_tex,
        hair_tex,
        cache_hit,
        open_ms,
        mesh_ms,
        face_tex_ms,
        hair_tex_ms,
        png_encode_ms,
        total_ms,
    })
}

pub fn benchmark_face_3d_json(utoc_path: &Path, ucas_path: &Path, face_key: &str) -> String {
    match extract_face_preview_3d_full(utoc_path, ucas_path, face_key, 512, true, true) {
        Ok(res) => JsonValue::Object(vec![
            ("ok".into(), JsonValue::Bool(true)),
            ("face_key".into(), JsonValue::Str(face_key.to_string())),
            ("cache_hit".into(), JsonValue::Bool(res.cache_hit)),
            ("lod_used".into(), JsonValue::Uint(res.mesh.lod_used as u64)),
            (
                "vertex_count".into(),
                JsonValue::Uint(res.mesh.vertex_count as u64),
            ),
            (
                "face_triangles".into(),
                JsonValue::Uint(res.mesh.face_triangle_count as u64),
            ),
            (
                "hair_triangles".into(),
                JsonValue::Uint(res.mesh.hair_triangle_count as u64),
            ),
            (
                "raw_f3d1_bytes".into(),
                JsonValue::Uint(res.mesh.raw_blob.len() as u64),
            ),
            (
                "has_face_texture".into(),
                JsonValue::Bool(res.face_tex.is_some()),
            ),
            (
                "has_hair_texture".into(),
                JsonValue::Bool(res.hair_tex.is_some()),
            ),
            (
                "open_ms".into(),
                JsonValue::Float((res.open_ms * 100.0).round() / 100.0),
            ),
            (
                "mesh_ms".into(),
                JsonValue::Float((res.mesh_ms * 100.0).round() / 100.0),
            ),
            (
                "face_tex_ms".into(),
                JsonValue::Float((res.face_tex_ms * 100.0).round() / 100.0),
            ),
            (
                "hair_tex_ms".into(),
                JsonValue::Float((res.hair_tex_ms * 100.0).round() / 100.0),
            ),
            (
                "png_encode_ms".into(),
                JsonValue::Float((res.png_encode_ms * 100.0).round() / 100.0),
            ),
            (
                "total_ms".into(),
                JsonValue::Float((res.total_ms * 100.0).round() / 100.0),
            ),
        ])
        .to_json_string(),
        Err(e) => JsonValue::Object(vec![
            ("ok".into(), JsonValue::Bool(false)),
            ("error".into(), JsonValue::Str(e)),
        ])
        .to_json_string(),
    }
}
