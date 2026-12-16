//! Pure-Rust Wait-Free ARM64 `libUE4.so` 7-Site Face Override Hook Engine.
//!
//! Provenance (100% verified against `73efootball_V14` / MOD73 `lib/arm64-v8a/libUE4.so`
//! and `face_editor_backend.py` lines 3754–4653):
//! - Primary site: RVA `0x3A84B08` (`sub sp, sp, #0x150` = `0xD10543FF`), resume `0x3A84B0C`
//! - 6 chained custom legend card/portrait/emblem sites (5 slots: MU08 304..307 team=100 + Barça 09 Zlatan 308 team=108):
//!   `0x7B93220`, `0x387FE20`, `0x7B93218`, `0x7B92654`, `0x7A88370`, `0x388333C`
//! - MuMu/Emulator verified loader gap page RVAs: `0x8C5A000`, `0x8C59000`
//! - 256-entry wait-free double-buffered 20 KiB RW table (`STLR`/`LDAR` release-acquire swap)
//! - Zero-reloc 1,264-byte (`0x4F0`) AArch64 trampoline v3 (`FOV1\x01\x00\x00\x00`)

use std::collections::BTreeMap;
use std::sync::{Mutex, OnceLock};

use crate::f3d1_extract::validate_face_key_strict;
use crate::json_mini::{parse_json, JsonValue};

// ---------------------------------------------------------------------------
// Verified Build-Specific Config (libUE4.so arm64-v8a eFootball Mobile V14)
// ---------------------------------------------------------------------------

pub const LIBUE4_BUILD_PROVENANCE: &str = "73efootball_V14_MOD73_arm64-v8a_libUE4.so";

pub const LIBUE4_FACE_HOOK_RVA: u64 = 0x3A8_4B08;
pub const LIBUE4_FACE_RESUME_RVA: u64 = 0x3A8_4B0C;
pub const LIBUE4_FACE_ORIG_INSN: u32 = 0xD105_43FF; // sub sp, sp, #0x150

pub const MUMU_LOADER_GAP_PAGE_RVAS: [u64; 2] = [0x8C5_A000, 0x8C5_9000];

pub const MAX_FACE_OVERRIDES: usize = 256;
pub const RW_TABLE_SIZE: usize = 20480; // 5 pages: header (0x40) + Bank 0 (0x2040) + Bank 1 (0x2040)
pub const RW_BANK0_OFF: usize = 0x0040;
pub const RW_BANK1_OFF: usize = 0x2080;
pub const RW_MAGIC: u32 = 0x3156_4F46; // "FOV1"
pub const TRAMPOLINE_MAGIC: [u8; 8] = *b"FOV1\x01\x00\x00\x00";
pub const TRAMPOLINE_BLOB_SIZE: usize = 0x4F0; // 1,264 bytes

#[derive(Debug, Clone, Copy)]
pub struct HookSiteSpec {
    pub name: &'static str,
    pub rva: u64,
    pub orig_insn: u32,
    pub entry_off: usize,
    pub orig_off: usize,
    pub fb_lit_off: usize,
    pub res_lit_off: usize,
}

pub const MU08_EXTRA_HOOK_SITES: [HookSiteSpec; 6] = [
    HookSiteSpec {
        name: "mu08_portrait_names",
        rva: 0x7B9_3220,
        orig_insn: 0x2A00_03F4,
        entry_off: 0x120,
        orig_off: 0x1A0,
        fb_lit_off: 0x490,
        res_lit_off: 0x498,
    },
    HookSiteSpec {
        name: "mu08_portrait_path",
        rva: 0x387_FE20,
        orig_insn: 0x2A04_03F5,
        entry_off: 0x1AC,
        orig_off: 0x23C,
        fb_lit_off: 0x4A0,
        res_lit_off: 0x4A8,
    },
    HookSiteSpec {
        name: "mu08_detail_bg",
        rva: 0x7B9_3218,
        orig_insn: 0xAA17_03E5,
        entry_off: 0x248,
        orig_off: 0x290,
        fb_lit_off: 0x4B0,
        res_lit_off: 0x4B8,
    },
    HookSiteSpec {
        name: "mu08_small_bg",
        rva: 0x7B9_2654,
        orig_insn: 0xAA05_03F5,
        entry_off: 0x29C,
        orig_off: 0x2E4,
        fb_lit_off: 0x4C0,
        res_lit_off: 0x4C8,
    },
    HookSiteSpec {
        name: "mu08_card_emblem",
        rva: 0x7A8_8370,
        orig_insn: 0xA9BD_7BFD,
        entry_off: 0x2F0,
        orig_off: 0x350,
        fb_lit_off: 0x4D0,
        res_lit_off: 0x4D8,
    },
    HookSiteSpec {
        name: "mu08_squad_emblem",
        rva: 0x388_333C,
        orig_insn: 0xB940_02E8,
        entry_off: 0x35C,
        orig_off: 0x3B8,
        fb_lit_off: 0x4E0,
        res_lit_off: 0x4E8,
    },
];

