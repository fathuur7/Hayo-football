//! Pure-Rust zero-dependency RFC 1950/1951 zlib inflate & deflate, IEEE CRC-32,
//! PNG encoder (RGB/RGBA), Base64 encoder, and UE 4.27 BLAKE3-160 (`FIoChunkHash`).

/// Compute RFC 1950 Adler-32 checksum.
pub fn adler32(data: &[u8]) -> u32 {
    const MOD_ADLER: u32 = 65521;
    let mut a: u32 = 1;
    let mut b: u32 = 0;
    // Process in chunks of 5552 bytes so u32 never overflows before modulo.
    for chunk in data.chunks(5552) {
        for &byte in chunk {
            a += byte as u32;
            b += a;
        }
        a %= MOD_ADLER;
        b %= MOD_ADLER;
    }
    (b << 16) | a
}

/// Compile-time IEEE 802.3 CRC-32 lookup table.
const fn make_crc32_table() -> [u32; 256] {
    let mut tbl = [0u32; 256];
    let mut i = 0usize;
    while i < 256 {
        let mut c = i as u32;
        let mut j = 0;
        while j < 8 {
            if (c & 1) != 0 {
                c = 0xEDB8_8320u32 ^ (c >> 1);
            } else {
                c >>= 1;
            }
            j += 1;
        }
        tbl[i] = c;
        i += 1;
    }
    tbl
}

static CRC32_TABLE: [u32; 256] = make_crc32_table();

pub fn crc32_update(crc: u32, data: &[u8]) -> u32 {
    let mut c = !crc;
    for &b in data {
        c = CRC32_TABLE[((c ^ b as u32) & 0xFF) as usize] ^ (c >> 8);
    }
    !c
}

pub fn crc32(data: &[u8]) -> u32 {
    crc32_update(0, data)
}

// ---------------------------------------------------------------------------
// RFC 1951 / RFC 1950 Inflate (9-bit primary LUT + canonical fallback)
// ---------------------------------------------------------------------------

const FAST_BITS: usize = 9;
const FAST_MASK: u64 = (1u64 << FAST_BITS) - 1;

struct BitReader<'a> {
    data: &'a [u8],
    pos: usize,
    buf: u64,
    bits: u32,
}

impl<'a> BitReader<'a> {
    #[inline]
    fn new(data: &'a [u8]) -> Self {
        Self {
            data,
            pos: 0,
            buf: 0,
            bits: 0,
        }
    }

    #[inline(always)]
    fn refill(&mut self) {
        if self.bits <= 32 && self.pos + 4 <= self.data.len() {
            let v = u32::from_le_bytes([
                self.data[self.pos],
                self.data[self.pos + 1],
                self.data[self.pos + 2],
                self.data[self.pos + 3],
            ]) as u64;
            self.buf |= v << self.bits;
            self.pos += 4;
            self.bits += 32;
        } else {
            while self.bits <= 56 && self.pos < self.data.len() {
                self.buf |= (self.data[self.pos] as u64) << self.bits;
                self.pos += 1;
                self.bits += 8;
            }
        }
    }

    #[inline(always)]
    fn read_bits(&mut self, n: u32) -> Result<u32, String> {
        if n == 0 {
            return Ok(0);
        }
        if self.bits < n {
            self.refill();
            if self.bits < n {
                return Err("Unexpected EOF in deflate bitstream".to_string());
            }
        }
        let val = (self.buf & ((1u64 << n) - 1)) as u32;
        self.buf >>= n;
        self.bits -= n;
        Ok(val)
    }

    #[inline]
    fn align_byte(&mut self) {
        let discard = self.bits & 7;
        self.buf >>= discard;
        self.bits -= discard;
    }

    #[inline]
    fn read_aligned_bytes(&mut self, count: usize) -> Result<&'a [u8], String> {
        self.align_byte();
        // Push back any whole buffered bytes into pos.
        let buffered_bytes = (self.bits / 8) as usize;
        self.pos -= buffered_bytes;
        self.buf = 0;
        self.bits = 0;
        if self.pos + count > self.data.len() {
            return Err("Unexpected EOF reading stored deflate block".to_string());
        }
        let s = &self.data[self.pos..self.pos + count];
        self.pos += count;
        Ok(s)
    }

    #[inline]
    fn finish_byte_pos(&mut self) -> usize {
        self.align_byte();
        let buffered_bytes = (self.bits / 8) as usize;
        self.pos.saturating_sub(buffered_bytes)
    }
}

