//! Pure-Rust AES-256-ECB UE4 IoStore v2 player portrait extractor (`editor_portraits.pyc`).
//!
//! Provenance (100% verified against `decrypted_modules/editor_portraits.pyc`):
//! - `_RESOURCE_KEY`: `4552d45005dfe94964893f4925ec747d3d591401e060ed8b3d58be5721c81295` (AES-256-ECB)
//! - Container layout: UE4 IoStore v2, 144-byte header, 64 KiB compression blocks,
//!   directory index encrypted with AES-256-ECB when `(flags & 0x02) != 0`,
//!   compressed blocks padded to 16-byte AES boundary and decrypted with AES-256-ECB before zlib inflate.
//! - Inline texture formats: `PF_B8G8R8A8`, `PF_R8G8B8A8`, `PF_ETC2_RGBA`, `PF_ETC2_RGB`.

use std::collections::{BTreeMap, HashMap, HashSet};
use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::UNIX_EPOCH;

use hayo_crypto::aes::Aes256;
use hayo_native::zlib_codec::{encode_png, zlib_decompress_exact_into};

use crate::cpk_utf::read_cpk_aliases;
use crate::etc2::decode_etc2_to_rgba;

pub const PORTRAIT_KEY_PROVENANCE: &str = "decrypted_modules/editor_portraits.pyc::_RESOURCE_KEY";

pub const PORTRAIT_AES_KEY: [u8; 32] = [
    0x45, 0x52, 0xd4, 0x50, 0x05, 0xdf, 0xe9, 0x49,
    0x64, 0x89, 0x3f, 0x49, 0x25, 0xec, 0x74, 0x7d,
    0x3d, 0x59, 0x14, 0x01, 0xe0, 0x60, 0xed, 0x8b,
    0x3d, 0x58, 0xbe, 0x57, 0x21, 0xc8, 0x12, 0x95,
];

const TOC_MAGIC: &[u8; 16] = b"-==--==--==--==-";
const TOC_HEADER_SIZE: usize = 144;
const NONE_INDEX: u32 = 0xFFFF_FFFF;
const MAX_METADATA_SIZE: usize = 64 * 1024 * 1024;
const MAX_CHUNK_SIZE: usize = 8 * 1024 * 1024;

#[inline]
fn rd_u32_le(b: &[u8], off: usize) -> Result<u32, String> {
    let s = b.get(off..off + 4).ok_or_else(|| format!("EOF reading u32 LE at {}", off))?;
    Ok(u32::from_le_bytes([s[0], s[1], s[2], s[3]]))
}

#[inline]
fn rd_u40_be(b: &[u8], off: usize) -> Result<u64, String> {
    let s = b.get(off..off + 5).ok_or_else(|| format!("EOF reading u40 BE at {}", off))?;
    Ok(((s[0] as u64) << 32)
        | ((s[1] as u64) << 24)
        | ((s[2] as u64) << 16)
        | ((s[3] as u64) << 8)
        | (s[4] as u64))
}

#[inline]
fn rd_u40_le(b: &[u8], off: usize) -> Result<u64, String> {
    let s = b.get(off..off + 5).ok_or_else(|| format!("EOF reading u40 LE at {}", off))?;
    Ok((s[0] as u64)
        | ((s[1] as u64) << 8)
        | ((s[2] as u64) << 16)
        | ((s[3] as u64) << 24)
        | ((s[4] as u64) << 32))
}

#[inline]
fn rd_u24_le(b: &[u8], off: usize) -> Result<u32, String> {
    let s = b.get(off..off + 3).ok_or_else(|| format!("EOF reading u24 LE at {}", off))?;
    Ok((s[0] as u32) | ((s[1] as u32) << 8) | ((s[2] as u32) << 16))
}

fn find_subslice(haystack: &[u8], needle: &[u8], start: usize) -> Option<usize> {
    if needle.is_empty() || start + needle.len() > haystack.len() {
        return None;
    }
    let first = needle[0];
    let last = haystack.len() - needle.len();
    let mut i = start;
    while i <= last {
        if haystack[i] == first && &haystack[i..i + needle.len()] == needle {
            return Some(i);
        }
        i += 1;
    }
    None
}