/// Verified Clang-assembled 1,264-byte (`0x4F0`) zero-reloc ARM64 trampoline v3
/// (bit-exact parity with `face_editor_backend.py`: 5 custom slots 89136418985304..308).
pub const FACE_OVERRIDE_TRAMPOLINE_HEX: &str = concat!(
    "8a040058ea0100b4410d00f949fddfc8890100b42c0140b94c0100349f010471",
    "080100542b4100916d0140f9bf0101ebc00000546b8100918c05007161ffff54",
    "d002005800021fd6c3ffffb47000403990ff07376e2140394eff07372effff34",
    "dfb10071e8feff546cb540a96e0d40f96c3400a96e0800f9411100f94c1500f9",
    "c0035fd6ff4305d1d000005800021fd688776655443322111122334455667788",
    "1100ffeeddccbbaa464f5631010000001f0001ebe202005422003bd5434c50d3",
    "840080d28320c39a640400d10500248a257b0bd5a500038bbf0001eba3ffff54",
    "9f3b03d5420c4092830080d26320c29a640400d10500248a25750bd5a500038b",
    "bf0001eba3ffff549f3b03d5df3f03d5c0035fd601fc9fc8c0035fd61f2003d5",
    "e827bea9ea0b00f90a423bd5e9140058e80209cb1f1500f1a2020054a9150010",
    "2815088b094141a969c209a97f5600f9094140a969c215a97fb600f968020891",
    "094100a91f0900f968a207911f7d00a91f0900f90a421bd5ea0b40f9e827c2a8",
    "f403002ab018005800021fd60a421bd5ea0b40f9e827c2a8d017005800021fd6",
    "f403002ab017005800021fd6e827bea9ea0b00f90a423bd5280840b91f1d0071",
    "41030054280040f9080300b4090140f9501000583f0110eb8102005409114079",
    "29d100513f15007102020054091540793f7d0171600000543f99017161010054",
    "0919407929010035e2031f2ae3031f2a0a421bd5ea0b40f9e827c2a8f503042a",
    "5014005800021fd60a421bd5ea0b40f9e827c2a87013005800021fd6f503042a",
    "5013005800021fd6e827bea9ea0b00f90a423bd5a90b0058e80209cb1f1500f1",
    "e2000054650b00580a421bd5ea0b40f9e827c2a83012005800021fd60a421bd5",
    "ea0b40f9e827c2a85011005800021fd6e50317aa3011005800021fd6e827bea9",
    "ea0b00f90a423bd509090058a80009cb1f1500f1e2000054d50800580a421bd5",
    "ea0b40f9e827c2a81010005800021fd60a421bd5ea0b40f9e827c2a8300f0058",
    "00021fd6f50305aa100f005800021fd6e827bea9ea0b00f90a423bd5080440f9",
    "49060058080109cb1f1500f182010054090040b9490100351f1100f129060010",
    "480600100901899a200140b90a421bd5ea0b40f9e827c2a8c0035fd60a421bd5",
    "ea0b40f9e827c2a8500c005800021fd6fd7bbda9300c005800021fd6e827bea9",
    "ea0b00f90a423bd5681240f9e9020058080109cb1f1500f1620100541f1100f1",
    "09030010280300101701899a0a421bd5ea0b40f9e827c2a8e80240b9700a0058",
    "00021fd60a421bd5ea0b40f9e827c2a89009005800021fd6e80240b970090058",
    "00021fd61f2003d5581597b0115100000e0e0270125100003500360033003200",
    "000019000000000000001b00000000000c35363332345f000000000000000000",
    "0c3536333234660000000000000000000c35363332355f000000000000000000",
    "0c3536333235660000000000000000000c35363332365f000000000000000000",
    "0c3536333236660000000000000000000c35363332375f000000000000000000",
    "0c3536333237660000000000000000000c35363332385f000000000000000000",
    "0c35363332386600000000000000000001000000000000100200000000000010",
    "0300000000000010040000000000001005000000000000100600000000000010",
    "0700000000000010080000000000001009000000000000100a00000000000010",
    "0b000000000000100c00000000000010"
);

// ---------------------------------------------------------------------------
// Pure-Logic ARM64 Encoders, Trampoline Builder & Bank Serializer (Host-Testable)
// ---------------------------------------------------------------------------

pub fn decode_hex(hex: &str) -> Result<Vec<u8>, String> {
    let bytes = hex.as_bytes();
    if bytes.len() % 2 != 0 {
        return Err("Odd-length hex string".to_string());
    }
    let mut out = Vec::with_capacity(bytes.len() / 2);
    for chunk in bytes.chunks_exact(2) {
        let hi = hex_nibble(chunk[0])?;
        let lo = hex_nibble(chunk[1])?;
        out.push((hi << 4) | lo);
    }
    Ok(out)
}

#[inline]
fn hex_nibble(b: u8) -> Result<u8, String> {
    match b {
        b'0'..=b'9' => Ok(b - b'0'),
        b'a'..=b'f' => Ok(b - b'a' + 10),
        b'A'..=b'F' => Ok(b - b'A' + 10),
        _ => Err(format!("Invalid hex char 0x{:02x}", b)),
    }
}

/// Encode an unconditional ARM64 `B` instruction from `src_va` to `dst_va` (+/- 128 MiB).
pub fn encode_arm64_branch(src_va: u64, dst_va: u64) -> Result<u32, String> {
    if (src_va & 3) != 0 || (dst_va & 3) != 0 {
        return Err(format!(
            "Unaligned ARM64 branch endpoints: 0x{:x} -> 0x{:x}",
            src_va, dst_va
        ));
    }
    let delta = (dst_va as i128) - (src_va as i128);
    if !(-134_217_728..=134_217_724).contains(&delta) {
        return Err(format!(
            "ARM64 branch delta out of +/-128 MiB range: {}",
            delta
        ));
    }
    let imm26 = ((delta >> 2) as u32) & 0x03FF_FFFF;
    Ok(0x1400_0000 | imm26)
}

/// Decode an unconditional ARM64 `B` instruction at `src_va`; returns target VA or `None`.
pub fn decode_arm64_branch(src_va: u64, word: u32) -> Option<u64> {
    if (word & 0xFC00_0000) != 0x1400_0000 {
        return None;
    }
    let mut imm26 = (word & 0x03FF_FFFF) as i64;
    if (imm26 & 0x0200_0000) != 0 {
        imm26 -= 0x0400_0000;
    }
    let target = (src_va as i128) + ((imm26 as i128) << 2);
    if target < 0 {
        None
    } else {
        Some(target as u64)
    }
}