struct HuffTable {
    /// Entry: `(symbol << 8) | bit_len`; 0 means > FAST_BITS or invalid.
    fast: [u32; 1 << FAST_BITS],
    counts: [u16; 16],
    symbols: [u16; 320],
    max_bits: u32,
}

impl HuffTable {
    fn build(lengths: &[u8]) -> Result<Self, String> {
        let mut counts = [0u16; 16];
        let mut max_bits = 0u32;
        for &l in lengths {
            if l > 15 {
                return Err(format!("Invalid Huffman code length: {}", l));
            }
            if l > 0 {
                counts[l as usize] += 1;
                if (l as u32) > max_bits {
                    max_bits = l as u32;
                }
            }
        }

        // Check oversubscription
        let mut left: i32 = 1;
        for bits in 1..=15 {
            left = (left << 1) - (counts[bits] as i32);
            if left < 0 {
                return Err("Oversubscribed Huffman code tree".to_string());
            }
        }

        let mut offsets = [0u16; 16];
        let mut next_code = [0u32; 16];
        let mut code = 0u32;
        let mut total_syms = 0u16;
        for bits in 1..=15 {
            offsets[bits] = total_syms;
            total_syms += counts[bits];
            code = (code + counts[bits - 1] as u32) << 1;
            next_code[bits] = code;
        }

        let mut symbols = [0u16; 320];
        let mut fast = [0u32; 1 << FAST_BITS];
        for (sym, &len) in lengths.iter().enumerate() {
            if len == 0 {
                continue;
            }
            let l = len as usize;
            let idx = offsets[l] as usize;
            if idx >= symbols.len() {
                return Err("Huffman symbol table overflow".to_string());
            }
            symbols[idx] = sym as u16;
            offsets[l] += 1;

            let c = next_code[l];
            next_code[l] += 1;

            if l <= FAST_BITS {
                // Reverse bits of `c` of width `l`
                let rev = reverse_bits(c, l as u32) as usize;
                let step = 1usize << l;
                let entry = ((sym as u32) << 8) | (len as u32);
                let mut slot = rev;
                while slot < (1 << FAST_BITS) {
                    fast[slot] = entry;
                    slot += step;
                }
            }
        }

        Ok(Self {
            fast,
            counts,
            symbols,
            max_bits,
        })
    }

    #[inline(always)]
    fn decode(&self, br: &mut BitReader<'_>) -> Result<u16, String> {
        if br.bits < 15 {
            br.refill();
        }
        let fast_entry = self.fast[(br.buf & FAST_MASK) as usize];
        if fast_entry != 0 {
            let nbits = fast_entry & 0xFF;
            if br.bits >= nbits {
                br.buf >>= nbits;
                br.bits -= nbits;
                return Ok((fast_entry >> 8) as u16);
            }
        }
        // Slow path for codes > FAST_BITS or near end of input
        let mut code: i32 = 0;
        let mut first: i32 = 0;
        let mut index: i32 = 0;
        let max_b = self.max_bits.max(1) as usize;
        for len in 1..=max_b {
            let bit = br.read_bits(1)? as i32;
            code |= bit;
            let count = self.counts[len] as i32;
            if code - count < first {
                let sym_idx = (index + (code - first)) as usize;
                return Ok(self.symbols[sym_idx]);
            }
            index += count;
            first = (first + count) << 1;
            code <<= 1;
        }
        Err("Invalid Huffman code in deflate stream".to_string())
    }
}

#[inline(always)]
fn reverse_bits(mut v: u32, n: u32) -> u32 {
    v = ((v & 0x5555_5555) << 1) | ((v >> 1) & 0x5555_5555);
    v = ((v & 0x3333_3333) << 2) | ((v >> 2) & 0x3333_3333);
    v = ((v & 0x0F0F_0F0F) << 4) | ((v >> 4) & 0x0F0F_0F0F);
    v = ((v & 0x00FF_00FF) << 8) | ((v >> 8) & 0x00FF_00FF);
    v = (v << 16) | (v >> 16);
    v >> (32 - n)
}

const LEN_BASE: [u16; 29] = [
    3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131,
    163, 195, 227, 258,
];
const LEN_EXTRA: [u8; 29] = [
    0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0,
];
const DIST_BASE: [u16; 30] = [
    1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537,
    2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577,
];
const DIST_EXTRA: [u8; 30] = [
    0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13,
    13,
];
const CLEN_ORDER: [usize; 19] = [
    16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15,
];

