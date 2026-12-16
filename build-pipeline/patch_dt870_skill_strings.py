"""Patch all 18 language */string/all_diff.str tables inside dt870_mobile_and.cpk.

Replaces the vanilla "Dummy" UI strings for the 5 HAYO Custom Hybrid Skills with
their real localized names (chunk E15W, table_id 0x0160) and descriptions
(chunk E18T, table_id 0x0161) across all 18 language packs, while preserving
every existing chunk (Any10T, Any11T, Any3W, E18T[0x00B4] Power Tackle) and all
87 non-string CPK members (PlayerAppearance.bin, Player.bin, Boots.bin, etc.)
bit-for-bit identically.

Format verified against libUE4.so (Build-ID 9068c18632a8023ad3e9c6faf3fe92d9)
and dt870_mobile_and.cpk (105 files, CriWare @UTF + WESYS v2 unencrypted zlib).
"""

from __future__ import annotations

import argparse
import hashlib
import struct
import sys
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from paths_config import MODIFIED_ASSETS

DEFAULT_INPUT_CPK = MODIFIED_ASSETS / "merged_dt870_mobile_and.cpk"
DEFAULT_OUTPUT_CPK = MODIFIED_ASSETS / "dt870_mobile_and.cpk"

WESYS_UNENC_ZLIB_MAGIC = b"\xff\x20\xd1WESYS"
UTF_XOR_INIT = 0x655F
UTF_XOR_MUL = 0x4115

E15W_TABLE_ID = 0x0160
E18T_TABLE_ID = 0x0161

# Verified Custom Hybrid Skill names (chunk E15W, table_id = 0x0160)
CUSTOM_SKILL_NAMES: Dict[int, str] = {
    0x0093: "Maestro Playmaker",
    0x0094: "Phantom Dribbler",
    0x0095: "Omega Finisher",
    0x0096: "Iron Keeper",
    0x00A5: "Titan Wall",
}

# Verified Custom Hybrid Skill descriptions (chunk E18T, table_id = 0x0161)
# Preserves existing E18T[0x00B4] (Power Tackle) verbatim whenever present.
# All descriptions are strictly <= 145 ASCII chars so they wrap cleanly within
# 3-4 lines inside UE4's fixed-height Skill List modal with zero bottom clipping.
MAX_CUSTOM_SKILL_DESC_CHARS = 145

CUSTOM_SKILL_DESCRIPTIONS: Dict[int, str] = {
    0x00B5: (
        "Hybrid passing mastery: Visionary, Phenomenal & Game-changing Pass, "
        "Edged & Pinpoint Crossing, Attack Trigger, Through & One-touch Pass."
    ),
    0x00B6: (
        "Hybrid dribbling mastery: Momentum Dribbling, Acceleration Burst, "
        "Magnetic Feet, Attacking Surge, Tap Trick, Double Touch, and Sole Control."
    ),
    0x00B7: (
        "Super Blitz Curler (low-gauge banana dip): Phenomenal Finishing, "
        "Low Screamer, Willpower, Snap Strike, Long-range Curler & First-time Shot."
    ),
    0x00B8: (
        "Hybrid goalkeeper command: GK Directing Defence, GK Spirit Roar, "
        "GK High Punt, GK Low Punt, GK Long Throw, and GK Penalty Saver."
    ),
    0x00B9: (
        "Hybrid defensive mastery: Fortress, Aerial Fort, Long-reach Tackle, "
        "Power Tackle, Shadow Hunt, Interception, Blocker, and Aerial Superiority."
    ),
}

EXPECTED_LANGS = (
    "ara", "bra", "chi", "eng", "fra", "ger", "ind", "ita", "jpn",
    "kor", "mex", "por", "rus", "spa", "tha", "tur", "use", "zha",
)


# ---------------------------------------------------------------------------
# CriWare @UTF & CPK Reader / Lossless Compacting Writer
# ---------------------------------------------------------------------------

def _xor_utf_stream(data: bytes) -> bytes:
    out = bytearray(len(data))
    key = UTF_XOR_INIT
    for i, b in enumerate(data):
        out[i] = b ^ (key & 0xFF)
        key = (key * UTF_XOR_MUL) & 0xFFFFFFFF
    return bytes(out)


