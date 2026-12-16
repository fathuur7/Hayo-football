//! Unified Tier 1 + Tier 2A Android `arm64-v8a` JNI library (`libhayo_gateway.so`)
//! for `org.efootballrevival.runtimeprobe.HayoNative`.
//!
//! Exports all 11 Tier 1 JNI symbols + 6 Tier 2A JNI symbols + 3 Custom Hybrid Skills
//! JNI symbols (20 total):
//! - Tier 1: `nativeVersion`, `nativeGetLastError`, `nativeExtractFace3D`,
//!   `nativeExtractFace3DJson`, `nativeInstallFaceHooks`, `nativeUpdateFaceOverrides`,
//!   `nativeGetHookStatus`, `nativeBenchmarkFace3D`, `nativeDecodeAppearance`,
//!   `nativePatchAppearance`, `nativeParseBootsCatalog`
//! - Tier 2A: `nativeDecodePesMsg`, `nativeEncodePesMsg`, `nativeExtractPortraitPng`,
//!   `nativeInstallFps120Hooks`, `nativeSetTargetFps`, `nativeGetFps120Status`
//! - Custom Hybrid Skills (v42): `nativeInstallCustomSkills`, `nativeUpdateCustomSkills`,
//!   `nativeGetCustomSkillsStatus`

use std::path::Path;

use hayo_assets::portraits::extract_portrait_png;
use hayo_crypto::pes_msg::{decode_message_json, encode_message_json};
use hayo_hooks::fps120_hooks::{
    get_fps120_status_json, install_fps120_hooks_json, set_target_fps_json,
};
use hayo_hooks::skill_hooks::{
    get_custom_skills_status_json, install_custom_skills_json, update_custom_skills_json,
};
use hayo_native::jni_bridge::{
    self, clear_last_error, jni_new_byte_array, jni_new_string_utf, jni_read_byte_array,
    jni_read_string, json_err, set_last_error, JBoolean, JByteArray, JClass, JInt, JLong, JNIEnv,
    JString,
};

pub const HAYO_GATEWAY_VERSION: &str =
    "hayo_gateway/0.3.0 (Tier1+Tier2A+CustomSkills5+SuperBlitz7-ARM64-Rust; F3D1+ETC2+FaceHook7+PlayerBin+Crypto+PesMsg+Portraits+CPK+Fps120Hook5+SkillHook10)";

// ===========================================================================
// Tier 1 JNI Exports (11 symbols, exact ABI parity with libhayo_native.so)
// ===========================================================================

#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeVersion(
    env: *mut JNIEnv,
    _clazz: JClass,
) -> JString {
    jni_new_string_utf(env, HAYO_GATEWAY_VERSION)
}

#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetLastError(
    env: *mut JNIEnv,
    clazz: JClass,
) -> JString {
    jni_bridge::Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetLastError(env, clazz)
}

#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeExtractFace3D(
    env: *mut JNIEnv,
    clazz: JClass,
    utoc_path: JString,
    ucas_path: JString,
    face_id: JInt,
    quality_mode: JInt,
) -> JByteArray {
    jni_bridge::Java_org_efootballrevival_runtimeprobe_HayoNative_nativeExtractFace3D(
        env,
        clazz,
        utoc_path,
        ucas_path,
        face_id,
        quality_mode,
    )
}

#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeExtractFace3DJson(
    env: *mut JNIEnv,
    clazz: JClass,
    utoc_path: JString,
    ucas_path: JString,
    face_key: JString,
    max_tex_dim: JInt,
    include_hair: JBoolean,
) -> JString {
    jni_bridge::Java_org_efootballrevival_runtimeprobe_HayoNative_nativeExtractFace3DJson(
        env,
        clazz,
        utoc_path,
        ucas_path,
        face_key,
        max_tex_dim,
        include_hair,
    )
}

#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeInstallFaceHooks(
    env: *mut JNIEnv,
    clazz: JClass,
    overrides_json: JString,
) -> JString {
    jni_bridge::Java_org_efootballrevival_runtimeprobe_HayoNative_nativeInstallFaceHooks(
        env,
        clazz,
        overrides_json,
    )
}

