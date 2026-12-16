//! Pure-Rust ARM64 Custom Hybrid Skills Virtualizer, Shot Power Overdrive,
//! and 7-Site Super Blitz Curler Physics Engine for `libUE4.so` v11.1.1
//! (GNU Build-ID `9068c18632a8023ad3e9c6faf3fe92d9`).
//!
//! Provenance (100% verified directly against `kipas_decompiled/lib/arm64-v8a/libUE4.so`,
//! `.rodata 0x00C7FEC0` / `0x00C3B070`, `SKILL_ENGINE_RE_REPORT.md`, and
//! `SUPER_BLITZ_PHYSICS_SPEC.md`):
//! - Master skill check: `MatchPlayerParam::HasSkill` @ RVA `0x072B39C4` (FileOff `0x072AF9C4`),
//!   orig `0xA9BF7BFD` (`stp x29, x30, [sp, #-0x10]!`). `x0 = MatchPlayerParam*` (`SkillBitset`
//!   at `[x0 + 0xC0..+0xCB]`, `MaxBits = 75`), `w1 = match_skill_id (0..74)` -> `w0 = bool`.
//! - Optional Shot Power Overdrive: `ComputeShotPower_FinalClamp` @ RVA `0x06DA495C`
//!   (FileOff `0x06DA095C`), orig `0x1E204100` (`fmov s0, s8`), resume `0x06DA4960` (`bl 0x6AD682C`).
//!   Guarded strictly by mode-3 check (`0x072C3E80(x21) -> 0x0697B60C(x0) != 3`, because mode-3
//!   overwrites `x19` at `0x06DA47D0`), then `MatchPlayer::HasSkill(x19, 69)` @ `0x06DCD87C`.
//! - 7-Site Super Blitz Curler Physics (gated strictly on `THAMES = Match 69` / `shot_power_sentinel`):
//!   1. `BlitzTrigger_Gauge50_Main` @ RVA `0x06D68648`, orig `0x1E2C1000` (`fmov s0, #0.5`).
//!   2. `BlitzTrigger_Gauge50_OutsideGuard` @ RVA `0x06D68528`, orig `0x1E2C1000` (`fmov s0, #0.5`).
//!   3. `BlitzRange_Plus4` @ RVA `0x070EA484`, orig `0x1E221001` (`fmov s1, #4.0`), leaf bit test `x23+0x454`.
//!   4. `ComputeBallSpin_BlitzStore` @ RVA `0x06D4B5A4`, orig `0xBC1A03A2` (`stur s2, [x29, #-0x60]`).
//!   5. `ComputeBallSpin_NormClamp` @ RVA `0x06D4AEC8`, orig `0x1E243001` (`fmov s1, #8.5`).
//!   6. `ComputeShotVelocity_BlitzElevAdd` @ RVA `0x06DA4750`, orig `0x1E20296B` (`fadd s11, s11, s0`).
//!   7. `ComputeShotDispersion_PostHook` @ RVA `0x06D544F8`, orig `0xAA1603E0` (`mov x0, x22`).
//! - Custom Skill names & descriptions: routed via shared `crate::text_hooks` (`RVA 0x03BBF130`)
//!   so `fps120_hooks` and `skill_hooks` coexist with zero collision.

use std::collections::BTreeMap;
use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::Path;
use std::sync::{Mutex, OnceLock};

use hayo_native::arm64_hook::decode_hex;
use hayo_native::json_mini::{parse_json, JsonValue};

use crate::arm64_asm::{Arm64Asm, COND_EQ, COND_GT, COND_HI, COND_HS, COND_LE, COND_NE};
use crate::build_id::{open_and_verify_libue4_elf, LIBUE4_EXPECTED_BUILD_ID_HEX};
use crate::text_hooks::{
    get_text_status, register_namespace_and_ensure_hooked, update_namespace_if_installed,
    verify_text_hook_in_libue4_file,
};

pub const SKILL_HOOKS_BUILD_PROVENANCE: &str =
    "libUE4.so 11.1.1 (Build-ID 9068c18632a8023ad3e9c6faf3fe92d9) + SKILL_ENGINE_RE_REPORT.md + SUPER_BLITZ_PHYSICS_SPEC.md";

// Verified RVAs & original instruction bytes (runtime virtual offsets from libUE4.so base)
pub const MATCH_PLAYER_PARAM_HAS_SKILL_RVA: u64 = 0x072B_39C4;
pub const MATCH_PLAYER_PARAM_HAS_SKILL_ORIG_WORD: u32 = 0xA9BF_7BFD;
pub const MATCH_PLAYER_PARAM_HAS_SKILL_EXPECTED_HEX: &str = "fd7bbfa9fd0300910000039105000094";

pub const COMPUTE_SHOT_POWER_FINAL_CLAMP_RVA: u64 = 0x06DA_495C;
pub const COMPUTE_SHOT_POWER_RESUME_RVA: u64 = 0x06DA_4960;
pub const COMPUTE_SHOT_POWER_ORIG_WORD: u32 = 0x1E20_4100; // fmov s0, s8
pub const COMPUTE_SHOT_POWER_EXPECTED_HEX: &str = "0041201eb3c7f497481740f9a9035ff8";

// 7 Verified Super Blitz Curler Hook Sites (runtime RVAs from libUE4.so base; FileOff = RVA - 0x4000)
pub const BLITZ_TRIGGER_GAUGE50_MAIN_RVA: u64 = 0x06D6_8648;
pub const BLITZ_TRIGGER_GAUGE50_MAIN_RESUME_RVA: u64 = 0x06D6_864C;
pub const BLITZ_TRIGGER_GAUGE50_MAIN_ORIG_WORD: u32 = 0x1E2C_1000; // fmov s0, #0.5
pub const BLITZ_TRIGGER_GAUGE50_MAIN_EXPECTED_HEX: &str = "00102c1e0021201ee8b79f1ae802080a";

pub const BLITZ_TRIGGER_GAUGE50_OUTSIDE_GUARD_RVA: u64 = 0x06D6_8528;
pub const BLITZ_TRIGGER_GAUGE50_OUTSIDE_GUARD_RESUME_RVA: u64 = 0x06D6_852C;
pub const BLITZ_TRIGGER_GAUGE50_OUTSIDE_GUARD_ORIG_WORD: u32 = 0x1E2C_1000; // fmov s0, #0.5
pub const BLITZ_TRIGGER_GAUGE50_OUTSIDE_GUARD_EXPECTED_HEX: &str = "00102c1e0021201e4b02005432000014";

pub const BLITZ_RANGE_PLUS4_RVA: u64 = 0x070E_A484;
pub const BLITZ_RANGE_PLUS4_RESUME_RVA: u64 = 0x070E_A488;
pub const BLITZ_RANGE_PLUS4_ORIG_WORD: u32 = 0x1E22_1001; // fmov s1, #4.0
pub const BLITZ_RANGE_PLUS4_EXPECTED_HEX: &str = "0110221e0028211e809601bda01e40bd";
pub const PLAYER_ENTITY_PARAM_OFF: u32 = 0x394; // verified from 0x07301EF8: add x0, x0, #0x394
pub const PLAYER_ENTITY_SKILL_BITS_OFF: u32 = PLAYER_ENTITY_PARAM_OFF + SKILL_BITSET_STRUCT_OFF; // 0x454

pub const COMPUTE_BALL_SPIN_BLITZ_STORE_RVA: u64 = 0x06D4_B5A4;
pub const COMPUTE_BALL_SPIN_BLITZ_STORE_RESUME_RVA: u64 = 0x06D4_B5A8;
pub const COMPUTE_BALL_SPIN_BLITZ_STORE_ORIG_WORD: u32 = 0xBC1A_03A2; // stur s2, [x29, #-0x60]
pub const COMPUTE_BALL_SPIN_BLITZ_STORE_EXPECTED_HEX: &str = "a2031abce10000140820b852fa03142a";

pub const COMPUTE_BALL_SPIN_NORM_CLAMP_RVA: u64 = 0x06D4_AEC8;
pub const COMPUTE_BALL_SPIN_NORM_CLAMP_RESUME_RVA: u64 = 0x06D4_AECC;
pub const COMPUTE_BALL_SPIN_NORM_CLAMP_ORIG_WORD: u32 = 0x1E24_3001; // fmov s1, #8.5
pub const COMPUTE_BALL_SPIN_NORM_CLAMP_EXPECTED_HEX: &str = "0130241e0020211e8d0000542018201e";

pub const COMPUTE_SHOT_VELOCITY_BLITZ_ELEV_RVA: u64 = 0x06DA_4750;
pub const COMPUTE_SHOT_VELOCITY_BLITZ_ELEV_RESUME_RVA: u64 = 0x06DA_4754;
pub const COMPUTE_SHOT_VELOCITY_BLITZ_ELEV_ORIG_WORD: u32 = 0x1E20_296B; // fadd s11, s11, s0
pub const COMPUTE_SHOT_VELOCITY_BLITZ_ELEV_EXPECTED_HEX: &str = "6b29201e05feff172add7994ff4302d1";

pub const COMPUTE_SHOT_DISPERSION_POST_HOOK_RVA: u64 = 0x06D5_44F8;
pub const COMPUTE_SHOT_DISPERSION_POST_HOOK_RESUME_RVA: u64 = 0x06D5_44FC;
pub const COMPUTE_SHOT_DISPERSION_POST_HOOK_ORIG_WORD: u32 = 0xAA16_03E0; // mov x0, x22
pub const COMPUTE_SHOT_DISPERSION_POST_HOOK_EXPECTED_HEX: &str = "e00316aa4bbe1594f70300aae00315aa";

pub const MATCH_PLAYER_HAS_SKILL_RVA: u64 = 0x06DC_D87C;
pub const MATCH_PLAYER_HAS_SKILL_EXPECTED_HEX: &str = "fd7bbda9f65701a9f44f02a9fd030091";

pub const GET_MATCH_CTX_HELPER_RVA: u64 = 0x072C_3E80;
pub const GET_MATCH_CTX_HELPER_EXPECTED_HEX: &str = "fd7bbfa9fd030091562edb97fd7bc1a8";

pub const GET_MATCH_MODE_HELPER_RVA: u64 = 0x0697_B60C;
pub const GET_MATCH_MODE_HELPER_EXPECTED_HEX: &str = "086286520000088bc13e0014";

pub const BLITZ_HOOK_SITE_COUNT: usize = 7;

#[derive(Debug, Clone, Copy)]
pub struct BlitzHookSiteSpec {
    pub name: &'static str,
    pub rva: u64,
    pub resume_rva: u64,
    pub orig_word: u32,
    pub expected_hex: &'static str,
}

pub const BLITZ_HOOK_SITES: [BlitzHookSiteSpec; BLITZ_HOOK_SITE_COUNT] = [
    BlitzHookSiteSpec {
        name: "BlitzTrigger_Gauge50_Main",
        rva: BLITZ_TRIGGER_GAUGE50_MAIN_RVA,
        resume_rva: BLITZ_TRIGGER_GAUGE50_MAIN_RESUME_RVA,
        orig_word: BLITZ_TRIGGER_GAUGE50_MAIN_ORIG_WORD,
        expected_hex: BLITZ_TRIGGER_GAUGE50_MAIN_EXPECTED_HEX,
    },
    BlitzHookSiteSpec {
        name: "BlitzTrigger_Gauge50_OutsideGuard",
        rva: BLITZ_TRIGGER_GAUGE50_OUTSIDE_GUARD_RVA,
        resume_rva: BLITZ_TRIGGER_GAUGE50_OUTSIDE_GUARD_RESUME_RVA,
        orig_word: BLITZ_TRIGGER_GAUGE50_OUTSIDE_GUARD_ORIG_WORD,
        expected_hex: BLITZ_TRIGGER_GAUGE50_OUTSIDE_GUARD_EXPECTED_HEX,
    },
    BlitzHookSiteSpec {
        name: "BlitzRange_Plus4",
        rva: BLITZ_RANGE_PLUS4_RVA,
        resume_rva: BLITZ_RANGE_PLUS4_RESUME_RVA,
        orig_word: BLITZ_RANGE_PLUS4_ORIG_WORD,
        expected_hex: BLITZ_RANGE_PLUS4_EXPECTED_HEX,
    },
    BlitzHookSiteSpec {
        name: "ComputeBallSpin_BlitzStore",
        rva: COMPUTE_BALL_SPIN_BLITZ_STORE_RVA,
        resume_rva: COMPUTE_BALL_SPIN_BLITZ_STORE_RESUME_RVA,
        orig_word: COMPUTE_BALL_SPIN_BLITZ_STORE_ORIG_WORD,
        expected_hex: COMPUTE_BALL_SPIN_BLITZ_STORE_EXPECTED_HEX,
    },
    BlitzHookSiteSpec {
        name: "ComputeBallSpin_NormClamp",
        rva: COMPUTE_BALL_SPIN_NORM_CLAMP_RVA,
        resume_rva: COMPUTE_BALL_SPIN_NORM_CLAMP_RESUME_RVA,
        orig_word: COMPUTE_BALL_SPIN_NORM_CLAMP_ORIG_WORD,
        expected_hex: COMPUTE_BALL_SPIN_NORM_CLAMP_EXPECTED_HEX,
    },
    BlitzHookSiteSpec {
        name: "ComputeShotVelocity_BlitzElevAdd",
        rva: COMPUTE_SHOT_VELOCITY_BLITZ_ELEV_RVA,
        resume_rva: COMPUTE_SHOT_VELOCITY_BLITZ_ELEV_RESUME_RVA,
        orig_word: COMPUTE_SHOT_VELOCITY_BLITZ_ELEV_ORIG_WORD,
        expected_hex: COMPUTE_SHOT_VELOCITY_BLITZ_ELEV_EXPECTED_HEX,
    },
    BlitzHookSiteSpec {
        name: "ComputeShotDispersion_PostHook",
        rva: COMPUTE_SHOT_DISPERSION_POST_HOOK_RVA,
        resume_rva: COMPUTE_SHOT_DISPERSION_POST_HOOK_RESUME_RVA,
        orig_word: COMPUTE_SHOT_DISPERSION_POST_HOOK_ORIG_WORD,
        expected_hex: COMPUTE_SHOT_DISPERSION_POST_HOOK_EXPECTED_HEX,
    },
];

pub const SKILL_BITSET_MAX_BITS: u32 = 75; // 0x4B (SkillBitset::MaxBits @ 0x072B3C20)
pub const SKILL_BITSET_STRUCT_OFF: u32 = 0xC0;
pub const MAX_CUSTOM_SKILL_RULES: usize = 8;
pub const DEFAULT_SHOT_POWER_SENTINEL: u32 = 69; // THAMES (Omega Finisher)

