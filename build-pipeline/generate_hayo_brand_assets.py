#!/usr/bin/env python3
"""Generate all 26 HAYO FOOTBALL v46 UCL/EA FC 25 Broadcast APK PNGs + 3 runtime launcher assets.

Visual Identity Spec (v46 AAA UCL / EA FC 25 Matchday Broadcast):
- Palette: Midnight Pitch Navy (#040A18), Sapphire Glow (#0F2450), Electric Cyan (#00D4FF),
  Matchday Cobalt (#1D4ED8), Ice Silver (#EEF5FF), Secondary Slate (#94B4DA).
- Master Artworks (read-only inputs from modified_assets/hayo_v46_art/):
  * art_01_title_hero_16x9.jpg    -> splashscreen_landscape.png (1920x1080), downloadimageh.png (1280x720),
                                     hayo_launcher_assets/launcher_hero_landscape.jpg (1920x1080 Q90)
  * art_02_launcher_cover_9x16.jpg -> hayo_launcher_assets/launcher_hero_portrait.jpg (1080x1920 Q90)
  * art_03_emblem_crest_1x1.jpg   -> crisp RGBA cutout hayo_launcher_assets/crest_3d.png (256x256)
                                     + all adaptive/legacy/drawable launcher icons.

Outputs:
- All 26 replacement PNGs under $HAYO_ASSETS_DIR/rebrand_res/res/...
  preserving exact APK relative paths, pixel dimensions, bit depth (8), and PNG color types (2/4/6).
- 3 optimized runtime UI assets under $HAYO_ASSETS_DIR/hayo_launcher_assets/:
  * launcher_hero_portrait.jpg (1080x1920 RGB, Q=90)
  * launcher_hero_landscape.jpg (1920x1080 RGB, Q=90)
  * crest_3d.png (256x256 RGBA transparent cutout)
- Verification preview contact sheet at:
  $HAYO_ARTIFACTS_DIR/preview_v46_launcher_brand.png
"""

from __future__ import annotations

import hashlib
import math
import struct
from collections import deque
from pathlib import Path
from typing import List, Sequence, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# Workspace paths
from paths_config import ARTIFACTS_DIR, FONTS_DIR, MODIFIED_ASSETS, WORK_DIR, default_font_candidates

REPO_ROOT = WORK_DIR
ART_ROOT = MODIFIED_ASSETS / "hayo_v46_art"
STAGING_ROOT = MODIFIED_ASSETS / "rebrand_res"
LAUNCHER_ASSETS_ROOT = MODIFIED_ASSETS / "hayo_launcher_assets"
PREVIEW_OUT = ARTIFACTS_DIR / "preview_v46_launcher_brand.png"

# UCL / EA FC 25 Broadcast Palette (synchronized 1:1 with BootScreenUi.java)
BG_NAVY = (4, 10, 24)             # #040A18
BG_SAPPHIRE_OUT = (5, 12, 31)     # #050C1F
BG_SAPPHIRE_IN = (15, 36, 80)     # #0F2450
SURFACE_CARBON = (11, 23, 48)     # #0B1730
SURFACE_ELEVATED = (16, 34, 66)   # #102242
BORDER_HAIRLINE = (37, 65, 112)   # #254170
ELECTRIC_CYAN = (0, 212, 255)     # #00D4FF
SKY_CYAN = (56, 189, 248)         # #38BDF8
MATCHDAY_COBALT = (29, 78, 216)   # #1D4ED8
ICE_SILVER = (238, 245, 255)      # #EEF5FF
TEXT_SECONDARY = (148, 180, 218)  # #94B4DA
TEXT_MUTED = (88, 117, 154)       # #58759A

FONT_DIR = FONTS_DIR

# Exact target manifest of all 26 APK PNGs (relative_path, width, height, pil_mode, expected_png_colortype)
TARGET_SPECS: List[Tuple[str, int, int, str, int]] = [
    # 5 Legacy launcher icons (RGBA, ct=6)
    ("res/mipmap-mdpi/ic_launcher.png", 48, 48, "RGBA", 6),
    ("res/mipmap-hdpi/ic_launcher.png", 72, 72, "RGBA", 6),
    ("res/mipmap-xhdpi/ic_launcher.png", 96, 96, "RGBA", 6),
    ("res/mipmap-xxhdpi/ic_launcher.png", 144, 144, "RGBA", 6),
    ("res/mipmap-xxxhdpi/ic_launcher.png", 192, 192, "RGBA", 6),
    # 5 Round launcher icons (RGBA, ct=6)
    ("res/mipmap-mdpi/ic_launcher_round.png", 48, 48, "RGBA", 6),
    ("res/mipmap-hdpi/ic_launcher_round.png", 72, 72, "RGBA", 6),
    ("res/mipmap-xhdpi/ic_launcher_round.png", 96, 96, "RGBA", 6),
    ("res/mipmap-xxhdpi/ic_launcher_round.png", 144, 144, "RGBA", 6),
    ("res/mipmap-xxxhdpi/ic_launcher_round.png", 192, 192, "RGBA", 6),
    # 5 Adaptive launcher backgrounds (RGB, ct=2)
    ("res/mipmap-mdpi/ic_launcher_background.png", 108, 108, "RGB", 2),
    ("res/mipmap-hdpi/ic_launcher_background.png", 162, 162, "RGB", 2),
    ("res/mipmap-xhdpi/ic_launcher_background.png", 216, 216, "RGB", 2),
    ("res/mipmap-xxhdpi/ic_launcher_background.png", 324, 324, "RGB", 2),
    ("res/mipmap-xxxhdpi/ic_launcher_background.png", 432, 432, "RGB", 2),
    # 5 Adaptive launcher foregrounds (RGBA, ct=6)
    ("res/mipmap-mdpi/ic_launcher_foreground.png", 108, 108, "RGBA", 6),
    ("res/mipmap-hdpi/ic_launcher_foreground.png", 162, 162, "RGBA", 6),
    ("res/mipmap-xhdpi/ic_launcher_foreground.png", 216, 216, "RGBA", 6),
    ("res/mipmap-xxhdpi/ic_launcher_foreground.png", 324, 324, "RGBA", 6),
    ("res/mipmap-xxxhdpi/ic_launcher_foreground.png", 432, 432, "RGBA", 6),
    # 2 Drawable square icons (RGB, ct=2)
    ("res/drawable-xxhdpi/icon.png", 144, 144, "RGB", 2),
    ("res/drawable-ja-xxhdpi/icon.png", 144, 144, "RGB", 2),
    # 2 Notification icons (LA grayscale+alpha, ct=4)
    ("res/drawable-xxhdpi/notify_icon.png", 72, 72, "LA", 4),
    ("res/drawable-ja-xxhdpi/notify_icon.png", 72, 72, "LA", 4),
    # 1 UE4 Downloader splash (RGB, ct=2)
    ("res/drawable/downloadimageh.png", 1280, 720, "RGB", 2),
    # 1 UE4 Landscape boot splash (1920x1080 RGB, ct=2)
    ("res/drawable/splashscreen_landscape.png", 1920, 1080, "RGB", 2),
]


