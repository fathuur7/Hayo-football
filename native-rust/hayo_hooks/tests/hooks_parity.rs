use std::collections::BTreeMap;
use std::path::PathBuf;
use std::process::Command;

use hayo_crypto::sha256::sha256_hex;
use hayo_hooks::build_id::{verify_build_note_bytes, LIBUE4_EXPECTED_BUILD_ID_HEX, LIBUE4_EXPECTED_BUILD_NOTE};
use hayo_hooks::face_hooks::{
    audit_all_12_sites_in_libue4_file, build_patched_trampoline, MU08_EXTRA_HOOK_SITES,
    TRAMPOLINE_BLOB_SIZE,
};
use hayo_hooks::fps120_hooks::{
    branch_word, build_fps120_payload, display_refresh_for_enum, find_libue4_base, find_near_gaps,
    normalize_target_fps, parse_proc_maps, sticky_fps_target, FPS120_BLOB_SIZE, FPS120_HOOK_SITES,
};

fn repo_root() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .parent()
        .expect("workspace root")
        .parent()
        .expect("repo root")
        .to_path_buf()
}

fn work_dir() -> PathBuf {
    if let Ok(v) = std::env::var("HAYO_WORK_DIR") {
        if !v.trim().is_empty() {
            return PathBuf::from(v);
        }
    }
    repo_root()
}

fn libue4_path() -> PathBuf {
    if let Ok(v) = std::env::var("HAYO_LIBUE4_PATH") {
        if !v.trim().is_empty() {
            return PathBuf::from(v);
        }
    }
    work_dir()
        .join("kipas_decompiled")
        .join("lib")
        .join("arm64-v8a")
        .join("libUE4.so")
}

fn find_python() -> Option<String> {
    if let Ok(v) = std::env::var("HAYO_PYTHON") {
        if !v.trim().is_empty() {
            return Some(v);
        }
    }
    #[cfg(windows)]
    let candidates = ["python", "python3"];
    #[cfg(not(windows))]
    let candidates = ["python3", "python"];
    for bin in candidates {
        if let Ok(out) = Command::new(bin).arg("--version").output() {
            if out.status.success() {
                return Some(bin.to_string());
            }
        }
    }
    None
}

#[test]
fn test_fps120_payload_and_branches_bit_exact_vs_cpython() {
    let base: u64 = 0x70_0000_0000;
    let mailbox: u64 = 0x70_1000_0000;
    let payload = build_fps120_payload(base, mailbox).expect("build_fps120_payload");
    assert_eq!(payload.len(), FPS120_BLOB_SIZE);

    // Verified ground-truth SHA-256 from decrypted_modules/fps120_runtime.pyc
    assert_eq!(
        sha256_hex(&payload),
        "d97f23600beb9402c5ef8400d45680216bb48eb0231ca0c564bc6e0d87b1d7ed"
    );

    // Verify all 5 branch_word encodings match CPython bit-for-bit
    let page: u64 = 0x70_0400_0000;
    let expected_words = [
        ("menu", 0x172d_d7dbu32),
        ("get", 0x172d_d6c3u32),
        ("set", 0x172d_d6dbu32),
        ("text", 0x1411_0414u32),
        ("frame", 0x175a_70dcu32),
    ];
    for (site, (ename, eword)) in FPS120_HOOK_SITES.iter().zip(expected_words.iter()) {
        assert_eq!(site.name, *ename);
        let bw = branch_word(base + site.rva, page + site.blob_offset as u64).unwrap();
        assert_eq!(bw, *eword, "branch_word mismatch on {}", site.name);
    }

    // Live cross-check against CPython fps120_runtime.pyc with a second random base/mailbox pair
    let base2: u64 = 0x74_1234_0000;
    let mb2: u64 = 0x74_9999_0000;
    let payload2 = build_fps120_payload(base2, mb2).unwrap();
    let pyc_path = work_dir().join("decrypted_modules").join("fps120_runtime.pyc");
    if !pyc_path.is_file() {
        eprintln!(
            "Skipping Python fps120_runtime.pyc cross-check: {} not present (set HAYO_WORK_DIR)",
            pyc_path.display()
        );
        return;
    }
    let Some(py) = find_python() else {
        eprintln!("Skipping Python fps120_runtime.pyc cross-check: python not found on PATH");
        return;
    };
    let py_script = r#"import sys, marshal, types, hashlib
from pathlib import Path
p = Path(sys.argv[1])
c = marshal.loads(p.read_bytes()[16:])
m = types.ModuleType('fps120_runtime'); sys.modules['fps120_runtime'] = m; exec(c, m.__dict__)
b = m.native_payload(int(sys.argv[2], 16), int(sys.argv[3], 16))
print(len(b), hashlib.sha256(b).hexdigest())
"#;
    let out = Command::new(py)
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .arg("-B")
        .arg("-c")
        .arg(py_script)
        .arg(&pyc_path)
        .arg(format!("{:x}", base2))
        .arg(format!("{:x}", mb2))
        .output()
        .expect("python");
    assert!(out.status.success(), "python err: {}", String::from_utf8_lossy(&out.stderr));
    let s = String::from_utf8_lossy(&out.stdout);
    let parts: Vec<&str> = s.trim().split_whitespace().collect();
    assert_eq!(parts[0].parse::<usize>().unwrap(), payload2.len());
    assert_eq!(parts[1], sha256_hex(&payload2));
}

#[test]
fn test_fps120_maps_gap_and_policy_helpers() {
    assert_eq!(normalize_target_fps(60).unwrap(), (0, 60));
    assert_eq!(normalize_target_fps(30).unwrap(), (1, 30));
    assert_eq!(normalize_target_fps(90).unwrap(), (4, 90));
    assert_eq!(normalize_target_fps(120).unwrap(), (5, 120));
    assert_eq!(normalize_target_fps(4).unwrap(), (4, 90));
    assert_eq!(normalize_target_fps(5).unwrap(), (5, 120));
    assert!(normalize_target_fps(144).is_err());

    assert_eq!(display_refresh_for_enum(0), Some(60));
    assert_eq!(display_refresh_for_enum(1), Some(60));
    assert_eq!(display_refresh_for_enum(2), None);
    assert_eq!(display_refresh_for_enum(4), Some(90));
    assert_eq!(display_refresh_for_enum(5), Some(120));

    assert_eq!(sticky_fps_target(5, true), Some(5));
    assert_eq!(sticky_fps_target(4, true), Some(4));
    assert_eq!(sticky_fps_target(5, false), None);
    assert_eq!(sticky_fps_target(0, true), None);

    let fake_maps = "\
7000000000-7000001000 r--p 00000000 fd:01 123 /data/app/lib/arm64/libUE4.so\n\
7000001000-7008c00000 r-xp 00001000 fd:01 123 /data/app/lib/arm64/libUE4.so\n\
7009000000-700a000000 rw-p 08c00000 fd:01 123 /data/app/lib/arm64/libUE4.so\n";
    let rows = parse_proc_maps(fake_maps);
    assert_eq!(rows.len(), 3);
    let base = find_libue4_base(&rows).unwrap();
    assert_eq!(base, 0x70_0000_0000);
    let gaps = find_near_gaps(&rows, base, 4096);
    assert!(!gaps.is_empty());
    // Every returned gap hint must be within +/-128 MiB of all 5 fps120 hook sites
    for hint in gaps {
        for site in &FPS120_HOOK_SITES {
            assert!(branch_word(base + site.rva, hint + site.blob_offset as u64).is_ok());
        }
    }
}

#[test]
fn test_face_trampoline_and_all_12_sites_on_real_libue4() {
    // 1. Face 7-site trampoline builder check
    let mut extras = BTreeMap::new();
    for spec in &MU08_EXTRA_HOOK_SITES {
        extras.insert(spec.name, (0x70_08C5_A000 + spec.orig_off as u64, 0x70_0000_0000 + spec.rva + 4));
    }
    let tramp = build_patched_trampoline(0x70_0900_0000, 0x70_08C5_A084, 0x70_03A8_4B0C, &extras).unwrap();
    assert_eq!(tramp.len(), TRAMPOLINE_BLOB_SIZE);

    // 2. Build note check
    assert!(verify_build_note_bytes(&LIBUE4_EXPECTED_BUILD_NOTE).is_ok());
    let mut bad_note = LIBUE4_EXPECTED_BUILD_NOTE;
    bad_note[31] ^= 0xFF;
    assert!(verify_build_note_bytes(&bad_note).is_err());

    // 3. Audit all 12 hook sites + 3 helpers + 56B frame table + GNU Build-ID on real 197 MB libUE4.so
    let libue4 = libue4_path();
    if !libue4.is_file() {
        eprintln!(
            "Skipping real libUE4.so audit: {} not present (set HAYO_WORK_DIR)",
            libue4.display()
        );
        return;
    }
    let report = audit_all_12_sites_in_libue4_file(&libue4).expect("audit_all_12_sites_in_libue4_file");
    assert_eq!(report.build_id, LIBUE4_EXPECTED_BUILD_ID_HEX);
    assert_eq!(report.face_sites_verified, 7);
    assert_eq!(report.fps120_sites_verified, 5);
    assert_eq!(report.fps120_helpers_verified, 3);
    assert!(report.frame_table_verified);
    println!(
        "[VERIFIED real libUE4.so] build_id={} face_sites=7/7 fps120_sites=5/5 helpers=3/3 frame_table=56B OK",
        report.build_id
    );
}


// ===========================================================================
// v42 Custom Hybrid Skills + Unified GetLocalizedText Verification & ARM64 VM
// ===========================================================================

use hayo_hooks::arm64_asm::encode_branch;
use hayo_hooks::fps120_hooks::fps120_text_entries;
use hayo_hooks::skill_hooks::{
    build_skill_trampoline_bundle, clamp_blitz_elev_mult, clamp_blitz_range_bonus,
    clamp_blitz_sidespin_mult, clamp_blitz_spin_clamp, clamp_blitz_topspin_mult,
    clamp_blitz_trigger_gauge, clamp_shot_dispersion_mult, clamp_shot_power_mult,
    parse_custom_skills_config_json, verify_skill_hooks_in_libue4_file, CustomSkillBank,
    CustomSkillConfig, SkillControlPage, BLITZ_HOOK_SITES, BLITZ_RANGE_PLUS4_RESUME_RVA,
    BLITZ_TRIGGER_GAUGE50_MAIN_RESUME_RVA, BLITZ_TRIGGER_GAUGE50_OUTSIDE_GUARD_RESUME_RVA,
    BUILTIN_CUSTOM_SKILLS, COMPUTE_BALL_SPIN_BLITZ_STORE_RESUME_RVA,
    COMPUTE_BALL_SPIN_NORM_CLAMP_RESUME_RVA, COMPUTE_SHOT_DISPERSION_POST_HOOK_RESUME_RVA,
    COMPUTE_SHOT_POWER_FINAL_CLAMP_RVA, COMPUTE_SHOT_POWER_RESUME_RVA,
    COMPUTE_SHOT_VELOCITY_BLITZ_ELEV_RESUME_RVA, CUSTOM_SKILL_BANK_SIZE, CUSTOM_SKILL_RULE_SIZE,
    DEFAULT_SHOT_POWER_MULT, GET_MATCH_CTX_HELPER_RVA, GET_MATCH_MODE_HELPER_RVA,
    MATCH_PLAYER_HAS_SKILL_RVA, MATCH_PLAYER_PARAM_HAS_SKILL_RVA, SKILL_CONTROL_PAGE_MIN_SIZE,
};
use hayo_hooks::text_hooks::{
    build_text_override_bank, build_unified_text_trampoline, TextControlRegion,
    GET_LOCALIZED_TEXT_RESUME_RVA, GET_LOCALIZED_TEXT_RVA, TEXT_BANK_SIZE, UE4_REALLOC_HELPER_RVA,
};

/// Minimal exact AArch64 instruction interpreter for the subset emitted by `Arm64Asm`.
/// Executes the REAL emitted machine-code bytes directly against live host memory!
struct MiniArm64Vm {
    x: [u64; 31], // x0..x30
    sp: u64,
    v: [u64; 32], // low 64 bits (d0..d31 / s0..s31)
    pc: u64,
    n: bool,
    z: bool,
    c: bool,
    v_flag: bool,
    halted_at: Option<u64>,
    steps: usize,
}

impl MiniArm64Vm {
    fn new(pc: u64, sp: u64) -> Self {
        Self {
            x: [0; 31],
            sp,
            v: [0; 32],
            pc,
            n: false,
            z: false,
            c: false,
            v_flag: false,
            halted_at: None,
            steps: 0,
        }
    }

    fn rx(&self, r: u32) -> u64 {
        if r == 31 { 0 } else { self.x[r as usize] }
    }
    fn rx_sp(&self, r: u32) -> u64 {
        if r == 31 { self.sp } else { self.x[r as usize] }
    }
    fn wx(&mut self, r: u32, val: u64) {
        if r < 31 { self.x[r as usize] = val; }
    }
    fn wx_sp(&mut self, r: u32, val: u64) {
        if r == 31 { self.sp = val; } else { self.x[r as usize] = val; }
    }
    fn rs(&self, r: u32) -> f32 {
        f32::from_bits(self.v[r as usize] as u32)
    }
    fn ws(&mut self, r: u32, val: f32) {
        self.v[r as usize] = val.to_bits() as u64;
    }

