#!/usr/bin/env python3
"""Build HAYO FOOTBALL Wave 1B + Wave 2 Scoreboard LiveData IoStore (pc9971_mobile_and)
and all offline Home Carousel & Match Creative Posters (modified_assets/hayo_prd_banners/).

Architecture & Ground-Truth Provenance:
- Container: modified_assets/pc9971_mobile_and.{pak,utoc,ucas}
  - Renamed from pc9271 -> pc9971 to eliminate Konami live CDN r151148 collision
    (official CDN now ships pc9271_mobile_and at 37.17 MB).
  - Internal FIoContainerId = CityHash64(utf16le("pakchunk9971")) = 0xbf0a48c140001596,
    matching 16/16 official Konami IoStore containers (pc9263..pc9270, pc1000..pc4000)
    with 0 collisions across all 42 known containers.
  - Mounts post-CMD_LOGIN via dt880 LiveData at PakOrder = 300 + seq (strictly beats
    pc7000 Order=4, pc1000 Order=4, pc0010 Order=5, pc9262 Order=300+5, and official pc9271).
  - Exact UE 4.26 IoStore v2 format verified 1:1 against official pc9270_mobile_and:
    Version=2, TocHeaderSize=144, ContainerFlags=0x0B (Compressed|Encrypted|Indexed,
    unsigned), PartitionCount=0, CompressionBlockSize=65536, CompressionMethods=['Zlib'],
    AES-256-ECB encrypted with _RESOURCE_KEY (verified in libUE4.so@0x00c38760),
    Chunk[0]=ContainerHeader (0x0A), Chunks[1..N-1] sorted ascending by u64(PackageId),
    each chunk aligned to 64 KiB virtual boundary, UCAS blocks 16B AES-aligned with zero
    gaps, ChunkMetas = 20B SHA-1(uncompressed) + 12B zero + 1B flags (verified 20/20 on
    pc9270, 20/20 on pc9262, 10/10 on pc0010, 10/10 on pc9257).
  - Companion 365-byte encrypted empty UE4 Pak v11 stub (verified bit-for-bit against
    pc9270_mobile_and.pak).
  - ZenPackage UTexture2D serializer verified bit-for-bit against pc3700 (PF_B8G8R8A8),
    pc9262 (PF_ETC2_RGBA), and pc9263 extra_20077 (canonical UE4.26 numbered FName
    splitting for _0/_1/_2/_3 scoreboard plates).
  - SAFETY: Never touches UiPlateChoiceR24Light (9162610348faad9700000002) or global.*.

- Offline Carousel Posters: modified_assets/hayo_prd_banners/
  - All 7 Home Carousel slots (CMD_GET_MAINMENU_INFO) + 4 Match Creative banners
    (CMD_GET_MAINMENU_MATCH_CREATIVE_INFO), 1536x420 baseline RGB JPEGs saved under
    exact relative paths so EmbeddedGateway GET /prd/<path> serves them 100% offline.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import struct
import sys
import time
import zipfile
import zlib
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

# ---------------------------------------------------------------------------
# Workspace Paths & Shared UCL / EA FC 25 Broadcast Art Primitives
# ---------------------------------------------------------------------------

from paths_config import APKS_DIR, ARTIFACTS_DIR, MODIFIED_ASSETS, PIPELINE_DIR, TEMP_ROOT, WORK_DIR

REPO_ROOT = WORK_DIR
OUT_MOD_DIR = MODIFIED_ASSETS
OUT_BANNERS_DIR = OUT_MOD_DIR / "hayo_prd_banners"
V47_ART_DIR = OUT_MOD_DIR / "hayo_v47_art"
V47_CUTOUT_DIR = V47_ART_DIR / "cutouts"
PREVIEW_PATH = ARTIFACTS_DIR / "preview_v48_wave1b_ingame_ui.png"
SCOREBOARD_PREVIEW_PATH = ARTIFACTS_DIR / "preview_v48_scoreboard.png"
LIVE_V47_SCOREBOARD_SHOT = ARTIFACTS_DIR / "live_v47_07_match_scoreboard_v47.png"
REF_APK = Path(os.environ.get("HAYO_SRC_APK", str(APKS_DIR / "HAYO_FOOTBALL_v42_RUST_SKILLS.apk")))
REF_PC9270_PAK = OUT_MOD_DIR / "pc9270_mobile_and.pak"
COMPANION_CACHE = TEMP_ROOT / "hayo_companion_cache"

# Verified UE4 AES-256-ECB key (libUE4.so@0x00c38760 & app.imy::editor_portraits)
RESOURCE_KEY = bytes.fromhex(
    "4552d45005dfe94964893f4925ec747d3d591401e060ed8b3d58be5721c81295"
)

# Forbidden ChunkIds (hard safety guard)
FORBIDDEN_CIDS = {
    "9162610348faad9700000002": "UiPlateChoiceR24Light (sits behind dark text in Extras)",
}

# Reuse shared UCL / EA FC 25 Broadcast helpers from build_hayo_pc0010_theme.py
if str(PIPELINE_DIR) not in sys.path:
    sys.path.insert(0, str(PIPELINE_DIR))
import build_hayo_pc0010_theme as art10  # noqa: E402

NAVY_DEEP = art10.NAVY_DEEP              # (4, 10, 24)    #040A18
NAVY_BASE = art10.NAVY_BASE              # (8, 19, 38)    #081326
CARBON_BLUE = art10.CARBON_BLUE          # (14, 31, 64)   #0E1F40
COBALT_MID = art10.COBALT_MID            # (29, 78, 216)  #1D4ED8
COBALT_BRIGHT = art10.COBALT_BRIGHT      # (37, 99, 235)  #2563EB
CYAN_ELECTRIC = art10.CYAN_ELECTRIC      # (0, 212, 255)  #00D4FF
CYAN_GLOW = art10.CYAN_GLOW              # (56, 189, 248) #38BDF8
ICE_SILVER = art10.ICE_SILVER            # (238, 245, 255)#EEF5FF
SILVER_SOFT = art10.SILVER_SOFT          # (184, 208, 236)#B8D0EC
CHROME_LIGHT = art10.CHROME_LIGHT        # (216, 230, 248)#D8E6F8
SLATE_BORDER = art10.SLATE_BORDER        # (34, 62, 108)  #223E6C
CYAN_BROADCAST = (0, 154, 228)           # #009AE4 high-contrast broadcast accent plate
EMERALD_GLASS = (7, 27, 38)              # #071B26 translucent emerald-navy tactical glass
# v48 High-Contrast Broadcast Scoreboard Palette (verified against live_v47_07_match_scoreboard_v47.png:
# Konami draws team abbreviations UZB/POR in #FFFF00/#FFFFFF on Plate_0 and score 0 0 / clock 0:00 in #000064 on Plate_1/2)
SCOREBOARD_TEAM_NAVY = (7, 20, 43)       # #07142B dark midnight-navy team abbreviation plate
SCOREBOARD_PEARL_TOP = (228, 239, 252)   # #E4EFFC frosted ice-silver / broadcast pearl white (top)
SCOREBOARD_PEARL_MID = (220, 235, 250)   # #DCEBFA frosted broadcast pearl white (MatchScorePlate_1)
SCOREBOARD_PEARL_BOT = (201, 221, 246)   # #C9DDF6 frosted ice-silver / broadcast pearl white (bottom / MatchScorePlate_2)


# ---------------------------------------------------------------------------
# Pure-Python CityHash64 (UE4.26 exact implementation, zero external binary deps)
# ---------------------------------------------------------------------------

_M64 = 0xFFFFFFFFFFFFFFFF
_K0 = 0xC3A5C85C97CB3127
_K1 = 0xB492B66FBE98F273
_K2 = 0x9AE16A3B2F90404F


def _u64(x: int) -> int:
    return x & _M64


def _ror(v: int, s: int) -> int:
    return v if s == 0 else ((v >> s) | (v << (64 - s))) & _M64


def _shift_mix(v: int) -> int:
    return v ^ (v >> 47)


def _hash_len_16(u: int, v: int, mul: int) -> int:
    a = _u64((u ^ v) * mul)
    a ^= a >> 47
    b = _u64((v ^ a) * mul)
    b ^= b >> 47
    return _u64(b * mul)


def _fetch64(b: bytes, off: int) -> int:
    return struct.unpack_from("<Q", b, off)[0]


def _fetch32(b: bytes, off: int) -> int:
    return struct.unpack_from("<I", b, off)[0]


def _hash_len_0_to_16(s: bytes) -> int:
    n = len(s)
    if n >= 8:
        mul = _u64(_K2 + n * 2)
        a = _u64(_fetch64(s, 0) + _K2)
        b = _fetch64(s, n - 8)
        c = _u64(_ror(b, 37) * mul + a)
        d = _u64((_ror(a, 25) + b) * mul)
        return _hash_len_16(c, d, mul)
    if n >= 4:
        mul = _u64(_K2 + n * 2)
        a = _fetch32(s, 0)
        return _hash_len_16(_u64(n + (a << 3)), _fetch32(s, n - 4), mul)
    if n > 0:
        a = s[0]
        b = s[n >> 1]
        c = s[n - 1]
        y = (a + (b << 8)) & 0xFFFFFFFF
        z = (n + (c << 2)) & 0xFFFFFFFF
        return _u64(_shift_mix(_u64(y * _K2) ^ _u64(z * _K0)) * _K2)
    return _K2


def _hash_len_17_to_32(s: bytes) -> int:
    n = len(s)
    mul = _u64(_K2 + n * 2)
    a = _u64(_fetch64(s, 0) * _K1)
    b = _fetch64(s, 8)
    c = _u64(_fetch64(s, n - 8) * mul)
    d = _u64(_fetch64(s, n - 16) * _K2)
    return _hash_len_16(
        _u64(_ror(_u64(a + b), 43) + _ror(c, 30) + d),
        _u64(a + _ror(_u64(b + _K2), 18) + c),
        mul,
    )


def _hash_len_33_to_64(s: bytes) -> int:
    n = len(s)
    mul = _u64(_K2 + n * 2)
    a = _u64(_fetch64(s, 0) * _K2)
    b = _fetch64(s, 8)
    c = _fetch64(s, n - 24)
    d = _fetch64(s, n - 32)
    e = _u64(_fetch64(s, 16) * _K2)
    f = _u64(_fetch64(s, 24) * 9)
    g = _fetch64(s, n - 8)
    h = _u64(_fetch64(s, n - 16) * mul)
    u = _u64(_ror(_u64(a + g), 43) + _u64((_ror(b, 30) + c) * 9))
    v = _u64(((a + g) ^ d) + f + 1)
    w = _u64(int.from_bytes(_u64((u + v) * mul).to_bytes(8, "little"), "big") + h)
    x = _u64(_ror(_u64(e + f), 42) + c)
    y = _u64((int.from_bytes(_u64((v + w) * mul).to_bytes(8, "little"), "big") + g) * mul)
    z = _u64(e + f + c)
    a = _u64(int.from_bytes(_u64((x + z) * mul + y).to_bytes(8, "little"), "big") + b)
    b = _u64(_shift_mix(_u64((z + a) * mul + d + h)) * mul)
    return _u64(b + x)


def _weak_hash_len_32_with_seeds(w: int, x: int, y: int, z: int, a: int, b: int) -> Tuple[int, int]:
    a = _u64(a + w)
    b = _ror(_u64(b + a + z), 21)
    c = a
    a = _u64(a + x + y)
    b = _u64(b + _ror(a, 44))
    return _u64(a + z), _u64(b + c)


def _weak_hash_len_32(s: bytes, off: int, a: int, b: int) -> Tuple[int, int]:
    return _weak_hash_len_32_with_seeds(
        _fetch64(s, off),
        _fetch64(s, off + 8),
        _fetch64(s, off + 16),
        _fetch64(s, off + 24),
        a,
        b,
    )


def cityhash64(s: bytes) -> int:
    n = len(s)
    if n <= 32:
        if n <= 16:
            return _hash_len_0_to_16(s)
        return _hash_len_17_to_32(s)
    if n <= 64:
        return _hash_len_33_to_64(s)

    x = _fetch64(s, n - 40)
    y = _u64(_fetch64(s, n - 16) + _fetch64(s, n - 56))
    z = _hash_len_16(_u64(_fetch64(s, n - 48) + n), _fetch64(s, n - 24), 0x9DDFEA08EB382D69)
    v0, v1 = _weak_hash_len_32(s, n - 64, n, z)
    w0, w1 = _weak_hash_len_32(s, n - 32, _u64(y + _K1), x)
    x = _u64(x * _K1 + _fetch64(s, 0))

    length = (n - 1) & ~63
    pos = 0
    while True:
        x = _u64(_ror(_u64(x + y + v0 + _fetch64(s, pos + 8)), 37) * _K1)
        y = _u64(_ror(_u64(y + v1 + _fetch64(s, pos + 48)), 42) * _K1)
        x ^= w1
        y = _u64(y + v0 + _fetch64(s, pos + 40))
        z = _u64(_ror(_u64(z + w0), 33) * _K1)
        v0, v1 = _weak_hash_len_32(s, pos, _u64(v1 * _K1), _u64(x + w0))
        w0, w1 = _weak_hash_len_32(s, pos + 32, _u64(z + w1), _u64(y + _fetch64(s, pos + 16)))
        z, x = x, z
        pos += 64
        length -= 64
        if length == 0:
            break
    return _hash_len_16(
        _u64(_hash_len_16(v0, w0, 0x9DDFEA08EB382D69) + _u64(_shift_mix(y) * _K1) + z),
        _u64(_hash_len_16(v1, w1, 0x9DDFEA08EB382D69) + x),
        0x9DDFEA08EB382D69,
    )


def ue_package_id(pkg_path: str) -> int:
    return cityhash64(pkg_path.lower().encode("utf-16le"))


def ue_chunk_id_uasset(pkg_path: str) -> bytes:
    return struct.pack("<Q", ue_package_id(pkg_path)) + b"\x00\x00\x00\x02"


def split_ue_fname(name: str) -> Tuple[str, int]:
    """Exact UE4.26 FName::SplitNameWithCheck (UnrealNames.cpp).

    Trailing '_0' or '_[1-9][0-9]*' (with value < 0x7FFFFFFF, no multi-digit leading zero)
    splits into (base_string, int(digits) + 1). Leading-zero suffixes like '_00001' are
    kept unsplit (num=0). Verified bit-for-bit against pc9263 extra_20077 & Entrance_00073.
    """
    us = name.rfind("_")
    if us == -1 or us == len(name) - 1:
        return name, 0
    suf = name[us + 1 :]
    if not suf.isdigit():
        return name, 0
    if len(suf) > 1 and suf[0] == "0":
        return name, 0
    val = int(suf)
    if val >= 0x7FFFFFFF:
        return name, 0
    return name[:us], val + 1


def ue_public_export_hash(pkg_path: str, obj_name: str) -> int:
    h = cityhash64(f"{pkg_path}/{obj_name}".lower().encode("utf-16le"))
    return (h & 0x3FFFFFFFFFFFFFFF) | 0x8000000000000000


# ---------------------------------------------------------------------------
# AES-256-ECB Helpers (UE4.26 IoStore & Pak v11)
# ---------------------------------------------------------------------------

def aes_ecb_encrypt(data: bytes, key: bytes = RESOURCE_KEY) -> bytes:
    assert len(data) % 16 == 0, f"AES-ECB input not 16B-aligned: {len(data)}"
    enc = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return enc.update(data) + enc.finalize()


def aes_ecb_decrypt(data: bytes, key: bytes = RESOURCE_KEY) -> bytes:
    assert len(data) % 16 == 0, f"AES-ECB input not 16B-aligned: {len(data)}"
    dec = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
    return dec.update(data) + dec.finalize()


# ---------------------------------------------------------------------------
# UE 4.26 ZenPackage UTexture2D Binary Builder (Bit-for-Bit Verified)
# ---------------------------------------------------------------------------

def pil_to_bgra_mips(img: Image.Image, num_mips: int = 1) -> List[Tuple[int, int, bytes]]:
    """Convert PIL RGBA image into UE4 PF_B8G8R8A8 mip chain (exact BGRA byte order)."""
    rgba = img.convert("RGBA")
    w, h = rgba.size
    mips: List[Tuple[int, int, bytes]] = []
    cur = rgba
    for mi in range(num_mips):
        mw = max(1, w >> mi)
        mh = max(1, h >> mi)
        if mi > 0:
            cur = rgba.resize((mw, mh), Image.Resampling.LANCZOS)
        arr = np.array(cur, dtype=np.uint8)
        bgra = arr[:, :, [2, 1, 0, 3]].tobytes()
        assert len(bgra) == mw * mh * 4
        mips.append((mw, mh, bgra))
    return mips


def build_zen_texture2d(
    pkg_path: str,
    obj_name: str,
    width: int,
    height: int,
    mips_data: Sequence[Tuple[int, int, bytes]],
    pixel_format: str = "PF_B8G8R8A8",
    lighting_guid: Optional[bytes] = None,
    clamp_xy: bool = False,
    lod_group: str = "TEXTUREGROUP_UI",
    never_stream: bool = True,
    cooked_hdr_delta: int = 175,
) -> bytes:
    """Serialize a 100% UE 4.26 compliant ZenPackage UTexture2D .uasset binary."""
    if lighting_guid is None:
        lighting_guid = hashlib.md5(pkg_path.lower().encode("utf-8")).digest()

    # Canonical UE4.26 FName number splitting: NameMap stores base strings without '_0'/'_1'/'_2'/'_3'
    # while FMappedName stores Number = suffix + 1 in the high 32 bits (PublicExportHash hashes full string).
    pkg_base, pkg_num = split_ue_fname(pkg_path)
    obj_base, obj_num = split_ue_fname(obj_name)

    names_set = {
        pkg_base, "/Script/CoreUObject", "/Script/Engine",
        obj_base, "ByteProperty", "Class",
        "Default__Texture2D", "Guid", "ImportedSize", "IntPoint",
        "LightingGuid", "LODGroup", "None", "Package",
        pixel_format, "StructProperty", "Texture2D", "TextureGroup", lod_group,
    }
    if never_stream:
        names_set.update(["BoolProperty", "NeverStream"])
    if clamp_xy:
        names_set.update(["AddressX", "AddressY", "TA_Clamp", "TextureAddress"])
    for s in names_set:
        assert split_ue_fname(s)[1] == 0, f"Non-canonical numbered FName in NameMap: {s!r}"
    nmap = sorted(names_set, key=lambda s: s.lower())
    nidx = {s: i for i, s in enumerate(nmap)}

    names_buf = bytearray()
    for s in nmap:
        b = s.encode("ascii")
        names_buf.extend(struct.pack(">H", len(b)))
        names_buf.extend(b)

    names_off = 64
    names_sz = len(names_buf)
    pad_after_names = (8 - ((names_off + names_sz) % 8)) % 8

    hashes_buf = bytearray(struct.pack("<Q", 0x00000000C1640000))
    for s in nmap:
        hashes_buf.extend(struct.pack("<Q", cityhash64(s.lower().encode("utf-8"))))
    hashes_off = names_off + names_sz + pad_after_names
    hashes_sz = len(hashes_buf)

    imp_off = hashes_off + hashes_sz
    imp_buf = struct.pack("<3Q", 0x5B93BCA796D1FA6F, 0x51ACCED3DC7C0922, 0x6BFAD34AC8B1F6D0)

    exp_off = imp_off + len(imp_buf)
    bundles_off = exp_off + 72
    graph_off = bundles_off + 24
    graph_sz = 4
    export_start = graph_off + graph_sz
    cooked_hdr_sz = export_start + cooked_hdr_delta

    def fname(s: str, num: int = 0) -> bytes:
        return struct.pack("<II", nidx[s], num)

    def fm_u64(s: str, num: int = 0) -> int:
        return nidx[s] | (num << 32)

    pay = bytearray()
    if clamp_xy:
        pay += fname("AddressX") + fname("ByteProperty") + struct.pack("<Q", 8) + fname("TextureAddress") + b"\x00" + fname("TA_Clamp")
        pay += fname("AddressY") + fname("ByteProperty") + struct.pack("<Q", 8) + fname("TextureAddress") + b"\x00" + fname("TA_Clamp")
    pay += fname("ImportedSize") + fname("StructProperty") + struct.pack("<Q", 8) + fname("IntPoint") + b"\x00" * 17 + struct.pack("<ii", width, height)
    pay += fname("LightingGuid") + fname("StructProperty") + struct.pack("<Q", 16) + fname("Guid") + b"\x00" * 17 + lighting_guid
    pay += fname("LODGroup") + fname("ByteProperty") + struct.pack("<Q", 8) + fname("TextureGroup") + b"\x00" + fname(lod_group)
    if never_stream:
        pay += fname("NeverStream") + fname("BoolProperty") + struct.pack("<Q", 0) + b"\x01\x00"
    pay += fname("None")
    pay += struct.pack("<I", 0)
    pay += b"\x01\x00\x01\x00"
    pay += struct.pack("<I", 1)
    pay += fname(pixel_format)

    end_offset_pos = len(pay)
    pay += struct.pack("<Q", 0)

    pf_bytes = pixel_format.encode("ascii") + b"\x00"
    pay += struct.pack("<IIIi", width, height, 1, len(pf_bytes)) + pf_bytes
    pay += struct.pack("<ii", 0, len(mips_data))

    for mw, mh, mdata in mips_data:
        pay += struct.pack("<i", 1)
        mip_file_off = cooked_hdr_sz + len(pay) + 20
        pay += struct.pack("<IIIq", 0x48, len(mdata), len(mdata), mip_file_off)
        pay += mdata
        pay += struct.pack("<iii", mw, mh, 1)

    pay += struct.pack("<I", 0)
    struct.pack_into("<Q", pay, end_offset_pos, cooked_hdr_sz + len(pay))
    pay += fname("None")

    pub_hash = ue_public_export_hash(pkg_path, obj_name)
    exp_buf = struct.pack(
        "<QQQQQQQQIB3x",
        cooked_hdr_sz,
        len(pay),
        fm_u64(obj_base, obj_num),
        0xFFFFFFFFFFFFFFFF,
        0x5B93BCA796D1FA6F,
        0xFFFFFFFFFFFFFFFF,
        0x6BFAD34AC8B1F6D0,
        pub_hash,
        0x0000000B,
        0,
    )
    bundles_buf = struct.pack("<6I", 0, 2, 0, 0, 0, 1)
    graph_buf = struct.pack("<I", 0)

    summary = struct.pack(
        "<QQIIiiiiiiiiii",
        fm_u64(pkg_base, pkg_num),
        fm_u64(pkg_base, pkg_num),
        0x80000000,
        cooked_hdr_sz,
        names_off, names_sz,
        hashes_off, hashes_sz,
        imp_off, exp_off, bundles_off,
        graph_off, graph_sz, 0,
    )
    return bytes(
        summary + names_buf + b"\x00" * pad_after_names + hashes_buf
        + imp_buf + exp_buf + bundles_buf + graph_buf + pay
    )


# ---------------------------------------------------------------------------
# UE 4.26 IoStore v2 LiveData Builder & 365-byte Pak v11 Stub Builder
# ---------------------------------------------------------------------------

def build_empty_pak_v11(seed: int = 0x202612159971A001) -> bytes:
    """Build exact 365-byte AES-256-ECB encrypted empty UE4 Pak v11 stub (matching pc9270)."""
    empty_sub = b"\x00" * 16
    sub_sha1 = hashlib.sha1(empty_sub).digest()
    enc_sub = aes_ecb_encrypt(empty_sub)

    # Primary index (106 B payload + 6 B pad = 112 B, hashed across full 112 B)
    idx = bytearray()
    idx += struct.pack("<i", 2) + b"/\x00"      # MountPoint "/"
    idx += struct.pack("<I", 0)                 # NumEntries = 0
    idx += struct.pack("<Q", seed & _M64)       # PathHashSeed
    idx += struct.pack("<IQQ", 1, 112, 16) + sub_sha1  # PathHashIndex
    idx += struct.pack("<IQQ", 1, 128, 16) + sub_sha1  # FullDirectoryIndex
    idx += struct.pack("<II", 0, 0)             # EncodedPakEntriesSize=0, LegacyFilesNum=0
    assert len(idx) == 106
    idx += struct.pack("<i", 2) + b"/\x00"      # Exact 6B pad matching Konami's 112B buffer
    assert len(idx) == 112
    idx_sha1 = hashlib.sha1(idx).digest()
    enc_idx = aes_ecb_encrypt(bytes(idx))

    footer = (
        b"\x00" * 16                            # EncryptionKeyGuid (zero)
        + b"\x01"                               # bEncryptedIndex = 1
        + struct.pack("<IIQQ", 0x5A6F12E1, 11, 0, 112)
        + idx_sha1
        + b"\x00" * 160                         # 5 x 32B compression method slots
    )
    pak = enc_idx + enc_sub + enc_sub + footer
    assert len(pak) == 365
    return pak


def build_container_header(container_id: int, sorted_package_ids: Sequence[int]) -> bytes:
    """Build UE 4.26 FIoContainerHeader (chunk type 0x0A) for standalone UTexture2D packages."""
    n = len(sorted_package_ids)
    buf = bytearray()
    # ContainerId(u64), PackageCount(u32), NamesSize(u32=0), NameHashesSize(u32=8),
    # HashAlgId(u64=0x00000000c1640000), PackageIds(TArray<u64>)
    buf += struct.pack("<QIIIQ", container_id, n, 0, 8, 0x00000000C1640000)
    buf += struct.pack("<I", n)
    for pid in sorted_package_ids:
        buf += struct.pack("<Q", pid)
    # StoreEntries byte array: n * 16 bytes -> (ExportCount=1, ExportBundleCount=1, ImportedPackages=(0,0))
    buf += struct.pack("<I", n * 16)
    for _ in range(n):
        buf += struct.pack("<4I", 1, 1, 0, 0)
    # CulturePackageMap (count=0) + PackageRedirects (count=0)
    buf += struct.pack("<II", 0, 0)
    return bytes(buf)


def build_directory_index(mount_point: str, file_entries: Sequence[Tuple[str, int]]) -> bytes:
    """Build UE 4.26 FIoDirectoryIndexResource binary (unencrypted, padded to 16B)."""
    NONE = 0xFFFFFFFF
    strings: List[str] = []
    str_to_idx: Dict[str, int] = {}

    def intern(s: str) -> int:
        if s not in str_to_idx:
            str_to_idx[s] = len(strings)
            strings.append(s)
        return str_to_idx[s]

    # Directory tree: list of [name_idx, first_child, next_sibling, first_file]
    dirs: List[List[int]] = [[NONE, NONE, NONE, NONE]]
    dir_children: Dict[int, Dict[str, int]] = {0: {}}
    files: List[List[int]] = []

    for rel_path, chunk_idx in sorted(file_entries, key=lambda x: x[0]):
        parts = rel_path.split("/")
        cur = 0
        for folder in parts[:-1]:
            if folder not in dir_children[cur]:
                new_idx = len(dirs)
                name_i = intern(folder)
                dirs.append([name_i, NONE, dirs[cur][1], NONE])
                dirs[cur][1] = new_idx
                dir_children[cur][folder] = new_idx
                dir_children[new_idx] = {}
            cur = dir_children[cur][folder]
        fn_i = intern(parts[-1])
        file_idx = len(files)
        files.append([fn_i, dirs[cur][3], chunk_idx])
        dirs[cur][3] = file_idx

    def fstr(s: str) -> bytes:
        b = s.encode("utf-8") + b"\x00"
        return struct.pack("<I", len(b)) + b

    out = bytearray()
    out += fstr(mount_point)
    out += struct.pack("<I", len(dirs))
    for d in dirs:
        out += struct.pack("<4I", *d)
    out += struct.pack("<I", len(files))
    for f in files:
        out += struct.pack("<3I", *f)
    out += struct.pack("<I", len(strings))
    for s in strings:
        out += fstr(s)

    pad = (16 - (len(out) % 16)) % 16
    out += b"\x00" * pad
    return bytes(out)


def build_iostore_v2_encrypted(
    container_name: str,
    mount_point: str,
    assets: Sequence[Tuple[str, bytes, bytes]],  # (rel_uasset_path, chunk_id_12b, uasset_bytes)
    block_size: int = 65536,
) -> Tuple[bytes, bytes, int]:
    """Build UE 4.26 IoStore v2 encrypted (flags=0x0B) .utoc + .ucas matching pc9270 1:1."""
    # Safety check: reject any forbidden ChunkId or duplicate
    seen_cids = set()
    for rel, cid, _ in assets:
        ch = cid.hex()
        assert ch not in FORBIDDEN_CIDS, f"FORBIDDEN CHUNK: {ch} ({FORBIDDEN_CIDS[ch]})"
        assert ch not in seen_cids, f"Duplicate ChunkId: {ch} ({rel})"
        seen_cids.add(ch)

    container_id = cityhash64(container_name.lower().encode("utf-16le"))
    # Sort assets ascending by u64(PackageId), matching pc9270 exactly
    sorted_assets = sorted(assets, key=lambda x: struct.unpack("<Q", x[1][:8])[0])
    sorted_pids = [struct.unpack("<Q", x[1][:8])[0] for x in sorted_assets]

    header_chunk = build_container_header(container_id, sorted_pids)
    header_cid = struct.pack("<Q", container_id) + b"\x00\x00\x00\x0a"

    all_chunks: List[Tuple[Optional[str], bytes, bytes]] = [(None, header_cid, header_chunk)]
    for rel, cid, raw in sorted_assets:
        all_chunks.append((rel, cid, raw))

    chunk_ids: List[bytes] = []
    chunk_locs: List[Tuple[int, int]] = []
    comp_blocks: List[bytes] = []
    chunk_metas: List[bytes] = []
    ucas_parts: List[bytes] = []
    ucas_pos = 0
    virt_pos = 0

    for _rel, cid, raw in all_chunks:
        # Align each chunk to 64 KiB virtual boundary (matching pc9270 exactly)
        assert virt_pos % block_size == 0
        chunk_ids.append(cid)
        chunk_locs.append((virt_pos, len(raw)))
        any_compressed = False

        n_blocks = max(1, (len(raw) + block_size - 1) // block_size)
        for bi in range(n_blocks):
            slice_u = raw[bi * block_size : (bi + 1) * block_size]
            usz = len(slice_u)
            comp = zlib.compress(slice_u, level=9)
            if len(comp) < usz:
                payload = comp
                method = 1  # Zlib
                any_compressed = True
            else:
                payload = slice_u
                method = 0  # None
            csz = len(payload)
            rlen = (csz + 15) & ~15
            padded = payload + b"\x00" * (rlen - csz)
            enc_blk = aes_ecb_encrypt(padded)

            blk_entry = (
                ucas_pos.to_bytes(5, "little")
                + csz.to_bytes(3, "little")
                + usz.to_bytes(3, "little")
                + bytes([method])
            )
            comp_blocks.append(blk_entry)
            ucas_parts.append(enc_blk)
            ucas_pos += len(enc_blk)
            virt_pos += block_size

        # FIoChunkHash: 20B SHA-1(uncompressed) + 12B zero + 1B flags (verified on pc9257..pc9270 & pc0010)
        sha1_20 = hashlib.sha1(raw).digest()
        meta_flag = 0x01 if any_compressed else 0x00
        chunk_metas.append(sha1_20 + b"\x00" * 12 + bytes([meta_flag]))

    # DirectoryIndex (only file chunks 1..N-1)
    dir_plain = build_directory_index(
        mount_point,
        [(rel, ci) for ci, (rel, _, _) in enumerate(all_chunks) if rel is not None],
    )
    dir_enc = aes_ecb_encrypt(dir_plain)

    # Assemble TocHeader (144 B) matching pc9270 1:1
    n_entries = len(all_chunks)
    n_blocks_total = len(comp_blocks)
    toc_hdr = struct.pack(
        "<16sBBHIIIIIIIIIQ16sBBHIQ6Q",
        b"-==--==--==--==-",
        2,                    # Version = 2
        0, 0,                 # Reserved0, Reserved1
        144,                  # TocHeaderSize
        n_entries,            # TocEntryCount
        n_blocks_total,       # TocCompressedBlockEntryCount
        12,                   # TocCompressedBlockEntrySize
        1,                    # CompressionMethodNameCount
        32,                   # CompressionMethodNameLength
        block_size,           # CompressionBlockSize = 65536
        len(dir_enc),         # DirectoryIndexSize
        0,                    # PartitionCount = 0 (matches pc9257..pc9270)
        container_id,         # ContainerId
        b"\x00" * 16,         # EncryptionKeyGuid (zero)
        0x0B,                 # ContainerFlags = Compressed | Encrypted | Indexed
        0, 0, 0,              # Reserved3..5
        0,                    # PartitionSize = 0
        0, 0, 0, 0, 0, 0,     # Reserved6[6]
    )
    assert len(toc_hdr) == 144

    toc_buf = bytearray(toc_hdr)
    for cid in chunk_ids:
        toc_buf.extend(cid)
    for voff, vsz in chunk_locs:
        toc_buf.extend(voff.to_bytes(5, "big") + vsz.to_bytes(5, "big"))
    for blk in comp_blocks:
        toc_buf.extend(blk)
    toc_buf.extend(b"Zlib" + b"\x00" * 28)
    toc_buf.extend(dir_enc)
    for m in chunk_metas:
        toc_buf.extend(m)

    ucas_bytes = b"".join(ucas_parts)
    return bytes(toc_buf), ucas_bytes, container_id


# ---------------------------------------------------------------------------
# AAA UCL / EA FC 25 Broadcast Art Primitives & Real HD Player Cutout Loader
# ---------------------------------------------------------------------------

_PLAYER_CUTOUT_CACHE: Dict[str, Image.Image] = {}
_V47_ART_CACHE: Dict[str, Image.Image] = {}


def load_art(filename: str) -> Image.Image:
    """Load approved AAA art from hayo_v47_art/ first, falling back to hayo_v46_art/."""
    v47_path = V47_ART_DIR / filename
    if v47_path.is_file():
        if filename not in _V47_ART_CACHE:
            _V47_ART_CACHE[filename] = Image.open(v47_path).convert("RGB")
        return _V47_ART_CACHE[filename]
    return art10.load_master_art(filename)


def _rounded_alpha_mask(w: int, h: int, radius: float, inset: int = 0) -> Image.Image:
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle(
        [inset, inset, w - 1 - inset, h - 1 - inset], radius=radius, fill=255
    )
    return m


def _chrome_cyan_vertical_strip(w: int, h: int) -> Image.Image:
    """Metallic Electric-Cyan -> Chrome-Ice -> Matchday-Cobalt border gradient."""
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    stops = np.array([0.0, 0.16, 0.45, 0.78, 1.0], dtype=np.float32)
    r = np.broadcast_to(np.interp(yy, stops, [180, 0, 96, 37, 24]).astype(np.uint8), (h, w))
    g = np.broadcast_to(np.interp(yy, stops, [246, 212, 165, 99, 54]).astype(np.uint8), (h, w))
    b = np.broadcast_to(np.interp(yy, stops, [255, 255, 250, 235, 136]).astype(np.uint8), (h, w))
    a = np.full((h, w), 255, dtype=np.uint8)
    return Image.fromarray(np.dstack([r, g, b, a]), mode="RGBA")


def _draw_chrome_crest(size: int, shadow: bool = True) -> Image.Image:
    return art10.get_chrome_crest_rgba(size=size, shadow=shadow)


def _crop_alpha_tight(img: Image.Image, pad_ratio: float = 0.02) -> Image.Image:
    rgba = img.convert("RGBA")
    arr = np.array(rgba, dtype=np.uint8)
    ys, xs = np.where(arr[:, :, 3] > 14)
    if len(xs) == 0:
        return rgba
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    pw = int(round((x1 - x0) * pad_ratio))
    ph = int(round((y1 - y0) * pad_ratio))
    x0 = max(0, x0 - pw)
    y0 = max(0, y0 - ph)
    x1 = min(rgba.width, x1 + pw)
    y1 = min(rgba.height, y1 + ph)
    return rgba.crop((x0, y0, x1, y1))


def load_mu08_legend_cutout(key: str) -> Image.Image:
    """Load clean 1024x1024 RGBA cutouts of our custom-built MU 07-08 Legends ONLY."""
    if key in _PLAYER_CUTOUT_CACHE:
        return _PLAYER_CUTOUT_CACHE[key]

    mu08_map = {
        "mu_cr7": V47_CUTOUT_DIR / "cr7_56322_rgba.png",
        "mu_evra": V47_CUTOUT_DIR / "evra_56324_rgba.png",
        "mu_vidic": V47_CUTOUT_DIR / "vidic_56325_rgba.png",
        "mu_brown": V47_CUTOUT_DIR / "wes_brown_56326_rgba.png",
        "mu_carrick": V47_CUTOUT_DIR / "carrick_56327_rgba.png",
    }
    if key not in mu08_map:
        raise KeyError(f"Unknown MU 07-08 Legend cutout key: {key}")

    p = mu08_map[key]
    assert p.is_file(), f"Missing MU 07-08 Legend cutout: {p}"
    img = Image.open(p).convert("RGBA")
    out = _crop_alpha_tight(img, pad_ratio=0.01)
    _PLAYER_CUTOUT_CACHE[key] = out
    return out


def composite_player_cutout(
    canvas: Image.Image,
    player_key: str,
    cx: float,
    y_top: float,
    target_h: float,
    rim_rgb: Tuple[int, int, int] = (180, 224, 255),
    rim_strength: float = 0.48,
    bottom_fade_frac: float = 0.32,
    cool_grade: float = 0.14,
    flip_x: bool = False,
    opacity: float = 1.0,
    backlight_alpha: int = 44,
    brightness: float = 1.0,
) -> None:
    """Composite a custom MU 07-08 Legend cutout with unified stadium night lighting & soft dissolve."""
    src = load_mu08_legend_cutout(player_key)
    if flip_x:
        src = src.transpose(Image.Transpose.FLIP_LEFT_RIGHT)

    scale = target_h / max(1.0, float(src.height))
    tw = max(8, int(round(src.width * scale)))
    th = max(8, int(round(src.height * scale)))
    rs = src.resize((tw, th), Image.Resampling.LANCZOS)

    arr = np.array(rs, dtype=np.float32)
    rgb = arr[:, :, :3] * float(brightness)
    alpha = arr[:, :, 3] / 255.0

    # 1. Unified stadium night harmony (gentle midnight-navy shadow floor, preserve rich MU crimson!)
    lum = (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]) / 255.0
    shadow_w = np.clip(1.0 - lum, 0.0, 1.0) ** 1.45 * cool_grade
    tint_rgb = np.array([12.0, 28.0, 68.0], dtype=np.float32)[None, None, :]
    rgb = rgb * (1.0 - shadow_w[:, :, None]) + tint_rgb * shadow_w[:, :, None]
    rgb = np.clip((rgb - 122.0) * 1.06 + 122.0, 0.0, 255.0)

    # 2. Directional stadium key/rim-light strictly along outer silhouette edge (head & shoulders)
    a_u8 = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
    k_sz = max(5, int(round(min(tw, th) * 0.020)) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k_sz, k_sz))
    eroded = cv2.erode(a_u8, kernel, iterations=1).astype(np.float32) / 255.0
    edge = np.clip(alpha - eroded, 0.0, 1.0)
    edge = cv2.GaussianBlur(edge, (0, 0), sigmaX=max(1.4, min(tw, th) * 0.007)) * alpha
    yy_n = np.linspace(0.0, 1.0, th, dtype=np.float32)[:, None]
    rim_v = np.clip(1.15 - yy_n * 0.65, 0.25, 1.15)
    rim_w = np.clip(edge * rim_strength * rim_v, 0.0, 0.78)
    rim_col = np.array(rim_rgb, dtype=np.float32)[None, None, :]
    rgb = np.clip(rgb + rim_col * rim_w[:, :, None], 0.0, 255.0)

    # 3. Smooth lower chest dissolve so torso portraits blend invisibly into stadium mist
    if bottom_fade_frac > 0.0:
        fade_t = np.clip((yy_n - (1.0 - bottom_fade_frac)) / max(1e-4, bottom_fade_frac), 0.0, 1.0)
        # Smoothstep curve for zero visible horizon band
        smooth = fade_t * fade_t * (3.0 - 2.0 * fade_t)
        alpha = alpha * (1.0 - smooth)

    alpha = np.clip(alpha * opacity, 0.0, 1.0)
    cutout = Image.fromarray(
        np.dstack([rgb.astype(np.uint8), (alpha * 255.0).astype(np.uint8)]), mode="RGBA"
    )

    px = int(round(cx - tw * 0.5))
    py = int(round(y_top))
    W, H = canvas.size

    # 4. Subtle stadium backlight halo + soft grounding shadow
    if backlight_alpha > 0:
        glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        gr_x = tw * 0.62
        gr_y = th * 0.50
        gcy = py + th * 0.40
        ImageDraw.Draw(glow).ellipse(
            [cx - gr_x, gcy - gr_y, cx + gr_x, gcy + gr_y],
            fill=(rim_rgb[0], rim_rgb[1], rim_rgb[2], backlight_alpha),
        )
        glow = glow.filter(ImageFilter.GaussianBlur(radius=max(12.0, min(tw, th) * 0.16)))
        canvas.alpha_composite(glow)

    sh_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh_core = Image.new("RGBA", (tw, th), (2, 7, 18, 165))
    sh_core.putalpha(cutout.getchannel("A"))
    sh_layer.paste(sh_core, (px, py + max(4, int(th * 0.015))), sh_core)
    sh_layer = sh_layer.filter(ImageFilter.GaussianBlur(radius=max(5.0, min(tw, th) * 0.032)))
    canvas.alpha_composite(sh_layer)

    fg_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    fg_layer.paste(cutout, (px, py), cutout)
    canvas.alpha_composite(fg_layer)


def _apply_broadcast_card_grade(
    photo: Image.Image,
    accent_rgb: Tuple[int, int, int] = CYAN_ELECTRIC,
    darken_bottom: float = 0.78,
    bottom_start: float = 0.56,
    desaturate: float = 0.0,
    brightness: float = 1.0,
    contrast: float = 1.06,
    prism_corner: int = 0,
) -> Image.Image:
    """Apply cohesive UCL / EA FC 25 broadcast color polish, prism glass sheen, and bottom shade."""
    img = photo.convert("RGB")
    if desaturate > 0.0:
        img = ImageEnhance.Color(img).enhance(max(0.0, 1.0 - desaturate))
    if brightness != 1.0:
        img = ImageEnhance.Brightness(img).enhance(brightness)
    if contrast != 1.0:
        img = ImageEnhance.Contrast(img).enhance(contrast)

    W, H = img.size
    arr = np.array(img, dtype=np.float32)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    xn = xx / max(W - 1, 1)
    yn = yy / max(H - 1, 1)

    # Subtle cool midnight-navy shadow alignment
    navy_f = np.array(NAVY_DEEP, dtype=np.float32)[None, None, :]

    # Smooth bottom 32..40% readability fade into #040A18 so UE4 white card labels pop crisply
    if darken_bottom > 0.0:
        bt = np.clip((yn - bottom_start) / max(0.05, 1.0 - bottom_start), 0.0, 1.0)
        bf = darken_bottom * (bt ** 1.45)
        arr = arr * (1.0 - bf[:, :, None]) + navy_f * bf[:, :, None]

    # Subtle edge vignette for depth
    vr = np.hypot((xn - 0.5) * 1.15, (yn - 0.44) * 1.05)
    vig = np.clip(1.0 - 0.26 * (vr ** 2.1), 0.70, 1.0)
    arr = arr * vig[:, :, None] + navy_f * (1.0 - vig[:, :, None]) * 0.55

    # Whisper-subtle directional accent rim bloom at top edge
    top_bloom = np.exp(-(((xn - (0.28 + 0.44 * (prism_corner % 2))) / 0.42) ** 2 + (yn / 0.30) ** 2))
    arr[:, :, 0] = np.clip(arr[:, :, 0] + top_bloom * accent_rgb[0] * 0.09, 0, 255)
    arr[:, :, 1] = np.clip(arr[:, :, 1] + top_bloom * accent_rgb[1] * 0.09, 0, 255)
    arr[:, :, 2] = np.clip(arr[:, :, 2] + top_bloom * accent_rgb[2] * 0.09, 0, 255)

    out = Image.fromarray(
        np.dstack([arr.astype(np.uint8), np.full((H, W), 255, dtype=np.uint8)]), mode="RGBA"
    )

    # Subtle EA FC / UCL diagonal glass prism corner facet sheen
    if prism_corner >= 0:
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        if prism_corner % 2 == 0:
            d.polygon([(W * 0.62, 0), (W, 0), (W, H * 0.24)], fill=(accent_rgb[0], accent_rgb[1], accent_rgb[2], 18))
            d.line([(W * 0.62, 0), (W, H * 0.24)], fill=(216, 238, 255, 42), width=2)
        else:
            d.polygon([(0, 0), (W * 0.36, 0), (0, H * 0.22)], fill=(accent_rgb[0], accent_rgb[1], accent_rgb[2], 18))
            d.line([(W * 0.36, 0), (0, H * 0.22)], fill=(216, 238, 255, 42), width=2)
        out = Image.alpha_composite(out, ov)
    return out


# ---------------------------------------------------------------------------
# Group 1: Universal Chrome Generators
# ---------------------------------------------------------------------------

def render_bg_common(w: int, h: int) -> Image.Image:
    """Universal AAA elevated night stadium bokeh + prism glass backdrop (harmonized 1:1 with pc0010)."""
    return art10.render_bg_common(w, h, calm_center=0.42)


def render_footer_btn_navi() -> Image.Image:
    """276x28 sleek midnight-glass + electric-cyan chamfered < Back bar."""
    ss = 3
    W, H = 276 * ss, 28 * ss
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rad = H * 0.44
    box = [3, 3, W - 4, H - 4]

    # Frosted midnight-cobalt broadcast glass interior
    yy = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    xx = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]
    r = np.clip((16.0 * (1 - yy) + 6.0 * yy) + np.exp(-((xx / 0.22) ** 2)) * 8.0, 0, 255).astype(np.uint8)
    g = np.clip((38.0 * (1 - yy) + 15.0 * yy) + np.exp(-((xx / 0.22) ** 2)) * 46.0, 0, 255).astype(np.uint8)
    b = np.clip((82.0 * (1 - yy) + 34.0 * yy) + np.exp(-((xx / 0.22) ** 2)) * 66.0, 0, 255).astype(np.uint8)
    fill = Image.fromarray(np.dstack([r, g, b, np.full((H, W), 242, dtype=np.uint8)]), mode="RGBA")
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=rad, fill=255)
    fill.putalpha(Image.fromarray(np.minimum(np.array(fill.getchannel("A")), np.array(mask)), mode="L"))
    canvas = Image.alpha_composite(canvas, fill)

    # Diagonal cyan broadcast glass sheen accent on left
    sheen = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(sheen)
    sd.polygon([(0, 0), (W * 0.16, 0), (W * 0.11, H), (0, H)], fill=(0, 212, 255, 58))
    sd.polygon([(W * 0.18, 0), (W * 0.21, 0), (W * 0.16, H), (W * 0.13, H)], fill=(180, 236, 255, 36))
    sheen.putalpha(Image.fromarray(np.minimum(np.array(sheen.getchannel("A")), np.array(mask)), mode="L"))
    canvas = Image.alpha_composite(canvas, sheen)

    # Crisp electric-cyan to chrome rim + bright ice-white top specular lip
    rim = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rim)
    rd.rounded_rectangle(box, radius=rad, outline=(56, 189, 248, 242), width=4)
    rd.line([(int(rad), 4), (W - int(rad), 4)], fill=(238, 248, 255, 225), width=3)
    canvas = Image.alpha_composite(canvas, rim)
    return canvas.resize((276, 28), Image.Resampling.LANCZOS)


def render_footer_action_pill(variant: str) -> Image.Image:
    """32x32 9-slice footer button pill (rendered at 4x SSAA; caller builds all 6 mips!)."""
    W = H = 128
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    pad = 12
    box = [pad, pad, W - 1 - pad, H - 1 - pad]
    rad = 36

    if variant == "action":
        sh = Image.new("L", (W, H), 0)
        ImageDraw.Draw(sh).rounded_rectangle([pad - 2, pad, W - pad + 1, H - pad + 3], radius=rad, fill=148)
        sh = sh.filter(ImageFilter.GaussianBlur(radius=5))
        sh_img = Image.new("RGBA", (W, H), (2, 7, 18, 255))
        sh_img.putalpha(sh)
        canvas = Image.alpha_composite(canvas, sh_img)
        fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(fg)
        d.rounded_rectangle(box, radius=rad, fill=(9, 20, 42, 244), outline=(140, 208, 250, 232), width=4)
        canvas = Image.alpha_composite(canvas, fg)
    elif variant == "inactive":
        fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(fg)
        d.rounded_rectangle(box, radius=rad, fill=(16, 26, 46, 198), outline=(56, 82, 126, 148), width=3)
        canvas = Image.alpha_composite(canvas, fg)
    elif variant == "touch":
        fg = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(fg)
        d.rounded_rectangle(box, radius=rad, fill=(0, 184, 245, 118), outline=(218, 244, 255, 242), width=4)
        canvas = Image.alpha_composite(canvas, fg)
    else:
        raise ValueError(variant)
    return canvas.resize((32, 32), Image.Resampling.LANCZOS)


def render_user_banner_00001() -> Image.Image:
    """512x160 Champions stadium (art_09) + diagonal cobalt glass slash + 3D chrome crest."""
    W, H = 512, 160
    src = art10.load_master_art("art_09_banner_legends_stadium_16x9.jpg")
    bg = art10.fit_cover(src, W, H, focus_x=0.72, focus_y=0.52).convert("RGBA")

    # Smooth left-side dark-navy glass vignette for crest & username legibility
    arr = np.array(bg, dtype=np.float32)
    xn = np.linspace(0.0, 1.0, W, dtype=np.float32)[None, :]
    left_v = np.clip((0.58 - xn) / 0.58, 0.0, 1.0) ** 1.35 * 0.78
    navy_f = np.array(NAVY_DEEP, dtype=np.float32)[None, None, :]
    arr[:, :, :3] = arr[:, :, :3] * (1.0 - left_v[:, :, None]) + navy_f * left_v[:, :, None]
    bg = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGBA")

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)
    # Sleek translucent cobalt-glass & electric-cyan broadcast diagonal slashes
    d.polygon([(W * 0.42, 0), (W * 0.51, 0), (W * 0.37, H), (W * 0.28, H)], fill=(29, 78, 216, 78))
    d.polygon([(W * 0.515, 0), (W * 0.532, 0), (W * 0.392, H), (W * 0.375, H)], fill=(0, 212, 255, 190))
    d.polygon([(W * 0.555, 0), (W * 0.566, 0), (W * 0.426, H), (W * 0.415, H)], fill=(216, 236, 255, 105))
    d.line([(0, 1), (W, 1)], fill=(140, 222, 255, 225), width=2)
    d.line([(0, H - 2), (W, H - 2)], fill=(37, 99, 235, 185), width=2)

    crest = _draw_chrome_crest(104, shadow=True)
    ov.alpha_composite(crest, (24 - (crest.width - 104) // 2, (H - crest.height) // 2))
    return Image.alpha_composite(bg, ov)


# ---------------------------------------------------------------------------
# Group 2: Home Screen Bottom Dock Tiles (6/6, 204x140 alpha — EA FC / UCL Frosted Glass)
# ---------------------------------------------------------------------------

def _draw_dock_glyph_white(d: ImageDraw.ImageDraw, kind: str, cx: float, cy: float, s: float) -> None:
    """Draw razor-clean pure ice-white minimalist sports glyphs (no cluttered clipart!)."""
    white = (244, 249, 255, 255)
    cut = (9, 24, 58, 255)

    if kind == "Match":
        # Clean minimalist geometric football icon (crisp white ball + clean pentagon cutouts)
        r = s * 0.44
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=white)
        pr = r * 0.40
        pent = [
            (cx + pr * math.sin(2 * math.pi * i / 5), cy - pr * math.cos(2 * math.pi * i / 5))
            for i in range(5)
        ]
        d.polygon(pent, fill=cut)
        for i in range(5):
            ang = 2 * math.pi * i / 5
            x1, y1 = pent[i]
            x2 = cx + r * 0.86 * math.sin(ang)
            y2 = cy - r * 0.86 * math.cos(ang)
            d.line([(x1, y1), (x2, y2)], fill=cut, width=max(5, int(round(s * 0.032))))
            ang_l = ang - 0.27
            ang_r = ang + 0.27
            d.polygon([
                (cx + r * 0.78 * math.sin(ang), cy - r * 0.78 * math.cos(ang)),
                (cx + r * 1.04 * math.sin(ang_l), cy - r * 1.04 * math.cos(ang_l)),
                (cx + r * 1.04 * math.sin(ang_r), cy - r * 1.04 * math.cos(ang_r)),
            ], fill=cut)

    elif kind == "MyTeam":
        # Clean minimalist club shield + white player silhouette inside
        sw, sh = s * 0.68, s * 0.82
        pts = [
            (cx, cy - sh * 0.50),
            (cx + sw * 0.50, cy - sh * 0.34),
            (cx + sw * 0.44, cy + sh * 0.14),
            (cx, cy + sh * 0.50),
            (cx - sw * 0.44, cy + sh * 0.14),
            (cx - sw * 0.50, cy - sh * 0.34),
        ]
        # Inset shield cutout
        in_pts = [(cx + (px - cx) * 0.76, cy + (py - cy) * 0.76) for px, py in pts]
        d.polygon(pts, fill=white)
        d.polygon(in_pts, fill=cut)
        hr = s * 0.125
        d.ellipse([cx - hr, cy - s * 0.16 - hr, cx + hr, cy - s * 0.16 + hr], fill=white)
        d.pieslice([cx - s * 0.21, cy - s * 0.01, cx + s * 0.21, cy + s * 0.36], start=180, end=360, fill=white)

    elif kind == "Contract":
        # Crisp white player silhouette + clean (+) badge
        px = cx - s * 0.10
        hr = s * 0.175
        d.ellipse([px - hr, cy - s * 0.21 - hr, px + hr, cy - s * 0.21 + hr], fill=white)
        d.rounded_rectangle([px - s * 0.30, cy + s * 0.01, px + s * 0.20, cy + s * 0.34], radius=s * 0.14, fill=white)
        bx, by, br = cx + s * 0.25, cy + s * 0.16, s * 0.21
        d.ellipse([bx - br - 7, by - br - 7, bx + br + 7, by + br + 7], fill=cut)
        d.ellipse([bx - br, by - br, bx + br, by + br], fill=white)
        arm = br * 0.52
        pw = max(6, int(round(s * 0.044)))
        d.line([(bx - arm, by), (bx + arm, by)], fill=cut, width=pw)
        d.line([(bx, by - arm), (bx, by + arm)], fill=cut, width=pw)

    elif kind == "Objective":
        # Clean minimalist championship ribbon medal with 5-point star cutout
        d.polygon([
            (cx - s * 0.24, cy - s * 0.42), (cx - s * 0.04, cy - s * 0.42),
            (cx - s * 0.02, cy - s * 0.07), (cx - s * 0.16, cy - s * 0.07),
        ], fill=white)
        d.polygon([
            (cx + s * 0.04, cy - s * 0.42), (cx + s * 0.24, cy - s * 0.42),
            (cx + s * 0.16, cy - s * 0.07), (cx + s * 0.02, cy - s * 0.07),
        ], fill=white)
        mr = s * 0.28
        my = cy + s * 0.14
        d.ellipse([cx - mr - 7, my - mr - 7, cx + mr + 7, my + mr + 7], fill=cut)
        d.ellipse([cx - mr, my - mr, cx + mr, my + mr], fill=white)
        star = [
            (cx + mr * (0.64 if i % 2 == 0 else 0.28) * math.cos(math.radians(-90 + i * 36)),
             my + mr * (0.64 if i % 2 == 0 else 0.28) * math.sin(math.radians(-90 + i * 36)))
            for i in range(10)
        ]
        d.polygon(star, fill=cut)

    elif kind == "MiniGame":
        # Sleek isometric corner flag on diamond base
        by = cy + s * 0.22
        d.polygon([
            (cx, by - s * 0.14), (cx + s * 0.34, by + s * 0.04),
            (cx, by + s * 0.20), (cx - s * 0.34, by + s * 0.04),
        ], fill=white)
        fx = cx - s * 0.05
        d.line([(fx, by + s * 0.02), (fx, cy - s * 0.39)], fill=white, width=max(7, int(round(s * 0.044))))
        d.polygon([
            (fx + 2, cy - s * 0.39),
            (fx + s * 0.36, cy - s * 0.22),
            (fx + 2, cy - s * 0.06),
        ], fill=white)

    elif kind == "Pass":
        # Sleek Match Pass crown + base bar
        cw, ch = s * 0.68, s * 0.43
        y0 = cy - ch * 0.56
        y1 = cy + ch * 0.52
        pts = [
            (cx - cw * 0.48, y1),
            (cx - cw * 0.54, y0 + ch * 0.14),
            (cx - cw * 0.22, cy - ch * 0.02),
            (cx, y0 - ch * 0.10),
            (cx + cw * 0.22, cy - ch * 0.02),
            (cx + cw * 0.54, y0 + ch * 0.14),
            (cx + cw * 0.48, y1),
        ]
        d.polygon(pts, fill=white)
        d.rounded_rectangle([cx - cw * 0.48, y1 + s * 0.045, cx + cw * 0.48, y1 + s * 0.125], radius=s * 0.04, fill=white)
        dr = s * 0.068
        d.polygon([(cx, cy + ch * 0.12 - dr), (cx + dr, cy + ch * 0.12), (cx, cy + ch * 0.12 + dr), (cx - dr, cy + ch * 0.12)], fill=cut)


def render_home_dock_tile(kind: str) -> Image.Image:
    """204x140 alpha Home bottom dock tile — Luminous Midnight-Cobalt Frosted Glass + Cyan Rim."""
    ss = 3
    W, H = 204 * ss, 140 * ss
    rad = 22 * ss
    pad = 2 * ss
    box = [pad, pad, W - 1 - pad, H - 1 - pad]

    # Rich midnight-cobalt frosted glass (#0B1E46 -> #050D22) with luminous cobalt-cyan internal glow
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    xn = xx / max(W - 1, 1)
    yn = yy / max(H - 1, 1)

    # Vertical midnight-cobalt base
    r = 12.0 * (1.0 - yn) + 4.0 * yn
    g = 34.0 * (1.0 - yn) + 12.0 * yn
    b = 84.0 * (1.0 - yn) + 34.0 * yn

    # Internal radial matchday-cobalt glow behind glyph + top-right electric-cyan flare
    center_glow = np.exp(-(((xn - 0.50) / 0.46) ** 2 + ((yn - 0.46) / 0.50) ** 2))
    tr_flare = np.exp(-(((xn - 0.90) / 0.24) ** 2 + ((yn - 0.12) / 0.30) ** 2))
    r += center_glow * 14.0 + tr_flare * 18.0
    g += center_glow * 46.0 + tr_flare * 116.0
    b += center_glow * 124.0 + tr_flare * 165.0

    # Subtle diagonal glass reflection band across upper-left to mid-right
    diag_band = np.exp(-(((xn * 0.62 + yn * 0.78 - 0.42) / 0.16) ** 2)) * (1.0 - yn * 0.55)
    r += diag_band * 16.0
    g += diag_band * 28.0
    b += diag_band * 48.0

    bg = Image.fromarray(
        np.dstack([
            np.clip(r, 0, 255).astype(np.uint8),
            np.clip(g, 0, 255).astype(np.uint8),
            np.clip(b, 0, 255).astype(np.uint8),
            np.full((H, W), 255, dtype=np.uint8),
        ]),
        mode="RGBA",
    )

    # Subtle frosted prism glass facet + starlight corner glint in upper-right
    glass = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glass)
    gd.polygon([(W * 0.60, 0), (W, 0), (W, H * 0.56)], fill=(56, 189, 248, 28))
    gd.line([(W * 0.60, 0), (W, H * 0.56)], fill=(186, 238, 255, 72), width=3)
    # 4-point subtle starlight flare at top-right prism corner
    sx, sy = W * 0.87, H * 0.17
    gd.polygon([(sx, sy - 22), (sx + 5, sy - 5), (sx + 22, sy), (sx + 5, sy + 5), (sx, sy + 22), (sx - 5, sy + 5), (sx - 22, sy), (sx - 5, sy - 5)], fill=(224, 248, 255, 165))
    bg = Image.alpha_composite(bg, glass)

    # Apply rounded-rect alpha mask
    mask = _rounded_alpha_mask(W, H, radius=rad, inset=pad)
    bg.putalpha(mask)

    # Crisp 2px electric-cyan -> cobalt-chrome rounded border + specular top edge
    border_mask = Image.new("L", (W, H), 0)
    bmd = ImageDraw.Draw(border_mask)
    bmd.rounded_rectangle(box, radius=rad, fill=255)
    bw = 6  # 2px at 3x SSAA
    bmd.rounded_rectangle([pad + bw, pad + bw, W - 1 - pad - bw, H - 1 - pad - bw], radius=max(6, rad - bw), fill=0)
    rim_grad = _chrome_cyan_vertical_strip(W, H)
    rim_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rim_layer.paste(rim_grad, (0, 0), border_mask)
    bg = Image.alpha_composite(bg, rim_layer)

    glint = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glint).line([(pad + rad, pad + 3), (W - pad - rad, pad + 3)], fill=(238, 250, 255, 240), width=4)
    bg = Image.alpha_composite(bg, glint)

    # Crisp pure-white sports glyph with soft deep-navy drop shadow
    glyph_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    _draw_dock_glyph_white(ImageDraw.Draw(glyph_layer), kind, W * 0.50, H * 0.50, min(W, H) * 0.66)

    sh_a = glyph_layer.getchannel("A").filter(ImageFilter.GaussianBlur(radius=9))
    sh_arr = (np.array(sh_a, dtype=np.float32) * 0.62).astype(np.uint8)
    sh = Image.new("RGBA", (W, H), (2, 7, 20, 255))
    sh.putalpha(Image.fromarray(sh_arr, mode="L"))
    sh_shift = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh_shift.paste(sh, (0, 7), sh)
    sh_shift.putalpha(Image.fromarray(np.minimum(np.array(sh_shift.getchannel("A")), np.array(mask)), mode="L"))
    bg = Image.alpha_composite(bg, sh_shift)
    bg = Image.alpha_composite(bg, glyph_layer)

    return bg.resize((204, 140), Image.Resampling.LANCZOS)


# ---------------------------------------------------------------------------
# Group 3: ALL 7 *_BlackGradation Card Frames (356x532 Main + 356x256 Sub)
# ---------------------------------------------------------------------------

def render_black_gradation(w: int, h: int) -> Image.Image:
    """Razor-crisp 2px Chrome-to-Electric-Cyan border + smooth #040A18 bottom readability fade."""
    ss = 2
    W, H = w * ss, h * ss
    rad = 18 * ss
    pad = 1 * ss
    box = [pad, pad, W - 1 - pad, H - 1 - pad]

    yy = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
    start_y = 0.50 if h > 300 else 0.40
    t = np.clip((yy - start_y) / (1.0 - start_y), 0.0, 1.0)
    alpha_grad = np.broadcast_to((232.0 * (t ** 1.50)).astype(np.uint8), (H, W))
    top_t = np.clip((0.12 - yy) / 0.12, 0.0, 1.0)
    alpha_top = np.broadcast_to((52.0 * (top_t ** 1.8)).astype(np.uint8), (H, W))
    alpha_vig = np.maximum(alpha_grad, alpha_top)

    mask = _rounded_alpha_mask(W, H, radius=rad, inset=pad)
    vig = Image.new("RGBA", (W, H), (*NAVY_DEEP, 255))
    vig.putalpha(Image.fromarray(np.minimum(alpha_vig, np.array(mask)), mode="L"))

    # Razor-crisp 2px silver-chrome -> electric-cyan -> cobalt rounded outline
    border_mask = Image.new("L", (W, H), 0)
    bd = ImageDraw.Draw(border_mask)
    bd.rounded_rectangle(box, radius=rad, fill=255)
    bw = 4  # exact 2.0px after 2x downsample
    bd.rounded_rectangle([pad + bw, pad + bw, W - 1 - pad - bw, H - 1 - pad - bw], radius=max(4, rad - bw), fill=0)

    rim_grad = _chrome_cyan_vertical_strip(W, H)
    border_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    border_layer.paste(rim_grad, (0, 0), border_mask)

    glint = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(glint).line([(rad + 8, pad + 2), (W - rad - 8, pad + 2)], fill=(238, 250, 255, 240), width=3)
    out = Image.alpha_composite(vig, border_layer)
    out = Image.alpha_composite(out, glint)
    return out.resize((w, h), Image.Resampling.LANCZOS)


