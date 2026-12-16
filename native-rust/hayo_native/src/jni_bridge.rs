//! Raw zero-dependency JNI FFI exports for `org.efootballrevival.runtimeprobe.HayoNative`.
//!
//! All `JNINativeInterface` vtable slot indices are verified directly against
//! Android NDK 27.0.12077973 `sysroot/usr/include/jni.h` (233 total slots).

#![allow(non_snake_case)]

use std::ffi::{c_char, c_void, CStr, CString};
use std::path::Path;
use std::sync::{Mutex, OnceLock};

use crate::arm64_hook::{
    get_hook_status_json, install_face_hooks_json, update_face_overrides_json,
};
use crate::f3d1_extract::{
    benchmark_face_3d_json, extract_face_f3d1_bytes, extract_face_preview_3d_full,
};
use crate::json_mini::JsonValue;
use crate::player_bin::{
    decode_appearance_json, find_appearance_record, parse_boots_catalog_json,
    patch_appearance_record, upsert_appearance_table,
};
use crate::HAYO_NATIVE_VERSION;

pub type JBoolean = u8;
pub type JByte = i8;
pub type JInt = i32;
pub type JLong = i64;
pub type JSize = i32;
pub type JObject = *mut c_void;
pub type JClass = JObject;
pub type JString = JObject;
pub type JArray = JObject;
pub type JByteArray = JArray;

#[repr(C)]
pub struct JniNativeTable {
    pub slots: [*const c_void; 233],
}

pub type JNIEnv = *const JniNativeTable;

// Verified slot indices from NDK 27.0.12077973 jni.h
const SLOT_NEW_STRING_UTF: usize = 167; // 0x538
const SLOT_GET_STRING_UTF_CHARS: usize = 169; // 0x548
const SLOT_RELEASE_STRING_UTF_CHARS: usize = 170; // 0x550
const SLOT_GET_ARRAY_LENGTH: usize = 171; // 0x558
const SLOT_NEW_BYTE_ARRAY: usize = 176; // 0x580
const SLOT_GET_BYTE_ARRAY_REGION: usize = 200; // 0x640
const SLOT_SET_BYTE_ARRAY_REGION: usize = 208; // 0x680

type FnNewStringUTF = unsafe extern "system" fn(*mut JNIEnv, *const c_char) -> JString;
type FnGetStringUTFChars =
    unsafe extern "system" fn(*mut JNIEnv, JString, *mut JBoolean) -> *const c_char;
type FnReleaseStringUTFChars = unsafe extern "system" fn(*mut JNIEnv, JString, *const c_char);
type FnGetArrayLength = unsafe extern "system" fn(*mut JNIEnv, JArray) -> JSize;
type FnNewByteArray = unsafe extern "system" fn(*mut JNIEnv, JSize) -> JByteArray;
type FnGetByteArrayRegion =
    unsafe extern "system" fn(*mut JNIEnv, JByteArray, JSize, JSize, *mut JByte);
type FnSetByteArrayRegion =
    unsafe extern "system" fn(*mut JNIEnv, JByteArray, JSize, JSize, *const JByte);

fn last_error_slot() -> &'static Mutex<String> {
    static ERR: OnceLock<Mutex<String>> = OnceLock::new();
    ERR.get_or_init(|| Mutex::new(String::new()))
}

pub fn set_last_error(msg: impl Into<String>) {
    if let Ok(mut g) = last_error_slot().lock() {
        *g = msg.into();
    }
}

pub fn clear_last_error() {
    if let Ok(mut g) = last_error_slot().lock() {
        g.clear();
    }
}

pub fn get_last_error() -> String {
    last_error_slot()
        .lock()
        .map(|g| g.clone())
        .unwrap_or_default()
}

pub unsafe fn jni_new_string_utf(env: *mut JNIEnv, s: &str) -> JString {
    if env.is_null() || (*env).is_null() {
        return std::ptr::null_mut();
    }
    let fptr = (*(*env)).slots[SLOT_NEW_STRING_UTF];
    if fptr.is_null() {
        return std::ptr::null_mut();
    }
    let f: FnNewStringUTF = std::mem::transmute(fptr);
    // Replace any interior NUL defensively so CString never fails
    let sanitized = if s.as_bytes().contains(&0) {
        s.replace('\0', "")
    } else {
        s.to_string()
    };
    match CString::new(sanitized) {
        Ok(cs) => f(env, cs.as_ptr()),
        Err(_) => std::ptr::null_mut(),
    }
}

