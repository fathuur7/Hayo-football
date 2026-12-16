use std::collections::BTreeMap;
use std::path::PathBuf;
use std::process::Command;
use std::time::Instant;

use hayo_assets::cpk_utf::{
    decode_utf, decode_wesys, encode_utf_like, read_cpk_aliases, utf_rows, wesys_like, CpkArchive,
    CPK_FILENAME_CONV_CSV,
};
use hayo_assets::portraits::{extract_portrait_png, texture_rgba, PortraitStore};
use hayo_crypto::sha256::sha256_hex;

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

fn decrypted_modules_dir() -> PathBuf {
    work_dir().join("decrypted_modules")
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
fn test_portraits_golden_parity_and_benchmark() {
    let assets_dir = modified_assets_dir();
    let dec_dir = decrypted_modules_dir();
    let cases = [
        (
            "BGRA 184x256 (pc9263)",
            assets_dir.join("pc9263_mobile_and.utoc"),
            assets_dir.join("pc9263_mobile_and.ucas"),
            "0300_476_b02.uasset",
            184u32,
            256u32,
        ),
        (
            "ETC2_RGBA 128x128 unlinked (pc9264)",
            assets_dir.join("pc9264_mobile_and.utoc"),
            assets_dir.join("pc9264_mobile_and.ucas"),
            "105896445274201",
            128u32,
            128u32,
        ),
        (
            "ETC2_RGBA 128x128 linked (pc9267)",
            assets_dir.join("pc9267_mobile_and.utoc"),
            assets_dir.join("pc9267_mobile_and.ucas"),
            "176104",
            128u32,
            128u32,
        ),
    ];

    let has_py_modules = dec_dir.join("editor_etc2.pyc").is_file()
        && dec_dir.join("editor_portraits.pyc").is_file();
    let py_bin = find_python();

    for (label, up, cp, pid, exp_w, exp_h) in &cases {
        if !up.is_file() || !cp.is_file() {
            eprintln!(
                "Skipping portrait test {}: {} / {} not present (set HAYO_WORK_DIR to run proprietary asset parity tests)",
                label,
                up.display(),
                cp.display()
            );
            continue;
        }

        let store = PortraitStore::open(up, cp).unwrap();
        assert!(store.encrypted, "{} must be encrypted", label);
        let cands = store.lookup_entry_names(pid);
        assert!(!cands.is_empty(), "{} lookup returned empty for {}", label, pid);
        let entry_name = &cands[0];
        let chunk_idx = store.entries[entry_name];
        let raw_chunk = store.read_chunk(chunk_idx).unwrap();
        let (w, h, rgba) = texture_rgba(&raw_chunk).unwrap();
        assert_eq!((w, h), (*exp_w, *exp_h), "dimensions mismatch for {}", label);
        assert_eq!(rgba.len(), (w * h * 4) as usize);

        let png = extract_portrait_png(up, cp, pid).unwrap();
        assert_eq!(&png[..8], b"\x89PNG\r\n\x1a\n");

        if !has_py_modules {
            eprintln!(
                "Skipping Python portrait parity cross-check for {}: {} missing editor_etc2.pyc/editor_portraits.pyc (set HAYO_WORK_DIR)",
                label,
                dec_dir.display()
            );
            continue;
        }
        let Some(ref py) = py_bin else {
            eprintln!(
                "Skipping Python portrait parity cross-check for {}: python not found on PATH",
                label
            );
            continue;
        };

        // Compare raw decrypted chunk SHA-256 and decoded RGBA pixel SHA-256 bit-for-bit against CPython!
        let py_script = r#"import sys, marshal, types, hashlib, zlib
from pathlib import Path
dec_dir = Path(sys.argv[1])
utoc = sys.argv[2]
entry_name = sys.argv[3]
exp_w = int(sys.argv[4])
exp_h = int(sys.argv[5])
def load_pyc(n):
    p = dec_dir / f'{n}.pyc'
    c = marshal.loads(p.read_bytes()[16:])
    m = types.ModuleType(n); sys.modules[n] = m; exec(c, m.__dict__); return m
load_pyc('editor_etc2')
ep = load_pyc('editor_portraits')
st = ep.Store(utoc)
raw = st.read(st.entries[entry_name])
png = ep.texture_png(raw)
pos = 8; idat = bytearray()
while pos < len(png):
    ln = int.from_bytes(png[pos:pos+4], 'big')
    tag = png[pos+4:pos+8]; data = png[pos+8:pos+8+ln]; pos += 12 + ln
    if tag == b'IDAT': idat.extend(data)
scan = zlib.decompress(bytes(idat))
stride = exp_w * 4 + 1
rgba = b''.join(scan[y*stride+1:(y+1)*stride] for y in range(exp_h))
print(hashlib.sha256(raw).hexdigest(), hashlib.sha256(rgba).hexdigest(), len(st.entries))
"#;
        let out = Command::new(py)
            .env("PYTHONDONTWRITEBYTECODE", "1")
            .arg("-B")
            .arg("-c")
            .arg(py_script)
            .arg(&dec_dir)
            .arg(up)
            .arg(entry_name)
            .arg(exp_w.to_string())
            .arg(exp_h.to_string())
            .output()
            .expect("python");
        assert!(
            out.status.success(),
            "Python portrait check failed for {}: {}",
            label,
            String::from_utf8_lossy(&out.stderr)
        );
        let line = String::from_utf8_lossy(&out.stdout);
        let parts: Vec<&str> = line.trim().split_whitespace().collect();
        assert_eq!(parts[0], sha256_hex(&raw_chunk), "Decrypted uasset chunk mismatch on {}", label);
        assert_eq!(parts[1], sha256_hex(&rgba), "Decoded RGBA pixels mismatch on {}", label);
        assert_eq!(parts[2].parse::<usize>().unwrap(), store.entries.len(), "Directory count mismatch on {}", label);
    }

    // Benchmark Python vs Rust portrait extraction on pc9267 (176104, encrypted + zlib + ETC2_RGBA -> PNG)
    let utoc67 = assets_dir.join("pc9267_mobile_and.utoc");
    let ucas67 = assets_dir.join("pc9267_mobile_and.ucas");
    if !utoc67.is_file() || !ucas67.is_file() {
        eprintln!(
            "Skipping pc9267 portrait benchmark: {} / {} not present (set HAYO_WORK_DIR)",
            utoc67.display(),
            ucas67.display()
        );
        return;
    }

    // Warm store cache once
    let _ = extract_portrait_png(&utoc67, &ucas67, "176104").unwrap();
    let iters = 30usize;
    let t0 = Instant::now();
    for _ in 0..iters {
        let png = extract_portrait_png(&utoc67, &ucas67, "176104").unwrap();
        assert!(png.len() > 1000);
    }
    let rust_warm_ms = t0.elapsed().as_secs_f64() * 1000.0 / iters as f64;

    let t1 = Instant::now();
    for _ in 0..10 {
        let st = PortraitStore::open(&utoc67, &ucas67).unwrap();
        let raw = st.read_chunk(st.entries["Assets/ui/Data/Thumbnail/Player/176104_.uasset"]).unwrap();
        let _png = hayo_assets::portraits::texture_png(&raw).unwrap();
    }
    let rust_cold_ms = t1.elapsed().as_secs_f64() * 1000.0 / 10.0;

    if !has_py_modules {
        eprintln!(
            "Skipping Python pc9267 portrait benchmark: {} missing decrypted .pyc modules (set HAYO_WORK_DIR)",
            dec_dir.display()
        );
        return;
    }
    let Some(ref py) = py_bin else {
        eprintln!("Skipping Python pc9267 portrait benchmark: python not found on PATH");
        return;
    };

    let py_bench = r#"
import sys, marshal, types, time
from pathlib import Path
dec_dir = Path(sys.argv[1])
u = sys.argv[2]
def load_pyc(n):
    p = dec_dir / f'{n}.pyc'
    c = marshal.loads(p.read_bytes()[16:])
    m = types.ModuleType(n); sys.modules[n] = m; exec(c, m.__dict__); return m
load_pyc('editor_etc2')
ep = load_pyc('editor_portraits')
st = ep.Store(u)
idx = st.entries['Assets/ui/Data/Thumbnail/Player/176104_.uasset']
t0 = time.perf_counter()
for _ in range(10):
    _ = ep.texture_png(st.read(idx))
warm = (time.perf_counter() - t0) * 1000.0 / 10.0
t1 = time.perf_counter()
for _ in range(5):
    s2 = ep.Store(u)
    _ = ep.texture_png(s2.read(s2.entries['Assets/ui/Data/Thumbnail/Player/176104_.uasset']))
cold = (time.perf_counter() - t1) * 1000.0 / 5.0
print(f'{warm:.3f} {cold:.3f}')
"#;
    let out = Command::new(py)
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .arg("-B")
        .arg("-c")
        .arg(py_bench)
        .arg(&dec_dir)
        .arg(&utoc67)
        .output()
        .expect("python");
    assert!(out.status.success(), "py portrait bench err: {}", String::from_utf8_lossy(&out.stderr));
    let s = String::from_utf8_lossy(&out.stdout);
    let parts: Vec<&str> = s.trim().split_whitespace().collect();
    let py_warm_ms: f64 = parts[0].parse().unwrap();
    let py_cold_ms: f64 = parts[1].parse().unwrap();

    println!(
        "[BENCH editor_portraits pc9267 176104 ETC2_RGBA 128x128->PNG] warm: Python={:.3}ms Rust={:.3}ms ({:.1}x) | cold: Python={:.3}ms Rust={:.3}ms ({:.1}x)",
        py_warm_ms,
        rust_warm_ms,
        py_warm_ms / rust_warm_ms.max(1e-6),
        py_cold_ms,
        rust_cold_ms,
        py_cold_ms / rust_cold_ms.max(1e-6),
    );
}

#[test]
fn test_cpk_utf_wesys_aliases_and_repack_parity() {
    let cpk_path = modified_assets_dir().join("merged_dt870_mobile_and.cpk");
    if !cpk_path.is_file() {
        eprintln!(
            "Skipping CPK parity test: {} not present (set HAYO_WORK_DIR to run proprietary asset parity tests)",
            cpk_path.display()
        );
        return;
    }

    let aliases = read_cpk_aliases(&cpk_path).expect("read_cpk_aliases");
    assert_eq!(aliases.len(), 9);
    assert_eq!(aliases.get("88046292734664").map(String::as_str), Some("37576"));
    assert_eq!(aliases.get("88046312750111").map(String::as_str), Some("56321"));
    assert_eq!(aliases.get("89136418985303").map(String::as_str), Some("4522"));

    // Verify full CPK parse + WESYS decode + wesys_like roundtrip + CPK repack roundtrip
    let cpk = CpkArchive::from_file(&cpk_path).expect("CpkArchive::from_file");
    let raw_csv = cpk.read_member_raw(CPK_FILENAME_CONV_CSV).unwrap();
    let (plain_csv, meta) = decode_wesys(raw_csv).unwrap();
    assert!(meta.is_wesys);
    let re_wesys = wesys_like(raw_csv, &plain_csv).unwrap();
    let (re_plain, _) = decode_wesys(&re_wesys).unwrap();
    assert_eq!(re_plain, plain_csv);

    // @UTF encode_utf_like roundtrip on CPK header table
    let hdr_len = u64::from_le_bytes(cpk.raw[8..16].try_into().unwrap()) as usize;
    let orig_hdr_utf = &cpk.raw[16..16 + hdr_len];
    let dec_hdr = decode_utf(orig_hdr_utf).unwrap();
    let enc_hdr = encode_utf_like(orig_hdr_utf, &dec_hdr).unwrap();
    assert_eq!(enc_hdr, orig_hdr_utf);
    let tbl = utf_rows(&enc_hdr).unwrap();
    assert_eq!(tbl.rows.len(), 1);

    // Repack CPK with an appended synthetic alias line and re-read it with both Rust and CPython!
    let mut modified_csv = plain_csv.clone();
    if !modified_csv.ends_with(b"\n") {
        modified_csv.extend_from_slice(b"\r\n");
    }
    modified_csv.extend_from_slice(b"99999999999999_,4522_\r\n");
    let mut updates = BTreeMap::new();
    updates.insert(CPK_FILENAME_CONV_CSV.to_string(), modified_csv);
    let repacked = cpk.repack_with_updates(&updates).expect("repack_with_updates");
    let cpk2 = CpkArchive::parse(repacked.clone()).expect("reparse repacked CPK");
    let csv2 = cpk2.read_member_decoded(CPK_FILENAME_CONV_CSV).unwrap();
    let aliases2 = hayo_assets::cpk_utf::parse_alias_csv(&String::from_utf8_lossy(&csv2));
    assert_eq!(aliases2.len(), 10);
    assert_eq!(aliases2.get("99999999999999").map(String::as_str), Some("4522"));

    // Cross-verify repacked CPK is readable by CPython editor_image_aliases.aliases()!
    let alias_pyc = decrypted_modules_dir().join("editor_image_aliases.pyc");
    if !alias_pyc.is_file() {
        eprintln!(
            "Skipping Python CPK cross-check: {} not present (set HAYO_WORK_DIR)",
            alias_pyc.display()
        );
        return;
    }
    let Some(py) = find_python() else {
        eprintln!("Skipping Python CPK cross-check: python not found on PATH");
        return;
    };

    let tmp_cpk_buf = std::env::temp_dir().join("hayo_test_repacked.cpk");
    let tmp_cpk = tmp_cpk_buf.as_path();
    std::fs::write(tmp_cpk, &repacked).unwrap();
    let py_check = r#"import sys, marshal, types
from pathlib import Path
p = Path(sys.argv[1])
c = marshal.loads(p.read_bytes()[16:])
m = types.ModuleType('editor_image_aliases'); sys.modules['editor_image_aliases'] = m; exec(c, m.__dict__)
a = m.aliases(sys.argv[2])
assert len(a) == 10 and a['99999999999999'] == '4522' and a['89136418985303'] == '4522', a
print('CPK_PY_OK', len(a))
"#;
    let out = Command::new(py)
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .arg("-B")
        .arg("-c")
        .arg(py_check)
        .arg(&alias_pyc)
        .arg(tmp_cpk)
        .output()
        .expect("python");
    let _ = std::fs::remove_file(tmp_cpk);
    assert!(
        out.status.success(),
        "Python CPK verify failed: {}",
        String::from_utf8_lossy(&out.stderr)
    );
    assert!(String::from_utf8_lossy(&out.stdout).contains("CPK_PY_OK 10"));
}