pub const SHOT_POWER_MULT_MIN: f32 = 1.0;
pub const SHOT_POWER_MULT_MAX: f32 = 1.35;
pub const DEFAULT_SHOT_POWER_MULT: f32 = 1.05;

pub const DEFAULT_BLITZ_ENABLED: bool = true;

pub const BLITZ_TRIGGER_GAUGE_MIN: f32 = 0.10;
pub const BLITZ_TRIGGER_GAUGE_MAX: f32 = 0.50;
pub const DEFAULT_BLITZ_TRIGGER_GAUGE: f32 = 0.20;

pub const BLITZ_RANGE_BONUS_MIN: f32 = 4.0;
pub const BLITZ_RANGE_BONUS_MAX: f32 = 20.0;
pub const DEFAULT_BLITZ_RANGE_BONUS: f32 = 12.0;

pub const BLITZ_TOPSPIN_MULT_MIN: f32 = 1.0;
pub const BLITZ_TOPSPIN_MULT_MAX: f32 = 3.5;
pub const DEFAULT_BLITZ_TOPSPIN_MULT: f32 = 2.50;

pub const BLITZ_SIDESPIN_MULT_MIN: f32 = 1.0;
pub const BLITZ_SIDESPIN_MULT_MAX: f32 = 2.2;
pub const DEFAULT_BLITZ_SIDESPIN_MULT: f32 = 1.45;

pub const BLITZ_SPIN_CLAMP_MIN: f32 = 8.5;
pub const BLITZ_SPIN_CLAMP_MAX: f32 = 18.0;
pub const DEFAULT_BLITZ_SPIN_CLAMP: f32 = 13.5;

pub const BLITZ_ELEV_MULT_MIN: f32 = 0.60;
pub const BLITZ_ELEV_MULT_MAX: f32 = 1.50;
pub const DEFAULT_BLITZ_ELEV_MULT: f32 = 1.15;

pub const SHOT_DISPERSION_MULT_MIN: f32 = 0.10;
pub const SHOT_DISPERSION_MULT_MAX: f32 = 1.0;
pub const DEFAULT_SHOT_DISPERSION_MULT: f32 = 0.30;

pub const TEXT_NAMESPACE_CUSTOM_SKILLS: &str = "custom_skills";

/// Static metadata for each of the 5 built-in verified Custom Hybrid Skills.
#[derive(Debug, Clone, Copy)]
pub struct BuiltinCustomSkillSpec {
    pub key: &'static str,
    pub display_name: &'static str,
    pub description: &'static str,
    pub card_id: u32,
    pub param_id: u32,
    pub sentinel_match_id: u32,
    pub suppress_self: bool,
    pub name_text_id: u32,
    pub desc_text_id: u32,
    pub expand_match_ids: &'static [u32],
}

/// All 5 verified built-in Custom Hybrid Skills (every Card/Param/Match/text_id confirmed
/// directly from `.rodata 0x00C7FEC0` & `0x00C3B070` in `libUE4.so` v11.1.1).
pub const BUILTIN_CUSTOM_SKILLS: [BuiltinCustomSkillSpec; 5] = [
    BuiltinCustomSkillSpec {
        key: "omega_finisher",
        display_name: "Omega Finisher",
        description: "Hybrid Show Time finishing mastery: Blitz Curler, Phenomenal Finishing, Low Screamer, Willpower, Snap Strike, Long-range Curler, Long-range Shooting, and First-time Shot.",
        card_id: 51,   // THAMES (0 native match gameplay callers)
        param_id: 138,
        sentinel_match_id: 69,
        suppress_self: false,
        name_text_id: 0x0160_0095,
        desc_text_id: 0x0161_00B7,
        expand_match_ids: &[51, 44, 58, 59, 65, 7, 39, 11],
    },
    BuiltinCustomSkillSpec {
        key: "phantom_dribbler",
        display_name: "Phantom Dribbler",
        description: "Hybrid Show Time dribbling mastery: Momentum Dribbling, Acceleration Burst, Magnetic Feet, Attacking Surge, Tap Trick, Double Touch, and Sole Control.",
        card_id: 14,   // AMAZON
        param_id: 140,
        sentinel_match_id: 71,
        suppress_self: true,
        name_text_id: 0x0160_0094,
        desc_text_id: 0x0161_00B6,
        expand_match_ids: &[47, 55, 61, 64, 66, 37, 32],
    },
    BuiltinCustomSkillSpec {
        key: "maestro_playmaker",
        display_name: "Maestro Playmaker",
        description: "Hybrid Show Time playmaking mastery: Visionary Pass, Phenomenal Pass, Game-changing Pass, Edged Crossing, Attack Trigger, Through Passing, One-touch Pass, and Pinpoint Crossing.",
        card_id: 43,   // MEKONG
        param_id: 141,
        sentinel_match_id: 72,
        suppress_self: true,
        name_text_id: 0x0160_0093,
        desc_text_id: 0x0161_00B5,
        expand_match_ids: &[49, 52, 48, 50, 62, 40, 12, 14],
    },
    BuiltinCustomSkillSpec {
        key: "titan_wall",
        display_name: "Titan Wall",
        description: "Hybrid Show Time defensive mastery: Fortress, Aerial Fort, Long-reach Tackle, Power Tackle, Shadow Hunt, Interception, Blocker, and Aerial Superiority.",
        card_id: 68,   // CONGO
        param_id: 142,
        sentinel_match_id: 73,
        suppress_self: true,
        name_text_id: 0x0160_00A5,
        desc_text_id: 0x0161_00B9,
        expand_match_ids: &[46, 54, 56, 68, 63, 36, 41, 42],
    },
    BuiltinCustomSkillSpec {
        key: "iron_keeper",
        display_name: "Iron Keeper",
        description: "Hybrid Show Time goalkeeper command: GK Directing Defence, GK Spirit Roar, GK High Punt, GK Low Punt, GK Long Throw, and GK Penalty Saver.",
        card_id: 52,   // NILE
        param_id: 139,
        sentinel_match_id: 70,
        suppress_self: true,
        name_text_id: 0x0160_0096,
        desc_text_id: 0x0161_00B8,
        expand_match_ids: &[57, 60, 35, 18, 20, 30],
    },
];

// ---------------------------------------------------------------------------
// Wait-Free Double-Buffered RW Structures (Exact C ABI for ARM64 Trampolines)
// ---------------------------------------------------------------------------

/// 32-byte rule entry (power-of-two stride for ARM64 loop indexing).
#[repr(C)]
#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct CustomSkillRule {
    pub sentinel_match_id: u32, // +0x00: 0..74
    pub suppress_self: u32,     // +0x04: 0 or 1
    pub expand_mask: [u32; 3],  // +0x08..+0x13: 96-bit MATCH_SKILL_ID bitmask
    pub shot_power_mult: f32,   // +0x14: clamped [1.0, 1.35]
    pub curve_elev_mult: f32,   // +0x18: reserved for Spec 2B (default 1.0)
    pub bonus_stat_add: u32,    // +0x1C: reserved for Spec 3 (default 0)
}

/// 320-byte double-buffered bank read wait-free by ARM64 trampolines.
/// `+0x00..+0x11F` layout is strictly ABI-preserved; `+0x120..+0x13F` holds Super Blitz Curler fields.
#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct CustomSkillBank {
    pub enabled: u32,                                   // +0x00
    pub rule_count: u32,                                // +0x04 (0..=8)
    pub sentinel_mask: [u32; 3],                        // +0x08..+0x13 (precomputed O(1) fast-path filter)
    pub shot_power_mult: f32,                           // +0x14 (clamped [1.0, 1.35], default 1.05)
    pub shot_power_sentinel: u32,                       // +0x18 (default 69 = THAMES)
    pub generation: u32,                                // +0x1C
    pub rules: [CustomSkillRule; MAX_CUSTOM_SKILL_RULES], // +0x20..+0x11F
    pub blitz_enabled: u32,                             // +0x120 (0 or 1; default 1)
    pub blitz_trigger_gauge: f32,                       // +0x124 (clamped [0.10, 0.50], default 0.20)
    pub blitz_range_bonus: f32,                         // +0x128 (clamped [4.0, 20.0], default 12.0)
    pub blitz_topspin_mult: f32,                        // +0x12C (clamped [1.0, 3.5], default 2.50)
    pub blitz_sidespin_mult: f32,                       // +0x130 (clamped [1.0, 2.2], default 1.45)
    pub blitz_spin_clamp: f32,                          // +0x134 (clamped [8.5, 18.0], default 13.5)
    pub blitz_elev_mult: f32,                           // +0x138 (clamped [0.60, 1.50], default 1.15)
    pub shot_dispersion_mult: f32,                      // +0x13C (clamped [0.10, 1.0], default 0.30)
}

impl Default for CustomSkillBank {
    fn default() -> Self {
        Self {
            enabled: 0,
            rule_count: 0,
            sentinel_mask: [0; 3],
            shot_power_mult: SHOT_POWER_MULT_MIN,
            shot_power_sentinel: DEFAULT_SHOT_POWER_SENTINEL,
            generation: 0,
            rules: [CustomSkillRule::default(); MAX_CUSTOM_SKILL_RULES],
            blitz_enabled: 0,
            blitz_trigger_gauge: BLITZ_TRIGGER_GAUGE_MAX,
            blitz_range_bonus: BLITZ_RANGE_BONUS_MIN,
            blitz_topspin_mult: BLITZ_TOPSPIN_MULT_MIN,
            blitz_sidespin_mult: BLITZ_SIDESPIN_MULT_MIN,
            blitz_spin_clamp: BLITZ_SPIN_CLAMP_MIN,
            blitz_elev_mult: 1.0,
            shot_dispersion_mult: SHOT_DISPERSION_MULT_MAX,
        }
    }
}

/// Single 4 KiB RW page holding atomic `active_bank_va` + cache-line-separated double buffers.
#[repr(C)]
pub struct SkillControlPage {
    pub active_bank_va: u64,    // +0x000 (AtomicU64)
    pub generation: u32,        // +0x008
    pub _pad0: [u8; 52],        // -> +0x040
    pub slot0: CustomSkillBank, // +0x040 (320 B -> ends at +0x180)
    pub _pad1: [u8; 128],       // -> +0x200
    pub slot1: CustomSkillBank, // +0x200 (320 B -> ends at +0x340)
}

pub const CUSTOM_SKILL_RULE_SIZE: usize = std::mem::size_of::<CustomSkillRule>(); // 32
pub const CUSTOM_SKILL_BANK_SIZE: usize = std::mem::size_of::<CustomSkillBank>(); // 320
pub const SKILL_CONTROL_PAGE_MIN_SIZE: usize = std::mem::size_of::<SkillControlPage>(); // 832

/// Convert a slice of `MATCH_SKILL_ID`s (`0..74`) into a 96-bit `[u32; 3]` bitmask.
pub fn match_ids_to_mask(ids: &[u32]) -> Result<[u32; 3], String> {
    let mut mask = [0u32; 3];
    for &id in ids {
        if id >= SKILL_BITSET_MAX_BITS {
            return Err(format!(
                "MATCH_SKILL_ID {} out of range (must be < {})",
                id, SKILL_BITSET_MAX_BITS
            ));
        }
        mask[(id / 32) as usize] |= 1u32 << (id % 32);
    }
    Ok(mask)
}

pub fn clamp_shot_power_mult(v: f32) -> f32 {
    if !v.is_finite() {
        return SHOT_POWER_MULT_MIN;
    }
    v.clamp(SHOT_POWER_MULT_MIN, SHOT_POWER_MULT_MAX)
}

pub fn clamp_blitz_trigger_gauge(v: f32) -> f32 {
    if !v.is_finite() {
        return DEFAULT_BLITZ_TRIGGER_GAUGE;
    }
    v.clamp(BLITZ_TRIGGER_GAUGE_MIN, BLITZ_TRIGGER_GAUGE_MAX)
}

pub fn clamp_blitz_range_bonus(v: f32) -> f32 {
    if !v.is_finite() {
        return DEFAULT_BLITZ_RANGE_BONUS;
    }
    v.clamp(BLITZ_RANGE_BONUS_MIN, BLITZ_RANGE_BONUS_MAX)
}

pub fn clamp_blitz_topspin_mult(v: f32) -> f32 {
    if !v.is_finite() {
        return DEFAULT_BLITZ_TOPSPIN_MULT;
    }
    v.clamp(BLITZ_TOPSPIN_MULT_MIN, BLITZ_TOPSPIN_MULT_MAX)
}

pub fn clamp_blitz_sidespin_mult(v: f32) -> f32 {
    if !v.is_finite() {
        return DEFAULT_BLITZ_SIDESPIN_MULT;
    }
    v.clamp(BLITZ_SIDESPIN_MULT_MIN, BLITZ_SIDESPIN_MULT_MAX)
}

pub fn clamp_blitz_spin_clamp(v: f32) -> f32 {
    if !v.is_finite() {
        return DEFAULT_BLITZ_SPIN_CLAMP;
    }
    v.clamp(BLITZ_SPIN_CLAMP_MIN, BLITZ_SPIN_CLAMP_MAX)
}

pub fn clamp_blitz_elev_mult(v: f32) -> f32 {
    if !v.is_finite() {
        return DEFAULT_BLITZ_ELEV_MULT;
    }
    v.clamp(BLITZ_ELEV_MULT_MIN, BLITZ_ELEV_MULT_MAX)
}

pub fn clamp_shot_dispersion_mult(v: f32) -> f32 {
    if !v.is_finite() {
        return DEFAULT_SHOT_DISPERSION_MULT;
    }
    v.clamp(SHOT_DISPERSION_MULT_MIN, SHOT_DISPERSION_MULT_MAX)
}

/// High-level parsed rule (preserving UI metadata & text IDs alongside binary rule).
#[derive(Debug, Clone)]
pub struct ParsedSkillRule {
    pub key: String,
    pub display_name: String,
    pub description: String,
    pub card_id: Option<u32>,
    pub param_id: Option<u32>,
    pub name_text_id: Option<u32>,
    pub desc_text_id: Option<u32>,
    pub expand_match_ids: Vec<u32>,
    pub rule: CustomSkillRule,
}