pub unsafe fn jni_read_string(env: *mut JNIEnv, jstr: JString) -> Result<String, String> {
    if jstr.is_null() {
        return Ok(String::new());
    }
    if env.is_null() || (*env).is_null() {
        return Err("Null JNIEnv".to_string());
    }
    let table = &*(*env);
    let get_fn: FnGetStringUTFChars = std::mem::transmute(table.slots[SLOT_GET_STRING_UTF_CHARS]);
    let rel_fn: FnReleaseStringUTFChars =
        std::mem::transmute(table.slots[SLOT_RELEASE_STRING_UTF_CHARS]);
    let ptr = get_fn(env, jstr, std::ptr::null_mut());
    if ptr.is_null() {
        return Err("GetStringUTFChars returned null".to_string());
    }
    let out = CStr::from_ptr(ptr).to_string_lossy().into_owned();
    rel_fn(env, jstr, ptr);
    Ok(out)
}

pub unsafe fn jni_new_byte_array(env: *mut JNIEnv, data: &[u8]) -> JByteArray {
    if env.is_null() || (*env).is_null() {
        return std::ptr::null_mut();
    }
    let len = match JSize::try_from(data.len()) {
        Ok(l) => l,
        Err(_) => return std::ptr::null_mut(),
    };
    let table = &*(*env);
    let new_fn: FnNewByteArray = std::mem::transmute(table.slots[SLOT_NEW_BYTE_ARRAY]);
    let set_fn: FnSetByteArrayRegion = std::mem::transmute(table.slots[SLOT_SET_BYTE_ARRAY_REGION]);
    let arr = new_fn(env, len);
    if arr.is_null() {
        return std::ptr::null_mut();
    }
    if len > 0 {
        set_fn(env, arr, 0, len, data.as_ptr() as *const JByte);
    }
    arr
}

pub unsafe fn jni_read_byte_array(env: *mut JNIEnv, arr: JByteArray) -> Result<Vec<u8>, String> {
    if arr.is_null() {
        return Err("Null byte[] argument".to_string());
    }
    if env.is_null() || (*env).is_null() {
        return Err("Null JNIEnv".to_string());
    }
    let table = &*(*env);
    let len_fn: FnGetArrayLength = std::mem::transmute(table.slots[SLOT_GET_ARRAY_LENGTH]);
    let get_fn: FnGetByteArrayRegion = std::mem::transmute(table.slots[SLOT_GET_BYTE_ARRAY_REGION]);
    let len = len_fn(env, arr);
    if len < 0 || len > 64 * 1024 * 1024 {
        return Err(format!("Invalid byte[] length: {}", len));
    }
    let mut out = vec![0u8; len as usize];
    if len > 0 {
        get_fn(env, arr, 0, len, out.as_mut_ptr() as *mut JByte);
    }
    Ok(out)
}

pub fn json_err(msg: &str) -> String {
    JsonValue::Object(vec![
        ("ok".into(), JsonValue::Bool(false)),
        ("error".into(), JsonValue::Str(msg.to_string())),
    ])
    .to_json_string()
}

// ===========================================================================
// Required JNI Exports: org.efootballrevival.runtimeprobe.HayoNative
// ===========================================================================

#[cfg_attr(feature = "jni-exports", no_mangle)]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeVersion(
    env: *mut JNIEnv,
    _clazz: JClass,
) -> JString {
    jni_new_string_utf(env, HAYO_NATIVE_VERSION)
}

#[cfg_attr(feature = "jni-exports", no_mangle)]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetLastError(
    env: *mut JNIEnv,
    _clazz: JClass,
) -> JString {
    let err = get_last_error();
    jni_new_string_utf(env, &err)
}