/// Match `^[0-9]{1,18}(?:_|f)?\.uasset$` (used for `@unlinked/` portraits).
fn is_unlinked_portrait_filename(name: &str) -> bool {
    let stem = match name.strip_suffix(".uasset") {
        Some(s) => s,
        None => return false,
    };
    let digits = if let Some(s) = stem.strip_suffix('_') {
        s
    } else if let Some(s) = stem.strip_suffix('f') {
        s
    } else {
        stem
    };
    !digits.is_empty() && digits.len() <= 18 && digits.bytes().all(|b| b.is_ascii_digit())
}

/// Match `^[0-9]{1,18}$`.
pub fn is_numeric_identity(s: &str) -> bool {
    !s.is_empty() && s.len() <= 18 && s.bytes().all(|b| b.is_ascii_digit())
}

fn parse_portrait_directory(raw: &[u8]) -> Result<BTreeMap<String, usize>, String> {
    let mut pos = 0usize;

    let read_u32 = |pos: &mut usize| -> Result<u32, String> {
        let v = rd_u32_le(raw, *pos)?;
        *pos += 4;
        Ok(v)
    };

    let read_str = |pos: &mut usize| -> Result<String, String> {
        let n = rd_u32_le(raw, *pos)? as usize;
        *pos += 4;
        if n == 0 || n > raw.len().saturating_sub(*pos) {
            return Err("Invalid directory string".to_string());
        }
        if raw[*pos + n - 1] != 0 {
            return Err("Invalid directory string (missing NUL)".to_string());
        }
        let s = std::str::from_utf8(&raw[*pos..*pos + n - 1])
            .map_err(|_| "Invalid UTF-8 directory string".to_string())?
            .to_string();
        *pos += n;
        Ok(s)
    };

    // Mount point string
    let _mount = read_str(&mut pos)?;

    // Directory entries: 4 x u32 (name, first_child, next_sibling, first_file)
    let dir_count = read_u32(&mut pos)? as usize;
    if dir_count > raw.len().saturating_sub(pos) / 16 {
        return Err("Invalid directory count".to_string());
    }
    let mut dirs: Vec<[u32; 4]> = Vec::with_capacity(dir_count);
    for _ in 0..dir_count {
        dirs.push([
            read_u32(&mut pos)?,
            read_u32(&mut pos)?,
            read_u32(&mut pos)?,
            read_u32(&mut pos)?,
        ]);
    }

    // File entries: 3 x u32 (name, next_file, chunk_index)
    let file_count = read_u32(&mut pos)? as usize;
    if file_count > raw.len().saturating_sub(pos) / 12 {
        return Err("Invalid directory file count".to_string());
    }
    let mut files: Vec<[u32; 3]> = Vec::with_capacity(file_count);
    for _ in 0..file_count {
        files.push([
            read_u32(&mut pos)?,
            read_u32(&mut pos)?,
            read_u32(&mut pos)?,
        ]);
    }

    // String table
    let str_count = read_u32(&mut pos)? as usize;
    if str_count > raw.len().saturating_sub(pos) {
        return Err("Invalid string count".to_string());
    }
    let mut strings: Vec<String> = Vec::with_capacity(str_count);
    for _ in 0..str_count {
        strings.push(read_str(&mut pos)?);
    }

    if raw.len().saturating_sub(pos) > 15 {
        return Err("Trailing directory bytes".to_string());
    }

    let mut entries: BTreeMap<String, usize> = BTreeMap::new();
    if !dirs.is_empty() {
        let mut stack: Vec<(usize, String)> = vec![(0, String::new())];
        let mut seen: HashSet<usize> = HashSet::new();
        while let Some((idx, parent)) = stack.pop() {
            if seen.contains(&idx) || idx >= dirs.len() {
                return Err("Invalid directory link".to_string());
            }
            seen.insert(idx);
            let [name_idx, child, sibling, mut first] = dirs[idx];
            let path = if name_idx != NONE_INDEX {
                let seg = strings
                    .get(name_idx as usize)
                    .ok_or_else(|| "Invalid directory string index".to_string())?;
                format!("{}{}/", parent, seg)
            } else {
                parent.clone()
            };
            if sibling != NONE_INDEX {
                stack.push((sibling as usize, parent));
            }
            if child != NONE_INDEX {
                stack.push((child as usize, path.clone()));
            }
            let mut visited: HashSet<usize> = HashSet::new();
            while first != NONE_INDEX {
                let fi = first as usize;
                if visited.contains(&fi) || fi >= files.len() {
                    return Err("Invalid file link".to_string());
                }
                visited.insert(fi);
                let [fname_idx, next_file, chunk] = files[fi];
                let check_path = format!("/{}", path);
                if check_path.contains("/Thumbnail/Player/") {
                    let fname = strings
                        .get(fname_idx as usize)
                        .ok_or_else(|| "Invalid file string index".to_string())?;
                    entries.insert(format!("{}{}", path, fname), chunk as usize);
                }
                first = next_file;
            }
        }
    }

    // Unlinked portrait chunks (matches editor_portraits.py lines 98-102)
    let linked: HashSet<usize> = entries.values().copied().collect();
    for &[fname_idx, _next, chunk] in &files {
        let ci = chunk as usize;
        if linked.contains(&ci) {
            continue;
        }
        if let Some(filename) = strings.get(fname_idx as usize) {
            if is_unlinked_portrait_filename(filename) {
                entries.insert(format!("@unlinked/{}", filename), ci);
            }
        }
    }

    Ok(entries)
}