/// Assemble final 1,264-byte (`0x4F0`) ARM64 trampoline v3 with patched 64-bit runtime literals.
pub fn build_patched_trampoline(
    ctrl_va: u64,
    fallback_va: u64,
    orig_resume_va: u64,
    extra_lits: &BTreeMap<&str, (u64, u64)>,
) -> Result<Vec<u8>, String> {
    let mut blob = decode_hex(FACE_OVERRIDE_TRAMPOLINE_HEX)?;
    if blob.len() != TRAMPOLINE_BLOB_SIZE {
        return Err(format!(
            "Unexpected trampoline blob length: {} != {}",
            blob.len(),
            TRAMPOLINE_BLOB_SIZE
        ));
    }
    if blob[0xA8..0xB0] != TRAMPOLINE_MAGIC {
        return Err("Trampoline magic mismatch at +0xA8".to_string());
    }
    let orig_word = u32::from_le_bytes([blob[0x84], blob[0x85], blob[0x86], blob[0x87]]);
    if orig_word != LIBUE4_FACE_ORIG_INSN {
        return Err(format!(
            "Original resume instruction mismatch at +0x84: 0x{:08x}",
            orig_word
        ));
    }
    blob[0x90..0x98].copy_from_slice(&ctrl_va.to_le_bytes());
    blob[0x98..0xA0].copy_from_slice(&fallback_va.to_le_bytes());
    blob[0xA0..0xA8].copy_from_slice(&orig_resume_va.to_le_bytes());

    for spec in &MU08_EXTRA_HOOK_SITES {
        let w = u32::from_le_bytes([
            blob[spec.orig_off],
            blob[spec.orig_off + 1],
            blob[spec.orig_off + 2],
            blob[spec.orig_off + 3],
        ]);
        if w != spec.orig_insn {
            return Err(format!(
                "Original resume instruction mismatch for {}: 0x{:08x} != 0x{:08x}",
                spec.name, w, spec.orig_insn
            ));
        }
        if let Some(&(fb_va, res_va)) = extra_lits.get(spec.name) {
            blob[spec.fb_lit_off..spec.fb_lit_off + 8].copy_from_slice(&fb_va.to_le_bytes());
            blob[spec.res_lit_off..spec.res_lit_off + 8].copy_from_slice(&res_va.to_le_bytes());
        }
    }
    Ok(blob)
}

/// Serialize up to 256 sorted `(cid -> face_key)` pairs into an 8-byte-aligned RW bank payload.
/// Exact binary parity with `face_editor_backend.py:build_override_bank_bytes`.
pub fn build_override_bank_bytes(
    overrides: &BTreeMap<u64, String>,
    bank_seq: u64,
) -> Result<Vec<u8>, String> {
    if overrides.len() > MAX_FACE_OVERRIDES {
        return Err(format!(
            "TABLE_FULL: Dynamic override table holds at most {} players (got {})",
            MAX_FACE_OVERRIDES,
            overrides.len()
        ));
    }
    let mut buf = vec![0u8; 16 + overrides.len() * 32];
    buf[0..4].copy_from_slice(&(overrides.len() as u32).to_le_bytes());
    buf[4..8].copy_from_slice(&0u32.to_le_bytes());
    buf[8..16].copy_from_slice(&bank_seq.to_le_bytes());

    let mut pos = 16usize;
    for (&cid, fkey) in overrides {
        let fk = validate_face_key_strict(fkey)?;
        let raw_ascii = fk.as_bytes();
        let sso_hdr = (raw_ascii.len() as u8) << 1;
        buf[pos..pos + 8].copy_from_slice(&cid.to_le_bytes());
        buf[pos + 8] = sso_hdr;
        buf[pos + 9..pos + 9 + raw_ascii.len()].copy_from_slice(raw_ascii);
        pos += 32;
    }
    Ok(buf)
}

/// Parse overrides JSON: accepts either `{"89136418985304":"56324", ...}` or
/// `{"overrides":{"89136418985304":"56324", ...}}`, or empty `""` -> empty map.
pub fn parse_overrides_json(json_str: &str) -> Result<BTreeMap<u64, String>, String> {
    let trimmed = json_str.trim();
    if trimmed.is_empty() {
        return Ok(BTreeMap::new());
    }
    let val = parse_json(trimmed)?;
    let root_obj = val
        .as_object()
        .ok_or_else(|| "overridesJson must be a JSON object".to_string())?;
    let map_entries: &[(String, JsonValue)] = if let Some(inner) = val.get("overrides") {
        inner
            .as_object()
            .ok_or_else(|| "'overrides' field must be a JSON object".to_string())?
    } else {
        root_obj
    };
    let mut out = BTreeMap::new();
    for (k, v) in map_entries {
        if k == "version" || k == "updated_at" || k == "cleared_defaults" {
            continue;
        }
        let cid: u64 = k
            .trim()
            .parse()
            .map_err(|_| format!("Invalid player CID key in overridesJson: {:?}", k))?;
        if cid == 0 || cid >= (1u64 << 63) {
            return Err(format!("CID out of positive 63-bit range: {}", cid));
        }
        let fk_raw = v
            .as_str()
            .ok_or_else(|| format!("face_key for CID {} must be a string", cid))?;
        let fk = validate_face_key_strict(fk_raw)?;
        out.insert(cid, fk);
    }
    if out.len() > MAX_FACE_OVERRIDES {
        return Err(format!(
            "TABLE_FULL: Override table exceeds {} entries",
            MAX_FACE_OVERRIDES
        ));
    }
    Ok(out)
}

// ---------------------------------------------------------------------------
// `/proc/self/maps` Parser (Host-Testable)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone)]
pub struct ProcMapRow {
    pub start: u64,
    pub end: u64,
    pub permissions: String,
    pub offset: u64,
    pub path: String,
}

