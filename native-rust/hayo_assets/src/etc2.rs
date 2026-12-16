//! Khronos-spec ETC2 RGB8 + ETC2 RGBA8 (EAC alpha) decoder matching `editor_etc2.pyc`
//! (`Texture2DDecoder/etc.cpp`) bit-for-bit across Individual, Differential, T, H, and Planar modes.

const MOD_TABLE: [[i32; 2]; 8] = [
    [2, 8],
    [5, 17],
    [9, 29],
    [13, 42],
    [18, 60],
    [24, 80],
    [33, 106],
    [47, 183],
];

const DIST_TABLE: [i32; 8] = [3, 6, 11, 16, 23, 32, 41, 64];

const ALPHA_TABLE: [[i32; 8]; 16] = [
    [-3, -6, -9, -15, 2, 5, 8, 14],
    [-3, -7, -10, -13, 2, 6, 9, 12],
    [-2, -5, -8, -13, 1, 4, 7, 12],
    [-2, -4, -6, -13, 1, 3, 5, 12],
    [-3, -6, -8, -12, 2, 5, 7, 11],
    [-3, -7, -9, -11, 2, 6, 8, 10],
    [-4, -7, -8, -11, 3, 6, 7, 10],
    [-3, -5, -8, -11, 2, 4, 7, 10],
    [-2, -6, -8, -10, 1, 5, 7, 9],
    [-2, -5, -8, -10, 1, 4, 7, 9],
    [-2, -4, -8, -10, 1, 3, 7, 9],
    [-2, -5, -7, -10, 1, 4, 6, 9],
    [-3, -4, -7, -10, 2, 3, 6, 9],
    [-1, -2, -3, -10, 0, 1, 2, 9],
    [-4, -6, -8, -9, 3, 5, 7, 8],
    [-3, -5, -7, -9, 2, 4, 6, 8],
];

#[inline(always)]
fn clamp_u8(v: i32) -> u8 {
    if v <= 0 {
        0
    } else if v >= 255 {
        255
    } else {
        v as u8
    }
}

#[inline(always)]
fn add_color(c: [i32; 3], m: i32) -> [u8; 3] {
    [clamp_u8(c[0] + m), clamp_u8(c[1] + m), clamp_u8(c[2] + m)]
}

#[inline(always)]
fn four(n: u8) -> i32 {
    ((n & 15) as i32) * 17
}

#[inline(always)]
fn decode_rgb_block(d: &[u8]) -> [[u8; 3]; 16] {
    let j = ((d[6] as u32) << 8) | (d[7] as u32);
    let k = ((d[4] as u32) << 8) | (d[5] as u32);
    let mut out = [[0u8; 3]; 16];

    let (a, c, colors): ([i32; 3], [i32; 3], Option<[[u8; 3]; 4]>) = if (d[3] & 2) != 0 {
        let r = (d[0] & 248) as i32;
        let g = (d[1] & 248) as i32;
        let b = (d[2] & 248) as i32;
        let dr = (((d[0] as i32) << 3) & 24) - (((d[0] as i32) << 3) & 32);
        let dg = (((d[1] as i32) << 3) & 24) - (((d[1] as i32) << 3) & 32);
        let db = (((d[2] as i32) << 3) & 24) - (((d[2] as i32) << 3) & 32);

        if !(0..=255).contains(&(r + dr)) {
            // T-mode
            let ar = ((((d[0] as u32) << 3) & 192)
                | (((d[0] as u32) << 4) & 48)
                | (((d[0] as u32) >> 1) & 12)
                | ((d[0] as u32) & 3)) as i32;
            let a = [ar, four(d[1] >> 4), four(d[1])];
            let c = [four(d[2] >> 4), four(d[2]), four(d[3] >> 4)];
            let dist = DIST_TABLE[(((d[3] >> 1) & 6) | (d[3] & 1)) as usize];
            let pal = [
                add_color(a, 0),
                add_color(c, dist),
                add_color(c, 0),
                add_color(c, -dist),
            ];
            (a, c, Some(pal))
        } else if !(0..=255).contains(&(g + dg)) {
            // H-mode (Khronos ETC2 Table C.10 exact bit layout)
            let mut ag = (((d[0] as u32) << 5) & 224) | ((d[1] as u32) & 16);
            ag |= ag >> 4;
            let mut ab = ((d[1] as u32) & 8) | (((d[1] as u32) << 1) & 6) | ((d[2] as u32) >> 7);
            ab |= ab << 4;
            let ar = (((d[0] as u32) << 1) & 240) | (((d[0] as u32) >> 3) & 15);
            let a = [ar as i32, ag as i32, ab as i32];

            let mut cg = (((d[2] as u32) << 5) & 224) | (((d[3] as u32) >> 3) & 16);
            cg |= cg >> 4;
            let cr = (((d[2] as u32) << 1) & 240) | (((d[2] as u32) >> 3) & 15);
            let cb = (((d[3] as u32) << 1) & 240) | (((d[3] as u32) >> 3) & 15);
            let c = [cr as i32, cg as i32, cb as i32];

            let ge = u32::from(a >= c);
            let da = (((d[3] as u32) & 4) | (((d[3] as u32) << 1) & 2) | ge) as usize;
            let dist = DIST_TABLE[da];
            let pal = [
                add_color(a, dist),
                add_color(a, -dist),
                add_color(c, dist),
                add_color(c, -dist),
            ];
            (a, c, Some(pal))
        } else if !(0..=255).contains(&(b + db)) {
            // Planar mode
            let mut ab = (((d[1] as u32) << 7) & 128)
                | (((d[2] as u32) << 2) & 96)
                | (((d[2] as u32) << 3) & 24)
                | (((d[3] as u32) >> 5) & 4);
            ab |= ab >> 6;
            let ar = (((d[0] as u32) << 1) & 252) | (((d[0] as u32) >> 5) & 3);
            let ag = (((d[0] as u32) << 7) & 128) | ((d[1] as u32) & 126) | ((d[0] as u32) & 1);
            let a = [ar as i32, ag as i32, ab as i32];

            let mut cb = (((d[4] as u32) << 7) & 128) | (((d[5] as u32) >> 1) & 124);
            cb |= cb >> 6;
            let cr = (((d[3] as u32) << 1) & 248)
                | (((d[3] as u32) << 2) & 4)
                | (((d[3] as u32) >> 5) & 3);
            let cg = ((d[4] as u32) & 254) | ((d[4] as u32) >> 7);
            let c = [cr as i32, cg as i32, cb as i32];

            let vr = (((d[5] as u32) << 5) & 224)
                | (((d[6] as u32) >> 3) & 28)
                | (((d[5] as u32) >> 1) & 3);
            let vg = (((d[6] as u32) << 3) & 248)
                | (((d[7] as u32) >> 5) & 6)
                | (((d[6] as u32) >> 4) & 1);
            let vb = (((d[7] as u32) << 2) | (((d[7] as u32) >> 4) & 3)) & 255;
            let v = [vr as i32, vg as i32, vb as i32];

            for y in 0..4usize {
                for x in 0..4usize {
                    let xi = x as i32;
                    let yi = y as i32;
                    out[y * 4 + x] = [
                        clamp_u8((xi * (c[0] - a[0]) + yi * (v[0] - a[0]) + 4 * a[0] + 2) >> 2),
                        clamp_u8((xi * (c[1] - a[1]) + yi * (v[1] - a[1]) + 4 * a[1] + 2) >> 2),
                        clamp_u8((xi * (c[2] - a[2]) + yi * (v[2] - a[2]) + 4 * a[2] + 2) >> 2),
                    ];
                }
            }
            return out;
        } else {
            // Differential mode
            let a = [r | (r >> 5), g | (g >> 5), b | (b >> 5)];
            let r2 = r + dr;
            let g2 = g + dg;
            let b2 = b + db;
            let c = [r2 | (r2 >> 5), g2 | (g2 >> 5), b2 | (b2 >> 5)];
            (a, c, None)
        }
    } else {
        // Individual mode
        let a = [four(d[0] >> 4), four(d[1] >> 4), four(d[2] >> 4)];
        let c = [four(d[0]), four(d[1]), four(d[2])];
        (a, c, None)
    };

    if let Some(pal) = colors {
        for i in 0..16usize {
            let idx = ((((k >> i) & 1) << 1) | ((j >> i) & 1)) as usize;
            out[(i % 4) * 4 + (i / 4)] = pal[idx];
        }
        return out;
    }

    let codes = [(d[3] >> 5) as usize, ((d[3] >> 2) & 7) as usize];
    let flip = (d[3] & 1) != 0;
    let bases = [a, c];
    for i in 0..16usize {
        let s = if flip { (i % 4) / 2 } else { i / 8 };
        let m = MOD_TABLE[codes[s]][((j >> i) & 1) as usize];
        let delta = if ((k >> i) & 1) != 0 { -m } else { m };
        out[(i % 4) * 4 + (i / 4)] = add_color(bases[s], delta);
    }
    out
}

