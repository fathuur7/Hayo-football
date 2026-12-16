//! ELF64 `PT_NOTE` / GNU Build-ID validator for `libUE4.so` (arm64-v8a eFootball Mobile 11.1.1).
//!
//! Provenance (100% verified against `fps120_runtime.pyc` and real
//! `kipas_decompiled/lib/arm64-v8a/libUE4.so`):
//! - File/VA offset `0x308` (`776`), 32 bytes:
//!   `04000000 10000000 03000000 474e5500 9068c186 32a8023a d3e9c6fa f3fe92d9`
//! - 16-byte GNU Build-ID: `9068c18632a8023ad3e9c6faf3fe92d9`

use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;

pub const LIBUE4_BUILD_PROVENANCE: &str =
    "eFootball Mobile 11.1.1 arm64-v8a libUE4.so (verified vs fps120_runtime.pyc)";

pub const LIBUE4_BUILD_NOTE_RVA: u64 = 0x308; // 776

pub const LIBUE4_EXPECTED_BUILD_NOTE: [u8; 32] = [
    0x04, 0x00, 0x00, 0x00, // n_namesz = 4
    0x10, 0x00, 0x00, 0x00, // n_descsz = 16
    0x03, 0x00, 0x00, 0x00, // n_type   = NT_GNU_BUILD_ID (3)
    b'G', b'N', b'U', 0x00, // name     = "GNU\0"
    0x90, 0x68, 0xc1, 0x86, 0x32, 0xa8, 0x02, 0x3a,
    0xd3, 0xe9, 0xc6, 0xfa, 0xf3, 0xfe, 0x92, 0xd9,
];

pub const LIBUE4_EXPECTED_BUILD_ID: [u8; 16] = [
    0x90, 0x68, 0xc1, 0x86, 0x32, 0xa8, 0x02, 0x3a,
    0xd3, 0xe9, 0xc6, 0xfa, 0xf3, 0xfe, 0x92, 0xd9,
];

pub const LIBUE4_EXPECTED_BUILD_ID_HEX: &str = "9068c18632a8023ad3e9c6faf3fe92d9";

pub fn format_hex(bytes: &[u8]) -> String {
    let mut s = String::with_capacity(bytes.len() * 2);
    for &b in bytes {
        use std::fmt::Write;
        let _ = write!(&mut s, "{:02x}", b);
    }
    s
}

/// Verify the exact 32-byte GNU Build-ID note observed at `base + 0x308`.
pub fn verify_build_note_bytes(note: &[u8]) -> Result<(), String> {
    if note.len() < 32 {
        return Err(format!("Build note slice too short ({} < 32)", note.len()));
    }
    if &note[..32] != &LIBUE4_EXPECTED_BUILD_NOTE {
        return Err(format!(
            "libUE4.so GNU Build-ID note mismatch: got {}, expected {}",
            format_hex(&note[..32]),
            format_hex(&LIBUE4_EXPECTED_BUILD_NOTE)
        ));
    }
    Ok(())
}

/// Parse a `PT_NOTE` payload buffer for `NT_GNU_BUILD_ID`.
pub fn parse_note_for_gnu_build_id(note_bytes: &[u8]) -> Option<Vec<u8>> {
    let mut pos = 0usize;
    let end = note_bytes.len();
    while pos + 12 <= end {
        let namesz = u32::from_le_bytes(note_bytes[pos..pos + 4].try_into().unwrap()) as usize;
        let descsz = u32::from_le_bytes(note_bytes[pos + 4..pos + 8].try_into().unwrap()) as usize;
        let ntype = u32::from_le_bytes(note_bytes[pos + 8..pos + 12].try_into().unwrap());
        let name_start = pos + 12;
        let name_aligned = (namesz + 3) & !3;
        let desc_start = name_start + name_aligned;
        let desc_aligned = (descsz + 3) & !3;
        if desc_start + descsz > end {
            break;
        }
        if ntype == 3 && namesz == 4 && &note_bytes[name_start..name_start + 4] == b"GNU\0" {
            return Some(note_bytes[desc_start..desc_start + descsz].to_vec());
        }
        pos = desc_start + desc_aligned;
    }
    None
}

#[derive(Debug, Clone, Copy)]
pub struct PtLoad {
    pub p_offset: u64,
    pub p_vaddr: u64,
    pub p_filesz: u64,
    pub p_flags: u32,
}

#[derive(Debug, Clone)]
pub struct Elf64Image {
    pub build_id: String,
    pub loads: Vec<PtLoad>,
}

impl Elf64Image {
    /// Translate an ELF virtual RVA range `[rva, rva + len)` to its raw file offset via `PT_LOAD`.
    pub fn rva_to_file_offset(&self, rva: u64, len: u64) -> Result<u64, String> {
        let end = rva
            .checked_add(len)
            .ok_or_else(|| "RVA length overflow".to_string())?;
        for seg in &self.loads {
            let seg_end = seg.p_vaddr.saturating_add(seg.p_filesz);
            if seg.p_vaddr <= rva && end <= seg_end {
                return Ok(seg.p_offset + (rva - seg.p_vaddr));
            }
        }
        Err(format!("RVA 0x{:x} (+{}) not covered by any ELF PT_LOAD", rva, len))
    }
}

