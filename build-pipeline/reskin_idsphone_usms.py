#!/usr/bin/env python3
"""HAYO FOOTBALL v46 UCL / EA FC 25 Broadcast USM Pipeline (`pc0000_mobile_and.pak`).

Restores Konami's genuine AAA cinematic walkout & pack-opening `.usm` movies from
`HAYO_FOOTBALL_v42_RUST_SKILLS.apk` (100% bit-exact untouched originals!) and upgrades
ONLY two high-value categories inside `PesMobile/Content/Paks/Idsphone.pak`:

  A. `Qualities/Middle/intro/WEPES_CI.usm` (848x480 mod-16, 30fps, 126f = 4.20s,
     VP9 Profile 0 `@SFV` + 48kHz stereo CRI ADX v4 `@SFA`):
     - Real night stadium photography (`art_01_title_hero_16x9.jpg`) with smooth slow
       Ken Burns push-in & deep Midnight Pitch Navy (`#040A18`) cinematic grading/fade-in.
     - Smooth alpha-matted 3D titanium-chrome hexagonal starball crest
       (`art_03_emblem_crest_1x1.jpg`) with scale settle, electric-cyan (`#00D4FF`)
       rim bloom, horizontal anamorphic cyan lens sweep, and metallic specular glint.
     - Crisp condensed bold European broadcast lockup (`Bahnschrift Bold Condensed`):
       `HAYO FOOTBALL` + `#00D4FF` broadcast rule + `SEASON 26 | MATCHDAY EDITION | @Hayoyoyoj`,
       fading cleanly to `#040A18` Midnight Pitch Navy at the end.

  B. All 20 Stadium Perimeter LED Ribbons & Sponsor Boards (VP9 Profile 0 mod-16,
     `@SFV` video-only, strictly 0 green edge pixels):
     - 5 Match/Stadium boards:
       `bg/DemoObj/usm_bill_myclub_high.usm`, `bg/Stadium/st069/T_BG_LedUsm01.usm`,
       `bg/Stadium/st069/T_BG_LedUsm02.usm` (pure `#000000` bg),
       `bg/Stadium/st069/T_bill_myclub_02.usm`, `bill/bill_vi.usm`.
     - 15 V5 Walkout Stadium Perimeter LEDs:
       `PlayerAcquisition/V5/LedScreen_{1,2,3}_{Normal,Win,Bigwin,Lightning,Special}.usm`
       (preserving strict top-32px UV band & pure `#000000` lower region on `LedScreen_2_*`,
       and 2-row continuous wrap UV on `LedScreen_1_*`).

All 204 remaining `.usm` movies inside `Idsphone.pak` — explicitly including ALL 7 Konami
walkout/pack-opening VFX movies (`Extra_ShowTime`, `Extra_BigTime`, `Extra_Epic`,
`st072/Transition_Movie`, `SuperRare_Movie`, `Lightning_Movie`, `LED_Gate_Special`) and
ALL 3 `@ALP` dual-stream movies (`MT_PjGoal_00031_*`, `MT_PjKickoff_00031`) — remain
100% BIT-EXACT UNTOUCHED KONAMI ORIGINALS vs `HAYO_FOOTBALL_v42_RUST_SKILLS.apk`!

All temporary working files live under `$HAYO_TEMP_DIR/_usm_v46_tmp` and are removed cleanly
on completion.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import math
import os
import shutil
import struct
import subprocess
import sys
import time
import wave
import zipfile
import zlib
from collections import deque
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ---------------------------------------------------------------------------
# Paths & Environment Constants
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
SRC_APK = Path(os.environ.get("HAYO_SRC_APK", str(APKS_DIR / "HAYO_FOOTBALL_v42_RUST_SKILLS.apk")))
ART_DIR = MODIFIED_ASSETS / "hayo_v46_art"
ART_HERO_PATH = ART_DIR / "art_01_title_hero_16x9.jpg"
ART_CREST_PATH = ART_DIR / "art_03_emblem_crest_1x1.jpg"
MOD_PC0000_PAK = MODIFIED_ASSETS / "pc0000_mobile_and.pak"
TMP_DIR = TEMP_ROOT / "_usm_v46_tmp"

PREVIEW_SHEET = ARTIFACTS_DIR / "preview_v46_usm_reskin.png"

FFMPEG_EXE = FFMPEG_BIN
FFPROBE_EXE = FFPROBE_BIN
FONT_DIR = FONTS_DIR

TARGET_PAK_ENTRY = "PesMobile/Content/Paks/Idsphone.pak"
WEPES_CI_REL = "Qualities/Middle/intro/WEPES_CI.usm"

# UE4 Pak v11 Constants (verified against Idsphone.pak)
UE4_PAK_MAGIC = 0x5A6F12E1
UE4_PAK_VERSION = 11
UE4_PAK_INFO_SIZE = 221
UE4_ZLIB_BLOCK_SIZE = 65536
UE4_ZLIB_LEVEL = 6
MAX_IDSPHONE_PAK_BYTES = 227_497_705  # Must stay <= v42 baseline Idsphone.pak

# WEPES_CI.usm Spec (mod-16 VP9 Profile 0 + 48kHz stereo CRI ADX v4)
INTRO_W = 848
INTRO_H = 480
INTRO_FPS = 30
INTRO_DURATION_SEC = 4.20
INTRO_FRAMES = 126  # Exact 4.20s @ 30fps
INTRO_KEYINT = 30
AUDIO_SR = 48000
AUDIO_CHANNELS = 2
AUDIO_SAMPLES = int(round(AUDIO_SR * INTRO_DURATION_SEC))  # Exact 201,600 = 126 * 1600

assert INTRO_W % 16 == 0 and INTRO_H % 16 == 0
assert AUDIO_SAMPLES == INTRO_FRAMES * 1600

# UCL / EA FC 25 Matchday Broadcast Palette (ZERO gold slop, ZERO green dominance)
NAVY_VOID = (4, 10, 24)           # #040A18 Midnight Pitch Navy
NAVY_DEEP = (8, 19, 38)           # #081326 Deep Broadcast Navy
NAVY_CARBON = (14, 31, 64)        # #0E1F40 Broadcast Carbon Blue
COBALT_DARK = (18, 46, 108)       # #122E6C Stadium Cobalt Shadow
COBALT_MAIN = (29, 78, 216)       # #1D4ED8 Matchday Cobalt
COBALT_BRIGHT = (37, 99, 235)     # #2563EB Broadcast Royal Blue
CYAN_ELECTRIC = (0, 212, 255)     # #00D4FF Electric Cyan
CYAN_ICE = (128, 236, 255)        # #80ECFF Ice Cyan Highlight
CYAN_GLOW = (56, 189, 248)        # #38BDF8 Sky Cyan Accent
SILVER_WHITE = (242, 248, 255)    # #F2F8FF Ice White
SILVER_BRIGHT = (224, 238, 255)   # #E0EEFF Chrome Silver
SILVER_MID = (184, 208, 236)      # #B8D0EC Brushed Ice Silver
SILVER_MUTED = (132, 160, 196)    # #84A0C4 Cool Slate Silver

# Exact 20 Stadium Perimeter LED Ribbons & Sponsor Boards (ONLY flat LED boards!)
TARGET_20_LED_LIST: List[str] = [
    # 5 Match/Stadium Perimeter LEDs & Sponsor Boards
    "bg/DemoObj/usm_bill_myclub_high.usm",
    "bg/Stadium/st069/T_BG_LedUsm01.usm",
    "bg/Stadium/st069/T_BG_LedUsm02.usm",
    "bg/Stadium/st069/T_bill_myclub_02.usm",
    "bill/bill_vi.usm",
    # 15 V5 Walkout Stadium Perimeter LEDs
    "PlayerAcquisition/V5/LedScreen_3_Normal.usm",
    "PlayerAcquisition/V5/LedScreen_3_Win.usm",
    "PlayerAcquisition/V5/LedScreen_3_Bigwin.usm",
    "PlayerAcquisition/V5/LedScreen_3_Lightning.usm",
    "PlayerAcquisition/V5/LedScreen_3_Special.usm",
    "PlayerAcquisition/V5/LedScreen_2_Normal.usm",
    "PlayerAcquisition/V5/LedScreen_2_Win.usm",
    "PlayerAcquisition/V5/LedScreen_2_Bigwin.usm",
    "PlayerAcquisition/V5/LedScreen_2_Lightning.usm",
    "PlayerAcquisition/V5/LedScreen_2_Special.usm",
    "PlayerAcquisition/V5/LedScreen_1_Normal.usm",
    "PlayerAcquisition/V5/LedScreen_1_Win.usm",
    "PlayerAcquisition/V5/LedScreen_1_Bigwin.usm",
    "PlayerAcquisition/V5/LedScreen_1_Lightning.usm",
    "PlayerAcquisition/V5/LedScreen_1_Special.usm",
]

# Strictly Protected Konami AAA Originals (MUST remain 100% bit-exact vs v42 APK!)
KONAMI_WALKOUT_PROTECTED_7: Tuple[str, ...] = (
    "PlayerAcquisition/V5/Extra_ShowTime.usm",
    "PlayerAcquisition/V5/Extra_BigTime.usm",
    "PlayerAcquisition/V5/Extra_Epic.usm",
    "bg/Stadium/st072/Transition_Movie.usm",
    "bg/Stadium/st072/SuperRare_Movie.usm",
    "bg/Stadium/st072/Lightning_Movie.usm",
    "bg/Stadium/st072/LED_Gate_Special.usm",
)

ALP_PROTECTED_3: Tuple[str, ...] = (
    "bg/Custom/ProjectionGoal/00031/MT_PjGoal_00031_base.usm",
    "bg/Custom/ProjectionGoal/00031/MT_PjGoal_00031_goal.usm",
    "bg/Custom/ProjectionKickoff/00031/MT_PjKickoff_00031.usm",
)

assert set(TARGET_20_LED_LIST).isdisjoint(KONAMI_WALKOUT_PROTECTED_7)
assert set(TARGET_20_LED_LIST).isdisjoint(ALP_PROTECTED_3)
assert WEPES_CI_REL not in TARGET_20_LED_LIST


# ---------------------------------------------------------------------------
# SubFile & File Hashing Helpers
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
# PART 1: General Multi-Entry UE4 Pak v11 Parser & Bit-Exact Repacker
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
    """Parse an unencrypted UE4 Pak v11 file, verifying all 3 index SHA-1 hashes."""
    fsize = pak_path.stat().st_size
    if fsize < UE4_PAK_INFO_SIZE:
        raise ValueError(f"PAK too small: {fsize}")

    with open(pak_path, "rb") as f:
        f.seek(fsize - UE4_PAK_INFO_SIZE)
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
        if p != len(fdi_data):
            raise ValueError(f"FullDirectoryIndex trailing bytes: {p}/{len(fdi_data)}")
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
    blocks: List[int] = []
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


def build_encoded_pak_entry(
    offset: int,
    uncomp_size: int,
    comp_size: int,
    comp_method_idx: int,
    block_sizes: Sequence[int],
    block_size: int = UE4_ZLIB_BLOCK_SIZE,
) -> bytes:
    """Serialize a UE4 Pak v11 bitfield EncodedPakEntry (bit-exact across all 225 Idsphone entries)."""
    is_offset_32 = 1 if offset <= 0xFFFFFFFF else 0
    is_size_32 = 1 if comp_size <= 0xFFFFFFFF else 0
    is_uncomp_size_32 = 1 if uncomp_size <= 0xFFFFFFFF else 0
    num_blocks = len(block_sizes) if comp_method_idx != 0 else 0

    if comp_method_idx == 0:
        bsize_field = 0
        extra_bsize = b""
    else:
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
            raise ValueError(f"Expected inline FPakEntry pos=0, got {hdr_pos} for {rel_path}")
        if hdr_csize != dec["comp_size"] or hdr_usize != dec["uncomp_size"] or hdr_cmethod != dec["comp_idx"]:
            raise ValueError(f"Inline header mismatch vs EncodedPakEntries for {rel_path}")
        block_ranges = []
        if hdr_cmethod != 0:
            bcnt, = struct.unpack("<I", f.read(4))
            for _ in range(bcnt):
                block_ranges.append(struct.unpack("<QQ", f.read(16)))
        hdr_flags, _ = struct.unpack("<BI", f.read(5))
        if hdr_flags != 0:
            raise ValueError(f"Unsupported FPakEntry flags={hdr_flags} for {rel_path}")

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


def _patch_dir_index_eoffs(dir_bytes: bytes, old_to_new: Dict[int, int], expected_count: int) -> bytes:
    """Patch every int32 EncodedEntryOffset in a UE4 DirectoryIndex (Full or Pruned) in-place."""
    out = bytearray(dir_bytes)
    p = 0
    num_dirs, = struct.unpack_from("<i", out, p)
    p += 4
    patched = 0
    for _ in range(num_dirs):
        _, p = _read_fstring(out, p)
        nf, = struct.unpack_from("<i", out, p)
        p += 4
        for _ in range(nf):
            _, p = _read_fstring(out, p)
            old_eoff, = struct.unpack_from("<i", out, p)
            if old_eoff not in old_to_new:
                raise KeyError(f"DirectoryIndex references unknown EncodedEntryOffset {old_eoff}")
            struct.pack_into("<i", out, p, old_to_new[old_eoff])
            p += 4
            patched += 1
    if p != len(out):
        raise ValueError(f"DirectoryIndex parse ended at {p}/{len(out)}")
    if patched != expected_count:
        raise ValueError(f"DirectoryIndex patched {patched} entries, expected {expected_count}")
    return bytes(out)


def patch_path_hash_index(phi_data: bytes, old_to_new: Dict[int, int], expected_count: int) -> bytes:
    """Patch ALL int32 EncodedEntryOffsets in BOTH sections of UE4 Pak v11 PathHashIndex."""
    out = bytearray(phi_data)
    p = 0
    num_map, = struct.unpack_from("<i", out, p)
    p += 4
    if num_map != expected_count:
        raise ValueError(f"PathHashIndex TMap count {num_map} != expected {expected_count}")
    for _ in range(num_map):
        _, old_eoff = struct.unpack_from("<Qi", out, p)
        if old_eoff not in old_to_new:
            raise KeyError(f"PathHashIndex TMap references unknown EncodedEntryOffset {old_eoff}")
        struct.pack_into("<i", out, p + 8, old_to_new[old_eoff])
        p += 12

    if p < len(out):
        pruned_patched = _patch_dir_index_eoffs(bytes(out[p:]), old_to_new, expected_count)
        out[p:] = pruned_patched
    return bytes(out)


def build_inline_pak_entry(payload: bytes, allow_compress: bool = True) -> Tuple[bytes, int, int, List[int], int]:
    """Build inline FPakEntry header + data blob, picking Zlib 64 KiB blocks if smaller than uncompressed."""
    uncomp_size = len(payload)
    if allow_compress:
        blocks: List[bytes] = []
        for i in range(0, uncomp_size, UE4_ZLIB_BLOCK_SIZE):
            blocks.append(zlib.compress(payload[i : i + UE4_ZLIB_BLOCK_SIZE], UE4_ZLIB_LEVEL))
        block_sizes = [len(b) for b in blocks]
        comp_bytes = b"".join(blocks)
        comp_size = len(comp_bytes)
        inline_hdr_len = 28 + 20 + 4 + 16 * len(blocks) + 5
        uncomp_total = 53 + uncomp_size
        comp_total = inline_hdr_len + comp_size
        if comp_total < uncomp_total:
            entry_sha1 = hashlib.sha1(comp_bytes).digest()
            hdr_bsize = UE4_ZLIB_BLOCK_SIZE if len(blocks) > 1 else uncomp_size
            hdr = bytearray()
            hdr.extend(struct.pack("<QQQI", 0, comp_size, uncomp_size, 1))
            hdr.extend(entry_sha1)
            hdr.extend(struct.pack("<I", len(blocks)))
            rel_pos = inline_hdr_len
            for bs in block_sizes:
                hdr.extend(struct.pack("<QQ", rel_pos, rel_pos + bs))
                rel_pos += bs
            hdr.extend(struct.pack("<BI", 0, hdr_bsize))
            assert len(hdr) == inline_hdr_len
            return bytes(hdr) + comp_bytes, 1, comp_size, block_sizes, UE4_ZLIB_BLOCK_SIZE

    entry_sha1 = hashlib.sha1(payload).digest()
    hdr = bytearray()
    hdr.extend(struct.pack("<QQQI", 0, uncomp_size, uncomp_size, 0))
    hdr.extend(entry_sha1)
    hdr.extend(struct.pack("<BI", 0, 0))
    assert len(hdr) == 53
    return bytes(hdr) + payload, 0, uncomp_size, [], 0


def repack_ue4_pak_v11_multi(
    orig_pak: Path,
    out_pak: Path,
    replacements: Dict[str, bytes],
) -> Dict:
    """General multi-entry UE4 Pak v11 repacker for Idsphone.pak."""
    meta = parse_ue4_pak_v11(orig_pak)

    unknown_keys = [k for k in replacements if k not in meta["files"]]
    if unknown_keys:
        raise KeyError(f"Replacement keys not found in {orig_pak}: {unknown_keys}")

    ordered: List[Tuple[int, str, Dict]] = []
    for rel, eoff in meta["files"].items():
        dec = decode_encoded_pak_entry(meta["enc_entries"], eoff)
        ordered.append((eoff, rel, dec))
    ordered.sort(key=lambda item: item[0])

    for idx_i, (eoff, rel, dec) in enumerate(ordered):
        if idx_i == 0 and (eoff != 0 or dec["offset"] != 0):
            raise RuntimeError(f"First entry does not start at 0: {rel} eoff={eoff} off={dec['offset']}")
        if idx_i + 1 < len(ordered):
            nxt_eoff, _, nxt_dec = ordered[idx_i + 1]
            if dec["end_off"] != nxt_eoff:
                raise RuntimeError(f"Non-contiguous EncodedPakEntries at {rel}: {dec['end_off']} != {nxt_eoff}")
            if dec["offset"] >= nxt_dec["offset"]:
                raise RuntimeError(f"Non-monotonic data offset at {rel}")

    new_enc_entries = bytearray()
    old_to_new_eoff: Dict[int, int] = {}
    replaced_stats: Dict[str, Tuple[int, int, int]] = {}

    out_pak.parent.mkdir(parents=True, exist_ok=True)
    with open(orig_pak, "rb") as src, open(out_pak, "wb") as dst:
        for idx_i, (old_eoff, rel, dec) in enumerate(ordered):
            old_data_start = dec["offset"]
            old_data_end = ordered[idx_i + 1][2]["offset"] if idx_i + 1 < len(ordered) else meta["idx_off"]
            raw_entry_len = old_data_end - old_data_start

            new_data_off = dst.tell()
            new_eoff = len(new_enc_entries)
            old_to_new_eoff[old_eoff] = new_eoff

            if rel in replacements:
                new_payload = replacements[rel]
                blob, cidx, csize, bsizes, bsize = build_inline_pak_entry(new_payload, allow_compress=True)
                dst.write(blob)
                enc_bytes = build_encoded_pak_entry(
                    offset=new_data_off,
                    uncomp_size=len(new_payload),
                    comp_size=csize,
                    comp_method_idx=cidx,
                    block_sizes=bsizes,
                    block_size=bsize if bsize else UE4_ZLIB_BLOCK_SIZE,
                )
                new_enc_entries.extend(enc_bytes)
                replaced_stats[rel] = (len(new_payload), csize, cidx)
            else:
                src.seek(old_data_start)
                rem = raw_entry_len
                while rem > 0:
                    chunk = src.read(min(4 * 1024 * 1024, rem))
                    if not chunk:
                        raise EOFError(f"Unexpected EOF copying {rel}")
                    dst.write(chunk)
                    rem -= len(chunk)
                enc_bytes = build_encoded_pak_entry(
                    offset=new_data_off,
                    uncomp_size=dec["uncomp_size"],
                    comp_size=dec["comp_size"],
                    comp_method_idx=dec["comp_idx"],
                    block_sizes=dec["blocks"],
                    block_size=dec["block_size"] if dec["block_size"] else UE4_ZLIB_BLOCK_SIZE,
                )
                new_enc_entries.extend(enc_bytes)

        new_idx_off = dst.tell()

        new_phi_data = patch_path_hash_index(meta["phi_data"], old_to_new_eoff, meta["num_entries"])
        new_fdi_data = _patch_dir_index_eoffs(meta["fdi_data"], old_to_new_eoff, meta["num_entries"])
        new_phi_hash = hashlib.sha1(new_phi_data).digest()
        new_fdi_hash = hashlib.sha1(new_fdi_data).digest()

        mp_bytes = _write_fstring(meta["mount_point"])
        enc_final = bytes(new_enc_entries)

        def _build_prim(phi_off_val: int, fdi_off_val: int) -> bytes:
            p = bytearray()
            p.extend(mp_bytes)
            p.extend(struct.pack("<iQ", meta["num_entries"], meta["path_hash_seed"]))
            p.extend(struct.pack("<iQQ", 1, phi_off_val, len(new_phi_data)))
            p.extend(new_phi_hash)
            p.extend(struct.pack("<iQQ", 1, fdi_off_val, len(new_fdi_data)))
            p.extend(new_fdi_hash)
            p.extend(struct.pack("<i", len(enc_final)))
            p.extend(enc_final)
            p.extend(struct.pack("<i", meta["legacy_num"]))
            return bytes(p)

        prim_len = len(_build_prim(0, 0))
        new_phi_off = new_idx_off + prim_len
        new_fdi_off = new_phi_off + len(new_phi_data)
        new_prim_idx = _build_prim(new_phi_off, new_fdi_off)
        assert len(new_prim_idx) == prim_len
        new_idx_hash = hashlib.sha1(new_prim_idx).digest()

        footer = bytearray()
        footer.extend(meta["guid"])
        footer.append(meta["b_enc"])
        footer.extend(struct.pack("<IIQQ", UE4_PAK_MAGIC, UE4_PAK_VERSION, new_idx_off, len(new_prim_idx)))
        footer.extend(new_idx_hash)
        footer.extend(meta["comp_methods"])
        assert len(footer) == UE4_PAK_INFO_SIZE

        dst.write(new_prim_idx)
        dst.write(new_phi_data)
        dst.write(new_fdi_data)
        dst.write(footer)

    return {
        "out_size": out_pak.stat().st_size,
        "new_idx_off": new_idx_off,
        "new_idx_size": len(new_prim_idx),
        "new_enc_len": len(enc_final),
        "num_replaced": len(replaced_stats),
        "replaced_stats": replaced_stats,
    }


def run_pak_noop_roundtrip_test(orig_pak: Path) -> Tuple[int, str]:
    """MANDATORY GATE: Verify multi-entry UE4 Pak v11 repacker produces 100% SHA-256 bit-identical output on 0 replacements."""
    print("[GATE 1] Running Multi-Entry UE4 Pak v11 NO-OP round-trip test (0 replacements)...")
    noop_pak = TMP_DIR / "Idsphone_noop_verify.pak"
    repack_ue4_pak_v11_multi(orig_pak, noop_pak, replacements={})

    orig_sz = orig_pak.stat().st_size
    noop_sz = noop_pak.stat().st_size
    orig_sha = sha256_file(orig_pak)
    noop_sha = sha256_file(noop_pak)
    noop_pak.unlink(missing_ok=True)

    print(f"  Baseline Idsphone.pak : {orig_sz:,} bytes  sha256={orig_sha}")
    print(f"  NO-OP    Idsphone.pak : {noop_sz:,} bytes  sha256={noop_sha}")
    if orig_sz != noop_sz or orig_sha != noop_sha:
        raise RuntimeError("MANDATORY GATE FAILED: Multi-Entry Pak v11 NO-OP is NOT bit-for-bit identical!")
    print("  [PASS] Multi-Entry UE4 Pak v11 NO-OP round-trip is 100% BIT-FOR-BIT SHA-256 IDENTICAL!")
    return orig_sz, orig_sha


# ---------------------------------------------------------------------------
# PART 2: CRI Sofdec2 @UTF + VP9 (+ optional CRI ADX v4) .usm Muxer & Verifier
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


def serialize_utf_table(table_name: str, columns: Sequence[Tuple[str, int]], rows: Sequence[Dict]) -> bytes:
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
    pad_len = (-data_offset) & 7
    payload = bytearray()
    payload.extend(
        struct.pack(">IIIIHHI", rows_offset, strings_offset, data_offset, table_name_off, len(columns), row_len, len(rows))
    )
    payload.extend(col_defs)
    payload.extend(rows_buf)
    payload.extend(strings)
    payload.extend(b"\x00" * pad_len)
    return b"@UTF" + struct.pack(">I", len(payload)) + bytes(payload)


def parse_utf_table(buf: bytes) -> Tuple[str, List[Dict]]:
    if buf[:4] != b"@UTF":
        raise ValueError(f"Expected @UTF, got {buf[:4]!r}")
    tsize, = struct.unpack_from(">I", buf, 4)
    p = buf[8 : 8 + tsize]
    rows_off, str_off, data_off, name_off, num_cols, row_len, num_rows = struct.unpack_from(">IIIIHHI", p, 0)

    def get_str(o: int) -> str:
        s = str_off + o
        e = p.find(b"\x00", s)
        return p[s:e].decode("utf-8", errors="replace")

    def read_val(t: int, b: bytes, o: int):
        fmt, sz = UTF_TYPE_FMT[t]
        vals = struct.unpack_from(fmt, b, o)
        if t == 10:
            return get_str(vals[0]), o + sz
        if t == 11:
            do, dl = vals
            return p[data_off + do : data_off + do + dl], o + sz
        return vals[0], o + sz

    cpos = 24
    cols = []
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
    """Split CRI ADX v4 stream: [288B header], [1800B = 1/30s blocks...], [18B 0x8001 EOF footer]."""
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


def encode_frames_to_vp9_ivf(
    width: int,
    height: int,
    fps: int,
    n_frames: int,
    frame_gen: Callable[[int], np.ndarray],
    out_ivf: Path,
    crf: int = 20,
    bitrate_k: int = 1800,
    keyint: int = 30,
    cpu_used: int = 3,
) -> bytes:
    """Pipe RGB24 numpy frames directly to FFmpeg VP9 Profile 0 IVF (strict mod-16, smpte170m, tv range)."""
    if width % 16 != 0 or height % 16 != 0:
        raise ValueError(f"CRI criVvp9 requires mod-16 dimensions, got {width}x{height}")
    assert ((width + 7) & ~7) == width and (((width >> 1) + 7) & ~7) == (width >> 1)

    cmd = [
        str(FFMPEG_EXE),
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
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
        f"{bitrate_k}k",
        "-maxrate",
        f"{int(bitrate_k * 1.6)}k",
        "-bufsize",
        f"{int(bitrate_k * 2.0)}k",
        "-crf",
        str(crf),
        "-g",
        str(keyint),
        "-keyint_min",
        str(keyint),
        "-auto-alt-ref",
        "0",
        "-lag-in-frames",
        "0",
        "-deadline",
        "good",
        "-cpu-used",
        str(cpu_used),
        "-row-mt",
        "1",
        "-threads",
        "2",
        "-f",
        "ivf",
        str(out_ivf),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for fi in range(n_frames):
            rgb = frame_gen(fi)
            if rgb.shape != (height, width, 3) or rgb.dtype != np.uint8:
                raise ValueError(f"Bad frame shape/dtype at frame {fi}: {rgb.shape} {rgb.dtype}")
            proc.stdin.write(rgb.tobytes())
    finally:
        proc.stdin.close()

    stderr_out = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"FFmpeg VP9 encode failed for {out_ivf.name} (exit {ret}):\n{stderr_out}")
    return out_ivf.read_bytes()


def mux_video_only_usm(ivf_bytes: bytes, width: int, height: int, fps: int, base_name: str) -> bytes:
    """Mux video-only VP9 IVF (@SFV, mpeg_codec=9, alpha_type=0) into spec-exact CRI Sofdec2 `.usm`."""
    assert width % 16 == 0 and height % 16 == 0
    _, ivf_frames = split_ivf_frames(ivf_bytes)
    n_frames = len(ivf_frames)
    if n_frames <= 0:
        raise ValueError("No VP9 frames in IVF")

    fr_n = fps * 1000
    fr_d = 1000
    ivf_hdr_clean = struct.pack("<4sHH4sHHIIII", b"DKIF", 0, 32, b"VP90", width, height, fr_n, fr_d, n_frames, 0)

    sfv_payloads: List[bytes] = []
    keyframe_indices: List[int] = []
    for i, (pkt, _, is_key) in enumerate(ivf_frames):
        pl = (ivf_hdr_clean + pkt) if i == 0 else pkt
        sfv_payloads.append(pl)
        if is_key:
            keyframe_indices.append(i)
    if not keyframe_indices or keyframe_indices[0] != 0:
        raise RuntimeError(f"Frame 0 must be a VP9 keyframe for {base_name}")

    sfv_total_bytes = sum(len(p) for p in sfv_payloads)
    assert sfv_total_bytes == len(ivf_bytes)
    max_sfv_pl = max(len(p) for p in sfv_payloads)
    sfv_ixsize = (max_sfv_pl + 32 + 31) & ~31

    frate_chunk = fps * 100  # 3000 for 30fps, 6000 for 60fps
    sfv_chunks: List[Tuple[int, bytes]] = []
    for fi in range(n_frames):
        ft = (fi * 2997) // fps
        sfv_chunks.append((fi, build_cri_chunk(b"@SFV", 0, sfv_payloads[fi], ftime=ft, frate=frate_chunk)))

    hdr_end_sfv = build_cri_chunk(b"@SFV", 2, b"#HEADER END     ===============\x00", ftime=0, frate=30)
    meta_end_sfv = build_cri_chunk(b"@SFV", 2, b"#METADATA END   ===============\x00", ftime=0, frate=30)
    contents_end_sfv = build_cri_chunk(b"@SFV", 2, b"#CONTENTS END   ===============\x00", ftime=0, frate=30)

    crid_cols = [
        ("fmtver", 4), ("filename", 10), ("filesize", 4), ("datasize", 4),
        ("stmid", 4), ("chno", 2), ("minchk", 2), ("minbuf", 4), ("avbps", 4),
    ]
    vhdr_cols = [
        ("width", 4), ("height", 4), ("mat_width", 4), ("mat_height", 4),
        ("disp_width", 4), ("disp_height", 4), ("scrn_width", 4),
        ("mpeg_dcprec", 0), ("mpeg_codec", 0), ("alpha_type", 4),
        ("total_frames", 4), ("framerate_n", 4), ("framerate_d", 4),
        ("metadata_count", 4), ("metadata_size", 4), ("ixsize", 4),
        ("pre_padding", 4), ("max_picture_size", 4), ("color_space", 4), ("picture_type", 4),
    ]
    seek_cols = [("ofs_byte", 6), ("ofs_frmid", 5), ("num_skip", 3), ("resv", 3)]
    stem = Path(base_name).stem

    def assemble_headers(total_usm_sz: int, seek_rows: List[Dict], meta_chunk_sz: int) -> Tuple[bytes, int]:
        duration_sec = n_frames / float(fps)
        sfv_bps = int(round((sfv_total_bytes * 8) / max(duration_sec, 0.001)))
        container_minbuf = ((max(max_sfv_pl * 2, sfv_ixsize + 16384) + 63) & ~63)

        crid_utf = serialize_utf_table(
            "CRIUSF_DIR_STREAM",
            crid_cols,
            [
                {
                    "fmtver": 0x01000300,
                    "filename": f"{stem}.usm",
                    "filesize": total_usm_sz,
                    "datasize": 0,
                    "stmid": 0,
                    "chno": 0xFFFF,
                    "minchk": 1,
                    "minbuf": container_minbuf,
                    "avbps": sfv_bps,
                },
                {
                    "fmtver": 0x01000300,
                    "filename": f"{stem}.ivf",
                    "filesize": sfv_total_bytes,
                    "datasize": 0,
                    "stmid": 0x40534656,
                    "chno": 0,
                    "minchk": 3,
                    "minbuf": max_sfv_pl,
                    "avbps": sfv_bps,
                },
            ],
        )
        c_crid = build_cri_chunk(b"CRID", 1, crid_utf, ftime=0, frate=30, min_total_size=2048)

        vhdr_utf = serialize_utf_table(
            "VIDEO_HDRINFO",
            vhdr_cols,
            [
                {
                    "width": width,
                    "height": height,
                    "mat_width": width,
                    "mat_height": height,
                    "disp_width": width,
                    "disp_height": height,
                    "scrn_width": 0,
                    "mpeg_dcprec": 0,
                    "mpeg_codec": 9,
                    "alpha_type": 0,
                    "total_frames": n_frames,
                    "framerate_n": fr_n,
                    "framerate_d": fr_d,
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

        seek_utf = serialize_utf_table("VIDEO_SEEKINFO", seek_cols, seek_rows)
        c_seek = build_cri_chunk(b"@SFV", 3, seek_utf, ftime=0, frate=30)

        return c_crid + c_vhdr + hdr_end_sfv + c_seek + meta_end_sfv, len(c_seek)

    placeholder_seek = [{"ofs_byte": 0, "ofs_frmid": ki, "num_skip": 0, "resv": 0} for ki in keyframe_indices]
    hdr_p1, meta_sz_1 = assemble_headers(0, placeholder_seek, 0)
    stream_start = len(hdr_p1)

    kf_set = set(keyframe_indices)
    seek_rows_exact: List[Dict] = []
    cursor = stream_start
    body = bytearray()
    for fi, ch_bytes in sfv_chunks:
        if fi in kf_set:
            seek_rows_exact.append({"ofs_byte": cursor, "ofs_frmid": fi, "num_skip": 0, "resv": 0})
        body.extend(ch_bytes)
        cursor += len(ch_bytes)
    body.extend(contents_end_sfv)

    total_sz = stream_start + len(body)
    hdr_p2, meta_sz_2 = assemble_headers(total_sz, seek_rows_exact, meta_sz_1)
    if len(hdr_p2) != stream_start or meta_sz_2 != meta_sz_1:
        raise RuntimeError(f"Header length drifted between Pass 1 & Pass 2 for {base_name}")

    usm = hdr_p2 + bytes(body)
    assert len(usm) == total_sz
    return usm


def mux_intro_usm_with_audio(
    ivf_bytes: bytes,
    adx_info: Dict,
    width: int,
    height: int,
    fps: int,
    base_name: str = "WEPES_CI.usm",
) -> bytes:
    """Mux 30fps VP9 IVF (@SFV) + 48kHz stereo CRI ADX v4 (@SFA) into spec-exact CRI Sofdec2 `WEPES_CI.usm`."""
    assert width % 16 == 0 and height % 16 == 0 and fps == 30
    _, ivf_frames = split_ivf_frames(ivf_bytes)
    n_frames = len(ivf_frames)
    if n_frames != INTRO_FRAMES:
        raise ValueError(f"Expected {INTRO_FRAMES} VP9 frames, got {n_frames}")

    fr_n = fps * 1000
    fr_d = 1000
    ivf_hdr_clean = struct.pack("<4sHH4sHHIIII", b"DKIF", 0, 32, b"VP90", width, height, fr_n, fr_d, n_frames, 0)

    sfv_payloads: List[bytes] = []
    keyframe_indices: List[int] = []
    for i, (pkt, _, is_key) in enumerate(ivf_frames):
        pl = (ivf_hdr_clean + pkt) if i == 0 else pkt
        sfv_payloads.append(pl)
        if is_key:
            keyframe_indices.append(i)
    if not keyframe_indices or keyframe_indices[0] != 0:
        raise RuntimeError("Frame 0 must be a VP9 keyframe for WEPES_CI.usm")

    adx_bytes = adx_info["adx_bytes"]
    sfa_payloads = split_adx_chunks(adx_bytes, hdr_len=adx_info["header_size"])

    sfv_total_bytes = sum(len(p) for p in sfv_payloads)
    sfa_total_bytes = sum(len(p) for p in sfa_payloads)
    assert sfv_total_bytes == len(ivf_bytes)
    assert sfa_total_bytes == len(adx_bytes)

    max_sfv_pl = max(len(p) for p in sfv_payloads)
    sfv_ixsize = (max_sfv_pl + 32 + 31) & ~31
    sfa_ixsize = 27860  # Exact match to original Konami WEPES_CI.usm

    # Interleave 1:1 @ 30fps (each 1800B ADX chunk == 1600 samples == exact 1/30s!)
    stream_items: List[Tuple[str, int, bytes, int, int]] = []
    sfa_idx = 0
    frate_v = fps * 100  # 3000
    for fi in range(n_frames):
        ft_v = (fi * 2997) // fps
        stream_items.append(("V", fi, sfv_payloads[fi], ft_v, frate_v))
        if fi == 0:
            # Emit 288B ADX header + first 1800B audio block right after keyframe 0
            if sfa_idx < len(sfa_payloads):
                stream_items.append(("A", sfa_idx, sfa_payloads[sfa_idx], 0, 2997))
                sfa_idx += 1
            if sfa_idx < len(sfa_payloads) - 1:
                stream_items.append(("A", sfa_idx, sfa_payloads[sfa_idx], 0, 2997))
                sfa_idx += 1
        else:
            if sfa_idx < len(sfa_payloads) - 1:
                ft_a = (sfa_idx - 1) * 100
                stream_items.append(("A", sfa_idx, sfa_payloads[sfa_idx], ft_a, 2997))
                sfa_idx += 1

    while sfa_idx < len(sfa_payloads) - 1:
        ft_a = max(0, (sfa_idx - 1) * 100)
        stream_items.append(("A", sfa_idx, sfa_payloads[sfa_idx], ft_a, 2997))
        sfa_idx += 1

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
        ("fmtver", 4), ("filename", 10), ("filesize", 4), ("datasize", 4),
        ("stmid", 4), ("chno", 2), ("minchk", 2), ("minbuf", 4), ("avbps", 4),
    ]
    vhdr_cols = [
        ("width", 4), ("height", 4), ("mat_width", 4), ("mat_height", 4),
        ("disp_width", 4), ("disp_height", 4), ("scrn_width", 4),
        ("mpeg_dcprec", 0), ("mpeg_codec", 0), ("alpha_type", 4),
        ("total_frames", 4), ("framerate_n", 4), ("framerate_d", 4),
        ("metadata_count", 4), ("metadata_size", 4), ("ixsize", 4),
        ("pre_padding", 4), ("max_picture_size", 4), ("color_space", 4), ("picture_type", 4),
    ]
    ahdr_cols = [
        ("audio_codec", 0), ("sampling_rate", 4), ("total_samples", 4),
        ("num_channels", 0), ("ixsize", 4),
    ]
    seek_cols = [("ofs_byte", 6), ("ofs_frmid", 5), ("num_skip", 3), ("resv", 3)]
    stem = Path(base_name).stem

    def assemble_headers(total_usm_sz: int, seek_rows: List[Dict], meta_chunk_sz: int) -> Tuple[bytes, int]:
        duration_sec = n_frames / float(fps)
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
                    "filename": f"{stem}.usm",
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
                    "filename": f"{stem}.ivf",
                    "filesize": sfv_total_bytes,
                    "datasize": 0,
                    "stmid": 0x40534656,
                    "chno": 0,
                    "minchk": 3,
                    "minbuf": max_sfv_pl,
                    "avbps": sfv_bps,
                },
                {
                    "fmtver": 0x01000300,
                    "filename": f"{stem}.adx",
                    "filesize": sfa_total_bytes,
                    "datasize": 0,
                    "stmid": 0x40534641,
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
                    "width": width,
                    "height": height,
                    "mat_width": width,
                    "mat_height": height,
                    "disp_width": width,
                    "disp_height": height,
                    "scrn_width": 0,
                    "mpeg_dcprec": 0,
                    "mpeg_codec": 9,
                    "alpha_type": 0,
                    "total_frames": n_frames,
                    "framerate_n": fr_n,
                    "framerate_d": fr_d,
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
                    "audio_codec": 2,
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

    placeholder_seek = [{"ofs_byte": 0, "ofs_frmid": ki, "num_skip": 0, "resv": 0} for ki in keyframe_indices]
    hdr_p1, meta_sz_1 = assemble_headers(0, placeholder_seek, 0)
    stream_start = len(hdr_p1)

    kf_set = set(keyframe_indices)
    seek_rows_exact: List[Dict] = []
    cursor = stream_start
    body = bytearray()
    for kind, idx_k, ch_bytes in stream_chunks_pre_end:
        if kind == "V" and idx_k in kf_set:
            seek_rows_exact.append({"ofs_byte": cursor, "ofs_frmid": idx_k, "num_skip": 0, "resv": 0})
        body.extend(ch_bytes)
        cursor += len(ch_bytes)

    body.extend(sfv_contents_end)
    body.extend(sfa_eof_chunk)
    body.extend(sfa_contents_end)
    total_sz = stream_start + len(body)

    hdr_p2, meta_sz_2 = assemble_headers(total_sz, seek_rows_exact, meta_sz_1)
    if len(hdr_p2) != stream_start or meta_sz_2 != meta_sz_1:
        raise RuntimeError("Header length drifted between Pass 1 & Pass 2 for WEPES_CI.usm")

    usm = hdr_p2 + bytes(body)
    assert len(usm) == total_sz
    return usm


def verify_usm_stream(
    usm_bytes: bytes,
    rel_path: str,
    expected_w: int,
    expected_h: int,
    expected_fps: int,
    expect_audio: bool = False,
    strict_black_below_y: Optional[int] = None,
    strict_black_bg_check: bool = False,
    pick_frame_indices: Optional[Sequence[int]] = None,
) -> Dict:
    """Independent CRI Sofdec2 `.usm` parser + strict FFmpeg decode (`-err_detect explode -xerror`)
    + rightmost-32-column & bottommost-32-row zero-green-edge verification + optional audio/UV checks.
    """
    pos = 0
    sfv_stream = bytearray()
    sfa_stream = bytearray()
    sfv_offsets: Dict[int, int] = {}
    sfv_idx = 0
    crid_rows = None
    vinfo = None
    ainfo = None
    seek_rows = None

    while pos + 32 <= len(usm_bytes):
        if pos % 32 != 0:
            raise ValueError(f"{rel_path}: unaligned CRI chunk at {pos}")
        stmid = usm_bytes[pos : pos + 4]
        csize, = struct.unpack_from(">I", usm_bytes, pos + 4)
        if (csize + 8) % 32 != 0:
            raise ValueError(f"{rel_path}: chunk size not 32-byte aligned at {pos}")
        doff, pad, chno, _, _, dtype, _, _ = struct.unpack_from(">HHBBBBII", usm_bytes, pos + 8)
        payload = usm_bytes[pos + 8 + doff : pos + 8 + csize - pad]
        pad_bytes = usm_bytes[pos + 8 + csize - pad : pos + 8 + csize]
        if any(pad_bytes):
            raise ValueError(f"{rel_path}: non-zero padding at {pos}")
        if stmid == b"@ALP":
            raise ValueError(f"{rel_path}: unexpected @ALP stream in opaque replacement")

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
        pos += 8 + csize

    if pos != len(usm_bytes):
        raise ValueError(f"{rel_path}: trailing bytes {pos}/{len(usm_bytes)}")
    if not crid_rows or not vinfo or not seek_rows:
        raise ValueError(f"{rel_path}: missing CRID/VIDEO_HDRINFO/VIDEO_SEEKINFO")
    if expect_audio and (not ainfo or len(sfa_stream) == 0):
        raise ValueError(f"{rel_path}: expected @SFA audio stream missing")
    if not expect_audio and (ainfo is not None or len(sfa_stream) > 0):
        raise ValueError(f"{rel_path}: unexpected @SFA audio stream in video-only LED")
    if crid_rows[0]["filesize"] != len(usm_bytes):
        raise ValueError(f"{rel_path}: CRID filesize mismatch")
    if sfv_idx != vinfo["total_frames"]:
        raise ValueError(f"{rel_path}: @SFV count {sfv_idx} != total_frames {vinfo['total_frames']}")
    if not (
        vinfo["width"] == vinfo["mat_width"] == vinfo["disp_width"] == expected_w
        and vinfo["height"] == vinfo["mat_height"] == vinfo["disp_height"] == expected_h
        and expected_w % 16 == 0
        and expected_h % 16 == 0
        and vinfo["scrn_width"] == 0
        and vinfo["mpeg_codec"] == 9
        and vinfo["alpha_type"] == 0
        and vinfo["framerate_n"] == expected_fps * 1000
        and vinfo["framerate_d"] == 1000
    ):
        raise ValueError(f"{rel_path}: VIDEO_HDRINFO mismatch: {vinfo}")

    for sr in seek_rows:
        if sfv_offsets.get(sr["ofs_frmid"]) != sr["ofs_byte"]:
            raise ValueError(f"{rel_path}: VIDEO_SEEKINFO offset mismatch for frame {sr['ofs_frmid']}")

    safe_tag = rel_path.replace("/", "_").replace(".", "_")
    ivf_path = TMP_DIR / f"v_{safe_tag}.ivf"
    ivf_path.write_bytes(bytes(sfv_stream))

    probe = subprocess.run(
        [str(FFPROBE_EXE), "-hide_banner", "-v", "error", "-show_streams", str(ivf_path)],
        capture_output=True,
        text=True,
        check=True,
    )
    for kv in (
        "codec_name=vp9",
        f"width={expected_w}",
        f"height={expected_h}",
        f"coded_width={expected_w}",
        f"coded_height={expected_h}",
        "pix_fmt=yuv420p",
    ):
        if kv not in probe.stdout:
            raise RuntimeError(f"{rel_path}: ffprobe missing {kv!r}:\n{probe.stdout}")

    dec = subprocess.run(
        [
            str(FFMPEG_EXE),
            "-hide_banner",
            "-err_detect",
            "explode",
            "-xerror",
            "-v",
            "error",
            "-i",
            str(ivf_path),
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ],
        capture_output=True,
        check=True,
    )
    ivf_path.unlink(missing_ok=True)
    if dec.stderr:
        raise RuntimeError(f"{rel_path}: FFmpeg strict decode stderr:\n{dec.stderr.decode('utf-8', 'replace')}")

    frame_bytes = expected_w * expected_h * 3
    if len(dec.stdout) != sfv_idx * frame_bytes:
        raise RuntimeError(f"{rel_path}: decoded RGB byte count {len(dec.stdout)} != {sfv_idx * frame_bytes}")

    all_rgb = np.frombuffer(dec.stdout, dtype=np.uint8).reshape((sfv_idx, expected_h, expected_w, 3))

    # Strict zero-green-edge verification on BOTH rightmost 32 cols AND bottommost 32 rows
    # (criVvp9 unwritten U=0,V=0 chroma gives RGB(0,166,0) -> G-max(R,B)=166; threshold >25 is >6x stricter!)
    right32 = all_rgb[:, :, expected_w - 32 :, :]
    bot32 = all_rgb[:, max(0, expected_h - 32) :, :, :]

    def _check_green_border(region: np.ndarray) -> Tuple[int, int]:
        r_ch = region[:, :, :, 0].astype(np.int16)
        g_ch = region[:, :, :, 1].astype(np.int16)
        b_ch = region[:, :, :, 2].astype(np.int16)
        g_ex = g_ch - np.maximum(r_ch, b_ch)
        return int(np.count_nonzero(g_ex > 25)), int(g_ex.max())

    green_r, max_g_r = _check_green_border(right32)
    green_b, max_g_b = _check_green_border(bot32)
    green_px = green_r + green_b
    max_g_excess = max(max_g_r, max_g_b)
    if green_px > 0:
        raise RuntimeError(
            f"{rel_path}: detected {green_px} green border pixels (right={green_r} max={max_g_r}, bot={green_b} max={max_g_b})!"
        )

    lower_max = 0
    if strict_black_below_y is not None:
        lower_region = all_rgb[:, strict_black_below_y:, :, :]
        lower_max = int(lower_region.max())
        lower_mean = float(lower_region.mean())
        if lower_max > 8 or lower_mean > 0.1:
            raise RuntimeError(
                f"{rel_path}: strict UV violation — below y={strict_black_below_y} max={lower_max} (>8) mean={lower_mean:.4f}!"
            )

    if strict_black_bg_check:
        # Top/bottom 8px margin of T_BG_LedUsm02 must stay pure black (<=8 VP9 tv-range rounding)
        margin_max = int(max(all_rgb[:, :8, :, :].max(), all_rgb[:, -8:, :, :].max()))
        if margin_max > 10:
            raise RuntimeError(f"{rel_path}: pure-black margin check failed (max={margin_max})")

    audio_samples_decoded = 0
    if expect_audio:
        adx_path = TMP_DIR / f"v_{safe_tag}.adx"
        wav_path = TMP_DIR / f"v_{safe_tag}.wav"
        adx_path.write_bytes(bytes(sfa_stream))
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
                str(adx_path),
                str(wav_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        adx_path.unlink(missing_ok=True)
        if dec_a.stderr.strip():
            raise RuntimeError(f"{rel_path}: FFmpeg ADX v4 decode stderr:\n{dec_a.stderr}")
        with wave.open(str(wav_path), "rb") as wf:
            a_ch, a_sr, a_nf = wf.getnchannels(), wf.getframerate(), wf.getnframes()
        wav_path.unlink(missing_ok=True)
        if a_ch != AUDIO_CHANNELS or a_sr != AUDIO_SR or a_nf < AUDIO_SAMPLES - 64:
            raise RuntimeError(f"{rel_path}: ADX decoded params unexpected: ch={a_ch} sr={a_sr} nf={a_nf}")
        audio_samples_decoded = a_nf

    picked_frames: List[Image.Image] = []
    if pick_frame_indices is not None:
        for fi in pick_frame_indices:
            clamped = min(sfv_idx - 1, max(0, int(fi)))
            picked_frames.append(Image.fromarray(all_rgb[clamped].copy(), mode="RGB"))

    return {
        "rel_path": rel_path,
        "usm_bytes": len(usm_bytes),
        "width": expected_w,
        "height": expected_h,
        "fps": expected_fps,
        "frames": sfv_idx,
        "keyframes": len(seek_rows),
        "green_edge_px": green_px,
        "max_g_excess": max_g_excess,
        "lower_band_max": lower_max,
        "audio_samples": audio_samples_decoded,
        "picked_frames": picked_frames,
    }


# ---------------------------------------------------------------------------
# PART 3: Shared v46 AAA Master Artwork Loaders, Cutout & Broadcast Typography
# ---------------------------------------------------------------------------
def load_broadcast_font(size: int, weight: str = "Bold Condensed") -> ImageFont.FreeTypeFont:
    """Load European sports broadcast condensed typography (`Bahnschrift` -> fallback `ARIALNB.TTF`)."""
    sz = max(8, int(size))
    bahn = FONT_DIR / "bahnschrift.ttf"
    if bahn.exists():
        font = ImageFont.truetype(str(bahn), sz)
        try:
            font.set_variation_by_name(weight)
            return font
        except Exception:
            try:
                font.set_variation_by_name("Bold")
                return font
            except Exception:
                return font
    for cand in [FONT_DIR / "ARIALNB.TTF", *default_font_candidates()]:
        if cand.is_file():
            return ImageFont.truetype(str(cand), sz)
    return ImageFont.load_default()


def _ease_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 3


def _ease_in_out_cubic(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 4.0 * t * t * t if t < 0.5 else 1.0 - ((-2.0 * t + 2.0) ** 3) / 2.0


def _ease_out_quint(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1.0 - (1.0 - t) ** 5


def _ramp(t: float, t0: float, t1: float) -> float:
    if t <= t0:
        return 0.0
    if t >= t1:
        return 1.0
    return (t - t0) / (t1 - t0)


_STARBALL_CREST_CACHE: Optional[Tuple[Image.Image, Image.Image]] = None


def get_starball_crest_cutout() -> Tuple[Image.Image, Image.Image]:
    """Extract a razor-clean antialiased RGBA cutout + solid mask from `art_03_emblem_crest_1x1.jpg`.

    Uses 4-connected exterior dark flood-fill so the dark midnight-blue glass inside the hexagonal
    shield remains 100% opaque while the pure-black surround becomes seamlessly transparent (zero black box!).
    Returns tightly cropped square (RGBA, L-mask) ready for crisp Lanczos scaling.
    """
    global _STARBALL_CREST_CACHE
    if _STARBALL_CREST_CACHE is not None:
        return _STARBALL_CREST_CACHE

    if not ART_CREST_PATH.exists():
        raise FileNotFoundError(f"Master crest artwork missing: {ART_CREST_PATH}")

    rgb = np.array(Image.open(ART_CREST_PATH).convert("RGB"), dtype=np.uint8)
    H, W = rgb.shape[:2]
    lum = rgb.max(axis=2)

    # Border-connected dark flood-fill (lum <= 18 catches JPEG surround without breaching chrome bezel)
    dark = lum <= 18
    visited = np.zeros((H, W), dtype=bool)
    q: deque = deque()
    for x in range(W):
        if dark[0, x] and not visited[0, x]:
            visited[0, x] = True
            q.append((0, x))
        if dark[H - 1, x] and not visited[H - 1, x]:
            visited[H - 1, x] = True
            q.append((H - 1, x))
    for y in range(H):
        if dark[y, 0] and not visited[y, 0]:
            visited[y, 0] = True
            q.append((y, 0))
        if dark[y, W - 1] and not visited[y, W - 1]:
            visited[y, W - 1] = True
            q.append((y, W - 1))

    while q:
        y, x = q.popleft()
        if y > 0 and dark[y - 1, x] and not visited[y - 1, x]:
            visited[y - 1, x] = True
            q.append((y - 1, x))
        if y + 1 < H and dark[y + 1, x] and not visited[y + 1, x]:
            visited[y + 1, x] = True
            q.append((y + 1, x))
        if x > 0 and dark[y, x - 1] and not visited[y, x - 1]:
            visited[y, x - 1] = True
            q.append((y, x - 1))
        if x + 1 < W and dark[y, x + 1] and not visited[y, x + 1]:
            visited[y, x + 1] = True
            q.append((y, x + 1))

    fg = ~visited
    fg_img = Image.fromarray((fg.astype(np.uint8) * 255), mode="L")
    fg_eroded = np.array(fg_img.filter(ImageFilter.MinFilter(5)), dtype=np.uint8) > 128
    fg_dilated = np.array(fg_img.filter(ImageFilter.MaxFilter(5)), dtype=np.uint8) > 128
    edge_band = fg_dilated & (~fg_eroded)

    alpha = np.zeros((H, W), dtype=np.float32)
    alpha[fg_eroded] = 255.0
    edge_a = np.clip((lum.astype(np.float32) - 6.0) / 28.0, 0.0, 1.0) * 255.0
    alpha[edge_band] = np.where(fg[edge_band], np.maximum(edge_a[edge_band], 40.0), edge_a[edge_band] * 0.5)
    a_im = Image.fromarray(np.clip(alpha, 0, 255).astype(np.uint8), mode="L").filter(ImageFilter.GaussianBlur(radius=0.8))
    a_final = np.array(a_im, dtype=np.uint8)
    a_final[fg_eroded] = 255
    a_final[~fg_dilated] = 0

    ys, xs = np.where(a_final > 4)
    y0, y1 = max(0, int(ys.min()) - 8), min(H, int(ys.max()) + 9)
    x0, x1 = max(0, int(xs.min()) - 8), min(W, int(xs.max()) + 9)
    cw, ch = x1 - x0, y1 - y0
    side = max(cw, ch)

    rgba_crop = Image.fromarray(np.dstack([rgb, a_final])[y0:y1, x0:x1], mode="RGBA")
    mask_crop = Image.fromarray(a_final[y0:y1, x0:x1], mode="L")

    sq_rgba = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    sq_mask = Image.new("L", (side, side), 0)
    ox, oy = (side - cw) // 2, (side - ch) // 2
    sq_rgba.paste(rgba_crop, (ox, oy))
    sq_mask.paste(mask_crop, (ox, oy))

    _STARBALL_CREST_CACHE = (sq_rgba, sq_mask)
    return _STARBALL_CREST_CACHE


def draw_broadcast_text_layer(
    width: int,
    height: int,
    text: str,
    font_size: int,
    tracking: float,
    cy: int,
    top_col: Tuple[int, int, int] = SILVER_WHITE,
    mid_col: Tuple[int, int, int] = SILVER_BRIGHT,
    bot_col: Tuple[int, int, int] = SILVER_MID,
    weight: str = "Bold Condensed",
    shadow: bool = True,
    pipe_col: Optional[Tuple[int, int, int]] = None,
) -> np.ndarray:
    """Render 2x supersampled centered tracked broadcast text with crisp chrome gradient -> float32 RGBA."""
    ss = 2
    W2, H2 = width * ss, height * ss
    font2 = load_broadcast_font(int(font_size * ss), weight)
    tr2 = tracking * ss
    dummy = ImageDraw.Draw(Image.new("L", (4, 4), 0))
    advs = [dummy.textlength(ch, font=font2) for ch in text]
    total_w = sum(advs) + tr2 * max(len(text) - 1, 0)
    x0 = (W2 - total_w) * 0.5
    bbox = dummy.textbbox((0, 0), "HAYO26", font=font2)
    th = bbox[3] - bbox[1]
    y0 = cy * ss - th * 0.5 - bbox[1]

    canvas = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    if shadow:
        sh = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        cx_cur = x0
        for ch, adv in zip(text, advs):
            sd.text((cx_cur, y0 + max(3, int(font_size * 0.12))), ch, font=font2, fill=(2, 6, 16, 225))
            cx_cur += adv + tr2
        sh = sh.filter(ImageFilter.GaussianBlur(radius=max(2.0, font_size * 0.14)))
        canvas = Image.alpha_composite(canvas, sh)

    mask_main = Image.new("L", (W2, H2), 0)
    mask_pipe = Image.new("L", (W2, H2), 0)
    md = ImageDraw.Draw(mask_main)
    pd = ImageDraw.Draw(mask_pipe)
    cx_cur = x0
    for ch, adv in zip(text, advs):
        if pipe_col is not None and ch == "|":
            pd.text((cx_cur, y0), ch, font=font2, fill=255)
        else:
            md.text((cx_cur, y0), ch, font=font2, fill=255)
        cx_cur += adv + tr2

    yy = np.arange(H2, dtype=np.float32)[:, None]
    y_top = y0 + bbox[1]
    t = np.clip((yy - y_top) / max(th, 1.0), 0.0, 1.0)
    stops = np.array([0.0, 0.48, 1.0], dtype=np.float32)
    r = np.broadcast_to(np.interp(t, stops, [top_col[0], mid_col[0], bot_col[0]]).astype(np.uint8), (H2, W2))
    g = np.broadcast_to(np.interp(t, stops, [top_col[1], mid_col[1], bot_col[1]]).astype(np.uint8), (H2, W2))
    b = np.broadcast_to(np.interp(t, stops, [top_col[2], mid_col[2], bot_col[2]]).astype(np.uint8), (H2, W2))
    grad = Image.fromarray(np.dstack([r, g, b, np.array(mask_main, dtype=np.uint8)]), mode="RGBA")
    canvas = Image.alpha_composite(canvas, grad)

    if pipe_col is not None:
        pm = np.array(mask_pipe, dtype=np.uint8)
        if np.any(pm):
            pr = np.full((H2, W2), pipe_col[0], dtype=np.uint8)
            pg = np.full((H2, W2), pipe_col[1], dtype=np.uint8)
            pb = np.full((H2, W2), pipe_col[2], dtype=np.uint8)
            canvas = Image.alpha_composite(canvas, Image.fromarray(np.dstack([pr, pg, pb, pm]), mode="RGBA"))

    return np.array(canvas.resize((width, height), Image.Resampling.LANCZOS), dtype=np.float32)


def add_cyan_light_sweep(
    frame: np.ndarray,
    xx: np.ndarray,
    yy: np.ndarray,
    phase: float,
    width: int,
    height: int,
    strength: float = 54.0,
    col: Tuple[int, int, int] = CYAN_ELECTRIC,
    core_col: Tuple[int, int, int] = SILVER_WHITE,
    tilt: float = 0.22,
    sigma_frac: float = 0.055,
) -> None:
    """Overlay a sharp periodic diagonal UCL broadcast cyan + ice-white specular light sweep."""
    xn = xx / max(width, 1)
    yn = yy / max(height, 1)
    u = (xn - tilt * (yn - 0.5) - phase) % 1.0
    dist = np.minimum(u, 1.0 - u)
    halo = np.exp(-((dist / sigma_frac) ** 2)).astype(np.float32)
    core = np.exp(-((dist / (sigma_frac * 0.28)) ** 2)).astype(np.float32) * 0.55
    frame[:, :, 0] += halo * (col[0] / 255.0 * strength) + core * (core_col[0] / 255.0 * strength)
    frame[:, :, 1] += halo * (col[1] / 255.0 * strength) + core * (core_col[1] / 255.0 * strength)
    frame[:, :, 2] += halo * (col[2] / 255.0 * strength) + core * (core_col[2] / 255.0 * strength)


def build_ucl_led_marquee_tile(
    tile_w: int,
    band_h: int,
    segments: Sequence[Tuple[str, Tuple[int, int, int]]],
    bg_dark: Tuple[int, int, int] = NAVY_VOID,
    bg_mid: Tuple[int, int, int] = NAVY_CARBON,
    facet_col: Tuple[int, int, int] = COBALT_MAIN,
    rail_col: Optional[Tuple[int, int, int]] = CYAN_ELECTRIC,
    pip_col: Tuple[int, int, int] = CYAN_ELECTRIC,
    include_crest: bool = True,
    font_scale: float = 0.52,
    pure_black_bg: bool = False,
    add_facets: bool = True,
) -> np.ndarray:
    """Build a crisp 2x-supersampled horizontal seamless UCL / EA FC 25 stadium LED tile `(band_h, tile_w, 3)` float32."""
    ss = 2
    W2, H2 = tile_w * ss, band_h * ss

    if pure_black_bg:
        tile = Image.new("RGBA", (W2, H2), (0, 0, 0, 255))
    else:
        # Midnight Pitch Navy -> Broadcast Carbon Blue smooth stadium LED backdrop + subtle LED scan pitch
        yy, xx = np.mgrid[0:H2, 0:W2].astype(np.float32)
        yn = yy / max(H2 - 1, 1)
        mid_lift = np.exp(-((yn - 0.50) / 0.42) ** 2)
        # Subtle micro-LED horizontal matrix cadence (clean, zero banding)
        scan = np.sin(yy * (math.pi * 0.5)) * 1.2
        arr = np.zeros((H2, W2, 4), dtype=np.float32)
        for ch_i in range(3):
            arr[:, :, ch_i] = np.clip(
                bg_dark[ch_i] * (1.0 - mid_lift * 0.78) + bg_mid[ch_i] * (mid_lift * 0.78) + scan,
                0,
                255,
            )
        arr[:, :, 3] = 255.0
        tile = Image.fromarray(arr.astype(np.uint8), mode="RGBA")

        # Sharp angled UCL broadcast cobalt prism facets (crisp diagonal geometry, ZERO flames!)
        if add_facets:
            facet_ov = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
            fd = ImageDraw.Draw(facet_ov)
            n_rep = max(4, tile_w // 128)
            step = W2 / float(n_rep)
            slant = H2 * 0.46
            for i in range(-1, n_rep + 1):
                bx = i * step
                # Primary angled broadcast slab
                bw1 = step * 0.22
                poly1 = [(bx, H2), (bx + slant, 0), (bx + slant + bw1, 0), (bx + bw1, H2)]
                fd.polygon(poly1, fill=(*facet_col, 42))
                # Secondary thin electric-cyan highlight slash alongside slab
                bw2 = max(3.0, step * 0.025)
                off2 = bw1 + step * 0.045
                poly2 = [(bx + off2, H2), (bx + slant + off2, 0), (bx + slant + off2 + bw2, 0), (bx + off2 + bw2, H2)]
                fd.polygon(poly2, fill=(*CYAN_ELECTRIC, 58))
            tile = Image.alpha_composite(tile, facet_ov)

    # Razor-sharp top & bottom electric-cyan broadcast LED rails
    if rail_col is not None and not pure_black_bg:
        rail_ov = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
        rd = ImageDraw.Draw(rail_ov)
        rh = max(2, int(round(H2 * 0.055)))
        rd.rectangle([0, 0, W2, rh], fill=(*rail_col, 248))
        rd.rectangle([0, H2 - rh, W2, H2], fill=(*rail_col, 248))
        # Crisp ice-white inner specular hairline
        hl_h = max(1, rh // 3)
        rd.rectangle([0, rh, W2, rh + hl_h], fill=(*CYAN_ICE, 130))
        rd.rectangle([0, H2 - rh - hl_h, W2, H2 - rh], fill=(*CYAN_ICE, 130))
        tile = Image.alpha_composite(tile, rail_ov)

    fg_ov = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(fg_ov)

    fsize = max(16, int(round(H2 * font_scale)))
    font = load_broadcast_font(fsize, "Bold Condensed")
    tr = max(1.0, fsize * 0.065)

    crest_rgba, _ = get_starball_crest_cutout()
    crest_sz = int(round(H2 * 0.74)) if include_crest else 0
    crest_scaled = crest_rgba.resize((crest_sz, crest_sz), Image.Resampling.LANCZOS) if include_crest else None

    def measure_text(s: str) -> float:
        advs = [d.textlength(ch, font=font) for ch in s]
        return sum(advs) + tr * max(len(s) - 1, 0)

    seg_widths = [measure_text(s) for s, _ in segments]
    total_content_w = sum(seg_widths) + (crest_sz if include_crest else 0)
    max_allowed = W2 * 0.78
    if total_content_w > max_allowed and total_content_w > 1.0:
        shrink = max_allowed / total_content_w
        fsize = max(12, int(round(fsize * shrink)))
        font = load_broadcast_font(fsize, "Bold Condensed")
        tr = max(0.7, fsize * 0.055)
        seg_widths = [measure_text(s) for s, _ in segments]
        total_content_w = sum(seg_widths) + (crest_sz if include_crest else 0)

    n_items = len(segments) + (1 if include_crest else 0)
    gap = (W2 - total_content_w) / max(n_items, 1)
    bbox = d.textbbox((0, 0), "HAYO26", font=font)
    th = bbox[3] - bbox[1]
    ty = (H2 - th) * 0.5 - bbox[1]

    cur_x = gap * 0.5
    if include_crest and crest_scaled is not None:
        cy_cr = (H2 - crest_sz) // 2
        cx_cr = int(round(cur_x))
        # Subtle cyan backlight glow behind crest on opaque boards
        if not pure_black_bg:
            glow_ov = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
            gd = ImageDraw.Draw(glow_ov)
            gr = int(crest_sz * 0.56)
            gx_c = cx_cr + crest_sz // 2
            gy_c = H2 // 2
            gd.ellipse([gx_c - gr, gy_c - gr, gx_c + gr, gy_c + gr], fill=(*CYAN_ELECTRIC, 48))
            glow_ov = glow_ov.filter(ImageFilter.GaussianBlur(radius=max(3.0, crest_sz * 0.14)))
            tile = Image.alpha_composite(tile, glow_ov)
        tile.alpha_composite(crest_scaled, (cx_cr, cy_cr))
        cur_x += crest_sz + gap

    for idx_s, ((txt, col), sw) in enumerate(zip(segments, seg_widths)):
        if idx_s > 0 or include_crest:
            dx_pip = cur_x - gap * 0.5
            pr = max(3.5, H2 * 0.072)
            # Crisp electric-cyan geometric diamond separator ◆
            d.polygon(
                [(dx_pip, H2 * 0.5 - pr), (dx_pip + pr, H2 * 0.5), (dx_pip, H2 * 0.5 + pr), (dx_pip - pr, H2 * 0.5)],
                fill=(*pip_col, 245),
            )

        if not pure_black_bg:
            cx_s = cur_x
            for ch in txt:
                d.text((cx_s + 2, ty + 3), ch, font=font, fill=(2, 6, 16, 205))
                cx_s += d.textlength(ch, font=font) + tr

        cx_t = cur_x
        for ch in txt:
            d.text((cx_t, ty), ch, font=font, fill=(*col, 255))
            cx_t += d.textlength(ch, font=font) + tr
        cur_x += sw + gap

    tile = Image.alpha_composite(tile, fg_ov)
    out_rgb = tile.convert("RGB").resize((tile_w, band_h), Image.Resampling.LANCZOS)
    return np.array(out_rgb, dtype=np.float32)


# ---------------------------------------------------------------------------
# PART 4A: WEPES_CI.usm — AAA UCL / EA FC 25 Broadcast Boot Intro (848x480@30fps)
# ---------------------------------------------------------------------------
def synthesize_broadcast_audio_adx(out_adx_path: Path) -> Dict:
    """Synthesize a sleek 4.20s 48kHz stereo UCL / EA FC broadcast intro sting -> CRI ADX v4."""
    t = np.arange(AUDIO_SAMPLES, dtype=np.float64) / AUDIO_SR

    # 1. Deep midnight stadium sub-bass swell (E1=41.20Hz, B1=61.74Hz, E2=82.41Hz)
    pad_env = (
        np.clip((t - 0.03) / 0.85, 0.0, 1.0) ** 1.5
        * np.exp(-np.maximum(0.0, t - 1.75) / 1.15)
    )
    sub_l = (
        0.22 * np.sin(2 * np.pi * 82.407 * t)
        + 0.14 * np.sin(2 * np.pi * 123.471 * t + 0.2)
        + 0.08 * np.sin(2 * np.pi * 164.814 * t + 0.5)
    ) * pad_env
    sub_r = (
        0.22 * np.sin(2 * np.pi * 82.407 * t + 0.06)
        + 0.14 * np.sin(2 * np.pi * 123.580 * t + 0.4)
        + 0.08 * np.sin(2 * np.pi * 164.720 * t + 0.7)
    ) * pad_env

    # 2. Modern broadcast crystalline fifths/ninths pad (B3, E4, F#4, B4)
    chord_env = (
        np.clip((t - 0.38) / 0.90, 0.0, 1.0) ** 1.35
        * np.exp(-np.maximum(0.0, t - 1.95) / 1.05)
    )
    chord_l = (
        0.072 * np.sin(2 * np.pi * 246.94 * t)
        + 0.062 * np.sin(2 * np.pi * 329.63 * t + 0.3)
        + 0.052 * np.sin(2 * np.pi * 369.99 * t + 0.8)
        + 0.048 * np.sin(2 * np.pi * 493.88 * t + 1.3)
    ) * chord_env
    chord_r = (
        0.072 * np.sin(2 * np.pi * 247.30 * t + 0.4)
        + 0.062 * np.sin(2 * np.pi * 329.20 * t + 0.9)
        + 0.052 * np.sin(2 * np.pi * 370.45 * t + 1.2)
        + 0.048 * np.sin(2 * np.pi * 493.25 * t + 1.8)
    ) * chord_env

    # 3. Crisp titanium/cyan horizontal lens-sweep shimmer synced to t=1.22s
    t_sw = np.maximum(0.0, t - 1.20)
    sw_gate = (t >= 1.20).astype(np.float64)
    sw_env = sw_gate * np.clip(t_sw / 0.025, 0.0, 1.0) * np.exp(-t_sw / 0.68)
    chime_l = (
        0.088 * np.sin(2 * np.pi * 987.77 * t_sw)
        + 0.055 * np.sin(2 * np.pi * 1318.51 * t_sw + 0.25)
        + 0.032 * np.sin(2 * np.pi * 1975.53 * t_sw) * np.exp(-t_sw / 0.28)
    ) * sw_env
    chime_r = (
        0.084 * np.sin(2 * np.pi * 989.10 * t_sw + 0.45)
        + 0.058 * np.sin(2 * np.pi * 1317.10 * t_sw + 0.85)
        + 0.030 * np.sin(2 * np.pi * 1977.80 * t_sw + 0.40) * np.exp(-t_sw / 0.28)
    ) * sw_env

    # 4. Controlled broadcast bass lock-in hit at crest emergence (t=0.42s)
    t_hit = np.maximum(0.0, t - 0.42)
    hit_gate = (t >= 0.42).astype(np.float64)
    hit_freq = 98.0 * np.exp(-t_hit * 3.8) + 48.0
    hit_phase = np.cumsum(2 * np.pi * hit_freq / AUDIO_SR)
    hit_env = hit_gate * np.clip(t_hit / 0.018, 0.0, 1.0) * np.exp(-t_hit / 0.36)
    hit_sig = 0.16 * np.sin(hit_phase) * hit_env

    left = sub_l + chord_l + chime_l + hit_sig
    right = sub_r + chord_r + chime_r + hit_sig

    fade_in = 0.5 * (1.0 - np.cos(np.pi * np.clip(t / 0.06, 0.0, 1.0)))
    fade_out = np.where(
        t < 3.40,
        1.0,
        np.where(t < 4.05, 0.5 * (1.0 + np.cos(np.pi * (t - 3.40) / 0.65)), 0.0),
    )
    master = fade_in * fade_out
    left *= master
    right *= master

    peak = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-6)
    gain = 0.47 / peak
    pcm_l = np.clip(np.round(left * gain * 32767.0), -32768, 32767).astype("<i2")
    pcm_r = np.clip(np.round(right * gain * 32767.0), -32768, 32767).astype("<i2")

    wav_path = TMP_DIR / "hayo_v46_intro_audio.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(AUDIO_CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(AUDIO_SR)
        wf.writeframes(np.column_stack([pcm_l, pcm_r]).tobytes())

    v3_adx_path = TMP_DIR / "hayo_v46_intro_v3.adx"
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
    wav_path.unlink(missing_ok=True)

    v3_data = v3_adx_path.read_bytes()
    v3_adx_path.unlink(missing_ok=True)
    magic, coff, etype, bsize, sbits, nch, srate, tsamp, hpf, ver, flags = struct.unpack_from(
        ">HHBBBBIIHBB", v3_data, 0
    )
    if magic != 0x8000 or nch != AUDIO_CHANNELS or srate != AUDIO_SR:
        raise RuntimeError(f"Unexpected ADX v3 header from ffmpeg: magic={magic:#x} nch={nch} srate={srate}")
    v3_hdr_len = coff + 4
    payload_and_eof = v3_data[v3_hdr_len:]

    # Exact 288-byte CRI ADX v4 header matching Konami WEPES_CI.usm
    v4_hdr = bytearray(288)
    v4_hdr[0:2] = b"\x80\x00"
    struct.pack_into(">H", v4_hdr, 2, 284)
    v4_hdr[4:18] = v3_data[4:18]
    v4_hdr[18] = 4
    v4_hdr[19] = 0
    v4_hdr[282:288] = b"(c)CRI"

    v4_bytes = bytes(v4_hdr) + payload_and_eof
    out_adx_path.write_bytes(v4_bytes)
    return {
        "adx_bytes": v4_bytes,
        "header_size": 288,
        "total_samples": tsamp,
        "sampling_rate": srate,
        "num_channels": nch,
    }


def generate_wepes_ci_usm() -> Dict:
    """Build AAA UCL / EA FC 25 Broadcast Boot Intro `Qualities/Middle/intro/WEPES_CI.usm`."""
    t0 = time.perf_counter()
    if not ART_HERO_PATH.exists():
        raise FileNotFoundError(f"Master stadium background missing: {ART_HERO_PATH}")

    hero_master = Image.open(ART_HERO_PATH).convert("RGB")
    hw, hh = hero_master.size  # 1344x756 (exact 16:9)

    W, H, FPS, NF = INTRO_W, INTRO_H, INTRO_FPS, INTRO_FRAMES
    cx, cy = W * 0.5, H * 0.5
    crest_cy = 166.0

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    xn = (xx - cx) / (W * 0.5)
    yn = (yy - cy) / (H * 0.5)

    # Smooth broadcast vignette & center readability cradle (deepens edges to #040A18, eliminates any green turf on borders!)
    rad_edge = np.hypot(xn * 0.92, yn * 0.98)
    edge_vig = np.clip(1.0 - 0.62 * (rad_edge ** 2.1), 0.14, 1.0).astype(np.float32)
    # Extra border darkening in outer 36px rim so stadium turf edges melt smoothly into Midnight Pitch Navy
    border_fade_x = np.clip((W - 1 - xx) / 48.0, 0.0, 1.0) * np.clip(xx / 48.0, 0.0, 1.0)
    border_fade_y = np.clip((H - 1 - yy) / 40.0, 0.0, 1.0) * np.clip(yy / 40.0, 0.0, 1.0)
    border_env = (0.35 + 0.65 * np.minimum(border_fade_x, border_fade_y)).astype(np.float32)
    # Gentle central readability cradle behind crest & typography
    center_cradle = (1.0 - 0.42 * np.exp(-((xn / 0.62) ** 2 + ((yn - 0.14) / 0.68) ** 2))).astype(np.float32)
    bg_weight = (edge_vig * border_env * center_cradle)[:, :, None]

    # Cool electric-cyan rim backlight behind the 3D starball crest
    halo_tight = np.exp(-(((xx - cx) / 118.0) ** 2 + ((yy - crest_cy) / 118.0) ** 2)).astype(np.float32)
    halo_wide = np.exp(-(((xx - cx) / 285.0) ** 2 + ((yy - crest_cy) / 175.0) ** 2)).astype(np.float32)

    # Pre-rendered crisp starball crest & supersampled condensed broadcast typography
    crest_hi, crest_mask_hi = get_starball_crest_cutout()
    crest_base_sz = 204
    crest_locked_rgba = np.array(crest_hi.resize((crest_base_sz, crest_base_sz), Image.Resampling.LANCZOS), dtype=np.float32)
    crest_locked_mask = np.array(crest_mask_hi.resize((crest_base_sz, crest_base_sz), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0

    title_arr = draw_broadcast_text_layer(
        W, H, "HAYO FOOTBALL", font_size=56, tracking=7.5, cy=306,
        top_col=SILVER_WHITE, mid_col=SILVER_BRIGHT, bot_col=SILVER_MID,
        weight="Bold Condensed", shadow=True,
    )
    meta_arr = draw_broadcast_text_layer(
        W, H, "SEASON 26  |  MATCHDAY EDITION  |  @Hayoyoyoj",
        font_size=18, tracking=2.4, cy=376,
        top_col=SILVER_BRIGHT, mid_col=SILVER_MID, bot_col=SILVER_MUTED,
        weight="SemiBold Condensed", shadow=True, pipe_col=CYAN_ELECTRIC,
    )

    # Ultra-subtle deterministic micro-dither to prevent dark navy 8-bit YUV banding
    rng = np.random.default_rng(2026046)
    dither = rng.uniform(-0.65, 0.65, size=(H, W, 3)).astype(np.float32)
    navy_canvas = np.array(NAVY_VOID, dtype=np.float32)[None, None, :]

    def composite_rgba(dst: np.ndarray, src: np.ndarray, alpha_scale: float, dy: int = 0) -> None:
        if alpha_scale <= 1e-4:
            return
        if dy == 0:
            a = (src[:, :, 3:4] / 255.0) * alpha_scale
            dst[:] = dst * (1.0 - a) + src[:, :, :3] * a
        elif dy > 0:
            sl = src[: H - dy]
            a = (sl[:, :, 3:4] / 255.0) * alpha_scale
            dst[dy:] = dst[dy:] * (1.0 - a) + sl[:, :, :3] * a
        else:
            s = -dy
            sl = src[s:]
            a = (sl[:, :, 3:4] / 255.0) * alpha_scale
            dst[: H - s] = dst[: H - s] * (1.0 - a) + sl[:, :, :3] * a

    # Pre-grade a reusable cool stadium-broadcast master crop helper (smooth Ken Burns zoom)
    def render_ken_burns_bg(progress: float) -> np.ndarray:
        # Smooth slow zoom from 1.00x -> 1.075x drifting gently toward the stadium floodlights
        zoom = 1.0 + 0.075 * _ease_in_out_cubic(progress)
        crop_w = hw / zoom
        crop_h = hh / zoom
        # Keep hero player silhouette subtly visible on right while framing center broadcast sky
        cx_src = hw * (0.50 + 0.015 * progress)
        cy_src = hh * (0.48 - 0.012 * progress)
        x0 = max(0.0, min(hw - crop_w, cx_src - crop_w * 0.5))
        y0 = max(0.0, min(hh - crop_h, cy_src - crop_h * 0.5))
        crop = hero_master.crop((x0, y0, x0 + crop_w, y0 + crop_h)).resize((W, H), Image.Resampling.LANCZOS)
        arr = np.array(crop, dtype=np.float32)
        # Cool UCL Midnight Broadcast grade: tame lower-pitch green cast & enrich stadium cobalt-cyan floodlights
        r_c = arr[:, :, 0] * 0.78
        g_c = arr[:, :, 1] * 0.80
        b_c = np.minimum(255.0, arr[:, :, 2] * 1.04 + 6.0)
        # Ensure green channel never dominates blue in cool midnight shadows (prevents any green tint on edges!)
        g_c = np.minimum(g_c, b_c * 0.96 + 4.0)
        graded = np.dstack([r_c, g_c, b_c])
        # Blend with Midnight Pitch Navy #040A18 via broadcast vignette & center cradle
        return navy_canvas * (1.0 - bg_weight * 0.72) + graded * (bg_weight * 0.72)

    def frame_gen(fi: int) -> np.ndarray:
        t = fi / float(FPS)  # 0.00 .. 4.17s
        p_all = fi / float(NF - 1)

        # Fade-in from pure #040A18 (0.00..0.55s) and clean fade back to pure #040A18 (3.45..4.05s)
        bg_in = _ease_out_cubic(_ramp(t, 0.00, 0.55))
        out_env = 1.0 - _ease_in_out_cubic(_ramp(t, 3.45, 4.06))
        if out_env <= 1e-4:
            # Final frames strictly clean #040A18 Midnight Pitch Navy
            out = np.empty((H, W, 3), dtype=np.uint8)
            out[:, :, 0] = NAVY_VOID[0]
            out[:, :, 1] = NAVY_VOID[1]
            out[:, :, 2] = NAVY_VOID[2]
            return out

        # 1. Night stadium photography with Ken Burns push-in
        bg = render_ken_burns_bg(p_all)
        frame = navy_canvas + (bg - navy_canvas) * (bg_in * out_env)

        # Subtle cool electric-cyan atmospheric broadcast horizon wash
        breath = 0.90 + 0.10 * math.sin(2.0 * math.pi * t * 0.5)
        atmo_s = _ease_out_cubic(_ramp(t, 0.25, 1.15)) * out_env * breath
        frame[:, :, 0] += halo_wide * (4.0 * atmo_s)
        frame[:, :, 1] += halo_wide * (34.0 * atmo_s)
        frame[:, :, 2] += halo_wide * (64.0 * atmo_s)

        # 2. Centerpiece 3D Titanium-Chrome Starball Crest (0.35..1.25s scale settle 1.12 -> 1.00)
        cr_p = _ease_out_quint(_ramp(t, 0.35, 1.25))
        cr_a = _ease_out_cubic(_ramp(t, 0.35, 0.92)) * out_env
        if cr_a > 1e-3:
            # Cyan rim bloom pulsing cleanly behind the titanium hexagon
            rim_boost = (0.70 + 0.55 * math.exp(-((t - 1.32) / 0.32) ** 2)) * cr_a
            frame[:, :, 0] += halo_tight * (8.0 * rim_boost)
            frame[:, :, 1] += halo_tight * (68.0 * rim_boost)
            frame[:, :, 2] += halo_tight * (98.0 * rim_boost)

            scale = 1.12 - 0.12 * cr_p
            cur_sz = max(32, int(round(crest_base_sz * scale)))
            if cur_sz == crest_base_sz:
                c_rgba = crest_locked_rgba.copy()
                c_mask = crest_locked_mask
            else:
                c_rgba = np.array(crest_hi.resize((cur_sz, cur_sz), Image.Resampling.LANCZOS), dtype=np.float32)
                c_mask = np.array(crest_mask_hi.resize((cur_sz, cur_sz), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0

            # Diagonal titanium/cyan specular highlight gliding across the 3D chrome starball facets
            sw1 = _ramp(t, 1.05, 1.82)
            sw2 = _ramp(t, 2.55, 3.25)
            if (0.0 < sw1 < 1.0) or (0.0 < sw2 < 1.0):
                ch_h, ch_w = c_rgba.shape[:2]
                cy_g, cx_g = np.mgrid[0:ch_h, 0:ch_w].astype(np.float32)
                u_diag = 0.68 * (cx_g / ch_w) + 0.32 * (cy_g / ch_h)
                sheen = np.zeros((ch_h, ch_w), dtype=np.float32)
                if 0.0 < sw1 < 1.0:
                    pos1 = -0.25 + 1.50 * _ease_in_out_cubic(sw1)
                    sheen += (np.exp(-((u_diag - pos1) / 0.075) ** 2) + np.exp(-((u_diag - pos1) / 0.024) ** 2) * 0.60) * 1.05
                if 0.0 < sw2 < 1.0:
                    pos2 = -0.25 + 1.50 * _ease_in_out_cubic(sw2)
                    sheen += np.exp(-((u_diag - pos2) / 0.095) ** 2) * 0.45
                sheen *= c_mask
                c_rgba[:, :, 0] = np.clip(c_rgba[:, :, 0] + sheen * 85.0, 0, 255)
                c_rgba[:, :, 1] = np.clip(c_rgba[:, :, 1] + sheen * 168.0, 0, 255)
                c_rgba[:, :, 2] = np.clip(c_rgba[:, :, 2] + sheen * 215.0, 0, 255)

            px0 = int(round(cx - cur_sz * 0.5))
            py0 = int(round(crest_cy - cur_sz * 0.5))
            px1, py1 = px0 + cur_sz, py0 + cur_sz
            sx0, sy0 = max(0, -px0), max(0, -py0)
            dx0, dy0 = max(0, px0), max(0, py0)
            dx1, dy1 = min(W, px1), min(H, py1)
            sx1, sy1 = sx0 + (dx1 - dx0), sy0 + (dy1 - dy0)
            if dx0 < dx1 and dy0 < dy1:
                patch = c_rgba[sy0:sy1, sx0:sx1]
                pa = (patch[:, :, 3:4] / 255.0) * cr_a
                frame[dy0:dy1, dx0:dx1] = frame[dy0:dy1, dx0:dx1] * (1.0 - pa) + patch[:, :, :3] * pa

        # 3. Crisp Electric-Cyan (#00D4FF) Horizontal Anamorphic Lens Sweep across crest (1.05..1.85s)
        lens_p = _ramp(t, 1.02, 1.88)
        if 0.0 < lens_p < 1.0:
            lens_env = math.sin(math.pi * lens_p) ** 1.35 * out_env
            sweep_x = W * (0.12 + 0.76 * _ease_in_out_cubic(lens_p))
            # Razor horizontal optical streak + soft cyan anamorphic halo
            fy_core = np.exp(-(((yy - crest_cy) / 2.2) ** 2))
            fy_glow = np.exp(-(((yy - crest_cy) / 14.0) ** 2))
            fx_core = np.exp(-(((xx - sweep_x) / 175.0) ** 2))
            fx_glow = np.exp(-(((xx - sweep_x) / 260.0) ** 2))
            # Taper cleanly before left/right edges
            x_safe = np.clip(1.0 - np.maximum(0.0, (np.abs(xn) - 0.80) / 0.14), 0.0, 1.0)
            core_fl = (fy_core * fx_core * x_safe * lens_env).astype(np.float32)
            glow_fl = (fy_glow * fx_glow * x_safe * lens_env).astype(np.float32)
            frame[:, :, 0] += core_fl * 195.0 + glow_fl * 16.0
            frame[:, :, 1] += core_fl * 242.0 + glow_fl * 128.0
            frame[:, :, 2] += core_fl * 255.0 + glow_fl * 168.0

        # 4. Condensed Bold Broadcast Wordmark "HAYO FOOTBALL" (1.12..1.72s)
        ti_p = _ease_out_quint(_ramp(t, 1.12, 1.72))
        ti_a = _ease_out_cubic(_ramp(t, 1.12, 1.55)) * out_env
        if ti_a > 1e-3:
            dy_t = int(round((1.0 - ti_p) * 10.0))
            composite_rgba(frame, title_arr, alpha_scale=ti_a, dy=dy_t)
            # Crisp cyan specular glint sweeping across wordmark glyphs (1.65..2.45s)
            gl_p = _ramp(t, 1.65, 2.45)
            if 0.0 < gl_p < 1.0:
                tmask = (title_arr[:, :, 3] / 255.0) * ti_a
                gx = -0.10 + 1.20 * _ease_in_out_cubic(gl_p)
                band = np.exp(-(((xx / float(W) - gx) / 0.045) ** 2)) * tmask
                frame[:, :, 0] += band * 55.0
                frame[:, :, 1] += band * 135.0
                frame[:, :, 2] += band * 175.0

        # 5. Crisp Electric-Cyan (#00D4FF) Broadcast Accent Rule (y=344, 1.42..1.98s)
        ru_p = _ease_out_cubic(_ramp(t, 1.42, 1.98))
        ru_a = ru_p * out_env
        if ru_a > 1e-3:
            ry = 344
            half_w = int(round(224.0 * ru_p))
            if half_w > 4:
                xs_r = np.arange(int(cx) - half_w, int(cx) + half_w)
                x_norm = np.abs(xs_r - cx) / max(half_w, 1)
                taper = (1.0 - 0.85 * (x_norm ** 2.2)).astype(np.float32)[:, None] * ru_a
                # 2px electric-cyan rule + subtle 1px ice-white center core
                col_cyan = np.array(CYAN_ELECTRIC, dtype=np.float32)[None, :]
                frame[ry : ry + 2, xs_r] = frame[ry : ry + 2, xs_r] * (1.0 - taper * 0.95) + col_cyan * (taper * 0.95)
                core_t = np.exp(-((x_norm / 0.35) ** 2)).astype(np.float32)[:, None] * ru_a * 0.70
                frame[ry, xs_r] = np.minimum(255.0, frame[ry, xs_r] + np.array([150.0, 235.0, 255.0], dtype=np.float32) * core_t)

        # 6. Broadcast Subtitle "SEASON 26  |  MATCHDAY EDITION  |  @Hayoyoyoj" (1.68..2.22s)
        me_p = _ease_out_cubic(_ramp(t, 1.68, 2.22))
        me_a = me_p * out_env
        if me_a > 1e-3:
            composite_rgba(frame, meta_arr, alpha_scale=me_a, dy=int(round((1.0 - me_p) * 6.0)))

        # Subtle micro-dither (fades to 0 at end so last frames stay pure #040A18)
        frame += dither * out_env
        return np.clip(frame, 0.0, 255.0).astype(np.uint8)

    adx_path = TMP_DIR / "WEPES_CI_v46.adx"
    adx_info = synthesize_broadcast_audio_adx(adx_path)
    adx_path.unlink(missing_ok=True)

    ivf_path = TMP_DIR / "enc_WEPES_CI_v46.ivf"
    ivf_bytes = encode_frames_to_vp9_ivf(
        width=W, height=H, fps=FPS, n_frames=NF,
        frame_gen=frame_gen, out_ivf=ivf_path,
        crf=17, bitrate_k=2400, keyint=INTRO_KEYINT, cpu_used=2,
    )
    ivf_path.unlink(missing_ok=True)

    usm_bytes = mux_intro_usm_with_audio(ivf_bytes, adx_info, width=W, height=H, fps=FPS, base_name="WEPES_CI.usm")
    return {
        "rel": WEPES_CI_REL,
        "w": W,
        "h": H,
        "fps": FPS,
        "nf": NF,
        "expect_audio": True,
        "strict_y": None,
        "strict_black_bg": False,
        "usm_bytes": usm_bytes,
        "elapsed": time.perf_counter() - t0,
    }


# ---------------------------------------------------------------------------
# PART 4B: Renderers for All 20 UCL / EA FC 25 Stadium Perimeter LED Ribbons
# ---------------------------------------------------------------------------
def make_renderer_bill_myclub_high() -> Tuple[int, int, int, int, Callable[[int], np.ndarray]]:
    """1. bg/DemoObj/usm_bill_myclub_high.usm — 2048x192 dual-strip UCL pitch perimeter LED."""
    W, H, FPS, NF = 2048, 192, 30, 150
    half_h = 96
    tile_top = build_ucl_led_marquee_tile(
        tile_w=1024,
        band_h=half_h,
        segments=[("HAYO FOOTBALL", SILVER_WHITE), ("SEASON 26", CYAN_ELECTRIC), ("@Hayoyoyoj", SILVER_MID)],
        bg_dark=NAVY_VOID,
        bg_mid=NAVY_CARBON,
        facet_col=COBALT_MAIN,
        rail_col=CYAN_ELECTRIC,
        include_crest=True,
        font_scale=0.50,
    )
    tile_bot = build_ucl_led_marquee_tile(
        tile_w=1024,
        band_h=half_h,
        segments=[("MATCHDAY EDITION", CYAN_ELECTRIC), ("HAYO FOOTBALL", SILVER_WHITE), ("SEASON 26", SILVER_BRIGHT), ("@Hayoyoyoj", CYAN_ICE)],
        bg_dark=NAVY_VOID,
        bg_mid=COBALT_DARK,
        facet_col=COBALT_BRIGHT,
        rail_col=CYAN_GLOW,
        include_crest=True,
        font_scale=0.48,
    )
    strip_top = np.concatenate([tile_top, tile_top], axis=1)
    strip_bot = np.concatenate([tile_bot, tile_bot], axis=1)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    def gen(fi: int) -> np.ndarray:
        p = fi / float(NF)
        shift_top = int(round(p * 1024)) % 1024
        shift_bot = int(round(p * 1024 + 512)) % 1024
        frame = np.empty((H, W, 3), dtype=np.float32)
        frame[:half_h] = np.roll(strip_top, -shift_top, axis=1)
        frame[half_h:] = np.roll(strip_bot, -shift_bot, axis=1)
        add_cyan_light_sweep(frame, xx, yy, phase=(p * 2.0) % 1.0, width=W, height=H, strength=52.0, sigma_frac=0.048)
        frame[half_h - 1 : half_h + 1, :, :] = NAVY_VOID
        return np.clip(frame, 0, 255).astype(np.uint8)

    return W, H, FPS, NF, gen


def make_renderer_st069_led01() -> Tuple[int, int, int, int, Callable[[int], np.ndarray]]:
    """2. bg/Stadium/st069/T_BG_LedUsm01.usm — 1024x160 (mod-16!) 60fps sleek UCL stadium ribbon."""
    W, H, FPS, NF = 1024, 160, 60, 240
    tile = build_ucl_led_marquee_tile(
        tile_w=1024,
        band_h=H,
        segments=[("HAYO FOOTBALL", SILVER_WHITE), ("SEASON 26", CYAN_ELECTRIC), ("@Hayoyoyoj", SILVER_MID)],
        bg_dark=NAVY_VOID,
        bg_mid=NAVY_CARBON,
        facet_col=COBALT_MAIN,
        rail_col=CYAN_ELECTRIC,
        include_crest=True,
        font_scale=0.46,
    )
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    yn = yy / float(H)
    edge_glow = (np.exp(-((yn / 0.085) ** 2)) + np.exp(-(((1.0 - yn) / 0.085) ** 2))).astype(np.float32)

    def gen(fi: int) -> np.ndarray:
        p = fi / float(NF)
        shift = int(round(p * W)) % W
        frame = np.roll(tile, -shift, axis=1).copy()
        pulse = 0.65 + 0.35 * math.sin(2.0 * math.pi * p * 2.0)
        frame[:, :, 0] += edge_glow * (4.0 * pulse)
        frame[:, :, 1] += edge_glow * (32.0 * pulse)
        frame[:, :, 2] += edge_glow * (46.0 * pulse)
        add_cyan_light_sweep(frame, xx, yy, phase=(p * 2.0) % 1.0, width=W, height=H, strength=56.0, sigma_frac=0.055)
        return np.clip(frame, 0, 255).astype(np.uint8)

    return W, H, FPS, NF, gen


def make_renderer_st069_led02() -> Tuple[int, int, int, int, Callable[[int], np.ndarray]]:
    """3. bg/Stadium/st069/T_BG_LedUsm02.usm — 512x128 PURE #000000 bg with luminous ice-silver & cyan text."""
    W, H, FPS, NF = 512, 128, 30, 150
    tile_w = 1024
    tile = build_ucl_led_marquee_tile(
        tile_w=tile_w,
        band_h=H,
        segments=[("HAYO FOOTBALL", SILVER_WHITE), ("SEASON 26", CYAN_ELECTRIC), ("@Hayoyoyoj", CYAN_ICE)],
        bg_dark=(0, 0, 0),
        bg_mid=(0, 0, 0),
        rail_col=None,
        pip_col=CYAN_ELECTRIC,
        include_crest=True,
        font_scale=0.50,
        pure_black_bg=True,
        add_facets=False,
    )
    fg_mask = (tile.max(axis=2, keepdims=True) > 8.0).astype(np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    def gen(fi: int) -> np.ndarray:
        p = fi / float(NF)
        shift = int(round(p * tile_w)) % tile_w
        rolled = np.roll(tile, -shift, axis=1)
        m_roll = np.roll(fg_mask, -shift, axis=1)
        frame = rolled[:, :W, :].copy()
        mask = m_roll[:, :W, :]
        # Cyan specular shimmer strictly gated to foreground glyphs (zero lift on #000000 background!)
        u = ((xx / float(W)) - (p * 2.0)) % 1.0
        dist = np.minimum(u, 1.0 - u)
        glint = np.exp(-((dist / 0.11) ** 2))[:, :, None] * mask
        frame += glint * np.array([28.0, 56.0, 72.0], dtype=np.float32)
        frame *= mask
        return np.clip(frame, 0, 255).astype(np.uint8)

    return W, H, FPS, NF, gen


def make_renderer_st069_bill02() -> Tuple[int, int, int, int, Callable[[int], np.ndarray]]:
    """4. bg/Stadium/st069/T_bill_myclub_02.usm — 256x64 compact UCL midnight-cyan perimeter strip."""
    W, H, FPS, NF = 256, 64, 30, 120
    tile_w = 512
    tile = build_ucl_led_marquee_tile(
        tile_w=tile_w,
        band_h=H,
        segments=[("HAYO FOOTBALL", SILVER_WHITE), ("SEASON 26", CYAN_ELECTRIC)],
        bg_dark=NAVY_VOID,
        bg_mid=NAVY_CARBON,
        facet_col=COBALT_MAIN,
        rail_col=CYAN_ELECTRIC,
        include_crest=True,
        font_scale=0.52,
    )
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    def gen(fi: int) -> np.ndarray:
        p = fi / float(NF)
        shift = int(round(p * tile_w)) % tile_w
        frame = np.roll(tile, -shift, axis=1)[:, :W, :].copy()
        add_cyan_light_sweep(frame, xx, yy, phase=(p * 2.0) % 1.0, width=W, height=H, strength=50.0, sigma_frac=0.075)
        return np.clip(frame, 0, 255).astype(np.uint8)

    return W, H, FPS, NF, gen


def make_renderer_bill_vi() -> Tuple[int, int, int, int, Callable[[int], np.ndarray]]:
    """5. bill/bill_vi.usm — 1024x64 wide stadium touchline perimeter LED board."""
    W, H, FPS, NF = 1024, 64, 30, 150
    tile = build_ucl_led_marquee_tile(
        tile_w=1024,
        band_h=H,
        segments=[("HAYO FOOTBALL", SILVER_WHITE), ("SEASON 26", CYAN_ELECTRIC), ("@Hayoyoyoj", SILVER_MID)],
        bg_dark=NAVY_VOID,
        bg_mid=NAVY_CARBON,
        facet_col=COBALT_MAIN,
        rail_col=CYAN_ELECTRIC,
        include_crest=True,
        font_scale=0.54,
    )
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    def gen(fi: int) -> np.ndarray:
        p = fi / float(NF)
        shift = int(round(p * W)) % W
        frame = np.roll(tile, -shift, axis=1).copy()
        add_cyan_light_sweep(frame, xx, yy, phase=(p * 2.0) % 1.0, width=W, height=H, strength=52.0, sigma_frac=0.055)
        return np.clip(frame, 0, 255).astype(np.uint8)

    return W, H, FPS, NF, gen


# UCL / EA FC 25 Tiered Styling Table for the 15 V5 Walkout Stadium Perimeter LEDs
# Strictly Midnight Navy + Matchday Cobalt + Ice Silver + Electric Cyan (ZERO gold slop, ZERO green dominance!)
UCL_LED_TIERS: Dict[str, Dict] = {
    "Normal": {
        "bg_dark": NAVY_VOID,
        "bg_mid": NAVY_CARBON,
        "facet": COBALT_DARK,
        "rail": CYAN_ELECTRIC,
        "text_main": SILVER_WHITE,
        "text_sub": CYAN_ELECTRIC,
        "sweep": CYAN_ELECTRIC,
        "sweep_str": 44.0,
        "label": "SEASON 26",
    },
    "Win": {
        "bg_dark": (5, 13, 32),
        "bg_mid": (16, 40, 86),
        "facet": COBALT_MAIN,
        "rail": CYAN_ELECTRIC,
        "text_main": SILVER_WHITE,
        "text_sub": CYAN_ICE,
        "sweep": CYAN_ELECTRIC,
        "sweep_str": 54.0,
        "label": "MATCHDAY EDITION",
    },
    "Bigwin": {
        "bg_dark": (6, 16, 42),
        "bg_mid": (22, 54, 118),
        "facet": COBALT_BRIGHT,
        "rail": CYAN_ICE,
        "text_main": SILVER_WHITE,
        "text_sub": CYAN_ELECTRIC,
        "sweep": CYAN_ICE,
        "sweep_str": 62.0,
        "label": "SEASON 26",
    },
    "Lightning": {
        "bg_dark": (4, 14, 38),
        "bg_mid": (18, 52, 124),
        "facet": CYAN_GLOW,
        "rail": SILVER_WHITE,
        "text_main": SILVER_WHITE,
        "text_sub": CYAN_ELECTRIC,
        "sweep": SILVER_WHITE,
        "sweep_str": 70.0,
        "label": "MATCHDAY EDITION",
    },
    "Special": {
        "bg_dark": (8, 14, 44),
        "bg_mid": (28, 48, 126),
        "facet": (59, 130, 246),
        "rail": CYAN_ELECTRIC,
        "text_main": SILVER_WHITE,
        "text_sub": CYAN_ICE,
        "sweep": CYAN_ELECTRIC,
        "sweep_str": 66.0,
        "label": "SEASON 26",
    },
}


def make_renderer_ledscreen_3(tier: str) -> Tuple[int, int, int, int, Callable[[int], np.ndarray]]:
    """6-10. PlayerAcquisition/V5/LedScreen_3_*.usm — 512x128 (mod-16), 30fps, 120f (4.0s loop)."""
    W, H, FPS, NF = 512, 128, 30, 120
    cfg = UCL_LED_TIERS[tier]
    tile_w = 1024
    tile = build_ucl_led_marquee_tile(
        tile_w=tile_w,
        band_h=H,
        segments=[("HAYO FOOTBALL", cfg["text_main"]), (cfg["label"], cfg["text_sub"]), ("@Hayoyoyoj", SILVER_MID)],
        bg_dark=cfg["bg_dark"],
        bg_mid=cfg["bg_mid"],
        facet_col=cfg["facet"],
        rail_col=cfg["rail"],
        include_crest=True,
        font_scale=0.46,
    )
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    def gen(fi: int) -> np.ndarray:
        p = fi / float(NF)
        shift = int(round(p * tile_w)) % tile_w
        frame = np.roll(tile, -shift, axis=1)[:, :W, :].copy()
        add_cyan_light_sweep(
            frame, xx, yy, phase=(p * 2.0) % 1.0, width=W, height=H,
            strength=cfg["sweep_str"], col=cfg["sweep"], sigma_frac=0.075,
        )
        if tier in ("Bigwin", "Lightning", "Special"):
            # Crisp electric-cyan rail strobe pulse
            fl = 0.5 + 0.5 * math.sin(2.0 * math.pi * p * 6.0)
            frame[:4, :, 1] += fl * 46.0
            frame[:4, :, 2] += fl * 58.0
            frame[-4:, :, 1] += fl * 46.0
            frame[-4:, :, 2] += fl * 58.0
        return np.clip(frame, 0, 255).astype(np.uint8)

    return W, H, FPS, NF, gen


def make_renderer_ledscreen_2(tier: str) -> Tuple[int, int, int, int, Callable[[int], np.ndarray]]:
    """11-15. PlayerAcquisition/V5/LedScreen_2_*.usm — 256x256 (mod-16), 30fps, 120f (4.0s loop).
    STRICT UV: Active LED ribbon ONLY inside top y=0..31 (32px VP9 macroblock edge, 3px black cushion y=29..31);
    rows y=32..255 strictly pure #000000 -> verified zero DCT bleed below y=38!
    """
    W, H, FPS, NF = 256, 256, 30, 120
    BAND_H = 32
    cfg = UCL_LED_TIERS[tier]
    tile_w = 512
    tile = build_ucl_led_marquee_tile(
        tile_w=tile_w,
        band_h=BAND_H,
        segments=[("HAYO FOOTBALL", cfg["text_main"]), ("SEASON 26", cfg["text_sub"])],
        bg_dark=cfg["bg_dark"],
        bg_mid=cfg["bg_mid"],
        facet_col=cfg["facet"],
        rail_col=cfg["rail"],
        include_crest=True,
        font_scale=0.60,
        add_facets=False,
    )
    tile[BAND_H - 3 :, :, :] = 0.0
    yy_b, xx_b = np.mgrid[0:BAND_H, 0:W].astype(np.float32)

    def gen(fi: int) -> np.ndarray:
        p = fi / float(NF)
        shift = int(round(p * tile_w)) % tile_w
        band = np.roll(tile, -shift, axis=1)[:, :W, :].copy()
        add_cyan_light_sweep(
            band, xx_b, yy_b, phase=(p * 2.0) % 1.0, width=W, height=BAND_H,
            strength=cfg["sweep_str"] * 0.80, col=cfg["sweep"], sigma_frac=0.09,
        )
        band[BAND_H - 3 :, :, :] = 0.0
        frame = np.zeros((H, W, 3), dtype=np.uint8)
        frame[:BAND_H, :, :] = np.clip(band, 0, 255).astype(np.uint8)
        return frame

    return W, H, FPS, NF, gen


def make_renderer_ledscreen_1(tier: str) -> Tuple[int, int, int, int, Callable[[int], np.ndarray]]:
    """16-20. PlayerAcquisition/V5/LedScreen_1_*.usm — 256x64 (mod-16), 30fps, 120f (4.0s loop).
    2-row split UV: top y=0..31 = x[0..255], bottom y=32..63 = x[256..511] (continuous 512px perimeter wrap!).
    """
    W, H, FPS, NF = 256, 64, 30, 120
    ROW_H = 32
    cfg = UCL_LED_TIERS[tier]
    tile_w = 512
    tile = build_ucl_led_marquee_tile(
        tile_w=tile_w,
        band_h=ROW_H,
        segments=[("HAYO FOOTBALL", cfg["text_main"]), ("SEASON 26", cfg["text_sub"]), ("@Hayoyoyoj", SILVER_MID)],
        bg_dark=cfg["bg_dark"],
        bg_mid=cfg["bg_mid"],
        facet_col=cfg["facet"],
        rail_col=cfg["rail"],
        include_crest=True,
        font_scale=0.54,
        add_facets=False,
    )
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)

    def gen(fi: int) -> np.ndarray:
        p = fi / float(NF)
        shift = int(round(p * tile_w)) % tile_w
        rolled = np.roll(tile, -shift, axis=1)
        frame = np.empty((H, W, 3), dtype=np.float32)
        frame[:ROW_H, :, :] = rolled[:, :W, :]
        frame[ROW_H:, :, :] = rolled[:, W : W * 2, :]
        add_cyan_light_sweep(
            frame, xx, yy, phase=(p * 2.0) % 1.0, width=W, height=H,
            strength=cfg["sweep_str"] * 0.85, col=cfg["sweep"], sigma_frac=0.09,
        )
        return np.clip(frame, 0, 255).astype(np.uint8)

    return W, H, FPS, NF, gen