def decode_utf(data: bytes) -> bytes:
    if len(data) < 32:
        raise ValueError(f"@UTF buffer too short ({len(data)} < 32)")
    if data[:4] == b"@UTF":
        return data
    plain = _xor_utf_stream(data)
    if plain[:4] != b"@UTF":
        raise ValueError("Invalid CriWare @UTF signature after XOR decode")
    return plain


def encode_utf_like(original: bytes, plain: bytes) -> bytes:
    if len(original) >= 4 and original[:4] == b"@UTF":
        return plain
    encoded = _xor_utf_stream(plain)
    if decode_utf(encoded) != plain:
        raise ValueError("@UTF re-encode round-trip verification failed")
    return encoded


def _utf_kind_size(kind: int) -> int:
    if kind in (0, 1):
        return 1
    if kind in (2, 3):
        return 2
    if kind in (4, 5, 8, 10):
        return 4
    if kind in (6, 7, 9, 11):
        return 8
    raise ValueError(f"Unsupported @UTF column kind {kind}")


def parse_utf_table(raw: bytes) -> Tuple[str, List[Dict[str, Any]], bytes]:
    plain = decode_utf(raw)
    _tbl_size, ro, so, bo, tname_off = struct.unpack_from(">5I", plain, 4)
    ro += 8
    so += 8
    bo += 8
    cols, row_width, row_count = struct.unpack_from(">HHI", plain, 24)
    if ro > len(plain) or so > len(plain) or bo > len(plain):
        raise ValueError("@UTF section offset out of bounds")
    if ro + row_count * row_width > len(plain):
        raise ValueError("@UTF rows exceed buffer length")

    def cstr(idx: int) -> str:
        start = so + idx
        end = plain.index(0, start)
        return plain[start:end].decode("utf-8", errors="replace")

    num_fmts = {
        0: (">B", 1),
        1: (">b", 1),
        2: (">H", 2),
        3: (">h", 2),
        4: (">I", 4),
        5: (">i", 4),
        6: (">Q", 8),
        7: (">q", 8),
        8: (">f", 4),
        9: (">d", 8),
    }

    def read_val(kind: int, off: int) -> Tuple[Any, int]:
        if kind in num_fmts:
            fmt, sz = num_fmts[kind]
            return struct.unpack_from(fmt, plain, off)[0], off + sz
        if kind == 10:
            idx = struct.unpack_from(">I", plain, off)[0]
            return cstr(idx), off + 4
        if kind == 11:
            start, length = struct.unpack_from(">II", plain, off)
            return plain[bo + start : bo + start + length], off + 8
        raise ValueError(f"Unsupported @UTF kind {kind}")

    pos = 32
    descs: List[Tuple[str, int, int, Any]] = []
    for _ in range(cols):
        flags = plain[pos]
        name_idx = struct.unpack_from(">I", plain, pos + 1)[0]
        pos += 5
        cname = cstr(name_idx)
        storage = flags & 0xF0
        kind = flags & 0x0F
        if storage == 0x30:
            const_val, pos = read_val(kind, pos)
        elif storage in (0x50, 0x10):
            const_val = 0
        else:
            raise ValueError(f"Unsupported @UTF storage flags 0x{flags:02x}")
        descs.append((cname, storage, kind, const_val))

    rows: List[Dict[str, Any]] = []
    for r in range(row_count):
        off = ro + r * row_width
        row: Dict[str, Any] = {}
        for cname, storage, kind, const_val in descs:
            if storage == 0x50:
                val, off = read_val(kind, off)
                row[cname] = val
            else:
                row[cname] = const_val
        rows.append(row)

    return cstr(tname_off), rows, plain


