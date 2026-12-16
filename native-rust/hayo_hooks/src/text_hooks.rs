//! Unified `GetLocalizedText` (`RVA 0x03BBF130`) ARM64 Text Override Dispatcher.
//!
//! Shared cleanly across `fps120_hooks` (synthetic IDs `0x7F000090` / `0x7F000120`)
//! and `skill_hooks` (Custom Hybrid Skill `name_text_id` & `desc_text_id` overrides),
//! with ZERO hook-site collision regardless of install order or whether `fps120` is enabled.
//!
//! Provenance (verified directly on `libUE4.so` v11.1.1 Build-ID `9068c18632a8023ad3e9c6faf3fe92d9`):
//! - `GetLocalizedText`: RVA `0x03BBF130`, FileOff `0x03BBB130`, orig word `0xD10643FF` (`sub sp, sp, #0x190`),
//!   resume `0x03BBF134`. Signature: `FString* GetLocalizedText(u32 text_id /*w0*/, FString* out /*x1*/)`.
//! - `FMemory::Realloc` helper: RVA `0x042CCA20` (`void* Realloc(void* old, usize bytes, u32 align)`).

use std::collections::BTreeMap;
use std::sync::{Mutex, OnceLock};

use hayo_native::arm64_hook::decode_hex;

use crate::arm64_asm::{Arm64Asm, COND_EQ, COND_HI, COND_NE};

pub const GET_LOCALIZED_TEXT_RVA: u64 = 0x03BB_F130;
pub const GET_LOCALIZED_TEXT_RESUME_RVA: u64 = 0x03BB_F134;
pub const GET_LOCALIZED_TEXT_ORIG_WORD: u32 = 0xD106_43FF; // sub sp, sp, #0x190
pub const GET_LOCALIZED_TEXT_EXPECTED_HEX: &str =
    "ff4306d1fd7b14a9fcab00f9f85f16a9f65717a9f44f18a9fd03059157d03bd5";

pub const UE4_REALLOC_HELPER_RVA: u64 = 0x042C_CA20;
pub const UE4_REALLOC_EXPECTED_HEX: &str =
    "ffc300d1fd7b02a9fd830091c9b80290e303022ae20301aae10300aa29e147f9";

pub const MAX_TEXT_OVERRIDE_ENTRIES: usize = 32;
pub const TEXT_POOL_U16_CAP: usize = 3584; // 7,168 bytes UTF-16LE pool per bank

/// 16-byte entry inside `TextOverrideBank`.
#[repr(C)]
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct TextOverrideEntry {
    pub text_id: u32,   // +0x00
    pub utf16_len: u32, // +0x04: code units INCLUDING trailing NUL (0x0000)
    pub utf16_off: u32, // +0x08: byte offset from start of TextOverrideBank
    pub flags: u32,     // +0x0C: reserved (1 = active)
}

/// 7,696-byte double-buffered RW text override bank (read lock-free by ARM64 trampoline).
#[repr(C)]
#[derive(Clone)]
pub struct TextOverrideBank {
    pub count: u32,                                         // +0x000
    pub generation: u32,                                    // +0x004
    pub reserved: [u32; 2],                                 // +0x008
    pub entries: [TextOverrideEntry; MAX_TEXT_OVERRIDE_ENTRIES], // +0x010..+0x210 (512 B)
    pub utf16_pool: [u16; TEXT_POOL_U16_CAP],               // +0x210..+0x1E10 (7,168 B)
}

pub const TEXT_BANK_ENTRIES_OFF: u32 = 16;
pub const TEXT_BANK_POOL_OFF: u32 = 16 + (MAX_TEXT_OVERRIDE_ENTRIES as u32) * 16; // 528 (0x210)
pub const TEXT_BANK_SIZE: usize = std::mem::size_of::<TextOverrideBank>(); // 7,696 B

