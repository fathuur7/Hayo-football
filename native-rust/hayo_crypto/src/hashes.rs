//! Unkeyed CityHash64 and BLAKE3-256 for UE4 resources, ported 1:1 from `diy_hashes.pyc`.

const K0: u64 = 0xC3A5_C85C_97CB_3127; // 14097894508562428199
const K1: u64 = 0xB492_B66F_BE98_F273; // 13011662864482103923
const K2: u64 = 0x9AE1_6A3B_2F90_404F; // 11160318154034397263
const K_MUL_DEFAULT: u64 = 0x9DDF_EA08_EB38_2D69; // 11376068507788127593

#[inline(always)]
fn rot(x: u64, n: u32) -> u64 {
    x.rotate_right(n)
}

#[inline(always)]
fn mix(x: u64) -> u64 {
    x ^ (x >> 47)
}

#[inline(always)]
fn h_len16(mut a: u64, mut b: u64, m: u64) -> u64 {
    a = (a ^ b).wrapping_mul(m);
    a ^= a >> 47;
    b = (b ^ a).wrapping_mul(m);
    b ^= b >> 47;
    b.wrapping_mul(m)
}

#[inline(always)]
fn rd_u64(s: &[u8], p: usize) -> u64 {
    u64::from_le_bytes([
        s[p],
        s[p + 1],
        s[p + 2],
        s[p + 3],
        s[p + 4],
        s[p + 5],
        s[p + 6],
        s[p + 7],
    ])
}

#[inline(always)]
fn rd_u32(s: &[u8], p: usize) -> u64 {
    u32::from_le_bytes([s[p], s[p + 1], s[p + 2], s[p + 3]]) as u64
}

#[inline(always)]
fn weak_hash_len32(s: &[u8], p: usize, mut a: u64, mut b: u64) -> (u64, u64) {
    let w = rd_u64(s, p);
    let x = rd_u64(s, p + 8);
    let y = rd_u64(s, p + 16);
    let z = rd_u64(s, p + 24);
    a = a.wrapping_add(w);
    b = rot(b.wrapping_add(a).wrapping_add(z), 21);
    let c = a;
    a = a.wrapping_add(x).wrapping_add(y);
    b = b.wrapping_add(rot(a, 44));
    (a.wrapping_add(z), b.wrapping_add(c))
}