def patch_utf_table(plain: bytes, updates: Dict[Tuple[int, str], int]) -> bytes:
    if len(plain) < 32 or plain[:4] != b"@UTF":
        raise ValueError("patch_utf_table requires decoded @UTF bytes")
    buf = bytearray(plain)
    ro = struct.unpack_from(">I", buf, 8)[0] + 8
    so = struct.unpack_from(">I", buf, 12)[0] + 8
    cols, width, count = struct.unpack_from(">HHI", buf, 24)

    def cstr(idx: int) -> str:
        start = so + idx
        end = buf.index(0, start)
        return buf[start:end].decode("utf-8", errors="replace")

    pos = 32
    delta = 0
    cells: Dict[Tuple[int, str], Tuple[int, int]] = {}
    for _ in range(cols):
        flags = buf[pos]
        name_idx = struct.unpack_from(">I", buf, pos + 1)[0]
        pos += 5
        cname = cstr(name_idx)
        storage = flags & 0xF0
        kind = flags & 0x0F
        sz = _utf_kind_size(kind)
        if storage == 0x30:
            for r in range(count):
                cells[(r, cname)] = (pos, kind)
            pos += sz
        elif storage == 0x50:
            for r in range(count):
                cells[(r, cname)] = (ro + r * width + delta, kind)
            delta += sz
        elif storage == 0x10:
            pass
        else:
            raise ValueError(f"Unsupported @UTF storage flags 0x{storage:02x}")

    pack_fmts = {
        0: ">B",
        1: ">b",
        2: ">H",
        3: ">h",
        4: ">I",
        5: ">i",
        6: ">Q",
        7: ">q",
    }
    written: Dict[int, int] = {}
    for (row_idx, col_name), val in updates.items():
        if (row_idx, col_name) not in cells:
            raise KeyError(f"@UTF cell ({row_idx}, {col_name}) not found")
        off, kind = cells[(row_idx, col_name)]
        if kind not in pack_fmts:
            raise ValueError(f"Cannot patch non-integer @UTF kind {kind} at ({row_idx}, {col_name})")
        if off in written and written[off] != val:
            raise ValueError(f"Shared constant cell conflict at offset {off}")
        struct.pack_into(pack_fmts[kind], buf, off, int(val))
        written[off] = int(val)
    return bytes(buf)


class CpkArchive:
    """Lossless CriWare CPK parser & compacting writer matching diy_native.Native."""

    def __init__(self, raw: bytes) -> None:
        if len(raw) < 32 or raw[:4] != b"CPK ":
            raise ValueError("Invalid CPK header magic")
        self.raw = raw

        hdr_tbl_len = struct.unpack_from("<Q", raw, 8)[0]
        _, hrows, hplain = parse_utf_table(raw[16 : 16 + hdr_tbl_len])
        if len(hrows) != 1:
            raise ValueError(f"Unexpected CPK header row count: {len(hrows)}")
        self.header = hrows[0]
        self.header_plain = hplain
        self.hdr_tbl_len = hdr_tbl_len

        for forbidden in (
            "HtocOffset", "EtocOffset", "ItocOffset", "GtocOffset",
            "HgtocOffset", "TocCrc", "EnableTocCrc", "EnableFileCrc",
        ):
            if int(self.header.get(forbidden, 0) or 0) != 0:
                raise ValueError(f"Unsupported CPK header flag {forbidden} != 0")

        self.align = int(self.header["Align"])
        self.toc_offset = int(self.header["TocOffset"])
        self.toc_size = int(self.header.get("TocSize", 0) or 0)
        self.content_offset = int(self.header["ContentOffset"])
        if self.align <= 0 or (self.align & (self.align - 1)) != 0:
            raise ValueError(f"Invalid CPK alignment: {self.align}")

        toc_tbl_len = struct.unpack_from("<Q", raw, self.toc_offset + 8)[0]
        _, trows, tplain = parse_utf_table(raw[self.toc_offset + 16 : self.toc_offset + 16 + toc_tbl_len])
        self.toc_rows = trows
        self.toc_plain = tplain
        self.toc_tbl_len = toc_tbl_len

        base = min(self.toc_offset, self.content_offset)
        self.packed: Dict[str, bytes] = {}
        self.paths_in_order: List[str] = []
        for row in self.toc_rows:
            dname = str(row.get("DirName") or "")
            fname = str(row.get("FileName") or "")
            path = f"{dname}/{fname}" if dname else fname
            abs_off = base + int(row["FileOffset"])
            fsz = int(row["FileSize"])
            if path in self.packed or abs_off < self.content_offset or abs_off + fsz > len(raw):
                raise ValueError(f"Invalid CPK member bounds for {path!r}")
            self.packed[path] = raw[abs_off : abs_off + fsz]
            self.paths_in_order.append(path)

    def repack(self, raw_replacements: Dict[str, bytes]) -> bytes:
        if self.toc_offset + self.toc_size > self.content_offset:
            raise ValueError("CPK layout is not compactable (TocOffset + TocSize > ContentOffset)")

        out = bytearray(self.raw[: self.content_offset])
        base = min(self.toc_offset, self.content_offset)
        toc_updates: Dict[Tuple[int, str], int] = {}
        total = 0

        for idx, path in enumerate(self.paths_in_order):
            payload = raw_replacements.get(path, self.packed[path])
            pad = (-len(out)) % self.align
            if pad:
                out.extend(bytes(pad))
            toc_updates[(idx, "FileOffset")] = len(out) - base
            sz = len(payload)
            toc_updates[(idx, "FileSize")] = sz
            toc_updates[(idx, "ExtractSize")] = sz
            out.extend(payload)
            total += sz

        patched_toc_plain = patch_utf_table(self.toc_plain, toc_updates)
        orig_toc_raw = self.raw[self.toc_offset + 16 : self.toc_offset + 16 + self.toc_tbl_len]
        out[self.toc_offset + 16 : self.toc_offset + 16 + self.toc_tbl_len] = encode_utf_like(
            orig_toc_raw, patched_toc_plain
        )

        hdr_updates = {
            (0, "ContentSize"): len(out) - self.content_offset,
            (0, "EnabledPackedSize"): total,
            (0, "EnabledDataSize"): total,
        }
        patched_hdr_plain = patch_utf_table(self.header_plain, hdr_updates)
        orig_hdr_raw = self.raw[16 : 16 + self.hdr_tbl_len]
        out[16 : 16 + self.hdr_tbl_len] = encode_utf_like(orig_hdr_raw, patched_hdr_plain)
        return bytes(out)