pub struct PortraitStore {
    pub utoc_path: PathBuf,
    pub ucas_path: PathBuf,
    pub block_size: u32,
    pub entry_count: usize,
    pub encrypted: bool,
    locations: Vec<u8>,
    blocks: Vec<u8>,
    methods: Vec<Vec<u8>>,
    pub entries: BTreeMap<String, usize>,
    pub names: HashMap<String, Vec<String>>,
    cipher: Aes256,
}

impl PortraitStore {
    pub fn open(utoc_path: &Path, ucas_path: &Path) -> Result<Self, String> {
        let meta = std::fs::metadata(utoc_path)
            .map_err(|e| format!("Failed stat {}: {}", utoc_path.display(), e))?;
        let file_size = meta.len() as usize;

        let mut f = File::open(utoc_path)
            .map_err(|e| format!("Failed opening {}: {}", utoc_path.display(), e))?;
        let mut head = [0u8; TOC_HEADER_SIZE];
        f.read_exact(&mut head)
            .map_err(|_| "Unsupported IoStore version (short header)".to_string())?;

        if &head[0..16] != TOC_MAGIC || head[16] != 2 {
            return Err("Unsupported IoStore version".to_string());
        }

        let h = rd_u32_le(&head, 20)? as usize;
        let n = rd_u32_le(&head, 24)? as usize;
        let nb = rd_u32_le(&head, 28)? as usize;
        let es = rd_u32_le(&head, 32)? as usize;
        let nm = rd_u32_le(&head, 36)? as usize;
        let ms = rd_u32_le(&head, 40)? as usize;
        let bs = rd_u32_le(&head, 44)?;
        let ds = rd_u32_le(&head, 48)? as usize;
        let parts = rd_u32_le(&head, 52)?;
        let flags = head[80];

        if h != 144
            || es != 12
            || ms != 32
            || bs != 65536
            || !matches!(flags, 8 | 9 | 10 | 11)
            || !matches!(parts, 0 | 1)
        {
            return Err(format!(
                "Unsupported IoStore layout (h={} es={} ms={} bs={} flags={} parts={})",
                h, es, ms, bs, flags, parts
            ));
        }

        let end = h
            .checked_add(n * 22)
            .and_then(|v| v.checked_add(nb * 12))
            .and_then(|v| v.checked_add(nm * ms))
            .and_then(|v| v.checked_add(ds))
            .ok_or_else(|| "IoStore metadata offset overflow".to_string())?;
        if end.checked_add(n * 33) != Some(file_size) || end > MAX_METADATA_SIZE {
            return Err("Invalid IoStore metadata size".to_string());
        }

        let mut buf = vec![0u8; end];
        buf[..TOC_HEADER_SIZE].copy_from_slice(&head);
        f.read_exact(&mut buf[TOC_HEADER_SIZE..])
            .map_err(|_| "Truncated IoStore metadata".to_string())?;

        let encrypted = (flags & 2) != 0;
        let loc_start = h + n * 12;
        let bo = h + n * 22;
        let mo = bo + nb * 12;
        let do_off = mo + nm * ms;

        let locations = buf[loc_start..bo].to_vec();
        let blocks = buf[bo..mo].to_vec();
        let mut methods = Vec::with_capacity(nm);
        for i in 0..nm {
            let slice = &buf[mo + i * ms..mo + (i + 1) * ms];
            let nul = slice.iter().position(|&b| b == 0).unwrap_or(slice.len());
            methods.push(slice[..nul].to_vec());
        }

        let cipher = Aes256::new(&PORTRAIT_AES_KEY);
        let dir_raw = if encrypted {
            cipher.ecb_decrypt(&buf[do_off..end])?
        } else {
            buf[do_off..end].to_vec()
        };
        let entries = parse_portrait_directory(&dir_raw)?;
        if entries.values().any(|&ci| ci >= n) {
            return Err("Invalid chunk index".to_string());
        }

        let mut names: HashMap<String, Vec<String>> = HashMap::with_capacity(entries.len());
        for name in entries.keys() {
            let base = name.rsplit('/').next().unwrap_or(name).to_string();
            names.entry(base).or_default().push(name.clone());
        }

        Ok(Self {
            utoc_path: utoc_path.to_path_buf(),
            ucas_path: ucas_path.to_path_buf(),
            block_size: bs,
            entry_count: n,
            encrypted,
            locations,
            blocks,
            methods,
            entries,
            names,
            cipher,
        })
    }

