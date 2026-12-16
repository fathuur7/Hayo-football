//! Minimal zero-dependency AArch64 instruction encoder with label & literal-pool
//! resolution, plus shared `/proc/self/maps` near-gap & Android live patching helpers.

use hayo_native::arm64_hook::encode_arm64_branch;
use crate::fps120_hooks::MapRegion;

pub const COND_EQ: u32 = 0x0;
pub const COND_NE: u32 = 0x1;
pub const COND_HS: u32 = 0x2;
pub const COND_HI: u32 = 0x8;
pub const COND_GT: u32 = 0xC;
pub const COND_LE: u32 = 0xD;

#[derive(Debug, Clone, Copy)]
enum FixupKind {
    Branch26,
    Branch19, // B.cond, CBZ, CBNZ, LDR literal
    Tbz14,    // TBZ / TBNZ
}

#[derive(Debug, Clone)]
struct Fixup {
    word_idx: usize,
    label: String,
    kind: FixupKind,
}

/// Minimal AArch64 assembler producing position-independent code + 8-byte aligned literal pool.
#[derive(Debug, Default)]
pub struct Arm64Asm {
    words: Vec<u32>,
    labels: Vec<(String, usize)>, // (name, byte_offset)
    fixups: Vec<Fixup>,
}

impl Arm64Asm {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn byte_len(&self) -> usize {
        self.words.len() * 4
    }

    pub fn label(&mut self, name: &str) {
        self.labels.push((name.to_string(), self.byte_len()));
    }

    pub fn emit(&mut self, word: u32) {
        self.words.push(word);
    }

    pub fn align8(&mut self) {
        if self.words.len() % 2 != 0 {
            self.words.push(0xD503_201F); // NOP
        }
    }

    /// Define a named 64-bit literal (8-byte aligned) in the trailing literal pool.
    pub fn literal_u64(&mut self, name: &str, value: u64) {
        self.align8();
        self.label(name);
        self.words.push((value & 0xFFFF_FFFF) as u32);
        self.words.push((value >> 32) as u32);
    }

    fn add_fixup(&mut self, label: &str, kind: FixupKind) {
        self.fixups.push(Fixup {
            word_idx: self.words.len(),
            label: label.to_string(),
            kind,
        });
    }

    pub fn ldr_lit_x(&mut self, rt: u32, label: &str) {
        self.add_fixup(label, FixupKind::Branch19);
        self.emit(0x5800_0000 | (rt & 31));
    }

    pub fn ldar_x(&mut self, rt: u32, rn: u32) {
        self.emit(0xC8DF_FC00 | ((rn & 31) << 5) | (rt & 31));
    }

    pub fn ldr_w_uimm(&mut self, rt: u32, rn: u32, byte_off: u32) {
        debug_assert!(byte_off % 4 == 0 && byte_off / 4 < 4096);
        self.emit(0xB940_0000 | ((byte_off / 4) << 10) | ((rn & 31) << 5) | (rt & 31));
    }

    pub fn ldr_x_uimm(&mut self, rt: u32, rn: u32, byte_off: u32) {
        debug_assert!(byte_off % 8 == 0 && byte_off / 8 < 4096);
        self.emit(0xF940_0000 | ((byte_off / 8) << 10) | ((rn & 31) << 5) | (rt & 31));
    }

    pub fn ldr_s_uimm(&mut self, rt: u32, rn: u32, byte_off: u32) {
        debug_assert!(byte_off % 4 == 0 && byte_off / 4 < 4096);
        self.emit(0xBD40_0000 | ((byte_off / 4) << 10) | ((rn & 31) << 5) | (rt & 31));
    }

    pub fn str_s_uimm(&mut self, rt: u32, rn: u32, byte_off: u32) {
        debug_assert!(byte_off % 4 == 0 && byte_off / 4 < 4096);
        self.emit(0xBD00_0000 | ((byte_off / 4) << 10) | ((rn & 31) << 5) | (rt & 31));
    }