# ---------------------------------------------------------------------------
# Group 4: ALL 32 ModeMainMenu / TopMenu Cards (100% Full-Bleed Photo + Real HD Players!)
# ---------------------------------------------------------------------------

def render_photo_card(
    w: int,
    h: int,
    art_file: str,
    focus_xy: Tuple[float, float] = (0.5, 0.5),
    zoom: float = 1.0,
    accent_rgb: Tuple[int, int, int] = CYAN_ELECTRIC,
    players: Optional[Sequence[Tuple[str, float, float, float, bool, float]]] = None,
    crest_overlay: Optional[Tuple[float, float, float, float]] = None,
    desaturate: float = 0.0,
    brightness: float = 1.0,
    blur_radius: float = 0.0,
    prism_corner: int = 0,
) -> Image.Image:
    """Render a full-bleed photographic 356x532 Main or 356x256 Sub card (ZERO clipart!).

    players: list of (player_key, cx_frac, y_top_frac, height_frac, flip_x, opacity)
    crest_overlay: optional (cx_frac, cy_frac, size_frac_of_min, opacity)
    """
    ss = 2
    W, H = w * ss, h * ss
    is_sub = h < 300

    src = load_art(art_file)
    # Exact aspect-preserving crop centered on (focus_x, focus_y) in source coordinates!
    iw, ih = src.size
    target_ar = W / float(H)
    src_ar = iw / float(ih)
    if src_ar > target_ar:
        # Source is wider than target: full height / zoom, width derived from target_ar
        ch = max(64.0, ih / max(1.0, zoom))
        cw = ch * target_ar
    else:
        # Source is taller than target: full width / zoom, height derived from target_ar
        cw = max(64.0, iw / max(1.0, zoom))
        ch = cw / target_ar
    cw = min(float(iw), cw)
    ch = min(float(ih), ch)
    cx_s = iw * float(np.clip(focus_xy[0], 0.0, 1.0))
    cy_s = ih * float(np.clip(focus_xy[1], 0.0, 1.0))
    x0 = max(0.0, min(iw - cw, cx_s - cw * 0.5))
    y0 = max(0.0, min(ih - ch, cy_s - ch * 0.5))
    photo = src.crop((int(round(x0)), int(round(y0)), int(round(x0 + cw)), int(round(y0 + ch)))).resize(
        (W, H), Image.Resampling.LANCZOS
    )

    if blur_radius > 0.0:
        photo = photo.filter(ImageFilter.GaussianBlur(radius=blur_radius))

    canvas = _apply_broadcast_card_grade(
        photo,
        accent_rgb=accent_rgb,
        darken_bottom=0.80 if not is_sub else 0.78,
        bottom_start=0.58 if not is_sub else 0.50,
        desaturate=desaturate,
        brightness=brightness,
        contrast=1.08 if desaturate == 0.0 else 0.96,
        prism_corner=prism_corner,
    )

    # Optional custom MU 07-08 Legend cutout(s) with unified stadium night lighting & smooth chest dissolve
    if players:
        for pitem in players:
            pkey, pcx, py_top, ph_frac, pflip, popac = pitem[:6]
            p_fade = float(pitem[6]) if len(pitem) > 6 else (0.20 if pkey == "mu_cr7" else 0.34)
            p_bri = float(pitem[7]) if len(pitem) > 7 else (0.94 if popac < 0.96 else 1.0)
            composite_player_cutout(
                canvas,
                player_key=pkey,
                cx=W * pcx,
                y_top=H * py_top,
                target_h=H * ph_frac,
                rim_rgb=accent_rgb,
                rim_strength=0.46 if popac > 0.95 else 0.34,
                bottom_fade_frac=p_fade,
                cool_grade=0.14 if popac > 0.95 else 0.22,
                flip_x=pflip,
                opacity=popac,
                backlight_alpha=46 if popac > 0.95 else 20,
                brightness=p_bri,
            )

    # Optional 3D chrome starball crest emblem
    if crest_overlay is not None:
        ccx, ccy, cfrac, copac = crest_overlay
        csz = int(round(min(W, H) * cfrac))
        crest = _draw_chrome_crest(csz, shadow=(copac > 0.7))
        if copac < 0.99:
            arr_c = np.array(crest, dtype=np.float32)
            arr_c[:, :, 3] *= copac
            crest = Image.fromarray(arr_c.astype(np.uint8), mode="RGBA")
        # Subtle cyan halo behind bright crests
        if copac > 0.75:
            gl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            gr = csz * 0.72
            ImageDraw.Draw(gl).ellipse(
                [W * ccx - gr, H * ccy - gr, W * ccx + gr, H * ccy + gr],
                fill=(accent_rgb[0], accent_rgb[1], accent_rgb[2], 42),
            )
            gl = gl.filter(ImageFilter.GaussianBlur(radius=csz * 0.28))
            canvas = Image.alpha_composite(canvas, gl)
        canvas.alpha_composite(
            crest,
            (int(round(W * ccx - crest.width * 0.5)), int(round(H * ccy - crest.height * 0.5))),
        )

    # Re-apply subtle bottom-32% midnight readability veil over player legs/torso so UE4 text pops 100%
    if players:
        yy = np.linspace(0.0, 1.0, H, dtype=np.float32)[:, None]
        st = 0.64 if not is_sub else 0.56
        bt = np.clip((yy - st) / (1.0 - st), 0.0, 1.0)
        va = np.broadcast_to((218.0 * (bt ** 1.45)).astype(np.uint8), (H, W))
        veil = Image.new("RGBA", (W, H), (*NAVY_DEEP, 255))
        veil.putalpha(Image.fromarray(va, mode="L"))
        canvas = Image.alpha_composite(canvas, veil)

    # Exact rounded-rect alpha silhouette matching *_BlackGradation
    mask = _rounded_alpha_mask(W, H, radius=18 * ss, inset=1 * ss)
    canvas.putalpha(mask)
    return canvas.resize((w, h), Image.Resampling.LANCZOS)