    pub fn read_chunk(&self, index: usize) -> Result<Vec<u8>, String> {
        if index >= self.entry_count {
            return Err(format!("Chunk index {} out of range ({})", index, self.entry_count));
        }
        let p = index * 10;
        let start = rd_u40_be(&self.locations, p)?;
        let size = rd_u40_be(&self.locations, p + 5)? as usize;
        if size == 0 || size > MAX_CHUNK_SIZE {
            return Err(format!("Invalid thumbnail chunk size {}", size));
        }
        let end = start
            .checked_add(size as u64)
            .ok_or_else(|| "Chunk range overflow".to_string())?;

        let bs = self.block_size as u64;
        let first_blk = (start / bs) as usize;
        let last_blk = ((end - 1) / bs) as usize;

        let mut f = File::open(&self.ucas_path)
            .map_err(|e| format!("Failed opening {}: {}", self.ucas_path.display(), e))?;
        let mut result = Vec::with_capacity(size);
        let mut raw_buf = Vec::new();
        let mut dec_buf = Vec::new();

        for i in first_blk..=last_blk {
            let boff = i * 12;
            if boff + 12 > self.blocks.len() {
                return Err("Invalid compression block".to_string());
            }
            let blk = &self.blocks[boff..boff + 12];
            let offset = rd_u40_le(blk, 0)?;
            let c = rd_u24_le(blk, 5)? as usize;
            let u = rd_u24_le(blk, 8)? as usize;
            let method = blk[11] as usize;

            if u == 0 || u > self.block_size as usize || c == 0 || c > (self.block_size as usize) * 2
            {
                return Err("Invalid compression size".to_string());
            }

            let read_len = if self.encrypted { (c + 15) & !15 } else { c };
            raw_buf.resize(read_len, 0);
            f.seek(SeekFrom::Start(offset))
                .map_err(|e| format!("Seek error in ucas: {}", e))?;
            f.read_exact(&mut raw_buf)
                .map_err(|_| "Truncated compression block".to_string())?;

            if self.encrypted {
                self.cipher.ecb_decrypt_in_place(&mut raw_buf)?;
                raw_buf.truncate(c);
            }

            let block_plain: &[u8] = if method != 0 {
                if method > self.methods.len() || self.methods[method - 1].as_slice() != b"Zlib" {
                    return Err("Unsupported compression".to_string());
                }
                dec_buf.clear();
                zlib_decompress_exact_into(&raw_buf, u, &mut dec_buf)?;
                &dec_buf
            } else {
                if raw_buf.len() != u {
                    return Err("Compression length mismatch".to_string());
                }
                &raw_buf
            };

            let blk_base = (i as u64) * bs;
            let low = start.saturating_sub(blk_base) as usize;
            let high = (end.saturating_sub(blk_base) as usize).min(u);
            result.extend_from_slice(&block_plain[low..high]);
        }

        if result.len() != size {
            return Err("Truncated thumbnail chunk".to_string());
        }
        Ok(result)
    }

