//! Pure-Rust fast zero-copy/low-alloc parser & editor for eFootball Mobile V14 binary tables:
//! - `PlayerAppearance.bin` (sorted 64-byte records; 27 engine-proven bitfields in `rec[8..60]`:
//!   11 eFHUB body proportions `bit_off 0..40` + 15 appearance scalars + `hair_color_rgb6`;
//!   reserved head-scale nibbles at `bit_off 44, 48, 52` are preserved verbatim)
//! - `BootsList.bin` (sorted 16-byte `<QII` records)
//! - `Boots.bin` (304-byte records; 53 named boots)
//! - `Player.bin` (sorted 400-byte records; UTF-8 player name lookup)
//!
//! Verified 1:1 against `face_editor_backend.py`, `EFHUB_PLAYER_MODEL_SPEC.md` (73/73 live eFHUB +
//! 47,523 `dt870` records + `libUE4.so` v11.1.1 reflection table `0x0988c4b8`), and `RPC_CONTRACT.md §5`.

use crate::json_mini::{parse_json, JsonValue};

pub const APPEARANCE_REC_SIZE: usize = 64;
pub const BOOTSLIST_REC_SIZE: usize = 16;
pub const BOOTS_REC_SIZE: usize = 304;
pub const PLAYER_REC_SIZE: usize = 400;
/// Verified against `dt870_mobile_and.cpk` `common/etc/pesdb/Player.bin` (47,523 sorted 400-byte records):
/// 64-bit `player_id` (`<Q`, strictly ascending) resides at byte offset `+8` inside each record.
pub const PLAYER_ID_OFF: usize = 8;

#[derive(Debug, Clone, Copy)]
pub struct AppearanceScalarField {
    pub name: &'static str,
    pub bit_off: usize,
    pub width: u32,
    pub min_val: u32,
    pub max_val: u32,
}

/// 26 scalar engine-proven `PlayerAppearance.bin` bitfields relative to `rec[8..60]`
/// (11 eFHUB body proportions at bits `0..43` + 15 appearance scalars; plus `hair_color_rgb6`
/// = 27 fields total; reserved head-scale nibbles at bits `44..55` are never mutated).
pub const APPEARANCE_SCALAR_FIELDS: [AppearanceScalarField; 26] = [
    // 11 triple-verified eFHUB body proportions (Konami FID 8..18, libUE4.so 0x068d0a80..0x068d0c90)
    AppearanceScalarField { name: "neck_length", bit_off: 0, width: 4, min_val: 0, max_val: 14 },
    AppearanceScalarField { name: "neck_size", bit_off: 4, width: 4, min_val: 0, max_val: 14 },
    AppearanceScalarField { name: "shoulder_height", bit_off: 8, width: 4, min_val: 0, max_val: 14 },
    AppearanceScalarField { name: "shoulder_width", bit_off: 12, width: 4, min_val: 0, max_val: 14 },
    AppearanceScalarField { name: "chest_measurement", bit_off: 16, width: 4, min_val: 0, max_val: 14 },
    AppearanceScalarField { name: "waist_size", bit_off: 20, width: 4, min_val: 0, max_val: 14 },
    AppearanceScalarField { name: "arm_size", bit_off: 24, width: 4, min_val: 0, max_val: 14 },
    AppearanceScalarField { name: "arm_length", bit_off: 28, width: 4, min_val: 0, max_val: 14 },
    AppearanceScalarField { name: "thigh_size", bit_off: 32, width: 4, min_val: 0, max_val: 14 },
    AppearanceScalarField { name: "calf_size", bit_off: 36, width: 4, min_val: 0, max_val: 14 },
    AppearanceScalarField { name: "leg_length", bit_off: 40, width: 4, min_val: 0, max_val: 14 },
    // 15 existing appearance scalar fields (bits 56..390; zero overlap with 0..43 or reserved 44..55)
    AppearanceScalarField { name: "skin_color", bit_off: 228, width: 3, min_val: 1, max_val: 6 },
    AppearanceScalarField { name: "sleeve_length", bit_off: 62, width: 2, min_val: 0, max_val: 2 },
    AppearanceScalarField { name: "shirt_tuck", bit_off: 70, width: 1, min_val: 0, max_val: 1 },
    AppearanceScalarField { name: "sock_length", bit_off: 66, width: 2, min_val: 0, max_val: 2 },
    AppearanceScalarField { name: "undershirt", bit_off: 64, width: 2, min_val: 0, max_val: 2 },
    AppearanceScalarField { name: "undershorts_tights", bit_off: 68, width: 2, min_val: 0, max_val: 3 },
    AppearanceScalarField { name: "wrist_tape", bit_off: 60, width: 2, min_val: 0, max_val: 3 },
    AppearanceScalarField { name: "wrist_tape_left_color", bit_off: 56, width: 2, min_val: 0, max_val: 3 },
    AppearanceScalarField { name: "wrist_tape_right_color", bit_off: 58, width: 2, min_val: 0, max_val: 3 },
    AppearanceScalarField { name: "ankle_tape", bit_off: 71, width: 1, min_val: 0, max_val: 1 },
    AppearanceScalarField { name: "winter_gloves", bit_off: 72, width: 1, min_val: 0, max_val: 1 },
    AppearanceScalarField { name: "winter_gloves_color", bit_off: 73, width: 3, min_val: 0, max_val: 7 },
    AppearanceScalarField { name: "eye_color", bit_off: 276, width: 4, min_val: 0, max_val: 10 },
    AppearanceScalarField { name: "hairstyle_id", bit_off: 304, width: 9, min_val: 0, max_val: 511 },
    AppearanceScalarField { name: "hair_accessory", bit_off: 390, width: 1, min_val: 0, max_val: 1 },
];