def render_lock_icon() -> Image.Image:
    """72x72 brushed chrome & electric-cyan glass padlock icon for ModeMainMenuMatch_Img_Lock."""
    W = H = 144
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    cx, cy = W * 0.5, H * 0.54
    d.arc([cx - 24, cy - 52, cx + 24, cy - 4], start=180, end=360, fill=CHROME_LIGHT + (255,), width=9)
    d.rounded_rectangle(
        [cx - 34, cy - 18, cx + 34, cy + 36],
        radius=10,
        fill=(10, 22, 46, 245),
        outline=CYAN_ELECTRIC + (255,),
        width=5,
    )
    d.ellipse([cx - 7, cy + 1, cx + 7, cy + 15], fill=ICE_SILVER + (255,))
    return canvas.resize((72, 72), Image.Resampling.LANCZOS)


# ---------------------------------------------------------------------------
# Group 5: Game Plan / Squad Pitch (6 assets — Exact pc7000 LEFT-HALF Geometry!)
# ---------------------------------------------------------------------------

def _render_left_half_pitch_lines(
    w: int,
    h: int,
    line_rgb: Tuple[int, int, int],
    glow_rgb: Tuple[int, int, int],
    *,
    x_left: float,
    y_bot: float,
    y_half: float,
    r_center: float,
    x_pen: float,
    y_pen_top: float,
    x_six: float,
    y_six_top: float,
    y_pen_spot: float,
    r_pen_arc: float,
    core_lw: float,
    glow_lw: float,
    glow_blur: float,
    glow_alpha: int = 105,
) -> Image.Image:
    """Render ONLY the LEFT HALF of a symmetrical football half-pitch matching pc7000 1:1.

    UE4 horizontally mirrors GamePlanCustomPitchFrame{,_Offense,_Defense} (432x856) and
    GamePlanCustomPitch (232x464) across their right edge (x = w - 1) to draw the full
    symmetrical pitch. Rendering on a full 2*w symmetric canvas centered at cx = w and
    cropping [0..w] guarantees:
      - Zero vertical center bar along x = w - 1
      - Exact 90-degree tangents where center circle & penalty arc cross x = w - 1
      - Perfectly symmetric anti-aliasing & subtle glow across the horizontal mirror seam.
    """
    ss = 2
    W, H = w * ss, h * ss
    FW = W * 2
    cx = float(W)  # Exact axis of horizontal mirror symmetry (right edge of left half)

    xl = x_left * ss
    xr = FW - xl
    yb = y_bot * ss
    yh = y_half * ss
    rc = r_center * ss
    xp = x_pen * ss
    xpr = FW - xp
    ypt = y_pen_top * ss
    xs = x_six * ss
    xsr = FW - xs
    yst = y_six_top * ss
    yspot = y_pen_spot * ss
    rp = r_pen_arc * ss

    # Compute exact angular span of penalty arc strictly above y_pen_top (PIL: 0=east, 270=north)
    sin_a = max(-1.0, min(1.0, (yspot - ypt) / max(1.0, rp)))
    deg = math.degrees(math.asin(sin_a))
    arc_start = 180.0 + deg
    arc_end = 360.0 - deg

    canvas = Image.new("RGBA", (FW, H), (0, 0, 0, 0))
    for pass_i in range(2):
        layer = Image.new("RGBA", (FW, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        lw = max(2, int(round((glow_lw if pass_i == 0 else core_lw) * ss)))
        col = glow_rgb + (glow_alpha,) if pass_i == 0 else line_rgb + (250,)

        # Left & symmetric right touchlines (open at y=0, continuing past halfway line as in pc7000)
        d.line([(xl, 0), (xl, yb)], fill=col, width=lw)
        d.line([(xr, 0), (xr, yb)], fill=col, width=lw)
        # Bottom goal line
        d.line([(xl - lw * 0.5, yb), (xr + lw * 0.5, yb)], fill=col, width=lw)
        # Halfway line
        d.line([(xl, yh), (xr, yh)], fill=col, width=lw)
        # Full center circle centered at (cx, y_half) -> left half sits cleanly at x <= W-1
        d.ellipse([cx - rc, yh - rc, cx + rc, yh + rc], outline=col, width=lw)

        # Penalty box (left wall, top horizontal, right wall; meets bottom goal line cleanly)
        d.line([(xp, ypt), (xp, yb)], fill=col, width=lw)
        d.line([(xpr, ypt), (xpr, yb)], fill=col, width=lw)
        d.line([(xp - lw * 0.5, ypt), (xpr + lw * 0.5, ypt)], fill=col, width=lw)

        # 6-yard goal box
        d.line([(xs, yst), (xs, yb)], fill=col, width=lw)
        d.line([(xsr, yst), (xsr, yb)], fill=col, width=lw)
        d.line([(xs - lw * 0.5, yst), (xsr + lw * 0.5, yst)], fill=col, width=lw)

        # Penalty arc strictly above y_pen_top (meets right seam at x=W-1 cleanly)
        d.arc([cx - rp, yspot - rp, cx + rp, yspot + rp], start=arc_start, end=arc_end, fill=col, width=lw)

        if pass_i == 0:
            layer = layer.filter(ImageFilter.GaussianBlur(radius=glow_blur * ss))
        canvas = Image.alpha_composite(canvas, layer)

    # Crop exact LEFT HALF [0..W] and downsample cleanly
    left_half = canvas.crop((0, 0, W, H))
    return left_half.resize((w, h), Image.Resampling.LANCZOS)


def render_gameplan_pitch_frame(variant: str = "normal") -> Image.Image:
    """432x856 alpha LEFT-HALF tactical pitch markings matching pc7000 geometry 1:1.

    Measured from pc7000 GamePlanCustomPitchFrame.uasset (432x856):
      left touchline x=3, bottom goal line y=852, halfway line y=117,
      center circle centered at (432, 117) r=115, penalty box x=173..432 y=644..852,
      6-yard box x=319..432 y=784..852, penalty arc centered at (432, 708) r=115 (top y=593).
    """
    if variant == "normal":
        line_rgb = (224, 242, 254)   # #E0F2FE razor-crisp ice-white core
        glow_rgb = (56, 189, 248)    # #38BDF8 luminous ice-cyan halo
    elif variant == "offense":
        line_rgb = (125, 211, 252)   # #7DD3FC bright ice-cyan attacking frame
        glow_rgb = (56, 189, 248)    # #38BDF8 electric sky-cyan halo
    elif variant == "defense":
        line_rgb = (96, 165, 250)    # #60A5FA cool cobalt defensive frame
        glow_rgb = (37, 99, 235)     # #2563EB deep matchday cobalt halo
    else:
        raise ValueError(variant)

    return _render_left_half_pitch_lines(
        432, 856,
        line_rgb=line_rgb,
        glow_rgb=glow_rgb,
        x_left=3.0,
        y_bot=852.0,
        y_half=117.0,
        r_center=115.0,
        x_pen=173.0,
        y_pen_top=644.0,
        x_six=319.0,
        y_six_top=784.0,
        y_pen_spot=708.0,
        r_pen_arc=115.0,
        core_lw=3.8,
        glow_lw=7.2,
        glow_blur=2.2,
        glow_alpha=110,
    )


def render_gameplan_mini_pitch() -> Image.Image:
    """232x464 pure-alpha LEFT-HALF mini tactical pitch matching pc7000 GamePlanCustomPitch 1:1.

    Measured from pc7000 GamePlanCustomPitch.uasset (232x464, pure transparent background):
      left touchline x=2, bottom goal line y=461, halfway line y=99,
      center circle centered at (232, 99) r=107, penalty box x=28..232 y=280..461,
      6-yard box x=130..232 y=387..461, penalty arc centered at (232, 338) r=107 (top y=231).
    """
    return _render_left_half_pitch_lines(
        232, 464,
        line_rgb=(224, 242, 254),    # #E0F2FE crisp ice-white core
        glow_rgb=(56, 189, 248),     # #38BDF8 ice-cyan halo
        x_left=2.5,
        y_bot=461.0,
        y_half=99.0,
        r_center=107.0,
        x_pen=28.0,
        y_pen_top=280.0,
        x_six=130.0,
        y_six_top=387.0,
        y_pen_spot=338.0,
        r_pen_arc=107.0,
        core_lw=3.2,
        glow_lw=5.2,
        glow_blur=1.3,
        glow_alpha=95,
    )


def render_gameplan_pitch_grass() -> Image.Image:
    """425x427 dark translucent emerald-navy glass (#071B26) turf with EXACT alpha 156..156!"""
    W, H = 425, 427
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    xn = (xx / (W - 1)) - 0.5
    yn = (yy / (H - 1)) - 0.5
    stripe = 0.5 + 0.5 * np.sin((yy / 36.0) * math.pi)
    spot = np.exp(-((xn * 1.15) ** 2 + (yn * 1.15) ** 2) / 0.45)
    r = np.clip(6.0 + stripe * 3.0 + spot * 5.0, 0, 255).astype(np.uint8)
    g = np.clip(25.0 + stripe * 7.5 + spot * 11.0, 0, 255).astype(np.uint8)
    b = np.clip(36.0 + stripe * 8.0 + spot * 14.0, 0, 255).astype(np.uint8)
    # CRITICAL: Match pc7000's exact alpha 156..156!
    a = np.full((H, W), 156, dtype=np.uint8)
    return Image.fromarray(np.dstack([r, g, b, a]), mode="RGBA")


def render_gameplan_screenshot_bg() -> Image.Image:
    """1560x960 sleek HAYO FOOTBALL squad share backdrop built from art_04 + 3D chrome crest."""
    W, H = 1560, 960
    bg = render_bg_common(W, H)
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    # Frosted top broadcast header glass rail
    d.rectangle([0, 0, W, 92], fill=(6, 14, 30, 175))
    d.line([(0, 92), (W, 92)], fill=(56, 189, 248, 165), width=2)
    art10.draw_broadcast_slash_bar(ov, 0, 90, 420, 4, skew=0.7)

    crest = _draw_chrome_crest(66, shadow=True)
    ov.alpha_composite(crest, (42 - (crest.width - 66) // 2, 13 - (crest.height - 66) // 2))

    f_title = art10.load_broadcast_font(38, "Bold Condensed")
    f_tag = art10.load_broadcast_font(22, "SemiBold Condensed")
    art10.draw_metallic_text(ov, "HAYO FOOTBALL", x=122, y=24, font=f_title, tracking=3.0, top_rgb=(255, 255, 255), bot_rgb=(190, 218, 248))
    art10.draw_metallic_text(ov, "SEASON 26  |  MATCHDAY SQUAD  |  @Hayoyoyoj", x=W - 44, y=34, font=f_tag, tracking=1.5, top_rgb=(216, 236, 255), bot_rgb=(110, 204, 250), align="right")

    # Quiet bottom broadcast footer
    d.rectangle([0, H - 52, W, H], fill=(4, 10, 24, 165))
    d.line([(44, H - 52), (W - 44, H - 52)], fill=(56, 189, 248, 95), width=1)
    f_foot = art10.load_broadcast_font(17, "SemiBold Condensed")
    d.text((48, H - 36), "HAYO FOOTBALL  ·  UCL / MATCHDAY BROADCAST EDITION  ·  t.me/Hayoyoyoj", font=f_foot, fill=SILVER_SOFT + (205,))
    return Image.alpha_composite(bg, ov)


# ---------------------------------------------------------------------------
# Group 6: Wave 2 In-Match Broadcast Scoreboard (TVGraphics — UCL / EA FC 25 Glass)
# ---------------------------------------------------------------------------

def render_match_time_plate(w: int, h: int, variant: int = 0) -> Image.Image:
    """High-contrast UCL / EA FC 25 broadcast scoreboard plates (v48 readability upgrade).

    Measured directly on live Android 16 capture (live_v47_07_match_scoreboard_v47.png):
      - MatchTimePlate_0 (350x50, variant=0): Backing bar visible behind bright yellow/white
        team abbreviations (UZB left, POR right). Uses rich dark midnight-navy (#07142B) so
        team codes pop cleanly with symmetric studio glass polish.
      - MatchTimePlate_1 (100x50, variant=1): Drawn TWICE by Konami's MatchTime widget — once
        for the Score pill (0 0) over the middle of Plate_0 and once for the Match Clock pill
        (0:00) on the right. Konami renders both in dark navy ink (~#000064), so this plate uses
        crisp frosted ice-silver / broadcast pearl white (#E4EFFC -> #C9DDF6) for ~14:1 contrast.
      - MatchTimePlate_2 (100x50, variant=2): Stoppage / added-time / secondary pill (+2/+3),
        using cool frosted ice-pearl (#DDEEFF -> #C0DAF8) with a 2px electric-cyan left live tick
        so dark-navy numerals maintain >12:1 broadcast legibility.
    All 3 plates share an exact pixel-aligned 2px electric-cyan (#00D4FF) top hairline.
    """
    ss = 2
    W, H = w * ss, h * ss
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    yn = yy / max(H - 1, 1)

    if variant == 0:
        # Team abbreviation backing bar (UZB / POR): rich symmetric midnight-navy #07142B -> #030A18
        r = 7.0 * (1.0 - yn) + 3.0 * yn
        g = 20.0 * (1.0 - yn) + 10.0 * yn
        b = 43.0 * (1.0 - yn) + 24.0 * yn
        # Whisper-soft upper glass depth (symmetric across both Home and Away team slots)
        upper_sheen = np.clip(1.0 - yn / 0.42, 0.0, 1.0) ** 1.6
        r += upper_sheen * 3.0
        g += upper_sheen * 6.0
        b += upper_sheen * 11.0
        alpha_val = 252
    elif variant == 1:
        # Score (0 0) & Match Clock (0:00) pill: frosted ice-silver / broadcast pearl #E4EFFC -> #C9DDF6
        r = 228.0 * (1.0 - yn) + 201.0 * yn
        g = 239.0 * (1.0 - yn) + 221.0 * yn
        b = 252.0 * (1.0 - yn) + 246.0 * yn
        alpha_val = 254
    else:
        # Stoppage / added-time (+3) & secondary pill: cool frosted ice-pearl #DDEEFF -> #C0DAF8
        r = 221.0 * (1.0 - yn) + 192.0 * yn
        g = 238.0 * (1.0 - yn) + 218.0 * yn
        b = 255.0 * (1.0 - yn) + 248.0 * yn
        alpha_val = 254

    arr = np.dstack([
        np.clip(r, 0, 255).astype(np.uint8),
        np.clip(g, 0, 255).astype(np.uint8),
        np.clip(b, 0, 255).astype(np.uint8),
        np.full((H, W), alpha_val, dtype=np.uint8),
    ])
    img = Image.fromarray(arr, mode="RGBA")
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    if variant == 0:
        # Restrained symmetrical diagonal prism glass facets on left (Home) and right (Away) ends
        d.polygon([(W * 0.08, 0), (W * 0.21, 0), (W * 0.15, H), (W * 0.02, H)], fill=(56, 189, 248, 16))
        d.polygon([(W * 0.79, 0), (W * 0.92, 0), (W * 0.86, H), (W * 0.73, H)], fill=(56, 189, 248, 16))
        # Razor 2px electric-cyan (#00D4FF) top hairline (4px at 2x -> 2px crisp at 1x)
        d.rectangle([0, 0, W - 1, 3], fill=CYAN_ELECTRIC + (255,))
        d.rectangle([0, 4, W - 1, 5], fill=(180, 236, 255, 80))
        # Subtle cobalt bottom rail
        d.rectangle([0, H - 2, W - 1, H - 1], fill=(37, 99, 235, 220))
    elif variant == 1:
        # Clean bright frosted pearl specular sheen (zero darkening behind dark-navy 0 0 / 0:00!)
        d.polygon([(W * 0.54, 0), (W * 0.80, 0), (W * 0.64, H), (W * 0.38, H)], fill=(255, 255, 255, 48))
        # Crisp subtle 1px frosted cobalt-slate vertical borders separating pearl pill from dark team plates
        d.rectangle([0, 4, 1, H - 3], fill=(29, 78, 216, 78))
        d.rectangle([W - 2, 4, W - 1, H - 3], fill=(29, 78, 216, 78))
        # Razor 2px electric-cyan (#00D4FF) top hairline aligned 1:1 with MatchTimePlate_0
        d.rectangle([0, 0, W - 1, 3], fill=CYAN_ELECTRIC + (255,))
        d.rectangle([0, 4, W - 1, 5], fill=(255, 255, 255, 210))
        # Subtle cobalt-steel bottom rail
        d.rectangle([0, H - 2, W - 1, H - 1], fill=(56, 128, 224, 215))
    else:
        # Cool frosted ice-pearl specular sheen + sleek 2px electric-cyan live left accent edge
        d.polygon([(W * 0.50, 0), (W * 0.78, 0), (W * 0.62, H), (W * 0.34, H)], fill=(255, 255, 255, 44))
        d.rectangle([0, 0, 3, H - 1], fill=CYAN_ELECTRIC + (255,))
        d.rectangle([W - 2, 4, W - 1, H - 3], fill=(29, 78, 216, 78))
        # Razor 2px electric-cyan (#00D4FF) top hairline aligned 1:1 with MatchTimePlate_0 & _1
        d.rectangle([0, 0, W - 1, 3], fill=CYAN_ELECTRIC + (255,))
        d.rectangle([4, 4, W - 1, 5], fill=(255, 255, 255, 200))
        # Subtle cobalt-steel bottom rail
        d.rectangle([0, H - 2, W - 1, H - 1], fill=(56, 128, 224, 215))

    img = Image.alpha_composite(img, ov)
    return img.resize((w, h), Image.Resampling.LANCZOS)


def render_match_card_base() -> Image.Image:
    """1560x368 UCL / EA FC 25 broadcast matchup banner built on art_04 + chrome-cyan glass & 3D crest."""
    W, H = 1560, 368
    src = art10.load_master_art("art_04_bg_stadium_ui_16x9.jpg")
    bg = art10.fit_cover(src, W, H, focus_x=0.50, focus_y=0.38).convert("RGBA")

    # Deepen slightly to broadcast carbon-navy glass
    arr = np.array(bg, dtype=np.float32)
    navy_f = np.array(NAVY_DEEP, dtype=np.float32)[None, None, :]
    arr[:, :, :3] = arr[:, :, :3] * 0.62 + navy_f * 0.38
    bg = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGBA")

    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    # Angled broadcast glass center stage + cyan/chrome diagonal slashes
    cx = W // 2
    d.polygon([(cx - 245, 0), (cx + 245, 0), (cx + 195, H), (cx - 195, H)], fill=(6, 16, 38, 165))
    d.polygon([(cx - 252, 0), (cx - 243, 0), (cx - 193, H), (cx - 202, H)], fill=(0, 212, 255, 220))
    d.polygon([(cx + 243, 0), (cx + 252, 0), (cx + 202, H), (cx + 193, H)], fill=(0, 212, 255, 220))
    d.polygon([(cx - 275, 0), (cx - 268, 0), (cx - 218, H), (cx - 225, H)], fill=(216, 236, 255, 90))
    d.polygon([(cx + 268, 0), (cx + 275, 0), (cx + 225, H), (cx + 218, H)], fill=(216, 236, 255, 90))

    # Top chrome-silver & electric-cyan rail + bottom cobalt rail
    d.rectangle([0, 0, W - 1, 2], fill=ICE_SILVER + (255,))
    d.rectangle([0, 3, W - 1, 6], fill=CYAN_ELECTRIC + (225,))
    d.rectangle([0, H - 5, W - 1, H - 1], fill=COBALT_BRIGHT + (240,))

    # Twin flanking 3D chrome starball crests
    crest = _draw_chrome_crest(124, shadow=True)
    ov.alpha_composite(crest, (48 - (crest.width - 124) // 2, (H - crest.height) // 2))
    ov.alpha_composite(crest, (W - 172 - (crest.width - 124) // 2, (H - crest.height) // 2))

    f_tag = art10.load_broadcast_font(21, "SemiBold Condensed")
    art10.draw_metallic_text(
        ov,
        "HAYO FOOTBALL   ·   SEASON 26 MATCHDAY BROADCAST",
        x=cx,
        y=H - 42,
        font=f_tag,
        tracking=3.2,
        top_rgb=(218, 238, 255),
        bot_rgb=(96, 196, 248),
        align="center",
        shadow=True,
    )
    return Image.alpha_composite(bg, ov)


def render_solid_plate(w: int, h: int, rgb: Tuple[int, int, int], alpha: int = 255) -> Image.Image:
    return Image.new("RGBA", (w, h), rgb + (alpha,))


# ---------------------------------------------------------------------------
# Group 7: ALL 7 Offline Home Carousel Posters + 4 Match Creative Posters (1536x420 JPEG)
# ---------------------------------------------------------------------------

def render_carousel_poster(spec: Dict[str, object]) -> Image.Image:
    """Render a clean edge-to-edge 1536x420 AAA UCL / Matchday Broadcast banner — ZERO BAKED TEXT!

    UE4 overlays native dynamic typography (title_text, Ends in, description_text, t.me/Hayoyoyoj)
    across the left 52% (x=0..800) and places the white gear icon at the bottom-right corner
    (x=1320..1490, y=300..400). Therefore:
      - ZERO baked text anywhere on the JPEG (never collides with UE4 overlay copy!).
      - Left 45% fades smoothly and naturally into atmospheric midnight-navy #040A18 (no hard box,
        no diagonal slash cutting across UE4 text).
      - Right 55% showcases pure cohesive AAA photography (or our 5 custom MU 07-08 Legends on home_0).
      - Bottom-right corner stays uncluttered with gentle dark grounding so the gear icon pops cleanly.
    """
    ss = 2
    W, H = 1536 * ss, 420 * ss

    art_file = str(spec["art"])
    crop_x = spec.get("crop_x", (0.0, 1.0))
    crop_y = spec.get("crop_y", (0.10, 0.88))
    accent_rgb = tuple(spec["accent"])

    src = load_art(art_file)
    sx0 = int(round(src.width * float(crop_x[0])))
    sx1 = max(sx0 + 64, min(src.width, int(round(src.width * float(crop_x[1])))))
    sy0 = int(round(src.height * float(crop_y[0])))
    sy1 = max(sy0 + 64, min(src.height, int(round(src.height * float(crop_y[1])))))
    strip = src.crop((sx0, sy0, sx1, sy1))

    # Build atmospheric midnight-navy #040A18 base with whisper-soft stadium floodlight bokeh
    # so transitions into the left text zone are silky and alive (never a flat dead black box)
    bokeh_raw = np.array(
        art10.fit_cover(load_art("art_04_bg_stadium_ui_16x9.jpg"), W, H, focus_x=0.35, focus_y=0.38),
        dtype=np.float32,
    )
    navy_f = np.array(NAVY_DEEP, dtype=np.float32)[None, None, :]
    bokeh_mix = float(spec.get("left_bokeh_mix", 0.24))
    bg_base = navy_f * (1.0 - bokeh_mix) + bokeh_raw * bokeh_mix

    stage_mode = str(spec.get("stage_mode", "right_edge"))
    if stage_mode == "full_cover":
        focus_x = float(spec.get("focus_x", 0.62))
        focus_y = float(spec.get("focus_y", 0.50))
        arr = np.array(art10.fit_cover(strip, W, H, focus_x=focus_x, focus_y=focus_y), dtype=np.float32)
    else:
        # Scale strip cleanly to banner height (zero vertical clipping or aspect stretch!)
        subj_h = H
        subj_w = max(64, int(round(strip.width * (subj_h / float(strip.height)))))
        subj = np.array(strip.resize((subj_w, subj_h), Image.Resampling.LANCZOS), dtype=np.float32)
        xs_s = np.linspace(0.0, 1.0, subj_w, dtype=np.float32)[None, :]

        feather_l = float(spec.get("feather_left", 0.30))
        t_l = np.clip(xs_s / max(0.02, feather_l), 0.0, 1.0)
        w_l = t_l * t_l * (3.0 - 2.0 * t_l)  # smoothstep

        if stage_mode == "right_edge":
            w_r = np.ones_like(xs_s)
            x_paste = W - subj_w
        else:
            # Centered inside right showcase zone (e.g. trophy or 3 players, clear of gear icon)
            feather_r = float(spec.get("feather_right", 0.22))
            t_r = np.clip((1.0 - xs_s) / max(0.02, feather_r), 0.0, 1.0)
            w_r = t_r * t_r * (3.0 - 2.0 * t_r)
            cx_frac = float(spec.get("subject_cx", 0.74))
            x_paste = int(round(W * cx_frac - subj_w * 0.5))

        w_s = (w_l * w_r)[:, :, None]
        x_dst0 = max(0, x_paste)
        x_dst1 = min(W, x_paste + subj_w)
        x_src0 = x_dst0 - x_paste
        x_src1 = x_src0 + (x_dst1 - x_dst0)
        arr = bg_base.copy()
        if x_dst1 > x_dst0:
            arr[:, x_dst0:x_dst1, :] = (
                arr[:, x_dst0:x_dst1, :] * (1.0 - w_s[:, x_src0:x_src1, :])
                + subj[:, x_src0:x_src1, :] * w_s[:, x_src0:x_src1, :]
            )

    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    xn = xx / max(W - 1, 1)
    yn = yy / max(H - 1, 1)

    # Smooth atmospheric #040A18 readability gradient across left 45..52% (no hard edge, no box!)
    left_end = float(spec.get("left_fade_end", 0.52))
    left_str = float(spec.get("left_fade_strength", 0.86))
    lt = np.clip((left_end - xn) / max(0.10, left_end), 0.0, 1.0)
    left_vig = (lt * lt * (3.0 - 2.0 * lt)) * left_str

    # Subtle top & bottom framing edge vignette for clean broadcast depth
    edge_top = np.clip((0.10 - yn) / 0.10, 0.0, 1.0) ** 1.6 * 0.24
    edge_bot = np.clip((yn - 0.80) / 0.20, 0.0, 1.0) ** 1.5 * 0.42

    # Gentle bottom-right grounding shade so UE4's white gear icon (x=86..97%, y=71..96%) always pops cleanly
    gear_rad = np.hypot((xn - 0.945) / 0.14, (yn - 0.915) / 0.34)
    gear_shade = np.exp(-(gear_rad ** 2)) * float(spec.get("gear_shade", 0.56))

    shade = np.clip(
        np.maximum(np.maximum(left_vig, gear_shade), np.maximum(edge_top, edge_bot)),
        0.0,
        0.90,
    )
    arr = arr * (1.0 - shade[:, :, None]) + navy_f * shade[:, :, None]

    # Subtle directional accent glow behind right showcase art
    glow_cx = float(spec.get("glow_cx", 0.76))
    hero_glow = np.exp(-(((xn - glow_cx) / 0.24) ** 2 + ((yn - 0.44) / 0.46) ** 2))
    glow_gain = float(spec.get("glow_gain", 0.09))
    arr[:, :, 0] = np.clip(arr[:, :, 0] + hero_glow * accent_rgb[0] * glow_gain, 0, 255)
    arr[:, :, 1] = np.clip(arr[:, :, 1] + hero_glow * accent_rgb[1] * glow_gain, 0, 255)
    arr[:, :, 2] = np.clip(arr[:, :, 2] + hero_glow * accent_rgb[2] * glow_gain, 0, 255)
    arr = np.clip((arr - 126.0) * 1.05 + 126.0, 0, 255)

    canvas = Image.fromarray(
        np.dstack([arr.astype(np.uint8), np.full((H, W), 255, dtype=np.uint8)]), mode="RGBA"
    )

    # Custom MU 07-08 Legends group (ONLY on home_0 — 5 matching crimson-kit heroes on right half!)
    players = spec.get("players")
    if players:
        rim_override = tuple(spec.get("player_rim", (190, 224, 255)))
        for pitem in players:
            pkey, pcx, py_top, ph_frac, pflip, popac = pitem[:6]
            p_fade = float(pitem[6]) if len(pitem) > 6 else (0.22 if pkey == "mu_cr7" else 0.36)
            p_bri = float(pitem[7]) if len(pitem) > 7 else (0.93 if popac < 0.96 else 1.0)
            composite_player_cutout(
                canvas,
                player_key=pkey,
                cx=W * pcx,
                y_top=H * py_top,
                target_h=H * ph_frac,
                rim_rgb=rim_override,
                rim_strength=0.44 if popac > 0.95 else 0.30,
                bottom_fade_frac=p_fade,
                cool_grade=0.12 if popac > 0.95 else 0.20,
                flip_x=pflip,
                opacity=popac,
                backlight_alpha=42 if popac > 0.95 else 18,
                brightness=p_bri,
            )

        # Soft lower-edge & bottom-right atmospheric mist veil over player chests so gear icon stays crisp
        veil_bot = np.clip((yn - 0.72) / 0.28, 0.0, 1.0) ** 1.55 * 0.62
        veil_gear = np.exp(-(((xn - 0.945) / 0.13) ** 2 + ((yn - 0.90) / 0.32) ** 2)) * 0.65
        veil_a = np.clip(np.maximum(veil_bot, veil_gear) * 255.0, 0, 220).astype(np.uint8)
        veil = Image.new("RGBA", (W, H), (*NAVY_DEEP, 255))
        veil.putalpha(Image.fromarray(veil_a, mode="L"))
        canvas = Image.alpha_composite(canvas, veil)

    # Ultra-clean thin chrome-silver / accent top & bottom broadcast rails (zero intrusive clutter!)
    rails = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rails)
    rd.rectangle([0, 0, W - 1, 2], fill=CHROME_LIGHT + (205,))
    rd.rectangle([0, 3, W - 1, 5], fill=accent_rgb + (150,))
    rd.rectangle([0, H - 4, W - 1, H - 1], fill=COBALT_BRIGHT + (165,))
    canvas = Image.alpha_composite(canvas, rails)

    return canvas.resize((1536, 420), Image.Resampling.LANCZOS).convert("RGB")


# ---------------------------------------------------------------------------
# Complete 90-Asset Manifest for pc9971_mobile_and.{pak,utoc,ucas}
# ---------------------------------------------------------------------------

def build_all_ui_textures() -> List[Tuple[str, int, int, int, Image.Image]]:
    """Generate all 90 AAA UCL / EA FC 25 Matchday Broadcast in-game UI textures.

    Returns list of (rel_uasset_path, width, height, num_mips, PIL.Image RGBA).
    """
    items: List[Tuple[str, int, int, int, Image.Image]] = []

    def add(rel: str, img: Image.Image, mips: int = 1) -> None:
        w, h = img.size
        items.append((rel, w, h, mips, img.convert("RGBA")))

    # --- 1. Universal Chrome (11) ---
    print("[1/6] Rendering Universal Chrome (art_04 BGCommon*3, Midnight-Cyan CmnFooter*6, 3D Crest, art_09 UserBanner)...")
    add("ui/Data/Widget/Parts/Components/BG/SwitchBG_Original/Tex720/BGCommonWide.uasset", render_bg_common(1560, 720))
    add("ui/Data/Widget/Parts/Components/BG/SwitchBG_Original/Tex720/BGCommon1609.uasset", render_bg_common(1920, 1080))
    add("ui/Data/Widget/Parts/Components/BG/SwitchBG_Original/Tex720/BGCommon0403.uasset", render_bg_common(1280, 960))

    add("ui/Data/Widget/Parts/Screen/CmnFooter/Tex720/CmnFooterBtnNavi.uasset", render_footer_btn_navi(), mips=1)
    pill_act = render_footer_action_pill("action")
    pill_inact = render_footer_action_pill("inactive")
    pill_touch = render_footer_action_pill("touch")
    add("ui/Data/Widget/Parts/Screen/CmnFooter/Tex720/CmnFooterBtnNaviInactive.uasset", pill_inact, mips=6)
    add("ui/Data/Widget/Parts/Screen/CmnFooter/Tex720/CmnFooterBtnNaviTouchEffect.uasset", pill_touch, mips=6)
    add("ui/Data/Widget/Parts/Screen/CmnFooter/Tex720/CmnFooterBtnAction.uasset", pill_act, mips=6)
    add("ui/Data/Widget/Parts/Screen/CmnFooter/Tex720/CmnFooterBtnActionInactive.uasset", pill_inact, mips=6)
    add("ui/Data/Widget/Parts/Screen/CmnFooter/Tex720/CmnFooterBtnActionTouchEffect.uasset", pill_touch, mips=6)

    add("ui/Data/Widget/Parts/Components/Placeholders/UiPlayerCard/Tex720/UiPlayerCardInfo_eFootballLogo.uasset", _draw_chrome_crest(36, shadow=False))
    add("ui/Data/Thumbnail/UserBanner/UserBanner_Icon_00001.uasset", render_user_banner_00001())

    # --- 2. Home Screen Bottom Dock Tiles (6/6, 204x140 alpha) ---
    print("[2/6] Rendering 6/6 Home Screen Bottom Dock Tiles (Midnight-Cobalt Frosted Glass + Cyan Rim)...")
    for kind in ("Match", "MyTeam", "Contract", "Objective", "MiniGame", "Pass"):
        add(f"ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Home_{kind}.uasset", render_home_dock_tile(kind))

    # --- 3. ALL 7 *_BlackGradation Card Frames ---
    print("[3/6] Rendering ALL 7 *_BlackGradation Chrome-Cyan Card Frames (4 Main + 3 Sub)...")
    bg_main = render_black_gradation(356, 532)
    bg_sub = render_black_gradation(356, 256)
    for rel in [
        "ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenu_BlackGradation.uasset",
        "ui/Data/Widget/Mode/eFWorld/ModeMainMenuMyTeam/Tex720/ModeMainMenuMyTeam_BlackGradation.uasset",
        "ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatchChoiceMainImg_BlackGradation.uasset",
        "ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContract_BlackGradation.uasset",
    ]:
        add(rel, bg_main)
    for rel in [
        "ui/Data/Widget/Mode/eFWorld/ModeMainMenuMyTeam/Tex720/ModeMainMenuMyTeam_ChoiceSubBlackGradation.uasset",
        "ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatchChoiceSubImg_BlackGradation.uasset",
        "ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContract_ChoiceSubBlackGradation.uasset",
    ]:
        add(rel, bg_sub)

    # --- 4. ALL 32 ModeMainMenu / Shop / Training / Offline Cards (ZERO RIVAL CUTOUTS — 100% Cohesive AAA + MU 07-08!) ---
    print("[4/6] Rendering ALL 32 Cohesive AAA Cards (20 Main 356x532 + 12 Sub 356x256, ONLY Custom MU 07-08 Legends)...")
    # Each entry: (rel_path, kwargs for render_photo_card)
    main_cards: List[Tuple[str, dict]] = [
        # MyTeam: Game Plan -> midnight dressing room & glowing cyan tactical glass wall
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMyTeam/Tex720/ModeMainMenuMyTeamChoiceMainImgGamePlan.uasset", {
            "art_file": "art_06_card_tactics_pitch_2x3.jpg", "focus_xy": (0.48, 0.45), "zoom": 1.05,
            "accent_rgb": CYAN_ELECTRIC, "prism_corner": 0,
        }),
        # MyTeam: Players -> three rim-lit players in midnight-navy kits walking onto floodlit wet pitch!
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMyTeam/Tex720/ModeMainMenuMyTeamChoiceMainImgPlayer.uasset", {
            "art_file": "art_14_card_players_hero_2x3.jpg", "focus_xy": (0.50, 0.48), "zoom": 1.02,
            "accent_rgb": CYAN_GLOW, "prism_corner": 1,
        }),
        # Match: Events -> rain-soaked stadium tunnel with electric-cyan LEDs opening onto floodlit pitch
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatchChoiceMainImgEvent.uasset", {
            "art_file": "art_05_card_match_stadium_2x3.jpg", "focus_xy": (0.50, 0.44), "zoom": 1.02,
            "accent_rgb": CYAN_ELECTRIC, "prism_corner": 0,
        }),
        # Match: eFootball League -> elevated midnight aerial stadium bowl with emerald pitch & cyan LED rings
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatchChoiceMainImgeFootballLeague.uasset", {
            "art_file": "art_13_card_pitch_aerial_2x3.jpg", "focus_xy": (0.50, 0.48), "zoom": 1.04,
            "accent_rgb": CYAN_ELECTRIC, "prism_corner": 1,
        }),
        # Match: Compe (Tournament Cup) -> rain stadium tunnel looking out onto floodlit final bowl + chrome crest
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatchChoiceMainImgCompe.uasset", {
            "art_file": "art_05_card_match_stadium_2x3.jpg", "focus_xy": (0.50, 0.48), "zoom": 1.28,
            "accent_rgb": CHROME_LIGHT, "prism_corner": 0,
            "crest_overlay": (0.50, 0.22, 0.34, 0.92),
        }),
        # Match: Inactive -> desaturated muted stadium bokeh + quiet translucent 3D chrome crest
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatchChoiceMainImgInactive.uasset", {
            "art_file": "art_04_bg_stadium_ui_16x9.jpg", "focus_xy": (0.50, 0.45), "zoom": 1.0,
            "accent_rgb": SLATE_BORDER, "desaturate": 0.65, "brightness": 0.68, "prism_corner": -1,
            "crest_overlay": (0.50, 0.36, 0.44, 0.34),
        }),
        # Match: Loading -> bokeh tunnel glow + centered luminous 3D chrome crest
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatchChoiceMainImgLoading.uasset", {
            "art_file": "art_05_card_match_stadium_2x3.jpg", "focus_xy": (0.50, 0.45), "zoom": 1.05,
            "accent_rgb": CYAN_GLOW, "brightness": 0.78, "blur_radius": 6.0, "prism_corner": -1,
            "crest_overlay": (0.50, 0.36, 0.48, 0.88),
        }),
        # Contract: SpecialPlayerList (overrides pc9262!) -> Moscow 2008 crimson-cobalt night stadium + ONLY our MU 07-08 Legends (CR7 + Vidic + Evra)!
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractChoiceMainImgSpecialPlayerList.uasset", {
            "art_file": "art_15_mu08_legends_banner_16x9.jpg", "focus_xy": (0.80, 0.40), "zoom": 1.06,
            "accent_rgb": (196, 226, 255), "prism_corner": 0,
            "players": [
                ("mu_evra", 0.18, 0.21, 0.47, False, 0.92, 0.36, 0.94),
                ("mu_vidic", 0.87, 0.19, 0.47, False, 0.92, 0.36, 0.94),
                ("mu_cr7", 0.44, 0.06, 0.72, False, 1.0, 0.22, 1.0),
            ],
        }),
        # Contract: Pack -> pure chrome/cobalt championship walkout vault (ZERO rival cutouts!)
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractChoiceMainImgPack.uasset", {
            "art_file": "art_07_card_contract_vault_2x3.jpg", "focus_xy": (0.50, 0.48), "zoom": 1.04,
            "accent_rgb": COBALT_BRIGHT, "prism_corner": 1,
        }),
        # Contract: Assets -> pure chrome/cobalt walkout vault (closer architectural stage + 3D chrome crest!)
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractChoiceMainImgAssets.uasset", {
            "art_file": "art_07_card_contract_vault_2x3.jpg", "focus_xy": (0.50, 0.56), "zoom": 1.22,
            "accent_rgb": CYAN_ELECTRIC, "prism_corner": 0,
            "crest_overlay": (0.50, 0.36, 0.46, 0.94),
        }),
        # Contract: ExchangeTicket -> championship walkout vault + cleanly remastered MU 07-08 Carrick & Wes Brown duo!
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractChoiceMainImgExchangeTicket.uasset", {
            "art_file": "art_07_card_contract_vault_2x3.jpg", "focus_xy": (0.50, 0.44), "zoom": 1.08,
            "accent_rgb": (190, 224, 255), "prism_corner": 1,
            "players": [
                ("mu_brown", 0.72, 0.16, 0.58, False, 0.94, 0.36, 0.95),
                ("mu_carrick", 0.28, 0.12, 0.62, False, 1.0, 0.36, 1.0),
            ],
        }),
        # Contract: Inactive -> desaturated muted walkout vault + quiet 3D chrome crest
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractImgInactive.uasset", {
            "art_file": "art_07_card_contract_vault_2x3.jpg", "focus_xy": (0.50, 0.45), "zoom": 1.0,
            "accent_rgb": SLATE_BORDER, "desaturate": 0.65, "brightness": 0.66, "prism_corner": -1,
            "crest_overlay": (0.50, 0.36, 0.44, 0.34),
        }),
        # Contract: Loading -> blurred walkout vault + luminous 3D chrome crest
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractImgLoading.uasset", {
            "art_file": "art_07_card_contract_vault_2x3.jpg", "focus_xy": (0.50, 0.45), "zoom": 1.04,
            "accent_rgb": CYAN_GLOW, "brightness": 0.78, "blur_radius": 6.0, "prism_corner": -1,
            "crest_overlay": (0.50, 0.36, 0.48, 0.88),
        }),
        # Shop: eFootball Coins -> silver European trophy pedestal (full balanced hero framing)
        ("ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Shop_Img_eFootBallCoins.uasset", {
            "art_file": "art_12_card_trophy_shop_2x3.jpg", "focus_xy": (0.50, 0.46), "zoom": 1.02,
            "accent_rgb": CYAN_ELECTRIC, "prism_corner": 0,
        }),
        # Shop: GP -> silver European trophy pedestal (upper crown & brushed silver handles framing)
        ("ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Shop_Img_Gp.uasset", {
            "art_file": "art_12_card_trophy_shop_2x3.jpg", "focus_xy": (0.48, 0.34), "zoom": 1.26,
            "accent_rgb": CYAN_GLOW, "prism_corner": 1,
        }),
        # Shop: ExchangePoints -> silver European trophy pedestal (dramatic lower pedestal & reflection framing)
        ("ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Shop_Img_ExchangePoints.uasset", {
            "art_file": "art_12_card_trophy_shop_2x3.jpg", "focus_xy": (0.54, 0.58), "zoom": 1.22,
            "accent_rgb": COBALT_BRIGHT, "prism_corner": 0,
        }),
        # Training: Operation -> tight focus on wet pitch splash & glowing cyan trajectory arc!
        ("ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Training_Img_Operation.uasset", {
            "art_file": "art_11_card_training_action_2x3.jpg", "focus_xy": (0.54, 0.56), "zoom": 1.32,
            "accent_rgb": CYAN_ELECTRIC, "prism_corner": 1,
        }),
        # Training: SkillUp -> rain-slicked night training pitch with ball splash & glowing cyan curling arc!
        ("ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Training_Img_SkillUp.uasset", {
            "art_file": "art_11_card_training_action_2x3.jpg", "focus_xy": (0.50, 0.48), "zoom": 1.02,
            "accent_rgb": CYAN_ELECTRIC, "prism_corner": 0,
        }),
        # Training: Free Training -> high-speed curving match ball through rain spray toward goal net!
        ("ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Training_Img_Training.uasset", {
            "art_file": "art_08_banner_super_blitz_16x9.jpg", "focus_xy": (0.73, 0.48), "zoom": 1.04,
            "accent_rgb": CYAN_GLOW, "prism_corner": 1,
        }),
        # Offline: TrialMatch -> rain-misted night European stadium hero pitch!
        ("ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuOffLineChoiceImg_TrialMatch.uasset", {
            "art_file": "art_01_title_hero_16x9.jpg", "focus_xy": (0.71, 0.50), "zoom": 1.02,
            "accent_rgb": COBALT_BRIGHT, "prism_corner": 0,
        }),
    ]
    for rel, kw in main_cards:
        add(rel, render_photo_card(356, 532, **kw))

    sub_cards: List[Tuple[str, dict]] = [
        # MyTeam Sub: Uniform -> hanging navy/white match jerseys inside LED dressing room lockers!
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMyTeam/Tex720/ModeMainMenuMyTeamChoiceSubImgUniform.uasset", {
            "art_file": "art_06_card_tactics_pitch_2x3.jpg", "focus_xy": (0.16, 0.50), "zoom": 1.55,
            "accent_rgb": CYAN_ELECTRIC, "prism_corner": 0,
        }),
        # MyTeam Sub: Manager -> rain tunnel view looking out onto floodlit stadium pitch
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMyTeam/Tex720/ModeMainMenuMyTeamChoiceSubImgManager.uasset", {
            "art_file": "art_05_card_match_stadium_2x3.jpg", "focus_xy": (0.50, 0.48), "zoom": 1.18,
            "accent_rgb": CYAN_GLOW, "prism_corner": 1,
        }),
        # MyTeam Sub: Stadium -> elevated midnight aerial glowing stadium bowl & emerald mowed pitch!
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMyTeam/Tex720/ModeMainMenuMyTeamChoiceSubImgStadium.uasset", {
            "art_file": "art_13_card_pitch_aerial_2x3.jpg", "focus_xy": (0.50, 0.58), "zoom": 1.08,
            "accent_rgb": CYAN_ELECTRIC, "prism_corner": 0,
        }),
        # MyTeam Sub: Analyst -> futuristic EA HyperMotion 3D capture dome
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMyTeam/Tex720/ModeMainMenuMyTeamChoiceSubImgAnalyst.uasset", {
            "art_file": "art_10_banner_studio_3d_16x9.jpg", "focus_xy": (0.74, 0.48), "zoom": 1.25,
            "accent_rgb": CYAN_ELECTRIC, "prism_corner": 1,
        }),
        # Match Sub: MyLeague -> packed European Champions night final stadium + confetti
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatchChoiceSubImgMyLeague.uasset", {
            "art_file": "art_09_banner_legends_stadium_16x9.jpg", "focus_xy": (0.68, 0.56), "zoom": 1.15,
            "accent_rgb": COBALT_BRIGHT, "prism_corner": 0,
        }),
        # Match Sub: Friend -> three rim-lit players walking onto floodlit wet pitch
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatchChoiceSubImgFriend.uasset", {
            "art_file": "art_14_card_players_hero_2x3.jpg", "focus_xy": (0.50, 0.46), "zoom": 1.06,
            "accent_rgb": CYAN_GLOW, "prism_corner": 1,
        }),
        # Match Sub: Exhibition -> night training pitch match ball splash + cyan curl arc
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatchChoiceSubImgExhibition.uasset", {
            "art_file": "art_11_card_training_action_2x3.jpg", "focus_xy": (0.52, 0.54), "zoom": 1.16,
            "accent_rgb": CYAN_ELECTRIC, "prism_corner": 0,
        }),
        # Match Sub: CustomCompe -> silver European championship trophy close-up!
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatchChoiceSubImgCustomCompe.uasset", {
            "art_file": "art_12_card_trophy_shop_2x3.jpg", "focus_xy": (0.50, 0.42), "zoom": 1.24,
            "accent_rgb": CHROME_LIGHT, "prism_corner": 1,
        }),
        # Match Sub: Inactive -> muted stadium glass + quiet 3D chrome crest
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatchChoiceSubImgInactive.uasset", {
            "art_file": "art_04_bg_stadium_ui_16x9.jpg", "focus_xy": (0.50, 0.48), "zoom": 1.0,
            "accent_rgb": SLATE_BORDER, "desaturate": 0.65, "brightness": 0.66, "prism_corner": -1,
            "crest_overlay": (0.50, 0.42, 0.44, 0.34),
        }),
        # Contract Sub: Manager -> glowing cyan tactical board & floodlit stadium window
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractChoiceSubImgManager.uasset", {
            "art_file": "art_06_card_tactics_pitch_2x3.jpg", "focus_xy": (0.54, 0.48), "zoom": 1.26,
            "accent_rgb": CYAN_GLOW, "prism_corner": 0,
        }),
        # Contract Sub: StandardPlayer -> three rim-lit pro players walking onto floodlit wet pitch (ZERO rival cutouts!)
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractChoiceSubImgStandardPlayer.uasset", {
            "art_file": "art_14_card_players_hero_2x3.jpg", "focus_xy": (0.50, 0.48), "zoom": 1.04,
            "accent_rgb": CYAN_ELECTRIC, "prism_corner": 1,
        }),
        # Contract Sub: StandardTicket -> illuminated obsidian-chrome championship portal
        ("ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractChoiceSubImgStandardTicket.uasset", {
            "art_file": "art_07_card_contract_vault_2x3.jpg", "focus_xy": (0.50, 0.56), "zoom": 1.10,
            "accent_rgb": COBALT_BRIGHT, "prism_corner": 0,
            "crest_overlay": (0.50, 0.42, 0.46, 0.92),
        }),
    ]
    for rel, kw in sub_cards:
        add(rel, render_photo_card(356, 256, **kw))

    add("ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatch_Img_Lock.uasset", render_lock_icon())

    # Offline fallback carousel banners in pc1000 (built from our new full-bleed Season 26 flagship banner!)
    fallback_banner = render_carousel_poster(CAROUSEL_SPECS[6]).resize((1024, 280), Image.Resampling.LANCZOS).convert("RGBA")
    add("ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenu_BannerDummy.uasset", fallback_banner)
    add("ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenu_BannerOffline.uasset", fallback_banner)

    # --- 5. Game Plan / Squad Pitch (6) ---
    print("[5/6] Rendering Game Plan / Squad Pitch (Ice-White & Cyan Frames*3, MiniPitch, Glass Grass A=156, art_04 ScreenshotBg)...")
    add("ui/Data/Widget/General/Modals/GameplanCustom/Tex720/GamePlanCustomPitchFrame.uasset", render_gameplan_pitch_frame("normal"))
    add("ui/Data/Widget/General/Modals/GameplanCustom/Tex720/GamePlanCustomPitchFrame_Offense.uasset", render_gameplan_pitch_frame("offense"))
    add("ui/Data/Widget/General/Modals/GameplanCustom/Tex720/GamePlanCustomPitchFrame_Defense.uasset", render_gameplan_pitch_frame("defense"))
    add("ui/Data/Widget/General/Modals/GameplanCustom/Tex720/GamePlanCustomPitch.uasset", render_gameplan_mini_pitch())
    add("ui/Data/Widget/General/Modals/GameplanCustom/Tex720/GamePlanCustomPitchGrass.uasset", render_gameplan_pitch_grass())
    add("ui/Data/Widget/General/Modals/GameplanScreenshot/Tex720/GameplanScreenshotBg.uasset", render_gameplan_screenshot_bg())

    # --- 6. Wave 2 In-Match Broadcast Scoreboard (TVGraphics, 25) ---
    print("[6/6] Rendering Wave 2 In-Match Broadcast Scoreboard (TVGraphics 25 assets — UCL / EA FC 25 Carbon Glass)...")
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchTime/Tex720/MatchTimePlate_0.uasset", render_match_time_plate(350, 50, 0))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchTime/Tex720/MatchTimePlate_1.uasset", render_match_time_plate(100, 50, 1))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchTime/Tex720/MatchTimePlate_2.uasset", render_match_time_plate(100, 50, 2))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchTime/Tex720/MatchTimeLogo.uasset", _draw_chrome_crest(80, shadow=False))

    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchCard/Tex720/MatchCardBase.uasset", render_match_card_base())
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchCard/Tex720/MatchCardLogo.uasset", _draw_chrome_crest(72, shadow=False))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchCard/Tex720/MatchCardPlate.uasset", render_solid_plate(4, 4, NAVY_DEEP))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchCard/Tex720/MatchCardPlate_2.uasset", render_solid_plate(4, 4, CARBON_BLUE))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchCard/Tex720/MatchCardPlate_3.uasset", render_solid_plate(4, 4, CYAN_BROADCAST))

    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchScore/Tex720/MatchScoreLogo.uasset", _draw_chrome_crest(40, shadow=False))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchScore/Tex720/MatchScorePlate_0.uasset", render_solid_plate(4, 4, SCOREBOARD_TEAM_NAVY))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchScore/Tex720/MatchScorePlate_1.uasset", render_solid_plate(4, 4, SCOREBOARD_PEARL_MID))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchScore/Tex720/MatchScorePlate_2.uasset", render_solid_plate(4, 4, SCOREBOARD_PEARL_BOT))

    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchStats/Tex720/MatchStatsLogo.uasset", _draw_chrome_crest(40, shadow=False))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchStats/Tex720/MatchStatsPlate.uasset", render_solid_plate(4, 4, NAVY_DEEP))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchStats/Tex720/MatchStatsPlate_2.uasset", render_solid_plate(4, 4, CARBON_BLUE))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchStats/Tex720/MatchStatsPlate_3.uasset", render_solid_plate(4, 4, CYAN_BROADCAST))

    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchPlayer/Tex720/MatchPlayerPlate.uasset", render_solid_plate(4, 4, NAVY_DEEP))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchPlayer/Tex720/MatchPlayerPlate_2.uasset", render_solid_plate(4, 4, CARBON_BLUE))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchPlayer/Tex720/MatchPlayerPlate_3.uasset", render_solid_plate(4, 4, CYAN_BROADCAST))

    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/CompeWinner/Tex720/CompeWinnerPlate.uasset", render_solid_plate(4, 4, NAVY_DEEP))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/CompeWinner/Tex720/CompeWinnerPlate_2.uasset", render_solid_plate(4, 4, CARBON_BLUE))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/CompeWinner/Tex720/CompeWinnerPlate_3.uasset", render_solid_plate(4, 4, CYAN_BROADCAST))

    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/DemoTitle/Tex720/DemoTitlePlate.uasset", render_solid_plate(4, 4, NAVY_DEEP))
    add("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchPKScore/Tex720/MatchPKScorePlate_Blue.uasset", render_solid_plate(4, 4, CARBON_BLUE))

    return items