pub fn parse_proc_maps(text: &str) -> Vec<ProcMapRow> {
    let mut rows = Vec::new();
    for line in text.lines() {
        let mut parts = line.split_whitespace();
        let range = match parts.next() {
            Some(s) => s,
            None => continue,
        };
        let perms = match parts.next() {
            Some(s) => s,
            None => continue,
        };
        let off_hex = match parts.next() {
            Some(s) => s,
            None => continue,
        };
        let _dev = match parts.next() {
            Some(s) => s,
            None => continue,
        };
        let _inode = match parts.next() {
            Some(s) => s,
            None => continue,
        };
        let path = parts.collect::<Vec<_>>().join(" ");
        let (lo_s, hi_s) = match range.split_once('-') {
            Some(pair) => pair,
            None => continue,
        };
        let start = match u64::from_str_radix(lo_s, 16) {
            Ok(v) => v,
            Err(_) => continue,
        };
        let end = match u64::from_str_radix(hi_s, 16) {
            Ok(v) => v,
            Err(_) => continue,
        };
        let offset = match u64::from_str_radix(off_hex, 16) {
            Ok(v) => v,
            Err(_) => continue,
        };
        rows.push(ProcMapRow {
            start,
            end,
            permissions: perms.to_string(),
            offset,
            path,
        });
    }
    rows.sort_by_key(|r| r.start);
    rows
}

pub fn find_libue4_base(rows: &[ProcMapRow]) -> Option<u64> {
    let mut best: Option<u64> = None;
    for r in rows {
        if r.path.ends_with("/libUE4.so") && r.offset == 0 && r.permissions.starts_with('r') {
            if best.map_or(true, |b| r.start < b) {
                best = Some(r.start);
            }
        }
    }
    best
}

pub fn is_va_readable(rows: &[ProcMapRow], va: u64, size: u64) -> bool {
    let end = match va.checked_add(size) {
        Some(e) => e,
        None => return false,
    };
    rows.iter()
        .any(|r| r.start <= va && r.end >= end && r.permissions.starts_with('r'))
}

/// Verify all 7 hook site RVAs and expected ARM64 instructions directly against an ELF64 `libUE4.so`.
pub fn verify_libue4_elf_sites(
    elf: &[u8],
) -> Result<Vec<(&'static str, u64, u64, u32, u32)>, String> {
    if elf.len() < 64 || &elf[0..4] != b"\x7FELF" || elf[4] != 2 || elf[5] != 1 {
        return Err("Not a 64-bit little-endian ELF binary".to_string());
    }
    let e_machine = u16::from_le_bytes([elf[18], elf[19]]);
    if e_machine != 183 {
        return Err(format!("Expected ELF e_machine=183 (AArch64), got {}", e_machine));
    }
    let e_phoff = u64::from_le_bytes(elf[32..40].try_into().unwrap()) as usize;
    let e_phentsize = u16::from_le_bytes([elf[54], elf[55]]) as usize;
    let e_phnum = u16::from_le_bytes([elf[56], elf[57]]) as usize;

    let mut loads: Vec<(u64, u64, u64)> = Vec::new();
    for i in 0..e_phnum {
        let p = e_phoff + i * e_phentsize;
        if p + 56 > elf.len() {
            return Err("Truncated ELF program headers".to_string());
        }
        let p_type = u32::from_le_bytes(elf[p..p + 4].try_into().unwrap());
        if p_type == 1 {
            // PT_LOAD
            let p_offset = u64::from_le_bytes(elf[p + 8..p + 16].try_into().unwrap());
            let p_vaddr = u64::from_le_bytes(elf[p + 16..p + 24].try_into().unwrap());
            let p_filesz = u64::from_le_bytes(elf[p + 32..p + 40].try_into().unwrap());
            loads.push((p_vaddr, p_vaddr + p_filesz, p_offset));
        }
    }

    let rva_to_off = |rva: u64| -> Option<u64> {
        for &(va0, va1, foff) in &loads {
            if rva >= va0 && rva + 4 <= va1 {
                return Some(foff + (rva - va0));
            }
        }
        None
    };

    let mut sites: Vec<(&'static str, u64, u32)> =
        vec![("face_override", LIBUE4_FACE_HOOK_RVA, LIBUE4_FACE_ORIG_INSN)];
    for s in &MU08_EXTRA_HOOK_SITES {
        sites.push((s.name, s.rva, s.orig_insn));
    }

    let mut results = Vec::with_capacity(sites.len());
    for (name, rva, expected) in sites {
        let foff = rva_to_off(rva)
            .ok_or_else(|| format!("RVA 0x{:x} ({}) not mapped in PT_LOAD", rva, name))?;
        let idx = foff as usize;
        if idx + 4 > elf.len() {
            return Err(format!("File offset 0x{:x} ({}) out of bounds", foff, name));
        }
        let actual = u32::from_le_bytes(elf[idx..idx + 4].try_into().unwrap());
        results.push((name, rva, foff, expected, actual));
    }
    Ok(results)
}

// ---------------------------------------------------------------------------
// Global Hook Engine State & Platform Implementation
// ---------------------------------------------------------------------------

#[derive(Debug, Clone)]
struct HookState {
    installed: bool,
    status: String,
    libue4_base: u64,
    rx_page: u64,
    rw_ctrl_va: u64,
    active_bank_idx: usize,
    generation: u64,
    override_count: usize,
    fallback_mode: Option<String>,
    mu08_applied: Vec<String>,
    mu08_skipped: Vec<String>,
    error: Option<String>,
}

impl Default for HookState {
    fn default() -> Self {
        Self {
            installed: false,
            status: "idle".to_string(),
            libue4_base: 0,
            rx_page: 0,
            rw_ctrl_va: 0,
            active_bank_idx: 0,
            generation: 0,
            override_count: 0,
            fallback_mode: None,
            mu08_applied: Vec::new(),
            mu08_skipped: Vec::new(),
            error: None,
        }
    }
}

fn hook_state() -> &'static Mutex<HookState> {
    static STATE: OnceLock<Mutex<HookState>> = OnceLock::new();
    STATE.get_or_init(|| Mutex::new(HookState::default()))
}

