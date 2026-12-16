//! Pure-Rust ARM64 `libUE4.so` 5-Site 90/120 FPS Runtime Hook Engine.
//!
//! Provenance (100% verified against `decrypted_modules/fps120_runtime.pyc` and real
//! `kipas_decompiled/lib/arm64-v8a/libUE4.so` GNU Build-ID `9068c18632a8023ad3e9c6faf3fe92d9`):
//! - 5 single-word AArch64 `B` hooks (installed in exact order: `frame`, `text`, `get`, `set`, `menu`):
//!   - `menu`:  RVA `0x748A094` (blob +0,   resume `0x748A098`)
//!   - `get`:   RVA `0x748A574` (blob +128, resume `0x748A578`)
//!   - `set`:   RVA `0x748A594` (blob +256, resume `0x748A598`)
//!   - `text`:  RVA `0x3BBF130` (blob +384, resume `0x3BBF134`)
//!   - `frame`: RVA `0x6963ED0` (blob +576, resume `0x6963ED4`)
//! - Helper validation RVAs: `0x2F37644`, `0x2F376D4`, `0x42CCA20`
//! - Original frame table RVA: `0xC7E530` (56 bytes, preserved unmodified)
//! - Engine enum RVA: `0x9BAEC18`; settings singleton RVA: `0x82468D4` (`+72` subobject, `+0x1955` u8);
//!   engine FPS setter RVA: `0x2F4BF38`
//! - 4 KiB RW mailbox VA written at blob literal offset `0x430` (`1072`):
//!   `+0` `desired: u32`, `+4` `allow: u32`, `+8` `seq: u32`

use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;
use std::sync::{Mutex, OnceLock};

use hayo_native::arm64_hook::{decode_hex, encode_arm64_branch};
use hayo_native::json_mini::JsonValue;

use crate::build_id::{open_and_verify_libue4_elf, LIBUE4_EXPECTED_BUILD_ID_HEX};

pub const FPS120_BUILD_PROVENANCE: &str =
    "decrypted_modules/fps120_runtime.pyc + libUE4.so 11.1.1 (Build-ID 9068c18632a8023ad3e9c6faf3fe92d9)";

/// Exact 1,152-byte AArch64 payload blob copied verbatim from `fps120_runtime.pyc::PAYLOAD['blob_hex']`.
pub const FPS120_BLOB_HEX: &str = concat!(
    "fd7bbea9f44f01a9f30301aacd000094682640a92a0108cb5f4100f1e3000054",
    "0a1280520ae0af722a811fb80a2480520ae0af722ac11fb8f44f41a9fd7bc2a8",
    "c0035fd600000000000000000000000000000000000000000000000000000000",
    "0000000000000000000000000000000000000000000000000000000000000000",
    "fd7bbfa9b30000941f140071000100541f100071800000541f080071e023801a",
    "04000014400080520200001460008052fd7bc1a8c0035fd60000000000000000",
    "0000000000000000000000000000000000000000000000000000000000000000",
    "0000000000000000000000000000000000000000000000000000000000000000",
    "3f080071c00000543f0c0071c00000543f080071e123811a0400001481008052",
    "02000014a100805249180058a90000b4210100b92a0940b94a0500112a0900b9",
    "8800001400000000000000000000000000000000000000000000000000000000",
    "0000000000000000000000000000000000000000000000000000000000000000",
    "0912805209e0af721f00096b000100540924805209e0af721f00096ba10e0054",
    "8a150010eb00805203000014aa150010cb008052fd7bbda9f44f01a9f51300f9",
    "f30301aaf4030aaaf5030b2a600240f9a1fa7fd3e2031f2a5012005800023fd6",
    "e90300aaea0314aaeb03152a4c2540782c2500786b050071a1ffff54600200f9",
    "75560129e00313aaf51340f9f44f41a9fd7bc3a8c0035fd60000000000000000",
    "0000000000000000000000000000000000000000000000000000000000000000",
    "890f0058e90400b42a0140b92b0540b95f110071630400544b0400345f150071",
    "60000054570b805246000014170f805244000014000000000000000000000000",
    "22003bd5434c50d3840080d28320c39a640400d10500248a257b0bd5a500038b",
    "bf0001eba3ffff549f3b03d5420c4092830080d26320c29a640400d10500248a",
    "25750bd5a500038bbf0001eba3ffff549f3b03d5df3f03d5c0035fd600000000",
    "9f12007161000054570b805225000014175974b8230000140000000000000000",
    "0000000000000000000000000000000000000000000000000000000000000000",
    "0000000000000000000000000000000000000000000000000000000000000000",
    "fd7bbca9f005005800021fd600000000fd7bbfa9b005005800021fd600000000",
    "fd7bbea97005005800021fd600000000ff4306d13005005800021fd600000000",
    "5005005800021fd6000000000000000000000000000000000000000000000000",
    "0000000000000000000000000000000000000000000000000000000000000000",
    "0000000000000000000000000000000000000000000000000000000000000000",
    "0000000000000000000000000000000000000000000000000000000000000000",
    "0000000000000000000000000000000000000000000000000000000000000000",
    "0000000000000000000000000000000000000000000000000000000000000000",
    "00000000000000000000000000000000310032003000275e2f00d27900000000",
    "39003000275e2f00d27900000000000000000000000000000000000000000000",
);

pub const FPS120_BLOB_SIZE: usize = 1152;
pub const OFF_MENU_HOOK: usize = 0;
pub const OFF_GET_HOOK: usize = 128;
pub const OFF_SET_HOOK: usize = 256;
pub const OFF_TEXT_HOOK: usize = 384;
pub const OFF_FRAME_HOOK: usize = 576;
pub const OFF_CLEAR_CACHE: usize = 640;