    pub fn lookup_entry_names(&self, portrait_id: &str) -> Vec<String> {
        // Direct full path hit
        if self.entries.contains_key(portrait_id) {
            return vec![portrait_id.to_string()];
        }
        // Direct basename hit (e.g. "176104_.uasset" or "0300_476_b02.uasset")
        if let Some(paths) = self.names.get(portrait_id) {
            let mut v = paths.clone();
            v.sort_by(|a, b| {
                let ka = (!a.contains("/Variation"), a.as_str());
                let kb = (!b.contains("/Variation"), b.as_str());
                ka.cmp(&kb)
            });
            return v;
        }
        // Numeric identity lookup: try exact id and (id & 0xFFFFFF) with _.uasset / .uasset / f.uasset
        if is_numeric_identity(portrait_id) {
            let mut ids = vec![portrait_id.to_string()];
            if let Ok(num) = portrait_id.parse::<u64>() {
                let low24 = (num & 0xFF_FFFF).to_string();
                if low24 != portrait_id {
                    ids.push(low24);
                }
            }
            let mut out = Vec::new();
            for cid in &ids {
                for suffix in ["_.uasset", ".uasset", "f.uasset"] {
                    let fname = format!("{}{}", cid, suffix);
                    if let Some(paths) = self.names.get(&fname) {
                        let mut sorted = paths.clone();
                        sorted.sort_by(|a, b| {
                            let ka = (!a.contains("/Variation"), a.as_str());
                            let kb = (!b.contains("/Variation"), b.as_str());
                            ka.cmp(&kb)
                        });
                        out.extend(sorted);
                    }
                }
            }
            return out;
        }
        Vec::new()
    }
}

/// Decode an inline UE4 player thumbnail `.uasset` chunk into raw RGBA pixels `(width, height, rgba)`.
pub fn texture_rgba(raw: &[u8]) -> Result<(u32, u32, Vec<u8>), String> {
    if find_subslice(raw, b"/Thumbnail/Player/", 0).is_none() {
        return Err("Not a player thumbnail package".to_string());
    }

    let formats: [&[u8]; 4] = [
        b"PF_B8G8R8A8\0",
        b"PF_R8G8B8A8\0",
        b"PF_ETC2_RGBA\0",
        b"PF_ETC2_RGB\0",
    ];

    for fmt in formats {
        let mut offset = 0usize;
        while let Some(pos) = find_subslice(raw, fmt, offset) {
            offset = pos + 1;
            if pos < 16 || rd_u32_le(raw, pos - 4)? as usize != fmt.len() {
                continue;
            }
            let width = rd_u32_le(raw, pos - 16)?;
            let height = rd_u32_le(raw, pos - 12)?;
            let depth = rd_u32_le(raw, pos - 8)?;
            if width == 0 || width > 1024 || height == 0 || height > 1024 || depth != 1 {
                continue;
            }
            let bulk = pos + fmt.len() + 12;
            if bulk + 20 > raw.len() {
                continue;
            }
            let flags = rd_u32_le(raw, bulk)?;
            let count = rd_u32_le(raw, bulk + 4)?;
            let size = rd_u32_le(raw, bulk + 8)?;

            let is_etc = fmt.starts_with(b"PF_ETC2");
            let is_etc_rgba = fmt == b"PF_ETC2_RGBA\0";
            let expected: u32 = if is_etc {
                let bw = (width + 3) / 4;
                let bh = (height + 3) / 4;
                bw * bh * if is_etc_rgba { 16 } else { 8 }
            } else {
                width * height * 4
            };

            if flags != 72 || count != size || size != expected || bulk + 20 + (size as usize) > raw.len() {
                continue;
            }

            let pixels = &raw[bulk + 20..bulk + 20 + (size as usize)];
            let rgba = if is_etc {
                decode_etc2_to_rgba(pixels, width as usize, height as usize, is_etc_rgba)?
            } else if fmt.starts_with(b"PF_B8") {
                let mut out = pixels.to_vec();
                for px in out.chunks_exact_mut(4) {
                    px.swap(0, 2);
                }
                out
            } else {
                pixels.to_vec()
            };

            return Ok((width, height, rgba));
        }
    }

    Err("Unsupported inline player texture".to_string())
}