/// 16 KiB RW control page holding atomic `active_bank_va` + two `TextOverrideBank` slots.
#[repr(C)]
pub struct TextControlRegion {
    pub active_bank_va: u64, // +0x0000 (AtomicU64)
    pub generation: u32,     // +0x0008
    pub _pad: [u8; 52],      // pad to 64 B
    pub slot0: TextOverrideBank,
    pub slot1: TextOverrideBank,
}

pub const TEXT_CTRL_REGION_SIZE: usize = std::mem::size_of::<TextControlRegion>();

impl Default for TextOverrideBank {
    fn default() -> Self {
        Self {
            count: 0,
            generation: 0,
            reserved: [0; 2],
            entries: [TextOverrideEntry::default(); MAX_TEXT_OVERRIDE_ENTRIES],
            utf16_pool: [0u16; TEXT_POOL_U16_CAP],
        }
    }
}

/// Encode `(text_id, utf8_str)` pairs into a `TextOverrideBank`.
/// Deterministic order (sorted by `text_id`). Truncates individual strings safely if needed.
pub fn build_text_override_bank(
    entries: &[(u32, String)],
    generation: u32,
) -> Result<TextOverrideBank, String> {
    if entries.len() > MAX_TEXT_OVERRIDE_ENTRIES {
        return Err(format!(
            "Too many text overrides ({} > max {})",
            entries.len(),
            MAX_TEXT_OVERRIDE_ENTRIES
        ));
    }
    let mut bank = TextOverrideBank::default();
    bank.generation = generation;
    let mut pool_u16_cursor = 0usize;

    for (i, (text_id, text)) in entries.iter().enumerate() {
        let mut units: Vec<u16> = text.encode_utf16().collect();
        // Enforce NUL termination and reasonable per-string cap (255 code units incl. NUL)
        if units.len() > 254 {
            units.truncate(254);
        }
        units.push(0u16);
        let need = units.len();
        if pool_u16_cursor + need > TEXT_POOL_U16_CAP {
            return Err(format!(
                "Text override UTF-16 pool overflow at text_id 0x{:08x}",
                text_id
            ));
        }
        let byte_off = TEXT_BANK_POOL_OFF + (pool_u16_cursor * 2) as u32;
        bank.utf16_pool[pool_u16_cursor..pool_u16_cursor + need].copy_from_slice(&units);
        bank.entries[i] = TextOverrideEntry {
            text_id: *text_id,
            utf16_len: need as u32,
            utf16_off: byte_off,
            flags: 1,
        };
        pool_u16_cursor += need;
    }
    bank.count = entries.len() as u32;
    Ok(bank)
}

