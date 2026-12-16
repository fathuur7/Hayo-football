//! Pure-Rust FIPS-197 AES-256 (ECB, CBC w/ PKCS#7, and NIST SP 800-38D GCM-256)
//! using compile-time generated T-tables (`TE0..TE3`, `TD0..TD3`).

const fn gf_mul(mut a: u8, mut b: u8) -> u8 {
    let mut p = 0u8;
    let mut i = 0;
    while i < 8 {
        if (b & 1) != 0 {
            p ^= a;
        }
        let hi = a & 0x80;
        a <<= 1;
        if hi != 0 {
            a ^= 0x1B;
        }
        b >>= 1;
        i += 1;
    }
    p
}

const fn gf_inv(a: u8) -> u8 {
    if a == 0 {
        return 0;
    }
    // a^254 in GF(2^8)
    let mut res = 1u8;
    let mut base = a;
    let mut exp = 254u8;
    while exp > 0 {
        if (exp & 1) != 0 {
            res = gf_mul(res, base);
        }
        base = gf_mul(base, base);
        exp >>= 1;
    }
    res
}

const fn make_sbox() -> [u8; 256] {
    let mut tbl = [0u8; 256];
    let mut i = 0usize;
    while i < 256 {
        let inv = gf_inv(i as u8);
        let s = inv
            ^ inv.rotate_left(1)
            ^ inv.rotate_left(2)
            ^ inv.rotate_left(3)
            ^ inv.rotate_left(4)
            ^ 0x63;
        tbl[i] = s;
        i += 1;
    }
    tbl
}

const fn make_inv_sbox(sbox: &[u8; 256]) -> [u8; 256] {
    let mut tbl = [0u8; 256];
    let mut i = 0usize;
    while i < 256 {
        tbl[sbox[i] as usize] = i as u8;
        i += 1;
    }
    tbl
}

const fn make_te0(sbox: &[u8; 256]) -> [u32; 256] {
    let mut tbl = [0u32; 256];
    let mut i = 0usize;
    while i < 256 {
        let s = sbox[i];
        let s2 = gf_mul(s, 2);
        let s3 = s2 ^ s;
        tbl[i] = ((s2 as u32) << 24) | ((s as u32) << 16) | ((s as u32) << 8) | (s3 as u32);
        i += 1;
    }
    tbl
}

const fn make_td0(inv_sbox: &[u8; 256]) -> [u32; 256] {
    let mut tbl = [0u32; 256];
    let mut i = 0usize;
    while i < 256 {
        let s = inv_sbox[i];
        let s0e = gf_mul(s, 0x0E);
        let s09 = gf_mul(s, 0x09);
        let s0d = gf_mul(s, 0x0D);
        let s0b = gf_mul(s, 0x0B);
        tbl[i] = ((s0e as u32) << 24) | ((s09 as u32) << 16) | ((s0d as u32) << 8) | (s0b as u32);
        i += 1;
    }
    tbl
}

const fn rot_table(src: &[u32; 256], shift: u32) -> [u32; 256] {
    let mut out = [0u32; 256];
    let mut i = 0usize;
    while i < 256 {
        out[i] = src[i].rotate_right(shift);
        i += 1;
    }
    out
}

static SBOX: [u8; 256] = make_sbox();
static INV_SBOX: [u8; 256] = make_inv_sbox(&SBOX);
static TE0: [u32; 256] = make_te0(&SBOX);
static TE1: [u32; 256] = rot_table(&TE0, 8);
static TE2: [u32; 256] = rot_table(&TE0, 16);
static TE3: [u32; 256] = rot_table(&TE0, 24);
static TD0: [u32; 256] = make_td0(&INV_SBOX);
static TD1: [u32; 256] = rot_table(&TD0, 8);
static TD2: [u32; 256] = rot_table(&TD0, 16);
static TD3: [u32; 256] = rot_table(&TD0, 24);

const RCON: [u8; 7] = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40];

#[inline(always)]
fn sub_word(w: u32) -> u32 {
    ((SBOX[((w >> 24) & 0xFF) as usize] as u32) << 24)
        | ((SBOX[((w >> 16) & 0xFF) as usize] as u32) << 16)
        | ((SBOX[((w >> 8) & 0xFF) as usize] as u32) << 8)
        | (SBOX[(w & 0xFF) as usize] as u32)
}

