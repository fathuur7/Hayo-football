#!/usr/bin/env python3
"""HAYO FOOTBALL UE4 Intro Video (WEPES_CI.usm) & Idsphone.pak Rebranding Pipeline.

End-to-end verified pipeline:
1. Extracts `PesMobile/Content/Paks/Idsphone.pak` from `v39.apk -> assets/pc0000_mobile_and.pak`
   into `$HAYO_TEMP_DIR/_vid_tmp/`.
2. Runs a mandatory byte-exact NO-OP round-trip verification of the UE4 Pak v11 parser/writer
   on `Idsphone.pak` (verifying SHA-256 identity against the original PAK).
3. Renders a 4.00-second (240 frames @ 60fps, 848x480 mod-16 aligned) matte obsidian & champagne-gold
   HAYO FOOTBALL animated studio intro matching `splashscreen_landscape.png` (`HF` shield crest,
   diagonal metallic light sweep, `HAYO FOOTBALL` wordmark, `MATCHDAY EDITION · @Hayoyoyoj`)
   plus a subtle bespoke 48kHz stereo studio sound sting.
4. Encodes video via FFmpeg `libvpx-vp9` (Profile 0, yuv420p, smpte170m, tv range, IVF — matching
   219/225 official Konami `.usm` movies in `Idsphone.pak` & `libUE4.so`'s VP9 Decoder v1.8.1)
   and audio via FFmpeg `adpcm_adx` upgraded to 288-byte CRI ADX v4 header (matching original
   `WEPES_CI.usm` `@SFA` track).
5. Muxes `@SFV` + `@SFA` into a spec-exact CRI Sofdec2 `.usm` (`CRID` + `VIDEO_HDRINFO` +
   `AUDIO_HDRINFO` + `VIDEO_SEEKINFO` + 32-byte aligned interleaved stream chunks + `#END` markers).
6. Runs mandatory round-trip demux & FFmpeg decode verification on the generated `.usm` and
   produces a 4-frame decoded contact sheet for visual inspection.
7. Repacks `Idsphone.pak` (replacing only `Qualities/Middle/intro/WEPES_CI.usm`) and streams
   `$HAYO_ASSETS_DIR/pc0000_mobile_and.pak` (uncompressed ZIP_STORED
   preserving the other 14 entries byte-for-byte), then reads back and verifies `WEPES_CI.usm`
   directly from the final `modified_assets/pc0000_mobile_and.pak`.
"""

from __future__ import annotations

import argparse
import hashlib
import math
import os
import shutil
import struct
import subprocess
import sys
import wave
import zipfile
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ---------------------------------------------------------------------------
# Workspace & Tool Paths (configured dynamically via paths_config.py)
# ---------------------------------------------------------------------------
from paths_config import (
    APKS_DIR,
    ARTIFACTS_DIR,
    FFMPEG_BIN,
    FFPROBE_BIN,
    FONTS_DIR,
    MODIFIED_ASSETS,
    TEMP_ROOT,
    WORK_DIR,
    default_font_candidates,
)

REPO_ROOT = WORK_DIR
SRC_APK = Path(os.environ.get("HAYO_SRC_APK", str(APKS_DIR / "73efootball_V14_MOD73_v39.apk")))
TMP_DIR = TEMP_ROOT / "_vid_tmp"
OUT_MOD_PAK = MODIFIED_ASSETS / "pc0000_mobile_and.pak"

BRAIN_CONTACT_SHEET = ARTIFACTS_DIR / "intro_contact_sheet.png"
COORDINATOR_CONTACT_SHEET = ARTIFACTS_DIR / "intro_contact_sheet_copy.png"

FFMPEG_EXE = FFMPEG_BIN
FFPROBE_EXE = FFPROBE_BIN
FONT_DIR = FONTS_DIR

TARGET_PAK_ENTRY = "PesMobile/Content/Paks/Idsphone.pak"
TARGET_USM_REL = "Qualities/Middle/intro/WEPES_CI.usm"

# Video & Audio Spec (verified from libUE4.so criVvp9 @ 0x8ab0c70..0x8ab0de8 + Konami VP9 USMs in Idsphone.pak)
# CRITICAL: libUE4.so criVvp9 aligns Y stride to 8 bytes ((W+7)&~7) and U/V chroma stride to 8 bytes
# (((W>>1)+7)&~7), copying only (W>>1) bytes per chroma row. Any non-mod-16 width (such as 840 -> uv_w=420,
# uv_stride=424) leaves 4 unwritten 0x00 chroma columns (= 8 luma px) on the right edge -> bright green (0,166,0).
# Using 848x480 (53x16 by 30x16 -> y_stride=848==y_w, uv_stride=424==uv_w) eliminates ALL padding columns!
VID_W = 848
VID_H = 480
assert VID_W % 16 == 0 and VID_H % 16 == 0, f"VP9 dims must be mod-16 for CRI criVvp9: {VID_W}x{VID_H}"
assert ((VID_W + 7) & ~7) == VID_W and (((VID_W >> 1) + 7) & ~7) == (VID_W >> 1)
VID_FPS = 60
VID_DURATION_SEC = 4.0
VID_TOTAL_FRAMES = int(VID_FPS * VID_DURATION_SEC)  # 240 frames
VID_KEYINT = 30
AUDIO_SR = 48000
AUDIO_CHANNELS = 2
AUDIO_SAMPLES = int(AUDIO_SR * VID_DURATION_SEC)    # 192,000 samples

# UE4 Pak v11 Constants (verified from Idsphone.pak in v39.apk)
UE4_PAK_MAGIC = 0x5A6F12E1
UE4_PAK_VERSION = 11
UE4_PAK_INFO_SIZE = 221
UE4_ZLIB_BLOCK_SIZE = 65536
UE4_ZLIB_LEVEL = 6

# Palette (1:1 synchronized with BootScreenUi.java & splashscreen_landscape.png)
BG_CANVAS = (10, 13, 18)          # #0A0D12
BG_DEEP = (5, 7, 10)              # #05070A
GOLD_BRIGHT = (245, 226, 166)     # #F5E2A6
GOLD_LIGHT = (229, 199, 123)      # #E5C77B
GOLD_MAIN = (212, 175, 90)        # #D4AF5A
GOLD_DARK = (176, 136, 52)        # #B08834
INK_PRIMARY = (243, 245, 248)     # #F3F5F8
INK_MUTED = (128, 140, 162)       # #808CA2


# ---------------------------------------------------------------------------
# SubFile helper for zero-copy streaming of nested uncompressed ZIPs
# ---------------------------------------------------------------------------
class SubFile:
    def __init__(self, fp, start: int, size: int):
        self.fp = fp
        self.start = start
        self.size = size
        self.pos = 0

    def seekable(self) -> bool:
        return True

    def readable(self) -> bool:
        return True

    def seek(self, offset: int, whence: int = 0) -> int:
        if whence == 0:
            self.pos = offset
        elif whence == 1:
            self.pos += offset
        elif whence == 2:
            self.pos = self.size + offset
        self.pos = max(0, min(self.size, self.pos))
        return self.pos

    def tell(self) -> int:
        return self.pos

    def read(self, n: int = -1) -> bytes:
        if n < 0:
            n = self.size - self.pos
        n = min(n, self.size - self.pos)
        if n <= 0:
            return b""
        self.fp.seek(self.start + self.pos)
        data = self.fp.read(n)
        self.pos += len(data)
        return data


