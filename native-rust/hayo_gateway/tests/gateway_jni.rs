use std::ffi::{c_char, c_void, CStr, CString};
use std::path::PathBuf;

use hayo_gateway::*;
use hayo_native::jni_bridge::{
    JArray, JBoolean, JByte, JByteArray, JNIEnv, JSize, JString, JniNativeTable,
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

fn modified_assets_dir() -> PathBuf {
    if let Ok(v) = std::env::var("HAYO_ASSETS_DIR") {
        if !v.trim().is_empty() {
            return PathBuf::from(v);
        }
    }
    work_dir().join("modified_assets")
}

struct MockStr(CString);
struct MockBytes(Vec<u8>);

unsafe extern "system" fn mock_new_string_utf(_env: *mut JNIEnv, ptr: *const c_char) -> JString {
    let s = CStr::from_ptr(ptr).to_owned();
    Box::into_raw(Box::new(MockStr(s))) as JString
}

unsafe extern "system" fn mock_get_string_utf_chars(
    _env: *mut JNIEnv,
    jstr: JString,
    _is_copy: *mut JBoolean,
) -> *const c_char {
    let m = &*(jstr as *const MockStr);
    m.0.as_ptr()
}

unsafe extern "system" fn mock_release_string_utf_chars(
    _env: *mut JNIEnv,
    _jstr: JString,
    _chars: *const c_char,
) {
}

unsafe extern "system" fn mock_get_array_length(_env: *mut JNIEnv, arr: JArray) -> JSize {
    let m = &*(arr as *const MockBytes);
    m.0.len() as JSize
}

unsafe extern "system" fn mock_new_byte_array(_env: *mut JNIEnv, len: JSize) -> JByteArray {
    Box::into_raw(Box::new(MockBytes(vec![0u8; len as usize]))) as JByteArray
}

unsafe extern "system" fn mock_get_byte_array_region(
    _env: *mut JNIEnv,
    arr: JByteArray,
    start: JSize,
    len: JSize,
    buf: *mut JByte,
) {
    let m = &*(arr as *const MockBytes);
    std::ptr::copy_nonoverlapping(
        m.0[start as usize..].as_ptr(),
        buf as *mut u8,
        len as usize,
    );
}

unsafe extern "system" fn mock_set_byte_array_region(
    _env: *mut JNIEnv,
    arr: JByteArray,
    start: JSize,
    len: JSize,
    buf: *const JByte,
) {
    let m = &mut *(arr as *mut MockBytes);
    std::ptr::copy_nonoverlapping(
        buf as *const u8,
        m.0[start as usize..].as_mut_ptr(),
        len as usize,
    );
}

fn make_mock_table() -> JniNativeTable {
    let mut slots = [std::ptr::null::<c_void>(); 233];
    slots[167] = mock_new_string_utf as *const c_void;
    slots[169] = mock_get_string_utf_chars as *const c_void;
    slots[170] = mock_release_string_utf_chars as *const c_void;
    slots[171] = mock_get_array_length as *const c_void;
    slots[176] = mock_new_byte_array as *const c_void;
    slots[200] = mock_get_byte_array_region as *const c_void;
    slots[208] = mock_set_byte_array_region as *const c_void;
    JniNativeTable { slots }
}

unsafe fn mk_jstr(s: &str) -> JString {
    Box::into_raw(Box::new(MockStr(CString::new(s).unwrap()))) as JString
}

unsafe fn take_jstr(j: JString) -> String {
    assert!(!j.is_null());
    let b = Box::from_raw(j as *mut MockStr);
    b.0.to_string_lossy().into_owned()
}

unsafe fn take_jbytes(j: JByteArray) -> Vec<u8> {
    assert!(!j.is_null());
    let b = Box::from_raw(j as *mut MockBytes);
    b.0
}

#[test]
fn test_gateway_jni_tier1_and_tier2a_exports() {
    let tbl = make_mock_table();
    let mut env_ptr: JNIEnv = &tbl as *const JniNativeTable;
    let env: *mut JNIEnv = &mut env_ptr as *mut JNIEnv;
    let cls = std::ptr::null_mut();

    unsafe {
        // 1. nativeVersion
        let ver = take_jstr(Java_org_efootballrevival_runtimeprobe_HayoNative_nativeVersion(env, cls));
        assert!(ver.starts_with("hayo_gateway/0.3.0"), "unexpected ver: {}", ver);

        // 2. Tier 1 hook status
        let hst = take_jstr(Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetHookStatus(env, cls));
        assert!(hst.contains("\"ok\":true"));

        // 3. Tier 2A pes_msg encode -> decode roundtrip (both gzip=true and gzip=false)
        let sample = r#"{"cmd":"CMD_LOGIN","uid":56322,"ok":true,"arr":[1,2,3]}"#;
        for use_gzip in [1u8, 0u8] {
            let j_in = mk_jstr(sample);
            let encoded = Java_org_efootballrevival_runtimeprobe_HayoNative_nativeEncodePesMsg(
                env, cls, j_in, use_gzip,
            );
            assert!(!encoded.is_null());
            let decoded = Java_org_efootballrevival_runtimeprobe_HayoNative_nativeDecodePesMsg(
                env, cls, encoded,
            );
            assert!(!decoded.is_null());
            assert_eq!(take_jstr(decoded), sample);
            let _ = take_jstr(j_in);
            let _ = take_jbytes(encoded);
        }

        // Error propagation via nativeGetLastError
        let bad_bytes = Box::into_raw(Box::new(MockBytes(vec![1, 2, 3]))) as JByteArray;
        let bad_res = Java_org_efootballrevival_runtimeprobe_HayoNative_nativeDecodePesMsg(
            env, cls, bad_bytes,
        );
        assert!(bad_res.is_null());
        let err = take_jstr(Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetLastError(env, cls));
        assert!(err.contains("too short"), "unexpected err: {}", err);
        let _ = take_jbytes(bad_bytes);

        // 4. Tier 2A portrait extraction on real encrypted pc9267 container
        let assets_dir = modified_assets_dir();
        let utoc = assets_dir.join("pc9267_mobile_and.utoc");
        let ucas = assets_dir.join("pc9267_mobile_and.ucas");
        if utoc.is_file() && ucas.is_file() {
            let utoc_s = utoc.to_string_lossy();
            let ucas_s = ucas.to_string_lossy();
            let j_u = mk_jstr(&utoc_s);
            let j_c = mk_jstr(&ucas_s);
            let j_id = mk_jstr("176104");
            let png_arr = Java_org_efootballrevival_runtimeprobe_HayoNative_nativeExtractPortraitPng(
                env, cls, j_u, j_c, j_id,
            );
            assert!(!png_arr.is_null());
            let png = take_jbytes(png_arr);
            assert_eq!(&png[..8], b"\x89PNG\r\n\x1a\n");
            let w = u32::from_be_bytes([png[16], png[17], png[18], png[19]]);
            let h = u32::from_be_bytes([png[20], png[21], png[22], png[23]]);
            assert_eq!((w, h), (128, 128));
            let _ = take_jstr(j_u);
            let _ = take_jstr(j_c);
            let _ = take_jstr(j_id);
        } else {
            eprintln!(
                "Skipping Tier 2A portrait JNI extraction check: {} / {} not present (set HAYO_WORK_DIR)",
                utoc.display(),
                ucas.display()
            );
        }

        // 5. Tier 2A fps120 JNI exports (host mode)
        let inst = take_jstr(Java_org_efootballrevival_runtimeprobe_HayoNative_nativeInstallFps120Hooks(env, cls, 120));
        assert!(inst.contains("\"host_only\":true"));
        let set90 = take_jstr(Java_org_efootballrevival_runtimeprobe_HayoNative_nativeSetTargetFps(env, cls, 90));
        assert!(set90.contains("\"target_fps\":90") && set90.contains("\"target_enum\":4"));
        let st = take_jstr(Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetFps120Status(env, cls));
        assert!(st.contains("\"ok\":true") && st.contains("\"target_fps\":90") && st.contains("9068c18632a8023ad3e9c6faf3fe92d9"));

        // 6. Custom Hybrid Skills + Super Blitz Curler JNI exports (host mode: install, hot-update, status)
        let cs_inst = take_jstr(
            Java_org_efootballrevival_runtimeprobe_HayoNative_nativeInstallCustomSkills(
                env,
                cls,
                std::ptr::null_mut(),
            ),
        );
        assert!(
            cs_inst.contains("\"host_only\":true")
                && cs_inst.contains("\"rule_count\":5")
                && cs_inst.contains("\"text_override_count\":10")
                && cs_inst.contains("\"shot_power_mult\":1.05")
                && cs_inst.contains("\"blitz_enabled\":true")
                && cs_inst.contains("\"blitz_trigger_gauge\":0.2")
                && cs_inst.contains("\"blitz_range_bonus\":12")
                && cs_inst.contains("\"blitz_topspin_mult\":2.5")
                && cs_inst.contains("\"blitz_sidespin_mult\":1.45")
                && cs_inst.contains("\"blitz_spin_clamp\":13.5")
                && cs_inst.contains("\"blitz_elev_mult\":1.15")
                && cs_inst.contains("\"shot_dispersion_mult\":0.3")
                && cs_inst.contains("\"sites_installed\":0"),
            "unexpected cs_inst: {}",
            cs_inst
        );

        let upd_cfg = mk_jstr(
            r#"{"enabled":true,"shot_power_mult":1.08,"blitz_enabled":true,"blitz_trigger_gauge":0.20,"blitz_range_bonus":14.0,"blitz_topspin_mult":2.85,"blitz_sidespin_mult":1.65,"blitz_spin_clamp":15.0,"blitz_elev_mult":1.10,"shot_dispersion_mult":0.25,"disabled_skills":["iron_keeper"]}"#,
        );
        let cs_upd = take_jstr(
            Java_org_efootballrevival_runtimeprobe_HayoNative_nativeUpdateCustomSkills(
                env, cls, upd_cfg,
            ),
        );
        let _ = take_jstr(upd_cfg);
        assert!(
            cs_upd.contains("\"ok\":true")
                && cs_upd.contains("\"rule_count\":4")
                && cs_upd.contains("\"shot_power_mult\":1.08")
                && cs_upd.contains("\"blitz_enabled\":true")
                && cs_upd.contains("\"blitz_range_bonus\":14")
                && cs_upd.contains("\"blitz_topspin_mult\":2.85")
                && cs_upd.contains("\"blitz_sidespin_mult\":1.65")
                && cs_upd.contains("\"blitz_spin_clamp\":15")
                && cs_upd.contains("\"blitz_elev_mult\":1.1")
                && cs_upd.contains("\"shot_dispersion_mult\":0.25")
                && cs_upd.contains("\"sites_installed\":0")
                && cs_upd.contains("\"text_override_count\":8"),
            "unexpected cs_upd: {}",
            cs_upd
        );

        let cs_st = take_jstr(
            Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetCustomSkillsStatus(env, cls),
        );
        assert!(
            cs_st.contains("\"ok\":true")
                && cs_st.contains("omega_finisher")
                && cs_st.contains("\"blitz_enabled\":true")
                && cs_st.contains("\"blitz_trigger_gauge\":0.2")
                && cs_st.contains("\"blitz_range_bonus\":14")
                && cs_st.contains("\"blitz_topspin_mult\":2.85")
                && cs_st.contains("\"blitz_sidespin_mult\":1.65")
                && cs_st.contains("\"blitz_spin_clamp\":15")
                && cs_st.contains("\"blitz_elev_mult\":1.1")
                && cs_st.contains("\"shot_dispersion_mult\":0.25")
                && cs_st.contains("\"shot_power_mult\":1.08")
                && cs_st.contains("\"sites_installed\":0")
                && cs_st.contains("9068c18632a8023ad3e9c6faf3fe92d9"),
            "unexpected cs_st: {}",
            cs_st
        );
    }
}