#[inline(always)]
fn inv_mix_word(w: u32) -> u32 {
    TD0[SBOX[((w >> 24) & 0xFF) as usize] as usize]
        ^ TD1[SBOX[((w >> 16) & 0xFF) as usize] as usize]
        ^ TD2[SBOX[((w >> 8) & 0xFF) as usize] as usize]
        ^ TD3[SBOX[(w & 0xFF) as usize] as usize]
}

/// Expanded AES-256 round keys (14 rounds = 15 x 4 words) for both encryption and decryption.
#[derive(Clone)]
pub struct Aes256 {
    enc_rk: [[u32; 4]; 15],
    dec_rk: [[u32; 4]; 15],
}

impl Aes256 {
    pub fn new(key: &[u8; 32]) -> Self {
        let mut w = [0u32; 60];
        for i in 0..8 {
            w[i] = u32::from_be_bytes([
                key[i * 4],
                key[i * 4 + 1],
                key[i * 4 + 2],
                key[i * 4 + 3],
            ]);
        }
        for i in 8..60 {
            let mut temp = w[i - 1];
            if i % 8 == 0 {
                temp = sub_word(temp.rotate_left(8)) ^ ((RCON[i / 8 - 1] as u32) << 24);
            } else if i % 8 == 4 {
                temp = sub_word(temp);
            }
            w[i] = w[i - 8] ^ temp;
        }

        let mut enc_rk = [[0u32; 4]; 15];
        for r in 0..15 {
            enc_rk[r] = [w[r * 4], w[r * 4 + 1], w[r * 4 + 2], w[r * 4 + 3]];
        }

        let mut dec_rk = [[0u32; 4]; 15];
        dec_rk[0] = enc_rk[14];
        dec_rk[14] = enc_rk[0];
        for r in 1..14 {
            let src = enc_rk[14 - r];
            dec_rk[r] = [
                inv_mix_word(src[0]),
                inv_mix_word(src[1]),
                inv_mix_word(src[2]),
                inv_mix_word(src[3]),
            ];
        }

        Self { enc_rk, dec_rk }
    }