pub const MAILBOX_LITERAL_OFF: usize = 1072; // 0x430
pub const MAILBOX_SIZE: usize = 4096;
pub const MAILBOX_DESIRED_OFF: usize = 0;
pub const MAILBOX_ALLOW_OFF: usize = 4;
pub const MAILBOX_SEQ_OFF: usize = 8;

pub const TABLE_ADDRESS_RVA: u64 = 0xC7_E530; // 13100336
pub const ENGINE_ENUM_RVA: u64 = 0x9BA_EC18; // 163245080
pub const SETTINGS_SINGLETON_RVA: u64 = 0x824_68D4; // 136603860
pub const ENGINE_FPS_SETTER_RVA: u64 = 0x2F4_BF38; // 49594168
pub const FPS_SETTING_OFFSET: usize = 0x1955; // 6485

pub const FPS120_FIXUPS: [(usize, u64); 6] = [
    (1024, 0x748_A098), // menu resume
    (1032, 0x748_A578), // get resume
    (1040, 0x748_A598), // set resume
    (1048, 0x3BB_F134), // text resume
    (1056, 0x42C_CA20), // allocator helper
    (1064, 0x696_3ED4), // frame resume
];

#[derive(Debug, Clone, Copy)]
pub struct Fps120HookSite {
    pub name: &'static str,
    pub rva: u64,
    pub blob_offset: usize,
    pub expected_hex: &'static str,
}

pub const FPS120_HOOK_SITES: [Fps120HookSite; 5] = [
    Fps120HookSite {
        name: "menu",
        rva: 0x748_A094,
        blob_offset: OFF_MENU_HOOK,
        expected_hex: "fd7bbca9f70b00f9f65702a9f44f03a9fd0300912ca440a9342d8052f30301aa348ea0729f0109eba0000054944500b8ea030caa6c0600f948000014600240f9",
    },
    Fps120HookSite {
        name: "get",
        rva: 0x748_A574,
        blob_offset: OFF_GET_HOOK,
        expected_hex: "fd7bbfa9fd030091d6f03694a82a8352092440f920696838fd7bc1a8c0035fd6fd7bbea9f30b00f9fd030091f303012accf03694e80300aa7f360071a92a8352",
    },
    Fps120HookSite {
        name: "set",
        rva: 0x748_A594,
        blob_offset: OFF_SET_HOOK,
        expected_hex: "fd7bbea9f30b00f9fd030091f303012accf03694e80300aa7f360071a92a8352eac3931ae003132a21008052082540f90a692938f30b40f9fd7bc2a85a06eb16",
    },
    Fps120HookSite {
        name: "text",
        rva: 0x3BB_F130,
        blob_offset: OFF_TEXT_HOOK,
        expected_hex: "ff4306d1fd7b14a9fcab00f9f85f16a9f65717a9f44f18a9fd03059157d03bd5f30301aae81640f9f403002aa8831ff840f7fa97800800b4e80300aae1030091",
    },
    Fps120HookSite {
        name: "frame",
        rva: 0x696_3ED0,
        blob_offset: OFF_FRAME_HOOK,
        expected_hex: "175974b8",
    },
];

/// Exact installation sequence for the 4 FPS-specific sites (site `text` @ `0x03BBF130`
/// is managed via the shared `crate::text_hooks` dispatcher to coexist with Custom Skills).
pub const FPS120_INSTALL_ORDER: [&str; 5] = ["frame", "text", "get", "set", "menu"];
pub const FPS120_CORE_INSTALL_ORDER: [&str; 4] = ["frame", "get", "set", "menu"];

pub const FPS120_TEXT_ID_90: u32 = 0x7F00_0090;
pub const FPS120_TEXT_ID_120: u32 = 0x7F00_0120;

/// Exact UTF-8 equivalents of the UTF-16LE strings embedded in `FPS120_BLOB_HEX` (`+0x450`/`+0x460`).
pub fn fps120_text_entries() -> Vec<(u32, String)> {
    vec![
        (FPS120_TEXT_ID_90, "90\u{5E27}/\u{79D2}".to_string()),
        (FPS120_TEXT_ID_120, "120\u{5E27}/\u{79D2}".to_string()),
    ]
}

pub const FRAME_TABLE_HEX: &str =
    "3c0000001e000000140000000f000000280000007800000090000000a0000000a5000000b4000000c8000000f000000068010000feffffff";

pub const FPS120_HELPERS: [(u64, &str); 3] = [
    (0x2F3_7644, "a00000b43f400071820000540102805224000014c0035fd609028052e803092a"),
    (0x2F3_76D4, "400000b4b0000014c0035fd609010014ffc301d1fd7b01a9fc6f02a9fa6703a9"),
    (0x42C_CA20, "ffc300d1fd7b02a9fd830091c9b80290e303022ae20301aae10300aa29e147f9"),
];

// ---------------------------------------------------------------------------
// Pure-Logic Builders & Helpers (100% Host-Testable)
// ---------------------------------------------------------------------------

/// Build the relocated 1,152-byte `fps120` native payload matching `fps120_runtime.native_payload`.
pub fn build_fps120_payload(base_va: u64, mailbox_va: u64) -> Result<Vec<u8>, String> {
    let mut blob = decode_hex(FPS120_BLOB_HEX)?;
    if blob.len() != FPS120_BLOB_SIZE {
        return Err(format!(
            "fps120 blob size mismatch: {} != {}",
            blob.len(),
            FPS120_BLOB_SIZE
        ));
    }
    for (off, rel) in FPS120_FIXUPS {
        let va = base_va
            .checked_add(rel)
            .ok_or_else(|| format!("Fixup VA overflow at +{}", off))?;
        blob[off..off + 8].copy_from_slice(&va.to_le_bytes());
    }
    blob[MAILBOX_LITERAL_OFF..MAILBOX_LITERAL_OFF + 8].copy_from_slice(&mailbox_va.to_le_bytes());
    Ok(blob)
}

