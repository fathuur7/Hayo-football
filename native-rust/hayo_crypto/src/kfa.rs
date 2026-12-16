//! `kipas_sync` `.kfa` (`KFASSET1`) AES-256-GCM asset decryptor.
//!
//! Provenance (100% verified against `kipas_sync.py`):
//! - Magic: `b"KFASSET1"` at `data[0..8]`
//! - Key: `672586502146ea2838d9e1a4ad61184e06e733dbbb8937191c2d56abf7af6e5c` (32 bytes)
//! - Nonce (IV): `data[16..28]` (12 bytes)
//! - Ciphertext + 16-byte GCM tag: `data[32..]`
//! - Candidate AADs tried in order: `data[0..32] || cand.as_bytes()` for
//!   `cand` in `["/" + stripped, stripped, asset_path, ""]`.

use std::sync::OnceLock;

use crate::aes::Aes256;

fn kipas_cipher() -> &'static Aes256 {
    static CIPHER: OnceLock<Aes256> = OnceLock::new();
    CIPHER.get_or_init(|| Aes256::new(&KIPAS_KEY))
}

pub const KIPAS_KEY_PROVENANCE: &str = "kipas_sync.py::KIPAS_KEY";

pub const KIPAS_KEY: [u8; 32] = [
    0x67, 0x25, 0x86, 0x50, 0x21, 0x46, 0xea, 0x28,
    0x38, 0xd9, 0xe1, 0xa4, 0xad, 0x61, 0x18, 0x4e,
    0x06, 0xe7, 0x33, 0xdb, 0xbb, 0x89, 0x37, 0x19,
    0x1c, 0x2d, 0x56, 0xab, 0xf7, 0xaf, 0x6e, 0x5c,
];

pub const KFA_MAGIC: &[u8; 8] = b"KFASSET1";

/// Decrypt a `KFASSET1` `.kfa` asset payload matching `kipas_sync.decrypt_kfa`.
pub fn decrypt_kfa(data: &[u8], asset_path: &str) -> Result<Vec<u8>, String> {
    if data.len() < 48 {
        return Err(format!("KFA payload too short ({} < 48 bytes)", data.len()));
    }
    if &data[0..8] != KFA_MAGIC {
        return Err("Invalid KFA magic (expected KFASSET1)".to_string());
    }
    let header = &data[0..32];
    let iv = &data[16..28];
    let ct_and_tag = &data[32..];

    let stripped = asset_path.trim_start_matches('/');
    let mut candidates: Vec<String> = Vec::with_capacity(4);
    for cand in [
        format!("/{}", stripped),
        stripped.to_string(),
        asset_path.to_string(),
        String::new(),
    ] {
        if !candidates.contains(&cand) {
            candidates.push(cand);
        }
    }

    let cipher = kipas_cipher();
    let mut aad = Vec::with_capacity(32 + asset_path.len() + 2);
    for cand in &candidates {
        aad.clear();
        aad.extend_from_slice(header);
        aad.extend_from_slice(cand.as_bytes());
        if let Ok(pt) = cipher.gcm_decrypt(iv, &aad, ct_and_tag) {
            return Ok(pt);
        }
    }

    Err(format!(
        "KFA AES-256-GCM decrypt failed for all {} candidate AADs (path={:?})",
        candidates.len(),
        asset_path
    ))
}

/// Encrypt a `KFASSET1` `.kfa` payload (helper for round-trip parity verification).
pub fn encrypt_kfa(
    header_flags: [u8; 8],
    iv: [u8; 12],
    header_tail: [u8; 4],
    aad_path: &str,
    plaintext: &[u8],
) -> Result<Vec<u8>, String> {
    let mut header = [0u8; 32];
    header[0..8].copy_from_slice(KFA_MAGIC);
    header[8..16].copy_from_slice(&header_flags);
    header[16..28].copy_from_slice(&iv);
    header[28..32].copy_from_slice(&header_tail);

    let mut aad = Vec::with_capacity(32 + aad_path.len());
    aad.extend_from_slice(&header);
    aad.extend_from_slice(aad_path.as_bytes());

    let cipher = kipas_cipher();
    let ct_and_tag = cipher.gcm_encrypt(&iv, &aad, plaintext)?;

    let mut out = Vec::with_capacity(32 + ct_and_tag.len());
    out.extend_from_slice(&header);
    out.extend_from_slice(&ct_and_tag);
    Ok(out)
}