    #[inline]
    pub fn encrypt_block(&self, block: &[u8; 16]) -> [u8; 16] {
        let mut s0 = u32::from_be_bytes([block[0], block[1], block[2], block[3]]) ^ self.enc_rk[0][0];
        let mut s1 = u32::from_be_bytes([block[4], block[5], block[6], block[7]]) ^ self.enc_rk[0][1];
        let mut s2 = u32::from_be_bytes([block[8], block[9], block[10], block[11]]) ^ self.enc_rk[0][2];
        let mut s3 = u32::from_be_bytes([block[12], block[13], block[14], block[15]]) ^ self.enc_rk[0][3];

        for r in 1..14 {
            let rk = &self.enc_rk[r];
            let t0 = TE0[((s0 >> 24) & 0xFF) as usize]
                ^ TE1[((s1 >> 16) & 0xFF) as usize]
                ^ TE2[((s2 >> 8) & 0xFF) as usize]
                ^ TE3[(s3 & 0xFF) as usize]
                ^ rk[0];
            let t1 = TE0[((s1 >> 24) & 0xFF) as usize]
                ^ TE1[((s2 >> 16) & 0xFF) as usize]
                ^ TE2[((s3 >> 8) & 0xFF) as usize]
                ^ TE3[(s0 & 0xFF) as usize]
                ^ rk[1];
            let t2 = TE0[((s2 >> 24) & 0xFF) as usize]
                ^ TE1[((s3 >> 16) & 0xFF) as usize]
                ^ TE2[((s0 >> 8) & 0xFF) as usize]
                ^ TE3[(s1 & 0xFF) as usize]
                ^ rk[2];
            let t3 = TE0[((s3 >> 24) & 0xFF) as usize]
                ^ TE1[((s0 >> 16) & 0xFF) as usize]
                ^ TE2[((s1 >> 8) & 0xFF) as usize]
                ^ TE3[(s2 & 0xFF) as usize]
                ^ rk[3];
            s0 = t0;
            s1 = t1;
            s2 = t2;
            s3 = t3;
        }

        let rk = &self.enc_rk[14];
        let o0 = (((SBOX[((s0 >> 24) & 0xFF) as usize] as u32) << 24)
            | ((SBOX[((s1 >> 16) & 0xFF) as usize] as u32) << 16)
            | ((SBOX[((s2 >> 8) & 0xFF) as usize] as u32) << 8)
            | (SBOX[(s3 & 0xFF) as usize] as u32))
            ^ rk[0];
        let o1 = (((SBOX[((s1 >> 24) & 0xFF) as usize] as u32) << 24)
            | ((SBOX[((s2 >> 16) & 0xFF) as usize] as u32) << 16)
            | ((SBOX[((s3 >> 8) & 0xFF) as usize] as u32) << 8)
            | (SBOX[(s0 & 0xFF) as usize] as u32))
            ^ rk[1];
        let o2 = (((SBOX[((s2 >> 24) & 0xFF) as usize] as u32) << 24)
            | ((SBOX[((s3 >> 16) & 0xFF) as usize] as u32) << 16)
            | ((SBOX[((s0 >> 8) & 0xFF) as usize] as u32) << 8)
            | (SBOX[(s1 & 0xFF) as usize] as u32))
            ^ rk[2];
        let o3 = (((SBOX[((s3 >> 24) & 0xFF) as usize] as u32) << 24)
            | ((SBOX[((s0 >> 16) & 0xFF) as usize] as u32) << 16)
            | ((SBOX[((s1 >> 8) & 0xFF) as usize] as u32) << 8)
            | (SBOX[(s2 & 0xFF) as usize] as u32))
            ^ rk[3];

        let mut out = [0u8; 16];
        out[0..4].copy_from_slice(&o0.to_be_bytes());
        out[4..8].copy_from_slice(&o1.to_be_bytes());
        out[8..12].copy_from_slice(&o2.to_be_bytes());
        out[12..16].copy_from_slice(&o3.to_be_bytes());
        out
    }