/// `nativeExtractFace3D(String utocPath, String ucasPath, int faceId, int qualityMode) -> byte[]`
/// `qualityMode == 0`: raw uncompressed F3D1 bytes (`Face3DPreviewView.parseF3D1`).
/// `qualityMode == 1`: RFC-1950 zlib-compressed F3D1 bytes (`Face3DPreviewView.parseF3D1Zlib`).
/// Returns `null` on failure (details available via `nativeGetLastError()`).
#[cfg_attr(feature = "jni-exports", no_mangle)]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeExtractFace3D(
    env: *mut JNIEnv,
    _clazz: JClass,
    utoc_path: JString,
    ucas_path: JString,
    face_id: JInt,
    quality_mode: JInt,
) -> JByteArray {
    clear_last_error();
    let res = std::panic::catch_unwind(|| -> Result<Vec<u8>, String> {
        let up = jni_read_string(env, utoc_path)?;
        let cp = jni_read_string(env, ucas_path)?;
        if up.is_empty() || cp.is_empty() {
            return Err("utocPath and ucasPath must be non-empty".to_string());
        }
        if face_id <= 0 {
            return Err(format!("Invalid faceId: {}", face_id));
        }
        let face_key = face_id.to_string();
        extract_face_f3d1_bytes(Path::new(&up), Path::new(&cp), &face_key, quality_mode)
    });

    match res {
        Ok(Ok(bytes)) => jni_new_byte_array(env, &bytes),
        Ok(Err(e)) => {
            set_last_error(e);
            std::ptr::null_mut()
        }
        Err(_) => {
            set_last_error("Panic inside nativeExtractFace3D");
            std::ptr::null_mut()
        }
    }
}

/// Companion full JSON 3D preview (`PREVIEW_3D_CONTRACT.md` envelope with F3D1 zlib + Face/Hair PNGs).
#[cfg_attr(feature = "jni-exports", no_mangle)]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeExtractFace3DJson(
    env: *mut JNIEnv,
    _clazz: JClass,
    utoc_path: JString,
    ucas_path: JString,
    face_key: JString,
    max_tex_dim: JInt,
    include_hair: JBoolean,
) -> JString {
    let out = std::panic::catch_unwind(|| -> String {
        let up = match jni_read_string(env, utoc_path) {
            Ok(s) => s,
            Err(e) => return json_err(&e),
        };
        let cp = match jni_read_string(env, ucas_path) {
            Ok(s) => s,
            Err(e) => return json_err(&e),
        };
        let fk = match jni_read_string(env, face_key) {
            Ok(s) => s,
            Err(e) => return json_err(&e),
        };
        let dim = if max_tex_dim <= 0 {
            512u32
        } else {
            (max_tex_dim as u32).clamp(64, 512)
        };
        match extract_face_preview_3d_full(
            Path::new(&up),
            Path::new(&cp),
            &fk,
            dim,
            include_hair != 0,
            true,
        ) {
            Ok(r) => r.json.to_json_string(),
            Err(e) => json_err(&e),
        }
    })
    .unwrap_or_else(|_| json_err("Panic inside nativeExtractFace3DJson"));
    jni_new_string_utf(env, &out)
}

#[cfg_attr(feature = "jni-exports", no_mangle)]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeInstallFaceHooks(
    env: *mut JNIEnv,
    _clazz: JClass,
    overrides_json: JString,
) -> JString {
    let out = std::panic::catch_unwind(|| -> String {
        match jni_read_string(env, overrides_json) {
            Ok(js) => install_face_hooks_json(&js),
            Err(e) => json_err(&e),
        }
    })
    .unwrap_or_else(|_| json_err("Panic inside nativeInstallFaceHooks"));
    jni_new_string_utf(env, &out)
}

#[cfg_attr(feature = "jni-exports", no_mangle)]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeUpdateFaceOverrides(
    env: *mut JNIEnv,
    _clazz: JClass,
    overrides_json: JString,
) -> JString {
    let out = std::panic::catch_unwind(|| -> String {
        match jni_read_string(env, overrides_json) {
            Ok(js) => update_face_overrides_json(&js),
            Err(e) => json_err(&e),
        }
    })
    .unwrap_or_else(|_| json_err("Panic inside nativeUpdateFaceOverrides"));
    jni_new_string_utf(env, &out)
}