    pub fn ldr_w_uxtw2(&mut self, rt: u32, rn: u32, rm: u32) {
        self.emit(0xB860_5800 | ((rm & 31) << 16) | ((rn & 31) << 5) | (rt & 31));
    }

    pub fn ldrh_post(&mut self, rt: u32, rn: u32, imm9: i32) {
        let enc = ((imm9 as u32) & 0x1FF) << 12;
        self.emit(0x7840_0400 | enc | ((rn & 31) << 5) | (rt & 31));
    }

    pub fn strh_post(&mut self, rt: u32, rn: u32, imm9: i32) {
        let enc = ((imm9 as u32) & 0x1FF) << 12;
        self.emit(0x7800_0400 | enc | ((rn & 31) << 5) | (rt & 31));
    }

    pub fn str_x_uimm(&mut self, rt: u32, rn: u32, byte_off: u32) {
        debug_assert!(byte_off % 8 == 0 && byte_off / 8 < 4096);
        self.emit(0xF900_0000 | ((byte_off / 8) << 10) | ((rn & 31) << 5) | (rt & 31));
    }

    pub fn str_w_uimm(&mut self, rt: u32, rn: u32, byte_off: u32) {
        debug_assert!(byte_off % 4 == 0 && byte_off / 4 < 4096);
        self.emit(0xB900_0000 | ((byte_off / 4) << 10) | ((rn & 31) << 5) | (rt & 31));
    }

    pub fn stp_w_signed(&mut self, rt: u32, rt2: u32, rn: u32, byte_off: i32) {
        debug_assert!(byte_off % 4 == 0 && (-256..=252).contains(&byte_off));
        let imm7 = (((byte_off / 4) as u32) & 0x7F) << 15;
        self.emit(0x2900_0000 | imm7 | ((rt2 & 31) << 10) | ((rn & 31) << 5) | (rt & 31));
    }

    pub fn stp_x_pre(&mut self, rt: u32, rt2: u32, rn: u32, byte_off: i32) {
        debug_assert!(byte_off % 8 == 0 && (-512..=504).contains(&byte_off));
        let imm7 = (((byte_off / 8) as u32) & 0x7F) << 15;
        self.emit(0xA980_0000 | imm7 | ((rt2 & 31) << 10) | ((rn & 31) << 5) | (rt & 31));
    }

    pub fn stp_x_signed(&mut self, rt: u32, rt2: u32, rn: u32, byte_off: i32) {
        debug_assert!(byte_off % 8 == 0 && (-512..=504).contains(&byte_off));
        let imm7 = (((byte_off / 8) as u32) & 0x7F) << 15;
        self.emit(0xA900_0000 | imm7 | ((rt2 & 31) << 10) | ((rn & 31) << 5) | (rt & 31));
    }

    pub fn ldp_x_signed(&mut self, rt: u32, rt2: u32, rn: u32, byte_off: i32) {
        debug_assert!(byte_off % 8 == 0 && (-512..=504).contains(&byte_off));
        let imm7 = (((byte_off / 8) as u32) & 0x7F) << 15;
        self.emit(0xA940_0000 | imm7 | ((rt2 & 31) << 10) | ((rn & 31) << 5) | (rt & 31));
    }

    pub fn ldp_x_post(&mut self, rt: u32, rt2: u32, rn: u32, byte_off: i32) {
        debug_assert!(byte_off % 8 == 0 && (-512..=504).contains(&byte_off));
        let imm7 = (((byte_off / 8) as u32) & 0x7F) << 15;
        self.emit(0xA8C0_0000 | imm7 | ((rt2 & 31) << 10) | ((rn & 31) << 5) | (rt & 31));
    }

    pub fn stp_d_signed(&mut self, dt: u32, dt2: u32, rn: u32, byte_off: i32) {
        debug_assert!(byte_off % 8 == 0 && (-512..=504).contains(&byte_off));
        let imm7 = (((byte_off / 8) as u32) & 0x7F) << 15;
        self.emit(0x6D00_0000 | imm7 | ((dt2 & 31) << 10) | ((rn & 31) << 5) | (dt & 31));
    }