pub fn get_hook_status_json() -> String {
    let guard = match hook_state().lock() {
        Ok(g) => g,
        Err(_) => {
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("error".into(), JsonValue::Str("Hook lock poisoned".into())),
            ])
            .to_json_string();
        }
    };

    #[cfg(all(target_os = "android", target_arch = "aarch64"))]
    let (last_seen, last_matched) = if guard.installed && guard.rw_ctrl_va != 0 {
        unsafe {
            let ls = std::ptr::read_volatile((guard.rw_ctrl_va + 0x18) as *const u64);
            let lm = std::ptr::read_volatile((guard.rw_ctrl_va + 0x20) as *const u64);
            (ls, lm)
        }
    } else {
        (0u64, 0u64)
    };
    #[cfg(not(all(target_os = "android", target_arch = "aarch64")))]
    let (last_seen, last_matched) = (0u64, 0u64);

    JsonValue::Object(vec![
        ("ok".into(), JsonValue::Bool(true)),
        ("installed".into(), JsonValue::Bool(guard.installed)),
        ("status".into(), JsonValue::Str(guard.status.clone())),
        ("build".into(), JsonValue::Str(LIBUE4_BUILD_PROVENANCE.into())),
        ("override_count".into(), JsonValue::Uint(guard.override_count as u64)),
        ("max_entries".into(), JsonValue::Uint(MAX_FACE_OVERRIDES as u64)),
        ("generation".into(), JsonValue::Uint(guard.generation)),
        ("active_bank_idx".into(), JsonValue::Uint(guard.active_bank_idx as u64)),
        ("libue4_base".into(), JsonValue::Str(format!("0x{:x}", guard.libue4_base))),
        ("rx_page".into(), JsonValue::Str(format!("0x{:x}", guard.rx_page))),
        ("rw_ctrl_va".into(), JsonValue::Str(format!("0x{:x}", guard.rw_ctrl_va))),
        ("last_seen_cid".into(), JsonValue::Uint(last_seen)),
        ("last_matched_cid".into(), JsonValue::Uint(last_matched)),
        (
            "fallback_mode".into(),
            guard
                .fallback_mode
                .as_ref()
                .map_or(JsonValue::Null, |s| JsonValue::Str(s.clone())),
        ),
        (
            "mu08_hooks_applied".into(),
            JsonValue::Array(
                guard
                    .mu08_applied
                    .iter()
                    .map(|s| JsonValue::Str(s.clone()))
                    .collect(),
            ),
        ),
        (
            "mu08_hooks_skipped".into(),
            JsonValue::Array(
                guard
                    .mu08_skipped
                    .iter()
                    .map(|s| JsonValue::Str(s.clone()))
                    .collect(),
            ),
        ),
        (
            "error".into(),
            guard
                .error
                .as_ref()
                .map_or(JsonValue::Null, |s| JsonValue::Str(s.clone())),
        ),
    ])
    .to_json_string()
}

// ---------------------------------------------------------------------------
// Android AArch64 Live Memory Installer & Wait-Free Bank Swap
// ---------------------------------------------------------------------------

#[cfg(all(target_os = "android", target_arch = "aarch64"))]
mod android_impl {
    use super::*;
    use std::ffi::c_void;
    use std::sync::atomic::{AtomicU64, Ordering};

    const PAGE: usize = 4096;
    const PROT_READ: i32 = 1;
    const PROT_WRITE: i32 = 2;
    const PROT_EXEC: i32 = 4;
    const MAP_PRIVATE: i32 = 0x02;
    const MAP_ANONYMOUS: i32 = 0x20;
    const MAP_FAILED: *mut c_void = usize::MAX as *mut c_void;

    extern "C" {
        fn mmap(
            addr: *mut c_void,
            length: usize,
            prot: i32,
            flags: i32,
            fd: i32,
            offset: isize,
        ) -> *mut c_void;
        fn munmap(addr: *mut c_void, length: usize) -> i32;
        fn mprotect(addr: *mut c_void, len: usize, prot: i32) -> i32;
    }

    /// ARMv8.0-pure instruction & data cache clean/invalidate for `[start, end)`.
    #[inline(never)]
    pub unsafe fn flush_icache(start: u64, end: u64) {
        if start >= end {
            return;
        }
        let ctr: u64;
        core::arch::asm!("mrs {}, ctr_el0", out(reg) ctr, options(nomem, nostack, preserves_flags));
        let dline = 4u64 << ((ctr >> 16) & 0xF);
        let iline = 4u64 << (ctr & 0xF);

        let mut addr = start & !(dline - 1);
        while addr < end {
            core::arch::asm!("dc cvau, {}", in(reg) addr, options(nostack, preserves_flags));
            addr += dline;
        }
        core::arch::asm!("dsb ish", options(nostack, preserves_flags));

        let mut iaddr = start & !(iline - 1);
        while iaddr < end {
            core::arch::asm!("ic ivau, {}", in(reg) iaddr, options(nostack, preserves_flags));
            iaddr += iline;
        }
        core::arch::asm!("dsb ish", "isb", options(nostack, preserves_flags));
    }

    /// Wait-free ARMv8 release-store (`STLR`) matching trampoline `LDAR X9, [X10]`.
    #[inline]
    pub unsafe fn publish_bank_ptr(rw_ctrl_va: u64, bank_va: u64) {
        let slot = &*(rw_ctrl_va as *const AtomicU64);
        slot.store(bank_va, Ordering::Release);
    }