/// Decode an inline UE4 player thumbnail `.uasset` chunk into PNG bytes (RGBA8, filter 0).
pub fn texture_png(raw: &[u8]) -> Result<Vec<u8>, String> {
    let (w, h, rgba) = texture_rgba(raw)?;
    encode_png(&rgba, w, h, 4)
}

// ---------------------------------------------------------------------------
// Thread-Safe LRU Store Cache & High-Level Extractors
// ---------------------------------------------------------------------------

#[derive(Clone, PartialEq, Eq)]
struct StoreCacheKey {
    utoc_path: String,
    ucas_path: String,
    utoc_len: u64,
    utoc_mtime_ns: u128,
    ucas_len: u64,
    ucas_mtime_ns: u128,
}

fn file_sig(p: &Path) -> Result<(u64, u128), String> {
    let m = std::fs::metadata(p).map_err(|e| format!("Stat failed {}: {}", p.display(), e))?;
    let ns = m
        .modified()
        .ok()
        .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    Ok((m.len(), ns))
}

fn store_cache() -> &'static Mutex<Vec<(StoreCacheKey, Arc<PortraitStore>)>> {
    static CACHE: OnceLock<Mutex<Vec<(StoreCacheKey, Arc<PortraitStore>)>>> = OnceLock::new();
    CACHE.get_or_init(|| Mutex::new(Vec::new()))
}

pub fn open_store_cached(utoc_path: &Path, ucas_path: &Path) -> Result<Arc<PortraitStore>, String> {
    let (utoc_len, utoc_mtime_ns) = file_sig(utoc_path)?;
    let (ucas_len, ucas_mtime_ns) = file_sig(ucas_path)?;
    let key = StoreCacheKey {
        utoc_path: utoc_path.to_string_lossy().into_owned(),
        ucas_path: ucas_path.to_string_lossy().into_owned(),
        utoc_len,
        utoc_mtime_ns,
        ucas_len,
        ucas_mtime_ns,
    };

    if let Ok(mut guard) = store_cache().lock() {
        if let Some(pos) = guard.iter().position(|(k, _)| *k == key) {
            let item = guard.remove(pos);
            let arc = Arc::clone(&item.1);
            guard.push(item);
            return Ok(arc);
        }
    }

    let store = Arc::new(PortraitStore::open(utoc_path, ucas_path)?);
    if let Ok(mut guard) = store_cache().lock() {
        guard.push((key, Arc::clone(&store)));
        if guard.len() > 32 {
            guard.remove(0);
        }
    }
    Ok(store)
}

/// Extract a player portrait PNG directly from a specific `(utoc_path, ucas_path)` container.
///
/// `portrait_id` may be a numeric player identity (`"176104"`, `"105896445274201"`),
/// a basename (`"176104_.uasset"`, `"0300_476_b02.uasset"`), or a full directory entry path.
pub fn extract_portrait_png(
    utoc_path: &Path,
    ucas_path: &Path,
    portrait_id: &str,
) -> Result<Vec<u8>, String> {
    let store = open_store_cached(utoc_path, ucas_path)?;
    let candidates = store.lookup_entry_names(portrait_id);
    if candidates.is_empty() {
        return Err(format!(
            "Portrait '{}' not found in {}",
            portrait_id,
            utoc_path.display()
        ));
    }
    let mut last_err = String::new();
    for entry_name in candidates {
        if let Some(&chunk_idx) = store.entries.get(&entry_name) {
            match store.read_chunk(chunk_idx).and_then(|raw| texture_png(&raw)) {
                Ok(png) => return Ok(png),
                Err(e) => last_err = e,
            }
        }
    }
    Err(format!(
        "Failed decoding portrait '{}' from {}: {}",
        portrait_id,
        utoc_path.display(),
        last_err
    ))
}