def build_led_specs() -> List[Dict]:
    """Return full ordered specifications for all 20 stadium perimeter LED `.usm` movies."""
    specs: List[Dict] = [
        {"rel": "bg/DemoObj/usm_bill_myclub_high.usm", "factory": make_renderer_bill_myclub_high, "crf": 15, "br": 2600, "strict_y": None, "strict_black_bg": False},
        {"rel": "bg/Stadium/st069/T_BG_LedUsm01.usm", "factory": make_renderer_st069_led01, "crf": 15, "br": 2400, "strict_y": None, "strict_black_bg": False},
        {"rel": "bg/Stadium/st069/T_BG_LedUsm02.usm", "factory": make_renderer_st069_led02, "crf": 16, "br": 1200, "strict_y": None, "strict_black_bg": True},
        {"rel": "bg/Stadium/st069/T_bill_myclub_02.usm", "factory": make_renderer_st069_bill02, "crf": 15, "br": 900, "strict_y": None, "strict_black_bg": False},
        {"rel": "bill/bill_vi.usm", "factory": make_renderer_bill_vi, "crf": 15, "br": 1600, "strict_y": None, "strict_black_bg": False},
    ]
    for tier in ("Normal", "Win", "Bigwin", "Lightning", "Special"):
        specs.append({"rel": f"PlayerAcquisition/V5/LedScreen_3_{tier}.usm", "factory": (lambda t=tier: make_renderer_ledscreen_3(t)), "crf": 15, "br": 1400, "strict_y": None, "strict_black_bg": False})
    for tier in ("Normal", "Win", "Bigwin", "Lightning", "Special"):
        specs.append({"rel": f"PlayerAcquisition/V5/LedScreen_2_{tier}.usm", "factory": (lambda t=tier: make_renderer_ledscreen_2(t)), "crf": 15, "br": 900, "strict_y": 38, "strict_black_bg": False})
    for tier in ("Normal", "Win", "Bigwin", "Lightning", "Special"):
        specs.append({"rel": f"PlayerAcquisition/V5/LedScreen_1_{tier}.usm", "factory": (lambda t=tier: make_renderer_ledscreen_1(t)), "crf": 15, "br": 900, "strict_y": None, "strict_black_bg": False})

    assert [s["rel"] for s in specs] == TARGET_20_LED_LIST, "LED spec list mismatch vs TARGET_20_LED_LIST"
    return specs