# ---------------------------------------------------------------------------
# Offline Home Carousel (7) + Match Creative (4) Posters Manifest (ZERO Baked Text, ZERO Rival Stickers!)
# ---------------------------------------------------------------------------

CAROUSEL_SPECS = [
    # 7 Home Carousel Slots (exact relative paths from 008_gate_CMD_GET_MAINMENU_INFO_resp.txt)
    {
        "slot": "home_0",
        "kind": "home_carousel",
        "label": "MU 07-08 UCL LEGENDS (5 Custom MU08 Heroes · Zero Baked Text)",
        "rel_path": "banner/agent/001402/06b66f39e940bee18ed1bec0b98e2decf196177e5efcbbd868a9db284c63911c",
        "art": "art_15_mu08_legends_banner_16x9.jpg",
        "stage_mode": "right_edge",
        "crop_x": (0.00, 1.00),
        "crop_y": (0.08, 0.80),
        "feather_left": 0.32,
        "left_bokeh_mix": 0.14,
        "left_fade_end": 0.47,
        "left_fade_strength": 0.86,
        "gear_shade": 0.62,
        "accent": (180, 68, 92),
        "glow_cx": 0.74,
        "glow_gain": 0.08,
        "player_rim": (196, 224, 255),
        "players": [
            ("mu_evra", 0.526, 0.15, 0.84, False, 0.90, 0.38, 0.92),
            ("mu_brown", 0.926, 0.16, 0.83, False, 0.90, 0.42, 0.92),
            ("mu_vidic", 0.618, 0.09, 0.90, False, 0.96, 0.36, 0.96),
            ("mu_carrick", 0.842, 0.09, 0.90, False, 0.96, 0.36, 0.96),
            ("mu_cr7", 0.726, 0.03, 0.95, False, 1.0, 0.22, 1.0),
        ],
        "suggested_title": "MU 07-08 UCL Legends",
        "suggested_desc": "Big Time 2008 Moscow Final Legends ready in Contracts.",
    },
    {
        "slot": "home_1",
        "kind": "home_carousel",
        "label": "SUPER BLITZ CURLER (Pure art_08 · Zero Baked Text)",
        "rel_path": "banner/agent/001398/06b66f39e940bee18ed1bec0b98e2decf196177e5efcbbd868a9db284c63911c",
        "art": "art_08_banner_super_blitz_16x9.jpg",
        "stage_mode": "right_edge",
        "crop_x": (0.02, 1.00),
        "crop_y": (0.04, 0.90),
        "feather_left": 0.26,
        "left_bokeh_mix": 0.16,
        "left_fade_end": 0.50,
        "left_fade_strength": 0.86,
        "gear_shade": 0.58,
        "accent": CYAN_ELECTRIC,
        "glow_cx": 0.80,
        "suggested_title": "Super Blitz Curler · Omega Finisher",
        "suggested_desc": "Equip custom hybrid finishing skills in the Player Editor.",
    },
    {
        "slot": "home_2",
        "kind": "home_carousel",
        "label": "3D FACE STUDIO (Pure art_10 HyperMotion Dome · Zero Baked Text)",
        "rel_path": "banner/pack/000108/576d13851249a2b12f6c606deceeec9655a9a48fb47ea9486ff11d9f734a6e72",
        "art": "art_10_banner_studio_3d_16x9.jpg",
        "stage_mode": "right_edge",
        "crop_x": (0.00, 1.00),
        "crop_y": (0.04, 0.94),
        "feather_left": 0.28,
        "left_bokeh_mix": 0.16,
        "left_fade_end": 0.50,
        "left_fade_strength": 0.86,
        "gear_shade": 0.56,
        "accent": CYAN_ELECTRIC,
        "glow_cx": 0.78,
        "suggested_title": "3D Face Studio · Rust ARM64",
        "suggested_desc": "Edit player meshes & textures natively before launch.",
    },
    {
        "slot": "home_3",
        "kind": "home_carousel",
        "label": "eFHUB PLAYER MODEL (Pure art_06 Tactics Glass · Zero Rival/Text)",
        "rel_path": "banner/pack/000106/3e3f021f48764f8ea331313aa9190885d02b28553b73f4f37ca4471f5e283dd6",
        "art": "art_06_card_tactics_pitch_2x3.jpg",
        "stage_mode": "right_edge",
        "crop_x": (0.00, 1.00),
        "crop_y": (0.27, 0.63),
        "feather_left": 0.38,
        "left_bokeh_mix": 0.22,
        "left_fade_end": 0.48,
        "left_fade_strength": 0.86,
        "gear_shade": 0.60,
        "accent": CYAN_GLOW,
        "glow_cx": 0.74,
        "suggested_title": "eFHUB Player Model Studio",
        "suggested_desc": "Tune exact body proportions & player reach metrics.",
    },
    {
        "slot": "home_4",
        "kind": "home_carousel",
        "label": "CUSTOM HYBRID SKILLS (Pure art_11 Curl Trajectory · Zero Rival/Text)",
        "rel_path": "banner/pack/000107/68eb26f15c154e56af5f247c4e272b5c4019438beff0f1c3d638aaaca1929cbf",
        "art": "art_11_card_training_action_2x3.jpg",
        "stage_mode": "right_edge",
        "crop_x": (0.00, 1.00),
        "crop_y": (0.33, 0.70),
        "feather_left": 0.38,
        "left_bokeh_mix": 0.22,
        "left_fade_end": 0.48,
        "left_fade_strength": 0.86,
        "gear_shade": 0.58,
        "accent": CYAN_ELECTRIC,
        "glow_cx": 0.76,
        "suggested_title": "Custom Hybrid Skills · 10-Skill Pro",
        "suggested_desc": "Build custom skill loadouts with zero slot restrictions.",
    },
    {
        "slot": "home_5",
        "kind": "home_carousel",
        "label": "CHAMPIONS MATCHDAY (Pure art_12 Silver Trophy · Zero Rival/Text)",
        "rel_path": "banner/event/070099/b3e5a6bececbcfc7bb2ffefd855ff4f345a9f14d4a469735bb90f435bbc03c06",
        "art": "art_12_card_trophy_shop_2x3.jpg",
        "stage_mode": "centered_right",
        "subject_cx": 0.74,
        "crop_x": (0.00, 1.00),
        "crop_y": (0.14, 0.86),
        "feather_left": 0.34,
        "feather_right": 0.28,
        "left_bokeh_mix": 0.30,
        "left_fade_end": 0.48,
        "left_fade_strength": 0.86,
        "gear_shade": 0.54,
        "accent": CHROME_LIGHT,
        "glow_cx": 0.74,
        "suggested_title": "Championship Matchday Arena",
        "suggested_desc": "Compete across offline cups & AI Division seasons.",
    },
    {
        "slot": "home_6",
        "kind": "home_carousel",
        "label": "HAYO FOOTBALL 26 (Pure art_09 Night Arena · Zero Crest/Text)",
        "rel_path": "banner/campaign/000904/4c90c91865243ccd140bd025c810b0642ecd27d64ac2ccbad98ede7f057817a7",
        "art": "art_09_banner_legends_stadium_16x9.jpg",
        "stage_mode": "right_edge",
        "crop_x": (0.00, 1.00),
        "crop_y": (0.16, 0.90),
        "feather_left": 0.30,
        "left_bokeh_mix": 0.18,
        "left_fade_end": 0.48,
        "left_fade_strength": 0.86,
        "gear_shade": 0.58,
        "accent": CYAN_ELECTRIC,
        "glow_cx": 0.78,
        "suggested_title": "HAYO FOOTBALL · SEASON 26",
        "suggested_desc": "Complete offline football suite by @Hayoyoyoj.",
    },
    # 4 Match Creative Banners (exact relative paths from 012_gate_CMD_GET_MAINMENU_MATCH_CREATIVE_INFO_resp.txt)
    {
        "slot": "match_ai",
        "kind": "match_creative",
        "label": "MATCH AI (Pure art_05 Rain Stadium Tunnel · Clean Broadcast)",
        "rel_path": "banner/event/010852/1bed705830b8e3bcf0f5e7a9256e2a300ee3c9b47c53cd91eb652404524e104d",
        "art": "art_05_card_match_stadium_2x3.jpg",
        "stage_mode": "right_edge",
        "crop_x": (0.00, 1.00),
        "crop_y": (0.26, 0.64),
        "feather_left": 0.38,
        "left_bokeh_mix": 0.22,
        "left_fade_end": 0.48,
        "left_fade_strength": 0.86,
        "gear_shade": 0.52,
        "accent": CYAN_ELECTRIC,
        "glow_cx": 0.76,
    },
    {
        "slot": "match_user",
        "kind": "match_creative",
        "label": "MATCH USER (Pure art_14 Players Walkout · Clean Broadcast)",
        "rel_path": "banner/event/022063/06af3dcc956f633f49441bec66afd4c74ed3b5b63773959d8535db51f93256c6",
        "art": "art_14_card_players_hero_2x3.jpg",
        "stage_mode": "right_edge",
        "crop_x": (0.00, 1.00),
        "crop_y": (0.26, 0.73),
        "feather_left": 0.40,
        "left_bokeh_mix": 0.22,
        "left_fade_end": 0.48,
        "left_fade_strength": 0.86,
        "gear_shade": 0.54,
        "accent": CYAN_GLOW,
        "glow_cx": 0.76,
    },
    {
        "slot": "match_conv",
        "kind": "match_creative",
        "label": "MATCH COMPE (Pure art_12 Silver Trophy · Clean Broadcast)",
        "rel_path": "banner/event/070099/72446923b97c2e17c9a4934ae5af2f7b5588a6cb2e403f8f2358bd983f06577f",
        "art": "art_12_card_trophy_shop_2x3.jpg",
        "stage_mode": "centered_right",
        "subject_cx": 0.76,
        "crop_x": (0.00, 1.00),
        "crop_y": (0.16, 0.82),
        "feather_left": 0.34,
        "feather_right": 0.26,
        "left_bokeh_mix": 0.30,
        "left_fade_end": 0.48,
        "left_fade_strength": 0.86,
        "gear_shade": 0.52,
        "accent": CHROME_LIGHT,
        "glow_cx": 0.76,
    },
    {
        "slot": "match_league",
        "kind": "match_creative",
        "label": "MATCH LEAGUE (Pure art_13 Aerial Champions Bowl · Clean Broadcast)",
        "rel_path": "banner/league/000057/b1774da9bd97a583ed74577f3026db111f142318e0f78c6317377da5d494d5ea",
        "art": "art_13_card_pitch_aerial_2x3.jpg",
        "stage_mode": "right_edge",
        "crop_x": (0.00, 1.00),
        "crop_y": (0.42, 0.77),
        "feather_left": 0.38,
        "left_bokeh_mix": 0.22,
        "left_fade_end": 0.48,
        "left_fade_strength": 0.86,
        "gear_shade": 0.52,
        "accent": COBALT_BRIGHT,
        "glow_cx": 0.76,
    },
]