#[cfg_attr(feature = "jni-exports", no_mangle)]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetHookStatus(
    env: *mut JNIEnv,
    _clazz: JClass,
) -> JString {
    let out = std::panic::catch_unwind(get_hook_status_json)
        .unwrap_or_else(|_| json_err("Panic inside nativeGetHookStatus"));
    jni_new_string_utf(env, &out)
}

#[cfg_attr(feature = "jni-exports", no_mangle)]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeBenchmarkFace3D(
    env: *mut JNIEnv,
    _clazz: JClass,
    utoc_path: JString,
    ucas_path: JString,
    face_id: JInt,
) -> JString {
    let out = std::panic::catch_unwind(|| -> String {
        let up = match jni_read_string(env, utoc_path) {
            Ok(s) => s,
            Err(e) => return json_err(&e),
        };
        let cp = match jni_read_string(env, ucas_path) {
            Ok(s) => s,
            Err(e) => return json_err(&e),
        };
        if face_id <= 0 {
            return json_err(&format!("Invalid faceId: {}", face_id));
        }
        benchmark_face_3d_json(Path::new(&up), Path::new(&cp), &face_id.to_string())
    })
    .unwrap_or_else(|_| json_err("Panic inside nativeBenchmarkFace3D"));
    jni_new_string_utf(env, &out)
}

// ===========================================================================
// PlayerAppearance / Boots .bin Fast Native JNI Exports
// ===========================================================================

#[cfg_attr(feature = "jni-exports", no_mangle)]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeDecodeAppearance(
    env: *mut JNIEnv,
    _clazz: JClass,
    appearance_bin: JByteArray,
    cid: JLong,
) -> JString {
    let out = std::panic::catch_unwind(|| -> String {
        if cid <= 0 {
            return json_err(&format!("Invalid CID: {}", cid));
        }
        match jni_read_byte_array(env, appearance_bin) {
            Ok(buf) => decode_appearance_json(&buf, cid as u64),
            Err(e) => json_err(&e),
        }
    })
    .unwrap_or_else(|_| json_err("Panic inside nativeDecodeAppearance"));
    jni_new_string_utf(env, &out)
}

#[cfg_attr(feature = "jni-exports", no_mangle)]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativePatchAppearance(
    env: *mut JNIEnv,
    _clazz: JClass,
    appearance_bin: JByteArray,
    cid: JLong,
    fields_json: JString,
) -> JByteArray {
    clear_last_error();
    let res = std::panic::catch_unwind(|| -> Result<Vec<u8>, String> {
        if cid <= 0 {
            return Err(format!("Invalid CID: {}", cid));
        }
        let buf = jni_read_byte_array(env, appearance_bin)?;
        let js = jni_read_string(env, fields_json)?;
        let (_idx, rec) = find_appearance_record(&buf, cid as u64)?
            .ok_or_else(|| format!("CID {} not found in PlayerAppearance.bin", cid))?;
        let patched = patch_appearance_record(rec, &js)?;
        upsert_appearance_table(&buf, cid as u64, &patched)
    });

    match res {
        Ok(Ok(bytes)) => jni_new_byte_array(env, &bytes),
        Ok(Err(e)) => {
            set_last_error(e);
            std::ptr::null_mut()
        }
        Err(_) => {
            set_last_error("Panic inside nativePatchAppearance");
            std::ptr::null_mut()
        }
    }
}

#[cfg_attr(feature = "jni-exports", no_mangle)]
pub unsafe extern "system" fn Java_org_efootballrevival_runtimeprobe_HayoNative_nativeParseBootsCatalog(
    env: *mut JNIEnv,
    _clazz: JClass,
    boots_bin: JByteArray,
) -> JString {
    let out = std::panic::catch_unwind(|| -> String {
        match jni_read_byte_array(env, boots_bin) {
            Ok(buf) => parse_boots_catalog_json(&buf),
            Err(e) => json_err(&e),
        }
    })
    .unwrap_or_else(|_| json_err("Panic inside nativeParseBootsCatalog"));
    jni_new_string_utf(env, &out)
}
