use std::path::PathBuf;
use std::process::Command;
use std::time::Instant;

use hayo_crypto::aes::Aes256;
use hayo_crypto::hashes::{blake3_256, city64};
use hayo_crypto::kfa::{decrypt_kfa, encrypt_kfa};
use hayo_crypto::msgpack;
use hayo_crypto::pes_msg::{
    decode_message, decode_message_json, decrypt_body, encode_message, encode_message_json,
    encrypt_body, encrypt_body_with_iv,
};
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

fn gateway_tools_dir() -> PathBuf {
    if let Ok(v) = std::env::var("HAYO_GATEWAY_TOOLS_DIR") {
        if !v.trim().is_empty() {
            return PathBuf::from(v);
        }
    }
    repo_root().join("gateway-backend").join("tools")
}

fn find_reference_decrypted_dir() -> Option<PathBuf> {
    if let Ok(v) = std::env::var("HAYO_REFERENCE_DIR") {
        if !v.trim().is_empty() {
            let p = PathBuf::from(v);
            if p.is_dir() {
                return Some(p);
            }
        }
    }
    let wd = work_dir();
    let candidates = [
        wd.join("outputs").join("reference").join("decrypted"),
        wd.join("gw")
            .join("assets")
            .join("gateway-release")
            .join("outputs")
            .join("reference")
            .join("decrypted"),
    ];
    candidates.into_iter().find(|p| p.is_dir())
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

fn to_hex(b: &[u8]) -> String {
    let mut s = String::with_capacity(b.len() * 2);
    for &x in b {
        use std::fmt::Write;
        let _ = write!(&mut s, "{:02x}", x);
    }
    s
}

#[test]
fn test_diy_hashes_golden_parity_with_cpython() {
    // Ground-truth vectors measured directly from decrypted_modules/diy_hashes.pyc
    let cases: &[(&str, Vec<u8>, u64, &str)] = &[
        ("empty", vec![], 0x9ae16a3b2f90404f, "af1349b9f5f9a1a6a0404dea36dcc9499bcb25c9adc112b7cc9a93cae41f3262"),
        ("1B", b"a".to_vec(), 0xb3454265b6df75e3, "17762fddd969a453925d65717ac3eea21320b66b54342fde15128d6caf21215f"),
        ("3B", b"abc".to_vec(), 0x24a5b3a074e7f369, "6437b3ac38465133ffb63b75273a8db548c558465d79db03fd359c6cd5bd9d85"),
        ("4B", b"abcd".to_vec(), 0x1a5502de4a1f8101, "8c9c9881805d1a847102d7a42e58b990d088dd88a84f7314d71c838107571f2b"),
        ("7B", b"abcdefg".to_vec(), 0x3c40c92b1ccb7355, "e2d18d70db12705e1845faf500de1198a5ba1483729d97936f1d2b760968312e"),
        ("8B", b"abcdefgh".to_vec(), 0xfee9d22990c82909, "ddaa2ac30a98655962979019e43538326ad7bef0da0e6ac2f3e51fb3513a5cda"),
        ("16B", b"0123456789abcdef".to_vec(), 0x54b961e5dc834067, "b8f6b168214bf501f5a4b84bff9e105cc5c1f3851b798dcb55ffe887391e84b0"),
        ("17B", b"0123456789abcdefg".to_vec(), 0xa6ddff87a449d24a, "dd0bee32447e72c02cf2f75f554c077af4ab75caf2ce9c011fdcc50a4f45f185"),
        ("32B", (0u8..32).collect(), 0x1a9d8199972cdf49, "e528e95798037df410543d9f31e396ecdd458d71b157d6014398bae32fb56c65"),
        ("33B", (0u8..33).collect(), 0x46e1378cbc22daba, "4f4e6c1dffd3a6c9959876d15aa96b5fb0da8632b995f6ca2e30503f2829fa29"),
        ("64B", (0u8..64).collect(), 0xe99ab80f5ec7dca5, "4eed7141ea4a5cd4b788606bd23f46e212af9cacebacdc7d1f4c6dc7f2511b98"),
        ("65B", (0u8..65).collect(), 0xac589c990483dd2e, "de1e5fa0be70df6d2be8fffd0e99ceaa8eb6e8c93a63f2d8d1c30ecb6b263dee"),
        ("128B", (0u8..128).collect(), 0x10b153630af1f395, "f17e570564b26578c33bb7f44643f539624b05df1a76c81f30acd548c44b45ef"),
        ("257B", (0usize..257).map(|i| (i & 0xFF) as u8).collect(), 0xac873a2e7a510737, "a94001a9ea93ef4ca93b6807a5fd6287e1569047f5aee677bf5113d45370b7d7"),
        ("3000B", (0usize..3000).map(|i| ((i * 37 + 13) & 0xFF) as u8).collect(), 0x0ce5151897b2f821, "a80437b16194695f5f5dfb7e51107f76955f99d792fcaf4f9dd34de21f654e4e"),
    ];
    for (label, data, exp_c64, exp_b3) in cases {
        let got_c64 = city64(data);
        assert_eq!(got_c64, *exp_c64, "city64 mismatch on {}", label);
        let got_b3 = to_hex(&blake3_256(data));
        assert_eq!(got_b3, *exp_b3, "blake3 mismatch on {}", label);
    }
}

#[test]
fn test_kfa_decrypt_and_python_interop() {
    let pt = b"HAYO_FOOTBALL_KFA_TEST_PAYLOAD_0123456789ABCDEF";
    let iv = [0x01, 0x23, 0x45, 0x67, 0x89, 0xAB, 0xCD, 0xEF, 0x10, 0x20, 0x30, 0x40];
    for aad_variant in ["/assets/pc3700.utoc", "assets/pc3700.utoc", ""] {
        let kfa = encrypt_kfa([0; 8], iv, [0; 4], aad_variant, pt).unwrap();
        let dec = decrypt_kfa(&kfa, "assets/pc3700.utoc").unwrap();
        assert_eq!(dec, pt);
    }

    // Tampered ciphertext must fail GCM tag verification
    let mut bad = encrypt_kfa([0; 8], iv, [0; 4], "/x/y.bin", pt).unwrap();
    bad[34] ^= 0x80;
    assert!(decrypt_kfa(&bad, "x/y.bin").is_err());

    // Live cross-check against Python kipas_sync.decrypt_kfa
    let tools_dir = gateway_tools_dir();
    let kipas_py = tools_dir.join("kipas_sync.py");
    if kipas_py.is_file() {
        if let Some(py) = find_python() {
            let kfa_hex = to_hex(&encrypt_kfa([1, 2, 3, 4, 5, 6, 7, 8], iv, [9, 10, 11, 12], "/common/test.bin", pt).unwrap());
            let script = r#"import sys
sys.path.insert(0, sys.argv[1])
import kipas_sync
if getattr(kipas_sync, 'AESGCM', None) is None:
    print('SKIP_NO_CRYPTOGRAPHY')
else:
    pt = kipas_sync.decrypt_kfa(bytes.fromhex(sys.argv[2]), 'common/test.bin')
    print(pt.decode('ascii'))
"#;
            let out = Command::new(py)
                .env("PYTHONDONTWRITEBYTECODE", "1")
                .arg("-B")
                .arg("-c")
                .arg(script)
                .arg(&tools_dir)
                .arg(&kfa_hex)
                .output()
                .expect("python");
            assert!(out.status.success(), "python stderr: {}", String::from_utf8_lossy(&out.stderr));
            let stdout = String::from_utf8_lossy(&out.stdout);
            let trimmed = stdout.trim();
            if trimmed == "SKIP_NO_CRYPTOGRAPHY" {
                eprintln!("Skipping Python kipas_sync KFA interop: Python 'cryptography' package not installed");
            } else {
                assert_eq!(trimmed, std::str::from_utf8(pt).unwrap());
            }
        } else {
            eprintln!("Skipping Python kipas_sync KFA interop: python not found on PATH");
        }
    }
}

#[test]
fn test_pes_msg_corpus_parity_and_benchmark() {
    // Pure unit check: JSON -> encode_message_json -> decode_message_json roundtrip
    let sample_json = r#"{"cmd":"CMD_LOGIN","uid":12345678,"ok":true,"tags":["mu08","hayo"],"nested":{"a":-42,"b":null}}"#;
    let enc_req = encode_message_json(sample_json, false).expect("encode_message_json req");
    let dec_req_json = decode_message_json(&enc_req).expect("decode_message_json req");
    assert_eq!(dec_req_json, sample_json);

    // Pure unit check: AES-256-ECB roundtrip with editor_portraits key
    let port_key: [u8; 32] = [
        0x45, 0x52, 0xd4, 0x50, 0x05, 0xdf, 0xe9, 0x49,
        0x64, 0x89, 0x3f, 0x49, 0x25, 0xec, 0x74, 0x7d,
        0x3d, 0x59, 0x14, 0x01, 0xe0, 0x60, 0xed, 0x8b,
        0x3d, 0x58, 0xbe, 0x57, 0x21, 0xc8, 0x12, 0x95,
    ];
    let pt32: Vec<u8> = (0u8..32).collect();
    let ct32 = Aes256::new(&port_key).ecb_encrypt(&pt32).unwrap();
    assert_eq!(Aes256::new(&port_key).ecb_decrypt(&ct32).unwrap(), pt32);

    let Some(ref_dir) = find_reference_decrypted_dir() else {
        eprintln!(
            "Skipping pes_msg corpus parity test: reference decrypted captures not present (set HAYO_WORK_DIR)"
        );
        return;
    };

    let files = [
        "004_gate_CMD_LOGIN_resp.txt",
        "071_gate_CMD_GET_EVENT_LIST_AND_LOG_resp.txt",
        "093_gate_CMD_GET_MYCLUB_PACK_LIST_resp.txt",
        "212_gate_CMD_ZIRU_GET_VSCOM_GAME_RESULT_TEMPLATE_resp.txt",
    ];

    for fname in &files {
        let p = ref_dir.join(fname);
        if !p.is_file() {
            eprintln!(
                "Skipping pes_msg corpus parity test: {} not present (set HAYO_WORK_DIR)",
                p.display()
            );
            return;
        }
        let raw = std::fs::read(&p).expect("read corpus");

        // 1. MsgPack decode & re-encode semantic parity + JSON serialization
        let val = msgpack::decode(&raw).unwrap_or_else(|e| panic!("{} decode err: {}", fname, e));
        let reenc = msgpack::encode(&val).expect("msgpack encode");
        let val2 = msgpack::decode(&reenc).expect("msgpack re-decode");
        assert_eq!(val, val2, "MsgPack roundtrip mismatch on {}", fname);

        // 2. pes_msg encrypt/decrypt roundtrip (both gzip and zlib)
        for use_gzip in [true, false] {
            let wire = encrypt_body(&raw, use_gzip).expect("encrypt_body");
            let dec_raw = decrypt_body(&wire).expect("decrypt_body");
            assert_eq!(dec_raw, raw, "pes_msg roundtrip mismatch on {} (gzip={})", fname, use_gzip);

            let dec_val = decode_message(&wire).expect("decode_message");
            assert_eq!(dec_val, val);

            let json = decode_message_json(&wire).expect("decode_message_json");
            assert!(json.starts_with('{') && json.ends_with('}'));
        }
    }

    // 3. Live cross-interop + benchmark vs CPython pes_msg on 004_gate_CMD_LOGIN_resp.txt
    let tools_dir = gateway_tools_dir();
    if !tools_dir.join("pes_msg.py").is_file() {
        eprintln!(
            "Skipping Python pes_msg interop: {} missing pes_msg.py",
            tools_dir.display()
        );
        return;
    }
    let Some(py) = find_python() else {
        eprintln!("Skipping Python pes_msg interop: python not found on PATH");
        return;
    };

    let login_path = ref_dir.join("004_gate_CMD_LOGIN_resp.txt");
    let login_raw = std::fs::read(&login_path).unwrap();
    let fixed_iv = [0xAAu8; 16];
    let rust_wire_gz = encrypt_body_with_iv(&login_raw, fixed_iv, true);
    let rust_wire_zl = encrypt_body_with_iv(&login_raw, fixed_iv, false);

    // Write rust wires to temp files inside scratch dir to avoid Windows cmdline length limit
    let tmp_dir_buf = std::env::temp_dir().join("hayo_rust_crypto_test");
    let tmp_dir = tmp_dir_buf.as_path();
    std::fs::create_dir_all(tmp_dir).unwrap();
    let rust_gz_path = tmp_dir.join("_test_rust_login_gz.bin");
    let rust_zl_path = tmp_dir.join("_test_rust_login_zl.bin");
    let py_gz_path = tmp_dir.join("_test_py_login_gz.bin");
    let py_zl_path = tmp_dir.join("_test_py_login_zl.bin");
    std::fs::write(&rust_gz_path, &rust_wire_gz).unwrap();
    std::fs::write(&rust_zl_path, &rust_wire_zl).unwrap();

    let py_script = r#"import sys, time, hashlib
from pathlib import Path
sys.path.insert(0, sys.argv[1])
try:
    import pes_msg, msgpack
except ImportError as e:
    print(f'SKIP_IMPORT {e}')
    raise SystemExit(0)
raw = Path(sys.argv[2]).read_bytes()
d_gz = pes_msg.decrypt_body(Path(sys.argv[3]).read_bytes())
d_zl = pes_msg.decrypt_body(Path(sys.argv[4]).read_bytes())
assert d_gz == raw, 'Python failed to decrypt Rust gzip body'
assert d_zl == raw, 'Python failed to decrypt Rust zlib body'
enc_gz = pes_msg.encrypt_body(raw, use_gzip=True)
enc_zl = pes_msg.encrypt_body(raw, use_gzip=False)
Path(sys.argv[5]).write_bytes(enc_gz)
Path(sys.argv[6]).write_bytes(enc_zl)
N = 20
t0 = time.perf_counter()
for _ in range(N):
    b = pes_msg.decrypt_body(enc_gz)
    obj = msgpack.unpackb(b, raw=False, strict_map_key=False)
t_dec = (time.perf_counter() - t0) * 1000.0 / N
t0 = time.perf_counter()
for _ in range(N):
    pb = msgpack.packb(obj, use_bin_type=True)
    _ = pes_msg.encrypt_body(pb, use_gzip=True)
t_enc = (time.perf_counter() - t0) * 1000.0 / N
print(f'PY_OK {t_dec:.3f} {t_enc:.3f} {hashlib.sha256(raw).hexdigest()}')
"#;
    let out = Command::new(py)
        .env("PYTHONDONTWRITEBYTECODE", "1")
        .arg("-B")
        .arg("-c")
        .arg(py_script)
        .arg(&tools_dir)
        .arg(&login_path)
        .arg(&rust_gz_path)
        .arg(&rust_zl_path)
        .arg(&py_gz_path)
        .arg(&py_zl_path)
        .output()
        .expect("python");
    assert!(
        out.status.success(),
        "Python pes_msg interop failed:\nstdout: {}\nstderr: {}",
        String::from_utf8_lossy(&out.stdout),
        String::from_utf8_lossy(&out.stderr)
    );
    let stdout = String::from_utf8_lossy(&out.stdout);
    if stdout.trim().starts_with("SKIP_IMPORT") {
        eprintln!("Skipping Python pes_msg interop: {}", stdout.trim());
        let _ = std::fs::remove_file(&rust_gz_path);
        let _ = std::fs::remove_file(&rust_zl_path);
        return;
    }
    let parts: Vec<&str> = stdout.trim().split_whitespace().collect();
    assert_eq!(parts[0], "PY_OK");
    let py_dec_ms: f64 = parts[1].parse().unwrap();
    let py_enc_ms: f64 = parts[2].parse().unwrap();
    assert_eq!(parts[3], sha256_hex(&login_raw));

    // Verify Rust decrypts Python-encrypted gzip & zlib bodies bit-for-bit!
    let py_gz = std::fs::read(&py_gz_path).unwrap();
    let py_zl = std::fs::read(&py_zl_path).unwrap();
    assert_eq!(decrypt_body(&py_gz).unwrap(), login_raw);
    assert_eq!(decrypt_body(&py_zl).unwrap(), login_raw);

    // Benchmark Rust full decode (AES-CBC + gzip + MsgPack) and encode (MsgPack + gzip + AES-CBC)
    let iters = 50usize;
    let mut last_val = msgpack::MsgValue::Nil;
    let t0 = Instant::now();
    for _ in 0..iters {
        last_val = decode_message(&py_gz).unwrap();
    }
    let rust_dec_ms = t0.elapsed().as_secs_f64() * 1000.0 / iters as f64;

    let t1 = Instant::now();
    for _ in 0..iters {
        let _ = encode_message(&last_val, true).unwrap();
    }
    let rust_enc_ms = t1.elapsed().as_secs_f64() * 1000.0 / iters as f64;

    println!(
        "[BENCH pes_msg 004_CMD_LOGIN 65404B] decode: Python={:.3}ms Rust={:.3}ms ({:.1}x) | encode: Python={:.3}ms Rust={:.3}ms ({:.1}x)",
        py_dec_ms,
        rust_dec_ms,
        py_dec_ms / rust_dec_ms.max(1e-6),
        py_enc_ms,
        rust_enc_ms,
        py_enc_ms / rust_enc_ms.max(1e-6),
    );

    // Cleanup temp scratch files
    let _ = std::fs::remove_file(&rust_gz_path);
    let _ = std::fs::remove_file(&rust_zl_path);
    let _ = std::fs::remove_file(&py_gz_path);
    let _ = std::fs::remove_file(&py_zl_path);
}