# ---------------------------------------------------------------------------
# WESYS v2 all_diff.str Parser, Patcher & Serializer
# ---------------------------------------------------------------------------

def unpack_wesys_all_diff(packed: bytes) -> Tuple[bytes, bytes]:
    """Validate unencrypted WESYS header (ff 20 d1 WESYS) and decompress payload."""
    if len(packed) < 16 or packed[:8] != WESYS_UNENC_ZLIB_MAGIC:
        raise ValueError(f"Unexpected all_diff.str WESYS header: {packed[:8].hex()}")
    comp_size, uncomp_size = struct.unpack_from("<II", packed, 8)
    if len(packed) != 16 + comp_size:
        raise ValueError(f"WESYS comp_size mismatch: len={len(packed)} != 16+{comp_size}")
    plain = zlib.decompress(packed[16:])
    if len(plain) != uncomp_size:
        raise ValueError(f"WESYS uncomp_size mismatch: {len(plain)} != {uncomp_size}")
    if uncomp_size % 16 != 0:
        raise ValueError(f"Decompressed all_diff.str not 16-byte aligned: {uncomp_size}")
    return packed[:8], plain


def pack_wesys_all_diff(magic8: bytes, plain: bytes, level: int = 6) -> bytes:
    if len(magic8) != 8 or magic8 != WESYS_UNENC_ZLIB_MAGIC:
        raise ValueError(f"Unexpected WESYS magic8: {magic8.hex()}")
    if len(plain) % 16 != 0:
        raise ValueError(f"Plain all_diff.str length {len(plain)} not 16-byte aligned")
    comp = zlib.compress(plain, level)
    wrapped = magic8 + struct.pack("<II", len(comp), len(plain)) + comp
    _, check = unpack_wesys_all_diff(wrapped)
    if check != plain:
        raise ValueError("WESYS all_diff.str round-trip verification failed")
    return wrapped


