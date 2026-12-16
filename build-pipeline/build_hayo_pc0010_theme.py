#!/usr/bin/env python3
"""Build Wave 1A HAYO FOOTBALL Title Screen & Universal Backdrop IoStore container.

Target outputs (strict ownership):
- $HAYO_ASSETS_DIR/pc0010_mobile_and.utoc
- $HAYO_ASSETS_DIR/pc0010_mobile_and.ucas
- $HAYO_ASSETS_DIR/pc0010_mobile_and.pak (verbatim 365 B stub)
- Preview contact sheet (decoded from final written .utoc/.ucas):
  $HAYO_ARTIFACTS_DIR/preview_v46_wave1a_title_bg.png

Ground-truth format verified against HAYO_FOOTBALL_v42_RUST_SKILLS.apk:
- assets/pc0010_mobile_and.{utoc,ucas} mounts pre-Title at PakOrder = 5 (strictly
  overriding pad_ff_11/pc7000 and pad_ff_00/pc0102 at PakOrder = 4).
- IoStore v2 (TocHeaderSize = 144, ContainerFlags = 0x0b = Compressed|Encrypted|Indexed,
  unsigned, CompressionBlockSize = 65536, method = Zlib, AES-256-ECB with _RESOURCE_KEY).
- FIoChunkHash in UE4.26 Konami pc0010/pc9262/pc9270 uses SHA-1 (20B + 12B zero pad),
  verified 15/15 chunks in pc0010 and 10/10 in pc9270.
- All 12,569 existing pc0010 chunks are preserved byte-for-byte untouched in .ucas;
  updated ContainerHeader (chunk[0]) and 19 Wave 1A UI UTexture2D ZenPackages are
  appended cleanly on 64 KiB logical / 16-byte physical boundaries.
- CmnActivityIndicatorEFLogo_Mask (pc0102) is intentionally gated/omitted because
  pc0102.ucas lives on the companion resources APK (currently offline) and its mask
  format/SRGB/sampler/flipbook layout cannot be verified locally without guessing.
"""

from __future__ import annotations

import hashlib
import math
import os
import shutil
import struct
import sys
import time
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from paths_config import APKS_DIR, ARTIFACTS_DIR, FONTS_DIR, MODIFIED_ASSETS, PIPELINE_DIR, WORK_DIR, default_font_candidates

REPO_ROOT = WORK_DIR
for _sp in (str(PIPELINE_DIR), str(REPO_ROOT), str(REPO_ROOT / "decrypted_modules")):
    if _sp not in sys.path:
        sys.path.insert(0, _sp)

import diy_iostore  # city64 + blake3 reference implementations

# Verified single UE4 AES-256-ECB key (libUE4.so@0x00c38760 & app.imy::editor_portraits)
RESOURCE_KEY = bytes.fromhex(
    "4552d45005dfe94964893f4925ec747d3d591401e060ed8b3d58be5721c81295"
)

SOURCE_APK = Path(os.environ.get("HAYO_SRC_APK", str(APKS_DIR / "HAYO_FOOTBALL_v42_RUST_SKILLS.apk")))
ART_DIR = MODIFIED_ASSETS / "hayo_v46_art"
OUT_DIR = MODIFIED_ASSETS
OUT_UTOC = OUT_DIR / "pc0010_mobile_and.utoc"
OUT_UCAS = OUT_DIR / "pc0010_mobile_and.ucas"
OUT_PAK = OUT_DIR / "pc0010_mobile_and.pak"
PREVIEW_PATH = ARTIFACTS_DIR / "preview_v46_wave1a_title_bg.png"

# -----------------------------------------------------------------------------
# UCL / EA FC 25 Matchday Broadcast Palette & Typography Constants
# -----------------------------------------------------------------------------
NAVY_DEEP = (4, 10, 24)         # #040A18 Midnight Pitch Navy
NAVY_BASE = (8, 19, 38)         # #081326
CARBON_BLUE = (14, 31, 64)      # #0E1F40 Broadcast Carbon Blue
COBALT_MID = (29, 78, 216)      # #1D4ED8 Matchday Cobalt
COBALT_BRIGHT = (37, 99, 235)   # #2563EB
CYAN_ELECTRIC = (0, 212, 255)   # #00D4FF Electric Cyan
CYAN_GLOW = (56, 189, 248)      # #38BDF8
ICE_SILVER = (238, 245, 255)    # #EEF5FF
SILVER_SOFT = (184, 208, 236)   # #B8D0EC
CHROME_LIGHT = (216, 230, 248)  # #D8E6F8
SLATE_BORDER = (34, 62, 108)    # #223E6C

_CREST_CACHE: Optional[Image.Image] = None
_ART_CACHE: Dict[str, Image.Image] = {}


def load_broadcast_font(size: int, style: str = "Bold Condensed") -> ImageFont.FreeTypeFont:
    """Load Bahnschrift variable condensed broadcast font (or fallback) at exact pixel size."""
    bahn = FONTS_DIR / "bahnschrift.ttf"
    if bahn.is_file():
        f = ImageFont.truetype(str(bahn), max(8, int(round(size))))
        try:
            f.set_variation_by_name(style)
        except Exception:
            try:
                f.set_variation_by_name("Bold")
            except Exception:
                pass
        return f
    for cand in [FONTS_DIR / "ARIALNB.TTF", *default_font_candidates()]:
        if Path(cand).is_file():
            return ImageFont.truetype(str(cand), max(8, int(round(size))))
    return ImageFont.load_default()


def load_master_art(filename: str) -> Image.Image:
    """Load and cache one of the pre-generated AAA Nano Banana master artworks."""
    if filename not in _ART_CACHE:
        p = ART_DIR / filename
        assert p.is_file(), f"Missing master artwork: {p}"
        _ART_CACHE[filename] = Image.open(p).convert("RGB")
    return _ART_CACHE[filename]