#[derive(Debug, Clone)]
pub struct CustomSkillConfig {
    pub enabled: bool,
    pub enable_shot_hook: bool,
    pub enable_blitz_hooks: bool,
    pub enable_text_overrides: bool,
    pub shot_power_mult: f32,
    pub shot_power_sentinel: u32,
    pub blitz_enabled: bool,
    pub blitz_trigger_gauge: f32,
    pub blitz_range_bonus: f32,
    pub blitz_topspin_mult: f32,
    pub blitz_sidespin_mult: f32,
    pub blitz_spin_clamp: f32,
    pub blitz_elev_mult: f32,
    pub shot_dispersion_mult: f32,
    pub rules: Vec<ParsedSkillRule>,
    pub extra_text_overrides: Vec<(u32, String)>,
}

impl Default for CustomSkillConfig {
    fn default() -> Self {
        let mut rules = Vec::with_capacity(BUILTIN_CUSTOM_SKILLS.len());
        for spec in &BUILTIN_CUSTOM_SKILLS {
            let expand_mask = match_ids_to_mask(spec.expand_match_ids).expect("valid builtin mask");
            rules.push(ParsedSkillRule {
                key: spec.key.to_string(),
                display_name: spec.display_name.to_string(),
                description: spec.description.to_string(),
                card_id: Some(spec.card_id),
                param_id: Some(spec.param_id),
                name_text_id: Some(spec.name_text_id),
                desc_text_id: Some(spec.desc_text_id),
                expand_match_ids: spec.expand_match_ids.to_vec(),
                rule: CustomSkillRule {
                    sentinel_match_id: spec.sentinel_match_id,
                    suppress_self: if spec.suppress_self { 1 } else { 0 },
                    expand_mask,
                    shot_power_mult: DEFAULT_SHOT_POWER_MULT,
                    curve_elev_mult: DEFAULT_BLITZ_ELEV_MULT,
                    bonus_stat_add: 0,
                },
            });
        }
        Self {
            enabled: true,
            enable_shot_hook: true,
            enable_blitz_hooks: true,
            enable_text_overrides: true,
            shot_power_mult: DEFAULT_SHOT_POWER_MULT,
            shot_power_sentinel: DEFAULT_SHOT_POWER_SENTINEL,
            blitz_enabled: DEFAULT_BLITZ_ENABLED,
            blitz_trigger_gauge: DEFAULT_BLITZ_TRIGGER_GAUGE,
            blitz_range_bonus: DEFAULT_BLITZ_RANGE_BONUS,
            blitz_topspin_mult: DEFAULT_BLITZ_TOPSPIN_MULT,
            blitz_sidespin_mult: DEFAULT_BLITZ_SIDESPIN_MULT,
            blitz_spin_clamp: DEFAULT_BLITZ_SPIN_CLAMP,
            blitz_elev_mult: DEFAULT_BLITZ_ELEV_MULT,
            shot_dispersion_mult: DEFAULT_SHOT_DISPERSION_MULT,
            rules,
            extra_text_overrides: Vec::new(),
        }
    }
}

impl CustomSkillConfig {
    /// Materialize the wait-free binary `CustomSkillBank`.
    pub fn to_bank(&self, generation: u32) -> CustomSkillBank {
        let mut bank = CustomSkillBank::default();
        bank.enabled = if self.enabled { 1 } else { 0 };
        bank.shot_power_mult = clamp_shot_power_mult(self.shot_power_mult);
        bank.shot_power_sentinel = if self.shot_power_sentinel < SKILL_BITSET_MAX_BITS {
            self.shot_power_sentinel
        } else {
            DEFAULT_SHOT_POWER_SENTINEL
        };
        bank.generation = generation;
        bank.blitz_enabled = if self.blitz_enabled { 1 } else { 0 };
        bank.blitz_trigger_gauge = clamp_blitz_trigger_gauge(self.blitz_trigger_gauge);
        bank.blitz_range_bonus = clamp_blitz_range_bonus(self.blitz_range_bonus);
        bank.blitz_topspin_mult = clamp_blitz_topspin_mult(self.blitz_topspin_mult);
        bank.blitz_sidespin_mult = clamp_blitz_sidespin_mult(self.blitz_sidespin_mult);
        bank.blitz_spin_clamp = clamp_blitz_spin_clamp(self.blitz_spin_clamp);
        bank.blitz_elev_mult = clamp_blitz_elev_mult(self.blitz_elev_mult);
        bank.shot_dispersion_mult = clamp_shot_dispersion_mult(self.shot_dispersion_mult);

        let count = self.rules.len().min(MAX_CUSTOM_SKILL_RULES);
        bank.rule_count = count as u32;
        let mut smask = [0u32; 3];
        for i in 0..count {
            let mut r = self.rules[i].rule;
            r.shot_power_mult = clamp_shot_power_mult(r.shot_power_mult);
            if r.sentinel_match_id < SKILL_BITSET_MAX_BITS {
                smask[(r.sentinel_match_id / 32) as usize] |= 1u32 << (r.sentinel_match_id % 32);
            }
            bank.rules[i] = r;
        }
        bank.sentinel_mask = smask;
        bank
    }

    /// Collect all `GetLocalizedText` `(text_id, utf8)` pairs for this configuration.
    pub fn collect_text_entries(&self) -> Vec<(u32, String)> {
        if !self.enabled || !self.enable_text_overrides {
            return Vec::new();
        }
        let mut by_id: BTreeMap<u32, String> = BTreeMap::new();
        for r in &self.rules {
            if let Some(tid) = r.name_text_id {
                if !r.display_name.is_empty() {
                    by_id.insert(tid, r.display_name.clone());
                }
            }
            if let Some(tid) = r.desc_text_id {
                if !r.description.is_empty() {
                    by_id.insert(tid, r.description.clone());
                }
            }
        }
        for (tid, text) in &self.extra_text_overrides {
            if !text.is_empty() {
                by_id.insert(*tid, text.clone());
            }
        }
        by_id.into_iter().collect()
    }
}

fn parse_u32_flexible(val: &JsonValue) -> Option<u32> {
    if let Some(u) = val.as_u64() {
        return u32::try_from(u).ok();
    }
    if let Some(s) = val.as_str() {
        let t = s.trim();
        if let Some(hex) = t.strip_prefix("0x").or_else(|| t.strip_prefix("0X")) {
            return u32::from_str_radix(hex, 16).ok();
        }
        return t.parse::<u32>().ok();
    }
    None
}

fn parse_f32_flexible(val: &JsonValue) -> Option<f32> {
    match val {
        JsonValue::Float(f) => Some(*f as f32),
        JsonValue::Int(i) => Some(*i as f32),
        JsonValue::Uint(u) => Some(*u as f32),
        JsonValue::Str(s) => s.trim().parse::<f32>().ok(),
        _ => None,
    }
}

fn matches_skill_selector(rule: &ParsedSkillRule, sel: &JsonValue) -> bool {
    if let Some(s) = sel.as_str() {
        let low = s.trim().to_ascii_lowercase();
        if low == rule.key.to_ascii_lowercase() || low == rule.display_name.to_ascii_lowercase() {
            return true;
        }
        if let Ok(n) = low.parse::<u32>() {
            return n == rule.rule.sentinel_match_id || rule.card_id == Some(n);
        }
        return false;
    }
    if let Some(u) = sel.as_u64() {
        let n = u as u32;
        return n == rule.rule.sentinel_match_id || rule.card_id == Some(n);
    }
    false
}

fn parse_bool_flexible(val: &JsonValue) -> Option<bool> {
    if let Some(b) = val.as_bool() {
        return Some(b);
    }
    if let Some(u) = val.as_u64() {
        return Some(u != 0);
    }
    None
}

fn parse_finite_f32_field(root: &JsonValue, name: &str) -> Result<Option<f32>, String> {
    let Some(v) = root.get(name) else {
        return Ok(None);
    };
    let f = parse_f32_flexible(v)
        .ok_or_else(|| format!("Field '{}' must be a finite number", name))?;
    if !f.is_finite() {
        return Err(format!("Field '{}' must be finite", name));
    }
    Ok(Some(f))
}

/// Parse JSON configuration string (`""` / `"{}"` -> all 5 built-in custom skills + Super Blitz defaults).
pub fn parse_custom_skills_config_json(json_str: &str) -> Result<CustomSkillConfig, String> {
    let trimmed = json_str.trim();
    if trimmed.is_empty() {
        return Ok(CustomSkillConfig::default());
    }
    let root = parse_json(trimmed)?;
    let obj = root
        .as_object()
        .ok_or_else(|| "Custom skills config JSON must be an object".to_string())?;
    let _ = obj;

    let mut cfg = CustomSkillConfig::default();

    if let Some(v) = root.get("enabled") {
        cfg.enabled = v
            .as_bool()
            .ok_or_else(|| "Field 'enabled' must be a boolean".to_string())?;
    }
    if let Some(v) = root.get("enable_shot_hook") {
        cfg.enable_shot_hook = v
            .as_bool()
            .ok_or_else(|| "Field 'enable_shot_hook' must be a boolean".to_string())?;
    }
    if let Some(v) = root.get("enable_blitz_hooks") {
        cfg.enable_blitz_hooks = v
            .as_bool()
            .ok_or_else(|| "Field 'enable_blitz_hooks' must be a boolean".to_string())?;
    }
    if let Some(v) = root.get("enable_text_overrides") {
        cfg.enable_text_overrides = v
            .as_bool()
            .ok_or_else(|| "Field 'enable_text_overrides' must be a boolean".to_string())?;
    }
    if let Some(f) = parse_finite_f32_field(&root, "shot_power_mult")? {
        cfg.shot_power_mult = clamp_shot_power_mult(f);
    }
    if let Some(v) = root.get("shot_power_sentinel") {
        let sid = parse_u32_flexible(v)
            .ok_or_else(|| "Field 'shot_power_sentinel' must be a u32 match skill ID".to_string())?;
        if sid >= SKILL_BITSET_MAX_BITS {
            return Err(format!(
                "shot_power_sentinel {} out of range (< {})",
                sid, SKILL_BITSET_MAX_BITS
            ));
        }
        cfg.shot_power_sentinel = sid;
    }

    // Optional Super Blitz Curler fields (all backward-compatible with v42 JSON!)
    if let Some(v) = root.get("blitz_enabled") {
        cfg.blitz_enabled = parse_bool_flexible(v)
            .ok_or_else(|| "Field 'blitz_enabled' must be a boolean or 0/1 integer".to_string())?;
    }
    if let Some(f) = parse_finite_f32_field(&root, "blitz_trigger_gauge")? {
        cfg.blitz_trigger_gauge = clamp_blitz_trigger_gauge(f);
    }
    if let Some(f) = parse_finite_f32_field(&root, "blitz_range_bonus")? {
        cfg.blitz_range_bonus = clamp_blitz_range_bonus(f);
    }
    if let Some(f) = parse_finite_f32_field(&root, "blitz_topspin_mult")? {
        cfg.blitz_topspin_mult = clamp_blitz_topspin_mult(f);
    }
    if let Some(f) = parse_finite_f32_field(&root, "blitz_sidespin_mult")? {
        cfg.blitz_sidespin_mult = clamp_blitz_sidespin_mult(f);
    }
    if let Some(f) = parse_finite_f32_field(&root, "blitz_spin_clamp")? {
        cfg.blitz_spin_clamp = clamp_blitz_spin_clamp(f);
    }
    if let Some(f) = parse_finite_f32_field(&root, "blitz_elev_mult")? {
        cfg.blitz_elev_mult = clamp_blitz_elev_mult(f);
    }
    if let Some(f) = parse_finite_f32_field(&root, "shot_dispersion_mult")? {
        cfg.shot_dispersion_mult = clamp_shot_dispersion_mult(f);
    }

    // Optional explicit rules replacement
    if let Some(rules_val) = root.get("rules") {
        let arr = rules_val
            .as_array()
            .ok_or_else(|| "Field 'rules' must be an array".to_string())?;
        if arr.len() > MAX_CUSTOM_SKILL_RULES {
            return Err(format!(
                "Too many custom skill rules ({} > max {})",
                arr.len(),
                MAX_CUSTOM_SKILL_RULES
            ));
        }
        let mut parsed = Vec::with_capacity(arr.len());
        for (idx, item) in arr.iter().enumerate() {
            let sentinel = item
                .get("sentinel_match_id")
                .and_then(parse_u32_flexible)
                .ok_or_else(|| format!("rules[{}].sentinel_match_id missing or invalid", idx))?;
            if sentinel >= SKILL_BITSET_MAX_BITS {
                return Err(format!(
                    "rules[{}].sentinel_match_id {} >= {}",
                    idx, sentinel, SKILL_BITSET_MAX_BITS
                ));
            }
            let suppress = item
                .get("suppress_self")
                .and_then(|v| v.as_bool().or_else(|| v.as_u64().map(|n| n != 0)))
                .unwrap_or(sentinel != DEFAULT_SHOT_POWER_SENTINEL);

            let expand_arr = item
                .get("expand_match_ids")
                .and_then(|v| v.as_array())
                .ok_or_else(|| format!("rules[{}].expand_match_ids missing or not an array", idx))?;
            let mut expand_ids = Vec::with_capacity(expand_arr.len());
            for (j, ev) in expand_arr.iter().enumerate() {
                let id = parse_u32_flexible(ev).ok_or_else(|| {
                    format!("rules[{}].expand_match_ids[{}] invalid u32", idx, j)
                })?;
                if id >= SKILL_BITSET_MAX_BITS {
                    return Err(format!(
                        "rules[{}].expand_match_ids[{}] = {} >= {}",
                        idx, j, id, SKILL_BITSET_MAX_BITS
                    ));
                }
                expand_ids.push(id);
            }
            let expand_mask = match_ids_to_mask(&expand_ids)?;

            // Inherit defaults from matching built-in if metadata fields omitted
            let builtin = BUILTIN_CUSTOM_SKILLS
                .iter()
                .find(|b| b.sentinel_match_id == sentinel);
            let key = item
                .get("key")
                .and_then(|v| v.as_str())
                .map(|s| s.to_string())
                .or_else(|| builtin.map(|b| b.key.to_string()))
                .unwrap_or_else(|| format!("custom_skill_{}", sentinel));
            let display_name = item
                .get("name")
                .and_then(|v| v.as_str())
                .map(|s| s.to_string())
                .or_else(|| builtin.map(|b| b.display_name.to_string()))
                .unwrap_or_default();
            let description = item
                .get("desc")
                .or_else(|| item.get("description"))
                .and_then(|v| v.as_str())
                .map(|s| s.to_string())
                .or_else(|| builtin.map(|b| b.description.to_string()))
                .unwrap_or_default();
            let name_text_id = item
                .get("name_text_id")
                .and_then(parse_u32_flexible)
                .or_else(|| builtin.map(|b| b.name_text_id));
            let desc_text_id = item
                .get("desc_text_id")
                .and_then(parse_u32_flexible)
                .or_else(|| builtin.map(|b| b.desc_text_id));
            let rule_shot_mult = item
                .get("shot_power_mult")
                .and_then(parse_f32_flexible)
                .map(clamp_shot_power_mult)
                .unwrap_or(cfg.shot_power_mult);

            parsed.push(ParsedSkillRule {
                key,
                display_name,
                description,
                card_id: builtin.map(|b| b.card_id),
                param_id: builtin.map(|b| b.param_id),
                name_text_id,
                desc_text_id,
                expand_match_ids: expand_ids,
                rule: CustomSkillRule {
                    sentinel_match_id: sentinel,
                    suppress_self: if suppress { 1 } else { 0 },
                    expand_mask,
                    shot_power_mult: rule_shot_mult,
                    curve_elev_mult: 1.0,
                    bonus_stat_add: 0,
                },
            });
        }
        cfg.rules = parsed;
    } else {
        // Optional filter on built-ins
        if let Some(enabled_list) = root.get("enabled_skills") {
            let arr = enabled_list
                .as_array()
                .ok_or_else(|| "Field 'enabled_skills' must be an array".to_string())?;
            cfg.rules
                .retain(|r| arr.iter().any(|sel| matches_skill_selector(r, sel)));
        }
        if let Some(disabled_list) = root.get("disabled_skills") {
            let arr = disabled_list
                .as_array()
                .ok_or_else(|| "Field 'disabled_skills' must be an array".to_string())?;
            cfg.rules
                .retain(|r| !arr.iter().any(|sel| matches_skill_selector(r, sel)));
        }
    }

    // Optional extra text overrides `{ "0x01600095": "Omega Finisher", ... }`
    if let Some(to) = root.get("text_overrides") {
        let pairs = to
            .as_object()
            .ok_or_else(|| "Field 'text_overrides' must be an object".to_string())?;
        for (k, v) in pairs {
            let tid = parse_u32_flexible(&JsonValue::Str(k.clone()))
                .ok_or_else(|| format!("Invalid text_id key '{}'", k))?;
            let text = v
                .as_str()
                .ok_or_else(|| format!("text_overrides['{}'] must be a string", k))?;
            cfg.extra_text_overrides.push((tid, text.to_string()));
        }
    }

    Ok(cfg)
}