    #[inline]
    pub fn decrypt_block(&self, block: &[u8; 16]) -> [u8; 16] {
        let mut s0 = u32::from_be_bytes([block[0], block[1], block[2], block[3]]) ^ self.dec_rk[0][0];
        let mut s1 = u32::from_be_bytes([block[4], block[5], block[6], block[7]]) ^ self.dec_rk[0][1];
        let mut s2 = u32::from_be_bytes([block[8], block[9], block[10], block[11]]) ^ self.dec_rk[0][2];
        let mut s3 = u32::from_be_bytes([block[12], block[13], block[14], block[15]]) ^ self.dec_rk[0][3];

        for r in 1..14 {
            let rk = &self.dec_rk[r];
            let t0 = TD0[((s0 >> 24) & 0xFF) as usize]
                ^ TD1[((s3 >> 16) & 0xFF) as usize]
                ^ TD2[((s2 >> 8) & 0xFF) as usize]
                ^ TD3[(s1 & 0xFF) as usize]
                ^ rk[0];
            let t1 = TD0[((s1 >> 24) & 0xFF) as usize]
                ^ TD1[((s0 >> 16) & 0xFF) as usize]
                ^ TD2[((s3 >> 8) & 0xFF) as usize]
                ^ TD3[(s2 & 0xFF) as usize]
                ^ rk[1];
            let t2 = TD0[((s2 >> 24) & 0xFF) as usize]
                ^ TD1[((s1 >> 16) & 0xFF) as usize]
                ^ TD2[((s0 >> 8) & 0xFF) as usize]
                ^ TD3[(s3 & 0xFF) as usize]
                ^ rk[2];
            let t3 = TD0[((s3 >> 24) & 0xFF) as usize]
                ^ TD1[((s2 >> 16) & 0xFF) as usize]
                ^ TD2[((s1 >> 8) & 0xFF) as usize]
                ^ TD3[(s0 & 0xFF) as usize]
                ^ rk[3];
            s0 = t0;
            s1 = t1;
            s2 = t2;
            s3 = t3;
        }

        let rk = &self.dec_rk[14];
        let o0 = (((INV_SBOX[((s0 >> 24) & 0xFF) as usize] as u32) << 24)
            | ((INV_SBOX[((s3 >> 16) & 0xFF) as usize] as u32) << 16)
            | ((INV_SBOX[((s2 >> 8) & 0xFF) as usize] as u32) << 8)
            | (INV_SBOX[(s1 & 0xFF) as usize] as u32))
            ^ rk[0];
        let o1 = (((INV_SBOX[((s1 >> 24) & 0xFF) as usize] as u32) << 24)
            | ((INV_SBOX[((s0 >> 16) & 0xFF) as usize] as u32) << 16)
            | ((INV_SBOX[((s3 >> 8) & 0xFF) as usize] as u32) << 8)
            | (INV_SBOX[(s2 & 0xFF) as usize] as u32))
            ^ rk[1];
        let o2 = (((INV_SBOX[((s2 >> 24) & 0xFF) as usize] as u32) << 24)
            | ((INV_SBOX[((s1 >> 16) & 0xFF) as usize] as u32) << 16)
            | ((INV_SBOX[((s0 >> 8) & 0xFF) as usize] as u32) << 8)
            | (INV_SBOX[(s3 & 0xFF) as usize] as u32))
            ^ rk[2];
        let o3 = (((INV_SBOX[((s3 >> 24) & 0xFF) as usize] as u32) << 24)
            | ((INV_SBOX[((s2 >> 16) & 0xFF) as usize] as u32) << 16)
            | ((INV_SBOX[((s1 >> 8) & 0xFF) as usize] as u32) << 8)
            | (INV_SBOX[(s0 & 0xFF) as usize] as u32))
            ^ rk[3];

        let mut out = [0u8; 16];
        out[0..4].copy_from_slice(&o0.to_be_bytes());
        out[4..8].copy_from_slice(&o1.to_be_bytes());
        out[8..12].copy_from_slice(&o2.to_be_bytes());
        out[12..16].copy_from_slice(&o3.to_be_bytes());
        out
    }

    /// AES-256-ECB encrypt (input length must be a multiple of 16 bytes).
    pub fn ecb_encrypt(&self, data: &[u8]) -> Result<Vec<u8>, String> {
        if data.len() % 16 != 0 {
            return Err(format!("AES-ECB input length {} not multiple of 16", data.len()));
        }
        let mut out = Vec::with_capacity(data.len());
        for chunk in data.chunks_exact(16) {
            let mut blk = [0u8; 16];
            blk.copy_from_slice(chunk);
            out.extend_from_slice(&self.encrypt_block(&blk));
        }
        Ok(out)
    }

    /// AES-256-ECB decrypt (input length must be a multiple of 16 bytes).
    pub fn ecb_decrypt(&self, data: &[u8]) -> Result<Vec<u8>, String> {
        if data.len() % 16 != 0 {
            return Err(format!("AES-ECB input length {} not multiple of 16", data.len()));
        }
        let mut out = Vec::with_capacity(data.len());
        for chunk in data.chunks_exact(16) {
            let mut blk = [0u8; 16];
            blk.copy_from_slice(chunk);
            out.extend_from_slice(&self.decrypt_block(&blk));
        }
        Ok(out)
    }

    /// AES-256-ECB decrypt in place (zero extra allocation for hot portrait blocks).
    pub fn ecb_decrypt_in_place(&self, data: &mut [u8]) -> Result<(), String> {
        if data.len() % 16 != 0 {
            return Err(format!("AES-ECB input length {} not multiple of 16", data.len()));
        }
        for chunk in data.chunks_exact_mut(16) {
            let mut blk = [0u8; 16];
            blk.copy_from_slice(chunk);
            let dec = self.decrypt_block(&blk);
            chunk.copy_from_slice(&dec);
        }
        Ok(())
    }