/// Unkeyed CityHash64 matching `diy_hashes.city64` bit-for-bit across all lengths.
pub fn city64(s: &[u8]) -> u64 {
    let n = s.len();
    if n <= 16 {
        if n >= 8 {
            let m = K2.wrapping_add((n as u64) * 2);
            let a = rd_u64(s, 0).wrapping_add(K2);
            let b = rd_u64(s, n - 8);
            let c = rot(b, 37).wrapping_mul(m).wrapping_add(a);
            let d = rot(a, 25).wrapping_add(b).wrapping_mul(m);
            return h_len16(c, d, m);
        }
        if n >= 4 {
            let m = K2.wrapping_add((n as u64) * 2);
            let a = rd_u32(s, 0);
            return h_len16((n as u64).wrapping_add(a << 3), rd_u32(s, n - 4), m);
        }
        if n > 0 {
            let y = (s[0] as u64) + ((s[n >> 1] as u64) << 8);
            let z = (n as u64) + ((s[n - 1] as u64) << 2);
            return mix(y.wrapping_mul(K2) ^ z.wrapping_mul(K0)).wrapping_mul(K2);
        }
        return K2;
    }

    if n <= 32 {
        let m = K2.wrapping_add((n as u64) * 2);
        let a = rd_u64(s, 0).wrapping_mul(K1);
        let b = rd_u64(s, 8);
        let c = rd_u64(s, n - 8).wrapping_mul(m);
        let d = rd_u64(s, n - 16).wrapping_mul(K2);
        return h_len16(
            rot(a.wrapping_add(b), 43)
                .wrapping_add(rot(c, 30))
                .wrapping_add(d),
            a.wrapping_add(rot(b.wrapping_add(K2), 18)).wrapping_add(c),
            m,
        );
    }

    if n <= 64 {
        let m = K2.wrapping_add((n as u64) * 2);
        let mut a = rd_u64(s, 0).wrapping_mul(K2);
        let mut b = rd_u64(s, 8);
        let c = rd_u64(s, n - 24);
        let d = rd_u64(s, n - 32);
        let e = rd_u64(s, 16).wrapping_mul(K2);
        let ff = rd_u64(s, 24).wrapping_mul(9);
        let gg = rd_u64(s, n - 8);
        let hh = rd_u64(s, n - 16).wrapping_mul(m);
        let u = rot(a.wrapping_add(gg), 43)
            .wrapping_add(rot(b, 30).wrapping_add(c).wrapping_mul(9));
        let v = (a.wrapping_add(gg) ^ d).wrapping_add(ff).wrapping_add(1);
        let w = u.wrapping_add(v).wrapping_mul(m).swap_bytes().wrapping_add(hh);
        let x = rot(e.wrapping_add(ff), 42).wrapping_add(c);
        let y = v
            .wrapping_add(w)
            .wrapping_mul(m)
            .swap_bytes()
            .wrapping_add(gg)
            .wrapping_mul(m);
        let z = e.wrapping_add(ff).wrapping_add(c);
        a = x
            .wrapping_add(z)
            .wrapping_mul(m)
            .wrapping_add(y)
            .swap_bytes()
            .wrapping_add(b);
        b = mix(z
            .wrapping_add(a)
            .wrapping_mul(m)
            .wrapping_add(d)
            .wrapping_add(hh))
        .wrapping_mul(m);
        return b.wrapping_add(x);
    }

    let mut x = rd_u64(s, n - 40);
    let mut y = rd_u64(s, n - 16).wrapping_add(rd_u64(s, n - 56));
    let mut z = h_len16(
        rd_u64(s, n - 48).wrapping_add(n as u64),
        rd_u64(s, n - 24),
        K_MUL_DEFAULT,
    );
    let mut v = weak_hash_len32(s, n - 64, n as u64, z);
    let mut w = weak_hash_len32(s, n - 32, y.wrapping_add(K1), x);
    x = x.wrapping_mul(K1).wrapping_add(rd_u64(s, 0));

    let end_p = (n - 1) & !63usize;
    let mut p = 0usize;
    while p < end_p {
        x = rot(x.wrapping_add(y).wrapping_add(v.0).wrapping_add(rd_u64(s, p + 8)), 37)
            .wrapping_mul(K1);
        y = rot(y.wrapping_add(v.1).wrapping_add(rd_u64(s, p + 48)), 42).wrapping_mul(K1);
        x ^= w.1;
        y = y.wrapping_add(v.0).wrapping_add(rd_u64(s, p + 40));
        z = rot(z.wrapping_add(w.0), 33).wrapping_mul(K1);
        v = weak_hash_len32(s, p, v.1.wrapping_mul(K1), x.wrapping_add(w.0));
        w = weak_hash_len32(
            s,
            p + 32,
            z.wrapping_add(w.1),
            y.wrapping_add(rd_u64(s, p + 16)),
        );
        std::mem::swap(&mut z, &mut x);
        p += 64;
    }

    h_len16(
        h_len16(v.0, w.0, K_MUL_DEFAULT)
            .wrapping_add(mix(y).wrapping_mul(K1))
            .wrapping_add(z),
        h_len16(v.1, w.1, K_MUL_DEFAULT).wrapping_add(x),
        K_MUL_DEFAULT,
    )
}

// ---------------------------------------------------------------------------
// Pure-Rust BLAKE3-256 (32-byte full digest, O(log chunks) memory)
// ---------------------------------------------------------------------------

const B3_IV: [u32; 8] = [
    0x6A09_E667,
    0xBB67_AE85,
    0x3C6E_F372,
    0xA54F_F53A,
    0x510E_527F,
    0x9B05_688C,
    0x1F83_D9AB,
    0x5BE0_CD19,
];
const B3_CHUNK_START: u32 = 1 << 0;
const B3_CHUNK_END: u32 = 1 << 1;
const B3_PARENT: u32 = 1 << 2;
const B3_ROOT: u32 = 1 << 3;

#[inline(always)]
fn b3_g(s: &mut [u32; 16], a: usize, b: usize, c: usize, d: usize, mx: u32, my: u32) {
    s[a] = s[a].wrapping_add(s[b]).wrapping_add(mx);
    s[d] = (s[d] ^ s[a]).rotate_right(16);
    s[c] = s[c].wrapping_add(s[d]);
    s[b] = (s[b] ^ s[c]).rotate_right(12);
    s[a] = s[a].wrapping_add(s[b]).wrapping_add(my);
    s[d] = (s[d] ^ s[a]).rotate_right(8);
    s[c] = s[c].wrapping_add(s[d]);
    s[b] = (s[b] ^ s[c]).rotate_right(7);
}