// ---------------------------------------------------------------------------
// ARM64 Trampoline Code Generation (100% Host-Testable)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone)]
pub struct SkillTrampolineBundle {
    pub bytes: Vec<u8>,
    pub code_len: usize,
    pub has_skill_entry_off: usize,
    pub shot_power_entry_off: usize,
    pub blitz_trigger_main_entry_off: usize,
    pub blitz_trigger_outside_entry_off: usize,
    pub blitz_range_entry_off: usize,
    pub blitz_spin_store_entry_off: usize,
    pub blitz_spin_clamp_entry_off: usize,
    pub blitz_elev_entry_off: usize,
    pub blitz_dispersion_entry_off: usize,
}

impl SkillTrampolineBundle {
    /// Entry offsets for the 7 Super Blitz Curler hooks in `BLITZ_HOOK_SITES` order.
    pub fn blitz_entry_offsets(&self) -> [usize; BLITZ_HOOK_SITE_COUNT] {
        [
            self.blitz_trigger_main_entry_off,
            self.blitz_trigger_outside_entry_off,
            self.blitz_range_entry_off,
            self.blitz_spin_store_entry_off,
            self.blitz_spin_clamp_entry_off,
            self.blitz_elev_entry_off,
            self.blitz_dispersion_entry_off,
        ]
    }
}