fn fixed_huffman_tables() -> Result<(HuffTable, HuffTable), String> {
    let mut lit_lens = [0u8; 288];
    for i in 0..=143 {
        lit_lens[i] = 8;
    }
    for i in 144..=255 {
        lit_lens[i] = 9;
    }
    for i in 256..=279 {
        lit_lens[i] = 7;
    }
    for i in 280..=287 {
        lit_lens[i] = 8;
    }
    let dist_lens = [5u8; 32];
    Ok((HuffTable::build(&lit_lens)?, HuffTable::build(&dist_lens)?))
}

fn decode_huffman_block(
    br: &mut BitReader<'_>,
    lit_tbl: &HuffTable,
    dist_tbl: &HuffTable,
    out: &mut Vec<u8>,
    max_out: usize,
) -> Result<(), String> {
    loop {
        let sym = lit_tbl.decode(br)?;
        if sym < 256 {
            if out.len() >= max_out {
                return Err("Inflated stream exceeds max_out limit".to_string());
            }
            out.push(sym as u8);
        } else if sym == 256 {
            return Ok(());
        } else {
            let lidx = (sym - 257) as usize;
            if lidx >= LEN_BASE.len() {
                return Err(format!("Invalid deflate length symbol: {}", sym));
            }
            let length = LEN_BASE[lidx] as usize + br.read_bits(LEN_EXTRA[lidx] as u32)? as usize;

            let dsym = dist_tbl.decode(br)? as usize;
            if dsym >= DIST_BASE.len() {
                return Err(format!("Invalid deflate distance symbol: {}", dsym));
            }
            let dist = DIST_BASE[dsym] as usize + br.read_bits(DIST_EXTRA[dsym] as u32)? as usize;
            if dist == 0 || dist > out.len() {
                return Err(format!(
                    "Invalid deflate back-reference distance {} > output len {}",
                    dist,
                    out.len()
                ));
            }
            if out.len() + length > max_out {
                return Err("Inflated stream exceeds max_out limit".to_string());
            }

            let start = out.len() - dist;
            if dist >= length {
                out.extend_from_within(start..start + length);
            } else if dist == 1 {
                let b = out[start];
                out.resize(out.len() + length, b);
            } else {
                out.reserve(length);
                for i in 0..length {
                    let b = out[start + i];
                    out.push(b);
                }
            }
        }
    }
}

/// Decompress raw RFC 1951 deflate stream into `out`.
pub fn deflate_decompress_into(
    src: &[u8],
    out: &mut Vec<u8>,
    max_out: usize,
) -> Result<usize, String> {
    let mut br = BitReader::new(src);
    loop {
        let bfinal = br.read_bits(1)?;
        let btype = br.read_bits(2)?;
        match btype {
            0 => {
                let hdr = br.read_aligned_bytes(4)?;
                let len = u16::from_le_bytes([hdr[0], hdr[1]]) as usize;
                let nlen = u16::from_le_bytes([hdr[2], hdr[3]]);
                if (len as u16) != !nlen {
                    return Err("Corrupt stored deflate block (LEN != ~NLEN)".to_string());
                }
                if out.len() + len > max_out {
                    return Err("Inflated stored block exceeds max_out limit".to_string());
                }
                let raw = br.read_aligned_bytes(len)?;
                out.extend_from_slice(raw);
            }
            1 => {
                let (lt, dt) = fixed_huffman_tables()?;
                decode_huffman_block(&mut br, &lt, &dt, out, max_out)?;
            }
            2 => {
                let hlit = br.read_bits(5)? as usize + 257;
                let hdist = br.read_bits(5)? as usize + 1;
                let hclen = br.read_bits(4)? as usize + 4;
                if hlit > 286 || hdist > 30 {
                    return Err(format!("Invalid dynamic Huffman counts: hlit={} hdist={}", hlit, hdist));
                }
                let mut clen = [0u8; 19];
                for i in 0..hclen {
                    clen[CLEN_ORDER[i]] = br.read_bits(3)? as u8;
                }
                let cl_tbl = HuffTable::build(&clen)?;
                let total = hlit + hdist;
                let mut lens = [0u8; 320];
                let mut idx = 0usize;
                while idx < total {
                    let sym = cl_tbl.decode(&mut br)?;
                    match sym {
                        0..=15 => {
                            lens[idx] = sym as u8;
                            idx += 1;
                        }
                        16 => {
                            if idx == 0 {
                                return Err("Dynamic Huffman repeat-prev at index 0".to_string());
                            }
                            let rep = br.read_bits(2)? as usize + 3;
                            let prev = lens[idx - 1];
                            if idx + rep > total {
                                return Err("Dynamic Huffman code length overflow (sym 16)".to_string());
                            }
                            for _ in 0..rep {
                                lens[idx] = prev;
                                idx += 1;
                            }
                        }
                        17 => {
                            let rep = br.read_bits(3)? as usize + 3;
                            if idx + rep > total {
                                return Err("Dynamic Huffman code length overflow (sym 17)".to_string());
                            }
                            idx += rep;
                        }
                        18 => {
                            let rep = br.read_bits(7)? as usize + 11;
                            if idx + rep > total {
                                return Err("Dynamic Huffman code length overflow (sym 18)".to_string());
                            }
                            idx += rep;
                        }
                        _ => return Err(format!("Invalid code-length symbol: {}", sym)),
                    }
                }
                if lens[256] == 0 {
                    return Err("Dynamic Huffman table missing EOB symbol 256".to_string());
                }
                let lt = HuffTable::build(&lens[..hlit])?;
                let dt = HuffTable::build(&lens[hlit..total])?;
                decode_huffman_block(&mut br, &lt, &dt, out, max_out)?;
            }
            _ => return Err(format!("Reserved deflate block type: {}", btype)),
        }
        if bfinal != 0 {
            break;
        }
    }
    Ok(br.finish_byte_pos())
}