/// Multi-source portrait lookup matching `editor_portraits.portrait(root, identity)`
/// (checks `custom-resources`, `../Download`, `../assetpacks` for `*.utoc` + `dt870_mobile_and.cpk` aliases).
pub fn resolve_portrait_from_root(
    root: &Path,
    identity: &str,
) -> Result<Option<(Vec<u8>, String)>, String> {
    if !is_numeric_identity(identity) {
        return Err("Invalid player image identity".to_string());
    }
    let mut folders = vec![root.join("custom-resources")];
    if let Some(parent) = root.parent() {
        folders.push(parent.join("Download"));
        folders.push(parent.join("assetpacks"));
    }

    let mut utocs: Vec<PathBuf> = Vec::new();
    let mut cpks: Vec<PathBuf> = Vec::new();
    for folder in folders {
        if !folder.is_dir() {
            continue;
        }
        let mut found_u = Vec::new();
        let mut found_c = Vec::new();
        collect_sources(&folder, &mut found_u, &mut found_c);
        found_u.sort();
        found_u.reverse();
        found_c.sort();
        found_c.reverse();
        utocs.extend(found_u);
        cpks.extend(found_c);
    }

    let mut ids = vec![identity.to_string()];
    if let Ok(num) = identity.parse::<u64>() {
        let low24 = (num & 0xFF_FFFF).to_string();
        if low24 != identity {
            ids.push(low24);
        }
    }

    let mut aliases: BTreeMap<String, String> = BTreeMap::new();
    for cpk in cpks.iter().rev() {
        if let Ok(m) = read_cpk_aliases(cpk) {
            aliases.extend(m);
        }
    }
    if let Some(routed) = aliases.get(identity) {
        let mut next_ids = vec![identity.to_string()];
        if routed != identity {
            next_ids.push(routed.clone());
        }
        for id in ids.into_iter().skip(1) {
            if !next_ids.contains(&id) {
                next_ids.push(id);
            }
        }
        ids = next_ids;
    }

    let mut stores: Vec<Arc<PortraitStore>> = Vec::new();
    for toc in &utocs {
        let cas = toc.with_extension("ucas");
        if cas.is_file() {
            if let Ok(st) = open_store_cached(toc, &cas) {
                stores.push(st);
            }
        }
    }

    for cid in &ids {
        for suffix in ["_.uasset", ".uasset", "f.uasset"] {
            let fname = format!("{}{}", cid, suffix);
            for st in &stores {
                if let Some(paths) = st.names.get(&fname) {
                    let mut sorted = paths.clone();
                    sorted.sort_by(|a, b| {
                        let ka = (!a.contains("/Variation"), a.as_str());
                        let kb = (!b.contains("/Variation"), b.as_str());
                        ka.cmp(&kb)
                    });
                    for name in sorted {
                        if let Some(&idx) = st.entries.get(&name) {
                            if let Ok(png) = st.read_chunk(idx).and_then(|raw| texture_png(&raw)) {
                                return Ok(Some((png, name)));
                            }
                        }
                    }
                }
            }
        }
    }
    Ok(None)
}

fn collect_sources(dir: &Path, utocs: &mut Vec<PathBuf>, cpks: &mut Vec<PathBuf>) {
    let entries = match std::fs::read_dir(dir) {
        Ok(rd) => rd,
        Err(_) => return,
    };
    for ent in entries.flatten() {
        let p = ent.path();
        if p.is_dir() {
            collect_sources(&p, utocs, cpks);
        } else if p.extension().and_then(|e| e.to_str()) == Some("utoc") {
            utocs.push(p);
        } else if p.file_name().and_then(|n| n.to_str()) == Some("dt870_mobile_and.cpk") {
            cpks.push(p);
        }
    }
}