def load_font(size: int, weight: str = "Bold Condensed") -> ImageFont.FreeTypeFont:
    """Load Bahnschrift with condensed/regular variable axis for athletic broadcast typography."""
    bahn = FONT_DIR / "bahnschrift.ttf"
    if bahn.exists():
        font = ImageFont.truetype(str(bahn), size)
        try:
            font.set_variation_by_name(weight)
            return font
        except Exception:
            try:
                fallback_w = "Bold" if "Bold" in weight else ("SemiBold" if "Semi" in weight else "Regular")
                font.set_variation_by_name(fallback_w)
                return font
            except Exception:
                return font
    candidates = [
        FONT_DIR / ("segoeuib.ttf" if "Bold" in weight else "segoeui.ttf"),
        *default_font_candidates(),
    ]
    for cand in candidates:
        if cand.is_file():
            return ImageFont.truetype(str(cand), size)
    return ImageFont.load_default()


def extract_crest_rgba(src_path: Path) -> Image.Image:
    """Extract a razor-crisp RGBA cutout of the 3D titanium-chrome starball crest from art_03.

    Uses exterior border flood-fill rather than global thresholding so the deep sapphire
    recesses inside the hexagonal crest remain 100% opaque while outer #000000 black
    becomes smoothly anti-aliased transparent alpha with zero black box or dark halo.
    """
    im = Image.open(src_path).convert("RGB")
    rgb = np.array(im, dtype=np.float32)
    h, w, _ = rgb.shape
    max_c = np.max(rgb, axis=2)

    # Flood-fill exterior pure-black backdrop from the 4 outer edges (threshold=14)
    bg_candidate = max_c <= 14.0
    exterior = np.zeros((h, w), dtype=bool)
    q: deque[Tuple[int, int]] = deque()
    for x in range(w):
        if bg_candidate[0, x] and not exterior[0, x]:
            exterior[0, x] = True
            q.append((0, x))
        if bg_candidate[h - 1, x] and not exterior[h - 1, x]:
            exterior[h - 1, x] = True
            q.append((h - 1, x))
    for y in range(h):
        if bg_candidate[y, 0] and not exterior[y, 0]:
            exterior[y, 0] = True
            q.append((y, 0))
        if bg_candidate[y, w - 1] and not exterior[y, w - 1]:
            exterior[y, w - 1] = True
            q.append((y, w - 1))

    while q:
        cy, cx = q.popleft()
        if cy > 0 and bg_candidate[cy - 1, cx] and not exterior[cy - 1, cx]:
            exterior[cy - 1, cx] = True
            q.append((cy - 1, cx))
        if cy + 1 < h and bg_candidate[cy + 1, cx] and not exterior[cy + 1, cx]:
            exterior[cy + 1, cx] = True
            q.append((cy + 1, cx))
        if cx > 0 and bg_candidate[cy, cx - 1] and not exterior[cy, cx - 1]:
            exterior[cy, cx - 1] = True
            q.append((cy, cx - 1))
        if cx + 1 < w and bg_candidate[cy, cx + 1] and not exterior[cy, cx + 1]:
            exterior[cy, cx + 1] = True
            q.append((cy, cx + 1))

    # Build binary foreground mask (everything enclosed by or part of the crest)
    fg = ~exterior

    # Identify a thin 2-pixel rim band along the exterior edge for clean AA + de-fringing
    ext_u8 = (exterior.astype(np.uint8) * 255)
    ext_dil1 = np.array(Image.fromarray(ext_u8, mode="L").filter(ImageFilter.MaxFilter(3))) > 0
    ext_dil2 = np.array(Image.fromarray(ext_u8, mode="L").filter(ImageFilter.MaxFilter(5))) > 0
    edge_band = fg & ext_dil2
    inner_core = fg & (~ext_dil1)

    alpha = np.where(fg, 1.0, 0.0).astype(np.float32)
    # Softly ramp alpha on the outermost 2px rim where JPEG blended titanium with #000000
    rim_ramp = np.clip((max_c - 10.0) / 38.0, 0.0, 1.0)
    alpha = np.where(edge_band & (~inner_core), rim_ramp, alpha)
    # Slight Gaussian feather on outer rim only while keeping inner core strictly 1.0
    alpha_blur = np.array(
        Image.fromarray(np.clip(alpha * 255.0, 0, 255).astype(np.uint8), mode="L")
        .filter(ImageFilter.GaussianBlur(radius=0.65)),
        dtype=np.float32,
    ) / 255.0
    alpha = np.where(inner_core, 1.0, np.where(ext_dil2, alpha_blur, 0.0))
    alpha = np.where(alpha < 0.03, 0.0, alpha)

    # Un-premultiply dark black matte along semi-transparent outer edge pixels to eliminate halo
    out_rgb = rgb.copy()
    semi = (alpha > 0.03) & (alpha < 0.96) & edge_band
    denom = np.maximum(alpha, 0.28)
    for c in range(3):
        out_rgb[:, :, c] = np.where(semi, np.clip(rgb[:, :, c] / denom, 0.0, 255.0), rgb[:, :, c])
    # Zero out fully transparent RGB to keep PNG compression ultra clean
    out_rgb[alpha <= 0.0] = 0.0

    rgba = np.dstack([
        np.clip(out_rgb[:, :, 0], 0, 255).astype(np.uint8),
        np.clip(out_rgb[:, :, 1], 0, 255).astype(np.uint8),
        np.clip(out_rgb[:, :, 2], 0, 255).astype(np.uint8),
        np.clip(alpha * 255.0, 0, 255).astype(np.uint8),
    ])
    full_cutout = Image.fromarray(rgba, mode="RGBA")

    # Crop tightly to non-transparent bounding box and center onto a clean square master
    ys, xs = np.where(rgba[:, :, 3] > 16)
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    tight = full_cutout.crop((x0, y0, x1, y1))

    side = int(math.ceil(max(tight.width, tight.height) * 1.08))
    square = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    px = (side - tight.width) // 2
    py = (side - tight.height) // 2
    square.alpha_composite(tight, (px, py))
    return square