/// Decode Khronos ETC2 RGB8 (`alpha=false`) or ETC2 RGBA8 (`alpha=true`) to RGBA8 pixels.
pub fn decode_etc2_to_rgba(
    data: &[u8],
    width: usize,
    height: usize,
    alpha: bool,
) -> Result<Vec<u8>, String> {
    if width == 0 || height == 0 || width > 8192 || height > 8192 {
        return Err(format!("Invalid ETC2 dimensions {}x{}", width, height));
    }
    let bw = (width + 3) / 4;
    let bh = (height + 3) / 4;
    let stride = if alpha { 16 } else { 8 };
    if data.len() != bw * bh * stride {
        return Err("ETC2 payload size mismatch".to_string());
    }

    let mut result = vec![0u8; width * height * 4];
    for by in 0..bh {
        for bx in 0..bw {
            let start = (by * bw + bx) * stride;
            let rgb_slice = if alpha {
                &data[start + 8..start + 16]
            } else {
                &data[start..start + 8]
            };
            let pixels = decode_rgb_block(rgb_slice);

            let (base, mult, table_idx, selectors) = if alpha {
                let base = data[start] as i32;
                let mult = (data[start + 1] >> 4) as i32;
                let tidx = (data[start + 1] & 15) as usize;
                let sel = ((data[start + 2] as u64) << 40)
                    | ((data[start + 3] as u64) << 32)
                    | ((data[start + 4] as u64) << 24)
                    | ((data[start + 5] as u64) << 16)
                    | ((data[start + 6] as u64) << 8)
                    | (data[start + 7] as u64);
                (base, mult, tidx, sel)
            } else {
                (255, 0, 0, 0u64)
            };

            let y_lim = (height - by * 4).min(4);
            let x_lim = (width - bx * 4).min(4);
            for y in 0..y_lim {
                let row_off = ((by * 4 + y) * width + bx * 4) * 4;
                for x in 0..x_lim {
                    let col = pixels[y * 4 + x];
                    let a = if alpha {
                        let sh = 45 - 3 * (x * 4 + y);
                        let mod_val = ALPHA_TABLE[table_idx][((selectors >> sh) & 7) as usize];
                        clamp_u8(base + mult * mod_val)
                    } else {
                        255
                    };
                    let p = row_off + x * 4;
                    result[p] = col[0];
                    result[p + 1] = col[1];
                    result[p + 2] = col[2];
                    result[p + 3] = a;
                }
            }
        }
    }
    Ok(result)
}