/// Assemble the position-independent AArch64 trampoline for `GetLocalizedText` (`RVA 0x03BBF130`).
///
/// Arguments on entry: `w0 = text_id`, `x1 = FString* out`.
/// Wait-free reads `ctrl_active_bank_ptr_va` (`LDAR`) -> scans `bank.entries[0..count]`:
/// - On hit: allocates UTF-16LE buffer via UE4 `FMemory::Realloc (base + 0x042CCA20)`, copies
///   code units + NUL, stores `{Data, ArrayNum, ArrayMax}` into `*x1`, returns `x0 = x1`.
/// - On miss: executes exact displaced `sub sp, sp, #0x190` and branches to `base + 0x03BBF134`.
pub fn build_unified_text_trampoline(
    base_va: u64,
    ctrl_active_bank_ptr_va: u64,
) -> Result<Vec<u8>, String> {
    let resume_va = base_va
        .checked_add(GET_LOCALIZED_TEXT_RESUME_RVA)
        .ok_or_else(|| "GetLocalizedText resume VA overflow".to_string())?;
    let realloc_va = base_va
        .checked_add(UE4_REALLOC_HELPER_RVA)
        .ok_or_else(|| "UE4 Realloc VA overflow".to_string())?;

    let mut a = Arm64Asm::new();

    // 1. Atomic acquire load of active TextOverrideBank*
    a.ldr_lit_x(8, "lit_ctrl_ptr");
    a.ldar_x(9, 8); // x9 = active TextOverrideBank*
    a.cbz_x(9, "fallback");

    // 2. Load count and bounds-check [1..=MAX_TEXT_OVERRIDE_ENTRIES]
    a.ldr_w_uimm(10, 9, 0); // w10 = bank->count
    a.cbz_w(10, "fallback");
    a.cmp_w_imm(10, MAX_TEXT_OVERRIDE_ENTRIES as u32);
    a.b_cond(COND_HI, "fallback");

    // 3. Linear scan bank->entries[0..count]
    a.add_x_imm(11, 9, TEXT_BANK_ENTRIES_OFF);
    a.label("scan_loop");
    a.ldr_w_uimm(12, 11, 0); // w12 = entry.text_id
    a.cmp_w_reg(12, 0);      // compare with w0
    a.b_cond(COND_EQ, "found");
    a.add_x_imm(11, 11, 16);
    a.subs_w_imm(10, 10, 1);
    a.b_cond(COND_NE, "scan_loop");

    // 4. Fallback: exact displaced instruction + jump to GetLocalizedText + 4
    a.label("fallback");
    a.emit(GET_LOCALIZED_TEXT_ORIG_WORD); // sub sp, sp, #0x190
    a.ldr_lit_x(16, "lit_resume_va");
    a.br(16);

    // 5. Found: populate FString* out (x1) via FMemory::Realloc (0x042CCA20)
    a.label("found");
    a.ldr_w_uimm(12, 11, 4); // w12 = utf16_len (incl. NUL)
    a.cbz_w(12, "fallback");
    a.ldr_w_uimm(13, 11, 8); // w13 = utf16_off (zero-extended into x13)
    a.add_x_reg(10, 9, 13);  // x10 = bank_base + utf16_off

    a.stp_x_pre(29, 30, 31, -0x30);
    a.stp_x_signed(20, 19, 31, 0x10);
    a.str_x_uimm(21, 31, 0x20);

    a.mov_x_reg(19, 1);  // x19 = FString* out
    a.mov_x_reg(20, 10); // x20 = src u16*
    a.mov_w_reg(21, 12); // w21 = count (zero-extended into x21)
    a.cbz_x(19, "done_null");

    a.ldr_x_uimm(0, 19, 0); // x0 = out->Data (old buffer)
    a.lsl_x_1(1, 21);       // x1 = count * 2 bytes
    a.mov_w_reg(2, 31);     // w2 = 0 (alignment)
    a.ldr_lit_x(16, "lit_realloc_va");
    a.blr(16);
    a.cbz_x(0, "done_ret"); // if Realloc returned null, preserve *out

    a.mov_x_reg(9, 0);   // x9 = dst u16*
    a.mov_x_reg(10, 20); // x10 = src u16*
    a.mov_w_reg(11, 21); // w11 = remaining u16 units
    a.label("copy_loop");
    a.ldrh_post(12, 10, 2);
    a.strh_post(12, 9, 2);
    a.subs_w_imm(11, 11, 1);
    a.b_cond(COND_NE, "copy_loop");

    a.str_x_uimm(0, 19, 0);         // out->Data = new_buf
    a.stp_w_signed(21, 21, 19, 8);  // out->ArrayNum = count, out->ArrayMax = count

    a.label("done_ret");
    a.mov_x_reg(0, 19); // return FString* out

    a.label("done_null");
    a.ldr_x_uimm(21, 31, 0x20);
    a.ldp_x_signed(20, 19, 31, 0x10);
    a.ldp_x_post(29, 30, 31, 0x30);
    a.ret();

    // 6. 8-byte aligned literal pool
    a.literal_u64("lit_ctrl_ptr", ctrl_active_bank_ptr_va);
    a.literal_u64("lit_resume_va", resume_va);
    a.literal_u64("lit_realloc_va", realloc_va);

    a.finish()
}

// ---------------------------------------------------------------------------
// Global Namespace Registry & Shared Singleton State
// ---------------------------------------------------------------------------