    /// AES-256-CBC encrypt with standard PKCS#7 padding (always emits 1..=16 pad bytes).
    pub fn cbc_encrypt_pkcs7(&self, iv: &[u8; 16], plaintext: &[u8]) -> Vec<u8> {
        let pad_len = 16 - (plaintext.len() % 16);
        let total = plaintext.len() + pad_len;
        let mut out = Vec::with_capacity(total);
        let mut prev = *iv;

        let full_blocks = plaintext.len() / 16;
        for b in 0..full_blocks {
            let off = b * 16;
            let mut x = [0u8; 16];
            for j in 0..16 {
                x[j] = plaintext[off + j] ^ prev[j];
            }
            let ct = self.encrypt_block(&x);
            out.extend_from_slice(&ct);
            prev = ct;
        }

        // Final padded block
        let rem = &plaintext[full_blocks * 16..];
        let mut last = [pad_len as u8; 16];
        last[..rem.len()].copy_from_slice(rem);
        for j in 0..16 {
            last[j] ^= prev[j];
        }
        let ct = self.encrypt_block(&last);
        out.extend_from_slice(&ct);
        out
    }

    /// AES-256-CBC decrypt raw (no unpadding).
    pub fn cbc_decrypt_raw(&self, iv: &[u8; 16], ciphertext: &[u8]) -> Result<Vec<u8>, String> {
        if ciphertext.is_empty() || ciphertext.len() % 16 != 0 {
            return Err(format!(
                "AES-CBC ciphertext length {} invalid (must be non-empty multiple of 16)",
                ciphertext.len()
            ));
        }
        let mut out = Vec::with_capacity(ciphertext.len());
        let mut prev = *iv;
        for chunk in ciphertext.chunks_exact(16) {
            let mut blk = [0u8; 16];
            blk.copy_from_slice(chunk);
            let mut pt = self.decrypt_block(&blk);
            for j in 0..16 {
                pt[j] ^= prev[j];
            }
            out.extend_from_slice(&pt);
            prev = blk;
        }
        Ok(out)
    }

    /// AES-256-CBC decrypt with lenient PKCS#7 unpadding matching `pes_msg.py::_pkcs7_unpad`.
    pub fn cbc_decrypt_pkcs7_lenient(
        &self,
        iv: &[u8; 16],
        ciphertext: &[u8],
    ) -> Result<Vec<u8>, String> {
        let mut pt = self.cbc_decrypt_raw(iv, ciphertext)?;
        if let Some(&pad) = pt.last() {
            let p = pad as usize;
            if p >= 1 && p <= 16 && p <= pt.len() {
                let tail = &pt[pt.len() - p..];
                if tail.iter().all(|&b| b == pad) {
                    pt.truncate(pt.len() - p);
                }
            }
        }
        Ok(pt)
    }

    // -----------------------------------------------------------------------
    // AES-256-GCM (NIST SP 800-38D)
    // -----------------------------------------------------------------------

    #[inline]
    fn gcm_j0(&self, h: u128, nonce: &[u8]) -> [u8; 16] {
        if nonce.len() == 12 {
            let mut j0 = [0u8; 16];
            j0[..12].copy_from_slice(nonce);
            j0[15] = 1;
            j0
        } else {
            let mut y = 0u128;
            ghash_update(&mut y, h, nonce);
            let mut len_blk = [0u8; 16];
            len_blk[8..16].copy_from_slice(&((nonce.len() as u64) * 8).to_be_bytes());
            y ^= u128::from_be_bytes(len_blk);
            y = gf128_mul(y, h);
            y.to_be_bytes()
        }
    }

    fn gctr(&self, icb: &[u8; 16], input: &[u8]) -> Vec<u8> {
        let mut out = Vec::with_capacity(input.len());
        let mut cb = *icb;
        for chunk in input.chunks(16) {
            let ks = self.encrypt_block(&cb);
            for (i, &b) in chunk.iter().enumerate() {
                out.push(b ^ ks[i]);
            }
            inc_32(&mut cb);
        }
        out
    }