def open_inner_pc0000_zip(apk_path: Path):
    """Locate uncompressed `assets/pc0000_mobile_and.pak` inside the APK and return (raw_fp, SubFile)."""
    with zipfile.ZipFile(apk_path, "r") as apk:
        zi = apk.getinfo("assets/pc0000_mobile_and.pak")
        if zi.compress_type != zipfile.ZIP_STORED:
            raise RuntimeError(f"Expected ZIP_STORED for assets/pc0000_mobile_and.pak, got {zi.compress_type}")
        hdr_off = zi.header_offset
        file_size = zi.file_size

    raw_fp = open(apk_path, "rb")
    raw_fp.seek(hdr_off)
    lh = raw_fp.read(30)
    sig, _, _, _, _, _, _, _, _, fnl, exl = struct.unpack("<4sHHHHHIIIHH", lh)
    if sig != b"PK\x03\x04":
        raw_fp.close()
        raise RuntimeError(f"Unexpected ZIP local header signature {sig!r}")
    data_off = hdr_off + 30 + fnl + exl
    return raw_fp, SubFile(raw_fp, data_off, file_size)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(4 * 1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# PART 1: UE4 Pak v11 Parser, Verifier & Tail-Repacker
# ---------------------------------------------------------------------------
def _read_fstring(buf: bytes, pos: int) -> Tuple[str, int]:
    slen, = struct.unpack_from("<i", buf, pos)
    pos += 4
    if slen < 0:
        raw = buf[pos : pos + (-slen) * 2]
        pos += (-slen) * 2
        return raw.decode("utf-16le").rstrip("\x00"), pos
    raw = buf[pos : pos + slen]
    pos += slen
    return raw.decode("utf-8").rstrip("\x00"), pos


def _write_fstring(s: str) -> bytes:
    raw = s.encode("utf-8") + b"\x00"
    return struct.pack("<i", len(raw)) + raw


def parse_ue4_pak_v11(pak_path: Path) -> Dict:
    """Parse a UE4 Pak v11 file (unencrypted index), verifying all index SHA-1 hashes."""
    fsize = pak_path.stat().st_size
    if fsize < UE4_PAK_INFO_SIZE:
        raise ValueError(f"PAK too small: {fsize}")

    with open(pak_path, "rb") as f:
        info_start = fsize - UE4_PAK_INFO_SIZE
        f.seek(info_start)
        info_raw = f.read(UE4_PAK_INFO_SIZE)

        guid = info_raw[0:16]
        b_enc = info_raw[16]
        magic, version, idx_off, idx_size = struct.unpack_from("<IIQQ", info_raw, 17)
        idx_hash = info_raw[41:61]
        comp_methods = info_raw[61:221]

        if magic != UE4_PAK_MAGIC:
            raise ValueError(f"Bad UE4 PAK magic: {magic:#x}")
        if version != UE4_PAK_VERSION:
            raise ValueError(f"Expected PAK v11, got v{version}")
        if b_enc != 0:
            raise ValueError("Encrypted PAK index is not supported")

        f.seek(idx_off)
        prim_idx = f.read(idx_size)
        if hashlib.sha1(prim_idx).digest() != idx_hash:
            raise ValueError("Primary Index SHA-1 mismatch")

        pos = 0
        mount_point, pos = _read_fstring(prim_idx, pos)
        num_entries, path_hash_seed = struct.unpack_from("<iQ", prim_idx, pos)
        pos += 12

        has_phi, = struct.unpack_from("<i", prim_idx, pos)
        pos += 4
        if not has_phi:
            raise ValueError("Expected PathHashIndex in Pak v11")
        phi_off, phi_size = struct.unpack_from("<QQ", prim_idx, pos)
        pos += 16
        phi_hash = prim_idx[pos : pos + 20]
        pos += 20

        has_fdi, = struct.unpack_from("<i", prim_idx, pos)
        pos += 4
        if not has_fdi:
            raise ValueError("Expected FullDirectoryIndex in Pak v11")
        fdi_off, fdi_size = struct.unpack_from("<QQ", prim_idx, pos)
        pos += 16
        fdi_hash = prim_idx[pos : pos + 20]
        pos += 20

        enc_len, = struct.unpack_from("<i", prim_idx, pos)
        pos += 4
        enc_entries = prim_idx[pos : pos + enc_len]
        pos += enc_len

        legacy_num, = struct.unpack_from("<i", prim_idx, pos)
        pos += 4
        if pos != len(prim_idx):
            raise ValueError(f"Primary index trailing bytes: {pos}/{len(prim_idx)}")

        f.seek(phi_off)
        phi_data = f.read(phi_size)
        if hashlib.sha1(phi_data).digest() != phi_hash:
            raise ValueError("PathHashIndex SHA-1 mismatch")

        f.seek(fdi_off)
        fdi_data = f.read(fdi_size)
        if hashlib.sha1(fdi_data).digest() != fdi_hash:
            raise ValueError("FullDirectoryIndex SHA-1 mismatch")

        # Parse FullDirectoryIndex
        p = 0
        num_dirs, = struct.unpack_from("<i", fdi_data, p)
        p += 4
        files: Dict[str, int] = {}
        for _ in range(num_dirs):
            dname, p = _read_fstring(fdi_data, p)
            nf, = struct.unpack_from("<i", fdi_data, p)
            p += 4
            for _ in range(nf):
                fname, p = _read_fstring(fdi_data, p)
                eoff, = struct.unpack_from("<i", fdi_data, p)
                p += 4
                files[dname + fname] = eoff

        if len(files) != num_entries:
            raise ValueError(f"Entry count mismatch: {len(files)} vs {num_entries}")

    return {
        "file_size": fsize,
        "guid": guid,
        "b_enc": b_enc,
        "version": version,
        "idx_off": idx_off,
        "idx_size": idx_size,
        "idx_hash": idx_hash,
        "comp_methods": comp_methods,
        "mount_point": mount_point,
        "num_entries": num_entries,
        "path_hash_seed": path_hash_seed,
        "phi_off": phi_off,
        "phi_size": phi_size,
        "phi_hash": phi_hash,
        "phi_data": phi_data,
        "fdi_off": fdi_off,
        "fdi_size": fdi_size,
        "fdi_hash": fdi_hash,
        "fdi_data": fdi_data,
        "enc_entries": enc_entries,
        "legacy_num": legacy_num,
        "files": files,
    }


def decode_encoded_pak_entry(buf: bytes, off: int) -> Dict:
    flags, = struct.unpack_from("<I", buf, off)
    o = off + 4
    is_offset_32 = (flags >> 31) & 1
    is_size_32 = (flags >> 30) & 1
    is_uncomp_size_32 = (flags >> 29) & 1
    comp_method_idx = (flags >> 23) & 0x3F
    is_encrypted = (flags >> 22) & 1
    comp_blocks_cnt = (flags >> 6) & 0xFFFF
    comp_block_size = (flags & 0x3F) << 11
    if comp_block_size == (0x3F << 11):
        comp_block_size, = struct.unpack_from("<I", buf, o)
        o += 4
    if is_offset_32:
        offset, = struct.unpack_from("<I", buf, o)
        o += 4
    else:
        offset, = struct.unpack_from("<Q", buf, o)
        o += 8
    if is_uncomp_size_32:
        uncomp_size, = struct.unpack_from("<I", buf, o)
        o += 4
    else:
        uncomp_size, = struct.unpack_from("<Q", buf, o)
        o += 8
    if comp_method_idx != 0:
        if is_size_32:
            comp_size, = struct.unpack_from("<I", buf, o)
            o += 4
        else:
            comp_size, = struct.unpack_from("<Q", buf, o)
            o += 8
    else:
        comp_size = uncomp_size
    blocks = []
    if comp_method_idx != 0:
        if comp_blocks_cnt == 1 and not is_encrypted:
            blocks = [comp_size]
        else:
            for _ in range(comp_blocks_cnt):
                bs, = struct.unpack_from("<I", buf, o)
                o += 4
                blocks.append(bs)
    return {
        "flags": flags,
        "comp_idx": comp_method_idx,
        "offset": offset,
        "uncomp_size": uncomp_size,
        "comp_size": comp_size,
        "is_enc": is_encrypted,
        "num_blocks": comp_blocks_cnt,
        "block_size": comp_block_size,
        "blocks": blocks,
        "end_off": o,
    }


def extract_entry_from_pak(pak_path: Path, pak_meta: Dict, rel_path: str) -> bytes:
    """Extract and SHA-1-verify a single entry from a parsed UE4 Pak v11 file."""
    eoff = pak_meta["files"][rel_path]
    dec = decode_encoded_pak_entry(pak_meta["enc_entries"], eoff)
    off = dec["offset"]
    with open(pak_path, "rb") as f:
        f.seek(off)
        hdr_pos, hdr_csize, hdr_usize, hdr_cmethod = struct.unpack("<QQQI", f.read(28))
        hdr_sha1 = f.read(20)
        if hdr_pos != 0:
            raise ValueError(f"Expected inline FPakEntry pos=0, got {hdr_pos}")
        if hdr_csize != dec["comp_size"] or hdr_usize != dec["uncomp_size"] or hdr_cmethod != dec["comp_idx"]:
            raise ValueError(f"Inline header mismatch vs EncodedPakEntries for {rel_path}")
        block_ranges = []
        if hdr_cmethod != 0:
            bcnt, = struct.unpack("<I", f.read(4))
            for _ in range(bcnt):
                block_ranges.append(struct.unpack("<QQ", f.read(16)))
        hdr_flags, hdr_bsize = struct.unpack("<BI", f.read(5))
        if hdr_flags != 0:
            raise ValueError(f"Unsupported FPakEntry flags={hdr_flags}")

        if hdr_cmethod == 0:
            raw = f.read(hdr_usize)
            if hashlib.sha1(raw).digest() != hdr_sha1:
                raise ValueError(f"Uncompressed SHA-1 mismatch for {rel_path}")
            return raw

        if hdr_cmethod != 1:
            raise ValueError(f"Unsupported compression method index {hdr_cmethod}")

        comp_all = bytearray()
        uncomp_all = bytearray()
        for bs, be in block_ranges:
            f.seek(off + bs)
            cdata = f.read(be - bs)
            comp_all.extend(cdata)
            uncomp_all.extend(zlib.decompress(cdata))

        if len(comp_all) != hdr_csize:
            raise ValueError(f"Compressed size mismatch for {rel_path}: {len(comp_all)} != {hdr_csize}")
        if hashlib.sha1(comp_all).digest() != hdr_sha1:
            raise ValueError(f"Compressed SHA-1 mismatch for {rel_path}")
        if len(uncomp_all) != hdr_usize:
            raise ValueError(f"Uncompressed size mismatch for {rel_path}: {len(uncomp_all)} != {hdr_usize}")
        return bytes(uncomp_all)


def build_encoded_pak_entry(
    offset: int,
    uncomp_size: int,
    comp_size: int,
    comp_method_idx: int,
    block_sizes: Sequence[int],
    block_size: int = UE4_ZLIB_BLOCK_SIZE,
) -> bytes:
    """Serialize a UE4 Pak v11 bitfield EncodedPakEntry (verified bit-exact vs Idsphone.pak)."""
    is_offset_32 = 1 if offset <= 0xFFFFFFFF else 0
    is_size_32 = 1 if comp_size <= 0xFFFFFFFF else 0
    is_uncomp_size_32 = 1 if uncomp_size <= 0xFFFFFFFF else 0
    num_blocks = len(block_sizes) if comp_method_idx != 0 else 0

    if comp_method_idx == 0:
        bsize_field = 0
        extra_bsize = b""
    else:
        # Single-block compressed entries in UE4 store ceil(uncomp_size / 2048) if uncomp_size < block_size,
        # or standard 65536 (32 << 11) for multi-block files.
        eff_bsize = block_size
        if num_blocks == 1 and uncomp_size < block_size:
            eff_bsize = ((uncomp_size + 2047) // 2048) * 2048
        if (eff_bsize % 2048 == 0) and (eff_bsize // 2048) < 0x3F:
            bsize_field = eff_bsize // 2048
            extra_bsize = b""
        else:
            bsize_field = 0x3F
            extra_bsize = struct.pack("<I", eff_bsize)

    flags = (
        (is_offset_32 << 31)
        | (is_size_32 << 30)
        | (is_uncomp_size_32 << 29)
        | ((comp_method_idx & 0x3F) << 23)
        | ((num_blocks & 0xFFFF) << 6)
        | (bsize_field & 0x3F)
    )

    out = bytearray()
    out.extend(struct.pack("<I", flags))
    out.extend(extra_bsize)
    out.extend(struct.pack("<I" if is_offset_32 else "<Q", offset))
    out.extend(struct.pack("<I" if is_uncomp_size_32 else "<Q", uncomp_size))
    if comp_method_idx != 0:
        out.extend(struct.pack("<I" if is_size_32 else "<Q", comp_size))
        if num_blocks > 1:
            for bs in block_sizes:
                out.extend(struct.pack("<I", bs))
    return bytes(out)


def repack_idsphone_pak_tail_entry(
    orig_pak: Path,
    out_pak: Path,
    target_rel: str,
    new_payload: bytes,
    compress: bool = True,
) -> Dict:
    """Replace the final entry (`Qualities/Middle/intro/WEPES_CI.usm`) in UE4 Pak v11 `Idsphone.pak`.

    Because `WEPES_CI.usm` is verified to be the final entry in BOTH the data section and
    `EncodedPakEntries`, all 224 preceding entries, `PathHashIndex`, and `FullDirectoryIndex`
    stay 100% byte-identical and at unchanged offsets.
    """
    meta = parse_ue4_pak_v11(orig_pak)
    if target_rel not in meta["files"]:
        raise KeyError(f"{target_rel} not found in {orig_pak}")

    target_eoff = meta["files"][target_rel]
    target_dec = decode_encoded_pak_entry(meta["enc_entries"], target_eoff)

    # Strict safety assertion: target MUST be the final entry in both EncodedPakEntries and data!
    if target_dec["end_off"] != len(meta["enc_entries"]):
        raise RuntimeError(
            f"Safety abort: {target_rel} is not the last EncodedPakEntry "
            f"({target_dec['end_off']} != {len(meta['enc_entries'])})"
        )

    for rel, eoff in meta["files"].items():
        if rel == target_rel:
            continue
        d = decode_encoded_pak_entry(meta["enc_entries"], eoff)
        if d["offset"] >= target_dec["offset"]:
            raise RuntimeError(f"Safety abort: {rel} offset {d['offset']} >= target {target_dec['offset']}")
        if eoff >= target_eoff:
            raise RuntimeError(f"Safety abort: {rel} enc_off {eoff} >= target {target_eoff}")

    data_prefix_len = target_dec["offset"]
    uncomp_size = len(new_payload)

    # Compress with UE4 Zlib level 6, 65536-byte blocks
    if compress:
        comp_method_idx = 1
        blocks: List[bytes] = []
        for i in range(0, uncomp_size, UE4_ZLIB_BLOCK_SIZE):
            blocks.append(zlib.compress(new_payload[i : i + UE4_ZLIB_BLOCK_SIZE], UE4_ZLIB_LEVEL))
        block_sizes = [len(b) for b in blocks]
        comp_bytes = b"".join(blocks)
        comp_size = len(comp_bytes)
        entry_sha1 = hashlib.sha1(comp_bytes).digest()
        hdr_bsize = UE4_ZLIB_BLOCK_SIZE if len(blocks) > 1 else uncomp_size
        # Inline FPakEntry header: 28 + 20 + 4 + 16*N + 5
        inline_hdr_len = 28 + 20 + 4 + 16 * len(blocks) + 5
        inline_hdr = bytearray()
        inline_hdr.extend(struct.pack("<QQQI", 0, comp_size, uncomp_size, comp_method_idx))
        inline_hdr.extend(entry_sha1)
        inline_hdr.extend(struct.pack("<I", len(blocks)))
        rel_pos = inline_hdr_len
        for bs in block_sizes:
            inline_hdr.extend(struct.pack("<QQ", rel_pos, rel_pos + bs))
            rel_pos += bs
        inline_hdr.extend(struct.pack("<BI", 0, hdr_bsize))
        assert len(inline_hdr) == inline_hdr_len
        new_entry_blob = bytes(inline_hdr) + comp_bytes
    else:
        comp_method_idx = 0
        block_sizes = []
        comp_size = uncomp_size
        entry_sha1 = hashlib.sha1(new_payload).digest()
        inline_hdr = bytearray()
        inline_hdr.extend(struct.pack("<QQQI", 0, comp_size, uncomp_size, 0))
        inline_hdr.extend(entry_sha1)
        inline_hdr.extend(struct.pack("<BI", 0, 0))
        new_entry_blob = bytes(inline_hdr) + new_payload

    # Rebuild EncodedPakEntries (prefix untouched + new final entry)
    new_enc_tail = build_encoded_pak_entry(
        offset=data_prefix_len,
        uncomp_size=uncomp_size,
        comp_size=comp_size,
        comp_method_idx=comp_method_idx,
        block_sizes=block_sizes,
        block_size=UE4_ZLIB_BLOCK_SIZE,
    )
    new_enc_entries = meta["enc_entries"][:target_eoff] + new_enc_tail

    # Compute exact section offsets
    new_idx_off = data_prefix_len + len(new_entry_blob)
    # Build primary index once with placeholder offsets to know its exact byte size
    mp_bytes = _write_fstring(meta["mount_point"])

    def build_prim_idx(phi_off_val: int, fdi_off_val: int) -> bytes:
        p = bytearray()
        p.extend(mp_bytes)
        p.extend(struct.pack("<iQ", meta["num_entries"], meta["path_hash_seed"]))
        p.extend(struct.pack("<iQQ", 1, phi_off_val, len(meta["phi_data"])))
        p.extend(meta["phi_hash"])
        p.extend(struct.pack("<iQQ", 1, fdi_off_val, len(meta["fdi_data"])))
        p.extend(meta["fdi_hash"])
        p.extend(struct.pack("<i", len(new_enc_entries)))
        p.extend(new_enc_entries)
        p.extend(struct.pack("<i", meta["legacy_num"]))
        return bytes(p)

    prim_idx_len = len(build_prim_idx(0, 0))
    new_phi_off = new_idx_off + prim_idx_len
    new_fdi_off = new_phi_off + len(meta["phi_data"])
    new_prim_idx = build_prim_idx(new_phi_off, new_fdi_off)
    assert len(new_prim_idx) == prim_idx_len
    new_idx_hash = hashlib.sha1(new_prim_idx).digest()

    # Build 221-byte FPakInfo footer
    footer = bytearray()
    footer.extend(meta["guid"])
    footer.append(meta["b_enc"])
    footer.extend(struct.pack("<IIQQ", UE4_PAK_MAGIC, UE4_PAK_VERSION, new_idx_off, len(new_prim_idx)))
    footer.extend(new_idx_hash)
    footer.extend(meta["comp_methods"])
    assert len(footer) == UE4_PAK_INFO_SIZE

    # Stream copy unchanged 224-entry prefix, then append updated entry + index + footer
    out_pak.parent.mkdir(parents=True, exist_ok=True)
    with open(orig_pak, "rb") as src, open(out_pak, "wb") as dst:
        rem = data_prefix_len
        while rem > 0:
            chunk = src.read(min(4 * 1024 * 1024, rem))
            if not chunk:
                raise EOFError("Unexpected EOF while copying PAK prefix")
            dst.write(chunk)
            rem -= len(chunk)
        dst.write(new_entry_blob)
        dst.write(new_prim_idx)
        dst.write(meta["phi_data"])
        dst.write(meta["fdi_data"])
        dst.write(footer)

    return {
        "out_size": out_pak.stat().st_size,
        "new_idx_off": new_idx_off,
        "new_idx_size": len(new_prim_idx),
        "entry_uncomp_size": uncomp_size,
        "entry_comp_size": comp_size,
        "entry_num_blocks": len(block_sizes),
    }


def run_pak_noop_roundtrip_test(orig_pak: Path) -> None:
    """Prove 100% byte-for-byte identity of our UE4 Pak v11 writer using original WEPES_CI.usm."""
    print("[STEP 1] Running UE4 Pak v11 NO-OP round-trip verification...")
    meta = parse_ue4_pak_v11(orig_pak)
    orig_usm = extract_entry_from_pak(orig_pak, meta, TARGET_USM_REL)
    noop_pak = TMP_DIR / "Idsphone_noop_test.pak"
    repack_idsphone_pak_tail_entry(orig_pak, noop_pak, TARGET_USM_REL, orig_usm, compress=True)

    orig_sha = sha256_file(orig_pak)
    noop_sha = sha256_file(noop_pak)
    orig_sz = orig_pak.stat().st_size
    noop_sz = noop_pak.stat().st_size
    print(f"  Original Idsphone.pak: {orig_sz:,} bytes  sha256={orig_sha}")
    print(f"  No-op    Idsphone.pak: {noop_sz:,} bytes  sha256={noop_sha}")
    noop_pak.unlink(missing_ok=True)
    if orig_sha != noop_sha or orig_sz != noop_sz:
        raise RuntimeError("UE4 Pak v11 NO-OP round-trip failed byte-identity check!")
    print("  [PASS] UE4 Pak v11 NO-OP round-trip is 100% BIT-FOR-BIT IDENTICAL!")


# ---------------------------------------------------------------------------
# PART 2: Branded HAYO FOOTBALL Studio Visual & Audio Renderer (848x480@60fps)
# ---------------------------------------------------------------------------
def _ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def _ease_in_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 4 * t * t * t if t < 0.5 else 1 - ((-2 * t + 2) ** 3) / 2


def _ease_out_quint(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 5


def _ramp(t: float, t0: float, t1: float) -> float:
    if t <= t0:
        return 0.0
    if t >= t1:
        return 1.0
    return (t - t0) / (t1 - t0)


def load_font(size: int, weight: str = "Bold") -> ImageFont.FreeTypeFont:
    bahn = FONT_DIR / "bahnschrift.ttf"
    if bahn.exists():
        font = ImageFont.truetype(str(bahn), size)
        try:
            font.set_variation_by_name(weight)
        except Exception:
            pass
        return font
    for cand in [
        FONT_DIR / ("segoeuib.ttf" if "Bold" in weight else "segoeui.ttf"),
        *default_font_candidates(),
    ]:
        if cand.is_file():
            return ImageFont.truetype(str(cand), size)
    return ImageFont.load_default()


def shield_polygon(cx: float, cy: float, w: float, h: float) -> List[Tuple[float, float]]:
    norm = [
        (-0.36, -0.50),
        (0.36, -0.50),
        (0.50, -0.36),
        (0.46, 0.11),
        (0.00, 0.50),
        (-0.46, 0.11),
        (-0.50, -0.36),
    ]
    return [(cx + nx * w, cy + ny * h) for nx, ny in norm]


def inset_polygon(pts: Sequence[Tuple[float, float]], offset: float) -> List[Tuple[float, float]]:
    n = len(pts)
    lines = []
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length < 1e-9:
            continue
        nx, ny = -dy / length, dx / length
        px, py = x1 + nx * offset, y1 + ny * offset
        lines.append((nx, ny, nx * px + ny * py))
    out = []
    m = len(lines)
    for i in range(m):
        a1, b1, c1 = lines[(i - 1) % m]
        a2, b2, c2 = lines[i]
        det = a1 * b2 - a2 * b1
        if abs(det) < 1e-9:
            out.append(pts[i])
        else:
            out.append(((c1 * b2 - c2 * b1) / det, (a1 * c2 - a2 * c1) / det))
    return out


def hf_monogram_polygons(cx: float, cy: float, mono_w: float, mono_h: float) -> List[List[Tuple[float, float]]]:
    x0 = cx - mono_w * 0.5
    y0 = cy - mono_h * 0.5

    def pt(nx: float, ny: float) -> Tuple[float, float]:
        return (x0 + nx * mono_w, y0 + ny * mono_h)

    return [
        [pt(0.032, 0.000), pt(0.145, 0.000), pt(0.145, 1.000), pt(0.000, 1.000), pt(0.000, 0.048)],
        [pt(0.330, 0.000), pt(0.475, 0.000), pt(0.475, 1.000), pt(0.330, 1.000)],
        [pt(0.130, 0.420), pt(0.345, 0.420), pt(0.345, 0.570), pt(0.130, 0.570)],
        [pt(0.575, 0.000), pt(0.720, 0.000), pt(0.720, 1.000), pt(0.575, 1.000)],
        [pt(0.705, 0.000), pt(1.000, 0.000), pt(0.952, 0.160), pt(0.705, 0.160)],
        [pt(0.705, 0.420), pt(0.945, 0.420), pt(0.897, 0.570), pt(0.705, 0.570)],
    ]


def make_metallic_gold_texture(width: int, height: int) -> Image.Image:
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    xn = xx / max(width - 1, 1)
    yn = yy / max(height - 1, 1)
    u = np.clip(0.56 * xn + 0.44 * yn, 0.0, 1.0)
    stops = np.array([0.00, 0.18, 0.42, 0.64, 0.80, 0.92, 1.00], dtype=np.float32)
    r = np.interp(u, stops, [250, 238, 214, 178, 198, 152, 118])
    g = np.interp(u, stops, [234, 210, 177, 138, 158, 115, 86])
    b = np.interp(u, stops, [180, 136, 92, 54, 72, 42, 26])
    band = np.exp(-((u - 0.24) / 0.11) ** 2) * 18.0
    diag = 0.7 * xx - 0.7 * yy
    brush = np.sin(diag * 0.55) * 2.2 + np.sin(diag * 1.43) * 1.1
    r = np.clip(r + band + brush, 0, 255).astype(np.uint8)
    g = np.clip(g + band * 0.92 + brush * 0.9, 0, 255).astype(np.uint8)
    b = np.clip(b + band * 0.72 + brush * 0.7, 0, 255).astype(np.uint8)
    a = np.full((height, width), 255, dtype=np.uint8)
    return Image.fromarray(np.dstack([r, g, b, a]), mode="RGBA")


def make_obsidian_shield_face(width: int, height: int) -> Image.Image:
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    xn = (xx / max(width - 1, 1)) - 0.5
    yn = yy / max(height - 1, 1)
    r = 25.0 * (1.0 - yn) + 9.0 * yn
    g = 33.0 * (1.0 - yn) + 12.0 * yn
    b = 48.0 * (1.0 - yn) + 18.0 * yn
    glow = np.exp(-((xn / 0.42) ** 2 + ((yn - 0.24) / 0.34) ** 2))
    r += glow * 16.0
    g += glow * 13.0
    b += glow * 7.0
    edge = np.clip(np.hypot(xn * 1.5, (yn - 0.44) * 1.3), 0.0, 1.0)
    vig = 1.0 - 0.28 * (edge ** 2)
    return Image.fromarray(
        np.dstack([
            np.clip(r * vig, 0, 255).astype(np.uint8),
            np.clip(g * vig, 0, 255).astype(np.uint8),
            np.clip(b * vig, 0, 255).astype(np.uint8),
            np.full((height, width), 255, dtype=np.uint8),
        ]),
        mode="RGBA",
    )


def render_hf_crest_hires(canvas_size: int = 512) -> Tuple[Image.Image, Image.Image]:
    """Render high-res machined champagne-gold HF crest RGBA + its solid silhouette mask."""
    w = h = canvas_size
    cx, cy = w * 0.5, h * 0.5
    sh_h = h * 0.80
    sh_w = sh_h * 0.86

    outer_pts = shield_polygon(cx, cy, sh_w, sh_h)
    bevel_inner = inset_polygon(outer_pts, sh_w * 0.068)
    face_pts = inset_polygon(bevel_inner, sh_w * 0.024)
    trim_outer = inset_polygon(face_pts, sh_w * 0.032)
    trim_inner = inset_polygon(trim_outer, sh_w * 0.015)

    result = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    # Drop shadow
    sh_mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(sh_mask).polygon([(x, y + sh_h * 0.025) for x, y in outer_pts], fill=185)
    sh_mask = sh_mask.filter(ImageFilter.GaussianBlur(radius=max(2.0, sh_h * 0.032)))
    sh_layer = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    sh_layer.putalpha(sh_mask)
    result = Image.alpha_composite(result, sh_layer)

    # Outer gold bezel
    gold_tex = make_metallic_gold_texture(w, h)
    outer_mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(outer_mask).polygon(outer_pts, fill=255)
    outer_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    outer_layer.paste(gold_tex, (0, 0), outer_mask)
    result = Image.alpha_composite(result, outer_layer)

    # Rim specular/shadow bevel lines
    rim_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim_layer)
    rim_lw = max(2, int(round(sh_w * 0.012)))
    rd.line([outer_pts[6], outer_pts[0], outer_pts[1], outer_pts[2]], fill=(255, 245, 210, 185), width=rim_lw)
    rd.line([outer_pts[2], outer_pts[3], outer_pts[4]], fill=(72, 52, 16, 190), width=rim_lw)
    result = Image.alpha_composite(result, rim_layer)

    # Recessed obsidian groove
    recess_mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(recess_mask).polygon(bevel_inner, fill=255)
    recess_layer = Image.new("RGBA", (w, h), (6, 8, 12, 255))
    recess_layer.putalpha(recess_mask)
    result = Image.alpha_composite(result, recess_layer)

    # Satin obsidian face
    face_tex = make_obsidian_shield_face(w, h)
    face_mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(face_mask).polygon(face_pts, fill=255)
    face_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    face_layer.paste(face_tex, (0, 0), face_mask)
    result = Image.alpha_composite(result, face_layer)

    # Subtle engraved pitch-circle inside face
    wm_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    wmd = ImageDraw.Draw(wm_layer)
    lw_thin = max(1, int(round(sh_w * 0.008)))
    wmd.line([(cx, cy - sh_h * 0.42), (cx, cy + sh_h * 0.42)], fill=(212, 175, 90, 26), width=lw_thin)
    r_circ = sh_w * 0.27
    wmd.ellipse([cx - r_circ, cy - sh_h * 0.05 - r_circ, cx + r_circ, cy - sh_h * 0.05 + r_circ],
                outline=(212, 175, 90, 30), width=lw_thin)
    wm_alpha = Image.fromarray(np.minimum(np.array(wm_layer.getchannel("A")), np.array(face_mask)), mode="L")
    wm_layer.putalpha(wm_alpha)
    result = Image.alpha_composite(result, wm_layer)

    # Hairline inner gold trim
    trim_mask = Image.new("L", (w, h), 0)
    td = ImageDraw.Draw(trim_mask)
    td.polygon(trim_outer, fill=145)
    td.polygon(trim_inner, fill=0)
    trim_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    trim_layer.paste(gold_tex, (0, 0), trim_mask)
    result = Image.alpha_composite(result, trim_layer)

    # Crown bar + diamond pip
    crown_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    cd = ImageDraw.Draw(crown_layer)
    crown_y = cy - sh_h * 0.325
    bar_half = sh_w * 0.175
    pip_r = sh_w * 0.026
    bar_lw = max(2, int(round(sh_w * 0.011)))
    cd.line([(cx - bar_half, crown_y), (cx - pip_r * 1.9, crown_y)], fill=(212, 175, 90, 150), width=bar_lw)
    cd.line([(cx + pip_r * 1.9, crown_y), (cx + bar_half, crown_y)], fill=(212, 175, 90, 150), width=bar_lw)
    cd.polygon([(cx, crown_y - pip_r), (cx + pip_r, crown_y), (cx, crown_y + pip_r), (cx - pip_r, crown_y)],
               fill=(238, 212, 142, 235))
    result = Image.alpha_composite(result, crown_layer)

    # Geometric HF Monogram
    mono_w = sh_w * 0.535
    mono_h = sh_h * 0.352
    mono_cy = cy - sh_h * 0.052
    polys = hf_monogram_polygons(cx, mono_cy, mono_w, mono_h)

    m_sh_mask = Image.new("L", (w, h), 0)
    msd = ImageDraw.Draw(m_sh_mask)
    for poly in polys:
        msd.polygon([(x + sh_w * 0.010, y + sh_h * 0.016) for x, y in poly], fill=195)
    m_sh_mask = m_sh_mask.filter(ImageFilter.GaussianBlur(radius=max(1.5, sh_w * 0.012)))
    m_sh_layer = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    m_sh_layer.putalpha(m_sh_mask)
    result = Image.alpha_composite(result, m_sh_layer)

    mono_mask = Image.new("L", (w, h), 0)
    md = ImageDraw.Draw(mono_mask)
    for poly in polys:
        md.polygon(poly, fill=255)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    my_norm = np.clip((yy - (mono_cy - mono_h * 0.5)) / max(mono_h, 1.0), 0.0, 1.0)
    mx_norm = np.clip((xx - (cx - mono_w * 0.5)) / max(mono_w, 1.0), 0.0, 1.0)
    mu = np.clip(0.75 * my_norm + 0.25 * mx_norm, 0.0, 1.0)
    m_stops = np.array([0.0, 0.28, 0.60, 1.0], dtype=np.float32)
    mr = np.interp(mu, m_stops, [252, 238, 214, 174]).astype(np.uint8)
    mg = np.interp(mu, m_stops, [238, 211, 176, 134]).astype(np.uint8)
    mb = np.interp(mu, m_stops, [188, 138, 92, 52]).astype(np.uint8)
    mono_layer = Image.fromarray(np.dstack([mr, mg, mb, np.array(mono_mask, dtype=np.uint8)]), mode="RGBA")
    result = Image.alpha_composite(result, mono_layer)

    # Lower apex V-chevron
    chev_y_top = cy + sh_h * 0.205
    chev_y_tip = cy + sh_h * 0.340
    chev_half_w = sh_w * 0.155
    chev_thick = sh_h * 0.034
    chev_poly = [
        (cx - chev_half_w, chev_y_top),
        (cx, chev_y_tip - chev_thick * 0.85),
        (cx + chev_half_w, chev_y_top),
        (cx + chev_half_w, chev_y_top + chev_thick),
        (cx, chev_y_tip + chev_thick * 0.15),
        (cx - chev_half_w, chev_y_top + chev_thick),
    ]
    chev_mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(chev_mask).polygon(chev_poly, fill=215)
    chev_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    chev_layer.paste(gold_tex, (0, 0), chev_mask)
    result = Image.alpha_composite(result, chev_layer)

    return result, outer_mask


def draw_tracked_text_layer(
    width: int,
    height: int,
    text: str,
    font: ImageFont.FreeTypeFont,
    tracking: float,
    color: Tuple[int, int, int, int],
    cy: int,
    shadow: bool = True,
) -> Image.Image:
    """Render crisp horizontally centered wide-tracked text onto a 2x supersampled RGBA layer."""
    ss = 2
    W2, H2 = width * ss, height * ss
    font2 = ImageFont.truetype(font.path, int(font.size * ss))
    try:
        axes = font.get_variation_axes()
        if axes:
            font2.set_variation_by_axes(font.get_variation_design_axes())
    except Exception:
        pass

    tmp = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    advs = [d.textlength(ch, font=font2) for ch in text]
    tr2 = tracking * ss
    total_w = sum(advs) + tr2 * max(len(text) - 1, 0)
    x = (W2 - total_w) * 0.5
    bbox = d.textbbox((0, 0), "HAYO", font=font2)
    text_h = bbox[3] - bbox[1]
    y = cy * ss - text_h * 0.5 - bbox[1]

    if shadow:
        sh = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        sx = x
        for ch, adv in zip(text, advs):
            sd.text((sx, y + 3), ch, font=font2, fill=(0, 0, 0, 175))
            sx += adv + tr2
        sh = sh.filter(ImageFilter.GaussianBlur(radius=4))
        tmp = Image.alpha_composite(tmp, sh)
        d = ImageDraw.Draw(tmp)

    cur_x = x
    for ch, adv in zip(text, advs):
        d.text((cur_x, y), ch, font=font2, fill=color)
        cur_x += adv + tr2

    return tmp.resize((width, height), Image.Resampling.LANCZOS)


def render_pitch_blueprint_layer(width: int, height: int) -> Image.Image:
    """Render 2x supersampled tactical football pitch blueprint lines & machined corner brackets."""
    ss = 2
    W2, H2 = width * ss, height * ss
    layer = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    pad_x = int(W2 * 0.055)
    pad_y = int(H2 * 0.068)
    x0, y0, x1, y1 = pad_x, pad_y, W2 - pad_x, H2 - pad_y
    cx, cy = W2 * 0.5, H2 * 0.5

    line_subtle = (180, 195, 220, 26)
    line_gold_dim = (212, 175, 90, 34)
    line_bracket = (212, 175, 90, 145)

    # Outer pitch border
    d.rectangle([x0, y0, x1, y1], outline=line_subtle, width=2)
    # Halfway line
    d.line([(cx, y0), (cx, y1)], fill=line_subtle, width=2)
    # Center circles (concentric tactical rings centered slightly high around crest/center)
    r1 = int(H2 * 0.255)
    r2 = int(H2 * 0.340)
    d.ellipse([cx - r1, cy - r1, cx + r1, cy + r1], outline=line_gold_dim, width=2)
    d.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], outline=(180, 195, 220, 16), width=2)

    # Left & Right Penalty boxes + 6-yard boxes
    pb_w = int((x1 - x0) * 0.145)
    pb_h = int((y1 - y0) * 0.50)
    gb_w = int((x1 - x0) * 0.055)
    gb_h = int((y1 - y0) * 0.24)
    d.rectangle([x0, cy - pb_h * 0.5, x0 + pb_w, cy + pb_h * 0.5], outline=line_subtle, width=2)
    d.rectangle([x1 - pb_w, cy - pb_h * 0.5, x1, cy + pb_h * 0.5], outline=line_subtle, width=2)
    d.rectangle([x0, cy - gb_h * 0.5, x0 + gb_w, cy + gb_h * 0.5], outline=line_subtle, width=2)
    d.rectangle([x1 - gb_w, cy - gb_h * 0.5, x1, cy + gb_h * 0.5], outline=line_subtle, width=2)

    # Subtle diagonal tactical sightlines from outer corners
    d.line([(x0, y0), (x0 + 80, y0 + 80)], fill=(212, 175, 90, 22), width=2)
    d.line([(x1, y0), (x1 - 80, y0 + 80)], fill=(212, 175, 90, 22), width=2)
    d.line([(x0, y1), (x0 + 80, y1 - 80)], fill=(212, 175, 90, 22), width=2)
    d.line([(x1, y1), (x1 - 80, y1 - 80)], fill=(212, 175, 90, 22), width=2)

    # Machined Champagne-Gold Corner L-Brackets
    blen = 34
    bw = 3
    for bx, by, sx, sy in [(x0, y0, 1, 1), (x1, y0, -1, 1), (x0, y1, 1, -1), (x1, y1, -1, -1)]:
        d.line([(bx, by), (bx + sx * blen, by)], fill=line_bracket, width=bw)
        d.line([(bx, by), (bx, by + sy * blen)], fill=line_bracket, width=bw)

    return layer.resize((width, height), Image.Resampling.LANCZOS)


def synthesize_studio_audio_adx(out_adx_path: Path) -> Dict:
    """Synthesize a bespoke 4.00s 48kHz stereo HAYO FOOTBALL studio sting and encode to CRI ADX v4."""
    print("[STEP 2A] Synthesizing 4.00s studio sound sting & encoding CRI ADX v4...")
    t = np.arange(AUDIO_SAMPLES, dtype=np.float64) / AUDIO_SR

    # 1. Warm cinematic obsidian sub-pad swell (D2 = 73.42 Hz, A2 = 110.00 Hz, D3 = 146.83 Hz)
    pad_env = (
        np.clip((t - 0.04) / 0.85, 0.0, 1.0) ** 1.6
        * np.exp(-np.maximum(0.0, t - 1.55) / 1.15)
    )
    sub_l = (
        0.24 * np.sin(2 * np.pi * 73.416 * t)
        + 0.14 * np.sin(2 * np.pi * 110.000 * t + 0.2)
        + 0.09 * np.sin(2 * np.pi * 146.832 * t + 0.5)
    ) * pad_env
    sub_r = (
        0.24 * np.sin(2 * np.pi * 73.416 * t + 0.05)
        + 0.14 * np.sin(2 * np.pi * 110.080 * t + 0.4)
        + 0.09 * np.sin(2 * np.pi * 146.760 * t + 0.7)
    ) * pad_env

    # 2. Lush champagne harmonic swell (A3, D4, E4, F#4) rising into crest reveal
    chord_env = (
        np.clip((t - 0.35) / 0.90, 0.0, 1.0) ** 1.4
        * np.exp(-np.maximum(0.0, t - 1.75) / 0.95)
    )
    chord_l = (
        0.075 * np.sin(2 * np.pi * 220.00 * t)
        + 0.065 * np.sin(2 * np.pi * 293.66 * t + 0.3)
        + 0.050 * np.sin(2 * np.pi * 329.63 * t + 0.9)
        + 0.055 * np.sin(2 * np.pi * 369.99 * t + 1.4)
    ) * chord_env
    chord_r = (
        0.075 * np.sin(2 * np.pi * 220.35 * t + 0.4)
        + 0.065 * np.sin(2 * np.pi * 293.25 * t + 0.8)
        + 0.050 * np.sin(2 * np.pi * 330.10 * t + 1.1)
        + 0.055 * np.sin(2 * np.pi * 369.45 * t + 1.9)
    ) * chord_env

    # 3. Crystalline metallic sheen chime synced right to t=1.22s (diagonal gold sweep across HF crest)
    t_chime = np.maximum(0.0, t - 1.20)
    chime_gate = (t >= 1.20).astype(np.float64)
    chime_attack = np.clip(t_chime / 0.025, 0.0, 1.0)
    chime_env = chime_gate * chime_attack * np.exp(-t_chime / 0.65)
    chime_l = (
        0.090 * np.sin(2 * np.pi * 880.00 * t_chime)
        + 0.055 * np.sin(2 * np.pi * 1174.66 * t_chime + 0.2)
        + 0.030 * np.sin(2 * np.pi * 1760.00 * t_chime) * np.exp(-t_chime / 0.28)
    ) * chime_env
    chime_r = (
        0.085 * np.sin(2 * np.pi * 881.20 * t_chime + 0.5)
        + 0.060 * np.sin(2 * np.pi * 1173.40 * t_chime + 0.9)
        + 0.030 * np.sin(2 * np.pi * 1762.50 * t_chime + 0.4) * np.exp(-t_chime / 0.28)
    ) * chime_env

    # 4. Soft low-impact crest lock-in pulse at t=0.50s
    t_hit = np.maximum(0.0, t - 0.48)
    hit_gate = (t >= 0.48).astype(np.float64)
    hit_freq = 92.0 * np.exp(-t_hit * 3.5) + 46.0
    hit_phase = np.cumsum(2 * np.pi * hit_freq / AUDIO_SR)
    hit_env = hit_gate * np.clip(t_hit / 0.018, 0.0, 1.0) * np.exp(-t_hit / 0.34)
    hit_sig = 0.16 * np.sin(hit_phase) * hit_env

    left = sub_l + chord_l + chime_l + hit_sig
    right = sub_r + chord_r + chime_r + hit_sig

    # Master fade-in (0.00..0.06s) and clean fade-out (3.25..3.90s -> digital silence 3.90..4.00s)
    fade_in = 0.5 * (1.0 - np.cos(np.pi * np.clip(t / 0.06, 0.0, 1.0)))
    fade_out = np.where(
        t < 3.25,
        1.0,
        np.where(t < 3.90, 0.5 * (1.0 + np.cos(np.pi * (t - 3.25) / 0.65)), 0.0),
    )
    master = fade_in * fade_out
    left *= master
    right *= master

    # Normalize gently to -6.5 dBFS peak (~0.47 full scale)
    peak = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-6)
    gain = 0.47 / peak
    pcm_l = np.clip(np.round(left * gain * 32767.0), -32768, 32767).astype("<i2")
    pcm_r = np.clip(np.round(right * gain * 32767.0), -32768, 32767).astype("<i2")

    wav_path = TMP_DIR / "hayo_intro_audio.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(AUDIO_CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(AUDIO_SR)
        wf.writeframes(np.column_stack([pcm_l, pcm_r]).tobytes())

    v3_adx_path = TMP_DIR / "hayo_intro_v3.adx"
    subprocess.run(
        [
            str(FFMPEG_EXE),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(wav_path),
            "-c:a",
            "adpcm_adx",
            "-f",
            "adx",
            str(v3_adx_path),
        ],
        check=True,
    )

    v3_data = v3_adx_path.read_bytes()
    magic, coff, etype, bsize, sbits, nch, srate, tsamp, hpf, ver, flags = struct.unpack_from(
        ">HHBBBBIIHBB", v3_data, 0
    )
    if magic != 0x8000 or nch != 2 or srate != AUDIO_SR:
        raise RuntimeError(f"Unexpected ADX v3 header from ffmpeg: magic={magic:#x} nch={nch} srate={srate}")
    v3_hdr_len = coff + 4
    payload_and_eof = v3_data[v3_hdr_len:]

    # Upgrade to exact 288-byte CRI ADX v4 header matching original WEPES_CI.usm @SFA!
    v4_hdr = bytearray(288)
    v4_hdr[0:2] = b"\x80\x00"
    struct.pack_into(">H", v4_hdr, 2, 284)  # coff = 284 -> data_start = 288
    v4_hdr[4:18] = v3_data[4:18]
    v4_hdr[18] = 4  # ADX version 4
    v4_hdr[19] = 0  # unencrypted flags = 0
    v4_hdr[282:288] = b"(c)CRI"

    v4_bytes = bytes(v4_hdr) + payload_and_eof
    out_adx_path.write_bytes(v4_bytes)
    print(f"  Generated CRI ADX v4: {len(v4_bytes):,} bytes ({tsamp} samples, {srate} Hz, {nch}ch)")
    return {
        "adx_bytes": v4_bytes,
        "header_size": 288,
        "total_samples": tsamp,
        "sampling_rate": srate,
        "num_channels": nch,
    }