#[derive(Debug, Default)]
struct UnifiedTextState {
    installed: bool,
    #[allow(dead_code)]
    libue4_base: u64,
    trampoline_page: u64,
    ctrl_region_va: u64,
    #[allow(dead_code)]
    ctrl_region_len: usize,
    #[allow(dead_code)]
    active_slot: usize, // 0 or 1
    generation: u32,
    namespaces: BTreeMap<String, Vec<(u32, String)>>,
    #[cfg(target_os = "android")]
    resident_pages: Vec<(u64, usize)>,
}

impl UnifiedTextState {
    fn merged_entries(&self) -> Vec<(u32, String)> {
        let mut by_id: BTreeMap<u32, String> = BTreeMap::new();
        for entries in self.namespaces.values() {
            for (id, text) in entries {
                by_id.insert(*id, text.clone());
            }
        }
        by_id.into_iter().collect()
    }
}

fn text_state() -> &'static Mutex<UnifiedTextState> {
    static STATE: OnceLock<Mutex<UnifiedTextState>> = OnceLock::new();
    STATE.get_or_init(|| Mutex::new(UnifiedTextState::default()))
}

/// Snapshot of registered unified text overrides (host + Android).
#[derive(Debug, Clone)]
pub struct UnifiedTextStatus {
    pub installed: bool,
    pub intact: bool,
    pub total_entries: usize,
    pub generation: u32,
    pub trampoline_page: u64,
    pub ctrl_region_va: u64,
    pub namespaces: Vec<(String, usize)>,
}

pub fn get_text_status() -> UnifiedTextStatus {
    let Ok(st) = text_state().lock() else {
        return UnifiedTextStatus {
            installed: false,
            intact: false,
            total_entries: 0,
            generation: 0,
            trampoline_page: 0,
            ctrl_region_va: 0,
            namespaces: Vec::new(),
        };
    };
    #[cfg(target_os = "android")]
    let intact = st.installed && android_live::is_intact_live(st.libue4_base, st.trampoline_page);
    #[cfg(not(target_os = "android"))]
    let intact = false;

    UnifiedTextStatus {
        installed: st.installed,
        intact,
        total_entries: st.merged_entries().len(),
        generation: st.generation,
        trampoline_page: st.trampoline_page,
        ctrl_region_va: st.ctrl_region_va,
        namespaces: st
            .namespaces
            .iter()
            .map(|(k, v)| (k.clone(), v.len()))
            .collect(),
    }
}

pub fn is_text_hook_intact() -> bool {
    get_text_status().intact
}

/// Update entries for a logical namespace (`"fps120"` or `"custom_skills"`).
/// On Android, installs the single `0x03BBF130` hook if not already installed, then
/// publishes the merged double-buffered `TextOverrideBank` wait-free.
/// On host, validates and updates the merged registry without touching process memory.
pub fn register_namespace_and_ensure_hooked(
    namespace: &str,
    entries: &[(u32, String)],
) -> Result<UnifiedTextStatus, String> {
    let mut st = text_state()
        .lock()
        .map_err(|_| "UnifiedTextState lock poisoned".to_string())?;

    let prev = st.namespaces.insert(namespace.to_string(), entries.to_vec());
    let merged = st.merged_entries();
    let next_gen = st.generation.wrapping_add(1).max(1);
    let bank = match build_text_override_bank(&merged, next_gen) {
        Ok(b) => b,
        Err(e) => {
            if let Some(old) = prev {
                st.namespaces.insert(namespace.to_string(), old);
            } else {
                st.namespaces.remove(namespace);
            }
            return Err(e);
        }
    };

    #[cfg(target_os = "android")]
    {
        android_live::ensure_installed_and_publish(&mut st, &bank, next_gen)?;
    }
    #[cfg(not(target_os = "android"))]
    {
        let _ = bank;
        st.generation = next_gen;
    }

    #[cfg(target_os = "android")]
    let intact = st.installed && android_live::is_intact_live(st.libue4_base, st.trampoline_page);
    #[cfg(not(target_os = "android"))]
    let intact = false;

    Ok(UnifiedTextStatus {
        installed: st.installed,
        intact,
        total_entries: merged.len(),
        generation: st.generation,
        trampoline_page: st.trampoline_page,
        ctrl_region_va: st.ctrl_region_va,
        namespaces: st
            .namespaces
            .iter()
            .map(|(k, v)| (k.clone(), v.len()))
            .collect(),
    })
}