    pub fn ldp_d_signed(&mut self, dt: u32, dt2: u32, rn: u32, byte_off: i32) {
        debug_assert!(byte_off % 8 == 0 && (-512..=504).contains(&byte_off));
        let imm7 = (((byte_off / 8) as u32) & 0x7F) << 15;
        self.emit(0x6D40_0000 | imm7 | ((dt2 & 31) << 10) | ((rn & 31) << 5) | (dt & 31));
    }

    pub fn add_x_imm(&mut self, rd: u32, rn: u32, imm12: u32) {
        debug_assert!(imm12 < 4096);
        self.emit(0x9100_0000 | ((imm12 & 0xFFF) << 10) | ((rn & 31) << 5) | (rd & 31));
    }

    pub fn add_x_reg(&mut self, rd: u32, rn: u32, rm: u32) {
        self.emit(0x8B00_0000 | ((rm & 31) << 16) | ((rn & 31) << 5) | (rd & 31));
    }

    pub fn sub_x_imm(&mut self, rd: u32, rn: u32, imm12: u32) {
        debug_assert!(imm12 < 4096);
        self.emit(0xD100_0000 | ((imm12 & 0xFFF) << 10) | ((rn & 31) << 5) | (rd & 31));
    }

    pub fn subs_w_imm(&mut self, rd: u32, rn: u32, imm12: u32) {
        debug_assert!(imm12 < 4096);
        self.emit(0x7100_0000 | ((imm12 & 0xFFF) << 10) | ((rn & 31) << 5) | (rd & 31));
    }

    pub fn cmp_w_imm(&mut self, rn: u32, imm12: u32) {
        self.subs_w_imm(31, rn, imm12);
    }

    pub fn cmp_w_reg(&mut self, rn: u32, rm: u32) {
        self.emit(0x6B00_001F | ((rm & 31) << 16) | ((rn & 31) << 5));
    }

    pub fn and_w_reg(&mut self, rd: u32, rn: u32, rm: u32) {
        self.emit(0x0A00_0000 | ((rm & 31) << 16) | ((rn & 31) << 5) | (rd & 31));
    }

    pub fn and_w_imm1(&mut self, rd: u32, rn: u32) {
        self.emit(0x1200_0000 | ((rn & 31) << 5) | (rd & 31));
    }

    pub fn orr_w_reg(&mut self, rd: u32, rn: u32, rm: u32) {
        self.emit(0x2A00_0000 | ((rm & 31) << 16) | ((rn & 31) << 5) | (rd & 31));
    }

    pub fn mov_x_reg(&mut self, rd: u32, rm: u32) {
        self.emit(0xAA00_03E0 | ((rm & 31) << 16) | (rd & 31));
    }

    pub fn mov_w_reg(&mut self, rd: u32, rm: u32) {
        self.emit(0x2A00_03E0 | ((rm & 31) << 16) | (rd & 31));
    }

    pub fn mov_x_sp(&mut self, rd: u32) {
        self.add_x_imm(rd, 31, 0);
    }

    pub fn movz_w(&mut self, rd: u32, imm16: u16) {
        self.emit(0x5280_0000 | ((imm16 as u32) << 5) | (rd & 31));
    }

    pub fn lsr_w_imm(&mut self, rd: u32, rn: u32, shift: u32) {
        debug_assert!(shift < 32);
        self.emit(0x5300_7C00 | ((shift & 31) << 16) | ((rn & 31) << 5) | (rd & 31));
    }

    pub fn lsr_w_reg(&mut self, rd: u32, rn: u32, rm: u32) {
        self.emit(0x1AC0_2400 | ((rm & 31) << 16) | ((rn & 31) << 5) | (rd & 31));
    }

    pub fn lsl_x_1(&mut self, rd: u32, rn: u32) {
        self.emit(0xD37F_F800 | ((rn & 31) << 5) | (rd & 31));
    }

    pub fn cbz_x(&mut self, rt: u32, label: &str) {
        self.add_fixup(label, FixupKind::Branch19);
        self.emit(0xB400_0000 | (rt & 31));
    }