    fn gcm_tag(&self, h: u128, j0: &[u8; 16], aad: &[u8], ciphertext: &[u8]) -> [u8; 16] {
        let mut s = 0u128;
        ghash_update(&mut s, h, aad);
        ghash_update(&mut s, h, ciphertext);
        let mut len_blk = [0u8; 16];
        len_blk[0..8].copy_from_slice(&((aad.len() as u64) * 8).to_be_bytes());
        len_blk[8..16].copy_from_slice(&((ciphertext.len() as u64) * 8).to_be_bytes());
        s ^= u128::from_be_bytes(len_blk);
        s = gf128_mul(s, h);

        let e_j0 = u128::from_be_bytes(self.encrypt_block(j0));
        (s ^ e_j0).to_be_bytes()
    }

    /// AES-256-GCM authenticated encryption returning `ciphertext || tag(16)`.
    pub fn gcm_encrypt(&self, nonce: &[u8], aad: &[u8], plaintext: &[u8]) -> Result<Vec<u8>, String> {
        if nonce.is_empty() {
            return Err("AES-GCM nonce must be non-empty".to_string());
        }
        let h = u128::from_be_bytes(self.encrypt_block(&[0u8; 16]));
        let j0 = self.gcm_j0(h, nonce);
        let mut icb = j0;
        inc_32(&mut icb);
        let mut ct = self.gctr(&icb, plaintext);
        let tag = self.gcm_tag(h, &j0, aad, &ct);
        ct.extend_from_slice(&tag);
        Ok(ct)
    }

    /// AES-256-GCM authenticated decryption over `ciphertext || tag(16)` with constant-time tag check.
    pub fn gcm_decrypt(
        &self,
        nonce: &[u8],
        aad: &[u8],
        ciphertext_and_tag: &[u8],
    ) -> Result<Vec<u8>, String> {
        if nonce.is_empty() {
            return Err("AES-GCM nonce must be non-empty".to_string());
        }
        if ciphertext_and_tag.len() < 16 {
            return Err(format!(
                "AES-GCM input too short ({} < 16 tag bytes)",
                ciphertext_and_tag.len()
            ));
        }
        let split = ciphertext_and_tag.len() - 16;
        let ct = &ciphertext_and_tag[..split];
        let tag = &ciphertext_and_tag[split..];

        let h = u128::from_be_bytes(self.encrypt_block(&[0u8; 16]));
        let j0 = self.gcm_j0(h, nonce);
        let expected_tag = self.gcm_tag(h, &j0, aad, ct);

        let mut diff = 0u8;
        for i in 0..16 {
            diff |= tag[i] ^ expected_tag[i];
        }
        if diff != 0 {
            return Err("AES-256-GCM authentication tag mismatch".to_string());
        }

        let mut icb = j0;
        inc_32(&mut icb);
        Ok(self.gctr(&icb, ct))
    }
}

#[inline(always)]
fn inc_32(cb: &mut [u8; 16]) {
    let ctr = u32::from_be_bytes([cb[12], cb[13], cb[14], cb[15]]).wrapping_add(1);
    cb[12..16].copy_from_slice(&ctr.to_be_bytes());
}

/// NIST SP 800-38D Algorithm 1: multiplication in GF(2^128) modulo x^128 + x^7 + x^2 + x + 1.
#[inline]
fn gf128_mul(x: u128, y: u128) -> u128 {
    let mut z: u128 = 0;
    let mut v: u128 = y;
    for i in 0..128 {
        if ((x >> (127 - i)) & 1) != 0 {
            z ^= v;
        }
        let lsb = v & 1;
        v >>= 1;
        if lsb != 0 {
            v ^= 0xE100_0000_0000_0000_0000_0000_0000_0000u128;
        }
    }
    z
}