def parse_str_container(plain: bytes) -> Dict[str, Tuple[int, Dict[int, str], bytes]]:
    """Parse decompressed .str container -> {chunk_name: (table_id, {local_id: text}, raw_unpadded_chunk)}."""
    if len(plain) < 8 or len(plain) % 16 != 0:
        raise ValueError(f"Invalid .str container size: {len(plain)}")
    num_chunks, dir_off = struct.unpack_from("<II", plain, 0)
    if dir_off != 8:
        raise ValueError(f"Unexpected .str dir_off: {dir_off} (expected 8)")

    chunks: Dict[str, Tuple[int, Dict[int, str], bytes]] = {}
    prev_name: Optional[str] = None
    for i in range(num_chunks):
        chunk_off, chunk_size, name_off = struct.unpack_from("<III", plain, dir_off + i * 12)
        if chunk_off % 16 != 0:
            raise ValueError(f"Chunk {i} offset {chunk_off} not 16-byte aligned")
        if chunk_off + chunk_size > len(plain):
            raise ValueError(f"Chunk {i} exceeds container bounds ({chunk_off}+{chunk_size} > {len(plain)})")
        name_end = plain.index(0, name_off)
        cname = plain[name_off:name_end].decode("ascii")
        if prev_name is not None and cname < prev_name:
            raise ValueError(f"Chunk directory not alphabetically sorted: {prev_name!r} > {cname!r}")
        prev_name = cname

        chunk_raw = plain[chunk_off : chunk_off + chunk_size]
        num_entries, table_id = struct.unpack_from("<II", chunk_raw, 0)
        entries: Dict[int, str] = {}
        prev_lid = -1
        for j in range(num_entries):
            local_id, buf_size, char_len, str_off = struct.unpack_from("<IHHI", chunk_raw, 8 + j * 12)
            if local_id <= prev_lid:
                raise ValueError(f"Chunk {cname} entries not strictly ascending: {prev_lid:#x} >= {local_id:#x}")
            prev_lid = local_id
            if buf_size < 1 or str_off + buf_size > len(chunk_raw):
                raise ValueError(f"Chunk {cname}[{local_id:#x}] string slice out of bounds")
            if chunk_raw[str_off + buf_size - 1] != 0:
                raise ValueError(f"Chunk {cname}[{local_id:#x}] missing NUL terminator")
            utf8_bytes = chunk_raw[str_off : str_off + buf_size - 1]
            text = utf8_bytes.decode("utf-8")
            if len(utf8_bytes) + 1 != buf_size:
                raise ValueError(f"Chunk {cname}[{local_id:#x}] buf_size mismatch")
            if len(text) != char_len:
                raise ValueError(f"Chunk {cname}[{local_id:#x}] char_len {char_len} != {len(text)}")
            entries[local_id] = text

        chunks[cname] = (table_id, entries, chunk_raw)
    return chunks


def serialize_chunk(table_id: int, entries: Dict[int, str]) -> bytes:
    sorted_items = sorted(entries.items(), key=lambda kv: kv[0])
    num_entries = len(sorted_items)
    header = bytearray(struct.pack("<II", num_entries, table_id))
    str_base = 8 + num_entries * 12
    str_pool = bytearray()
    for local_id, text in sorted_items:
        utf8_bytes = text.encode("utf-8")
        buf_size = len(utf8_bytes) + 1
        char_len = len(text)
        if buf_size > 0xFFFF or char_len > 0xFFFF:
            raise ValueError(f"String too long for u16 field at local_id={local_id:#x}")
        str_off = str_base + len(str_pool)
        header.extend(struct.pack("<IHHI", local_id, buf_size, char_len, str_off))
        str_pool.extend(utf8_bytes + b"\x00")
    return bytes(header) + bytes(str_pool)


def serialize_str_container(chunks_raw: Dict[str, bytes]) -> bytes:
    """Serialize {chunk_name: unpadded_chunk_bytes} with alphabetical dir and 16-byte alignment."""
    ordered_names = sorted(chunks_raw.keys())
    num_chunks = len(ordered_names)
    dir_end = 8 + num_chunks * 12

    name_pool = bytearray()
    name_offs: List[int] = []
    for cname in ordered_names:
        name_offs.append(dir_end + len(name_pool))
        name_pool.extend(cname.encode("ascii") + b"\x00")

    hdr_pad = (-(dir_end + len(name_pool))) % 16
    cur_off = dir_end + len(name_pool) + hdr_pad

    dir_entries: List[Tuple[int, int, int]] = []
    padded_chunks: List[bytes] = []
    for cname, noff in zip(ordered_names, name_offs):
        cbytes = chunks_raw[cname]
        csize = len(cbytes)
        cpad = (-csize) % 16
        dir_entries.append((cur_off, csize, noff))
        padded_chunks.append(cbytes + b"\x00" * cpad)
        cur_off += csize + cpad

    out = bytearray(struct.pack("<II", num_chunks, 8))
    for coff, csize, noff in dir_entries:
        out.extend(struct.pack("<III", coff, csize, noff))
    out.extend(name_pool)
    out.extend(b"\x00" * hdr_pad)
    for pc in padded_chunks:
        out.extend(pc)

    if len(out) % 16 != 0:
        raise AssertionError(f"Serialized .str container size {len(out)} not 16-byte aligned")
    return bytes(out)