/// Encode single-word AArch64 `B` from `source_va` to `target_va` (+/- 128 MiB).
pub fn branch_word(source_va: u64, target_va: u64) -> Result<u32, String> {
    encode_arm64_branch(source_va, target_va)
}

/// Map a user FPS value (`60/30/20/15/90/120`) or engine enum (`0..=5`) to `(enum_val, fps_hz)`.
pub fn normalize_target_fps(target: i32) -> Result<(u32, u32), String> {
    match target {
        0 | 60 => Ok((0, 60)),
        1 | 30 => Ok((1, 30)),
        2 | 20 => Ok((2, 20)),
        3 | 15 => Ok((3, 15)),
        4 | 90 => Ok((4, 90)),
        5 | 120 => Ok((5, 120)),
        _ => Err(format!(
            "Unsupported targetFps {}: expected 60/30/20/15/90/120 or enum 0..=5",
            target
        )),
    }
}

/// Exact port of `fps120_runtime.display_refresh_for_enum`.
pub fn display_refresh_for_enum(selected: u32) -> Option<u32> {
    match selected {
        0 | 1 => Some(60),
        4 => Some(90),
        5 => Some(120),
        _ => None,
    }
}

/// Exact port of `fps120_runtime.sticky_fps_target`.
pub fn sticky_fps_target(desired: u32, focused: bool) -> Option<u32> {
    if focused && (desired == 4 || desired == 5) {
        Some(desired)
    } else {
        None
    }
}

/// Parse `/proc/self/maps` text into structured regions (`fps120_runtime.parse_maps`).
#[derive(Debug, Clone)]
pub struct MapRegion {
    pub start: u64,
    pub end: u64,
    pub permissions: String,
    pub offset: u64,
    pub path: String,
}

pub fn parse_proc_maps(text: &str) -> Vec<MapRegion> {
    let mut out = Vec::new();
    for line in text.lines() {
        let mut parts = line.split_whitespace();
        let range = match parts.next() {
            Some(v) => v,
            None => continue,
        };
        let perms = match parts.next() {
            Some(v) => v,
            None => continue,
        };
        let off_hex = match parts.next() {
            Some(v) => v,
            None => continue,
        };
        let _dev = match parts.next() {
            Some(v) => v,
            None => continue,
        };
        let _inode = match parts.next() {
            Some(v) => v,
            None => continue,
        };
        let mut rh = range.splitn(2, '-');
        let (s_hex, e_hex) = match (rh.next(), rh.next()) {
            (Some(a), Some(b)) => (a, b),
            _ => continue,
        };
        let (Ok(start), Ok(end), Ok(offset)) = (
            u64::from_str_radix(s_hex, 16),
            u64::from_str_radix(e_hex, 16),
            u64::from_str_radix(off_hex, 16),
        ) else {
            continue;
        };
        // Reconstruct path (handles paths containing spaces like " (deleted)")
        let path = parts.collect::<Vec<_>>().join(" ");
        out.push(MapRegion {
            start,
            end,
            permissions: perms.to_string(),
            offset,
            path,
        });
    }
    out
}

pub fn find_libue4_base(rows: &[MapRegion]) -> Option<u64> {
    for row in rows {
        let clean = row.path.strip_suffix(" (deleted)").unwrap_or(&row.path);
        if clean.ends_with("/libUE4.so") && row.offset == 0 && row.permissions.contains('r') {
            return Some(row.start);
        }
    }
    None
}

/// Find unmapped gap start addresses within +/-128 MiB of all 5 `fps120` hooks (`_allocate_near`).
pub fn find_near_gaps(rows: &[MapRegion], base: u64, page_size: u64) -> Vec<u64> {
    let min_rva = FPS120_HOOK_SITES.iter().map(|h| h.rva).min().unwrap_or(0);
    let max_rva = FPS120_HOOK_SITES.iter().map(|h| h.rva).max().unwrap_or(0);
    let range = 134_217_728u64;
    let raw_low = (base + max_rva).saturating_sub(range).saturating_add(page_size);
    let high = (base + min_rva)
        .saturating_add(range)
        .saturating_sub(page_size * 2);
    let low = ((raw_low + page_size - 1) / page_size) * page_size;

    let mut sorted: Vec<(u64, u64)> = rows.iter().map(|r| (r.start, r.end)).collect();
    sorted.sort_by_key(|&(s, _)| s);

    let mut cursor = low;
    let mut gaps = Vec::new();
    for (start, end) in sorted {
        if end <= cursor {
            continue;
        }
        if start > cursor && start.min(high).saturating_sub(cursor) >= page_size {
            gaps.push(cursor);
        }
        let aligned_end = ((end + page_size - 1) / page_size) * page_size;
        if aligned_end > cursor {
            cursor = aligned_end;
        }
        if cursor >= high {
            break;
        }
    }
    if high.saturating_sub(cursor) >= page_size {
        gaps.push(cursor);
    }
    gaps.reverse();
    gaps
}

// ---------------------------------------------------------------------------
// Offline ELF File Verification (Host-Testable)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone)]
pub struct Fps120ElfVerify {
    pub build_id: String,
    pub sites_verified: usize,
    pub helpers_verified: usize,
    pub frame_table_verified: bool,
}