/// Assemble the combined position-independent AArch64 trampoline bundle for all 9 match sites:
/// 0. `MatchPlayerParam::HasSkill` (`RVA 0x072B39C4`) — leaf wait-free hybrid combo virtualizer.
/// 1. `ComputeShotPower_FinalClamp` (`RVA 0x06DA495C`) — mode-3-guarded shot power overdrive.
/// 2. `BlitzTrigger_Gauge50_Main` (`RVA 0x06D68648`) — lowers 0.50f trigger gauge for THAMES.
/// 3. `BlitzTrigger_Gauge50_OutsideGuard` (`RVA 0x06D68528`) — lowers secondary 0.50f guard.
/// 4. `BlitzRange_Plus4` (`RVA 0x070EA484`) — pure-leaf bit test (`x23 + 0x454`), boosts +4.0m.
/// 5. `ComputeBallSpin_BlitzStore` (`RVA 0x06D4B5A4`) — scales `spin.x`/`spin.y` (restores caller `x29` BEFORE `stur`).
/// 6. `ComputeBallSpin_NormClamp` (`RVA 0x06D4AEC8`) — O(1) `<= 8.5` fast skip, raises clamp for THAMES.
/// 7. `ComputeShotVelocity_BlitzElevAdd` (`RVA 0x06DA4750`) — scales `delta_elev_deg` before `fadd s11, s11, s0`.
/// 8. `ComputeShotDispersion_PostHook` (`RVA 0x06D544F8`) — tightens yaw/pitch/speed error `[x19 + 0x00/0x10/0x20]`.
pub fn build_skill_trampoline_bundle(
    base_va: u64,
    ctrl_active_bank_ptr_va: u64,
) -> Result<SkillTrampolineBundle, String> {
    let add_rva = |name: &str, rva: u64| -> Result<u64, String> {
        base_va
            .checked_add(rva)
            .ok_or_else(|| format!("{} VA overflow", name))
    };

    let shot_resume_va = add_rva("ComputeShotPower resume", COMPUTE_SHOT_POWER_RESUME_RVA)?;
    let player_has_skill_va = add_rva("MatchPlayer::HasSkill", MATCH_PLAYER_HAS_SKILL_RVA)?;
    let get_match_ctx_va = add_rva("GetMatchCtx", GET_MATCH_CTX_HELPER_RVA)?;
    let get_match_mode_va = add_rva("GetMatchMode", GET_MATCH_MODE_HELPER_RVA)?;

    let blitz_trig_main_resume_va = add_rva(
        "BlitzTrigger_Gauge50_Main resume",
        BLITZ_TRIGGER_GAUGE50_MAIN_RESUME_RVA,
    )?;
    let blitz_trig_outside_resume_va = add_rva(
        "BlitzTrigger_Gauge50_OutsideGuard resume",
        BLITZ_TRIGGER_GAUGE50_OUTSIDE_GUARD_RESUME_RVA,
    )?;
    let blitz_range_resume_va = add_rva("BlitzRange_Plus4 resume", BLITZ_RANGE_PLUS4_RESUME_RVA)?;
    let blitz_spin_store_resume_va = add_rva(
        "ComputeBallSpin_BlitzStore resume",
        COMPUTE_BALL_SPIN_BLITZ_STORE_RESUME_RVA,
    )?;
    let blitz_spin_clamp_resume_va = add_rva(
        "ComputeBallSpin_NormClamp resume",
        COMPUTE_BALL_SPIN_NORM_CLAMP_RESUME_RVA,
    )?;
    let blitz_elev_resume_va = add_rva(
        "ComputeShotVelocity_BlitzElevAdd resume",
        COMPUTE_SHOT_VELOCITY_BLITZ_ELEV_RESUME_RVA,
    )?;
    let blitz_disp_resume_va = add_rva(
        "ComputeShotDispersion_PostHook resume",
        COMPUTE_SHOT_DISPERSION_POST_HOOK_RESUME_RVA,
    )?;

    let mut a = Arm64Asm::new();

    // =======================================================================
    // ENTRY 0: MatchPlayerParam::HasSkill(MatchPlayerParam* x0, u32 w1) -> w0
    // Pure leaf (0 stack, 0 callee-saved regs touched, only uses x0..x15).
    // =======================================================================
    a.label("has_skill_entry");
    a.cbz_x(0, "hs_ret_zero");
    a.cmp_w_imm(1, SKILL_BITSET_MAX_BITS); // cmp w1, #0x4b (75)
    a.b_cond(COND_HS, "hs_ret_zero");

    // Compute raw bit: w2 = w1 >> 5; x3 = x0 + 0xC0; w0 = (word[w2] >> w1) & 1
    a.lsr_w_imm(2, 1, 5);
    a.add_x_imm(3, 0, SKILL_BITSET_STRUCT_OFF);
    a.ldr_w_uxtw2(0, 3, 2);
    a.lsr_w_reg(0, 0, 1);
    a.and_w_imm1(0, 0);

    // Wait-free acquire load of active CustomSkillBank*
    a.ldr_lit_x(11, "lit_skill_ctrl_ptr");
    a.ldar_x(11, 11);
    a.cbz_x(11, "hs_ret_raw");

    // Check bank->enabled != 0
    a.ldr_w_uimm(12, 11, 0);
    a.cbz_w(12, "hs_ret_raw");

    // O(1) fast-path exit: test raw[0..3] against precomputed bank->sentinel_mask[0..3]
    a.ldr_w_uimm(8, 3, 0);
    a.ldr_w_uimm(12, 11, 8);
    a.and_w_reg(12, 8, 12);

    a.ldr_w_uimm(9, 3, 4);
    a.ldr_w_uimm(13, 11, 12);
    a.and_w_reg(13, 9, 13);
    a.orr_w_reg(12, 12, 13);

    a.ldr_w_uimm(10, 3, 8);
    a.ldr_w_uimm(13, 11, 16);
    a.and_w_reg(13, 10, 13);
    a.orr_w_reg(12, 12, 13);

    a.cbz_w(12, "hs_ret_raw"); // 99% of players exit here with ZERO loop iterations!

    // Load rule_count and bounds-check [1..=8]
    a.ldr_w_uimm(4, 11, 4);
    a.cbz_w(4, "hs_ret_raw");
    a.cmp_w_imm(4, MAX_CUSTOM_SKILL_RULES as u32);
    a.b_cond(COND_HI, "hs_ret_raw");

    // Iterate rules[0..rule_count] (stride = 32 B)
    a.add_x_imm(5, 11, 0x20); // x5 = &bank->rules[0]
    a.movz_w(6, 0);           // w6 = suppressed_flag
    a.movz_w(7, 0);           // w7 = expanded_flag

    a.label("hs_rule_loop");
    a.ldr_w_uimm(12, 5, 0); // w12 = rule.sentinel_match_id
    a.cmp_w_imm(12, SKILL_BITSET_MAX_BITS);
    a.b_cond(COND_HS, "hs_next_rule");
    a.lsr_w_imm(13, 12, 5);
    a.ldr_w_uxtw2(14, 3, 13); // raw word containing sentinel bit
    a.lsr_w_reg(14, 14, 12);
    a.tbz_w(14, 0, "hs_next_rule"); // player does not have this sentinel

    // Player HAS sentinel: test bit w1 in rule.expand_mask[w2]
    a.add_x_imm(15, 5, 8);    // x15 = &rule.expand_mask[0]
    a.ldr_w_uxtw2(14, 15, 2); // rule.expand_mask[w1 >> 5]
    a.lsr_w_reg(14, 14, 1);
    a.and_w_imm1(14, 14);
    a.orr_w_reg(7, 7, 14);    // expanded_flag |= bit

    // If queried id == sentinel && rule.suppress_self != 0 -> suppressed_flag = 1
    a.cmp_w_reg(1, 12);
    a.b_cond(COND_NE, "hs_next_rule");
    a.ldr_w_uimm(14, 5, 4);   // rule.suppress_self
    a.cbz_w(14, "hs_next_rule");
    a.movz_w(6, 1);

    a.label("hs_next_rule");
    a.add_x_imm(5, 5, CUSTOM_SKILL_RULE_SIZE as u32);
    a.subs_w_imm(4, 4, 1);
    a.b_cond(COND_NE, "hs_rule_loop");

    // Precedence: expanded -> 1; else suppressed -> 0; else raw w0
    a.cbnz_w(7, "hs_ret_one");
    a.cbnz_w(6, "hs_ret_zero");

    a.label("hs_ret_raw");
    a.ret();

    a.label("hs_ret_one");
    a.movz_w(0, 1);
    a.ret();

    a.label("hs_ret_zero");
    a.movz_w(0, 0);
    a.ret();

    // =======================================================================
    // ENTRY 1: ComputeShotPower_FinalClamp @ RVA 0x06DA495C -> resume 0x06DA4960
    // Live on entry: s8 = clamped shot speed, x19 = MatchPlayer* (if mode != 3),
    //   x21 = match context, x26 = TPIDR_EL0, x29 = fp, sp = caller stack.
    // All callee-saved regs + d8 + sp are strictly preserved.
    // =======================================================================
    a.align8();
    a.label("shot_power_entry");

    // Ultra-fast passthrough when disabled or shot_power_mult <= 1.0f (NaN-safe via B.GT!)
    a.ldr_lit_x(9, "lit_skill_ctrl_ptr");
    a.ldar_x(9, 9);
    a.cbz_x(9, "shot_passthrough");
    a.ldr_w_uimm(10, 9, 0); // bank->enabled
    a.cbz_w(10, "shot_passthrough");
    a.ldr_s_uimm(1, 9, 0x14); // s1 = bank->shot_power_mult
    a.fmov_s_one(2);          // s2 = 1.0f
    a.fcmp_s(1, 2);
    a.b_cond(COND_GT, "shot_check_player"); // NaN or <= 1.0f falls through cleanly!

    a.label("shot_passthrough");
    a.emit(COMPUTE_SHOT_POWER_ORIG_WORD); // fmov s0, s8
    a.ldr_lit_x(16, "lit_shot_resume");
    a.br(16);

    a.label("shot_check_player");
    a.cbz_x(19, "shot_passthrough");
    a.cbz_x(21, "shot_passthrough");

    // Save frame, LR, d8 (s8), d9 (callee-saved temp for mult), and spill sentinel id
    a.stp_x_pre(29, 30, 31, -0x30);
    a.mov_x_sp(29);
    a.stp_d_signed(8, 9, 31, 0x10);
    a.ldr_w_uimm(10, 9, 0x18); // bank->shot_power_sentinel (default 69)
    a.str_w_uimm(10, 31, 0x20);
    a.fmov_s_reg(9, 1); // s9 = mult (preserved across calls)

    // Mode-3 safety guard: call 0x072C3E80(x21) -> 0x0697B60C(x0); if w0 == 3, x19 was overwritten!
    a.mov_x_reg(0, 21);
    a.ldr_lit_x(16, "lit_get_match_ctx");
    a.blr(16);
    a.cbz_x(0, "shot_restore_no_mult");
    a.ldr_lit_x(16, "lit_get_match_mode");
    a.blr(16);
    a.cmp_w_imm(0, 3);
    a.b_cond(COND_EQ, "shot_restore_no_mult");

    // Verified MatchPlayer* in x19: call MatchPlayer::HasSkill(x19, sentinel) @ 0x06DCD87C
    a.mov_x_reg(0, 19);
    a.ldr_w_uimm(1, 31, 0x20);
    a.ldr_lit_x(16, "lit_player_has_skill");
    a.blr(16);
    a.cbz_w(0, "shot_restore_no_mult");

    // Apply clamped overdrive multiplier: s0 = s8 * s9
    a.fmul_s(0, 8, 9);
    a.b("shot_epilogue");

    a.label("shot_restore_no_mult");
    a.fmov_s_reg(0, 8);

    a.label("shot_epilogue");
    a.ldp_d_signed(8, 9, 31, 0x10);
    a.ldp_x_post(29, 30, 31, 0x30);
    a.ldr_lit_x(16, "lit_shot_resume");
    a.br(16);

    // =======================================================================
    // ENTRY 2: BlitzTrigger_Gauge50_Main @ RVA 0x06D68648 -> resume 0x06D6864C
    // Live on entry: x21 = MatchPlayer*, s8 = power_gauge, w23 = HasSkill(51),
    //   x19, x20, w22, w26, x29, x30, sp (all callee-saved; 0 volatile regs live).
    // Output: s0 = bank->blitz_trigger_gauge (0.20f) for THAMES, else 0.50f.
    // =======================================================================
    a.align8();
    a.label("blitz_trig_main_entry");
    a.tbz_w(23, 0, "blitz_trig_main_pass");
    a.cbz_x(21, "blitz_trig_main_pass");
    a.ldr_lit_x(9, "lit_skill_ctrl_ptr");
    a.ldar_x(9, 9);
    a.cbz_x(9, "blitz_trig_main_pass");
    a.ldr_w_uimm(10, 9, 0x00); // bank->enabled
    a.cbz_w(10, "blitz_trig_main_pass");
    a.ldr_w_uimm(10, 9, 0x120); // bank->blitz_enabled
    a.cbz_w(10, "blitz_trig_main_pass");
    a.ldr_w_uimm(1, 9, 0x18); // w1 = bank->shot_power_sentinel
    a.cmp_w_imm(1, SKILL_BITSET_MAX_BITS);
    a.b_cond(COND_HS, "blitz_trig_main_pass");

    a.stp_x_pre(29, 30, 31, -0x20);
    a.mov_x_sp(29);
    a.str_x_uimm(9, 31, 0x10); // spill bank* across call
    a.mov_x_reg(0, 21);
    a.ldr_lit_x(16, "lit_player_has_skill");
    a.blr(16);
    a.cbz_w(0, "blitz_trig_main_orig");
    a.ldr_x_uimm(9, 31, 0x10);
    a.ldr_s_uimm(0, 9, 0x124); // s0 = bank->blitz_trigger_gauge
    a.b("blitz_trig_main_epilogue");

    a.label("blitz_trig_main_orig");
    a.emit(BLITZ_TRIGGER_GAUGE50_MAIN_ORIG_WORD); // fmov s0, #0.5

    a.label("blitz_trig_main_epilogue");
    a.ldp_x_post(29, 30, 31, 0x20);
    a.ldr_lit_x(16, "lit_blitz_trig_main_resume");
    a.br(16);

    a.label("blitz_trig_main_pass");
    a.emit(BLITZ_TRIGGER_GAUGE50_MAIN_ORIG_WORD); // fmov s0, #0.5
    a.ldr_lit_x(16, "lit_blitz_trig_main_resume");
    a.br(16);

    // =======================================================================
    // ENTRY 3: BlitzTrigger_Gauge50_OutsideGuard @ RVA 0x06D68528 -> resume 0x06D6852C
    // Live on entry: x21 = MatchPlayer*, s8 = power_gauge, w23 = 1, 0 volatile regs live.
    // Output: s0 = bank->blitz_trigger_gauge (0.20f) for THAMES, else 0.50f.
    // =======================================================================
    a.align8();
    a.label("blitz_trig_outside_entry");
    a.tbz_w(23, 0, "blitz_trig_outside_pass");
    a.cbz_x(21, "blitz_trig_outside_pass");
    a.ldr_lit_x(9, "lit_skill_ctrl_ptr");
    a.ldar_x(9, 9);
    a.cbz_x(9, "blitz_trig_outside_pass");
    a.ldr_w_uimm(10, 9, 0x00); // bank->enabled
    a.cbz_w(10, "blitz_trig_outside_pass");
    a.ldr_w_uimm(10, 9, 0x120); // bank->blitz_enabled
    a.cbz_w(10, "blitz_trig_outside_pass");
    a.ldr_w_uimm(1, 9, 0x18); // w1 = bank->shot_power_sentinel
    a.cmp_w_imm(1, SKILL_BITSET_MAX_BITS);
    a.b_cond(COND_HS, "blitz_trig_outside_pass");

    a.stp_x_pre(29, 30, 31, -0x20);
    a.mov_x_sp(29);
    a.str_x_uimm(9, 31, 0x10);
    a.mov_x_reg(0, 21);
    a.ldr_lit_x(16, "lit_player_has_skill");
    a.blr(16);
    a.cbz_w(0, "blitz_trig_outside_orig");
    a.ldr_x_uimm(9, 31, 0x10);
    a.ldr_s_uimm(0, 9, 0x124); // s0 = bank->blitz_trigger_gauge
    a.b("blitz_trig_outside_epilogue");

    a.label("blitz_trig_outside_orig");
    a.emit(BLITZ_TRIGGER_GAUGE50_OUTSIDE_GUARD_ORIG_WORD); // fmov s0, #0.5

    a.label("blitz_trig_outside_epilogue");
    a.ldp_x_post(29, 30, 31, 0x20);
    a.ldr_lit_x(16, "lit_blitz_trig_outside_resume");
    a.br(16);

    a.label("blitz_trig_outside_pass");
    a.emit(BLITZ_TRIGGER_GAUGE50_OUTSIDE_GUARD_ORIG_WORD); // fmov s0, #0.5
    a.ldr_lit_x(16, "lit_blitz_trig_outside_resume");
    a.br(16);

    // =======================================================================
    // ENTRY 4: BlitzRange_Plus4 @ RVA 0x070EA484 -> resume 0x070EA488
    // Pure leaf (ZERO stack, ZERO blr, strictly preserves live s0!).
    // Live on entry: s0 = [x20, #0x194], x20..x23 (x23 = PlayerEntity*,
    //   MatchPlayerParam* = x23 + 0x394, skill_bits = x23 + 0x454).
    // Output: s1 = bank->blitz_range_bonus (12.0f) for THAMES, else 4.0f.
    // =======================================================================
    a.align8();
    a.label("blitz_range_entry");
    a.cbz_x(23, "blitz_range_pass");
    a.ldr_lit_x(9, "lit_skill_ctrl_ptr");
    a.ldar_x(9, 9);
    a.cbz_x(9, "blitz_range_pass");
    a.ldr_w_uimm(10, 9, 0x00); // bank->enabled
    a.cbz_w(10, "blitz_range_pass");
    a.ldr_w_uimm(10, 9, 0x120); // bank->blitz_enabled
    a.cbz_w(10, "blitz_range_pass");
    a.ldr_w_uimm(10, 9, 0x18); // w10 = bank->shot_power_sentinel
    a.cmp_w_imm(10, SKILL_BITSET_MAX_BITS);
    a.b_cond(COND_HS, "blitz_range_pass");

    a.add_x_imm(11, 23, PLAYER_ENTITY_SKILL_BITS_OFF); // x11 = x23 + 0x454
    a.lsr_w_imm(12, 10, 5);                            // w12 = sentinel >> 5
    a.ldr_w_uxtw2(13, 11, 12);                         // w13 = skill_bits[w12]
    a.lsr_w_reg(13, 13, 10);                           // w13 >>= (sentinel & 31)
    a.tbz_w(13, 0, "blitz_range_pass");

    a.ldr_s_uimm(1, 9, 0x128); // s1 = bank->blitz_range_bonus
    a.ldr_lit_x(16, "lit_blitz_range_resume");
    a.br(16);

    a.label("blitz_range_pass");
    a.emit(BLITZ_RANGE_PLUS4_ORIG_WORD); // fmov s1, #4.0
    a.ldr_lit_x(16, "lit_blitz_range_resume");
    a.br(16);

    // =======================================================================
    // ENTRY 5: ComputeBallSpin_BlitzStore @ RVA 0x06D4B5A4 -> resume 0x06D4B5A8
    // Live on entry: s0 = spin.y (used at 0x6d4b92c), s2 = spin.x (stored to [x29, #-0x60]),
    //   x19 = MatchPlayer* (never clobbered in ComputeBallSpin), x29 = caller frame pointer.
    // CRITICAL: restore caller x29 BEFORE executing `stur s2, [x29, #-0x60]`!
    // =======================================================================
    a.align8();
    a.label("blitz_spin_store_entry");
    a.cbz_x(19, "blitz_spin_store_pass");
    a.ldr_lit_x(9, "lit_skill_ctrl_ptr");
    a.ldar_x(9, 9);
    a.cbz_x(9, "blitz_spin_store_pass");
    a.ldr_w_uimm(10, 9, 0x00); // bank->enabled
    a.cbz_w(10, "blitz_spin_store_pass");
    a.ldr_w_uimm(10, 9, 0x120); // bank->blitz_enabled
    a.cbz_w(10, "blitz_spin_store_pass");
    a.ldr_w_uimm(1, 9, 0x18); // w1 = bank->shot_power_sentinel
    a.cmp_w_imm(1, SKILL_BITSET_MAX_BITS);
    a.b_cond(COND_HS, "blitz_spin_store_pass");

    a.stp_x_pre(29, 30, 31, -0x30);
    a.mov_x_sp(29);
    a.stp_d_signed(8, 9, 31, 0x10);
    a.str_x_uimm(9, 31, 0x20); // spill bank*
    a.fmov_s_reg(8, 0);        // s8 = live spin.y
    a.fmov_s_reg(9, 2);        // s9 = live spin.x

    a.mov_x_reg(0, 19);
    a.ldr_lit_x(16, "lit_player_has_skill");
    a.blr(16);
    a.cbz_w(0, "blitz_spin_store_restore");

    a.ldr_x_uimm(9, 31, 0x20);
    a.ldr_s_uimm(3, 9, 0x12C); // s3 = bank->blitz_topspin_mult (2.50f)
    a.fmul_s(9, 9, 3);         // spin.x *= blitz_topspin_mult
    a.ldr_s_uimm(3, 9, 0x130); // s3 = bank->blitz_sidespin_mult (1.45f)
    a.fmul_s(8, 8, 3);         // spin.y *= blitz_sidespin_mult

    a.label("blitz_spin_store_restore");
    a.fmov_s_reg(0, 8);             // restore / scaled spin.y into s0
    a.fmov_s_reg(2, 9);             // restore / scaled spin.x into s2
    a.ldp_d_signed(8, 9, 31, 0x10); // restore caller d8, d9
    a.ldp_x_post(29, 30, 31, 0x30); // CRITICAL: restore caller x29 BEFORE stur!

    a.label("blitz_spin_store_pass");
    a.emit(COMPUTE_BALL_SPIN_BLITZ_STORE_ORIG_WORD); // stur s2, [x29, #-0x60]
    a.ldr_lit_x(16, "lit_blitz_spin_store_resume");
    a.br(16);

    // =======================================================================
    // ENTRY 6: ComputeBallSpin_NormClamp @ RVA 0x06D4AEC8 -> resume 0x06D4AECC
    // Live on entry: s0 = ||spin||, x19 = MatchPlayer*, 0 other volatile regs live.
    // O(1) fast path: s0 <= 8.5f (or NaN) skips HasSkill completely!
    // Output: s0 preserved, s1 = bank->blitz_spin_clamp (13.5f) for THAMES, else 8.5f.
    // =======================================================================
    a.align8();
    a.label("blitz_spin_clamp_entry");
    a.emit(COMPUTE_BALL_SPIN_NORM_CLAMP_ORIG_WORD); // fmov s1, #8.5
    a.fcmp_s(0, 1);
    a.b_cond(COND_LE, "blitz_spin_clamp_resume"); // <= 8.5 or NaN -> instant fast exit!
    a.cbz_x(19, "blitz_spin_clamp_resume");
    a.ldr_lit_x(9, "lit_skill_ctrl_ptr");
    a.ldar_x(9, 9);
    a.cbz_x(9, "blitz_spin_clamp_resume");
    a.ldr_w_uimm(10, 9, 0x00); // bank->enabled
    a.cbz_w(10, "blitz_spin_clamp_resume");
    a.ldr_w_uimm(10, 9, 0x120); // bank->blitz_enabled
    a.cbz_w(10, "blitz_spin_clamp_resume");
    a.ldr_w_uimm(1, 9, 0x18); // w1 = bank->shot_power_sentinel
    a.cmp_w_imm(1, SKILL_BITSET_MAX_BITS);
    a.b_cond(COND_HS, "blitz_spin_clamp_resume");

    a.stp_x_pre(29, 30, 31, -0x30);
    a.mov_x_sp(29);
    a.stp_d_signed(8, 9, 31, 0x10);
    a.str_x_uimm(9, 31, 0x20); // spill bank*
    a.fmov_s_reg(8, 0);        // preserve live ||spin|| across call

    a.mov_x_reg(0, 19);
    a.ldr_lit_x(16, "lit_player_has_skill");
    a.blr(16);
    a.cbz_w(0, "blitz_spin_clamp_orig");

    a.ldr_x_uimm(9, 31, 0x20);
    a.ldr_s_uimm(1, 9, 0x134); // s1 = bank->blitz_spin_clamp (13.5f)
    a.b("blitz_spin_clamp_epilogue");

    a.label("blitz_spin_clamp_orig");
    a.emit(COMPUTE_BALL_SPIN_NORM_CLAMP_ORIG_WORD); // fmov s1, #8.5

    a.label("blitz_spin_clamp_epilogue");
    a.fmov_s_reg(0, 8);             // restore live ||spin|| into s0
    a.ldp_d_signed(8, 9, 31, 0x10); // restore caller d8, d9
    a.ldp_x_post(29, 30, 31, 0x30);

    a.label("blitz_spin_clamp_resume");
    a.ldr_lit_x(16, "lit_blitz_spin_clamp_resume");
    a.br(16);

    // =======================================================================
    // ENTRY 7: ComputeShotVelocity_BlitzElevAdd @ RVA 0x06DA4750 -> resume 0x06DA4754
    // Live on entry: s0 = delta_elev_deg, s11 = launch_elev_deg (callee-saved d11),
    //   x19 = MatchPlayer* (never clobbered in ComputeShotVelocity).
    // Scales s0 *= bank->blitz_elev_mult (1.15f) for THAMES before `fadd s11, s11, s0`.
    // =======================================================================
    a.align8();
    a.label("blitz_elev_entry");
    a.cbz_x(19, "blitz_elev_pass");
    a.ldr_lit_x(9, "lit_skill_ctrl_ptr");
    a.ldar_x(9, 9);
    a.cbz_x(9, "blitz_elev_pass");
    a.ldr_w_uimm(10, 9, 0x00); // bank->enabled
    a.cbz_w(10, "blitz_elev_pass");
    a.ldr_w_uimm(10, 9, 0x120); // bank->blitz_enabled
    a.cbz_w(10, "blitz_elev_pass");
    a.ldr_w_uimm(1, 9, 0x18); // w1 = bank->shot_power_sentinel
    a.cmp_w_imm(1, SKILL_BITSET_MAX_BITS);
    a.b_cond(COND_HS, "blitz_elev_pass");

    a.stp_x_pre(29, 30, 31, -0x30);
    a.mov_x_sp(29);
    a.stp_d_signed(8, 9, 31, 0x10);
    a.str_x_uimm(9, 31, 0x20);
    a.fmov_s_reg(8, 0); // preserve live delta_elev_deg across call

    a.mov_x_reg(0, 19);
    a.ldr_lit_x(16, "lit_player_has_skill");
    a.blr(16);
    a.cbz_w(0, "blitz_elev_restore");

    a.ldr_x_uimm(9, 31, 0x20);
    a.ldr_s_uimm(1, 9, 0x138); // s1 = bank->blitz_elev_mult (1.15f)
    a.fmul_s(8, 8, 1);         // delta_elev_deg *= blitz_elev_mult

    a.label("blitz_elev_restore");
    a.fmov_s_reg(0, 8);
    a.ldp_d_signed(8, 9, 31, 0x10);
    a.ldp_x_post(29, 30, 31, 0x30);

    a.label("blitz_elev_pass");
    a.emit(COMPUTE_SHOT_VELOCITY_BLITZ_ELEV_ORIG_WORD); // fadd s11, s11, s0
    a.ldr_lit_x(16, "lit_blitz_elev_resume");
    a.br(16);

    // =======================================================================
    // ENTRY 8: ComputeShotDispersion_PostHook @ RVA 0x06D544F8 -> resume 0x06D544FC
    // Live on entry: x19 = ShotDispersionOut*, x21 = MatchPlayer*, x22 = next arg,
    //   0 volatile regs live (immediately after `bl 0x6d58c2c`).
    // Scales [x19 + 0x00], [x19 + 0x10], [x19 + 0x20] by shot_dispersion_mult for THAMES.
    // =======================================================================
    a.align8();
    a.label("blitz_disp_entry");
    a.cbz_x(19, "blitz_disp_pass");
    a.cbz_x(21, "blitz_disp_pass");
    a.ldr_lit_x(9, "lit_skill_ctrl_ptr");
    a.ldar_x(9, 9);
    a.cbz_x(9, "blitz_disp_pass");
    a.ldr_w_uimm(10, 9, 0x00); // bank->enabled
    a.cbz_w(10, "blitz_disp_pass");
    a.ldr_w_uimm(10, 9, 0x120); // bank->blitz_enabled
    a.cbz_w(10, "blitz_disp_pass");
    a.ldr_s_uimm(1, 9, 0x13C); // s1 = bank->shot_dispersion_mult
    a.fmov_s_one(2);           // s2 = 1.0f
    a.fcmp_s(2, 1);            // 1.0f > mult? (NaN or >= 1.0f falls through cleanly!)
    a.b_cond(COND_GT, "blitz_disp_check_player");

    a.label("blitz_disp_pass");
    a.emit(COMPUTE_SHOT_DISPERSION_POST_HOOK_ORIG_WORD); // mov x0, x22
    a.ldr_lit_x(16, "lit_blitz_disp_resume");
    a.br(16);

    a.label("blitz_disp_check_player");
    a.ldr_w_uimm(1, 9, 0x18); // w1 = bank->shot_power_sentinel
    a.cmp_w_imm(1, SKILL_BITSET_MAX_BITS);
    a.b_cond(COND_HS, "blitz_disp_pass");

    a.stp_x_pre(29, 30, 31, -0x20);
    a.mov_x_sp(29);
    a.str_x_uimm(9, 31, 0x10); // spill bank*

    a.mov_x_reg(0, 21);
    a.ldr_lit_x(16, "lit_player_has_skill");
    a.blr(16);
    a.cbz_w(0, "blitz_disp_epilogue");

    a.ldr_x_uimm(9, 31, 0x10);
    a.ldr_s_uimm(1, 9, 0x13C); // s1 = bank->shot_dispersion_mult

    a.ldr_s_uimm(0, 19, 0x00); // yaw_err_max
    a.fmul_s(0, 0, 1);
    a.str_s_uimm(0, 19, 0x00);

    a.ldr_s_uimm(0, 19, 0x10); // pitch_err_max
    a.fmul_s(0, 0, 1);
    a.str_s_uimm(0, 19, 0x10);

    a.ldr_s_uimm(0, 19, 0x20); // speed_err_max
    a.fmul_s(0, 0, 1);
    a.str_s_uimm(0, 19, 0x20);

    a.label("blitz_disp_epilogue");
    a.ldp_x_post(29, 30, 31, 0x20);
    a.emit(COMPUTE_SHOT_DISPERSION_POST_HOOK_ORIG_WORD); // mov x0, x22
    a.ldr_lit_x(16, "lit_blitz_disp_resume");
    a.br(16);

    // =======================================================================
    // Shared 8-byte aligned 64-bit literal pool
    // =======================================================================
    a.align8();
    let code_len = a.byte_len();

    a.literal_u64("lit_skill_ctrl_ptr", ctrl_active_bank_ptr_va);
    a.literal_u64("lit_shot_resume", shot_resume_va);
    a.literal_u64("lit_player_has_skill", player_has_skill_va);
    a.literal_u64("lit_get_match_ctx", get_match_ctx_va);
    a.literal_u64("lit_get_match_mode", get_match_mode_va);
    a.literal_u64("lit_blitz_trig_main_resume", blitz_trig_main_resume_va);
    a.literal_u64("lit_blitz_trig_outside_resume", blitz_trig_outside_resume_va);
    a.literal_u64("lit_blitz_range_resume", blitz_range_resume_va);
    a.literal_u64("lit_blitz_spin_store_resume", blitz_spin_store_resume_va);
    a.literal_u64("lit_blitz_spin_clamp_resume", blitz_spin_clamp_resume_va);
    a.literal_u64("lit_blitz_elev_resume", blitz_elev_resume_va);
    a.literal_u64("lit_blitz_disp_resume", blitz_disp_resume_va);

    let has_skill_entry_off = a.label_offset("has_skill_entry").unwrap();
    let shot_power_entry_off = a.label_offset("shot_power_entry").unwrap();
    let blitz_trigger_main_entry_off = a.label_offset("blitz_trig_main_entry").unwrap();
    let blitz_trigger_outside_entry_off = a.label_offset("blitz_trig_outside_entry").unwrap();
    let blitz_range_entry_off = a.label_offset("blitz_range_entry").unwrap();
    let blitz_spin_store_entry_off = a.label_offset("blitz_spin_store_entry").unwrap();
    let blitz_spin_clamp_entry_off = a.label_offset("blitz_spin_clamp_entry").unwrap();
    let blitz_elev_entry_off = a.label_offset("blitz_elev_entry").unwrap();
    let blitz_dispersion_entry_off = a.label_offset("blitz_disp_entry").unwrap();

    let bytes = a.finish()?;
    Ok(SkillTrampolineBundle {
        bytes,
        code_len,
        has_skill_entry_off,
        shot_power_entry_off,
        blitz_trigger_main_entry_off,
        blitz_trigger_outside_entry_off,
        blitz_range_entry_off,
        blitz_spin_store_entry_off,
        blitz_spin_clamp_entry_off,
        blitz_elev_entry_off,
        blitz_dispersion_entry_off,
    })
}