/// Validate a `libUE4.so` ELF64 file on disk against both ELF64 `PT_NOTE` (handling
/// relocated PHDR tables such as `e_phoff = 0x9a70000`) and fixed RVA `0x308`,
/// returning its verified Build-ID and `PT_LOAD` mapping table.
pub fn open_and_verify_libue4_elf(path: &Path) -> Result<Elf64Image, String> {
    let mut f = File::open(path)
        .map_err(|e| format!("Failed opening {}: {}", path.display(), e))?;
    let mut ehdr = [0u8; 64];
    f.read_exact(&mut ehdr)
        .map_err(|e| format!("Failed reading ELF64 header: {}", e))?;
    if &ehdr[0..4] != b"\x7fELF" || ehdr[4] != 2 || ehdr[5] != 1 {
        return Err("Not an ELF64 little-endian image".to_string());
    }
    let e_machine = u16::from_le_bytes([ehdr[18], ehdr[19]]);
    if e_machine != 183 {
        return Err(format!("Expected EM_AARCH64 (183), got {}", e_machine));
    }
    let e_phoff = u64::from_le_bytes(ehdr[32..40].try_into().unwrap());
    let e_phentsize = u16::from_le_bytes([ehdr[54], ehdr[55]]) as usize;
    let e_phnum = u16::from_le_bytes([ehdr[56], ehdr[57]]) as usize;
    if e_phentsize < 56 || e_phnum == 0 || e_phnum > 1024 {
        return Err(format!(
            "Invalid ELF64 program header dimensions ({} x {})",
            e_phnum, e_phentsize
        ));
    }

    let mut phdrs = vec![0u8; e_phentsize * e_phnum];
    f.seek(SeekFrom::Start(e_phoff))
        .map_err(|e| format!("Seek e_phoff 0x{:x} failed: {}", e_phoff, e))?;
    f.read_exact(&mut phdrs)
        .map_err(|e| format!("Read ELF64 PHDRs failed: {}", e))?;

    let mut loads = Vec::new();
    let mut pt_note_build_id: Option<Vec<u8>> = None;
    for i in 0..e_phnum {
        let off = i * e_phentsize;
        let p_type = u32::from_le_bytes(phdrs[off..off + 4].try_into().unwrap());
        let p_flags = u32::from_le_bytes(phdrs[off + 4..off + 8].try_into().unwrap());
        let p_offset = u64::from_le_bytes(phdrs[off + 8..off + 16].try_into().unwrap());
        let p_vaddr = u64::from_le_bytes(phdrs[off + 16..off + 24].try_into().unwrap());
        let p_filesz = u64::from_le_bytes(phdrs[off + 32..off + 40].try_into().unwrap());
        if p_type == 1 {
            loads.push(PtLoad {
                p_offset,
                p_vaddr,
                p_filesz,
                p_flags,
            });
        } else if p_type == 4 && pt_note_build_id.is_none() && p_filesz > 0 && p_filesz <= 65536 {
            let mut note_buf = vec![0u8; p_filesz as usize];
            f.seek(SeekFrom::Start(p_offset))
                .map_err(|e| format!("Seek PT_NOTE 0x{:x} failed: {}", p_offset, e))?;
            f.read_exact(&mut note_buf)
                .map_err(|e| format!("Read PT_NOTE failed: {}", e))?;
            if let Some(id) = parse_note_for_gnu_build_id(&note_buf) {
                pt_note_build_id = Some(id);
            }
        }
    }

    let build_id =
        pt_note_build_id.ok_or_else(|| "NT_GNU_BUILD_ID not found in PT_NOTE".to_string())?;
    if build_id.as_slice() != &LIBUE4_EXPECTED_BUILD_ID {
        return Err(format!(
            "PT_NOTE GNU Build-ID mismatch: got {}, expected {}",
            format_hex(&build_id),
            LIBUE4_EXPECTED_BUILD_ID_HEX
        ));
    }

    let img = Elf64Image {
        build_id: format_hex(&build_id),
        loads,
    };

    let note_foff = img.rva_to_file_offset(LIBUE4_BUILD_NOTE_RVA, 32)?;
    let mut note = [0u8; 32];
    f.seek(SeekFrom::Start(note_foff))
        .map_err(|e| format!("Seek 0x308 failed: {}", e))?;
    f.read_exact(&mut note)
        .map_err(|e| format!("Read 0x308 failed: {}", e))?;
    verify_build_note_bytes(&note)?;
    Ok(img)
}

/// Validate a `libUE4.so` ELF64 file on disk and return its verified hex GNU Build-ID.
pub fn verify_libue4_file_build_id(path: &Path) -> Result<String, String> {
    Ok(open_and_verify_libue4_elf(path)?.build_id)
}