def fit_cover(im: Image.Image, target_w: int, target_h: int, sharpen: bool = True) -> Image.Image:
    """Aspect-fill crop + high-quality Lanczos resize with restrained broadcast crispness."""
    src_w, src_h = im.size
    scale = max(target_w / float(src_w), target_h / float(src_h))
    rw = int(round(src_w * scale))
    rh = int(round(src_h * scale))
    resized = im.resize((rw, rh), Image.Resampling.LANCZOS)
    x0 = (rw - target_w) // 2
    y0 = (rh - target_h) // 2
    cropped = resized.crop((x0, y0, x0 + target_w, y0 + target_h))
    if sharpen:
        cropped = cropped.filter(ImageFilter.UnsharpMask(radius=1.0, percent=42, threshold=2))
    return cropped


def make_sapphire_badge_backdrop(size: int, draw_tactical_rings: bool = True) -> Image.Image:
    """Deep midnight-navy sapphire radial badge (#050C1F -> #0F2450) with electric-cyan rim glow."""
    yy, xx = np.mgrid[0:size, 0:size].astype(np.float32)
    xn = (xx / max(size - 1, 1)) - 0.5
    yn = (yy / max(size - 1, 1)) - 0.5
    dist = np.hypot(xn * 2.0, yn * 2.0)  # 0 at center, 1 at edge, ~1.414 at corner

    # Radial midnight-navy -> sapphire core transition
    core = np.exp(-(dist / 0.72) ** 2)
    r = BG_SAPPHIRE_OUT[0] + (BG_SAPPHIRE_IN[0] - BG_SAPPHIRE_OUT[0]) * core
    g = BG_SAPPHIRE_OUT[1] + (BG_SAPPHIRE_IN[1] - BG_SAPPHIRE_OUT[1]) * core
    b = BG_SAPPHIRE_OUT[2] + (BG_SAPPHIRE_IN[2] - BG_SAPPHIRE_OUT[2]) * core

    # Subtle top-center stadium floodlight cyan mist
    top_glow = np.exp(-((xn / 0.42) ** 2 + ((yn + 0.22) / 0.36) ** 2))
    r += top_glow * 4.0
    g += top_glow * 24.0
    b += top_glow * 42.0

    # Subtle electric-cyan rim glow ring near safe-zone perimeter
    rim = np.exp(-((dist - 0.68) / 0.14) ** 2) * 0.22
    r += rim * ELECTRIC_CYAN[0]
    g += rim * ELECTRIC_CYAN[1]
    b += rim * ELECTRIC_CYAN[2]

    # Subtle dark outer vignette for depth
    vig = np.clip(1.0 - 0.28 * np.maximum(dist - 0.55, 0.0) ** 1.6, 0.65, 1.0)
    arr = np.dstack([
        np.clip(r * vig, 0, 255).astype(np.uint8),
        np.clip(g * vig, 0, 255).astype(np.uint8),
        np.clip(b * vig, 0, 255).astype(np.uint8),
        np.full((size, size), 255, dtype=np.uint8),
    ])
    img = Image.fromarray(arr, mode="RGBA")

    if not draw_tactical_rings:
        return img

    overlay = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    cx = cy = size * 0.5
    lw = max(1, int(round(size * 0.0045)))

    # Subtle UCL architectural concentric rings + faint diagonal broadcast beam hairlines
    for frac, alpha_val in [(0.34, 42), (0.43, 24)]:
        rad = size * frac
        d.ellipse(
            [cx - rad, cy - rad, cx + rad, cy + rad],
            outline=(0, 212, 255, alpha_val),
            width=lw,
        )
    # Faint hexagonal tactical ring
    hex_r = size * 0.385
    hex_pts = [
        (cx + hex_r * math.sin(math.radians(60 * i)), cy - hex_r * math.cos(math.radians(60 * i)))
        for i in range(6)
    ]
    d.polygon(hex_pts, outline=(56, 189, 248, 30))

    return Image.alpha_composite(img, overlay)