pub const HAIR_COLOR_RGB6_BOFFS: [usize; 3] = [280, 288, 296]; // 3x 6-bit [0..63]

// ---------------------------------------------------------------------------
// Zero-Allocation Little-Endian Bitfield Helpers over 52-Byte Payload
// ---------------------------------------------------------------------------

#[inline]
pub fn read_bits_le(payload52: &[u8], bit_off: usize, width: u32) -> u32 {
    debug_assert!(width >= 1 && width <= 16);
    debug_assert!(bit_off + (width as usize) <= payload52.len() * 8);
    let byte_off = bit_off >> 3;
    let bit_shift = (bit_off & 7) as u32;
    let mut raw: u32 = payload52[byte_off] as u32;
    if byte_off + 1 < payload52.len() {
        raw |= (payload52[byte_off + 1] as u32) << 8;
    }
    if byte_off + 2 < payload52.len() {
        raw |= (payload52[byte_off + 2] as u32) << 16;
    }
    (raw >> bit_shift) & ((1u32 << width) - 1)
}

#[inline]
pub fn write_bits_le(payload52: &mut [u8], bit_off: usize, width: u32, val: u32) {
    debug_assert!(width >= 1 && width <= 16);
    debug_assert!(bit_off + (width as usize) <= payload52.len() * 8);
    let byte_off = bit_off >> 3;
    let bit_shift = (bit_off & 7) as u32;
    let mask = ((1u32 << width) - 1) << bit_shift;
    let mut raw: u32 = payload52[byte_off] as u32;
    if byte_off + 1 < payload52.len() {
        raw |= (payload52[byte_off + 1] as u32) << 8;
    }
    if byte_off + 2 < payload52.len() {
        raw |= (payload52[byte_off + 2] as u32) << 16;
    }
    let updated = (raw & !mask) | (((val & ((1u32 << width) - 1)) << bit_shift) & mask);
    payload52[byte_off] = (updated & 0xFF) as u8;
    if byte_off + 1 < payload52.len() && (bit_shift + width) > 8 {
        payload52[byte_off + 1] = ((updated >> 8) & 0xFF) as u8;
    }
    if byte_off + 2 < payload52.len() && (bit_shift + width) > 16 {
        payload52[byte_off + 2] = ((updated >> 16) & 0xFF) as u8;
    }
}