#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeUpdateFaceOverrides(
    env: *mut JNIEnv,
    clazz: JClass,
    overrides_json: JString,
) -> JString {
    jni_bridge::Java_org_efootballrevival_runtimeprobe_HayoNative_nativeUpdateFaceOverrides(
        env,
        clazz,
        overrides_json,
    )
}

#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetHookStatus(
    env: *mut JNIEnv,
    clazz: JClass,
) -> JString {
    jni_bridge::Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetHookStatus(env, clazz)
}

#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeBenchmarkFace3D(
    env: *mut JNIEnv,
    clazz: JClass,
    utoc_path: JString,
    ucas_path: JString,
    face_id: JInt,
) -> JString {
    jni_bridge::Java_org_efootballrevival_runtimeprobe_HayoNative_nativeBenchmarkFace3D(
        env, clazz, utoc_path, ucas_path, face_id,
    )
}

#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeDecodeAppearance(
    env: *mut JNIEnv,
    clazz: JClass,
    appearance_bin: JByteArray,
    cid: JLong,
) -> JString {
    jni_bridge::Java_org_efootballrevival_runtimeprobe_HayoNative_nativeDecodeAppearance(
        env,
        clazz,
        appearance_bin,
        cid,
    )
}

#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativePatchAppearance(
    env: *mut JNIEnv,
    clazz: JClass,
    appearance_bin: JByteArray,
    cid: JLong,
    fields_json: JString,
) -> JByteArray {
    jni_bridge::Java_org_efootballrevival_runtimeprobe_HayoNative_nativePatchAppearance(
        env,
        clazz,
        appearance_bin,
        cid,
        fields_json,
    )
}

#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeParseBootsCatalog(
    env: *mut JNIEnv,
    clazz: JClass,
    boots_bin: JByteArray,
) -> JString {
    jni_bridge::Java_org_efootballrevival_runtimeprobe_HayoNative_nativeParseBootsCatalog(
        env, clazz, boots_bin,
    )
}

// ===========================================================================
// Tier 2A JNI Exports (6 new symbols)
// ===========================================================================

/// `nativeDecodePesMsg(byte[] body) -> String` (JSON)
/// Returns `null` on failure (error text available via `nativeGetLastError()`).
#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeDecodePesMsg(
    env: *mut JNIEnv,
    _clazz: JClass,
    body: JByteArray,
) -> JString {
    clear_last_error();
    let res = std::panic::catch_unwind(|| -> Result<String, String> {
        let raw = jni_read_byte_array(env, body)?;
        decode_message_json(&raw)
    });
    match res {
        Ok(Ok(json)) => jni_new_string_utf(env, &json),
        Ok(Err(e)) => {
            set_last_error(e);
            std::ptr::null_mut()
        }
        Err(_) => {
            set_last_error("Panic inside nativeDecodePesMsg");
            std::ptr::null_mut()
        }
    }
}

/// `nativeEncodePesMsg(String json, boolean useGzip) -> byte[]`
/// Returns `null` on failure (error text available via `nativeGetLastError()`).
#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeEncodePesMsg(
    env: *mut JNIEnv,
    _clazz: JClass,
    json: JString,
    use_gzip: JBoolean,
) -> JByteArray {
    clear_last_error();
    let res = std::panic::catch_unwind(|| -> Result<Vec<u8>, String> {
        let js = jni_read_string(env, json)?;
        encode_message_json(&js, use_gzip != 0)
    });
    match res {
        Ok(Ok(bytes)) => jni_new_byte_array(env, &bytes),
        Ok(Err(e)) => {
            set_last_error(e);
            std::ptr::null_mut()
        }
        Err(_) => {
            set_last_error("Panic inside nativeEncodePesMsg");
            std::ptr::null_mut()
        }
    }
}