/// Update an already-registered namespace's entries WITHOUT installing the hook if not yet installed.
pub fn update_namespace_if_installed(
    namespace: &str,
    entries: &[(u32, String)],
) -> Result<UnifiedTextStatus, String> {
    let mut st = text_state()
        .lock()
        .map_err(|_| "UnifiedTextState lock poisoned".to_string())?;

    let prev = st.namespaces.insert(namespace.to_string(), entries.to_vec());
    let merged = st.merged_entries();
    let next_gen = st.generation.wrapping_add(1).max(1);
    let bank = match build_text_override_bank(&merged, next_gen) {
        Ok(b) => b,
        Err(e) => {
            if let Some(old) = prev {
                st.namespaces.insert(namespace.to_string(), old);
            } else {
                st.namespaces.remove(namespace);
            }
            return Err(e);
        }
    };

    #[cfg(target_os = "android")]
    {
        if st.installed && st.ctrl_region_va != 0 {
            android_live::publish_bank_live(&mut st, &bank, next_gen);
        } else {
            st.generation = next_gen;
        }
    }
    #[cfg(not(target_os = "android"))]
    {
        let _ = bank;
        st.generation = next_gen;
    }

    #[cfg(target_os = "android")]
    let intact = st.installed && android_live::is_intact_live(st.libue4_base, st.trampoline_page);
    #[cfg(not(target_os = "android"))]
    let intact = false;

    Ok(UnifiedTextStatus {
        installed: st.installed,
        intact,
        total_entries: merged.len(),
        generation: st.generation,
        trampoline_page: st.trampoline_page,
        ctrl_region_va: st.ctrl_region_va,
        namespaces: st
            .namespaces
            .iter()
            .map(|(k, v)| (k.clone(), v.len()))
            .collect(),
    })
}

/// Helper to read and validate `GetLocalizedText` (`0x03BBF130`) + `FMemory::Realloc` (`0x042CCA20`)
/// against an offline `libUE4.so` file.
pub fn verify_text_hook_in_libue4_file(path: &std::path::Path) -> Result<(), String> {
    use std::fs::File;
    use std::io::{Read, Seek, SeekFrom};
    use crate::build_id::open_and_verify_libue4_elf;

    let elf = open_and_verify_libue4_elf(path)?;
    let mut f = File::open(path)
        .map_err(|e| format!("Failed opening {}: {}", path.display(), e))?;
    for &(name, rva, hex) in &[
        ("GetLocalizedText", GET_LOCALIZED_TEXT_RVA, GET_LOCALIZED_TEXT_EXPECTED_HEX),
        ("UE4Realloc", UE4_REALLOC_HELPER_RVA, UE4_REALLOC_EXPECTED_HEX),
    ] {
        let exp = decode_hex(hex)?;
        let mut got = vec![0u8; exp.len()];
        let foff = elf.rva_to_file_offset(rva, exp.len() as u64)?;
        f.seek(SeekFrom::Start(foff))
            .map_err(|e| format!("Seek {} failed: {}", name, e))?;
        f.read_exact(&mut got)
            .map_err(|e| format!("Read {} failed: {}", name, e))?;
        if got != exp {
            return Err(format!("{} (RVA 0x{:x}) bytes mismatch", name, rva));
        }
    }
    Ok(())
}

#[cfg(target_os = "android")]
mod android_live {
    use super::*;
    use crate::arm64_asm::android_mem::*;
    use crate::arm64_asm::encode_branch;
    use crate::build_id::{verify_build_note_bytes, LIBUE4_BUILD_NOTE_RVA};
    use crate::fps120_hooks::{find_libue4_base, parse_proc_maps};
    use std::ffi::c_void;
    use std::sync::atomic::{AtomicU32, AtomicU64, Ordering};