def get_chrome_crest_rgba(size: Optional[int] = None, shadow: bool = False) -> Image.Image:
    """Flood-fill + edge-feathered RGBA alpha cutout of art_03_emblem_crest_1x1.jpg.

    Preserves 100% of the dark sapphire glass interior while cleanly removing the pure-black
    exterior background with zero black box and zero dark halo.
    """
    global _CREST_CACHE
    if _CREST_CACHE is None:
        rgb = np.array(load_master_art("art_03_emblem_crest_1x1.jpg"), dtype=np.uint8)
        h, w, _ = rgb.shape
        max_ch = rgb.max(axis=2)

        dark_mask = (max_ch <= 16).astype(np.uint8)
        ff_mask = np.zeros((h + 2, w + 2), dtype=np.uint8)
        work = dark_mask.copy()
        for sx, sy in [(0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1)]:
            if work[sy, sx] == 1:
                cv2.floodFill(work, ff_mask, (sx, sy), 2)
        exterior = (work == 2).astype(np.uint8)

        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        fg_bin = cv2.morphologyEx((1 - exterior).astype(np.uint8), cv2.MORPH_CLOSE, kernel)
        dist_in = cv2.distanceTransform(fg_bin, cv2.DIST_L2, 5)

        alpha = np.clip((dist_in - 0.35) / 1.85, 0.0, 1.0)
        rim_zone = (dist_in > 0.0) & (dist_in < 3.2)
        lum_alpha = np.clip((max_ch.astype(np.float32) - 8.0) / 34.0, 0.0, 1.0)
        alpha = np.where(rim_zone, np.minimum(alpha, lum_alpha), alpha)

        out_rgb = rgb.astype(np.float32)
        fringe = (alpha > 0.04) & (alpha < 0.96)
        inv_a = np.where(fringe, np.clip(1.0 / np.maximum(alpha, 0.28), 1.0, 2.2), 1.0)
        out_rgb = np.clip(out_rgb * inv_a[:, :, None], 0, 255).astype(np.uint8)
        out_a = np.clip(alpha * 255.0, 0, 255).astype(np.uint8)
        out_rgb[out_a == 0] = 0

        rgba = np.dstack([out_rgb, out_a])
        ys, xs = np.where(out_a > 12)
        y0, y1 = int(ys.min()), int(ys.max()) + 1
        x0, x1 = int(xs.min()), int(xs.max()) + 1
        bw, bh = x1 - x0, y1 - y0
        side = int(round(max(bw, bh) * 1.06))
        sq = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        crop = Image.fromarray(rgba[y0:y1, x0:x1], mode="RGBA")
        sq.paste(crop, ((side - bw) // 2, (side - bh) // 2), crop)
        _CREST_CACHE = sq

    base = _CREST_CACHE
    if size is not None:
        base = base.resize((size, size), Image.Resampling.LANCZOS)
    if not shadow:
        return base.copy()

    w, h = base.size
    pad = max(8, int(round(w * 0.14)))
    out = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    sh_a = base.getchannel("A")
    sh = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    sh_core = Image.new("RGBA", (w, h), (2, 8, 20, 210))
    sh_core.putalpha(sh_a)
    sh.paste(sh_core, (pad, pad + max(3, int(h * 0.04))), sh_core)
    sh = sh.filter(ImageFilter.GaussianBlur(radius=max(3.0, w * 0.045)))
    out = Image.alpha_composite(out, sh)
    out.alpha_composite(base, (pad, pad))
    return out


def fit_cover(
    img: Image.Image,
    target_w: int,
    target_h: int,
    focus_x: float = 0.5,
    focus_y: float = 0.5,
) -> Image.Image:
    """Aspect-preserving cover crop with controllable focal anchor (0..1)."""
    iw, ih = img.size
    scale = max(target_w / float(iw), target_h / float(ih))
    nw = max(target_w, int(round(iw * scale)))
    nh = max(target_h, int(round(ih * scale)))
    rs = img.resize((nw, nh), Image.Resampling.LANCZOS)
    x0 = int(round((nw - target_w) * np.clip(focus_x, 0.0, 1.0)))
    y0 = int(round((nh - target_h) * np.clip(focus_y, 0.0, 1.0)))
    return rs.crop((x0, y0, x0 + target_w, y0 + target_h))


def draw_metallic_text(
    canvas: Image.Image,
    text: str,
    x: float,
    y: float,
    font: ImageFont.FreeTypeFont,
    tracking: float = 0.0,
    top_rgb: Tuple[int, int, int] = (255, 255, 255),
    bot_rgb: Tuple[int, int, int] = (182, 210, 240),
    align: str = "left",
    shadow: bool = True,
    shadow_alpha: int = 195,
) -> Tuple[float, float, float, float]:
    """Draw tracked broadcast typography with metallic ice-silver vertical gradient and crisp shadow."""
    advances = [font.getlength(ch) for ch in text]
    total_w = sum(advances) + tracking * max(0, len(text) - 1)
    bb_ref = font.getbbox(text if text else "H")
    top_off = bb_ref[1]
    text_h = max(1, bb_ref[3] - bb_ref[1])

    if align == "center":
        start_x = x - total_w * 0.5
    elif align == "right":
        start_x = x - total_w
    else:
        start_x = x

    pad = max(12, int(round(text_h * 0.35)))
    bw = int(math.ceil(total_w)) + pad * 2
    bh = int(math.ceil(text_h)) + pad * 2

    mask = Image.new("L", (bw, bh), 0)
    md = ImageDraw.Draw(mask)
    cx = float(pad)
    for ch, adv in zip(text, advances):
        md.text((cx, pad - top_off), ch, font=font, fill=255)
        cx += adv + tracking

    if shadow:
        sh_rad = max(2.0, text_h * 0.065)
        sh_mask = mask.filter(ImageFilter.GaussianBlur(radius=sh_rad))
        sh_arr = (np.array(sh_mask, dtype=np.float32) * (shadow_alpha / 255.0)).astype(np.uint8)
        sh_img = Image.new("RGBA", (bw, bh), (2, 7, 18, 255))
        sh_img.putalpha(Image.fromarray(sh_arr, mode="L"))
        dx_s = max(2, int(round(text_h * 0.035)))
        dy_s = max(3, int(round(text_h * 0.055)))
        canvas.alpha_composite(sh_img, (int(round(start_x - pad + dx_s)), int(round(y - pad + dy_s))))

    yy = np.linspace(0.0, 1.0, bh, dtype=np.float32)[:, None]
    # Vertical gradient clamped tightly across glyph ascent..descent
    t = np.clip((yy * bh - pad) / max(1.0, float(text_h)), 0.0, 1.0)
    # Metallic chrome specular curve (slight bright ridge at upper-mid)
    t_curve = np.clip(t ** 1.15, 0.0, 1.0)
    r = np.broadcast_to((top_rgb[0] * (1.0 - t_curve) + bot_rgb[0] * t_curve).astype(np.uint8), (bh, bw))
    g = np.broadcast_to((top_rgb[1] * (1.0 - t_curve) + bot_rgb[1] * t_curve).astype(np.uint8), (bh, bw))
    b = np.broadcast_to((top_rgb[2] * (1.0 - t_curve) + bot_rgb[2] * t_curve).astype(np.uint8), (bh, bw))
    grad = Image.fromarray(np.dstack([r, g, b, np.array(mask, dtype=np.uint8)]), mode="RGBA")
    canvas.alpha_composite(grad, (int(round(start_x - pad)), int(round(y - pad))))
    return start_x, y, start_x + total_w, y + text_h


def draw_broadcast_slash_bar(
    canvas: Image.Image,
    x0: float,
    y: float,
    width: float,
    height: float,
    skew: float = 0.7,
) -> None:
    """Draw sleek UCL/EA FC angled electric-cyan-to-cobalt gradient broadcast slash accent bar."""
    W, H = canvas.size
    x0_i = max(0, int(math.floor(x0 - abs(height * skew) - 4)))
    x1_i = min(W, int(math.ceil(x0 + width + abs(height * skew) + 4)))
    y0_i = max(0, int(math.floor(y - 4)))
    y1_i = min(H, int(math.ceil(y + height + 4)))
    bw, bh = x1_i - x0_i, y1_i - y0_i
    if bw <= 0 or bh <= 0:
        return

    mask = Image.new("L", (bw, bh), 0)
    dx = height * skew
    lx0 = x0 - x0_i
    ly0 = y - y0_i
    pts = [
        (lx0 + dx, ly0),
        (lx0 + width + dx, ly0),
        (lx0 + width, ly0 + height),
        (lx0, ly0 + height),
    ]
    ImageDraw.Draw(mask).polygon(pts, fill=255)

    xx = np.linspace(0.0, 1.0, bw, dtype=np.float32)[None, :]
    # Electric Cyan (#00D4FF) -> Sky (#38BDF8) -> Matchday Cobalt (#1D4ED8) -> fade
    r = np.broadcast_to(np.interp(xx, [0.0, 0.35, 0.78, 1.0], [160, 0, 29, 20]).astype(np.uint8), (bh, bw))
    g = np.broadcast_to(np.interp(xx, [0.0, 0.35, 0.78, 1.0], [244, 212, 92, 48]).astype(np.uint8), (bh, bw))
    b = np.broadcast_to(np.interp(xx, [0.0, 0.35, 0.78, 1.0], [255, 255, 224, 140]).astype(np.uint8), (bh, bw))
    alpha_fade = np.broadcast_to(np.interp(xx, [0.0, 0.72, 1.0], [255, 235, 40]), (bh, bw))
    m_arr = (np.array(mask, dtype=np.float32) * (alpha_fade / 255.0)).astype(np.uint8)
    bar = Image.fromarray(np.dstack([r, g, b, m_arr]), mode="RGBA")
    canvas.alpha_composite(bar, (x0_i, y0_i))

# Verified UE4.26 ZenPackage global script object import indices (from pc9262 & pc3700)
IMPORT_TEXTURE2D = 0x5B93BCA796D1FA6F
IMPORT_CLASS = 0x51ACCED3DC7C0922
IMPORT_DEFAULT_TEXTURE2D = 0x6BFAD34AC8B1F6D0
NONE_U32 = 0xFFFFFFFF


@dataclass(frozen=True)
class Wave1ATarget:
    label: str
    rel_path: str       # Relative to ../../../PesMobile/Content/Assets/
    expected_cid: str   # Verified 12-byte FIoChunkId hex from pc7000/pc0102/pc1000
    width: int
    height: int
    num_mips: int
    has_alpha: bool
    address_clamp: bool
    kind: str


# All 19 verified Wave 1A UI textures (exact case-insensitive ChunkIds verified against
# companion_cache/pc7000_mobile_and.utoc, pc0102_mobile_and.utoc, pc1000_mobile_and.utoc)
WAVE1A_TARGETS: List[Wave1ATarget] = [
    # --- Title Screen Key Art (3 aspect ratios) ---
    Wave1ATarget(
        label="TitleImgWide",
        rel_path="ui/Data/Widget/General/Title/Title_Parts/Tex720/TitleImgWide.uasset",
        expected_cid="e39cf05d390ad6d300000002",
        width=1560, height=720, num_mips=1, has_alpha=False, address_clamp=True,
        kind="title_wide",
    ),
    Wave1ATarget(
        label="TitleImg1609",
        rel_path="ui/Data/Widget/General/Title/Title_Parts/Tex720/TitleImg1609.uasset",
        expected_cid="89304cbf08c015fd00000002",
        width=1280, height=720, num_mips=1, has_alpha=False, address_clamp=True,
        kind="title_1609",
    ),
    Wave1ATarget(
        label="TitleImg0403",
        rel_path="ui/Data/Widget/General/Title/Title_Parts/Tex720/TitleImg0403.uasset",
        expected_cid="30038bc72438908b00000002",
        width=1280, height=960, num_mips=1, has_alpha=False, address_clamp=True,
        kind="title_0403",
    ),
    # --- Corporate Splash (2 aspect ratios + 2 solid fill BGs) ---
    Wave1ATarget(
        label="TitleCorporate_Konami_Wide",
        rel_path="ui/Data/Widget/General/Title/TitleCorporate/Tex720/TitleCorporate_Konami_Wide.uasset",
        expected_cid="ae9243cedcf28f8d00000002",
        width=1560, height=720, num_mips=1, has_alpha=False, address_clamp=True,
        kind="corp_wide",
    ),
    Wave1ATarget(
        label="TitleCorporate_Konami",
        rel_path="ui/Data/Widget/General/Title/TitleCorporate/Tex720/TitleCorporate_Konami.uasset",
        expected_cid="42173b7df4638d9b00000002",
        width=1280, height=960, num_mips=1, has_alpha=False, address_clamp=True,
        kind="corp_0403",
    ),
    Wave1ATarget(
        label="TitleCorporate_BaseBg_Red",
        rel_path="ui/Data/Widget/General/Title/TitleCorporate/Tex720/TitleCorporate_BaseBg_Red.uasset",
        expected_cid="169f1227b67eedd400000002",
        width=4, height=4, num_mips=3, has_alpha=False, address_clamp=True,
        kind="solid_obsidian",
    ),
    Wave1ATarget(
        label="TitleCorporate_BaseBg_White",
        rel_path="ui/Data/Widget/General/Title/TitleCorporate/Tex720/TitleCorporate_BaseBg_White.uasset",
        expected_cid="91642fa5a78afb0a00000002",
        width=4, height=4, num_mips=3, has_alpha=False, address_clamp=True,
        kind="solid_obsidian",
    ),
    # --- Title Backdrop Fill, Menu Icons & Pulse Rings ---
    Wave1ATarget(
        label="Title_BgNavy",
        rel_path="ui/Data/Widget/General/Title/Title/Tex720/Title_BgNavy.uasset",
        expected_cid="7da4c0a481ad295a00000002",
        width=4, height=4, num_mips=3, has_alpha=False, address_clamp=True,
        kind="solid_obsidian",
    ),
    Wave1ATarget(
        label="Title_MenuIcon_0",
        rel_path="ui/Data/Widget/General/Title/Title/Tex720/Title_MenuIcon_0.uasset",
        expected_cid="c2ce567fe7f7219a00000002",
        width=84, height=84, num_mips=1, has_alpha=True, address_clamp=True,
        kind="icon_close",
    ),
    Wave1ATarget(
        label="Title_MenuIcon_1",
        rel_path="ui/Data/Widget/General/Title/Title/Tex720/Title_MenuIcon_1.uasset",
        expected_cid="762bb9e485982d0f00000002",
        width=84, height=84, num_mips=1, has_alpha=True, address_clamp=True,
        kind="icon_menu",
    ),
    Wave1ATarget(
        label="Title_MenuIcon_2",
        rel_path="ui/Data/Widget/General/Title/Title/Tex720/Title_MenuIcon_2.uasset",
        expected_cid="f2af0a0061d0697200000002",
        width=84, height=84, num_mips=1, has_alpha=True, address_clamp=True,
        kind="icon_settings",
    ),
    Wave1ATarget(
        label="Title_Circle_0",
        rel_path="ui/Data/Widget/General/Title/Title/Tex720/Title_Circle_0.uasset",
        expected_cid="5b073f0ce853888b00000002",
        width=68, height=68, num_mips=1, has_alpha=True, address_clamp=True,
        kind="circle_0",
    ),
    Wave1ATarget(
        label="Title_Circle_1",
        rel_path="ui/Data/Widget/General/Title/Title/Tex720/Title_Circle_1.uasset",
        expected_cid="cf8c7f4c33b9bf6e00000002",
        width=76, height=76, num_mips=1, has_alpha=True, address_clamp=True,
        kind="circle_1",
    ),
    # --- Title Download Progress Bar (9-slice UMG plates) ---
    Wave1ATarget(
        label="TitleDownloadProgressImg_Bar",
        rel_path="ui/Data/Widget/General/Title/TitleDownloadProgress/Tex720/TitleDownloadProgressImg_Bar.uasset",
        expected_cid="4eb9a83112b40bd600000002",
        width=32, height=16, num_mips=1, has_alpha=True, address_clamp=True,
        kind="dl_bar",
    ),
    Wave1ATarget(
        label="TitleDownloadProgressImg_BarBase",
        rel_path="ui/Data/Widget/General/Title/TitleDownloadProgress/Tex720/TitleDownloadProgressImg_BarBase.uasset",
        expected_cid="a54eb10794de04bd00000002",
        width=32, height=16, num_mips=1, has_alpha=True, address_clamp=True,
        kind="dl_bar_base",
    ),
    Wave1ATarget(
        label="TitleDownloadProgressImg_Base",
        rel_path="ui/Data/Widget/General/Title/TitleDownloadProgress/Tex720/TitleDownloadProgressImg_Base.uasset",
        expected_cid="1ca66130bb15ba1100000002",
        width=40, height=40, num_mips=1, has_alpha=True, address_clamp=True,
        kind="dl_base",
    ),
    # --- Universal Menu Backdrops (Home, MyTeam, GamePlan, SkillTraining, Shop, Extras) ---
    Wave1ATarget(
        label="BGCommonWide",
        rel_path="ui/Data/Widget/Parts/Components/BG/SwitchBG_Original/Tex720/BGCommonWide.uasset",
        expected_cid="8b7f2ac4009f053700000002",
        width=1560, height=720, num_mips=1, has_alpha=False, address_clamp=True,
        kind="bg_common_wide",
    ),
    Wave1ATarget(
        label="BGCommon1609",
        rel_path="ui/Data/Widget/Parts/Components/BG/SwitchBG_Original/Tex720/BGCommon1609.uasset",
        expected_cid="bb7a0d4276ef1f6900000002",
        width=1920, height=1080, num_mips=1, has_alpha=False, address_clamp=True,
        kind="bg_common_1609",
    ),
    Wave1ATarget(
        label="BGCommon0403",
        rel_path="ui/Data/Widget/Parts/Components/BG/SwitchBG_Original/Tex720/BGCommon0403.uasset",
        expected_cid="91139199371eccbd00000002",
        width=1280, height=960, num_mips=1, has_alpha=False, address_clamp=True,
        kind="bg_common_0403",
    ),
]


# =============================================================================
# Crypto & Hashing Helpers
# =============================================================================

def aes_ecb_encrypt(data: bytes) -> bytes:
    assert len(data) % 16 == 0, f"AES-ECB input not 16B aligned: {len(data)}"
    enc = Cipher(algorithms.AES(RESOURCE_KEY), modes.ECB()).encryptor()
    return enc.update(data) + enc.finalize()


def aes_ecb_decrypt(data: bytes) -> bytes:
    assert len(data) % 16 == 0, f"AES-ECB input not 16B aligned: {len(data)}"
    dec = Cipher(algorithms.AES(RESOURCE_KEY), modes.ECB()).decryptor()
    return dec.update(data) + dec.finalize()


def city64_utf16le_lower(text: str) -> int:
    return diy_iostore.city64(text.lower().encode("utf-16le"))


def city64_ascii_lower(text: str) -> int:
    return diy_iostore.city64(text.lower().encode("ascii"))


def package_id_for_rel(rel_path: str) -> int:
    assert rel_path.endswith(".uasset")
    pkg_path = "/Game/Assets/" + rel_path[:-7]
    return city64_utf16le_lower(pkg_path)


def chunk_id_for_rel(rel_path: str) -> bytes:
    pid = package_id_for_rel(rel_path)
    return struct.pack("<Q", pid) + b"\x00\x00\x00\x02"


def split_ue_fname(name: str) -> Tuple[str, int]:
    """Exact UE4.26 FName::SplitNameWithCheck (UnrealNames.cpp).

    Trailing '_0' or '_[1-9][0-9]*' (with value < 0x7FFFFFFF, no multi-digit leading zero)
    splits into (base_string, int(digits) + 1). All other names return (name, 0).
    Verified bit-for-bit against Konami pc9263 extra_20077.uasset & pc0010 _0/_1/_2/_00/_0001 assets.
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


def make_public_export_hash(pkg_path: str, obj_name: str) -> int:
    raw = city64_utf16le_lower(f"{pkg_path}/{obj_name}")
    return (raw & 0x3FFFFFFFFFFFFFFF) | 0x8000000000000000


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            buf = f.read(1024 * 1024)
            if not buf:
                break
            h.update(buf)
    return h.hexdigest()


# =============================================================================
# UE4.26 ZenPackage UTexture2D Serializer & Independent Decoder
# =============================================================================

def image_to_bgra_mips(img: Image.Image, width: int, height: int, num_mips: int) -> List[Tuple[int, int, bytes]]:
    rgba = img.convert("RGBA")
    if rgba.size != (width, height):
        rgba = rgba.resize((width, height), Image.Resampling.LANCZOS)
    mips: List[Tuple[int, int, bytes]] = []
    cur_w, cur_h = width, height
    for mi in range(num_mips):
        m_img = rgba if mi == 0 else rgba.resize((cur_w, cur_h), Image.Resampling.LANCZOS)
        bgra = m_img.tobytes("raw", "BGRA")
        assert len(bgra) == cur_w * cur_h * 4
        mips.append((cur_w, cur_h, bgra))
        cur_w = max(1, cur_w // 2)
        cur_h = max(1, cur_h // 2)
    return mips


def build_zen_texture2d(
    pkg_path: str,
    obj_name: str,
    width: int,
    height: int,
    mip_list: Sequence[Tuple[int, int, bytes]],
    fmt_str: str = "PF_B8G8R8A8",
    lighting_guid: Optional[bytes] = None,
    address_clamp: bool = True,
    never_stream: bool = True,
    cooked_hdr_diff: int = 175,
) -> bytes:
    """Serialize an exact UE4.26 ZenPackage UTexture2D (verified bit-exact vs pc9262, pc9263 & pc3700)."""
    if lighting_guid is None:
        lighting_guid = hashlib.md5(f"HAYO26_WAVE1A:{pkg_path}".encode("utf-8")).digest()

    # UE4.26 canonical FName number splitting: NameMap stores ONLY base strings without '_0'/'_1'/'_2'
    # while FMappedName carries Number = suffix + 1 in its upper 32 bits (PublicExportHash uses full string).
    pkg_base, pkg_num = split_ue_fname(pkg_path)
    obj_base, obj_num = split_ue_fname(obj_name)

    names_set = {
        pkg_base, "/Script/CoreUObject", "/Script/Engine",
        "ByteProperty", "Class", "Default__Texture2D",
        "Guid", "ImportedSize", "IntPoint", "LightingGuid", "LODGroup",
        obj_base, "None", "Package", fmt_str,
        "StructProperty", "Texture2D", "TextureGroup", "TEXTUREGROUP_UI",
    }
    if never_stream:
        names_set.add("BoolProperty")
        names_set.add("NeverStream")
    if address_clamp:
        names_set.update(["AddressX", "AddressY", "TA_Clamp", "TextureAddress"])

    for s in names_set:
        assert split_ue_fname(s)[1] == 0, f"Non-canonical numbered FName in NameMap: {s!r}"

    names = sorted(names_set, key=lambda s: s.lower())
    nidx = {s: i for i, s in enumerate(names)}

    def fname(s: str, num: int = 0) -> bytes:
        return struct.pack("<II", nidx[s], num)

    def fm_u64(s: str, num: int = 0) -> int:
        return nidx[s] | (num << 32)

    nm_names = b"".join(len(s).to_bytes(2, "big") + s.encode("ascii") for s in names)
    nm_pad = (-len(nm_names)) % 8
    nm_hashes = struct.pack("<Q", 0xC1640000) + b"".join(
        struct.pack("<Q", city64_ascii_lower(s)) for s in names
    )

    nm_off = 64
    nh_off = nm_off + len(nm_names) + nm_pad
    imp_off = nh_off + len(nm_hashes)
    exp_off = imp_off + 24
    eb_off = exp_off + 72
    gd_off = eb_off + 24
    gd_sz = 4
    ser_start = gd_off + gd_sz
    cooked_hdr_sz = ser_start + cooked_hdr_diff

    props = bytearray()
    if address_clamp:
        for prop_n in ("AddressX", "AddressY"):
            props += (
                fname(prop_n)
                + fname("ByteProperty")
                + struct.pack("<II", 8, 0)
                + fname("TextureAddress")
                + b"\x00"
                + fname("TA_Clamp")
            )
    props += (
        fname("ImportedSize")
        + fname("StructProperty")
        + struct.pack("<II", 8, 0)
        + fname("IntPoint")
        + (b"\x00" * 16)
        + b"\x00"
        + struct.pack("<ii", width, height)
    )
    props += (
        fname("LightingGuid")
        + fname("StructProperty")
        + struct.pack("<II", 16, 0)
        + fname("Guid")
        + (b"\x00" * 16)
        + b"\x00"
        + lighting_guid
    )
    props += (
        fname("LODGroup")
        + fname("ByteProperty")
        + struct.pack("<II", 8, 0)
        + fname("TextureGroup")
        + b"\x00"
        + fname("TEXTUREGROUP_UI")
    )
    if never_stream:
        props += fname("NeverStream") + fname("BoolProperty") + struct.pack("<II", 0, 0) + b"\x01\x00"
    props += fname("None")

    body_pre = bytearray()
    body_pre += struct.pack("<I", 0) + b"\x01\x00\x01\x00" + struct.pack("<I", 1) + fname(fmt_str)
    skip_off_pos = len(body_pre)
    body_pre += struct.pack("<q", 0)
    fstr = fmt_str.encode("ascii") + b"\x00"
    body_pre += struct.pack("<IIIi", width, height, 1, len(fstr)) + fstr + struct.pack("<ii", 0, len(mip_list))

    mips_buf = bytearray()
    base_before_mips = ser_start + len(props) + len(body_pre)
    for mw, mh, mbytes in mip_list:
        mips_buf += struct.pack("<i", 1)
        data_file_off = cooked_hdr_diff + base_before_mips + len(mips_buf) + 20
        mips_buf += struct.pack("<IIIq", 0x48, len(mbytes), len(mbytes), data_file_off)
        mips_buf += mbytes
        mips_buf += struct.pack("<iii", mw, mh, 1)

    trailer = struct.pack("<I", 0) + fname("None")
    total_len = base_before_mips + len(mips_buf) + len(trailer)
    struct.pack_into("<q", body_pre, skip_off_pos, cooked_hdr_diff + (total_len - 8))

    export_payload = bytes(props) + bytes(body_pre) + bytes(mips_buf) + trailer
    summary = struct.pack(
        "<QQ12I",
        fm_u64(pkg_base, pkg_num),
        fm_u64(pkg_base, pkg_num),
        0x80000000,
        cooked_hdr_sz,
        nm_off, len(nm_names),
        nh_off, len(nm_hashes),
        imp_off, exp_off, eb_off, gd_off, gd_sz, 0,
    )
    import_map = struct.pack("<3Q", IMPORT_TEXTURE2D, IMPORT_CLASS, IMPORT_DEFAULT_TEXTURE2D)
    export_map = struct.pack(
        "<QQQQQQQQII",
        cooked_hdr_sz,
        len(export_payload),
        fm_u64(obj_base, obj_num),
        0xFFFFFFFFFFFFFFFF,
        IMPORT_TEXTURE2D,
        0xFFFFFFFFFFFFFFFF,
        IMPORT_DEFAULT_TEXTURE2D,
        make_public_export_hash(pkg_path, obj_name),
        0x0000000B,
        0,
    )
    export_bundles = struct.pack("<6I", 0, 2, 0, 0, 0, 1)
    graph_data = struct.pack("<I", 0)
    out = (
        summary
        + nm_names
        + (b"\x00" * nm_pad)
        + nm_hashes
        + import_map
        + export_map
        + export_bundles
        + graph_data
        + export_payload
    )
    assert len(out) == total_len
    return out


def decode_zen_texture2d(uasset: bytes) -> Tuple[Image.Image, Dict[str, object]]:
    """Independently parse and validate every field of a UE4.26 ZenPackage UTexture2D."""
    vals = struct.unpack_from("<QQ12I", uasset, 0)
    (
        name_idx, src_idx, pkg_flags, cooked_hdr,
        nm_off, nm_sz, nh_off, nh_sz,
        imp_off, exp_off, eb_off, gd_off, gd_sz, _pad,
    ) = vals
    assert pkg_flags == 0x80000000
    assert nm_off == 64

    pos = nm_off
    nmap: List[str] = []
    while pos < nm_off + nm_sz:
        nlen = int.from_bytes(uasset[pos : pos + 2], "big")
        pos += 2
        nmap.append(uasset[pos : pos + nlen].decode("ascii"))
        pos += nlen
    assert pos == nm_off + nm_sz

    # Verify NameMapHashes algorithm, canonical FName form, and every single name hash!
    algo = struct.unpack_from("<Q", uasset, nh_off)[0]
    assert algo == 0xC1640000
    assert nh_sz == 8 + len(nmap) * 8
    for i, s in enumerate(nmap):
        assert split_ue_fname(s)[1] == 0, f"Illegal unsplit numbered FName in NameMap[{i}]: {s!r}"
        stored_h = struct.unpack_from("<Q", uasset, nh_off + 8 + i * 8)[0]
        assert stored_h == city64_ascii_lower(s), f"NameMap hash mismatch at {i}: {s}"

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
    exp = struct.unpack_from("<QQQQQQQQII", uasset, exp_off)
    assert exp[0] == cooked_hdr
    assert exp[1] == len(uasset) - ser_start
    assert name_idx == src_idx, "Summary.Name != Summary.SourceName"
    pkg_base, pkg_num, pkg_name = decode_fm(name_idx)
    obj_base, obj_num, obj_name = decode_fm(exp[2])
    assert exp[7] == make_public_export_hash(pkg_name, obj_name), "PublicExportHash mismatch"

    # Walk FPropertyTags
    p = ser_start
    while True:
        ni, _ = struct.unpack_from("<II", uasset, p)
        p += 8
        pn = nmap[ni]
        if pn == "None":
            break
        ti, _ = struct.unpack_from("<II", uasset, p)
        p += 8
        pt = nmap[ti]
        psz, _ = struct.unpack_from("<II", uasset, p)
        p += 8
        if pt == "StructProperty":
            p += 8 + 16 + 1 + psz
        elif pt == "ByteProperty":
            ei, _ = struct.unpack_from("<II", uasset, p)
            p += 8 + 1 + (psz if nmap[ei] == "None" else 8)
        elif pt == "BoolProperty":
            p += 2
        else:
            p += 1 + psz

    # Parse UTexture2D::Serialize body
    uobj_guid = struct.unpack_from("<I", uasset, p)[0]
    assert uobj_guid == 0
    p += 4
    assert uasset[p : p + 4] == b"\x01\x00\x01\x00"
    p += 4
    bcooked = struct.unpack_from("<I", uasset, p)[0]
    assert bcooked == 1
    p += 4
    pfn_i, _ = struct.unpack_from("<II", uasset, p)
    p += 8
    skip_off = struct.unpack_from("<q", uasset, p)[0]
    p += 8
    assert skip_off == diff + len(uasset) - 8, f"SkipOffset mismatch: {skip_off}"

    sx, sy, packed = struct.unpack_from("<III", uasset, p)
    p += 12
    fslen = struct.unpack_from("<i", uasset, p)[0]
    p += 4
    fmt_str = uasset[p : p + fslen - 1].decode("ascii")
    assert fmt_str == nmap[pfn_i]
    p += fslen
    fmip, nmips = struct.unpack_from("<ii", uasset, p)
    p += 8
    assert fmip == 0 and nmips >= 1

    mip0_img: Optional[Image.Image] = None
    mips_info = []
    for mi in range(nmips):
        mcooked = struct.unpack_from("<i", uasset, p)[0]
        assert mcooked == 1
        p += 4
        bflags, ecnt, dsz, foff = struct.unpack_from("<IIIq", uasset, p)
        p += 20
        assert bflags == 0x48 and ecnt == dsz
        assert foff == p + diff, f"Mip {mi} OffsetInFile mismatch: {foff} != {p + diff}"
        payload = uasset[p : p + dsz]
        p += dsz
        mx, my, mz = struct.unpack_from("<iii", uasset, p)
        p += 12
        assert mz == 1
        assert fmt_str == "PF_B8G8R8A8" and dsz == mx * my * 4
        mips_info.append((mx, my, dsz))
        if mi == 0:
            mip0_img = Image.frombytes("RGBA", (mx, my), payload, "raw", "BGRA")

    assert len(uasset) - p == 12
    t_zero, t_none_idx, t_none_num = struct.unpack_from("<3I", uasset, p)
    assert t_zero == 0 and nmap[t_none_idx] == "None" and t_none_num == 0
    assert mip0_img is not None
    a_min, a_max = mip0_img.getchannel("A").getextrema()
    return mip0_img, {
        "pkg": pkg_name,
        "obj": obj_name,
        "pkg_num": pkg_num,
        "obj_num": obj_num,
        "w": sx,
        "h": sy,
        "fmt": fmt_str,
        "num_mips": nmips,
        "mips": mips_info,
        "alpha_min": a_min,
        "alpha_max": a_max,
        "uasset_bytes": len(uasset),
    }


# =============================================================================
# AAA UCL / EA FC 25 Matchday Broadcast Artwork Generators (HAYO FOOTBALL v46)
# =============================================================================

def _prepare_title_hero_photo(rw: int, rh: int) -> Image.Image:
    """Prepare art_01_title_hero_16x9.jpg seamlessly across 20:9 Wide, 16:9, and 4:3 aspects.

    Preserves 100% of the rim-lit superstar on the right + match ball on pitch without
    cropping head or boots, while providing rich dark European night sky on upper-left.
    """
    src = load_master_art("art_01_title_hero_16x9.jpg")  # 1344x756 (exact 16:9)
    aspect = rw / float(rh)

    if aspect > 1.82:
        # 1560x720 Wide (2.17:1): fit full height so player head & boots are 100% uncropped,
        # align art_01 cleanly on the right, and smoothly outpaint dark night stadium sky on left!
        fit_w = int(round(rh * (src.width / float(src.height))))
        right_panel = src.resize((fit_w, rh), Image.Resampling.LANCZOS)
        ext_w = rw - fit_w
        arr_r = np.array(right_panel, dtype=np.float32)

        # Sample smooth vertical profile from leftmost 48px strip of art_01 and blend softly to deep navy
        strip = arr_r[:, : max(32, int(fit_w * 0.045)), :]
        col_mean = strip.mean(axis=1, keepdims=True)  # (rh, 1, 3)
        # Smooth outpaint extension on the left with subtle night-sky darkening toward far left edge
        t_ext = np.linspace(0.0, 1.0, ext_w, dtype=np.float32)[None, :, None]
        navy_col = np.array(NAVY_DEEP, dtype=np.float32)[None, None, :]
        # Smooth horizontal ramp + subtle vertical rain-mist continuity from left mirror strip
        mirror_w = min(ext_w + 96, fit_w // 3)
        mir = arr_r[:, :mirror_w, :][:, ::-1, :]
        mir_rs = cv2.resize(mir, (ext_w, rh), interpolation=cv2.INTER_CUBIC)
        mir_blur = cv2.GaussianBlur(mir_rs, (0, 0), sigmaX=max(8.0, ext_w * 0.09), sigmaY=max(6.0, rh * 0.02))
        blend_w = 0.55 * (t_ext ** 0.75) + 0.15
        left_ext = mir_blur * blend_w + (col_mean * 0.65 + navy_col * 0.35) * (1.0 - blend_w)

        full = np.concatenate([left_ext, arr_r], axis=1)
        # Feather seam across ext_w +- 40px so transition is 100% invisible
        seam_r = max(24, int(rw * 0.028))
        x_s0 = max(0, ext_w - seam_r)
        x_s1 = min(rw, ext_w + seam_r)
        seam_blur = cv2.GaussianBlur(full[:, x_s0:x_s1, :], (0, 0), sigmaX=seam_r * 0.45, sigmaY=2.0)
        xs = np.linspace(-1.0, 1.0, x_s1 - x_s0, dtype=np.float32)[None, :, None]
        w_seam = np.exp(-((xs / 0.52) ** 2)) * 0.85
        full[:, x_s0:x_s1, :] = full[:, x_s0:x_s1, :] * (1.0 - w_seam) + seam_blur * w_seam
        base = Image.fromarray(np.clip(full, 0, 255).astype(np.uint8), mode="RGB")
    elif aspect < 1.55:
        # 1280x960 (4:3): bias focus slightly right (0.68) so player + ball stay framed cleanly
        # while retaining ample dark sky on upper-left for our lockup
        base = fit_cover(src, rw, rh, focus_x=0.68, focus_y=0.50)
    else:
        # 1280x720 (exact 16:9)
        base = src.resize((rw, rh), Image.Resampling.LANCZOS)

    # Subtle UCL/EA FC 25 broadcast cinematic grading + readability vignettes
    arr = np.array(base, dtype=np.float32)
    yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
    xn = xx / max(rw - 1, 1)
    yn = yy / max(rh - 1, 1)

    # Smooth bottom dark-navy vignette so UE4 Tap-to-Start / Title_Circle / Title_MenuIcon pop sharply
    bot_t = np.clip((yn - 0.72) / 0.28, 0.0, 1.0)
    bot_v = 1.0 - 0.68 * (bot_t ** 1.55)

    # Subtle upper-left sky deepening (soft radial, NOT a box!) so chrome typography reads crisply
    ul_d = np.hypot((xn - 0.20) * 1.45, (yn - 0.36) * 1.55)
    ul_soft = 1.0 - 0.24 * np.exp(-(ul_d ** 2) / 0.26)

    # Cool midnight-blue atmospheric shadow floor
    scale = bot_v * ul_soft
    navy_f = np.array(NAVY_DEEP, dtype=np.float32)[None, None, :]
    arr = arr * scale[:, :, None] + navy_f * (1.0 - scale[:, :, None]) * 0.65

    # Slight contrast + cool highlights polish
    arr = np.clip((arr - 128.0) * 1.05 + 128.0, 0, 255)
    # Add whisper-subtle cyan volumetric rim accent in upper-left behind crest
    crest_aura = np.exp(-(((xn - 0.22) / 0.16) ** 2 + ((yn - 0.24) / 0.18) ** 2))
    arr[:, :, 0] = np.clip(arr[:, :, 0] + crest_aura * 2.0, 0, 255)
    arr[:, :, 1] = np.clip(arr[:, :, 1] + crest_aura * 16.0, 0, 255)
    arr[:, :, 2] = np.clip(arr[:, :, 2] + crest_aura * 28.0, 0, 255)

    rgba = np.dstack([arr.astype(np.uint8), np.full((rh, rw), 255, dtype=np.uint8)])
    return Image.fromarray(rgba, mode="RGBA")


def render_title_key_art(width: int, height: int) -> Image.Image:
    """Render AAA UCL / EA FC 25 HAYO FOOTBALL Title Screen (2x SSAA, hero unobstructed right)."""
    ssaa = 2
    rw, rh = width * ssaa, height * ssaa
    canvas = _prepare_title_hero_photo(rw, rh)
    aspect = width / float(height)

    # Safe left-upper sky column: hero footballer sits right-of-center (x ~ 62%..84%)
    if aspect >= 2.0:
        col_x = rw * 0.068
        scale_ref = rh * 1.14
        crest_y = rh * 0.115
    elif aspect >= 1.55:
        col_x = rw * 0.056
        scale_ref = rh * 1.08
        crest_y = rh * 0.115
    else:
        # 4:3 tablet: keep lockup tight in upper-left sky cleanly clear of player & floodlight
        col_x = rw * 0.052
        scale_ref = rw * 0.56
        crest_y = rh * 0.105

    # 1. Clean 3D Brushed-Titanium & Sapphire Starball Crest (art_03 alpha cutout)
    crest_sz = int(round(scale_ref * 0.225))
    crest = get_chrome_crest_rgba(crest_sz, shadow=True)
    # Subtle electric-cyan atmospheric halo behind crest
    glow = Image.new("RGBA", (rw, rh), (0, 0, 0, 0))
    gcx = col_x + crest_sz * 0.52
    gcy = crest_y + crest_sz * 0.52
    gr = crest_sz * 0.72
    ImageDraw.Draw(glow).ellipse([gcx - gr, gcy - gr, gcx + gr, gcy + gr], fill=(0, 212, 255, 42))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=crest_sz * 0.34))
    canvas = Image.alpha_composite(canvas, glow)
    pad_c = (crest.width - crest_sz) // 2
    canvas.alpha_composite(crest, (int(round(col_x - pad_c)), int(round(crest_y - pad_c))))

    # 2. Bold Condensed Broadcast Wordmark: stacked HAYO / FOOTBALL lockup
    y_hayo = crest_y + crest_sz + scale_ref * 0.022
    f_hayo = load_broadcast_font(int(round(scale_ref * 0.148)), "Bold Condensed")
    _, _, hayo_x1, hayo_y1 = draw_metallic_text(
        canvas,
        "HAYO",
        x=col_x,
        y=y_hayo,
        font=f_hayo,
        tracking=scale_ref * 0.010,
        top_rgb=(255, 255, 255),
        bot_rgb=(204, 224, 248),
        align="left",
        shadow=True,
        shadow_alpha=215,
    )

    y_fb = hayo_y1 + scale_ref * 0.012
    f_fb = load_broadcast_font(int(round(scale_ref * 0.090)), "Bold Condensed")
    _, _, fb_x1, fb_y1 = draw_metallic_text(
        canvas,
        "FOOTBALL",
        x=col_x,
        y=y_fb,
        font=f_fb,
        tracking=scale_ref * 0.019,
        top_rgb=(228, 240, 255),
        bot_rgb=(150, 186, 228),
        align="left",
        shadow=True,
        shadow_alpha=210,
    )

    # 3. Crisp angled Electric-Cyan -> Matchday Cobalt broadcast accent slash bar
    bar_y = fb_y1 + scale_ref * 0.024
    bar_w = max(fb_x1 - col_x, scale_ref * 0.44)
    bar_h = max(6.0, scale_ref * 0.0095)
    draw_broadcast_slash_bar(canvas, col_x, bar_y, bar_w, bar_h, skew=0.75)

    # 4. Crisp broadcast edition subtitle with electric-cyan separators (compact so 4:3 stays in dark sky)
    sub_y = bar_y + bar_h + scale_ref * 0.020
    f_sub = load_broadcast_font(int(round(scale_ref * 0.032)), "SemiBold Condensed")
    parts = [
        ("SEASON 26", (238, 245, 255), (195, 218, 244)),
        ("  |  ", (0, 212, 255), (0, 178, 235)),
        ("MATCHDAY EDITION", (216, 230, 248), (172, 200, 232)),
        ("  |  ", (0, 212, 255), (0, 178, 235)),
        ("@Hayoyoyoj", (136, 224, 255), (56, 189, 248)),
    ]
    cur_x = col_x
    trk_sub = scale_ref * 0.0028
    for seg, trgb, brgb in parts:
        _, _, cur_x, _ = draw_metallic_text(
            canvas, seg, x=cur_x, y=sub_y, font=f_sub, tracking=trk_sub,
            top_rgb=trgb, bot_rgb=brgb, align="left", shadow=True, shadow_alpha=200,
        )

    # Subtle bottom-left technical broadcast micro-rule far clear of bottom-center UE4 widgets
    return canvas.resize((width, height), Image.Resampling.LANCZOS).convert("RGBA")


def render_bg_common(width: int, height: int, calm_center: float = 0.42) -> Image.Image:
    """Render AAA elevated night stadium bokeh + prism glass edge facets backdrop (art_04).

    Calm dark midnight-navy center guarantees razor-sharp white/cyan menu readability.
    """
    src = load_master_art("art_04_bg_stadium_ui_16x9.jpg")
    base = fit_cover(src, width, height, focus_x=0.5, focus_y=0.48)
    arr = np.array(base, dtype=np.float32)

    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    xn = (xx / max(width - 1, 1)) - 0.5
    yn = (yy / max(height - 1, 1)) - 0.5

    # Calm central menu readability zone + subtle bottom dock grounding
    center_r = np.hypot(xn * 1.45, (yn - 0.06) * 1.55)
    center_calm = 1.0 - calm_center * np.exp(-(center_r ** 2) / 0.34)
    bot_t = np.clip((yn + 0.5 - 0.72) / 0.28, 0.0, 1.0)
    bot_v = 1.0 - 0.32 * (bot_t ** 1.4)

    scale = center_calm * bot_v
    navy_f = np.array(NAVY_DEEP, dtype=np.float32)[None, None, :]
    arr = arr * scale[:, :, None] + navy_f * (1.0 - scale[:, :, None]) * 0.78

    # Subtle top electric-cyan broadcast hairline pulse (2px at top edge)
    rgba = np.dstack([np.clip(arr, 0, 255).astype(np.uint8), np.full((height, width), 255, dtype=np.uint8)])
    return Image.fromarray(rgba, mode="RGBA")


def render_corporate_splash(width: int, height: int) -> Image.Image:
    """Render sleek AAA HAYO FOOTBALL corporate studio ident on art_04 stadium glass backdrop."""
    ssaa = 2
    rw, rh = width * ssaa, height * ssaa
    canvas = render_bg_common(rw, rh, calm_center=0.34)
    cx = rw * 0.5
    aspect = width / float(height)
    scale_ref = rh if aspect >= 1.5 else int(round(rw * 0.64))

    # Subtle radial electric-cyan studio halo behind centered 3D crest
    crest_cy = rh * 0.335
    crest_sz = int(round(scale_ref * 0.375))
    glow = Image.new("RGBA", (rw, rh), (0, 0, 0, 0))
    gr = crest_sz * 0.78
    ImageDraw.Draw(glow).ellipse([cx - gr, crest_cy - gr, cx + gr, crest_cy + gr], fill=(0, 212, 255, 44))
    glow = glow.filter(ImageFilter.GaussianBlur(radius=crest_sz * 0.32))
    canvas = Image.alpha_composite(canvas, glow)

    crest = get_chrome_crest_rgba(crest_sz, shadow=True)
    canvas.alpha_composite(
        crest,
        (int(round(cx - crest.width * 0.5)), int(round(crest_cy - crest.height * 0.5))),
    )

    # Metallic condensed HAYO FOOTBALL wordmark
    f_title = load_broadcast_font(int(round(scale_ref * 0.108)), "Bold Condensed")
    x0, _, x1, y1 = draw_metallic_text(
        canvas,
        "HAYO FOOTBALL",
        x=cx,
        y=rh * 0.545,
        font=f_title,
        tracking=scale_ref * 0.018,
        top_rgb=(255, 255, 255),
        bot_rgb=(190, 216, 245),
        align="center",
        shadow=True,
        shadow_alpha=210,
    )

    # Centered electric-cyan -> cobalt broadcast divider bar
    bar_w = min(rw * 0.38, max(x1 - x0, scale_ref * 0.56))
    bar_y = y1 + scale_ref * 0.028
    bar_h = max(6.0, scale_ref * 0.0085)
    draw_broadcast_slash_bar(canvas, cx - bar_w * 0.5, bar_y, bar_w, bar_h, skew=0.8)

    # Subtitle
    f_sub = load_broadcast_font(int(round(scale_ref * 0.036)), "SemiBold Condensed")
    draw_metallic_text(
        canvas,
        "SEASON 26   ·   RUST ARM64 ENGINE   ·   @Hayoyoyoj",
        x=cx,
        y=bar_y + bar_h + scale_ref * 0.026,
        font=f_sub,
        tracking=scale_ref * 0.006,
        top_rgb=(220, 238, 255),
        bot_rgb=(132, 188, 236),
        align="center",
        shadow=True,
        shadow_alpha=185,
    )

    return canvas.resize((width, height), Image.Resampling.LANCZOS).convert("RGBA")


def render_solid_obsidian(width: int, height: int) -> Image.Image:
    return Image.new("RGBA", (width, height), (*NAVY_DEEP, 255))


def render_title_menu_icon(kind: str, size: int = 84) -> Image.Image:
    """Render 4x SSAA sleek frosted midnight-navy glass circular Title icons with ice-white + cyan rim."""
    ss = 4
    s = size * ss
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    cx = cy = s * 0.5
    pad = s * 0.065
    r_outer = s * 0.5 - pad

    # Subtle outer electric-cyan rim glow
    glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    ImageDraw.Draw(glow).ellipse(
        [cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer],
        outline=(0, 212, 255, 130),
        width=max(6, int(round(s * 0.048))),
    )
    glow = glow.filter(ImageFilter.GaussianBlur(radius=s * 0.024))
    img = Image.alpha_composite(img, glow)

    # Frosted midnight-cobalt glass disc interior (vertical gradient)
    yy = np.linspace(0.0, 1.0, s, dtype=np.float32)[:, None]
    r_g = np.broadcast_to((18.0 * (1.0 - yy) + 5.0 * yy).astype(np.uint8), (s, s))
    g_g = np.broadcast_to((40.0 * (1.0 - yy) + 13.0 * yy).astype(np.uint8), (s, s))
    b_g = np.broadcast_to((84.0 * (1.0 - yy) + 32.0 * yy).astype(np.uint8), (s, s))
    disc = Image.fromarray(np.dstack([r_g, g_g, b_g, np.full((s, s), 205, dtype=np.uint8)]), mode="RGBA")
    dmask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(dmask).ellipse([cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer], fill=255)
    disc.putalpha(Image.fromarray(np.minimum(np.array(disc.getchannel("A")), np.array(dmask)), mode="L"))
    img = Image.alpha_composite(img, disc)

    # Top inner glass specular arc + crisp ice-white outer rim
    d = ImageDraw.Draw(img)
    ring_w = max(4, int(round(s * 0.032)))
    d.ellipse(
        [cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer],
        outline=(232, 244, 255, 248),
        width=ring_w,
    )
    r_in = r_outer - ring_w * 1.4
    d.ellipse(
        [cx - r_in, cy - r_in, cx + r_in, cy + r_in],
        outline=(0, 212, 255, 92),
        width=max(2, int(round(s * 0.010))),
    )

    fg = (242, 248, 255, 255)
    cyan_accent = (0, 212, 255, 255)

    if kind == "icon_close":
        arm = s * 0.185
        sw = max(6, int(round(s * 0.056)))
        d.line([(cx - arm, cy - arm), (cx + arm, cy + arm)], fill=fg, width=sw)
        d.line([(cx + arm, cy - arm), (cx - arm, cy + arm)], fill=fg, width=sw)
        cr = sw * 0.5
        for ex, ey in [
            (cx - arm, cy - arm), (cx + arm, cy + arm),
            (cx + arm, cy - arm), (cx - arm, cy + arm),
        ]:
            d.ellipse([ex - cr, ey - cr, ex + cr, ey + cr], fill=fg)
    elif kind == "icon_menu":
        sw = max(6, int(round(s * 0.050)))
        dot_r = sw * 0.56
        dot_x = cx - s * 0.185
        bar_x0 = cx - s * 0.085
        bar_x1 = cx + s * 0.215
        for dy_frac in (-0.145, 0.0, 0.145):
            ry = cy + s * dy_frac
            d.ellipse([dot_x - dot_r, ry - dot_r, dot_x + dot_r, ry + dot_r], fill=cyan_accent)
            d.rounded_rectangle(
                [bar_x0, ry - sw * 0.44, bar_x1, ry + sw * 0.44],
                radius=sw * 0.44,
                fill=fg,
            )
    elif kind == "icon_settings":
        sw = max(5, int(round(s * 0.042)))
        knob_r = s * 0.050
        x0 = cx - s * 0.21
        x1 = cx + s * 0.21
        for dy_frac, k_frac in [(-0.15, -0.07), (0.0, 0.09), (0.15, -0.04)]:
            ry = cy + s * dy_frac
            kx = cx + s * k_frac
            d.rounded_rectangle([x0, ry - sw * 0.40, x1, ry + sw * 0.40], radius=sw * 0.40, fill=(184, 212, 242, 220))
            d.ellipse(
                [kx - knob_r, ry - knob_r, kx + knob_r, ry + knob_r],
                fill=cyan_accent,
                outline=(240, 248, 255, 255),
                width=max(2, int(round(s * 0.012))),
            )
    else:
        raise ValueError(f"Unknown icon kind: {kind}")

    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_title_circle(size: int, is_outer: bool) -> Image.Image:
    """Render 4x SSAA crisp frosted-glass Title Screen pulse rings (ice-white + electric-cyan glow)."""
    ss = 4
    s = size * ss
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    cx = cy = s * 0.5

    if not is_outer:
        # Title_Circle_0 (68x68): razor-crisp ice-white ring + electric-cyan outer bloom
        pad = s * 0.075
        r = s * 0.5 - pad
        glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse(
            [cx - r, cy - r, cx + r, cy + r],
            outline=(0, 212, 255, 165),
            width=max(6, int(round(s * 0.078))),
        )
        glow = glow.filter(ImageFilter.GaussianBlur(radius=s * 0.028))
        img = Image.alpha_composite(img, glow)
        d = ImageDraw.Draw(img)
        d.ellipse(
            [cx - r, cy - r, cx + r, cy + r],
            outline=(242, 249, 255, 255),
            width=max(5, int(round(s * 0.052))),
        )
    else:
        # Title_Circle_1 (76x76): luminous electric-cyan outer pulse halo ring
        pad = s * 0.070
        r = s * 0.5 - pad
        glow = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse(
            [cx - r, cy - r, cx + r, cy + r],
            outline=(0, 212, 255, 180),
            width=max(5, int(round(s * 0.068))),
        )
        glow = glow.filter(ImageFilter.GaussianBlur(radius=s * 0.032))
        img = Image.alpha_composite(img, glow)
        d = ImageDraw.Draw(img)
        d.ellipse(
            [cx - r, cy - r, cx + r, cy + r],
            outline=(110, 232, 255, 255),
            width=max(5, int(round(s * 0.038))),
        )

    return img.resize((size, size), Image.Resampling.LANCZOS)


def render_download_progress_asset(kind: str, width: int, height: int) -> Image.Image:
    """Render 4x SSAA 9-slice electric-cyan & midnight-glass download progress UI plates."""
    ss = 4
    rw, rh = width * ss, height * ss
    img = Image.new("RGBA", (rw, rh), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    if kind == "dl_bar":
        # Electric-cyan (#00D4FF) -> Matchday Cobalt (#2563EB) luminous glass fill pill
        yy = np.linspace(0.0, 1.0, rh, dtype=np.float32)[:, None]
        xx = np.linspace(0.0, 1.0, rw, dtype=np.float32)[None, :]
        # Horizontal cyan-to-cobalt gradient + crisp top white specular lift
        r_h = np.interp(xx, [0.0, 0.55, 1.0], [18, 0, 37])
        g_h = np.interp(xx, [0.0, 0.55, 1.0], [228, 200, 108])
        b_h = np.interp(xx, [0.0, 0.55, 1.0], [255, 255, 238])
        spec = np.exp(-((yy / 0.28) ** 2)) * 88.0
        r = np.clip(r_h + spec, 0, 255).astype(np.uint8)
        g = np.clip(g_h + spec, 0, 255).astype(np.uint8)
        b = np.clip(b_h + spec * 0.5, 0, 255).astype(np.uint8)
        grad = Image.fromarray(np.dstack([r, g, b, np.full((rh, rw), 255, dtype=np.uint8)]), mode="RGBA")
        mask = Image.new("L", (rw, rh), 0)
        pad = int(round(rh * 0.08))
        rad = (rh - 2 * pad) // 2
        ImageDraw.Draw(mask).rounded_rectangle([pad, pad, rw - pad - 1, rh - pad - 1], radius=rad, fill=255)
        grad.putalpha(mask)
        img = Image.alpha_composite(img, grad)
    elif kind == "dl_bar_base":
        # Recessed midnight-navy glass track with crisp cobalt-cyan hairline
        pad = int(round(rh * 0.06))
        rad = (rh - 2 * pad) // 2
        d.rounded_rectangle(
            [pad, pad, rw - pad - 1, rh - pad - 1],
            radius=rad,
            fill=(6, 14, 32, 238),
            outline=(38, 92, 168, 215),
            width=max(2, int(round(rh * 0.06))),
        )
    elif kind == "dl_base":
        # Frosted midnight-navy modal glass frame with crisp cyan-chrome border
        pad = int(round(min(rw, rh) * 0.05))
        rad = int(round(min(rw, rh) * 0.18))
        d.rounded_rectangle(
            [pad, pad, rw - pad - 1, rh - pad - 1],
            radius=rad,
            fill=(7, 16, 36, 242),
            outline=(56, 189, 248, 190),
            width=max(3, int(round(min(rw, rh) * 0.032))),
        )
    else:
        raise ValueError(f"Unknown progress asset kind: {kind}")

    return img.resize((width, height), Image.Resampling.LANCZOS)


def render_target_image(target: Wave1ATarget) -> Image.Image:
    if target.kind.startswith("title_"):
        return render_title_key_art(target.width, target.height)
    if target.kind.startswith("corp_"):
        return render_corporate_splash(target.width, target.height)
    if target.kind == "solid_obsidian":
        return render_solid_obsidian(target.width, target.height)
    if target.kind.startswith("icon_"):
        return render_title_menu_icon(target.kind, target.width)
    if target.kind == "circle_0":
        return render_title_circle(target.width, is_outer=False)
    if target.kind == "circle_1":
        return render_title_circle(target.width, is_outer=True)
    if target.kind.startswith("dl_"):
        return render_download_progress_asset(target.kind, target.width, target.height)
    if target.kind.startswith("bg_common_"):
        return render_bg_common(target.width, target.height)
    raise ValueError(f"Unhandled target kind: {target.kind}")


# =============================================================================
# IoStore v2 DirectoryIndex & ContainerHeader (Bit-Exact Verified!)
# =============================================================================

def parse_directory_index(dec_bytes: bytes) -> Tuple[str, List[List[int]], List[List[int]], List[str], int]:
    pos = 0

    def u32() -> int:
        nonlocal pos
        v = struct.unpack_from("<I", dec_bytes, pos)[0]
        pos += 4
        return v

    def rstr() -> str:
        nonlocal pos
        ln = u32()
        assert ln > 0 and dec_bytes[pos + ln - 1] == 0
        s = dec_bytes[pos : pos + ln - 1].decode("utf-8")
        pos += ln
        return s

    mount = rstr()
    dc = u32()
    dirs = [list(struct.unpack_from("<4I", dec_bytes, pos + i * 16)) for i in range(dc)]
    pos += dc * 16
    fc = u32()
    files = [list(struct.unpack_from("<3I", dec_bytes, pos + i * 12)) for i in range(fc)]
    pos += fc * 12
    sc = u32()
    strings = [rstr() for _ in range(sc)]
    return mount, dirs, files, strings, pos


def serialize_directory_index(
    mount: str, dirs: Sequence[Sequence[int]], files: Sequence[Sequence[int]], strings: Sequence[str]
) -> bytes:
    def wtext(s: str) -> bytes:
        b = s.encode("utf-8") + b"\x00"
        return struct.pack("<I", len(b)) + b

    out = bytearray(wtext(mount))
    out += struct.pack("<I", len(dirs))
    for row in dirs:
        out += struct.pack("<4I", *row)
    out += struct.pack("<I", len(files))
    for row in files:
        out += struct.pack("<3I", *row)
    out += struct.pack("<I", len(strings))
    for s in strings:
        out += wtext(s)
    return bytes(out)


def walk_directory_index(
    dirs: Sequence[Sequence[int]], files: Sequence[Sequence[int]], strings: Sequence[str]
) -> Dict[str, int]:
    entries: Dict[str, int] = {}
    stack = [(0, "")]
    seen = set()
    while stack:
        idx, par = stack.pop()
        if idx in seen or idx >= len(dirs):
            continue
        seen.add(idx)
        ni, ch, sb, fi = dirs[idx]
        cur = par + (strings[ni] + "/" if ni != NONE_U32 else "")
        if sb != NONE_U32:
            stack.append((sb, par))
        if ch != NONE_U32:
            stack.append((ch, cur))
        while fi != NONE_U32:
            fni, nxt, ci = files[fi]
            entries[cur + strings[fni]] = ci
            fi = nxt
    return entries


def insert_paths_into_directory_index(
    dirs: List[List[int]],
    files: List[List[int]],
    strings: List[str],
    additions: Sequence[Tuple[str, int]],
) -> None:
    """Insert new relative file paths into an existing IoStore DirectoryIndex tree without touching existing nodes."""
    str_to_idx: Dict[str, int] = {}
    for i, s in enumerate(strings):
        str_to_idx.setdefault(s, i)

    def intern_str(s: str) -> int:
        if s in str_to_idx:
            return str_to_idx[s]
        idx = len(strings)
        strings.append(s)
        str_to_idx[s] = idx
        return idx

    def get_or_create_child_dir(parent_idx: int, name: str) -> int:
        c = dirs[parent_idx][1]
        while c != NONE_U32:
            ni, _ch, sb, _fi = dirs[c]
            if ni != NONE_U32 and strings[ni] == name:
                return c
            c = sb
        # Create new child dir linked at head of parent's child list
        new_idx = len(dirs)
        dirs.append([intern_str(name), NONE_U32, dirs[parent_idx][1], NONE_U32])
        dirs[parent_idx][1] = new_idx
        return new_idx

    for rel_path, chunk_idx in additions:
        parts = rel_path.split("/")
        cur_dir = 0
        for comp in parts[:-1]:
            cur_dir = get_or_create_child_dir(cur_dir, comp)
        fname = parts[-1]
        # Verify no duplicate filename in cur_dir
        f = dirs[cur_dir][3]
        while f != NONE_U32:
            fni, nxt, _ci = files[f]
            assert strings[fni] != fname, f"Directory collision for {rel_path}"
            f = nxt
        new_file_idx = len(files)
        files.append([intern_str(fname), dirs[cur_dir][3], chunk_idx])
        dirs[cur_dir][3] = new_file_idx


def parse_container_header(raw: bytes) -> Tuple[int, List[int], List[Tuple[int, int, Tuple[int, ...]]], int]:
    """Parse UE4.26 FContainerHeader preserving exact original PackageId order and 64KiB padding."""
    cid_val, pkg_cnt = struct.unpack_from("<QI", raw, 0)
    names_sz, nh_sz = struct.unpack_from("<II", raw, 12)
    assert names_sz == 0 and nh_sz == 8
    algo = struct.unpack_from("<Q", raw, 20)[0]
    assert algo == 0xC1640000
    pos = 28
    pid_cnt = struct.unpack_from("<I", raw, pos)[0]
    pos += 4
    assert pid_cnt == pkg_cnt
    pkg_ids = list(struct.unpack_from(f"<{pkg_cnt}Q", raw, pos))
    pos += pkg_cnt * 8
    se_sz = struct.unpack_from("<I", raw, pos)[0]
    pos += 4
    se_start = pos
    se_end = se_start + se_sz
    entries: List[Tuple[int, int, Tuple[int, ...]]] = []
    for i in range(pkg_cnt):
        p = se_start + i * 16
        ec, ebc, imp_n, imp_off = struct.unpack_from("<4I", raw, p)
        if imp_n == 0:
            imports: Tuple[int, ...] = ()
        else:
            arr_abs = p + 8 + imp_off
            assert arr_abs >= se_start + pkg_cnt * 16 and arr_abs + imp_n * 8 <= se_end
            imports = struct.unpack_from(f"<{imp_n}Q", raw, arr_abs)
        entries.append((ec, ebc, imports))
    tail = raw[se_end:]
    assert len(tail) >= 8 and all(b == 0 for b in tail), "Unexpected non-zero ContainerHeader tail"
    return cid_val, pkg_ids, entries, len(raw)


def serialize_container_header(
    cid_val: int,
    pkg_ids: Sequence[int],
    entries: Sequence[Tuple[int, int, Tuple[int, ...]]],
    align_64k: bool = True,
) -> bytes:
    """Serialize UE4.26 FContainerHeader (verified bit-exact against pc0010 chunk[0])."""
    n = len(pkg_ids)
    assert len(entries) == n
    fixed = bytearray(n * 16)
    extra = bytearray()
    for i, (ec, ebc, imports) in enumerate(entries):
        p = i * 16
        if imports:
            # Offset is relative to &(entry.ImportedPackages) = p + 8
            imp_off = (len(fixed) + len(extra)) - (p + 8)
            struct.pack_into("<4I", fixed, p, ec, ebc, len(imports), imp_off)
            extra += struct.pack(f"<{len(imports)}Q", *imports)
        else:
            struct.pack_into("<4I", fixed, p, ec, ebc, 0, 0)
    se_blob = bytes(fixed) + bytes(extra)
    out = (
        struct.pack("<QIIIQ", cid_val, n, 0, 8, 0xC1640000)
        + struct.pack("<I", n)
        + struct.pack(f"<{n}Q", *pkg_ids)
        + struct.pack("<I", len(se_blob))
        + se_blob
        + (b"\x00" * 8)  # CulturePackageMap.Num=0, PackageRedirects.Num=0
    )
    if align_64k:
        pad = (-len(out)) % 65536
        out += b"\x00" * pad
    return out


# =============================================================================
# Independent IoStore v2 Reader (for NO-OP Gate & Final Disk Round-Trip Verification)
# =============================================================================

class IoStoreV2Reader:
    def __init__(self, utoc_bytes: bytes, ucas_file_obj, ucas_base_offset: int = 0):
        self.raw = utoc_bytes
        self.ucas_f = ucas_file_obj
        self.base = ucas_base_offset
        assert self.raw[:16] == b"-==--==--==--==-"
        self.version = self.raw[16]
        assert self.version in (2, 3), f"Expected IoStore v2/v3, got v{self.version}"
        (
            self.hdr_sz,
            self.n,
            self.nb,
            self.blk_entry_sz,
            self.nm,
            self.ms,
            self.bs,
            self.ds,
        ) = struct.unpack_from("<8I", self.raw, 20)
        assert self.hdr_sz == 144 and self.blk_entry_sz == 12
        self.container_id = struct.unpack_from("<Q", self.raw, 56)[0]
        self.flags = self.raw[80]
        self.enc = bool(self.flags & 2)

        self.cids = [self.raw[self.hdr_sz + i * 12 : self.hdr_sz + (i + 1) * 12] for i in range(self.n)]
        lb = self.hdr_sz + self.n * 12
        self.locs = [
            (
                int.from_bytes(self.raw[lb + i * 10 : lb + i * 10 + 5], "big"),
                int.from_bytes(self.raw[lb + i * 10 + 5 : lb + i * 10 + 10], "big"),
            )
            for i in range(self.n)
        ]
        self.bo = self.hdr_sz + self.n * 22
        self.blocks = self.raw[self.bo : self.bo + self.nb * 12]
        mo = self.bo + self.nb * 12
        self.methods = [self.raw[mo + i * self.ms : mo + (i + 1) * self.ms].split(b"\x00", 1)[0] for i in range(self.nm)]
        self.do = mo + self.nm * self.ms
        self.dir_enc = self.raw[self.do : self.do + self.ds]
        self.dir_dec = aes_ecb_decrypt(self.dir_enc) if self.enc else self.dir_enc
        self.mount, self.dirs, self.files, self.strings, self.dir_body_len = parse_directory_index(self.dir_dec)
        self.entries = walk_directory_index(self.dirs, self.files, self.strings)
        self.metas = self.raw[self.do + self.ds :]
        assert len(self.metas) == self.n * 33

    def read_chunk(self, ci: int, verify_sha1: bool = True) -> bytes:
        start, size = self.locs[ci]
        end = start + size
        fb = start // self.bs
        lb = (end - 1) // self.bs
        out = bytearray()
        any_comp = False
        for bi in range(fb, lb + 1):
            blk = self.blocks[bi * 12 : bi * 12 + 12]
            off = int.from_bytes(blk[0:5], "little")
            c = int.from_bytes(blk[5:8], "little")
            u = int.from_bytes(blk[8:11], "little")
            m = blk[11]
            rlen = ((c + 15) & ~15) if self.enc else c
            self.ucas_f.seek(self.base + off)
            rb = self.ucas_f.read(rlen)
            assert len(rb) == rlen, f"Truncated ucas read at block {bi}"
            if self.enc:
                rb = aes_ecb_decrypt(rb)
            rb = rb[:c]
            if m == 0:
                dec = rb
            else:
                any_comp = True
                assert self.methods[m - 1] == b"Zlib"
                dec = zlib.decompress(rb)
            assert len(dec) == u, f"Block {bi} uncompressed len mismatch {len(dec)} != {u}"
            bstart = bi * self.bs
            out.extend(dec[max(start, bstart) - bstart : min(end, bstart + u) - bstart])
        data = bytes(out[:size])
        assert len(data) == size
        if verify_sha1:
            stored_h = self.metas[ci * 33 : ci * 33 + 20]
            stored_pad = self.metas[ci * 33 + 20 : ci * 33 + 32]
            stored_fl = self.metas[ci * 33 + 32]
            assert stored_pad == b"\x00" * 12, f"Non-zero hash pad at ci={ci}"
            calc_h = hashlib.sha1(data).digest()
            assert calc_h == stored_h, f"SHA-1 FIoChunkHash mismatch at ci={ci}"
            if any_comp:
                assert stored_fl == 1, f"Expected compressed flag=1 at ci={ci}, got {stored_fl}"
        return data


def get_apk_stored_offset(apk_path: Path, member: str) -> Tuple[int, int]:
    with zipfile.ZipFile(apk_path, "r") as zf:
        info = zf.getinfo(member)
        assert info.compress_type == zipfile.ZIP_STORED, f"{member} is not ZIP_STORED"
        with open(apk_path, "rb") as f:
            f.seek(info.header_offset)
            lh = f.read(30)
            fn_l, ex_l = struct.unpack_from("<HH", lh, 26)
            return info.header_offset + 30 + fn_l + ex_l, info.file_size


# =============================================================================
# Mandatory NO-OP Round-Trip Self-Tests (Before Writing Anything!)
# =============================================================================

def run_noop_gates(orig_reader: IoStoreV2Reader, apk_path: Path) -> None:
    print("[Gate 1/4] Verifying bit-exact ZenPackage UTexture2D serializer vs real pc9262 & pc3700 assets...")
    with zipfile.ZipFile(apk_path, "r") as zf:
        def _read_inner(utoc_name: str, asset_rel: str) -> bytes:
            raw = zf.read(utoc_name)
            ucas = zf.read(utoc_name[:-5] + ".ucas")
            import io as _io
            rdr = IoStoreV2Reader(raw, _io.BytesIO(ucas), 0)
            return rdr.read_chunk(rdr.entries[asset_rel], verify_sha1=False)

        real_9262 = _read_inner(
            "assets/gateway-release/livedata/pc9262_mobile_and.utoc",
            "ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractChoiceMainImgSpecialPlayerList.uasset",
        )
        synth_9262 = build_zen_texture2d(
            "/Game/Assets/ui/Data/Widget/Mode/eFWorld/ModeMainMenuContract/Tex720/ModeMainMenuContractChoiceMainImgSpecialPlayerList",
            "ModeMainMenuContractChoiceMainImgSpecialPlayerList",
            356, 532, [(356, 532, real_9262[1074 : 1074 + 189392])],
            fmt_str="PF_ETC2_RGBA",
            lighting_guid=bytes.fromhex("fb2b3c4f83091a4fba5ba3af76f4a895"),
            address_clamp=False, never_stream=True, cooked_hdr_diff=175,
        )
        assert synth_9262 == real_9262, "ZenPackage bit-exact check failed vs pc9262!"

        real_3700 = _read_inner(
            "assets/gateway-release/custom-resources/legends-v10/pc3700_mobile_and.utoc",
            "PesMobile/Content/Assets/ui/Data/Thumbnail/Player/37576_.uasset",
        )
        synth_3700 = build_zen_texture2d(
            "/Game/Assets/ui/Data/Thumbnail/Player/37576_", "37576_",
            512, 512, [(512, 512, real_3700[1115 : 1115 + 1048576])],
            fmt_str="PF_B8G8R8A8",
            lighting_guid=bytes.fromhex("0a272beed907994283cf20af013b161a"),
            address_clamp=True, never_stream=True, cooked_hdr_diff=168,
        )
        assert synth_3700 == real_3700, "ZenPackage bit-exact check failed vs pc3700!"

    # Also prove bit-exact numbered FName serialization vs real Konami pc9263 extra_20077.uasset!
    pc9263_utoc = OUT_DIR / "pc9263_mobile_and.utoc"
    pc9263_ucas = OUT_DIR / "pc9263_mobile_and.ucas"
    assert pc9263_utoc.is_file() and pc9263_ucas.is_file(), "Missing reference pc9263_mobile_and for numbered-FName gate"
    with open(pc9263_ucas, "rb") as f63:
        r63 = IoStoreV2Reader(pc9263_utoc.read_bytes(), f63, 0)
        real_63 = r63.read_chunk(r63.entries["ui/Data/Thumbnail/AvatarPlayer/extra_20077.uasset"], verify_sha1=True)
    v63 = struct.unpack_from("<QQ12I", real_63, 0)
    ser63 = v63[11] + v63[12]
    diff63 = v63[3] - ser63
    pf63 = real_63.rfind(b"PF_ETC2_RGBA\x00")
    msz63 = struct.unpack_from("<I", real_63, pf63 + 13 + 8 + 4 + 4)[0]
    m0_63 = real_63[pf63 + 13 + 8 + 24 : pf63 + 13 + 8 + 24 + msz63]
    lg63 = real_63[ser63 + 57 + 49 : ser63 + 57 + 49 + 16]
    synth_63 = build_zen_texture2d(
        "/Game/Assets/ui/Data/Thumbnail/AvatarPlayer/extra_20077",
        "extra_20077",
        128, 128, [(128, 128, m0_63)],
        fmt_str="PF_ETC2_RGBA",
        lighting_guid=lg63,
        address_clamp=False, never_stream=False, cooked_hdr_diff=diff63,
    )
    assert synth_63 == real_63, "ZenPackage numbered-FName bit-exact check failed vs pc9263 extra_20077!"
    print(f"  PASS: pc9262 ({len(real_9262):,} B) + pc3700 ({len(real_3700):,} B) + pc9263 numbered-FName ({len(real_63):,} B) 100% bit-exact!")

    print("[Gate 2/4] Verifying bit-exact DirectoryIndex NO-OP round-trip...")
    re_dir = serialize_directory_index(orig_reader.mount, orig_reader.dirs, orig_reader.files, orig_reader.strings)
    assert re_dir == orig_reader.dir_dec[: orig_reader.dir_body_len], "DirectoryIndex NO-OP mismatch!"
    print(f"  PASS: {len(re_dir):,} B bit-exact ({len(orig_reader.dirs)} dirs, {len(orig_reader.files)} files)")

    print("[Gate 3/4] Verifying bit-exact ContainerHeader NO-OP round-trip...")
    ch_orig = orig_reader.read_chunk(0, verify_sha1=True)
    cid_val, pkg_ids, entries, orig_len = parse_container_header(ch_orig)
    re_ch = serialize_container_header(cid_val, pkg_ids, entries, align_64k=True)
    assert re_ch == ch_orig, f"ContainerHeader NO-OP mismatch! len {len(re_ch)} vs {len(ch_orig)}"
    print(f"  PASS: {len(re_ch):,} B bit-exact ({len(pkg_ids):,} packages, SHA-1 verified)")

    print("[Gate 4/4] Verifying all 19 Wave 1A FIoChunkIds against pc7000/pc0102/pc1000 ground truth...")
    orig_cid_set = set(orig_reader.cids)
    orig_pid_set = set(pkg_ids)
    for t in WAVE1A_TARGETS:
        got_cid = chunk_id_for_rel(t.rel_path).hex()
        assert got_cid == t.expected_cid, f"ChunkId mismatch for {t.label}: {got_cid} != {t.expected_cid}"
        assert bytes.fromhex(got_cid) not in orig_cid_set, f"Unexpected ChunkId collision in pc0010: {t.label}"
        assert package_id_for_rel(t.rel_path) not in orig_pid_set, f"Unexpected PackageId collision: {t.label}"
    print(f"  PASS: 19/19 exact 12-byte FIoChunkIds match and have 0 collisions with pc0010")


# =============================================================================
# Contact Sheet Renderer (from Final Decoded Disk Readback!)
# =============================================================================

def render_preview_contact_sheet(
    decoded_items: Sequence[Tuple[Wave1ATarget, Image.Image, Dict[str, object], int]],
    out_path: Path,
) -> None:
    cols = 5
    rows = math.ceil(len(decoded_items) / cols)
    tw, th = 420, 236
    hdr_h = 62
    pad = 14
    top_banner = 76
    W = pad + cols * (tw + pad)
    H = top_banner + pad + rows * (th + hdr_h + pad)

    sheet = Image.new("RGB", (W, H), NAVY_DEEP)
    draw = ImageDraw.Draw(sheet)
    f_title = load_broadcast_font(30, "Bold Condensed")
    f_sub = load_broadcast_font(16, "Regular")
    f_lbl = load_broadcast_font(17, "Bold SemiCondensed")
    f_meta = load_broadcast_font(13, "Regular")

    draw.text(
        (pad, 14),
        "HAYO FOOTBALL v46 — WAVE 1A PRE-TITLE & UNIVERSAL BACKDROP (UCL / EA FC 25 MATCHDAY BROADCAST)",
        font=f_title,
        fill=ICE_SILVER,
    )
    draw.text(
        (pad, 48),
        "19/19 Wave 1A PF_B8G8R8A8 ZenPackages verified via AES-256-ECB + Zlib + SHA-1 + canonical FName round-trip | PakOrder = 5 (overrides pc7000 & pc0102)",
        font=f_sub,
        fill=SILVER_SOFT,
    )
    draw.line([(pad, top_banner - 4), (W - pad, top_banner - 4)], fill=CYAN_ELECTRIC, width=2)

    def make_checker(w: int, h: int, sq: int = 12) -> Image.Image:
        cb = Image.new("RGB", (w, h), (16, 26, 44))
        cd = ImageDraw.Draw(cb)
        for y in range(0, h, sq):
            for x in range(0, w, sq):
                if ((x // sq) + (y // sq)) % 2 == 0:
                    cd.rectangle([x, y, x + sq - 1, y + sq - 1], fill=(26, 40, 66))
        return cb

    for idx, (target, img, meta, comp_bytes) in enumerate(decoded_items):
        r_idx, c_idx = divmod(idx, cols)
        x0 = pad + c_idx * (tw + pad)
        y0 = top_banner + pad + r_idx * (th + hdr_h + pad)
        draw.rectangle([x0 - 2, y0 - 2, x0 + tw + 1, y0 + th + hdr_h + 1], outline=SLATE_BORDER, fill=(9, 18, 36))

        bg = make_checker(tw, th)
        iw, ih = img.size
        if iw <= 16 and ih <= 16:
            nw, nh = tw - 24, th - 24
            scaled = img.resize((nw, nh), Image.Resampling.NEAREST)
        else:
            max_scale = 3.0 if max(iw, ih) <= 84 else 1.0
            scale = min((tw - 12) / max(1, iw), (th - 12) / max(1, ih), max_scale)
            nw, nh = max(1, int(round(iw * scale))), max(1, int(round(ih * scale)))
            scaled = img.resize((nw, nh), Image.Resampling.LANCZOS)
        ox = (tw - nw) // 2
        oy = (th - nh) // 2
        bg.paste(scaled, (ox, oy), scaled)

        sheet.paste(bg, (x0, y0))
        draw.rectangle([x0, y0 + th, x0 + tw, y0 + th + hdr_h], fill=(8, 16, 32))
        draw.text((x0 + 8, y0 + th + 5), target.label, font=f_lbl, fill=ICE_SILVER)
        line1 = f"{meta['w']}x{meta['h']} | {meta['fmt']} | mips={meta['num_mips']} | A={meta['alpha_min']}..{meta['alpha_max']}"
        line2 = f"cid={target.expected_cid[:16]} | uasset={meta['uasset_bytes']:,}B | comp={comp_bytes:,}B"
        draw.text((x0 + 8, y0 + th + 26), line1, font=f_meta, fill=CYAN_GLOW)
        draw.text((x0 + 8, y0 + th + 43), line2, font=f_meta, fill=SILVER_SOFT)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG", optimize=True)


# =============================================================================
# Main Build & Strict Round-Trip Verification Pipeline
# =============================================================================

def main() -> None:
    t0 = time.time()
    print("=== Building Wave 1A HAYO FOOTBALL assets/pc0010_mobile_and.{utoc,ucas,pak} ===")
    assert SOURCE_APK.is_file(), f"Missing source APK: {SOURCE_APK}"
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    with zipfile.ZipFile(SOURCE_APK, "r") as zf:
        orig_utoc = zf.read("assets/pc0010_mobile_and.utoc")
        orig_pak = zf.read("assets/pc0010_mobile_and.pak")
    ucas_off, orig_ucas_size = get_apk_stored_offset(SOURCE_APK, "assets/pc0010_mobile_and.ucas")
    assert orig_ucas_size % 16 == 0, f"Original pc0010.ucas not 16B aligned: {orig_ucas_size}"

    with open(SOURCE_APK, "rb") as apk_f:
        orig_reader = IoStoreV2Reader(orig_utoc, apk_f, ucas_off)
        run_noop_gates(orig_reader, SOURCE_APK)

        # Read original ContainerHeader and spot-check hashes of sample original chunks
        orig_ch = orig_reader.read_chunk(0, verify_sha1=True)
        orig_cid_val, orig_pkg_ids, orig_ch_entries, _ = parse_container_header(orig_ch)
        sample_orig_indices = [1, 2, 100, 1000, 5000, 10585, orig_reader.n - 1]
        orig_spot_sha256: Dict[int, str] = {}
        for ci in sample_orig_indices:
            d = orig_reader.read_chunk(ci, verify_sha1=True)
            orig_spot_sha256[ci] = hashlib.sha256(d).hexdigest()
        orig_entries_snapshot = dict(orig_reader.entries)

    # Step 1: Render all 19 Wave 1A textures and serialize ZenPackage UTexture2D .uassets
    print(f"\n[Step 1/4] Rendering & serializing {len(WAVE1A_TARGETS)} Wave 1A UI textures...")
    rendered_images: Dict[str, Image.Image] = {}
    built_uassets: List[Tuple[Wave1ATarget, bytes]] = []
    for i, target in enumerate(WAVE1A_TARGETS, 1):
        img = render_target_image(target)
        assert img.size == (target.width, target.height)
        if not target.has_alpha:
            # Guarantee opaque alpha = 255 for opaque UI surfaces
            img = Image.merge("RGBA", (*img.convert("RGB").split(), Image.new("L", img.size, 255)))
        mips = image_to_bgra_mips(img, target.width, target.height, target.num_mips)
        pkg_path = "/Game/Assets/" + target.rel_path[:-7]
        obj_name = pkg_path.rsplit("/", 1)[-1]
        uasset = build_zen_texture2d(
            pkg_path=pkg_path,
            obj_name=obj_name,
            width=target.width,
            height=target.height,
            mip_list=mips,
            fmt_str="PF_B8G8R8A8",
            address_clamp=target.address_clamp,
            never_stream=True,
            cooked_hdr_diff=175,
        )
        # Immediate in-memory round-trip decode check
        dec_img, dec_meta = decode_zen_texture2d(uasset)
        assert dec_img.tobytes() == img.tobytes(), f"In-memory pixel mismatch on {target.label}"
        rendered_images[target.label] = img
        built_uassets.append((target, uasset))
        print(
            f"  [{i:02d}/{len(WAVE1A_TARGETS)}] {target.label:34s} "
            f"{target.width:4d}x{target.height:<4d} mips={target.num_mips} "
            f"A={dec_meta['alpha_min']:3d}..{dec_meta['alpha_max']:3d} uasset={len(uasset):9,d} B"
        )

    # Step 2: Update ContainerHeader & DirectoryIndex
    print("\n[Step 2/4] Updating ContainerHeader (0x0A) & DirectoryIndex...")
    new_pkg_ids = list(orig_pkg_ids) + [package_id_for_rel(t.rel_path) for t, _ in built_uassets]
    new_ch_entries = list(orig_ch_entries) + [(1, 1, ()) for _ in built_uassets]
    updated_ch = serialize_container_header(orig_cid_val, new_pkg_ids, new_ch_entries, align_64k=True)
    # Self-verify updated ContainerHeader round-trip
    chk_cid, chk_pids, chk_ents, _ = parse_container_header(updated_ch)
    assert chk_cid == orig_cid_val and chk_pids == new_pkg_ids and chk_ents == new_ch_entries
    print(f"  ContainerHeader: {len(orig_pkg_ids):,} -> {len(new_pkg_ids):,} packages ({len(updated_ch):,} B)")

    new_dirs = [list(r) for r in orig_reader.dirs]
    new_files = [list(r) for r in orig_reader.files]
    new_strings = list(orig_reader.strings)
    additions = [(t.rel_path, orig_reader.n + idx) for idx, (t, _) in enumerate(built_uassets)]
    insert_paths_into_directory_index(new_dirs, new_files, new_strings, additions)
    new_dir_plain = serialize_directory_index(orig_reader.mount, new_dirs, new_files, new_strings)
    new_dir_pad = (-len(new_dir_plain)) % 16
    new_dir_enc = aes_ecb_encrypt(new_dir_plain + (b"\x00" * new_dir_pad))
    print(
        f"  DirectoryIndex: {len(orig_reader.files):,} -> {len(new_files):,} files "
        f"({len(orig_reader.dir_enc):,} -> {len(new_dir_enc):,} B AES-256-ECB)"
    )

    # Step 3: Stream-copy original 444.7 MB pc0010.ucas verbatim & append new encrypted Zlib blocks
    print(f"\n[Step 3/4] Writing {OUT_UCAS.name}, {OUT_UTOC.name}, and {OUT_PAK.name}...")
    new_cids = list(orig_reader.cids)
    lb_start = orig_reader.hdr_sz + orig_reader.n * 12
    new_locs = bytearray(orig_utoc[lb_start : lb_start + orig_reader.n * 10])
    new_blocks = bytearray(orig_reader.blocks)
    new_metas = bytearray(orig_reader.metas)

    logical_off = orig_reader.nb * orig_reader.bs
    bs = orig_reader.bs
    zlib_method_id = orig_reader.methods.index(b"Zlib") + 1

    tmp_ucas = OUT_DIR / "pc0010_mobile_and.ucas.tmp"
    tmp_utoc = OUT_DIR / "pc0010_mobile_and.utoc.tmp"
    comp_bytes_by_label: Dict[str, int] = {}

    with open(SOURCE_APK, "rb") as src_apk, open(tmp_ucas, "wb") as out_f:
        # Copy original 444,686,368 B verbatim
        src_apk.seek(ucas_off)
        rem = orig_ucas_size
        copy_buf_sz = 4 * 1024 * 1024
        while rem > 0:
            chunk = src_apk.read(min(copy_buf_sz, rem))
            assert chunk, "Unexpected EOF reading pc0010_mobile_and.ucas from APK"
            out_f.write(chunk)
            rem -= len(chunk)
        assert out_f.tell() == orig_ucas_size

        def append_encrypted_chunk(payload: bytes, target_index: int) -> int:
            nonlocal logical_off
            loc_bytes = logical_off.to_bytes(5, "big") + len(payload).to_bytes(5, "big")
            compressed_any = False
            phys_written = 0
            for p in range(0, len(payload), bs):
                blk_plain = payload[p : p + bs]
                packed = zlib.compress(blk_plain, level=6)
                if len(packed) < len(blk_plain):
                    method = zlib_method_id
                    stored = packed
                    compressed_any = True
                else:
                    method = 0
                    stored = blk_plain

                # Align physical offset to 16 bytes
                pad_align = (-out_f.tell()) % 16
                if pad_align:
                    out_f.write(b"\x00" * pad_align)
                phys_off = out_f.tell()

                # AES-256-ECB encrypt block (padded to 16B; c records unpadded compressed length!)
                enc_pad = (-len(stored)) % 16
                enc_blob = aes_ecb_encrypt(stored + (b"\x00" * enc_pad))
                out_f.write(enc_blob)
                phys_written += len(enc_blob)

                new_blocks.extend(
                    phys_off.to_bytes(5, "little")
                    + len(stored).to_bytes(3, "little")
                    + len(blk_plain).to_bytes(3, "little")
                    + bytes([method])
                )
                logical_off += bs

            # UE4.26 Konami pc0010 FIoChunkHash = SHA-1(payload) + 12 zero bytes + flags
            meta = hashlib.sha1(payload).digest() + (b"\x00" * 12) + bytes([1 if compressed_any else 0])
            if target_index < orig_reader.n:
                new_locs[target_index * 10 : (target_index + 1) * 10] = loc_bytes
                new_metas[target_index * 33 : (target_index + 1) * 33] = meta
            else:
                new_locs.extend(loc_bytes)
                new_metas.extend(meta)
            return phys_written

        # 3a. Append updated ContainerHeader (updates chunk[0] location & hash; old bytes stay benignly unused)
        ch_comp = append_encrypted_chunk(updated_ch, 0)
        print(f"  Appended updated ContainerHeader (chunk[0]): {len(updated_ch):,} B -> {ch_comp:,} B enc+zlib")

        # 3b. Append all 19 Wave 1A UI textures
        total_added_comp = ch_comp
        for idx, (target, uasset) in enumerate(built_uassets):
            ci = orig_reader.n + idx
            new_cids.append(chunk_id_for_rel(target.rel_path))
            cb = append_encrypted_chunk(uasset, ci)
            comp_bytes_by_label[target.label] = cb
            total_added_comp += cb

        # Final 16-byte alignment padding on .ucas
        tail_pad = (-out_f.tell()) % 16
        if tail_pad:
            out_f.write(b"\x00" * tail_pad)
        final_ucas_size = out_f.tell()

    # Build updated 144-byte FIoStoreTocHeader
    new_hdr = bytearray(orig_utoc[: orig_reader.hdr_sz])
    new_nb = len(new_blocks) // 12
    struct.pack_into("<II", new_hdr, 24, len(new_cids), new_nb)
    struct.pack_into("<I", new_hdr, 48, len(new_dir_enc))

    methods_blob = b"".join(m.ljust(orig_reader.ms, b"\x00") for m in orig_reader.methods)
    out_utoc_bytes = (
        bytes(new_hdr)
        + b"".join(new_cids)
        + bytes(new_locs)
        + bytes(new_blocks)
        + methods_blob
        + new_dir_enc
        + bytes(new_metas)
    )
    tmp_utoc.write_bytes(out_utoc_bytes)

    os.replace(tmp_ucas, OUT_UCAS)
    os.replace(tmp_utoc, OUT_UTOC)
    OUT_PAK.write_bytes(orig_pak)

    delta_bytes = final_ucas_size - orig_ucas_size
    print(
        f"  Wrote {OUT_UCAS.name}: {final_ucas_size:,} B (+{delta_bytes:,} B / +{delta_bytes / (1024*1024):.2f} MiB delta)"
    )
    print(f"  Wrote {OUT_UTOC.name}: {len(out_utoc_bytes):,} B (entries={len(new_cids):,}, blocks={new_nb:,})")
    print(f"  Wrote {OUT_PAK.name}:  {len(orig_pak):,} B (verbatim stub)")

    # Step 4: Strict Independent Round-Trip Verification from Disk!
    print("\n[Step 4/4] Running strict from-scratch round-trip verification on disk outputs...")
    verify_utoc = OUT_UTOC.read_bytes()
    decoded_for_sheet: List[Tuple[Wave1ATarget, Image.Image, Dict[str, object], int]] = []

    with open(OUT_UCAS, "rb") as vf:
        vreader = IoStoreV2Reader(verify_utoc, vf, 0)
        assert vreader.version == 2 and vreader.flags == 0x0B and vreader.enc
        assert vreader.n == orig_reader.n + len(WAVE1A_TARGETS)
        assert vreader.mount == "../../../PesMobile/Content/Assets/"

        # 4a. Verify EVERY SINGLE ONE of the 12,569 original directory entries is preserved with identical chunk index!
        for opath, oci in orig_entries_snapshot.items():
            assert vreader.entries.get(opath) == oci, f"Original entry altered/lost: {opath}"
        assert len(vreader.entries) == len(orig_entries_snapshot) + len(WAVE1A_TARGETS)
        print(f"  OK DirectoryIndex: ALL {len(orig_entries_snapshot):,} original paths intact + {len(WAVE1A_TARGETS)} new paths")

        # 4b. Verify updated ContainerHeader reads back & passes SHA-1 + contains all original & new PackageIds
        vch = vreader.read_chunk(0, verify_sha1=True)
        vcid, vpids, vents, _ = parse_container_header(vch)
        assert vcid == orig_cid_val
        assert vpids[: len(orig_pkg_ids)] == orig_pkg_ids
        assert vents[: len(orig_ch_entries)] == orig_ch_entries
        assert vpids[len(orig_pkg_ids) :] == [package_id_for_rel(t.rel_path) for t in WAVE1A_TARGETS]
        print(f"  OK ContainerHeader: SHA-1 valid, {len(vpids):,} total packages ({len(orig_pkg_ids):,} orig + {len(WAVE1A_TARGETS)} new)")

        # 4c. Verify spot-checked original pc0010 chunks are 100% byte-identical and SHA-1 valid
        for ci, exp_sha in orig_spot_sha256.items():
            got = vreader.read_chunk(ci, verify_sha1=True)
            assert hashlib.sha256(got).hexdigest() == exp_sha, f"Original chunk {ci} corrupted!"
        print(f"  OK Original chunks: {len(orig_spot_sha256)}/{len(orig_spot_sha256)} spot-checked chunks 100% SHA-256 & SHA-1 identical")

        # 4d. Verify ALL 19 injected Wave 1A textures from disk!
        for idx, target in enumerate(WAVE1A_TARGETS):
            ci = vreader.entries[target.rel_path]
            assert ci == orig_reader.n + idx
            assert vreader.cids[ci].hex() == target.expected_cid
            raw_uasset = vreader.read_chunk(ci, verify_sha1=True)
            dec_img, dec_meta = decode_zen_texture2d(raw_uasset)
            exp_pkg = "/Game/Assets/" + target.rel_path[:-7]
            exp_obj = exp_pkg.rsplit("/", 1)[-1]
            _, exp_pkg_num = split_ue_fname(exp_pkg)
            _, exp_obj_num = split_ue_fname(exp_obj)
            assert dec_meta["pkg"] == exp_pkg and dec_meta["pkg_num"] == exp_pkg_num, f"Pkg FName mismatch: {dec_meta}"
            assert dec_meta["obj"] == exp_obj and dec_meta["obj_num"] == exp_obj_num, f"Obj FName mismatch: {dec_meta}"
            assert dec_img.size == (target.width, target.height)
            assert dec_meta["num_mips"] == target.num_mips
            assert dec_img.tobytes() == rendered_images[target.label].tobytes(), f"Disk pixel mismatch: {target.label}"
            decoded_for_sheet.append((target, dec_img, dec_meta, comp_bytes_by_label[target.label]))
        print(f"  OK Wave 1A chunks: {len(decoded_for_sheet)}/{len(WAVE1A_TARGETS)} passed AES+Zlib+SHA-1+ZenPackage+canonical-FName+pixel-exact decode!")

    # Render labeled decoded contact sheet
    render_preview_contact_sheet(decoded_for_sheet, PREVIEW_PATH)
    print(f"  OK Contact sheet saved: {PREVIEW_PATH} ({PREVIEW_PATH.stat().st_size:,} B)")

    # Final SHA-256 report
    print("\n=== FINAL DELIVERABLES ===")
    for p in (OUT_UTOC, OUT_UCAS, OUT_PAK):
        print(f"  {p.name:28s} {p.stat().st_size:13,d} B  sha256={file_sha256(p)}")
    print(f"Completed in {time.time() - t0:.1f}s.")


if __name__ == "__main__":
    main()