fn ghash_update(acc: &mut u128, h: u128, data: &[u8]) {
    let mut chunks = data.chunks_exact(16);
    for c in &mut chunks {
        let mut blk = [0u8; 16];
        blk.copy_from_slice(c);
        *acc ^= u128::from_be_bytes(blk);
        *acc = gf128_mul(*acc, h);
    }
    let rem = chunks.remainder();
    if !rem.is_empty() {
        let mut blk = [0u8; 16];
        blk[..rem.len()].copy_from_slice(rem);
        *acc ^= u128::from_be_bytes(blk);
        *acc = gf128_mul(*acc, h);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn from_hex(s: &str) -> Vec<u8> {
        (0..s.len())
            .step_by(2)
            .map(|i| u8::from_str_radix(&s[i..i + 2], 16).unwrap())
            .collect()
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
    fn test_fips197_appendix_c3_aes256() {
        let mut key = [0u8; 32];
        for i in 0..32 {
            key[i] = i as u8;
        }
        let mut pt = [0u8; 16];
        for i in 0..16 {
            pt[i] = ((i << 4) | i) as u8;
        }
        let cipher = Aes256::new(&key);
        let ct = cipher.encrypt_block(&pt);
        assert_eq!(to_hex(&ct), "8ea2b7ca516745bfeafc49904b496089");
        let dec = cipher.decrypt_block(&ct);
        assert_eq!(dec, pt);
    }

    #[test]
    fn test_nist_gcm_256_vectors() {
        // NIST SP 800-38D Test Case 13: key=0^32, iv=0^12, pt=empty, aad=empty
        let c0 = Aes256::new(&[0u8; 32]);
        let ct0 = c0.gcm_encrypt(&[0u8; 12], b"", b"").unwrap();
        assert_eq!(to_hex(&ct0), "530f8afbc74536b9a963b4f1c4cb738b");
        assert_eq!(c0.gcm_decrypt(&[0u8; 12], b"", &ct0).unwrap(), b"");

        // NIST SP 800-38D Test Case 14: key=0^32, iv=0^12, pt=0^16, aad=empty
        let ct14 = c0.gcm_encrypt(&[0u8; 12], b"", &[0u8; 16]).unwrap();
        assert_eq!(
            to_hex(&ct14),
            "cea7403d4d606b6e074ec5d3baf39d18d0d1c8a799996bf0265b98b5d48ab919"
        );
        assert_eq!(c0.gcm_decrypt(&[0u8; 12], b"", &ct14).unwrap(), vec![0u8; 16]);

        // NIST SP 800-38D Test Case 16 (with AAD)
        let key16: [u8; 32] = from_hex(
            "feffe9928665731c6d6a8f9467308308feffe9928665731c6d6a8f9467308308",
        )
        .try_into()
        .unwrap();
        let iv16 = from_hex("cafebabefacedbaddecaf888");
        let aad16 = from_hex("feedfacedeadbeeffeedfacedeadbeefabaddad2");
        let pt16 = from_hex(
            "d9313225f88406e5a55909c5aff5269a86a7a9531534f7da2e4c303d8a318a72\
             1c3c0c95956809532fcf0e2449a6b525b16aedf5aa0de657ba637b39",
        );
        let expected_ct = "522dc1f099567d07f47f37a32a84427d643a8cdcbfe5c0c97598a2bd2555d1aa\
                           8cb08e48590dbb3da7b08b1056828838c5f61e6393ba7a0abcc9f662";
        let expected_tag = "76fc6ece0f4e1768cddf8853bb2d551b";
        let c16 = Aes256::new(&key16);
        let ct16 = c16.gcm_encrypt(&iv16, &aad16, &pt16).unwrap();
        assert_eq!(to_hex(&ct16), format!("{}{}", expected_ct, expected_tag));
        assert_eq!(c16.gcm_decrypt(&iv16, &aad16, &ct16).unwrap(), pt16);

        // Tamper tag -> must fail
        let mut tampered = ct16.clone();
        tampered[ct16.len() - 1] ^= 1;
        assert!(c16.gcm_decrypt(&iv16, &aad16, &tampered).is_err());
    }

    #[test]
    fn test_cbc_pkcs7_roundtrip() {
        let key = [0x42u8; 32];
        let iv = [0x11u8; 16];
        let cipher = Aes256::new(&key);
        for len in [0usize, 1, 15, 16, 17, 31, 32, 100] {
            let pt: Vec<u8> = (0..len).map(|i| (i * 7 + 3) as u8).collect();
            let ct = cipher.cbc_encrypt_pkcs7(&iv, &pt);
            assert_eq!(ct.len() % 16, 0);
            assert_eq!(ct.len(), len + (16 - (len % 16)));
            let dec = cipher.cbc_decrypt_pkcs7_lenient(&iv, &ct).unwrap();
            assert_eq!(dec, pt);
        }
    }
}