    pub fn is_intact_live(base: u64, page_va: u64) -> bool {
        if base == 0 || page_va == 0 {
            return false;
        }
        let Ok(maps_txt) = std::fs::read_to_string("/proc/self/maps") else {
            return false;
        };
        let rows = parse_proc_maps(&maps_txt);
        let addr = base + GET_LOCALIZED_TEXT_RVA;
        let Ok(word) = encode_branch(addr, page_va) else {
            return false;
        };
        let Ok(got) = (unsafe { read_checked(&rows, addr, 4) }) else {
            return false;
        };
        got == word.to_le_bytes()
    }

    pub fn publish_bank_live(st: &mut UnifiedTextState, bank: &TextOverrideBank, generation: u32) {
        let next_slot = 1 - st.active_slot;
        unsafe {
            let ctrl = &mut *(st.ctrl_region_va as *mut TextControlRegion);
            let slot_ptr: *mut TextOverrideBank = if next_slot == 0 {
                &mut ctrl.slot0
            } else {
                &mut ctrl.slot1
            };
            std::ptr::write(slot_ptr, bank.clone());
            let active_ptr = &*(st.ctrl_region_va as *const AtomicU64);
            active_ptr.store(slot_ptr as u64, Ordering::Release);
            ctrl.generation = generation;
        }
        st.active_slot = next_slot;
        st.generation = generation;
    }