    fn cond_holds(&self, cond: u32) -> bool {
        match cond {
            0x0 => self.z,                             // EQ
            0x1 => !self.z,                            // NE
            0x2 => self.c,                             // HS / CS
            0x8 => self.c && !self.z,                  // HI
            0xC => !self.z && (self.n == self.v_flag), // GT
            0xD => self.z || (self.n != self.v_flag),  // LE
            _ => panic!("Unsupported cond 0x{:x}", cond),
        }
    }

    fn sign_ext(val: u32, bits: u32) -> i64 {
        let shift = 64 - bits;
        ((val as i64) << shift) >> shift
    }

    /// Execute starting at `self.pc` until `ret` (returns `lr == sentinel`) or `br` outside code buffer.
    /// `on_blr` handles calls to external `libUE4.so` helper VAs.
    unsafe fn run<F>(
        &mut self,
        code_base: u64,
        code: &[u8],
        ret_sentinel: u64,
        mut on_blr: F,
    ) where
        F: FnMut(&mut Self, u64),
    {
        self.x[30] = ret_sentinel;
        let code_end = code_base + code.len() as u64;
        while self.steps < 10_000 {
            self.steps += 1;
            if self.pc == ret_sentinel {
                self.halted_at = Some(ret_sentinel);
                return;
            }
            if self.pc < code_base || self.pc + 4 > code_end {
                self.halted_at = Some(self.pc);
                return;
            }
            let off = (self.pc - code_base) as usize;
            let insn = u32::from_le_bytes(code[off..off + 4].try_into().unwrap());
            let mut next_pc = self.pc + 4;

            if insn == 0xD503_201F {
                // NOP
            } else if insn == 0xD65F_03C0 {
                // RET
                next_pc = self.x[30];
            } else if (insn & 0xFFFF_FC1F) == 0xD61F_0000 {
                // BR Xn
                let rn = (insn >> 5) & 31;
                next_pc = self.rx(rn);
            } else if (insn & 0xFFFF_FC1F) == 0xD63F_0000 {
                // BLR Xn
                let rn = (insn >> 5) & 31;
                let target = self.rx(rn);
                self.x[30] = next_pc;
                on_blr(self, target);
            } else if (insn & 0xFC00_0000) == 0x1400_0000 {
                // B imm26
                let imm = Self::sign_ext(insn & 0x03FF_FFFF, 26);
                next_pc = (self.pc as i64 + imm * 4) as u64;
            } else if (insn & 0xFF00_0010) == 0x5400_0000 {
                // B.cond imm19
                let cond = insn & 0xF;
                let imm = Self::sign_ext((insn >> 5) & 0x7FFFF, 19);
                if self.cond_holds(cond) {
                    next_pc = (self.pc as i64 + imm * 4) as u64;
                }
            } else if (insn & 0xFF00_0000) == 0xB400_0000 {
                // CBZ Xn
                let rt = insn & 31;
                let imm = Self::sign_ext((insn >> 5) & 0x7FFFF, 19);
                if self.rx(rt) == 0 {
                    next_pc = (self.pc as i64 + imm * 4) as u64;
                }
            } else if (insn & 0xFF00_0000) == 0x3400_0000 {
                // CBZ Wn
                let rt = insn & 31;
                let imm = Self::sign_ext((insn >> 5) & 0x7FFFF, 19);
                if (self.rx(rt) as u32) == 0 {
                    next_pc = (self.pc as i64 + imm * 4) as u64;
                }
            } else if (insn & 0xFF00_0000) == 0x3500_0000 {
                // CBNZ Wn
                let rt = insn & 31;
                let imm = Self::sign_ext((insn >> 5) & 0x7FFFF, 19);
                if (self.rx(rt) as u32) != 0 {
                    next_pc = (self.pc as i64 + imm * 4) as u64;
                }
            } else if (insn & 0xFF00_0000) == 0x3600_0000 {
                // TBZ Wn, #bit, imm14
                let rt = insn & 31;
                let bit = (insn >> 19) & 31;
                let imm = Self::sign_ext((insn >> 5) & 0x3FFF, 14);
                if (((self.rx(rt) as u32) >> bit) & 1) == 0 {
                    next_pc = (self.pc as i64 + imm * 4) as u64;
                }
            } else if (insn & 0xFF00_0000) == 0x5800_0000 {
                // LDR Xt, literal (imm19)
                let rt = insn & 31;
                let imm = Self::sign_ext((insn >> 5) & 0x7FFFF, 19);
                let addr = (self.pc as i64 + imm * 4) as u64;
                let loff = (addr - code_base) as usize;
                let val = u64::from_le_bytes(code[loff..loff + 8].try_into().unwrap());
                self.wx(rt, val);
            } else if (insn & 0xFFFF_FC00) == 0xC8DF_FC00 {
                // LDAR Xt, [Xn]
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let addr = self.rx_sp(rn);
                self.wx(rt, *(addr as *const u64));
            } else if (insn & 0xFFC0_0000) == 0xB940_0000 {
                // LDR Wt, [Xn, #uimm]
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let imm = ((insn >> 10) & 0xFFF) as u64 * 4;
                let addr = self.rx_sp(rn) + imm;
                self.wx(rt, *(addr as *const u32) as u64);
            } else if (insn & 0xFFC0_0000) == 0xF940_0000 {
                // LDR Xt, [Xn, #uimm]
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let imm = ((insn >> 10) & 0xFFF) as u64 * 8;
                let addr = self.rx_sp(rn) + imm;
                self.wx(rt, *(addr as *const u64));
            } else if (insn & 0xFFC0_0000) == 0xBD40_0000 {
                // LDR St, [Xn, #uimm]
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let imm = ((insn >> 10) & 0xFFF) as u64 * 4;
                let addr = self.rx_sp(rn) + imm;
                self.v[rt as usize] = *(addr as *const u32) as u64;
            } else if (insn & 0xFFC0_0000) == 0xBD00_0000 {
                // STR St, [Xn, #uimm]
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let imm = ((insn >> 10) & 0xFFF) as u64 * 4;
                let addr = self.rx_sp(rn) + imm;
                *(addr as *mut u32) = self.v[rt as usize] as u32;
            } else if (insn & 0xFFE0_0C00) == 0xBC00_0000 {
                // STUR St, [Xn, #simm9]
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let imm9 = Self::sign_ext((insn >> 12) & 0x1FF, 9);
                let addr = (self.rx_sp(rn) as i64 + imm9) as u64;
                *(addr as *mut u32) = self.v[rt as usize] as u32;
            } else if (insn & 0xFFE0_FC00) == 0xB860_5800 {
                // LDR Wt, [Xn, Wm, uxtw #2]
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let rm = (insn >> 16) & 31;
                let idx = (self.rx(rm) as u32) as u64;
                let addr = self.rx_sp(rn) + idx * 4;
                self.wx(rt, *(addr as *const u32) as u64);
            } else if (insn & 0xFFE0_0C00) == 0x7840_0400 {
                // LDRH Wt, [Xn], #imm9
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let imm9 = Self::sign_ext((insn >> 12) & 0x1FF, 9);
                let addr = self.rx_sp(rn);
                self.wx(rt, *(addr as *const u16) as u64);
                self.wx_sp(rn, (addr as i64 + imm9) as u64);
            } else if (insn & 0xFFE0_0C00) == 0x7800_0400 {
                // STRH Wt, [Xn], #imm9
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let imm9 = Self::sign_ext((insn >> 12) & 0x1FF, 9);
                let addr = self.rx_sp(rn);
                *(addr as *mut u16) = self.rx(rt) as u16;
                self.wx_sp(rn, (addr as i64 + imm9) as u64);
            } else if (insn & 0xFFC0_0000) == 0xF900_0000 {
                // STR Xt, [Xn, #uimm]
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let imm = ((insn >> 10) & 0xFFF) as u64 * 8;
                *((self.rx_sp(rn) + imm) as *mut u64) = self.rx(rt);
            } else if (insn & 0xFFC0_0000) == 0xB900_0000 {
                // STR Wt, [Xn, #uimm]
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let imm = ((insn >> 10) & 0xFFF) as u64 * 4;
                *((self.rx_sp(rn) + imm) as *mut u32) = self.rx(rt) as u32;
            } else if (insn & 0xFFC0_0000) == 0x2900_0000 {
                // STP Wt, Wt2, [Xn, #imm7*4]
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let rt2 = (insn >> 10) & 31;
                let imm = Self::sign_ext((insn >> 15) & 0x7F, 7) * 4;
                let addr = (self.rx_sp(rn) as i64 + imm) as u64;
                *(addr as *mut u32) = self.rx(rt) as u32;
                *((addr + 4) as *mut u32) = self.rx(rt2) as u32;
            } else if (insn & 0xFFC0_0000) == 0xA980_0000 {
                // STP Xt, Xt2, [Xn, #imm7*8]!
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let rt2 = (insn >> 10) & 31;
                let imm = Self::sign_ext((insn >> 15) & 0x7F, 7) * 8;
                let addr = (self.rx_sp(rn) as i64 + imm) as u64;
                self.wx_sp(rn, addr);
                *(addr as *mut u64) = self.rx(rt);
                *((addr + 8) as *mut u64) = self.rx(rt2);
            } else if (insn & 0xFFC0_0000) == 0xA900_0000 {
                // STP Xt, Xt2, [Xn, #imm7*8]
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let rt2 = (insn >> 10) & 31;
                let imm = Self::sign_ext((insn >> 15) & 0x7F, 7) * 8;
                let addr = (self.rx_sp(rn) as i64 + imm) as u64;
                *(addr as *mut u64) = self.rx(rt);
                *((addr + 8) as *mut u64) = self.rx(rt2);
            } else if (insn & 0xFFC0_0000) == 0xA940_0000 {
                // LDP Xt, Xt2, [Xn, #imm7*8]
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let rt2 = (insn >> 10) & 31;
                let imm = Self::sign_ext((insn >> 15) & 0x7F, 7) * 8;
                let addr = (self.rx_sp(rn) as i64 + imm) as u64;
                self.wx(rt, *(addr as *const u64));
                self.wx(rt2, *((addr + 8) as *const u64));
            } else if (insn & 0xFFC0_0000) == 0xA8C0_0000 {
                // LDP Xt, Xt2, [Xn], #imm7*8
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let rt2 = (insn >> 10) & 31;
                let imm = Self::sign_ext((insn >> 15) & 0x7F, 7) * 8;
                let addr = self.rx_sp(rn);
                self.wx(rt, *(addr as *const u64));
                self.wx(rt2, *((addr + 8) as *const u64));
                self.wx_sp(rn, (addr as i64 + imm) as u64);
            } else if (insn & 0xFFC0_0000) == 0x6D00_0000 {
                // STP Dt, Dt2, [Xn, #imm7*8]
                let dt = insn & 31;
                let rn = (insn >> 5) & 31;
                let dt2 = (insn >> 10) & 31;
                let imm = Self::sign_ext((insn >> 15) & 0x7F, 7) * 8;
                let addr = (self.rx_sp(rn) as i64 + imm) as u64;
                *(addr as *mut u64) = self.v[dt as usize];
                *((addr + 8) as *mut u64) = self.v[dt2 as usize];
            } else if (insn & 0xFFC0_0000) == 0x6D40_0000 {
                // LDP Dt, Dt2, [Xn, #imm7*8]
                let dt = insn & 31;
                let rn = (insn >> 5) & 31;
                let dt2 = (insn >> 10) & 31;
                let imm = Self::sign_ext((insn >> 15) & 0x7F, 7) * 8;
                let addr = (self.rx_sp(rn) as i64 + imm) as u64;
                self.v[dt as usize] = *(addr as *const u64);
                self.v[dt2 as usize] = *((addr + 8) as *const u64);
            } else if (insn & 0xFFFF_FFE0) == 0xD53B_4200 {
                // MRS Xt, NZCV
                let rt = insn & 31;
                let nzcv = ((self.n as u64) << 31)
                    | ((self.z as u64) << 30)
                    | ((self.c as u64) << 29)
                    | ((self.v_flag as u64) << 28);
                self.wx(rt, nzcv);
            } else if (insn & 0xFFFF_FFE0) == 0xD51B_4200 {
                // MSR NZCV, Xt
                let rt = insn & 31;
                let v = self.rx(rt);
                self.n = ((v >> 31) & 1) != 0;
                self.z = ((v >> 30) & 1) != 0;
                self.c = ((v >> 29) & 1) != 0;
                self.v_flag = ((v >> 28) & 1) != 0;
            } else if (insn & 0x9F00_0000) == 0x1000_0000 {
                // ADR Xd, label
                let rd = insn & 31;
                let immlo = (insn >> 29) & 0x3;
                let immhi = (insn >> 5) & 0x7FFFF;
                let imm21 = Self::sign_ext((immhi << 2) | immlo, 21);
                self.wx(rd, (self.pc as i64 + imm21) as u64);
            } else if (insn & 0xFFE0_0C00) == 0x9A80_0000 {
                // CSEL Xd, Xn, Xm, cond
                let rd = insn & 31;
                let rn = (insn >> 5) & 31;
                let cond = (insn >> 12) & 0xF;
                let rm = (insn >> 16) & 31;
                let val = if self.cond_holds(cond) {
                    self.rx(rn)
                } else {
                    self.rx(rm)
                };
                self.wx(rd, val);
            } else if (insn & 0xFFC0_0000) == 0x7940_0000 {
                // LDRH Wt, [Xn, #uimm*2]
                let rt = insn & 31;
                let rn = (insn >> 5) & 31;
                let imm = ((insn >> 10) & 0xFFF) as u64 * 2;
                let addr = self.rx_sp(rn) + imm;
                self.wx(rt, *(addr as *const u16) as u64);
            } else if (insn & 0xFF80_0000) == 0x9100_0000 {
                // ADD Xd, Xn, #imm12
                let rd = insn & 31;
                let rn = (insn >> 5) & 31;
                let imm = ((insn >> 10) & 0xFFF) as u64;
                self.wx_sp(rd, self.rx_sp(rn).wrapping_add(imm));
            } else if (insn & 0xFFE0_0000) == 0x8B00_0000 {
                // ADD Xd, Xn, Xm{, lsl #imm6}
                let rd = insn & 31;
                let rn = (insn >> 5) & 31;
                let rm = (insn >> 16) & 31;
                let imm6 = (insn >> 10) & 0x3F;
                self.wx(rd, self.rx(rn).wrapping_add(self.rx(rm) << imm6));
            } else if (insn & 0xFFE0_FC00) == 0xCB00_0000 {
                // SUB Xd, Xn, Xm
                let rd = insn & 31;
                let rn = (insn >> 5) & 31;
                let rm = (insn >> 16) & 31;
                self.wx(rd, self.rx(rn).wrapping_sub(self.rx(rm)));
            } else if (insn & 0xFF80_0000) == 0x5100_0000 {
                // SUB Wd, Wn, #imm12
                let rd = insn & 31;
                let rn = (insn >> 5) & 31;
                let imm = (insn >> 10) & 0xFFF;
                self.wx(rd, (self.rx_sp(rn) as u32).wrapping_sub(imm) as u64);
            } else if (insn & 0xFF80_0000) == 0xD100_0000 {
                // SUB Xd, Xn, #imm12
                let rd = insn & 31;
                let rn = (insn >> 5) & 31;
                let imm = ((insn >> 10) & 0xFFF) as u64;
                self.wx_sp(rd, self.rx_sp(rn).wrapping_sub(imm));
            } else if (insn & 0xFF80_0000) == 0xF100_0000 {
                // SUBS Xd, Xn, #imm12 (incl. CMP Xn, #imm12)
                let rd = insn & 31;
                let rn = (insn >> 5) & 31;
                let imm = ((insn >> 10) & 0xFFF) as u64;
                let a = self.rx_sp(rn);
                let (res, borrow) = a.overflowing_sub(imm);
                let (_, s_ovf) = (a as i64).overflowing_sub(imm as i64);
                self.n = (res >> 63) != 0;
                self.z = res == 0;
                self.c = !borrow;
                self.v_flag = s_ovf;
                self.wx(rd, res);
            } else if (insn & 0xFFE0_FC00) == 0xEB00_0000 {
                // SUBS Xd, Xn, Xm (incl. CMP Xn, Xm)
                let rd = insn & 31;
                let rn = (insn >> 5) & 31;
                let rm = (insn >> 16) & 31;
                let a = self.rx(rn);
                let b = self.rx(rm);
                let (res, borrow) = a.overflowing_sub(b);
                let (_, s_ovf) = (a as i64).overflowing_sub(b as i64);
                self.n = (res >> 63) != 0;
                self.z = res == 0;
                self.c = !borrow;
                self.v_flag = s_ovf;
                self.wx(rd, res);
            } else if (insn & 0xFF80_0000) == 0x7100_0000 {
                // SUBS Wd, Wn, #imm12 (incl. CMP)
                let rd = insn & 31;
                let rn = (insn >> 5) & 31;
                let imm = (insn >> 10) & 0xFFF;
                let a = self.rx_sp(rn) as u32;
                let (res, borrow) = a.overflowing_sub(imm);
                let (_, s_ovf) = (a as i32).overflowing_sub(imm as i32);
                self.n = (res >> 31) != 0;
                self.z = res == 0;
                self.c = !borrow;
                self.v_flag = s_ovf;
                self.wx(rd, res as u64);
            } else if (insn & 0xFFE0_FC1F) == 0x6B00_001F {
                // CMP Wn, Wm
                let rn = (insn >> 5) & 31;
                let rm = (insn >> 16) & 31;
                let a = self.rx(rn) as u32;
                let b = self.rx(rm) as u32;
                let (res, borrow) = a.overflowing_sub(b);
                let (_, s_ovf) = (a as i32).overflowing_sub(b as i32);
                self.n = (res >> 31) != 0;
                self.z = res == 0;
                self.c = !borrow;
                self.v_flag = s_ovf;
            } else if (insn & 0xFFE0_FC00) == 0x0A00_0000 {
                // AND Wd, Wn, Wm
                let rd = insn & 31;
                let rn = (insn >> 5) & 31;
                let rm = (insn >> 16) & 31;
                self.wx(rd, ((self.rx(rn) as u32) & (self.rx(rm) as u32)) as u64);
            } else if (insn & 0xFFFF_FC00) == 0x1200_0000 {
                // AND Wd, Wn, #1
                let rd = insn & 31;
                let rn = (insn >> 5) & 31;
                self.wx(rd, ((self.rx(rn) as u32) & 1) as u64);
            } else if (insn & 0xFFE0_FC00) == 0x2A00_0000 {
                // ORR Wd, Wn, Wm (incl. MOV Wd, Wm when Rn=31)
                let rd = insn & 31;
                let rn = (insn >> 5) & 31;
                let rm = (insn >> 16) & 31;
                self.wx(rd, ((self.rx(rn) as u32) | (self.rx(rm) as u32)) as u64);
            } else if (insn & 0xFFE0_FFE0) == 0xAA00_03E0 {
                // MOV Xd, Xm
                let rd = insn & 31;
                let rm = (insn >> 16) & 31;
                self.wx(rd, self.rx(rm));
            } else if (insn & 0xFFE0_0000) == 0x5280_0000 {
                // MOVZ Wd, #imm16
                let rd = insn & 31;
                let imm16 = (insn >> 5) & 0xFFFF;
                self.wx(rd, imm16 as u64);
            } else if (insn & 0xFFE0_FC00) == 0x5300_7C00 {
                // LSR Wd, Wn, #shift
                let rd = insn & 31;
                let rn = (insn >> 5) & 31;
                let shift = (insn >> 16) & 31;
                self.wx(rd, ((self.rx(rn) as u32) >> shift) as u64);
            } else if (insn & 0xFFE0_FC00) == 0x1AC0_2400 {
                // LSR Wd, Wn, Wm
                let rd = insn & 31;
                let rn = (insn >> 5) & 31;
                let rm = (insn >> 16) & 31;
                let sh = (self.rx(rm) as u32) & 31;
                self.wx(rd, ((self.rx(rn) as u32) >> sh) as u64);
            } else if (insn & 0xFFFF_FC00) == 0xD37F_F800 {
                // LSL Xd, Xn, #1
                let rd = insn & 31;
                let rn = (insn >> 5) & 31;
                self.wx(rd, self.rx(rn) << 1);
            } else if (insn & 0xFFFF_FC00) == 0x1E20_4000 {
                // FMOV Sd, Sn
                let sd = insn & 31;
                let sn = (insn >> 5) & 31;
                self.ws(sd, self.rs(sn));
            } else if (insn & 0xFFE0_1FE0) == 0x1E20_1000 {
                // FMOV Sd, #imm8 (VFPExpandImm 32-bit IEEE-754)
                let sd = insn & 31;
                let imm8 = (insn >> 13) & 0xFF;
                let a = (imm8 >> 7) & 1;
                let b = (imm8 >> 6) & 1;
                let not_b = b ^ 1;
                let c_to_h = imm8 & 0x3F;
                let rep_b = if b != 0 { 0x1Fu32 } else { 0u32 };
                let bits = (a << 31) | (not_b << 30) | (rep_b << 25) | (c_to_h << 19);
                self.ws(sd, f32::from_bits(bits));
            } else if (insn & 0xFFE0_FC1F) == 0x1E20_2000 {
                // FCMP Sn, Sm
                let sn = (insn >> 5) & 31;
                let sm = (insn >> 16) & 31;
                let a = self.rs(sn);
                let b = self.rs(sm);
                if a.is_nan() || b.is_nan() {
                    self.n = false;
                    self.z = false;
                    self.c = true;
                    self.v_flag = true;
                } else if a == b {
                    self.n = false;
                    self.z = true;
                    self.c = true;
                    self.v_flag = false;
                } else if a < b {
                    self.n = true;
                    self.z = false;
                    self.c = false;
                    self.v_flag = false;
                } else {
                    self.n = false;
                    self.z = false;
                    self.c = true;
                    self.v_flag = false;
                }
            } else if (insn & 0xFFE0_FC00) == 0x1E20_0800 {
                // FMUL Sd, Sn, Sm
                let sd = insn & 31;
                let sn = (insn >> 5) & 31;
                let sm = (insn >> 16) & 31;
                self.ws(sd, self.rs(sn) * self.rs(sm));
            } else if (insn & 0xFFE0_FC00) == 0x1E20_2800 {
                // FADD Sd, Sn, Sm
                let sd = insn & 31;
                let sn = (insn >> 5) & 31;
                let sm = (insn >> 16) & 31;
                self.ws(sd, self.rs(sn) + self.rs(sm));
            } else {
                panic!("Unimplemented ARM64 opcode 0x{:08x} at pc=0x{:x}", insn, self.pc);
            }
            self.pc = next_pc;
        }
        panic!("ARM64 VM exceeded step limit!");
    }
}