def render_and_encode_vp9_ivf(out_ivf_path: Path) -> Dict:
    """Render 240 bespoke HAYO FOOTBALL frames @ 848x480 60fps and pipe directly into FFmpeg VP9 IVF."""
    print(f"[STEP 2B] Rendering {VID_TOTAL_FRAMES} frames ({VID_W}x{VID_H} @ {VID_FPS}fps) -> VP9 Profile 0 IVF...")

    # Pre-compute static coordinate grids & high-res layers ONCE for crisp subpixel rendering
    yy, xx = np.mgrid[0:VID_H, 0:VID_W].astype(np.float32)
    cx, cy = VID_W * 0.5, VID_H * 0.5
    crest_cy = 170.0

    # 1. Base matte obsidian studio canvas with vignette
    dist_edge = np.hypot((xx - cx) / (VID_W * 0.58), (yy - cy) / (VID_H * 0.62))
    vig = np.clip(1.0 - 0.52 * (dist_edge ** 2), 0.35, 1.0)
    base_rgb = np.zeros((VID_H, VID_W, 3), dtype=np.float32)
    base_rgb[:, :, 0] = BG_CANVAS[0] * vig
    base_rgb[:, :, 1] = BG_CANVAS[1] * vig
    base_rgb[:, :, 2] = BG_CANVAS[2] * vig

    # Subtle micro-dither noise (+/- 0.7 LSB) to prevent 8-bit YUV banding on dark obsidian!
    rng = np.random.default_rng(20260401)
    dither_noise = rng.uniform(-0.85, 0.85, size=(VID_H, VID_W, 3)).astype(np.float32)

    # 2. Warm radial stadium floodlight halo map centered on crest
    dx_c = (xx - cx) / (VID_W * 0.36)
    dy_c = (yy - (crest_cy + 14.0)) / (VID_H * 0.44)
    halo_wide = np.exp(-(dx_c ** 2 + dy_c ** 2)).astype(np.float32)
    halo_tight = np.exp(-(((xx - cx) / 115.0) ** 2 + ((yy - crest_cy) / 115.0) ** 2)).astype(np.float32)

    # Top stadium floodlight rim wash
    top_wash = np.exp(-(((xx - cx) / (VID_W * 0.48)) ** 2 + ((yy + 40.0) / (VID_H * 0.42)) ** 2)).astype(np.float32)

    # 3. Pitch blueprint watermark layer
    pitch_img = render_pitch_blueprint_layer(VID_W, VID_H)
    pitch_arr = np.array(pitch_img, dtype=np.float32)
    pitch_rgb = pitch_arr[:, :, :3]
    pitch_a = pitch_arr[:, :, 3:4] / 255.0

    # 4. High-res machined HF shield crest (512x512 -> displayed at ~208px)
    crest_hi, crest_mask_hi = render_hf_crest_hires(512)
    crest_base_sz = 216

    # 5. Pre-rendered crisp supersampled editorial text layers
    font_title = load_font(44, "SemiBold")
    font_sub = load_font(15, "SemiBold")
    font_ver = load_font(12, "Regular")

    title_img = draw_tracked_text_layer(
        VID_W, VID_H, "HAYO FOOTBALL", font_title, tracking=9.5, color=(*INK_PRIMARY, 255), cy=310, shadow=True
    )
    title_arr = np.array(title_img, dtype=np.float32)

    sub_img = draw_tracked_text_layer(
        VID_W,
        VID_H,
        "MATCHDAY EDITION  ·  @Hayoyoyoj",
        font_sub,
        tracking=3.2,
        color=(*GOLD_MAIN, 255),
        cy=374,
        shadow=True,
    )
    sub_arr = np.array(sub_img, dtype=np.float32)

    ver_img = draw_tracked_text_layer(
        VID_W, VID_H, "HAYO 26", font_ver, tracking=4.5, color=(*INK_MUTED, 200), cy=420, shadow=False
    )
    ver_arr = np.array(ver_img, dtype=np.float32)

    # 6. Deterministic subtle warm-gold drifting dust motes (restrained, luxury feel)
    n_motes = 18
    mote_x0 = rng.uniform(90, VID_W - 90, size=n_motes)
    mote_y0 = rng.uniform(70, VID_H - 60, size=n_motes)
    mote_vy = rng.uniform(-14.0, -5.0, size=n_motes)
    mote_vx = rng.uniform(-3.0, 3.0, size=n_motes)
    mote_r = rng.uniform(1.3, 2.7, size=n_motes)
    mote_phase = rng.uniform(0.0, 2 * math.pi, size=n_motes)
    mote_alpha = rng.uniform(0.18, 0.42, size=n_motes)

    # Diagonal light sweep coordinate across the crest canvas
    def composite_rgba(dst_rgb: np.ndarray, src_rgba: np.ndarray, alpha_scale: float = 1.0, dy_px: int = 0) -> None:
        if alpha_scale <= 1e-4:
            return
        if dy_px == 0:
            a = (src_rgba[:, :, 3:4] / 255.0) * alpha_scale
            dst_rgb[:] = dst_rgb * (1.0 - a) + src_rgba[:, :, :3] * a
        elif dy_px > 0:
            src_slice = src_rgba[: VID_H - dy_px]
            a = (src_slice[:, :, 3:4] / 255.0) * alpha_scale
            dst_rgb[dy_px:] = dst_rgb[dy_px:] * (1.0 - a) + src_slice[:, :, :3] * a
        else:
            s = -dy_px
            src_slice = src_rgba[s:]
            a = (src_slice[:, :, 3:4] / 255.0) * alpha_scale
            dst_rgb[: VID_H - s] = dst_rgb[: VID_H - s] * (1.0 - a) + src_slice[:, :, :3] * a

    # Start FFmpeg VP9 IVF encoder pipe (Profile 0, yuv420p, smpte170m, tv range, NO alt-ref superframes!)
    cmd = [
        str(FFMPEG_EXE),
        "-y",
        "-hide_banner",
        "-loglevel",
        "warning",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{VID_W}x{VID_H}",
        "-r",
        str(VID_FPS),
        "-i",
        "pipe:0",
        "-c:v",
        "libvpx-vp9",
        "-profile:v",
        "0",
        "-pix_fmt",
        "yuv420p",
        "-colorspace",
        "smpte170m",
        "-color_range",
        "tv",
        "-b:v",
        "2600k",
        "-maxrate",
        "4200k",
        "-bufsize",
        "5200k",
        "-crf",
        "18",
        "-g",
        str(VID_KEYINT),
        "-keyint_min",
        str(VID_KEYINT),
        "-auto-alt-ref",
        "0",
        "-lag-in-frames",
        "0",
        "-deadline",
        "good",
        "-cpu-used",
        "2",
        "-row-mt",
        "1",
        "-f",
        "ivf",
        str(out_ivf_path),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None

    # Cache scaled crest frames once scale locks to 1.0 (frames 68..239) for speed
    crest_locked_rgba: Optional[np.ndarray] = None
    crest_locked_mask: Optional[np.ndarray] = None

    for fidx in range(VID_TOTAL_FRAMES):
        t = fidx / float(VID_FPS)

        # Global intro fade-in (0.00..0.22s) and studio fade-out (3.30..3.90s -> obsidian -> black 3.90..4.00s)
        g_in = _ease_out_cubic(_ramp(t, 0.00, 0.22))
        content_out = 1.0 - _ease_in_out_cubic(_ramp(t, 3.28, 3.85))
        black_dip = 1.0 - _ease_in_out_cubic(_ramp(t, 3.80, 3.98))

        # Subtle breathing floodlight pulse during hero hold
        breath = 1.0 + 0.06 * math.sin(2.0 * math.pi * (t - 1.2) * 0.45)

        # 1. Obsidian studio canvas + warm champagne-gold stadium floodlight glow
        frame = base_rgb.copy()
        glow_str = _ease_out_cubic(_ramp(t, 0.05, 0.85)) * content_out * breath
        frame[:, :, 0] += halo_wide * (34.0 * glow_str) + top_wash * (14.0 * glow_str)
        frame[:, :, 1] += halo_wide * (28.0 * glow_str) + top_wash * (13.0 * glow_str)
        frame[:, :, 2] += halo_wide * (16.0 * glow_str) + top_wash * (12.0 * glow_str)

        # 2. Tactical pitch blueprint lines fading in (0.05..0.55s)
        pitch_alpha = _ease_out_cubic(_ramp(t, 0.06, 0.58)) * content_out * 0.95
        if pitch_alpha > 1e-3:
            pa = pitch_a * pitch_alpha
            frame[:] = frame * (1.0 - pa) + pitch_rgb * pa

        # 3. Soft gold motes drifting upward subtly
        mote_vis = _ease_out_cubic(_ramp(t, 0.35, 1.05)) * content_out
        if mote_vis > 1e-3:
            for m in range(n_motes):
                mx = mote_x0[m] + mote_vx[m] * t
                my = mote_y0[m] + mote_vy[m] * t
                twinkle = 0.55 + 0.45 * math.sin(t * 2.4 + mote_phase[m])
                ma = mote_alpha[m] * twinkle * mote_vis
                rad = mote_r[m]
                x_min = max(0, int(mx - rad * 3))
                x_max = min(VID_W, int(mx + rad * 3) + 1)
                y_min = max(0, int(my - rad * 3))
                y_max = min(VID_H, int(my + rad * 3) + 1)
                if x_min < x_max and y_min < y_max:
                    sub_d2 = ((xx[y_min:y_max, x_min:x_max] - mx) ** 2 + (yy[y_min:y_max, x_min:x_max] - my) ** 2) / (rad * rad)
                    g_spot = np.exp(-0.5 * sub_d2) * ma
                    frame[y_min:y_max, x_min:x_max, 0] += g_spot * GOLD_LIGHT[0]
                    frame[y_min:y_max, x_min:x_max, 1] += g_spot * GOLD_LIGHT[1]
                    frame[y_min:y_max, x_min:x_max, 2] += g_spot * GOLD_LIGHT[2]

        # 4. Machined HF Shield Crest reveal (0.28..1.05s) + golden rim halo + diagonal light sweeps
        crest_p = _ease_out_quint(_ramp(t, 0.28, 1.05))
        crest_a = _ease_out_cubic(_ramp(t, 0.28, 0.78)) * content_out
        if crest_a > 1e-3:
            # Backlight halo blooming behind shield
            halo_boost = (0.75 + 0.35 * math.exp(-((t - 1.28) / 0.28) ** 2)) * crest_a
            frame[:, :, 0] += halo_tight * (42.0 * halo_boost)
            frame[:, :, 1] += halo_tight * (33.0 * halo_boost)
            frame[:, :, 2] += halo_tight * (15.0 * halo_boost)

            scale = 0.80 + 0.20 * crest_p
            cur_sz = max(32, int(round(crest_base_sz * scale)))
            if abs(scale - 1.0) < 1e-4:
                if crest_locked_rgba is None:
                    crest_locked_rgba = np.array(
                        crest_hi.resize((crest_base_sz, crest_base_sz), Image.Resampling.LANCZOS), dtype=np.float32
                    )
                    crest_locked_mask = (
                        np.array(crest_mask_hi.resize((crest_base_sz, crest_base_sz), Image.Resampling.LANCZOS), dtype=np.float32)
                        / 255.0
                    )
                c_rgba = crest_locked_rgba.copy()
                c_mask = crest_locked_mask
            else:
                c_rgba = np.array(crest_hi.resize((cur_sz, cur_sz), Image.Resampling.LANCZOS), dtype=np.float32)
                c_mask = np.array(crest_mask_hi.resize((cur_sz, cur_sz), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0

            # Primary diagonal metallic light sweep (1.02..1.72s) + secondary gentle glint (2.45..3.05s)
            sweep1 = _ramp(t, 1.02, 1.72)
            sweep2 = _ramp(t, 2.45, 3.08)
            if (0.0 < sweep1 < 1.0) or (0.0 < sweep2 < 1.0):
                ch_h, ch_w = c_rgba.shape[:2]
                cy_g, cx_g = np.mgrid[0:ch_h, 0:ch_w].astype(np.float32)
                u_diag = (0.64 * (cx_g / ch_w) + 0.36 * (cy_g / ch_h))
                sheen = np.zeros((ch_h, ch_w), dtype=np.float32)
                if 0.0 < sweep1 < 1.0:
                    pos1 = -0.25 + 1.50 * _ease_in_out_cubic(sweep1)
                    band1 = np.exp(-((u_diag - pos1) / 0.085) ** 2)
                    core1 = np.exp(-((u_diag - pos1) / 0.028) ** 2) * 0.55
                    sheen += (band1 + core1) * 1.05
                if 0.0 < sweep2 < 1.0:
                    pos2 = -0.25 + 1.50 * _ease_in_out_cubic(sweep2)
                    band2 = np.exp(-((u_diag - pos2) / 0.105) ** 2)
                    sheen += band2 * 0.42
                sheen *= c_mask
                c_rgba[:, :, 0] = np.clip(c_rgba[:, :, 0] + sheen * 155.0, 0, 255)
                c_rgba[:, :, 1] = np.clip(c_rgba[:, :, 1] + sheen * 138.0, 0, 255)
                c_rgba[:, :, 2] = np.clip(c_rgba[:, :, 2] + sheen * 98.0, 0, 255)

            # Paste crest centered at (cx, crest_cy + slight settle slide)
            dy_crest = int(round((1.0 - crest_p) * 10.0))
            px0 = int(round(cx - cur_sz * 0.5))
            py0 = int(round(crest_cy + dy_crest - cur_sz * 0.5))
            px1 = px0 + cur_sz
            py1 = py0 + cur_sz
            sx0, sy0 = max(0, -px0), max(0, -py0)
            dx0, dy0 = max(0, px0), max(0, py0)
            dx1, dy1 = min(VID_W, px1), min(VID_H, py1)
            sx1, sy1 = sx0 + (dx1 - dx0), sy0 + (dy1 - dy0)
            if dx0 < dx1 and dy0 < dy1:
                patch = c_rgba[sy0:sy1, sx0:sx1]
                pa = (patch[:, :, 3:4] / 255.0) * crest_a
                frame[dy0:dy1, dx0:dx1] = frame[dy0:dy1, dx0:dx1] * (1.0 - pa) + patch[:, :, :3] * pa

        # 5. Editorial Wordmark "HAYO FOOTBALL" (1.02..1.62s)
        title_p = _ease_out_cubic(_ramp(t, 1.02, 1.62))
        title_a = title_p * content_out
        if title_a > 1e-3:
            dy_t = int(round((1.0 - title_p) * 12.0))
            composite_rgba(frame, title_arr, alpha_scale=title_a, dy_px=dy_t)

        # 6. Hairline Champagne-Gold Divider & Center Diamond Pip (1.45..1.98s)
        div_p = _ease_out_cubic(_ramp(t, 1.45, 1.98))
        div_a = div_p * content_out
        if div_a > 1e-3:
            div_y = 348
            half_span = int(round(170.0 * div_p))
            gap = 12
            if half_span > gap:
                # Left & right tapered gold rules
                xs_l = np.arange(int(cx) - half_span, int(cx) - gap)
                xs_r = np.arange(int(cx) + gap, int(cx) + half_span)
                if len(xs_l) > 0:
                    fade_l = np.linspace(0.0, 1.0, len(xs_l), dtype=np.float32)[:, None] * (0.72 * div_a)
                    frame[div_y : div_y + 2, xs_l] = frame[div_y : div_y + 2, xs_l] * (1.0 - fade_l) + np.array(GOLD_MAIN, dtype=np.float32) * fade_l
                if len(xs_r) > 0:
                    fade_r = np.linspace(1.0, 0.0, len(xs_r), dtype=np.float32)[:, None] * (0.72 * div_a)
                    frame[div_y : div_y + 2, xs_r] = frame[div_y : div_y + 2, xs_r] * (1.0 - fade_r) + np.array(GOLD_MAIN, dtype=np.float32) * fade_r
            # Center gold diamond pip
            pr = 4.2
            d_mask = (np.abs(xx - cx) + np.abs(yy - (div_y + 0.5))) <= pr
            da = np.clip((pr - (np.abs(xx - cx) + np.abs(yy - (div_y + 0.5)))) * 1.2, 0.0, 1.0) * div_a
            if np.any(d_mask):
                y_i, x_i = np.where(da > 0.01)
                a_v = da[y_i, x_i, None]
                frame[y_i, x_i] = frame[y_i, x_i] * (1.0 - a_v) + np.array(GOLD_BRIGHT, dtype=np.float32) * a_v

        # 7. Credit "MATCHDAY EDITION · @Hayoyoyoj" (1.68..2.22s) & Edition Stamp "HAYO 26" (1.92..2.40s)
        sub_p = _ease_out_cubic(_ramp(t, 1.68, 2.22))
        sub_a = sub_p * content_out
        if sub_a > 1e-3:
            composite_rgba(frame, sub_arr, alpha_scale=sub_a, dy_px=int(round((1.0 - sub_p) * 7.0)))

        ver_p = _ease_out_cubic(_ramp(t, 1.92, 2.40))
        ver_a = ver_p * content_out
        if ver_a > 1e-3:
            composite_rgba(frame, ver_arr, alpha_scale=ver_a, dy_px=0)

        # Apply subtle initial fade-in from obsidian black & final fade to black + anti-banding dither
        frame *= g_in * black_dip
        frame += dither_noise * black_dip
        frame_u8 = np.clip(frame, 0.0, 255.0).astype(np.uint8)
        proc.stdin.write(frame_u8.tobytes())

    proc.stdin.close()
    stderr_out = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg VP9 encode failed (exit {ret}):\n{stderr_out}")
    if stderr_out.strip():
        print("  FFmpeg VP9 stderr:", stderr_out.strip())

    ivf_bytes = out_ivf_path.read_bytes()
    print(f"  Encoded VP9 IVF: {len(ivf_bytes):,} bytes")
    return {"ivf_bytes": ivf_bytes}


# ---------------------------------------------------------------------------
# PART 3: CRI Sofdec2 @UTF Serializer & USM Muxer + Independent Parser
# ---------------------------------------------------------------------------
UTF_TYPE_FMT = {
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
    10: (">I", 4),
    11: (">II", 8),
}


def serialize_utf_table(
    table_name: str,
    columns: Sequence[Tuple[str, int]],
    rows: Sequence[Dict],
) -> bytes:
    """Serialize a standard CRI `@UTF` table using per-row storage (0x50 | ctype)."""
    strings = bytearray(b"<NULL>\x00")
    str_offsets: Dict[str, int] = {"<NULL>": 0}

    def add_str(s: str) -> int:
        if s in str_offsets:
            return str_offsets[s]
        off = len(strings)
        strings.extend(s.encode("utf-8") + b"\x00")
        str_offsets[s] = off
        return off

    table_name_off = add_str(table_name)
    col_defs = bytearray()
    row_len = 0
    for cname, ctype in columns:
        cname_off = add_str(cname)
        col_defs.append(0x50 | (ctype & 0x0F))
        col_defs.extend(struct.pack(">I", cname_off))
        row_len += UTF_TYPE_FMT[ctype][1]

    rows_buf = bytearray()
    for row in rows:
        for cname, ctype in columns:
            val = row[cname]
            if ctype == 10:
                rows_buf.extend(struct.pack(">I", add_str(str(val))))
            else:
                fmt, _ = UTF_TYPE_FMT[ctype]
                rows_buf.extend(struct.pack(fmt, val))

    rows_offset = 24 + len(col_defs)
    strings_offset = rows_offset + len(rows_buf)
    data_offset = strings_offset + len(strings)
    # Pad table payload to 8-byte boundary (standard CRI convention)
    pad_len = (-data_offset) & 7
    payload = bytearray()
    payload.extend(struct.pack(">IIIIHHI", rows_offset, strings_offset, data_offset, table_name_off, len(columns), row_len, len(rows)))
    payload.extend(col_defs)
    payload.extend(rows_buf)
    payload.extend(strings)
    payload.extend(b"\x00" * pad_len)
    return b"@UTF" + struct.pack(">I", len(payload)) + bytes(payload)


def parse_utf_table(buf: bytes) -> Tuple[str, List[Dict]]:
    """Independent CRI `@UTF` table parser for verification."""
    if buf[:4] != b"@UTF":
        raise ValueError(f"Expected @UTF, got {buf[:4]!r}")
    tsize, = struct.unpack_from(">I", buf, 4)
    p = buf[8 : 8 + tsize]
    rows_off, str_off, data_off, name_off, num_cols, row_len, num_rows = struct.unpack_from(">IIIIHHI", p, 0)

    def get_str(o: int) -> str:
        s = str_off + o
        e = p.find(b"\x00", s)
        return p[s:e].decode("utf-8", errors="replace")

    cpos = 24
    cols = []

    def read_val(t: int, b: bytes, o: int):
        fmt, sz = UTF_TYPE_FMT[t]
        vals = struct.unpack_from(fmt, b, o)
        if t == 10:
            return get_str(vals[0]), o + sz
        if t == 11:
            do, dl = vals
            return p[data_off + do : data_off + do + dl], o + sz
        return vals[0], o + sz

    for _ in range(num_cols):
        fl = p[cpos]
        cpos += 1
        cno, = struct.unpack_from(">I", p, cpos)
        cpos += 4
        storage, ctype = fl & 0xF0, fl & 0x0F
        const_val = 0 if storage == 0x10 else None
        if storage == 0x30:
            const_val, cpos = read_val(ctype, p, cpos)
        cols.append((get_str(cno), storage, ctype, const_val))

    rows = []
    for r in range(num_rows):
        rpos = rows_off + r * row_len
        row = {}
        for cname, storage, ctype, const_val in cols:
            if storage == 0x50:
                val, rpos = read_val(ctype, p, rpos)
                row[cname] = val
            else:
                row[cname] = const_val
        rows.append(row)
    return get_str(name_off), rows


def build_cri_chunk(
    stmid: bytes,
    dtype: int,
    payload: bytes,
    ftime: int = 0,
    frate: int = 30,
    chno: int = 0,
    min_total_size: int = 0,
) -> bytes:
    """Build a 32-byte aligned CRI Sofdec2 chunk."""
    assert len(stmid) == 4
    raw_total = 32 + len(payload)
    target_total = max(raw_total, min_total_size)
    aligned_total = (target_total + 31) & ~31
    pad_size = aligned_total - raw_total
    chunk_size = aligned_total - 8
    hdr = struct.pack(
        ">4sIHHBBBBIIII",
        stmid,
        chunk_size,
        0x0018,
        pad_size,
        chno,
        0,
        0,
        dtype,
        ftime,
        frate,
        0,
        0,
    )
    return hdr + payload + (b"\x00" * pad_size)


def split_ivf_frames(ivf_bytes: bytes) -> Tuple[bytes, List[Tuple[bytes, int, bool]]]:
    """Parse a standard IVF file into (32-byte DKIF header, [(12B_hdr+frame_bytes, pts, is_keyframe), ...])."""
    if ivf_bytes[:4] != b"DKIF":
        raise ValueError("Invalid IVF magic")
    sig, ver, hlen, fourcc, w, h, rate, scale, nframes, _ = struct.unpack_from("<4sHH4sHHIIII", ivf_bytes, 0)
    if fourcc != b"VP90" or hlen != 32:
        raise ValueError(f"Unexpected IVF header: fourcc={fourcc!r} hlen={hlen}")
    ivf_hdr = ivf_bytes[:32]
    frames: List[Tuple[bytes, int, bool]] = []
    pos = 32
    while pos + 12 <= len(ivf_bytes):
        fsize, pts = struct.unpack_from("<IQ", ivf_bytes, pos)
        pkt = ivf_bytes[pos : pos + 12 + fsize]
        frame_data = ivf_bytes[pos + 12 : pos + 12 + fsize]
        if len(frame_data) != fsize:
            raise ValueError("Truncated IVF frame")
        b0 = frame_data[0]
        show_existing = (b0 >> 3) & 1
        frame_type = (b0 >> 2) & 1  # 0 == VP9 keyframe
        is_key = (show_existing == 0) and (frame_type == 0)
        frames.append((pkt, pts, is_key))
        pos += 12 + fsize
    if pos != len(ivf_bytes):
        raise ValueError(f"Trailing bytes in IVF: {pos}/{len(ivf_bytes)}")
    return ivf_hdr, frames


def split_adx_chunks(adx_bytes: bytes, hdr_len: int = 288) -> List[bytes]:
    """Split CRI ADX v4 stream identically to original WEPES_CI.usm:
    [288B header], [1800B blocks...], [remaining blocks], [18B 0x8001 EOF footer].
    """
    hdr = adx_bytes[:hdr_len]
    body = adx_bytes[hdr_len:]
    if len(body) >= 18 and body[-18:-16] == b"\x80\x01":
        eof_blk = body[-18:]
        audio_data = body[:-18]
    else:
        eof_blk = b""
        audio_data = body

    chunks = [hdr]
    step = 1800  # 50 stereo 18-byte ADX frames = 1600 samples = 1/30 s @ 48 kHz
    for i in range(0, len(audio_data), step):
        chunks.append(audio_data[i : i + step])
    if eof_blk:
        chunks.append(eof_blk)
    return chunks


def mux_cri_usm(ivf_bytes: bytes, adx_info: Dict, out_usm_path: Path) -> Dict:
    """Mux VP9 IVF (@SFV, mpeg_codec=9) + CRI ADX v4 (@SFA, audio_codec=2) into valid CRI .usm."""
    print("[STEP 3] Muxing VP9 IVF + CRI ADX v4 into CRI Sofdec2 WEPES_CI.usm...")
    ivf_hdr, ivf_frames = split_ivf_frames(ivf_bytes)
    n_frames = len(ivf_frames)
    if n_frames != VID_TOTAL_FRAMES:
        raise ValueError(f"Expected {VID_TOTAL_FRAMES} VP9 frames, got {n_frames}")

    # Rewrite IVF header timebase cleanly to 60000/1000 matching Konami's 60fps VP9 USMs
    ivf_hdr_clean = struct.pack("<4sHH4sHHIIII", b"DKIF", 0, 32, b"VP90", VID_W, VID_H, 60000, 1000, n_frames, 0)

    # Video chunk payloads: chunk 0 gets 32B IVF header + frame 0; chunks 1..N-1 get frame i
    sfv_payloads: List[bytes] = []
    keyframe_indices: List[int] = []
    for i, (pkt, pts, is_key) in enumerate(ivf_frames):
        pl = (ivf_hdr_clean + pkt) if i == 0 else pkt
        sfv_payloads.append(pl)
        if is_key:
            keyframe_indices.append(i)
    if not keyframe_indices or keyframe_indices[0] != 0:
        raise RuntimeError(f"Frame 0 must be a VP9 keyframe! Keyframes={keyframe_indices}")

    adx_bytes = adx_info["adx_bytes"]
    sfa_payloads = split_adx_chunks(adx_bytes, hdr_len=adx_info["header_size"])

    sfv_total_bytes = sum(len(p) for p in sfv_payloads)
    sfa_total_bytes = sum(len(p) for p in sfa_payloads)
    assert sfv_total_bytes == len(ivf_bytes)
    assert sfa_total_bytes == len(adx_bytes)

    max_sfv_pl = max(len(p) for p in sfv_payloads)
    sfv_ixsize = (max_sfv_pl + 32 + 31) & ~31
    sfa_ixsize = 27860  # Exact match to original WEPES_CI.usm & bill_st060.usm

    # Interleave stream chunks chronologically (matches WEPES_CI.usm & Konami 60fps VP9 timing):
    # - SFV frame i: ftime = int(i * 2997 // 60), frate = 6000
    # - SFA chunk 0 (288B ADX header): ftime = 0, frate = 2997 (right after SFV[0])
    # - SFA chunk k (k>=1, 1800B = 1/30s): ftime = (k - 1) * 100, frate = 2997
    stream_items: List[Tuple[str, int, bytes, int, int]] = []
    sfa_idx = 0
    for fi in range(n_frames):
        ft_v = (fi * 2997) // VID_FPS
        stream_items.append(("V", fi, sfv_payloads[fi], ft_v, 6000))
        if fi == 0:
            # Emit ADX header + first audio payload chunk right after keyframe 0 (exact WEPES_CI order)
            if sfa_idx < len(sfa_payloads):
                stream_items.append(("A", sfa_idx, sfa_payloads[sfa_idx], 0, 2997))
                sfa_idx += 1
            if sfa_idx < len(sfa_payloads):
                stream_items.append(("A", sfa_idx, sfa_payloads[sfa_idx], 0, 2997))
                sfa_idx += 1
        elif fi % 2 == 1:
            # Every 2 video frames (1/30s), emit next 1/30s ADX chunk (except last EOF marker)
            if sfa_idx < len(sfa_payloads) - 1:
                ft_a = (sfa_idx - 1) * 100
                stream_items.append(("A", sfa_idx, sfa_payloads[sfa_idx], ft_a, 2997))
                sfa_idx += 1

    # Emit any remaining audio data chunks (before EOF marker)
    while sfa_idx < len(sfa_payloads) - 1:
        ft_a = max(0, (sfa_idx - 1) * 100)
        stream_items.append(("A", sfa_idx, sfa_payloads[sfa_idx], ft_a, 2997))
        sfa_idx += 1

    # Build stream chunks bytes (video + audio data, then SFV #CONTENTS END, then final 18B ADX EOF + SFA #CONTENTS END)
    stream_chunks_pre_end: List[Tuple[str, int, bytes]] = []
    for kind, idx_k, pl, ft, fr in stream_items:
        stmid = b"@SFV" if kind == "V" else b"@SFA"
        stream_chunks_pre_end.append((kind, idx_k, build_cri_chunk(stmid, 0, pl, ftime=ft, frate=fr)))

    sfv_contents_end = build_cri_chunk(b"@SFV", 2, b"#CONTENTS END   ===============\x00", ftime=0, frate=30)
    sfa_eof_chunk = b""
    if sfa_idx < len(sfa_payloads):
        ft_eof = max(0, (sfa_idx - 1) * 100)
        sfa_eof_chunk = build_cri_chunk(b"@SFA", 0, sfa_payloads[sfa_idx], ftime=ft_eof, frate=2997)
        sfa_idx += 1
    sfa_contents_end = build_cri_chunk(b"@SFA", 2, b"#CONTENTS END   ===============\x00", ftime=0, frate=30)

    hdr_end_sfv = build_cri_chunk(b"@SFV", 2, b"#HEADER END     ===============\x00", ftime=0, frate=30)
    hdr_end_sfa = build_cri_chunk(b"@SFA", 2, b"#HEADER END     ===============\x00", ftime=0, frate=30)
    meta_end_sfv = build_cri_chunk(b"@SFV", 2, b"#METADATA END   ===============\x00", ftime=0, frate=30)

    crid_cols = [
        ("fmtver", 4),
        ("filename", 10),
        ("filesize", 4),
        ("datasize", 4),
        ("stmid", 4),
        ("chno", 2),
        ("minchk", 2),
        ("minbuf", 4),
        ("avbps", 4),
    ]
    vhdr_cols = [
        ("width", 4),
        ("height", 4),
        ("mat_width", 4),
        ("mat_height", 4),
        ("disp_width", 4),
        ("disp_height", 4),
        ("scrn_width", 4),
        ("mpeg_dcprec", 0),
        ("mpeg_codec", 0),
        ("alpha_type", 4),
        ("total_frames", 4),
        ("framerate_n", 4),
        ("framerate_d", 4),
        ("metadata_count", 4),
        ("metadata_size", 4),
        ("ixsize", 4),
        ("pre_padding", 4),
        ("max_picture_size", 4),
        ("color_space", 4),
        ("picture_type", 4),
    ]
    ahdr_cols = [
        ("audio_codec", 0),
        ("sampling_rate", 4),
        ("total_samples", 4),
        ("num_channels", 0),
        ("ixsize", 4),
    ]
    seek_cols = [
        ("ofs_byte", 6),
        ("ofs_frmid", 5),
        ("num_skip", 3),
        ("resv", 3),
    ]

    def assemble_headers(total_usm_sz: int, seek_rows: List[Dict], meta_chunk_sz: int) -> bytes:
        duration_sec = n_frames / float(VID_FPS)
        sfv_bps = int(round((sfv_total_bytes * 8) / duration_sec))
        sfa_bps = int(round((sfa_total_bytes * 8) / duration_sec))
        total_bps = sfv_bps + sfa_bps
        container_minbuf = ((max(max_sfv_pl * 2, max_sfv_pl + sfa_ixsize + 32768) + 63) & ~63)

        crid_utf = serialize_utf_table(
            "CRIUSF_DIR_STREAM",
            crid_cols,
            [
                {
                    "fmtver": 0x01000300,
                    "filename": "WEPES_CI.usm",
                    "filesize": total_usm_sz,
                    "datasize": 0,
                    "stmid": 0,
                    "chno": 0xFFFF,
                    "minchk": 1,
                    "minbuf": container_minbuf,
                    "avbps": total_bps,
                },
                {
                    "fmtver": 0x01000300,
                    "filename": "WEPES_CI.ivf",
                    "filesize": sfv_total_bytes,
                    "datasize": 0,
                    "stmid": 0x40534656,  # '@SFV'
                    "chno": 0,
                    "minchk": 3,
                    "minbuf": max_sfv_pl,
                    "avbps": sfv_bps,
                },
                {
                    "fmtver": 0x01000300,
                    "filename": "WEPES_CI.adx",
                    "filesize": sfa_total_bytes,
                    "datasize": 0,
                    "stmid": 0x40534641,  # '@SFA'
                    "chno": 0,
                    "minchk": 1,
                    "minbuf": sfa_ixsize,
                    "avbps": sfa_bps,
                },
            ],
        )
        c_crid = build_cri_chunk(b"CRID", 1, crid_utf, ftime=0, frate=30, min_total_size=2048)

        vhdr_utf = serialize_utf_table(
            "VIDEO_HDRINFO",
            vhdr_cols,
            [
                {
                    "width": VID_W,
                    "height": VID_H,
                    "mat_width": VID_W,
                    "mat_height": VID_H,
                    "disp_width": VID_W,
                    "disp_height": VID_H,
                    "scrn_width": 0,
                    "mpeg_dcprec": 0,
                    "mpeg_codec": 9,  # VP9 (matches 219/225 official Konami USMs in Idsphone.pak)
                    "alpha_type": 0,
                    "total_frames": n_frames,
                    "framerate_n": 60000,
                    "framerate_d": 1000,
                    "metadata_count": 1,
                    "metadata_size": meta_chunk_sz,
                    "ixsize": sfv_ixsize,
                    "pre_padding": 0,
                    "max_picture_size": 0,
                    "color_space": 0,
                    "picture_type": 0,
                }
            ],
        )
        c_vhdr = build_cri_chunk(b"@SFV", 1, vhdr_utf, ftime=0, frate=30, min_total_size=512)

        ahdr_utf = serialize_utf_table(
            "AUDIO_HDRINFO",
            ahdr_cols,
            [
                {
                    "audio_codec": 2,  # CRI ADX
                    "sampling_rate": adx_info["sampling_rate"],
                    "total_samples": adx_info["total_samples"],
                    "num_channels": adx_info["num_channels"],
                    "ixsize": sfa_ixsize,
                }
            ],
        )
        c_ahdr = build_cri_chunk(b"@SFA", 1, ahdr_utf, ftime=0, frate=30)

        seek_utf = serialize_utf_table("VIDEO_SEEKINFO", seek_cols, seek_rows)
        c_seek = build_cri_chunk(b"@SFV", 3, seek_utf, ftime=0, frate=30)

        return c_crid + c_vhdr + c_ahdr + hdr_end_sfv + hdr_end_sfa + c_seek + meta_end_sfv, len(c_seek)

    # Pass 1: placeholder offsets to obtain exact header prefix length
    placeholder_seek = [{"ofs_byte": 0, "ofs_frmid": ki, "num_skip": 0, "resv": 0} for ki in keyframe_indices]
    hdr_pass1, meta_sz_1 = assemble_headers(0, placeholder_seek, 0)
    stream_start_off = len(hdr_pass1)

    # Record exact byte offsets of every VP9 keyframe @SFV chunk
    keyframe_set = set(keyframe_indices)
    seek_rows_exact: List[Dict] = []
    cursor = stream_start_off
    body_buf = bytearray()
    for kind, idx_k, chunk_bytes in stream_chunks_pre_end:
        if kind == "V" and idx_k in keyframe_set:
            seek_rows_exact.append({"ofs_byte": cursor, "ofs_frmid": idx_k, "num_skip": 0, "resv": 0})
        body_buf.extend(chunk_bytes)
        cursor += len(chunk_bytes)

    body_buf.extend(sfv_contents_end)
    body_buf.extend(sfa_eof_chunk)
    body_buf.extend(sfa_contents_end)
    total_usm_sz = stream_start_off + len(body_buf)

    # Pass 2: rebuild headers with exact filesize, metadata_size, and VIDEO_SEEKINFO offsets
    hdr_pass2, meta_sz_2 = assemble_headers(total_usm_sz, seek_rows_exact, meta_sz_1)
    if len(hdr_pass2) != stream_start_off or meta_sz_2 != meta_sz_1:
        raise RuntimeError("Header size drifted between Pass 1 and Pass 2!")

    usm_bytes = hdr_pass2 + bytes(body_buf)
    assert len(usm_bytes) == total_usm_sz
    out_usm_path.write_bytes(usm_bytes)
    print(
        f"  Muxed WEPES_CI.usm: {len(usm_bytes):,} bytes "
        f"(VP9 {VID_W}x{VID_H}@{VID_FPS}fps, {n_frames} frames, {len(seek_rows_exact)} keyframes, ADX v4 48kHz stereo)"
    )
    return {
        "usm_bytes": usm_bytes,
        "ivf_expected": ivf_hdr_clean + ivf_bytes[32:],
        "adx_expected": adx_bytes,
        "keyframes": keyframe_indices,
    }


# ---------------------------------------------------------------------------
# PART 4: Mandatory Round-Trip USM Demux, FFmpeg Decode & Contact Sheet
# ---------------------------------------------------------------------------
def verify_usm_roundtrip(
    usm_bytes: bytes,
    expected_ivf: Optional[bytes] = None,
    expected_adx: Optional[bytes] = None,
    write_contact_sheet: bool = True,
) -> Dict:
    """Parse CRI .usm from scratch, verify headers/seek offsets/alignment, demux @SFV+@SFA,
    decode both with FFmpeg, and optionally generate the 4-frame visual contact sheet.
    """
    pos = 0
    chunks = []
    sfv_stream = bytearray()
    sfa_stream = bytearray()
    sfv_offsets: Dict[int, int] = {}
    sfv_idx = 0
    vinfo = None
    ainfo = None
    seek_rows = None
    crid_rows = None

    while pos + 32 <= len(usm_bytes):
        if pos % 32 != 0:
            raise ValueError(f"Unaligned CRI chunk at offset {pos}")
        stmid = usm_bytes[pos : pos + 4]
        csize, = struct.unpack_from(">I", usm_bytes, pos + 4)
        if (csize + 8) % 32 != 0:
            raise ValueError(f"Chunk total size not 32-byte aligned at {pos}: {csize+8}")
        doff, pad, chno, u13, u14, dtype, ftime, frate = struct.unpack_from(">HHBBBBII", usm_bytes, pos + 8)
        payload = usm_bytes[pos + 8 + doff : pos + 8 + csize - pad]
        pad_bytes = usm_bytes[pos + 8 + csize - pad : pos + 8 + csize]
        if any(pad_bytes):
            raise ValueError(f"Non-zero padding at offset {pos}")

        if stmid == b"CRID" and dtype == 1:
            _, crid_rows = parse_utf_table(payload)
        elif stmid == b"@SFV" and dtype == 1:
            _, rows = parse_utf_table(payload)
            vinfo = rows[0]
        elif stmid == b"@SFA" and dtype == 1:
            _, rows = parse_utf_table(payload)
            ainfo = rows[0]
        elif stmid == b"@SFV" and dtype == 3:
            _, seek_rows = parse_utf_table(payload)
        elif stmid == b"@SFV" and dtype == 0:
            sfv_offsets[sfv_idx] = pos
            sfv_stream.extend(payload)
            sfv_idx += 1
        elif stmid == b"@SFA" and dtype == 0:
            sfa_stream.extend(payload)

        chunks.append((pos, stmid, dtype))
        pos += 8 + csize

    if pos != len(usm_bytes):
        raise ValueError(f"Trailing bytes after last CRI chunk: {pos}/{len(usm_bytes)}")
    if not crid_rows or not vinfo or not ainfo or not seek_rows:
        raise ValueError("Missing mandatory CRI header/seek tables")
    if crid_rows[0]["filesize"] != len(usm_bytes):
        raise ValueError(f"CRID filesize mismatch: {crid_rows[0]['filesize']} != {len(usm_bytes)}")
    if sfv_idx != vinfo["total_frames"]:
        raise ValueError(f"@SFV chunk count {sfv_idx} != VIDEO_HDRINFO.total_frames {vinfo['total_frames']}")
    if not (
        vinfo["width"] == vinfo["mat_width"] == vinfo["disp_width"] == VID_W
        and vinfo["height"] == vinfo["mat_height"] == vinfo["disp_height"] == VID_H
        and vinfo["width"] % 16 == 0
        and vinfo["height"] % 16 == 0
        and vinfo["scrn_width"] == 0
        and vinfo["mpeg_codec"] == 9
    ):
        raise ValueError(f"VIDEO_HDRINFO mod-16 / Konami VP9 header mismatch: {vinfo}")

    # Verify EVERY VIDEO_SEEKINFO offset points to the exact @SFV chunk of that keyframe!
    for sr in seek_rows:
        fid = sr["ofs_frmid"]
        obyte = sr["ofs_byte"]
        if sfv_offsets.get(fid) != obyte:
            raise ValueError(f"Seek mismatch for frame {fid}: table={obyte} actual={sfv_offsets.get(fid)}")

    if expected_ivf is not None and bytes(sfv_stream) != expected_ivf:
        raise ValueError("Demuxed @SFV does not match source IVF byte-for-byte!")
    if expected_adx is not None and bytes(sfa_stream) != expected_adx:
        raise ValueError("Demuxed @SFA does not match source ADX byte-for-byte!")

    # Write demuxed streams & verify FFmpeg decode (0 errors!)
    rt_ivf = TMP_DIR / "rt_demux_sfv.ivf"
    rt_adx = TMP_DIR / "rt_demux_sfa.adx"
    rt_wav = TMP_DIR / "rt_demux_sfa.wav"
    rt_ivf.write_bytes(bytes(sfv_stream))
    rt_adx.write_bytes(bytes(sfa_stream))

    probe_v = subprocess.run(
        [str(FFPROBE_EXE), "-hide_banner", "-v", "error", "-show_streams", str(rt_ivf)],
        capture_output=True,
        text=True,
        check=True,
    )
    for req_kv in (
        "codec_name=vp9",
        f"width={VID_W}",
        f"height={VID_H}",
        f"coded_width={VID_W}",
        f"coded_height={VID_H}",
        "pix_fmt=yuv420p",
    ):
        if req_kv not in probe_v.stdout:
            raise RuntimeError(f"ffprobe VP9 verification missing {req_kv!r}:\n{probe_v.stdout}")

    # Strict decode EVERY single frame of demuxed @SFV to null (-err_detect explode -xerror)
    dec_all = subprocess.run(
        [
            str(FFMPEG_EXE),
            "-hide_banner",
            "-err_detect",
            "explode",
            "-xerror",
            "-v",
            "error",
            "-i",
            str(rt_ivf),
            "-f",
            "null",
            "-",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    if dec_all.stderr.strip():
        raise RuntimeError(f"FFmpeg strict VP9 decode produced errors:\n{dec_all.stderr}")

    # Inspect rightmost 32 columns across ALL 240 decoded VP9 frames for zero green/padding artifacts
    raw_dec = subprocess.run(
        [
            str(FFMPEG_EXE),
            "-hide_banner",
            "-err_detect",
            "explode",
            "-xerror",
            "-v",
            "error",
            "-i",
            str(rt_ivf),
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    )
    if raw_dec.stderr:
        raise RuntimeError(f"FFmpeg raw RGB24 decode produced errors:\n{raw_dec.stderr.decode('utf-8', 'replace')}")
    frame_bytes = VID_W * VID_H * 3
    if len(raw_dec.stdout) != VID_TOTAL_FRAMES * frame_bytes:
        raise RuntimeError(f"Unexpected decoded RGB24 byte count: {len(raw_dec.stdout)} != {VID_TOTAL_FRAMES * frame_bytes}")
    all_rgb = np.frombuffer(raw_dec.stdout, dtype=np.uint8).reshape((VID_TOTAL_FRAMES, VID_H, VID_W, 3))
    right32 = all_rgb[:, :, VID_W - 32 :, :]
    r_ch = right32[:, :, :, 0].astype(np.int16)
    g_ch = right32[:, :, :, 1].astype(np.int16)
    b_ch = right32[:, :, :, 2].astype(np.int16)
    green_mask = (g_ch - np.maximum(r_ch, b_ch)) > 12
    green_px_count = int(np.count_nonzero(green_mask))
    right32_max_rgb = (int(r_ch.max()), int(g_ch.max()), int(b_ch.max()))
    right32_mean_rgb = (float(r_ch.mean()), float(g_ch.mean()), float(b_ch.mean()))
    if green_px_count > 0 or right32_max_rgb[1] > 40:
        raise RuntimeError(
            f"Rightmost 32 columns failed clean obsidian check: green_px={green_px_count}, max_rgb={right32_max_rgb}"
        )

    # Strict decode full demuxed @SFA ADX v4 stream to WAV
    dec_a = subprocess.run(
        [
            str(FFMPEG_EXE),
            "-y",
            "-hide_banner",
            "-err_detect",
            "explode",
            "-xerror",
            "-v",
            "error",
            "-i",
            str(rt_adx),
            str(rt_wav),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    if dec_a.stderr.strip():
        raise RuntimeError(f"FFmpeg ADX v4 decode produced errors:\n{dec_a.stderr}")
    with wave.open(str(rt_wav), "rb") as wf:
        a_ch, a_sr, a_nf = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        if a_ch != 2 or a_sr != AUDIO_SR or a_nf < AUDIO_SAMPLES - 64:
            raise RuntimeError(f"Decoded ADX audio params unexpected: ch={a_ch} sr={a_sr} nf={a_nf}")

    if write_contact_sheet:
        # Extract 4 key decoded frames directly from demuxed @SFV IVF via FFmpeg!
        # Frame 24 (0.40s: pitch + crest emerge), Frame 80 (1.33s: diagonal light sweep + wordmark),
        # Frame 156 (2.60s: full hero lock-up), Frame 218 (3.63s: clean studio fade-out)
        picks = [
            (24, "0.40s · Frame 24 — Pitch Blueprint & Crest Emerge"),
            (80, "1.33s · Frame 80 — Diagonal Metallic Light Sweep & Wordmark"),
            (156, "2.60s · Frame 156 — Full HAYO FOOTBALL Studio Lock-Up"),
            (218, "3.63s · Frame 218 — Smooth Studio Fade to Obsidian"),
        ]
        sel_expr = "+".join(f"eq(n\\,{f})" for f, _ in picks)
        subprocess.run(
            [
                str(FFMPEG_EXE),
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(rt_ivf),
                "-vf",
                f"select={sel_expr}",
                "-fps_mode",
                "passthrough",
                str(TMP_DIR / "decoded_key_%02d.png"),
            ],
            check=True,
        )
        imgs = [Image.open(TMP_DIR / f"decoded_key_{i+1:02d}.png").convert("RGB") for i in range(4)]

        # Compose crisp 2x2 labelled contact sheet
        pad = 28
        hdr_h = 84
        lbl_h = 34
        tile_w, tile_h = VID_W, VID_H
        sheet_w = pad * 3 + tile_w * 2
        sheet_h = hdr_h + pad * 2 + (tile_h + lbl_h) * 2 + pad
        sheet = Image.new("RGB", (sheet_w, sheet_h), (8, 10, 15))
        d = ImageDraw.Draw(sheet)

        f_hdr = load_font(26, "Bold")
        f_meta = load_font(15, "Regular")
        f_lbl = load_font(16, "SemiBold")

        d.text((pad, 18), "HAYO FOOTBALL — DECODED WEPES_CI.usm INTRO VIDEO (ROUND-TRIP VERIFIED)", font=f_hdr, fill=GOLD_LIGHT)
        d.text(
            (pad, 52),
            f"Demuxed @SFV (VP9 Profile 0, {VID_W}x{VID_H}, 60fps, {vinfo['total_frames']} frames, {len(seek_rows)} keyframes) + @SFA (CRI ADX v4, 48kHz stereo, {a_nf} samples) · USM {len(usm_bytes):,} B",
            font=f_meta,
            fill=(165, 176, 196),
        )
        d.line([(pad, hdr_h - 6), (sheet_w - pad, hdr_h - 6)], fill=(48, 56, 74), width=1)

        for idx_i, (img, (_, label)) in enumerate(zip(imgs, picks)):
            col = idx_i % 2
            row = idx_i // 2
            x = pad + col * (tile_w + pad)
            y = hdr_h + pad + row * (tile_h + lbl_h + pad)
            d.rectangle([x - 1, y - 1, x + tile_w, y + tile_h], outline=(62, 54, 34), width=1)
            sheet.paste(img, (x, y))
            d.text((x + 2, y + tile_h + 8), label, font=f_lbl, fill=INK_PRIMARY)

        BRAIN_CONTACT_SHEET.parent.mkdir(parents=True, exist_ok=True)
        COORDINATOR_CONTACT_SHEET.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(BRAIN_CONTACT_SHEET, format="PNG")
        shutil.copy2(BRAIN_CONTACT_SHEET, COORDINATOR_CONTACT_SHEET)
        print(f"  Saved 4-frame decoded contact sheet -> {BRAIN_CONTACT_SHEET}")
        print(f"  Copied contact sheet               -> {COORDINATOR_CONTACT_SHEET}")

    return {
        "usm_size": len(usm_bytes),
        "video_frames": sfv_idx,
        "video_codec": vinfo["mpeg_codec"],
        "width": vinfo["width"],
        "height": vinfo["height"],
        "mat_size": (vinfo["mat_width"], vinfo["mat_height"]),
        "disp_size": (vinfo["disp_width"], vinfo["disp_height"]),
        "framerate": (vinfo["framerate_n"], vinfo["framerate_d"]),
        "keyframes": len(seek_rows),
        "audio_codec": ainfo["audio_codec"],
        "audio_samples_decoded": a_nf,
        "sfv_bytes": len(sfv_stream),
        "sfa_bytes": len(sfa_stream),
        "right32_green_px": green_px_count,
        "right32_max_rgb": right32_max_rgb,
        "right32_mean_rgb": tuple(round(x, 2) for x in right32_mean_rgb),
    }


# ---------------------------------------------------------------------------
# PART 5: Repack modified_assets\pc0000_mobile_and.pak & End-to-End Readback
# ---------------------------------------------------------------------------
def build_modified_pc0000_pak(repacked_idsphone: Path, out_pc0000: Path) -> Dict:
    """Create `modified_assets\\pc0000_mobile_and.pak` (uncompressed ZIP_STORED), replacing ONLY
    `PesMobile/Content/Paks/Idsphone.pak` while copying the other 14 entries byte-for-byte.
    """
    print("[STEP 4] Streaming modified_assets\\pc0000_mobile_and.pak (ZIP_STORED, 14 entries byte-identical)...")
    out_pc0000.parent.mkdir(parents=True, exist_ok=True)
    orig_hashes: Dict[str, Tuple[int, int, str]] = {}

    raw_fp, sf = open_inner_pc0000_zip(SRC_APK)
    try:
        with zipfile.ZipFile(sf, "r") as src_zip, zipfile.ZipFile(
            out_pc0000, "w", compression=zipfile.ZIP_STORED, allowZip64=False
        ) as dst_zip:
            for item in src_zip.infolist():
                zi_out = zipfile.ZipInfo(filename=item.filename, date_time=item.date_time)
                zi_out.compress_type = zipfile.ZIP_STORED
                zi_out.create_system = item.create_system
                zi_out.create_version = item.create_version
                zi_out.extract_version = item.extract_version
                zi_out.flag_bits = item.flag_bits
                zi_out.external_attr = item.external_attr
                zi_out.internal_attr = item.internal_attr
                zi_out.extra = item.extra

                if item.filename == TARGET_PAK_ENTRY:
                    with open(repacked_idsphone, "rb") as rf, dst_zip.open(zi_out, "w") as wf:
                        while True:
                            chunk = rf.read(4 * 1024 * 1024)
                            if not chunk:
                                break
                            wf.write(chunk)
                elif item.is_dir():
                    dst_zip.writestr(zi_out, b"")
                    orig_hashes[item.filename] = (0, 0, hashlib.sha256(b"").hexdigest())
                else:
                    h = hashlib.sha256()
                    total = 0
                    with src_zip.open(item, "r") as rf, dst_zip.open(zi_out, "w") as wf:
                        while True:
                            chunk = rf.read(4 * 1024 * 1024)
                            if not chunk:
                                break
                            wf.write(chunk)
                            h.update(chunk)
                            total += len(chunk)
                    orig_hashes[item.filename] = (total, item.CRC, h.hexdigest())
    finally:
        raw_fp.close()

    return orig_hashes


def verify_final_pc0000_end_to_end(
    out_pc0000: Path,
    orig_entry_hashes: Dict[str, Tuple[int, int, str]],
    expected_usm_bytes: bytes,
    orig_idsphone_pak: Path,
) -> Dict:
    """Read back `modified_assets\\pc0000_mobile_and.pak` from disk and verify:
    - All 15 entries exist and are ZIP_STORED;
    - All 14 untouched entries match v39.apk byte-for-byte (SHA-256 + CRC32);
    - `Idsphone.pak` passes full UE4 Pak v11 SHA-1 index validation;
    - Sample untouched `.usm` entries inside `Idsphone.pak` match original byte-for-byte;
    - Extracted `Qualities/Middle/intro/WEPES_CI.usm` matches generated USM byte-for-byte and decodes cleanly!
    """
    print("[STEP 5] Running end-to-end readback verification on modified_assets\\pc0000_mobile_and.pak...")
    readback_pak = TMP_DIR / "Idsphone_readback.pak"
    with zipfile.ZipFile(out_pc0000, "r") as zf:
        infos = zf.infolist()
        if len(infos) != 15:
            raise RuntimeError(f"Expected 15 entries in pc0000_mobile_and.pak, got {len(infos)}")
        for item in infos:
            if item.compress_type != zipfile.ZIP_STORED:
                raise RuntimeError(f"Entry {item.filename} is compressed ({item.compress_type}), expected ZIP_STORED")
            if item.filename == TARGET_PAK_ENTRY:
                with zf.open(item, "r") as rf, open(readback_pak, "wb") as wf:
                    while True:
                        chunk = rf.read(4 * 1024 * 1024)
                        if not chunk:
                            break
                        wf.write(chunk)
            else:
                exp_sz, exp_crc, exp_sha = orig_entry_hashes[item.filename]
                h = hashlib.sha256()
                tot = 0
                with zf.open(item, "r") as rf:
                    while True:
                        chunk = rf.read(4 * 1024 * 1024)
                        if not chunk:
                            break
                        h.update(chunk)
                        tot += len(chunk)
                if tot != exp_sz or item.CRC != exp_crc or h.hexdigest() != exp_sha:
                    raise RuntimeError(f"Untouched entry mismatch: {item.filename}")

    print("  [PASS] All 14 untouched entries in pc0000_mobile_and.pak are 100% byte-identical to v39.apk!")

    # Verify repacked Idsphone.pak index + untouched entries + WEPES_CI.usm
    orig_meta = parse_ue4_pak_v11(orig_idsphone_pak)
    new_meta = parse_ue4_pak_v11(readback_pak)
    if new_meta["num_entries"] != orig_meta["num_entries"]:
        raise RuntimeError(f"Entry count changed: {new_meta['num_entries']} != {orig_meta['num_entries']}")

    for sample_rel in [
        "advice/01/advice_01_am.usm",
        "demo/PathToGlory/MT_pk_pathtoglory_intro.usm",
        "PlayerCard/FoilEffect.usm",
    ]:
        a = extract_entry_from_pak(orig_idsphone_pak, orig_meta, sample_rel)
        b = extract_entry_from_pak(readback_pak, new_meta, sample_rel)
        if a != b:
            raise RuntimeError(f"Untouched Idsphone.pak entry changed: {sample_rel}")

    readback_usm = extract_entry_from_pak(readback_pak, new_meta, TARGET_USM_REL)
    if readback_usm != expected_usm_bytes:
        raise RuntimeError("Readback WEPES_CI.usm does not match generated WEPES_CI.usm!")

    rt_stats = verify_usm_roundtrip(readback_usm, write_contact_sheet=False)
    out_size = out_pc0000.stat().st_size
    out_sha256 = sha256_file(out_pc0000)
    idsphone_sha256 = sha256_file(readback_pak)
    usm_sha256 = hashlib.sha256(readback_usm).hexdigest()

    print(f"  [PASS] Idsphone.pak ({readback_pak.stat().st_size:,} B, sha256={idsphone_sha256[:16]}...) verified (225 entries, SHA-1 index OK, untouched entries byte-exact)!")
    print(f"  [PASS] Readback WEPES_CI.usm ({len(readback_usm):,} B, sha256={usm_sha256[:16]}...) matches byte-for-byte & decodes cleanly!")
    print(f"  [PASS] Final modified_assets\\pc0000_mobile_and.pak: {out_size:,} bytes, sha256={out_sha256}")

    return {
        "pc0000_size": out_size,
        "pc0000_sha256": out_sha256,
        "idsphone_size": readback_pak.stat().st_size,
        "idsphone_sha256": idsphone_sha256,
        "usm_size": len(readback_usm),
        "usm_sha256": usm_sha256,
        "rt_stats": rt_stats,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="HAYO FOOTBALL WEPES_CI.usm & pc0000_mobile_and.pak rebrander")
    parser.add_argument("--keep-tmp", action="store_true", help="Keep temporary video working directory after completion")
    args = parser.parse_args()

    if (not FFMPEG_EXE.exists() and not shutil.which(str(FFMPEG_EXE))) or (
        not FFPROBE_EXE.exists() and not shutil.which(str(FFPROBE_EXE))
    ):
        raise FileNotFoundError(f"FFmpeg/FFprobe not found (set HAYO_FFMPEG / HAYO_FFPROBE or add to PATH): {FFMPEG_EXE}")
    if not SRC_APK.exists():
        raise FileNotFoundError(f"Source APK not found: {SRC_APK}")

    TMP_DIR.mkdir(parents=True, exist_ok=True)
    orig_idsphone = TMP_DIR / "Idsphone_orig.pak"

    # Extract original Idsphone.pak if not already present in _vid_tmp
    if not orig_idsphone.exists():
        print(f"[STEP 0] Extracting {TARGET_PAK_ENTRY} from {SRC_APK.name}...")
        raw_fp, sf = open_inner_pc0000_zip(SRC_APK)
        try:
            with zipfile.ZipFile(sf, "r") as inner:
                with inner.open(TARGET_PAK_ENTRY, "r") as src, open(orig_idsphone, "wb") as dst:
                    while True:
                        chunk = src.read(4 * 1024 * 1024)
                        if not chunk:
                            break
                        dst.write(chunk)
        finally:
            raw_fp.close()
        print(f"  Extracted {orig_idsphone}: {orig_idsphone.stat().st_size:,} bytes")

    # 1. Mandatory NO-OP round-trip test of UE4 Pak v11 parser/writer
    run_pak_noop_roundtrip_test(orig_idsphone)

    # 2. Generate bespoke HAYO FOOTBALL studio audio (ADX v4) & video (VP9 Profile 0 IVF)
    adx_path = TMP_DIR / "hayo_intro_v4.adx"
    ivf_path = TMP_DIR / "hayo_intro_vp9.ivf"
    adx_info = synthesize_studio_audio_adx(adx_path)
    ivf_info = render_and_encode_vp9_ivf(ivf_path)

    # 3. Mux CRI Sofdec2 .usm & run mandatory round-trip demux + FFmpeg decode + contact sheet
    new_usm_path = TMP_DIR / "WEPES_CI_hayo.usm"
    mux_info = mux_cri_usm(ivf_info["ivf_bytes"], adx_info, new_usm_path)
    rt_info = verify_usm_roundtrip(
        mux_info["usm_bytes"],
        expected_ivf=mux_info["ivf_expected"],
        expected_adx=mux_info["adx_expected"],
        write_contact_sheet=True,
    )
    print(f"  [PASS] USM round-trip verification complete: {rt_info}")

    # 4. Repack Idsphone.pak & stream modified_assets\pc0000_mobile_and.pak
    repacked_idsphone = TMP_DIR / "Idsphone_hayo.pak"
    pak_stats = repack_idsphone_pak_tail_entry(
        orig_idsphone, repacked_idsphone, TARGET_USM_REL, mux_info["usm_bytes"], compress=True
    )
    print(f"  Repacked Idsphone.pak: {pak_stats}")

    orig_hashes = build_modified_pc0000_pak(repacked_idsphone, OUT_MOD_PAK)

    # 5. End-to-end readback verification directly from modified_assets\pc0000_mobile_and.pak
    final_stats = verify_final_pc0000_end_to_end(
        OUT_MOD_PAK, orig_hashes, mux_info["usm_bytes"], orig_idsphone
    )

    if not args.keep_tmp:
        print(f"[STEP 6] Cleaning up {TMP_DIR}...")
        shutil.rmtree(TMP_DIR, ignore_errors=False)
        print("  Removed _vid_tmp cleanly.")

    print("\n=== ALL CHECKS PASSED ===")
    print(f"OUTPUT: {OUT_MOD_PAK}")
    print(f"SIZE  : {final_stats['pc0000_size']:,} bytes")
    print(f"SHA256: {final_stats['pc0000_sha256']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