// ---------------------------------------------------------------------------
// PlayerAppearance.bin (Sorted 64-Byte Records)
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AppearanceFields {
    pub neck_length: u32,
    pub neck_size: u32,
    pub shoulder_height: u32,
    pub shoulder_width: u32,
    pub chest_measurement: u32,
    pub waist_size: u32,
    pub arm_size: u32,
    pub arm_length: u32,
    pub thigh_size: u32,
    pub calf_size: u32,
    pub leg_length: u32,
    pub skin_color: u32,
    pub sleeve_length: u32,
    pub shirt_tuck: u32,
    pub sock_length: u32,
    pub undershirt: u32,
    pub undershorts_tights: u32,
    pub wrist_tape: u32,
    pub wrist_tape_left_color: u32,
    pub wrist_tape_right_color: u32,
    pub ankle_tape: u32,
    pub winter_gloves: u32,
    pub winter_gloves_color: u32,
    pub eye_color: u32,
    pub hairstyle_id: u32,
    pub hair_accessory: u32,
    pub hair_color_rgb6: [u32; 3],
}

impl AppearanceFields {
    pub fn to_json(&self) -> JsonValue {
        JsonValue::Object(vec![
            ("neck_length".into(), JsonValue::Uint(self.neck_length as u64)),
            ("neck_size".into(), JsonValue::Uint(self.neck_size as u64)),
            ("shoulder_height".into(), JsonValue::Uint(self.shoulder_height as u64)),
            ("shoulder_width".into(), JsonValue::Uint(self.shoulder_width as u64)),
            ("chest_measurement".into(), JsonValue::Uint(self.chest_measurement as u64)),
            ("waist_size".into(), JsonValue::Uint(self.waist_size as u64)),
            ("arm_size".into(), JsonValue::Uint(self.arm_size as u64)),
            ("arm_length".into(), JsonValue::Uint(self.arm_length as u64)),
            ("thigh_size".into(), JsonValue::Uint(self.thigh_size as u64)),
            ("calf_size".into(), JsonValue::Uint(self.calf_size as u64)),
            ("leg_length".into(), JsonValue::Uint(self.leg_length as u64)),
            ("skin_color".into(), JsonValue::Uint(self.skin_color as u64)),
            ("sleeve_length".into(), JsonValue::Uint(self.sleeve_length as u64)),
            ("shirt_tuck".into(), JsonValue::Uint(self.shirt_tuck as u64)),
            ("sock_length".into(), JsonValue::Uint(self.sock_length as u64)),
            ("undershirt".into(), JsonValue::Uint(self.undershirt as u64)),
            (
                "undershorts_tights".into(),
                JsonValue::Uint(self.undershorts_tights as u64),
            ),
            ("wrist_tape".into(), JsonValue::Uint(self.wrist_tape as u64)),
            (
                "wrist_tape_left_color".into(),
                JsonValue::Uint(self.wrist_tape_left_color as u64),
            ),
            (
                "wrist_tape_right_color".into(),
                JsonValue::Uint(self.wrist_tape_right_color as u64),
            ),
            ("ankle_tape".into(), JsonValue::Uint(self.ankle_tape as u64)),
            ("winter_gloves".into(), JsonValue::Uint(self.winter_gloves as u64)),
            (
                "winter_gloves_color".into(),
                JsonValue::Uint(self.winter_gloves_color as u64),
            ),
            ("eye_color".into(), JsonValue::Uint(self.eye_color as u64)),
            ("hairstyle_id".into(), JsonValue::Uint(self.hairstyle_id as u64)),
            (
                "hair_accessory".into(),
                JsonValue::Uint(self.hair_accessory as u64),
            ),
            (
                "hair_color_rgb6".into(),
                JsonValue::Array(vec![
                    JsonValue::Uint(self.hair_color_rgb6[0] as u64),
                    JsonValue::Uint(self.hair_color_rgb6[1] as u64),
                    JsonValue::Uint(self.hair_color_rgb6[2] as u64),
                ]),
            ),
        ])
    }
}