    fn allocate_near_rx_page(
        rows: &[ProcMapRow],
        base: u64,
        site: u64,
        extra_sites: &[u64],
    ) -> Result<(u64, String), String> {
        let max_dist: i128 = 134_217_728 - (PAGE as i128);
        let mut all_sites = Vec::with_capacity(1 + extra_sites.len());
        all_sites.push(site);
        for &s in extra_sites {
            if !all_sites.contains(&s) {
                all_sites.push(s);
            }
        }
        let min_site = *all_sites.iter().min().unwrap();
        let max_site = *all_sites.iter().max().unwrap();
        let mid_site = min_site + (max_site - min_site) / 2;

        let win_lo = (((max_site as i128) - max_dist).max(0x10000) as u64) & !0xFFF;
        let win_hi = (((min_site as i128) + max_dist) as u64) & !0xFFF;
        if win_hi <= win_lo {
            return Err("Hook site span exceeds ARM64 +/-128 MiB branch window".to_string());
        }

        let mut candidates: Vec<u64> = Vec::new();
        let mut prev_end = win_lo;
        for r in rows {
            if r.end <= win_lo {
                continue;
            }
            if r.start >= win_hi {
                break;
            }
            let gap_lo = win_lo.max((prev_end + 0xFFF) & !0xFFF);
            let gap_hi = win_hi.min(r.start & !0xFFF);
            if gap_hi >= gap_lo + PAGE as u64 {
                candidates.push(gap_lo);
                if gap_hi - PAGE as u64 != gap_lo {
                    candidates.push(gap_hi - PAGE as u64);
                }
            }
            if r.end > prev_end {
                prev_end = r.end;
            }
        }
        let tail_lo = win_lo.max((prev_end + 0xFFF) & !0xFFF);
        if win_hi >= tail_lo + PAGE as u64 {
            candidates.push(tail_lo);
        }

        candidates.sort_by_key(|&a| (a as i128 - mid_site as i128).unsigned_abs());
        for &hint in candidates.iter().take(64) {
            let p = unsafe {
                mmap(
                    hint as *mut c_void,
                    PAGE,
                    PROT_READ | PROT_WRITE,
                    MAP_PRIVATE | MAP_ANONYMOUS,
                    -1,
                    0,
                )
            };
            if p.is_null() || p == MAP_FAILED {
                continue;
            }
            let addr = p as u64;
            if all_sites
                .iter()
                .all(|&s| (addr as i128 - s as i128).abs() <= max_dist)
            {
                return Ok((addr, "private_mmap".to_string()));
            }
            unsafe {
                munmap(p, PAGE);
            }
        }

        // Verified MuMu/Emulator fallback: unused page in libUE4 loader padding gap (0x8C5A000, 0x8C59000)
        let mut last_err = "No unmapped near page or verified anonymous loader gap page available".to_string();
        for &gap_rva in &MUMU_LOADER_GAP_PAGE_RVAS {
            let gap_page = base.wrapping_add(gap_rva);
            if !all_sites
                .iter()
                .all(|&s| (gap_page as i128 - s as i128).abs() <= max_dist)
            {
                last_err = format!("MuMu loader gap page +0x{:x} out of ARM64 branch range", gap_rva);
                continue;
            }
            let ok_row = rows.iter().any(|r| {
                r.start <= gap_page
                    && r.end >= gap_page + PAGE as u64
                    && r.path.is_empty()
                    && (r.permissions == "---p" || r.permissions == "r--p")
            });
            if !ok_row {
                continue;
            }
            unsafe {
                if mprotect(gap_page as *mut c_void, PAGE, PROT_READ) != 0 {
                    last_err = format!("mprotect(PROT_READ) failed on gap +0x{:x}", gap_rva);
                    continue;
                }
                let slice = std::slice::from_raw_parts(gap_page as *const u8, PAGE);
                if slice.iter().any(|&b| b != 0) {
                    last_err = format!("Loader gap page +0x{:x} is non-empty", gap_rva);
                    continue;
                }
                if mprotect(gap_page as *mut c_void, PAGE, PROT_READ | PROT_WRITE) != 0 {
                    last_err = format!("mprotect(RW) failed on gap +0x{:x}", gap_rva);
                    continue;
                }
            }
            return Ok((gap_page, format!("verified_loader_padding_0x{:x}", gap_rva)));
        }
        Err(last_err)
    }