def generate_one_led_usm(spec: Dict) -> Dict:
    t0 = time.perf_counter()
    rel = spec["rel"]
    w, h, fps, nf, frame_gen = spec["factory"]()
    safe_tag = rel.replace("/", "_").replace(".", "_")
    ivf_path = TMP_DIR / f"enc_{safe_tag}.ivf"

    ivf_bytes = encode_frames_to_vp9_ivf(
        width=w, height=h, fps=fps, n_frames=nf,
        frame_gen=frame_gen, out_ivf=ivf_path,
        crf=spec["crf"], bitrate_k=spec["br"], keyint=30,
    )
    ivf_path.unlink(missing_ok=True)
    usm_bytes = mux_video_only_usm(ivf_bytes, width=w, height=h, fps=fps, base_name=Path(rel).name)
    return {
        "rel": rel,
        "w": w,
        "h": h,
        "fps": fps,
        "nf": nf,
        "expect_audio": False,
        "strict_y": spec["strict_y"],
        "strict_black_bg": spec["strict_black_bg"],
        "usm_bytes": usm_bytes,
        "elapsed": time.perf_counter() - t0,
    }


# ---------------------------------------------------------------------------
# PART 5: pc0000_mobile_and.pak Repacking, Full Readback & Contact Sheet
# ---------------------------------------------------------------------------
def build_modified_pc0000_pak(repacked_idsphone: Path, out_pc0000: Path) -> Dict[str, Tuple[int, int, str]]:
    """Stream a fresh ZIP_STORED `pc0000_mobile_and.pak` (15/15 entries), copying the 14 untouched
    entries byte-for-byte from `HAYO_FOOTBALL_v42_RUST_SKILLS.apk` and embedding our newly repacked `Idsphone.pak`.
    """
    print("[STEP 4] Writing ZIP_STORED pc0000_mobile_and.pak (14 untouched entries verbatim from v42 APK)...")
    stage_pc0000 = TMP_DIR / "pc0000_mobile_and_stage.pak"
    orig_hashes: Dict[str, Tuple[int, int, str]] = {}

    raw_fp, sf = open_inner_pc0000_zip(SRC_APK)
    try:
        with zipfile.ZipFile(sf, "r") as src_zip, zipfile.ZipFile(
            stage_pc0000, "w", compression=zipfile.ZIP_STORED, allowZip64=False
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

    out_pc0000.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(stage_pc0000, out_pc0000)
    stage_pc0000.unlink(missing_ok=True)
    return orig_hashes


def render_v46_contact_sheet(
    intro_frames: List[Image.Image],
    intro_stats: Dict,
    led_frames: Dict[str, Tuple[Image.Image, Dict]],
    out_path: Path,
    idsphone_size: int,
) -> None:
    """Compose a razor-sharp decoded readback contact sheet showing WEPES_CI.usm key frames + stadium LED ribbons."""
    pad = 24
    hdr_h = 88
    lbl_h = 40

    # Top block: 2x2 grid of WEPES_CI.usm decoded frames (each 620x351)
    iw, ih = 620, 351
    # Bottom block: 3x2 grid of Stadium LED ribbons (each ~405x190)
    sheet_w = pad * 3 + iw * 2
    lw = (sheet_w - pad * 4) // 3
    lh = 196

    sec1_y = hdr_h + pad
    sec2_y = sec1_y + 2 * (ih + lbl_h + pad) + 18
    sheet_h = sec2_y + 38 + 2 * (lh + lbl_h + pad) + pad

    sheet = Image.new("RGB", (sheet_w, sheet_h), (4, 10, 24))
    d = ImageDraw.Draw(sheet)

    f_hdr = load_broadcast_font(28, "Bold Condensed")
    f_sec = load_broadcast_font(19, "Bold Condensed")
    f_meta = load_broadcast_font(14, "Regular")
    f_lbl = load_broadcast_font(14, "SemiBold Condensed")
    f_sub = load_broadcast_font(12, "Regular")

    # Header bar
    d.rectangle([0, 0, sheet_w, hdr_h - 4], fill=(8, 19, 38))
    d.rectangle([0, hdr_h - 4, sheet_w, hdr_h - 1], fill=CYAN_ELECTRIC)
    d.text((pad, 14), "HAYO FOOTBALL v46  |  UCL / EA FC 25 BROADCAST .USM READBACK PROOF", font=f_hdr, fill=SILVER_WHITE)
    d.text(
        (pad, 50),
        f"Idsphone.pak ({idsphone_size:,} B) · WEPES_CI.usm (848x480@30fps + ADX v4) + 20 Stadium LED Ribbons · 7 Konami Walkout VFX + 3 @ALP 100% BIT-EXACT UNTOUCHED",
        font=f_meta,
        fill=SILVER_MID,
    )

    # Section 1: WEPES_CI.usm 4 decoded key frames
    intro_labels = [
        "WEPES_CI.usm — 0.53s (f16): Night Stadium Fade-In & 3D Starball Crest Emerge",
        "WEPES_CI.usm — 1.43s (f43): Electric-Cyan #00D4FF Horizontal Lens Sweep & Title",
        "WEPES_CI.usm — 2.57s (f77): Full UCL Broadcast Lock-Up (HAYO FOOTBALL · SEASON 26)",
        "WEPES_CI.usm — 3.77s (f113): Clean Broadcast Fade to #040A18 Midnight Pitch Navy",
    ]
    for idx_i, (im, lbl) in enumerate(zip(intro_frames, intro_labels)):
        c = idx_i % 2
        r = idx_i // 2
        x = pad + c * (iw + pad)
        y = sec1_y + r * (ih + lbl_h + pad)
        d.rectangle([x - 1, y - 1, x + iw, y + ih], outline=CYAN_ELECTRIC if idx_i in (1, 2) else (32, 68, 128), width=1)
        sheet.paste(im.resize((iw, ih), Image.Resampling.LANCZOS), (x, y))
        d.text((x + 2, y + ih + 6), lbl, font=f_lbl, fill=SILVER_WHITE)
        if idx_i == 0:
            sub = f"VP9 Profile 0 {intro_stats['width']}x{intro_stats['height']}@{intro_stats['fps']}fps · {intro_stats['frames']}f · {intro_stats['usm_bytes']//1024} KB · ADX {intro_stats['audio_samples']:,} smp · green_edge={intro_stats['green_edge_px']}"
            d.text((x + 2, y + ih + 24), sub, font=f_sub, fill=CYAN_ICE)

    # Section 2 divider
    d.line([(pad, sec2_y), (sheet_w - pad, sec2_y)], fill=(24, 58, 118), width=2)
    d.text((pad, sec2_y + 10), "STADIUM PERIMETER LED RIBBONS & SPONSOR BOARDS (20 MOD-16 VP9 USMs · 0 GREEN EDGE PX · 0 GOLD SLOP)", font=f_sec, fill=CYAN_ELECTRIC)

    led_picks = [
        ("bg/DemoObj/usm_bill_myclub_high.usm", "01. DemoObj/usm_bill_myclub_high (2048x192 Dual Strip)"),
        ("bg/Stadium/st069/T_BG_LedUsm01.usm", "02. st069/T_BG_LedUsm01 (1024x160 mod-16 @ 60fps)"),
        ("bg/Stadium/st069/T_BG_LedUsm02.usm", "03. st069/T_BG_LedUsm02 (512x128 Pure #000000 BG)"),
        ("bill/bill_vi.usm", "04. bill/bill_vi (1024x64) + T_bill_myclub_02 (256x64)"),
        ("PlayerAcquisition/V5/LedScreen_3_Lightning.usm", "05. V5/LedScreen_3_{Normal,Lightning} (512x128)"),
        ("PlayerAcquisition/V5/LedScreen_2_Special.usm", "06. V5/LedScreen_2_Special (UV) + LedScreen_1_Bigwin"),
    ]

    grid_y0 = sec2_y + 42
    for idx_i, (rel, title) in enumerate(led_picks):
        c = idx_i % 3
        r = idx_i // 3
        x = pad + c * (lw + pad)
        y = grid_y0 + r * (lh + lbl_h + pad)
        d.rectangle([x, y, x + lw, y + lh], fill=(8, 18, 36), outline=(28, 66, 128), width=1)

        img, stats = led_frames[rel]
        if idx_i == 0:
            # Show left 1024x192 half (1 full repeat of dual strip) at crisp true aspect ratio!
            crop_im = img.crop((0, 0, 1024, 192))
            sc = (lw - 20) / float(crop_im.width)
            nw, nh = lw - 20, max(1, int(round(crop_im.height * sc)))
            im_r = crop_im.resize((nw, nh), Image.Resampling.LANCZOS)
            ox = x + (lw - nw) // 2
            oy = y + (lh - nh) // 2
            sheet.paste(im_r, (ox, oy))
            d.rectangle([ox - 1, oy - 1, ox + nw, oy + nh], outline=CYAN_GLOW, width=1)
            meta_txt = f"{stats['width']}x{stats['height']}@{stats['fps']}fps (1/2x repeat zoom) · {stats['usm_bytes']//1024} KB · green_px=0"
        elif idx_i == 3:
            # Show bill_vi (exact 16:1 proportional top) + T_bill_myclub_02 (exact 4:1 proportional bottom)
            im_b2, st_b2 = led_frames["bg/Stadium/st069/T_bill_myclub_02.usm"]
            r1 = img.resize((lw - 20, max(24, int(round((lw - 20) * 64 / 1024)))), Image.Resampling.LANCZOS)
            oy1 = y + 36
            sheet.paste(r1, (x + 10, oy1))
            d.rectangle([x + 9, oy1 - 1, x + lw - 10, oy1 + r1.height], outline=CYAN_GLOW)
            r2_w = lw - 44
            r2_h = int(round(r2_w * 64 / 256))
            r2 = im_b2.resize((r2_w, r2_h), Image.Resampling.LANCZOS)
            oy2 = y + 86
            sheet.paste(r2, (x + 22, oy2))
            d.rectangle([x + 21, oy2 - 1, x + 22 + r2_w, oy2 + r2_h], outline=CYAN_GLOW)
            meta_txt = f"bill_vi {stats['usm_bytes']//1024}KB · bill_02 {st_b2['usm_bytes']//1024}KB · green_px=0"
        elif idx_i == 4:
            # Show LedScreen_3_Normal (top) + LedScreen_3_Lightning (bottom) at exact 4:1 aspect
            im_n, st_n = led_frames["PlayerAcquisition/V5/LedScreen_3_Normal.usm"]
            r_w = lw - 32
            r_h = int(round(r_w * 128 / 512))
            r1 = im_n.resize((r_w, r_h), Image.Resampling.LANCZOS)
            sheet.paste(r1, (x + 16, y + 10))
            d.rectangle([x + 15, y + 9, x + 16 + r_w, y + 10 + r_h], outline=COBALT_BRIGHT)
            r2 = img.resize((r_w, r_h), Image.Resampling.LANCZOS)
            sheet.paste(r2, (x + 16, y + 102))
            d.rectangle([x + 15, y + 101, x + 16 + r_w, y + 102 + r_h], outline=CYAN_ELECTRIC)
            meta_txt = f"Normal {st_n['usm_bytes']//1024}KB · Lightning {stats['usm_bytes']//1024}KB · 512x128 · green_px=0"
        elif idx_i == 5:
            # Show LedScreen_2_Special (left 1:1, strict UV) + LedScreen_1_Bigwin (right 4:1)
            im_1, st_1 = led_frames["PlayerAcquisition/V5/LedScreen_1_Bigwin.usm"]
            r2 = img.resize((156, 156), Image.Resampling.LANCZOS)
            sheet.paste(r2, (x + 14, y + 20))
            d.rectangle([x + 13, y + 19, x + 170, y + 176], outline=CYAN_ELECTRIC)
            r1_w = lw - 196
            r1_h = int(round(r1_w * 64 / 256))
            r1 = im_1.resize((r1_w, r1_h), Image.Resampling.LANCZOS)
            oy1 = y + (lh - r1_h) // 2
            sheet.paste(r1, (x + 184, oy1))
            d.rectangle([x + 183, oy1 - 1, x + 184 + r1_w, oy1 + r1_h], outline=CYAN_GLOW)
            meta_txt = f"Led2 y>=38 max={stats['lower_band_max']} · Led1 256x64 {st_1['usm_bytes']//1024}KB · green_px=0"
        else:
            max_w, max_h = lw - 20, lh - 20
            sc = min(max_w / img.width, max_h / img.height)
            nw, nh = max(1, int(round(img.width * sc))), max(1, int(round(img.height * sc)))
            im_r = img.resize((nw, nh), Image.Resampling.LANCZOS)
            ox = x + (lw - nw) // 2
            oy = y + (lh - nh) // 2
            sheet.paste(im_r, (ox, oy))
            d.rectangle([ox - 1, oy - 1, ox + nw, oy + nh], outline=CYAN_GLOW, width=1)
            meta_txt = f"{stats['width']}x{stats['height']}@{stats['fps']}fps · {stats['frames']}f · {stats['usm_bytes']//1024} KB · green_px={stats['green_edge_px']}"

        d.text((x + 2, y + lh + 5), title, font=f_lbl, fill=SILVER_WHITE)
        d.text((x + 2, y + lh + 23), meta_txt, font=f_sub, fill=SILVER_MUTED)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG")
    print(f"  Saved v46 decoded readback contact sheet -> {out_path}")


def verify_final_readback(
    final_pc0000: Path,
    orig_pc0000_hashes: Dict[str, Tuple[int, int, str]],
    baseline_idsphone_pak: Path,
    generated_map: Dict[str, Dict],
) -> Dict:
    """Full end-to-end verification reading back directly from final `modified_assets/pc0000_mobile_and.pak`."""
    print("[STEP 5] Running strict end-to-end readback verification on final pc0000_mobile_and.pak...")
    rb_pak = TMP_DIR / "Idsphone_final_readback.pak"

    with zipfile.ZipFile(final_pc0000, "r") as zf:
        infos = zf.infolist()
        if len(infos) != 15:
            raise RuntimeError(f"Expected 15 entries in pc0000_mobile_and.pak, got {len(infos)}")
        for item in infos:
            if item.compress_type != zipfile.ZIP_STORED:
                raise RuntimeError(f"Entry {item.filename} not ZIP_STORED ({item.compress_type})")
            if item.filename == TARGET_PAK_ENTRY:
                with zf.open(item, "r") as rf, open(rb_pak, "wb") as wf:
                    while True:
                        chunk = rf.read(4 * 1024 * 1024)
                        if not chunk:
                            break
                        wf.write(chunk)
            else:
                exp_sz, exp_crc, exp_sha = orig_pc0000_hashes[item.filename]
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
                    raise RuntimeError(f"Untouched pc0000 entry mismatch: {item.filename}")

    print("  [PASS] 15/15 ZIP_STORED; 14/14 untouched entries CRC32 + SHA-256 byte-identical to v42 APK!")

    base_meta = parse_ue4_pak_v11(baseline_idsphone_pak)
    new_meta = parse_ue4_pak_v11(rb_pak)
    if new_meta["num_entries"] != 225 or base_meta["num_entries"] != 225:
        raise RuntimeError(f"Expected 225 entries, got base={base_meta['num_entries']} new={new_meta['num_entries']}")

    rb_size = rb_pak.stat().st_size
    if rb_size > MAX_IDSPHONE_PAK_BYTES:
        raise RuntimeError(f"Repacked Idsphone.pak ({rb_size:,} B) exceeds ceiling ({MAX_IDSPHONE_PAK_BYTES:,} B)!")

    # Verify ALL 204 untouched USMs inside Idsphone.pak are 100% BIT-EXACT vs HAYO_FOOTBALL_v42_RUST_SKILLS.apk!
    untouched_cnt = 0
    for rel in sorted(base_meta["files"].keys()):
        if rel in generated_map:
            continue
        a = extract_entry_from_pak(baseline_idsphone_pak, base_meta, rel)
        b = extract_entry_from_pak(rb_pak, new_meta, rel)
        if a != b:
            raise RuntimeError(f"Untouched Idsphone.pak entry changed vs v42 baseline: {rel}")
        untouched_cnt += 1

    if untouched_cnt != 204:
        raise RuntimeError(f"Expected 204 untouched USMs (225 - 21), verified {untouched_cnt}")

    # Explicit confirmation of ALL 7 Konami walkout VFX movies + ALL 3 @ALP movies!
    walkout_shas: Dict[str, str] = {}
    for wrel in KONAMI_WALKOUT_PROTECTED_7:
        base_b = extract_entry_from_pak(baseline_idsphone_pak, base_meta, wrel)
        rb_b = extract_entry_from_pak(rb_pak, new_meta, wrel)
        if base_b != rb_b:
            raise RuntimeError(f"Protected Konami walkout VFX movie modified: {wrel}")
        walkout_shas[wrel] = hashlib.sha256(rb_b).hexdigest()

    for alp_rel in ALP_PROTECTED_3:
        base_b = extract_entry_from_pak(baseline_idsphone_pak, base_meta, alp_rel)
        rb_b = extract_entry_from_pak(rb_pak, new_meta, alp_rel)
        if base_b != rb_b or b"@ALP" not in rb_b:
            raise RuntimeError(f"Protected @ALP movie mismatch or missing @ALP: {alp_rel}")

    print("  [PASS] All 204/204 untouched USMs (incl. ALL 7 Konami walkout VFX + ALL 3 @ALP) 100% BIT-EXACT vs v42 APK!")

    # Strict FFmpeg decode + mod-16 + 0 green-edge + UV + audio checks on ALL 21 modified USMs!
    led_preview_targets = {
        "bg/DemoObj/usm_bill_myclub_high.usm",
        "bg/Stadium/st069/T_BG_LedUsm01.usm",
        "bg/Stadium/st069/T_BG_LedUsm02.usm",
        "bg/Stadium/st069/T_bill_myclub_02.usm",
        "bill/bill_vi.usm",
        "PlayerAcquisition/V5/LedScreen_3_Normal.usm",
        "PlayerAcquisition/V5/LedScreen_3_Lightning.usm",
        "PlayerAcquisition/V5/LedScreen_2_Special.usm",
        "PlayerAcquisition/V5/LedScreen_1_Bigwin.usm",
    }

    ordered_21 = [WEPES_CI_REL] + TARGET_20_LED_LIST

    def _verify_one(rel: str) -> Dict:
        meta_gen = generated_map[rel]
        rb_usm = extract_entry_from_pak(rb_pak, new_meta, rel)
        if meta_gen["usm_bytes"] is not None and rb_usm != meta_gen["usm_bytes"]:
            raise RuntimeError(f"Readback bytes mismatch for {rel}")
        if rel == WEPES_CI_REL:
            picks = [16, 43, 77, 113]
        elif rel in led_preview_targets:
            picks = [0]
        else:
            picks = None
        return verify_usm_stream(
            rb_usm,
            rel_path=rel,
            expected_w=meta_gen["w"],
            expected_h=meta_gen["h"],
            expected_fps=meta_gen["fps"],
            expect_audio=meta_gen["expect_audio"],
            strict_black_below_y=meta_gen["strict_y"],
            strict_black_bg_check=meta_gen["strict_black_bg"],
            pick_frame_indices=picks,
        )

    intro_frames: List[Image.Image] = []
    intro_stats: Dict = {}
    led_frames: Dict[str, Tuple[Image.Image, Dict]] = {}
    verify_results: List[Dict] = []

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for res in pool.map(_verify_one, ordered_21):
            verify_results.append(res)
            if res["rel_path"] == WEPES_CI_REL:
                intro_frames = res["picked_frames"]
                intro_stats = res
            elif res["picked_frames"]:
                led_frames[res["rel_path"]] = (res["picked_frames"][0], res)
            audio_s = f" adx={res['audio_samples']}" if res["audio_samples"] else ""
            print(
                f"  [OK] {res['rel_path']:46s} {res['width']}x{res['height']}@{res['fps']}fps "
                f"{res['frames']:3d}f {res['usm_bytes']:7,d}B green_px={res['green_edge_px']} "
                f"max_g={res['max_g_excess']:3d} uv_low={res['lower_band_max']}{audio_s}"
            )

    render_v46_contact_sheet(intro_frames, intro_stats, led_frames, PREVIEW_SHEET, rb_size)

    pc0000_sz = final_pc0000.stat().st_size
    pc0000_sha = sha256_file(final_pc0000)
    idsphone_sha = sha256_file(rb_pak)
    rb_pak.unlink(missing_ok=True)

    return {
        "pc0000_size": pc0000_sz,
        "pc0000_sha256": pc0000_sha,
        "idsphone_size": rb_size,
        "idsphone_sha256": idsphone_sha,
        "untouched_count": untouched_cnt,
        "walkout_shas": walkout_shas,
        "verified_21": verify_results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="HAYO FOOTBALL v46 UCL Broadcast USM Pipeline (21 USMs + 7 Konami Restored)")
    parser.add_argument("--noop-only", action="store_true", help="Run only the mandatory Pak v11 NO-OP SHA-256 identity gate")
    parser.add_argument("--keep-tmp", action="store_true", help="Keep temporary USM working directory after completion")
    parser.add_argument("--workers", type=int, default=4, help="Parallel LED render/encode workers (default: 4)")
    args = parser.parse_args()

    for exe in (FFMPEG_EXE, FFPROBE_EXE):
        if not exe.exists() and not shutil.which(str(exe)):
            raise FileNotFoundError(f"Required executable missing (set HAYO_FFMPEG / HAYO_FFPROBE or add to PATH): {exe}")
    for p in (SRC_APK, ART_HERO_PATH, ART_CREST_PATH):
        if not p.exists():
            raise FileNotFoundError(f"Required dependency missing: {p}")

    TMP_DIR.mkdir(parents=True, exist_ok=True)
    baseline_idsphone = TMP_DIR / "Idsphone_v42_baseline.pak"

    print(f"[STEP 0] Extracting clean baseline {TARGET_PAK_ENTRY} from {SRC_APK.name}...")
    raw_fp, sf = open_inner_pc0000_zip(SRC_APK)
    try:
        with zipfile.ZipFile(sf, "r") as inner:
            with inner.open(TARGET_PAK_ENTRY, "r") as src, open(baseline_idsphone, "wb") as dst:
                while True:
                    chunk = src.read(4 * 1024 * 1024)
                    if not chunk:
                        break
                    dst.write(chunk)
    finally:
        raw_fp.close()
    print(f"  Extracted baseline Idsphone.pak: {baseline_idsphone.stat().st_size:,} bytes")

    # MANDATORY GATE 1: Multi-entry Pak v11 NO-OP SHA-256 bit-identity test!
    noop_sz, noop_sha = run_pak_noop_roundtrip_test(baseline_idsphone)
    if args.noop_only:
        if not args.keep_tmp:
            shutil.rmtree(TMP_DIR, ignore_errors=False)
        return 0

    # Pre-warm starball crest alpha cutout cache before spawning worker threads
    crest_rgba, _ = get_starball_crest_cutout()
    print(f"[STEP 1] Loaded art_03 3D titanium-chrome starball cutout: {crest_rgba.size[0]}x{crest_rgba.size[1]} RGBA")

    # STEP 2A: Build WEPES_CI.usm (848x480@30fps, 4.20s, VP9 + CRI ADX v4)
    print("[STEP 2A] Rendering & encoding AAA UCL Broadcast Boot Intro WEPES_CI.usm (848x480@30fps, 126f + ADX v4)...")
    wepes_res = generate_wepes_ci_usm()
    print(
        f"  [ENC] {wepes_res['rel']:46s} {wepes_res['w']}x{wepes_res['h']}@{wepes_res['fps']}fps "
        f"{wepes_res['nf']:3d}f -> {len(wepes_res['usm_bytes']):7,d} B ({wepes_res['elapsed']:.1f}s)"
    )

    # STEP 2B: Render & encode all 20 Stadium Perimeter LED Ribbons
    led_specs = build_led_specs()
    print(f"[STEP 2B] Rendering & encoding all {len(led_specs)} UCL Stadium Perimeter LED USMs (workers={args.workers})...")
    t_all = time.perf_counter()
    generated_map: Dict[str, Dict] = {WEPES_CI_REL: wepes_res}
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for res in pool.map(generate_one_led_usm, led_specs):
            generated_map[res["rel"]] = res
            print(
                f"  [ENC] {res['rel']:46s} {res['w']}x{res['h']}@{res['fps']}fps "
                f"{res['nf']:3d}f -> {len(res['usm_bytes']):7,d} B ({res['elapsed']:.1f}s)"
            )
    tot_new = sum(len(v["usm_bytes"]) for v in generated_map.values())
    print(f"  Encoded 21/21 USMs (1 intro + 20 LEDs) in {time.perf_counter() - t_all + wepes_res['elapsed']:.1f}s (total={tot_new / 1048576:.2f} MB)")

    # STEP 3: Repack Idsphone.pak replacing ONLY those 21 entries (all 204 others bit-exact from v42!)
    print("[STEP 3] Repacking Idsphone.pak (21 upgraded + 204 bit-exact Konami originals)...")
    repacked_idsphone = TMP_DIR / "Idsphone_v46.pak"
    repl_payloads = {rel: v["usm_bytes"] for rel, v in generated_map.items()}
    pak_stats = repack_ue4_pak_v11_multi(baseline_idsphone, repacked_idsphone, repl_payloads)
    print(
        f"  Repacked Idsphone.pak: {pak_stats['out_size']:,} B "
        f"(delta={pak_stats['out_size'] - noop_sz:+,d} B, ceiling={MAX_IDSPHONE_PAK_BYTES:,} B)"
    )

    # STEP 4: Stream final modified_assets/pc0000_mobile_and.pak
    orig_hashes = build_modified_pc0000_pak(repacked_idsphone, MOD_PC0000_PAK)
    repacked_idsphone.unlink(missing_ok=True)

    # STEP 5: Full end-to-end readback verification + contact sheet
    final_stats = verify_final_readback(MOD_PC0000_PAK, orig_hashes, baseline_idsphone, generated_map)

    if not args.keep_tmp:
        print(f"[STEP 6] Cleaning temporary folder {TMP_DIR}...")
        shutil.rmtree(TMP_DIR, ignore_errors=False)
        if TMP_DIR.exists():
            raise RuntimeError(f"Failed to delete {TMP_DIR}")
        print(f"  Removed {TMP_DIR} cleanly.")

    print("\n=== ALL v46 USM RESTORE & UCL BROADCAST CHECKS PASSED ===")
    print(f"NO-OP GATE  : PASS (100% SHA-256 bit-identical, {noop_sz:,} B, {noop_sha})")
    print(f"UNTOUCHED   : {final_stats['untouched_count']}/204 bit-exact vs HAYO_FOOTBALL_v42_RUST_SKILLS.apk (7/7 Konami walkout VFX + 3/3 @ALP)")
    print(f"MODIFIED    : 21/21 VP9 Profile 0 mod-16 (WEPES_CI.usm + 20 Stadium LEDs), 0 FFmpeg errors, 0 green edge px")
    print(f"IDSPHONE.PAK: {final_stats['idsphone_size']:,} B  sha256={final_stats['idsphone_sha256']}")
    print(f"PC0000.PAK  : {final_stats['pc0000_size']:,} B  sha256={final_stats['pc0000_sha256']}")
    print(f"PREVIEW PNG : {PREVIEW_SHEET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