    pub fn cbz_w(&mut self, rt: u32, label: &str) {
        self.add_fixup(label, FixupKind::Branch19);
        self.emit(0x3400_0000 | (rt & 31));
    }

    pub fn cbnz_w(&mut self, rt: u32, label: &str) {
        self.add_fixup(label, FixupKind::Branch19);
        self.emit(0x3500_0000 | (rt & 31));
    }

    pub fn tbz_w(&mut self, rt: u32, bit: u32, label: &str) {
        debug_assert!(bit < 32);
        self.add_fixup(label, FixupKind::Tbz14);
        self.emit(0x3600_0000 | ((bit & 31) << 19) | (rt & 31));
    }

    pub fn b_cond(&mut self, cond: u32, label: &str) {
        self.add_fixup(label, FixupKind::Branch19);
        self.emit(0x5400_0000 | (cond & 0xF));
    }

    pub fn b(&mut self, label: &str) {
        self.add_fixup(label, FixupKind::Branch26);
        self.emit(0x1400_0000);
    }

    pub fn br(&mut self, rn: u32) {
        self.emit(0xD61F_0000 | ((rn & 31) << 5));
    }

    pub fn blr(&mut self, rn: u32) {
        self.emit(0xD63F_0000 | ((rn & 31) << 5));
    }

    pub fn ret(&mut self) {
        self.emit(0xD65F_03C0);
    }

    pub fn fmov_s_reg(&mut self, sd: u32, sn: u32) {
        self.emit(0x1E20_4000 | ((sn & 31) << 5) | (sd & 31));
    }

    pub fn fmov_s_one(&mut self, sd: u32) {
        self.emit(0x1E2E_1000 | (sd & 31));
    }

    pub fn fcmp_s(&mut self, sn: u32, sm: u32) {
        self.emit(0x1E20_2000 | ((sm & 31) << 16) | ((sn & 31) << 5));
    }

    pub fn fmul_s(&mut self, sd: u32, sn: u32, sm: u32) {
        self.emit(0x1E20_0800 | ((sm & 31) << 16) | ((sn & 31) << 5) | (sd & 31));
    }

    pub fn fadd_s(&mut self, sd: u32, sn: u32, sm: u32) {
        self.emit(0x1E20_2800 | ((sm & 31) << 16) | ((sn & 31) << 5) | (sd & 31));
    }

    pub fn finish(mut self) -> Result<Vec<u8>, String> {
        for fx in &self.fixups {
            let target_byte = self
                .labels
                .iter()
                .find(|(n, _)| n == &fx.label)
                .map(|(_, off)| *off)
                .ok_or_else(|| format!("Unresolved ARM64 label: {}", fx.label))?;
            let pc_byte = fx.word_idx * 4;
            let delta = (target_byte as isize) - (pc_byte as isize);
            if delta % 4 != 0 {
                return Err(format!("Unaligned branch target for {}", fx.label));
            }
            let imm = delta / 4;
            match fx.kind {
                FixupKind::Branch26 => {
                    if !(-(1 << 25)..(1 << 25)).contains(&imm) {
                        return Err(format!("B26 out of range for {}", fx.label));
                    }
                    self.words[fx.word_idx] |= (imm as u32) & 0x03FF_FFFF;
                }
                FixupKind::Branch19 => {
                    if !(-(1 << 18)..(1 << 18)).contains(&imm) {
                        return Err(format!("B19 out of range for {}", fx.label));
                    }
                    self.words[fx.word_idx] |= ((imm as u32) & 0x7FFFF) << 5;
                }
                FixupKind::Tbz14 => {
                    if !(-(1 << 13)..(1 << 13)).contains(&imm) {
                        return Err(format!("TBZ14 out of range for {}", fx.label));
                    }
                    self.words[fx.word_idx] |= ((imm as u32) & 0x3FFF) << 5;
                }
            }
        }
        let mut out = Vec::with_capacity(self.words.len() * 4);
        for w in self.words {
            out.extend_from_slice(&w.to_le_bytes());
        }
        Ok(out)
    }