/// Zero-copy binary search in sorted 64-byte `PlayerAppearance.bin` buffer.
pub fn find_appearance_record<'a>(buf: &'a [u8], cid: u64) -> Result<Option<(usize, &'a [u8; 64])>, String> {
    if buf.len() % APPEARANCE_REC_SIZE != 0 {
        return Err(format!(
            "Invalid PlayerAppearance.bin size {} (not a multiple of {})",
            buf.len(),
            APPEARANCE_REC_SIZE
        ));
    }
    let count = buf.len() / APPEARANCE_REC_SIZE;
    let mut lo = 0usize;
    let mut hi = count;
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        let off = mid * APPEARANCE_REC_SIZE;
        let mid_cid = u64::from_le_bytes(buf[off..off + 8].try_into().unwrap());
        if mid_cid < cid {
            lo = mid + 1;
        } else if mid_cid > cid {
            hi = mid;
        } else {
            let rec: &[u8; 64] = buf[off..off + 64].try_into().unwrap();
            return Ok(Some((mid, rec)));
        }
    }
    Ok(None)
}

pub fn decode_appearance_record(rec: &[u8; 64]) -> AppearanceFields {
    let p = &rec[8..60];
    AppearanceFields {
        neck_length: read_bits_le(p, 0, 4),
        neck_size: read_bits_le(p, 4, 4),
        shoulder_height: read_bits_le(p, 8, 4),
        shoulder_width: read_bits_le(p, 12, 4),
        chest_measurement: read_bits_le(p, 16, 4),
        waist_size: read_bits_le(p, 20, 4),
        arm_size: read_bits_le(p, 24, 4),
        arm_length: read_bits_le(p, 28, 4),
        thigh_size: read_bits_le(p, 32, 4),
        calf_size: read_bits_le(p, 36, 4),
        leg_length: read_bits_le(p, 40, 4),
        skin_color: read_bits_le(p, 228, 3),
        sleeve_length: read_bits_le(p, 62, 2),
        shirt_tuck: read_bits_le(p, 70, 1),
        sock_length: read_bits_le(p, 66, 2),
        undershirt: read_bits_le(p, 64, 2),
        undershorts_tights: read_bits_le(p, 68, 2),
        wrist_tape: read_bits_le(p, 60, 2),
        wrist_tape_left_color: read_bits_le(p, 56, 2),
        wrist_tape_right_color: read_bits_le(p, 58, 2),
        ankle_tape: read_bits_le(p, 71, 1),
        winter_gloves: read_bits_le(p, 72, 1),
        winter_gloves_color: read_bits_le(p, 73, 3),
        eye_color: read_bits_le(p, 276, 4),
        hairstyle_id: read_bits_le(p, 304, 9),
        hair_accessory: read_bits_le(p, 390, 1),
        hair_color_rgb6: [
            read_bits_le(p, HAIR_COLOR_RGB6_BOFFS[0], 6),
            read_bits_le(p, HAIR_COLOR_RGB6_BOFFS[1], 6),
            read_bits_le(p, HAIR_COLOR_RGB6_BOFFS[2], 6),
        ],
    }
}