pub fn verify_fps120_in_libue4_file(path: &Path) -> Result<Fps120ElfVerify, String> {
    let elf = open_and_verify_libue4_elf(path)?;
    let mut f = File::open(path)
        .map_err(|e| format!("Failed opening {}: {}", path.display(), e))?;

    // Check original 56-byte frame table
    let exp_table = decode_hex(FRAME_TABLE_HEX)?;
    let mut got_table = vec![0u8; exp_table.len()];
    let tbl_foff = elf.rva_to_file_offset(TABLE_ADDRESS_RVA, exp_table.len() as u64)?;
    f.seek(SeekFrom::Start(tbl_foff))
        .map_err(|e| format!("Seek frame table failed: {}", e))?;
    f.read_exact(&mut got_table)
        .map_err(|e| format!("Read frame table failed: {}", e))?;
    if got_table != exp_table {
        return Err("Original 60 FPS frame table mismatch in libUE4.so".to_string());
    }

    // Check all 5 hook sites
    let mut sites_ok = 0usize;
    for site in &FPS120_HOOK_SITES {
        let exp = decode_hex(site.expected_hex)?;
        let mut got = vec![0u8; exp.len()];
        let foff = elf.rva_to_file_offset(site.rva, exp.len() as u64)?;
        f.seek(SeekFrom::Start(foff))
            .map_err(|e| format!("Seek fps120 site {} failed: {}", site.name, e))?;
        f.read_exact(&mut got)
            .map_err(|e| format!("Read fps120 site {} failed: {}", site.name, e))?;
        if got != exp {
            return Err(format!(
                "fps120 site {} (RVA 0x{:x}) bytes mismatch",
                site.name, site.rva
            ));
        }
        sites_ok += 1;
    }

    // Check all 3 helper signatures
    let mut helpers_ok = 0usize;
    for &(rva, exp_hex) in &FPS120_HELPERS {
        let exp = decode_hex(exp_hex)?;
        let mut got = vec![0u8; exp.len()];
        let foff = elf.rva_to_file_offset(rva, exp.len() as u64)?;
        f.seek(SeekFrom::Start(foff))
            .map_err(|e| format!("Seek helper 0x{:x} failed: {}", rva, e))?;
        f.read_exact(&mut got)
            .map_err(|e| format!("Read helper 0x{:x} failed: {}", rva, e))?;
        if got != exp {
            return Err(format!("fps120 helper 0x{:x} bytes mismatch", rva));
        }
        helpers_ok += 1;
    }

    Ok(Fps120ElfVerify {
        build_id: elf.build_id,
        sites_verified: sites_ok,
        helpers_verified: helpers_ok,
        frame_table_verified: true,
    })
}

// ---------------------------------------------------------------------------
// Global Runtime State + Android Live Patcher
// ---------------------------------------------------------------------------

#[derive(Debug, Clone)]
struct Fps120State {
    installed: bool,
    build_id_verified: bool,
    libue4_base: u64,
    trampoline_page: u64,
    mailbox_va: u64,
    target_enum: u32,
    target_fps: u32,
    allow_sticky: bool,
    last_error: String,
    #[cfg(target_os = "android")]
    resident_pages: Vec<(u64, usize)>,
}

impl Default for Fps120State {
    fn default() -> Self {
        Self {
            installed: false,
            build_id_verified: false,
            libue4_base: 0,
            trampoline_page: 0,
            mailbox_va: 0,
            target_enum: 0,
            target_fps: 60,
            allow_sticky: false,
            last_error: String::new(),
            #[cfg(target_os = "android")]
            resident_pages: Vec::new(),
        }
    }
}

fn fps_state() -> &'static Mutex<Fps120State> {
    static STATE: OnceLock<Mutex<Fps120State>> = OnceLock::new();
    STATE.get_or_init(|| Mutex::new(Fps120State::default()))
}

#[cfg(target_os = "android")]
mod android_live {
    use super::*;
    use crate::build_id::{verify_build_note_bytes, LIBUE4_BUILD_NOTE_RVA};
    use std::ffi::c_void;
    use std::sync::atomic::{AtomicU32, Ordering};

    const PROT_READ: i32 = 1;
    const PROT_WRITE: i32 = 2;
    const PROT_EXEC: i32 = 4;
    const MAP_PRIVATE: i32 = 0x02;
    const MAP_ANONYMOUS: i32 = 0x20;
    const MAP_FAILED: usize = usize::MAX;
    const _SC_PAGESIZE: i32 = 39;

    extern "C" {
        fn mmap(
            addr: *mut c_void,
            length: usize,
            prot: i32,
            flags: i32,
            fd: i32,
            offset: i64,
        ) -> *mut c_void;
        fn munmap(addr: *mut c_void, length: usize) -> i32;
        fn mprotect(addr: *mut c_void, len: usize, prot: i32) -> i32;
        fn sysconf(name: i32) -> isize;
    }

    fn get_page_size() -> usize {
        let p = unsafe { sysconf(_SC_PAGESIZE) };
        if p >= 4096 && (p as usize).is_power_of_two() {
            p as usize
        } else {
            4096
        }
    }

    #[cfg(target_arch = "aarch64")]
    unsafe fn flush_icache_range(start: usize, end: usize) {
        let ctr: u64;
        core::arch::asm!("mrs {}, ctr_el0", out(reg) ctr, options(nomem, nostack, preserves_flags));
        let dline = 4usize << ((ctr >> 16) & 0xF);
        let iline = 4usize << (ctr & 0xF);
        let mut p = start & !(dline - 1);
        while p < end {
            core::arch::asm!("dc cvau, {}", in(reg) p, options(nostack, preserves_flags));
            p += dline;
        }
        core::arch::asm!("dsb ish", options(nostack, preserves_flags));
        let mut q = start & !(iline - 1);
        while q < end {
            core::arch::asm!("ic ivau, {}", in(reg) q, options(nostack, preserves_flags));
            q += iline;
        }
        core::arch::asm!("dsb ish; isb", options(nostack, preserves_flags));
    }