# ---------------------------------------------------------------------------
# Strict From-Scratch Round-Trip Verifier & Visual Contact Sheet Renderer
# ---------------------------------------------------------------------------

def parse_utoc_from_scratch(
    utoc_path: Path, ucas_path: Path, check_sorted: bool = True
) -> Tuple[dict, Dict[str, Tuple[int, bytes, bytes]]]:
    """Independently parse, decrypt, decompress, and hash-verify an IoStore v2 container."""
    utoc = utoc_path.read_bytes()
    ucas = ucas_path.read_bytes()
    assert utoc[:16] == b"-==--==--==--==-", "Bad UTOC magic"
    ver = utoc[16]
    hdr_sz, n, nb, es, nm, ms, bs, ds = struct.unpack_from("<8I", utoc, 20)
    parts = struct.unpack_from("<I", utoc, 52)[0]
    cont_id = struct.unpack_from("<Q", utoc, 56)[0]
    flags = utoc[80]
    enc = bool(flags & 0x02)
    signed = bool(flags & 0x04)
    assert ver == 2 and hdr_sz == 144 and es == 12 and ms == 32 and bs == 65536 and not signed

    cids = [utoc[hdr_sz + i * 12 : hdr_sz + (i + 1) * 12] for i in range(n)]
    lb = hdr_sz + n * 12
    locs = [
        (int.from_bytes(utoc[lb + i * 10 : lb + i * 10 + 5], "big"),
         int.from_bytes(utoc[lb + i * 10 + 5 : lb + i * 10 + 10], "big"))
        for i in range(n)
    ]
    bo = hdr_sz + n * 22
    blocks = utoc[bo : bo + nb * 12]
    mo = bo + nb * 12
    methods = [utoc[mo + i * ms : mo + (i + 1) * ms].split(b"\x00", 1)[0] for i in range(nm)]
    do = mo + nm * ms
    meta_off = do + ds
    assert len(utoc) == meta_off + n * 33, f"UTOC length mismatch: {len(utoc)} vs {meta_off + n * 33}"

    dir_raw = aes_ecb_decrypt(utoc[do:meta_off]) if enc else utoc[do:meta_off]
    pos = 0
    def u32() -> int:
        nonlocal pos
        v = struct.unpack_from("<I", dir_raw, pos)[0]; pos += 4; return v
    def rstr() -> str:
        nonlocal pos
        ln = u32(); s = dir_raw[pos : pos + ln - 1].decode("utf-8"); pos += ln; return s

    mount = rstr()
    dc = u32(); dirs = [struct.unpack_from("<4I", dir_raw, pos + i * 16) for i in range(dc)]; pos += dc * 16
    fc = u32(); files = [struct.unpack_from("<3I", dir_raw, pos + i * 12) for i in range(fc)]; pos += fc * 12
    sc = u32(); strings = [rstr() for _ in range(sc)]

    NONE = 0xFFFFFFFF
    file_map: Dict[str, int] = {}
    stack = [(0, "")]; seen = set()
    while stack:
        idx, par = stack.pop()
        if idx in seen or idx >= dc:
            continue
        seen.add(idx)
        ni, ch, sb, fi = dirs[idx]
        p = par + (strings[ni] + "/" if ni != NONE else "")
        if sb != NONE:
            stack.append((sb, par))
        if ch != NONE:
            stack.append((ch, p))
        while fi != NONE:
            fni, nxt, ci = files[fi]
            file_map[p + strings[fni]] = ci
            fi = nxt

    def read_chunk(ci: int) -> bytes:
        start, size = locs[ci]
        end = start + size
        fb = start // bs
        lb_ = (end - 1) // bs
        out = bytearray()
        for bi in range(fb, lb_ + 1):
            blk = blocks[bi * 12 : bi * 12 + 12]
            off = int.from_bytes(blk[0:5], "little")
            csz = int.from_bytes(blk[5:8], "little")
            usz = int.from_bytes(blk[8:11], "little")
            m = blk[11]
            rlen = ((csz + 15) & ~15) if enc else csz
            raw_blk = ucas[off : off + rlen]
            if enc:
                raw_blk = aes_ecb_decrypt(raw_blk)
            raw_blk = raw_blk[:csz]
            dec = raw_blk if m == 0 else zlib.decompress(raw_blk)
            assert len(dec) == usz, f"Block {bi} usz mismatch: {len(dec)} vs {usz}"
            bstart = bi * bs
            out.extend(dec[max(start, bstart) - bstart : min(end, bstart + len(dec)) - bstart])
        return bytes(out[:size])

    # Verify ALL chunk hashes (SHA-1) & ContainerHeader
    for ci in range(n):
        data = read_chunk(ci)
        meta_h = utoc[meta_off + ci * 33 : meta_off + ci * 33 + 32]
        exp_sha1 = hashlib.sha1(data).digest() + b"\x00" * 12
        assert meta_h == exp_sha1, f"Chunk {ci} SHA-1 FIoChunkHash mismatch!"

    # Verify ContainerHeader at index 0
    assert cids[0][11] == 0x0A, "Chunk[0] must be ContainerHeader (0x0A)"
    ch = read_chunk(0)
    ch_cid, ch_pkg_cnt = struct.unpack_from("<QI", ch, 0)
    uasset_cnt = sum(1 for c in cids if c[11] == 0x02)
    assert ch_cid == cont_id and ch_pkg_cnt == uasset_cnt, f"ContainerHeader mismatch: {ch_cid:#x}/{ch_pkg_cnt} vs {uasset_cnt}"

    # Verify u64 ascending order of Chunks[1..N-1]
    if check_sorted:
        u64s = [struct.unpack("<Q", c[:8])[0] for c in cids[1:]]
        assert u64s == sorted(u64s), "Chunks[1:] not sorted ascending by PackageId"

    decoded_files: Dict[str, Tuple[int, bytes, bytes]] = {}
    for rel, ci in file_map.items():
        decoded_files[rel] = (ci, cids[ci], read_chunk(ci))

    meta_info = {
        "n": n, "nb": nb, "flags": flags, "parts": parts,
        "cont_id": cont_id, "mount": mount, "methods": [m.decode() for m in methods],
        "file_count": len(file_map),
    }
    return meta_info, decoded_files