// ---------------------------------------------------------------------------
// Offline ELF Verification Against Real `libUE4.so`
// ---------------------------------------------------------------------------

#[derive(Debug, Clone)]
pub struct SkillHooksElfVerify {
    pub build_id: String,
    pub has_skill_verified: bool,
    pub shot_clamp_verified: bool,
    pub player_has_skill_verified: bool,
    pub mode_helpers_verified: bool,
    pub text_hook_verified: bool,
    pub blitz_sites_verified: usize,
    pub total_sites_verified: usize,
}

pub fn verify_skill_hooks_in_libue4_file(path: &Path) -> Result<SkillHooksElfVerify, String> {
    let elf = open_and_verify_libue4_elf(path)?;
    let mut f = File::open(path)
        .map_err(|e| format!("Failed opening {}: {}", path.display(), e))?;

    let mut checks: Vec<(&str, u64, &str, Option<u32>)> = vec![
        (
            "MatchPlayerParam::HasSkill",
            MATCH_PLAYER_PARAM_HAS_SKILL_RVA,
            MATCH_PLAYER_PARAM_HAS_SKILL_EXPECTED_HEX,
            Some(MATCH_PLAYER_PARAM_HAS_SKILL_ORIG_WORD),
        ),
        (
            "ComputeShotPower_FinalClamp",
            COMPUTE_SHOT_POWER_FINAL_CLAMP_RVA,
            COMPUTE_SHOT_POWER_EXPECTED_HEX,
            Some(COMPUTE_SHOT_POWER_ORIG_WORD),
        ),
        (
            "MatchPlayer::HasSkill",
            MATCH_PLAYER_HAS_SKILL_RVA,
            MATCH_PLAYER_HAS_SKILL_EXPECTED_HEX,
            None,
        ),
        (
            "GetMatchCtxHelper",
            GET_MATCH_CTX_HELPER_RVA,
            GET_MATCH_CTX_HELPER_EXPECTED_HEX,
            None,
        ),
        (
            "GetMatchModeHelper",
            GET_MATCH_MODE_HELPER_RVA,
            GET_MATCH_MODE_HELPER_EXPECTED_HEX,
            None,
        ),
    ];
    for spec in &BLITZ_HOOK_SITES {
        checks.push((spec.name, spec.rva, spec.expected_hex, Some(spec.orig_word)));
    }

    for (name, rva, exp_hex, orig_word) in checks {
        let exp = decode_hex(exp_hex)?;
        if let Some(w) = orig_word {
            if exp.len() < 4 || exp[..4] != w.to_le_bytes() {
                return Err(format!("{} orig_word 0x{:08x} disagrees with expected_hex", name, w));
            }
        }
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

    verify_text_hook_in_libue4_file(path)?;

    Ok(SkillHooksElfVerify {
        build_id: elf.build_id,
        has_skill_verified: true,
        shot_clamp_verified: true,
        player_has_skill_verified: true,
        mode_helpers_verified: true,
        text_hook_verified: true,
        blitz_sites_verified: BLITZ_HOOK_SITE_COUNT,
        total_sites_verified: 3 + BLITZ_HOOK_SITE_COUNT, // HasSkill + GetLocalizedText + ShotPower + 7 Super Blitz
    })
}

// ---------------------------------------------------------------------------
// Global Runtime State + Android Live Patcher
// ---------------------------------------------------------------------------

struct SkillHooksState {
    installed: bool,
    build_id_verified: bool,
    shot_hook_installed: bool,
    blitz_hooks_installed: bool,
    text_hook_requested: bool,
    libue4_base: u64,
    trampoline_page: u64,
    #[allow(dead_code)]
    has_skill_entry_va: u64,
    #[allow(dead_code)]
    shot_power_entry_va: u64,
    #[allow(dead_code)]
    blitz_entry_vas: [u64; BLITZ_HOOK_SITE_COUNT],
    ctrl_page_va: u64,
    #[allow(dead_code)]
    active_slot: usize,
    generation: u32,
    config: CustomSkillConfig,
    last_error: String,
    #[cfg(target_os = "android")]
    resident_pages: Vec<(u64, usize)>,
}

impl Default for SkillHooksState {
    fn default() -> Self {
        Self {
            installed: false,
            build_id_verified: false,
            shot_hook_installed: false,
            blitz_hooks_installed: false,
            text_hook_requested: true,
            libue4_base: 0,
            trampoline_page: 0,
            has_skill_entry_va: 0,
            shot_power_entry_va: 0,
            blitz_entry_vas: [0; BLITZ_HOOK_SITE_COUNT],
            ctrl_page_va: 0,
            active_slot: 0,
            generation: 0,
            config: CustomSkillConfig::default(),
            last_error: String::new(),
            #[cfg(target_os = "android")]
            resident_pages: Vec::new(),
        }
    }
}

fn skill_state() -> &'static Mutex<SkillHooksState> {
    static STATE: OnceLock<Mutex<SkillHooksState>> = OnceLock::new();
    STATE.get_or_init(|| Mutex::new(SkillHooksState::default()))
}

fn f32_to_json_f64(v: f32) -> f64 {
    if !v.is_finite() {
        return 0.0;
    }
    v.to_string().parse::<f64>().unwrap_or(v as f64)
}

#[cfg(target_os = "android")]
mod android_live {
    use super::*;
    use crate::arm64_asm::android_mem::*;
    use crate::arm64_asm::encode_branch;
    use crate::build_id::{verify_build_note_bytes, LIBUE4_BUILD_NOTE_RVA};
    use crate::fps120_hooks::{find_libue4_base, parse_proc_maps, MapRegion};
    use std::ffi::c_void;
    use std::sync::atomic::{AtomicU32, AtomicU64, Ordering};