    #[cfg(not(target_arch = "aarch64"))]
    unsafe fn flush_icache_range(_start: usize, _end: usize) {}

    fn region_for<'a>(rows: &'a [MapRegion], addr: u64, size: u64) -> Result<&'a MapRegion, String> {
        let end = addr
            .checked_add(size)
            .ok_or_else(|| "Address range overflow".to_string())?;
        for r in rows {
            if r.start <= addr && end <= r.end && r.permissions.contains('r') {
                return Ok(r);
            }
        }
        Err(format!("Address 0x{:x} (+{}) outside readable memory", addr, size))
    }

    unsafe fn read_checked(rows: &[MapRegion], addr: u64, len: usize) -> Result<Vec<u8>, String> {
        region_for(rows, addr, len as u64)?;
        let mut out = vec![0u8; len];
        std::ptr::copy_nonoverlapping(addr as *const u8, out.as_mut_ptr(), len);
        Ok(out)
    }

    fn validate_live(rows: &[MapRegion], base: u64) -> Result<(), String> {
        unsafe {
            let note = read_checked(rows, base + LIBUE4_BUILD_NOTE_RVA, 32)?;
            verify_build_note_bytes(&note)?;

            let exp_tbl = decode_hex(FRAME_TABLE_HEX)?;
            let got_tbl = read_checked(rows, base + TABLE_ADDRESS_RVA, exp_tbl.len())?;
            if got_tbl != exp_tbl {
                return Err(
                    "frame table changed; force-stop the game and remove the old FPS patch"
                        .to_string(),
                );
            }

            for site in FPS120_HOOK_SITES.iter().filter(|s| s.name != "text") {
                let addr = base + site.rva;
                let exp = decode_hex(site.expected_hex)?;
                let reg = region_for(rows, addr, exp.len() as u64)?;
                if !reg.permissions.contains('x') {
                    return Err(format!("native function {} is not executable", site.name));
                }
                let got = read_checked(rows, addr, exp.len())?;
                if got != exp {
                    return Err(format!("native menu function does not match: {}", site.name));
                }
            }

            for &(rva, exp_hex) in &FPS120_HELPERS {
                let exp = decode_hex(exp_hex)?;
                let got = read_checked(rows, base + rva, exp.len())?;
                if got != exp {
                    return Err(format!("native allocator/helper 0x{:x} does not match", rva));
                }
            }
        }
        Ok(())
    }

    fn allocate_near_page(rows: &[MapRegion], base: u64, page_size: usize) -> Result<u64, String> {
        let gaps = find_near_gaps(rows, base, page_size as u64);
        for hint in gaps {
            let p = unsafe {
                mmap(
                    hint as *mut c_void,
                    page_size,
                    PROT_READ | PROT_WRITE,
                    MAP_PRIVATE | MAP_ANONYMOUS,
                    -1,
                    0,
                )
            };
            if p.is_null() || (p as usize) == MAP_FAILED {
                continue;
            }
            let page_va = p as u64;
            let mut all_ok = true;
            for site in FPS120_HOOK_SITES.iter().filter(|s| s.name != "text") {
                if branch_word(base + site.rva, page_va + site.blob_offset as u64).is_err() {
                    all_ok = false;
                    break;
                }
            }
            if all_ok {
                return Ok(page_va);
            }
            unsafe {
                munmap(p, page_size);
            }
        }
        Err("no free nearby page for atomic fps120 hooks".to_string())
    }

    pub fn write_mailbox_live(mailbox_va: u64, desired: u32, allow: bool) {
        if mailbox_va == 0 {
            return;
        }
        unsafe {
            let p_des = &*((mailbox_va + MAILBOX_DESIRED_OFF as u64) as *const AtomicU32);
            let p_allow = &*((mailbox_va + MAILBOX_ALLOW_OFF as u64) as *const AtomicU32);
            p_des.store(desired, Ordering::Release);
            p_allow.store(if allow { 1 } else { 0 }, Ordering::Release);
        }
    }

    pub fn read_mailbox_live(mailbox_va: u64) -> Option<(u32, u32, u32)> {
        if mailbox_va == 0 {
            return None;
        }
        unsafe {
            let p_des = &*((mailbox_va + MAILBOX_DESIRED_OFF as u64) as *const AtomicU32);
            let p_allow = &*((mailbox_va + MAILBOX_ALLOW_OFF as u64) as *const AtomicU32);
            let p_seq = &*((mailbox_va + MAILBOX_SEQ_OFF as u64) as *const AtomicU32);
            Some((
                p_des.load(Ordering::Acquire),
                p_allow.load(Ordering::Acquire),
                p_seq.load(Ordering::Acquire),
            ))
        }
    }

    pub fn hooks_intact_live(base: u64, page_va: u64) -> bool {
        if base == 0 || page_va == 0 {
            return false;
        }
        let Ok(maps_txt) = std::fs::read_to_string("/proc/self/maps") else {
            return false;
        };
        let rows = parse_proc_maps(&maps_txt);
        for site in FPS120_HOOK_SITES.iter().filter(|s| s.name != "text") {
            let addr = base + site.rva;
            let Ok(word) = branch_word(addr, page_va + site.blob_offset as u64) else {
                return false;
            };
            let Ok(got) = (unsafe { read_checked(&rows, addr, 4) }) else {
                return false;
            };
            if got != word.to_le_bytes() {
                return false;
            }
        }
        crate::text_hooks::is_text_hook_intact()
    }

    pub fn read_observed_engine_enum(base: u64) -> Option<u32> {
        if base == 0 {
            return None;
        }
        let maps_txt = std::fs::read_to_string("/proc/self/maps").ok()?;
        let rows = parse_proc_maps(&maps_txt);
        let b = unsafe { read_checked(&rows, base + ENGINE_ENUM_RVA, 4).ok()? };
        Some(u32::from_le_bytes([b[0], b[1], b[2], b[3]]))
    }

    pub fn apply_engine_fps_live(base: u64, desired: u32) -> bool {
        if base == 0 {
            return false;
        }
        let Ok(maps_txt) = std::fs::read_to_string("/proc/self/maps") else {
            return false;
        };
        let rows = parse_proc_maps(&maps_txt);
        if region_for(&rows, base + SETTINGS_SINGLETON_RVA, 4).is_err()
            || region_for(&rows, base + ENGINE_FPS_SETTER_RVA, 4).is_err()
        {
            return false;
        }
        unsafe {
            let get_singleton: extern "C" fn() -> *const u8 =
                std::mem::transmute((base + SETTINGS_SINGLETON_RVA) as usize);
            let singleton = get_singleton();
            if singleton.is_null() {
                return false;
            }
            let subobj_ptr = *(singleton.add(72) as *const *mut u8);
            if subobj_ptr.is_null() {
                return false;
            }
            *subobj_ptr.add(FPS_SETTING_OFFSET) = desired as u8;
            let setter: extern "C" fn(u32, u32) =
                std::mem::transmute((base + ENGINE_FPS_SETTER_RVA) as usize);
            setter(desired, 1);
            true
        }
    }

    pub fn install_live(state: &mut Fps120State, desired_enum: u32, target_fps: u32) -> Result<(), String> {
        if state.installed && hooks_intact_live(state.libue4_base, state.trampoline_page) {
            let allow = desired_enum == 4 || desired_enum == 5;
            write_mailbox_live(state.mailbox_va, desired_enum, allow);
            state.target_enum = desired_enum;
            state.target_fps = target_fps;
            state.allow_sticky = allow;
            return Ok(());
        }

        let maps_txt = std::fs::read_to_string("/proc/self/maps")
            .map_err(|e| format!("Failed reading /proc/self/maps: {}", e))?;
        let rows = parse_proc_maps(&maps_txt);
        let base = find_libue4_base(&rows)
            .ok_or_else(|| "libUE4.so not mapped in /proc/self/maps".to_string())?;

        validate_live(&rows, base)?;
        let page_size = get_page_size();

        let mailbox_ptr = unsafe {
            mmap(
                std::ptr::null_mut(),
                page_size,
                PROT_READ | PROT_WRITE,
                MAP_PRIVATE | MAP_ANONYMOUS,
                -1,
                0,
            )
        };
        if mailbox_ptr.is_null() || (mailbox_ptr as usize) == MAP_FAILED {
            return Err("unable to allocate fps mailbox".to_string());
        }
        let mailbox_va = mailbox_ptr as u64;

        let blob = match build_fps120_payload(base, mailbox_va) {
            Ok(b) if b.len() <= page_size => b,
            Ok(_) => {
                unsafe { munmap(mailbox_ptr, page_size); }
                return Err("native payload exceeds one page".to_string());
            }
            Err(e) => {
                unsafe { munmap(mailbox_ptr, page_size); }
                return Err(e);
            }
        };

        let page_va = match allocate_near_page(&rows, base, page_size) {
            Ok(p) => p,
            Err(e) => {
                unsafe { munmap(mailbox_ptr, page_size); }
                return Err(e);
            }
        };

        unsafe {
            std::ptr::copy_nonoverlapping(blob.as_ptr(), page_va as *mut u8, blob.len());
            if mprotect(page_va as *mut c_void, page_size, PROT_READ | PROT_EXEC) != 0 {
                munmap(page_va as *mut c_void, page_size);
                munmap(mailbox_ptr, page_size);
                return Err("executable menu page refused".to_string());
            }
            flush_icache_range(page_va as usize, page_va as usize + blob.len());
        }

        // Write initial desired target into mailbox before hooking
        let allow = desired_enum == 4 || desired_enum == 5;
        write_mailbox_live(mailbox_va, desired_enum, allow);

        // Ensure unified GetLocalizedText (0x03BBF130) serves 90/120 FPS strings cleanly
        if let Err(e) = crate::text_hooks::register_namespace_and_ensure_hooked(
            "fps120",
            &fps120_text_entries(),
        ) {
            unsafe {
                munmap(page_va as *mut c_void, page_size);
                munmap(mailbox_ptr, page_size);
            }
            return Err(e);
        }

        // Collect unique code pages and original protections for the 4 FPS-specific sites
        let mut prots: Vec<(u64, i32)> = Vec::new();
        for site in FPS120_HOOK_SITES.iter().filter(|s| s.name != "text") {
            let addr = base + site.rva;
            let code_page = addr - (addr % page_size as u64);
            if !prots.iter().any(|&(p, _)| p == code_page) {
                let reg = region_for(&rows, addr, 4)?;
                let mut old = PROT_READ | PROT_EXEC;
                if reg.permissions.contains('w') {
                    old |= PROT_WRITE;
                }
                prots.push((code_page, old));
            }
        }

        let mut changed: Vec<(u64, u32)> = Vec::new();
        let mut err_msg: Option<String> = None;

        // Make code pages writable
        for &(code_page, old) in &prots {
            if unsafe { mprotect(code_page as *mut c_void, page_size, old | PROT_WRITE) } != 0 {
                err_msg = Some(format!("native menu page 0x{:x} is protected", code_page));
                break;
            }
        }

        if err_msg.is_none() {
            for name in FPS120_CORE_INSTALL_ORDER {
                let site = FPS120_HOOK_SITES.iter().find(|s| s.name == name).unwrap();
                let addr = base + site.rva;
                let exp_bytes = decode_hex(site.expected_hex).unwrap();
                let orig_word = u32::from_le_bytes([exp_bytes[0], exp_bytes[1], exp_bytes[2], exp_bytes[3]]);
                let cur = unsafe { read_checked(&rows, addr, 4) };
                if cur.ok().as_deref() != Some(&exp_bytes[..4]) {
                    err_msg = Some(format!("native menu {} changed during installation", name));
                    break;
                }
                let word = match branch_word(addr, page_va + site.blob_offset as u64) {
                    Ok(w) => w,
                    Err(e) => {
                        err_msg = Some(e);
                        break;
                    }
                };
                unsafe {
                    let slot = &*(addr as *const AtomicU32);
                    slot.store(word, Ordering::Release);
                    changed.push((addr, orig_word));
                    flush_icache_range(addr as usize, addr as usize + 4);
                    if slot.load(Ordering::Acquire) != word {
                        err_msg = Some(format!("native hook {} verification failed", name));
                        break;
                    }
                }
            }
        }

        if let Some(err) = err_msg {
            let _ = crate::text_hooks::update_namespace_if_installed("fps120", &[]);
            // Rollback in reverse order
            let mut rollback_ok = true;
            for &(addr, orig_word) in changed.iter().rev() {
                unsafe {
                    let slot = &*(addr as *const AtomicU32);
                    slot.store(orig_word, Ordering::Release);
                    flush_icache_range(addr as usize, addr as usize + 4);
                    if slot.load(Ordering::Acquire) != orig_word {
                        rollback_ok = false;
                    }
                }
            }
            for &(code_page, old) in &prots {
                unsafe {
                    let _ = mprotect(code_page as *mut c_void, page_size, old);
                }
            }
            if rollback_ok {
                unsafe {
                    munmap(page_va as *mut c_void, page_size);
                    munmap(mailbox_ptr, page_size);
                }
            } else {
                state.resident_pages.push((page_va, page_size));
                state.resident_pages.push((mailbox_va, page_size));
            }
            return Err(err);
        }

        // Restore original page protections
        let mut restore_failed = false;
        for &(code_page, old) in &prots {
            if unsafe { mprotect(code_page as *mut c_void, page_size, old) } != 0 {
                restore_failed = true;
            }
        }
        state.resident_pages.push((page_va, page_size));
        state.resident_pages.push((mailbox_va, page_size));
        if restore_failed {
            return Err("could not restore native page protection".to_string());
        }

        // Verify original 60 FPS frame table remains intact
        let exp_tbl = decode_hex(FRAME_TABLE_HEX)?;
        let got_tbl = unsafe { read_checked(&rows, base + TABLE_ADDRESS_RVA, exp_tbl.len())? };
        if got_tbl != exp_tbl {
            return Err("original 60 FPS table was changed by another module".to_string());
        }

        state.installed = true;
        state.build_id_verified = true;
        state.libue4_base = base;
        state.trampoline_page = page_va;
        state.mailbox_va = mailbox_va;
        state.target_enum = desired_enum;
        state.target_fps = target_fps;
        state.allow_sticky = allow;
        state.last_error.clear();
        Ok(())
    }
}

