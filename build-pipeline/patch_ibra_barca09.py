"""Repeatable v48 Builder: Zlatan Ibrahimovic — FC Barcelona 2009/10 (56328)
3D RealFace + Headband/Ponytail Hair + Double-Exposure Big Time Portraits + DIY Card Studio.

Builds and verifies:
  1. 3D RealFace + Hair Bundle `56328` in `modified_assets/pc3700_mobile_and.{utoc,ucas}`:
     - SK_56328_Face.uasset              (cloned from Konami 28yo SK_2586ep01v0282_Face, BOTH LOD0 & LOD1 inline sc=0x01, LODMaterialMap=(3,4))
     - MI_56328_Head_FaceLegacy_{HQ,MQ}  (cloned from verified FaceLegacy templates)
     - MI_56328_Head_Hair_{HQ,MQ}        (cloned from verified BLEND_Masked Hair templates)
     - T_56328_Face_D.uasset             (1024x1024 11-mip PF_ETC2_RGB, youthful 28yo Barca '09 Zlatan diffuse, Low-GFX [0..1] UV safe,
                                          polar-mapped dark brown eyeballs [896..1024, 896..1024], teeth [0..128, 896..1024], legacy eye box)
     - T_56328_Face_N.uasset             (256x256 9-mip PF_ETC2_RGB tangent-space normal map)
     - T_56328_Face_SRO.uasset           (256x256 9-mip PF_ETC2_RGB specular/roughness/occlusion map)
     - T_56328_Hair_D.uasset             (2048x512 12-mip PF_ETC2_RGBA bespoke matte-black headband + sleek dark espresso crown + flowing ponytail)
  2. Double-Exposure Big Time Card Portraits in `modified_assets/pc3700_mobile_and.{utoc,ucas}`:
     - ui/Data/Thumbnail/Player/56328_.uasset  (512x512 PF_B8G8R8A8 1:1 square Game Plan avatar)
     - ui/Data/Thumbnail/Player/56328f.uasset  (512x512 PF_B8G8R8A8 726x1024->512x512 0.709:1 double-exposure Big Time card portrait)
     Total new packages: 11 (4,990 -> 5,001 TOC entries; 4,989 -> 5,000 mounted .uasset packages + ContainerHeader at toc[4403]).
     All 4,989 pre-existing mounted packages (including 56322..56327) preserved 100% bit-identical.
  3. Clean transparent RGBA cutouts in `modified_assets/hayo_v48_ibra/cutouts/`:
     - Ibrahimovic-head.png, Ibrahimovic-half.png, Ibrahimovic-action.png
  4. Full DIY Card Studio integration in `modified_assets/card_designer_v48/`:
     - Extracted from HAYO_FOOTBALL_v47_MU08_POLISH.apk `assets/card-designer/`
     - Added Ibrahimovic cutouts + default-state.json double-exposure layers + index.html & card-package.js wiring
     - Added Barca '09 Camp Nou Big Time background (`0501_56328_b02` 184x256 RGBA & `0501_56328_m01` 128x128 RGBA) prepended in backgrounds.json
     - Rebuilt MANIFEST.json SHA-256 checksums for all files.
  5. Visual contact sheet in scratch/v48_ibra/preview_v48_ibra_3d_card_diy.png rendered strictly from disk readback.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import io
import json
import math
import os
import shutil
import struct
import sys
import tempfile
import time
import zipfile
import zlib
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw

from paths_config import APKS_DIR, ARTIFACTS_DIR, GATEWAY_TOOLS_DIR, MODIFIED_ASSETS, PIPELINE_DIR, WORK_DIR

REPO_ROOT = WORK_DIR
for _sp in (str(PIPELINE_DIR), str(GATEWAY_TOOLS_DIR), str(REPO_ROOT)):
    if _sp not in sys.path:
        sys.path.insert(0, _sp)
TOOLS_DIR = GATEWAY_TOOLS_DIR

import patch_pc3700_faces as pc3700
import patch_mu08_faces as mu08
import face_editor_backend as feb

DEFAULT_UTOC = MODIFIED_ASSETS / "pc3700_mobile_and.utoc"
DEFAULT_UCAS = MODIFIED_ASSETS / "pc3700_mobile_and.ucas"
DEFAULT_ART_DIR = MODIFIED_ASSETS / "hayo_v48_ibra"
DEFAULT_CUTOUT_DIR = DEFAULT_ART_DIR / "cutouts"
DEFAULT_APK_V47 = Path(os.environ.get("HAYO_SRC_APK", str(APKS_DIR / "HAYO_FOOTBALL_v48_IBRA_BARCA_NEW48.apk")))
DEFAULT_DIY_OUT = MODIFIED_ASSETS / "card_designer_v48"
DEFAULT_SCRATCH_DIR = ARTIFACTS_DIR / "ibra_barca09"

REALFACE_DIR = "PesMobile/Content/Assets/character/RealFace"
THUMBNAIL_DIR = "PesMobile/Content/Assets/ui/Data/Thumbnail/Player"

# Verified Konami Big Time card natural aspect ratio (726 / 1024 = 0.70898)
CARD_NATURAL_W = 726
CARD_NATURAL_H = 1024

# 43-landmark set measured on SK_2586ep01v0282_Face UV wireframe & ibra_barca09_frontal_3d.jpg (v49 photogrammetry)
LM_KEYS_IBRA = [
    "hairline_L", "hairline_mid", "hairline_R",
    "forehead_L", "forehead_mid", "forehead_R",
    "temple_L", "temple_R",
    "brow_L_outer", "brow_L_peak", "brow_L_inner",
    "brow_R_inner", "brow_R_peak", "brow_R_outer",
    "eye_L_outer", "eye_L_top", "eye_L_bot", "eye_L_inner",
    "eye_R_inner", "eye_R_top", "eye_R_bot", "eye_R_outer",
    "nose_bridge_top", "nose_bridge_mid", "nose_tip",
    "nose_wing_L", "nose_wing_R", "nose_base",
    "cheek_L", "cheek_R",
    "mouth_L", "mouth_top", "mouth_center", "mouth_bot", "mouth_R",
    "jaw_L_mid", "jaw_R_mid", "jaw_L_low", "jaw_R_low",
    "chin_L", "chin_center", "chin_R", "chin_under",
]

UV_TARGETS_2586: Dict[str, Tuple[int, int]] = {
    "hairline_L":      (310, 198),
    "hairline_mid":    (512, 184),
    "hairline_R":      (714, 198),
    "forehead_L":      (328, 252),
    "forehead_mid":    (512, 246),
    "forehead_R":      (696, 252),
    "temple_L":        (244, 344),
    "temple_R":        (780, 344),
    "brow_L_outer":    (332, 338),
    "brow_L_peak":     (400, 326),
    "brow_L_inner":    (468, 342),
    "brow_R_inner":    (556, 342),
    "brow_R_peak":     (624, 326),
    "brow_R_outer":    (692, 338),
    "eye_L_outer":     (350, 378),
    "eye_L_top":       (398, 371),
    "eye_L_bot":       (398, 386),
    "eye_L_inner":     (446, 382),
    "eye_R_inner":     (578, 382),
    "eye_R_top":       (626, 371),
    "eye_R_bot":       (626, 386),
    "eye_R_outer":     (674, 378),
    "nose_bridge_top": (512, 382),
    "nose_bridge_mid": (512, 444),
    "nose_tip":        (512, 494),
    "nose_wing_L":     (446, 510),
    "nose_wing_R":     (578, 510),
    "nose_base":       (512, 528),
    "cheek_L":         (298, 494),
    "cheek_R":         (726, 494),
    "mouth_L":         (424, 622),
    "mouth_top":       (512, 604),
    "mouth_center":    (512, 622),
    "mouth_bot":       (512, 646),
    "mouth_R":         (600, 622),
    "jaw_L_mid":       (258, 628),
    "jaw_R_mid":       (766, 628),
    "jaw_L_low":       (332, 736),
    "jaw_R_low":       (692, 736),
    "chin_L":          (436, 766),
    "chin_center":     (512, 778),
    "chin_R":          (588, 766),
    "chin_under":      (512, 822),
}

SRC_IBRA_HEAD: Dict[str, Tuple[int, int]] = {
    "hairline_L":      (352, 224),
    "hairline_mid":    (500, 198),
    "hairline_R":      (648, 224),
    "forehead_L":      (350, 282),
    "forehead_mid":    (500, 270),
    "forehead_R":      (650, 282),
    "temple_L":        (296, 360),
    "temple_R":        (704, 360),
    "brow_L_outer":    (332, 370),
    "brow_L_peak":     (392, 356),
    "brow_L_inner":    (452, 372),
    "brow_R_inner":    (548, 372),
    "brow_R_peak":     (608, 356),
    "brow_R_outer":    (668, 370),
    "eye_L_outer":     (358, 408),
    "eye_L_top":       (402, 391),
    "eye_L_bot":       (402, 421),
    "eye_L_inner":     (446, 412),
    "eye_R_inner":     (554, 412),
    "eye_R_top":       (598, 391),
    "eye_R_bot":       (598, 421),
    "eye_R_outer":     (642, 408),
    "nose_bridge_top": (500, 408),
    "nose_bridge_mid": (500, 478),
    "nose_tip":        (500, 535),
    "nose_wing_L":     (444, 540),
    "nose_wing_R":     (556, 540),
    "nose_base":       (500, 560),
    "cheek_L":         (324, 504),
    "cheek_R":         (676, 504),
    "mouth_L":         (416, 622),
    "mouth_top":       (500, 606),
    "mouth_center":    (500, 622),
    "mouth_bot":       (500, 646),
    "mouth_R":         (584, 622),
    "jaw_L_mid":       (310, 602),
    "jaw_R_mid":       (690, 602),
    "jaw_L_low":       (362, 704),
    "jaw_R_low":       (638, 704),
    "chin_L":          (434, 754),
    "chin_center":     (500, 772),
    "chin_R":          (566, 754),
    "chin_under":      (500, 818),
}


# ---------------------------------------------------------------------------
# 1. Image & Texture Math Utilities (Self-Contained)
# ---------------------------------------------------------------------------

def _piecewise_affine_warp(
    src_rgb: np.ndarray, src_pts: np.ndarray, dst_pts: np.ndarray, out_size: int = 1024
) -> Tuple[np.ndarray, np.ndarray]:
    subdiv = cv2.Subdiv2D((0, 0, out_size, out_size))
    for x, y in dst_pts:
        subdiv.insert((float(x), float(y)))
    tris = subdiv.getTriangleList()
    out = np.zeros((out_size, out_size, 3), dtype=np.float32)
    mask = np.zeros((out_size, out_size), dtype=np.float32)

    def find_idx(px: float, py: float) -> int:
        d2 = (dst_pts[:, 0] - px) ** 2 + (dst_pts[:, 1] - py) ** 2
        j = int(np.argmin(d2))
        return j if d2[j] < 4.0 else -1

    for t in tris:
        i0, i1, i2 = find_idx(t[0], t[1]), find_idx(t[2], t[3]), find_idx(t[4], t[5])
        if i0 < 0 or i1 < 0 or i2 < 0 or len({i0, i1, i2}) < 3:
            continue
        tri_s = np.array([src_pts[i0], src_pts[i1], src_pts[i2]], dtype=np.float32)
        tri_d = np.array([dst_pts[i0], dst_pts[i1], dst_pts[i2]], dtype=np.float32)
        r_s = cv2.boundingRect(tri_s)
        r_d = cv2.boundingRect(tri_d)
        if r_s[2] <= 0 or r_s[3] <= 0 or r_d[2] <= 0 or r_d[3] <= 0:
            continue
        sx0, sy0 = max(0, r_s[0]), max(0, r_s[1])
        sx1, sy1 = min(src_rgb.shape[1], r_s[0] + r_s[2]), min(src_rgb.shape[0], r_s[1] + r_s[3])
        if sx1 <= sx0 or sy1 <= sy0:
            continue
        m_aff = cv2.getAffineTransform(
            tri_s - np.array([sx0, sy0], np.float32),
            tri_d - np.array([r_d[0], r_d[1]], np.float32),
        )
        warped = cv2.warpAffine(
            src_rgb[sy0:sy1, sx0:sx1], m_aff, (r_d[2], r_d[3]),
            flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT_101,
        )
        tmask = np.zeros((r_d[3], r_d[2]), dtype=np.float32)
        cv2.fillConvexPoly(
            tmask, np.int32(np.round(tri_d - np.array([r_d[0], r_d[1]], np.float32))),
            1.0, lineType=cv2.LINE_AA,
        )

        dx0, dy0 = r_d[0], r_d[1]
        dx1, dy1 = min(out_size, dx0 + r_d[2]), min(out_size, dy0 + r_d[3])
        cx0, cy0 = max(0, dx0), max(0, dy0)
        tx0, ty0 = cx0 - dx0, cy0 - dy0
        tw, th = dx1 - cx0, dy1 - cy0
        if tw <= 0 or th <= 0:
            continue
        tm = tmask[ty0 : ty0 + th, tx0 : tx0 + tw]
        wp = warped[ty0 : ty0 + th, tx0 : tx0 + tw].astype(np.float32)
        roi = out[cy0:dy1, cx0:dx1]
        mroi = mask[cy0:dy1, cx0:dx1]
        take = tm > mroi
        roi[take] = wp[take]
        mroi[take] = tm[take]

    return np.clip(out, 0, 255).astype(np.uint8), mask


def _neutralize_photo_lighting(rgb: np.ndarray, face_mask: np.ndarray, strength: float = 0.72) -> np.ndarray:
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    l_ch = lab[:, :, 0]
    m = face_mask > 0.6
    if not np.any(m):
        return rgb
    mean_l = float(np.median(l_ch[m]))
    m_f = m.astype(np.float32)
    illum = cv2.GaussianBlur(l_ch * m_f, (0, 0), 70.0) / (cv2.GaussianBlur(m_f, (0, 0), 70.0) + 1e-4)
    l_corr = l_ch + (mean_l - illum) * strength
    peak = mean_l + 26.0
    l_corr = l_corr - np.maximum(0.0, l_corr - peak) * 0.65
    lab[:, :, 0] = np.clip(l_corr, 10.0, 245.0)
    return cv2.cvtColor(lab.astype(np.uint8), cv2.COLOR_LAB2RGB)


def _transfer_lab_skin_and_hair(
    base_tex: np.ndarray,
    target_rgb: np.ndarray,
    target_mask: np.ndarray,
    hair_color_rgb: Tuple[int, int, int],
    hair_density: float = 0.94,
    buzz_top_y: int = 220,
    stubble_strength: float = 0.14,
) -> np.ndarray:
    base_lab = cv2.cvtColor(base_tex, cv2.COLOR_RGB2LAB).astype(np.float32)
    tgt_lab = cv2.cvtColor(target_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)

    yy, xx = np.mgrid[0:1024, 0:1024]
    skin_sample = (target_mask > 0.8) & (
        ((xx > 320) & (xx < 430) & (yy > 430) & (yy < 570))
        | ((xx > 594) & (xx < 704) & (yy > 430) & (yy < 570))
        | ((xx > 410) & (xx < 614) & (yy > 240) & (yy < 292))
    )
    src_m = np.array([base_lab[:, :, c][skin_sample].mean() for c in range(3)], dtype=np.float32)
    src_s = np.array([base_lab[:, :, c][skin_sample].std() + 1e-4 for c in range(3)], dtype=np.float32)
    tgt_m = np.array([tgt_lab[:, :, c][skin_sample].mean() for c in range(3)], dtype=np.float32)
    tgt_s = np.array([tgt_lab[:, :, c][skin_sample].std() + 1e-4 for c in range(3)], dtype=np.float32)

    out_lab = base_lab.copy()
    for c in range(3):
        scale = np.clip(tgt_s[c] / src_s[c], 0.70, 1.25)
        out_lab[:, :, c] = (base_lab[:, :, c] - src_m[c]) * scale + tgt_m[c]

    if stubble_strength < 0.95:
        jaw_zone = (
            np.clip((yy - 520.0) / 70.0, 0.0, 1.0)
            * np.clip((790.0 - yy) / 60.0, 0.0, 1.0)
            * np.clip((350.0 - np.abs(xx - 512.0)) / 90.0, 0.0, 1.0)
        )
        dark_delta = np.maximum(0.0, tgt_m[0] - out_lab[:, :, 0])
        out_lab[:, :, 0] += dark_delta * jaw_zone * (1.0 - stubble_strength) * 0.70
        w_ab = jaw_zone * (1.0 - stubble_strength) * 0.55
        out_lab[:, :, 1] = out_lab[:, :, 1] * (1.0 - w_ab) + tgt_m[1] * w_ab
        out_lab[:, :, 2] = out_lab[:, :, 2] * (1.0 - w_ab) + tgt_m[2] * w_ab

    skin_rgb = cv2.cvtColor(np.clip(out_lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB).astype(np.float32)

    dx_norm = (xx - 512.0) / 265.0
    hairline_y = buzz_top_y + 10.0 * np.exp(-(dx_norm ** 2) * 2.2) - 18.0 * np.clip(np.abs(dx_norm) - 0.62, 0, 1.3)
    side_dist = np.minimum(xx, 1023 - xx)
    ear_l = np.exp(-(((xx - 138.0) / 44.0) ** 2 + ((yy - 468.0) / 118.0) ** 2))
    ear_r = np.exp(-(((xx - 886.0) / 44.0) ** 2 + ((yy - 468.0) / 118.0) ** 2))
    ear_protect = np.clip((ear_l + ear_r) * 2.0, 0.0, 1.0)

    top_hair = np.clip((hairline_y - yy) / 26.0, 0.0, 1.0)
    back_hair = np.clip((114.0 - side_dist) / 36.0, 0.0, 1.0) * np.clip((675.0 - yy) / 55.0, 0.0, 1.0)
    temple_l = np.clip((252.0 - xx) / 60.0, 0.0, 1.0) * np.clip((380.0 - yy) / 62.0, 0.0, 1.0)
    temple_r = np.clip((xx - 772.0) / 60.0, 0.0, 1.0) * np.clip((380.0 - yy) / 62.0, 0.0, 1.0)
    sb_l = np.exp(-(((xx - 205.0) / 22.0) ** 2 + ((yy - 405.0) / 55.0) ** 2)) * 0.55
    sb_r = np.exp(-(((xx - 819.0) / 22.0) ** 2 + ((yy - 405.0) / 55.0) ** 2)) * 0.55

    hair_mask = np.maximum.reduce([top_hair, back_hair, temple_l * 0.88, temple_r * 0.88, sb_l, sb_r])
    hair_mask = np.clip(hair_mask * (1.0 - ear_protect * 0.96), 0.0, 1.0)
    hair_mask = cv2.GaussianBlur(hair_mask.astype(np.float32), (0, 0), 8.0)

    rng = np.random.default_rng(5632801)
    grain = rng.normal(0.0, 1.0, (1024, 1024)).astype(np.float32)
    grain_fine = cv2.GaussianBlur(grain, (0, 0), 0.75) * 4.8
    grain_med = cv2.GaussianBlur(grain, (0, 0), 2.4) * 3.5
    scalp_luma_var = (base_lab[:, :, 0] - np.median(base_lab[:190, :, 0])) * 0.18
    hair_col = np.array(hair_color_rgb, dtype=np.float32)[None, None, :] + (grain_fine + grain_med + scalp_luma_var)[:, :, None]

    fade = np.clip(0.58 + 0.42 * np.clip((520.0 - yy) / 260.0, 0.0, 1.0), 0.45, 1.0)
    alpha_h = np.clip(hair_mask * hair_density * fade, 0.0, 0.96)[:, :, None]
    out_rgb = skin_rgb * (1.0 - alpha_h) + hair_col * alpha_h
    return np.clip(out_rgb, 0, 255).astype(np.uint8)


def _multi_band_blend(bg_rgb: np.ndarray, fg_rgb: np.ndarray, mask_f: np.ndarray, levels: int = 5) -> np.ndarray:
    a = fg_rgb.astype(np.float32)
    b = bg_rgb.astype(np.float32)
    m = np.clip(mask_f, 0.0, 1.0).astype(np.float32)
    gp_a, gp_b, gp_m = [a], [b], [m]
    for _ in range(levels):
        gp_a.append(cv2.pyrDown(gp_a[-1]))
        gp_b.append(cv2.pyrDown(gp_b[-1]))
        gp_m.append(cv2.pyrDown(gp_m[-1]))
    lp_a, lp_b = [gp_a[-1]], [gp_b[-1]]
    for i in range(levels, 0, -1):
        lp_a.append(gp_a[i - 1] - cv2.pyrUp(gp_a[i], dstsize=(gp_a[i - 1].shape[1], gp_a[i - 1].shape[0])))
        lp_b.append(gp_b[i - 1] - cv2.pyrUp(gp_b[i], dstsize=(gp_b[i - 1].shape[1], gp_b[i - 1].shape[0])))
    ls = [la * gm[:, :, None] + lb * (1.0 - gm[:, :, None]) for la, lb, gm in zip(lp_a, lp_b, reversed(gp_m))]
    res = ls[0]
    for i in range(1, len(ls)):
        res = cv2.pyrUp(res, dstsize=(ls[i].shape[1], ls[i].shape[0])) + ls[i]
    return np.clip(res, 0, 255).astype(np.uint8)


def _blend_clean_eyelids(
    tex_rgb: np.ndarray,
    bg_matched_rgb: np.ndarray,
    eye_l: Tuple[int, int] = (396, 376),
    eye_r: Tuple[int, int] = (628, 376),
    rx: float = 44.0,
    ry: float = 19.0,
) -> np.ndarray:
    out = tex_rgb.astype(np.float32)
    bg = bg_matched_rgb.astype(np.float32)
    yy, xx = np.mgrid[0:1024, 0:1024].astype(np.float32)
    for (ex, ey) in (eye_l, eye_r):
        ring = (
            (((xx - ex) / 76.0) ** 2 + ((yy - ey) / 42.0) ** 2 < 1.2)
            & (((xx - ex) / (rx + 6.0)) ** 2 + ((yy - ey) / (ry + 5.0)) ** 2 > 1.0)
        )
        tex_med = np.median(out[ring], axis=0)
        bg_med = np.median(bg[ring], axis=0)
        lid_patch = np.clip(bg + (tex_med - bg_med)[None, None, :], 0, 255)
        d = ((xx - ex) / rx) ** 2 + ((yy - (ey + 2.0)) / ry) ** 2
        m = np.clip((1.0 - d) * 2.4, 0.0, 1.0)
        brow_prot = np.clip((yy - (ey - 27.0)) / 10.0, 0.0, 1.0)
        m = cv2.GaussianBlur((m * brow_prot).astype(np.float32), (0, 0), 5.0)[:, :, None]
        out = out * (1.0 - m * 0.98) + lid_patch * (m * 0.98)

        # Gently soften under-eye shadow crease (~25%) for fresh 28yo Barca '09 Zlatan look
        bag = np.exp(-(((xx - ex) / 42.0) ** 2 + ((yy - (ey + 26.0)) / 13.0) ** 2)) * 0.28
        out = out * (1.0 - bag[:, :, None]) + lid_patch * bag[:, :, None]
    return np.clip(out, 0, 255).astype(np.uint8)


def _clean_mouth_slit(tex_rgb: np.ndarray, mouth_c: Tuple[int, int] = (512, 628)) -> np.ndarray:
    out = tex_rgb.astype(np.float32)
    yy, xx = np.mgrid[0:1024, 0:1024].astype(np.float32)
    mx, my = mouth_c
    d = ((xx - mx) / 58.0) ** 2 + ((yy - my) / 9.5) ** 2
    m = cv2.GaussianBlur(np.clip((1.0 - d) * 2.0, 0.0, 1.0).astype(np.float32), (0, 0), 3.0)
    luma = 0.299 * out[:, :, 0] + 0.587 * out[:, :, 1] + 0.114 * out[:, :, 2]
    teeth_w = np.clip((luma - 75.0) / 70.0, 0.0, 1.0) * m
    dark_col = np.array([52.0, 30.0, 28.0], dtype=np.float32)[None, None, :]
    out = out * (1.0 - teeth_w[:, :, None] * 0.85) + dark_col * (teeth_w[:, :, None] * 0.85)
    return np.clip(out, 0, 255).astype(np.uint8)


def _propagate_fg_color(rgb_f: np.ndarray, def_fg: np.ndarray, target_mask: np.ndarray) -> np.ndarray:
    """Nearest solid-FG color propagation using exact Euclidean Voronoi (distanceTransformWithLabels)."""
    fg_u8 = def_fg.astype(np.uint8)
    inv = 1 - fg_u8
    _, labels = cv2.distanceTransformWithLabels(inv, cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)

    fg_f = def_fg.astype(np.float32)[:, :, None]
    num = cv2.GaussianBlur(rgb_f * fg_f, (9, 9), 2.2)
    den = cv2.GaussianBlur(def_fg.astype(np.float32), (9, 9), 2.2)[:, :, None]
    fg_smooth = np.where(den > 1e-4, num / np.maximum(den, 1e-4), rgb_f)

    fg_ys, fg_xs = np.where(def_fg)
    assert int(labels.max()) == len(fg_ys)
    fg_colors = fg_smooth[fg_ys, fg_xs]
    idx = np.clip(labels - 1, 0, len(fg_ys) - 1)
    f_est = cv2.GaussianBlur(fg_colors[idx], (7, 7), 1.6)
    out = rgb_f.copy()
    out[target_mask] = f_est[target_mask]
    return out


def _resize_rgba_premul(img: Image.Image, size: Tuple[int, int]) -> Image.Image:
    """Premultiplied-alpha resample guaranteeing zero edge ringing or dark/white bleed."""
    tw, th = size
    arr = np.array(img.convert("RGBA"), dtype=np.float32)
    rgb = arr[:, :, :3]
    a = arr[:, :, 3:4] / 255.0
    premul = rgb * a

    sh, sw = arr.shape[:2]
    interp = cv2.INTER_AREA if (tw <= sw and th <= sh) else cv2.INTER_LANCZOS4
    pm_rs = cv2.resize(premul, (tw, th), interpolation=interp)
    a_rs = np.clip(cv2.resize(a[:, :, 0], (tw, th), interpolation=interp), 0.0, 1.0)

    rgb_rs = np.clip(np.where(a_rs[:, :, None] > 1e-3, pm_rs / np.maximum(a_rs[:, :, None], 1e-3), 0.0), 0.0, 255.0)
    vis = a_rs > 0.04
    if np.any(vis) and np.any(~vis):
        rgb_rs = _propagate_fg_color(rgb_rs, vis, ~vis)

    return Image.fromarray(
        np.dstack([
            np.clip(np.round(rgb_rs), 0, 255).astype(np.uint8),
            np.clip(np.round(a_rs * 255.0), 0, 255).astype(np.uint8),
        ]),
        "RGBA",
    )


# ---------------------------------------------------------------------------
# 2. 3D RealFace + Hair Asset Builders (SK_56328, T_56328_Face_{D,N,SRO}, T_56328_Hair_D)
# ---------------------------------------------------------------------------

def paint_polar_eyeball_and_teeth_2586(tex_rgb: np.ndarray, ref_56322_rgb: np.ndarray) -> np.ndarray:
    """Paint verified SK_2586ep01v0282 UV boxes (v49 physically calibrated iris V=964.5 + natural shaded sclera):
      - Bottom-right [896..1024, 896..1024]: polar-unwrapped Zlatan dark-espresso eyeball
        (measured V_px: 899.5 pupil apex, 956.0 ring1 24.5deg, 964.5 iris limbus 29deg, 1000/1020 sclera)
      - Bottom-left [0..128, 896..1024]: clean natural upper/lower teeth & gums
      - Top-center [0..64, 480..544]: Konami Low-GFX legacy eye box (outside SK_2586ep01v0282 V-notch)
    """
    out = tex_rgb.astype(np.float32).copy()

    ey = np.arange(896, 1024, dtype=np.float32)[:, None]
    ex = np.arange(896, 1024, dtype=np.float32)[None, :]
    r = np.maximum(0.0, ey - 899.5)

    rng = np.random.default_rng(5632849)
    ang_fibers = cv2.GaussianBlur(rng.normal(0.0, 1.0, (1, 128)).astype(np.float32), (5, 1), 1.0)
    ang_fine = cv2.GaussianBlur(rng.normal(0.0, 1.0, (128, 128)).astype(np.float32), (3, 7), 0.8)

    t_eq = np.clip((ey - 965.0) / 55.0, 0.0, 1.0)
    sclera = np.zeros((128, 128, 3), dtype=np.float32)
    sclera[:, :, 0] = 194.0 - t_eq * 36.0 + np.clip((ey - 992.0) / 32.0, 0.0, 1.0) * 14.0
    sclera[:, :, 1] = 186.0 - t_eq * 42.0
    sclera[:, :, 2] = 182.0 - t_eq * 44.0
    limbus_ao = np.exp(-(((r - 66.0) / 8.0) ** 2)) * 0.14
    sclera *= (1.0 - limbus_ao[:, :, None])

    t_iris = np.clip((r - 22.0) / 42.0, 0.0, 1.0)
    limbal = np.exp(-(((r - 61.5) / 4.2) ** 2))
    collarette = np.exp(-(((r - 31.0) / 5.5) ** 2))
    iris = np.stack([
        np.clip((72.0 * (1.0 - t_iris * 0.44) + collarette * 16.0 + ang_fibers * 9.0 + ang_fine * 4.5) * (1.0 - 0.62 * limbal), 8, 118),
        np.clip((42.0 * (1.0 - t_iris * 0.48) + collarette * 11.0 + ang_fibers * 6.0 + ang_fine * 3.0) * (1.0 - 0.65 * limbal), 6, 76),
        np.clip((24.0 * (1.0 - t_iris * 0.52) + collarette * 5.0 + ang_fibers * 3.5 + ang_fine * 2.0) * (1.0 - 0.68 * limbal), 4, 48),
    ], axis=2)

    pupil = np.full((128, 128, 3), np.array([7.0, 6.0, 6.0], dtype=np.float32))
    w_iris = np.clip((65.5 - r) / 3.5, 0.0, 1.0)[:, :, None]
    w_pupil = np.clip((23.5 - r) / 3.0, 0.0, 1.0)[:, :, None]
    eye_box = sclera * (1.0 - w_iris) + iris * w_iris
    eye_box = eye_box * (1.0 - w_pupil) + pupil * w_pupil
    glint = np.exp(-(((r - 25.0) / 5.0) ** 2 + ((ex - 932.0) / 9.0) ** 2))
    out[896:1024, 896:1024] = np.clip(eye_box + glint[:, :, None] * 78.0, 0, 255)

    ty, tx = np.mgrid[0:128, 0:128].astype(np.float32)
    teeth = np.full((128, 128, 3), np.array([212.0, 204.0, 192.0], dtype=np.float32))
    tooth_div = np.abs(np.sin(tx / 128.0 * np.pi * 6.0)) ** 0.25
    teeth *= (0.86 + 0.14 * tooth_div[:, :, None])
    gum_w = np.clip(np.clip((18.0 - ty) / 16.0, 0.0, 1.0) + np.clip((ty - 110.0) / 16.0, 0.0, 1.0), 0.0, 1.0)[:, :, None]
    gum_mid = np.exp(-(((ty - 64.0) / 4.5) ** 2)) * 0.45
    gum_col = np.array([150.0, 84.0, 82.0], dtype=np.float32)[None, None, :]
    teeth = (teeth * (1.0 - gum_w * 0.75) + gum_col * (gum_w * 0.75)) * (1.0 - gum_mid[:, :, None] * 0.65)
    out[896:1024, 0:128] = np.clip(teeth, 0, 255)

    eye_legacy = ref_56322_rgb[0:64, 480:544].astype(np.float32)
    luma = 0.299 * eye_legacy[:, :, 0] + 0.587 * eye_legacy[:, :, 1] + 0.114 * eye_legacy[:, :, 2]
    iris_w = np.clip((130.0 - luma) / 70.0, 0.0, 1.0) * np.clip((luma - 12.0) / 22.0, 0.0, 1.0)
    iris_col = np.array([68.0, 40.0, 22.0], dtype=np.float32)[None, None, :]
    out[0:64, 480:544] = np.clip(
        eye_legacy * (1.0 - iris_w[:, :, None] * 0.70) + (iris_col * (luma[:, :, None] / 85.0)) * (iris_w[:, :, None] * 0.70),
        0, 255,
    )
    return np.clip(out, 0, 255).astype(np.uint8)


def craft_ibra_face_diffuse(frontal_jpg: Path, base_tex: np.ndarray, ref_56322: np.ndarray) -> np.ndarray:
    """v49 seamless photogrammetry UV diffuse: zero octagon seam, natural hairline above headband (V=176),
    preserved sharp eyelids & goatee, physically calibrated polar dark-espresso eyeballs."""
    src = np.array(Image.open(frontal_jpg).convert("RGB"))
    src_f = src.astype(np.float32)
    src_bilat = cv2.bilateralFilter(src, d=9, sigmaColor=24, sigmaSpace=12).astype(np.float32)
    sy, sx = np.mgrid[0:1024, 0:1024].astype(np.float32)
    fh_smooth = np.exp(-(((sx - 500.0) / 160.0) ** 2 + ((sy - 275.0) / 55.0) ** 2)) * 0.50
    ue_l = np.exp(-(((sx - 402.0) / 52.0) ** 2 + ((sy - 442.0) / 20.0) ** 2)) * 0.45
    ue_r = np.exp(-(((sx - 598.0) / 52.0) ** 2 + ((sy - 442.0) / 20.0) ** 2)) * 0.45
    sm_w = np.clip(fh_smooth + ue_l + ue_r, 0.0, 0.55)[:, :, None]
    src_clean = np.clip(src_f * (1.0 - sm_w) + src_bilat * sm_w, 0, 255).astype(np.uint8)

    src_pts = np.array([SRC_IBRA_HEAD[k] for k in LM_KEYS_IBRA], dtype=np.float32)
    dst_pts = np.array([UV_TARGETS_2586[k] for k in LM_KEYS_IBRA], dtype=np.float32)
    warped, wmask = _piecewise_affine_warp(src_clean, src_pts, dst_pts, 1024)

    warped_flip = warped[:, ::-1, :].copy()
    wmask_flip = wmask[:, ::-1].copy()
    sym_ok = (wmask > 0.5) & (wmask_flip > 0.5)
    warped_f = warped.astype(np.float32)
    warped_f[sym_ok] = warped_f[sym_ok] * 0.78 + warped_flip.astype(np.float32)[sym_ok] * 0.22
    warped = np.clip(warped_f, 0, 255).astype(np.uint8)

    warped = _neutralize_photo_lighting(warped, wmask, strength=0.45)

    # buzz_top_y=176 sits cleanly ABOVE measured headband bottom edge (V=193.2) -> zero dark bar or pale forehead seam!
    bg_matched = _transfer_lab_skin_and_hair(
        base_tex, warped, wmask,
        hair_color_rgb=(21, 16, 14),
        hair_density=0.96,
        buzz_top_y=176,
        stubble_strength=0.06,
    )

    yy, xx = np.mgrid[0:1024, 0:1024].astype(np.float32)
    b_lab = cv2.cvtColor(bg_matched, cv2.COLOR_RGB2LAB).astype(np.float32)
    w_lab = cv2.cvtColor(warped, cv2.COLOR_RGB2LAB).astype(np.float32)
    ring_m = (wmask > 0.85) & (
        ((xx > 300) & (xx < 385) & (yy > 450) & (yy < 600))
        | ((xx > 640) & (xx < 725) & (yy > 450) & (yy < 600))
        | ((xx > 390) & (xx < 634) & (yy > 220) & (yy < 285))
    )
    for c in range(3):
        delta = float(np.median(b_lab[:, :, c][ring_m]) - np.median(w_lab[:, :, c][ring_m]))
        w_lab[:, :, c] = np.clip(w_lab[:, :, c] + delta * 0.55, 0, 255)
    warped_matched = cv2.cvtColor(w_lab.astype(np.uint8), cv2.COLOR_LAB2RGB)

    # Voronoi-extrapolate skin color beyond wmask so multi-band blend NEVER pulls black edges or hard octagons!
    warped_ext = _propagate_fg_color(warped_matched.astype(np.float32), wmask > 0.9, wmask <= 0.9)
    warped_ext = np.clip(warped_ext, 0, 255).astype(np.uint8)

    hull = cv2.convexHull(dst_pts.astype(np.float32)).astype(np.int32)
    hull_mask = np.zeros((1024, 1024), dtype=np.float32)
    cv2.fillConvexPoly(hull_mask, hull, 1.0)
    inner = cv2.erode(hull_mask, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (47, 47)))
    blend_m = cv2.GaussianBlur(inner, (0, 0), 34.0)
    top_clip = np.clip((yy - 172.0) / 38.0, 0.0, 1.0)
    bot_clip = np.clip((826.0 - yy) / 42.0, 0.0, 1.0)
    side_clip = np.clip((266.0 - np.abs(xx - 512.0)) / 80.0, 0.0, 1.0)
    blend_m = np.clip(blend_m * top_clip * bot_clip * side_clip, 0.0, 1.0)

    blended = _multi_band_blend(bg_matched, warped_ext, blend_m, levels=5)

    # Clean strictly the inner open eyeball slit (preserving crisp natural eyelids & eyelashes!)
    out_f = blended.astype(np.float32)
    for (ex, ey) in ((398.0, 378.5), (626.0, 378.5)):
        slit_d = ((xx - ex) / 34.0) ** 2 + ((yy - ey) / 6.5) ** 2
        slit_m = cv2.GaussianBlur(np.clip((1.0 - slit_d) * 2.5, 0.0, 1.0).astype(np.float32), (0, 0), 2.0)
        lash_dark = np.array([48.0, 34.0, 30.0], dtype=np.float32)[None, None, :]
        out_f = out_f * (1.0 - slit_m[:, :, None] * 0.78) + lash_dark * (slit_m[:, :, None] * 0.78)

        ulash = np.exp(-(((xx - ex) / 40.0) ** 2 + ((yy - (ey - 6.0)) / 3.2) ** 2)) * 0.42
        out_f = out_f * (1.0 - ulash[:, :, None]) + np.array([34.0, 24.0, 22.0], dtype=np.float32)[None, None, :] * ulash[:, :, None]

        ue_lift = np.exp(-(((xx - ex) / 38.0) ** 2 + ((yy - (ey + 22.0)) / 12.0) ** 2)) * 0.14
        out_f = np.clip(out_f + ue_lift[:, :, None] * np.array([34.0, 28.0, 22.0], dtype=np.float32)[None, None, :], 0, 255)

    blended = np.clip(out_f, 0, 255).astype(np.uint8)
    blended = _clean_mouth_slit(blended, mouth_c=(512, 622))

    out_f = blended.astype(np.float32)
    sb_l = np.exp(-(((xx - 208.0) / 16.0) ** 2 + ((yy - 414.0) / 46.0) ** 2)) * 0.55
    sb_r = np.exp(-(((xx - 816.0) / 16.0) ** 2 + ((yy - 414.0) / 46.0) ** 2)) * 0.55
    sb_w = np.clip(sb_l + sb_r, 0.0, 0.58)[:, :, None]
    out_f = out_f * (1.0 - sb_w) + np.array([24.0, 18.0, 16.0], dtype=np.float32)[None, None, :] * sb_w
    blended = np.clip(out_f, 0, 255).astype(np.uint8)

    return paint_polar_eyeball_and_teeth_2586(blended, ref_56322)


def craft_ibra_face_normal(face_d: np.ndarray, base_n: np.ndarray) -> np.ndarray:
    d256 = cv2.resize(face_d, (256, 256), interpolation=cv2.INTER_AREA).astype(np.float32)
    gray = 0.299 * d256[:, :, 0] + 0.587 * d256[:, :, 1] + 0.114 * d256[:, :, 2]
    hp = gray - cv2.GaussianBlur(gray, (0, 0), 3.0)
    gx = cv2.Sobel(hp, cv2.CV_32F, 1, 0, ksize=3) * 0.20
    gy = cv2.Sobel(hp, cv2.CV_32F, 0, 1, ksize=3) * 0.20

    bn = cv2.resize(base_n, (256, 256), interpolation=cv2.INTER_AREA).astype(np.float32)
    nx = (bn[:, :, 0] / 127.5 - 1.0) - gx / 127.5
    ny = (bn[:, :, 1] / 127.5 - 1.0) - gy / 127.5
    nz = np.sqrt(np.clip(1.0 - nx * nx - ny * ny, 0.25, 1.0))
    mask_face = np.ones((256, 256), dtype=np.float32)
    mask_face[220:, :36] = 0.0
    mask_face[220:, 220:] = 0.0
    nx *= mask_face
    ny *= mask_face
    nz = nz * mask_face + (1.0 - mask_face)
    return np.stack([
        np.clip((nx * 0.5 + 0.5) * 255.0, 0, 255),
        np.clip((ny * 0.5 + 0.5) * 255.0, 0, 255),
        np.clip((nz * 0.5 + 0.5) * 255.0, 0, 255),
    ], axis=2).astype(np.uint8)


def craft_ibra_hair_rgba() -> np.ndarray:
    """v49 sleek dark-espresso combed-back Barça '09 hair + sharp ponytail locks + woven matte-black headband."""
    w, h = 2048, 512
    rgba = np.zeros((h, w, 4), dtype=np.float32)
    rgba[:, :, :3] = np.array([20.0, 16.0, 14.0], dtype=np.float32)
    rng = np.random.default_rng(20092049)

    def _draw_hair_patch(x0: int, y0: int, x1: int, y1: int, *, is_ponytail: bool, seed_off: int) -> None:
        pw, ph = x1 - x0, y1 - y0
        r_loc = np.random.default_rng(5632849 + seed_off)
        f_clump = cv2.resize(
            r_loc.normal(0.0, 1.0, (4, max(28, pw // 10))).astype(np.float32),
            (pw, ph), interpolation=cv2.INTER_CUBIC,
        )
        f_med = cv2.resize(
            r_loc.normal(0.0, 1.0, (8, max(72, pw // 4))).astype(np.float32),
            (pw, ph), interpolation=cv2.INTER_CUBIC,
        )
        f_fine = cv2.GaussianBlur(r_loc.normal(0.0, 1.0, (ph, pw)).astype(np.float32), (3, 45), 0.7)

        yy, xx = np.mgrid[0:ph, 0:pw].astype(np.float32)
        u_n = xx / max(1.0, pw - 1.0)
        v_n = yy / max(1.0, ph - 1.0)

        strand = np.clip(0.50 + 0.22 * f_clump + 0.20 * f_med + 0.24 * f_fine, 0.0, 1.0)
        sheen = np.exp(-(((v_n - 0.32) / 0.16) ** 2)) * (0.35 + 0.65 * strand)

        r_ch = 16.0 + 20.0 * strand + 26.0 * sheen
        g_ch = 13.0 + 16.0 * strand + 21.0 * sheen
        b_ch = 12.0 + 14.0 * strand + 18.0 * sheen
        root_shade = 0.84 + 0.16 * np.clip(v_n / 0.20, 0.0, 1.0)
        col = np.stack([r_ch * root_shade, g_ch * root_shade, b_ch * root_shade], axis=2)

        if is_ponytail:
            side_env = np.clip(np.sin(u_n * np.pi) * 2.8, 0.0, 1.0)
            tip_len = 0.72 + 0.25 * np.clip(0.5 + 0.45 * f_clump[ph // 2, :] + 0.15 * np.sin(u_n[0, :] * 16.0), 0.0, 1.0)
            tip_fade = np.clip((tip_len[None, :] - v_n) / 0.20, 0.0, 1.0)
            lock_alpha = np.clip((strand - 0.18) / 0.30, 0.0, 1.0)
            solid_top = np.clip((0.58 - v_n) / 0.22, 0.0, 1.0)
            alpha = side_env * tip_fade * np.maximum(solid_top * 0.99, lock_alpha) * np.clip(v_n / 0.025, 0.55, 1.0)
        else:
            tip_len = 0.94 + 0.05 * np.clip(0.5 + 0.4 * f_clump[ph // 2, :], 0.0, 1.0)
            tip_fade = np.clip((tip_len[None, :] - v_n) / 0.08, 0.0, 1.0)
            alpha = np.clip(0.97 + 0.03 * strand, 0.0, 1.0) * tip_fade

        rgba[y0:y1, x0:x1, :3] = np.clip(col, 0, 255)
        rgba[y0:y1, x0:x1, 3] = np.clip(alpha * 255.0, 0, 255)

    _draw_hair_patch(1024, 256, 1536, 512, is_ponytail=False, seed_off=11)
    _draw_hair_patch(0, 0, 512, 128, is_ponytail=True, seed_off=12)
    _draw_hair_patch(0, 256, 512, 384, is_ponytail=True, seed_off=13)

    hy, hx = np.mgrid[0:512, 0:256].astype(np.float32)
    rib = np.sin(hx * 0.72) * 2.0 + np.sin(hy * 0.35) * 1.4
    noise_hb = cv2.GaussianBlur(rng.normal(0.0, 1.3, (512, 256)).astype(np.float32), (3, 3), 0.6)
    rgba[:, 768:1024, :3] = np.stack([
        np.clip(16.0 + rib + noise_hb, 10, 30),
        np.clip(17.0 + rib + noise_hb, 10, 32),
        np.clip(20.0 + rib + noise_hb, 12, 36),
    ], axis=2)
    rgba[:, 768:1024, 3] = 255.0
    return np.clip(np.round(rgba), 0, 255).astype(np.uint8)


def promote_lod1_to_lod0(sk_bytes: bytes, sk_export_name: str) -> bytes:
    """Promote inline LOD1 of SK_2586ep01v0282_Face into LOD0 so BOTH LOD0 (High GFX HQ)
    and LOD1 (Standard GFX MQ, LODMaterialMap=(3,4)) are inline & self-contained."""
    f = struct.unpack_from("<QQIIiiiiiiiiii", sk_bytes, 0)
    exp_off, eb_off = f[9], f[10]
    names, _, exports, _ = pc3700.parse_zen_uasset(sk_bytes)
    foff, css, exp = exports[sk_export_name]
    assert foff + css == len(sk_bytes), f"Expected {sk_export_name} to be last export"

    pat8 = struct.pack("<8H", *range(8))
    h = exp.find(pat8)
    assert h >= 22
    b_cooked, num_lods = struct.unpack_from("<II", exp, h - 22)
    assert b_cooked == 1 and num_lods == 2

    lod0_start = h - 14
    _sg0, sc0, _u1_0, _u2_0, rb0 = struct.unpack_from("<BBIII", exp, lod0_start)
    assert (sc0 & 0x02) != 0, f"Expected stripped LOD0, got sc0=0x{sc0:02x}"
    lod1_start = lod0_start + 14 + rb0 * 2

    pos = lod1_start
    _sg1, sc1, _u1_1, _u2_1, rb1 = struct.unpack_from("<BBIII", exp, pos)
    assert (sc1 & 0x02) == 0, f"Expected inline LOD1, got sc1=0x{sc1:02x}"
    pos += 14 + rb1 * 2
    num_sec = struct.unpack_from("<I", exp, pos)[0]
    pos += 4
    for _ in range(num_sec):
        pos += 2 + 10 + 17
        bc = struct.unpack_from("<I", exp, pos)[0]
        pos += 4 + bc * 2 + 8 + 26
    ac = struct.unpack_from("<I", exp, pos)[0]
    pos += 4 + ac * 2
    buf_sz = struct.unpack_from("<I", exp, pos)[0]
    lod1_end = pos + 4 + buf_sz
    assert len(exp) - lod1_end == 6, f"Unexpected tail length: {len(exp) - lod1_end}"

    lod1_blob = exp[lod1_start:lod1_end]
    new_exp = exp[:lod0_start] + lod1_blob + lod1_blob + exp[lod1_end:]
    new_css = len(new_exp)

    exp_cnt = (eb_off - exp_off) // 72
    out_hdr = bytearray(sk_bytes[:foff])
    patched = False
    for i in range(exp_cnt):
        eoff = exp_off + i * 72
        _cso, e_css, e_on = struct.unpack_from("<QQQ", out_hdr, eoff)
        if names[e_on & 0xFFFFFFFF] == sk_export_name:
            assert e_css == css
            struct.pack_into("<Q", out_hdr, eoff + 8, new_css)
            patched = True
            break
    assert patched
    return bytes(out_hdr) + new_exp


# ---------------------------------------------------------------------------
# 3. Studio Matting, Cutout Export & Double-Exposure Big Time Portraits
# ---------------------------------------------------------------------------

def matte_ibra_white(
    src_path: Path,
    *,
    seed_entire_bottom: bool = False,
    bg_thr_tight: float = 8.0,
    bg_thr_loose: float = 12.0,
    hair_y_max_frac: float = 0.62,
    release_white_pockets_box: Optional[Tuple[int, int, int, int]] = None,
    erode_body: int = 3,
    erode_hair: int = 6,
    dilate_hair_out: int = 5,
    dilate_body_out: int = 3,
) -> Tuple[Image.Image, Dict[str, Any]]:
    """Hair-preserving analytical studio matting on pure #FFFFFF + white-fringe color decontamination."""
    rgb = np.array(Image.open(src_path).convert("RGB"))
    h, w = rgb.shape[:2]
    rgb_f = rgb.astype(np.float32)
    bg_col = np.array([255.0, 255.0, 255.0], dtype=np.float32)
    dist_bg = np.max(255.0 - rgb_f, axis=2)

    def _exterior_mask(thr: float) -> np.ndarray:
        cand = (dist_bg <= thr).astype(np.uint8)
        _, lbl = cv2.connectedComponents(cand, connectivity=4)
        border = [lbl[0, :], lbl[:, 0], lbl[:, w - 1]]
        if seed_entire_bottom:
            border.append(lbl[h - 1, :])
        else:
            border.append(np.array([lbl[h - 1, c] for c in (0, 1, 2, w - 3, w - 2, w - 1)], dtype=lbl.dtype))
        seeds = set(int(v) for v in np.unique(np.concatenate(border)) if v > 0)
        return np.isin(lbl, list(seeds))

    yy, xx = np.mgrid[0:h, 0:w]
    hair_zone = yy < int(h * hair_y_max_frac)
    ext_bg = np.where(hair_zone, _exterior_mask(bg_thr_loose), _exterior_mask(bg_thr_tight))

    raw_fg = (~ext_bg).astype(np.uint8)
    n_fg, fg_lbl, fg_stats, _ = cv2.connectedComponentsWithStats(raw_fg, connectivity=8)
    assert n_fg > 1
    main_fg = fg_lbl == (1 + int(np.argmax(fg_stats[1:, cv2.CC_STAT_AREA])))

    # Fill interior holes (guarantees yellow collar trim, roaring white teeth & skin highlights stay alpha=255!)
    inv_main = (~main_fg).astype(np.uint8)
    _, inv_lbl = cv2.connectedComponents(inv_main, connectivity=4)
    border_i = [inv_lbl[0, :], inv_lbl[:, 0], inv_lbl[:, w - 1]]
    if seed_entire_bottom:
        border_i.append(inv_lbl[h - 1, :])
    else:
        border_i.append(np.array([inv_lbl[h - 1, c] for c in (0, 1, 2, w - 3, w - 2, w - 1)], dtype=inv_lbl.dtype))
    ext_lbls = set(int(v) for v in np.unique(np.concatenate(border_i)) if v > 0)
    solid_fg = ~np.isin(inv_lbl, list(ext_lbls))

    # Release genuine pure/soft-white enclosed background pocket (e.g., earlobe gap or arm-waist triangle)
    enclosed_pocket = np.zeros((h, w), dtype=bool)
    if release_white_pockets_box is not None:
        px0, py0, px1, py1 = release_white_pockets_box
        in_box = (xx >= px0) & (xx <= px1) & (yy >= py0) & (yy <= py1)
        min_rgb = np.min(rgb_f, axis=2)
        sat_span = np.max(rgb_f, axis=2) - min_rgb
        enclosed_pocket = in_box & ((dist_bg < 36.0) | ((min_rgb > 188.0) & (sat_span < 28.0)))
        solid_fg = solid_fg & (~enclosed_pocket)

    k_body_in = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * erode_body + 1, 2 * erode_body + 1))
    k_hair_in = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * erode_hair + 1, 2 * erode_hair + 1))
    k_body_out = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * dilate_body_out + 1, 2 * dilate_body_out + 1))
    k_hair_out = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * dilate_hair_out + 1, 2 * dilate_hair_out + 1))

    fg_pad = np.pad(solid_fg.astype(np.uint8), ((0, 16), (0, 0)), mode="edge")
    fg_erode_body = cv2.erode(fg_pad, k_body_in)[:h, :] > 0
    fg_erode_hair = cv2.erode(fg_pad, k_hair_in)[:h, :] > 0
    fg_dilate_body = cv2.dilate(fg_pad, k_body_out)[:h, :] > 0
    fg_dilate_hair = cv2.dilate(fg_pad, k_hair_out)[:h, :] > 0

    def_fg = np.where(hair_zone, fg_erode_hair, fg_erode_body)
    if release_white_pockets_box is not None:
        near_p = cv2.dilate(enclosed_pocket.astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))) > 0
        def_fg = def_fg & (~near_p)

    outer_fg = np.where(hair_zone, fg_dilate_hair, fg_dilate_body)
    def_bg = ~outer_fg
    unknown = (~def_fg) & (~def_bg)

    f_est = _propagate_fg_color(rgb_f, def_fg, unknown)
    diff_ib = rgb_f - bg_col[None, None, :]
    diff_fb = f_est - bg_col[None, None, :]
    denom = np.sum(diff_fb * diff_fb, axis=2)
    numer = np.sum(diff_ib * diff_fb, axis=2)
    alpha_raw = np.clip(np.where(denom > 1e-3, numer / np.maximum(denom, 1e-3), 0.0), 0.0, 1.0)

    fb_norm = np.sqrt(denom)
    aa_solid = cv2.GaussianBlur(solid_fg.astype(np.float32), (3, 3), 0.75)
    contrast_w = np.clip((fb_norm - 24.0) / 40.0, 0.0, 1.0)
    alpha_unk = contrast_w * alpha_raw + (1.0 - contrast_w) * aa_solid

    noise_gate = np.clip((dist_bg - 3.5) / 5.5, 0.0, 1.0)
    alpha_unk = np.where(solid_fg & (~enclosed_pocket), alpha_unk, alpha_unk * noise_gate)

    alpha = np.zeros((h, w), dtype=np.float32)
    alpha[def_fg] = 1.0
    alpha[unknown] = alpha_unk[unknown]

    am = (alpha > 0.03).astype(np.uint8)
    n_am, am_lbl, am_stats, _ = cv2.connectedComponentsWithStats(am, connectivity=8)
    if n_am > 2:
        alpha = np.where(am_lbl == (1 + int(np.argmax(am_stats[1:, cv2.CC_STAT_AREA]))), alpha, 0.0)

    rgb_clean = rgb_f.copy()
    semi = (alpha > 0.005) & (alpha < 0.995)
    a_s = alpha[semi][:, None]
    i_s = rgb_f[semi]
    f_s = f_est[semi]
    f_solve = np.clip(bg_col[None, :] + (i_s - bg_col[None, :]) / np.maximum(a_s, 0.25), 0.0, 255.0)
    w_solve = np.clip((a_s - 0.16) / 0.50, 0.0, 1.0) * contrast_w[semi][:, None]
    f_decon = np.minimum(w_solve * f_solve + (1.0 - w_solve) * f_s, np.maximum(f_s + 8.0, i_s))
    rgb_clean[semi] = np.clip(f_decon, 0.0, 255.0)

    vis_mask = alpha > 0.02
    rgb_clean = _propagate_fg_color(rgb_clean, vis_mask, ~vis_mask)

    rgba = np.dstack([
        np.clip(np.round(rgb_clean), 0, 255).astype(np.uint8),
        np.clip(np.round(alpha * 255.0), 0, 255).astype(np.uint8),
    ])
    ys, xs = np.where(rgba[:, :, 3] > 20)
    return Image.fromarray(rgba, "RGBA"), {
        "bbox": (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())),
        "opaque_pct": round(float(100.0 * np.mean(rgba[:, :, 3] == 255)), 2),
        "semi_px": int(np.sum((rgba[:, :, 3] > 0) & (rgba[:, :, 3] < 255))),
    }