def decode_zen_bgra_uasset(raw: bytes) -> Tuple[Image.Image, dict]:
    """Independently validate full UE4.26 ZenPackage header, canonical FName, hashes, offsets & BGRA pixels."""
    vals = struct.unpack_from("<QQ12I", raw, 0)
    (
        name_fm, src_fm, pkg_flags, cooked_hdr,
        nm_off, nm_sz, nh_off, nh_sz,
        imp_off, exp_off, eb_off, gd_off, gd_sz, _pad,
    ) = vals
    assert pkg_flags == 0x80000000 and nm_off == 64
    assert name_fm == src_fm, "Summary.Name != Summary.SourceName"

    pos = nm_off
    nmap: List[str] = []
    while pos < nm_off + nm_sz:
        nlen = int.from_bytes(raw[pos : pos + 2], "big")
        pos += 2
        nmap.append(raw[pos : pos + nlen].decode("ascii"))
        pos += nlen
    assert pos == nm_off + nm_sz

    algo = struct.unpack_from("<Q", raw, nh_off)[0]
    assert algo == 0x00000000C1640000 and nh_sz == 8 + len(nmap) * 8
    for i, s in enumerate(nmap):
        assert split_ue_fname(s)[1] == 0, f"Illegal unsplit numbered FName in NameMap[{i}]: {s!r}"
        stored_h = struct.unpack_from("<Q", raw, nh_off + 8 + i * 8)[0]
        assert stored_h == cityhash64(s.lower().encode("utf-8")), f"NameMap hash mismatch at {i}: {s}"

    def decode_fm(fm: int) -> Tuple[str, int, str]:
        idx = fm & 0x3FFFFFFF
        typ = (fm >> 30) & 3
        num = (fm >> 32) & 0xFFFFFFFF
        assert typ == 0 and idx < len(nmap), f"Invalid FMappedName: {fm:#x}"
        base = nmap[idx]
        full = f"{base}_{num - 1}" if num > 0 else base
        return base, num, full

    ser_start = gd_off + gd_sz
    diff = cooked_hdr - ser_start
    exp = struct.unpack_from("<QQQQQQQQII", raw, exp_off)
    assert exp[0] == cooked_hdr and exp[1] == len(raw) - ser_start
    _, pkg_num, pkg_name = decode_fm(name_fm)
    _, obj_num, obj_name = decode_fm(exp[2])
    assert exp[7] == ue_public_export_hash(pkg_name, obj_name), f"PublicExportHash mismatch for {pkg_name}/{obj_name}"

    # Walk FPropertyTags to reach UTexture2D::Serialize body
    q = ser_start
    while True:
        ni, _ = struct.unpack_from("<II", raw, q); q += 8
        pn = nmap[ni]
        if pn == "None":
            break
        ti, _ = struct.unpack_from("<II", raw, q); q += 8
        pt = nmap[ti]
        psz, _ = struct.unpack_from("<II", raw, q); q += 8
        if pt == "StructProperty":
            q += 8 + 16 + 1 + psz
        elif pt == "ByteProperty":
            ei, _ = struct.unpack_from("<II", raw, q)
            q += 8 + 1 + (psz if nmap[ei] == "None" else 8)
        elif pt == "BoolProperty":
            q += 2
        else:
            q += 1 + psz

    assert struct.unpack_from("<I", raw, q)[0] == 0; q += 4
    assert raw[q : q + 4] == b"\x01\x00\x01\x00"; q += 4
    assert struct.unpack_from("<I", raw, q)[0] == 1; q += 4
    pfn_i, _ = struct.unpack_from("<II", raw, q); q += 8
    skip_off = struct.unpack_from("<q", raw, q)[0]; q += 8
    assert skip_off == diff + len(raw) - 8, f"SkipOffset mismatch: {skip_off}"

    sx, sy, packed = struct.unpack_from("<III", raw, q); q += 12
    fslen = struct.unpack_from("<i", raw, q)[0]; q += 4
    fmt_str = raw[q : q + fslen - 1].decode("ascii")
    assert fmt_str == "PF_B8G8R8A8" and fmt_str == nmap[pfn_i]
    q += fslen
    first_mip, num_mips = struct.unpack_from("<ii", raw, q); q += 8
    assert first_mip == 0 and num_mips >= 1
    mips_info = []
    img0: Optional[Image.Image] = None
    for mi in range(num_mips):
        cooked = struct.unpack_from("<i", raw, q)[0]; q += 4
        bflags, ec, dsz, foff = struct.unpack_from("<IIIq", raw, q); q += 20
        assert cooked == 1 and bflags == 0x48 and ec == dsz
        assert foff == q + diff, f"Mip {mi} OffsetInFile mismatch: {foff} != {q + diff}"
        payload = raw[q : q + dsz]; q += dsz
        mx, my, mz = struct.unpack_from("<iii", raw, q); q += 12
        assert mx * my * 4 == dsz and mz == 1
        mips_info.append((mx, my, dsz))
        if img0 is None:
            img0 = Image.frombytes("RGBA", (mx, my), payload, "raw", "BGRA")
    assert img0 is not None
    # Verify trailing bIsVirtual=0 + FName("None") (12 bytes)
    assert len(raw) - q == 12
    t_zero, t_ni, t_nn = struct.unpack_from("<3I", raw, q)
    assert t_zero == 0 and nmap[t_ni] == "None" and t_nn == 0
    a_min, a_max = img0.getchannel("A").getextrema()
    return img0, {
        "pkg": pkg_name, "obj": obj_name, "pkg_num": pkg_num, "obj_num": obj_num,
        "w": sx, "h": sy, "num_mips": num_mips, "mips": mips_info,
        "alpha_min": a_min, "alpha_max": a_max,
    }


