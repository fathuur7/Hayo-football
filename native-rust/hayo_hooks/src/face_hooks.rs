//! Unified 7-site Face/MU08 Hook Engine facade & 12-site offline ELF verifier.

use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;

pub use hayo_native::arm64_hook::{
    build_override_bank_bytes, build_patched_trampoline, decode_arm64_branch, decode_hex,
    encode_arm64_branch, get_hook_status_json, install_face_hooks_json,
    update_face_overrides_json, HookSiteSpec, FACE_OVERRIDE_TRAMPOLINE_HEX,
    LIBUE4_FACE_HOOK_RVA, LIBUE4_FACE_ORIG_INSN, LIBUE4_FACE_RESUME_RVA, MAX_FACE_OVERRIDES,
    MU08_EXTRA_HOOK_SITES, MUMU_LOADER_GAP_PAGE_RVAS, RW_BANK0_OFF, RW_BANK1_OFF, RW_MAGIC,
    RW_TABLE_SIZE, TRAMPOLINE_BLOB_SIZE, TRAMPOLINE_MAGIC,
};

use crate::build_id::open_and_verify_libue4_elf;
use crate::fps120_hooks::verify_fps120_in_libue4_file;

#[derive(Debug, Clone)]
pub struct UnifiedElfAudit {
    pub build_id: String,
    pub face_sites_verified: usize,
    pub fps120_sites_verified: usize,
    pub fps120_helpers_verified: usize,
    pub frame_table_verified: bool,
}

/// Offline-verify `libUE4.so` on disk: GNU Build-ID + all 7 face/MU08 sites +
/// all 5 fps120 sites + 3 fps120 helpers + 56-byte original frame table.
pub fn audit_all_12_sites_in_libue4_file(path: &Path) -> Result<UnifiedElfAudit, String> {
    let elf = open_and_verify_libue4_elf(path)?;

    // Verify all 7 face/MU08 hook sites (translating RVA -> file offset via PT_LOAD)
    let mut f = File::open(path)
        .map_err(|e| format!("Failed opening {}: {}", path.display(), e))?;
    let mut buf4 = [0u8; 4];

    let foff0 = elf.rva_to_file_offset(LIBUE4_FACE_HOOK_RVA, 4)?;
    f.seek(SeekFrom::Start(foff0))
        .map_err(|e| format!("Seek primary face site failed: {}", e))?;
    f.read_exact(&mut buf4)
        .map_err(|e| format!("Read primary face site failed: {}", e))?;
    let w0 = u32::from_le_bytes(buf4);
    if w0 != LIBUE4_FACE_ORIG_INSN {
        return Err(format!(
            "Face primary site 0x{:x} mismatch: got 0x{:08x}, expected 0x{:08x}",
            LIBUE4_FACE_HOOK_RVA, w0, LIBUE4_FACE_ORIG_INSN
        ));
    }

    let mut face_count = 1usize;
    for spec in &MU08_EXTRA_HOOK_SITES {
        let foff = elf.rva_to_file_offset(spec.rva, 4)?;
        f.seek(SeekFrom::Start(foff))
            .map_err(|e| format!("Seek {} failed: {}", spec.name, e))?;
        f.read_exact(&mut buf4)
            .map_err(|e| format!("Read {} failed: {}", spec.name, e))?;
        let w = u32::from_le_bytes(buf4);
        if w != spec.orig_insn {
            return Err(format!(
                "Face site {} (0x{:x}) mismatch: got 0x{:08x}, expected 0x{:08x}",
                spec.name, spec.rva, w, spec.orig_insn
            ));
        }
        face_count += 1;
    }

    let fps_report = verify_fps120_in_libue4_file(path)?;

    Ok(UnifiedElfAudit {
        build_id: elf.build_id,
        face_sites_verified: face_count,
        fps120_sites_verified: fps_report.sites_verified,
        fps120_helpers_verified: fps_report.helpers_verified,
        frame_table_verified: fps_report.frame_table_verified,
    })
}