/// Decompress an RFC 1950 zlib stream with header and Adler-32 trailer validation.
pub fn zlib_decompress(src: &[u8], max_out: usize) -> Result<Vec<u8>, String> {
    if src.len() < 6 {
        return Err(format!("Truncated zlib stream ({} bytes)", src.len()));
    }
    let cmf = src[0];
    let flg = src[1];
    if (cmf & 0x0F) != 8 {
        return Err(format!("Unsupported zlib compression method: {}", cmf & 0x0F));
    }
    if (cmf >> 4) > 7 {
        return Err(format!("Invalid zlib window size: {}", cmf >> 4));
    }
    if (((cmf as u16) << 8) | (flg as u16)) % 31 != 0 {
        return Err("Invalid zlib header check bits".to_string());
    }
    if (flg & 0x20) != 0 {
        return Err("Preset zlib dictionary not supported".to_string());
    }

    let mut out = Vec::with_capacity((src.len() * 2).min(max_out).min(256 * 1024));
    let consumed = deflate_decompress_into(&src[2..], &mut out, max_out)?;
    let trailer_pos = 2 + consumed;
    if trailer_pos + 4 > src.len() {
        return Err("Missing zlib Adler-32 trailer".to_string());
    }
    let expected_adler = u32::from_be_bytes([
        src[trailer_pos],
        src[trailer_pos + 1],
        src[trailer_pos + 2],
        src[trailer_pos + 3],
    ]);
    let actual_adler = adler32(&out);
    if actual_adler != expected_adler {
        return Err(format!(
            "zlib Adler-32 mismatch: expected 0x{:08x}, got 0x{:08x}",
            expected_adler, actual_adler
        ));
    }
    Ok(out)
}