/// Install the 5-site `fps120` hook engine and configure initial target FPS (`60/30/90/120` or `0..=5`).
pub fn install_fps120_hooks_json(target_fps: i32) -> String {
    let eff = if target_fps == 0 { 120 } else { target_fps };
    let (desired_enum, fps_hz) = match normalize_target_fps(eff) {
        Ok(pair) => pair,
        Err(e) => {
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("error".into(), JsonValue::Str(e)),
            ])
            .to_json_string();
        }
    };

    let mut st = match fps_state().lock() {
        Ok(g) => g,
        Err(_) => {
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("error".into(), JsonValue::Str("fps120 state lock poisoned".into())),
            ])
            .to_json_string();
        }
    };

    #[cfg(target_os = "android")]
    {
        match android_live::install_live(&mut st, desired_enum, fps_hz) {
            Ok(()) => {
                return status_json_from_state(&st, true);
            }
            Err(e) => {
                st.last_error = e.clone();
                return JsonValue::Object(vec![
                    ("ok".into(), JsonValue::Bool(false)),
                    ("installed".into(), JsonValue::Bool(st.installed)),
                    ("error".into(), JsonValue::Str(e)),
                ])
                .to_json_string();
            }
        }
    }

    #[cfg(not(target_os = "android"))]
    {
        st.target_enum = desired_enum;
        st.target_fps = fps_hz;
        st.allow_sticky = desired_enum == 4 || desired_enum == 5;
        st.last_error = "Host build: live /proc/self/maps libUE4.so patching requires Android arm64-v8a".to_string();
        JsonValue::Object(vec![
            ("ok".into(), JsonValue::Bool(false)),
            ("installed".into(), JsonValue::Bool(false)),
            ("host_only".into(), JsonValue::Bool(true)),
            ("target_fps".into(), JsonValue::Uint(fps_hz as u64)),
            ("target_enum".into(), JsonValue::Uint(desired_enum as u64)),
            ("expected_build_id".into(), JsonValue::Str(LIBUE4_EXPECTED_BUILD_ID_HEX.to_string())),
            ("error".into(), JsonValue::Str(st.last_error.clone())),
        ])
        .to_json_string()
    }
}