def patch_all_diff_member(packed: bytes) -> bytes:
    """Patch one WESYS all_diff.str member inserting E15W and merging E18T."""
    magic8, plain = unpack_wesys_all_diff(packed)
    parsed = parse_str_container(plain)

    # Preserve all untouched chunks bit-for-bit identically!
    new_chunks_raw: Dict[str, bytes] = {}
    for cname, (_tid, _entries, raw_chunk) in parsed.items():
        if cname not in ("E15W", "E18T"):
            new_chunks_raw[cname] = raw_chunk

    # Insert/merge E15W (table_id = 0x0160)
    e15w_entries: Dict[int, str] = {}
    if "E15W" in parsed:
        old_tid, old_ent, _ = parsed["E15W"]
        if old_tid != E15W_TABLE_ID:
            raise ValueError(f"Unexpected existing E15W table_id {old_tid:#x}")
        e15w_entries.update(old_ent)
    e15w_entries.update(CUSTOM_SKILL_NAMES)
    new_chunks_raw["E15W"] = serialize_chunk(E15W_TABLE_ID, e15w_entries)

    # Merge into E18T (table_id = 0x0161), preserving existing 0x00B4 verbatim!
    e18t_entries: Dict[int, str] = {}
    if "E18T" in parsed:
        old_tid, old_ent, _ = parsed["E18T"]
        if old_tid != E18T_TABLE_ID:
            raise ValueError(f"Unexpected existing E18T table_id {old_tid:#x}")
        e18t_entries.update(old_ent)
    e18t_entries.update(CUSTOM_SKILL_DESCRIPTIONS)
    new_chunks_raw["E18T"] = serialize_chunk(E18T_TABLE_ID, e18t_entries)

    new_plain = serialize_str_container(new_chunks_raw)
    return pack_wesys_all_diff(magic8, new_plain, level=6)


# ---------------------------------------------------------------------------
# End-to-End Patch & Round-Trip Verification
# ---------------------------------------------------------------------------

def patch_cpk(src_path: Path, dst_path: Path) -> Dict[str, Any]:
    src_bytes = src_path.read_bytes()
    cpk = CpkArchive(src_bytes)

    all_diff_paths = sorted(p for p in cpk.paths_in_order if p.endswith("/string/all_diff.str"))
    found_langs = tuple(p.split("/", 1)[0] for p in all_diff_paths)
    if found_langs != EXPECTED_LANGS:
        raise ValueError(f"Unexpected language set in {src_path}: {found_langs}")

    replacements: Dict[str, bytes] = {}
    for path in all_diff_paths:
        replacements[path] = patch_all_diff_member(cpk.packed[path])

    patched_bytes = cpk.repack(replacements)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dst_path.with_name(dst_path.name + ".tmp")
    tmp_path.write_bytes(patched_bytes)
    tmp_path.replace(dst_path)

    return verify_patched_cpk(src_path, dst_path)