/// `nativeExtractPortraitPng(String utocPath, String ucasPath, String portraitId) -> byte[]`
/// Returns PNG bytes, or `null` on failure (details via `nativeGetLastError()`).
#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeExtractPortraitPng(
    env: *mut JNIEnv,
    _clazz: JClass,
    utoc_path: JString,
    ucas_path: JString,
    portrait_id: JString,
) -> JByteArray {
    clear_last_error();
    let res = std::panic::catch_unwind(|| -> Result<Vec<u8>, String> {
        let up = jni_read_string(env, utoc_path)?;
        let cp = jni_read_string(env, ucas_path)?;
        let pid = jni_read_string(env, portrait_id)?;
        if up.is_empty() || cp.is_empty() || pid.is_empty() {
            return Err("utocPath, ucasPath, and portraitId must be non-empty".to_string());
        }
        extract_portrait_png(Path::new(&up), Path::new(&cp), &pid)
    });
    match res {
        Ok(Ok(png)) => jni_new_byte_array(env, &png),
        Ok(Err(e)) => {
            set_last_error(e);
            std::ptr::null_mut()
        }
        Err(_) => {
            set_last_error("Panic inside nativeExtractPortraitPng");
            std::ptr::null_mut()
        }
    }
}

/// `nativeInstallFps120Hooks(int targetFps) -> String` (JSON status)
#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeInstallFps120Hooks(
    env: *mut JNIEnv,
    _clazz: JClass,
    target_fps: JInt,
) -> JString {
    let out = std::panic::catch_unwind(|| install_fps120_hooks_json(target_fps))
        .unwrap_or_else(|_| json_err("Panic inside nativeInstallFps120Hooks"));
    jni_new_string_utf(env, &out)
}

/// `nativeSetTargetFps(int targetFps) -> String` (JSON status)
#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeSetTargetFps(
    env: *mut JNIEnv,
    _clazz: JClass,
    target_fps: JInt,
) -> JString {
    let out = std::panic::catch_unwind(|| set_target_fps_json(target_fps))
        .unwrap_or_else(|_| json_err("Panic inside nativeSetTargetFps"));
    jni_new_string_utf(env, &out)
}

/// `nativeGetFps120Status() -> String` (JSON status)
#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetFps120Status(
    env: *mut JNIEnv,
    _clazz: JClass,
) -> JString {
    let out = std::panic::catch_unwind(get_fps120_status_json)
        .unwrap_or_else(|_| json_err("Panic inside nativeGetFps120Status"));
    jni_new_string_utf(env, &out)
}

// ===========================================================================
// Custom Hybrid Skills JNI Exports (3 new symbols -> 20 total)
// ===========================================================================

/// `nativeInstallCustomSkills(String configJson) -> String` (JSON status)
/// Passing `null` or `""` or `"{}"` installs all 5 built-in Custom Hybrid Skills with defaults.
#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeInstallCustomSkills(
    env: *mut JNIEnv,
    _clazz: JClass,
    config_json: JString,
) -> JString {
    let out = std::panic::catch_unwind(|| {
        let cfg_str = if config_json.is_null() {
            String::new()
        } else {
            match jni_read_string(env, config_json) {
                Ok(s) => s,
                Err(e) => return json_err(&e),
            }
        };
        install_custom_skills_json(&cfg_str)
    })
    .unwrap_or_else(|_| json_err("Panic inside nativeInstallCustomSkills"));
    jni_new_string_utf(env, &out)
}

/// `nativeUpdateCustomSkills(String configJson) -> String` (JSON status)
/// Wait-free hot-update of rules, `shot_power_mult`, enabled toggle, and text overrides.
#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeUpdateCustomSkills(
    env: *mut JNIEnv,
    _clazz: JClass,
    config_json: JString,
) -> JString {
    let out = std::panic::catch_unwind(|| {
        let cfg_str = if config_json.is_null() {
            String::new()
        } else {
            match jni_read_string(env, config_json) {
                Ok(s) => s,
                Err(e) => return json_err(&e),
            }
        };
        update_custom_skills_json(&cfg_str)
    })
    .unwrap_or_else(|_| json_err("Panic inside nativeUpdateCustomSkills"));
    jni_new_string_utf(env, &out)
}

/// `nativeGetCustomSkillsStatus() -> String` (JSON status)
#[no_mangle]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetCustomSkillsStatus(
    env: *mut JNIEnv,
    _clazz: JClass,
) -> JString {
    let out = std::panic::catch_unwind(get_custom_skills_status_json)
        .unwrap_or_else(|_| json_err("Panic inside nativeGetCustomSkillsStatus"));
    jni_new_string_utf(env, &out)
}