/// Update target FPS at runtime (`60/30/20/15/90/120` or enum `0..=5`) via mailbox + engine setter.
pub fn set_target_fps_json(target_fps: i32) -> String {
    let (desired_enum, fps_hz) = match normalize_target_fps(target_fps) {
        Ok(pair) => pair,
        Err(e) => {
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("error".into(), JsonValue::Str(e)),
            ])
            .to_json_string();
        }
    };

    let mut st = match fps_state().lock() {
        Ok(g) => g,
        Err(_) => {
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("error".into(), JsonValue::Str("fps120 state lock poisoned".into())),
            ])
            .to_json_string();
        }
    };

    let allow = desired_enum == 4 || desired_enum == 5;
    st.target_enum = desired_enum;
    st.target_fps = fps_hz;
    st.allow_sticky = allow;

    #[cfg(target_os = "android")]
    {
        if !st.installed {
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("installed".into(), JsonValue::Bool(false)),
                ("target_fps".into(), JsonValue::Uint(fps_hz as u64)),
                ("target_enum".into(), JsonValue::Uint(desired_enum as u64)),
                ("error".into(), JsonValue::Str("fps120 hooks not installed yet".into())),
            ])
            .to_json_string();
        }
        android_live::write_mailbox_live(st.mailbox_va, desired_enum, allow);
        let applied_engine = android_live::apply_engine_fps_live(st.libue4_base, desired_enum);
        let mut fields = status_fields_from_state(&st, true);
        fields.push(("applied_engine_setter".into(), JsonValue::Bool(applied_engine)));
        return JsonValue::Object(fields).to_json_string();
    }

    #[cfg(not(target_os = "android"))]
    {
        JsonValue::Object(vec![
            ("ok".into(), JsonValue::Bool(true)),
            ("installed".into(), JsonValue::Bool(false)),
            ("host_only".into(), JsonValue::Bool(true)),
            ("target_fps".into(), JsonValue::Uint(fps_hz as u64)),
            ("target_enum".into(), JsonValue::Uint(desired_enum as u64)),
            ("allow_sticky".into(), JsonValue::Bool(allow)),
            (
                "display_refresh_hz".into(),
                display_refresh_for_enum(desired_enum)
                    .map(|hz| JsonValue::Uint(hz as u64))
                    .unwrap_or(JsonValue::Null),
            ),
        ])
        .to_json_string()
    }
}