    pub fn ensure_installed_and_publish(
        st: &mut UnifiedTextState,
        bank: &TextOverrideBank,
        generation: u32,
    ) -> Result<(), String> {
        if st.installed && is_intact_live(st.libue4_base, st.trampoline_page) {
            publish_bank_live(st, bank, generation);
            return Ok(());
        }

        let maps_txt = std::fs::read_to_string("/proc/self/maps")
            .map_err(|e| format!("Failed reading /proc/self/maps: {}", e))?;
        let rows = parse_proc_maps(&maps_txt);
        let base = find_libue4_base(&rows)
            .ok_or_else(|| "libUE4.so not mapped in /proc/self/maps".to_string())?;

        // 1. Validate GNU Build-ID, GetLocalizedText prologue, and UE4 FMemory::Realloc helper
        unsafe {
            let note = read_checked(&rows, base + LIBUE4_BUILD_NOTE_RVA, 32)?;
            verify_build_note_bytes(&note)?;

            let exp_text = decode_hex(GET_LOCALIZED_TEXT_EXPECTED_HEX)?;
            let addr = base + GET_LOCALIZED_TEXT_RVA;
            let reg = region_for(&rows, addr, exp_text.len() as u64)?;
            if !reg.permissions.contains('x') {
                return Err("GetLocalizedText site is not executable".to_string());
            }
            let got_text = read_checked(&rows, addr, exp_text.len())?;
            if got_text != exp_text {
                return Err(
                    "GetLocalizedText (0x03BBF130) bytes mismatch (already patched externally?)"
                        .to_string(),
                );
            }

            let exp_alloc = decode_hex(UE4_REALLOC_EXPECTED_HEX)?;
            let got_alloc = read_checked(&rows, base + UE4_REALLOC_HELPER_RVA, exp_alloc.len())?;
            if got_alloc != exp_alloc {
                return Err("UE4 FMemory::Realloc (0x042CCA20) bytes mismatch".to_string());
            }
        }

        let page_size = get_page_size();
        let ctrl_len = ((TEXT_CTRL_REGION_SIZE + page_size - 1) / page_size) * page_size;

        // 2. Allocate RW double-buffered TextControlRegion
        let ctrl_ptr = unsafe {
            mmap(
                std::ptr::null_mut(),
                ctrl_len,
                PROT_READ | PROT_WRITE,
                MAP_PRIVATE | MAP_ANONYMOUS,
                -1,
                0,
            )
        };
        if ctrl_ptr.is_null() || (ctrl_ptr as usize) == MAP_FAILED {
            return Err("Unable to allocate unified text control region".to_string());
        }
        let ctrl_va = ctrl_ptr as u64;

        // Populate initial slot 0 before enabling hook
        unsafe {
            let ctrl = &mut *(ctrl_va as *mut TextControlRegion);
            std::ptr::write(&mut ctrl.slot0, bank.clone());
            std::ptr::write(&mut ctrl.slot1, TextOverrideBank::default());
            let active_ptr = &*(ctrl_va as *const AtomicU64);
            active_ptr.store((&ctrl.slot0 as *const TextOverrideBank) as u64, Ordering::Release);
            ctrl.generation = generation;
        }

        // 3. Build & map RX trampoline within +/-128 MiB of 0x03BBF130
        let blob = match build_unified_text_trampoline(base, ctrl_va) {
            Ok(b) if b.len() <= page_size => b,
            Ok(_) => {
                unsafe { munmap(ctrl_ptr, ctrl_len); }
                return Err("Unified text trampoline exceeds one page".to_string());
            }
            Err(e) => {
                unsafe { munmap(ctrl_ptr, ctrl_len); }
                return Err(e);
            }
        };

        let page_va = match allocate_near_rx_page(&rows, base, &[(GET_LOCALIZED_TEXT_RVA, 0)], page_size) {
            Ok(p) => p,
            Err(e) => {
                unsafe { munmap(ctrl_ptr, ctrl_len); }
                return Err(e);
            }
        };

        unsafe {
            std::ptr::copy_nonoverlapping(blob.as_ptr(), page_va as *mut u8, blob.len());
            if mprotect(page_va as *mut c_void, page_size, PROT_READ | PROT_EXEC) != 0 {
                munmap(page_va as *mut c_void, page_size);
                munmap(ctrl_ptr, ctrl_len);
                return Err("mprotect RX refused for unified text trampoline".to_string());
            }
            flush_icache_range(page_va as usize, page_va as usize + blob.len());
        }

        // 4. Patch single-word B at RVA 0x03BBF130 with verification & rollback
        let addr = base + GET_LOCALIZED_TEXT_RVA;
        let code_page = addr - (addr % page_size as u64);
        let reg = region_for(&rows, addr, 4)?;
        let mut old_prot = PROT_READ | PROT_EXEC;
        if reg.permissions.contains('w') {
            old_prot |= PROT_WRITE;
        }
        let branch = match encode_branch(addr, page_va) {
            Ok(w) => w,
            Err(e) => {
                unsafe {
                    munmap(page_va as *mut c_void, page_size);
                    munmap(ctrl_ptr, ctrl_len);
                }
                return Err(e);
            }
        };

        if unsafe { mprotect(code_page as *mut c_void, page_size, old_prot | PROT_WRITE) } != 0 {
            unsafe {
                munmap(page_va as *mut c_void, page_size);
                munmap(ctrl_ptr, ctrl_len);
            }
            return Err(format!("mprotect RWX failed on text hook page 0x{:x}", code_page));
        }

        let patch_ok = unsafe {
            let slot = &*(addr as *const AtomicU32);
            if slot.load(Ordering::Acquire) != GET_LOCALIZED_TEXT_ORIG_WORD {
                false
            } else {
                slot.store(branch, Ordering::Release);
                flush_icache_range(addr as usize, addr as usize + 4);
                slot.load(Ordering::Acquire) == branch
            }
        };

        let restore_rc = unsafe { mprotect(code_page as *mut c_void, page_size, old_prot) };

        if !patch_ok {
            unsafe {
                munmap(page_va as *mut c_void, page_size);
                munmap(ctrl_ptr, ctrl_len);
            }
            return Err("GetLocalizedText patch verification failed".to_string());
        }

        st.resident_pages.push((page_va, page_size));
        st.resident_pages.push((ctrl_va, ctrl_len));
        if restore_rc != 0 {
            return Err("Could not restore RX protection on GetLocalizedText page".to_string());
        }

        st.installed = true;
        st.libue4_base = base;
        st.trampoline_page = page_va;
        st.ctrl_region_va = ctrl_va;
        st.ctrl_region_len = ctrl_len;
        st.active_slot = 0;
        st.generation = generation;
        Ok(())
    }
}
