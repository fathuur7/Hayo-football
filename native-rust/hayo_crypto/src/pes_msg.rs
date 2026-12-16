//! Konami `pes_msg` wire codec: `IV(16) || AES-256-CBC(PKCS7(gzip|zlib(msgpack)))`.
//!
//! Provenance (100% verified against `gw/assets/gateway-release/work/tools/pes_const.py`
//! and `pes_msg.py`):
//! - Key: `43740981523cdc171e71de2ccab1a5a9b86f4b833196c55facd4bd25846c33f5` (32 bytes)
//! - Requests use zlib (`use_gzip=false`); responses use gzip (`use_gzip=true`).

use std::sync::OnceLock;

use hayo_native::zlib_codec::{zlib_compress_fast, zlib_decompress};

use crate::aes::Aes256;
use crate::gzip::{gzip_compress, gzip_decompress};
use crate::msgpack::{decode as msgpack_decode, encode as msgpack_encode, MsgValue};

pub const PES_MSG_KEY_PROVENANCE: &str = "gw/assets/gateway-release/work/tools/pes_const.py::KEY_HEX";

/// Verified 32-byte AES-256-CBC key from `pes_const.py`.
pub const PES_MSG_KEY: [u8; 32] = [
    0x43, 0x74, 0x09, 0x81, 0x52, 0x3c, 0xdc, 0x17,
    0x1e, 0x71, 0xde, 0x2c, 0xca, 0xb1, 0xa5, 0xa9,
    0xb8, 0x6f, 0x4b, 0x83, 0x31, 0x96, 0xc5, 0x5f,
    0xac, 0xd4, 0xbd, 0x25, 0x84, 0x6c, 0x33, 0xf5,
];

const MAX_DECOMPRESSED_BYTES: usize = 32 * 1024 * 1024;

#[cfg(windows)]
fn os_random_16() -> Result<[u8; 16], String> {
    #[link(name = "bcrypt")]
    extern "system" {
        fn BCryptGenRandom(
            h_algorithm: *mut std::ffi::c_void,
            pb_buffer: *mut u8,
            cb_buffer: u32,
            dw_flags: u32,
        ) -> i32;
    }
    const BCRYPT_USE_SYSTEM_PREFERRED_RNG: u32 = 0x0000_0002;
    let mut buf = [0u8; 16];
    let status = unsafe {
        BCryptGenRandom(
            std::ptr::null_mut(),
            buf.as_mut_ptr(),
            buf.len() as u32,
            BCRYPT_USE_SYSTEM_PREFERRED_RNG,
        )
    };
    if status != 0 {
        return Err(format!("BCryptGenRandom failed with NTSTATUS 0x{:08x}", status));
    }
    Ok(buf)
}

#[cfg(unix)]
fn os_random_16() -> Result<[u8; 16], String> {
    use std::io::Read;
    let mut f = std::fs::File::open("/dev/urandom")
        .map_err(|e| format!("Failed opening /dev/urandom: {}", e))?;
    let mut buf = [0u8; 16];
    f.read_exact(&mut buf)
        .map_err(|e| format!("Failed reading /dev/urandom: {}", e))?;
    Ok(buf)
}

fn pes_cipher() -> &'static Aes256 {
    static CIPHER: OnceLock<Aes256> = OnceLock::new();
    CIPHER.get_or_init(|| Aes256::new(&PES_MSG_KEY))
}

/// Decrypt a `pes_msg` HTTP body (`IV(16) || AES-256-CBC(PKCS7(gzip|zlib|raw))`) to raw payload bytes.
pub fn decrypt_body(body: &[u8]) -> Result<Vec<u8>, String> {
    if body.len() < 32 {
        return Err(format!(
            "pes_msg body too short ({} bytes, need >= 32)",
            body.len()
        ));
    }
    let ct = &body[16..];
    if ct.len() % 16 != 0 {
        return Err(format!(
            "pes_msg ciphertext length {} is not a multiple of 16",
            ct.len()
        ));
    }
    let mut iv = [0u8; 16];
    iv.copy_from_slice(&body[..16]);

    let plain = pes_cipher().cbc_decrypt_pkcs7_lenient(&iv, ct)?;

    if plain.len() >= 2 && plain[0] == 0x1F && plain[1] == 0x8B {
        gzip_decompress(&plain, MAX_DECOMPRESSED_BYTES)
    } else if plain.len() >= 2 && plain[0] == 0x78 {
        zlib_decompress(&plain, MAX_DECOMPRESSED_BYTES)
    } else {
        Ok(plain)
    }
}

/// Encrypt raw payload bytes with an explicit 16-byte IV (deterministic for tests).
pub fn encrypt_body_with_iv(payload: &[u8], iv: [u8; 16], use_gzip: bool) -> Vec<u8> {
    let compressed = if use_gzip {
        gzip_compress(payload)
    } else {
        zlib_compress_fast(payload)
    };
    let ct = pes_cipher().cbc_encrypt_pkcs7(&iv, &compressed);
    let mut out = Vec::with_capacity(16 + ct.len());
    out.extend_from_slice(&iv);
    out.extend_from_slice(&ct);
    out
}

/// Encrypt raw payload bytes with a fresh CSPRNG 16-byte IV.
pub fn encrypt_body(payload: &[u8], use_gzip: bool) -> Result<Vec<u8>, String> {
    let iv = os_random_16()?;
    Ok(encrypt_body_with_iv(payload, iv, use_gzip))
}

/// Decrypt and MsgPack-unpack a `pes_msg` body.
pub fn decode_message(body: &[u8]) -> Result<MsgValue, String> {
    let raw = decrypt_body(body)?;
    msgpack_decode(&raw)
}

/// MsgPack-pack and encrypt a `MsgValue` into a `pes_msg` body.
pub fn encode_message(val: &MsgValue, use_gzip: bool) -> Result<Vec<u8>, String> {
    let raw = msgpack_encode(val)?;
    encrypt_body(&raw, use_gzip)
}

/// Decrypt, MsgPack-unpack, and serialize as ASCII-safe JSON string (for JNI `nativeDecodePesMsg`).
pub fn decode_message_json(body: &[u8]) -> Result<String, String> {
    let val = decode_message(body)?;
    Ok(val.to_json_string())
}

/// Parse JSON string, MsgPack-pack, and encrypt into a `pes_msg` body (for JNI `nativeEncodePesMsg`).
pub fn encode_message_json(json: &str, use_gzip: bool) -> Result<Vec<u8>, String> {
    let val = MsgValue::from_json_str(json)?;
    encode_message(&val, use_gzip)
}