fn status_fields_from_state(st: &Fps120State, ok: bool) -> Vec<(String, JsonValue)> {
    #[cfg(target_os = "android")]
    let intact = st.installed && android_live::hooks_intact_live(st.libue4_base, st.trampoline_page);
    #[cfg(not(target_os = "android"))]
    let intact = false;

    #[cfg(target_os = "android")]
    let mb = android_live::read_mailbox_live(st.mailbox_va);
    #[cfg(not(target_os = "android"))]
    let mb: Option<(u32, u32, u32)> = None;

    #[cfg(target_os = "android")]
    let obs_enum = android_live::read_observed_engine_enum(st.libue4_base);
    #[cfg(not(target_os = "android"))]
    let obs_enum: Option<u32> = None;

    vec![
        ("ok".into(), JsonValue::Bool(ok)),
        ("installed".into(), JsonValue::Bool(st.installed)),
        ("hooks_intact".into(), JsonValue::Bool(intact)),
        ("build_id_verified".into(), JsonValue::Bool(st.build_id_verified)),
        ("expected_build_id".into(), JsonValue::Str(LIBUE4_EXPECTED_BUILD_ID_HEX.to_string())),
        ("target_fps".into(), JsonValue::Uint(st.target_fps as u64)),
        ("target_enum".into(), JsonValue::Uint(st.target_enum as u64)),
        ("allow_sticky".into(), JsonValue::Bool(st.allow_sticky)),
        (
            "display_refresh_hz".into(),
            display_refresh_for_enum(st.target_enum)
                .map(|hz| JsonValue::Uint(hz as u64))
                .unwrap_or(JsonValue::Null),
        ),
        ("libue4_base".into(), JsonValue::Str(format!("0x{:x}", st.libue4_base))),
        ("trampoline_page".into(), JsonValue::Str(format!("0x{:x}", st.trampoline_page))),
        ("mailbox_va".into(), JsonValue::Str(format!("0x{:x}", st.mailbox_va))),
        (
            "mailbox_desired".into(),
            mb.map(|m| JsonValue::Uint(m.0 as u64)).unwrap_or(JsonValue::Null),
        ),
        (
            "mailbox_allow".into(),
            mb.map(|m| JsonValue::Uint(m.1 as u64)).unwrap_or(JsonValue::Null),
        ),
        (
            "mailbox_seq".into(),
            mb.map(|m| JsonValue::Uint(m.2 as u64)).unwrap_or(JsonValue::Null),
        ),
        (
            "observed_engine_enum".into(),
            obs_enum.map(|e| JsonValue::Uint(e as u64)).unwrap_or(JsonValue::Null),
        ),
        ("hook_site_count".into(), JsonValue::Uint(FPS120_HOOK_SITES.len() as u64)),
        ("last_error".into(), JsonValue::Str(st.last_error.clone())),
    ]
}

#[allow(dead_code)]
fn status_json_from_state(st: &Fps120State, ok: bool) -> String {
    JsonValue::Object(status_fields_from_state(st, ok)).to_json_string()
}

/// Query current `fps120` hook engine status as JSON.
pub fn get_fps120_status_json() -> String {
    match fps_state().lock() {
        Ok(st) => status_json_from_state(&st, true),
        Err(_) => JsonValue::Object(vec![
            ("ok".into(), JsonValue::Bool(false)),
            ("error".into(), JsonValue::Str("fps120 state lock poisoned".into())),
        ])
        .to_json_string(),
    }
}