def composite_crest_centered(
    canvas_size: int,
    crest_master: Image.Image,
    height_ratio: float,
    add_cyan_aura: bool = True,
    add_shadow: bool = True,
) -> Image.Image:
    """Place the 3D starball crest centered on a transparent square canvas with subtle cyan back-rim."""
    layer = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    target_px = max(16, int(round(canvas_size * height_ratio)))
    scaled = crest_master.resize((target_px, target_px), Image.Resampling.LANCZOS)
    ox = (canvas_size - target_px) // 2
    oy = (canvas_size - target_px) // 2

    if add_cyan_aura:
        # Subtle electric-cyan rim glow strictly behind the crest silhouette
        a_ch = scaled.getchannel("A")
        glow_mask = Image.new("L", (canvas_size, canvas_size), 0)
        glow_mask.paste(a_ch, (ox, oy))
        glow_mask = glow_mask.filter(ImageFilter.GaussianBlur(radius=max(2.0, canvas_size * 0.024)))
        glow_arr = (np.array(glow_mask, dtype=np.float32) * 0.42).astype(np.uint8)
        glow_layer = Image.new("RGBA", (canvas_size, canvas_size), (0, 212, 255, 255))
        glow_layer.putalpha(Image.fromarray(glow_arr, mode="L"))
        layer = Image.alpha_composite(layer, glow_layer)

    if add_shadow:
        a_ch = scaled.getchannel("A")
        sh_mask = Image.new("L", (canvas_size, canvas_size), 0)
        sh_mask.paste(a_ch, (ox, oy + max(1, int(round(canvas_size * 0.016)))))
        sh_mask = sh_mask.filter(ImageFilter.GaussianBlur(radius=max(2.0, canvas_size * 0.020)))
        sh_arr = (np.array(sh_mask, dtype=np.float32) * 0.72).astype(np.uint8)
        sh_layer = Image.new("RGBA", (canvas_size, canvas_size), (2, 6, 16, 255))
        sh_layer.putalpha(Image.fromarray(sh_arr, mode="L"))
        layer = Image.alpha_composite(layer, sh_layer)

    layer.alpha_composite(scaled, (ox, oy))
    return layer


def build_adaptive_background_master(size: int = 1728) -> Image.Image:
    return make_sapphire_badge_backdrop(size, draw_tactical_rings=True)


def build_adaptive_foreground_master(crest_master: Image.Image, size: int = 1728) -> Image.Image:
    # 56.5% keeps all 6 hexagon vertices strictly inside Android's 66dp (61.1%) circular safe zone
    return composite_crest_centered(
        size, crest_master, height_ratio=0.565, add_cyan_aura=True, add_shadow=True
    )


def build_legacy_square_master(crest_master: Image.Image, size: int = 1024) -> Image.Image:
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    margin = int(round(size * 0.060))
    tile_box = [margin, margin, size - margin, size - margin]
    radius = int(round((size - 2 * margin) * 0.22))

    # Drop shadow
    sh_mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(sh_mask).rounded_rectangle(
        [margin, margin + int(size * 0.016), size - margin, size - margin + int(size * 0.016)],
        radius=radius,
        fill=165,
    )
    sh_mask = sh_mask.filter(ImageFilter.GaussianBlur(radius=size * 0.022))
    sh_layer = Image.new("RGBA", (size, size), (2, 6, 16, 255))
    sh_layer.putalpha(sh_mask)
    canvas = Image.alpha_composite(canvas, sh_layer)

    # Rounded-square sapphire radial backdrop
    bg = make_sapphire_badge_backdrop(size, draw_tactical_rings=True)
    tile_mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(tile_mask).rounded_rectangle(tile_box, radius=radius, fill=255)
    bg.putalpha(tile_mask)
    canvas = Image.alpha_composite(canvas, bg)

    # Crisp electric-cyan specular hairline border
    border_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bw = max(2, int(round(size * 0.012)))
    ImageDraw.Draw(border_layer).rounded_rectangle(
        tile_box, radius=radius, outline=(0, 212, 255, 145), width=bw
    )
    canvas = Image.alpha_composite(canvas, border_layer)

    # Centered 3D starball crest
    crest_layer = composite_crest_centered(
        size, crest_master, height_ratio=0.74, add_cyan_aura=True, add_shadow=True
    )
    canvas = Image.alpha_composite(canvas, crest_layer)
    return canvas


def build_legacy_round_master(crest_master: Image.Image, size: int = 1024) -> Image.Image:
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    margin = int(round(size * 0.032))
    box = [margin, margin, size - margin, size - margin]

    sh_mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(sh_mask).ellipse(
        [margin, margin + int(size * 0.012), size - margin, size - margin + int(size * 0.012)],
        fill=155,
    )
    sh_mask = sh_mask.filter(ImageFilter.GaussianBlur(radius=size * 0.016))
    sh_layer = Image.new("RGBA", (size, size), (2, 6, 16, 255))
    sh_layer.putalpha(sh_mask)
    canvas = Image.alpha_composite(canvas, sh_layer)

    bg = make_sapphire_badge_backdrop(size, draw_tactical_rings=True)
    cmask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(cmask).ellipse(box, fill=255)
    bg.putalpha(cmask)
    canvas = Image.alpha_composite(canvas, bg)

    ring_layer = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    rw = max(2, int(round(size * 0.013)))
    ImageDraw.Draw(ring_layer).ellipse(box, outline=(0, 212, 255, 160), width=rw)
    canvas = Image.alpha_composite(canvas, ring_layer)

    crest_layer = composite_crest_centered(
        size, crest_master, height_ratio=0.73, add_cyan_aura=True, add_shadow=True
    )
    canvas = Image.alpha_composite(canvas, crest_layer)
    return canvas


def build_drawable_square_icon_master(crest_master: Image.Image, size: int = 576) -> Image.Image:
    bg = make_sapphire_badge_backdrop(size, draw_tactical_rings=True)
    crest_layer = composite_crest_centered(
        size, crest_master, height_ratio=0.78, add_cyan_aura=True, add_shadow=True
    )
    out = Image.alpha_composite(bg, crest_layer)
    border = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    inset = int(round(size * 0.024))
    ImageDraw.Draw(border).rectangle(
        [inset, inset, size - inset, size - inset],
        outline=(0, 212, 255, 96),
        width=max(2, int(round(size * 0.010))),
    )
    out = Image.alpha_composite(out, border)
    return out.convert("RGB")