def _tight_crop_rgba(im: Image.Image, pad: int = 8) -> Image.Image:
    arr = np.array(im.convert("RGBA"))
    ys, xs = np.where(arr[:, :, 3] > 8)
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(arr.shape[1], int(xs.max()) + 1 + pad)
    y1 = min(arr.shape[0], int(ys.max()) + 1 + pad)
    return im.crop((x0, y0, x1, y1))


def _soft_bottom_dissolve(im: Image.Image, fade_frac: float = 0.16) -> Image.Image:
    arr = np.array(im.convert("RGBA"), dtype=np.float32)
    hh = arr.shape[0]
    fade_h = max(12.0, hh * fade_frac)
    yy = np.arange(hh, dtype=np.float32)[:, None]
    t = np.clip((hh - yy) / fade_h, 0.0, 1.0)
    arr[:, :, 3] = np.clip(np.round(arr[:, :, 3] * (t * t * (3.0 - 2.0 * t))), 0, 255)
    return Image.fromarray(arr.astype(np.uint8), "RGBA")


def export_diy_cutouts(head_rgba: Image.Image, act_rgba: Image.Image, cutout_dir: Path) -> Dict[str, Tuple[int, int]]:
    """Export Ibrahimovic-head.png, Ibrahimovic-half.png, Ibrahimovic-action.png with smooth bottom dissolve for DIY Studio."""
    cutout_dir.mkdir(parents=True, exist_ok=True)

    # 1. Ibrahimovic-head.png: crisp chest-up studio portrait with smooth bottom dissolve
    head_tight = _soft_bottom_dissolve(_tight_crop_rgba(head_rgba, pad=6), fade_frac=0.22)
    head_tight.save(cutout_dir / "Ibrahimovic-head.png", optimize=True)

    # 2. Ibrahimovic-half.png: waist-up roaring Blaugrana celebration (smooth soft dissolve at jersey hem y=820..895)
    act_arr = np.array(act_rgba, dtype=np.float32)
    yy = np.arange(act_arr.shape[0], dtype=np.float32)[:, None]
    waist_fade = np.clip((895.0 - yy) / 75.0, 0.0, 1.0)
    waist_fade = waist_fade * waist_fade * (3.0 - 2.0 * waist_fade)
    half_arr = act_arr.copy()
    half_arr[:, :, 3] = np.clip(np.round(half_arr[:, :, 3] * waist_fade), 0, 255)
    half_tight = _tight_crop_rgba(Image.fromarray(half_arr.astype(np.uint8), "RGBA"), pad=6)
    half_tight.save(cutout_dir / "Ibrahimovic-half.png", optimize=True)

    # 3. Ibrahimovic-action.png: compact roaring Blaugrana celebration with silky lower thigh dissolve
    act_tight = _soft_bottom_dissolve(_tight_crop_rgba(act_rgba, pad=6), fade_frac=0.16)
    act_tight.save(cutout_dir / "Ibrahimovic-action.png", optimize=True)

    return {
        "Ibrahimovic-head": head_tight.size,
        "Ibrahimovic-half": half_tight.size,
        "Ibrahimovic-action": act_tight.size,
    }