    pub fn install_hooks(overrides: &BTreeMap<u64, String>) -> Result<(), String> {
        let mut guard = hook_state()
            .lock()
            .map_err(|_| "Hook state lock poisoned".to_string())?;

        if guard.installed && guard.rw_ctrl_va != 0 {
            drop(guard);
            return update_overrides(overrides);
        }

        let maps_txt = std::fs::read_to_string("/proc/self/maps")
            .map_err(|e| format!("Failed reading /proc/self/maps: {}", e))?;
        let rows = parse_proc_maps(&maps_txt);
        let lib_base = find_libue4_base(&rows)
            .ok_or_else(|| "libUE4.so not yet mapped in /proc/self/maps".to_string())?;
        let site = lib_base + LIBUE4_FACE_HOOK_RVA;
        if !is_va_readable(&rows, site, 4) {
            return Err(format!("Primary hook site 0x{:x} not readable", site));
        }

        let primary_word = unsafe { std::ptr::read_volatile(site as *const u32) };
        let (fallback_va, fallback_mode): (Option<u64>, String) =
            if let Some(b_target) = decode_arm64_branch(site, primary_word) {
                // Idempotency check: already our FOV1 trampoline?
                if is_va_readable(&rows, b_target + 0x90, 0x28) {
                    let magic =
                        unsafe { std::slice::from_raw_parts((b_target + 0xA8) as *const u8, 8) };
                    if magic == TRAMPOLINE_MAGIC {
                        let rw_va =
                            unsafe { std::ptr::read_volatile((b_target + 0x90) as *const u64) };
                        let gen =
                            unsafe { std::ptr::read_volatile((rw_va + 0x30) as *const u64) };
                        let bidx =
                            (unsafe { std::ptr::read_volatile((rw_va + 0x38) as *const u64) } & 1)
                                as usize;
                        guard.installed = true;
                        guard.status = "installed".to_string();
                        guard.libue4_base = lib_base;
                        guard.rx_page = b_target;
                        guard.rw_ctrl_va = rw_va;
                        guard.generation = gen;
                        guard.active_bank_idx = bidx;
                        guard.fallback_mode = Some("reattached".to_string());
                        guard.error = None;
                        drop(guard);
                        return update_overrides(overrides);
                    }
                }
                (Some(b_target), "chained_legends_v10".to_string())
            } else if primary_word == LIBUE4_FACE_ORIG_INSN {
                (None, "direct_orig_resume".to_string())
            } else {
                let err = format!(
                    "Unexpected instruction 0x{:08x} at libUE4+0x{:x} (expected 0x{:08x} or ARM64 B)",
                    primary_word, LIBUE4_FACE_HOOK_RVA, LIBUE4_FACE_ORIG_INSN
                );
                guard.status = "mismatch".to_string();
                guard.error = Some(err.clone());
                return Err(err);
            };

        // Validate all 6 MU 07-08 sites before allocating or patching
        let mut validated_extras: Vec<(HookSiteSpec, u64, u32, Option<u64>)> = Vec::new();
        let mut skipped_extras: Vec<String> = Vec::new();
        for spec in MU08_EXTRA_HOOK_SITES {
            let es = lib_base + spec.rva;
            if !is_va_readable(&rows, es, 4) {
                skipped_extras.push(format!("{}:unreadable", spec.name));
                continue;
            }
            let ew = unsafe { std::ptr::read_volatile(es as *const u32) };
            if let Some(eb) = decode_arm64_branch(es, ew) {
                validated_extras.push((spec, es, ew, Some(eb)));
            } else if ew == spec.orig_insn {
                validated_extras.push((spec, es, ew, None));
            } else {
                skipped_extras.push(format!("{}:0x{:08x}", spec.name, ew));
            }
        }

        // Allocate 20 KiB RW double-buffered table
        let rw_ptr = unsafe {
            mmap(
                std::ptr::null_mut(),
                RW_TABLE_SIZE,
                PROT_READ | PROT_WRITE,
                MAP_PRIVATE | MAP_ANONYMOUS,
                -1,
                0,
            )
        };
        if rw_ptr.is_null() || rw_ptr == MAP_FAILED {
            return Err("mmap failed for 20 KiB RW face override table".to_string());
        }
        let rw_va = rw_ptr as u64;
        unsafe {
            std::ptr::write_bytes(rw_ptr as *mut u8, 0, RW_TABLE_SIZE);
            std::ptr::write_volatile((rw_va + 0x08) as *mut u32, RW_MAGIC);
            std::ptr::write_volatile((rw_va + 0x0C) as *mut u32, MAX_FACE_OVERRIDES as u32);
        }

        let extra_vas: Vec<u64> = validated_extras.iter().map(|x| x.1).collect();
        let (rx_page, alloc_kind) = match allocate_near_rx_page(&rows, lib_base, site, &extra_vas) {
            Ok(pair) => pair,
            Err(e) => {
                unsafe {
                    munmap(rw_ptr, RW_TABLE_SIZE);
                }
                return Err(e);
            }
        };

        let orig_resume_va = lib_base + LIBUE4_FACE_RESUME_RVA;
        let actual_fallback = fallback_va.unwrap_or(rx_page + 0x84);
        let mut extra_lits: BTreeMap<&str, (u64, u64)> = BTreeMap::new();
        for &(spec, es, _ew, eb) in &validated_extras {
            let fb_target = eb.unwrap_or(rx_page + spec.orig_off as u64);
            extra_lits.insert(spec.name, (fb_target, es + 4));
        }

        let trampoline =
            build_patched_trampoline(rw_va, actual_fallback, orig_resume_va, &extra_lits)?;
        let bank0_bytes = build_override_bank_bytes(overrides, 1)?;

        // Prepare patch plan and verify all branch encodings BEFORE writing any libUE4 instruction
        let mut patch_plan: Vec<(&'static str, u64, u32, u32)> = vec![(
            "face_override",
            site,
            primary_word,
            encode_arm64_branch(site, rx_page)?,
        )];
        for &(spec, es, ew, _eb) in &validated_extras {
            let target = rx_page + spec.entry_off as u64;
            patch_plan.push((spec.name, es, ew, encode_arm64_branch(es, target)?));
        }

        unsafe {
            std::ptr::copy_nonoverlapping(trampoline.as_ptr(), rx_page as *mut u8, trampoline.len());
            if mprotect(rx_page as *mut c_void, PAGE, PROT_READ | PROT_EXEC) != 0 {
                return Err("mprotect(PROT_READ|PROT_EXEC) failed on trampoline page".to_string());
            }
            flush_icache(rx_page, rx_page + trampoline.len() as u64);

            // Populate Bank 0 and release-publish via STLR before exposing any branch
            let bank0_va = rw_va + RW_BANK0_OFF as u64;
            std::ptr::copy_nonoverlapping(
                bank0_bytes.as_ptr(),
                bank0_va as *mut u8,
                bank0_bytes.len(),
            );
            publish_bank_ptr(rw_va, bank0_va);
            std::ptr::write_volatile((rw_va + 0x30) as *mut u64, 1);
            std::ptr::write_volatile((rw_va + 0x38) as *mut u64, 0);
        }