def build_notify_icon_master(size: int = 576) -> Image.Image:
    """Pure-white monochrome hexagonal starball crest silhouette for Android status bar (72x72 LA)."""
    alpha = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(alpha)
    cx = cy = size * 0.5

    def hex_pts(rad: float) -> List[Tuple[float, float]]:
        return [
            (cx + rad * math.sin(math.radians(60 * i)), cy - rad * math.cos(math.radians(60 * i)))
            for i in range(6)
        ]

    # Bold hexagonal frame
    d.polygon(hex_pts(size * 0.44), fill=255)
    d.polygon(hex_pts(size * 0.345), fill=0)

    # Crisp central 5-point UCL star inside hexagon
    star_outer = size * 0.255
    star_inner = size * 0.105
    star_pts: List[Tuple[float, float]] = []
    for i in range(10):
        ang = math.radians(-90 + i * 36)
        r = star_outer if i % 2 == 0 else star_inner
        star_pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    d.polygon(star_pts, fill=255)

    alpha_72 = alpha.resize((72, 72), Image.Resampling.LANCZOS)
    lum_72 = Image.new("L", (72, 72), 255)
    return Image.merge("LA", (lum_72, alpha_72))


def draw_left_tracked_text(
    canvas: Image.Image,
    text: str,
    x_left: float,
    y_top: float,
    font: ImageFont.FreeTypeFont,
    tracking: float,
    fill: Tuple[int, int, int, int],
    shadow: bool = True,
    gradient_top: Tuple[int, int, int] | None = None,
    gradient_bot: Tuple[int, int, int] | None = None,
) -> Tuple[float, float]:
    """Draw left-aligned tracked text; returns (drawn_width, drawn_height)."""
    advances: List[float] = []
    max_h = 0
    min_top = 10**6
    for ch in text:
        bb = font.getbbox(ch)
        adv = font.getlength(ch)
        advances.append(adv)
        if bb is not None:
            min_top = min(min_top, bb[1])
            max_h = max(max_h, bb[3])
    total_w = sum(advances) + tracking * max(len(text) - 1, 0)

    if shadow:
        sh_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh_layer)
        cur_x = x_left
        for ch, adv in zip(text, advances):
            sd.text((cur_x, y_top + 4), ch, font=font, fill=(2, 6, 16, 210))
            cur_x += adv + tracking
        sh_layer = sh_layer.filter(ImageFilter.GaussianBlur(radius=6))
        canvas.alpha_composite(sh_layer)

    if gradient_top is not None and gradient_bot is not None:
        mask = Image.new("L", canvas.size, 0)
        md = ImageDraw.Draw(mask)
        cur_x = x_left
        for ch, adv in zip(text, advances):
            md.text((cur_x, y_top), ch, font=font, fill=255)
            cur_x += adv + tracking
        w, h = canvas.size
        yy = np.arange(h, dtype=np.float32)[:, None]
        span = max(max_h - min_top, 1.0)
        t = np.clip((yy - (y_top + min_top)) / span, 0.0, 1.0)
        r = np.broadcast_to((gradient_top[0] * (1.0 - t) + gradient_bot[0] * t).astype(np.uint8), (h, w))
        g = np.broadcast_to((gradient_top[1] * (1.0 - t) + gradient_bot[1] * t).astype(np.uint8), (h, w))
        b = np.broadcast_to((gradient_top[2] * (1.0 - t) + gradient_bot[2] * t).astype(np.uint8), (h, w))
        a = (np.array(mask, dtype=np.float32) * (fill[3] / 255.0)).astype(np.uint8)
        grad_layer = Image.fromarray(np.dstack([r, g, b, a]), mode="RGBA")
        canvas.alpha_composite(grad_layer)
    else:
        txt_layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        td = ImageDraw.Draw(txt_layer)
        cur_x = x_left
        for ch, adv in zip(text, advances):
            td.text((cur_x, y_top), ch, font=font, fill=fill)
            cur_x += adv + tracking
        canvas.alpha_composite(txt_layer)

    drawn_h = float(max_h - min_top) if max_h > min_top else float(font.size)
    return total_w, drawn_h