/// Patch ONLY validated engine-proven fields in `rec[8..60]`, preserving all unknown bits verbatim.
pub fn patch_appearance_record(rec: &[u8; 64], updates_json: &str) -> Result<[u8; 64], String> {
    let val = parse_json(updates_json)?;
    let obj = val
        .as_object()
        .ok_or_else(|| "fields JSON must be an object".to_string())?;
    let mut out = *rec;
    let payload = &mut out[8..60];

    for (key, v) in obj {
        if key == "hair_color_rgb6" {
            let arr = v
                .as_array()
                .ok_or_else(|| "hair_color_rgb6 must be an array of 3 integers [0..63]".to_string())?;
            if arr.len() != 3 {
                return Err("hair_color_rgb6 must have exactly 3 elements".to_string());
            }
            for (idx, item) in arr.iter().enumerate() {
                let comp = item
                    .as_u64()
                    .ok_or_else(|| format!("hair_color_rgb6[{}] must be an integer 0..63", idx))?;
                if comp > 63 {
                    return Err(format!("hair_color_rgb6[{}] out of range 0..63: {}", idx, comp));
                }
                write_bits_le(payload, HAIR_COLOR_RGB6_BOFFS[idx], 6, comp as u32);
            }
        } else if let Some(spec) = APPEARANCE_SCALAR_FIELDS.iter().find(|f| f.name == key) {
            let num = v
                .as_u64()
                .ok_or_else(|| format!("Field {:?} must be an integer", key))?;
            if num < spec.min_val as u64 || num > spec.max_val as u64 {
                return Err(format!(
                    "Field {:?} out of valid range [{}..{}]: {}",
                    key, spec.min_val, spec.max_val, num
                ));
            }
            write_bits_le(payload, spec.bit_off, spec.width, num as u32);
        } else {
            return Err(format!(
                "Unknown or unverified PlayerAppearance field: {:?}",
                key
            ));
        }
    }
    Ok(out)
}

/// Clone all 52 packed appearance bytes from `donor_rec` onto `target_cid`.
pub fn clone_appearance_record(target_cid: u64, donor_rec: &[u8; 64]) -> [u8; 64] {
    let mut out = [0u8; 64];
    out[0..8].copy_from_slice(&target_cid.to_le_bytes());
    out[8..60].copy_from_slice(&donor_rec[8..60]);
    out
}

/// Patch an existing player record in-place (returning a new buffer) or insert in ascending CID order.
pub fn upsert_appearance_table(buf: &[u8], cid: u64, new_rec: &[u8; 64]) -> Result<Vec<u8>, String> {
    if buf.len() % APPEARANCE_REC_SIZE != 0 {
        return Err(format!(
            "Invalid PlayerAppearance.bin length {}",
            buf.len()
        ));
    }
    let rec_cid = u64::from_le_bytes(new_rec[0..8].try_into().unwrap());
    if rec_cid != cid {
        return Err(format!(
            "Record CID {} does not match target CID {}",
            rec_cid, cid
        ));
    }
    let count = buf.len() / APPEARANCE_REC_SIZE;
    let mut lo = 0usize;
    let mut hi = count;
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        let off = mid * APPEARANCE_REC_SIZE;
        let mid_cid = u64::from_le_bytes(buf[off..off + 8].try_into().unwrap());
        if mid_cid < cid {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    if lo < count {
        let off = lo * APPEARANCE_REC_SIZE;
        let found_cid = u64::from_le_bytes(buf[off..off + 8].try_into().unwrap());
        if found_cid == cid {
            let mut out = buf.to_vec();
            out[off..off + 64].copy_from_slice(new_rec);
            return Ok(out);
        }
    }
    let ins_off = lo * APPEARANCE_REC_SIZE;
    let mut out = Vec::with_capacity(buf.len() + APPEARANCE_REC_SIZE);
    out.extend_from_slice(&buf[..ins_off]);
    out.extend_from_slice(new_rec);
    out.extend_from_slice(&buf[ins_off..]);
    Ok(out)
}

pub fn decode_appearance_json(buf: &[u8], cid: u64) -> String {
    match find_appearance_record(buf, cid) {
        Ok(Some((idx, rec))) => {
            let fields = decode_appearance_record(rec);
            JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(true)),
                ("exists".into(), JsonValue::Bool(true)),
                ("cid".into(), JsonValue::Uint(cid)),
                ("record_index".into(), JsonValue::Uint(idx as u64)),
                ("fields".into(), fields.to_json()),
            ])
            .to_json_string()
        }
        Ok(None) => JsonValue::Object(vec![
            ("ok".into(), JsonValue::Bool(true)),
            ("exists".into(), JsonValue::Bool(false)),
            ("cid".into(), JsonValue::Uint(cid)),
        ])
        .to_json_string(),
        Err(e) => JsonValue::Object(vec![
            ("ok".into(), JsonValue::Bool(false)),
            ("error".into(), JsonValue::Str(e)),
        ])
        .to_json_string(),
    }
}

