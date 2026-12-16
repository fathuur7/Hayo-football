use std::collections::BTreeMap;
use std::ffi::{c_char, c_void, CStr, CString, OsStr};
use std::path::PathBuf;
use std::process::Command;

use hayo_native::arm64_hook::{
    build_override_bank_bytes, build_patched_trampoline, decode_arm64_branch, decode_hex,
    encode_arm64_branch, find_libue4_base, is_va_readable, parse_overrides_json, parse_proc_maps,
    verify_libue4_elf_sites, LIBUE4_FACE_HOOK_RVA, LIBUE4_FACE_ORIG_INSN, LIBUE4_FACE_RESUME_RVA,
    MU08_EXTRA_HOOK_SITES, MUMU_LOADER_GAP_PAGE_RVAS, TRAMPOLINE_BLOB_SIZE, TRAMPOLINE_MAGIC,
};
use hayo_native::f3d1_extract::{
    decode_tex2d_mip, extract_face_f3d1_bytes, extract_face_preview_3d_full,
    extract_skeletal_mesh_f3d1, IoStoreContainer, F3D1_MAGIC, F3D1_VERSION, REALFACE_PREFIX,
};
use hayo_native::jni_bridge::{
    JArray, JByte, JByteArray, JSize, JString, JNIEnv, JniNativeTable,
    Java_org_efootballrevival_runtimeprobe_HayoNative_nativeBenchmarkFace3D,
    Java_org_efootballrevival_runtimeprobe_HayoNative_nativeDecodeAppearance,
    Java_org_efootballrevival_runtimeprobe_HayoNative_nativeExtractFace3D,
    Java_org_efootballrevival_runtimeprobe_HayoNative_nativeExtractFace3DJson,
    Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetHookStatus,
    Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetLastError,
    Java_org_efootballrevival_runtimeprobe_HayoNative_nativeInstallFaceHooks,
    Java_org_efootballrevival_runtimeprobe_HayoNative_nativeParseBootsCatalog,
    Java_org_efootballrevival_runtimeprobe_HayoNative_nativePatchAppearance,
    Java_org_efootballrevival_runtimeprobe_HayoNative_nativeUpdateFaceOverrides,
    Java_org_efootballrevival_runtimeprobe_HayoNative_nativeVersion,
};
use hayo_native::json_mini::parse_json;
use hayo_native::player_bin::{
    clone_appearance_record, decode_appearance_record, find_appearance_record, find_boot_id,
    find_player_name, parse_boots_catalog, patch_appearance_record, upsert_appearance_table,
    upsert_boots_list,
};
use hayo_native::zlib_codec::zlib_decompress;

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