def build_broadcast_splash(
    hero_16x9: Image.Image,
    crest_master: Image.Image,
    width: int,
    height: int,
    subtitle_line: str,
    footer_tag: str,
) -> Image.Image:
    """Build 1920x1080 / 1280x720 UCL Broadcast splash over art_01_title_hero_16x9.jpg.

    Places the 3D chrome starball crest + bold condensed HAYO FOOTBALL + SEASON 26 subtitle
    cleanly in the dark upper-left sky so the floodlit stadium and hero player on the right
    remain 100% unobstructed.
    """
    base_rgb = fit_cover(hero_16x9, width, height, sharpen=True).convert("RGBA")

    # Smooth left-side + top-left atmospheric midnight-navy readability scrim (0% over right hero player)
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    xn = xx / float(width)
    yn = yy / float(height)

    left_fade = np.clip(1.0 - (xn / 0.56), 0.0, 1.0) ** 1.35
    top_left_lift = np.clip(1.0 - (yn / 0.62), 0.0, 1.0) * np.clip(1.0 - (xn / 0.65), 0.0, 1.0)
    bottom_fade = np.clip((yn - 0.78) / 0.22, 0.0, 1.0) ** 1.4
    scrim_a = np.clip(0.56 * left_fade + 0.24 * top_left_lift + 0.36 * bottom_fade, 0.0, 0.76)

    scrim = np.dstack([
        np.full((height, width), BG_NAVY[0], dtype=np.uint8),
        np.full((height, width), BG_NAVY[1], dtype=np.uint8),
        np.full((height, width), BG_NAVY[2], dtype=np.uint8),
        (scrim_a * 255.0).astype(np.uint8),
    ])
    canvas = Image.alpha_composite(base_rgb, Image.fromarray(scrim, mode="RGBA"))

    # Upper-left broadcast lockup (scaled strictly proportionally to height so 1920x1080 & 1280x720 match)
    s = height / 1080.0
    pad_x = int(round(108 * s))
    top_y = int(round(106 * s))

    # 1. Crisp 3D titanium-chrome starball crest with subtle electric-cyan halo
    crest_sz = int(round(142 * s))
    crest_comp = composite_crest_centered(
        crest_sz, crest_master, height_ratio=0.92, add_cyan_aura=True, add_shadow=True
    )
    canvas.alpha_composite(crest_comp, (pad_x - int(round(6 * s)), top_y))

    # 2. Vertical electric-cyan broadcast keyline beside crest + eyebrow
    text_x = pad_x + crest_sz + int(round(18 * s))
    eyebrow_font = load_font(int(round(20 * s)), weight="SemiBold")
    draw_left_tracked_text(
        canvas,
        "MATCHDAY BROADCAST  ·  OFFLINE ENGINE",
        x_left=text_x,
        y_top=top_y + int(round(14 * s)),
        font=eyebrow_font,
        tracking=2.4 * s,
        fill=(56, 189, 248, 242),
        shadow=True,
    )

    # 3. Bold Condensed Broadcast Headline: HAYO FOOTBALL
    title_font = load_font(int(round(88 * s)), weight="Bold Condensed")
    title_w, _ = draw_left_tracked_text(
        canvas,
        "HAYO FOOTBALL",
        x_left=text_x - int(round(2 * s)),
        y_top=top_y + int(round(42 * s)),
        font=title_font,
        tracking=3.6 * s,
        fill=(244, 248, 255, 255),
        shadow=True,
        gradient_top=(255, 255, 255),
        gradient_bot=(196, 222, 255),
    )

    # 4. Crisp horizontal electric-cyan -> cobalt broadcast rule
    rule_y = int(round(top_y + 158 * s))
    rule_w = int(round(max(title_w + crest_sz + 18 * s, 560 * s)))
    rule_h = max(2, int(round(3.5 * s)))
    rule_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    rx0 = pad_x
    rx1 = min(int(width * 0.54), rx0 + rule_w)
    span_x = max(1, rx1 - rx0)
    rd = ImageDraw.Draw(rule_layer)
    for step in range(48):
        t0 = step / 48.0
        t1 = (step + 1) / 48.0
        tm = 0.5 * (t0 + t1)
        cr = int(round(ELECTRIC_CYAN[0] * (1.0 - tm) + MATCHDAY_COBALT[0] * tm))
        cg = int(round(ELECTRIC_CYAN[1] * (1.0 - tm) + MATCHDAY_COBALT[1] * tm))
        cb = int(round(ELECTRIC_CYAN[2] * (1.0 - tm) + MATCHDAY_COBALT[2] * tm))
        ca = int(round(235 * (1.0 - tm ** 1.6)))
        rd.rectangle(
            [rx0 + t0 * span_x, rule_y, rx0 + t1 * span_x + 1, rule_y + rule_h],
            fill=(cr, cg, cb, ca),
        )
    canvas = Image.alpha_composite(canvas, rule_layer)

    # 5. Season 26 | Matchday Edition | @Hayoyoyoj line directly below the cyan rule
    sub_font = load_font(int(round(24 * s)), weight="SemiBold")
    draw_left_tracked_text(
        canvas,
        subtitle_line,
        x_left=pad_x,
        y_top=rule_y + int(round(18 * s)),
        font=sub_font,
        tracking=3.0 * s,
        fill=(226, 238, 255, 240),
        shadow=True,
    )

    # 6. Quiet lower-left broadcast telemetry stamp (inside 20:9 safe margin)
    foot_font = load_font(int(round(18 * s)), weight="SemiBold")
    foot_y = int(round(height - 74 * s))
    # Tiny cyan live square pip
    pip_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    pip_sz = max(5, int(round(8 * s)))
    ImageDraw.Draw(pip_layer).rectangle(
        [pad_x, foot_y + int(round(6 * s)), pad_x + pip_sz, foot_y + int(round(6 * s)) + pip_sz],
        fill=(0, 212, 255, 230),
    )
    canvas = Image.alpha_composite(canvas, pip_layer)
    draw_left_tracked_text(
        canvas,
        footer_tag,
        x_left=pad_x + pip_sz + int(round(12 * s)),
        y_top=foot_y,
        font=foot_font,
        tracking=2.8 * s,
        fill=(148, 180, 218, 225),
        shadow=True,
    )

    return canvas.convert("RGB")