// ---------------------------------------------------------------------------
// BootsList.bin (Sorted 16-Byte <QII Records) & Boots.bin (304-Byte Catalog)
// ---------------------------------------------------------------------------

pub fn find_boot_id(boots_list_buf: &[u8], cid: u64) -> Result<Option<u32>, String> {
    if boots_list_buf.len() % BOOTSLIST_REC_SIZE != 0 {
        return Err(format!(
            "Invalid BootsList.bin size {} (not a multiple of {})",
            boots_list_buf.len(),
            BOOTSLIST_REC_SIZE
        ));
    }
    let count = boots_list_buf.len() / BOOTSLIST_REC_SIZE;
    let mut lo = 0usize;
    let mut hi = count;
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        let off = mid * BOOTSLIST_REC_SIZE;
        let mid_cid = u64::from_le_bytes(boots_list_buf[off..off + 8].try_into().unwrap());
        if mid_cid < cid {
            lo = mid + 1;
        } else if mid_cid > cid {
            hi = mid;
        } else {
            let bid = u32::from_le_bytes(boots_list_buf[off + 8..off + 12].try_into().unwrap());
            return Ok(Some(bid));
        }
    }
    Ok(None)
}

pub fn upsert_boots_list(boots_list_buf: &[u8], cid: u64, boot_id: u32) -> Result<Vec<u8>, String> {
    if boots_list_buf.len() % BOOTSLIST_REC_SIZE != 0 {
        return Err(format!("Invalid BootsList.bin size {}", boots_list_buf.len()));
    }
    let mut rec = [0u8; 16];
    rec[0..8].copy_from_slice(&cid.to_le_bytes());
    rec[8..12].copy_from_slice(&boot_id.to_le_bytes());
    let count = boots_list_buf.len() / BOOTSLIST_REC_SIZE;
    let mut lo = 0usize;
    let mut hi = count;
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        let off = mid * BOOTSLIST_REC_SIZE;
        let mid_cid = u64::from_le_bytes(boots_list_buf[off..off + 8].try_into().unwrap());
        if mid_cid < cid {
            lo = mid + 1;
        } else {
            hi = mid;
        }
    }
    if lo < count {
        let off = lo * BOOTSLIST_REC_SIZE;
        let found_cid = u64::from_le_bytes(boots_list_buf[off..off + 8].try_into().unwrap());
        if found_cid == cid {
            let mut out = boots_list_buf.to_vec();
            out[off..off + 16].copy_from_slice(&rec);
            return Ok(out);
        }
    }
    let ins_off = lo * BOOTSLIST_REC_SIZE;
    let mut out = Vec::with_capacity(boots_list_buf.len() + BOOTSLIST_REC_SIZE);
    out.extend_from_slice(&boots_list_buf[..ins_off]);
    out.extend_from_slice(&rec);
    out.extend_from_slice(&boots_list_buf[ins_off..]);
    Ok(out)
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BootEntry {
    pub boot_id: u16,
    pub brand_order: u16,
    pub name: String,
}