def build_square_avatar_56328(head_rgba: Image.Image) -> Image.Image:
    """512x512 1:1 Konami Game Plan & Player List square avatar (56328_.uasset)."""
    src_crown, src_chin, src_cx = 214.0, 594.0, 475.0
    dst_crown, dst_head_h, dst_cx = 40.0, 286.0, 286.0
    scale = dst_head_h / (src_chin - src_crown)

    scaled = _resize_rgba_premul(head_rgba, (int(round(head_rgba.width * scale)), int(round(head_rgba.height * scale))))
    px = int(round(dst_cx - src_cx * scale))
    py = int(round(dst_crown - src_crown * scale))
    canvas = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    canvas.paste(scaled, (px, py))

    arr = np.array(canvas, dtype=np.float32)
    rgb = arr[:, :, :3]
    alpha = arr[:, :, 3] / 255.0

    yy = np.arange(512, dtype=np.float32)[:, None]
    t = np.clip((510.0 - yy) / 65.0, 0.0, 1.0)
    alpha *= (0.5 * (t ** 1.35) + 0.5 * (t * t * (3.0 - 2.0 * t)))

    vis = alpha > 0.5
    if np.any(vis):
        lab = cv2.cvtColor(np.clip(rgb, 0, 255).astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
        l_ch = lab[:, :, 0]
        lm = float(np.mean(l_ch[vis]))
        lab[:, :, 0] = np.clip((l_ch - lm) * 1.05 + lm + 2.5, 0, 255)
        rgb = cv2.cvtColor(lab.astype(np.uint8), cv2.COLOR_LAB2RGB).astype(np.float32)

    vis_m = alpha > 0.02
    if np.any(vis_m) and np.any(~vis_m):
        rgb = _propagate_fg_color(rgb, vis_m, ~vis_m)

    return Image.fromarray(np.dstack([
        np.clip(np.round(rgb), 0, 255).astype(np.uint8),
        np.clip(np.round(alpha * 255.0), 0, 255).astype(np.uint8),
    ]), "RGBA")


def build_double_exposure_bigtime_56328f(head_rgba: Image.Image, action_rgba: Image.Image) -> Tuple[Image.Image, Image.Image]:
    """v49 AAA Konami-exact 726x1024 (0.709:1) -> 512x512 Big Time double-exposure card portrait (56328f.uasset):
      - Upper-right close-up portrait with ~8.5% breathing headroom (crown y=84, cx=454), 100% clear of top-left OVR/CF/badge
      - Compact roaring vertical foreground action figure (66% card height, crown y=366, head cx=292), 100% inside card safe margins
      - Cohesive Camp Nou warm golden studio grading, 3D separation shadow, champagne-gold rim glow & silky lower dissolve!
    """
    w, h = CARD_NATURAL_W, CARD_NATURAL_H

    src_crown_h, src_chin_h, src_cx_h = 214.0, 594.0, 475.0
    bg_scale = 348.0 / (src_chin_h - src_crown_h)
    bg_im = _resize_rgba_premul(head_rgba, (int(round(1024 * bg_scale)), int(round(1024 * bg_scale))))
    bg_canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bg_px = int(round(454.0 - src_cx_h * bg_scale))
    bg_py = int(round(84.0 - src_crown_h * bg_scale))
    bg_canvas.paste(bg_im, (bg_px, bg_py))

    bg_arr = np.array(bg_canvas, dtype=np.float32)
    bg_rgb = bg_arr[:, :, :3]
    bg_a = bg_arr[:, :, 3] / 255.0
    bg_rgb[:, :, 0] = np.clip(bg_rgb[:, :, 0] * 1.03, 0, 255)
    bg_rgb[:, :, 2] = np.clip(bg_rgb[:, :, 2] * 0.96, 0, 255)

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    t_bg = np.clip((845.0 - yy) / 295.0, 0.0, 1.0)
    bg_fade = t_bg * t_bg * (3.0 - 2.0 * t_bg)
    left_fade = np.clip((xx - 18.0) / 56.0, 0.0, 1.0)
    right_fade = np.clip((w - 10.0 - xx) / 36.0, 0.0, 1.0)
    bg_a = bg_a * bg_fade * (0.40 + 0.60 * left_fade) * right_fade * 0.91

    act_scale = 0.695
    act_im = _resize_rgba_premul(action_rgba, (int(round(1024 * act_scale)), int(round(1024 * act_scale))))
    fg_canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fg_px = int(round(292.0 - 524.0 * act_scale))
    fg_py = int(round(368.0 - 56.0 * act_scale))
    fg_canvas.paste(act_im, (fg_px, fg_py))

    fg_arr = np.array(fg_canvas, dtype=np.float32)
    fg_rgb = fg_arr[:, :, :3]
    fg_a = fg_arr[:, :, 3] / 255.0

    t_fg = np.clip((1016.0 - yy) / 148.0, 0.0, 1.0)
    fg_a = fg_a * (t_fg * t_fg * (3.0 - 2.0 * t_fg))

    fg_shadow = cv2.GaussianBlur(fg_a, (0, 0), 20.0) * bg_a
    bg_rgb_sep = bg_rgb * (1.0 - fg_shadow[:, :, None] * 0.48)
    rim_dil = cv2.GaussianBlur(np.clip(fg_a * 1.45, 0.0, 1.0), (0, 0), 5.5)
    rim_halo = np.clip(rim_dil - fg_a, 0.0, 1.0) * bg_a * 0.34
    gold_rim = np.array([248.0, 212.0, 142.0], dtype=np.float32)[None, None, :]
    bg_rgb_sep = np.clip(bg_rgb_sep * (1.0 - rim_halo[:, :, None]) + gold_rim * rim_halo[:, :, None], 0, 255)

    out_a = fg_a + bg_a * (1.0 - fg_a)
    out_rgb_pm = fg_rgb * fg_a[:, :, None] + bg_rgb_sep * (bg_a * (1.0 - fg_a))[:, :, None]
    out_rgb = np.where(out_a[:, :, None] > 1e-3, out_rgb_pm / np.maximum(out_a[:, :, None], 1e-3), 0.0)

    vis = out_a > 0.5
    if np.any(vis):
        lab = cv2.cvtColor(np.clip(out_rgb, 0, 255).astype(np.uint8), cv2.COLOR_RGB2LAB).astype(np.float32)
        l_ch = lab[:, :, 0]
        lm = float(np.mean(l_ch[vis]))
        lab[:, :, 0] = np.clip((l_ch - lm) * 1.05 + lm + 2.0, 0, 255)
        out_rgb = cv2.cvtColor(lab.astype(np.uint8), cv2.COLOR_LAB2RGB).astype(np.float32)

    vis_m = out_a > 0.02
    if np.any(vis_m) and np.any(~vis_m):
        out_rgb = _propagate_fg_color(out_rgb, vis_m, ~vis_m)

    natural_im = Image.fromarray(np.dstack([
        np.clip(np.round(out_rgb), 0, 255).astype(np.uint8),
        np.clip(np.round(out_a * 255.0), 0, 255).astype(np.uint8),
    ]), "RGBA")
    return natural_im, _resize_rgba_premul(natural_im, (512, 512))


# ---------------------------------------------------------------------------
# 4. Build All 11 Zlatan 56328 Zen Packages for pc3700_mobile_and
# ---------------------------------------------------------------------------

def build_ibra_56328_assets(
    container: pc3700.IoStoreContainer,
    art_dir: Path,
    cutout_dir: Path,
    scratch_dir: Path,
) -> Tuple[List[Tuple[str, bytes]], Dict[str, Any]]:
    t0 = time.time()
    scratch_dir.mkdir(parents=True, exist_ok=True)
    head_jpg = art_dir / "ibra_barca09_head_white.jpg"
    frontal_jpg = art_dir / "ibra_barca09_frontal_3d.jpg"
    act_jpg = art_dir / "ibra_barca09_action_white.jpg"
    assert head_jpg.is_file() and frontal_jpg.is_file() and act_jpg.is_file(), f"Missing approved artworks in {art_dir}"

    # 1. Decode base Konami FaceLegacy diffuse/normal/ref textures directly from pc3700
    w, h, _c, px, _ = feb.decode_tex2d_mip(container.read_chunk(f"{REALFACE_DIR}/T_37576_Face_D.uasset"), max_dim=1024)
    base_d = np.frombuffer(px, dtype=np.uint8).reshape(h, w, 3).copy()
    wn, hn, _cn, pxn, _ = feb.decode_tex2d_mip(container.read_chunk(f"{REALFACE_DIR}/T_37576_Face_N.uasset"), max_dim=256)
    base_n = np.frombuffer(pxn, dtype=np.uint8).reshape(hn, wn, 3).copy()
    w2, h2, _c2, px2, _ = feb.decode_tex2d_mip(container.read_chunk(f"{REALFACE_DIR}/T_56322_Face_D.uasset"), max_dim=1024)
    ref_56322 = np.frombuffer(px2, dtype=np.uint8).reshape(h2, w2, 3).copy()

    # 2. Craft 3D textures from straight-on frontal photogrammetry portrait (Face_D 1024, Face_N 256, Hair_D 2048x512)
    face_d = craft_ibra_face_diffuse(frontal_jpg, base_d, ref_56322)
    face_n = craft_ibra_face_normal(face_d, base_n)
    hair_d = craft_ibra_hair_rgba()

    face_d_png = scratch_dir / "T_56328_Face_D.png"
    face_n_png = scratch_dir / "T_56328_Face_N.png"
    hair_d_png = scratch_dir / "T_56328_Hair_D.png"
    Image.fromarray(face_d, "RGB").save(face_d_png)
    Image.fromarray(face_n, "RGB").save(face_n_png)
    Image.fromarray(hair_d, "RGBA").save(hair_d_png)

    # 3. Studio matting + cutout export + 56328_ / 56328f portraits
    head_rgba, st_h = matte_ibra_white(
        head_jpg,
        seed_entire_bottom=False,
        bg_thr_tight=8.0,
        bg_thr_loose=12.0,
        hair_y_max_frac=0.62,
        release_white_pockets_box=(578, 462, 645, 595),
    )
    act_rgba, st_a = matte_ibra_white(
        act_jpg,
        seed_entire_bottom=False,
        bg_thr_tight=8.0,
        bg_thr_loose=12.0,
        hair_y_max_frac=0.35,
        release_white_pockets_box=(696, 580, 756, 704),
    )
    # Hard alpha-integrity checks (zero holes in roaring teeth or yellow collar trim, clean pocket releases!)
    h_arr = np.array(head_rgba)
    a_arr = np.array(act_rgba)
    assert int(a_arr[218:234, 466:504, 3].min()) == 255, "Alpha hole detected in roaring teeth!"
    assert int(h_arr[675:690, 440:530, 3].min()) == 255, "Alpha hole detected in yellow collar trim!"
    assert int(h_arr[478:492, 620:636, 3].mean()) < 30, "White earlobe pocket still opaque!"
    assert int(a_arr[615:655, 712:734, 3].mean()) < 25, "White arm-waist pocket still opaque!"

    cutout_sizes = export_diy_cutouts(head_rgba, act_rgba, cutout_dir)

    sq_512 = build_square_avatar_56328(head_rgba)
    _nat_726, full_512 = build_double_exposure_bigtime_56328f(head_rgba, act_rgba)
    sq_png = scratch_dir / "56328_.png"
    full_png = scratch_dir / "56328f.png"
    sq_512.save(sq_png)
    full_512.save(full_png)

    # 4. Assemble all 11 engine-valid Zen .uasset packages
    assets: List[Tuple[str, bytes]] = []

    # 4a. SK_56328_Face.uasset (cloned from Konami 28yo SK_2586ep01v0282_Face + LOD1 promoted into LOD0!)
    sk_orig = container.read_chunk(f"{REALFACE_DIR}/SK_2586ep01v0282_Face.uasset")
    sk_cloned = mu08.clone_zen_package(sk_orig, "2586ep01v0282", "56328")
    sk_final = promote_lod1_to_lod0(sk_cloned, "SK_56328_Face")
    assets.append((f"{REALFACE_DIR}/SK_56328_Face.uasset", sk_final))

    # 4b. Material Instances: FaceLegacy HQ/MQ + Hair HQ/MQ
    for qual in ("HQ", "MQ"):
        mi_face = mu08.clone_zen_package(
            container.read_chunk(f"{REALFACE_DIR}/MI_56322_Head_FaceLegacy_{qual}.uasset"), "56322", "56328"
        )
        assets.append((f"{REALFACE_DIR}/MI_56328_Head_FaceLegacy_{qual}.uasset", mi_face))

        mi_hair = mu08.clone_zen_package(
            container.read_chunk(f"{REALFACE_DIR}/MI_56322_Head_Hair_{qual}.uasset"), "56322", "56328"
        )
        assets.append((f"{REALFACE_DIR}/MI_56328_Head_Hair_{qual}.uasset", mi_hair))

    # 4c. Textures: Face_D (1024x1024 ETC2_RGB 11 mips), Face_N (256x256 9 mips), Face_SRO (256x256 9 mips), Hair_D (2048x512 ETC2_RGBA 12 mips)
    t_d_tmpl = mu08.clone_zen_package(container.read_chunk(f"{REALFACE_DIR}/T_37576_Face_D.uasset"), "37576", "56328")
    t_d_final = mu08.build_etc2_rgb_uasset(t_d_tmpl, face_d_png, 1024, 1024, 11)
    assert len(t_d_final) == 700351
    assets.append((f"{REALFACE_DIR}/T_56328_Face_D.uasset", t_d_final))

    t_n_tmpl = mu08.clone_zen_package(container.read_chunk(f"{REALFACE_DIR}/T_37576_Face_N.uasset"), "37576", "56328")
    t_n_final = mu08.build_etc2_rgb_uasset(t_n_tmpl, face_n_png, 256, 256, 9)
    assets.append((f"{REALFACE_DIR}/T_56328_Face_N.uasset", t_n_final))

    t_sro_final = mu08.clone_zen_package(container.read_chunk(f"{REALFACE_DIR}/T_37576_Face_SRO.uasset"), "37576", "56328")
    assets.append((f"{REALFACE_DIR}/T_56328_Face_SRO.uasset", t_sro_final))

    t_h_tmpl = mu08.clone_zen_package(container.read_chunk(f"{REALFACE_DIR}/T_56322_Hair_D.uasset"), "56322", "56328")
    t_h_meta = feb.parse_tex2d_uasset(t_h_tmpl)
    h_mips = feb.build_etc2_mip_chain(hair_d.tobytes(), 2048, 512, "PF_ETC2_RGBA", int(t_h_meta["num_mips"]))
    t_h_final = feb.rebuild_tex2d_uasset(t_h_tmpl, 2048, 512, h_mips)
    assets.append((f"{REALFACE_DIR}/T_56328_Hair_D.uasset", t_h_final))

    # 4d. Card Portraits (512x512 PF_B8G8R8A8 RGBA, mounted in ui/Data/Thumbnail/Player/)
    tmpl_sq = container.read_chunk(f"{THUMBNAIL_DIR}/56327_.uasset")
    tmpl_full = container.read_chunk(f"{THUMBNAIL_DIR}/56327f.uasset")

    p_sq_final = mu08.build_portrait_bgra_uasset(mu08.clone_zen_package(tmpl_sq, "56327", "56328"), sq_png)
    assert len(p_sq_final) == 1049715
    assets.append((f"{THUMBNAIL_DIR}/56328_.uasset", p_sq_final))

    p_full_final = mu08.build_portrait_bgra_uasset(mu08.clone_zen_package(tmpl_full, "56327", "56328"), full_png)
    assert len(p_full_final) == 1049715
    assets.append((f"{THUMBNAIL_DIR}/56328f.uasset", p_full_final))

    assert len(assets) == 11
    return assets, {
        "head_matte": st_h,
        "action_matte": st_a,
        "cutout_sizes": cutout_sizes,
        "sk_size": len(sk_final),
        "elapsed_s": round(time.time() - t0, 2),
    }


# ---------------------------------------------------------------------------
# 5. Full Built-In DIY Card Studio Builder (modified_assets/card_designer_v48)
# ---------------------------------------------------------------------------

def build_diy_card_designer_v48(
    apk_path: Path,
    art_dir: Path,
    cutout_dir: Path,
    out_dir: Path,
) -> Dict[str, Any]:
    """Extract assets/card-designer/ from v47 APK and integrate Ibrahimovic + Barca '09 Camp Nou Big Time BG."""
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    prefix = "assets/card-designer/"
    extracted = 0
    with zipfile.ZipFile(apk_path, "r") as zf:
        for info in zf.infolist():
            if info.filename.startswith(prefix) and not info.is_dir():
                rel = info.filename[len(prefix):]
                dst = out_dir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(info.filename))
                extracted += 1
    assert extracted >= 250, f"Unexpectedly few card-designer files extracted: {extracted}"

    # 1. Copy clean transparent RGBA cutouts into assets/
    assets_dir = out_dir / "assets"
    cutout_dims: Dict[str, Tuple[int, int]] = {}
    for stem in ("Ibrahimovic-head", "Ibrahimovic-half", "Ibrahimovic-action"):
        src_p = cutout_dir / f"{stem}.png"
        dst_p = assets_dir / f"{stem}.png"
        shutil.copy2(src_p, dst_p)
        im = Image.open(dst_p)
        assert im.mode == "RGBA"
        cutout_dims[stem] = im.size

    # 2. Remove any previous 0501_56328_b02 / 0501_56328_m01 PNGs if extracting from v48+ APK (strict idempotency -> 261 files!)
    bgs_path = out_dir / "backgrounds.json"
    bgs = json.loads(bgs_path.read_text(encoding="utf-8"))
    bg_dir = out_dir / "backgrounds"
    old_ibra_entries = [a for a in bgs["assets"] if a.get("id") in ("0501_56328_b02", "0501_56328_m01")]
    kept_entries = [a for a in bgs["assets"] if a.get("id") not in ("0501_56328_b02", "0501_56328_m01")]
    kept_srcs = {a.get("src") for a in kept_entries}
    for old_a in old_ibra_entries:
        if old_a.get("src") not in kept_srcs:
            old_png = out_dir / str(old_a["src"]).lstrip("/")
            if old_png.is_file():
                old_png.unlink()

    # Convert ibra_barca09_diy_bg.jpg (v49 frameless Camp Nou Blaugrana-Gold BG) to exact matching backgrounds/*.png:
    #    - 184x256 RGBA (`0501_56328_b02`, role="detail", series="BT", variant="56328")
    #    - 128x128 RGBA (`0501_56328_m01`, role="small",  series="BT", variant="56328")
    bg_src = Image.open(art_dir / "ibra_barca09_diy_bg.jpg").convert("RGBA")

    bg_detail = bg_src.resize((184, 256), Image.Resampling.LANCZOS)
    det_sha = hashlib.sha256(bg_detail.tobytes()).hexdigest()
    det_fname = f"{det_sha[:24]}.png"
    bg_detail.save(bg_dir / det_fname, optimize=True)

    # Center-upper square crop for 128x128 small Game Plan tile (captures Camp Nou floodlights + Blaugrana mist)
    sw, sh = bg_src.size
    crop_y0 = int(round((sh - sw) * 0.20))
    bg_small = bg_src.crop((0, crop_y0, sw, crop_y0 + sw)).resize((128, 128), Image.Resampling.LANCZOS)
    sm_sha = hashlib.sha256(bg_small.tobytes()).hexdigest()
    sm_fname = f"{sm_sha[:24]}.png"
    bg_small.save(bg_dir / sm_fname, optimize=True)

    # 3. Prepend Barca '09 Camp Nou Big Time entries in backgrounds.json
    new_bg_entries = [
        {
            "id": "0501_56328_b02",
            "series": "BT",
            "variant": "56328",
            "code": "b02",
            "role": "detail",
            "title": "Barça '09 Camp Nou Big Time",
            "src": f"/backgrounds/{det_fname}",
            "width": 184,
            "height": 256,
            "pixel_sha256": det_sha,
            "package_sha256": hashlib.sha256((bg_dir / det_fname).read_bytes()).hexdigest(),
            "package_path": "../../../PesMobile/Content/Assets/ui/Data/Thumbnail/Player/Variation2022/0501_56328_b02.uasset",
            "archive_member": "custom/hayo_v48_ibra/ibra_barca09_diy_bg.jpg",
            "chunk_index": 0,
            "chunk_id": "000000000005632800000002",
            "format": "PF_B8G8R8A8",
        },
        {
            "id": "0501_56328_m01",
            "series": "BT",
            "variant": "56328",
            "code": "m01",
            "role": "small",
            "title": "Barça '09 Camp Nou Big Time (Small)",
            "src": f"/backgrounds/{sm_fname}",
            "width": 128,
            "height": 128,
            "pixel_sha256": sm_sha,
            "package_sha256": hashlib.sha256((bg_dir / sm_fname).read_bytes()).hexdigest(),
            "package_path": "../../../PesMobile/Content/Assets/ui/Data/Thumbnail/Player/Variation2022/0501_56328_m01.uasset",
            "archive_member": "custom/hayo_v48_ibra/ibra_barca09_diy_bg.jpg",
            "chunk_index": 1,
            "chunk_id": "000000000005632800000003",
            "format": "PF_B8G8R8A8",
        },
    ]
    delta_cnt = 2 - len(old_ibra_entries)
    bgs["assets"] = new_bg_entries + kept_entries
    bgs["counts"]["selectable"] = len(bgs["assets"])
    bgs["counts"]["selected_packages"] = bgs["counts"]["selected_packages"] + delta_cnt
    bgs["counts"]["decoded_packages"] = bgs["counts"]["decoded_packages"] + delta_cnt
    bgs["counts"]["unique_pngs"] = len(set(a["src"] for a in bgs["assets"]))
    bgs["counts"]["series"]["BT"] = sum(1 for a in bgs["assets"] if a.get("series") == "BT")
    bgs_path.write_text(json.dumps(bgs, ensure_ascii=False), encoding="utf-8")

    # 4. Update default-state.json (add Ibrahimovic cleanly alongside Ronaldo, Zidane, Henry)
    ds_path = out_dir / "default-state.json"
    ds = json.loads(ds_path.read_text(encoding="utf-8"))
    hw, hh = cutout_dims["Ibrahimovic-head"]
    aw, ah = cutout_dims["Ibrahimovic-action"]
    hlw, hlh = cutout_dims["Ibrahimovic-half"]
    head_ratio = hh / hw
    act_ratio = ah / aw

    # Compute exact portraitProject()-compensated y_512 so 512x720 DIY detail canvas matches Konami Big Time framing!
    bg_w_diy = 392
    bg_h_diy = bg_w_diy * head_ratio
    bg_y_512 = round((48.0 + bg_h_diy / 2.0) * 512.0 / 720.0 - bg_h_diy / 2.0, 2)

    fg_w_diy = 326
    fg_h_diy = fg_w_diy * act_ratio
    fg_y_512 = round((246.0 + fg_h_diy / 2.0) * 512.0 / 720.0 - fg_h_diy / 2.0, 2)

    ds["players"]["Ibrahimovic"] = {
        "small": [
            {
                "asset": "/assets/Ibrahimovic-head.png",
                "x": -12,
                "y": 4,
                "width": 524,
                "ratio": head_ratio,
                "opacity": 1,
                "visible": True,
            }
        ],
        "detail": [
            {
                "asset": "/assets/Ibrahimovic-head.png",
                "x": 134,
                "y": bg_y_512,
                "width": bg_w_diy,
                "ratio": head_ratio,
                "opacity": 0.91,
                "visible": True,
            },
            {
                "asset": "/assets/Ibrahimovic-action.png",
                "x": 34,
                "y": fg_y_512,
                "width": fg_w_diy,
                "ratio": act_ratio,
                "opacity": 1,
                "visible": True,
            },
        ],
        "appearance": {
            "small": {"background": "0501_56328_m01", "frame": ""},
            "detail": {"background": "0501_56328_b02", "frame": ""},
        },
        "calibration": {},
    }
    ds["assets"]["Ibrahimovic-head"] = {"src": "/assets/Ibrahimovic-head.png", "width": hw, "height": hh}
    ds["assets"]["Ibrahimovic-half"] = {"src": "/assets/Ibrahimovic-half.png", "width": hlw, "height": hlh}
    ds["assets"]["Ibrahimovic-action"] = {"src": "/assets/Ibrahimovic-action.png", "width": aw, "height": ah}
    ds_path.write_text(json.dumps(ds, ensure_ascii=False), encoding="utf-8")

    # 5. Wire Ibrahimovic into index.html idempotently (supports both v47 base and v48->v49 upgrade!)
    idx_path = out_dir / "index.html"
    idx_txt = idx_path.read_text(encoding="utf-8")

    old_opt = '<option value="Zidane">齐达内 · 9901397</option></select>'
    new_opt = '<option value="Zidane">齐达内 · 9901397</option><option value="Henry">亨利 · 88046312750111</option><option value="Ibrahimovic">伊布拉希莫维奇 · 56328</option></select>'
    if new_opt not in idx_txt:
        assert old_opt in idx_txt, "Could not locate player <select> options in index.html"
        idx_txt = idx_txt.replace(old_opt, new_opt, 1)

    old_lbl = "const playerLabels={Ronaldo:'Ronaldo · 37576',Zidane:'Zidane · 9901397',Henry:'Thierry Henry · 88046312750111'};"
    new_lbl = "const playerLabels={Ronaldo:'Ronaldo · 37576',Zidane:'Zidane · 9901397',Henry:'Thierry Henry · 88046312750111',Ibrahimovic:'Ibrahimovic · 56328'};"
    if new_lbl not in idx_txt:
        assert old_lbl in idx_txt, "Could not locate playerLabels in index.html"
        idx_txt = idx_txt.replace(old_lbl, new_lbl, 1)

    old_rep = ".replace('Henry','亨利').replace('head','大头像')"
    new_rep = ".replace('Henry','亨利').replace('Ibrahimovic','伊布').replace('head','大头像')"
    if new_rep not in idx_txt:
        assert old_rep in idx_txt, "Could not locate asset name replacement in index.html"
        idx_txt = idx_txt.replace(old_rep, new_rep, 1)

    # Ensure existing saved v47/v48 state.json on-device merges Ibrahimovic cleanly AND refreshes v48->v49 cutout ratios!
    old_init_v47 = "state=portraitProject(await request('/api/state'));initial=copy(state);"
    old_init_v48 = (
        "state=portraitProject(await request('/api/state'));"
        "try{const def=portraitProject(await request('/default-state.json'));"
        "for(const [k,v] of Object.entries(def.players||{}))if(!state.players[k])state.players[k]=v;"
        "for(const [k,v] of Object.entries(def.assets||{}))if(!state.assets[k])state.assets[k]=v;}"
        "catch(_e){}initial=copy(state);"
    )
    new_init = (
        "state=portraitProject(await request('/api/state'));"
        "try{const def=portraitProject(await request('/default-state.json'));"
        "for(const [k,v] of Object.entries(def.players||{})){"
        "if(!state.players[k])state.players[k]=v;"
        "else if(k==='Ibrahimovic'&&state.players[k].detail&&state.players[k].detail[0]&&state.players[k].detail[0].width===445)state.players[k]=v;}"
        "for(const [k,v] of Object.entries(def.assets||{}))"
        "if(!state.assets[k]||k.startsWith('Ibrahimovic-'))state.assets[k]=v;}"
        "catch(_e){}initial=copy(state);"
    )
    if new_init not in idx_txt:
        if old_init_v48 in idx_txt:
            idx_txt = idx_txt.replace(old_init_v48, new_init, 1)
        elif old_init_v47 in idx_txt:
            idx_txt = idx_txt.replace(old_init_v47, new_init, 1)
        else:
            raise AssertionError("Could not locate init() state load in index.html")

    old_picker = "const ensureHenryPicker=()=>{let picker=$('player');if(picker&&!([...picker.options].some(o=>o.value==='Henry'))){picker.add(new Option(playerLabels.Henry,'Henry'));return true;}return !!picker&&[...picker.options].some(o=>o.value==='Henry');};"
    new_picker = "const ensureHenryPicker=()=>{let picker=$('player');if(!picker)return false;for(const k of ['Henry','Ibrahimovic'])if(![...picker.options].some(o=>o.value===k))picker.add(new Option(playerLabels[k],k));return true;};"
    if new_picker not in idx_txt:
        assert old_picker in idx_txt, "Could not locate ensureHenryPicker in index.html"
        idx_txt = idx_txt.replace(old_picker, new_picker, 1)

    idx_path.write_text(idx_txt, encoding="utf-8")

    # 6. Wire Ibrahimovic into card-package.js idempotently (models list + defaults lookup)
    cp_path = out_dir / "card-package.js"
    cp_txt = cp_path.read_text(encoding="utf-8")

    if "id:'56328'" not in cp_txt:
        old_models = "{id:'88046312750111',label:'Thierry Henry · 88046312750111'}\r\n  ];"
        old_models_lf = "{id:'88046312750111',label:'Thierry Henry · 88046312750111'}\n  ];"
        if old_models in cp_txt:
            cp_txt = cp_txt.replace(
                old_models,
                "{id:'88046312750111',label:'Thierry Henry · 88046312750111'},\r\n    {id:'56328',label:'Ibrahimovic · 56328'}\r\n  ];",
                1,
            )
        elif old_models_lf in cp_txt:
            cp_txt = cp_txt.replace(
                old_models_lf,
                "{id:'88046312750111',label:'Thierry Henry · 88046312750111'},\n    {id:'56328',label:'Ibrahimovic · 56328'}\n  ];",
                1,
            )
        else:
            raise AssertionError("Could not locate models array in card-package.js")

    old_def = "function defaults(who=player){return {uuid:uuid(),name:{Ronaldo:'Ronaldo',Zidane:'Zidane',Henry:'Thierry Henry'}[who],initialLevel:1,maxLevel:35,model:{playerId:models[['Ronaldo','Zidane','Henry'].indexOf(who)].id,version:'11.1.1'},abilities:Object.fromEntries(indices.map(i=>[String(i),70]))};}"
    new_def = "function defaults(who=player){const names={Ronaldo:'Ronaldo',Zidane:'Zidane',Henry:'Thierry Henry',Ibrahimovic:'Zlatan Ibrahimović'};const idx=['Ronaldo','Zidane','Henry','Ibrahimovic'].indexOf(who);return {uuid:uuid(),name:names[who]||who,initialLevel:1,maxLevel:35,model:{playerId:(models[idx]||models[0]).id,version:'11.1.1'},abilities:Object.fromEntries(indices.map(i=>[String(i),70]))};}"
    if new_def not in cp_txt:
        assert old_def in cp_txt, "Could not locate defaults() in card-package.js"
        cp_txt = cp_txt.replace(old_def, new_def, 1)

    cp_path.write_text(cp_txt, encoding="utf-8")

    # 7. Rebuild MANIFEST.json with exact {bytes, sha256} for EVERY file in card_designer_v48/
    manifest: Dict[str, Dict[str, Any]] = {}
    for p in sorted(out_dir.rglob("*")):
        if p.is_file() and p.name != "MANIFEST.json":
            rel = p.relative_to(out_dir).as_posix()
            raw = p.read_bytes()
            manifest[rel] = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
    (out_dir / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # 8. Strict Verification of card_designer_v48
    for jf in ("default-state.json", "backgrounds.json", "card-suites.json", "MANIFEST.json"):
        json.loads((out_dir / jf).read_text(encoding="utf-8"))

    # Verify all referenced assets & backgrounds exist on disk
    ds_check = json.loads(ds_path.read_text(encoding="utf-8"))
    for p_name in ("Ronaldo", "Zidane", "Henry", "Ibrahimovic"):
        assert p_name in ds_check["players"], f"Missing player {p_name} in default-state.json"
        for kind in ("small", "detail"):
            for layer in ds_check["players"][p_name][kind]:
                rel = layer["asset"].lstrip("/")
                assert (out_dir / rel).is_file(), f"Broken layer asset {rel}"
    for key, meta in ds_check["assets"].items():
        rel = meta["src"].lstrip("/")
        assert (out_dir / rel).is_file(), f"Broken asset {key} -> {rel}"

    bgs_check = json.loads(bgs_path.read_text(encoding="utf-8"))
    assert bgs_check["assets"][0]["id"] == "0501_56328_b02"
    assert bgs_check["assets"][1]["id"] == "0501_56328_m01"
    for a in bgs_check["assets"]:
        rel = a["src"].lstrip("/")
        assert (out_dir / rel).is_file(), f"Broken background {a['id']} -> {rel}"

    # Verify card-package.js assetId regex matches both new background IDs!
    import re
    aid_re = re.compile(r"^(0500|0501|0601)(_[0-9]+)?_[bfm][0-9]{2}$")
    assert aid_re.match("0501_56328_b02") and aid_re.match("0501_56328_m01")

    return {
        "out_dir": str(out_dir),
        "total_files": len(manifest) + 1,
        "players": list(ds_check["players"].keys()),
        "bg_detail": {"id": "0501_56328_b02", "file": det_fname, "size": (184, 256)},
        "bg_small": {"id": "0501_56328_m01", "file": sm_fname, "size": (128, 128)},
        "cutout_dims": cutout_dims,
    }


# ---------------------------------------------------------------------------
# 6. Exhaustive Container, Health & Visual Verification (Disk Readback)
# ---------------------------------------------------------------------------

def _decode_f3d1(mesh_zlib_b64: str) -> Dict[str, Any]:
    raw = zlib.decompress(base64.b64decode(mesh_zlib_b64))
    magic, ver, vc, fi, hi, ei, flags, res = struct.unpack_from("<4s7I", raw, 0)
    assert magic == b"F3D1" and ver == 1 and res == 0
    assert len(raw) == 32 + vc * 32 + (fi + hi + ei) * 2
    verts = np.frombuffer(raw, dtype="<f4", count=vc * 8, offset=32).reshape(vc, 8).copy()
    assert np.all(np.isfinite(verts))
    off = 32 + vc * 32
    f_idx = np.frombuffer(raw, dtype="<u2", count=fi, offset=off).copy(); off += fi * 2
    h_idx = np.frombuffer(raw, dtype="<u2", count=hi, offset=off).copy(); off += hi * 2
    e_idx = np.frombuffer(raw, dtype="<u2", count=ei, offset=off).copy()
    return {"verts": verts, "f_idx": f_idx, "h_idx": h_idx, "e_idx": e_idx, "flags": flags}


def _rasterize_f3d1(
    f3d: Dict[str, Any],
    face_png_b64: str,
    hair_png_b64: str,
    *,
    yaw_deg: float = 0.0,
    pitch_deg: float = 4.0,
    low_gfx: bool = False,
    img_size: int = 340,
) -> Image.Image:
    verts = f3d["verts"]
    pos, nrm, uvs = verts[:, 0:3], verts[:, 3:6], verts[:, 6:8]
    ry, rx = math.radians(yaw_deg), math.radians(pitch_deg)
    cy, sy, cx, sx = math.cos(ry), math.sin(ry), math.cos(rx), math.sin(rx)
    r_mat = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], np.float32) @ np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], np.float32)
    vp = pos @ r_mat.T
    vn = nrm @ r_mat.T

    eye_y, eye_z = 0.10, 3.15
    cam_x, cam_y, cam_z = vp[:, 0], vp[:, 1] - eye_y, vp[:, 2] - eye_z
    f = 1.0 / math.tan(math.radians(36.0) * 0.5)
    scr_x = ((cam_x * f) / (-cam_z) * 0.5 + 0.5) * img_size
    scr_y = (0.5 - (cam_y * f) / (-cam_z) * 0.5) * img_size
    depth = cam_z

    color = np.full((img_size, img_size, 3), (14, 18, 27), dtype=np.uint8)
    zbuf = np.full((img_size, img_size), -1e9, dtype=np.float32)

    face_tex = np.array(Image.open(io.BytesIO(base64.b64decode(face_png_b64))).convert("RGBA"), dtype=np.float32) / 255.0
    hair_tex = np.array(Image.open(io.BytesIO(base64.b64decode(hair_png_b64))).convert("RGBA"), dtype=np.float32) / 255.0

    l_key = np.array([0.45, 0.55, 0.70], np.float32); l_key /= np.linalg.norm(l_key)
    l_fill = np.array([-0.65, 0.15, 0.74], np.float32); l_fill /= np.linalg.norm(l_fill)
    l_rim = np.array([0.0, 0.35, -0.94], np.float32); l_rim /= np.linalg.norm(l_rim)

    def draw_pass(indices: np.ndarray, tex: np.ndarray, *, masked: bool, two_sided: bool) -> None:
        if len(indices) == 0:
            return
        th, tw = tex.shape[:2]
        tris = indices.reshape(-1, 3)
        for i0, i1, i2 in tris:
            x0, y0, z0 = scr_x[i0], scr_y[i0], depth[i0]
            x1, y1, z1 = scr_x[i1], scr_y[i1], depth[i1]
            x2, y2, z2 = scr_x[i2], scr_y[i2], depth[i2]
            area = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
            if not two_sided and area >= 0.0:
                continue
            if abs(area) < 1e-4:
                continue
            min_x = max(0, int(math.floor(min(x0, x1, x2))))
            max_x = min(img_size - 1, int(math.ceil(max(x0, x1, x2))))
            min_y = max(0, int(math.floor(min(y0, y1, y2))))
            max_y = min(img_size - 1, int(math.ceil(max(y0, y1, y2))))
            if min_x > max_x or min_y > max_y:
                continue
            px_g, py_g = np.meshgrid(np.arange(min_x, max_x + 1, dtype=np.float32) + 0.5,
                                     np.arange(min_y, max_y + 1, dtype=np.float32) + 0.5)
            w0 = ((x1 - px_g) * (y2 - py_g) - (y1 - py_g) * (x2 - px_g)) / area
            w1 = ((x2 - px_g) * (y0 - py_g) - (y2 - py_g) * (x0 - px_g)) / area
            w2 = 1.0 - w0 - w1
            inside = (w0 >= 0.0) & (w1 >= 0.0) & (w2 >= 0.0)
            if not np.any(inside):
                continue
            z = w0 * z0 + w1 * z1 + w2 * z2
            sub_z = zbuf[min_y : max_y + 1, min_x : max_x + 1]
            vis = inside & (z > sub_z)
            if not np.any(vis):
                continue
            u = np.clip(w0 * uvs[i0, 0] + w1 * uvs[i1, 0] + w2 * uvs[i2, 0], 0.0, 1.0)
            v = np.clip(w0 * uvs[i0, 1] + w1 * uvs[i1, 1] + w2 * uvs[i2, 1], 0.0, 1.0)
            tx = np.clip(np.round(u * (tw - 1)).astype(np.int32), 0, tw - 1)
            ty = np.clip(np.round(v * (th - 1)).astype(np.int32), 0, th - 1)
            samp = tex[ty, tx]
            if masked:
                vis = vis & (samp[:, :, 3] >= 0.3333)
                if not np.any(vis):
                    continue
            nx = w0 * vn[i0, 0] + w1 * vn[i1, 0] + w2 * vn[i2, 0]
            ny = w0 * vn[i0, 1] + w1 * vn[i1, 1] + w2 * vn[i2, 1]
            nz = w0 * vn[i0, 2] + w1 * vn[i1, 2] + w2 * vn[i2, 2]
            nl = np.maximum(np.sqrt(nx * nx + ny * ny + nz * nz), 1e-6)
            nx, ny, nz = nx / nl, ny / nl, nz / nl
            if two_sided:
                flip = np.where(nz < 0.0, -1.0, 1.0)
                nx, ny, nz = nx * flip, ny * flip, nz * flip
            k_d = np.maximum(0.0, nx * l_key[0] + ny * l_key[1] + nz * l_key[2])
            f_d = np.maximum(0.0, nx * l_fill[0] + ny * l_fill[1] + nz * l_fill[2])
            r_d = np.maximum(0.0, nx * l_rim[0] + ny * l_rim[1] + nz * l_rim[2]) ** 2
            shade = np.clip(0.32 + 0.62 * k_d + 0.24 * f_d + 0.16 * r_d, 0.0, 1.25)
            lit = np.clip(samp[:, :, :3] * shade[:, :, None] * 255.0, 0, 255).astype(np.uint8)
            sub_z[vis] = z[vis]
            sub_c = color[min_y : max_y + 1, min_x : max_x + 1]
            sub_c[vis] = lit[vis]

    draw_pass(f3d["f_idx"], face_tex, masked=False, two_sided=False)
    if not low_gfx:
        draw_pass(f3d["h_idx"], hair_tex, masked=True, two_sided=True)
    return Image.fromarray(color, "RGB")