    pub fn publish_bank_live(st: &mut SkillHooksState, bank: &CustomSkillBank, generation: u32) {
        if st.ctrl_page_va == 0 {
            return;
        }
        let next_slot = 1 - st.active_slot;
        unsafe {
            let ctrl = &mut *(st.ctrl_page_va as *mut SkillControlPage);
            let slot_ptr: *mut CustomSkillBank = if next_slot == 0 {
                &mut ctrl.slot0
            } else {
                &mut ctrl.slot1
            };
            std::ptr::write(slot_ptr, *bank);
            let active_ptr = &*(st.ctrl_page_va as *const AtomicU64);
            active_ptr.store(slot_ptr as u64, Ordering::Release);
            ctrl.generation = generation;
        }
        st.active_slot = next_slot;
        st.generation = generation;
    }

    pub fn site_intact_with_rows(rows: &[MapRegion], base: u64, rva: u64, target_va: u64) -> bool {
        if base == 0 || target_va == 0 {
            return false;
        }
        let addr = base + rva;
        let Ok(word) = encode_branch(addr, target_va) else {
            return false;
        };
        let Ok(got) = (unsafe { read_checked(rows, addr, 4) }) else {
            return false;
        };
        got == word.to_le_bytes()
    }

    pub struct LiveIntactReport {
        pub has_skill_intact: bool,
        pub shot_intact: bool,
        pub blitz_intact_count: usize,
        pub blitz_all_intact: bool,
    }

    pub fn inspect_sites_intact(st: &SkillHooksState) -> LiveIntactReport {
        if !st.installed || st.libue4_base == 0 {
            return LiveIntactReport {
                has_skill_intact: false,
                shot_intact: false,
                blitz_intact_count: 0,
                blitz_all_intact: false,
            };
        }
        let Ok(maps_txt) = std::fs::read_to_string("/proc/self/maps") else {
            return LiveIntactReport {
                has_skill_intact: false,
                shot_intact: false,
                blitz_intact_count: 0,
                blitz_all_intact: false,
            };
        };
        let rows = parse_proc_maps(&maps_txt);
        let has_skill_intact = site_intact_with_rows(
            &rows,
            st.libue4_base,
            MATCH_PLAYER_PARAM_HAS_SKILL_RVA,
            st.has_skill_entry_va,
        );
        let shot_intact = st.shot_hook_installed
            && site_intact_with_rows(
                &rows,
                st.libue4_base,
                COMPUTE_SHOT_POWER_FINAL_CLAMP_RVA,
                st.shot_power_entry_va,
            );
        let mut blitz_intact_count = 0usize;
        if st.blitz_hooks_installed {
            for (spec, &entry_va) in BLITZ_HOOK_SITES.iter().zip(st.blitz_entry_vas.iter()) {
                if site_intact_with_rows(&rows, st.libue4_base, spec.rva, entry_va) {
                    blitz_intact_count += 1;
                }
            }
        }
        let blitz_all_intact =
            st.blitz_hooks_installed && blitz_intact_count == BLITZ_HOOK_SITE_COUNT;
        LiveIntactReport {
            has_skill_intact,
            shot_intact,
            blitz_intact_count,
            blitz_all_intact,
        }
    }

    unsafe fn verify_live_site(
        rows: &[MapRegion],
        base: u64,
        name: &str,
        rva: u64,
        hex: &str,
        orig_word: Option<u32>,
    ) -> Result<(), String> {
        let exp = decode_hex(hex)?;
        if let Some(w) = orig_word {
            if exp.len() < 4 || exp[..4] != w.to_le_bytes() {
                return Err(format!("{} orig_word disagrees with expected_hex", name));
            }
        }
        let addr = base + rva;
        let reg = region_for(rows, addr, exp.len() as u64)?;
        if !reg.permissions.contains('x') {
            return Err(format!("{} (0x{:x}) is not executable", name, rva));
        }
        if read_checked(rows, addr, exp.len())? != exp {
            return Err(format!("{} (0x{:x}) bytes mismatch", name, rva));
        }
        Ok(())
    }

    pub fn install_live(st: &mut SkillHooksState, cfg: CustomSkillConfig) -> Result<(), String> {
        let next_gen = st.generation.wrapping_add(1).max(1);
        let bank = cfg.to_bank(next_gen);
        let text_entries = cfg.collect_text_entries();

        // Already installed and all installed match sites intact -> wait-free hot update!
        if st.installed {
            let rep = inspect_sites_intact(st);
            let all_match_intact = rep.has_skill_intact
                && (!st.shot_hook_installed || rep.shot_intact)
                && (!st.blitz_hooks_installed || rep.blitz_all_intact);
            if all_match_intact {
                if cfg.enable_text_overrides {
                    register_namespace_and_ensure_hooked(
                        TEXT_NAMESPACE_CUSTOM_SKILLS,
                        &text_entries,
                    )?;
                } else {
                    let _ = update_namespace_if_installed(TEXT_NAMESPACE_CUSTOM_SKILLS, &[]);
                }
                publish_bank_live(st, &bank, next_gen);
                st.text_hook_requested = cfg.enable_text_overrides;
                st.config = cfg;
                st.last_error.clear();
                return Ok(());
            }
        }

        let maps_txt = std::fs::read_to_string("/proc/self/maps")
            .map_err(|e| format!("Failed reading /proc/self/maps: {}", e))?;
        let rows = parse_proc_maps(&maps_txt);
        let base = find_libue4_base(&rows)
            .ok_or_else(|| "libUE4.so not mapped in /proc/self/maps".to_string())?;

        // 1. Validate GNU Build-ID and ALL target hook sites + helper bytes before touching memory
        unsafe {
            let note = read_checked(&rows, base + LIBUE4_BUILD_NOTE_RVA, 32)?;
            verify_build_note_bytes(&note)?;

            verify_live_site(
                &rows,
                base,
                "MatchPlayerParam::HasSkill",
                MATCH_PLAYER_PARAM_HAS_SKILL_RVA,
                MATCH_PLAYER_PARAM_HAS_SKILL_EXPECTED_HEX,
                Some(MATCH_PLAYER_PARAM_HAS_SKILL_ORIG_WORD),
            )?;

            if cfg.enable_shot_hook || cfg.enable_blitz_hooks {
                verify_live_site(
                    &rows,
                    base,
                    "MatchPlayer::HasSkill",
                    MATCH_PLAYER_HAS_SKILL_RVA,
                    MATCH_PLAYER_HAS_SKILL_EXPECTED_HEX,
                    None,
                )?;
            }

            if cfg.enable_shot_hook {
                verify_live_site(
                    &rows,
                    base,
                    "ComputeShotPower_FinalClamp",
                    COMPUTE_SHOT_POWER_FINAL_CLAMP_RVA,
                    COMPUTE_SHOT_POWER_EXPECTED_HEX,
                    Some(COMPUTE_SHOT_POWER_ORIG_WORD),
                )?;
                verify_live_site(
                    &rows,
                    base,
                    "GetMatchCtxHelper",
                    GET_MATCH_CTX_HELPER_RVA,
                    GET_MATCH_CTX_HELPER_EXPECTED_HEX,
                    None,
                )?;
                verify_live_site(
                    &rows,
                    base,
                    "GetMatchModeHelper",
                    GET_MATCH_MODE_HELPER_RVA,
                    GET_MATCH_MODE_HELPER_EXPECTED_HEX,
                    None,
                )?;
            }

            if cfg.enable_blitz_hooks {
                for spec in &BLITZ_HOOK_SITES {
                    verify_live_site(
                        &rows,
                        base,
                        spec.name,
                        spec.rva,
                        spec.expected_hex,
                        Some(spec.orig_word),
                    )?;
                }
            }
        }

        let page_size = get_page_size();

        // 2. Allocate RW SkillControlPage and populate initial slot 0
        let ctrl_ptr = unsafe {
            mmap(
                std::ptr::null_mut(),
                page_size,
                PROT_READ | PROT_WRITE,
                MAP_PRIVATE | MAP_ANONYMOUS,
                -1,
                0,
            )
        };
        if ctrl_ptr.is_null() || (ctrl_ptr as usize) == MAP_FAILED {
            return Err("Unable to allocate CustomSkillBank control page".to_string());
        }
        let ctrl_va = ctrl_ptr as u64;
        unsafe {
            let ctrl = &mut *(ctrl_va as *mut SkillControlPage);
            std::ptr::write(&mut ctrl.slot0, bank);
            std::ptr::write(&mut ctrl.slot1, CustomSkillBank::default());
            let active_ptr = &*(ctrl_va as *const AtomicU64);
            active_ptr.store((&ctrl.slot0 as *const CustomSkillBank) as u64, Ordering::Release);
            ctrl.generation = next_gen;
        }

        // 3. Build & allocate RX trampoline page within +/-128 MiB of ALL match hook sites
        let bundle = match build_skill_trampoline_bundle(base, ctrl_va) {
            Ok(b) if b.bytes.len() <= page_size => b,
            Ok(_) => {
                unsafe { munmap(ctrl_ptr, page_size); }
                return Err("Custom skill trampoline bundle exceeds one page".to_string());
            }
            Err(e) => {
                unsafe { munmap(ctrl_ptr, page_size); }
                return Err(e);
            }
        };

        let blitz_offsets = bundle.blitz_entry_offsets();
        let mut near_targets = vec![(
            MATCH_PLAYER_PARAM_HAS_SKILL_RVA,
            bundle.has_skill_entry_off as u64,
        )];
        if cfg.enable_shot_hook {
            near_targets.push((
                COMPUTE_SHOT_POWER_FINAL_CLAMP_RVA,
                bundle.shot_power_entry_off as u64,
            ));
        }
        if cfg.enable_blitz_hooks {
            for (spec, &entry_off) in BLITZ_HOOK_SITES.iter().zip(blitz_offsets.iter()) {
                near_targets.push((spec.rva, entry_off as u64));
            }
        }

        let page_va = match allocate_near_rx_page(&rows, base, &near_targets, page_size) {
            Ok(p) => p,
            Err(e) => {
                unsafe { munmap(ctrl_ptr, page_size); }
                return Err(e);
            }
        };

        unsafe {
            std::ptr::copy_nonoverlapping(bundle.bytes.as_ptr(), page_va as *mut u8, bundle.bytes.len());
            if mprotect(page_va as *mut c_void, page_size, PROT_READ | PROT_EXEC) != 0 {
                munmap(page_va as *mut c_void, page_size);
                munmap(ctrl_ptr, page_size);
                return Err("mprotect RX refused for custom skills trampoline".to_string());
            }
            flush_icache_range(page_va as usize, page_va as usize + bundle.bytes.len());
        }

        // 4. Register unified GetLocalizedText overrides BEFORE patching match hooks
        if cfg.enable_text_overrides {
            if let Err(e) =
                register_namespace_and_ensure_hooked(TEXT_NAMESPACE_CUSTOM_SKILLS, &text_entries)
            {
                unsafe {
                    munmap(page_va as *mut c_void, page_size);
                    munmap(ctrl_ptr, page_size);
                }
                return Err(e);
            }
        }

        // 5. Patch ALL hook sites atomically with full reverse rollback on any failure
        let has_skill_target = page_va + bundle.has_skill_entry_off as u64;
        let shot_power_target = page_va + bundle.shot_power_entry_off as u64;
        let mut blitz_targets = [0u64; BLITZ_HOOK_SITE_COUNT];
        for (i, &entry_off) in blitz_offsets.iter().enumerate() {
            blitz_targets[i] = page_va + entry_off as u64;
        }

        let mut patch_specs: Vec<(&str, u64, u32, u64)> = vec![(
            "MatchPlayerParam::HasSkill",
            MATCH_PLAYER_PARAM_HAS_SKILL_RVA,
            MATCH_PLAYER_PARAM_HAS_SKILL_ORIG_WORD,
            has_skill_target,
        )];
        if cfg.enable_shot_hook {
            patch_specs.push((
                "ComputeShotPower_FinalClamp",
                COMPUTE_SHOT_POWER_FINAL_CLAMP_RVA,
                COMPUTE_SHOT_POWER_ORIG_WORD,
                shot_power_target,
            ));
        }
        if cfg.enable_blitz_hooks {
            for (spec, &target_va) in BLITZ_HOOK_SITES.iter().zip(blitz_targets.iter()) {
                patch_specs.push((spec.name, spec.rva, spec.orig_word, target_va));
            }
        }

        let mut prots: Vec<(u64, i32)> = Vec::new();
        for &(_, rva, _, _) in &patch_specs {
            let addr = base + rva;
            let code_page = addr - (addr % page_size as u64);
            if !prots.iter().any(|&(p, _)| p == code_page) {
                let reg = match region_for(&rows, addr, 4) {
                    Ok(r) => r,
                    Err(e) => {
                        let _ = update_namespace_if_installed(TEXT_NAMESPACE_CUSTOM_SKILLS, &[]);
                        unsafe {
                            munmap(page_va as *mut c_void, page_size);
                            munmap(ctrl_ptr, page_size);
                        }
                        return Err(e);
                    }
                };
                let mut old = PROT_READ | PROT_EXEC;
                if reg.permissions.contains('w') {
                    old |= PROT_WRITE;
                }
                prots.push((code_page, old));
            }
        }

        let mut changed: Vec<(u64, u32)> = Vec::new();
        let mut err_msg: Option<String> = None;

        for &(code_page, old) in &prots {
            if unsafe { mprotect(code_page as *mut c_void, page_size, old | PROT_WRITE) } != 0 {
                err_msg = Some(format!("mprotect RWX refused on code page 0x{:x}", code_page));
                break;
            }
        }

        if err_msg.is_none() {
            for &(name, rva, orig_word, target_va) in &patch_specs {
                let addr = base + rva;
                let branch = match encode_branch(addr, target_va) {
                    Ok(w) => w,
                    Err(e) => {
                        err_msg = Some(format!("{} branch encode failed: {}", name, e));
                        break;
                    }
                };
                unsafe {
                    let slot = &*(addr as *const AtomicU32);
                    if slot.load(Ordering::Acquire) != orig_word {
                        err_msg = Some(format!("{} changed concurrently before patch", name));
                        break;
                    }
                    slot.store(branch, Ordering::Release);
                    changed.push((addr, orig_word));
                    flush_icache_range(addr as usize, addr as usize + 4);
                    if slot.load(Ordering::Acquire) != branch {
                        err_msg = Some(format!("{} post-write verify failed", name));
                        break;
                    }
                }
            }
        }

        if let Some(err) = err_msg {
            let _ = update_namespace_if_installed(TEXT_NAMESPACE_CUSTOM_SKILLS, &[]);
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
                    munmap(ctrl_ptr, page_size);
                }
            } else {
                st.resident_pages.push((page_va, page_size));
                st.resident_pages.push((ctrl_va, page_size));
            }
            return Err(err);
        }

        let mut restore_failed = false;
        for &(code_page, old) in &prots {
            if unsafe { mprotect(code_page as *mut c_void, page_size, old) } != 0 {
                restore_failed = true;
            }
        }
        st.resident_pages.push((page_va, page_size));
        st.resident_pages.push((ctrl_va, page_size));
        if restore_failed {
            return Err("Could not restore RX page protection after skill hook install".to_string());
        }

        st.installed = true;
        st.build_id_verified = true;
        st.shot_hook_installed = cfg.enable_shot_hook;
        st.blitz_hooks_installed = cfg.enable_blitz_hooks;
        st.text_hook_requested = cfg.enable_text_overrides;
        st.libue4_base = base;
        st.trampoline_page = page_va;
        st.has_skill_entry_va = has_skill_target;
        st.shot_power_entry_va = if cfg.enable_shot_hook {
            shot_power_target
        } else {
            0
        };
        st.blitz_entry_vas = if cfg.enable_blitz_hooks {
            blitz_targets
        } else {
            [0; BLITZ_HOOK_SITE_COUNT]
        };
        st.ctrl_page_va = ctrl_va;
        st.active_slot = 0;
        st.generation = next_gen;
        st.config = cfg;
        st.last_error.clear();
        Ok(())
    }
}