        // Apply all 4-byte branch patches with clean reverse rollback on any failure
        let mut applied: Vec<(&'static str, u64, u32)> = Vec::with_capacity(patch_plan.len());
        for (pname, p_site, p_orig, p_branch) in patch_plan {
            let p_page = (p_site & !0xFFF) as *mut c_void;
            let res = unsafe {
                if mprotect(p_page, PAGE, PROT_READ | PROT_WRITE | PROT_EXEC) != 0 {
                    Err(format!("mprotect(RWX) failed on hook site {}", pname))
                } else {
                    std::ptr::write_volatile(p_site as *mut u32, p_branch);
                    flush_icache(p_site, p_site + 4);
                    let _ = mprotect(p_page, PAGE, PROT_READ | PROT_EXEC);
                    Ok(())
                }
            };
            match res {
                Ok(()) => applied.push((pname, p_site, p_orig)),
                Err(err) => {
                    for &(_rn, r_site, r_orig) in applied.iter().rev() {
                        let r_page = (r_site & !0xFFF) as *mut c_void;
                        unsafe {
                            if mprotect(r_page, PAGE, PROT_READ | PROT_WRITE | PROT_EXEC) == 0 {
                                std::ptr::write_volatile(r_site as *mut u32, r_orig);
                                flush_icache(r_site, r_site + 4);
                                let _ = mprotect(r_page, PAGE, PROT_READ | PROT_EXEC);
                            }
                        }
                    }
                    guard.status = "install_failed".to_string();
                    guard.error = Some(err.clone());
                    return Err(err);
                }
            }
        }

        guard.installed = true;
        guard.status = "installed".to_string();
        guard.libue4_base = lib_base;
        guard.rx_page = rx_page;
        guard.rw_ctrl_va = rw_va;
        guard.active_bank_idx = 0;
        guard.generation = 1;
        guard.override_count = overrides.len();
        guard.fallback_mode = Some(format!("{}:{}", fallback_mode, alloc_kind));
        guard.mu08_applied = applied[1..].iter().map(|x| x.0.to_string()).collect();
        guard.mu08_skipped = skipped_extras;
        guard.error = None;
        Ok(())
    }

    pub fn update_overrides(overrides: &BTreeMap<u64, String>) -> Result<(), String> {
        let mut guard = hook_state()
            .lock()
            .map_err(|_| "Hook state lock poisoned".to_string())?;
        if !guard.installed || guard.rw_ctrl_va == 0 {
            return Err("Face override hook is not installed".to_string());
        }
        let next_gen = guard.generation + 1;
        let inactive_idx = 1 - guard.active_bank_idx;
        let inactive_va = guard.rw_ctrl_va
            + if inactive_idx == 1 {
                RW_BANK1_OFF as u64
            } else {
                RW_BANK0_OFF as u64
            };
        let bank_bytes = build_override_bank_bytes(overrides, next_gen)?;
        unsafe {
            std::ptr::copy_nonoverlapping(
                bank_bytes.as_ptr(),
                inactive_va as *mut u8,
                bank_bytes.len(),
            );
            publish_bank_ptr(guard.rw_ctrl_va, inactive_va);
            std::ptr::write_volatile((guard.rw_ctrl_va + 0x30) as *mut u64, next_gen);
            std::ptr::write_volatile(
                (guard.rw_ctrl_va + 0x38) as *mut u64,
                inactive_idx as u64,
            );
        }
        guard.active_bank_idx = inactive_idx;
        guard.generation = next_gen;
        guard.override_count = overrides.len();
        Ok(())
    }
}

pub fn install_face_hooks_json(overrides_json: &str) -> String {
    let overrides = match parse_overrides_json(overrides_json) {
        Ok(m) => m,
        Err(e) => {
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("error".into(), JsonValue::Str(e)),
            ])
            .to_json_string();
        }
    };

    #[cfg(all(target_os = "android", target_arch = "aarch64"))]
    {
        match android_impl::install_hooks(&overrides) {
            Ok(()) => get_hook_status_json(),
            Err(e) => JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("error".into(), JsonValue::Str(e)),
            ])
            .to_json_string(),
        }
    }

    #[cfg(not(all(target_os = "android", target_arch = "aarch64")))]
    {
        // On non-Android host: validate override bank build cleanly and report non_android_host.
        if let Err(e) = build_override_bank_bytes(&overrides, 1) {
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("error".into(), JsonValue::Str(e)),
            ])
            .to_json_string();
        }
        if let Ok(mut guard) = hook_state().lock() {
            guard.status = "non_android_host".to_string();
            guard.override_count = overrides.len();
            guard.error = Some("Live libUE4.so patching requires Android arm64-v8a".to_string());
        }
        get_hook_status_json()
    }
}

pub fn update_face_overrides_json(overrides_json: &str) -> String {
    let overrides = match parse_overrides_json(overrides_json) {
        Ok(m) => m,
        Err(e) => {
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("error".into(), JsonValue::Str(e)),
            ])
            .to_json_string();
        }
    };

    #[cfg(all(target_os = "android", target_arch = "aarch64"))]
    {
        match android_impl::update_overrides(&overrides) {
            Ok(()) => get_hook_status_json(),
            Err(e) => JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("error".into(), JsonValue::Str(e)),
            ])
            .to_json_string(),
        }
    }

    #[cfg(not(all(target_os = "android", target_arch = "aarch64")))]
    {
        if let Err(e) = build_override_bank_bytes(&overrides, 1) {
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("error".into(), JsonValue::Str(e)),
            ])
            .to_json_string();
        }
        JsonValue::Object(vec![
            ("ok".into(), JsonValue::Bool(false)),
            (
                "error".into(),
                JsonValue::Str("Live wait-free table swap requires Android arm64-v8a".to_string()),
            ),
        ])
        .to_json_string()
    }
}