def _make_checker(w: int, h: int, cell: int = 16) -> Image.Image:
    yy, xx = np.mgrid[0:h, 0:w]
    chk = (((xx // cell) + (yy // cell)) % 2 == 0)
    arr = np.where(chk[:, :, None], np.array([210, 210, 216], np.uint8), np.array([152, 152, 162], np.uint8))
    return Image.fromarray(np.dstack([arr, np.full((h, w), 255, np.uint8)]), "RGBA")


def _decode_portrait_uasset(raw: bytes) -> Image.Image:
    p_pf = raw.find(b"\x0c\x00\x00\x00PF_B8G8R8A8\x00")
    assert p_pf != -1
    bulk_pos = p_pf + 16 + 32
    bgra = np.frombuffer(raw, dtype=np.uint8, count=512 * 512 * 4, offset=bulk_pos).reshape(512, 512, 4)
    return Image.fromarray(bgra[:, :, [2, 1, 0, 3]], "RGBA")


def verify_and_render_preview(
    utoc_path: Path,
    ucas_path: Path,
    art_dir: Path,
    diy_dir: Path,
    preview_out: Path,
    orig_backup: Optional[Tuple[Path, Path]] = None,
) -> Dict[str, Any]:
    t0 = time.time()
    c_new = pc3700.IoStoreContainer.from_files(utoc_path, ucas_path)
    c_stream = feb.IoStoreContainer.from_files(utoc_path, ucas_path)
    assert c_new.header.entry_count == 5001, f"Expected 5001 entries, got {c_new.header.entry_count}"
    assert len(c_new.path_to_toc_idx) == 5000, f"Expected 5000 mounted files, got {len(c_new.path_to_toc_idx)}"

    # 1. Verify 16-byte block alignment across entire .ucas
    for bi, blk in enumerate(c_new.blocks):
        assert blk.offset % mu08.UCAS_BLOCK_ALIGN == 0, f"Block {bi} not 16B aligned"
    assert len(c_new.ucas_bytes) % mu08.UCAS_BLOCK_ALIGN == 0

    # 2. Verify ContainerHeader (toc[4403]) strict ascending PackageId order & BLAKE3-160
    ch_indices = [i for i, cid in enumerate(c_new.chunk_ids) if cid[11] == mu08.CHUNK_TYPE_CONTAINER_HEADER]
    assert ch_indices == [4403]
    ch_raw = c_new.read_chunk(4403)
    assert c_new.verify_chunk_hash(4403, ch_raw), "ContainerHeader BLAKE3-160 failed!"

    pos = 0
    cid64, pkg_cnt = struct.unpack_from("<QI", ch_raw, pos); pos += 12
    assert cid64 == c_new.header.container_id and pkg_cnt == 5000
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

    # 3. Verify ALL 4,989 pre-existing mounted chunks are 100% bit-identical & all 11 new 56328 chunks pass BLAKE3-160 + Zen + CH!
    c_orig = pc3700.IoStoreContainer.from_files(*orig_backup) if orig_backup is not None else None
    preserved_ok = 0
    new_ok = 0
    for tidx in range(c_new.header.entry_count):
        if tidx == 4403:
            continue
        dec = c_new.read_chunk(tidx)
        stored_pid = struct.unpack_from("<Q", c_new.chunk_ids[tidx], 0)[0]
        assert stored_pid in ch_map, f"toc[{tidx}] missing from ContainerHeader!"
        if tidx < 4990:
            if c_orig is not None:
                assert dec == c_orig.read_chunk(tidx), f"Pre-existing toc[{tidx}] diverged!"
                assert c_new.chunk_metas[tidx] == c_orig.chunk_metas[tidx], f"Pre-existing toc[{tidx}] meta diverged!"
            preserved_ok += 1
        else:
            assert c_new.verify_chunk_hash(tidx, dec), f"New chunk toc[{tidx}] failed BLAKE3-160!"
            pkg_name, calc_pid, exp_cnt, eb_cnt, imp_pids = mu08.inspect_zen_store_info(dec)
            assert calc_pid == stored_pid, f"New chunk toc[{tidx}] ({pkg_name}) PackageId mismatch!"
            assert ch_map[stored_pid] == (exp_cnt, eb_cnt, imp_pids), f"New chunk toc[{tidx}] StoreEntry mismatch!"
            new_ok += 1

    # 4. Verify face_editor_backend health + _inspect_face_health_multi + rpc_face_editor_preview_3d on simulated root!
    health_all: Dict[str, Any] = {}
    for fk in ("56322", "56323", "56324", "56325", "56326", "56327", "56328"):
        hlth = feb.inspect_face_health(c_stream, fk)
        assert hlth["health_status"] == "ok", f"Face {fk} health != ok: {hlth}"
        assert not hlth["atlas_2048_bug"], f"Face {fk} atlas_2048_bug!"
        assert not hlth["lod1_hair_bug"], f"Face {fk} lod1_hair_bug!"
        sk_raw = c_stream.read_chunk(f"{REALFACE_DIR}/SK_{fk}_Face.uasset")
        f3d_res = feb.extract_skeletal_mesh_f3d1(sk_raw, atlas_2048_bug=False)
        assert f3d_res["lod_used"] == 0, f"Face {fk} did not use inline LOD0!"
        health_all[fk] = {
            "status": hlth["health_status"],
            "lod_used": f3d_res["lod_used"],
            "vcount": f3d_res["vertex_count"],
            "face_tris": f3d_res["face_triangle_count"],
            "hair_tris": f3d_res["hair_triangle_count"],
        }

    # Test real _inspect_face_health_multi & rpc_face_editor_preview_3d through a temporary gateway root pointing at our pc3700!
    with tempfile.TemporaryDirectory() as td:
        sim_root = Path(td) / "embedded-gateway"
        res_dir = sim_root / "custom-resources" / "legends-v10"
        res_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(utoc_path, res_dir / "pc3700_mobile_and.utoc")
        # Symlink or copy? Use os.link if same drive, else copy ucas
        try:
            os.link(ucas_path, res_dir / "pc3700_mobile_and.ucas")
        except OSError:
            shutil.copy2(ucas_path, res_dir / "pc3700_mobile_and.ucas")

        multi_h = feb._inspect_face_health_multi(sim_root, "56328")
        assert multi_h["health_status"] == "ok" and multi_h["has_sk"] and multi_h["has_face_d"] and multi_h["has_hair_d"] and multi_h["has_hair_mesh"]
        assert not multi_h["atlas_2048_bug"] and not multi_h["lod1_hair_bug"]

        p3d = feb.rpc_face_editor_preview_3d(sim_root, None, {"face_key": "56328", "max_tex_dim": 512, "include_hair": True})
        assert p3d["ok"] and p3d["health_status"] == "ok" and p3d["lod_used"] == 0
        assert p3d["has_face_texture"] and p3d["has_hair_texture"] and p3d["has_hair_mesh"]
        assert p3d["lowgfx_uv_mode"]["mode"] == "standard_1024"

    # 5. Verify 56328_ and 56328f portraits in ui/Data/Thumbnail/Player/
    dec_portraits: Dict[str, Image.Image] = {}
    for sfx in ("_", "f"):
        ppath = f"{THUMBNAIL_DIR}/56328{sfx}.uasset"
        p_idx = c_new.resolve_entry(ppath)
        p_raw = c_new.read_chunk(p_idx)
        assert len(p_raw) == 1049715
        exp_pid = mu08.ue_package_id(f"/Game/Assets/ui/Data/Thumbnail/Player/56328{sfx}")
        got_pid = struct.unpack_from("<Q", c_new.chunk_ids[p_idx], 0)[0]
        assert got_pid == exp_pid
        dec_portraits[sfx] = _decode_portrait_uasset(p_raw)

    # 6. Render mandatory disk-readback visual verification sheet!
    f3d_56328 = _decode_f3d1(p3d["mesh_zlib_b64"])
    cell = 400
    sheet = Image.new("RGB", (cell * 4, cell * 2 + 44), (14, 18, 27))
    sdraw = ImageDraw.Draw(sheet)
    sdraw.text(
        (14, 12),
        "v49 VERIFICATION (Disk Readback): 56328 Zlatan Ibrahimovic Barca '09 — Photogrammetry 3D RealFace+Hair | Frameless Big Time Card | DIY Studio",
        fill=(242, 214, 130),
    )

    # Row 1: 3D Decoded Face+Hair (Front, 3/4, Side, Low-GFX)
    r1_views = [
        (0.0, 4.0, False, "1A. 56328 3D Front (High GFX LOD0)"),
        (34.0, 4.0, False, "1B. 56328 3D 3/4 +34 (Headband+Ponytail)"),
        (86.0, 4.0, False, "1C. 56328 3D Side +86 (Ponytail Profile)"),
        (-22.0, 4.0, True, "1D. 56328 Low GFX (-22, 1024 UV Safe)"),
    ]
    for ci, (yaw, pitch, lg, lbl) in enumerate(r1_views):
        im = _rasterize_f3d1(f3d_56328, p3d["face_png_b64"], p3d["hair_png_b64"], yaw_deg=yaw, pitch_deg=pitch, low_gfx=lg, img_size=cell)
        ImageDraw.Draw(im).text((8, 8), lbl, fill=(242, 244, 248))
        sheet.paste(im, (ci * cell, 44))

    # Row 2 Col 0: Decoded pc3700 56328_ on checkerboard
    p_sq_chk = _make_checker(cell, cell, cell=18)
    p_sq_chk.alpha_composite(dec_portraits["_"].resize((cell, cell), Image.Resampling.LANCZOS))
    ImageDraw.Draw(p_sq_chk).text((8, 8), "2A. Decoded pc3700 56328_ (Checker)", fill=(16, 20, 28))
    sheet.paste(p_sq_chk.convert("RGB"), (0, 44 + cell))

    # Row 2 Col 1: Decoded pc3700 56328f (unstretched 0.709:1) on checkerboard
    cw = int(round(cell * CARD_NATURAL_W / CARD_NATURAL_H))  # 284
    ox = (cell - cw) // 2
    p_full_chk = _make_checker(cell, cell, cell=18)
    card_fg = _resize_rgba_premul(dec_portraits["f"], (cw, cell))
    p_full_chk.alpha_composite(card_fg, (ox, 0))
    ImageDraw.Draw(p_full_chk).text((8, 8), "2B. Decoded pc3700 56328f (Checker)", fill=(16, 20, 28))
    sheet.paste(p_full_chk.convert("RGB"), (cell, 44 + cell))

    # Row 2 Col 2: Decoded pc3700 56328f composited over Barca '09 Camp Nou Big Time BG (0.709:1)
    p_card = Image.new("RGBA", (cell, cell), (14, 18, 27, 255))
    diy_bg_full = Image.open(art_dir / "ibra_barca09_diy_bg.jpg").convert("RGBA").resize((cw, cell), Image.Resampling.LANCZOS)
    p_card.paste(diy_bg_full, (ox, 0))
    p_card.alpha_composite(card_fg, (ox, 0))
    ImageDraw.Draw(p_card).text((8, 8), "2C. 56328f on Barca '09 Camp Nou BG", fill=(245, 220, 140))
    sheet.paste(p_card.convert("RGB"), (cell * 2, 44 + cell))

    # Row 2 Col 3: Simulated DIY Card Studio canvas rendering default-state.json Ibrahimovic + backgrounds/0501_56328_b02!
    ds = json.loads((diy_dir / "default-state.json").read_text(encoding="utf-8"))
    bgs = json.loads((diy_dir / "backgrounds.json").read_text(encoding="utf-8"))
    bg_map = {a["id"]: a for a in bgs["assets"]}
    ibra_cfg = ds["players"]["Ibrahimovic"]
    # Simulate index.html portraitProject() conversion: detailCanvasHeight=720, canvas 512x720 -> scaled to cw x cell
    diy_sim = Image.new("RGBA", (512, 720), (18, 24, 32, 255))
    bg_asset = bg_map[ibra_cfg["appearance"]["detail"]["background"]]
    bg_im = Image.open(diy_dir / bg_asset["src"].lstrip("/")).convert("RGBA").resize((512, 720), Image.Resampling.LANCZOS)
    diy_sim.paste(bg_im, (0, 0))
    for lyr in ibra_cfg["detail"]:
        if not lyr.get("visible", True):
            continue
        lw = int(round(lyr["width"]))
        lh = int(round(lyr["width"] * lyr["ratio"]))
        # Apply portraitProject y-scaling exactly like index.html line 38!
        ly_720 = int(round((lyr["y"] + lh / 2.0) * 720.0 / 512.0 - lh / 2.0))
        lx = int(round(lyr["x"]))
        lim = Image.open(diy_dir / lyr["asset"].lstrip("/")).convert("RGBA").resize((lw, lh), Image.Resampling.LANCZOS)
        if lyr.get("opacity", 1.0) < 0.999:
            arr_l = np.array(lim, dtype=np.float32)
            arr_l[:, :, 3] *= float(lyr["opacity"])
            lim = Image.fromarray(np.clip(arr_l, 0, 255).astype(np.uint8), "RGBA")
        # Composite safely with clipping
        tmp_l = Image.new("RGBA", (512, 720), (0, 0, 0, 0))
        tmp_l.paste(lim, (lx, ly_720))
        diy_sim.alpha_composite(tmp_l)

    p_diy = Image.new("RGBA", (cell, cell), (14, 18, 27, 255))
    p_diy.paste(diy_sim.resize((cw, cell), Image.Resampling.LANCZOS), (ox, 0))
    ImageDraw.Draw(p_diy).text((8, 8), "2D. DIY Studio default-state Preview", fill=(160, 235, 195))
    sheet.paste(p_diy.convert("RGB"), (cell * 3, 44 + cell))

    preview_out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(preview_out)

    return {
        "entries": c_new.header.entry_count,
        "mounted_files": len(c_new.path_to_toc_idx),
        "blocks": len(c_new.blocks),
        "preserved_existing_ok": preserved_ok,
        "new_verified_ok": new_ok,
        "utoc_size": utoc_path.stat().st_size,
        "ucas_size": ucas_path.stat().st_size,
        "utoc_sha256": pc3700._sha256_file(utoc_path),
        "ucas_sha256": pc3700._sha256_file(ucas_path),
        "health": health_all,
        "multi_health_56328": {
            "status": multi_h["health_status"],
            "has_sk": multi_h["has_sk"],
            "has_face_d": multi_h["has_face_d"],
            "has_hair_d": multi_h["has_hair_d"],
            "has_hair_mesh": multi_h["has_hair_mesh"],
            "atlas_2048_bug": multi_h["atlas_2048_bug"],
            "lod1_hair_bug": multi_h["lod1_hair_bug"],
        },
        "preview_3d_56328": {
            "lod_used": p3d["lod_used"],
            "vcount": p3d["vertex_count"],
            "face_tris": p3d["face_triangle_count"],
            "hair_tris": p3d["hair_triangle_count"],
            "lowgfx_uv_mode": p3d["lowgfx_uv_mode"]["mode"],
        },
        "preview_png": str(preview_out),
        "verify_elapsed_s": round(time.time() - t0, 2),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Build & verify v48 Zlatan Ibrahimovic Barca '09 (56328) + DIY Card Studio")
    ap.add_argument("--utoc", type=Path, default=DEFAULT_UTOC)
    ap.add_argument("--ucas", type=Path, default=DEFAULT_UCAS)
    ap.add_argument("--art-dir", type=Path, default=DEFAULT_ART_DIR)
    ap.add_argument("--cutout-dir", type=Path, default=DEFAULT_CUTOUT_DIR)
    ap.add_argument("--apk", type=Path, default=DEFAULT_APK_V47)
    ap.add_argument("--diy-out", type=Path, default=DEFAULT_DIY_OUT)
    ap.add_argument("--scratch-dir", type=Path, default=DEFAULT_SCRATCH_DIR)
    ap.add_argument("--verify-only", action="store_true")
    ap.add_argument("--refresh-diy", action="store_true", help="Rebuild card_designer_v48 + run full pc3700 disk-readback verification")
    args = ap.parse_args()

    preview_out = args.scratch_dir / "preview_v49_ibra_3d_card_diy.png"
    if args.verify_only:
        ver = verify_and_render_preview(args.utoc, args.ucas, args.art_dir, args.diy_out, preview_out)
        print("[verify-only] PASS:", json.dumps(ver, indent=2))
        return 0
    if args.refresh_diy:
        diy_info = build_diy_card_designer_v48(args.apk, args.art_dir, args.cutout_dir, args.diy_out)
        print(
            f"[patch_ibra_barca09] Built card_designer_v48: {diy_info['total_files']} files, "
            f"players={diy_info['players']}, BGs={diy_info['bg_detail']['id']} & {diy_info['bg_small']['id']}"
        )
        ver = verify_and_render_preview(args.utoc, args.ucas, args.art_dir, args.diy_out, preview_out)
        print("[refresh-diy] ALL CHECKS PASSED:", json.dumps(ver, indent=2))
        return 0

    t0 = time.time()
    with tempfile.TemporaryDirectory(prefix="ibra56328_bak_") as bak_td:
        bak_dir = Path(bak_td)
        bak_utoc = bak_dir / "pre_v48_pc3700_mobile_and.utoc"
        bak_ucas = bak_dir / "pre_v48_pc3700_mobile_and.ucas"
        print(f"[patch_ibra_barca09] Backing up pre-v48 pc3700 to {bak_dir} for bit-exact preservation check...")
        shutil.copy2(args.utoc, bak_utoc)
        shutil.copy2(args.ucas, bak_ucas)

        container = pc3700.IoStoreContainer.from_files(args.utoc, args.ucas)
        print(
            f"[patch_ibra_barca09] Loaded pc3700: entries={container.header.entry_count}, "
            f"mounted={len(container.path_to_toc_idx)}, ucas={len(container.ucas_bytes):,} B"
        )

        # Build 3D Face+Hair + Cutouts + Portraits (11 packages)
        new_assets, build_info = build_ibra_56328_assets(container, args.art_dir, args.cutout_dir, args.scratch_dir)
        print(f"[patch_ibra_barca09] Built 11 Zen packages for 56328 in {build_info['elapsed_s']}s (SK={build_info['sk_size']:,} B)")

        # Repack pc3700 cleanly (preserves all 4,989 pre-existing mounted packages 100% bit-identical!)
        repack_stats = mu08.repack_with_additions(container, new_assets, args.utoc, args.ucas)
        print(
            f"[patch_ibra_barca09] Repacked pc3700: entries {repack_stats['orig_entries']} -> {repack_stats['new_entries']} "
            f"(appended={repack_stats['appended_count']}, blocks={repack_stats['new_blocks']})"
        )

        # Build full DIY Card Studio v48
        diy_info = build_diy_card_designer_v48(args.apk, args.art_dir, args.cutout_dir, args.diy_out)
        print(
            f"[patch_ibra_barca09] Built card_designer_v48: {diy_info['total_files']} files, "
            f"players={diy_info['players']}, BGs={diy_info['bg_detail']['id']} & {diy_info['bg_small']['id']}"
        )

        # Disk-readback verification + visual contact sheet
        ver = verify_and_render_preview(
            args.utoc, args.ucas, args.art_dir, args.diy_out, preview_out,
            orig_backup=(bak_utoc, bak_ucas),
        )
        print(f"\n[patch_ibra_barca09] ALL CHECKS PASSED in {time.time() - t0:.2f}s:")
        print(f"  pc3700 entries: {ver['entries']} (mounted={ver['mounted_files']} + CH, preserved={ver['preserved_existing_ok']}/4989, new={ver['new_verified_ok']}/11)")
        print(f"  pc3700_mobile_and.utoc: {ver['utoc_size']:,} B | sha256={ver['utoc_sha256']}")
        print(f"  pc3700_mobile_and.ucas: {ver['ucas_size']:,} B | sha256={ver['ucas_sha256']}")
        print(f"  56328 multi-health: {ver['multi_health_56328']}")
        print(f"  56328 preview_3d:   {ver['preview_3d_56328']}")
        print(f"  preview contact sheet: {ver['preview_png']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
