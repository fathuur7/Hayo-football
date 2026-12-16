//! Pure-Rust RFC-1952 Gzip compress & decompress reusing `hayo_native::zlib_codec`.

use hayo_native::zlib_codec::{crc32, deflate_decompress_into, zlib_compress_fast};

/// Decompress an RFC-1952 gzip stream (including optional header fields and concatenated members).
pub fn gzip_decompress(src: &[u8], max_out: usize) -> Result<Vec<u8>, String> {
    let mut out = Vec::with_capacity((src.len() * 2).min(max_out).min(256 * 1024));
    let mut pos = 0usize;

    if src.len() < 18 {
        return Err(format!("Truncated gzip stream ({} < 18 bytes)", src.len()));
    }

    while pos < src.len() {
        if pos + 10 > src.len() {
            return Err("Truncated gzip member header".to_string());
        }
        if src[pos] != 0x1F || src[pos + 1] != 0x8B {
            return Err(format!(
                "Invalid gzip magic 0x{:02x}{:02x} at offset {}",
                src[pos],
                src[pos + 1],
                pos
            ));
        }
        if src[pos + 2] != 8 {
            return Err(format!("Unsupported gzip compression method {}", src[pos + 2]));
        }
        let flg = src[pos + 3];
        if (flg & 0xE0) != 0 {
            return Err(format!("Reserved gzip flags set: 0x{:02x}", flg));
        }
        pos += 10;

        // FEXTRA
        if (flg & 0x04) != 0 {
            if pos + 2 > src.len() {
                return Err("Truncated gzip FEXTRA length".to_string());
            }
            let xlen = u16::from_le_bytes([src[pos], src[pos + 1]]) as usize;
            pos += 2;
            if pos + xlen > src.len() {
                return Err("Truncated gzip FEXTRA payload".to_string());
            }
            pos += xlen;
        }
        // FNAME (NUL-terminated)
        if (flg & 0x08) != 0 {
            let nul = src[pos..]
                .iter()
                .position(|&b| b == 0)
                .ok_or_else(|| "Unterminated gzip FNAME".to_string())?;
            pos += nul + 1;
        }
        // FCOMMENT (NUL-terminated)
        if (flg & 0x10) != 0 {
            let nul = src[pos..]
                .iter()
                .position(|&b| b == 0)
                .ok_or_else(|| "Unterminated gzip FCOMMENT".to_string())?;
            pos += nul + 1;
        }
        // FHCRC
        if (flg & 0x02) != 0 {
            if pos + 2 > src.len() {
                return Err("Truncated gzip FHCRC".to_string());
            }
            pos += 2;
        }

        let member_out_start = out.len();
        let consumed = deflate_decompress_into(&src[pos..], &mut out, max_out)?;
        pos += consumed;

        if pos + 8 > src.len() {
            return Err("Missing gzip CRC32/ISIZE trailer".to_string());
        }
        let expected_crc = u32::from_le_bytes([src[pos], src[pos + 1], src[pos + 2], src[pos + 3]]);
        let expected_isize =
            u32::from_le_bytes([src[pos + 4], src[pos + 5], src[pos + 6], src[pos + 7]]);
        pos += 8;

        let member_slice = &out[member_out_start..];
        let actual_crc = crc32(member_slice);
        if actual_crc != expected_crc {
            return Err(format!(
                "gzip CRC32 mismatch: expected 0x{:08x}, got 0x{:08x}",
                expected_crc, actual_crc
            ));
        }
        let actual_isize = (member_slice.len() as u64 & 0xFFFF_FFFF) as u32;
        if actual_isize != expected_isize {
            return Err(format!(
                "gzip ISIZE mismatch: expected {}, got {}",
                expected_isize, actual_isize
            ));
        }

        // Stop if no next gzip member header follows (ignore trailing zero padding if any)
        if pos < src.len() && !(pos + 2 <= src.len() && src[pos] == 0x1F && src[pos + 1] == 0x8B) {
            break;
        }
    }

    Ok(out)
}

/// Compress bytes into an RFC-1952 gzip stream.
pub fn gzip_compress(src: &[u8]) -> Vec<u8> {
    // zlib_compress_fast emits: [2-byte header] || [raw RFC-1951 deflate] || [4-byte Adler-32]
    let z = zlib_compress_fast(src);
    let raw_deflate = &z[2..z.len() - 4];

    let mut out = Vec::with_capacity(10 + raw_deflate.len() + 8);
    // Standard RFC-1952 header: ID1=0x1f, ID2=0x8b, CM=8, FLG=0, MTIME=0, XFL=0, OS=0xff
    out.extend_from_slice(&[0x1F, 0x8B, 0x08, 0x00, 0, 0, 0, 0, 0x00, 0xFF]);
    out.extend_from_slice(raw_deflate);
    out.extend_from_slice(&crc32(src).to_le_bytes());
    out.extend_from_slice(&((src.len() as u64 & 0xFFFF_FFFF) as u32).to_le_bytes());
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_gzip_roundtrip() {
        for sample in [
            b"".as_slice(),
            b"hello world".as_slice(),
            &b"session_id=1234567890&svr_time=1775183628;".repeat(200),
        ] {
            let gz = gzip_compress(sample);
            assert_eq!(&gz[..2], &[0x1F, 0x8B]);
            let dec = gzip_decompress(&gz, sample.len() + 1024).unwrap();
            assert_eq!(dec, sample);
        }
    }
}