fn gateway_tools_dir() -> PathBuf {
    if let Ok(v) = std::env::var("HAYO_GATEWAY_TOOLS_DIR") {
        if !v.trim().is_empty() {
            return PathBuf::from(v);
        }
    }
    repo_root().join("gateway-backend").join("tools")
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

fn pc3700_paths() -> (PathBuf, PathBuf) {
    let assets_dir = modified_assets_dir();
    (
        assets_dir.join("pc3700_mobile_and.utoc"),
        assets_dir.join("pc3700_mobile_and.ucas"),
    )
}

fn find_fixtures_dir(required_files: &[&str]) -> Option<PathBuf> {
    let mut candidates = Vec::new();
    if let Ok(v) = std::env::var("HAYO_FIXTURES_DIR") {
        if !v.trim().is_empty() {
            candidates.push(PathBuf::from(v));
        }
    }
    candidates.push(
        PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("tests")
            .join("fixtures"),
    );
    let wd = work_dir();
    candidates.push(wd.join("fixtures"));
    candidates.push(
        wd.join("hayo_rust")
            .join("hayo_native")
            .join("tests")
            .join("fixtures"),
    );
    candidates
        .into_iter()
        .find(|dir| required_files.iter().all(|f| dir.join(f).is_file()))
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

fn run_python_args<I, S>(py: &str, script: &str, args: I) -> String
where
    I: IntoIterator<Item = S>,
    S: AsRef<OsStr>,
{
    let out = Command::new(py)
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .arg("-B")
        .arg("-c")
        .arg(script)
        .args(args)
        .output()
        .expect("failed to execute python");
    assert!(
        out.status.success(),
        "python failed (code {:?}):\nstdout={}\nstderr={}",
        out.status.code(),
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&out.stderr)
    );
    String::from_utf8(out.stdout).expect("non-utf8 python output")
}

/// Pure-Rust mirror of Face3DPreviewView.parseF3D1 validation checks.
fn assert_valid_f3d1(raw: &[u8]) -> (usize, usize, usize, usize, u32) {
    assert!(raw.len() >= 32, "F3D1 shorter than 32-byte header");
    assert_eq!(&raw[0..4], F3D1_MAGIC);
    let version = u32::from_le_bytes(raw[4..8].try_into().unwrap());
    let vcount = u32::from_le_bytes(raw[8..12].try_into().unwrap()) as usize;
    let face_ic = u32::from_le_bytes(raw[12..16].try_into().unwrap()) as usize;
    let hair_ic = u32::from_le_bytes(raw[16..20].try_into().unwrap()) as usize;
    let lash_ic = u32::from_le_bytes(raw[20..24].try_into().unwrap()) as usize;
    let flags = u32::from_le_bytes(raw[24..28].try_into().unwrap());
    let reserved = u32::from_le_bytes(raw[28..32].try_into().unwrap());
    assert_eq!(version, F3D1_VERSION);
    assert_eq!(reserved, 0);
    assert!((1..=65535).contains(&vcount));
    assert_eq!(face_ic % 3, 0);
    assert_eq!(hair_ic % 3, 0);
    assert_eq!(lash_ic % 3, 0);
    assert!(face_ic + hair_ic + lash_ic > 0);
    let expected = 32 + vcount * 32 + (face_ic + hair_ic + lash_ic) * 2;
    assert_eq!(raw.len(), expected);

    // Validate all vertex floats & indices (matching Face3DPreviewView.java lines 1290-1360)
    for i in 0..vcount {
        let base = 32 + i * 32;
        for f in 0..8 {
            let v = f32::from_le_bytes(raw[base + f * 4..base + f * 4 + 4].try_into().unwrap());
            assert!(v.is_finite(), "Non-finite float at vert {} comp {}", i, f);
            if f < 3 {
                assert!((-100.0..=100.0).contains(&v));
            } else if f >= 6 {
                assert!((-16.0..=16.0).contains(&v));
            }
        }
    }
    let idx_start = 32 + vcount * 32;
    for k in 0..(face_ic + hair_ic + lash_ic) {
        let idx = u16::from_le_bytes(raw[idx_start + k * 2..idx_start + k * 2 + 2].try_into().unwrap()) as usize;
        assert!(idx < vcount, "Index {} >= vcount {}", idx, vcount);
    }
    (vcount, face_ic, hair_ic, lash_ic, flags)
}

#[test]
fn test_arm64_trampoline_and_bank_bit_exact_parity_with_python() {
    let base: u64 = 0x70_0000_0000;
    let rw_va: u64 = 0x71_2345_0000;
    let rx_page: u64 = base + MUMU_LOADER_GAP_PAGE_RVAS[0];
    let site = base + LIBUE4_FACE_HOOK_RVA;
    let orig_resume_va = base + LIBUE4_FACE_RESUME_RVA;
    let fallback_va = base + 0x8C5_8A50;

    let mut extra_lits: BTreeMap<&str, (u64, u64)> = BTreeMap::new();
    for (i, spec) in MU08_EXTRA_HOOK_SITES.iter().enumerate() {
        let es = base + spec.rva;
        let fb = if i % 2 == 0 {
            base + 0x8C5_8100 + (i as u64) * 0x40
        } else {
            rx_page + spec.orig_off as u64
        };
        extra_lits.insert(spec.name, (fb, es + 4));
    }

    let rust_tramp =
        build_patched_trampoline(rw_va, fallback_va, orig_resume_va, &extra_lits).unwrap();
    assert_eq!(rust_tramp.len(), TRAMPOLINE_BLOB_SIZE);
    assert_eq!(&rust_tramp[0xA8..0xB0], &TRAMPOLINE_MAGIC);

    // Verify primary & extra branch encode/decode roundtrip
    let rust_b_primary = encode_arm64_branch(site, rx_page).unwrap();
    assert_eq!(decode_arm64_branch(site, rust_b_primary), Some(rx_page));

    let mut rust_extra_branches = Vec::new();
    for spec in &MU08_EXTRA_HOOK_SITES {
        let es = base + spec.rva;
        let dst = rx_page + spec.entry_off as u64;
        let bw = encode_arm64_branch(es, dst).unwrap();
        assert_eq!(decode_arm64_branch(es, bw), Some(dst));
        rust_extra_branches.push(bw);
    }

    let overrides = parse_overrides_json(
        r#"{"89136418985304":"56324","89136418985305":"56325","89136418985308":"56328","7511":"56322","4522":"4522lg00v0000"}"#,
    )
    .unwrap();
    let rust_bank = build_override_bank_bytes(&overrides, 42).unwrap();

    assert_eq!(TRAMPOLINE_BLOB_SIZE, 0x4F0);

    // Cross-check bit-for-bit against gateway-backend/tools/face_editor_backend.py!
    let tools_dir = gateway_tools_dir();
    if !tools_dir.join("face_editor_backend.py").is_file() {
        eprintln!(
            "Skipping Python trampoline parity cross-check: {} missing face_editor_backend.py",
            tools_dir.display()
        );
        return;
    }
    let Some(py) = find_python() else {
        eprintln!("Skipping Python trampoline parity cross-check: python not found on PATH");
        return;
    };

    let py_script = format!(
        r#"
import json, sys
sys.path.insert(0, sys.argv[1])
import face_editor_backend as feb
assert feb.TRAMPOLINE_BLOB_SIZE == 0x4F0
assert feb.DEFAULT_MU08_FACE_OVERRIDES[89136418985308] == "56328"
assert feb.LEGENDS_V10_FACE_DEFAULTS[89136418985308] == "56328"
assert "56328" in feb.CUSTOM_LEGEND_FACE_ORDER
assert feb.CUSTOM_LEGEND_FACE_LABELS["56328"] == "Z. IBRAHIMOVIĆ (Barça 09 Custom)"
base = {base}
rw_va = {rw_va}
rx_page = base + feb.MUMU_LOADER_GAP_PAGE_RVAS[0]
site = base + feb.LIBUE4_FACE_HOOK_RVA
orig_resume_va = base + feb.LIBUE4_FACE_RESUME_RVA
fallback_va = base + 0x8C58A50
extra_lits = {{}}
extra_b = []
for i, spec in enumerate(feb.MU08_EXTRA_HOOK_SITES):
    es = base + spec["rva"]
    fb = (base + 0x8C58100 + i * 0x40) if (i % 2 == 0) else (rx_page + spec["orig_off"])
    extra_lits[spec["name"]] = (fb, es + 4)
    extra_b.append(feb.encode_arm64_branch(es, rx_page + spec["entry_off"]))
tramp = feb.build_patched_trampoline(rw_va, fallback_va, orig_resume_va, extra_lits=extra_lits)
b0 = feb.encode_arm64_branch(site, rx_page)
bank = feb.build_override_bank_bytes({{89136418985304:"56324",89136418985305:"56325",89136418985308:"56328",7511:"56322",4522:"4522lg00v0000"}}, bank_seq=42)
print(json.dumps({{"tramp": tramp.hex(), "b0": b0, "extra_b": extra_b, "bank": bank.hex()}}))
"#,
        base = base,
        rw_va = rw_va
    );
    let py_out = run_python_args(&py, &py_script, [&tools_dir]);
    let parsed = parse_json(py_out.trim()).unwrap();
    let py_tramp = decode_hex(parsed.get("tramp").unwrap().as_str().unwrap()).unwrap();
    let py_b0 = parsed.get("b0").unwrap().as_u64().unwrap() as u32;
    let py_extra_b: Vec<u32> = parsed
        .get("extra_b")
        .unwrap()
        .as_array()
        .unwrap()
        .iter()
        .map(|v| v.as_u64().unwrap() as u32)
        .collect();
    let py_bank = decode_hex(parsed.get("bank").unwrap().as_str().unwrap()).unwrap();

    assert_eq!(rust_tramp, py_tramp, "ARM64 trampoline v3 bytes differ from Python!");
    assert_eq!(rust_b_primary, py_b0, "Primary ARM64 B word differs from Python!");
    assert_eq!(rust_extra_branches, py_extra_b, "MU08/v3 ARM64 B words differ from Python!");
    assert_eq!(rust_bank, py_bank, "Override bank bytes differ from Python!");
}

#[test]
fn test_verify_real_libue4_elf_all_7_hook_sites() {
    assert_eq!(LIBUE4_FACE_ORIG_INSN, 0xD105_43FF);

    // Pure unit check: /proc/self/maps parser
    let fake_maps = "\
7000000000-7002863000 r--p 00000000 fd:01 12345 /data/app/lib/arm64/libUE4.so\n\
7002866000-7008c58000 r-xp 02862000 fd:01 12345 /data/app/lib/arm64/libUE4.so\n\
7008c58000-7008c5b000 ---p 00000000 00:00 0 \n";
    let rows = parse_proc_maps(fake_maps);
    let lib_base = find_libue4_base(&rows).unwrap();
    assert_eq!(lib_base, 0x70_0000_0000);
    assert!(is_va_readable(&rows, lib_base + LIBUE4_FACE_HOOK_RVA, 4));
    assert!(!is_va_readable(&rows, lib_base + MUMU_LOADER_GAP_PAGE_RVAS[0], 4));

    let p = libue4_path();
    if !p.is_file() {
        eprintln!(
            "Skipping real libUE4.so 7-site ELF audit: {} not present (set HAYO_WORK_DIR)",
            p.display()
        );
        return;
    }
    let elf = std::fs::read(&p).unwrap();
    let sites = verify_libue4_elf_sites(&elf).unwrap();
    assert_eq!(sites.len(), 7);
    for (name, rva, foff, expected, actual) in sites {
        assert_eq!(
            actual, expected,
            "libUE4.so mismatch at {} (rva=0x{:x}, foff=0x{:x}): expected 0x{:08x}, got 0x{:08x}",
            name, rva, foff, expected, actual
        );
    }
}

#[test]
fn test_f3d1_and_etc2_bit_exact_parity_with_python_on_real_pc3700() {
    let (utoc, ucas) = pc3700_paths();
    if !utoc.is_file() || !ucas.is_file() {
        eprintln!(
            "Skipping pc3700 F3D1/ETC2 parity test: {} / {} not present (set HAYO_WORK_DIR)",
            utoc.display(),
            ucas.display()
        );
        return;
    }

    let container = IoStoreContainer::from_files(&utoc, &ucas).unwrap();
    assert_eq!(container.header.version, 2);
    assert!(container.header.entry_count > 4900);

    let tools_dir = gateway_tools_dir();
    let py_bin = if tools_dir.join("face_editor_backend.py").is_file() {
        find_python()
    } else {
        None
    };

    // Check faces: 56322 (Young CR7), 56324 (Evra), 56325 (Vidic), 56327 (Carrick w/ RGBA hair), 4522 (Base CR7 LOD1 multi-UV!)
    let test_faces = ["56322", "56324", "56325", "56327", "4522"];
    for fk in test_faces {
        let sk_path = format!("{}/SK_{}_Face.uasset", REALFACE_PREFIX, fk);
        let sk_raw = container.read_chunk(&sk_path).unwrap();
        assert!(
            container.verify_chunk_hash(&sk_path, &sk_raw).unwrap(),
            "BLAKE3-160 FIoChunkHash mismatch on {}",
            sk_path
        );
        let rust_mesh = extract_skeletal_mesh_f3d1(&sk_raw, false).unwrap();
        let (vc, fic, hic, _lic, flags) = assert_valid_f3d1(&rust_mesh.raw_blob);
        assert_eq!(vc, rust_mesh.vertex_count);
        assert_eq!(fic / 3, rust_mesh.face_triangle_count);
        assert_eq!(hic / 3, rust_mesh.hair_triangle_count);

        // Also test zlib roundtrip + qualityMode 0/1 helper
        let raw_q0 = extract_face_f3d1_bytes(&utoc, &ucas, fk, 0).unwrap();
        assert_eq!(raw_q0, rust_mesh.raw_blob);
        let comp_q1 = extract_face_f3d1_bytes(&utoc, &ucas, fk, 1).unwrap();
        let decomp_q1 = zlib_decompress(&comp_q1, 8 * 1024 * 1024).unwrap();
        assert_eq!(decomp_q1, rust_mesh.raw_blob);

        // Compare SHA-256 of raw F3D1 + Face_D ETC2_RGB pixels + Hair_D ETC2_RGBA pixels against Python!
        let mut rust_face_sha = String::new();
        let mut rust_hair_sha = String::new();
        let face_d_path = format!("{}/T_{}_Face_D.uasset", REALFACE_PREFIX, fk);
        if let Ok(fd_raw) = container.read_chunk(&face_d_path) {
            let dt = decode_tex2d_mip(&fd_raw, 512, None).unwrap();
            rust_face_sha = format!(
                "{}x{}x{}:{}",
                dt.width,
                dt.height,
                dt.channels,
                hex_u8(&hayo_native::zlib_codec::blake3_160(&dt.pixels))
            );
        }
        let hair_d_path = format!("{}/T_{}_Hair_D.uasset", REALFACE_PREFIX, fk);
        if let Ok(hd_raw) = container.read_chunk(&hair_d_path) {
            let dt = decode_tex2d_mip(&hd_raw, 512, None).unwrap();
            rust_hair_sha = format!(
                "{}x{}x{}:{}",
                dt.width,
                dt.height,
                dt.channels,
                hex_u8(&hayo_native::zlib_codec::blake3_160(&dt.pixels))
            );
        }
        let rust_f3d1_hash = hex_u8(&hayo_native::zlib_codec::blake3_160(&rust_mesh.raw_blob));

        let Some(ref py) = py_bin else {
            eprintln!("Skipping Python F3D1/ETC2 parity cross-check for face {}: python or face_editor_backend.py unavailable", fk);
            continue;
        };

        let py_script = r#"
import base64, json, sys, zlib
sys.path.insert(0, sys.argv[1])
import face_editor_backend as feb
c = feb.IoStoreContainer.from_files(sys.argv[2], sys.argv[3])
fk = sys.argv[4]
sk = c.read_chunk(f"{feb.REALFACE_PREFIX}/SK_{fk}_Face.uasset")
m = feb.extract_skeletal_mesh_f3d1(sk, atlas_2048_bug=False)
raw = zlib.decompress(base64.b64decode(m["mesh_zlib_b64"]))
fd_h = ""
fp = f"{feb.REALFACE_PREFIX}/T_{fk}_Face_D.uasset"
if c.has_entry(fp):
    w, h, ch, px, _ = feb.decode_tex2d_mip(c.read_chunk(fp), max_dim=512)
    fd_h = f"{w}x{h}x{ch}:{feb.blake3_160(bytes(px)).hex()}"
hd_h = ""
hp = f"{feb.REALFACE_PREFIX}/T_{fk}_Hair_D.uasset"
if c.has_entry(hp):
    w, h, ch, px, _ = feb.decode_tex2d_mip(c.read_chunk(hp), max_dim=512)
    hd_h = f"{w}x{h}x{ch}:{feb.blake3_160(bytes(px)).hex()}"
print(json.dumps({
    "f3d1_b3": feb.blake3_160(raw).hex(),
    "f3d1_len": len(raw),
    "flags": m["flags"],
    "lod_used": m["lod_used"],
    "fd_h": fd_h,
    "hd_h": hd_h,
}))
"#;
        let py_out = run_python_args(
            py,
            py_script,
            [
                tools_dir.as_os_str(),
                utoc.as_os_str(),
                ucas.as_os_str(),
                OsStr::new(fk),
            ],
        );
        let py_res = parse_json(py_out.trim()).unwrap();
        assert_eq!(
            rust_f3d1_hash,
            py_res.get("f3d1_b3").unwrap().as_str().unwrap(),
            "F3D1 raw binary mismatch vs Python on face {}",
            fk
        );
        assert_eq!(
            rust_mesh.raw_blob.len() as u64,
            py_res.get("f3d1_len").unwrap().as_u64().unwrap()
        );
        assert_eq!(flags as u64, py_res.get("flags").unwrap().as_u64().unwrap());
        assert_eq!(
            rust_face_sha,
            py_res.get("fd_h").unwrap().as_str().unwrap(),
            "ETC2_RGB Face_D pixel mismatch vs Python on face {}",
            fk
        );
        assert_eq!(
            rust_hair_sha,
            py_res.get("hd_h").unwrap().as_str().unwrap(),
            "ETC2_RGBA Hair_D pixel mismatch vs Python on face {}",
            fk
        );
    }
}

#[test]
fn test_player_bin_parity_on_real_dt870_fixtures() {
    let required = [
        "PlayerAppearance.bin",
        "BootsList.bin",
        "Boots.bin",
        "Player.bin",
    ];
    let Some(fdir) = find_fixtures_dir(&required) else {
        eprintln!(
            "Skipping dt870 player_bin parity test: proprietary .bin fixtures not present (set HAYO_WORK_DIR or HAYO_FIXTURES_DIR)"
        );
        return;
    };
    let pa_path = fdir.join("PlayerAppearance.bin");
    let pa_bytes = std::fs::read(&pa_path).unwrap();
    let bl_bytes = std::fs::read(fdir.join("BootsList.bin")).unwrap();
    let boots_bytes = std::fs::read(fdir.join("Boots.bin")).unwrap();
    let player_bytes = std::fs::read(fdir.join("Player.bin")).unwrap();

    // 1. Boots.bin catalog (53 boots)
    let boots = parse_boots_catalog(&boots_bytes).unwrap();
    assert_eq!(boots.len(), 53);
    assert!(boots.iter().any(|b| b.boot_id == 1071 && b.name.contains("Messi")));

    let tools_dir = gateway_tools_dir();
    let py_bin = if tools_dir.join("face_editor_backend.py").is_file() {
        find_python()
    } else {
        None
    };

    // 2. PlayerAppearance.bin parity against face_editor_backend.py on famous real CIDs
    let test_cids: [u64; 5] = [4522, 7511, 133543, 101115, 110718];
    for &cid in &test_cids {
        let (_idx, rec) = find_appearance_record(&pa_bytes, cid).unwrap().unwrap();
        let rust_fields = decode_appearance_record(rec);
        let rust_json = rust_fields.to_json().to_json_string();
        let boot_id = find_boot_id(&bl_bytes, cid).unwrap();
        let pname = find_player_name(&player_bytes, cid).unwrap().unwrap();
        assert!(!pname.is_empty(), "Empty Player.bin name for CID {}", cid);
        assert!(boot_id.is_some());

        let patch_js = r#"{"skin_color":4,"sleeve_length":2,"shirt_tuck":0,"sock_length":1,"hair_color_rgb6":[12,34,56]}"#;
        let rust_patched = patch_appearance_record(rec, patch_js).unwrap();

        if let Some(ref py) = py_bin {
            let py_script = r#"
import json, sys
sys.path.insert(0, sys.argv[1])
import face_editor_backend as feb
pa = open(sys.argv[2], "rb").read()
cid = int(sys.argv[3])
rec = None
for off in range(0, len(pa), 64):
    if int.from_bytes(pa[off:off+8], "little") == cid:
        rec = pa[off:off+64]
        break
assert rec is not None
print(json.dumps(feb.decode_appearance_fields(rec), sort_keys=True))
"#;
            let cid_s = cid.to_string();
            let py_out = run_python_args(
                py,
                py_script,
                [
                    tools_dir.as_os_str(),
                    pa_path.as_os_str(),
                    OsStr::new(&cid_s),
                ],
            );
            let py_v = parse_json(py_out.trim()).unwrap();
            let rust_v = parse_json(&rust_json).unwrap();
            for (k, v) in py_v.as_object().unwrap() {
                assert_eq!(
                    rust_v.get(k).unwrap(),
                    v,
                    "PlayerAppearance field {} mismatch for CID {}",
                    k,
                    cid
                );
            }

            // Patching preserves unknown bits verbatim & round-trips identically to Python!
            let py_patch_script = r#"
import json, sys
sys.path.insert(0, sys.argv[1])
import face_editor_backend as feb
rec = bytes.fromhex(sys.argv[2])
out = feb.encode_appearance_fields(rec, json.loads(sys.argv[3]))
print(out.hex())
"#;
            let rec_hex = hex_u8(rec);
            let py_patch_out = run_python_args(
                py,
                py_patch_script,
                [
                    tools_dir.as_os_str(),
                    OsStr::new(&rec_hex),
                    OsStr::new(patch_js),
                ],
            );
            let py_patched = decode_hex(py_patch_out.trim()).unwrap();
            assert_eq!(
                &rust_patched[..],
                &py_patched[..],
                "Patched 64-byte PlayerAppearance record differs from Python for CID {}",
                cid
            );
        }

        // Reject invalid out-of-range skin_color=0 or unknown key
        assert!(patch_appearance_record(rec, r#"{"skin_color":0}"#).is_err());
        assert!(patch_appearance_record(rec, r#"{"unknown_field":1}"#).is_err());
    }

    // 3. Sorted upsert & donor clone checks
    let (_i, cr7) = find_appearance_record(&pa_bytes, 4522).unwrap().unwrap();
    let cloned = clone_appearance_record(999_999_999_999, cr7);
    let updated_pa = upsert_appearance_table(&pa_bytes, 999_999_999_999, &cloned).unwrap();
    assert_eq!(updated_pa.len(), pa_bytes.len() + 64);
    let (_ni, found_clone) = find_appearance_record(&updated_pa, 999_999_999_999)
        .unwrap()
        .unwrap();
    assert_eq!(&found_clone[8..60], &cr7[8..60]);

    let updated_bl = upsert_boots_list(&bl_bytes, 999_999_999_999, 2021).unwrap();
    assert_eq!(find_boot_id(&updated_bl, 999_999_999_999).unwrap(), Some(2021));
}

#[test]
fn test_mock_jni_bridge_all_exports_end_to_end() {
    // Minimal host mock JNIEnv implementing exact NDK 27 vtable slots
    unsafe extern "system" fn mock_new_string_utf(_env: *mut JNIEnv, chars: *const c_char) -> JString {
        let s = CStr::from_ptr(chars).to_string_lossy().into_owned();
        Box::into_raw(Box::new(s)) as JString
    }
    unsafe extern "system" fn mock_get_string_utf_chars(
        _env: *mut JNIEnv,
        jstr: JString,
        _is_copy: *mut u8,
    ) -> *const c_char {
        let s = &*(jstr as *const String);
        CString::new(s.as_str()).unwrap().into_raw()
    }
    unsafe extern "system" fn mock_release_string_utf_chars(
        _env: *mut JNIEnv,
        _jstr: JString,
        chars: *const c_char,
    ) {
        if !chars.is_null() {
            let _ = CString::from_raw(chars as *mut c_char);
        }
    }
    unsafe extern "system" fn mock_get_array_length(_env: *mut JNIEnv, arr: JArray) -> JSize {
        let v = &*(arr as *const Vec<u8>);
        v.len() as JSize
    }
    unsafe extern "system" fn mock_new_byte_array(_env: *mut JNIEnv, len: JSize) -> JByteArray {
        Box::into_raw(Box::new(vec![0u8; len as usize])) as JByteArray
    }
    unsafe extern "system" fn mock_get_byte_array_region(
        _env: *mut JNIEnv,
        arr: JByteArray,
        start: JSize,
        len: JSize,
        buf: *mut JByte,
    ) {
        let v = &*(arr as *const Vec<u8>);
        std::ptr::copy_nonoverlapping(
            v.as_ptr().add(start as usize),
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
        let v = &mut *(arr as *mut Vec<u8>);
        std::ptr::copy_nonoverlapping(
            buf as *const u8,
            v.as_mut_ptr().add(start as usize),
            len as usize,
        );
    }

    let mut table = JniNativeTable {
        slots: [std::ptr::null(); 233],
    };
    table.slots[167] = mock_new_string_utf as *const c_void;
    table.slots[169] = mock_get_string_utf_chars as *const c_void;
    table.slots[170] = mock_release_string_utf_chars as *const c_void;
    table.slots[171] = mock_get_array_length as *const c_void;
    table.slots[176] = mock_new_byte_array as *const c_void;
    table.slots[200] = mock_get_byte_array_region as *const c_void;
    table.slots[208] = mock_set_byte_array_region as *const c_void;

    let mut env_ptr: JNIEnv = &table as *const JniNativeTable;
    let env: *mut JNIEnv = &mut env_ptr as *mut JNIEnv;

    let mk_jstr = |s: &str| Box::into_raw(Box::new(s.to_string())) as JString;
    let take_jstr = |p: JString| -> String {
        assert!(!p.is_null());
        *unsafe { Box::from_raw(p as *mut String) }
    };
    let take_jbytes = |p: JByteArray| -> Vec<u8> {
        assert!(!p.is_null());
        *unsafe { Box::from_raw(p as *mut Vec<u8>) }
    };

    unsafe {
        // 1. nativeVersion
        let ver = take_jstr(Java_org_efootballrevival_runtimeprobe_HayoNative_nativeVersion(
            env,
            std::ptr::null_mut(),
        ));
        assert!(ver.contains("hayo_native/0.1.0"));

        // 2 & 3 & 5. pc3700 face extraction JNI exports (skipped if proprietary pc3700 is absent)
        let (utoc, ucas) = pc3700_paths();
        if utoc.is_file() && ucas.is_file() {
            let utoc_s = utoc.to_string_lossy();
            let ucas_s = ucas.to_string_lossy();
            let j_utoc = mk_jstr(&utoc_s);
            let j_ucas = mk_jstr(&ucas_s);
            let raw_bytes = take_jbytes(
                Java_org_efootballrevival_runtimeprobe_HayoNative_nativeExtractFace3D(
                    env,
                    std::ptr::null_mut(),
                    j_utoc,
                    j_ucas,
                    56322,
                    0,
                ),
            );
            assert_valid_f3d1(&raw_bytes);

            let zlib_bytes = take_jbytes(
                Java_org_efootballrevival_runtimeprobe_HayoNative_nativeExtractFace3D(
                    env,
                    std::ptr::null_mut(),
                    j_utoc,
                    j_ucas,
                    56322,
                    1,
                ),
            );
            assert_eq!(
                zlib_decompress(&zlib_bytes, 8 * 1024 * 1024).unwrap(),
                raw_bytes
            );

            // Error path -> returns null and sets nativeGetLastError
            let null_arr = Java_org_efootballrevival_runtimeprobe_HayoNative_nativeExtractFace3D(
                env,
                std::ptr::null_mut(),
                j_utoc,
                j_ucas,
                99999999,
                0,
            );
            assert!(null_arr.is_null());
            let last_err = take_jstr(
                Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetLastError(
                    env,
                    std::ptr::null_mut(),
                ),
            );
            assert!(!last_err.is_empty());

            // 3. nativeExtractFace3DJson
            let j_fk = mk_jstr("56322");
            let full_js = take_jstr(
                Java_org_efootballrevival_runtimeprobe_HayoNative_nativeExtractFace3DJson(
                    env,
                    std::ptr::null_mut(),
                    j_utoc,
                    j_ucas,
                    j_fk,
                    512,
                    1,
                ),
            );
            let full_v = parse_json(&full_js).unwrap();
            assert_eq!(full_v.get("ok").unwrap().as_bool(), Some(true));
            assert_eq!(full_v.get("vertex_count").unwrap().as_u64(), Some(10034));
            assert_eq!(full_v.get("has_face_texture").unwrap().as_bool(), Some(true));
            assert_eq!(full_v.get("has_hair_texture").unwrap().as_bool(), Some(true));
            let _ = Box::from_raw(j_fk as *mut String);

            // 5. nativeBenchmarkFace3D
            let bench_js = take_jstr(
                Java_org_efootballrevival_runtimeprobe_HayoNative_nativeBenchmarkFace3D(
                    env,
                    std::ptr::null_mut(),
                    j_utoc,
                    j_ucas,
                    56322,
                ),
            );
            let bench_v = parse_json(&bench_js).unwrap();
            assert_eq!(bench_v.get("ok").unwrap().as_bool(), Some(true));
            assert_eq!(bench_v.get("vertex_count").unwrap().as_u64(), Some(10034));

            let _ = Box::from_raw(j_utoc as *mut String);
            let _ = Box::from_raw(j_ucas as *mut String);
        } else {
            eprintln!(
                "Skipping pc3700 JNI face extraction/benchmark checks: {} / {} not present (set HAYO_WORK_DIR)",
                utoc.display(),
                ucas.display()
            );
            // Still verify JNI error propagation on missing container unconditionally
            let missing_u = mk_jstr("nonexistent_pc3700.utoc");
            let missing_c = mk_jstr("nonexistent_pc3700.ucas");
            let null_arr = Java_org_efootballrevival_runtimeprobe_HayoNative_nativeExtractFace3D(
                env,
                std::ptr::null_mut(),
                missing_u,
                missing_c,
                56322,
                0,
            );
            assert!(null_arr.is_null());
            let last_err = take_jstr(
                Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetLastError(
                    env,
                    std::ptr::null_mut(),
                ),
            );
            assert!(!last_err.is_empty());
            let _ = Box::from_raw(missing_u as *mut String);
            let _ = Box::from_raw(missing_c as *mut String);
        }

        // 4. nativeInstallFaceHooks / nativeUpdateFaceOverrides / nativeGetHookStatus
        let j_ov = mk_jstr(r#"{"89136418985304":"56324","89136418985305":"56325"}"#);
        let inst_js = take_jstr(
            Java_org_efootballrevival_runtimeprobe_HayoNative_nativeInstallFaceHooks(
                env,
                std::ptr::null_mut(),
                j_ov,
            ),
        );
        let inst_v = parse_json(&inst_js).unwrap();
        assert_eq!(inst_v.get("status").unwrap().as_str(), Some("non_android_host"));
        assert_eq!(inst_v.get("override_count").unwrap().as_u64(), Some(2));

        let upd_js = take_jstr(
            Java_org_efootballrevival_runtimeprobe_HayoNative_nativeUpdateFaceOverrides(
                env,
                std::ptr::null_mut(),
                j_ov,
            ),
        );
        assert_eq!(parse_json(&upd_js).unwrap().get("ok").unwrap().as_bool(), Some(false));

        let st_js = take_jstr(
            Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetHookStatus(
                env,
                std::ptr::null_mut(),
            ),
        );
        assert_eq!(parse_json(&st_js).unwrap().get("ok").unwrap().as_bool(), Some(true));
        let _ = Box::from_raw(j_ov as *mut String);

        // 6. PlayerAppearance / Boots JNI exports
        if let Some(fdir) = find_fixtures_dir(&["PlayerAppearance.bin", "Boots.bin"]) {
            let pa_arr = Box::into_raw(Box::new(
                std::fs::read(fdir.join("PlayerAppearance.bin")).unwrap(),
            )) as JByteArray;
            let dec_js = take_jstr(
                Java_org_efootballrevival_runtimeprobe_HayoNative_nativeDecodeAppearance(
                    env,
                    std::ptr::null_mut(),
                    pa_arr,
                    4522,
                ),
            );
            let dec_v = parse_json(&dec_js).unwrap();
            assert_eq!(dec_v.get("exists").unwrap().as_bool(), Some(true));

            let j_patch = mk_jstr(r#"{"skin_color":2}"#);
            let patched_pa = take_jbytes(
                Java_org_efootballrevival_runtimeprobe_HayoNative_nativePatchAppearance(
                    env,
                    std::ptr::null_mut(),
                    pa_arr,
                    4522,
                    j_patch,
                ),
            );
            let (_, rec_after) = find_appearance_record(&patched_pa, 4522).unwrap().unwrap();
            assert_eq!(decode_appearance_record(rec_after).skin_color, 2);

            let boots_arr = Box::into_raw(Box::new(std::fs::read(fdir.join("Boots.bin")).unwrap()))
                as JByteArray;
            let boots_js = take_jstr(
                Java_org_efootballrevival_runtimeprobe_HayoNative_nativeParseBootsCatalog(
                    env,
                    std::ptr::null_mut(),
                    boots_arr,
                ),
            );
            let boots_v = parse_json(&boots_js).unwrap();
            assert_eq!(boots_v.get("boots").unwrap().as_array().unwrap().len(), 53);

            let _ = Box::from_raw(j_patch as *mut String);
            let _ = Box::from_raw(pa_arr as *mut Vec<u8>);
            let _ = Box::from_raw(boots_arr as *mut Vec<u8>);
        } else {
            eprintln!(
                "Skipping dt870 JNI PlayerAppearance/Boots checks: PlayerAppearance.bin / Boots.bin not present (set HAYO_WORK_DIR or HAYO_FIXTURES_DIR)"
            );
        }
    }
}

#[test]
fn test_rust_vs_python_benchmark_real_faces() {
    let (utoc, ucas) = pc3700_paths();
    if !utoc.is_file() || !ucas.is_file() {
        eprintln!(
            "Skipping Rust vs Python face benchmark: {} / {} not present (set HAYO_WORK_DIR)",
            utoc.display(),
            ucas.display()
        );
        return;
    }
    let tools_dir = gateway_tools_dir();
    if !tools_dir.join("face_editor_backend.py").is_file() {
        eprintln!(
            "Skipping Rust vs Python face benchmark: {} missing face_editor_backend.py",
            tools_dir.display()
        );
        return;
    }
    let Some(py) = find_python() else {
        eprintln!("Skipping Rust vs Python face benchmark: python not found on PATH");
        return;
    };

    let faces = ["56322", "56324", "56325", "4522"];

    // Warm up container cache (same as Android live session after 1st open)
    let _ = extract_face_preview_3d_full(&utoc, &ucas, "56322", 512, true, true).unwrap();

    println!("\n=== RUST vs PYTHON F3D1 + ETC2(512px) + PNG BENCHMARK (5-run median) ===");
    for fk in faces {
        let mut rust_full_runs = Vec::new();
        let mut rust_mesh_runs = Vec::new();
        let mut rust_raw_runs = Vec::new();
        let mut last_breakdown = (0.0f64, 0.0f64, 0.0f64, 0.0f64);
        for _ in 0..5 {
            let r = extract_face_preview_3d_full(&utoc, &ucas, fk, 512, true, true).unwrap();
            rust_full_runs.push(r.total_ms);
            rust_mesh_runs.push(r.mesh_ms);
            last_breakdown = (r.mesh_ms, r.face_tex_ms, r.hair_tex_ms, r.png_encode_ms);

            let t0 = std::time::Instant::now();
            let _ = extract_face_f3d1_bytes(&utoc, &ucas, fk, 0).unwrap();
            rust_raw_runs.push(t0.elapsed().as_secs_f64() * 1000.0);
        }
        rust_full_runs.sort_by(|a, b| a.partial_cmp(b).unwrap());
        rust_mesh_runs.sort_by(|a, b| a.partial_cmp(b).unwrap());
        rust_raw_runs.sort_by(|a, b| a.partial_cmp(b).unwrap());
        let rust_full_med = rust_full_runs[2];
        let rust_mesh_med = rust_mesh_runs[2];
        let rust_raw_med = rust_raw_runs[2];

        let py_script = r#"
import base64, json, sys, time, zlib
sys.path.insert(0, sys.argv[1])
import face_editor_backend as feb
c = feb.IoStoreContainer.from_files(sys.argv[2], sys.argv[3])
fk = sys.argv[4]
sk_path = f"{feb.REALFACE_PREFIX}/SK_{fk}_Face.uasset"
fd_path = f"{feb.REALFACE_PREFIX}/T_{fk}_Face_D.uasset"
hd_path = f"{feb.REALFACE_PREFIX}/T_{fk}_Hair_D.uasset"
full_runs, mesh_runs = [], []
for _ in range(5):
    t0 = time.perf_counter()
    atlas = False
    if c.has_entry(fd_path):
        w, h, ch, px, meta = feb.decode_tex2d_mip(c.read_chunk(fd_path), max_dim=512)
        atlas = (meta["full_width"] == 2048 and meta["full_height"] == 2048 and meta["num_mips"] == 12)
        _ = base64.b64encode(feb.encode_png(px, w, h, channels=ch, compress_level=1))
    if c.has_entry(hd_path):
        w, h, ch, px, _ = feb.decode_tex2d_mip(c.read_chunk(hd_path), max_dim=512)
        _ = base64.b64encode(feb.encode_png(px, w, h, channels=ch, compress_level=1))
    tm0 = time.perf_counter()
    _ = feb.extract_skeletal_mesh_f3d1(c.read_chunk(sk_path), atlas_2048_bug=atlas)
    tm1 = time.perf_counter()
    t1 = time.perf_counter()
    full_runs.append((t1 - t0) * 1000.0)
    mesh_runs.append((tm1 - tm0) * 1000.0)
full_runs.sort(); mesh_runs.sort()
print(json.dumps({"full_ms": full_runs[2], "mesh_ms": mesh_runs[2]}))
"#;
        let py_out = run_python_args(
            &py,
            py_script,
            [
                tools_dir.as_os_str(),
                utoc.as_os_str(),
                ucas.as_os_str(),
                OsStr::new(fk),
            ],
        );
        let py_v = parse_json(py_out.trim()).unwrap();
        let py_full_med = match py_v.get("full_ms").unwrap() {
            hayo_native::json_mini::JsonValue::Float(f) => *f,
            _ => panic!("expected float"),
        };
        let py_mesh_med = match py_v.get("mesh_ms").unwrap() {
            hayo_native::json_mini::JsonValue::Float(f) => *f,
            _ => panic!("expected float"),
        };
        println!(
            "Face {:5} | FULL (mesh+ETC2+PNG): Py {:7.2} ms vs Rust {:6.2} ms ({:5.1}x) | MESH+zlib: Py {:6.2} ms vs Rust {:5.2} ms ({:5.1}x) | RAW F3D1 (q=0): {:5.2} ms | Rust breakdown: mesh={:.2} face_etc2={:.2} hair_etc2={:.2} png={:.2} ms",
            fk,
            py_full_med,
            rust_full_med,
            py_full_med / rust_full_med.max(0.001),
            py_mesh_med,
            rust_mesh_med,
            py_mesh_med / rust_mesh_med.max(0.001),
            rust_raw_med,
            last_breakdown.0,
            last_breakdown.1,
            last_breakdown.2,
            last_breakdown.3,
        );
    }
}

fn hex_u8(b: &[u8]) -> String {
    let mut s = String::with_capacity(b.len() * 2);
    for &x in b {
        use std::fmt::Write;
        let _ = write!(&mut s, "{:02x}", x);
    }
    s
}


#[test]
fn test_efhub_body_proportions_parity_and_jni_patch_on_real_dt870() {
    use hayo_native::player_bin::read_bits_le;
    // Ground-truth 11 body proportions verified in EFHUB_PLAYER_MODEL_SPEC.md Section 1.3 & 3.2
    // Order: (cid, name, [neck_len, neck_sz, sh_h, sh_w, chest, waist, arm_sz, arm_len, thigh, calf, leg_len], reserved_head_nibbles)
    let expected: [(u64, &str, [u32; 11], [u32; 3]); 4] = [
        (4522, "Ronaldo", [7, 8, 2, 9, 6, 4, 5, 1, 7, 6, 9], [8, 8, 8]),
        (7511, "Messi", [6, 9, 2, 9, 9, 7, 10, 5, 9, 10, 3], [9, 9, 9]),
        (133543, "Haaland", [7, 9, 3, 8, 8, 7, 7, 6, 7, 7, 7], [8, 8, 8]),
        (110718, "Mbappe", [4, 7, 11, 5, 6, 9, 5, 12, 5, 3, 14], [7, 7, 7]),
    ];

    let Some(fdir) = find_fixtures_dir(&["PlayerAppearance.bin"]) else {
        eprintln!(
            "Skipping eFHUB body proportions parity test: PlayerAppearance.bin fixture not present (set HAYO_WORK_DIR or HAYO_FIXTURES_DIR)"
        );
        return;
    };
    let pa_bytes = std::fs::read(fdir.join("PlayerAppearance.bin")).unwrap();

    // Minimal host mock JNIEnv for nativeDecodeAppearance + nativePatchAppearance
    unsafe extern "system" fn m_new_str(_env: *mut JNIEnv, chars: *const c_char) -> JString {
        let s = CStr::from_ptr(chars).to_string_lossy().into_owned();
        Box::into_raw(Box::new(s)) as JString
    }
    unsafe extern "system" fn m_get_str(
        _env: *mut JNIEnv,
        jstr: JString,
        _is_copy: *mut u8,
    ) -> *const c_char {
        let s = &*(jstr as *const String);
        CString::new(s.as_str()).unwrap().into_raw()
    }
    unsafe extern "system" fn m_rel_str(_env: *mut JNIEnv, _jstr: JString, chars: *const c_char) {
        if !chars.is_null() {
            let _ = CString::from_raw(chars as *mut c_char);
        }
    }
    unsafe extern "system" fn m_arr_len(_env: *mut JNIEnv, arr: JArray) -> JSize {
        (&*(arr as *const Vec<u8>)).len() as JSize
    }
    unsafe extern "system" fn m_new_arr(_env: *mut JNIEnv, len: JSize) -> JByteArray {
        Box::into_raw(Box::new(vec![0u8; len as usize])) as JByteArray
    }
    unsafe extern "system" fn m_get_arr(
        _env: *mut JNIEnv,
        arr: JByteArray,
        start: JSize,
        len: JSize,
        buf: *mut JByte,
    ) {
        let v = &*(arr as *const Vec<u8>);
        std::ptr::copy_nonoverlapping(v.as_ptr().add(start as usize), buf as *mut u8, len as usize);
    }
    unsafe extern "system" fn m_set_arr(
        _env: *mut JNIEnv,
        arr: JByteArray,
        start: JSize,
        len: JSize,
        buf: *const JByte,
    ) {
        let v = &mut *(arr as *mut Vec<u8>);
        std::ptr::copy_nonoverlapping(buf as *const u8, v.as_mut_ptr().add(start as usize), len as usize);
    }

    let mut table = JniNativeTable {
        slots: [std::ptr::null(); 233],
    };
    table.slots[167] = m_new_str as *const c_void;
    table.slots[169] = m_get_str as *const c_void;
    table.slots[170] = m_rel_str as *const c_void;
    table.slots[171] = m_arr_len as *const c_void;
    table.slots[176] = m_new_arr as *const c_void;
    table.slots[200] = m_get_arr as *const c_void;
    table.slots[208] = m_set_arr as *const c_void;
    let mut env_ptr: JNIEnv = &table as *const JniNativeTable;
    let env: *mut JNIEnv = &mut env_ptr as *mut JNIEnv;

    let keys = [
        "neck_length",
        "neck_size",
        "shoulder_height",
        "shoulder_width",
        "chest_measurement",
        "waist_size",
        "arm_size",
        "arm_length",
        "thigh_size",
        "calf_size",
        "leg_length",
    ];

    for (cid, label, exp_vals, exp_head) in expected {
        let (_idx, orig_rec) = find_appearance_record(&pa_bytes, cid).unwrap().unwrap();
        // Verify reserved head-scale nibbles at bits 44, 48, 52 match spec
        let p_orig = &orig_rec[8..60];
        assert_eq!(read_bits_le(p_orig, 44, 4), exp_head[0], "{} FID19", label);
        assert_eq!(read_bits_le(p_orig, 48, 4), exp_head[1], "{} FID20", label);
        assert_eq!(read_bits_le(p_orig, 52, 4), exp_head[2], "{} FID21", label);

        // 1. Verify nativeDecodeAppearance returns exact 11 eFHUB proportions
        let j_pa = Box::into_raw(Box::new(pa_bytes.clone())) as JByteArray;
        let dec_ptr = unsafe {
            Java_org_efootballrevival_runtimeprobe_HayoNative_nativeDecodeAppearance(
                env,
                std::ptr::null_mut(),
                j_pa,
                cid as i64,
            )
        };
        let dec_str = *unsafe { Box::from_raw(dec_ptr as *mut String) };
        let dec_v = parse_json(&dec_str).unwrap();
        assert_eq!(dec_v.get("ok").and_then(|v| v.as_bool()), Some(true));
        let fields = dec_v.get("fields").unwrap();
        assert_eq!(fields.as_object().unwrap().len(), 27, "Expected 26 scalar + hair_color_rgb6");
        for (k, exp) in keys.iter().zip(exp_vals.iter()) {
            assert_eq!(
                fields.get(k).and_then(|v| v.as_u64()),
                Some(*exp as u64),
                "{} ({}) field '{}' mismatch",
                label,
                cid,
                k
            );
        }

        // 2. Patch all 11 body proportions via nativePatchAppearance (including 0 and 14 boundaries)
        let patch_json = r#"{"neck_length":0,"neck_size":14,"shoulder_height":1,"shoulder_width":13,"chest_measurement":2,"waist_size":12,"arm_size":3,"arm_length":11,"thigh_size":4,"calf_size":10,"leg_length":14}"#;
        let j_patch = Box::into_raw(Box::new(patch_json.to_string())) as JString;
        let patched_arr = unsafe {
            Java_org_efootballrevival_runtimeprobe_HayoNative_nativePatchAppearance(
                env,
                std::ptr::null_mut(),
                j_pa,
                cid as i64,
                j_patch,
            )
        };
        assert!(!patched_arr.is_null(), "nativePatchAppearance failed for {}", label);
        let patched_pa = *unsafe { Box::from_raw(patched_arr as *mut Vec<u8>) };
        let _ = unsafe { Box::from_raw(j_patch as *mut String) };

        // Verify ONLY bits 0..43 changed; reserved bits 44..55 AND all bytes [0..8] + [15..64] are 100% preserved!
        let (_idx2, new_rec) = find_appearance_record(&patched_pa, cid).unwrap().unwrap();
        assert_eq!(&new_rec[0..8], &orig_rec[0..8], "{} CID altered", label);
        assert_eq!(&new_rec[15..64], &orig_rec[15..64], "{} bytes 15..64 altered", label);
        let p_new = &new_rec[8..60];
        assert_eq!(read_bits_le(p_new, 44, 4), exp_head[0], "{} reserved bit 44..47 altered!", label);
        assert_eq!(read_bits_le(p_new, 48, 4), exp_head[1], "{} reserved bit 48..51 altered!", label);
        assert_eq!(read_bits_le(p_new, 52, 4), exp_head[2], "{} reserved bit 52..55 altered!", label);

        // Re-decode via JNI and confirm exact new values + preserved appearance fields
        let j_pa2 = Box::into_raw(Box::new(patched_pa)) as JByteArray;
        let dec2_ptr = unsafe {
            Java_org_efootballrevival_runtimeprobe_HayoNative_nativeDecodeAppearance(
                env,
                std::ptr::null_mut(),
                j_pa2,
                cid as i64,
            )
        };
        let dec2_v = parse_json(&*unsafe { Box::from_raw(dec2_ptr as *mut String) }).unwrap();
        let f2 = dec2_v.get("fields").unwrap();
        let expected_patched: [u64; 11] = [0, 14, 1, 13, 2, 12, 3, 11, 4, 10, 14];
        for (k, exp) in keys.iter().zip(expected_patched.iter()) {
            assert_eq!(f2.get(k).and_then(|v| v.as_u64()), Some(*exp));
        }
        assert_eq!(f2.get("skin_color"), fields.get("skin_color"));
        assert_eq!(f2.get("hairstyle_id"), fields.get("hairstyle_id"));
        assert_eq!(f2.get("hair_color_rgb6"), fields.get("hair_color_rgb6"));

        // 3. Reject out-of-range value 15 via JNI
        let j_bad = Box::into_raw(Box::new(r#"{"leg_length":15}"#.to_string())) as JString;
        let bad_arr = unsafe {
            Java_org_efootballrevival_runtimeprobe_HayoNative_nativePatchAppearance(
                env,
                std::ptr::null_mut(),
                j_pa,
                cid as i64,
                j_bad,
            )
        };
        assert!(bad_arr.is_null(), "Expected leg_length=15 to be rejected");
        let err_ptr = unsafe {
            Java_org_efootballrevival_runtimeprobe_HayoNative_nativeGetLastError(
                env,
                std::ptr::null_mut(),
            )
        };
        let err_str = *unsafe { Box::from_raw(err_ptr as *mut String) };
        assert!(err_str.contains("out of valid range"), "Unexpected error: {}", err_str);

        let _ = unsafe { Box::from_raw(j_bad as *mut String) };
        let _ = unsafe { Box::from_raw(j_pa as *mut Vec<u8>) };
        let _ = unsafe { Box::from_raw(j_pa2 as *mut Vec<u8>) };
    }
}