    /// Look up byte offset of a defined label (useful for unit tests and entry points).
    pub fn label_offset(&self, name: &str) -> Option<usize> {
        self.labels.iter().find(|(n, _)| n == name).map(|(_, off)| *off)
    }
}

/// Find unmapped gap start addresses within `+/- 128 MiB` of a set of target RVAs.
pub fn find_near_gaps_for_rvas(
    rows: &[MapRegion],
    base: u64,
    rvas: &[u64],
    page_size: u64,
) -> Vec<u64> {
    if rvas.is_empty() || page_size == 0 {
        return Vec::new();
    }
    let min_rva = *rvas.iter().min().unwrap();
    let max_rva = *rvas.iter().max().unwrap();
    let range = 134_217_728u64;
    let raw_low = (base + max_rva).saturating_sub(range).saturating_add(page_size);
    let high = (base + min_rva)
        .saturating_add(range)
        .saturating_sub(page_size * 2);
    if raw_low >= high {
        return Vec::new();
    }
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

/// Encode single-word AArch64 `B` from `source_va` to `target_va` (`+/- 128 MiB`).
pub fn encode_branch(source_va: u64, target_va: u64) -> Result<u32, String> {
    encode_arm64_branch(source_va, target_va)
}

#[cfg(target_os = "android")]
pub mod android_mem {
    use super::*;
    use std::ffi::c_void;

    pub const PROT_READ: i32 = 1;
    pub const PROT_WRITE: i32 = 2;
    pub const PROT_EXEC: i32 = 4;
    pub const MAP_PRIVATE: i32 = 0x02;
    pub const MAP_ANONYMOUS: i32 = 0x20;
    pub const MAP_FAILED: usize = usize::MAX;
    pub const _SC_PAGESIZE: i32 = 39;

    extern "C" {
        pub fn mmap(
            addr: *mut c_void,
            length: usize,
            prot: i32,
            flags: i32,
            fd: i32,
            offset: i64,
        ) -> *mut c_void;
        pub fn munmap(addr: *mut c_void, length: usize) -> i32;
        pub fn mprotect(addr: *mut c_void, len: usize, prot: i32) -> i32;
        pub fn sysconf(name: i32) -> isize;
    }

    pub fn get_page_size() -> usize {
        let p = unsafe { sysconf(_SC_PAGESIZE) };
        if p >= 4096 && (p as usize).is_power_of_two() {
            p as usize
        } else {
            4096
        }
    }

    #[cfg(target_arch = "aarch64")]
    pub unsafe fn flush_icache_range(start: usize, end: usize) {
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
    pub unsafe fn flush_icache_range(_start: usize, _end: usize) {}

    pub fn region_for<'a>(rows: &'a [MapRegion], addr: u64, size: u64) -> Result<&'a MapRegion, String> {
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

    pub unsafe fn read_checked(rows: &[MapRegion], addr: u64, len: usize) -> Result<Vec<u8>, String> {
        region_for(rows, addr, len as u64)?;
        let mut out = vec![0u8; len];
        std::ptr::copy_nonoverlapping(addr as *const u8, out.as_mut_ptr(), len);
        Ok(out)
    }

    pub fn allocate_near_rx_page(
        rows: &[MapRegion],
        base: u64,
        site_rvas: &[(u64, u64)], // (hook_rva, blob_entry_offset)
        page_size: usize,
    ) -> Result<u64, String> {
        let rvas: Vec<u64> = site_rvas.iter().map(|&(r, _)| r).collect();
        let gaps = find_near_gaps_for_rvas(rows, base, &rvas, page_size as u64);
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
            let all_ok = site_rvas
                .iter()
                .all(|&(rva, entry_off)| encode_branch(base + rva, page_va + entry_off).is_ok());
            if all_ok {
                return Ok(page_va);
            }
            unsafe {
                munmap(p, page_size);
            }
        }
        Err("No free nearby page within +/-128 MiB for ARM64 trampoline".to_string())
    }
}