fn status_json_from_state(st: &SkillHooksState, ok: bool) -> String {
    #[cfg(target_os = "android")]
    let (has_skill_intact, shot_intact, blitz_intact_count, blitz_hooks_intact) = {
        let rep = android_live::inspect_sites_intact(st);
        (
            rep.has_skill_intact,
            rep.shot_intact,
            rep.blitz_intact_count,
            rep.blitz_all_intact,
        )
    };
    #[cfg(not(target_os = "android"))]
    let (has_skill_intact, shot_intact, blitz_intact_count, blitz_hooks_intact) =
        (false, false, 0usize, false);

    let text_status = get_text_status();
    let hooks_intact = has_skill_intact
        && (!st.shot_hook_installed || shot_intact)
        && (!st.blitz_hooks_installed || blitz_hooks_intact)
        && (!st.text_hook_requested || text_status.intact);

    let sites_installed: u64 = if st.installed {
        1u64 + if st.shot_hook_installed { 1 } else { 0 }
            + if st.blitz_hooks_installed {
                BLITZ_HOOK_SITE_COUNT as u64
            } else {
                0
            }
            + if st.text_hook_requested && text_status.installed {
                1
            } else {
                0
            }
    } else {
        0
    };

    let rules_json: Vec<JsonValue> = st
        .config
        .rules
        .iter()
        .map(|r| {
            JsonValue::Object(vec![
                ("key".into(), JsonValue::Str(r.key.clone())),
                ("name".into(), JsonValue::Str(r.display_name.clone())),
                (
                    "card_id".into(),
                    r.card_id
                        .map(|v| JsonValue::Uint(v as u64))
                        .unwrap_or(JsonValue::Null),
                ),
                (
                    "param_id".into(),
                    r.param_id
                        .map(|v| JsonValue::Uint(v as u64))
                        .unwrap_or(JsonValue::Null),
                ),
                (
                    "sentinel_match_id".into(),
                    JsonValue::Uint(r.rule.sentinel_match_id as u64),
                ),
                (
                    "suppress_self".into(),
                    JsonValue::Bool(r.rule.suppress_self != 0),
                ),
                (
                    "expand_count".into(),
                    JsonValue::Uint(r.expand_match_ids.len() as u64),
                ),
                (
                    "name_text_id".into(),
                    r.name_text_id
                        .map(|v| JsonValue::Str(format!("0x{:08x}", v)))
                        .unwrap_or(JsonValue::Null),
                ),
                (
                    "desc_text_id".into(),
                    r.desc_text_id
                        .map(|v| JsonValue::Str(format!("0x{:08x}", v)))
                        .unwrap_or(JsonValue::Null),
                ),
            ])
        })
        .collect();

    JsonValue::Object(vec![
        ("ok".into(), JsonValue::Bool(ok)),
        ("installed".into(), JsonValue::Bool(st.installed)),
        ("sites_installed".into(), JsonValue::Uint(sites_installed)),
        ("hooks_intact".into(), JsonValue::Bool(hooks_intact)),
        (
            "has_skill_hook_intact".into(),
            JsonValue::Bool(has_skill_intact),
        ),
        ("shot_hook_installed".into(), JsonValue::Bool(st.shot_hook_installed)),
        ("shot_hook_intact".into(), JsonValue::Bool(shot_intact)),
        (
            "blitz_hooks_installed".into(),
            JsonValue::Bool(st.blitz_hooks_installed),
        ),
        ("blitz_hooks_intact".into(), JsonValue::Bool(blitz_hooks_intact)),
        (
            "blitz_sites_intact_count".into(),
            JsonValue::Uint(blitz_intact_count as u64),
        ),
        ("text_hook_installed".into(), JsonValue::Bool(text_status.installed)),
        ("text_hook_intact".into(), JsonValue::Bool(text_status.intact)),
        (
            "text_override_count".into(),
            JsonValue::Uint(st.config.collect_text_entries().len() as u64),
        ),
        (
            "unified_text_total_entries".into(),
            JsonValue::Uint(text_status.total_entries as u64),
        ),
        ("build_id_verified".into(), JsonValue::Bool(st.build_id_verified)),
        (
            "expected_build_id".into(),
            JsonValue::Str(LIBUE4_EXPECTED_BUILD_ID_HEX.to_string()),
        ),
        ("enabled".into(), JsonValue::Bool(st.config.enabled)),
        ("rule_count".into(), JsonValue::Uint(st.config.rules.len() as u64)),
        (
            "shot_power_mult".into(),
            JsonValue::Float(f32_to_json_f64(clamp_shot_power_mult(st.config.shot_power_mult))),
        ),
        (
            "shot_power_sentinel".into(),
            JsonValue::Uint(st.config.shot_power_sentinel as u64),
        ),
        ("blitz_enabled".into(), JsonValue::Bool(st.config.blitz_enabled)),
        (
            "blitz_trigger_gauge".into(),
            JsonValue::Float(f32_to_json_f64(clamp_blitz_trigger_gauge(
                st.config.blitz_trigger_gauge,
            ))),
        ),
        (
            "blitz_range_bonus".into(),
            JsonValue::Float(f32_to_json_f64(clamp_blitz_range_bonus(
                st.config.blitz_range_bonus,
            ))),
        ),
        (
            "blitz_topspin_mult".into(),
            JsonValue::Float(f32_to_json_f64(clamp_blitz_topspin_mult(
                st.config.blitz_topspin_mult,
            ))),
        ),
        (
            "blitz_sidespin_mult".into(),
            JsonValue::Float(f32_to_json_f64(clamp_blitz_sidespin_mult(
                st.config.blitz_sidespin_mult,
            ))),
        ),
        (
            "blitz_spin_clamp".into(),
            JsonValue::Float(f32_to_json_f64(clamp_blitz_spin_clamp(
                st.config.blitz_spin_clamp,
            ))),
        ),
        (
            "blitz_elev_mult".into(),
            JsonValue::Float(f32_to_json_f64(clamp_blitz_elev_mult(
                st.config.blitz_elev_mult,
            ))),
        ),
        (
            "shot_dispersion_mult".into(),
            JsonValue::Float(f32_to_json_f64(clamp_shot_dispersion_mult(
                st.config.shot_dispersion_mult,
            ))),
        ),
        ("generation".into(), JsonValue::Uint(st.generation as u64)),
        ("libue4_base".into(), JsonValue::Str(format!("0x{:x}", st.libue4_base))),
        (
            "trampoline_page".into(),
            JsonValue::Str(format!("0x{:x}", st.trampoline_page)),
        ),
        ("control_page".into(), JsonValue::Str(format!("0x{:x}", st.ctrl_page_va))),
        ("rules".into(), JsonValue::Array(rules_json)),
        ("last_error".into(), JsonValue::Str(st.last_error.clone())),
    ])
    .to_json_string()
}

/// Install Custom Hybrid Skills & 7-Site Super Blitz Curler hooks (`10` sites total).
pub fn install_custom_skills_json(config_json: &str) -> String {
    let cfg = match parse_custom_skills_config_json(config_json) {
        Ok(c) => c,
        Err(e) => {
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("error".into(), JsonValue::Str(e)),
            ])
            .to_json_string();
        }
    };

    let mut st = match skill_state().lock() {
        Ok(g) => g,
        Err(_) => {
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("error".into(), JsonValue::Str("skill_hooks state lock poisoned".into())),
            ])
            .to_json_string();
        }
    };

    #[cfg(target_os = "android")]
    {
        match android_live::install_live(&mut st, cfg) {
            Ok(()) => status_json_from_state(&st, true),
            Err(e) => {
                st.last_error = e.clone();
                JsonValue::Object(vec![
                    ("ok".into(), JsonValue::Bool(false)),
                    ("installed".into(), JsonValue::Bool(st.installed)),
                    ("error".into(), JsonValue::Str(e)),
                ])
                .to_json_string()
            }
        }
    }

    #[cfg(not(target_os = "android"))]
    {
        let text_entries = cfg.collect_text_entries();
        let _ = register_namespace_and_ensure_hooked(TEXT_NAMESPACE_CUSTOM_SKILLS, &text_entries);
        st.generation = st.generation.wrapping_add(1).max(1);
        st.text_hook_requested = cfg.enable_text_overrides;
        st.config = cfg;
        st.last_error =
            "Host build: live /proc/self/maps libUE4.so patching requires Android arm64-v8a"
                .to_string();
        JsonValue::Object(vec![
            ("ok".into(), JsonValue::Bool(false)),
            ("installed".into(), JsonValue::Bool(false)),
            ("sites_installed".into(), JsonValue::Uint(0)),
            ("host_only".into(), JsonValue::Bool(true)),
            ("enabled".into(), JsonValue::Bool(st.config.enabled)),
            ("rule_count".into(), JsonValue::Uint(st.config.rules.len() as u64)),
            (
                "shot_power_mult".into(),
                JsonValue::Float(f32_to_json_f64(clamp_shot_power_mult(st.config.shot_power_mult))),
            ),
            ("blitz_enabled".into(), JsonValue::Bool(st.config.blitz_enabled)),
            (
                "blitz_trigger_gauge".into(),
                JsonValue::Float(f32_to_json_f64(clamp_blitz_trigger_gauge(
                    st.config.blitz_trigger_gauge,
                ))),
            ),
            (
                "blitz_range_bonus".into(),
                JsonValue::Float(f32_to_json_f64(clamp_blitz_range_bonus(
                    st.config.blitz_range_bonus,
                ))),
            ),
            (
                "blitz_topspin_mult".into(),
                JsonValue::Float(f32_to_json_f64(clamp_blitz_topspin_mult(
                    st.config.blitz_topspin_mult,
                ))),
            ),
            (
                "blitz_sidespin_mult".into(),
                JsonValue::Float(f32_to_json_f64(clamp_blitz_sidespin_mult(
                    st.config.blitz_sidespin_mult,
                ))),
            ),
            (
                "blitz_spin_clamp".into(),
                JsonValue::Float(f32_to_json_f64(clamp_blitz_spin_clamp(
                    st.config.blitz_spin_clamp,
                ))),
            ),
            (
                "blitz_elev_mult".into(),
                JsonValue::Float(f32_to_json_f64(clamp_blitz_elev_mult(
                    st.config.blitz_elev_mult,
                ))),
            ),
            (
                "shot_dispersion_mult".into(),
                JsonValue::Float(f32_to_json_f64(clamp_shot_dispersion_mult(
                    st.config.shot_dispersion_mult,
                ))),
            ),
            (
                "text_override_count".into(),
                JsonValue::Uint(text_entries.len() as u64),
            ),
            (
                "expected_build_id".into(),
                JsonValue::Str(LIBUE4_EXPECTED_BUILD_ID_HEX.to_string()),
            ),
            ("error".into(), JsonValue::Str(st.last_error.clone())),
        ])
        .to_json_string()
    }
}

/// Wait-free hot-update of Custom Skill rules, `shot_power_mult`, enabled toggle, and text overrides.
pub fn update_custom_skills_json(config_json: &str) -> String {
    let cfg = match parse_custom_skills_config_json(config_json) {
        Ok(c) => c,
        Err(e) => {
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("error".into(), JsonValue::Str(e)),
            ])
            .to_json_string();
        }
    };

    let mut st = match skill_state().lock() {
        Ok(g) => g,
        Err(_) => {
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("error".into(), JsonValue::Str("skill_hooks state lock poisoned".into())),
            ])
            .to_json_string();
        }
    };

    let next_gen = st.generation.wrapping_add(1).max(1);
    let bank = cfg.to_bank(next_gen);
    let text_entries = cfg.collect_text_entries();

    #[cfg(target_os = "android")]
    {
        if !st.installed {
            st.config = cfg;
            st.generation = next_gen;
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("installed".into(), JsonValue::Bool(false)),
                (
                    "error".into(),
                    JsonValue::Str("Custom skills hooks not installed yet".into()),
                ),
            ])
            .to_json_string();
        }
        if let Err(e) = update_namespace_if_installed(TEXT_NAMESPACE_CUSTOM_SKILLS, &text_entries) {
            st.last_error = e.clone();
            return JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(false)),
                ("installed".into(), JsonValue::Bool(true)),
                ("error".into(), JsonValue::Str(e)),
            ])
            .to_json_string();
        }
        android_live::publish_bank_live(&mut st, &bank, next_gen);
        st.text_hook_requested = cfg.enable_text_overrides;
        st.config = cfg;
        st.last_error.clear();
        status_json_from_state(&st, true)
    }

    #[cfg(not(target_os = "android"))]
    {
        let _ = bank;
        let _ = update_namespace_if_installed(TEXT_NAMESPACE_CUSTOM_SKILLS, &text_entries);
        st.generation = next_gen;
        st.text_hook_requested = cfg.enable_text_overrides;
        st.config = cfg;
        status_json_from_state(&st, true)
    }
}

/// Return current Custom Hybrid Skills hook status & active configuration as JSON.
pub fn get_custom_skills_status_json() -> String {
    match skill_state().lock() {
        Ok(st) => status_json_from_state(&st, true),
        Err(_) => JsonValue::Object(vec![
            ("ok".into(), JsonValue::Bool(false)),
            ("error".into(), JsonValue::Str("skill_hooks state lock poisoned".into())),
        ])
        .to_json_string(),
    }
}