/// Parse `Boots.bin` (304-byte records, sorted by `(brand_order, boot_id)`).
pub fn parse_boots_catalog(boots_buf: &[u8]) -> Result<Vec<BootEntry>, String> {
    if boots_buf.len() % BOOTS_REC_SIZE != 0 {
        return Err(format!(
            "Invalid Boots.bin size {} (not a multiple of {})",
            boots_buf.len(),
            BOOTS_REC_SIZE
        ));
    }
    let count = boots_buf.len() / BOOTS_REC_SIZE;
    let mut entries = Vec::with_capacity(count);
    for i in 0..count {
        let off = i * BOOTS_REC_SIZE;
        let boot_id = u16::from_le_bytes([boots_buf[off], boots_buf[off + 1]]);
        let brand_order = u16::from_le_bytes([boots_buf[off + 2], boots_buf[off + 3]]);
        let name_slice = &boots_buf[off + 204..off + 304];
        let nul = name_slice.iter().position(|&b| b == 0).unwrap_or(name_slice.len());
        let raw_name = String::from_utf8_lossy(&name_slice[..nul]).trim().to_string();
        let name = if raw_name.is_empty() {
            format!("Boot #{}", boot_id)
        } else {
            raw_name
        };
        entries.push(BootEntry {
            boot_id,
            brand_order,
            name,
        });
    }
    entries.sort_by_key(|e| (e.brand_order, e.boot_id));
    Ok(entries)
}

pub fn parse_boots_catalog_json(boots_buf: &[u8]) -> String {
    match parse_boots_catalog(boots_buf) {
        Ok(items) => {
            let arr = items
                .into_iter()
                .map(|b| {
                    JsonValue::Object(vec![
                        ("boot_id".into(), JsonValue::Uint(b.boot_id as u64)),
                        ("name".into(), JsonValue::Str(b.name)),
                        ("brand_order".into(), JsonValue::Uint(b.brand_order as u64)),
                    ])
                })
                .collect();
            JsonValue::Object(vec![
                ("ok".into(), JsonValue::Bool(true)),
                ("boots".into(), JsonValue::Array(arr)),
            ])
            .to_json_string()
        }
        Err(e) => JsonValue::Object(vec![
            ("ok".into(), JsonValue::Bool(false)),
            ("error".into(), JsonValue::Str(e)),
        ])
        .to_json_string(),
    }
}

// ---------------------------------------------------------------------------
// Player.bin (Sorted 400-Byte Records; UTF-8 Display Name Extraction)
// ---------------------------------------------------------------------------

pub fn extract_player_bin_name(rec400: &[u8]) -> String {
    if rec400.len() < 393 {
        return String::new();
    }
    for &off in &[332usize, 271, 149, 88] {
        let slice = &rec400[off..off + 61];
        let nul = slice.iter().position(|&b| b == 0).unwrap_or(slice.len());
        let s = String::from_utf8_lossy(&slice[..nul]).trim().to_string();
        if !s.is_empty() {
            return s;
        }
    }
    String::new()
}

pub fn find_player_name(player_bin: &[u8], cid: u64) -> Result<Option<String>, String> {
    if player_bin.len() % PLAYER_REC_SIZE != 0 {
        return Err(format!(
            "Invalid Player.bin size {} (not a multiple of {})",
            player_bin.len(),
            PLAYER_REC_SIZE
        ));
    }
    let count = player_bin.len() / PLAYER_REC_SIZE;
    let mut lo = 0usize;
    let mut hi = count;
    while lo < hi {
        let mid = lo + (hi - lo) / 2;
        let off = mid * PLAYER_REC_SIZE;
        let mid_cid = u64::from_le_bytes(
            player_bin[off + PLAYER_ID_OFF..off + PLAYER_ID_OFF + 8]
                .try_into()
                .unwrap(),
        );
        if mid_cid < cid {
            lo = mid + 1;
        } else if mid_cid > cid {
            hi = mid;
        } else {
            return Ok(Some(extract_player_bin_name(&player_bin[off..off + PLAYER_REC_SIZE])));
        }
    }
    Ok(None)
}