/// Decompress directly into an existing output buffer with known exact uncompressed length.
pub fn zlib_decompress_exact_into(
    src: &[u8],
    expected_len: usize,
    out: &mut Vec<u8>,
) -> Result<(), String> {
    if src.len() < 6 {
        return Err(format!("Truncated zlib stream ({} bytes)", src.len()));
    }
    let cmf = src[0];
    let flg = src[1];
    if (cmf & 0x0F) != 8
        || (cmf >> 4) > 7
        || (((cmf as u16) << 8) | (flg as u16)) % 31 != 0
        || (flg & 0x20) != 0
    {
        return Err("Invalid zlib header".to_string());
    }
    let start_len = out.len();
    out.reserve(expected_len);
    let consumed = deflate_decompress_into(&src[2..], out, start_len + expected_len)?;
    let got_len = out.len() - start_len;
    if got_len != expected_len {
        return Err(format!(
            "zlib decompressed length mismatch: got {}, expected {}",
            got_len, expected_len
        ));
    }
    let trailer_pos = 2 + consumed;
    if trailer_pos + 4 > src.len() {
        return Err("Missing zlib Adler-32 trailer".to_string());
    }
    let expected_adler = u32::from_be_bytes([
        src[trailer_pos],
        src[trailer_pos + 1],
        src[trailer_pos + 2],
        src[trailer_pos + 3],
    ]);
    let actual_adler = adler32(&out[start_len..]);
    if actual_adler != expected_adler {
        return Err(format!(
            "zlib Adler-32 mismatch: expected 0x{:08x}, got 0x{:08x}",
            expected_adler, actual_adler
        ));
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Fast RFC 1950 / RFC 1951 Deflate (LZ77 hash-table + Fixed Huffman)
// ---------------------------------------------------------------------------

/// Precomputed fixed-Huffman literal/length code table: `(reversed_code, bit_len)` for sym 0..=285.
const fn make_fixed_lit_codes() -> [(u16, u8); 286] {
    let mut tbl = [(0u16, 0u8); 286];
    let mut s = 0usize;
    while s < 286 {
        let (code, len): (u32, u32) = if s <= 143 {
            (0b0011_0000 + s as u32, 8)
        } else if s <= 255 {
            (0b1_1001_0000 + (s - 144) as u32, 9)
        } else if s <= 279 {
            ((s - 256) as u32, 7)
        } else {
            (0b1100_0000 + (s - 280) as u32, 8)
        };
        let mut rev = 0u32;
        let mut b = 0u32;
        while b < len {
            if ((code >> b) & 1) != 0 {
                rev |= 1 << (len - 1 - b);
            }
            b += 1;
        }
        tbl[s] = (rev as u16, len as u8);
        s += 1;
    }
    tbl
}

const fn make_fixed_dist_codes() -> [u8; 30] {
    let mut tbl = [0u8; 30];
    let mut d = 0usize;
    while d < 30 {
        let mut rev = 0u8;
        let mut b = 0u32;
        while b < 5 {
            if ((d >> b) & 1) != 0 {
                rev |= 1 << (4 - b);
            }
            b += 1;
        }
        tbl[d] = rev;
        d += 1;
    }
    tbl
}

/// O(1) length -> (sym, extra_val, extra_bits) LUT for match lengths 3..=258.
const fn make_len_encode_lut() -> [(u16, u8, u8); 259] {
    let mut lut = [(0u16, 0u8, 0u8); 259];
    let mut l = 3usize;
    while l <= 258 {
        if l == 258 {
            lut[l] = (285, 0, 0);
        } else {
            let mut idx = 0usize;
            while idx + 1 < 28 && (LEN_BASE[idx + 1] as usize) <= l {
                idx += 1;
            }
            lut[l] = (
                257 + idx as u16,
                (l - LEN_BASE[idx] as usize) as u8,
                LEN_EXTRA[idx],
            );
        }
        l += 1;
    }
    lut
}

/// O(1) distance LUT for dist 1..=512 (covers >80% of LZ77 matches).
const fn make_dist_small_lut() -> [(u8, u16, u8); 513] {
    let mut lut = [(0u8, 0u16, 0u8); 513];
    let mut d = 1usize;
    while d <= 512 {
        let mut idx = 0usize;
        while idx + 1 < 30 && (DIST_BASE[idx + 1] as usize) <= d {
            idx += 1;
        }
        lut[d] = (idx as u8, (d - DIST_BASE[idx] as usize) as u16, DIST_EXTRA[idx]);
        d += 1;
    }
    lut
}

static FIXED_LIT_ENC: [(u16, u8); 286] = make_fixed_lit_codes();
static FIXED_DIST_ENC: [u8; 30] = make_fixed_dist_codes();
static LEN_ENC_LUT: [(u16, u8, u8); 259] = make_len_encode_lut();
static DIST_SMALL_LUT: [(u8, u16, u8); 513] = make_dist_small_lut();

struct BitWriter {
    out: Vec<u8>,
    buf: u64,
    bits: u32,
}

impl BitWriter {
    fn with_capacity(cap: usize) -> Self {
        Self {
            out: Vec::with_capacity(cap),
            buf: 0,
            bits: 0,
        }
    }

    #[inline(always)]
    fn write_bits(&mut self, val: u32, n: u32) {
        self.buf |= (val as u64) << self.bits;
        self.bits += n;
        if self.bits >= 32 {
            self.out.extend_from_slice(&(self.buf as u32).to_le_bytes());
            self.buf >>= 32;
            self.bits -= 32;
        }
    }

    #[inline(always)]
    fn write_fixed_lit(&mut self, sym: usize) {
        let (code, len) = FIXED_LIT_ENC[sym];
        self.write_bits(code as u32, len as u32);
    }

    #[inline(always)]
    fn write_fixed_dist(&mut self, dsym: usize) {
        self.write_bits(FIXED_DIST_ENC[dsym] as u32, 5);
    }

    fn flush_byte(&mut self) {
        while self.bits >= 8 {
            self.out.push((self.buf & 0xFF) as u8);
            self.buf >>= 8;
            self.bits -= 8;
        }
        if self.bits > 0 {
            self.out.push((self.buf & 0xFF) as u8);
            self.buf = 0;
            self.bits = 0;
        }
    }
}

#[inline(always)]
fn encode_dist_sym(dist: usize) -> (usize, u32, u32) {
    if dist <= 512 {
        let (s, e, b) = DIST_SMALL_LUT[dist];
        return (s as usize, e as u32, b as u32);
    }
    let mut lo = 16usize;
    let mut hi = 29usize;
    while lo < hi {
        let mid = (lo + hi + 1) >> 1;
        if (DIST_BASE[mid] as usize) <= dist {
            lo = mid;
        } else {
            hi = mid - 1;
        }
    }
    (
        lo,
        (dist - DIST_BASE[lo] as usize) as u32,
        DIST_EXTRA[lo] as u32,
    )
}

/// Fast RFC 1950 zlib compression (LZ77 hash-table + Fixed Huffman, stored fallback).
pub fn zlib_compress_fast(src: &[u8]) -> Vec<u8> {
    let mut bw = BitWriter::with_capacity(src.len() / 2 + 32);
    // Zlib header: CMF=0x78 (deflate, 32K), FLG=0x01 (fastest, valid mod-31 check)
    bw.out.push(0x78);
    bw.out.push(0x01);

    // BFINAL=1, BTYPE=01 (Fixed Huffman)
    bw.write_bits(1, 1);
    bw.write_bits(1, 2);

    const HASH_BITS: usize = 13;
    const HASH_SIZE: usize = 1 << HASH_BITS;
    let mut head = [u32::MAX; HASH_SIZE];

    let n = src.len();
    let mut i = 0usize;
    let mut misses: usize = 0;

    #[inline(always)]
    fn hash4(s: &[u8], pos: usize) -> usize {
        let v = u32::from_le_bytes([s[pos], s[pos + 1], s[pos + 2], s[pos + 3]]);
        ((v.wrapping_mul(0x1E35_A7BD)) >> (32 - HASH_BITS)) as usize
    }

    while i + 4 <= n {
        let h = hash4(src, i);
        let prev = head[h];
        head[h] = i as u32;
        if prev != u32::MAX {
            let p = prev as usize;
            let dist = i - p;
            if dist > 0 && dist <= 32768 {
                let max_l = (n - i).min(258);
                if src[p..p + 4] == src[i..i + 4] {
                    let mut l = 4usize;
                    while l + 8 <= max_l && src[p + l..p + l + 8] == src[i + l..i + l + 8] {
                        l += 8;
                    }
                    while l < max_l && src[p + l] == src[i + l] {
                        l += 1;
                    }
                    let (lsym, lextra, lbits) = LEN_ENC_LUT[l];
                    bw.write_fixed_lit(lsym as usize);
                    if lbits > 0 {
                        bw.write_bits(lextra as u32, lbits as u32);
                    }
                    let (dsym, dextra, dbits) = encode_dist_sym(dist);
                    bw.write_fixed_dist(dsym);
                    if dbits > 0 {
                        bw.write_bits(dextra, dbits);
                    }
                    i += l;
                    misses = 0;
                    continue;
                }
            }
        }
        // Fast LZ4-style miss acceleration on noisy/photographic spans (PNG RGB/RGBA)
        let step = 1 + (misses >> 5).min(7);
        let end_lit = (i + step).min(n);
        while i < end_lit {
            bw.write_fixed_lit(src[i] as usize);
            i += 1;
        }
        misses = misses.saturating_add(step);
    }
    while i < n {
        bw.write_fixed_lit(src[i] as usize);
        i += 1;
    }

    // End-of-block symbol 256
    bw.write_fixed_lit(256);
    bw.flush_byte();

    // If fixed-Huffman expanded incompressible data beyond stored overhead, emit stored blocks.
    let stored_blocks = (n + 65534) / 65535;
    let stored_size = 2 + n + stored_blocks.max(1) * 5 + 4;
    if bw.out.len() + 4 > stored_size {
        let mut out = Vec::with_capacity(stored_size);
        out.push(0x78);
        out.push(0x01);
        if n == 0 {
            out.push(0x01);
            out.extend_from_slice(&0u16.to_le_bytes());
            out.extend_from_slice(&(!0u16).to_le_bytes());
        } else {
            let mut off = 0usize;
            while off < n {
                let take = (n - off).min(65535);
                let is_final = if off + take == n { 1u8 } else { 0u8 };
                out.push(is_final);
                let len16 = take as u16;
                out.extend_from_slice(&len16.to_le_bytes());
                out.extend_from_slice(&(!len16).to_le_bytes());
                out.extend_from_slice(&src[off..off + take]);
                off += take;
            }
        }
        out.extend_from_slice(&adler32(src).to_be_bytes());
        return out;
    }

    bw.out.extend_from_slice(&adler32(src).to_be_bytes());
    bw.out
}

// ---------------------------------------------------------------------------
// PNG Encoder (RGB 24-bit & RGBA 32-bit, filter 0)
// ---------------------------------------------------------------------------

const PNG_SIG: [u8; 8] = [0x89, b'P', b'N', b'G', 0x0D, 0x0A, 0x1A, 0x0A];

fn push_png_chunk(out: &mut Vec<u8>, tag: &[u8; 4], payload: &[u8]) {
    out.extend_from_slice(&(payload.len() as u32).to_be_bytes());
    out.extend_from_slice(tag);
    out.extend_from_slice(payload);
    let c = crc32_update(crc32(tag), payload);
    out.extend_from_slice(&c.to_be_bytes());
}

/// Encode RGB (3 channels) or RGBA (4 channels) 8-bit pixels to PNG bytes.
pub fn encode_png(pixels: &[u8], w: u32, h: u32, channels: u8) -> Result<Vec<u8>, String> {
    if channels != 3 && channels != 4 {
        return Err(format!("encode_png requires 3 or 4 channels, got {}", channels));
    }
    let row_bytes = (w as usize)
        .checked_mul(channels as usize)
        .ok_or_else(|| "PNG row overflow".to_string())?;
    let total_px = row_bytes
        .checked_mul(h as usize)
        .ok_or_else(|| "PNG pixel buffer overflow".to_string())?;
    if pixels.len() < total_px {
        return Err(format!(
            "Pixel buffer too short: {} < {}",
            pixels.len(),
            total_px
        ));
    }

    let color_type: u8 = if channels == 3 { 2 } else { 6 };
    let mut ihdr = [0u8; 13];
    ihdr[0..4].copy_from_slice(&w.to_be_bytes());
    ihdr[4..8].copy_from_slice(&h.to_be_bytes());
    ihdr[8] = 8; // bit depth
    ihdr[9] = color_type;
    ihdr[10] = 0; // compression
    ihdr[11] = 0; // filter
    ihdr[12] = 0; // interlace

    let mut raw = Vec::with_capacity((row_bytes + 1) * h as usize);
    for y in 0..(h as usize) {
        raw.push(0); // filter 0 (None)
        let s0 = y * row_bytes;
        raw.extend_from_slice(&pixels[s0..s0 + row_bytes]);
    }
    let idat = zlib_compress_fast(&raw);

    let mut out = Vec::with_capacity(64 + idat.len());
    out.extend_from_slice(&PNG_SIG);
    push_png_chunk(&mut out, b"IHDR", &ihdr);
    push_png_chunk(&mut out, b"IDAT", &idat);
    push_png_chunk(&mut out, b"IEND", &[]);
    Ok(out)
}

// ---------------------------------------------------------------------------
// Base64 Encoder (RFC 4648)
// ---------------------------------------------------------------------------

const B64_ALPHA: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";

pub fn base64_encode(data: &[u8]) -> String {
    let out_len = ((data.len() + 2) / 3) * 4;
    let mut out = Vec::with_capacity(out_len);
    let mut chunks = data.chunks_exact(3);
    for c in &mut chunks {
        let n = ((c[0] as u32) << 16) | ((c[1] as u32) << 8) | (c[2] as u32);
        out.push(B64_ALPHA[((n >> 18) & 63) as usize]);
        out.push(B64_ALPHA[((n >> 12) & 63) as usize]);
        out.push(B64_ALPHA[((n >> 6) & 63) as usize]);
        out.push(B64_ALPHA[(n & 63) as usize]);
    }
    let rem = chunks.remainder();
    match rem.len() {
        1 => {
            let n = (rem[0] as u32) << 16;
            out.push(B64_ALPHA[((n >> 18) & 63) as usize]);
            out.push(B64_ALPHA[((n >> 12) & 63) as usize]);
            out.push(b'=');
            out.push(b'=');
        }
        2 => {
            let n = ((rem[0] as u32) << 16) | ((rem[1] as u32) << 8);
            out.push(B64_ALPHA[((n >> 18) & 63) as usize]);
            out.push(B64_ALPHA[((n >> 12) & 63) as usize]);
            out.push(B64_ALPHA[((n >> 6) & 63) as usize]);
            out.push(b'=');
        }
        _ => {}
    }
    // SAFETY: B64_ALPHA and '=' are strictly ASCII.
    unsafe { String::from_utf8_unchecked(out) }
}

// ---------------------------------------------------------------------------
// Pure-Rust BLAKE3-160 (UE 4.27 FIoChunkHash, verified against face_editor_backend.py)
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
fn words16_from_slice(blk: &[u8]) -> [u32; 16] {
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
fn first20(out: [u32; 16]) -> [u8; 20] {
    let mut res = [0u8; 20];
    for i in 0..5 {
        res[i * 4..i * 4 + 4].copy_from_slice(&out[i].to_le_bytes());
    }
    res
}

pub fn blake3_160(data: &[u8]) -> [u8; 20] {
    if data.is_empty() {
        return first20(b3_compress(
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
            let words = words16_from_slice(&data[b_start..b_end]);
            let blen = (b_end - b_start) as u32;
            let mut fl = 0u32;
            if bi == 0 {
                fl |= B3_CHUNK_START;
            }
            if bi == blocks - 1 {
                fl |= B3_CHUNK_END;
                if is_last && cv_stack.is_empty() {
                    return first20(b3_compress(cv, words, chunk_counter, blen, fl | B3_ROOT));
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
            return first20(b3_compress(B3_IV, m, 0, 64, B3_PARENT | B3_ROOT));
        }
    }
    unreachable!()
}

/// 32-byte UE 4.27 FIoChunkHash (20-byte BLAKE3-160 + 12 zero bytes).
pub fn io_chunk_hash(data: &[u8]) -> [u8; 32] {
    let mut out = [0u8; 32];
    out[..20].copy_from_slice(&blake3_160(data));
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_zlib_roundtrip_and_incompressible() {
        let mut sample = Vec::new();
        for i in 0..4000 {
            sample.extend_from_slice(b"F3D1_TEST_VERTEX_NORMAL_UV_");
            sample.push((i & 0xFF) as u8);
        }
        let comp = zlib_compress_fast(&sample);
        assert!(comp.len() < sample.len() / 2);
        let decomp = zlib_decompress(&comp, sample.len() + 64).unwrap();
        assert_eq!(decomp, sample);

        // Empty roundtrip
        let comp0 = zlib_compress_fast(b"");
        let decomp0 = zlib_decompress(&comp0, 64).unwrap();
        assert!(decomp0.is_empty());

        // Pseudo-random incompressible bytes (stored fallback)
        let mut rng = 0x1234_5678_9ABC_DEF0u64;
        let mut rnd = vec![0u8; 4096];
        for b in &mut rnd {
            rng = rng.wrapping_mul(6364136223846793005).wrapping_add(1);
            *b = (rng >> 56) as u8;
        }
        let comp_r = zlib_compress_fast(&rnd);
        let decomp_r = zlib_decompress(&comp_r, rnd.len() + 64).unwrap();
        assert_eq!(decomp_r, rnd);
    }

    #[test]
    fn test_blake3_160_known_vectors() {
        // Empty string BLAKE3 digest prefix (first 20 bytes)
        let h0 = blake3_160(b"");
        assert_eq!(
            hex_of(&h0),
            "af1349b9f5f9a1a6a0404dea36dcc9499bcb25c9"
        );
        // "abc" BLAKE3 digest prefix
        let habc = blake3_160(b"abc");
        assert_eq!(
            hex_of(&habc),
            "6437b3ac38465133ffb63b75273a8db548c55846"
        );
    }

    #[test]
    fn test_base64_and_png() {
        assert_eq!(base64_encode(b"F3D1"), "RjNEMQ==");
        assert_eq!(base64_encode(b"hello"), "aGVsbG8=");
        let px = vec![255u8, 128, 64, 0, 255, 0, 0, 0, 255, 10, 20, 30];
        let png = encode_png(&px, 2, 2, 3).unwrap();
        assert_eq!(&png[..8], &PNG_SIG);
        assert_eq!(&png[12..16], b"IHDR");
    }

    fn hex_of(b: &[u8]) -> String {
        let mut s = String::with_capacity(b.len() * 2);
        for &x in b {
            use std::fmt::Write;
            let _ = write!(&mut s, "{:02x}", x);
        }
        s
    }
}