def read_png_header(path: Path) -> Tuple[int, int, int, int]:
    """Return (width, height, bit_depth, color_type) directly from PNG IHDR chunk."""
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", f"Not a valid PNG: {path}"
    w, h, bd, ct = struct.unpack(">IIBB", data[16:26])
    return w, h, bd, ct


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_verification_preview(
    splash_img: Image.Image,
    portrait_hero: Image.Image,
    crest_256: Image.Image,
    adaptive_bg_432: Image.Image,
    adaptive_fg_432: Image.Image,
    legacy_sq_192: Image.Image,
    legacy_rd_192: Image.Image,
    notify_72: Image.Image,
    out_path: Path,
) -> None:
    """Create a comprehensive verification preview sheet for visual inspection via read_file."""
    W, H = 1920, 1460
    sheet = Image.new("RGB", (W, H), BG_NAVY)
    d = ImageDraw.Draw(sheet)

    f_head = load_font(30, "Bold Condensed")
    f_sub = load_font(17, "Regular")
    f_lbl = load_font(16, "SemiBold")

    d.text((52, 30), "HAYO FOOTBALL v46  —  UCL / EA FC 25 MATCHDAY BROADCAST BRAND & LAUNCHER ASSETS", font=f_head, fill=ICE_SILVER)
    d.text((52, 68), "Palette: Midnight Pitch Navy #040A18 · Sapphire #0F2450 · Electric Cyan #00D4FF · Ice Silver #EEF5FF · 26 APK PNGs + 3 Runtime Assets", font=f_sub, fill=TEXT_SECONDARY)
    d.line([(52, 102), (W - 52, 102)], fill=BORDER_HAIRLINE, width=2)

    # Top-left: 1920x1080 splashscreen_landscape.png (1280x720 preview)
    sp_w, sp_h = 1280, 720
    sp_x, sp_y = 52, 126
    d.rectangle([sp_x - 2, sp_y - 2, sp_x + sp_w + 2, sp_y + sp_h + 2], outline=ELECTRIC_CYAN, width=2)
    sheet.paste(splash_img.resize((sp_w, sp_h), Image.Resampling.LANCZOS), (sp_x, sp_y))
    d.text((sp_x, sp_y + sp_h + 12), "res/drawable/splashscreen_landscape.png  (1920×1080 RGB — art_01 + 3D Crest + Broadcast Typography)", font=f_lbl, fill=ICE_SILVER)

    # Top-right: 1080x1920 portrait launcher hero cover preview (405x720)
    ph_w, ph_h = 405, 720
    ph_x = sp_x + sp_w + 54
    ph_y = sp_y
    d.rectangle([ph_x - 2, ph_y - 2, ph_x + ph_w + 2, ph_y + ph_h + 2], outline=BORDER_HAIRLINE, width=2)
    sheet.paste(portrait_hero.resize((ph_w, ph_h), Image.Resampling.LANCZOS), (ph_x, ph_y))
    d.text((ph_x, ph_y + ph_h + 12), "hayo_ui/launcher_hero_portrait.jpg (1080×1920)", font=f_lbl, fill=SKY_CYAN)

    # Bottom strip: Adaptive Circle, Adaptive Squircle, crest_3d.png on checker, Legacy Square, Legacy Round, Notify
    by = 910
    d.line([(52, by - 22), (W - 52, by - 22)], fill=BORDER_HAIRLINE, width=2)
    d.text((52, by), "3D TITANIUM-CHROME STARBALL CREST CUTOUT & ANDROID LAUNCHER ICONS", font=f_lbl, fill=ELECTRIC_CYAN)

    comp = Image.alpha_composite(adaptive_bg_432.convert("RGBA"), adaptive_fg_432.convert("RGBA"))
    crop_pad = int(round(432 * (18.0 / 108.0)))
    visible = comp.crop((crop_pad, crop_pad, 432 - crop_pad, 432 - crop_pad)).resize((210, 210), Image.Resampling.LANCZOS)

    circle_prev = Image.new("RGBA", (210, 210), (0, 0, 0, 0))
    cmask = Image.new("L", (210, 210), 0)
    ImageDraw.Draw(cmask).ellipse([0, 0, 209, 209], fill=255)
    circle_prev.paste(visible, (0, 0), cmask)

    squircle_prev = Image.new("RGBA", (210, 210), (0, 0, 0, 0))
    rmask = Image.new("L", (210, 210), 0)
    ImageDraw.Draw(rmask).rounded_rectangle([0, 0, 209, 209], radius=52, fill=255)
    squircle_prev.paste(visible, (0, 0), rmask)

    tiles = [
        ("crest_3d.png (256px RGBA)", crest_256.resize((210, 210), Image.Resampling.LANCZOS), True),
        ("Adaptive Circle (432px)", circle_prev, True),
        ("Adaptive Squircle (432px)", squircle_prev, True),
        ("Legacy Square (192px)", legacy_sq_192.resize((210, 210), Image.Resampling.LANCZOS), True),
        ("Legacy Round (192px)", legacy_rd_192.resize((210, 210), Image.Resampling.LANCZOS), True),
        ("Notify Mono (72px LA)", notify_72.convert("RGBA").resize((144, 144), Image.Resampling.LANCZOS), True),
    ]

    def make_checker(cw: int, ch: int, sq: int = 15) -> Image.Image:
        ck = Image.new("RGB", (cw, ch), (24, 34, 52))
        cd = ImageDraw.Draw(ck)
        for y in range(0, ch, sq):
            for x in range(0, cw, sq):
                if ((x // sq) + (y // sq)) % 2 == 0:
                    cd.rectangle([x, y, x + sq - 1, y + sq - 1], fill=(38, 52, 78))
        return ck

    card_w = 286
    card_h = 340
    gap_x = 20
    for idx, (label, preview, use_checker) in enumerate(tiles):
        tx = 52 + idx * (card_w + gap_x)
        ty = by + 40
        d.rounded_rectangle([tx, ty, tx + card_w, ty + card_h], radius=10, fill=SURFACE_CARBON, outline=BORDER_HAIRLINE, width=2)
        cx0 = tx + (card_w - 210) // 2
        cy0 = ty + 32
        if use_checker:
            sheet.paste(make_checker(210, 210), (cx0, cy0))
        pw, ph = preview.size
        px = cx0 + (210 - pw) // 2
        py = cy0 + (210 - ph) // 2
        sheet.paste(preview, (px, py), preview)
        d.text((tx + 18, ty + card_h - 46), label, font=f_lbl, fill=ICE_SILVER)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG", optimize=True)


def generate_all() -> None:
    print("=== Generating HAYO FOOTBALL v46 UCL Broadcast Brand & Launcher Assets ===")
    art01_path = ART_ROOT / "art_01_title_hero_16x9.jpg"
    art02_path = ART_ROOT / "art_02_launcher_cover_9x16.jpg"
    art03_path = ART_ROOT / "art_03_emblem_crest_1x1.jpg"
    for p in (art01_path, art02_path, art03_path):
        assert p.is_file(), f"Missing master artwork: {p}"

    STAGING_ROOT.mkdir(parents=True, exist_ok=True)
    LAUNCHER_ASSETS_ROOT.mkdir(parents=True, exist_ok=True)

    print("[1/6] Extracting crisp RGBA 3D starball crest cutout from art_03_emblem_crest_1x1.jpg...")
    crest_master = extract_crest_rgba(art03_path)
    crest_256 = crest_master.resize((256, 256), Image.Resampling.LANCZOS).convert("RGBA")

    print("[2/6] Exporting 3 runtime launcher UI assets to modified_assets/hayo_launcher_assets/...")
    hero_16x9_src = Image.open(art01_path).convert("RGB")
    hero_9x16_src = Image.open(art02_path).convert("RGB")

    launcher_portrait = fit_cover(hero_9x16_src, 1080, 1920, sharpen=True)
    launcher_landscape = fit_cover(hero_16x9_src, 1920, 1080, sharpen=True)

    p_port = LAUNCHER_ASSETS_ROOT / "launcher_hero_portrait.jpg"
    p_land = LAUNCHER_ASSETS_ROOT / "launcher_hero_landscape.jpg"
    p_crest = LAUNCHER_ASSETS_ROOT / "crest_3d.png"

    launcher_portrait.save(p_port, format="JPEG", quality=90, optimize=True, progressive=True)
    launcher_landscape.save(p_land, format="JPEG", quality=90, optimize=True, progressive=True)
    crest_256.save(p_crest, format="PNG", optimize=True)

    # Verify crest_3d.png has true transparency at all 4 corners (zero black box!)
    c_arr = np.array(Image.open(p_crest).convert("RGBA"))
    assert c_arr.shape == (256, 256, 4)
    assert c_arr[0, 0, 3] == 0 and c_arr[0, -1, 3] == 0 and c_arr[-1, 0, 3] == 0 and c_arr[-1, -1, 3] == 0
    assert c_arr[128, 128, 3] == 255
    for rp in (p_port, p_land, p_crest):
        im_chk = Image.open(rp)
        print(f"  RUNTIME {rp.name:30s} {im_chk.size[0]}x{im_chk.size[1]} {im_chk.mode:4s} {rp.stat().st_size:8,d} B  sha256={sha256_file(rp)[:16]}")

    print("[3/6] Rendering adaptive, legacy, drawable, and notification icon masters...")
    bg_master = build_adaptive_background_master(1728)
    fg_master = build_adaptive_foreground_master(crest_master, 1728)
    sq_master = build_legacy_square_master(crest_master, 1024)
    rd_master = build_legacy_round_master(crest_master, 1024)
    icon_144 = build_drawable_square_icon_master(crest_master, 576).resize((144, 144), Image.Resampling.LANCZOS).convert("RGB")
    notify_72 = build_notify_icon_master(576)

    print("[4/6] Compositing 1920x1080 boot splash & 1280x720 downloader splash over art_01...")
    splash_1920 = build_broadcast_splash(
        hero_16x9_src,
        crest_master,
        width=1920,
        height=1080,
        subtitle_line="SEASON 26  |  MATCHDAY EDITION  |  @Hayoyoyoj",
        footer_tag="HAYO 26  ·  OFFLINE ENGINE",
    )
    download_1280 = build_broadcast_splash(
        hero_16x9_src,
        crest_master,
        width=1280,
        height=720,
        subtitle_line="SEASON 26  |  RESOURCE ENGINE  |  @Hayoyoyoj",
        footer_tag="HAYO 26  ·  RESOURCE PACKAGE",
    )

    print("[5/6] Exporting & verifying all 26 APK PNGs in modified_assets/rebrand_res/...")
    generated_count = 0
    for rel_path, width, height, mode, expected_ct in TARGET_SPECS:
        if rel_path.endswith("/ic_launcher.png"):
            img = sq_master.resize((width, height), Image.Resampling.LANCZOS).convert("RGBA")
        elif rel_path.endswith("/ic_launcher_round.png"):
            img = rd_master.resize((width, height), Image.Resampling.LANCZOS).convert("RGBA")
        elif rel_path.endswith("/ic_launcher_background.png"):
            img = bg_master.resize((width, height), Image.Resampling.LANCZOS).convert("RGB")
        elif rel_path.endswith("/ic_launcher_foreground.png"):
            img = fg_master.resize((width, height), Image.Resampling.LANCZOS).convert("RGBA")
        elif rel_path.endswith("/icon.png"):
            img = icon_144
        elif rel_path.endswith("/notify_icon.png"):
            img = notify_72
        elif rel_path.endswith("/downloadimageh.png"):
            img = download_1280
        elif rel_path.endswith("/splashscreen_landscape.png"):
            img = splash_1920
        else:
            raise ValueError(f"Unhandled target: {rel_path}")

        dest = STAGING_ROOT / rel_path
        dest.parent.mkdir(parents=True, exist_ok=True)
        img.save(dest, format="PNG", optimize=True)

        w, h, bd, ct = read_png_header(dest)
        assert (w, h) == (width, height), f"{rel_path}: expected {width}x{height}, got {w}x{h}"
        assert bd == 8, f"{rel_path}: expected bit_depth=8, got {bd}"
        assert ct == expected_ct, f"{rel_path}: expected png_ct={expected_ct}, got {ct}"
        generated_count += 1
        print(f"  OK [{generated_count:02d}/26] {rel_path:46s} {w:4d}x{h:<4d} ct={ct} {dest.stat().st_size:8,d} B")

    assert generated_count == 26, f"Expected 26 PNGs, generated {generated_count}"

    print("[6/6] Rendering verification preview sheet...")
    build_verification_preview(
        splash_img=splash_1920,
        portrait_hero=launcher_portrait,
        crest_256=crest_256,
        adaptive_bg_432=bg_master.resize((432, 432), Image.Resampling.LANCZOS).convert("RGB"),
        adaptive_fg_432=fg_master.resize((432, 432), Image.Resampling.LANCZOS).convert("RGBA"),
        legacy_sq_192=sq_master.resize((192, 192), Image.Resampling.LANCZOS).convert("RGBA"),
        legacy_rd_192=rd_master.resize((192, 192), Image.Resampling.LANCZOS).convert("RGBA"),
        notify_72=notify_72,
        out_path=PREVIEW_OUT,
    )
    print(f"  OK Verification preview saved to: {PREVIEW_OUT}")
    print("ALL 26 APK PNGs + 3 RUNTIME LAUNCHER ASSETS GENERATED & VERIFIED.")


if __name__ == "__main__":
    generate_all()