def render_preview_contact_sheet(
    decoded_tex: Dict[str, Tuple[Image.Image, dict]],
    banner_imgs: List[Tuple[str, Image.Image]],
    out_path: Path,
) -> None:
    """Render comprehensive multi-tile decoded visual verification contact sheet (v47 AAA UCL)."""
    W = 2480
    PAD = 18
    BG = NAVY_DEEP

    f_hdr = art10.load_broadcast_font(36, "Bold Condensed")
    f_sec = art10.load_broadcast_font(24, "Bold Condensed")
    f_lbl = art10.load_broadcast_font(16, "SemiBold Condensed")
    f_sub = art10.load_broadcast_font(13, "Regular")

    def make_checker(w: int, h: int, sq: int = 10) -> Image.Image:
        ck = Image.new("RGB", (w, h), (14, 24, 42))
        cd = ImageDraw.Draw(ck)
        for y in range(0, h, sq):
            for x in range(0, w, sq):
                if ((x // sq) + (y // sq)) % 2 == 0:
                    cd.rectangle([x, y, x + sq - 1, y + sq - 1], fill=(24, 38, 64))
        return ck

    def paste_fit(sheet: Image.Image, img: Image.Image, x: int, y: int, tw: int, th: int, checker: bool = True) -> None:
        bg = make_checker(tw, th) if checker else Image.new("RGB", (tw, th), (8, 16, 32))
        iw, ih = img.size
        scale = min((tw - 10) / max(1, iw), (th - 10) / max(1, ih))
        nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
        rs = img.convert("RGBA").resize((nw, nh), Image.Resampling.LANCZOS)
        bg.paste(rs, ((tw - nw) // 2, (th - nh) // 2), rs)
        sheet.paste(bg, (x, y))

    def mirror_pitch_preview(left_img: Image.Image, grass_img: Image.Image) -> Image.Image:
        """Simulate UE4's exact 2x horizontal mirror [left_half | flip_h(left_half)] over PitchGrass."""
        lw, lh = left_img.size
        full = Image.new("RGBA", (lw * 2, lh), (*NAVY_DEEP, 255))
        g = grass_img.convert("RGBA").resize((lw * 2, lh), Image.Resampling.LANCZOS)
        full = Image.alpha_composite(full, g)
        lines_full = Image.new("RGBA", (lw * 2, lh), (0, 0, 0, 0))
        lines_full.paste(left_img, (0, 0))
        lines_full.paste(left_img.transpose(Image.Transpose.FLIP_LEFT_RIGHT), (lw, 0))
        return Image.alpha_composite(full, lines_full)

    H = 3680
    sheet = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(sheet)

    d.text((PAD, 18), "HAYO FOOTBALL v47  —  IN-GAME UI (pc9971), LEFT-HALF PITCH MIRROR CHECK & ALL 11 ZERO-TEXT /prd/ BANNERS", font=f_hdr, fill=ICE_SILVER)
    d.text((PAD, 62), "90 Decoded PF_B8G8R8A8 UI Textures (pc9971_mobile_and.{pak,utoc,ucas}, pakchunk9971, PakOrder=300+)  ·  ZERO Rival Cutouts  ·  ONLY Custom MU 07-08 Legends", font=f_sub, fill=SILVER_SOFT)
    d.line([(PAD, 92), (W - PAD, 92)], fill=CYAN_ELECTRIC, width=2)

    y = 108
    # --- SECTION 1: Home Bottom Dock (6) + Chrome (5) ---
    d.text((PAD, y), "1. HOME SCREEN BOTTOM DOCK (6/6 · 204×140 FROSTED GLASS) & UNIVERSAL CHROME", font=f_sec, fill=CYAN_GLOW)
    y += 32
    dock_keys = [
        ("Dock: Match", "ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Home_Match.uasset"),
        ("Dock: MyTeam", "ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Home_MyTeam.uasset"),
        ("Dock: Contract", "ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Home_Contract.uasset"),
        ("Dock: Objective", "ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Home_Objective.uasset"),
        ("Dock: MiniGame", "ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Home_MiniGame.uasset"),
        ("Dock: Pass", "ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Home_Pass.uasset"),
    ]
    tw = (W - PAD * 7) // 6
    th = 164
    for i, (lbl, k) in enumerate(dock_keys):
        x = PAD + i * (tw + PAD)
        img, m = decoded_tex[k]
        d.rectangle([x - 1, y - 1, x + tw, y + th + 34], outline=SLATE_BORDER, fill=(9, 18, 36))
        paste_fit(sheet, img, x, y, tw, th, True)
        d.text((x + 8, y + th + 6), f"{lbl} ({m['w']}×{m['h']})", font=f_lbl, fill=ICE_SILVER)
    y += th + 46

    chrome_keys = [
        ("BGCommonWide (art_04)", "ui/Data/Widget/Parts/Components/BG/SwitchBG_Original/Tex720/BGCommonWide.uasset"),
        ("CmnFooterBtnNavi (< Back)", "ui/Data/Widget/Parts/Screen/CmnFooter/Tex720/CmnFooterBtnNavi.uasset"),
        ("CmnFooterBtnAction (6 mips)", "ui/Data/Widget/Parts/Screen/CmnFooter/Tex720/CmnFooterBtnAction.uasset"),
        ("Card 3D Crest (36×36)", "ui/Data/Widget/Parts/Components/Placeholders/UiPlayerCard/Tex720/UiPlayerCardInfo_eFootballLogo.uasset"),
        ("Extras UserBanner_00001", "ui/Data/Thumbnail/UserBanner/UserBanner_Icon_00001.uasset"),
    ]
    tw5 = (W - PAD * 6) // 5
    th5 = 166
    for i, (lbl, k) in enumerate(chrome_keys):
        x = PAD + i * (tw5 + PAD)
        img, m = decoded_tex[k]
        d.rectangle([x - 1, y - 1, x + tw5, y + th5 + 36], outline=SLATE_BORDER, fill=(9, 18, 36))
        paste_fit(sheet, img, x, y, tw5, th5, True)
        d.text((x + 8, y + th5 + 8), f"{lbl} [m={m['num_mips']}]", font=f_lbl, fill=ICE_SILVER)
    y += th5 + 50

    # --- SECTION 2: ModeMainMenu Photographic Cards (ZERO Rival Cutouts — ONLY Custom MU 07-08!) ---
    d.text((PAD, y), "2. MODEMAINMENU CARDS (32 TOTAL · ZERO RIVAL CUTOUTS · ONLY CUSTOM MU 07-08 LEGENDS & COHESIVE AAA ART)", font=f_sec, fill=CYAN_GLOW)
    y += 32
    bg_grad_main, _ = decoded_tex["ui/Data/Widget/Mode/eFWorld/ModeMainMenuMyTeam/Tex720/ModeMainMenuMyTeam_BlackGradation.uasset"]
    bg_grad_sub, _ = decoded_tex["ui/Data/Widget/Mode/eFWorld/ModeMainMenuMyTeam/Tex720/ModeMainMenuMyTeam_ChoiceSubBlackGradation.uasset"]
    card_tiles = [
        ("SpecialPlayers (ov pc9262!)", Image.alpha_composite(decoded_tex["ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractChoiceMainImgSpecialPlayerList.uasset"][0], bg_grad_main), "art_15 + CR7/Vidic/Evra"),
        ("Contract: Ticket", Image.alpha_composite(decoded_tex["ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractChoiceMainImgExchangeTicket.uasset"][0], bg_grad_main), "art_07 + Carrick & Brown"),
        ("MyTeam: Players", Image.alpha_composite(decoded_tex["ui/Data/Widget/Mode/eFWorld/ModeMainMenuMyTeam/Tex720/ModeMainMenuMyTeamChoiceMainImgPlayer.uasset"][0], bg_grad_main), "art_14 Walkout Trio"),
        ("MyTeam: Game Plan", Image.alpha_composite(decoded_tex["ui/Data/Widget/Mode/eFWorld/ModeMainMenuMyTeam/Tex720/ModeMainMenuMyTeamChoiceMainImgGamePlan.uasset"][0], bg_grad_main), "art_06 Tactics Glass"),
        ("Match: Events", Image.alpha_composite(decoded_tex["ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatchChoiceMainImgEvent.uasset"][0], bg_grad_main), "art_05 Rain Tunnel"),
        ("Contract: Pack", Image.alpha_composite(decoded_tex["ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractChoiceMainImgPack.uasset"][0], bg_grad_main), "Pure art_07 Vault"),
        ("Shop: Coins", Image.alpha_composite(decoded_tex["ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Shop_Img_eFootBallCoins.uasset"][0], bg_grad_main), "art_12 Trophy (Hero)"),
        ("Shop: GP", Image.alpha_composite(decoded_tex["ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Shop_Img_Gp.uasset"][0], bg_grad_main), "art_12 Trophy (Crown)"),
    ]
    tw8 = (W - PAD * 9) // 8
    th8 = 336
    for i, (lbl, img, sub) in enumerate(card_tiles):
        x = PAD + i * (tw8 + PAD)
        d.rectangle([x - 1, y - 1, x + tw8, y + th8 + 44], outline=SLATE_BORDER, fill=(9, 18, 36))
        paste_fit(sheet, img, x, y, tw8, th8, True)
        d.text((x + 6, y + th8 + 5), lbl, font=f_lbl, fill=ICE_SILVER)
        d.text((x + 6, y + th8 + 23), sub, font=f_sub, fill=CYAN_GLOW)
    y += th8 + 54

    card_tiles_2 = [
        ("Match: League", Image.alpha_composite(decoded_tex["ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatchChoiceMainImgeFootballLeague.uasset"][0], bg_grad_main), "art_13 Aerial Bowl"),
        ("Match: Compe", Image.alpha_composite(decoded_tex["ui/Data/Widget/Mode/eFWorld/ModeMainMenuMatch/Tex720/ModeMainMenuMatchChoiceMainImgCompe.uasset"][0], bg_grad_main), "art_05 Tunnel + Crest"),
        ("Contract: Assets", Image.alpha_composite(decoded_tex["ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractChoiceMainImgAssets.uasset"][0], bg_grad_main), "Pure art_07 + Crest"),
        ("Training: SkillUp", Image.alpha_composite(decoded_tex["ui/Data/Widget/General/TopMenu/TopMenu/Tex720/TopMenuChoice_Training_Img_SkillUp.uasset"][0], bg_grad_main), "art_11 Curl Arc"),
        ("Sub: StdPlayer", Image.alpha_composite(decoded_tex["ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractChoiceSubImgStandardPlayer.uasset"][0], bg_grad_sub), "art_14 Walkout Trio"),
        ("Sub: Uniform", Image.alpha_composite(decoded_tex["ui/Data/Widget/Mode/eFWorld/ModeMainMenuMyTeam/Tex720/ModeMainMenuMyTeamChoiceSubImgUniform.uasset"][0], bg_grad_sub), "art_06 Locker Kits"),
        ("Sub: Stadium", Image.alpha_composite(decoded_tex["ui/Data/Widget/Mode/eFWorld/ModeMainMenuMyTeam/Tex720/ModeMainMenuMyTeamChoiceSubImgStadium.uasset"][0], bg_grad_sub), "art_13 Aerial Bowl"),
        ("Sub: Analyst", Image.alpha_composite(decoded_tex["ui/Data/Widget/Mode/eFWorld/ModeMainMenuMyTeam/Tex720/ModeMainMenuMyTeamChoiceSubImgAnalyst.uasset"][0], bg_grad_sub), "art_10 3D Dome"),
    ]
    th8b = 256
    for i, (lbl, img, sub) in enumerate(card_tiles_2):
        x = PAD + i * (tw8 + PAD)
        d.rectangle([x - 1, y - 1, x + tw8, y + th8b + 44], outline=SLATE_BORDER, fill=(9, 18, 36))
        paste_fit(sheet, img, x, y, tw8, th8b, True)
        d.text((x + 6, y + th8b + 5), lbl, font=f_lbl, fill=ICE_SILVER)
        d.text((x + 6, y + th8b + 23), sub, font=f_sub, fill=CYAN_GLOW)
    y += th8b + 56

    # --- SECTION 3: Game Plan LEFT-HALF Textures + 2x Horizontally Mirrored Pitch Verification + Scoreboard ---
    d.text((PAD, y), "3. GAME PLAN LEFT-HALF PITCH TEXTURES & SIMULATED 2× HORIZONTAL MIRROR CHECK ([left | flip_h(left)]) + SCOREBOARD", font=f_sec, fill=CYAN_GLOW)
    y += 32
    pf_norm, m_pfn = decoded_tex["ui/Data/Widget/General/Modals/GameplanCustom/Tex720/GamePlanCustomPitchFrame.uasset"]
    pf_off, m_pfo = decoded_tex["ui/Data/Widget/General/Modals/GameplanCustom/Tex720/GamePlanCustomPitchFrame_Offense.uasset"]
    pf_def, m_pfd = decoded_tex["ui/Data/Widget/General/Modals/GameplanCustom/Tex720/GamePlanCustomPitchFrame_Defense.uasset"]
    pf_mini, m_pfm = decoded_tex["ui/Data/Widget/General/Modals/GameplanCustom/Tex720/GamePlanCustomPitch.uasset"]
    pf_grass, m_pfg = decoded_tex["ui/Data/Widget/General/Modals/GameplanCustom/Tex720/GamePlanCustomPitchGrass.uasset"]

    mir_norm = mirror_pitch_preview(pf_norm, pf_grass)
    mir_off = mirror_pitch_preview(pf_off, pf_grass)
    mir_def = mirror_pitch_preview(pf_def, pf_grass)
    mir_mini = mirror_pitch_preview(pf_mini, pf_grass)

    gp_sb_tiles = [
        (f"RAW Left-Half PitchFrame ({m_pfn['w']}×{m_pfn['h']})", pf_norm, True),
        (f"RAW Left-Half Offense ({m_pfo['w']}×{m_pfo['h']})", pf_off, True),
        (f"RAW Left-Half Defense ({m_pfd['w']}×{m_pfd['h']})", pf_def, True),
        (f"RAW Left-Half MiniPitch ({m_pfm['w']}×{m_pfm['h']})", pf_mini, True),
        ("2× MIRRORED PitchFrame Normal (864×856)", mir_norm, False),
        ("2× MIRRORED PitchFrame Offense (864×856)", mir_off, False),
        ("2× MIRRORED PitchFrame Defense (864×856)", mir_def, False),
        ("2× MIRRORED MiniPitch (464×464)", mir_mini, False),
        (f"PitchGrass [A={m_pfg['alpha_min']}..{m_pfg['alpha_max']}]", pf_grass, True),
        ("GameplanScreenshotBg (1560×960)", decoded_tex["ui/Data/Widget/General/Modals/GameplanScreenshot/Tex720/GameplanScreenshotBg.uasset"][0], False),
        ("MatchTimePlate_0 (350×50)", decoded_tex["ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchTime/Tex720/MatchTimePlate_0.uasset"][0], True),
        ("MatchCardBase (1560×368)", decoded_tex["ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchCard/Tex720/MatchCardBase.uasset"][0], False),
    ]
    tw4 = (W - PAD * 5) // 4
    th4 = 236
    for idx, (lbl, img, use_chk) in enumerate(gp_sb_tiles):
        r, c = divmod(idx, 4)
        x = PAD + c * (tw4 + PAD)
        yy_ = y + r * (th4 + 42)
        outline_col = CYAN_ELECTRIC if "2× MIRRORED" in lbl else SLATE_BORDER
        d.rectangle([x - 1, yy_ - 1, x + tw4, yy_ + th4 + 32], outline=outline_col, fill=(9, 18, 36))
        paste_fit(sheet, img, x, yy_, tw4, th4, use_chk)
        d.text((x + 8, yy_ + th4 + 7), lbl, font=f_lbl, fill=CYAN_GLOW if "2× MIRRORED" in lbl else ICE_SILVER)
    y += 3 * (th4 + 42) + 18

    # --- SECTION 4: ALL 11 Offline Home Carousel & Match Creative Posters (1536x420 — ZERO BAKED TEXT!) ---
    d.text((PAD, y), "4. ALL 11 OFFLINE /prd/ CAROUSEL & MATCH BANNERS (1536×420 · ZERO BAKED TEXT · ZERO RIVAL STICKERS · CLEAN GEAR ZONE)", font=f_sec, fill=CYAN_GLOW)
    y += 32
    btw = (W - PAD * 3) // 2
    bth = 192
    for idx, (lbl, bimg) in enumerate(banner_imgs[:11]):
        r, c = divmod(idx, 2)
        x = PAD + c * (btw + PAD)
        yy_ = y + r * (bth + 30)
        d.rectangle([x - 1, yy_ - 1, x + btw, yy_ + bth + 24], outline=COBALT_BRIGHT, fill=(8, 16, 32))
        paste_fit(sheet, bimg, x, yy_, btw, bth, False)
        d.text((x + 8, yy_ + bth + 4), lbl, font=f_lbl, fill=CHROME_LIGHT)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG", optimize=True)


def _wcag_rel_lum(rgb: Sequence[float]) -> float:
    def _lin(c: float) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4
    return 0.2126 * _lin(float(rgb[0])) + 0.7152 * _lin(float(rgb[1])) + 0.0722 * _lin(float(rgb[2]))


def _wcag_contrast_ratio(rgb1: Sequence[float], rgb2: Sequence[float]) -> float:
    l1, l2 = _wcag_rel_lum(rgb1), _wcag_rel_lum(rgb2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def render_scoreboard_v48_preview(
    decoded_tex: Dict[str, Tuple[Image.Image, dict]],
    out_path: Path,
) -> dict:
    """Render cropped v48 scoreboard contrast verification preview from ROUND-TRIP DECODED pc9971 textures.

    Simulates Konami's exact observed MatchTime UMG widget layout (measured from live_v47_07_match_scoreboard_v47.png):
      [HomeKit] | [UZB (#FFFF00) on Plate_0] | [0 | 0 (#000064) on Plate_1] | [POR (#FFFF00) on Plate_0]
      | [AwayKit] | [0:00 (#000064) on Plate_1] | [+3 (#000064) on Plate_2] | [MatchTimeLogo 3D Crest]
    Plus raw decoded MatchTimePlate_{0,1,2}, MatchScorePlate_{0,1,2} swatches, and simulated MatchScore bar.
    """
    p0 = decoded_tex["ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchTime/Tex720/MatchTimePlate_0.uasset"][0]
    p1 = decoded_tex["ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchTime/Tex720/MatchTimePlate_1.uasset"][0]
    p2 = decoded_tex["ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchTime/Tex720/MatchTimePlate_2.uasset"][0]
    logo = decoded_tex["ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchTime/Tex720/MatchTimeLogo.uasset"][0]
    ms0 = decoded_tex["ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchScore/Tex720/MatchScorePlate_0.uasset"][0]
    ms1 = decoded_tex["ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchScore/Tex720/MatchScorePlate_1.uasset"][0]
    ms2 = decoded_tex["ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchScore/Tex720/MatchScorePlate_2.uasset"][0]

    # Compute exact WCAG contrast metrics against Konami's measured inks:
    # Team ink: #FFFF00 (255,255,0) & #FFFFFF; Numeral ink: #000064 (0,0,100) & #0A1638 (10,22,56)
    ink_team_y = (255, 255, 0)
    ink_num_live = (0, 0, 100)      # Measured directly from live_v47_07_match_scoreboard_v47.png
    ink_num_navy = (10, 22, 56)     # #0A1638 reference dark navy
    a0 = np.array(p0.convert("RGB"))
    a1 = np.array(p1.convert("RGB"))
    a2 = np.array(p2.convert("RGB"))
    m0_mid = a0[10:42, 20:330].mean(axis=(0, 1))
    m1_mid = a1[10:42, 10:90].mean(axis=(0, 1))
    m2_mid = a2[10:42, 10:90].mean(axis=(0, 1))
    ms0_rgb = np.array(ms0.convert("RGB"))[1, 1]
    ms1_rgb = np.array(ms1.convert("RGB"))[1, 1]
    ms2_rgb = np.array(ms2.convert("RGB"))[1, 1]
    metrics = {
        "p0_yellow_cr": _wcag_contrast_ratio(ink_team_y, m0_mid),
        "p1_navy_cr": _wcag_contrast_ratio(ink_num_live, m1_mid),
        "p1_0a1638_cr": _wcag_contrast_ratio(ink_num_navy, m1_mid),
        "p2_navy_cr": _wcag_contrast_ratio(ink_num_live, m2_mid),
        "ms0_yellow_cr": _wcag_contrast_ratio(ink_team_y, ms0_rgb),
        "ms1_navy_cr": _wcag_contrast_ratio(ink_num_live, ms1_rgb),
        "ms2_navy_cr": _wcag_contrast_ratio(ink_num_live, ms2_rgb),
    }

    # Build a crisp simulated live in-match scoreboard strip at exact measured Android 16 geometry (67px bar height)
    def build_simulated_bar(include_stoppage: bool = True) -> Image.Image:
        bw = 860 if include_stoppage else 740
        bh = 104
        # Use authentic stadium crowd crop from live_v47 screenshot if available, else dark stadium bokeh
        if LIVE_V47_SCOREBOARD_SHOT.is_file():
            raw_shot = Image.open(LIVE_V47_SCOREBOARD_SHOT).convert("RGBA")
            # Sample stadium crowd just to the right of scoreboard so background is 100% authentic live crowd
            crowd = raw_shot.crop((760, 12, 760 + bw, 12 + bh))
            canvas = crowd.copy()
        else:
            canvas = render_bg_common(bw, bh).convert("RGBA")

        bar_y = 18
        bar_h = 68  # 50 * 1.36 exact live scale
        x_home_kit = 24
        kit_w = 7
        x_bar = x_home_kit + kit_w          # 31
        seg_w = 136                         # exact measured width of UZB, SCORE, POR, CLOCK
        x_score = x_bar + seg_w             # 167
        x_por = x_score + seg_w             # 303
        x_away_kit = x_por + seg_w          # 439
        x_clock = x_away_kit + kit_w        # 446
        x_stop = x_clock + seg_w + 4        # 586
        stop_w = 96

        # 1. MatchTimePlate_0 backing bar across UZB + SCORE + POR (408x68)
        p0_rs = p0.resize((seg_w * 3, bar_h), Image.Resampling.LANCZOS)
        canvas.alpha_composite(p0_rs, (x_bar, bar_y))

        # 2. MatchTimePlate_1 overlaid on SCORE (0 0) and CLOCK (0:00)
        p1_rs = p1.resize((seg_w, bar_h), Image.Resampling.LANCZOS)
        canvas.alpha_composite(p1_rs, (x_score, bar_y))
        canvas.alpha_composite(p1_rs, (x_clock, bar_y))

        # 3. Optional MatchTimePlate_2 stoppage time pill (+3)
        if include_stoppage:
            p2_rs = p2.resize((stop_w, bar_h), Image.Resampling.LANCZOS)
            canvas.alpha_composite(p2_rs, (x_stop, bar_y))
            logo_x = x_stop + stop_w + 8
        else:
            logo_x = x_clock + seg_w + 8

        # 4. Home & Away Kit color bars + subtle center score separator (matching Konami's UMG overlay)
        ov = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        od.rectangle([x_home_kit, bar_y, x_home_kit + kit_w - 1, bar_y + bar_h // 2 - 1], fill=(224, 224, 224, 255))
        od.rectangle([x_home_kit, bar_y + bar_h // 2, x_home_kit + kit_w - 1, bar_y + bar_h - 1], fill=(38, 38, 38, 255))
        od.rectangle([x_away_kit, bar_y, x_away_kit + kit_w - 1, bar_y + bar_h // 2 - 1], fill=(186, 46, 70, 255))
        od.rectangle([x_away_kit, bar_y + bar_h // 2, x_away_kit + kit_w - 1, bar_y + bar_h - 1], fill=(24, 109, 108, 255))
        # Subtle center hairline between Home score & Away score
        cx_sc = x_score + seg_w // 2
        od.line([(cx_sc, bar_y + 10), (cx_sc, bar_y + bar_h - 10)], fill=(120, 152, 198, 175), width=2)

        # 5. Simulate Konami's exact text inks: bright yellow #FFFF00 UZB/POR, dark navy #000064 0 0 / 0:00 / +3
        f_team = art10.load_broadcast_font(42, "Bold Condensed")
        f_num = art10.load_broadcast_font(44, "Bold Condensed")
        f_clk = art10.load_broadcast_font(40, "Bold Condensed")
        od.text((x_bar + seg_w // 2, bar_y + bar_h // 2), "UZB", font=f_team, fill=(255, 255, 0, 255), anchor="mm")
        od.text((x_score + seg_w // 4, bar_y + bar_h // 2), "0", font=f_num, fill=ink_num_live + (255,), anchor="mm")
        od.text((x_score + (3 * seg_w) // 4, bar_y + bar_h // 2), "0", font=f_num, fill=ink_num_live + (255,), anchor="mm")
        od.text((x_por + seg_w // 2, bar_y + bar_h // 2), "POR", font=f_team, fill=(255, 255, 0, 255), anchor="mm")
        od.text((x_clock + seg_w // 2, bar_y + bar_h // 2), "0:00", font=f_clk, fill=ink_num_live + (255,), anchor="mm")
        if include_stoppage:
            od.text((x_stop + stop_w // 2, bar_y + bar_h // 2), "+3", font=f_clk, fill=ink_num_live + (255,), anchor="mm")
        canvas = Image.alpha_composite(canvas, ov)

        # 6. Decoded MatchTimeLogo 3D Chrome Crest
        logo_rs = logo.resize((64, 64), Image.Resampling.LANCZOS)
        canvas.alpha_composite(logo_rs, (logo_x, bar_y + (bar_h - 64) // 2))
        return canvas.convert("RGB")

    sim_full = build_simulated_bar(include_stoppage=True)
    sim_match = build_simulated_bar(include_stoppage=False)

    # Assemble clean verification sheet
    W, H = 1760, 1020
    PAD = 24
    sheet = Image.new("RGB", (W, H), NAVY_DEEP)
    d = ImageDraw.Draw(sheet)
    f_hdr = art10.load_broadcast_font(32, "Bold Condensed")
    f_sec = art10.load_broadcast_font(22, "Bold Condensed")
    f_lbl = art10.load_broadcast_font(16, "SemiBold Condensed")
    f_sub = art10.load_broadcast_font(14, "Regular")

    d.text((PAD, 18), "HAYO FOOTBALL v48  —  IN-MATCH SCOREBOARD CONTRAST UPGRADE (DECODED pc9971 VERIFICATION)", font=f_hdr, fill=ICE_SILVER)
    d.text(
        (PAD, 58),
        f"MatchTimePlate_0 (#07142B dark navy · Yellow CR={metrics['p0_yellow_cr']:.1f}:1)  ·  "
        f"MatchTimePlate_1 (#E4EFFC->#C9DDF6 pearl · #000064 CR={metrics['p1_navy_cr']:.1f}:1, was ~1.3:1!)  ·  "
        f"MatchTimePlate_2 (CR={metrics['p2_navy_cr']:.1f}:1)  ·  Razor 2px #00D4FF Top Hairline",
        font=f_sub,
        fill=CYAN_GLOW,
    )
    d.line([(PAD, 84), (W - PAD, 84)], fill=CYAN_ELECTRIC, width=2)

    y = 100
    # Row 1: BEFORE vs AFTER 1:1 Scale Side-by-Side
    d.text((PAD, y), "1. LIVE v47 BEFORE (LOW-CONTRAST DARK COBALT)  vs  v48 AFTER (DECODED pc9971 FROSTED PEARL SCORE & CLOCK PILLS)", font=f_sec, fill=CYAN_GLOW)
    y += 32
    if LIVE_V47_SCOREBOARD_SHOT.is_file():
        before_crop = Image.open(LIVE_V47_SCOREBOARD_SHOT).convert("RGB").crop((120, 14, 860, 118))
        d.rectangle([PAD - 1, y - 1, PAD + before_crop.width, y + before_crop.height + 28], outline=(239, 68, 68), fill=(12, 20, 36))
        sheet.paste(before_crop, (PAD, y))
        d.text((PAD + 8, y + before_crop.height + 5), "BEFORE (v47 Live Android 16): dark-navy 0 0 & 0:00 over deep cobalt (~1.3:1 contrast) + stray cyan slashes", font=f_lbl, fill=(252, 165, 165))
        ax = PAD + before_crop.width + 26
    else:
        ax = PAD
    d.rectangle([ax - 1, y - 1, ax + sim_full.width, y + sim_full.height + 28], outline=CYAN_ELECTRIC, fill=(12, 20, 36))
    sheet.paste(sim_full, (ax, y))
    d.text((ax + 8, y + sim_full.height + 5), "AFTER (v48 Decoded pc9971 Simulation): dark #07142B UZB/POR + frosted pearl 0 0, 0:00 & +3 (~14:1 contrast!)", font=f_lbl, fill=ICE_SILVER)
    y += 148

    # Row 2: 2x Zoomed Close-Up Inspection of v48 AFTER Scoreboard
    d.text((PAD, y), "2. 2× ZOOMED CLOSE-UP INSPECTION (RAZOR 2px #00D4FF TOP HAIRLINE · ZERO CLUTTER · TV BROADCAST LEGIBILITY)", font=f_sec, fill=CYAN_GLOW)
    y += 32
    zoom_w = W - PAD * 2
    zoom_h = int(round(sim_match.height * (zoom_w / float(sim_match.width))))
    zoom_h = min(zoom_h, 230)
    zoom_w = int(round(sim_match.width * (zoom_h / float(sim_match.height))))
    sim_zoom = sim_match.resize((zoom_w, zoom_h), Image.Resampling.LANCZOS)
    zx = (W - zoom_w) // 2
    d.rectangle([zx - 1, y - 1, zx + zoom_w, y + zoom_h], outline=CYAN_ELECTRIC)
    sheet.paste(sim_zoom, (zx, y))
    y += zoom_h + 26

    # Row 3: Raw Decoded Round-Trip Textures (MatchTimePlate_{0,1,2} & MatchScorePlate_{0,1,2})
    d.text((PAD, y), "3. RAW ROUND-TRIP DECODED pc9971 TEXTURES (MatchTimePlate_{0,1,2} & MatchScorePlate_{0,1,2}) + MatchScore LOWER-THIRD CHECK", font=f_sec, fill=CYAN_GLOW)
    y += 34

    def draw_raw_box(x: int, yy_: int, bw: int, bh: int, img: Image.Image, title: str, sub: str) -> None:
        d.rectangle([x - 1, yy_ - 1, x + bw, yy_ + bh + 46], outline=SLATE_BORDER, fill=(10, 20, 38))
        # Checkerboard backing inside box
        ck = Image.new("RGB", (bw, bh), (16, 26, 44))
        cd = ImageDraw.Draw(ck)
        for cy in range(0, bh, 10):
            for cx in range(0, bw, 10):
                if ((cx // 10) + (cy // 10)) % 2 == 0:
                    cd.rectangle([cx, cy, cx + 9, cy + 9], fill=(24, 38, 62))
        iw, ih = img.size
        sc = min((bw - 20) / max(1, iw), (bh - 16) / max(1, ih))
        nw, nh = max(1, int(iw * sc)), max(1, int(ih * sc))
        rs = img.convert("RGBA").resize((nw, nh), Image.Resampling.NEAREST if iw <= 8 else Image.Resampling.LANCZOS)
        ck.paste(rs, ((bw - nw) // 2, (bh - nh) // 2), rs)
        sheet.paste(ck, (x, yy_))
        d.text((x + 8, yy_ + bh + 5), title, font=f_lbl, fill=ICE_SILVER)
        d.text((x + 8, yy_ + bh + 25), sub, font=f_sub, fill=SILVER_SOFT)

    draw_raw_box(PAD, y, 740, 124, p0, "MatchTimePlate_0 (350×50 · BGRA)", f"Dark #07142B team bar + 2px #00D4FF hairline · Yellow CR={metrics['p0_yellow_cr']:.1f}:1")
    draw_raw_box(PAD + 762, y, 320, 124, p1, "MatchTimePlate_1 (100×50 · BGRA)", f"Frosted pearl #E4EFFC->#C9DDF6 · CR={metrics['p1_navy_cr']:.1f}:1")
    draw_raw_box(PAD + 1104, y, 320, 124, p2, "MatchTimePlate_2 (100×50 · BGRA)", f"Cool pearl + 2px cyan tick · CR={metrics['p2_navy_cr']:.1f}:1")
    draw_raw_box(PAD + 1446, y, 266, 124, logo, "MatchTimeLogo (80×80)", "3D Chrome Crest (untouched)")
    y += 186

    # MatchScorePlate_{0,1,2} swatches + Simulated MatchScore Lower-Third Banner
    draw_raw_box(PAD, y, 240, 110, ms0, "MatchScorePlate_0 (4×4)", f"#07142B · Yellow CR={metrics['ms0_yellow_cr']:.1f}:1")
    draw_raw_box(PAD + 258, y, 240, 110, ms1, "MatchScorePlate_1 (4×4)", f"#DCEBFA · #000064 CR={metrics['ms1_navy_cr']:.1f}:1")
    draw_raw_box(PAD + 516, y, 240, 110, ms2, "MatchScorePlate_2 (4×4)", f"#C9DDF6 · #000064 CR={metrics['ms2_navy_cr']:.1f}:1")

    # Simulated Half-Time / Full-Time MatchScore lower-third banner using decoded MatchScorePlate_{0,1,2}
    bx, by, bw_, bh_ = PAD + 782, y, 930, 110
    d.rectangle([bx - 1, by - 1, bx + bw_, by + bh_ + 46], outline=CYAN_ELECTRIC, fill=(10, 20, 38))
    # Top status strip (MatchScorePlate_2) + main row (Plate_0 | Plate_1 | Plate_0)
    d.rectangle([bx + 24, by + 16, bx + bw_ - 24, by + 42], fill=tuple(int(v) for v in ms2_rgb))
    d.rectangle([bx + 24, by + 44, bx + bw_ - 24, by + 96], fill=tuple(int(v) for v in ms0_rgb))
    sc_x0, sc_x1 = bx + bw_ // 2 - 90, bx + bw_ // 2 + 90
    d.rectangle([sc_x0, by + 44, sc_x1, by + 96], fill=tuple(int(v) for v in ms1_rgb))
    d.rectangle([bx + 24, by + 44, bx + bw_ - 24, by + 45], fill=CYAN_ELECTRIC)
    f_ms_s = art10.load_broadcast_font(18, "Bold Condensed")
    f_ms_t = art10.load_broadcast_font(28, "Bold Condensed")
    f_ms_n = art10.load_broadcast_font(34, "Bold Condensed")
    d.text((bx + bw_ // 2, by + 29), "HALF TIME   ·   45:00 + 2", font=f_ms_s, fill=ink_num_live, anchor="mm")
    d.text(((bx + 24 + sc_x0) // 2, by + 70), "UZBEKISTAN", font=f_ms_t, fill=(255, 255, 255), anchor="mm")
    d.text((bx + bw_ // 2, by + 70), "2  -  1", font=f_ms_n, fill=ink_num_live, anchor="mm")
    d.text(((sc_x1 + bx + bw_ - 24) // 2, by + 70), "PORTUGAL", font=f_ms_t, fill=(255, 255, 255), anchor="mm")
    d.text((bx + 8, by + bh_ + 5), "Simulated MatchScore Half-Time / Full-Time Lower-Third (Decoded MatchScorePlate_{0,1,2})", font=f_lbl, fill=ICE_SILVER)
    d.text((bx + 8, by + bh_ + 25), "Dark #07142B team wings + frosted pearl #DCEBFA score box + #C9DDF6 status rail -> 12.6..14.2:1 dark-navy readability", font=f_sub, fill=SILVER_SOFT)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG", optimize=True)
    return metrics


# ---------------------------------------------------------------------------
# Main Build & Strict Verification Driver
# ---------------------------------------------------------------------------

def run_preflight_bit_exact_tests() -> None:
    """Prove ZenPackage UTexture2D & Pak v11 stub builders match shipped binaries bit-for-bit."""
    print("=== [PREFLIGHT] Bit-for-bit serializer self-checks ===")
    # 1. Pak v11 stub bit-for-bit vs pc9270_mobile_and.pak
    if REF_PC9270_PAK.is_file():
        real_pak = REF_PC9270_PAK.read_bytes()
        # Extract pc9270 seed from decrypted index offset 10..18
        dec_idx = aes_ecb_decrypt(real_pak[:112])
        seed_9270 = struct.unpack_from("<Q", dec_idx, 10)[0]
        synth_pak = build_empty_pak_v11(seed=seed_9270)
        assert synth_pak == real_pak, "Pak v11 stub NOT bit-for-bit identical to pc9270_mobile_and.pak!"
        print(f"  [PASS] Pak v11 365B stub: 100% bit-for-bit match against pc9270_mobile_and.pak (seed={seed_9270:#x})")

    # 2. ZenPackage UTexture2D bit-for-bit vs pc9262 ModeMainMenuContractChoiceMainImgSpecialPlayerList.uasset
    if REF_APK.is_file():
        with zipfile.ZipFile(REF_APK, "r") as z:
            u62 = z.read("assets/gateway-release/livedata/pc9262_mobile_and.utoc")
            c62 = z.read("assets/gateway-release/livedata/pc9262_mobile_and.ucas")
        tmp_dir = TEMP_ROOT / "_pc9971_tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tp_u = tmp_dir / "_ref62.utoc"
        tp_c = tmp_dir / "_ref62.ucas"
        tp_u.write_bytes(u62)
        tp_c.write_bytes(c62)
        _, f62 = parse_utoc_from_scratch(tp_u, tp_c, check_sorted=False)
        tp_u.unlink(); tp_c.unlink()
        try:
            tmp_dir.rmdir()
        except OSError:
            pass
        rel_sp = "ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractChoiceMainImgSpecialPlayerList.uasset"
        _, cid_sp, real_sp = f62[rel_sp]
        assert cid_sp == ue_chunk_id_uasset("/Game/Assets/" + rel_sp[:-7]), "CityHash64 ChunkId mismatch vs pc9262!"
        p_pf = real_sp.rfind(b"PF_ETC2_RGBA\x00")
        mip0 = real_sp[p_pf + 13 + 8 + 24 : p_pf + 13 + 8 + 24 + 189392]
        g_off = real_sp.find(bytes.fromhex("fb2b3c4f83091a4fba5ba3af76f4a895"))
        synth_sp = build_zen_texture2d(
            "/Game/Assets/" + rel_sp[:-7],
            "ModeMainMenuContractChoiceMainImgSpecialPlayerList",
            356, 532, [(356, 532, mip0)],
            pixel_format="PF_ETC2_RGBA",
            lighting_guid=real_sp[g_off : g_off + 16],
            clamp_xy=False,
            cooked_hdr_delta=963 - 788,
        )
        assert synth_sp == real_sp, "ZenPackage UTexture2D NOT bit-for-bit identical to pc9262!"
        print(f"  [PASS] ZenPackage UTexture2D: 100% bit-for-bit match against pc9262 SpecialPlayerList ({len(real_sp):,} B)")

    # 2b. ZenPackage numbered-FName UTexture2D bit-for-bit vs real Konami pc9263 extra_20077.uasset!
    ref63_u = OUT_MOD_DIR / "pc9263_mobile_and.utoc"
    ref63_c = OUT_MOD_DIR / "pc9263_mobile_and.ucas"
    assert ref63_u.is_file() and ref63_c.is_file(), "Missing reference pc9263_mobile_and for numbered-FName gate"
    _, f63 = parse_utoc_from_scratch(ref63_u, ref63_c, check_sorted=False)
    rel_63 = "ui/Data/Thumbnail/AvatarPlayer/extra_20077.uasset"
    _, cid_63, real_63 = f63[rel_63]
    assert cid_63 == ue_chunk_id_uasset("/Game/Assets/" + rel_63[:-7])
    v63 = struct.unpack_from("<QQ12I", real_63, 0)
    ser63 = v63[11] + v63[12]
    diff63 = v63[3] - ser63
    pf63 = real_63.rfind(b"PF_ETC2_RGBA\x00")
    msz63 = struct.unpack_from("<I", real_63, pf63 + 13 + 8 + 4 + 4)[0]
    m0_63 = real_63[pf63 + 13 + 8 + 24 : pf63 + 13 + 8 + 24 + msz63]
    lg63 = real_63[ser63 + 57 + 49 : ser63 + 57 + 49 + 16]
    synth_63 = build_zen_texture2d(
        "/Game/Assets/" + rel_63[:-7],
        "extra_20077",
        128, 128, [(128, 128, m0_63)],
        pixel_format="PF_ETC2_RGBA",
        lighting_guid=lg63,
        clamp_xy=False,
        never_stream=False,
        cooked_hdr_delta=diff63,
    )
    assert synth_63 == real_63, "ZenPackage numbered-FName UTexture2D NOT bit-for-bit identical to pc9263 extra_20077!"
    print(f"  [PASS] ZenPackage Numbered-FName: 100% bit-for-bit match against pc9263 extra_20077 ({len(real_63):,} B, num=20078)")

    # 3. Cross-verify all 90 target ChunkIds against cached pc1000_mobile_and.utoc if present
    pc1000_utoc = COMPANION_CACHE / "pc1000_mobile_and.utoc"
    if pc1000_utoc.is_file():
        raw1 = pc1000_utoc.read_bytes()
        h1, n1 = struct.unpack_from("<2I", raw1, 20)
        c1_set = {raw1[h1 + i * 12 : h1 + (i + 1) * 12].hex() for i in range(n1)}
        return c1_set
    return set()


def main() -> None:
    t0 = time.time()
    pc1000_cids = run_preflight_bit_exact_tests()

    # Step 1: Render all 90 UI textures & serialize to UE 4.26 ZenPackage UTexture2D .uassets
    print("\n=== [BUILD 1/2] Generating 90 In-Game UI Textures -> pc9971_mobile_and.{pak,utoc,ucas} ===")
    ui_textures = build_all_ui_textures()
    expected_specs: Dict[str, Tuple[int, int, int, Optional[Tuple[int, int]]]] = {}
    io_assets: List[Tuple[str, bytes, bytes]] = []

    for rel, w, h, nmips, img in ui_textures:
        pkg_path = "/Game/Assets/" + rel[:-7]
        obj_name = rel.split("/")[-1][:-7]
        cid = ue_chunk_id_uasset(pkg_path)
        if pc1000_cids:
            assert cid.hex() in pc1000_cids, f"Target ChunkId {cid.hex()} ({rel}) NOT found in pc1000!"
        mips_bgra = pil_to_bgra_mips(img, num_mips=nmips)
        uasset = build_zen_texture2d(
            pkg_path=pkg_path,
            obj_name=obj_name,
            width=w,
            height=h,
            mips_data=mips_bgra,
            pixel_format="PF_B8G8R8A8",
            clamp_xy=False,
        )
        alpha_req = (156, 156) if rel.endswith("GamePlanCustomPitchGrass.uasset") else None
        expected_specs[rel] = (w, h, nmips, alpha_req)
        io_assets.append((rel, cid, uasset))

    print(f"  Serialized {len(io_assets)} ZenPackage .uassets ({sum(len(x[2]) for x in io_assets) / (1024*1024):.2f} MB uncompressed)")

    # Build encrypted IoStore v2 + 365B Pak v11 stub
    # Official Konami containers pc9263..pc9270 use FIoContainerId::FromName("pakchunk<N>")!
    utoc_bytes, ucas_bytes, cont_id = build_iostore_v2_encrypted(
        container_name="pakchunk9971",
        mount_point="../../../PesMobile/Content/Assets/",
        assets=io_assets,
        block_size=65536,
    )
    pak_bytes = build_empty_pak_v11(seed=0x202612159971A001)

    OUT_MOD_DIR.mkdir(parents=True, exist_ok=True)
    pak_path = OUT_MOD_DIR / "pc9971_mobile_and.pak"
    utoc_path = OUT_MOD_DIR / "pc9971_mobile_and.utoc"
    ucas_path = OUT_MOD_DIR / "pc9971_mobile_and.ucas"
    pak_path.write_bytes(pak_bytes)
    utoc_path.write_bytes(utoc_bytes)
    ucas_path.write_bytes(ucas_bytes)

    print(f"  WROTE {pak_path} ({len(pak_bytes):,} B)")
    print(f"  WROTE {utoc_path} ({len(utoc_bytes):,} B, ContainerId={cont_id:#018x} = pakchunk9971)")
    print(f"  WROTE {ucas_path} ({len(ucas_bytes):,} B = {len(ucas_bytes)/(1024*1024):.2f} MB compressed!)")

    # Step 2: Verify (and only write if missing/changed) all 7 Home Carousel + 4 Match Creative Offline Posters
    print("\n=== [BUILD 2/2] Verifying 7 Home Carousel + 4 Match Creative Posters in hayo_prd_banners/ ===")
    OUT_BANNERS_DIR.mkdir(parents=True, exist_ok=True)
    manifest_rows = []
    verified_banners: List[Tuple[str, Image.Image]] = []
    banners_written = 0

    for spec in CAROUSEL_SPECS:
        dest = OUT_BANNERS_DIR / Path(spec["rel_path"])
        if dest.is_file():
            raw_jpg = dest.read_bytes()
            status_tag = "KEEP"
        else:
            poster = render_carousel_poster(spec)
            buf = io.BytesIO()
            poster.save(buf, format="JPEG", quality=92, optimize=True, progressive=False)
            raw_jpg = buf.getvalue()
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(raw_jpg)
            banners_written += 1
            status_tag = "WROTE"
        assert raw_jpg.startswith(b"\xff\xd8\xff") and raw_jpg.endswith(b"\xff\xd9"), f"Invalid JPEG framing: {dest}"
        dec_img = Image.open(io.BytesIO(raw_jpg))
        dec_img.load()
        assert dec_img.size == (1536, 420) and dec_img.mode == "RGB", f"Unexpected banner decode: {dec_img.size} {dec_img.mode}"
        sha = hashlib.sha256(raw_jpg).hexdigest()
        row = {
            "slot": spec["slot"],
            "kind": spec["kind"],
            "banner_file_name": "/" + spec["rel_path"],
            "relative_disk_path": spec["rel_path"],
            "http_url": "http://127.0.0.1:8085/prd/" + spec["rel_path"],
            "width": 1536,
            "height": 420,
            "format": "JPEG",
            "bytes": len(raw_jpg),
            "sha256": sha,
            "text_color_a": {"color_r": 56, "color_g": 189, "color_b": 248},
            "text_color_b": {"color_r": 238, "color_g": 245, "color_b": 255},
        }
        if "suggested_title" in spec:
            row["suggested_title"] = spec["suggested_title"]
            row["suggested_desc"] = spec["suggested_desc"]
        manifest_rows.append(row)
        verified_banners.append((f"{spec['slot']}: {spec['label']} ({len(raw_jpg)//1024} KB)", dec_img.copy()))
        print(f"  [{status_tag}] {spec['slot']:13s} {len(raw_jpg):7,d} B  1536x420 JPEG  /{spec['rel_path']}")

    manifest_path = OUT_BANNERS_DIR / "manifest.json"
    manifest_text = json.dumps({
        "image_data_url": "http://127.0.0.1:8085/prd",
        "online_ad_url": "http://127.0.0.1:8085/prd",
        "text_color_a_cyan": {"color_r": 56, "color_g": 189, "color_b": 248},
        "text_color_b_ice": {"color_r": 238, "color_g": 245, "color_b": 255},
        "banners": manifest_rows,
    }, indent=2)
    if not manifest_path.is_file() or banners_written > 0:
        manifest_path.write_text(manifest_text, encoding="utf-8")
    else:
        print(f"  [KEEP] hayo_prd_banners/ 100% untouched on disk ({len(manifest_rows)}/11 JPEGs + manifest.json verified)")

    # Step 3: STRICT FROM-SCRATCH ROUND-TRIP VERIFICATION
    print("\n=== [VERIFY] Strict From-Scratch Round-Trip Verification ===")
    # 3a. Verify 365B Pak v11 stub
    pak_rd = pak_path.read_bytes()
    assert len(pak_rd) == 365 and pak_rd[161:165] == struct.pack("<I", 0x5A6F12E1)
    p_idx = aes_ecb_decrypt(pak_rd[0:112])
    p_phi = aes_ecb_decrypt(pak_rd[112:128])
    p_fdi = aes_ecb_decrypt(pak_rd[128:144])
    assert hashlib.sha1(p_idx).digest() == pak_rd[185:205], "Pak index SHA-1 failed!"
    assert hashlib.sha1(p_phi).digest() == p_idx[38:58], "Pak PathHashIndex SHA-1 failed!"
    assert hashlib.sha1(p_fdi).digest() == p_idx[78:98], "Pak FullDirectoryIndex SHA-1 failed!"
    print("  [PASS] pc9971_mobile_and.pak: 365B encrypted Pak v11 stub decrypted & all 3 SHA-1 verified")

    # 3b. Verify IoStore v2 .utoc + .ucas from scratch (including canonical FName & ContainerId check)
    toc_info, decoded_files = parse_utoc_from_scratch(utoc_path, ucas_path)
    assert toc_info["cont_id"] == cityhash64("pakchunk9971".encode("utf-16le")), "ContainerId mismatch!"
    assert toc_info["file_count"] == len(expected_specs), f"File count mismatch: {toc_info['file_count']} vs {len(expected_specs)}"
    decoded_tex_map: Dict[str, Tuple[Image.Image, dict]] = {}
    numbered_verified = 0
    for rel, (exp_w, exp_h, exp_mips, alpha_req) in expected_specs.items():
        assert rel in decoded_files, f"Missing file on round-trip: {rel}"
        ci, cid_rd, raw_uasset = decoded_files[rel]
        assert cid_rd.hex() not in FORBIDDEN_CIDS, f"FORBIDDEN CID PRESENT: {cid_rd.hex()}"
        img_rd, meta_rd = decode_zen_bgra_uasset(raw_uasset)
        exp_pkg = "/Game/Assets/" + rel[:-7]
        exp_obj = exp_pkg.rsplit("/", 1)[-1]
        _, exp_pkg_num = split_ue_fname(exp_pkg)
        _, exp_obj_num = split_ue_fname(exp_obj)
        assert meta_rd["pkg"] == exp_pkg and meta_rd["pkg_num"] == exp_pkg_num, f"Pkg FName mismatch: {meta_rd}"
        assert meta_rd["obj"] == exp_obj and meta_rd["obj_num"] == exp_obj_num, f"Obj FName mismatch: {meta_rd}"
        if exp_obj_num > 0:
            numbered_verified += 1
        assert (meta_rd["w"], meta_rd["h"]) == (exp_w, exp_h), f"{rel} dims mismatch: {meta_rd}"
        assert meta_rd["num_mips"] == exp_mips, f"{rel} mips mismatch: {meta_rd['num_mips']} vs {exp_mips}"
        if alpha_req is not None:
            assert (meta_rd["alpha_min"], meta_rd["alpha_max"]) == alpha_req, f"{rel} alpha mismatch: {meta_rd}"
        decoded_tex_map[rel] = (img_rd, meta_rd)

    assert numbered_verified == 14, f"Expected 14 numbered FName scoreboard textures, got {numbered_verified}"

    # 3c. Verify LEFT-HALF Game Plan pitch mirror invariants on all 4 pitch-line textures
    for pitch_rel in [
        "ui/Data/Widget/General/Modals/GameplanCustom/Tex720/GamePlanCustomPitchFrame.uasset",
        "ui/Data/Widget/General/Modals/GameplanCustom/Tex720/GamePlanCustomPitchFrame_Offense.uasset",
        "ui/Data/Widget/General/Modals/GameplanCustom/Tex720/GamePlanCustomPitchFrame_Defense.uasset",
        "ui/Data/Widget/General/Modals/GameplanCustom/Tex720/GamePlanCustomPitch.uasset",
    ]:
        pimg, _ = decoded_tex_map[pitch_rel]
        pa = np.array(pimg.getchannel("A"))
        ph, pw = pa.shape
        # Left touchline near x=2..3 must cover >95% of height
        left_cov = (pa[:, 1:6].max(axis=1) > 128).mean()
        assert left_cov > 0.95, f"{pitch_rel} missing continuous left touchline ({left_cov:.3f})"
        # Right mirror seam (x=pw-1) must NOT be a vertical center bar (<12% opaque height)
        right_cov = (pa[:, pw - 1] > 128).mean()
        assert 0.01 < right_cov < 0.12, f"{pitch_rel} right seam has vertical center bar or is empty ({right_cov:.3f})"
        # Pure transparent interior background (median alpha == 0, >78% pixels transparent)
        bg_trans = (pa < 8).mean()
        assert bg_trans > 0.78, f"{pitch_rel} background not transparent ({bg_trans:.3f})"

    # 3d. Verify v48 Scoreboard high-contrast invariants (dark team plates + frosted pearl numeral pills + 2px #00D4FF hairline)
    for sb_rel in [
        "ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchTime/Tex720/MatchTimePlate_0.uasset",
        "ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchTime/Tex720/MatchTimePlate_1.uasset",
        "ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchTime/Tex720/MatchTimePlate_2.uasset",
    ]:
        sb_arr = np.array(decoded_tex_map[sb_rel][0].convert("RGB"))
        # Top 2px hairline must be electric-cyan (#00D4FF) across the width
        top2 = sb_arr[0:2, 6:-6, :].mean(axis=(0, 1))
        assert top2[0] < 15 and top2[1] > 200 and top2[2] > 245, f"{sb_rel} top 2px hairline not #00D4FF: {top2}"
        body = sb_arr[10:42, 10:-10, :].mean(axis=(0, 1))
        if sb_rel.endswith("MatchTimePlate_0.uasset"):
            cr_y = _wcag_contrast_ratio((255, 255, 0), body)
            assert cr_y >= 14.0, f"{sb_rel} team plate not dark enough for yellow text (CR={cr_y:.2f})"
        else:
            cr_n = _wcag_contrast_ratio((0, 0, 100), body)
            assert cr_n >= 12.0, f"{sb_rel} numeral pill contrast too low for #000064 ink (CR={cr_n:.2f})"
    for ms_rel, expect_dark in [
        ("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchScore/Tex720/MatchScorePlate_0.uasset", True),
        ("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchScore/Tex720/MatchScorePlate_1.uasset", False),
        ("ui/Data/Widget/TVGraphics/SwitchAssets_Original/MatchScore/Tex720/MatchScorePlate_2.uasset", False),
    ]:
        ms_rgb = np.array(decoded_tex_map[ms_rel][0].convert("RGB"))[1, 1]
        if expect_dark:
            assert _wcag_contrast_ratio((255, 255, 0), ms_rgb) >= 14.0, f"{ms_rel} not dark navy: {ms_rgb}"
        else:
            assert _wcag_contrast_ratio((0, 0, 100), ms_rgb) >= 12.0, f"{ms_rel} numeral plate contrast < 12:1: {ms_rgb}"

    print("  [PASS] Scoreboard v48 6/6 plates: MatchTimePlate_0/#07142B dark team bar + MatchTimePlate_{1,2}/MatchScorePlate_{1,2} frosted pearl (>12:1 vs #000064) + 2px #00D4FF hairline verified!")
    print("  [PASS] Game Plan 4/4 pitch-line textures: LEFT-HALF mirror geometry verified (continuous left touchline, zero center bar, transparent bg)!")
    print(f"  [PASS] pc9971_mobile_and.utoc/.ucas: {toc_info['n']} chunks ({toc_info['file_count']} UI textures + 1 ContainerHeader), "
          f"{toc_info['nb']} Zlib+AES blocks, flags={toc_info['flags']:#x}, ContainerId={toc_info['cont_id']:#018x}, "
          f"100% SHA-1 FIoChunkHash + canonical FNames ({numbered_verified} numbered) + BGRA dims/mips verified!")
    print("  [PASS] Safety guard: 0 UiPlateChoiceR24Light, 0 global.* touched!")

    # Step 4: Render decoded contact sheets (full sheet + v48 scoreboard contrast preview)
    print(f"\n=== [PREVIEW] Rendering decoded round-trip contact sheet -> {PREVIEW_PATH} ===")
    render_preview_contact_sheet(decoded_tex_map, verified_banners, PREVIEW_PATH)
    print(f"  [OK] Preview saved: {PREVIEW_PATH} ({PREVIEW_PATH.stat().st_size:,} B)")
    sb_metrics = render_scoreboard_v48_preview(decoded_tex_map, SCOREBOARD_PREVIEW_PATH)
    print(f"  [OK] Scoreboard v48 preview saved: {SCOREBOARD_PREVIEW_PATH} ({SCOREBOARD_PREVIEW_PATH.stat().st_size:,} B) | "
          f"CR: Plate_0(Yellow)={sb_metrics['p0_yellow_cr']:.1f}:1, Plate_1(#000064)={sb_metrics['p1_navy_cr']:.1f}:1, "
          f"Plate_2(#000064)={sb_metrics['p2_navy_cr']:.1f}:1, MatchScore_1(#000064)={sb_metrics['ms1_navy_cr']:.1f}:1")

    # Print exact CMD_LOGIN LiveData dt880 + livedata_list registration metadata for @v45-packer
    pak_sha = hashlib.sha256(pak_bytes).hexdigest()
    ucas_sha = hashlib.sha256(ucas_bytes).hexdigest()
    utoc_sha = hashlib.sha256(utoc_bytes).hexdigest()
    print("\n=== [LIVEDATA MANIFEST FOR @v45-packer] ===")
    dt880_entry = {
        "name": "pc9971",
        "hash": pak_sha,
        "hashFileSize": len(pak_bytes),
        "ucas": ucas_sha,
        "ucasFileSize": len(ucas_bytes),
        "utoc": utoc_sha,
        "utocFileSize": len(utoc_bytes),
    }
    print("dt880 entry:", json.dumps(dt880_entry, indent=2))
    print(f"Elapsed: {time.time() - t0:.2f}s  |  ALL CHECKS PASSED (EXIT 0)")


if __name__ == "__main__":
    main()