def verify_patched_cpk(src_path: Path, dst_path: Path) -> Dict[str, Any]:
    orig_bytes = src_path.read_bytes()
    new_bytes = dst_path.read_bytes()
    orig_cpk = CpkArchive(orig_bytes)
    new_cpk = CpkArchive(new_bytes)

    if new_cpk.paths_in_order != orig_cpk.paths_in_order:
        raise AssertionError("CPK member list or order changed!")

    all_diff_count = 0
    preserved_other_count = 0
    preserved_b4_langs: List[str] = []

    for path in orig_cpk.paths_in_order:
        if path.endswith("/string/all_diff.str"):
            all_diff_count += 1
            lang = path.split("/", 1)[0]
            _, orig_plain = unpack_wesys_all_diff(orig_cpk.packed[path])
            _, new_plain = unpack_wesys_all_diff(new_cpk.packed[path])
            orig_chunks = parse_str_container(orig_plain)
            new_chunks = parse_str_container(new_plain)

            expected_chunk_names = ["Any10T", "Any11T", "Any3W", "E15W", "E18T"]
            if list(new_chunks.keys()) != expected_chunk_names:
                raise AssertionError(f"{path}: chunks {list(new_chunks.keys())} != {expected_chunk_names}")

            # Verify untouched chunks bit-for-bit identical!
            for keep_c in ("Any10T", "Any11T", "Any3W"):
                if new_chunks[keep_c][2] != orig_chunks[keep_c][2]:
                    raise AssertionError(f"{path}: chunk {keep_c} bytes changed!")

            # Verify E15W (table_id=0x0160)
            e15w_tid, e15w_map, _ = new_chunks["E15W"]
            if e15w_tid != E15W_TABLE_ID or e15w_map != CUSTOM_SKILL_NAMES:
                raise AssertionError(f"{path}: E15W mismatch (tid={e15w_tid:#x})")
            if e15w_map[0x0095] != "Omega Finisher":
                raise AssertionError(f"{path}: E15W[0x0095] != 'Omega Finisher'")

            # Verify E18T (table_id=0x0161) including preserved 0x00B4 Power Tackle
            e18t_tid, e18t_map, _ = new_chunks["E18T"]
            if e18t_tid != E18T_TABLE_ID:
                raise AssertionError(f"{path}: E18T table_id {e18t_tid:#x} != 0x0161")
            if "E18T" in orig_chunks and 0x00B4 in orig_chunks["E18T"][1]:
                if e18t_map.get(0x00B4) != orig_chunks["E18T"][1][0x00B4]:
                    raise AssertionError(f"{path}: E18T[0x00B4] Power Tackle modified!")
                preserved_b4_langs.append(lang)
            for lid, expected_desc in CUSTOM_SKILL_DESCRIPTIONS.items():
                if not expected_desc.isascii() or len(expected_desc) > MAX_CUSTOM_SKILL_DESC_CHARS:
                    raise AssertionError(
                        f"{path}: E18T[{lid:#x}] exceeds {MAX_CUSTOM_SKILL_DESC_CHARS} ASCII chars (len={len(expected_desc)})"
                    )
                if e18t_map.get(lid) != expected_desc:
                    raise AssertionError(f"{path}: E18T[{lid:#x}] description mismatch")
        else:
            if new_cpk.packed[path] != orig_cpk.packed[path]:
                raise AssertionError(f"Non-string member {path} changed bytes!")
            preserved_other_count += 1

    if all_diff_count != 18:
        raise AssertionError(f"Expected 18 all_diff.str members, got {all_diff_count}")
    if len(preserved_b4_langs) != 9:
        raise AssertionError(f"Expected 9 preserved E18T[0x00B4] languages, got {len(preserved_b4_langs)}")

    # Verify critical binary DB members explicitly exist and are byte-identical
    for critical in (
        "common/etc/appearance/PlayerAppearance.bin",
        "common/etc/pesdb/Player.bin",
        "common/etc/pesdb/Boots.bin",
        "common/etc/appearance/BootsList.bin",
    ):
        if critical not in new_cpk.packed or new_cpk.packed[critical] != orig_cpk.packed[critical]:
            raise AssertionError(f"Critical member {critical} missing or altered!")

    return {
        "src_path": str(src_path),
        "dst_path": str(dst_path),
        "src_bytes": len(orig_bytes),
        "src_sha256": hashlib.sha256(orig_bytes).hexdigest(),
        "dst_bytes": len(new_bytes),
        "dst_sha256": hashlib.sha256(new_bytes).hexdigest(),
        "total_members": len(new_cpk.paths_in_order),
        "all_diff_patched": all_diff_count,
        "preserved_other_members": preserved_other_count,
        "preserved_e18t_00b4_langs": preserved_b4_langs,
    }


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Patch 18-language all_diff.str custom skill names/descriptions in dt870_mobile_and.cpk")
    ap.add_argument("--input", type=Path, default=DEFAULT_INPUT_CPK, help="Source dt870_mobile_and.cpk")
    ap.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_CPK, help="Destination patched dt870_mobile_and.cpk")
    ap.add_argument("--verify-only", action="store_true", help="Verify existing --output against --input without modifying")
    args = ap.parse_args(argv)

    if args.verify_only:
        res = verify_patched_cpk(args.input, args.output)
    else:
        res = patch_cpk(args.input, args.output)

    print(
        f"[OK] Patched & verified {res['dst_path']}\n"
        f"     src: {res['src_bytes']:,} B (sha256={res['src_sha256']})\n"
        f"     dst: {res['dst_bytes']:,} B (sha256={res['dst_sha256']})\n"
        f"     members: {res['total_members']} total ({res['all_diff_patched']} all_diff.str patched, "
        f"{res['preserved_other_members']} byte-identical)\n"
        f"     E18T[0x00B4] preserved verbatim in {len(res['preserved_e18t_00b4_langs'])}/9 langs: "
        f"{', '.join(res['preserved_e18t_00b4_langs'])}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