fn b3_compress(cv: [u32; 8], mut m: [u32; 16], counter: u64, block_len: u32, flags: u32) -> [u32; 16] {
    let mut s = [
        cv[0],
        cv[1],
        cv[2],
        cv[3],
        cv[4],
        cv[5],
        cv[6],
        cv[7],
        B3_IV[0],
        B3_IV[1],
        B3_IV[2],
        B3_IV[3],
        counter as u32,
        (counter >> 32) as u32,
        block_len,
        flags,
    ];
    for r in 0..7 {
        b3_g(&mut s, 0, 4, 8, 12, m[0], m[1]);
        b3_g(&mut s, 1, 5, 9, 13, m[2], m[3]);
        b3_g(&mut s, 2, 6, 10, 14, m[4], m[5]);
        b3_g(&mut s, 3, 7, 11, 15, m[6], m[7]);
        b3_g(&mut s, 0, 5, 10, 15, m[8], m[9]);
        b3_g(&mut s, 1, 6, 11, 12, m[10], m[11]);
        b3_g(&mut s, 2, 7, 8, 13, m[12], m[13]);
        b3_g(&mut s, 3, 4, 9, 14, m[14], m[15]);
        if r < 6 {
            m = [
                m[2], m[6], m[3], m[10], m[7], m[0], m[4], m[13], m[1], m[11], m[12], m[5], m[9],
                m[14], m[15], m[8],
            ];
        }
    }
    for i in 0..8 {
        s[i] ^= s[i + 8];
        s[i + 8] ^= cv[i];
    }
    s
}

#[inline]
fn words16(blk: &[u8]) -> [u32; 16] {
    let mut padded = [0u8; 64];
    padded[..blk.len()].copy_from_slice(blk);
    let mut w = [0u32; 16];
    for i in 0..16 {
        w[i] = u32::from_le_bytes([
            padded[i * 4],
            padded[i * 4 + 1],
            padded[i * 4 + 2],
            padded[i * 4 + 3],
        ]);
    }
    w
}

#[inline]
fn first32(out: [u32; 16]) -> [u8; 32] {
    let mut res = [0u8; 32];
    for i in 0..8 {
        res[i * 4..i * 4 + 4].copy_from_slice(&out[i].to_le_bytes());
    }
    res
}

/// Full 32-byte BLAKE3-256 digest matching `diy_hashes.blake3`.
pub fn blake3_256(data: &[u8]) -> [u8; 32] {
    if data.is_empty() {
        return first32(b3_compress(
            B3_IV,
            [0u32; 16],
            0,
            0,
            B3_CHUNK_START | B3_CHUNK_END | B3_ROOT,
        ));
    }
    let mut cv_stack: Vec<[u32; 8]> = Vec::with_capacity(54);
    let mut chunk_counter: u64 = 0;
    let mut pos = 0usize;
    let n = data.len();
    while pos < n {
        let end = (pos + 1024).min(n);
        let is_last = end == n;
        let chunk_len = end - pos;
        let mut cv = B3_IV;
        let blocks = (chunk_len + 63) / 64;
        for bi in 0..blocks {
            let b_start = pos + bi * 64;
            let b_end = (b_start + 64).min(end);
            let words = words16(&data[b_start..b_end]);
            let blen = (b_end - b_start) as u32;
            let mut fl = 0u32;
            if bi == 0 {
                fl |= B3_CHUNK_START;
            }
            if bi == blocks - 1 {
                fl |= B3_CHUNK_END;
                if is_last && cv_stack.is_empty() {
                    return first32(b3_compress(cv, words, chunk_counter, blen, fl | B3_ROOT));
                }
            }
            let out = b3_compress(cv, words, chunk_counter, blen, fl);
            cv.copy_from_slice(&out[..8]);
        }
        chunk_counter += 1;
        pos = end;
        if !is_last {
            let mut tc = chunk_counter;
            while (tc & 1) == 0 {
                let left = cv_stack.pop().unwrap();
                let mut m = [0u32; 16];
                m[..8].copy_from_slice(&left);
                m[8..16].copy_from_slice(&cv);
                let out = b3_compress(B3_IV, m, 0, 64, B3_PARENT);
                cv.copy_from_slice(&out[..8]);
                tc >>= 1;
            }
            cv_stack.push(cv);
        } else {
            while cv_stack.len() > 1 {
                let left = cv_stack.pop().unwrap();
                let mut m = [0u32; 16];
                m[..8].copy_from_slice(&left);
                m[8..16].copy_from_slice(&cv);
                let out = b3_compress(B3_IV, m, 0, 64, B3_PARENT);
                cv.copy_from_slice(&out[..8]);
            }
            let left = cv_stack.pop().unwrap();
            let mut m = [0u32; 16];
            m[..8].copy_from_slice(&left);
            m[8..16].copy_from_slice(&cv);
            return first32(b3_compress(B3_IV, m, 0, 64, B3_PARENT | B3_ROOT));
        }
    }
    unreachable!()
}