#[test]
fn test_custom_skills_struct_layout_and_config_parsing() {
    assert_eq!(CUSTOM_SKILL_RULE_SIZE, 32);
    assert_eq!(CUSTOM_SKILL_BANK_SIZE, 320);
    assert_eq!(SKILL_CONTROL_PAGE_MIN_SIZE, 832);
    assert!(TEXT_BANK_SIZE < 8192);

    // Exact ABI offset verification for ARM64 trampolines (+0x00..+0x11F preserved, +0x120..+0x13F Super Blitz)
    let bank = CustomSkillBank::default();
    let base = (&bank as *const CustomSkillBank) as usize;
    assert_eq!((&bank.enabled as *const _ as usize) - base, 0x00);
    assert_eq!((&bank.rule_count as *const _ as usize) - base, 0x04);
    assert_eq!((&bank.sentinel_mask as *const _ as usize) - base, 0x08);
    assert_eq!((&bank.shot_power_mult as *const _ as usize) - base, 0x14);
    assert_eq!((&bank.shot_power_sentinel as *const _ as usize) - base, 0x18);
    assert_eq!((&bank.generation as *const _ as usize) - base, 0x1C);
    assert_eq!((&bank.rules as *const _ as usize) - base, 0x20);
    assert_eq!((&bank.blitz_enabled as *const _ as usize) - base, 0x120);
    assert_eq!((&bank.blitz_trigger_gauge as *const _ as usize) - base, 0x124);
    assert_eq!((&bank.blitz_range_bonus as *const _ as usize) - base, 0x128);
    assert_eq!((&bank.blitz_topspin_mult as *const _ as usize) - base, 0x12C);
    assert_eq!((&bank.blitz_sidespin_mult as *const _ as usize) - base, 0x130);
    assert_eq!((&bank.blitz_spin_clamp as *const _ as usize) - base, 0x134);
    assert_eq!((&bank.blitz_elev_mult as *const _ as usize) - base, 0x138);
    assert_eq!((&bank.shot_dispersion_mult as *const _ as usize) - base, 0x13C);

    let ctrl_page = SkillControlPage {
        active_bank_va: 0,
        generation: 0,
        _pad0: [0; 52],
        slot0: CustomSkillBank::default(),
        _pad1: [0; 128],
        slot1: CustomSkillBank::default(),
    };
    let pbase = (&ctrl_page as *const SkillControlPage) as usize;
    assert_eq!((&ctrl_page.slot0 as *const _ as usize) - pbase, 0x040);
    assert_eq!((&ctrl_page.slot1 as *const _ as usize) - pbase, 0x200);

    // Clamping rules for shot_power_mult and all 7 Super Blitz fields
    assert_eq!(clamp_shot_power_mult(0.5), 1.0);
    assert_eq!(clamp_shot_power_mult(1.0), 1.0);
    assert_eq!(clamp_shot_power_mult(1.05), 1.05);
    assert_eq!(clamp_shot_power_mult(1.22), 1.22);
    assert_eq!(clamp_shot_power_mult(2.5), 1.35);
    assert_eq!(clamp_shot_power_mult(f32::NAN), 1.0);
    assert_eq!(clamp_shot_power_mult(f32::INFINITY), 1.0);

    assert_eq!(clamp_blitz_trigger_gauge(0.01), 0.10);
    assert_eq!(clamp_blitz_trigger_gauge(0.20), 0.20);
    assert_eq!(clamp_blitz_trigger_gauge(0.99), 0.50);
    assert_eq!(clamp_blitz_trigger_gauge(f32::NAN), 0.20);

    assert_eq!(clamp_blitz_range_bonus(1.0), 4.0);
    assert_eq!(clamp_blitz_range_bonus(12.0), 12.0);
    assert_eq!(clamp_blitz_range_bonus(40.0), 20.0);

    assert_eq!(clamp_blitz_topspin_mult(0.5), 1.0);
    assert_eq!(clamp_blitz_topspin_mult(2.50), 2.50);
    assert_eq!(clamp_blitz_topspin_mult(9.0), 3.5);

    assert_eq!(clamp_blitz_sidespin_mult(0.5), 1.0);
    assert_eq!(clamp_blitz_sidespin_mult(1.45), 1.45);
    assert_eq!(clamp_blitz_sidespin_mult(5.0), 2.2);

    assert_eq!(clamp_blitz_spin_clamp(5.0), 8.5);
    assert_eq!(clamp_blitz_spin_clamp(13.5), 13.5);
    assert_eq!(clamp_blitz_spin_clamp(30.0), 18.0);

    assert_eq!(clamp_blitz_elev_mult(0.1), 0.60);
    assert_eq!(clamp_blitz_elev_mult(1.15), 1.15);
    assert_eq!(clamp_blitz_elev_mult(3.0), 1.50);

    assert_eq!(clamp_shot_dispersion_mult(0.01), 0.10);
    assert_eq!(clamp_shot_dispersion_mult(0.30), 0.30);
    assert_eq!(clamp_shot_dispersion_mult(2.5), 1.0);

    // Default config: all 5 built-in custom skills + recalibrated Super Blitz Recommended defaults
    let def = parse_custom_skills_config_json("").unwrap();
    assert!(def.enabled);
    assert!(def.blitz_enabled);
    assert_eq!(def.rules.len(), 5);
    assert_eq!(def.shot_power_mult, DEFAULT_SHOT_POWER_MULT);
    assert_eq!(def.shot_power_mult, 1.05);
    assert_eq!(def.blitz_trigger_gauge, 0.20);
    assert_eq!(def.blitz_range_bonus, 12.0);
    assert_eq!(def.blitz_topspin_mult, 2.50);
    assert_eq!(def.blitz_sidespin_mult, 1.45);
    assert_eq!(def.blitz_spin_clamp, 13.5);
    assert_eq!(def.blitz_elev_mult, 1.15);
    assert_eq!(def.shot_dispersion_mult, 0.30);
    assert_eq!(def.collect_text_entries().len(), 10);

    // Legacy v42 JSON backward compatibility + clamping
    let cfg = parse_custom_skills_config_json(
        r#"{"enabled":true,"shot_power_mult":1.9,"enabled_skills":["omega_finisher","titan_wall"]}"#,
    )
    .unwrap();
    assert_eq!(cfg.rules.len(), 2);
    assert_eq!(cfg.shot_power_mult, 1.35);
    assert!(cfg.blitz_enabled);
    assert_eq!(cfg.blitz_trigger_gauge, 0.20);
    assert_eq!(cfg.collect_text_entries().len(), 4);

    // All 3 Super Blitz Presets (Standard, Super Blitz, Max Curve + Dip)
    let p_std = parse_custom_skills_config_json(
        r#"{"enabled":true,"blitz_enabled":false,"shot_power_mult":1.0,"shot_dispersion_mult":1.0}"#,
    )
    .unwrap();
    assert!(!p_std.blitz_enabled);
    assert_eq!(p_std.shot_power_mult, 1.0);
    assert_eq!(p_std.shot_dispersion_mult, 1.0);

    let p_max = parse_custom_skills_config_json(
        r#"{"enabled":true,"blitz_enabled":1,"blitz_trigger_gauge":0.20,"blitz_range_bonus":14.0,"blitz_topspin_mult":2.85,"blitz_sidespin_mult":1.65,"blitz_spin_clamp":15.0,"blitz_elev_mult":1.10,"shot_dispersion_mult":0.25,"shot_power_mult":1.08}"#,
    )
    .unwrap();
    assert!(p_max.blitz_enabled);
    assert_eq!(p_max.blitz_trigger_gauge, 0.20);
    assert_eq!(p_max.blitz_range_bonus, 14.0);
    assert_eq!(p_max.blitz_topspin_mult, 2.85);
    assert_eq!(p_max.blitz_sidespin_mult, 1.65);
    assert_eq!(p_max.blitz_spin_clamp, 15.0);
    assert_eq!(p_max.blitz_elev_mult, 1.10);
    assert_eq!(p_max.shot_dispersion_mult, 0.25);
    assert_eq!(p_max.shot_power_mult, 1.08);

    // Invalid JSON rejected
    assert!(parse_custom_skills_config_json("{not valid").is_err());
    assert!(parse_custom_skills_config_json(r#"{"shot_power_sentinel":75}"#).is_err());
    assert!(parse_custom_skills_config_json(r#"{"blitz_enabled":"yes"}"#).is_err());
    assert!(parse_custom_skills_config_json(r#"{"blitz_topspin_mult":true}"#).is_err());
}

#[test]
fn test_custom_skills_arm64_trampolines_emulated_execution() {
    let base: u64 = 0x70_0000_0000;
    let mut ctrl = Box::new(SkillControlPage {
        active_bank_va: 0,
        generation: 1,
        _pad0: [0; 52],
        slot0: CustomSkillConfig::default().to_bank(1),
        _pad1: [0; 128],
        slot1: CustomSkillBank::default(),
    });
    ctrl.active_bank_va = (&ctrl.slot0 as *const CustomSkillBank) as u64;
    let ctrl_ptr_va = (&ctrl.active_bank_va as *const u64) as u64;

    let bundle = build_skill_trampoline_bundle(base, ctrl_ptr_va).expect("build bundle");
    assert!(bundle.bytes.len() <= 4096, "Bundle {} B exceeds 4 KiB page", bundle.bytes.len());
    let code_base = bundle.bytes.as_ptr() as u64;
    let hs_entry = code_base + bundle.has_skill_entry_off as u64;
    let shot_entry = code_base + bundle.shot_power_entry_off as u64;

    // Verify branch encodings for ALL 9 match sites fit easily within +/-128 MiB from one near page
    let near_page = base + 0x08C5_A000;
    assert!(encode_branch(base + MATCH_PLAYER_PARAM_HAS_SKILL_RVA, near_page + bundle.has_skill_entry_off as u64).is_ok());
    assert!(encode_branch(base + COMPUTE_SHOT_POWER_FINAL_CLAMP_RVA, near_page + bundle.shot_power_entry_off as u64).is_ok());
    for (spec, &entry_off) in BLITZ_HOOK_SITES.iter().zip(bundle.blitz_entry_offsets().iter()) {
        assert!(
            encode_branch(base + spec.rva, near_page + entry_off as u64).is_ok(),
            "Branch out of range for {}",
            spec.name
        );
    }

    let mut stack = vec![0u8; 4096];
    let stack_top = stack.as_mut_ptr() as u64 + 3840;
    let ret_sentinel = 0xDEAD_BEEF_CAFE_0000u64;

    let eval_has_skill = |param_ptr: u64, skill_id: u32| -> u32 {
        let mut vm = MiniArm64Vm::new(hs_entry, stack_top);
        vm.x[0] = param_ptr;
        vm.x[1] = skill_id as u64;
        // Fill callee-saved regs with sentinels to verify leaf trampoline never touches them
        for r in 19..=29 {
            vm.x[r] = 0x1111_0000_0000_0000 + r as u64;
        }
        unsafe {
            vm.run(code_base, &bundle.bytes, ret_sentinel, |_, target| {
                panic!("HasSkill leaf trampoline unexpectedly called 0x{:x}", target);
            });
        }
        assert_eq!(vm.halted_at, Some(ret_sentinel));
        assert_eq!(vm.sp, stack_top);
        for r in 19..=29 {
            assert_eq!(vm.x[r], 0x1111_0000_0000_0000 + r as u64);
        }
        vm.x[0] as u32
    };

    // 1. Null param & out-of-range skill IDs (>= 75)
    assert_eq!(eval_has_skill(0, 51), 0);
    let mut param = [0u8; 0xEC];
    let param_ptr = param.as_mut_ptr() as u64;
    let set_raw_bit = |buf: &mut [u8; 0xEC], bit: u32| {
        let off = 0xC0 + ((bit / 32) as usize) * 4;
        let mut w = u32::from_le_bytes(buf[off..off + 4].try_into().unwrap());
        w |= 1u32 << (bit % 32);
        buf[off..off + 4].copy_from_slice(&w.to_le_bytes());
    };
    set_raw_bit(&mut param, 0);
    set_raw_bit(&mut param, 37);
    assert_eq!(eval_has_skill(param_ptr, 75), 0);
    assert_eq!(eval_has_skill(param_ptr, 999), 0);

    // 2. Normal player (no sentinels): fast-path returns exact raw bits
    assert_eq!(eval_has_skill(param_ptr, 0), 1);
    assert_eq!(eval_has_skill(param_ptr, 37), 1);
    assert_eq!(eval_has_skill(param_ptr, 51), 0);
    assert_eq!(eval_has_skill(param_ptr, 69), 0);

    // 3. Test EVERY ONE of the 5 Built-in Custom Hybrid Skills individually
    for spec in &BUILTIN_CUSTOM_SKILLS {
        let mut p = [0u8; 0xEC];
        set_raw_bit(&mut p, spec.sentinel_match_id);
        let pptr = p.as_mut_ptr() as u64;

        // Sentinel self-check (suppress_self == false -> 1 for THAMES 69; true -> 0 for others)
        let expected_self = if spec.suppress_self { 0 } else { 1 };
        assert_eq!(
            eval_has_skill(pptr, spec.sentinel_match_id),
            expected_self,
            "suppress_self mismatch for {}",
            spec.key
        );

        // Every skill in 0..75 matches expected expansion bit-for-bit
        for id in 0..75u32 {
            let expected = if spec.expand_match_ids.contains(&id) {
                1
            } else if id == spec.sentinel_match_id {
                expected_self
            } else {
                0
            };
            assert_eq!(
                eval_has_skill(pptr, id),
                expected,
                "skill {} query id={} mismatch",
                spec.key,
                id
            );
        }
    }

    // 4. Disabled bank returns raw bits unchanged (no expansion, no suppression)
    ctrl.slot0.enabled = 0;
    let mut p_amz = [0u8; 0xEC];
    set_raw_bit(&mut p_amz, 71);
    assert_eq!(eval_has_skill(p_amz.as_ptr() as u64, 71), 1);
    assert_eq!(eval_has_skill(p_amz.as_ptr() as u64, 47), 0);
    ctrl.slot0.enabled = 1;

    // 5. ComputeShotPower_FinalClamp trampoline tests
    let shot_resume = base + COMPUTE_SHOT_POWER_RESUME_RVA;
    let fn_get_ctx = base + GET_MATCH_CTX_HELPER_RVA;
    let fn_get_mode = base + GET_MATCH_MODE_HELPER_RVA;
    let fn_player_has_skill = base + MATCH_PLAYER_HAS_SKILL_RVA;

    let run_shot = |s8_in: f32, mode_val: u32, player_has_69: bool| -> (f32, usize) {
        let mut vm = MiniArm64Vm::new(shot_entry, stack_top);
        vm.ws(8, s8_in);
        vm.x[19] = 0x7000_1111_2222; // MatchPlayer*
        vm.x[21] = 0x7000_3333_4444; // match ctx
        vm.x[26] = 0x7000_5555_6666; // TPIDR_EL0
        vm.x[29] = stack_top + 0x40; // caller fp
        let mut call_count = 0usize;
        unsafe {
            vm.run(code_base, &bundle.bytes, ret_sentinel, |v, target| {
                call_count += 1;
                if target == fn_get_ctx {
                    assert_eq!(v.x[0], 0x7000_3333_4444);
                    v.x[0] = 0x7000_7777_8888;
                } else if target == fn_get_mode {
                    assert_eq!(v.x[0], 0x7000_7777_8888);
                    v.x[0] = mode_val as u64;
                } else if target == fn_player_has_skill {
                    assert_ne!(mode_val, 3, "Must NEVER call MatchPlayer::HasSkill on mode-3 path!");
                    assert_eq!(v.x[0], 0x7000_1111_2222);
                    assert_eq!(v.x[1], 69);
                    v.x[0] = if player_has_69 { 1 } else { 0 };
                } else {
                    panic!("Unexpected helper call 0x{:x}", target);
                }
            });
        }
        assert_eq!(vm.halted_at, Some(shot_resume));
        assert_eq!(vm.sp, stack_top);
        assert_eq!(vm.x[26], 0x7000_5555_6666);
        assert_eq!(vm.x[29], stack_top + 0x40);
        assert_eq!(vm.rs(8), s8_in);
        (vm.rs(0), call_count)
    };

    // Default recalibrated mult = 1.05f -> 105.0f for Omega Finisher, 100.0f for normal player
    let (v, calls) = run_shot(100.0, 1, true);
    assert!((v - 105.0).abs() < 1e-4, "expected 105.0, got {}", v);
    assert_eq!(calls, 3);
    let (v, calls) = run_shot(100.0, 1, false);
    assert_eq!(v, 100.0);
    assert_eq!(calls, 3);

    // Explicit mult = 1.0f -> fast passthrough, 0 helper calls
    ctrl.slot0.shot_power_mult = 1.0;
    let (v, calls) = run_shot(100.0, 1, true);
    assert_eq!(v, 100.0);
    assert_eq!(calls, 0);

    // Enabled mult = 1.25f + Omega Finisher (69) -> 125.0f
    ctrl.slot0.shot_power_mult = 1.25;
    let (v, calls) = run_shot(100.0, 1, true);
    assert_eq!(v, 125.0);
    assert_eq!(calls, 3);

    // Enabled mult = 1.25f, player WITHOUT 69 -> unchanged 100.0f
    let (v, calls) = run_shot(100.0, 1, false);
    assert_eq!(v, 100.0);
    assert_eq!(calls, 3);

    // Enabled mult = 1.25f, MODE-3 path (x19 overwritten!) -> guard skips HasSkill, unchanged 85.0f!
    let (v, calls) = run_shot(85.0, 3, true);
    assert_eq!(v, 85.0);
    assert_eq!(calls, 2);

    // Corrupted NaN mult -> NaN-safe B.GT passthrough, 0 helper calls
    ctrl.slot0.shot_power_mult = f32::NAN;
    let (v, calls) = run_shot(92.0, 1, true);
    assert_eq!(v, 92.0);
    assert_eq!(calls, 0);
}

#[test]
fn test_super_blitz_curler_7_trampolines_arm64_vm() {
    let base: u64 = 0x70_0000_0000;
    let mut ctrl = Box::new(SkillControlPage {
        active_bank_va: 0,
        generation: 1,
        _pad0: [0; 52],
        slot0: CustomSkillConfig::default().to_bank(1),
        _pad1: [0; 128],
        slot1: CustomSkillBank::default(),
    });
    ctrl.active_bank_va = (&ctrl.slot0 as *const CustomSkillBank) as u64;
    let ctrl_ptr_va = (&ctrl.active_bank_va as *const u64) as u64;

    let bundle = build_skill_trampoline_bundle(base, ctrl_ptr_va).expect("build bundle");
    let code_base = bundle.bytes.as_ptr() as u64;
    let fn_player_has_skill = base + MATCH_PLAYER_HAS_SKILL_RVA;
    let ret_sentinel = 0xDEAD_BEEF_CAFE_0000u64;

    let mut stack = vec![0u8; 4096];
    let stack_top = stack.as_mut_ptr() as u64 + 3840;

    // -----------------------------------------------------------------------
    // 1 & 2. BlitzTrigger_Gauge50_Main (0x06D68648) & OutsideGuard (0x06D68528)
    // -----------------------------------------------------------------------
    let trigger_cases = [
        (
            "BlitzTrigger_Gauge50_Main",
            code_base + bundle.blitz_trigger_main_entry_off as u64,
            base + BLITZ_TRIGGER_GAUGE50_MAIN_RESUME_RVA,
        ),
        (
            "BlitzTrigger_Gauge50_OutsideGuard",
            code_base + bundle.blitz_trigger_outside_entry_off as u64,
            base + BLITZ_TRIGGER_GAUGE50_OUTSIDE_GUARD_RESUME_RVA,
        ),
    ];

    for (name, entry_va, resume_va) in trigger_cases {
        let run_trig = |w23: u32, x21: u64, has_69: bool| -> (f32, usize) {
            let mut vm = MiniArm64Vm::new(entry_va, stack_top);
            vm.x[21] = x21;
            vm.x[23] = w23 as u64;
            vm.ws(8, 0.32); // callee-saved power_gauge
            vm.x[29] = stack_top + 0x80;
            let mut calls = 0usize;
            unsafe {
                vm.run(code_base, &bundle.bytes, ret_sentinel, |v, target| {
                    assert_eq!(target, fn_player_has_skill, "{} unexpected call 0x{:x}", name, target);
                    assert_eq!(v.x[0], x21);
                    assert_eq!(v.x[1] as u32, 69);
                    calls += 1;
                    // Clobber volatile FP regs inside callee to prove caller doesn't depend on them
                    v.ws(0, 999.0);
                    v.ws(1, -999.0);
                    v.x[0] = if has_69 { 1 } else { 0 };
                });
            }
            assert_eq!(vm.halted_at, Some(resume_va), "{} bad resume", name);
            assert_eq!(vm.sp, stack_top);
            assert_eq!(vm.x[29], stack_top + 0x80);
            assert_eq!(vm.rs(8), 0.32);
            (vm.rs(0), calls)
        };

        // THAMES enabled -> 0.20f
        ctrl.slot0.blitz_enabled = 1;
        let (g, c) = run_trig(1, 0x7000_AAAA_0000, true);
        assert!((g - 0.20).abs() < 1e-6, "{} THAMES got {}", name, g);
        assert_eq!(c, 1);

        // Non-THAMES (AI / normal player with Blitz Curler 51) -> vanilla 0.50f
        let (g, c) = run_trig(1, 0x7000_AAAA_0000, false);
        assert_eq!(g, 0.50, "{} non-THAMES got {}", name, g);
        assert_eq!(c, 1);

        // w23 == 0 (no Blitz Curler 51) -> O(1) fast skip, 0 calls, vanilla 0.50f
        let (g, c) = run_trig(0, 0x7000_AAAA_0000, true);
        assert_eq!(g, 0.50);
        assert_eq!(c, 0);

        // Null x21 guard -> 0 calls, vanilla 0.50f
        let (g, c) = run_trig(1, 0, true);
        assert_eq!(g, 0.50);
        assert_eq!(c, 0);

        // blitz_enabled = 0 -> passthrough, 0 calls, vanilla 0.50f
        ctrl.slot0.blitz_enabled = 0;
        let (g, c) = run_trig(1, 0x7000_AAAA_0000, true);
        assert_eq!(g, 0.50);
        assert_eq!(c, 0);
        ctrl.slot0.blitz_enabled = 1;
    }

    // -----------------------------------------------------------------------
    // 3. BlitzRange_Plus4 (0x070EA484) — pure leaf bit test at x23 + 0x454
    // -----------------------------------------------------------------------
    {
        let entry_va = code_base + bundle.blitz_range_entry_off as u64;
        let resume_va = base + BLITZ_RANGE_PLUS4_RESUME_RVA;
        let mut entity_buf = vec![0u8; 0x500];
        let entity_ptr = entity_buf.as_mut_ptr() as u64;

        let run_range = |x23: u64, live_s0: f32| -> f32 {
            let mut vm = MiniArm64Vm::new(entry_va, stack_top);
            vm.x[23] = x23;
            vm.ws(0, live_s0); // LIVE s0 loaded from [x20, #0x194] at 0x070EA480!
            vm.x[29] = stack_top + 0x90;
            for r in 19..=28 {
                if r != 23 {
                    vm.x[r] = 0x2222_0000 + r as u64;
                }
            }
            unsafe {
                vm.run(code_base, &bundle.bytes, ret_sentinel, |_, target| {
                    panic!("BlitzRange_Plus4 leaf unexpectedly called 0x{:x}", target);
                });
            }
            assert_eq!(vm.halted_at, Some(resume_va));
            assert_eq!(vm.sp, stack_top);
            assert_eq!(vm.x[29], stack_top + 0x90);
            assert_eq!(vm.rs(0), live_s0, "BlitzRange_Plus4 MUST NOT clobber live s0!");
            for r in 19..=28 {
                if r != 23 {
                    assert_eq!(vm.x[r], 0x2222_0000 + r as u64);
                }
            }
            vm.rs(1)
        };

        // Non-THAMES (bit 69 clear) -> vanilla 4.0f
        assert_eq!(run_range(entity_ptr, 28.5), 4.0);

        // Set raw THAMES bit 69: word 2 (offset 0x454 + 8 = 0x45C), bit 5 (1 << 5)
        entity_buf[0x45C..0x460].copy_from_slice(&(1u32 << 5).to_le_bytes());
        assert_eq!(run_range(entity_ptr, 28.5), 12.0);

        // blitz_enabled = 0 -> vanilla 4.0f
        ctrl.slot0.blitz_enabled = 0;
        assert_eq!(run_range(entity_ptr, 28.5), 4.0);
        ctrl.slot0.blitz_enabled = 1;

        // Null x23 guard -> vanilla 4.0f
        assert_eq!(run_range(0, 28.5), 4.0);
    }

    // -----------------------------------------------------------------------
    // 4. ComputeBallSpin_BlitzStore (0x06D4B5A4) — CRITICAL caller x29 restore!
    // -----------------------------------------------------------------------
    {
        let entry_va = code_base + bundle.blitz_spin_store_entry_off as u64;
        let resume_va = base + COMPUTE_BALL_SPIN_BLITZ_STORE_RESUME_RVA;

        let run_spin_store = |spin_x_in: f32, spin_y_in: f32, has_69: bool| -> (f32, f32, usize) {
            let mut caller_frame = vec![0u8; 0x200];
            let caller_fp = caller_frame.as_mut_ptr() as u64 + 0x100;
            // Pre-fill target slot [caller_fp - 0x60] with poison value
            caller_frame[0xA0..0xA4].copy_from_slice(&(-999.0f32).to_bits().to_le_bytes());

            let mut vm = MiniArm64Vm::new(entry_va, stack_top);
            vm.x[19] = 0x7000_BBBB_0000; // MatchPlayer*
            vm.x[29] = caller_fp;        // ComputeBallSpin caller frame pointer!
            vm.ws(0, spin_y_in);         // live s0 = spin.y
            vm.ws(2, spin_x_in);         // live s2 = spin.x
            vm.v[8] = 0xCAFE_1111_2222_3333; // caller callee-saved d8
            vm.v[9] = 0xBEEF_4444_5555_6666; // caller callee-saved d9
            let mut calls = 0usize;
            unsafe {
                vm.run(code_base, &bundle.bytes, ret_sentinel, |v, target| {
                    assert_eq!(target, fn_player_has_skill);
                    assert_eq!(v.x[0], 0x7000_BBBB_0000);
                    assert_eq!(v.x[1] as u32, 69);
                    calls += 1;
                    // Aggressively clobber volatile FP regs s0..s7 inside callee!
                    for r in 0..8 {
                        v.ws(r, -777.0);
                    }
                    v.x[0] = if has_69 { 1 } else { 0 };
                });
            }
            assert_eq!(vm.halted_at, Some(resume_va));
            assert_eq!(vm.sp, stack_top);
            assert_eq!(vm.x[29], caller_fp, "Caller x29 MUST be restored!");
            assert_eq!(vm.v[8], 0xCAFE_1111_2222_3333, "Caller d8 MUST be preserved!");
            assert_eq!(vm.v[9], 0xBEEF_4444_5555_6666, "Caller d9 MUST be preserved!");
            let stored_spin_x =
                f32::from_bits(u32::from_le_bytes(caller_frame[0xA0..0xA4].try_into().unwrap()));
            assert_eq!(stored_spin_x, vm.rs(2), "[caller_x29 - 0x60] must equal final s2");
            (stored_spin_x, vm.rs(0), calls)
        };

        // THAMES enabled -> spin.x *= 2.50, spin.y *= 1.45, written to [caller_fp - 0x60]!
        let (sx, sy, c) = run_spin_store(1.8, -6.0, true);
        assert!((sx - 4.5).abs() < 1e-5, "expected 4.5, got {}", sx);
        assert!((sy - (-8.7)).abs() < 1e-5, "expected -8.7, got {}", sy);
        assert_eq!(c, 1);

        // Non-THAMES -> spin.x & spin.y untouched, written to [caller_fp - 0x60]!
        let (sx, sy, c) = run_spin_store(1.8, -6.0, false);
        assert_eq!(sx, 1.8);
        assert_eq!(sy, -6.0);
        assert_eq!(c, 1);

        // blitz_enabled = 0 -> passthrough, 0 calls, untouched
        ctrl.slot0.blitz_enabled = 0;
        let (sx, sy, c) = run_spin_store(1.8, -6.0, true);
        assert_eq!(sx, 1.8);
        assert_eq!(sy, -6.0);
        assert_eq!(c, 0);
        ctrl.slot0.blitz_enabled = 1;
    }

    // -----------------------------------------------------------------------
    // 5. ComputeBallSpin_NormClamp (0x06D4AEC8) — O(1) <= 8.5 fast-path skip
    // -----------------------------------------------------------------------
    {
        let entry_va = code_base + bundle.blitz_spin_clamp_entry_off as u64;
        let resume_va = base + COMPUTE_BALL_SPIN_NORM_CLAMP_RESUME_RVA;

        let run_norm_clamp = |norm_in: f32, has_69: bool| -> (f32, f32, usize) {
            let mut vm = MiniArm64Vm::new(entry_va, stack_top);
            vm.x[19] = 0x7000_CCCC_0000;
            vm.x[29] = stack_top + 0xA0;
            vm.ws(0, norm_in);
            vm.v[8] = 0x1234_5678_9ABC_DEF0;
            vm.v[9] = 0x0FED_CBA9_8765_4321;
            let mut calls = 0usize;
            unsafe {
                vm.run(code_base, &bundle.bytes, ret_sentinel, |v, target| {
                    assert_eq!(target, fn_player_has_skill);
                    assert_eq!(v.x[0], 0x7000_CCCC_0000);
                    assert_eq!(v.x[1] as u32, 69);
                    calls += 1;
                    for r in 0..8 {
                        v.ws(r, -555.0);
                    }
                    v.x[0] = if has_69 { 1 } else { 0 };
                });
            }
            assert_eq!(vm.halted_at, Some(resume_va));
            assert_eq!(vm.sp, stack_top);
            assert_eq!(vm.x[29], stack_top + 0xA0);
            assert_eq!(vm.v[8], 0x1234_5678_9ABC_DEF0);
            assert_eq!(vm.v[9], 0x0FED_CBA9_8765_4321);
            (vm.rs(0), vm.rs(1), calls)
        };

        // O(1) fast path: s0 <= 8.5 (and exact 8.5 boundary + NaN) -> 0 calls, s1 == 8.5
        let (s0, s1, c) = run_norm_clamp(7.0, true);
        assert_eq!((s0, s1, c), (7.0, 8.5, 0));
        let (s0, s1, c) = run_norm_clamp(8.5, true);
        assert_eq!((s0, s1, c), (8.5, 8.5, 0));
        let (s0, s1, c) = run_norm_clamp(f32::NAN, true);
        assert!(s0.is_nan() && s1 == 8.5 && c == 0);

        // s0 > 8.5 + THAMES enabled -> s1 = 13.5, s0 preserved
        let (s0, s1, c) = run_norm_clamp(11.2, true);
        assert_eq!((s0, s1, c), (11.2, 13.5, 1));

        // s0 > 8.5 + non-THAMES -> s1 = 8.5, s0 preserved
        let (s0, s1, c) = run_norm_clamp(11.2, false);
        assert_eq!((s0, s1, c), (11.2, 8.5, 1));

        // s0 > 8.5 + blitz_enabled = 0 -> 0 calls, s1 = 8.5, s0 preserved
        ctrl.slot0.blitz_enabled = 0;
        let (s0, s1, c) = run_norm_clamp(11.2, true);
        assert_eq!((s0, s1, c), (11.2, 8.5, 0));
        ctrl.slot0.blitz_enabled = 1;
    }

    // -----------------------------------------------------------------------
    // 6. ComputeShotVelocity_BlitzElevAdd (0x06DA4750)
    // -----------------------------------------------------------------------
    {
        let entry_va = code_base + bundle.blitz_elev_entry_off as u64;
        let resume_va = base + COMPUTE_SHOT_VELOCITY_BLITZ_ELEV_RESUME_RVA;

        let run_elev = |s11_in: f32, s0_delta: f32, has_69: bool| -> (f32, usize) {
            let mut vm = MiniArm64Vm::new(entry_va, stack_top);
            vm.x[19] = 0x7000_DDDD_0000;
            vm.x[29] = stack_top + 0xB0;
            vm.ws(0, s0_delta);
            vm.ws(11, s11_in); // callee-saved launch pitch angle
            vm.v[8] = 0xAAAA_BBBB_CCCC_DDDD;
            let mut calls = 0usize;
            unsafe {
                vm.run(code_base, &bundle.bytes, ret_sentinel, |v, target| {
                    assert_eq!(target, fn_player_has_skill);
                    assert_eq!(v.x[0], 0x7000_DDDD_0000);
                    assert_eq!(v.x[1] as u32, 69);
                    calls += 1;
                    v.ws(0, -123.0);
                    v.ws(1, -456.0);
                    v.x[0] = if has_69 { 1 } else { 0 };
                });
            }
            assert_eq!(vm.halted_at, Some(resume_va));
            assert_eq!(vm.sp, stack_top);
            assert_eq!(vm.x[29], stack_top + 0xB0);
            assert_eq!(vm.v[8], 0xAAAA_BBBB_CCCC_DDDD);
            (vm.rs(11), calls)
        };

        // THAMES enabled -> 12.0 + 4.0 * 1.15 = 16.6
        let (elev, c) = run_elev(12.0, 4.0, true);
        assert!((elev - 16.6).abs() < 1e-5, "expected 16.6, got {}", elev);
        assert_eq!(c, 1);

        // Non-THAMES -> 12.0 + 4.0 = 16.0
        let (elev, c) = run_elev(12.0, 4.0, false);
        assert!((elev - 16.0).abs() < 1e-5);
        assert_eq!(c, 1);

        // blitz_enabled = 0 -> 0 calls, 16.0
        ctrl.slot0.blitz_enabled = 0;
        let (elev, c) = run_elev(12.0, 4.0, true);
        assert!((elev - 16.0).abs() < 1e-5);
        assert_eq!(c, 0);
        ctrl.slot0.blitz_enabled = 1;
    }

    // -----------------------------------------------------------------------
    // 7. ComputeShotDispersion_PostHook (0x06D544F8)
    // -----------------------------------------------------------------------
    {
        let entry_va = code_base + bundle.blitz_dispersion_entry_off as u64;
        let resume_va = base + COMPUTE_SHOT_DISPERSION_POST_HOOK_RESUME_RVA;

        #[repr(C)]
        #[derive(Clone, Copy)]
        struct FakeDispOut {
            yaw_err_max: f32,   // +0x00
            _pad0: f32,         // +0x04
            yaw_shape: f32,     // +0x08
            _pad1: f32,         // +0x0C
            pitch_err_max: f32, // +0x10
            _pad2: f32,         // +0x14
            pitch_shape: f32,   // +0x18
            _pad3: f32,         // +0x1C
            speed_err_max: f32, // +0x20
            _pad4: f32,         // +0x24
            speed_shape: f32,   // +0x28
        }

        let run_disp = |has_69: bool| -> (FakeDispOut, usize) {
            let mut out = FakeDispOut {
                yaw_err_max: 10.0,
                _pad0: 1.0,
                yaw_shape: 2.5,
                _pad1: 2.0,
                pitch_err_max: 8.0,
                _pad2: 3.0,
                pitch_shape: 3.5,
                _pad3: 4.0,
                speed_err_max: 0.20,
                _pad4: 5.0,
                speed_shape: 1.75,
            };
            let mut vm = MiniArm64Vm::new(entry_va, stack_top);
            vm.x[19] = (&mut out as *mut FakeDispOut) as u64;
            vm.x[21] = 0x7000_EEEE_0000; // MatchPlayer*
            vm.x[22] = 0x7000_FFFF_1234; // arg for next `bl 0x72c3e28`
            vm.x[29] = stack_top + 0xC0;
            let mut calls = 0usize;
            unsafe {
                vm.run(code_base, &bundle.bytes, ret_sentinel, |v, target| {
                    assert_eq!(target, fn_player_has_skill);
                    assert_eq!(v.x[0], 0x7000_EEEE_0000);
                    assert_eq!(v.x[1] as u32, 69);
                    calls += 1;
                    v.x[0] = if has_69 { 1 } else { 0 };
                });
            }
            assert_eq!(vm.halted_at, Some(resume_va));
            assert_eq!(vm.sp, stack_top);
            assert_eq!(vm.x[29], stack_top + 0xC0);
            assert_eq!(vm.x[0], 0x7000_FFFF_1234, "Must execute displaced `mov x0, x22`!");
            (out, calls)
        };

        // THAMES enabled -> [0x00, 0x10, 0x20] scaled by 0.30, shape fields untouched!
        let (d, c) = run_disp(true);
        assert!((d.yaw_err_max - 3.0).abs() < 1e-5);
        assert!((d.pitch_err_max - 2.4).abs() < 1e-5);
        assert!((d.speed_err_max - 0.06).abs() < 1e-5);
        assert_eq!((d.yaw_shape, d.pitch_shape, d.speed_shape), (2.5, 3.5, 1.75));
        assert_eq!(c, 1);

        // Non-THAMES -> all fields untouched
        let (d, c) = run_disp(false);
        assert_eq!((d.yaw_err_max, d.pitch_err_max, d.speed_err_max), (10.0, 8.0, 0.20));
        assert_eq!(c, 1);

        // blitz_enabled = 0 -> 0 calls, untouched
        ctrl.slot0.blitz_enabled = 0;
        let (d, c) = run_disp(true);
        assert_eq!((d.yaw_err_max, d.pitch_err_max, d.speed_err_max), (10.0, 8.0, 0.20));
        assert_eq!(c, 0);
        ctrl.slot0.blitz_enabled = 1;

        // shot_dispersion_mult = 1.0 or NaN -> 0 calls, untouched
        ctrl.slot0.shot_dispersion_mult = 1.0;
        let (d, c) = run_disp(true);
        assert_eq!((d.yaw_err_max, d.pitch_err_max, d.speed_err_max), (10.0, 8.0, 0.20));
        assert_eq!(c, 0);

        ctrl.slot0.shot_dispersion_mult = f32::NAN;
        let (d, c) = run_disp(true);
        assert_eq!((d.yaw_err_max, d.pitch_err_max, d.speed_err_max), (10.0, 8.0, 0.20));
        assert_eq!(c, 0);
    }
}

#[test]
fn test_unified_get_localized_text_trampoline_coexistence_and_vm() {
    let base: u64 = 0x70_0000_0000;
    let mut entries = fps120_text_entries();
    entries.extend(CustomSkillConfig::default().collect_text_entries());
    assert_eq!(entries.len(), 12); // 2 fps120 + 10 custom skills

    let bank = build_text_override_bank(&entries, 1).expect("build_text_override_bank");
    let mut ctrl = Box::new(TextControlRegion {
        active_bank_va: 0,
        generation: 1,
        _pad: [0; 52],
        slot0: bank,
        slot1: Default::default(),
    });
    ctrl.active_bank_va = (&ctrl.slot0 as *const _) as u64;
    let ctrl_ptr_va = (&ctrl.active_bank_va as *const u64) as u64;

    let tramp = build_unified_text_trampoline(base, ctrl_ptr_va).expect("build_unified_text_trampoline");
    let code_base = tramp.as_ptr() as u64;
    let near_page = base + 0x08C5_A000;
    assert!(encode_branch(base + GET_LOCALIZED_TEXT_RVA, near_page).is_ok());

    #[repr(C)]
    struct FakeFString {
        data: u64,
        array_num: i32,
        array_max: i32,
    }

    let mut stack = vec![0u8; 4096];
    let stack_top = stack.as_mut_ptr() as u64 + 3840;
    let ret_sentinel = 0xDEAD_BEEF_1234_0000u64;
    let realloc_va = base + UE4_REALLOC_HELPER_RVA;
    let resume_va = base + GET_LOCALIZED_TEXT_RESUME_RVA;

    let query_text = |text_id: u32| -> Option<String> {
        let mut fstr = FakeFString { data: 0, array_num: 0, array_max: 0 };
        let mut heap_alloc: Vec<u16> = Vec::new();
        let mut vm = MiniArm64Vm::new(code_base, stack_top);
        vm.x[0] = text_id as u64;
        vm.x[1] = (&mut fstr as *mut FakeFString) as u64;
        unsafe {
            vm.run(code_base, &tramp, ret_sentinel, |v, target| {
                assert_eq!(target, realloc_va);
                let byte_len = v.x[1] as usize;
                assert_eq!(byte_len % 2, 0);
                heap_alloc = vec![0u16; byte_len / 2];
                v.x[0] = heap_alloc.as_mut_ptr() as u64;
            });
        }
        if vm.halted_at == Some(resume_va) {
            // Miss -> executed displaced `sub sp, sp, #0x190` and jumped to 0x03BBF134
            assert_eq!(vm.sp, stack_top - 0x190);
            assert_eq!(vm.x[0] as u32, text_id);
            return None;
        }
        assert_eq!(vm.halted_at, Some(ret_sentinel));
        assert_eq!(vm.sp, stack_top);
        assert_eq!(vm.x[0], (&fstr as *const FakeFString) as u64);
        assert_eq!(fstr.array_num, heap_alloc.len() as i32);
        assert_eq!(fstr.array_max, heap_alloc.len() as i32);
        assert_eq!(*heap_alloc.last().unwrap(), 0u16);
        Some(String::from_utf16(&heap_alloc[..heap_alloc.len() - 1]).unwrap())
    };

    // Both fps120 synthetic IDs AND all 10 Custom Skill text IDs resolve cleanly!
    assert_eq!(query_text(0x7F00_0090).as_deref(), Some("90帧/秒"));
    assert_eq!(query_text(0x7F00_0120).as_deref(), Some("120帧/秒"));
    assert_eq!(query_text(0x0160_0095).as_deref(), Some("Omega Finisher"));
    assert_eq!(query_text(0x0160_0094).as_deref(), Some("Phantom Dribbler"));
    assert_eq!(query_text(0x0160_0093).as_deref(), Some("Maestro Playmaker"));
    assert_eq!(query_text(0x0160_00A5).as_deref(), Some("Titan Wall"));
    assert_eq!(query_text(0x0160_0096).as_deref(), Some("Iron Keeper"));
    assert!(query_text(0x0161_00B7).unwrap().contains("Blitz Curler"));
    assert!(query_text(0x0161_00B8).unwrap().contains("GK Penalty Saver"));

    // Unrelated text_id falls through cleanly to original GetLocalizedText + 4
    assert_eq!(query_text(0x0160_004E), None);
}

#[test]
fn test_verify_custom_skill_sites_on_real_libue4() {
    let libue4 = libue4_path();
    if !libue4.is_file() {
        eprintln!(
            "Skipping real libUE4.so custom-skills audit: {} not present (set HAYO_WORK_DIR)",
            libue4.display()
        );
        return;
    }
    let rep = verify_skill_hooks_in_libue4_file(&libue4).expect("verify_skill_hooks_in_libue4_file");
    assert_eq!(rep.build_id, LIBUE4_EXPECTED_BUILD_ID_HEX);
    assert!(rep.has_skill_verified);
    assert!(rep.shot_clamp_verified);
    assert!(rep.player_has_skill_verified);
    assert!(rep.mode_helpers_verified);
    assert!(rep.text_hook_verified);
    assert_eq!(rep.blitz_sites_verified, 7);
    assert_eq!(rep.total_sites_verified, 10);
    println!(
        "[VERIFIED real libUE4.so custom skills + 7 Super Blitz] build_id={} total_sites=10/10 HasSkill(0x72b39c4)=OK ShotClamp(0x6da495c)=OK Blitz7(0x6d68648,0x6d68528,0x70ea484,0x6d4b5a4,0x6d4aec8,0x6da4750,0x6d544f8)=OK PlayerHasSkill(0x6dcd87c)=OK ModeHelpers(0x72c3e80,0x697b60c)=OK GetLocalizedText(0x3bbf130)+Realloc(0x42cca20)=OK",
        rep.build_id
    );
}

#[test]
fn test_disassemble_generated_trampolines_with_ndk_llvm_objdump() {
    let objdump_buf = std::env::var_os("HAYO_LLVM_OBJDUMP")
        .map(std::path::PathBuf::from)
        .unwrap_or_else(|| std::path::PathBuf::from("llvm-objdump"));
    let objdump = objdump_buf.as_path();
    if !objdump.is_file() {
        eprintln!("Skipping NDK llvm-objdump check: {} not present", objdump.display());
        return;
    }

    let make_elf = |code: &[u8]| -> Vec<u8> {
        let ehdr_size = 64usize;
        let shdr_size = 64usize;
        let shstr = b"\0.text\0.shstrtab\0";
        let text_off = ehdr_size;
        let shstr_off = text_off + code.len();
        let pad = (8 - (shstr_off + shstr.len()) % 8) % 8;
        let shoff = (shstr_off + shstr.len() + pad) as u64;
        let mut out = Vec::new();
        // ELF64 header (EM_AARCH64 = 183)
        let mut ident = [0u8; 16];
        ident[0..7].copy_from_slice(b"\x7fELF\x02\x01\x01");
        out.extend_from_slice(&ident);
        out.extend_from_slice(&2u16.to_le_bytes());     // e_type = ET_EXEC
        out.extend_from_slice(&183u16.to_le_bytes());   // e_machine = EM_AARCH64
        out.extend_from_slice(&1u32.to_le_bytes());     // e_version
        out.extend_from_slice(&0u64.to_le_bytes());     // e_entry
        out.extend_from_slice(&0u64.to_le_bytes());     // e_phoff
        out.extend_from_slice(&shoff.to_le_bytes());    // e_shoff
        out.extend_from_slice(&0u32.to_le_bytes());     // e_flags
        out.extend_from_slice(&(ehdr_size as u16).to_le_bytes());
        out.extend_from_slice(&0u16.to_le_bytes());
        out.extend_from_slice(&0u16.to_le_bytes());
        out.extend_from_slice(&(shdr_size as u16).to_le_bytes());
        out.extend_from_slice(&3u16.to_le_bytes());     // e_shnum
        out.extend_from_slice(&2u16.to_le_bytes());     // e_shstrndx
        out.extend_from_slice(code);
        out.extend_from_slice(shstr);
        out.extend(std::iter::repeat(0u8).take(pad));
        // sh0 (null)
        out.extend(std::iter::repeat(0u8).take(64));
        // sh1 (.text)
        let push_sh = |dst: &mut Vec<u8>, name: u32, ty: u32, flags: u64, off: u64, sz: u64, align: u64| {
            dst.extend_from_slice(&name.to_le_bytes());
            dst.extend_from_slice(&ty.to_le_bytes());
            dst.extend_from_slice(&flags.to_le_bytes());
            dst.extend_from_slice(&0u64.to_le_bytes()); // sh_addr
            dst.extend_from_slice(&off.to_le_bytes());
            dst.extend_from_slice(&sz.to_le_bytes());
            dst.extend_from_slice(&0u32.to_le_bytes());
            dst.extend_from_slice(&0u32.to_le_bytes());
            dst.extend_from_slice(&align.to_le_bytes());
            dst.extend_from_slice(&0u64.to_le_bytes());
        };
        push_sh(&mut out, 1, 1, 6, text_off as u64, code.len() as u64, 4);
        push_sh(&mut out, 7, 3, 0, shstr_off as u64, shstr.len() as u64, 1);
        out
    };

    let base: u64 = 0x70_0000_0000;
    let ctrl_va: u64 = 0x70_0900_0000;
    let bundle = build_skill_trampoline_bundle(base, ctrl_va).unwrap();
    let text_tramp = build_unified_text_trampoline(base, ctrl_va + 0x4000).unwrap();

    // Code lengths exclude trailing 8-byte literal pools
    let skill_code = &bundle.bytes[..bundle.code_len];
    let text_code = &text_tramp[..text_tramp.len() - 24];

    let tmp_dir = std::env::temp_dir();
    let p_skill = tmp_dir.join("hayo_verify_skill_tramp.elf");
    let p_text = tmp_dir.join("hayo_verify_text_tramp.elf");
    std::fs::write(&p_skill, make_elf(skill_code)).unwrap();
    std::fs::write(&p_text, make_elf(text_code)).unwrap();

    let out_skill = Command::new(objdump).args(["-d"]).arg(&p_skill).output().unwrap();
    let out_text = Command::new(objdump).args(["-d"]).arg(&p_text).output().unwrap();
    let _ = std::fs::remove_file(&p_skill);
    let _ = std::fs::remove_file(&p_text);

    assert!(out_skill.status.success());
    assert!(out_text.status.success());
    let dis_skill = String::from_utf8_lossy(&out_skill.stdout);
    let dis_text = String::from_utf8_lossy(&out_text.stdout);

    assert!(!dis_skill.contains("<unknown>") && !dis_skill.contains("udf"), "bad skill disasm:\n{}", dis_skill);
    assert!(!dis_text.contains("<unknown>") && !dis_text.contains("udf"), "bad text disasm:\n{}", dis_text);

    // Check key verified mnemonics across HasSkill, ShotPower, and ALL 7 Super Blitz trampolines
    for needle in [
        "cmp\tw1, #0x4b",
        "ldar\tx11, [x11]",
        "ldr\tw0, [x3, w2, uxtw #2]",
        "tbz\tw14, #0x0",
        "fcmp\ts1, s2",
        "fmul\ts0, s8, s9",
        "fmov\ts0, s8",
        "fmov\ts0, #0.50000000",
        "add\tx11, x23, #0x454",
        "fmov\ts1, #4.00000000",
        "stur\ts2, [x29, #-0x60]",
        "fmov\ts1, #8.50000000",
        "fadd\ts11, s11, s0",
        "str\ts0, [x19, #0x10]",
        "str\ts0, [x19, #0x20]",
        "mov\tx0, x22",
    ] {
        assert!(dis_skill.contains(needle), "Missing '{}' in skill disasm:\n{}", needle, dis_skill);
    }

    // Check key verified mnemonics in unified text trampoline
    for needle in [
        "ldar\tx9, [x8]",
        "sub\tsp, sp, #0x190",
        "lsl\tx1, x21, #1",
        "ldrh\tw12, [x10], #0x2",
        "strh\tw12, [x9], #0x2",
        "stp\tw21, w21, [x19, #0x8]",
    ] {
        assert!(dis_text.contains(needle), "Missing '{}' in text disasm:\n{}", needle, dis_text);
    }

    println!("=== NDK 27 LLVM-OBJDUMP: SKILL TRAMPOLINE BUNDLE ({} B total, shot_off=0x{:x}) ===\n{}", bundle.bytes.len(), bundle.shot_power_entry_off, dis_skill);
    println!("=== NDK 27 LLVM-OBJDUMP: UNIFIED TEXT TRAMPOLINE ({} B total) ===\n{}", text_tramp.len(), dis_text);

    // Also verify 5-slot custom legend trampoline v3 (+0x120..+0x3C8) disassembles cleanly
    let mut extras = BTreeMap::new();
    for spec in &MU08_EXTRA_HOOK_SITES {
        extras.insert(spec.name, (base + 0x08C5_A000 + spec.orig_off as u64, base + spec.rva + 4));
    }
    let face_tramp = build_patched_trampoline(ctrl_va, base + 0x08C5_A084, base + 0x03A8_4B0C, &extras).unwrap();
    let p_face = tmp_dir.join("hayo_verify_face_tramp_v3.elf");
    std::fs::write(&p_face, make_elf(&face_tramp[0x120..0x3C8])).unwrap();
    let out_face = Command::new(objdump).args(["-d"]).arg(&p_face).output().unwrap();
    let _ = std::fs::remove_file(&p_face);
    assert!(out_face.status.success());
    let dis_face = String::from_utf8_lossy(&out_face.stdout);
    assert!(!dis_face.contains("<unknown>") && !dis_face.contains("udf"), "bad face v3 disasm:\n{}", dis_face);
    for needle in [
        "cmp\tx8, #0x5",
        "cmp\tw9, #0x5",
        "cmp\tx8, #0x4",
        "csel\tx9, x8, x9, eq",
        "csel\tx23, x8, x9, eq",
    ] {
        assert!(dis_face.contains(needle), "Missing '{}' in 5-slot face v3 disasm:\n{}", needle, dis_face);
    }
}

#[test]
fn test_5slot_custom_legend_trampoline_emulated_execution() {
    let ctrl_va: u64 = 0x70_0900_0000;
    let ret_sentinel: u64 = 0xDEAD_BEEF_CAFE_0000;
    let mut extras: BTreeMap<&str, (u64, u64)> = BTreeMap::new();
    let mut fb_targets: BTreeMap<&str, u64> = BTreeMap::new();
    let mut res_targets: BTreeMap<&str, u64> = BTreeMap::new();

    for (i, spec) in MU08_EXTRA_HOOK_SITES.iter().enumerate() {
        let fb = 0x9000_0000_0000_1000u64 + (i as u64) * 0x100;
        let res = 0x9000_0000_0000_2000u64 + (i as u64) * 0x100;
        extras.insert(spec.name, (fb, res));
        fb_targets.insert(spec.name, fb);
        res_targets.insert(spec.name, res);
    }

    let tramp = build_patched_trampoline(ctrl_va, 0x9000_0000_0000_0084, 0x9000_0000_0000_0088, &extras)
        .expect("build_patched_trampoline");
    assert_eq!(tramp.len(), TRAMPOLINE_BLOB_SIZE);
    assert_eq!(TRAMPOLINE_BLOB_SIZE, 0x4F0);
    assert!(tramp.len() <= 0x1000);

    let code_base = tramp.as_ptr() as u64;
    let mut stack = vec![0u8; 4096];
    let stack_top = stack.as_mut_ptr() as u64 + 3840;

    let spec_of = |name: &str| {
        MU08_EXTRA_HOOK_SITES
            .iter()
            .find(|s| s.name == name)
            .unwrap()
    };

    const CID_BASE: u64 = 89_136_418_985_304;
    const BT_DONOR_CID: u64 = 0x0000_5112_7002_0E0E; // 89139630444046 (Big Time 0501_283)
    const TEAM_MU_PACKED: u32 = 100 << 14;  // 0x00190000
    const TEAM_FCB_PACKED: u32 = 108 << 14; // 0x001B0000

    // 1. mu08_portrait_names: slots 0..3 ("56324".."56327"), slot 4 ("56328" Zlatan), slot 5 & -1 fallback
    {
        let sp_pn = spec_of("mu08_portrait_names");
        for idx in 0u64..5 {
            let cid = CID_BASE + idx;
            let digit = (b'4' + idx as u8) as char;
            let mut obj = vec![0xAAu8; 0x240];
            let mut vm = MiniArm64Vm::new(code_base + sp_pn.entry_off as u64, stack_top);
            vm.x[0] = 0x1234_5678;
            vm.x[8] = 0x8888_8888;
            vm.x[9] = 0x9999_9999;
            vm.x[10] = 0xAAAA_AAAA;
            vm.x[19] = obj.as_mut_ptr() as u64;
            vm.x[23] = cid;
            vm.n = true;
            vm.z = false;
            vm.c = true;
            vm.v_flag = false;
            unsafe { vm.run(code_base, &tramp, ret_sentinel, |_, t| panic!("unexpected blr 0x{:x}", t)); }
            assert_eq!(vm.halted_at, Some(res_targets["mu08_portrait_names"]), "idx={}", idx);
            assert_eq!(vm.sp, stack_top);
            assert_eq!(vm.x[20] as u32, 0x1234_5678);
            assert_eq!((vm.x[8], vm.x[9], vm.x[10]), (0x8888_8888, 0x9999_9999, 0xAAAA_AAAA));
            assert_eq!((vm.n, vm.z, vm.c, vm.v_flag), (true, false, true, false));

            let exp_f = format!("\x0c5632{}f\0", digit);
            let exp_u = format!("\x0c5632{}_\0", digit);
            assert_eq!(&obj[0x98..0x98 + 8], exp_f.as_bytes());
            assert_eq!(&obj[0xA0..0xB0], &[0u8; 16]);
            assert_eq!(&obj[0x158..0x158 + 8], exp_u.as_bytes());
            assert_eq!(&obj[0x160..0x170], &[0u8; 16]);
            assert_eq!(&obj[0x200..0x200 + 8], exp_u.as_bytes());
            assert_eq!(&obj[0x208..0x218], &[0u8; 16]);
            assert_eq!(&obj[0x1E8..0x200], &[0u8; 24]);
        }
        // Fallback: idx=5 (89136418985309) and idx=-1 (89136418985303, CR7 RM)
        for cid in [CID_BASE + 5, CID_BASE - 1] {
            let mut obj = vec![0x55u8; 0x240];
            let mut vm = MiniArm64Vm::new(code_base + sp_pn.entry_off as u64, stack_top);
            vm.x[19] = obj.as_mut_ptr() as u64;
            vm.x[23] = cid;
            unsafe { vm.run(code_base, &tramp, ret_sentinel, |_, t| panic!("unexpected blr 0x{:x}", t)); }
            assert_eq!(vm.halted_at, Some(fb_targets["mu08_portrait_names"]), "cid={}", cid);
            assert!(obj.iter().all(|&b| b == 0x55), "Fallback must not mutate object");
        }
    }

    // 2. mu08_portrait_path: matches UTF-16LE "56324_".."56328f", rejects "56323_", "56329_", "56328x", NULL
    {
        let sp_pp = spec_of("mu08_portrait_path");
        let run_pp = |s: Option<&str>| -> (Option<u64>, u32, u32, u32) {
            let mut u16buf: Vec<u16> = match s {
                Some(txt) => txt.encode_utf16().chain(std::iter::once(0)).collect(),
                None => Vec::new(),
            };
            #[repr(C)]
            struct FStr { data: u64, num: u32, max: u32 }
            let fstr = FStr {
                data: if s.is_some() { u16buf.as_mut_ptr() as u64 } else { 0 },
                num: if s.is_some() { u16buf.len() as u32 } else { 7 },
                max: 16,
            };
            let mut vm = MiniArm64Vm::new(code_base + sp_pp.entry_off as u64, stack_top);
            vm.x[1] = (&fstr as *const FStr) as u64;
            vm.x[2] = 0x11;
            vm.x[3] = 0x22;
            vm.x[4] = 0x77;
            unsafe { vm.run(code_base, &tramp, ret_sentinel, |_, t| panic!("unexpected blr 0x{:x}", t)); }
            assert_eq!(vm.sp, stack_top);
            (vm.halted_at, vm.x[2] as u32, vm.x[3] as u32, vm.x[21] as u32)
        };
        for ok_name in ["56324_", "56324f", "56325_", "56326f", "56327_", "56327f", "56328_", "56328f"] {
            let (halt, w2, w3, w21) = run_pp(Some(ok_name));
            assert_eq!(halt, Some(res_targets["mu08_portrait_path"]), "name={}", ok_name);
            assert_eq!((w2, w3, w21), (0, 0, 0x77), "name={}", ok_name);
        }
        for bad_name in [Some("56323_"), Some("56329_"), Some("56329f"), Some("56328x"), Some("56328__"), None] {
            let (halt, w2, w3, _w21) = run_pp(bad_name);
            assert_eq!(halt, Some(fb_targets["mu08_portrait_path"]), "bad={:?}", bad_name);
            assert_eq!((w2, w3), (0x11, 0x22), "bad={:?}", bad_name);
        }
    }

    // 3 & 4. mu08_detail_bg & mu08_small_bg: slots 0..4 -> BT_DONOR_CID, slot 5 & -1 -> fallback
    {
        let sp_dbg = spec_of("mu08_detail_bg");
        let sp_sbg = spec_of("mu08_small_bg");
        for idx in 0u64..5 {
            let cid = CID_BASE + idx;
            let mut vm = MiniArm64Vm::new(code_base + sp_dbg.entry_off as u64, stack_top);
            vm.x[23] = cid;
            unsafe { vm.run(code_base, &tramp, ret_sentinel, |_, t| panic!("unexpected blr 0x{:x}", t)); }
            assert_eq!(vm.halted_at, Some(res_targets["mu08_detail_bg"]));
            assert_eq!(vm.x[5], BT_DONOR_CID);

            let mut vm2 = MiniArm64Vm::new(code_base + sp_sbg.entry_off as u64, stack_top);
            vm2.x[5] = cid;
            unsafe { vm2.run(code_base, &tramp, ret_sentinel, |_, t| panic!("unexpected blr 0x{:x}", t)); }
            assert_eq!(vm2.halted_at, Some(res_targets["mu08_small_bg"]));
            assert_eq!(vm2.x[21], BT_DONOR_CID);
        }
        for cid in [CID_BASE + 5, CID_BASE - 1] {
            let mut vm = MiniArm64Vm::new(code_base + sp_dbg.entry_off as u64, stack_top);
            vm.x[23] = cid;
            vm.x[5] = 0xCAFE;
            unsafe { vm.run(code_base, &tramp, ret_sentinel, |_, t| panic!("unexpected blr 0x{:x}", t)); }
            assert_eq!(vm.halted_at, Some(fb_targets["mu08_detail_bg"]));
            assert_eq!(vm.x[5], 0xCAFE);

            let mut vm2 = MiniArm64Vm::new(code_base + sp_sbg.entry_off as u64, stack_top);
            vm2.x[5] = cid;
            vm2.x[21] = 0xBEEF;
            unsafe { vm2.run(code_base, &tramp, ret_sentinel, |_, t| panic!("unexpected blr 0x{:x}", t)); }
            assert_eq!(vm2.halted_at, Some(fb_targets["mu08_small_bg"]));
            assert_eq!(vm2.x[21], 0xBEEF);
        }
    }

    // 5. mu08_card_emblem: idx 0..3 -> 100<<14 (MU), idx 4 (Zlatan 89136418985308) -> 108<<14 (FCB),
    //    non-zero [x0] or idx=5/-1 -> fallback!
    {
        let sp_ce = spec_of("mu08_card_emblem");
        #[repr(C)]
        struct CardObj { flag: u32, _pad: u32, cid: u64 }
        for idx in 0u64..5 {
            let obj = CardObj { flag: 0, _pad: 0, cid: CID_BASE + idx };
            let mut vm = MiniArm64Vm::new(code_base + sp_ce.entry_off as u64, stack_top);
            vm.x[0] = (&obj as *const CardObj) as u64;
            vm.x[8] = 0x8181;
            vm.x[9] = 0x9292;
            vm.x[10] = 0xA3A3;
            unsafe { vm.run(code_base, &tramp, ret_sentinel, |_, t| panic!("unexpected blr 0x{:x}", t)); }
            assert_eq!(vm.halted_at, Some(ret_sentinel), "card_emblem hit must ret (idx={})", idx);
            assert_eq!(vm.sp, stack_top);
            assert_eq!((vm.x[8], vm.x[9], vm.x[10]), (0x8181, 0x9292, 0xA3A3));
            let expected_packed = if idx < 4 { TEAM_MU_PACKED } else { TEAM_FCB_PACKED };
            let expected_team = if idx < 4 { 100u32 } else { 108u32 };
            assert_eq!(vm.x[0] as u32, expected_packed, "card_emblem packed mismatch idx={}", idx);
            assert_eq!((vm.x[0] as u32) >> 14, expected_team, "card_emblem team mismatch idx={}", idx);

            // Non-zero [x0] flag must fall back even for valid slot (e.g. Zlatan idx=4)
            let obj_nz = CardObj { flag: 1, _pad: 0, cid: CID_BASE + idx };
            let mut vm_nz = MiniArm64Vm::new(code_base + sp_ce.entry_off as u64, stack_top);
            vm_nz.x[0] = (&obj_nz as *const CardObj) as u64;
            unsafe { vm_nz.run(code_base, &tramp, ret_sentinel, |_, t| panic!("unexpected blr 0x{:x}", t)); }
            assert_eq!(vm_nz.halted_at, Some(fb_targets["mu08_card_emblem"]));
            assert_eq!(vm_nz.x[0], (&obj_nz as *const CardObj) as u64);
        }
        for cid in [CID_BASE + 5, CID_BASE - 1] {
            let obj = CardObj { flag: 0, _pad: 0, cid };
            let mut vm = MiniArm64Vm::new(code_base + sp_ce.entry_off as u64, stack_top);
            vm.x[0] = (&obj as *const CardObj) as u64;
            unsafe { vm.run(code_base, &tramp, ret_sentinel, |_, t| panic!("unexpected blr 0x{:x}", t)); }
            assert_eq!(vm.halted_at, Some(fb_targets["mu08_card_emblem"]));
        }
    }

    // 6. mu08_squad_emblem: idx 0..3 -> x23 points to 100<<14 (MU), idx 4 (Zlatan) -> x23 points to 108<<14 (FCB),
    //    idx=5/-1 -> fallback preserving original x23!
    {
        let sp_se = spec_of("mu08_squad_emblem");
        let mut squad_obj = [0u64; 8];
        let mut orig_team_word: u32 = 999 << 14;
        for idx in 0u64..5 {
            squad_obj[4] = CID_BASE + idx; // offset +0x20
            let mut vm = MiniArm64Vm::new(code_base + sp_se.entry_off as u64, stack_top);
            vm.x[19] = squad_obj.as_ptr() as u64;
            vm.x[23] = (&mut orig_team_word as *mut u32) as u64;
            unsafe { vm.run(code_base, &tramp, ret_sentinel, |_, t| panic!("unexpected blr 0x{:x}", t)); }
            assert_eq!(vm.halted_at, Some(res_targets["mu08_squad_emblem"]), "idx={}", idx);
            assert_eq!(vm.sp, stack_top);
            let expected_packed = if idx < 4 { TEAM_MU_PACKED } else { TEAM_FCB_PACKED };
            let expected_team = if idx < 4 { 100u32 } else { 108u32 };
            assert_eq!(vm.x[8] as u32, expected_packed, "squad_emblem w8 mismatch idx={}", idx);
            assert_eq!((vm.x[8] as u32) >> 14, expected_team, "squad_emblem team mismatch idx={}", idx);
            let deref_x23 = unsafe { *(vm.x[23] as *const u32) };
            assert_eq!(deref_x23, expected_packed, "squad_emblem [x23] mismatch idx={}", idx);
        }
        for cid in [CID_BASE + 5, CID_BASE - 1] {
            squad_obj[4] = cid;
            let orig_ptr = (&mut orig_team_word as *mut u32) as u64;
            let mut vm = MiniArm64Vm::new(code_base + sp_se.entry_off as u64, stack_top);
            vm.x[19] = squad_obj.as_ptr() as u64;
            vm.x[23] = orig_ptr;
            unsafe { vm.run(code_base, &tramp, ret_sentinel, |_, t| panic!("unexpected blr 0x{:x}", t)); }
            assert_eq!(vm.halted_at, Some(fb_targets["mu08_squad_emblem"]));
            assert_eq!(vm.x[23], orig_ptr, "Fallback must not alter x23");
        }
    }
}
