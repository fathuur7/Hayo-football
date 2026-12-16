"""Lossless UE 4.27 IoStore v2 3D Face & Portrait Injector for Manchester United 2007/08 Legends.

Adds 4 complete custom FaceLegacy 3D head bundles + transparent 512x512 RGBA card portraits
on top of modified_assets/pc3700_mobile_and.{utoc,ucas} (preserving all 4,955 existing entries,
including fixed 56322 CR7 MU '08 and 56323 CR7 RM '12):

  - 56324: Patrice Evra      (8 assets: SK/MI_HQ/MI_MQ/T_Face_{D,N,SRO} + 56324_/56324f portraits)
  - 56325: Nemanja Vidic     (8 assets: SK/MI_HQ/MI_MQ/T_Face_{D,N,SRO} + 56325_/56325f portraits)
  - 56326: Wes Brown         (8 assets: SK/MI_HQ/MI_MQ/T_Face_{D,N,SRO} + 56326_/56326f portraits)
  - 56327: Michael Carrick   (11 assets: SK/MI_Face_{HQ,MQ}/MI_Hair_{HQ,MQ}/T_Face_{D,N,SRO}/T_Hair_D + 56327_/56327f)

Total new packages: 35 (4,955 -> 4,990 TOC entries; 4,954 -> 4,989 mounted .uasset packages + ContainerHeader).

All UE 4.27 IoStore v2 & Zen invariants verified bit-exact against pc3700_mobile_and:
  - FPackageId: CityHash64(package_name.lower().encode("utf-16le")) [4,954/4,954 verified]
  - GlobalImportIndex (PackageImport): (2 << 62) | (CityHash64(f"{pkg}/{obj}".lower().encode("utf-16le")) & ((1<<62)-1))
  - NameMapHashes: 0x00000000c1640000 + CityHash64(name.lower().encode("ascii"|"utf-16le"))
  - FIoContainerHeader (toc[4403], type=10): sorted uint64 PackageIds + 16B FFilePackageStoreEntry + ImportedPackages
  - FIoStoreTocEntryMeta: 20B BLAKE3-160(uncompressed) + 12B zero + 1B flags
  - Portraits: PesMobile/Content/Assets/ui/Data/Thumbnail/Player/<id>{_,f}.uasset (PF_B8G8R8A8 512x512, 1,049,715 B)
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import struct
import sys
import time
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
from PIL import Image

from paths_config import ARTIFACTS_DIR, GATEWAY_TOOLS_DIR, MODIFIED_ASSETS, PIPELINE_DIR, TEMP_ROOT, WORK_DIR

REPO_ROOT = WORK_DIR
TOOLS_DIR = GATEWAY_TOOLS_DIR
for _sp in (str(PIPELINE_DIR), str(TOOLS_DIR), str(REPO_ROOT)):
    if _sp not in sys.path:
        sys.path.insert(0, _sp)

import patch_pc3700_faces as pc3700
import face_editor_backend as feb

DEFAULT_UTOC = MODIFIED_ASSETS / "pc3700_mobile_and.utoc"
DEFAULT_UCAS = MODIFIED_ASSETS / "pc3700_mobile_and.ucas"
DEFAULT_SCRATCH_ROOT = ARTIFACTS_DIR / "mu08_faces"

REALFACE_DIR = "PesMobile/Content/Assets/character/RealFace"
THUMBNAIL_DIR = "PesMobile/Content/Assets/ui/Data/Thumbnail/Player"

NONE_INDEX = 0xFFFFFFFF
MASK62 = (1 << 62) - 1
MASK64 = 0xFFFFFFFFFFFFFFFF
UCAS_BLOCK_ALIGN = 16
CHUNK_TYPE_EXPORT_BUNDLE_DATA = 2
CHUNK_TYPE_CONTAINER_HEADER = 10


# ---------------------------------------------------------------------------
# Pure-Python CityHash64 (Google CityHash 1.0.3 / UE 4.27 FPackageId)
# Verified 4,954/4,954 bit-exact against pc3700_mobile_and.utoc
# ---------------------------------------------------------------------------

_K0 = 0xC3A5C85C97CB3127
_K1 = 0xB492B66FBE98F273
_K2 = 0x9AE16A3B2F90404F


def _u64(x: int) -> int:
    return x & MASK64


def _rot(val: int, shift: int) -> int:
    return val if shift == 0 else ((val >> shift) | (val << (64 - shift))) & MASK64


def _shift_mix(val: int) -> int:
    return (val ^ (val >> 47)) & MASK64


def _bswap64(val: int) -> int:
    return int.from_bytes(val.to_bytes(8, "little"), "big")


def _hash_len_16(u: int, v: int, mul: int) -> int:
    a = _u64((u ^ v) * mul)
    a ^= a >> 47
    b = _u64((v ^ a) * mul)
    b ^= b >> 47
    return _u64(b * mul)


def _hash_128_to_64(u: int, v: int) -> int:
    return _hash_len_16(u, v, 0x9DDFEA08EB382D69)


def _fetch64(b: bytes, off: int) -> int:
    return struct.unpack_from("<Q", b, off)[0]


def _fetch32(b: bytes, off: int) -> int:
    return struct.unpack_from("<I", b, off)[0]


def _weak_hash_len_32(s: bytes, off: int, a: int, b: int) -> Tuple[int, int]:
    w = _fetch64(s, off)
    x = _fetch64(s, off + 8)
    y = _fetch64(s, off + 16)
    z = _fetch64(s, off + 24)
    a = _u64(a + w)
    b = _rot(_u64(b + a + z), 21)
    c = a
    a = _u64(a + x)
    a = _u64(a + y)
    b = _u64(b + _rot(a, 44))
    return (_u64(a + z), _u64(b + c))


def cityhash64(s: bytes) -> int:
    ln = len(s)
    if ln <= 16:
        if ln >= 8:
            mul = _u64(_K2 + ln * 2)
            a = _u64(_fetch64(s, 0) + _K2)
            b = _fetch64(s, ln - 8)
            c = _u64(_rot(b, 37) * mul + a)
            d = _u64((_rot(a, 25) + b) * mul)
            return _hash_len_16(c, d, mul)
        if ln >= 4:
            mul = _u64(_K2 + ln * 2)
            a = _fetch32(s, 0)
            return _hash_len_16(_u64(ln + (a << 3)), _fetch32(s, ln - 4), mul)
        if ln > 0:
            a, b, c = s[0], s[ln >> 1], s[ln - 1]
            y = (a + (b << 8)) & 0xFFFFFFFF
            z = (ln + (c << 2)) & 0xFFFFFFFF
            return _u64(_shift_mix(_u64(y * _K2) ^ _u64(z * _K0)) * _K2)
        return _K2
    if ln <= 32:
        mul = _u64(_K2 + ln * 2)
        a = _u64(_fetch64(s, 0) * _K1)
        b = _fetch64(s, 8)
        c = _u64(_fetch64(s, ln - 8) * mul)
        d = _u64(_fetch64(s, ln - 16) * _K2)
        return _hash_len_16(
            _u64(_rot(_u64(a + b), 43) + _rot(c, 30) + d),
            _u64(a + _rot(_u64(b + _K2), 18) + c),
            mul,
        )
    if ln <= 64:
        mul = _u64(_K2 + ln * 2)
        a = _u64(_fetch64(s, 0) * _K2)
        b = _fetch64(s, 8)
        c = _fetch64(s, ln - 24)
        d = _fetch64(s, ln - 32)
        e = _u64(_fetch64(s, 16) * _K2)
        f = _u64(_fetch64(s, 24) * 9)
        g = _fetch64(s, ln - 8)
        h = _u64(_fetch64(s, ln - 16) * mul)
        u = _u64(_rot(_u64(a + g), 43) + (_rot(b, 30) + c) * 9)
        v = _u64(((a + g) ^ d) + f + 1)
        w = _u64(_bswap64(_u64((u + v) * mul)) + h)
        x = _u64(_rot(_u64(e + f), 42) + c)
        y = _u64((_bswap64(_u64((v + w) * mul)) + g) * mul)
        z = _u64(e + f + c)
        a = _u64(_bswap64(_u64((x + z) * mul + y)) + b)
        b = _u64(_shift_mix(_u64((z + a) * mul + d + h)) * mul)
        return _u64(b + x)

    x = _fetch64(s, ln - 40)
    y = _u64(_fetch64(s, ln - 16) + _fetch64(s, ln - 56))
    z = _hash_128_to_64(_u64(_fetch64(s, ln - 48) + ln), _fetch64(s, ln - 24))
    v = _weak_hash_len_32(s, ln - 64, ln, z)
    w = _weak_hash_len_32(s, ln - 32, _u64(y + _K1), x)
    x = _u64(x * _K1 + _fetch64(s, 0))
    pos = 0
    rem = (ln - 1) & ~63
    while rem > 0:
        x = _u64(_rot(_u64(x + y + v[0] + _fetch64(s, pos + 8)), 37) * _K1)
        y = _u64(_rot(_u64(y + v[1] + _fetch64(s, pos + 48)), 42) * _K1)
        x ^= w[1]
        y = _u64(y + v[0] + _fetch64(s, pos + 40))
        z = _u64(_rot(_u64(z + w[0]), 33) * _K1)
        v = _weak_hash_len_32(s, pos, _u64(v[1] * _K1), _u64(x + w[0]))
        w = _weak_hash_len_32(s, pos + 32, _u64(z + w[1]), _u64(y + _fetch64(s, pos + 16)))
        z, x = x, z
        pos += 64
        rem -= 64
    return _hash_128_to_64(
        _u64(_hash_128_to_64(v[0], w[0]) + _u64(_shift_mix(y) * _K1) + z),
        _u64(_hash_128_to_64(v[1], w[1]) + x),
    )


def ue_package_id(ue_pkg_name: str) -> int:
    return cityhash64(ue_pkg_name.lower().encode("utf-16le"))


def ue_export_import_hash(ue_pkg_name: str, obj_name: str) -> int:
    return (2 << 62) | (cityhash64(f"{ue_pkg_name}/{obj_name}".lower().encode("utf-16le")) & MASK62)


def make_package_chunk_id(pkg_id: int, chunk_type: int = CHUNK_TYPE_EXPORT_BUNDLE_DATA) -> bytes:
    return struct.pack("<QHBB", pkg_id, 0, 0, chunk_type)


# ---------------------------------------------------------------------------
# UE 4.27 Zen .uasset Cloner & Metadata Inspector
# ---------------------------------------------------------------------------

def inspect_zen_store_info(uasset_bytes: bytes) -> Tuple[str, int, int, int, List[int]]:
    """Return (ue_pkg_name, pkg_id, export_count, export_bundle_count, imported_pkg_ids)."""
    f = struct.unpack_from("<QQIIiiiiiiiiii", uasset_bytes, 0)
    name_mn = f[0]
    nm_off, nm_sz = f[4], f[5]
    exp_off, eb_off, gd_off, gd_sz = f[9], f[10], f[11], f[12]

    names: List[str] = []
    pos = nm_off
    while pos < nm_off + nm_sz:
        hdr = struct.unpack_from(">H", uasset_bytes, pos)[0]
        pos += 2
        ln = hdr & 0x7FFF
        if hdr & 0x8000:
            names.append(uasset_bytes[pos : pos + ln * 2].decode("utf-16le"))
            pos += ln * 2
        else:
            names.append(uasset_bytes[pos : pos + ln].decode("utf-8"))
            pos += ln

    pkg_name = names[name_mn & 0xFFFFFFFF]
    pkg_id = ue_package_id(pkg_name)
    exp_cnt = (eb_off - exp_off) // 72
    eb_cnt = 1  # Verified 1 across all custom FaceLegacy / Texture2D / Portrait packages

    gpos = gd_off
    g_cnt = struct.unpack_from("<I", uasset_bytes, gpos)[0]
    gpos += 4
    imp_pids: List[int] = []
    for _ in range(g_cnt):
        gpid, arc_cnt = struct.unpack_from("<QI", uasset_bytes, gpos)
        gpos += 12 + arc_cnt * 8
        imp_pids.append(gpid)
    assert gpos == gd_off + gd_sz, f"GraphData length mismatch: {gpos - gd_off} != {gd_sz}"
    return pkg_name, pkg_id, exp_cnt, eb_cnt, imp_pids


def clone_zen_package(src_bytes: bytes, old_id: str, new_id: str) -> bytes:
    """Bit-exact UE 4.27 Zen .uasset cloner (replaces old_id -> new_id in NameMap, NameHashes,
    ImportMap, ExportMap GlobalImportIndex, and GraphData while preserving CookedHeaderSize/CSO)."""
    f = struct.unpack_from("<QQIIiiiiiiiiii", src_bytes, 0)
    (name_mn, src_mn, pkg_flags, cooked_hdr_sz,
     nm_off, nm_sz, nh_off, nh_sz,
     imp_off, exp_off, eb_off, gd_off, gd_sz, pad) = f
    assert nm_off == 64

    names: List[Tuple[str, bool]] = []
    pos = nm_off
    while pos < nm_off + nm_sz:
        hdr = struct.unpack_from(">H", src_bytes, pos)[0]
        pos += 2
        ln = hdr & 0x7FFF
        is_wide = bool(hdr & 0x8000)
        if is_wide:
            s = src_bytes[pos : pos + ln * 2].decode("utf-16le")
            pos += ln * 2
        else:
            s = src_bytes[pos : pos + ln].decode("utf-8")
            pos += ln
        names.append((s, is_wide))

    old_pkg_name = names[name_mn & 0xFFFFFFFF][0]
    new_pkg_name = old_pkg_name.replace(old_id, new_id)

    old_pid_to_new: Dict[int, int] = {}
    old_gimp_to_new: Dict[int, int] = {}
    new_names: List[Tuple[str, bool]] = []
    for s, w in names:
        ns = s.replace(old_id, new_id)
        new_names.append((ns, w))
        if s.startswith("/Game/") and old_id in s:
            old_pid_to_new[ue_package_id(s)] = ue_package_id(ns)
            old_base = s.rsplit("/", 1)[-1]
            new_base = ns.rsplit("/", 1)[-1]
            old_gimp_to_new[ue_export_import_hash(s, old_base)] = ue_export_import_hash(ns, new_base)

    exp_cnt = (eb_off - exp_off) // 72
    for i in range(exp_cnt):
        eoff = exp_off + i * 72
        _, _, obj_name, _, _, _, _, gimp, _, _ = struct.unpack_from("<QQQQQQQQII", src_bytes, eoff)
        if gimp != 0xFFFFFFFFFFFFFFFF:
            oname = names[obj_name & 0xFFFFFFFF][0]
            noname = oname.replace(old_id, new_id)
            assert gimp == ue_export_import_hash(old_pkg_name, oname), f"Unexpected gimp for {old_pkg_name}/{oname}"
            old_gimp_to_new[gimp] = ue_export_import_hash(new_pkg_name, noname)

    nm_buf = bytearray()
    for ns, w in new_names:
        if w:
            nm_buf += struct.pack(">H", 0x8000 | len(ns)) + ns.encode("utf-16le")
        else:
            enc = ns.encode("utf-8")
            nm_buf += struct.pack(">H", len(enc)) + enc

    new_nm_sz = len(nm_buf)
    pad_to_nh = (8 - ((nm_off + new_nm_sz) % 8)) % 8
    new_nh_off = nm_off + new_nm_sz + pad_to_nh

    hash_ver = struct.unpack_from("<Q", src_bytes, nh_off)[0]
    nh_buf = bytearray(struct.pack("<Q", hash_ver))
    for ns, w in new_names:
        nh_buf += struct.pack("<Q", cityhash64(ns.lower().encode("utf-16le" if w else "ascii")))
    assert len(nh_buf) == nh_sz

    imp_cnt = (exp_off - imp_off) // 8
    imp_buf = bytearray()
    for i in range(imp_cnt):
        imp = struct.unpack_from("<Q", src_bytes, imp_off + i * 8)[0]
        imp_buf += struct.pack("<Q", old_gimp_to_new.get(imp, imp))

    # NOTE: CookedHeaderSize and ExportMap.CookedSerialOffset stay CONSTANT (verified on 37576 vs 9901397)!
    old_data_start = gd_off + gd_sz
    new_imp_off = new_nh_off + len(nh_buf)
    new_exp_off = new_imp_off + len(imp_buf)
    new_eb_off = new_exp_off + (eb_off - exp_off)
    new_gd_off = new_eb_off + (gd_off - eb_off)

    exp_buf = bytearray()
    for i in range(exp_cnt):
        eoff = exp_off + i * 72
        cso, css, obj_name, outer_idx, cls_idx, sup_idx, tmpl_idx, gimp, obj_flags, flt_flags = struct.unpack_from(
            "<QQQQQQQQII", src_bytes, eoff
        )
        exp_buf += struct.pack(
            "<QQQQQQQQII",
            cso, css, obj_name, outer_idx, cls_idx, sup_idx, tmpl_idx,
            old_gimp_to_new.get(gimp, gimp), obj_flags, flt_flags,
        )

    eb_buf = src_bytes[eb_off:gd_off]

    gpos = gd_off
    g_cnt = struct.unpack_from("<I", src_bytes, gpos)[0]
    gpos += 4
    gd_buf = bytearray(struct.pack("<I", g_cnt))
    for _ in range(g_cnt):
        gpid, arc_cnt = struct.unpack_from("<QI", src_bytes, gpos)
        gpos += 12
        arcs = src_bytes[gpos : gpos + arc_cnt * 8]
        gpos += arc_cnt * 8
        gd_buf += struct.pack("<QI", old_pid_to_new.get(gpid, gpid), arc_cnt) + arcs
    assert len(gd_buf) == gd_sz

    hdr = struct.pack(
        "<QQIIiiiiiiiiii",
        name_mn, src_mn, pkg_flags, cooked_hdr_sz,
        nm_off, new_nm_sz, new_nh_off, nh_sz,
        new_imp_off, new_exp_off, new_eb_off, new_gd_off, gd_sz, pad,
    )
    return (
        bytes(hdr)
        + bytes(nm_buf)
        + (b"\x00" * pad_to_nh)
        + bytes(nh_buf)
        + bytes(imp_buf)
        + bytes(exp_buf)
        + eb_buf
        + bytes(gd_buf)
        + src_bytes[old_data_start:]
    )


# ---------------------------------------------------------------------------
# 3D SkeletalMesh Sculpting + Seam-Welded TangentZ Normal Recomputation
# ---------------------------------------------------------------------------

def _recompute_seam_welded_normals(pts: np.ndarray, idx: np.ndarray, face_icount: int) -> np.ndarray:
    tris = idx[:face_icount].reshape(-1, 3)
    stris = tris[(tris[:, 0] < 2376) & (tris[:, 1] < 2376) & (tris[:, 2] < 2376)]
    v0, v1, v2 = pts[stris[:, 0]], pts[stris[:, 1]], pts[stris[:, 2]]
    fn = np.cross(v2 - v0, v1 - v0)  # UE4 CW outward normal
    acc = np.zeros((2376, 3), dtype=np.float64)
    np.add.at(acc, stris[:, 0], fn)
    np.add.at(acc, stris[:, 1], fn)
    np.add.at(acc, stris[:, 2], fn)

    buckets: Dict[Tuple[int, int, int], List[int]] = {}
    for vi in range(2376):
        key = (int(round(pts[vi, 0] * 100)), int(round(pts[vi, 1] * 100)), int(round(pts[vi, 2] * 100)))
        buckets.setdefault(key, []).append(vi)
    for vis in buckets.values():
        if len(vis) > 1:
            acc[vis] = acc[vis].sum(axis=0)
    lens = np.linalg.norm(acc, axis=1, keepdims=True)
    return np.where(lens > 1e-8, acc / np.maximum(lens, 1e-8), np.array([0.0, 1.0, 0.0])).astype(np.float32)


def sculpt_positions(pts_in: np.ndarray, profile: str) -> np.ndarray:
    """Apply smooth anatomical 3D sculpts to Sec[1..2] (neck seam Z < 151cm frozen!) and Carrick Sec[6] hair."""
    pts = pts_in.copy().astype(np.float32)
    x, y, z = pts[:, 0].copy(), pts[:, 1].copy(), pts[:, 2].copy()
    neck_safe = np.clip((z - 151.0) / 5.0, 0.0, 1.0)
    is_skin = np.zeros(len(pts), dtype=np.float32)
    is_skin[:2376] = 1.0
    m = is_skin * neck_safe

    def gauss(cx, cy, cz, sx, sy, sz):
        return np.exp(-(((x - cx) / sx) ** 2 + ((y - cy) / sy) ** 2 + ((z - cz) / sz) ** 2))

    def gauss_sym(ax, cy, cz, sx, sy, sz):
        return np.exp(-(((np.abs(x) - ax) / sx) ** 2 + ((y - cy) / sy) ** 2 + ((z - cz) / sz) ** 2))

    if profile == "evra":
        jaw = gauss_sym(5.5, 11.0, 159.5, 3.2, 5.0, 4.0) * m
        pts[:, 0] -= np.sign(x) * jaw * 0.35
        cheek = gauss_sym(5.8, 13.5, 166.8, 2.5, 3.5, 2.8) * m
        pts[:, 0] += np.sign(x) * cheek * 0.28
        pts[:, 1] += cheek * 0.25
        nose = gauss(0.0, 18.0, 166.6, 2.2, 2.5, 1.8) * m
        pts[:, 0] += np.sign(x) * nose * 0.24
        pts[:, 1] -= nose * 0.18
        chin = gauss(0.0, 14.5, 157.5, 3.0, 3.0, 2.2) * m
        pts[:, 2] += chin * 0.25

    elif profile == "vidic":
        jaw_corner = gauss_sym(6.2, 9.8, 160.2, 2.6, 3.8, 3.2) * m
        pts[:, 0] += np.sign(x) * jaw_corner * 0.45
        pts[:, 1] += jaw_corner * 0.18
        chin = gauss(0.0, 14.5, 157.2, 3.2, 3.2, 2.4) * m
        pts[:, 1] += chin * 0.35
        pts[:, 2] -= chin * 0.18
        brow = gauss_sym(3.2, 15.2, 172.0, 3.2, 2.4, 1.5) * m
        pts[:, 1] += brow * 0.44
        cheek = gauss_sym(6.0, 13.0, 166.8, 2.4, 3.2, 2.5) * m
        pts[:, 0] += np.sign(x) * cheek * 0.26
        nose_bridge = gauss(0.0, 17.5, 168.5, 1.4, 2.2, 2.0) * m
        pts[:, 1] += nose_bridge * 0.28

    elif profile == "wes_brown":
        jaw = gauss_sym(5.8, 11.0, 160.0, 3.0, 4.5, 3.8) * m
        pts[:, 0] += np.sign(x) * jaw * 0.26
        fh = gauss(0.0, 13.5, 175.5, 5.5, 3.5, 2.8) * m
        pts[:, 1] += fh * 0.22
        nose = gauss(0.0, 18.0, 166.8, 2.0, 2.4, 1.6) * m
        pts[:, 0] += np.sign(x) * nose * 0.16
        chin = gauss(0.0, 14.5, 157.5, 3.2, 3.0, 2.4) * m
        pts[:, 1] += chin * 0.15

    elif profile == "carrick":
        face_narrow = (
            np.clip((z - 154.0) / 6.0, 0.0, 1.0)
            * np.clip((177.0 - z) / 5.0, 0.0, 1.0)
            * np.clip((y - 6.0) / 6.0, 0.0, 1.0)
            * m
        )
        pts[:, 0] *= (1.0 - 0.045 * face_narrow)
        chin = gauss(0.0, 14.2, 156.5, 2.8, 3.2, 2.8) * m
        pts[:, 2] -= chin * 0.35
        nose_narrow = gauss(0.0, 17.5, 167.2, 1.8, 2.5, 2.4) * m
        pts[:, 0] *= (1.0 - 0.08 * nose_narrow)
        pts[:, 1] += nose_narrow * 0.25

        # Smooth spherical-radial shrink on Sec[6] hair toward skull ellipsoid -> neat short Carrick crop
        if len(pts) > 2573:
            hpts = pts[2573:].copy()
            ctr = np.array([0.0, 5.4, 171.8], dtype=np.float32)
            rad_e = np.array([7.6, 9.6, 9.3], dtype=np.float32)
            dist = np.linalg.norm((hpts - ctr) / rad_e, axis=1, keepdims=True)
            over = np.maximum(0.0, dist - 1.02)
            scale_r = np.where(dist > 1.02, (1.02 + over * 0.44) / np.maximum(dist, 1e-6), 1.0)
            hpts = ctr + (hpts - ctr) * scale_r
            mullet_w = np.clip((-0.5 - hpts[:, 1]) / 3.5, 0.0, 1.0) * np.clip((169.5 - hpts[:, 2]) / 6.5, 0.0, 1.0)
            hpts[:, 1] += mullet_w * 2.5
            hpts[:, 2] += mullet_w * 3.8
            pts[2573:] = hpts
    else:
        raise ValueError(f"Unknown sculpt profile: {profile}")

    assert np.all(np.isfinite(pts)), f"Non-finite vertex in sculpt profile {profile}"
    return pts


def sculpt_skeletal_mesh_uasset(sk_bytes: bytes, profile: str) -> bytes:
    """Apply 3D sculpt + seam-welded SNORM8 TangentZ update identically to both inline LOD0 and LOD1."""
    _, _, exports, _ = pc3700.parse_zen_uasset(sk_bytes)
    sk_keys = [k for k in exports if k.startswith("SK_")]
    if len(sk_keys) != 1:
        raise ValueError(f"Expected 1 SK_* export, found {sk_keys}")
    foff, _css, exp = exports[sk_keys[0]]

    pat8 = struct.pack("<8H", *range(8))
    h = exp.find(pat8)
    if h < 22:
        raise ValueError(f"Could not locate FSkeletalMeshRenderData in {sk_keys[0]}")
    b_cooked, num_lods = struct.unpack_from("<II", exp, h - 22)
    assert b_cooked == 1 and num_lods == 2, f"Unexpected LOD header: bCooked={b_cooked}, num_lods={num_lods}"

    buf = bytearray(sk_bytes)
    pos = h - 14
    for li in range(num_lods):
        _sg, sc = struct.unpack_from("<BB", exp, pos)
        pos += 2 + 8
        rb_cnt = struct.unpack_from("<I", exp, pos)[0]
        pos += 4 + rb_cnt * 2
        if sc & 0x02:
            raise ValueError(f"Expected inline LOD{li} in custom template {sk_keys[0]}")

        num_sec = struct.unpack_from("<I", exp, pos)[0]
        pos += 4
        face_icount = 0
        for _ in range(num_sec):
            pos += 2
            mat_idx, _base_idx, num_tris = struct.unpack_from("<HII", exp, pos)
            pos += 10 + 17
            bc = struct.unpack_from("<I", exp, pos)[0]
            pos += 4 + bc * 2 + 8 + 26
            if mat_idx == 0:
                face_icount += num_tris * 3

        ac = struct.unpack_from("<I", exp, pos)[0]
        pos += 4 + ac * 2
        buf_sz = struct.unpack_from("<I", exp, pos)[0]
        pos += 4
        buf_start = pos

        pos += 3
        iesz, icnt = struct.unpack_from("<II", exp, pos)
        pos += 8
        assert iesz == 2
        idx_arr = np.frombuffer(exp, dtype="<u2", count=icnt, offset=pos).copy()
        pos += iesz * icnt

        _p_st, p_nv, p_besz, p_bcnt = struct.unpack_from("<IIII", exp, pos)
        pos += 16
        assert p_besz == 12 and p_nv == p_bcnt
        pos_file_off = foff + pos
        pts_orig = np.frombuffer(exp, dtype="<f4", count=p_nv * 3, offset=pos).reshape(p_nv, 3).copy()
        pos += p_besz * p_bcnt

        pos += 2
        _num_uv, sm_nv, _full_uv, hi_tan = struct.unpack_from("<IIII", exp, pos)
        pos += 16
        assert sm_nv == p_nv and hi_tan == 0
        tesz, tcnt = struct.unpack_from("<II", exp, pos)
        pos += 8
        assert tesz == 8 and tcnt == p_nv
        tan_file_off = foff + pos

        pts_new = sculpt_positions(pts_orig, profile)
        nrm_skin = _recompute_seam_welded_normals(pts_new, idx_arr, face_icount)

        # Write sculpted PositionVertexBuffer
        pos_bytes = pts_new.astype("<f4").tobytes()
        assert len(pos_bytes) == p_nv * 12
        buf[pos_file_off : pos_file_off + len(pos_bytes)] = pos_bytes

        # Update TangentZ (bytes +4,+5,+6 SNORM8 int8) for Sec[0..2] (verts 0..2375)
        tan_arr = np.frombuffer(buf, dtype=np.int8, count=p_nv * 8, offset=tan_file_off).reshape(p_nv, 8).copy()
        tan_arr[:2376, 4:7] = np.clip(np.round(nrm_skin * 127.0), -127, 127).astype(np.int8)
        tan_bytes = tan_arr.tobytes()
        assert len(tan_bytes) == p_nv * 8
        buf[tan_file_off : tan_file_off + len(tan_bytes)] = tan_bytes

        pos = buf_start + buf_sz

    assert len(buf) == len(sk_bytes)
    return bytes(buf)


# ---------------------------------------------------------------------------
# Texture2D (ETC2_RGB / ETC2_RGBA / BGRA8 Portrait) Builders
# ---------------------------------------------------------------------------

def build_etc2_rgb_uasset(template_uasset: bytes, png_path: Path, target_w: int, target_h: int, num_mips: int) -> bytes:
    img = Image.open(png_path).convert("RGB")
    if img.size != (target_w, target_h):
        img = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
    mips = feb.build_etc2_mip_chain(img.tobytes(), target_w, target_h, "PF_ETC2_RGB", num_mips)
    return feb.rebuild_tex2d_uasset(template_uasset, target_w, target_h, mips)


def build_hair_etc2_rgba_uasset(template_uasset: bytes, png_path: Path) -> bytes:
    """Rebuild 2048x512 12-mip PF_ETC2_RGBA Hair texture while preserving exact Konami EAC alpha blocks."""
    t = feb.parse_tex2d_uasset(template_uasset)
    w, h, num_mips = int(t["sx"]), int(t["sy"]), int(t["num_mips"])
    assert t["pixel_format"] == "PF_ETC2_RGBA", f"Unexpected hair format: {t['pixel_format']}"
    alpha_mips = [feb.extract_etc2_rgba_alpha_blocks(m["raw"]) for m in t["mips"]]

    img = Image.open(png_path).convert("RGBA")
    if img.size != (w, h):
        img = img.resize((w, h), Image.Resampling.LANCZOS)
    mips = feb.build_etc2_mip_chain(
        img.tobytes(), w, h, "PF_ETC2_RGBA", num_mips, preserve_alpha_mips=alpha_mips
    )
    return feb.rebuild_tex2d_uasset(template_uasset, w, h, mips)


def build_portrait_bgra_uasset(template_uasset: bytes, png_path: Path) -> bytes:
    """Replace 512x512 PF_B8G8R8A8 mip0 pixel bulk payload inside a cloned portrait .uasset (1,049,715 B)."""
    p_pf = template_uasset.find(b"\x0c\x00\x00\x00PF_B8G8R8A8\x00")
    if p_pf == -1:
        raise ValueError("Portrait template does not contain PF_B8G8R8A8")
    fm, nm, cooked, _bflags, ec, bsz, _boff = struct.unpack_from("<iiiiiiq", template_uasset, p_pf + 16)
    if (fm, nm, cooked, ec, bsz) != (0, 1, 1, 512 * 512 * 4, 512 * 512 * 4):
        raise ValueError(f"Unexpected portrait mip header: fm={fm} nm={nm} bsz={bsz}")
    bulk_pos = p_pf + 16 + 32

    img = Image.open(png_path).convert("RGBA")
    if img.size != (512, 512):
        img = img.resize((512, 512), Image.Resampling.LANCZOS)
    rgba = np.array(img, dtype=np.uint8)
    bgra = rgba[:, :, [2, 1, 0, 3]].tobytes()
    assert len(bgra) == bsz

    out = bytearray(template_uasset)
    out[bulk_pos : bulk_pos + bsz] = bgra
    assert len(out) == len(template_uasset)
    return bytes(out)


# ---------------------------------------------------------------------------
# UE 4.27 IoStore v2 DirectoryIndex & ContainerHeader (toc[4403]) Builders
# ---------------------------------------------------------------------------

def _pack_fstring(s: str) -> bytes:
    if not s:
        return struct.pack("<i", 0)
    b = s.encode("utf-8") + b"\x00"
    return struct.pack("<i", len(b)) + b


def parse_directory_index_raw(buf: bytes) -> Tuple[str, List[List[int]], List[List[int]], List[str]]:
    dpos = 0
    mp, dpos = pc3700._read_fstring(buf, dpos)
    dir_cnt = struct.unpack_from("<I", buf, dpos)[0]
    dpos += 4
    dirs = [list(struct.unpack_from("<IIII", buf, dpos + i * 16)) for i in range(dir_cnt)]
    dpos += dir_cnt * 16
    file_cnt = struct.unpack_from("<I", buf, dpos)[0]
    dpos += 4
    files = [list(struct.unpack_from("<III", buf, dpos + i * 12)) for i in range(file_cnt)]
    dpos += file_cnt * 12
    str_cnt = struct.unpack_from("<I", buf, dpos)[0]
    dpos += 4
    strings: List[str] = []
    for _ in range(str_cnt):
        s, dpos = pc3700._read_fstring(buf, dpos)
        strings.append(s)
    if dpos != len(buf):
        raise ValueError(f"DirectoryIndex parse mismatch: {dpos} != {len(buf)}")
    return mp, dirs, files, strings


def pack_directory_index_raw(
    mount_point: str, dirs: List[List[int]], files: List[List[int]], strings: List[str]
) -> bytes:
    out = bytearray()
    out += _pack_fstring(mount_point)
    out += struct.pack("<I", len(dirs))
    for d in dirs:
        out += struct.pack("<IIII", *d)
    out += struct.pack("<I", len(files))
    for f in files:
        out += struct.pack("<III", *f)
    out += struct.pack("<I", len(strings))
    for s in strings:
        out += _pack_fstring(s)
    return bytes(out)


def add_files_to_directory_index(
    orig_dir_index_raw: bytes, new_entries: Sequence[Tuple[str, int]]
) -> bytes:
    """Insert new (mounted_path, toc_idx) entries into existing UE 4.27 IoStore DirectoryIndex tree."""
    mp, dirs, files, strings = parse_directory_index_raw(orig_dir_index_raw)
    str_to_idx: Dict[str, int] = {s: i for i, s in enumerate(strings)}

    def intern(s: str) -> int:
        idx = str_to_idx.get(s)
        if idx is None:
            idx = len(strings)
            strings.append(s)
            str_to_idx[s] = idx
        return idx

    def find_or_create_dir(parts: Sequence[str]) -> int:
        cur = 0
        for part in parts:
            # Search children of cur
            child = dirs[cur][1]
            found = NONE_INDEX
            while child != NONE_INDEX:
                n_idx = dirs[child][0]
                if n_idx != NONE_INDEX and strings[n_idx] == part:
                    found = child
                    break
                child = dirs[child][2]
            if found == NONE_INDEX:
                new_d = len(dirs)
                dirs.append([intern(part), NONE_INDEX, dirs[cur][1], NONE_INDEX])
                dirs[cur][1] = new_d
                found = new_d
            cur = found
        return cur

    for full_path, toc_idx in new_entries:
        norm = full_path.replace("\\", "/").lstrip("/")
        parts = norm.split("/")
        dir_parts, fname = parts[:-1], parts[-1]
        d_idx = find_or_create_dir(dir_parts)
        f_idx = len(files)
        files.append([intern(fname), dirs[d_idx][3], toc_idx])
        dirs[d_idx][3] = f_idx

    return pack_directory_index_raw(mp, dirs, files, strings)


def update_container_header(
    orig_ch_bytes: bytes,
    new_or_updated_packages: Sequence[Tuple[int, int, int, List[int]]],
) -> bytes:
    """Update UE 4.27 FIoContainerHeader (toc[4403]) with added/updated packages, sorted strictly ascending by PackageId."""
    pos = 0
    container_id, pkg_cnt = struct.unpack_from("<QI", orig_ch_bytes, pos)
    pos += 12
    names_len = struct.unpack_from("<I", orig_ch_bytes, pos)[0]
    pos += 4
    ch_names = orig_ch_bytes[pos : pos + names_len]
    pos += names_len
    nh_len = struct.unpack_from("<I", orig_ch_bytes, pos)[0]
    pos += 4
    ch_nh = orig_ch_bytes[pos : pos + nh_len]
    pos += nh_len
    pids_cnt = struct.unpack_from("<I", orig_ch_bytes, pos)[0]
    pos += 4
    assert pids_cnt == pkg_cnt
    ch_pids = [struct.unpack_from("<Q", orig_ch_bytes, pos + i * 8)[0] for i in range(pids_cnt)]
    pos += pids_cnt * 8
    se_len = struct.unpack_from("<I", orig_ch_bytes, pos)[0]
    pos += 4
    ch_se = orig_ch_bytes[pos : pos + se_len]
    pos += se_len
    ch_tail = orig_ch_bytes[pos:]

    entry_map: Dict[int, Tuple[int, int, List[int]]] = {}
    for i, pid in enumerate(ch_pids):
        off = i * 16
        ec, ebc, ic, ir = struct.unpack_from("<IIII", ch_se, off)
        imps = [struct.unpack_from("<Q", ch_se, off + 8 + ir + k * 8)[0] for k in range(ic)] if ic else []
        entry_map[pid] = (ec, ebc, imps)

    for pid, ec, ebc, imps in new_or_updated_packages:
        entry_map[pid] = (ec, ebc, list(imps))

    sorted_items = sorted(entry_map.items(), key=lambda kv: kv[0])
    n = len(sorted_items)
    se_hdr = bytearray(n * 16)
    se_data = bytearray()
    base_data_off = n * 16
    for i, (pid, (ec, ebc, imps)) in enumerate(sorted_items):
        off = i * 16
        if imps:
            data_off = base_data_off + len(se_data)
            imp_rel = data_off - (off + 8)
            struct.pack_into("<IIII", se_hdr, off, ec, ebc, len(imps), imp_rel)
            for imp_pid in imps:
                se_data += struct.pack("<Q", imp_pid)
        else:
            struct.pack_into("<IIII", se_hdr, off, ec, ebc, 0, 0)
    se_blob = bytes(se_hdr) + bytes(se_data)

    out = bytearray()
    out += struct.pack("<QI", container_id, n)
    out += struct.pack("<I", len(ch_names)) + ch_names
    out += struct.pack("<I", len(ch_nh)) + ch_nh
    out += struct.pack("<I", n)
    for pid, _ in sorted_items:
        out += struct.pack("<Q", pid)
    out += struct.pack("<I", len(se_blob)) + se_blob
    out += ch_tail
    return bytes(out)


def repack_with_additions(
    container: pc3700.IoStoreContainer,
    new_assets: Sequence[Tuple[str, bytes]],  # (mounted_dir_path, uasset_bytes)
    out_utoc_path: Path,
    out_ucas_path: Path,
    zlib_level: int = 9,
) -> Dict[str, Any]:
    """Losslessly stack new/updated Zen .uasset packages onto an existing UE 4.27 IoStore v2 container.

    Idempotent: if a mounted_dir_path already exists in the container, replaces it in-place;
    otherwise appends a new TOC entry, inserts into DirectoryIndex, and updates ContainerHeader (toc[4403]).
    """
    h = container.header
    cb_sz = h.compression_block_size

    zlib_method_idx = 0
    for idx, m_name in enumerate(container.compression_methods, start=1):
        if m_name == "Zlib":
            zlib_method_idx = idx
            break
    if zlib_method_idx == 0:
        raise ValueError("Container does not declare 'Zlib' compression method")

    ch_indices = [i for i, cid in enumerate(container.chunk_ids) if cid[11] == CHUNK_TYPE_CONTAINER_HEADER]
    if len(ch_indices) != 1:
        raise ValueError(f"Expected exactly 1 ContainerHeader chunk, found {ch_indices}")
    ch_toc_idx = ch_indices[0]

    new_chunk_ids = list(container.chunk_ids)
    replacements: Dict[int, bytes] = {}
    appended_indices: List[int] = []
    dir_additions: List[Tuple[str, int]] = []
    ch_updates: List[Tuple[int, int, int, List[int]]] = []

    for mounted_path, payload in new_assets:
        norm = mounted_path.replace("\\", "/").lstrip("/")
        pkg_name, pkg_id, exp_cnt, eb_cnt, imp_pids = inspect_zen_store_info(payload)
        cid = make_package_chunk_id(pkg_id, CHUNK_TYPE_EXPORT_BUNDLE_DATA)
        ch_updates.append((pkg_id, exp_cnt, eb_cnt, imp_pids))

        existing = container.path_to_toc_idx.get(norm)
        if existing is not None:
            # Idempotent in-place replacement (verify ChunkId matches)
            new_chunk_ids[existing] = cid
            replacements[existing] = payload
        else:
            tidx = len(new_chunk_ids)
            new_chunk_ids.append(cid)
            replacements[tidx] = payload
            appended_indices.append(tidx)
            dir_additions.append((norm, tidx))

    # Update ContainerHeader chunk (toc[4403])
    orig_ch = container.read_chunk(ch_toc_idx)
    new_ch = update_container_header(orig_ch, ch_updates)
    replacements[ch_toc_idx] = new_ch

    # Update DirectoryIndex
    new_dir_index_raw = (
        add_files_to_directory_index(container.directory_index_raw, dir_additions)
        if dir_additions
        else container.directory_index_raw
    )

    orig_entry_cnt = h.entry_count
    total_entry_cnt = len(new_chunk_ids)
    ordered_indices = sorted(range(orig_entry_cnt), key=lambda i: container.offset_lengths[i][0]) + appended_indices

    new_offset_lengths: List[Tuple[int, int]] = [(0, 0)] * total_entry_cnt
    new_chunk_metas: List[bytes] = (
        list(container.chunk_metas) + [b"\x00" * 33] * len(appended_indices)
        if container.has_chunk_metas
        else []
    )
    new_blocks: List[pc3700.CompressionBlock] = []

    out_utoc_path.parent.mkdir(parents=True, exist_ok=True)
    out_ucas_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_ucas = out_ucas_path.with_suffix(out_ucas_path.suffix + ".tmp")
    tmp_utoc = out_utoc_path.with_suffix(out_utoc_path.suffix + ".tmp")

    ucas_mv = memoryview(container.ucas_bytes)
    logical_off = 0
    phys_off = 0

    try:
        with open(tmp_ucas, "wb") as f_ucas:
            for tidx in ordered_indices:
                if tidx not in replacements:
                    orig_off, orig_len = container.offset_lengths[tidx]
                    new_offset_lengths[tidx] = (logical_off, orig_len)
                    if orig_len > 0:
                        first_blk, last_blk = container.chunk_block_range(tidx)
                        for bi in range(first_blk, last_blk + 1):
                            blk = container.blocks[bi]
                            aligned = pc3700._align_up(phys_off, UCAS_BLOCK_ALIGN)
                            if aligned > phys_off:
                                f_ucas.write(b"\x00" * (aligned - phys_off))
                                phys_off = aligned
                            f_ucas.write(ucas_mv[blk.offset : blk.offset + blk.compressed_size])
                            new_blocks.append(pc3700.CompressionBlock(
                                offset=phys_off,
                                compressed_size=blk.compressed_size,
                                uncompressed_size=blk.uncompressed_size,
                                compression_method=blk.compression_method,
                            ))
                            phys_off += blk.compressed_size
                        logical_off += (last_blk - first_blk + 1) * cb_sz
                else:
                    new_data = replacements[tidx]
                    new_len = len(new_data)
                    new_offset_lengths[tidx] = (logical_off, new_len)
                    any_compressed = False
                    num_blks = 0
                    for pos in range(0, new_len, cb_sz):
                        chunk_slice = new_data[pos : pos + cb_sz]
                        usz = len(chunk_slice)
                        comp = zlib.compress(chunk_slice, zlib_level)
                        if len(comp) < usz:
                            payload_blk = comp
                            mth = zlib_method_idx
                            any_compressed = True
                        else:
                            payload_blk = chunk_slice
                            mth = 0
                        aligned = pc3700._align_up(phys_off, UCAS_BLOCK_ALIGN)
                        if aligned > phys_off:
                            f_ucas.write(b"\x00" * (aligned - phys_off))
                            phys_off = aligned
                        f_ucas.write(payload_blk)
                        new_blocks.append(pc3700.CompressionBlock(
                            offset=phys_off,
                            compressed_size=len(payload_blk),
                            uncompressed_size=usz,
                            compression_method=mth,
                        ))
                        phys_off += len(payload_blk)
                        num_blks += 1
                    logical_off += num_blks * cb_sz

                    if container.has_chunk_metas:
                        orig_flags = container.chunk_metas[tidx][32] if tidx < orig_entry_cnt else 0
                        new_flags = (orig_flags & ~pc3700.META_FLAG_COMPRESSED) | (
                            pc3700.META_FLAG_COMPRESSED if any_compressed else 0
                        )
                        new_chunk_metas[tidx] = pc3700.io_chunk_hash(new_data) + bytes((new_flags,))

            final_aligned = pc3700._align_up(phys_off, UCAS_BLOCK_ALIGN)
            if final_aligned > phys_off:
                f_ucas.write(b"\x00" * (final_aligned - phys_off))
                phys_off = final_aligned
            f_ucas.flush()
            os.fsync(f_ucas.fileno())

        new_hdr = struct.pack(
            pc3700.TOC_HEADER_FMT,
            h.magic,
            h.version,
            h.reserved0,
            h.reserved1,
            h.header_size,
            total_entry_cnt,
            len(new_blocks),
            h.compressed_block_entry_size,
            h.compression_method_count,
            h.compression_method_name_len,
            h.compression_block_size,
            len(new_dir_index_raw),
            h.partition_count,
            h.container_id,
            h.encryption_key_guid,
            h.container_flags,
            h.reserved3,
            h.reserved4,
            h.reserved5,
            h.partition_size,
            *h.reserved6,
        )

        utoc_parts: List[bytes] = [new_hdr]
        utoc_parts.extend(new_chunk_ids)
        for off, ln in new_offset_lengths:
            utoc_parts.append(off.to_bytes(5, "big") + ln.to_bytes(5, "big"))
        for blk in new_blocks:
            utoc_parts.append(blk.pack())
        utoc_parts.append(container.compression_methods_raw)
        utoc_parts.append(new_dir_index_raw)
        if container.has_chunk_metas:
            utoc_parts.extend(new_chunk_metas)

        utoc_out = b"".join(utoc_parts)
        with open(tmp_utoc, "wb") as f_utoc:
            f_utoc.write(utoc_out)
            f_utoc.flush()
            os.fsync(f_utoc.fileno())

        os.replace(tmp_ucas, out_ucas_path)
        os.replace(tmp_utoc, out_utoc_path)
    except BaseException:
        for tmp_p in (tmp_ucas, tmp_utoc):
            if tmp_p.exists():
                try:
                    tmp_p.unlink()
                except OSError:
                    pass
        raise

    return {
        "orig_entries": orig_entry_cnt,
        "new_entries": total_entry_cnt,
        "appended_count": len(appended_indices),
        "replaced_count": len(replacements),
        "orig_blocks": len(container.blocks),
        "new_blocks": len(new_blocks),
        "utoc_size": len(utoc_out),
        "ucas_size": phys_off,
        "utoc_sha256": hashlib.sha256(utoc_out).hexdigest(),
        "ucas_sha256": pc3700._sha256_file(out_ucas_path),
    }


# ---------------------------------------------------------------------------
# Build All 35 MU 2007/08 Legend Face & Portrait Assets (56324..56327)
# ---------------------------------------------------------------------------

MU08_PLAYERS = [
    # (face_key, name, sk_template_id, mat_tex_template_id, sculpt_profile, has_hair)
    ("56324", "Patrice Evra",    "37576",   "37576", "evra",      False),
    ("56325", "Nemanja Vidic",   "9901397", "37576", "vidic",     False),
    ("56326", "Wes Brown",       "37576",   "37576", "wes_brown", False),
    ("56327", "Michael Carrick", "56322",   "56322", "carrick",   True),
]


def build_mu08_legend_assets(
    container: pc3700.IoStoreContainer,
    crafted_dir: Path,
    portraits_dir: Path,
) -> List[Tuple[str, bytes]]:
    """Construct all 35 engine-valid Zen .uasset packages for Evra, Vidic, Wes Brown, and Carrick."""
    assets: List[Tuple[str, bytes]] = []

    # Cache base templates from current pc3700 container (already contains fixed 56322 & 37576 & 9901397)
    tmpl_port_base = container.read_chunk(f"{REALFACE_DIR}/56322_.uasset")
    tmpl_port_full = container.read_chunk(f"{REALFACE_DIR}/56322f.uasset")

    for fk, name, sk_tid, mt_tid, profile, has_hair in MU08_PLAYERS:
        t0 = time.time()
        print(f"[build] Crafting 3D face + textures + portraits for {fk} ({name})...")

        # 1. SkeletalMesh (cloned from verified template + 3D sculpt + seam-welded TangentZ on LOD0 & LOD1)
        sk_orig = container.read_chunk(f"{REALFACE_DIR}/SK_{sk_tid}_Face.uasset")
        sk_cloned = clone_zen_package(sk_orig, sk_tid, fk)
        sk_final = sculpt_skeletal_mesh_uasset(sk_cloned, profile)
        assets.append((f"{REALFACE_DIR}/SK_{fk}_Face.uasset", sk_final))

        # 2. FaceLegacy Material Instances (HQ & MQ)
        for qual in ("HQ", "MQ"):
            mi_orig = container.read_chunk(f"{REALFACE_DIR}/MI_{mt_tid}_Head_FaceLegacy_{qual}.uasset")
            mi_final = clone_zen_package(mi_orig, mt_tid, fk)
            assets.append((f"{REALFACE_DIR}/MI_{fk}_Head_FaceLegacy_{qual}.uasset", mi_final))

        # 3. Face Textures: D (1024x1024, 11 mips), N (256x256, 9 mips), SRO (256x256, 9 mips)
        t_d_tmpl = clone_zen_package(container.read_chunk(f"{REALFACE_DIR}/T_37576_Face_D.uasset"), "37576", fk)
        t_d_final = build_etc2_rgb_uasset(t_d_tmpl, crafted_dir / f"T_{fk}_Face_D.png", 1024, 1024, 11)
        assets.append((f"{REALFACE_DIR}/T_{fk}_Face_D.uasset", t_d_final))

        t_n_tmpl = clone_zen_package(container.read_chunk(f"{REALFACE_DIR}/T_37576_Face_N.uasset"), "37576", fk)
        t_n_final = build_etc2_rgb_uasset(t_n_tmpl, crafted_dir / f"T_{fk}_Face_N.png", 256, 256, 9)
        assets.append((f"{REALFACE_DIR}/T_{fk}_Face_N.uasset", t_n_final))

        t_sro_final = clone_zen_package(container.read_chunk(f"{REALFACE_DIR}/T_37576_Face_SRO.uasset"), "37576", fk)
        assets.append((f"{REALFACE_DIR}/T_{fk}_Face_SRO.uasset", t_sro_final))

        # 4. Hair Material Instances & Hair Diffuse (Carrick 56327 only)
        if has_hair:
            for qual in ("HQ", "MQ"):
                mh_orig = container.read_chunk(f"{REALFACE_DIR}/MI_{mt_tid}_Head_Hair_{qual}.uasset")
                mh_final = clone_zen_package(mh_orig, mt_tid, fk)
                assets.append((f"{REALFACE_DIR}/MI_{fk}_Head_Hair_{qual}.uasset", mh_final))

            th_tmpl = clone_zen_package(container.read_chunk(f"{REALFACE_DIR}/T_{mt_tid}_Hair_D.uasset"), mt_tid, fk)
            th_final = build_hair_etc2_rgba_uasset(th_tmpl, crafted_dir / f"T_{fk}_Hair_D.png")
            assets.append((f"{REALFACE_DIR}/T_{fk}_Hair_D.uasset", th_final))

        # 5. Card Portraits (512x512 PF_B8G8R8A8 RGBA, mounted in ui/Data/Thumbnail/Player/)
        p_base_tmpl = clone_zen_package(tmpl_port_base, "56322", fk)
        p_base_final = build_portrait_bgra_uasset(p_base_tmpl, portraits_dir / f"{fk}_.png")
        assert len(p_base_final) == 1049715
        assets.append((f"{THUMBNAIL_DIR}/{fk}_.uasset", p_base_final))

        p_full_tmpl = clone_zen_package(tmpl_port_full, "56322", fk)
        p_full_final = build_portrait_bgra_uasset(p_full_tmpl, portraits_dir / f"{fk}f.png")
        assert len(p_full_final) == 1049715
        assets.append((f"{THUMBNAIL_DIR}/{fk}f.uasset", p_full_final))

        print(f"[build]   -> {fk} ({name}) ready in {time.time() - t0:.2f}s")

    assert len(assets) == 35, f"Expected 35 MU08 assets, got {len(assets)}"
    return assets


# ---------------------------------------------------------------------------
# Exhaustive Binary, IoStore, ContainerHeader & Face-Editor Verification
# ---------------------------------------------------------------------------

def verify_patched_container(
    utoc_path: Path,
    ucas_path: Path,
    orig_backup: Optional[Tuple[Path, Path]] = None,
) -> Dict[str, Any]:
    t0 = time.time()
    c_new = pc3700.IoStoreContainer.from_files(utoc_path, ucas_path)
    c_stream = feb.IoStoreContainer.from_files(utoc_path, ucas_path)
    assert c_new.header.entry_count == 4990, f"Expected 4990 entries, got {c_new.header.entry_count}"
    assert len(c_new.path_to_toc_idx) == 4989, f"Expected 4989 mounted files, got {len(c_new.path_to_toc_idx)}"

    # 1. Verify physical 16-byte alignment across all compression blocks and EOF
    for bi, blk in enumerate(c_new.blocks):
        assert blk.offset % UCAS_BLOCK_ALIGN == 0, f"Block {bi} offset {blk.offset} not 16B-aligned"
    assert len(c_new.ucas_bytes) % UCAS_BLOCK_ALIGN == 0, ".ucas EOF not 16B-aligned"

    # 2. Verify ContainerHeader (toc[4403], type=10)
    ch_indices = [i for i, cid in enumerate(c_new.chunk_ids) if cid[11] == CHUNK_TYPE_CONTAINER_HEADER]
    assert ch_indices == [4403], f"Unexpected ContainerHeader indices: {ch_indices}"
    ch_raw = c_new.read_chunk(4403)
    assert c_new.verify_chunk_hash(4403, ch_raw), "ContainerHeader BLAKE3-160 failed!"

    # Parse ContainerHeader & verify strict ascending sort + 100% match with mounted ChunkIds
    pos = 0
    cid64, pkg_cnt = struct.unpack_from("<QI", ch_raw, pos); pos += 12
    assert cid64 == c_new.header.container_id and pkg_cnt == 4989
    nlen = struct.unpack_from("<I", ch_raw, pos)[0]; pos += 4 + nlen
    nhlen = struct.unpack_from("<I", ch_raw, pos)[0]; pos += 4 + nhlen
    pcnt = struct.unpack_from("<I", ch_raw, pos)[0]; pos += 4
    ch_pids = [struct.unpack_from("<Q", ch_raw, pos + i * 8)[0] for i in range(pcnt)]; pos += pcnt * 8
    assert all(ch_pids[i] < ch_pids[i + 1] for i in range(len(ch_pids) - 1)), "CH PackageIds not strictly sorted!"
    selen = struct.unpack_from("<I", ch_raw, pos)[0]; pos += 4
    ch_se = ch_raw[pos : pos + selen]
    ch_map = {}
    for i, pid in enumerate(ch_pids):
        ec, ebc, ic, ir = struct.unpack_from("<IIII", ch_se, i * 16)
        imps = [struct.unpack_from("<Q", ch_se, i * 16 + 8 + ir + k * 8)[0] for k in range(ic)] if ic else []
        ch_map[pid] = (ec, ebc, imps)

    # 3. Verify ALL 4,954 pre-existing mounted chunks are byte-identical vs backup AND all 35 new chunks pass BLAKE3-160 + Zen + CH!
    c_orig = pc3700.IoStoreContainer.from_files(*orig_backup) if orig_backup is not None else None
    preserved_ok = 0
    new_verified = 0
    for tidx in range(c_new.header.entry_count):
        if tidx == 4403:
            continue
        dec = c_new.read_chunk(tidx)
        stored_pid = struct.unpack_from("<Q", c_new.chunk_ids[tidx], 0)[0]
        assert stored_pid in ch_map, f"toc[{tidx}] pid 0x{stored_pid:016x} missing from ContainerHeader!"

        if tidx < 4955:
            if c_orig is not None:
                orig_dec = c_orig.read_chunk(tidx)
                assert dec == orig_dec, f"Pre-existing toc[{tidx}] diverged!"
                assert c_new.chunk_metas[tidx] == c_orig.chunk_metas[tidx], f"Pre-existing toc[{tidx}] ChunkMeta altered!"
            preserved_ok += 1
        else:
            assert c_new.verify_chunk_hash(tidx, dec), f"New chunk toc[{tidx}] failed BLAKE3-160!"
            pkg_name, calc_pid, exp_cnt, eb_cnt, imp_pids = inspect_zen_store_info(dec)
            assert calc_pid == stored_pid, f"New chunk toc[{tidx}] ({pkg_name}) FPackageId mismatch!"
            assert ch_map[stored_pid] == (exp_cnt, eb_cnt, imp_pids), f"New chunk toc[{tidx}] CH StoreEntry mismatch!"
            new_verified += 1

    # 4. Verify all 4 new faces + CR7 56322/56323 via face_editor_backend.inspect_face_health() & extract_skeletal_mesh_f3d1()
    health_summary: Dict[str, Any] = {}
    for fk in ("56322", "56323", "56324", "56325", "56326", "56327"):
        hlth = feb.inspect_face_health(c_stream, fk)
        assert hlth["health_status"] == "ok", f"Face {fk} health != ok: {hlth}"
        assert not hlth["atlas_2048_bug"], f"Face {fk} has atlas_2048_bug!"
        assert not hlth["lod1_hair_bug"], f"Face {fk} has lod1_hair_bug!"

        sk_raw = c_stream.read_chunk(f"{REALFACE_DIR}/SK_{fk}_Face.uasset")
        f3d_res = feb.extract_skeletal_mesh_f3d1(sk_raw, atlas_2048_bug=False)
        assert f3d_res["vertex_count"] >= 2573
        assert f3d_res["face_triangle_count"] == 4636
        if fk == "56327":
            assert f3d_res["hair_triangle_count"] == 11072

        # Verify portrait lookup in ui/Data/Thumbnail/Player/
        if fk in ("56324", "56325", "56326", "56327"):
            for sfx in ("_", "f"):
                ppath = f"{THUMBNAIL_DIR}/{fk}{sfx}.uasset"
                p_idx = c_new.resolve_entry(ppath)
                p_raw = c_new.read_chunk(p_idx)
                assert len(p_raw) == 1049715
                exp_pid = ue_package_id(f"/Game/Assets/ui/Data/Thumbnail/Player/{fk}{sfx}")
                got_pid = struct.unpack_from("<Q", c_new.chunk_ids[p_idx], 0)[0]
                assert got_pid == exp_pid, f"Portrait {ppath} ChunkId mismatch!"

        health_summary[fk] = {
            "status": hlth["health_status"],
            "lod_used": f3d_res["lod_used"],
            "vcount": f3d_res["vertex_count"],
            "face_tris": f3d_res["face_triangle_count"],
            "hair_tris": f3d_res["hair_triangle_count"],
        }

    return {
        "entries": c_new.header.entry_count,
        "mounted_files": len(c_new.path_to_toc_idx),
        "blocks": len(c_new.blocks),
        "preserved_existing_ok": preserved_ok,
        "new_verified_ok": new_verified,
        "utoc_size": utoc_path.stat().st_size,
        "ucas_size": ucas_path.stat().st_size,
        "utoc_sha256": pc3700._sha256_file(utoc_path),
        "ucas_sha256": pc3700._sha256_file(ucas_path),
        "health": health_summary,
        "verify_elapsed_s": round(time.time() - t0, 2),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Inject MU 2007/08 custom 3D faces & portraits (56324..56327) into pc3700_mobile_and")
    ap.add_argument("--utoc", type=Path, default=DEFAULT_UTOC)
    ap.add_argument("--ucas", type=Path, default=DEFAULT_UCAS)
    ap.add_argument("--crafted-dir", type=Path, default=DEFAULT_SCRATCH_ROOT / "crafted")
    ap.add_argument("--portraits-dir", type=Path, default=DEFAULT_SCRATCH_ROOT / "portraits")
    ap.add_argument("--verify-only", action="store_true")
    args = ap.parse_args()

    if args.verify_only:
        res = verify_patched_container(args.utoc, args.ucas)
        print("[verify-only] PASS:", res)
        return 0

    t0 = time.time()
    tmp_bak_dir = TEMP_ROOT / "_mu08_face_tmp"
    tmp_bak_dir.mkdir(parents=True, exist_ok=True)
    bak_utoc = tmp_bak_dir / "v38_pc3700_mobile_and.utoc"
    bak_ucas = tmp_bak_dir / "v38_pc3700_mobile_and.ucas"

    try:
        print(f"[patch_mu08_faces] Backing up pre-patch container to {tmp_bak_dir} for bit-exact verification...")
        shutil.copy2(args.utoc, bak_utoc)
        shutil.copy2(args.ucas, bak_ucas)

        container = pc3700.IoStoreContainer.from_files(args.utoc, args.ucas)
        print(
            f"[patch_mu08_faces] Loaded base container: entries={container.header.entry_count}, "
            f"blocks={len(container.blocks)}, ucas={len(container.ucas_bytes):,} B"
        )

        # Quick pre-flight self-check: verify Zen cloner bit-exactness on 56322 -> 56323 & 37576 -> 9901397
        mi22 = container.read_chunk(f"{REALFACE_DIR}/MI_56322_Head_FaceLegacy_HQ.uasset")
        mi23 = container.read_chunk(f"{REALFACE_DIR}/MI_56323_Head_FaceLegacy_HQ.uasset")
        assert clone_zen_package(mi22, "56322", "56323") == mi23, "Pre-flight bit-exact MI clone check failed!"
        mi21 = container.read_chunk(f"{REALFACE_DIR}/MI_56321_Head_FaceLegacy_HQ.uasset")
        mi99 = container.read_chunk(f"{REALFACE_DIR}/MI_9901397_Head_FaceLegacy_HQ.uasset")
        assert clone_zen_package(mi21, "56321", "9901397") == mi99, "Pre-flight variable-length MI clone check failed!"
        print("[patch_mu08_faces] Pre-flight bit-exact Zen cloner checks PASSED (5->5 and 5->7 IDs)!")

        new_assets = build_mu08_legend_assets(container, args.crafted_dir, args.portraits_dir)
        repack_stats = repack_with_additions(container, new_assets, args.utoc, args.ucas)
        print(f"[patch_mu08_faces] Repack complete: {repack_stats}")

        ver = verify_patched_container(args.utoc, args.ucas, orig_backup=(bak_utoc, bak_ucas))
        print(f"[patch_mu08_faces] VERIFICATION PASSED in {time.time() - t0:.2f}s total:")
        print(f"  entries={ver['entries']} (preserved={ver['preserved_existing_ok']}/4954 + CH, new={ver['new_verified_ok']}/35)")
        print(f"  utoc: {ver['utoc_size']:,} B | sha256={ver['utoc_sha256']}")
        print(f"  ucas: {ver['ucas_size']:,} B | sha256={ver['ucas_sha256']}")
        for fk, info in ver["health"].items():
            print(f"  face {fk}: {info}")
    finally:
        if tmp_bak_dir.exists():
            shutil.rmtree(tmp_bak_dir, ignore_errors=True)
            print(f"[patch_mu08_faces] Cleaned temp dir {tmp_bak_dir}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
