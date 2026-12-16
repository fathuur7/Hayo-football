#!/usr/bin/env python3
"""HAYO FOOTBALL — Custom Hybrid Skill Engine Broadcast Showcase Video Generator.

Renders a 28.0-second 1920x1080 Full HD sports-broadcast showcase MP4 with bespoke
synthesized 48kHz stereo studio audio for all 5 HAYO FOOTBALL Custom Skills:
  01. OMEGA FINISHER    (Card 51)
  02. PHANTOM DRIBBLER  (Card 14)
  03. MAESTRO PLAYMAKER (Card 43)
  04. TITAN WALL        (Card 68)
  05. IRON KEEPER       (Card 52)

Architecture:
- Reuses exact HAYO FOOTBALL HF shield crest geometry, matte obsidian (#0A0D12) palette,
  champagne gold (#D4AF5A / #E5C77B), architectural pitch blueprint lines, and Bahnschrift +
  JetBrainsMono typography from `generate_hayo_brand_assets.py` & `rebrand_intro_video.py`.
- Pre-renders all typography, badges, crests, and static tactical viewports at 2x SSAA via PIL
  into tight-bbox premultiplied RGBA sprites, then composites + animates vectors with OpenCV
  anti-aliased primitives and multi-radius half-res optical bloom at 60fps.
- Pipes raw RGB24 frames directly into FFmpeg stdin (zero intermediate PNG frames on disk).
- Places tiny temporary audio WAV strictly under `$HAYO_TEMP_DIR/_skill_vid_tmp/`
  and deletes it automatically upon completion.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

# ---------------------------------------------------------------------------
# Paths & Tooling (configured dynamically via paths_config.py)
# ---------------------------------------------------------------------------
from paths_config import (
    APKS_DIR,
    ARTIFACTS_DIR,
    FFMPEG_BIN,
    FFPROBE_BIN,
    FONTS_DIR,
    TEMP_ROOT,
    WORK_DIR,
    default_font_candidates,
)

REPO_ROOT = WORK_DIR
OUT_MP4 = APKS_DIR / "HAYO_FOOTBALL_CUSTOM_SKILLS_SHOWCASE.mp4"
TMP_DIR = TEMP_ROOT / "_skill_vid_tmp"
CONTACT_SHEET_PATH = ARTIFACTS_DIR / "skill_showcase_contact_sheet.png"

FFMPEG_EXE = FFMPEG_BIN
FFPROBE_EXE = FFPROBE_BIN
FONT_DIR = FONTS_DIR

# Video / Audio Spec
VID_W = 1920
VID_H = 1080
DEFAULT_FPS = 60
DURATION_SEC = 28.0
AUDIO_SR = 48000
AUDIO_CHANNELS = 2

# Contact sheet timestamps (exact 8 required timestamps)
CONTACT_TIMESTAMPS: List[Tuple[float, str]] = [
    (1.8, "Scene 1 · Cold Open Lockup"),
    (5.8, "Scene 2 · OMEGA FINISHER"),
    (10.5, "Scene 3 · PHANTOM DRIBBLER"),
    (15.1, "Scene 4 · MAESTRO PLAYMAKER"),
    (19.7, "Scene 5 · TITAN WALL"),
    (23.7, "Scene 6 · IRON KEEPER"),
    (26.5, "Scene 7 · Outro Lockup"),
    (27.6, "Scene 7 · Studio Fade-Out"),
]

# Scene timeline boundaries (exact storyboard)
SCENE_BOUNDS = [
    (0.0, 3.5),    # 0: Cold Open
    (3.5, 8.2),    # 1: OMEGA FINISHER
    (8.2, 12.8),   # 2: PHANTOM DRIBBLER
    (12.8, 17.4),  # 3: MAESTRO PLAYMAKER
    (17.4, 22.0),  # 4: TITAN WALL
    (22.0, 25.4),  # 5: IRON KEEPER
    (25.4, 28.0),  # 6: Outro Lockup
]
TRANSITION_CUTS = [3.5, 8.2, 12.8, 17.4, 22.0, 25.4]
TRANSITION_DUR = 0.28

# ---------------------------------------------------------------------------
# Synchronized HAYO FOOTBALL Brand Palette
# ---------------------------------------------------------------------------
BG_CANVAS = (10, 13, 18)          # #0A0D12
BG_DEEP = (6, 8, 12)              # #06080C
SURFACE_PRIMARY = (16, 21, 31)    # #10151F
SURFACE_ELEVATED = (22, 29, 43)   # #161D2B
BORDER_HAIRLINE = (35, 44, 63)    # #232C3F
GOLD_BRIGHT = (245, 226, 166)     # #F5E2A6
GOLD_LIGHT = (229, 199, 123)      # #E5C77B
GOLD_MAIN = (212, 175, 90)        # #D4AF5A
GOLD_DARK = (176, 136, 52)        # #B08834
INK_PRIMARY = (243, 245, 248)     # #F3F5F8
INK_SOFT = (204, 213, 228)        # #CCD5E4
INK_SECONDARY = (139, 150, 170)   # #8B96AA
INK_MUTED = (96, 107, 128)        # #606B80


@dataclass(frozen=True)
class SkillSpec:
    index: int
    eyebrow: str
    card_short: str
    title: str
    tagline: str
    chips: Tuple[str, ...]
    telemetry: str
    accent_primary: Tuple[int, int, int]
    accent_secondary: Tuple[int, int, int]
    sim_header: str
    sim_code: str


SKILLS: List[SkillSpec] = [
    SkillSpec(
        index=1,
        eyebrow="CUSTOM SKILL 01  ·  CARD 51",
        card_short="CARD 51",
        title="OMEGA FINISHER",
        tagline="8× Show Time Finishing Stack + Shot Overdrive",
        chips=(
            "Blitz Curler",
            "Phenomenal Finishing",
            "Low Screamer",
            "Willpower",
            "Snap Strike",
            "Long-Range Curler",
            "Long-Range Shooting",
            "First-Time Shot",
        ),
        telemetry="HOOK 0x072b39c4  ·  +20% SHOT POWER OPTION",
        accent_primary=(245, 158, 11),   # #F59E0B Molten Gold
        accent_secondary=(239, 68, 68),  # #EF4444 Crimson
        sim_header="BALLISTICS SIM  //  BLITZ CURLER + LOW SCREAMER",
        sim_code="SIM-01",
    ),
    SkillSpec(
        index=2,
        eyebrow="CUSTOM SKILL 02  ·  CARD 14",
        card_short="CARD 14",
        title="PHANTOM DRIBBLER",
        tagline="7× Elite Dribble & Burst Stack",
        chips=(
            "Momentum Dribbling",
            "Acceleration Burst",
            "Magnetic Feet",
            "Attacking Surge",
            "Tap Trick",
            "Double Touch",
            "Sole Control",
        ),
        telemetry="+6 DRIB / SPD / ACC  ·  SHARP TOUCH 11→16",
        accent_primary=(56, 189, 248),   # #38BDF8 Electric Cyan
        accent_secondary=(212, 175, 90), # #D4AF5A Champagne Gold
        sim_header="KINEMATICS SIM  //  DOUBLE TOUCH + ACCEL BURST",
        sim_code="SIM-02",
    ),
    SkillSpec(
        index=3,
        eyebrow="CUSTOM SKILL 03  ·  CARD 43",
        card_short="CARD 43",
        title="MAESTRO PLAYMAKER",
        tagline="8× Visionary Passing & Edged Cross Stack",
        chips=(
            "Visionary Pass",
            "Phenomenal Pass",
            "Game-Changing Pass",
            "Edged Crossing",
            "Attack Trigger",
            "Through Passing",
            "One-Touch Pass",
            "Pinpoint Crossing",
        ),
        telemetry="ZERO POSTURE PENALTY  ·  CURVED VECTOR PASS",
        accent_primary=(234, 179, 8),    # #EAB308 Royal Gold
        accent_secondary=(253, 230, 138),# #FDE68A Warm Amber
        sim_header="VISION RADAR  //  THROUGH BALL + EDGED CROSS",
        sim_code="SIM-03",
    ),
    SkillSpec(
        index=4,
        eyebrow="CUSTOM SKILL 04  ·  CARD 68",
        card_short="CARD 68",
        title="TITAN WALL",
        tagline="8× Fortress Defense & Aerial Dominance",
        chips=(
            "Fortress",
            "Aerial Fort",
            "Long-Reach Tackle",
            "Power Tackle",
            "Shadow Hunt",
            "Interception",
            "Blocker",
            "Aerial Superiority",
        ),
        telemetry="+6 DEF / TACKLE / AGG / ENG  ·  BOX LOCKDOWN",
        accent_primary=(16, 185, 129),   # #10B981 Steel Emerald
        accent_secondary=(212, 175, 90), # #D4AF5A Champagne Gold
        sim_header="PERIMETER DEFENSE  //  HEX FORTRESS LOCKDOWN",
        sim_code="SIM-04",
    ),
    SkillSpec(
        index=5,
        eyebrow="CUSTOM SKILL 05  ·  CARD 52",
        card_short="CARD 52",
        title="IRON KEEPER",
        tagline="6× Complete Goalkeeper Command Stack",
        chips=(
            "GK Directing Defence",
            "GK Spirit Roar",
            "GK High Punt",
            "GK Low Punt",
            "GK Long Throw",
            "GK Penalty Saver",
        ),
        telemetry="DEFENSE AURA BUFF  ·  PENALTY SPECIALIST",
        accent_primary=(45, 212, 191),   # #2DD4BF Mint Gold/Teal
        accent_secondary=(212, 175, 90), # #D4AF5A Champagne Gold
        sim_header="GOAL-MOUTH INTERCEPT  //  REFLEX ARC + AURA",
        sim_code="SIM-05",
    ),
]


# ---------------------------------------------------------------------------
# Math & Easing Helpers
# ---------------------------------------------------------------------------
def clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else (1.0 if x > 1.0 else x)


def ramp(t: float, t0: float, t1: float) -> float:
    if t <= t0:
        return 0.0
    if t >= t1:
        return 1.0
    return (t - t0) / (t1 - t0)


def ease_out_cubic(t: float) -> float:
    t = clamp01(t)
    return 1.0 - (1.0 - t) ** 3


def ease_in_out_cubic(t: float) -> float:
    t = clamp01(t)
    return 4.0 * t * t * t if t < 0.5 else 1.0 - ((-2.0 * t + 2.0) ** 3) * 0.5


def ease_out_quint(t: float) -> float:
    t = clamp01(t)
    return 1.0 - (1.0 - t) ** 5


def ease_out_back(t: float, s: float = 1.15) -> float:
    t = clamp01(t)
    u = t - 1.0
    return 1.0 + (s + 1.0) * (u ** 3) + s * (u ** 2)


def lerp_color(c0: Tuple[int, int, int], c1: Tuple[int, int, int], t: float) -> Tuple[int, int, int]:
    t = clamp01(t)
    return (
        int(round(c0[0] + (c1[0] - c0[0]) * t)),
        int(round(c0[1] + (c1[1] - c0[1]) * t)),
        int(round(c0[2] + (c1[2] - c0[2]) * t)),
    )


def cubic_bezier(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    p3: Tuple[float, float],
    t: float,
) -> Tuple[float, float]:
    u = 1.0 - t
    x = (u ** 3) * p0[0] + 3 * (u ** 2) * t * p1[0] + 3 * u * (t ** 2) * p2[0] + (t ** 3) * p3[0]
    y = (u ** 3) * p0[1] + 3 * (u ** 2) * t * p1[1] + 3 * u * (t ** 2) * p2[1] + (t ** 3) * p3[1]
    return (x, y)


def sample_cubic_bezier(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    p3: Tuple[float, float],
    steps: int = 80,
) -> List[Tuple[float, float]]:
    return [cubic_bezier(p0, p1, p2, p3, i / float(steps)) for i in range(steps + 1)]


# ---------------------------------------------------------------------------
# Font Loaders
# ---------------------------------------------------------------------------
def load_font(size: int, weight: str = "Bold") -> ImageFont.FreeTypeFont:
    """Load Bahnschrift (exact brand geometric industrial typeface)."""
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


def load_mono_font(size: int, weight: str = "Bold") -> ImageFont.FreeTypeFont:
    """Load JetBrainsMono Nerd Font (fallback Consolas / DejaVuSansMono) for crisp technical telemetry."""
    candidates = {
        "Bold": ["JetBrainsMonoNerdFont-Bold.ttf", "JetBrainsMonoNLNerdFont-Bold.ttf", "consolab.ttf", "truetype/dejavu/DejaVuSansMono-Bold.ttf", "TTF/DejaVuSansMono-Bold.ttf"],
        "SemiBold": ["JetBrainsMonoNerdFont-SemiBold.ttf", "JetBrainsMonoNerdFont-Medium.ttf", "consolab.ttf", "truetype/dejavu/DejaVuSansMono-Bold.ttf"],
        "Medium": ["JetBrainsMonoNerdFont-Medium.ttf", "JetBrainsMonoNerdFont-Regular.ttf", "consola.ttf", "truetype/dejavu/DejaVuSansMono.ttf"],
        "Regular": ["JetBrainsMonoNerdFont-Regular.ttf", "consola.ttf", "truetype/dejavu/DejaVuSansMono.ttf", "TTF/DejaVuSansMono.ttf"],
    }
    for name in candidates.get(weight, candidates["Regular"]):
        p = FONT_DIR / name
        if p.exists():
            return ImageFont.truetype(str(p), size)
    return load_font(size, weight)


# ---------------------------------------------------------------------------
# Exact HAYO FOOTBALL Machined HF Shield Crest (1:1 from brand scripts)
# ---------------------------------------------------------------------------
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


def render_hf_crest_hires(canvas_size: int = 640) -> Tuple[Image.Image, Image.Image]:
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
    ImageDraw.Draw(sh_mask).polygon([(x, y + sh_h * 0.025) for x, y in outer_pts], fill=190)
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

    # Rim highlight / bevel shadow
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

    # Engraved pitch circle inside face
    wm_layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    wmd = ImageDraw.Draw(wm_layer)
    lw_thin = max(1, int(round(sh_w * 0.008)))
    wmd.line([(cx, cy - sh_h * 0.42), (cx, cy + sh_h * 0.42)], fill=(212, 175, 90, 26), width=lw_thin)
    r_circ = sh_w * 0.27
    wmd.ellipse(
        [cx - r_circ, cy - sh_h * 0.05 - r_circ, cx + r_circ, cy - sh_h * 0.05 + r_circ],
        outline=(212, 175, 90, 30),
        width=lw_thin,
    )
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
    cd.polygon(
        [(cx, crown_y - pip_r), (cx + pip_r, crown_y), (cx, crown_y + pip_r), (cx - pip_r, crown_y)],
        fill=(238, 212, 142, 235),
    )
    result = Image.alpha_composite(result, crown_layer)

    # Geometric HF monogram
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


# ---------------------------------------------------------------------------
# Fast Sprite & ROI Compositing Primitives (uint8 / uint16 vectorized)
# ---------------------------------------------------------------------------
class Sprite:
    """Tight-bbox premultiplied RGBA sprite for sub-millisecond ROI compositing."""

    __slots__ = ("rgb", "alpha", "w", "h")

    def __init__(self, img: Image.Image):
        arr = np.asarray(img.convert("RGBA"), dtype=np.uint8)
        self.h, self.w = arr.shape[:2]
        self.rgb = arr[:, :, :3].copy()
        self.alpha = arr[:, :, 3:4].copy()  # shape (h, w, 1)


def blit_sprite(dst_rgb: np.ndarray, sp: Sprite, x: int, y: int, opacity: float = 1.0) -> None:
    """Alpha-blend a Sprite onto dst_rgb (H, W, 3) uint8 at top-left (x, y)."""
    if opacity <= 0.004:
        return
    H, W = dst_rgb.shape[:2]
    x0 = max(0, x)
    y0 = max(0, y)
    x1 = min(W, x + sp.w)
    y1 = min(H, y + sp.h)
    if x0 >= x1 or y0 >= y1:
        return
    sx0 = x0 - x
    sy0 = y0 - y
    sx1 = sx0 + (x1 - x0)
    sy1 = sy0 + (y1 - y0)

    roi = dst_rgb[y0:y1, x0:x1]
    src = sp.rgb[sy0:sy1, sx0:sx1]
    a = sp.alpha[sy0:sy1, sx0:sx1]
    if opacity >= 0.996:
        a16 = a.astype(np.uint16)
    else:
        a16 = ((a.astype(np.uint16) * int(round(opacity * 256.0))) >> 8)
    inv = 255 - a16
    out = (roi.astype(np.uint16) * inv + src.astype(np.uint16) * a16 + 127) // 255
    dst_rgb[y0:y1, x0:x1] = out.astype(np.uint8)


def blit_rgba_array(dst_rgb: np.ndarray, rgba: np.ndarray, x: int, y: int, opacity: float = 1.0) -> None:
    """Alpha-blend a raw uint8 RGBA array onto dst_rgb at top-left (x, y)."""
    if opacity <= 0.004:
        return
    sh, sw = rgba.shape[:2]
    H, W = dst_rgb.shape[:2]
    x0 = max(0, x)
    y0 = max(0, y)
    x1 = min(W, x + sw)
    y1 = min(H, y + sh)
    if x0 >= x1 or y0 >= y1:
        return
    sx0, sy0 = x0 - x, y0 - y
    sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)
    roi = dst_rgb[y0:y1, x0:x1]
    src = rgba[sy0:sy1, sx0:sx1, :3]
    a = rgba[sy0:sy1, sx0:sx1, 3:4]
    a16 = a.astype(np.uint16) if opacity >= 0.996 else ((a.astype(np.uint16) * int(round(opacity * 256.0))) >> 8)
    inv = 255 - a16
    dst_rgb[y0:y1, x0:x1] = ((roi.astype(np.uint16) * inv + src.astype(np.uint16) * a16 + 127) // 255).astype(np.uint8)


def add_glow_stamp(dst_rgb: np.ndarray, stamp_f32: np.ndarray, cx: float, cy: float, color: Tuple[int, int, int], strength: float) -> None:
    """Additively splat a small precomputed Gaussian stamp (H, W) float32 centered at (cx, cy)."""
    if strength <= 0.005:
        return
    sh, sw = stamp_f32.shape
    H, W = dst_rgb.shape[:2]
    x = int(round(cx - sw * 0.5))
    y = int(round(cy - sh * 0.5))
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(W, x + sw), min(H, y + sh)
    if x0 >= x1 or y0 >= y1:
        return
    s = stamp_f32[y0 - y : y1 - y, x0 - x : x1 - x] * strength
    add_u8 = np.empty((y1 - y0, x1 - x0, 3), dtype=np.uint8)
    add_u8[:, :, 0] = np.clip(s * color[0], 0, 255).astype(np.uint8)
    add_u8[:, :, 1] = np.clip(s * color[1], 0, 255).astype(np.uint8)
    add_u8[:, :, 2] = np.clip(s * color[2], 0, 255).astype(np.uint8)
    dst_rgb[y0:y1, x0:x1] = cv2.add(dst_rgb[y0:y1, x0:x1], add_u8)


def chamfer_poly(x0: float, y0: float, x1: float, y1: float, c: float) -> List[Tuple[float, float]]:
    """Octagonal chamfered broadcast panel polygon."""
    return [
        (x0 + c, y0),
        (x1 - c, y0),
        (x1, y0 + c),
        (x1, y1 - c),
        (x1 - c, y1),
        (x0 + c, y1),
        (x0, y1 - c),
        (x0, y0 + c),
    ]


# ---------------------------------------------------------------------------
# 2x SSAA PIL Typography & UI Element Builders
# ---------------------------------------------------------------------------
def _clone_font_scaled(font: ImageFont.FreeTypeFont, ss: int) -> ImageFont.FreeTypeFont:
    f2 = ImageFont.truetype(font.path, int(round(font.size * ss)))
    try:
        axes = font.get_variation_axes()
        if axes:
            f2.set_variation_by_axes(font.get_variation_design_axes())
    except Exception:
        pass
    return f2


def measure_tracked_text(text: str, font: ImageFont.FreeTypeFont, tracking: float) -> Tuple[float, float]:
    advs = [font.getlength(ch) for ch in text]
    w = sum(advs) + tracking * max(len(text) - 1, 0)
    bb = font.getbbox("HAYO0123456789Ag")
    h = float(bb[3] - bb[1]) if bb else float(font.size)
    return w, h


def render_tracked_text_sprite(
    text: str,
    width: int,
    height: int,
    font: ImageFont.FreeTypeFont,
    tracking: float,
    color: Tuple[int, int, int, int],
    align: str = "center",
    pad_x: int = 0,
    shadow: bool = True,
    grad_top: Optional[Tuple[int, int, int]] = None,
    grad_bot: Optional[Tuple[int, int, int]] = None,
) -> Sprite:
    """Render 2x supersampled crisp tracked text into a Sprite."""
    ss = 2
    W2, H2 = width * ss, height * ss
    f2 = _clone_font_scaled(font, ss)
    tr2 = tracking * ss
    advs = [f2.getlength(ch) for ch in text]
    total_w = sum(advs) + tr2 * max(len(text) - 1, 0)

    if align == "center":
        x = (W2 - total_w) * 0.5
    elif align == "right":
        x = W2 - pad_x * ss - total_w
    else:
        x = float(pad_x * ss)

    ref_bb = f2.getbbox("HAYO0123456789")
    text_h = ref_bb[3] - ref_bb[1]
    y = (H2 - text_h) * 0.5 - ref_bb[1]

    canvas = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    if shadow:
        sh = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        cx_s = x
        for ch, adv in zip(text, advs):
            sd.text((cx_s, y + 4), ch, font=f2, fill=(0, 0, 0, 175))
            cx_s += adv + tr2
        sh = sh.filter(ImageFilter.GaussianBlur(radius=5))
        canvas = Image.alpha_composite(canvas, sh)

    if grad_top is not None and grad_bot is not None:
        mask = Image.new("L", (W2, H2), 0)
        md = ImageDraw.Draw(mask)
        cx_m = x
        for ch, adv in zip(text, advs):
            md.text((cx_m, y), ch, font=f2, fill=255)
            cx_m += adv + tr2
        yy = np.arange(H2, dtype=np.float32)[:, None]
        y_top_px = y + ref_bb[1]
        t = np.clip((yy - y_top_px) / max(text_h, 1.0), 0.0, 1.0)
        r = np.broadcast_to((grad_top[0] * (1.0 - t) + grad_bot[0] * t).astype(np.uint8), (H2, W2))
        g = np.broadcast_to((grad_top[1] * (1.0 - t) + grad_bot[1] * t).astype(np.uint8), (H2, W2))
        b = np.broadcast_to((grad_top[2] * (1.0 - t) + grad_bot[2] * t).astype(np.uint8), (H2, W2))
        a = (np.array(mask, dtype=np.float32) * (color[3] / 255.0)).astype(np.uint8)
        grad_layer = Image.fromarray(np.dstack([r, g, b, a]), mode="RGBA")
        canvas = Image.alpha_composite(canvas, grad_layer)
    else:
        d = ImageDraw.Draw(canvas)
        cx_t = x
        for ch, adv in zip(text, advs):
            d.text((cx_t, y), ch, font=f2, fill=color)
            cx_t += adv + tr2

    return Sprite(canvas.resize((width, height), Image.Resampling.LANCZOS))


def render_gold_divider_sprite(width: int, height: int = 32, color: Tuple[int, int, int] = GOLD_MAIN) -> Sprite:
    """Architectural champagne-gold tapered rule with centered diamond pip (2x SSAA)."""
    ss = 2
    W2, H2 = width * ss, height * ss
    img = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    cx, cy = W2 * 0.5, H2 * 0.5
    pip_r = 9.0
    gap = pip_r * 2.7
    half = W2 * 0.48
    steps = 48
    for i in range(steps):
        t0, t1 = i / steps, (i + 1) / steps
        alpha = int(round(215 * (1.0 - (t0 + t1) * 0.5) ** 1.35))
        col = (color[0], color[1], color[2], alpha)
        xl0 = cx - gap - t0 * (half - gap)
        xl1 = cx - gap - t1 * (half - gap)
        xr0 = cx + gap + t0 * (half - gap)
        xr1 = cx + gap + t1 * (half - gap)
        d.line([(xl0, cy), (xl1, cy)], fill=col, width=3)
        d.line([(xr0, cy), (xr1, cy)], fill=col, width=3)
    d.polygon(
        [(cx, cy - pip_r), (cx + pip_r, cy), (cx, cy + pip_r), (cx - pip_r, cy)],
        fill=(min(255, color[0] + 24), min(255, color[1] + 24), min(255, color[2] + 24), 248),
    )
    return Sprite(img.resize((width, height), Image.Resampling.LANCZOS))


def render_eyebrow_pill_sprite(text: str, accent: Tuple[int, int, int]) -> Sprite:
    """Machined chamfered eyebrow badge with glowing status dot (2x SSAA)."""
    ss = 2
    font = load_mono_font(17, "Bold")
    tw, _ = measure_tracked_text(text, font, 2.2)
    w = int(math.ceil(tw + 66))
    h = 44
    W2, H2 = w * ss, h * ss
    img = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    poly = chamfer_poly(2, 2, W2 - 3, H2 - 3, 14)
    # Dark accent-tinted obsidian interior
    fill_col = (
        int(14 + accent[0] * 0.08),
        int(18 + accent[1] * 0.08),
        int(26 + accent[2] * 0.08),
        235,
    )
    d.polygon(poly, fill=fill_col)
    d.line(poly + [poly[0]], fill=(accent[0], accent[1], accent[2], 190), width=3)

    # Glowing pip on left
    dot_x, dot_y = 32, H2 // 2
    d.ellipse([dot_x - 10, dot_y - 10, dot_x + 10, dot_y + 10], fill=(accent[0], accent[1], accent[2], 70))
    d.ellipse([dot_x - 5, dot_y - 5, dot_x + 5, dot_y + 5], fill=(accent[0], accent[1], accent[2], 255))

    f2 = _clone_font_scaled(font, ss)
    tr2 = 2.2 * ss
    ref_bb = f2.getbbox("CUSTOM0123456789")
    ty = (H2 - (ref_bb[3] - ref_bb[1])) * 0.5 - ref_bb[1]
    cx = 56.0
    for ch in text:
        d.text((cx, ty), ch, font=f2, fill=(min(255, accent[0] + 45), min(255, accent[1] + 45), min(255, accent[2] + 45), 255))
        cx += f2.getlength(ch) + tr2

    return Sprite(img.resize((w, h), Image.Resampling.LANCZOS))


def render_skill_chip_sprite(
    label: str,
    idx_num: int,
    accent: Tuple[int, int, int],
    width: int = 402,
    height: int = 62,
) -> Sprite:
    """Sleek machined obsidian skill chip with accent energy edge and crisp label (2x SSAA)."""
    ss = 2
    W2, H2 = width * ss, height * ss
    img = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Subtle drop shadow
    sh_poly = chamfer_poly(6, 10, W2 - 2, H2 - 2, 16)
    d.polygon(sh_poly, fill=(0, 0, 0, 110))

    # Main chamfered obsidian glass tile
    poly = chamfer_poly(2, 2, W2 - 6, H2 - 8, 16)
    d.polygon(poly, fill=(17, 23, 34, 238))

    # Subtle top specular highlight band
    top_strip = [(18, 4), (W2 - 22, 4), (W2 - 12, 18), (8, 18)]
    d.polygon(top_strip, fill=(255, 255, 255, 11))

    # Crisp border tinted slightly toward accent
    border_col = lerp_color((42, 54, 78), accent, 0.38)
    d.line(poly + [poly[0]], fill=(*border_col, 210), width=3)

    # Left vertical luminous accent bar
    d.rounded_rectangle([18, 22, 26, H2 - 28], radius=4, fill=(*accent, 255))

    # Small dim index number on right edge (01..08)
    f_idx = _clone_font_scaled(load_mono_font(13, "SemiBold"), ss)
    idx_str = f"0{idx_num}"
    iw = f_idx.getlength(idx_str)
    ibb = f_idx.getbbox(idx_str)
    iy = (H2 - 6 - (ibb[3] - ibb[1])) * 0.5 - ibb[1]
    d.text((W2 - 34 - iw, iy), idx_str, font=f_idx, fill=(accent[0], accent[1], accent[2], 145))

    # Main chip label (auto-fit font size so zero clipping is mathematically guaranteed)
    max_label_w = W2 - 126
    fsize = 23
    while fsize > 17:
        f_lbl = _clone_font_scaled(load_font(fsize, "SemiBold"), ss)
        if f_lbl.getlength(label) <= max_label_w:
            break
        fsize -= 1
    lbb = f_lbl.getbbox("AgHpQy")
    ly = (H2 - 6 - (lbb[3] - lbb[1])) * 0.5 - lbb[1]
    d.text((48, ly), label, font=f_lbl, fill=(*INK_PRIMARY, 255))

    return Sprite(img.resize((width, height), Image.Resampling.LANCZOS))


def render_telemetry_pill_sprite(
    text: str,
    accent: Tuple[int, int, int],
    width: int = 824,
    height: int = 62,
) -> Sprite:
    """Machined full-width telemetry pill with accent left bracket & JetBrainsMono readout."""
    ss = 2
    W2, H2 = width * ss, height * ss
    img = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    poly = chamfer_poly(3, 3, W2 - 4, H2 - 4, 18)
    bg_col = (
        int(13 + accent[0] * 0.09),
        int(17 + accent[1] * 0.09),
        int(25 + accent[2] * 0.09),
        245,
    )
    d.polygon(poly, fill=bg_col)

    # Subtle accent glow wash on left side
    for step in range(28):
        a = int(38 * (1.0 - step / 28.0) ** 1.6)
        x0 = 18 + step * 10
        d.line([(x0, 8), (x0, H2 - 9)], fill=(*accent, a), width=10)

    # Border
    d.line(poly + [poly[0]], fill=(*accent, 210), width=3)

    # Left terminal chevron marker
    d.polygon([(24, 18), (34, 18), (44, H2 // 2), (34, H2 - 18), (24, H2 - 18), (34, H2 // 2)], fill=(*accent, 255))

    # Crisp monospace telemetry text (auto-fit inside safe width)
    max_tw = W2 - 108
    fsize = 19
    while fsize > 14:
        fm = _clone_font_scaled(load_mono_font(fsize, "Bold"), ss)
        tw = sum(fm.getlength(c) for c in text) + 1.4 * ss * max(len(text) - 1, 0)
        if tw <= max_tw:
            break
        fsize -= 1
    mbb = fm.getbbox("HOOK0123456789+%")
    my = (H2 - (mbb[3] - mbb[1])) * 0.5 - mbb[1]
    cx = 64.0
    txt_col = lerp_color(INK_PRIMARY, accent, 0.25)
    for ch in text:
        d.text((cx, my), ch, font=fm, fill=(*txt_col, 255))
        cx += fm.getlength(ch) + 1.4 * ss

    return Sprite(img.resize((width, height), Image.Resampling.LANCZOS))


def render_outro_badge_sprite(spec: SkillSpec, width: int = 328, height: int = 98) -> Sprite:
    """Horizontal lockup card for Scene 7 outro (5 cards across 1728px safe width)."""
    ss = 2
    W2, H2 = width * ss, height * ss
    img = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    poly = chamfer_poly(3, 3, W2 - 4, H2 - 4, 18)
    d.polygon(poly, fill=(16, 21, 31, 240))
    d.line(poly + [poly[0]], fill=(*lerp_color(BORDER_HAIRLINE, spec.accent_primary, 0.52), 230), width=3)

    # Top glowing accent edge bar
    d.rectangle([28, 3, W2 - 28, 11], fill=(*spec.accent_primary, 255))

    # Card tag eyebrow
    f_ey = _clone_font_scaled(load_mono_font(13, "Bold"), ss)
    ey_txt = f"0{spec.index}  ·  {spec.card_short}"
    ew = f_ey.getlength(ey_txt)
    d.text(((W2 - ew) * 0.5, 28), ey_txt, font=f_ey, fill=(*spec.accent_primary, 245))

    # Skill Title centered (auto-fit so MAESTRO PLAYMAKER never clips)
    fsize = 24
    while fsize > 17:
        f_t = _clone_font_scaled(load_font(fsize, "Bold"), ss)
        tw = sum(f_t.getlength(c) for c in spec.title) + 1.4 * ss * max(len(spec.title) - 1, 0)
        if tw <= W2 - 44:
            break
        fsize -= 1
    cx = (W2 - tw) * 0.5
    tbb = f_t.getbbox("HAYO")
    ty = 112 - (tbb[3] - tbb[1]) * 0.5 - tbb[1]
    for ch in spec.title:
        d.text((cx, ty), ch, font=f_t, fill=(*INK_PRIMARY, 255))
        cx += f_t.getlength(ch) + 1.4 * ss

    return Sprite(img.resize((width, height), Image.Resampling.LANCZOS))


def render_telegram_pill_sprite(text: str = "t.me/Hayoyoyoj", width: int = 440, height: int = 74) -> Sprite:
    """Prominent machined champagne-gold CTA pill for Scene 7 Outro."""
    ss = 2
    W2, H2 = width * ss, height * ss
    img = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    poly = chamfer_poly(4, 4, W2 - 5, H2 - 5, 24)
    d.polygon(poly, fill=(22, 24, 28, 245))

    # Warm champagne inner glow band
    for k in range(12):
        a = int(28 * (1.0 - k / 12.0))
        d.line([(28, 8 + k * 4), (W2 - 28, 8 + k * 4)], fill=(*GOLD_BRIGHT, a), width=4)

    d.line(poly + [poly[0]], fill=(*GOLD_LIGHT, 245), width=4)

    # Diamond accent markers flanking text
    f_cta = _clone_font_scaled(load_font(31, "Bold"), ss)
    tr = 3.5 * ss
    tw = sum(f_cta.getlength(c) for c in text) + tr * max(len(text) - 1, 0)
    cx = (W2 - tw) * 0.5
    bb = f_cta.getbbox("t.me/Hayoyoyoj")
    ty = (H2 - (bb[3] - bb[1])) * 0.5 - bb[1]
    cur = cx
    for ch in text:
        d.text((cur, ty), ch, font=f_cta, fill=(*GOLD_BRIGHT, 255))
        cur += f_cta.getlength(ch) + tr

    # Flanking gold diamonds
    cy = H2 * 0.5
    pr = 7
    for dx in (cx - 38, cx + tw + 38):
        d.polygon([(dx, cy - pr), (dx + pr, cy), (dx, cy + pr), (dx - pr, cy)], fill=(*GOLD_MAIN, 235))

    return Sprite(img.resize((width, height), Image.Resampling.LANCZOS))


# ---------------------------------------------------------------------------
# Backdrops & Pitch Blueprint (Pre-baked at Full 1920x1080)
# ---------------------------------------------------------------------------
def build_pitch_blueprint_rgba(width: int = VID_W, height: int = VID_H) -> np.ndarray:
    """2x SSAA full architectural tactical pitch blueprint + corner registration brackets."""
    ss = 2
    W2, H2 = width * ss, height * ss
    layer = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    px0, py0 = int(W2 * 0.031), int(H2 * 0.050)   # 60px / 54px at 1x
    px1, py1 = W2 - px0, H2 - py0
    pw, ph = px1 - px0, py1 - py0
    cx, cy = W2 * 0.5, H2 * 0.5

    faint = (155, 175, 210, 22)
    gold_dim = (212, 175, 90, 32)
    bracket = (212, 175, 90, 145)

    d.rectangle([px0, py0, px1, py1], outline=faint, width=2)
    d.line([(cx, py0), (cx, py1)], fill=gold_dim, width=2)

    r1 = int(ph * 0.22)
    r2 = int(ph * 0.36)
    d.ellipse([cx - r1, cy - r1, cx + r1, cy + r1], outline=gold_dim, width=2)
    d.ellipse([cx - r2, cy - r2, cx + r2, cy + r2], outline=(155, 175, 210, 14), width=2)

    pb_w, pb_h = int(pw * 0.145), int(ph * 0.52)
    gb_w, gb_h = int(pw * 0.052), int(ph * 0.24)
    d.rectangle([px0, cy - pb_h * 0.5, px0 + pb_w, cy + pb_h * 0.5], outline=faint, width=2)
    d.rectangle([px1 - pb_w, cy - pb_h * 0.5, px1, cy + pb_h * 0.5], outline=faint, width=2)
    d.rectangle([px0, cy - gb_h * 0.5, px0 + gb_w, cy + gb_h * 0.5], outline=faint, width=2)
    d.rectangle([px1 - gb_w, cy - gb_h * 0.5, px1, cy + gb_h * 0.5], outline=faint, width=2)

    arc_r = ph * 0.145
    pl = px0 + pw * 0.105
    pr = px1 - pw * 0.105
    d.arc([pl - arc_r, cy - arc_r, pl + arc_r, cy + arc_r], start=-53, end=53, fill=faint, width=2)
    d.arc([pr - arc_r, cy - arc_r, pr + arc_r, cy + arc_r], start=127, end=233, fill=faint, width=2)

    # Diagonal subtle architectural sightlines
    for bx, by, sx, sy in [(px0, py0, 1, 1), (px1, py0, -1, 1), (px0, py1, 1, -1), (px1, py1, -1, -1)]:
        d.line([(bx, by), (bx + sx * 96, by + sy * 96)], fill=(212, 175, 90, 20), width=2)

    # Machined Champagne-Gold Corner L-Brackets
    blen = 52
    for bx, by, sx, sy in [(px0, py0, 1, 1), (px1, py0, -1, 1), (px0, py1, 1, -1), (px1, py1, -1, -1)]:
        d.line([(bx, by), (bx + sx * blen, by)], fill=bracket, width=4)
        d.line([(bx, by), (bx, by + sy * blen)], fill=bracket, width=4)

    return np.asarray(layer.resize((width, height), Image.Resampling.LANCZOS), dtype=np.uint8)


def build_obsidian_base(
    accent: Tuple[int, int, int] = GOLD_MAIN,
    accent_pos: Tuple[float, float] = (0.72, 0.50),
    accent_strength: float = 0.11,
    gold_center_strength: float = 0.08,
    pitch_rgba: Optional[np.ndarray] = None,
    dither_noise: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Build matte obsidian 1920x1080 uint8 RGB canvas with stadium floodlight wash + dither."""
    yy, xx = np.mgrid[0:VID_H, 0:VID_W].astype(np.float32)
    xn = (xx / (VID_W - 1)) - 0.5
    yn = (yy / (VID_H - 1)) - 0.5

    # Soft obsidian center lift + corner vignette
    dist_c = np.hypot(xn * 1.15, yn * 1.25)
    cool_lift = np.exp(-(dist_c / 0.62) ** 2)
    vig = np.clip(1.0 - 0.52 * (dist_c ** 2.05), 0.42, 1.0)

    # Top stadium floodlight cone
    cone_x = xn / (0.30 + np.clip(yy / VID_H, 0.0, 1.0) * 0.70)
    cone = np.exp(-(cone_x ** 2) * 1.9) * np.exp(-(yy / VID_H) * 2.0)

    # Warm gold subtle center bloom
    g_bloom = np.exp(-((xn * 1.25) ** 2 + ((yn + 0.08) * 1.45) ** 2) / 0.18)

    # Accent localized stadium wash (biased toward right simulation viewport on skill scenes)
    ax, ay = accent_pos[0] - 0.5, accent_pos[1] - 0.5
    a_bloom = np.exp(-(((xn - ax) * 1.35) ** 2 + ((yn - ay) * 1.45) ** 2) / 0.19)

    r = (BG_CANVAS[0] + cool_lift * 8.0 + cone * 9.0 + g_bloom * (212.0 * gold_center_strength) + a_bloom * (accent[0] * accent_strength)) * vig
    g = (BG_CANVAS[1] + cool_lift * 11.0 + cone * 8.0 + g_bloom * (175.0 * gold_center_strength) + a_bloom * (accent[1] * accent_strength)) * vig
    b = (BG_CANVAS[2] + cool_lift * 17.5 + cone * 5.0 + g_bloom * (90.0 * gold_center_strength) + a_bloom * (accent[2] * accent_strength)) * vig

    rgb = np.dstack([r, g, b])
    if dither_noise is not None:
        rgb += dither_noise
    out = np.clip(rgb, 0, 255).astype(np.uint8)
    if pitch_rgba is not None:
        blit_rgba_array(out, pitch_rgba, 0, 0, 1.0)
    return out


# ---------------------------------------------------------------------------
# Broadcast Chrome Builder (Top Header + Bottom Bar for Scenes 2-6)
# ---------------------------------------------------------------------------
def build_skill_chrome_layer(spec: SkillSpec, mini_crest: Image.Image) -> Sprite:
    """Pre-render crisp top broadcast bar & bottom footer for a skill scene (1920x1080)."""
    # We'll bake the chrome directly onto the scene's static base RGB to save per-frame cost!
    canvas = Image.new("RGBA", (VID_W, VID_H), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)

    # Top bar: y = 86..134, safe x = 96..1824
    # Mini HF crest (42x42) at x=96, y=89
    canvas.alpha_composite(mini_crest, (96, 88))

    f_brand = load_font(22, "Bold")
    cur_x = 152.0
    for ch in "HAYO FOOTBALL":
        d.text((cur_x, 97), ch, font=f_brand, fill=(*INK_PRIMARY, 245))
        cur_x += f_brand.getlength(ch) + 3.2

    # Hairline vertical separator
    sep_x = int(round(cur_x + 18))
    d.line([(sep_x, 96), (sep_x, 122)], fill=(*GOLD_MAIN, 140), width=2)

    f_sub = load_mono_font(14, "Medium")
    d.text((sep_x + 20, 101), "CUSTOM HYBRID SKILL ENGINE  ·  ARM64 RUST", font=f_sub, fill=(*INK_SECONDARY, 225))

    # Top-right scene counter + 5 sleek progress pills (right edge = 1824)
    pill_w, pill_h, pill_gap = 28, 6, 8
    total_pills_w = 5 * pill_w + 4 * pill_gap
    px_start = 1824 - total_pills_w
    py_pill = 107
    for i in range(1, 6):
        px = px_start + (i - 1) * (pill_w + pill_gap)
        if i == spec.index:
            col = (*spec.accent_primary, 255)
        elif i < spec.index:
            col = (*GOLD_MAIN, 175)
        else:
            col = (50, 62, 86, 150)
        d.rounded_rectangle([px, py_pill, px + pill_w, py_pill + pill_h], radius=3, fill=col)

    cnt_str = f"0{spec.index} / 05"
    f_cnt = load_mono_font(16, "Bold")
    cw = f_cnt.getlength(cnt_str)
    d.text((px_start - 22 - cw, 99), cnt_str, font=f_cnt, fill=(*spec.accent_primary, 245))

    # Top subtle hairline rule at y = 148
    for s in range(40):
        t = s / 40.0
        a = int(105 * (1.0 - abs(t - 0.5) * 1.4))
        a = max(22, a)
        x0 = int(96 + t * 1728)
        x1 = int(96 + (s + 1) / 40.0 * 1728)
        d.line([(x0, 148), (x1, 148)], fill=(*BORDER_HAIRLINE, a + 60), width=1)
    # Accent highlight segment under left brand block
    d.line([(96, 148), (380, 148)], fill=(*spec.accent_primary, 185), width=2)

    # Bottom bar hairline at y = 948
    d.line([(96, 948), (1824, 948)], fill=(*BORDER_HAIRLINE, 120), width=1)

    # Bottom-left engine stamp
    f_bot = load_mono_font(14, "Regular")
    d.text((96, 964), "HAYO 26  ·  CUSTOM SKILL RUNTIME", font=f_bot, fill=(*INK_MUTED, 225))

    # Bottom-center static progress bar track (live gold fill drawn per frame)
    d.rounded_rectangle([620, 972, 1300, 976], radius=2, fill=(32, 41, 58, 190))

    # Bottom-right credit
    f_cred = load_font(16, "SemiBold")
    cred_txt = "@Hayoyoyoj  ·  t.me/Hayoyoyoj"
    cr_w = sum(f_cred.getlength(c) for c in cred_txt) + 1.5 * (len(cred_txt) - 1)
    cx = 1824.0 - cr_w
    for ch in cred_txt:
        d.text((cx, 962), ch, font=f_cred, fill=(*GOLD_MAIN, 210))
        cx += f_cred.getlength(ch) + 1.5

    return Sprite(canvas)


# ---------------------------------------------------------------------------
# Pre-rendered Tactical Simulation Viewport Static Frames (860 x 732)
# ---------------------------------------------------------------------------
VP_X = 964
VP_Y = 184
VP_W = 860
VP_H = 732


def build_viewport_shell(spec: SkillSpec) -> Image.Image:
    """Build machined obsidian-glass tactical monitor frame (860x732 RGBA)."""
    ss = 2
    W2, H2 = VP_W * ss, VP_H * ss
    img = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # Outer drop shadow
    sh = Image.new("L", (W2, H2), 0)
    ImageDraw.Draw(sh).polygon(chamfer_poly(8, 16, W2 - 8, H2 - 4, 28), fill=175)
    sh = sh.filter(ImageFilter.GaussianBlur(radius=16))
    sh_l = Image.new("RGBA", (W2, H2), (0, 0, 0, 255))
    sh_l.putalpha(sh)
    img = Image.alpha_composite(img, sh_l)
    d = ImageDraw.Draw(img)

    # Chamfered monitor body
    body_poly = chamfer_poly(6, 6, W2 - 7, H2 - 7, 28)
    d.polygon(body_poly, fill=(11, 16, 24, 246))

    # Subtle internal pitch turf stripes inside play area (y2 = 96..1260)
    stripe_n = 10
    stripe_h = (1256 - 96) / stripe_n
    for i in range(stripe_n):
        if i % 2 == 0:
            sy0 = int(96 + i * stripe_h)
            sy1 = int(96 + (i + 1) * stripe_h)
            d.rectangle([16, sy0, W2 - 16, sy1], fill=(16, 23, 34, 95))

    # Subtle tactical telemetry coordinate grid inside play area
    for gx in range(80, W2 - 40, 120):
        d.line([(gx, 96), (gx, 1256)], fill=(130, 155, 195, 16), width=2)
    for gy in range(156, 1256, 120):
        d.line([(20, gy), (W2 - 20, gy)], fill=(130, 155, 195, 16), width=2)

    # Header bar strip (y2 = 6..96)
    hdr_poly = [(34, 6), (W2 - 34, 6), (W2 - 7, 34), (W2 - 7, 96), (6, 96), (6, 34)]
    d.polygon(hdr_poly, fill=(17, 23, 35, 250))
    d.line([(6, 96), (W2 - 7, 96)], fill=(*lerp_color(BORDER_HAIRLINE, spec.accent_primary, 0.42), 200), width=2)

    # Header accent bar & title
    d.rounded_rectangle([34, 34, 44, 68], radius=4, fill=(*spec.accent_primary, 255))
    f_hdr = _clone_font_scaled(load_mono_font(14, "Bold"), ss)
    d.text((62, 36), spec.sim_header, font=f_hdr, fill=(*INK_SOFT, 240))

    # Right SIM-XX pill
    code_w = f_hdr.getlength(spec.sim_code)
    d.text((W2 - 42 - code_w, 36), spec.sim_code, font=f_hdr, fill=(*spec.accent_primary, 240))

    # Bottom HUD bar strip (y2 = 1256..H2-7)
    bot_poly = [(6, 1256), (W2 - 7, 1256), (W2 - 7, H2 - 34), (W2 - 34, H2 - 7), (34, H2 - 7), (6, H2 - 34)]
    d.polygon(bot_poly, fill=(15, 20, 31, 248))
    d.line([(6, 1256), (W2 - 7, 1256)], fill=(*BORDER_HAIRLINE, 220), width=2)

    # Outer machined bevel border + glowing corner brackets
    d.line(body_poly + [body_poly[0]], fill=(*lerp_color(BORDER_HAIRLINE, spec.accent_primary, 0.45), 220), width=3)
    # Corner accent ticks
    ac = (*spec.accent_primary, 245)
    d.line([(34, 6), (118, 6)], fill=ac, width=5)
    d.line([(W2 - 118, 6), (W2 - 34, 6)], fill=ac, width=5)
    d.line([(34, H2 - 7), (118, H2 - 7)], fill=ac, width=5)
    d.line([(W2 - 118, H2 - 7), (W2 - 34, H2 - 7)], fill=ac, width=5)

    return img.resize((VP_W, VP_H), Image.Resampling.LANCZOS)


def build_viewport_backgrounds() -> Dict[int, np.ndarray]:
    """Pre-render static 860x732 RGB backgrounds for each of the 5 tactical simulations."""
    bgs: Dict[int, np.ndarray] = {}

    for spec in SKILLS:
        shell = build_viewport_shell(spec)
        # Render scene-specific static pitch geometry onto shell
        ov = Image.new("RGBA", (VP_W * 2, VP_H * 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        W2, H2 = VP_W * 2, VP_H * 2
        pitch_col = (195, 212, 238, 95)
        pitch_gold = (212, 175, 90, 115)
        cx = W2 * 0.5

        if spec.index == 1:
            # OMEGA FINISHER: Attacking Penalty Box + Goal Frame (generous headroom below header)
            gy = 244
            gw = 400
            gd = 76
            d.rectangle([cx - gw / 2, gy - gd, cx + gw / 2, gy], fill=(22, 30, 44, 155), outline=(235, 240, 248, 225), width=4)
            d.line([(100, gy), (W2 - 100, gy)], fill=pitch_col, width=4)
            d.rectangle([cx - 320, gy, cx + 320, gy + 205], outline=pitch_col, width=3)
            d.rectangle([cx - 640, gy, cx + 640, gy + 545], outline=pitch_col, width=4)
            d.ellipse([cx - 8, gy + 365 - 8, cx + 8, gy + 365 + 8], fill=pitch_gold)
            arc_r = 270
            d.arc([cx - arc_r, gy + 365 - arc_r, cx + arc_r, gy + 365 + arc_r], start=36, end=144, fill=pitch_col, width=3)
            d.line([(100, 1170), (W2 - 100, 1170)], fill=(195, 212, 238, 38), width=2)
            # Target corner reticle inside top-left corner of goal
            tx, ty = cx - gw / 2 + 54, gy - gd + 30
            d.ellipse([tx - 24, ty - 24, tx + 24, ty + 24], outline=(*spec.accent_primary, 145), width=2)
            d.line([(tx - 34, ty), (tx + 34, ty)], fill=(*spec.accent_primary, 120), width=2)
            d.line([(tx, ty - 34), (tx, ty + 34)], fill=(*spec.accent_primary, 120), width=2)

        elif spec.index == 2:
            # PHANTOM DRIBBLER: Attacking corridor with half-space lanes + penalty box top edge
            # Half-space vertical channel dividers
            for lx in (380, 680, 1040, 1340):
                for seg_y in range(130, 1210, 44):
                    d.line([(lx, seg_y), (lx, min(1210, seg_y + 22))], fill=(150, 175, 215, 42), width=2)
            # Top penalty box entrance line
            d.line([(120, 220), (W2 - 120, 220)], fill=pitch_col, width=3)
            d.rectangle([cx - 540, 130, cx + 540, 420], outline=(195, 212, 238, 72), width=3)
            # Center circle arc at bottom
            d.arc([cx - 320, 960, cx + 320, 1600], start=205, end=335, fill=(195, 212, 238, 60), width=3)
            # Subtle speed lane chevrons on margins
            f_lane = _clone_font_scaled(load_mono_font(12, "SemiBold"), 2)
            d.text((130, 1175), "HALF-SPACE CHANNEL  //  1v4 DRIBBLE CORRIDOR", font=f_lane, fill=(56, 189, 248, 125))

        elif spec.index == 3:
            # MAESTRO PLAYMAKER: Full midfield -> final third tactical pitch
            # Top goal line + penalty box + 6-yard box
            gy = 165
            d.line([(90, gy), (W2 - 90, gy)], fill=pitch_col, width=4)
            d.rectangle([cx - 170, gy - 44, cx + 170, gy], outline=(230, 238, 248, 175), width=3)
            d.rectangle([cx - 560, gy, cx + 560, gy + 410], outline=pitch_col, width=3)
            d.rectangle([cx - 270, gy, cx + 270, gy + 150], outline=(195, 212, 238, 70), width=2)
            d.arc([cx - 220, gy + 280 - 220, cx + 220, gy + 280 + 220], start=36, end=144, fill=pitch_col, width=3)
            # Halfway line + center circle around playmaker origin (cx, 1020)
            py_orig = 1020
            d.line([(90, py_orig), (W2 - 90, py_orig)], fill=pitch_gold, width=3)
            for rr, al in [(180, 75), (340, 45), (520, 28), (700, 18)]:
                d.ellipse([cx - rr, py_orig - rr, cx + rr, py_orig + rr], outline=(234, 179, 8, al), width=2)

        elif spec.index == 4:
            # TITAN WALL: Defensive penalty box & D-arc at bottom half, defending against incoming attacks from top
            by = 1160
            d.line([(90, by), (W2 - 90, by)], fill=pitch_col, width=4)
            d.rectangle([cx - 185, by, cx + 185, by + 48], outline=(230, 238, 248, 180), width=3)
            # 18-yard box extending upward from bottom goal line
            d.rectangle([cx - 630, by - 530, cx + 630, by], outline=pitch_col, width=4)
            d.rectangle([cx - 310, by - 190, cx + 310, by], outline=(195, 212, 238, 70), width=3)
            # Penalty arc pointing UPWARD
            arc_r = 280
            d.arc([cx - arc_r, by - 360 - arc_r, cx + arc_r, by - 360 + arc_r], start=216, end=324, fill=(16, 185, 129, 130), width=4)
            # Subtle midfield reference line near top
            d.line([(90, 220), (W2 - 90, 220)], fill=(195, 212, 238, 42), width=2)

        elif spec.index == 5:
            # IRON KEEPER: Dramatic frontal/angled goal-mouth perspective with crisp header headroom!
            gl_y = 856
            gx0, gx1 = 236, W2 - 236
            gy_top = 304
            bx0, bx1 = 334, W2 - 334
            by_top, by_bot = 368, 788
            d.polygon([(gx0, gy_top), (gx1, gy_top), (gx1, gl_y), (gx0, gl_y)], fill=(12, 19, 28, 160))
            net_c = (155, 195, 210, 44)
            for i in range(1, 18):
                t = i / 18.0
                fx = gx0 + (gx1 - gx0) * t
                bx = bx0 + (bx1 - bx0) * t
                d.line([(fx, gy_top), (bx, by_top)], fill=net_c, width=2)
                d.line([(bx, by_top), (bx, by_bot)], fill=net_c, width=2)
                d.line([(bx, by_bot), (fx, gl_y)], fill=net_c, width=2)
            for j in range(1, 9):
                t = j / 9.0
                ny = by_top + (by_bot - by_top) * t
                d.line([(bx0, ny), (bx1, ny)], fill=net_c, width=2)
                sy = gy_top + (gl_y - gy_top) * t
                d.line([(gx0, sy), (bx0, ny)], fill=net_c, width=2)
                d.line([(gx1, sy), (bx1, ny)], fill=net_c, width=2)
            d.rectangle([bx0, by_top, bx1, by_bot], outline=(160, 190, 210, 88), width=2)
            d.line([(70, gl_y), (W2 - 70, gl_y)], fill=(235, 242, 250, 165), width=4)
            d.line([(gx0 - 90, gl_y), (90, 1190)], fill=(185, 205, 230, 68), width=3)
            d.line([(gx1 + 90, gl_y), (W2 - 90, 1190)], fill=(185, 205, 230, 68), width=3)
            d.line([(165, 1045), (W2 - 165, 1045)], fill=(185, 205, 230, 56), width=3)
            d.ellipse([cx - 12, 1142 - 7, cx + 12, 1142 + 7], fill=pitch_gold)
            d.line([(gx0, gl_y), (gx0, gy_top), (gx1, gy_top), (gx1, gl_y)], fill=(242, 246, 252, 240), width=14)
            d.line([(gx0, gl_y), (gx0, gy_top), (gx1, gy_top), (gx1, gl_y)], fill=(255, 255, 255, 255), width=6)

        # Bake crisp 2x SSAA bottom HUD metric captions right onto the static viewport shell!
        f_hud_lbl = _clone_font_scaled(load_mono_font(12, "Bold"), 2)
        hud_captions = {
            1: ("SHOT VELOCITY", "115 -> 138 KM/H  (+20% SHOT OVERDRIVE)"),
            2: ("SHARP TOUCH", "ACCELERATION BURST  ·  1v4 SLALOM TRACKING"),
            3: ("POSTURE PENALTY", "3x CURVED VECTOR PASSES  ·  MAGNUS LOCK"),
            4: ("BOX LOCKDOWN", "HEX FORTRESS SHIELD  ·  AERIAL + GROUND"),
            5: ("REFLEX INTERCEPT", "GK DIRECTING DEFENCE  ·  SPIRIT ROAR AURA"),
        }
        l_cap, r_cap = hud_captions[spec.index]
        d.text((58, 1282), l_cap, font=f_hud_lbl, fill=(*INK_SECONDARY, 235))
        d.text((560, 1282), r_cap, font=f_hud_lbl, fill=(*lerp_color(spec.accent_primary, (255, 255, 255), 0.22), 245))

        comp = Image.alpha_composite(shell, ov.resize((VP_W, VP_H), Image.Resampling.LANCZOS))
        # Flatten onto dark obsidian so viewport copy is a super-fast uint8 RGB copy!
        bg_flat = Image.new("RGBA", (VP_W, VP_H), (*BG_CANVAS, 255))
        flat = Image.alpha_composite(bg_flat, comp).convert("RGB")
        bgs[spec.index] = np.asarray(flat, dtype=np.uint8)

    return bgs


# ---------------------------------------------------------------------------
# Half-Res Optical Bloom Canvas Helper (AAA Cinema Glow in ~2ms!)
# ---------------------------------------------------------------------------
class TacticalCanvas:
    """Anti-aliased RGB tactical canvas + fast multi-scale optical bloom strictly clipped to play area."""

    # Strict inner pitch viewport bounds (keeps header y=0..48 and bottom HUD y=628..732 spotless!)
    PLAY_Y0 = 50
    PLAY_Y1 = 626
    PLAY_X0 = 6
    PLAY_X1 = VP_W - 6

    def __init__(self, base_rgb: np.ndarray, bloom_tight: float = 0.78, bloom_wide: float = 0.48):
        self.base = base_rgb
        self.img = base_rgb.copy()
        self.h, self.w = self.img.shape[:2]
        self.glow = np.zeros((self.h // 2, self.w // 2, 3), dtype=np.uint8)
        self.hud_glow = np.zeros((self.h // 2, self.w // 2, 3), dtype=np.uint8)
        self.bloom_tight = bloom_tight
        self.bloom_wide = bloom_wide

    def line(self, p0: Tuple[float, float], p1: Tuple[float, float], col: Tuple[int, int, int], thickness: int = 2, glow_col: Optional[Tuple[int, int, int]] = None, glow_thick: int = 4) -> None:
        pt0 = (int(round(p0[0])), int(round(p0[1])))
        pt1 = (int(round(p1[0])), int(round(p1[1])))
        cv2.line(self.img, pt0, pt1, col, thickness, cv2.LINE_AA)
        if glow_col is not None:
            cv2.line(
                self.glow,
                (int(round(p0[0] * 0.5)), int(round(p0[1] * 0.5))),
                (int(round(p1[0] * 0.5)), int(round(p1[1] * 0.5))),
                glow_col,
                max(1, glow_thick // 2),
                cv2.LINE_AA,
            )

    def circle(self, c: Tuple[float, float], r: float, col: Tuple[int, int, int], thickness: int = -1, glow_col: Optional[Tuple[int, int, int]] = None, glow_r_mul: float = 1.0) -> None:
        ri = max(1, int(round(r)))
        ci = (int(round(c[0])), int(round(c[1])))
        cv2.circle(self.img, ci, ri, col, thickness, cv2.LINE_AA)
        if glow_col is not None:
            gr = max(1, int(round(r * 0.5 * glow_r_mul)))
            gt = -1 if thickness < 0 else max(1, thickness // 2 + 1)
            cv2.circle(self.glow, (int(round(c[0] * 0.5)), int(round(c[1] * 0.5))), gr, glow_col, gt, cv2.LINE_AA)

    def polyline(self, pts: Sequence[Tuple[float, float]], col: Tuple[int, int, int], thickness: int = 2, closed: bool = False, glow_col: Optional[Tuple[int, int, int]] = None, glow_thick: int = 4) -> None:
        if len(pts) < 2:
            return
        arr = np.array([[int(round(p[0])), int(round(p[1]))] for p in pts], dtype=np.int32)
        cv2.polylines(self.img, [arr], closed, col, thickness, cv2.LINE_AA)
        if glow_col is not None:
            arr2 = np.array([[int(round(p[0] * 0.5)), int(round(p[1] * 0.5))] for p in pts], dtype=np.int32)
            cv2.polylines(self.glow, [arr2], closed, glow_col, max(1, glow_thick // 2), cv2.LINE_AA)

    def draw_football(self, pos: Tuple[float, float], accent: Tuple[int, int, int], radius: float = 10.0, spin_angle: float = 0.0) -> None:
        """Crisp glowing broadcast football / energy orb with specular core & rotating seams."""
        self.circle(pos, radius * 1.75, accent, thickness=-1, glow_col=accent, glow_r_mul=1.45)
        self.circle(pos, radius * 1.4, lerp_color(accent, (255, 255, 255), 0.25), thickness=2)
        self.circle(pos, radius, (248, 250, 255), thickness=-1)
        self.circle(pos, radius * 0.55, lerp_color((255, 255, 255), accent, 0.35), thickness=-1)
        for k in range(3):
            ang = spin_angle + k * (2.0 * math.pi / 3.0)
            p1 = (pos[0] + math.cos(ang) * radius * 0.72, pos[1] + math.sin(ang) * radius * 0.72)
            cv2.line(self.img, (int(round(pos[0])), int(round(pos[1]))), (int(round(p1[0])), int(round(p1[1]))), (40, 48, 64), 1, cv2.LINE_AA)
        self.circle((pos[0] - radius * 0.25, pos[1] - radius * 0.25), max(2.0, radius * 0.28), (255, 255, 255), thickness=-1, glow_col=(255, 250, 225), glow_r_mul=1.35)

    def draw_pill_tag(self, text: str, cx: float, cy: float, accent: Tuple[int, int, int], text_col: Tuple[int, int, int] = INK_PRIMARY) -> None:
        """Crisp dark obsidian broadcast callout badge clipped safely inside play area."""
        scale = 0.44
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
        pw = tw + 18
        ph = th + 12
        x0 = max(self.PLAY_X0 + 10, min(self.PLAY_X1 - 10 - pw, int(round(cx - pw * 0.5))))
        y0 = max(self.PLAY_Y0 + 10, min(self.PLAY_Y1 - 10 - ph, int(round(cy - ph * 0.5))))
        cv2.rectangle(self.img, (x0, y0), (x0 + pw, y0 + ph), (12, 17, 26), -1)
        cv2.rectangle(self.img, (x0, y0), (x0 + pw, y0 + ph), lerp_color((42, 54, 78), accent, 0.65), 1, cv2.LINE_AA)
        cv2.rectangle(self.img, (x0, y0 + 2), (x0 + 3, y0 + ph - 2), accent, -1)
        cv2.putText(self.img, text, (x0 + 9, y0 + ph - 6), cv2.FONT_HERSHEY_SIMPLEX, scale, text_col, 1, cv2.LINE_AA)

    def draw_segmented_bar(
        self,
        x0: int,
        y0: int,
        w: int,
        h: int,
        segments: int,
        fill_frac: float,
        c_low: Tuple[int, int, int],
        c_high: Tuple[int, int, int],
    ) -> None:
        gap = 4
        seg_w = (w - gap * (segments - 1)) / float(segments)
        lit = int(round(clamp01(fill_frac) * segments))
        for i in range(segments):
            sx0 = int(round(x0 + i * (seg_w + gap)))
            sx1 = int(round(sx0 + seg_w))
            t = i / max(segments - 1, 1)
            if i < lit:
                col = lerp_color(c_low, c_high, t)
                cv2.rectangle(self.img, (sx0, y0), (sx1, y0 + h), col, -1)
                cv2.rectangle(self.hud_glow, (sx0 // 2, y0 // 2), (sx1 // 2, (y0 + h) // 2), lerp_color((0, 0, 0), col, 0.55), -1)
            else:
                cv2.rectangle(self.img, (sx0, y0), (sx1, y0 + h), (26, 34, 49), -1)

    def finish(self, hud_value_sprite: Optional[Sprite] = None) -> np.ndarray:
        """Clip dynamic pitch drawing cleanly to play area, apply fast 1/2+1/4-res bloom, and composite HUD."""
        # Hard-restore pristine static header & outer frame border so NO vector ever leaks outside the play area!
        self.img[: self.PLAY_Y0, :] = self.base[: self.PLAY_Y0, :]
        self.img[:, : self.PLAY_X0] = self.base[:, : self.PLAY_X0]
        self.img[:, self.PLAY_X1 :] = self.base[:, self.PLAY_X1 :]
        # Keep bottom HUD base clean below play area before adding segmented bar glow (bar already drawn on img[628:])
        self.glow[: self.PLAY_Y0 // 2, :] = 0
        self.glow[self.PLAY_Y1 // 2 :, :] = 0
        self.glow[:, : self.PLAY_X0 // 2] = 0
        self.glow[:, self.PLAY_X1 // 2 :] = 0

        # Fast multi-scale bloom: tight blur @ 1/2 res + wide blur @ 1/4 res (6x faster, silky smooth!)
        b_tight = cv2.GaussianBlur(self.glow, (0, 0), sigmaX=4.0, sigmaY=4.0)
        q_small = cv2.resize(self.glow, (self.w // 4, self.h // 4), interpolation=cv2.INTER_AREA)
        b_wide_q = cv2.GaussianBlur(q_small, (0, 0), sigmaX=6.5, sigmaY=6.5)
        b_wide = cv2.resize(b_wide_q, (self.w // 2, self.h // 2), interpolation=cv2.INTER_LINEAR)
        bloom_half = cv2.addWeighted(b_tight, self.bloom_tight, b_wide, self.bloom_wide, 0.0)
        # Add subtle LED bar glow in bottom HUD
        hud_b = cv2.GaussianBlur(self.hud_glow, (0, 0), sigmaX=3.5, sigmaY=3.5)
        bloom_half = cv2.add(bloom_half, hud_b)
        # Re-clip bloom strictly out of header strip
        bloom_half[: self.PLAY_Y0 // 2, :] = 0
        bloom_full = cv2.resize(bloom_half, (self.w, self.h), interpolation=cv2.INTER_LINEAR)
        out = cv2.add(self.img, bloom_full)
        if hud_value_sprite is not None:
            blit_sprite(out, hud_value_sprite, 28, 666, 1.0)
        return out


# ---------------------------------------------------------------------------
# 5 Bespoke Animated Tactical Simulations (Scenes 2..6)
# ---------------------------------------------------------------------------
def render_sim_omega_finisher(base_rgb: np.ndarray, lt: float, hud_sprites: Dict) -> np.ndarray:
    """Scene 2 (lt in 0..4.7s): Blitz Curler parabolic dip + net ripple + Low Screamer + 115->138 KM/H gauge."""
    tc = TacticalCanvas(base_rgb, bloom_tight=0.72, bloom_wide=0.44)
    gold = (245, 158, 11)
    crim = (239, 68, 68)
    bright = (255, 238, 185)

    # Coordinate reference (1x of VP_W=860, VP_H=732):
    # Goal mouth shifted safely below header: x in [230, 630], y_line=122, y_back=84
    gx0, gx1, gy_line, gy_back = 230.0, 630.0, 122.0, 84.0
    target_tl = (gx0 + 27.0, gy_back + 15.0)   # Top-left corner Blitz Curler pocket (y=99, 49px below header!)
    target_br = (gx1 - 30.0, gy_line - 10.0)   # Bottom-right corner Low Screamer pocket

    # Animated goal net mesh with physical ripple wave from Blitz Curler impact (lt = 2.05s) and Low Screamer (lt = 3.65s)
    impact1_t = 2.05
    impact2_t = 3.65
    rip1 = max(0.0, lt - impact1_t)
    rip2 = max(0.0, lt - impact2_t)
    amp1 = 11.0 * math.exp(-rip1 * 2.8) * math.sin(rip1 * 28.0) if rip1 > 0 else 0.0
    amp2 = 8.0 * math.exp(-rip2 * 3.4) * math.sin(rip2 * 34.0) if rip2 > 0 else 0.0

    nx_cols, ny_rows = 16, 4
    grid_pts = []
    for r in range(ny_rows + 1):
        row = []
        ty = r / ny_rows
        y_base = gy_back + (gy_line - gy_back) * ty
        for c in range(nx_cols + 1):
            tx = c / nx_cols
            x_base = gx0 + (gx1 - gx0) * tx
            edge_pin = math.sin(tx * math.pi) * (1.0 - ty * 0.7)
            d1 = math.hypot(x_base - target_tl[0], y_base - target_tl[1])
            d2 = math.hypot(x_base - target_br[0], y_base - target_br[1])
            dy = -(amp1 * math.exp(-d1 / 120.0) + amp2 * math.exp(-d2 / 110.0)) * edge_pin
            dx = -(amp1 * 0.45 * math.exp(-d1 / 110.0)) * edge_pin
            row.append((x_base + dx, y_base + dy))
        grid_pts.append(row)

    for r in range(ny_rows + 1):
        net_col = (245, 195, 110) if (r == 0 and abs(amp1) > 1.0) else (120, 145, 175)
        tc.polyline(grid_pts[r], net_col, 1)
    for c in range(nx_cols + 1):
        col_pts = [grid_pts[r][c] for r in range(ny_rows + 1)]
        tc.polyline(col_pts, (115, 138, 168), 1)

    # Diving goalkeeper silhouette reacting late to Blitz Curler
    dive_p = ease_out_cubic(ramp(lt, 1.35, 2.25))
    gk_x = 430.0 - dive_p * 116.0
    gk_y = 144.0 - dive_p * 16.0
    tc.circle((gk_x, gk_y), 11, (200, 75, 85), thickness=2)
    tc.circle((gk_x, gk_y), 5, (230, 95, 105), thickness=-1)
    if dive_p > 0.05:
        tc.line((430.0, 144.0), (gk_x, gk_y), (180, 65, 75), thickness=2)

    # Defender markers positioned along penalty box edge
    for dx, dy in [(355, 298), (495, 312), (585, 378)]:
        tc.circle((dx, dy), 13, (170, 62, 72), thickness=2)
        tc.circle((dx, dy), 5, (220, 78, 86), thickness=-1)

    # Striker launch node on right half-space
    launch_pt = (690.0, 518.0)
    tc.circle(launch_pt, 16, gold, thickness=2, glow_col=gold)
    tc.circle(launch_pt, 7, bright, thickness=-1)

    # Primary Trajectory 1: BLITZ CURLER dramatic outside-in dipping banana curve (lt = 0.65..2.05s)
    bz1 = sample_cubic_bezier(launch_pt, (760.0, 282.0), (545.0, 96.0), target_tl, steps=110)
    pred_a = ease_out_cubic(ramp(lt, 0.20, 0.70))
    if pred_a > 0.05:
        for i in range(0, len(bz1) - 2, 3):
            tc.line(bz1[i], bz1[i + 1], lerp_color((14, 20, 30), gold, 0.34 * pred_a), 1)

    shot1_p = ease_in_out_cubic(ramp(lt, 0.65, impact1_t))
    if shot1_p > 0.005:
        max_idx = int(round(shot1_p * (len(bz1) - 1)))
        trail_fade = 1.0 - 0.35 * ramp(lt, 3.2, 4.6)
        for i in range(1, max_idx + 1):
            frac = i / max(max_idx, 1)
            c_seg = lerp_color(crim, gold, frac ** 0.7)
            c_seg = lerp_color((15, 20, 28), c_seg, (0.25 + 0.75 * (frac ** 1.3)) * trail_fade)
            th = max(2, int(round(2 + 4 * frac)))
            g_col = lerp_color((0, 0, 0), lerp_color(crim, bright, frac), (0.30 + 0.65 * frac) * trail_fade)
            tc.line(bz1[i - 1], bz1[i], c_seg, th, glow_col=g_col, glow_thick=th + 2)

        for p_i in range(20):
            u_p = clamp01(shot1_p - p_i * 0.034)
            if u_p <= 0.02:
                continue
            pt = bz1[int(u_p * (len(bz1) - 1))]
            ang = (p_i * 2.39996) + lt * 4.0
            rad_off = (1.0 - u_p / max(shot1_p, 0.01)) * 16.0 + 3.0
            ex = pt[0] + math.cos(ang) * rad_off
            ey = pt[1] + math.sin(ang) * rad_off
            eb = clamp01((1.0 - p_i / 20.0) * trail_fade)
            tc.circle((ex, ey), 1.5 + 2.0 * eb, lerp_color(crim, bright, eb), -1, glow_col=lerp_color((0, 0, 0), gold, eb))

        if lt <= impact1_t + 0.45:
            tc.draw_football(bz1[max_idx], gold, radius=10.0, spin_angle=lt * 18.0)

    # Top-corner Impact Shockwave & Spark Burst at lt >= 2.05s
    if rip1 > 0.0:
        for ring_i, delay in enumerate((0.0, 0.14)):
            rr_t = rip1 - delay
            if 0.0 < rr_t < 1.2:
                rad = 12.0 + ease_out_cubic(rr_t / 1.2) * (105.0 if ring_i == 0 else 72.0)
                fade = (1.0 - rr_t / 1.2) ** 1.4
                rc = lerp_color((15, 20, 30), bright if ring_i == 0 else crim, fade)
                gc = lerp_color((0, 0, 0), gold if ring_i == 0 else crim, fade * 0.85)
                tc.circle(target_tl, rad, rc, thickness=3 if ring_i == 0 else 2, glow_col=gc)
        if rip1 < 1.05:
            sf = (1.0 - rip1 / 1.05) ** 1.2
            for k in range(16):
                ang = (k / 16.0) * math.pi * 2.0 + 0.22
                dist = (16.0 + (k % 3) * 12.0) + ease_out_cubic(rip1 / 1.05) * (64.0 + (k % 4) * 16.0)
                sp0 = (target_tl[0] + math.cos(ang) * (dist * 0.72), target_tl[1] + math.sin(ang) * (dist * 0.72))
                sp1 = (target_tl[0] + math.cos(ang) * dist, target_tl[1] + math.sin(ang) * dist)
                sc = lerp_color(crim, bright, (k % 2) * 0.7 + 0.2)
                tc.line(sp0, sp1, lerp_color((15, 20, 28), sc, sf), 2, glow_col=lerp_color((0, 0, 0), sc, sf))
        if rip1 < 1.8:
            tc.draw_pill_tag("BLITZ CURLER // TOP CORNER", 175.0, 224.0, gold, bright)

    # Secondary Trajectory 2: LOW SCREAMER laser tracer (lt = 2.75..3.65s)
    launch2 = (195.0, 512.0)
    bz2 = sample_cubic_bezier(launch2, (365.0, 380.0), (495.0, 240.0), target_br, steps=70)
    shot2_p = ease_out_cubic(ramp(lt, 2.75, impact2_t))
    if shot2_p > 0.01:
        m2 = int(round(shot2_p * (len(bz2) - 1)))
        for i in range(1, m2 + 1):
            frac = i / max(m2, 1)
            c2 = lerp_color(gold, crim, frac)
            tc.line(bz2[i - 1], bz2[i], c2, max(2, int(2 + 4 * frac)), glow_col=c2, glow_thick=5)
        tc.draw_football(bz2[m2], crim, radius=9.5, spin_angle=lt * 24.0)
        if rip2 > 0.0 and rip2 < 0.9:
            f2 = (1.0 - rip2 / 0.9) ** 1.3
            tc.circle(target_br, 12.0 + ease_out_cubic(rip2 / 0.9) * 76.0, lerp_color((14, 18, 28), crim, f2), 3, glow_col=lerp_color((0, 0, 0), crim, f2))

    # Bottom Viewport Telemetry HUD: Velocity Gauge (115 -> 138 KM/H) + Overdrive LED Bar
    vel_p = ease_out_cubic(ramp(lt, 0.75, 2.05))
    vel_kmh = int(round(115.0 + 23.0 * vel_p))
    tc.draw_segmented_bar(280, 676, 548, 26, 28, 0.62 + 0.38 * vel_p, gold, crim)
    return tc.finish(hud_sprites["vel"][vel_kmh])


def render_sim_phantom_dribbler(base_rgb: np.ndarray, lt: float, hud_sprites: Dict) -> np.ndarray:
    """Scene 3 (lt in 0..4.6s): Lightning zig-zag Double Touch + Accel Burst trail beating 4 defenders."""
    tc = TacticalCanvas(base_rgb, bloom_tight=0.76, bloom_wide=0.45)
    cyan = (56, 189, 248)
    gold = (212, 175, 90)
    ice = (220, 248, 255)
    red = (239, 68, 68)

    defenders = [
        (365.0, 470.0, 1.05),
        (535.0, 365.0, 1.80),
        (320.0, 255.0, 2.50),
        (515.0, 165.0, 3.20),
    ]
    waypoints = [
        (430.0, 580.0),
        (445.0, 500.0),
        (275.0, 445.0),
        (480.0, 395.0),
        (615.0, 315.0),
        (385.0, 275.0),
        (240.0, 200.0),
        (455.0, 140.0),
        (430.0, 86.0),
    ]
    dense_pts: List[Tuple[float, float]] = []
    cum_len = [0.0]
    for i in range(len(waypoints) - 1):
        p0, p1 = waypoints[i], waypoints[i + 1]
        steps = 20
        for s in range(steps if i < len(waypoints) - 2 else steps + 1):
            t = s / float(steps)
            pt = (p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t)
            if dense_pts:
                cum_len.append(cum_len[-1] + math.hypot(pt[0] - dense_pts[-1][0], pt[1] - dense_pts[-1][1]))
            dense_pts.append(pt)
    total_len = cum_len[-1]

    cut_nodes = [
        (waypoints[2], 1.12),
        (waypoints[4], 1.85),
        (waypoints[6], 2.52),
        (waypoints[7], 3.15),
    ]

    for i in range(0, len(dense_pts) - 2, 3):
        tc.line(dense_pts[i], dense_pts[i + 1], (26, 48, 68), 1)

    for dx, dy, beat_t in defenders:
        if lt >= beat_t:
            bt = lt - beat_t
            tc.circle((dx, dy), 26, (55, 42, 48), thickness=1)
            tc.circle((dx, dy), 11, (95, 52, 58), thickness=2)
            tc.line((dx - 8, dy - 8), (dx + 8, dy + 8), (195, 70, 80), 2)
            tc.line((dx + 8, dy - 8), (dx - 8, dy + 8), (195, 70, 80), 2)
            if bt < 0.85:
                f_b = (1.0 - bt / 0.85) ** 1.3
                tc.circle((dx, dy), 16 + ease_out_cubic(bt / 0.85) * 42, lerp_color((15, 22, 32), cyan, f_b), 2, glow_col=lerp_color((0, 0, 0), cyan, f_b))
        else:
            pulse = 1.0 + 0.08 * math.sin(lt * 8.0 + dx)
            tc.circle((dx, dy), 36 * pulse, (90, 32, 42), thickness=1)
            tc.circle((dx, dy), 13, red, thickness=2, glow_col=(140, 30, 35))
            tc.circle((dx, dy), 6, (255, 130, 135), thickness=-1)

    prog = ease_in_out_cubic(ramp(lt, 0.35, 3.85))
    cur_dist = prog * total_len
    cur_idx = 0
    for i, d_val in enumerate(cum_len):
        if d_val <= cur_dist:
            cur_idx = i
        else:
            break

    if cur_idx >= 1:
        for i in range(1, cur_idx + 1):
            frac = i / max(cur_idx, 1)
            col = lerp_color(gold, cyan, frac ** 0.65)
            col = lerp_color((16, 24, 38), col, 0.28 + 0.72 * (frac ** 1.2))
            th = max(2, int(round(2 + 4 * frac)))
            g_col = lerp_color((0, 0, 0), lerp_color(gold, ice, frac), 0.32 + 0.65 * frac)
            tc.line(dense_pts[i - 1], dense_pts[i], col, th, glow_col=g_col, glow_thick=th + 3)

        tail_start = max(1, cur_idx - 34)
        for j in range(tail_start, cur_idx, 2):
            f_t = (j - tail_start) / max(cur_idx - tail_start, 1)
            p_a = dense_pts[j]
            p_b = dense_pts[min(cur_idx, j + 2)]
            j_off = math.sin(j * 1.7 + lt * 26.0) * (8.5 * f_t)
            tc.line((p_a[0] + j_off, p_a[1] - j_off * 0.5), (p_b[0] - j_off, p_b[1] + j_off * 0.5), lerp_color(cyan, ice, f_t), 1, glow_col=cyan)

        for ghost_i in range(1, 6):
            g_idx = max(0, cur_idx - ghost_i * 7)
            gp = dense_pts[g_idx]
            ga = (1.0 - ghost_i / 6.0) * 0.72
            gc = lerp_color((16, 22, 34), cyan if ghost_i % 2 else gold, ga)
            tc.circle(gp, 15.0 - ghost_i * 1.3, gc, thickness=2, glow_col=lerp_color((0, 0, 0), cyan, ga * 0.7))

        carrier_pt = dense_pts[cur_idx]
        tc.circle(carrier_pt, 22.0, cyan, thickness=2, glow_col=cyan)
        tc.draw_football(carrier_pt, cyan, radius=10.0, spin_angle=lt * 20.0)

    for idx_n, ((cx_n, cy_n), trig_t) in enumerate(cut_nodes):
        dt = lt - trig_t
        if 0.0 < dt < 1.15:
            fade = (1.0 - dt / 1.15) ** 1.35
            r_big = 14.0 + ease_out_cubic(dt / 1.15) * 86.0
            r_in = 10.0 + ease_out_cubic(dt / 1.15) * 48.0
            tc.circle((cx_n, cy_n), r_big, lerp_color((14, 20, 30), cyan, fade), 3, glow_col=lerp_color((0, 0, 0), cyan, fade))
            tc.circle((cx_n, cy_n), r_in, lerp_color((14, 20, 30), gold, fade), 2, glow_col=lerp_color((0, 0, 0), gold, fade * 0.8))
            if dt < 0.80:
                tag_x = cx_n + (88.0 if cx_n < 430 else -95.0)
                tc.draw_pill_tag("ACCEL BURST", tag_x, cy_n - 26.0, cyan, ice)

    st_val = 11 + int(round(5.0 * ease_out_cubic(ramp(lt, 0.5, 2.3))))
    tc.draw_segmented_bar(280, 676, 548, 26, 28, 0.48 + 0.52 * prog, gold, cyan)
    return tc.finish(hud_sprites["sharp"][st_val])


def render_sim_maestro_playmaker(base_rgb: np.ndarray, lt: float, hud_sprites: Dict) -> np.ndarray:
    """Scene 4 (lt in 0..4.6s): Midfield radar sweep + 3 crisp separated glowing through-ball & Edged Crossing arcs."""
    tc = TacticalCanvas(base_rgb, bloom_tight=0.58, bloom_wide=0.32)
    gold = (234, 179, 8)
    amber = (253, 230, 138)
    white_gold = (255, 248, 220)
    red = (220, 68, 76)

    origin = (430.0, 510.0)

    # Sweeping tactical radar cone
    sweep_ang = math.radians(-90.0 + 62.0 * math.sin(lt * 1.55 - 0.5))
    cone_half = math.radians(16.0)
    radar_r = 415.0
    for step in range(16):
        u = step / 15.0
        a_cur = sweep_ang - cone_half + 2.0 * cone_half * u
        px = origin[0] + math.cos(a_cur) * radar_r
        py = origin[1] + math.sin(a_cur) * radar_r
        intensity = (1.0 - abs(u - 0.5) * 1.7) * 0.18
        if intensity > 0.01:
            tc.line(origin, (px, py), lerp_color((14, 19, 28), gold, intensity), 2, glow_col=lerp_color((0, 0, 0), gold, intensity * 0.9))
    tc.line(origin, (origin[0] + math.cos(sweep_ang) * radar_r, origin[1] + math.sin(sweep_ang) * radar_r), amber, 2, glow_col=gold)

    # Two organized defensive lines
    mid_line = [(205, 385), (355, 392), (505, 392), (655, 385)]
    back_line = [(225, 255), (365, 245), (495, 245), (635, 255)]
    tc.polyline(mid_line, (115, 48, 56), 1)
    tc.polyline(back_line, (115, 48, 56), 1)
    for mx, my in mid_line + back_line:
        tc.circle((mx, my), 11, red, thickness=2)
        tc.circle((mx, my), 4, (245, 115, 120), thickness=-1)

    # 3 Cleanly Separated Curved Pass Vectors (zero glow collision!)
    passes = [
        {
            "name": "VISIONARY THROUGH",
            "pts": sample_cubic_bezier(origin, (418, 375), (446, 265), (448, 146), steps=80),
            "t0": 0.45,
            "t1": 1.45,
            "col": gold,
            "tag_pos": (448.0, 96.0),
        },
        {
            "name": "EDGED CROSSING",
            "pts": sample_cubic_bezier((745, 420), (775, 245), (680, 140), (618, 178), steps=85),
            "t0": 0.90,
            "t1": 1.98,
            "col": amber,
            "tag_pos": (695.0, 118.0),
        },
        {
            "name": "VECTOR SWITCH",
            "pts": sample_cubic_bezier(origin, (235, 430), (140, 295), (178, 182), steps=80),
            "t0": 1.15,
            "t1": 2.15,
            "col": (245, 198, 72),
            "tag_pos": (178.0, 122.0),
        },
    ]

    # Playmaker feed to right wing for Edged Cross
    wing_p = ease_out_cubic(ramp(lt, 0.25, 0.90))
    wing_pts = sample_cubic_bezier(origin, (580, 490), (675, 460), (745, 420), steps=40)
    if wing_p > 0.01:
        mw = int(round(wing_p * (len(wing_pts) - 1)))
        for i in range(1, mw + 1):
            tc.line(wing_pts[i - 1], wing_pts[i], lerp_color((40, 35, 22), gold, i / max(mw, 1)), 2, glow_col=(115, 86, 10))
    tc.circle((745, 420), 11, gold, thickness=2, glow_col=gold)

    locked_count = 0
    for pinfo in passes:
        pts = pinfo["pts"]
        prog = ease_out_cubic(ramp(lt, pinfo["t0"], pinfo["t1"]))
        for i in range(0, len(pts) - 2, 4):
            tc.line(pts[i], pts[i + 1], (62, 54, 24), 1)

        if prog > 0.01:
            m_idx = int(round(prog * (len(pts) - 1)))
            for i in range(1, m_idx + 1):
                frac = i / max(m_idx, 1)
                c_seg = lerp_color(gold, white_gold, frac ** 0.75)
                c_seg = lerp_color((22, 24, 30), c_seg, 0.32 + 0.68 * (frac ** 1.1))
                th = max(2, int(round(2 + 3 * frac)))
                tc.line(pts[i - 1], pts[i], c_seg, th, glow_col=lerp_color((0, 0, 0), pinfo["col"], 0.35 + 0.45 * frac), glow_thick=th + 2)
            tc.draw_football(pts[m_idx], pinfo["col"], radius=8.5, spin_angle=lt * 16.0)

        dst = pts[-1]
        if lt >= pinfo["t1"] - 0.08:
            locked_count += 1
            dt_l = max(0.0, lt - (pinfo["t1"] - 0.08))
            pulse = 1.0 + 0.12 * math.sin(dt_l * 9.0)
            hex_r = 22.0 * pulse
            rot = dt_l * 1.4
            h_pts = [(dst[0] + math.cos(rot + k * math.pi / 3.0) * hex_r, dst[1] + math.sin(rot + k * math.pi / 3.0) * hex_r) for k in range(6)]
            tc.polyline(h_pts, white_gold, 2, closed=True, glow_col=gold, glow_thick=3)
            if dt_l < 0.9:
                lf = (1.0 - dt_l / 0.9) ** 1.3
                tc.circle(dst, 20 + ease_out_cubic(dt_l / 0.9) * 48, lerp_color((16, 20, 28), amber, lf), 2, glow_col=lerp_color((0, 0, 0), gold, lf * 0.75))
            tc.circle(dst, 7, amber, -1, glow_col=gold)
            tc.draw_pill_tag(pinfo["name"], pinfo["tag_pos"][0], pinfo["tag_pos"][1], gold, amber)
        else:
            tc.circle(dst, 14, (130, 108, 45), 1)
            tc.circle(dst, 5, (180, 150, 60), -1)

    tc.circle(origin, 18 + 3 * math.sin(lt * 6.0), gold, 2, glow_col=gold)
    tc.circle(origin, 8, white_gold, -1)

    tc.draw_segmented_bar(280, 676, 548, 26, 28, 0.35 + 0.65 * (locked_count / 3.0), gold, amber)
    return tc.finish(hud_sprites["posture"])


def render_sim_titan_wall(base_rgb: np.ndarray, lt: float, hud_sprites: Dict) -> np.ndarray:
    """Scene 5 (lt in 0..4.6s): Hexagonal machined shield grid + expanding intercept shockwave stopping red attacks."""
    tc = TacticalCanvas(base_rgb, bloom_tight=0.72, bloom_wide=0.42)
    em = (16, 185, 129)
    em_hi = (110, 245, 200)
    gold = (212, 175, 90)
    red = (239, 68, 68)
    red_hi = (255, 140, 145)

    wall_cx, wall_cy = 430.0, 325.0
    hex_r = 34.0
    dx_h = hex_r * 1.5
    dy_h = hex_r * math.sqrt(3.0)
    wave_times = [1.20, 2.00, 2.85]

    for col_i in range(-7, 8):
        for row_i in range(-3, 5):
            hx = wall_cx + col_i * dx_h
            hy = wall_cy + row_i * dy_h + (dy_h * 0.5 if (col_i % 2) else 0.0)
            rel_d = math.hypot((hx - wall_cx) / 355.0, (hy - (wall_cy + 140.0)) / 245.0)
            if rel_d < 0.42 or rel_d > 1.06 or hy < 155 or hy > 540:
                continue

            cell_dist = math.hypot(hx - wall_cx, hy - wall_cy)
            energy = 0.22 + 0.08 * math.sin(lt * 3.5 - cell_dist * 0.015)
            for wt in wave_times:
                dt = lt - wt
                if 0.0 < dt < 1.35:
                    ring_r = ease_out_cubic(dt / 1.35) * 420.0
                    ring_hit = math.exp(-((cell_dist - ring_r) / 48.0) ** 2) * (1.0 - dt / 1.35)
                    energy += ring_hit * 1.15
            energy = clamp01(energy)

            h_pts = [
                (hx + math.cos(k * math.pi / 3.0) * (hex_r - 2.5), hy + math.sin(k * math.pi / 3.0) * (hex_r - 2.5))
                for k in range(6)
            ]
            if energy > 0.35:
                fill_poly = np.array([[int(round(p[0])), int(round(p[1]))] for p in h_pts], dtype=np.int32)
                ov_col = lerp_color((12, 22, 24), em, (energy - 0.35) * 0.42)
                cv2.fillPoly(tc.img, [fill_poly], ov_col, cv2.LINE_AA)
            edge_col = lerp_color((24, 65, 58), em_hi if energy > 0.72 else em, energy)
            g_col = lerp_color((0, 0, 0), em if energy < 0.8 else gold, max(0.0, energy - 0.28)) if energy > 0.30 else None
            tc.polyline(h_pts, edge_col, 2 if energy > 0.55 else 1, closed=True, glow_col=g_col, glow_thick=3)

    attacks = [
        ((155.0, 92.0), (255.0, 290.0), 0.45, 1.20),
        ((430.0, 82.0), (430.0, 242.0), 0.85, 1.75),
        ((705.0, 96.0), (605.0, 290.0), 1.15, 2.00),
        ((300.0, 86.0), (355.0, 255.0), 1.95, 2.85),
    ]
    blocked_cnt = 0
    for src, stop_pt, t0, t_hit in attacks:
        prog = ease_out_cubic(ramp(lt, t0, t_hit))
        if prog <= 0.01:
            continue
        cur = (src[0] + (stop_pt[0] - src[0]) * prog, src[1] + (stop_pt[1] - src[1]) * prog)
        hit = lt >= t_hit
        if hit:
            blocked_cnt += 1
        dt_h = max(0.0, lt - t_hit)
        fade_red = 1.0 - 0.55 * ramp(dt_h, 0.5, 2.2)

        c_vec = lerp_color((24, 18, 24), red, fade_red)
        tc.line(src, cur, c_vec, 3, glow_col=lerp_color((0, 0, 0), red, fade_red * 0.85), glow_thick=5)

        if not hit:
            tc.circle(cur, 8, red_hi, -1, glow_col=red)
        else:
            if dt_h < 1.3:
                sf = (1.0 - dt_h / 1.3) ** 1.25
                tc.circle(stop_pt, 10 + ease_out_cubic(dt_h / 1.3) * 58, lerp_color((14, 22, 26), em_hi, sf), 2, glow_col=lerp_color((0, 0, 0), em, sf))
                base_ang = math.atan2(src[1] - stop_pt[1], src[0] - stop_pt[0])
                for k in range(9):
                    ang = base_ang + (k - 4) * 0.24
                    r0 = 8 + ease_out_cubic(dt_h / 1.3) * 28
                    r1 = r0 + 18 + (k % 3) * 9
                    p0 = (stop_pt[0] + math.cos(ang) * r0, stop_pt[1] + math.sin(ang) * r0)
                    p1 = (stop_pt[0] + math.cos(ang) * r1, stop_pt[1] + math.sin(ang) * r1)
                    sc = gold if k % 2 == 0 else em_hi
                    tc.line(p0, p1, lerp_color((15, 22, 28), sc, sf), 2, glow_col=lerp_color((0, 0, 0), sc, sf))
            tc.circle(stop_pt, 10, em_hi, 2, glow_col=em)
            tc.circle(stop_pt, 4, gold, -1)

    for wt in wave_times:
        dt = lt - wt
        if 0.0 < dt < 1.45:
            fade = (1.0 - dt / 1.45) ** 1.3
            rad = 26.0 + ease_out_cubic(dt / 1.45) * 310.0
            tc.circle((wall_cx, wall_cy + 15), rad, lerp_color((12, 22, 26), em_hi, fade), 3, glow_col=lerp_color((0, 0, 0), em, fade))
            tc.circle((wall_cx, wall_cy + 15), rad * 0.72, lerp_color((12, 22, 26), gold, fade * 0.8), 2, glow_col=lerp_color((0, 0, 0), gold, fade * 0.65))

    tc.circle((wall_cx, wall_cy + 15), 20, em, 3, glow_col=em)
    tc.circle((wall_cx, wall_cy + 15), 9, gold, -1, glow_col=gold)
    tc.draw_pill_tag("FORTRESS LOCKDOWN", wall_cx, wall_cy + 62.0, em, em_hi)

    tc.draw_segmented_bar(280, 676, 548, 26, 28, 0.55 + 0.45 * (blocked_cnt / 4.0), gold, em)
    return tc.finish(hud_sprites["lockdown"])


def render_sim_iron_keeper(base_rgb: np.ndarray, lt: float, hud_sprites: Dict) -> np.ndarray:
    """Scene 6 (lt in 0..3.4s): Goal-mouth reflex deflection arc stopping 2 corner shots + defense aura wave."""
    tc = TacticalCanvas(base_rgb, bloom_tight=0.72, bloom_wide=0.42)
    mint = (45, 212, 191)
    mint_hi = (175, 255, 245)
    gold = (212, 175, 90)
    gold_hi = (255, 238, 185)
    red = (239, 68, 68)

    gk_home = (430.0, 412.0)

    # 1. Defensive Line Aura Waves pulsing continuously outward across foreground defense line
    for w_i in range(3):
        phase = (lt * 0.72 + w_i * 0.333) % 1.0
        rx = 65.0 + phase * 330.0
        ry = 18.0 + phase * 76.0
        fade = (1.0 - phase) ** 1.35 * 0.85
        col = lerp_color((14, 24, 30), mint if w_i % 2 == 0 else gold, fade)
        g_col = lerp_color((0, 0, 0), mint if w_i % 2 == 0 else gold, fade * 0.9)
        cv2.ellipse(tc.img, (int(gk_home[0]), int(gk_home[1] + 68)), (int(rx), int(ry)), 0, 0, 360, col, 2, cv2.LINE_AA)
        cv2.ellipse(tc.glow, (int(gk_home[0] * 0.5), int((gk_home[1] + 68) * 0.5)), (int(rx * 0.5), int(ry * 0.5)), 0, 0, 360, g_col, 2, cv2.LINE_AA)

    for ax, ay in [(185, 515), (345, 538), (515, 538), (675, 515)]:
        pulse = 1.0 + 0.12 * math.sin(lt * 7.0 + ax)
        tc.circle((ax, ay), 13 * pulse, mint, 2, glow_col=(20, 115, 105))
        tc.circle((ax, ay), 5, gold_hi, -1)

    shots = [
        {
            "src": (520.0, 595.0),
            "ctrl1": (395.0, 465.0),
            "ctrl2": (260.0, 290.0),
            "save_pt": (178.0, 206.0),
            "bounce_pt": (76.0, 134.0),
            "t_launch": 0.30,
            "t_save": 1.02,
            "arc_ctrl": (315.0, 242.0),
            "tag_pos": (212.0, 266.0),
        },
        {
            "src": (310.0, 595.0),
            "ctrl1": (455.0, 475.0),
            "ctrl2": (600.0, 325.0),
            "save_pt": (682.0, 232.0),
            "bounce_pt": (786.0, 160.0),
            "t_launch": 1.10,
            "t_save": 1.72,
            "arc_ctrl": (555.0, 255.0),
            "tag_pos": (642.0, 292.0),
        },
    ]

    saves_done = 0
    for s_idx, sh in enumerate(shots):
        in_pts = sample_cubic_bezier(sh["src"], sh["ctrl1"], sh["ctrl2"], sh["save_pt"], steps=65)
        p_in = ease_out_cubic(ramp(lt, sh["t_launch"], sh["t_save"]))
        saved = lt >= sh["t_save"] - 0.03
        if saved:
            saves_done += 1

        if p_in > 0.01:
            mi = int(round(p_in * (len(in_pts) - 1)))
            fade_s = 1.0 - 0.40 * ramp(lt, sh["t_save"] + 0.9, 3.3)
            for i in range(1, mi + 1):
                frac = i / max(mi, 1)
                c_r = lerp_color((28, 18, 22), red, (0.3 + 0.7 * frac) * fade_s)
                tc.line(in_pts[i - 1], in_pts[i], c_r, max(2, int(2 + 3 * frac)), glow_col=lerp_color((0, 0, 0), red, frac * fade_s), glow_thick=5)
            if not saved:
                tc.draw_football(in_pts[mi], red, radius=9.5, spin_angle=lt * 22.0)

        arc_p = ease_out_quint(ramp(lt, sh["t_save"] - 0.42, sh["t_save"]))
        if arc_p > 0.01:
            arc_pts = sample_cubic_bezier(gk_home, sh["arc_ctrl"], sh["arc_ctrl"], sh["save_pt"], steps=55)
            ma = int(round(arc_p * (len(arc_pts) - 1)))
            for i in range(1, ma + 1):
                frac = i / max(ma, 1)
                c_a = lerp_color(gold, mint_hi, frac ** 0.7)
                th = max(3, int(round(3 + 5 * frac)))
                tc.line(arc_pts[i - 1], arc_pts[i], c_a, th, glow_col=lerp_color(gold, mint, frac), glow_thick=th + 4)
            tc.circle(arc_pts[ma], 14, mint_hi, 2, glow_col=mint)

        if saved:
            dt_s = max(0.0, lt - (sh["t_save"] - 0.03))
            b_p = ease_out_cubic(ramp(dt_s, 0.0, 0.55))
            sp = sh["save_pt"]
            bp = sh["bounce_pt"]
            cur_b = (sp[0] + (bp[0] - sp[0]) * b_p, sp[1] + (bp[1] - sp[1]) * b_p)
            tc.line(sp, cur_b, gold_hi, 3, glow_col=gold, glow_thick=6)
            if b_p < 0.95:
                tc.draw_football(cur_b, gold, radius=9.0, spin_angle=-lt * 25.0)

            if dt_s < 1.35:
                sf = (1.0 - dt_s / 1.35) ** 1.2
                tc.circle(sp, 14 + ease_out_cubic(dt_s / 1.35) * 86, lerp_color((14, 24, 28), mint_hi, sf), 3, glow_col=lerp_color((0, 0, 0), mint, sf))
                tc.circle(sp, 10 + ease_out_cubic(dt_s / 1.35) * 56, lerp_color((14, 24, 28), gold_hi, sf), 2, glow_col=lerp_color((0, 0, 0), gold, sf))
                for k in range(16):
                    ang = (k / 16.0) * math.pi * 2.0 + 0.15 * s_idx
                    r0 = 12 + ease_out_cubic(dt_s / 1.35) * 34
                    r1 = r0 + 20 + (k % 3) * 10
                    p0 = (sp[0] + math.cos(ang) * r0, sp[1] + math.sin(ang) * r0)
                    p1 = (sp[0] + math.cos(ang) * r1, sp[1] + math.sin(ang) * r1)
                    sc = gold_hi if k % 2 == 0 else mint_hi
                    tc.line(p0, p1, lerp_color((14, 24, 28), sc, sf), 2, glow_col=lerp_color((0, 0, 0), sc, sf))
            tc.draw_pill_tag("DEFLECTED", sh["tag_pos"][0], sh["tag_pos"][1], mint, gold_hi)

    tc.circle(gk_home, 18, mint, 3, glow_col=mint)
    tc.circle(gk_home, 8, gold_hi, -1, glow_col=gold)

    tc.draw_segmented_bar(280, 676, 548, 26, 28, 0.45 + 0.55 * (saves_done / 2.0), gold, mint)
    return tc.finish(hud_sprites["saves"][saves_done])


SIM_RENDERERS = {
    1: render_sim_omega_finisher,
    2: render_sim_phantom_dribbler,
    3: render_sim_maestro_playmaker,
    4: render_sim_titan_wall,
    5: render_sim_iron_keeper,
}


# ---------------------------------------------------------------------------
# Pre-rendered Scene Asset Bundle (Built ONCE in ~2-3 seconds!)
# ---------------------------------------------------------------------------
class ShowcaseAssets:
    def __init__(self) -> None:
        t0 = time.perf_counter()
        print("[ASSETS] Pre-rendering 2x SSAA brand crests, typography, chips & tactical viewports...")

        rng = np.random.default_rng(20261214)
        self.dither = rng.uniform(-0.8, 0.8, size=(VID_H, VID_W, 3)).astype(np.float32)

        # Pitch blueprint & radial distance map for Cold Open radial reveal
        self.pitch_rgba = build_pitch_blueprint_rgba(VID_W, VID_H)
        yy, xx = np.mgrid[0:VID_H, 0:VID_W].astype(np.float32)
        self.rad_norm = np.hypot((xx - VID_W * 0.5) / (VID_W * 0.56), (yy - VID_H * 0.5) / (VID_H * 0.60))

        # High-res machined HF shield crest (640x640 master + cached target sizes)
        self.crest_hi, self.crest_mask_hi = render_hf_crest_hires(640)
        self.crest_mini = self.crest_hi.resize((42, 42), Image.Resampling.LANCZOS)
        self.crest_s1_sz = 340
        self.crest_s1_rgba = np.asarray(self.crest_hi.resize((self.crest_s1_sz, self.crest_s1_sz), Image.Resampling.LANCZOS), dtype=np.uint8)
        self.crest_s1_mask = np.asarray(self.crest_mask_hi.resize((self.crest_s1_sz, self.crest_s1_sz), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0

        self.crest_s7_sz = 250
        self.crest_s7_rgba = np.asarray(self.crest_hi.resize((self.crest_s7_sz, self.crest_s7_sz), Image.Resampling.LANCZOS), dtype=np.uint8)
        self.crest_s7_mask = np.asarray(self.crest_mask_hi.resize((self.crest_s7_sz, self.crest_s7_sz), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0

        # Precompute diagonal sheen coordinate grids for both crest sizes
        self.sheen_u_s1 = self._make_diag_u(self.crest_s1_sz)
        self.sheen_u_s7 = self._make_diag_u(self.crest_s7_sz)

        # Precomputed soft Gaussian bokeh stamp for ambient dust motes (25x25)
        my, mx = np.mgrid[-12:13, -12:13].astype(np.float32)
        self.mote_stamp = np.exp(-0.5 * ((mx / 3.4) ** 2 + (my / 3.4) ** 2)).astype(np.float32)
        # Precomputed large soft radial glow stamp (for crest backlight)
        gy, gx = np.mgrid[-210:211, -210:211].astype(np.float32)
        self.crest_halo_stamp = np.exp(-0.5 * ((gx / 110.0) ** 2 + (gy / 110.0) ** 2)).astype(np.float32)

        # Deterministic ambient floating dust motes (26 motes across 1920x1080)
        self.n_motes = 26
        self.mote_x0 = rng.uniform(110, VID_W - 110, size=self.n_motes)
        self.mote_y0 = rng.uniform(100, VID_H - 90, size=self.n_motes)
        self.mote_vx = rng.uniform(-9.0, 9.0, size=self.n_motes)
        self.mote_vy = rng.uniform(-22.0, -7.0, size=self.n_motes)
        self.mote_phase = rng.uniform(0.0, 2.0 * math.pi, size=self.n_motes)
        self.mote_alpha = rng.uniform(0.16, 0.36, size=self.n_motes)

        # Scene 1 Cold Open base (NO pitch lines baked so we can animate radial draw!) + pitch-included version
        self.s1_bg_clean = build_obsidian_base(
            accent=GOLD_MAIN, accent_pos=(0.50, 0.38), accent_strength=0.14, gold_center_strength=0.06,
            pitch_rgba=None, dither_noise=self.dither,
        )
        self.s1_title = render_tracked_text_sprite(
            "HAYO FOOTBALL", 1500, 120, load_font(86, "Bold"), tracking=18.0,
            color=(*INK_PRIMARY, 255), align="center", shadow=True,
            grad_top=(254, 255, 255), grad_bot=(206, 215, 232),
        )
        self.s1_divider = render_gold_divider_sprite(560, 32, GOLD_MAIN)
        self.s1_sub = render_tracked_text_sprite(
            "CUSTOM HYBRID SKILL ENGINE  ·  ARM64 RUST", 1500, 58, load_font(27, "SemiBold"), tracking=6.2,
            color=(*GOLD_LIGHT, 250), align="center", shadow=True,
        )
        self.s1_footer = render_tracked_text_sprite(
            "HAYO 26  ·  @Hayoyoyoj", 900, 44, load_font(21, "Regular"), tracking=7.0,
            color=(*INK_SECONDARY, 215), align="center", shadow=False,
        )

        # Scenes 2..6 (5 Skill Scenes): pre-bake obsidian + accent + pitch + broadcast chrome + all left-column sprites!
        self.viewport_bgs = build_viewport_backgrounds()
        self.skill_assets: Dict[int, Dict] = {}
        for spec in SKILLS:
            bg = build_obsidian_base(
                accent=spec.accent_primary,
                accent_pos=(0.73, 0.51),
                accent_strength=0.115,
                gold_center_strength=0.04,
                pitch_rgba=self.pitch_rgba,
                dither_noise=self.dither,
            )
            chrome = build_skill_chrome_layer(spec, self.crest_mini)
            blit_sprite(bg, chrome, 0, 0, 1.0)

            eyebrow_sp = render_eyebrow_pill_sprite(spec.eyebrow, spec.accent_primary)

            # Auto-fit bold display title cleanly inside 824px left column
            t_size = 74
            while t_size > 54:
                ft = load_font(t_size, "Bold")
                tw, _ = measure_tracked_text(spec.title, ft, 2.2)
                if tw <= 816:
                    break
                t_size -= 2
            title_sp = render_tracked_text_sprite(
                spec.title, 836, 98, load_font(t_size, "Bold"), tracking=2.2,
                color=(*INK_PRIMARY, 255), align="left", pad_x=0, shadow=True,
                grad_top=(255, 255, 255), grad_bot=lerp_color((210, 218, 232), spec.accent_primary, 0.14),
            )

            # Tagline auto-fit inside 824px
            tag_sz = 26
            while tag_sz > 20:
                ftg = load_font(tag_sz, "SemiBold")
                if ftg.getlength(spec.tagline) <= 816:
                    break
                tag_sz -= 1
            tagline_sp = render_tracked_text_sprite(
                spec.tagline, 836, 44, load_font(tag_sz, "SemiBold"), tracking=0.8,
                color=(*INK_SOFT, 240), align="left", pad_x=0, shadow=True,
            )

            chip_sps = [
                render_skill_chip_sprite(lbl, i + 1, spec.accent_primary, width=402, height=62)
                for i, lbl in enumerate(spec.chips)
            ]
            telem_sp = render_telemetry_pill_sprite(spec.telemetry, spec.accent_primary, width=824, height=64)
            status_sp = render_tracked_text_sprite(
                f"STACK ARMED  //  {len(spec.chips)} SKILLS ACTIVE  //  REALTIME VECTOR TELEMETRY",
                796, 28, load_mono_font(13, "SemiBold"), tracking=1.0,
                color=(*INK_SECONDARY, 230), align="left", pad_x=0, shadow=False,
            )

            self.skill_assets[spec.index] = {
                "spec": spec,
                "bg": bg,
                "eyebrow": eyebrow_sp,
                "title": title_sp,
                "tagline": tagline_sp,
                "chips": chip_sps,
                "telemetry": telem_sp,
                "status": status_sp,
                "vp_bg": self.viewport_bgs[spec.index],
            }

        # Pre-rendered crisp 2x SSAA tabular JetBrainsMono HUD telemetry value sprites (has crisp `→` glyph & zero digit jitter!)
        f_hud_val = load_mono_font(31, "Bold")
        self.hud_sprites = {
            "vel": {
                v: render_tracked_text_sprite(
                    f"{v} KM/H", 242, 44, f_hud_val, 0.5,
                    color=(*( (255, 238, 185) if v >= 134 else (245, 158, 11) ), 255),
                    align="left", pad_x=0, shadow=False,
                )
                for v in range(115, 139)
            },
            "sharp": {
                s: render_tracked_text_sprite(
                    f"11 → {s}", 242, 44, f_hud_val, 0.5,
                    color=(*( (220, 248, 255) if s == 16 else (56, 189, 248) ), 255),
                    align="left", pad_x=0, shadow=False,
                )
                for s in range(11, 17)
            },
            "posture": render_tracked_text_sprite(
                "0.0%", 242, 44, f_hud_val, 0.8, color=(253, 230, 138, 255), align="left", pad_x=0, shadow=False,
            ),
            "lockdown": render_tracked_text_sprite(
                "100%", 242, 44, f_hud_val, 0.8, color=(110, 245, 200, 255), align="left", pad_x=0, shadow=False,
            ),
            "saves": {
                n: render_tracked_text_sprite(
                    f"{n}/2 SAVED", 242, 44, load_mono_font(28, "Bold"), 0.4,
                    color=(175, 255, 245, 255), align="left", pad_x=0, shadow=False,
                )
                for n in range(0, 3)
            },
        }

        # Scene 7 Outro Lockup
        self.s7_bg = build_obsidian_base(
            accent=GOLD_MAIN, accent_pos=(0.50, 0.34), accent_strength=0.14, gold_center_strength=0.07,
            pitch_rgba=self.pitch_rgba, dither_noise=self.dither,
        )
        self.s7_title = render_tracked_text_sprite(
            "HAYO FOOTBALL", 1500, 108, load_font(76, "Bold"), tracking=16.0,
            color=(*INK_PRIMARY, 255), align="center", shadow=True,
            grad_top=(254, 255, 255), grad_bot=(208, 217, 234),
        )
        self.s7_divider = render_gold_divider_sprite(520, 30, GOLD_MAIN)
        self.s7_sub = render_tracked_text_sprite(
            "HAYO 26  ·  RUST ARM64 EDITION", 1200, 50, load_font(26, "SemiBold"), tracking=6.5,
            color=(*GOLD_LIGHT, 248), align="center", shadow=True,
        )
        self.s7_badges = [render_outro_badge_sprite(sp, width=328, height=98) for sp in SKILLS]
        self.s7_cta = render_telegram_pill_sprite("t.me/Hayoyoyoj", width=440, height=74)

        print(f"[ASSETS] Ready in {time.perf_counter() - t0:.2f}s")

    @staticmethod
    def _make_diag_u(sz: int) -> np.ndarray:
        yy, xx = np.mgrid[0:sz, 0:sz].astype(np.float32)
        return (0.64 * (xx / sz) + 0.36 * (yy / sz)).astype(np.float32)

    def apply_crest_with_sheen(
        self,
        frame: np.ndarray,
        base_rgba: np.ndarray,
        mask: np.ndarray,
        diag_u: np.ndarray,
        cx: int,
        cy: int,
        scale: float,
        opacity: float,
        sweep_p: float,
    ) -> None:
        if opacity <= 0.004:
            return
        sz = base_rgba.shape[0]
        if abs(scale - 1.0) > 0.003:
            cur_sz = max(48, int(round(sz * scale)))
            rgba = cv2.resize(base_rgba, (cur_sz, cur_sz), interpolation=cv2.INTER_AREA if cur_sz < sz else cv2.INTER_CUBIC)
            m_use = cv2.resize(mask, (cur_sz, cur_sz), interpolation=cv2.INTER_LINEAR)
            u_use = self._make_diag_u(cur_sz) if (0.0 < sweep_p < 1.0) else None
        else:
            cur_sz = sz
            rgba = base_rgba.copy() if (0.0 < sweep_p < 1.0) else base_rgba
            m_use = mask
            u_use = diag_u

        if 0.0 < sweep_p < 1.0 and u_use is not None:
            pos = -0.25 + 1.50 * ease_in_out_cubic(sweep_p)
            band = np.exp(-((u_use - pos) / 0.082) ** 2)
            core = np.exp(-((u_use - pos) / 0.026) ** 2) * 0.55
            sheen = (band + core) * m_use
            rgb_f = rgba[:, :, :3].astype(np.float32)
            rgb_f[:, :, 0] += sheen * 155.0
            rgb_f[:, :, 1] += sheen * 138.0
            rgb_f[:, :, 2] += sheen * 96.0
            rgba[:, :, :3] = np.clip(rgb_f, 0, 255).astype(np.uint8)

        blit_rgba_array(frame, rgba, cx - cur_sz // 2, cy - cur_sz // 2, opacity)

    def draw_dust_motes(self, frame: np.ndarray, t_global: float, opacity: float, color: Tuple[int, int, int] = GOLD_LIGHT) -> None:
        if opacity <= 0.01:
            return
        for m in range(self.n_motes):
            mx = (self.mote_x0[m] + self.mote_vx[m] * t_global) % (VID_W - 180) + 90
            my = (self.mote_y0[m] + self.mote_vy[m] * t_global) % (VID_H - 160) + 80
            tw = 0.55 + 0.45 * math.sin(t_global * 2.2 + self.mote_phase[m])
            add_glow_stamp(frame, self.mote_stamp, mx, my, color, self.mote_alpha[m] * tw * opacity)


# ---------------------------------------------------------------------------
# Per-Scene Frame Renderers
# ---------------------------------------------------------------------------
def render_scene_cold_open(assets: ShowcaseAssets, t_global: float, lt: float) -> np.ndarray:
    """Scene 1 (0.0s - 3.5s): Pitch blueprint radial draw, HF crest sheen, title & tagline."""
    frame = assets.s1_bg_clean.copy()

    # 1. Tactical pitch blueprint drawing radially outward (0.05..0.95s)
    rad_p = ease_out_cubic(ramp(lt, 0.04, 0.95))
    if rad_p >= 0.995:
        blit_rgba_array(frame, assets.pitch_rgba, 0, 0, 1.0)
    elif rad_p > 0.01:
        r_thresh = rad_p * 1.15
        edge = np.clip((r_thresh - assets.rad_norm) / 0.14, 0.0, 1.0)
        p_mod = assets.pitch_rgba.copy()
        p_mod[:, :, 3] = (p_mod[:, :, 3].astype(np.float32) * edge).astype(np.uint8)
        blit_rgba_array(frame, p_mod, 0, 0, 1.0)

    # 2. Warm champagne-gold crest halo blooming behind center
    halo_str = ease_out_cubic(ramp(lt, 0.15, 1.15)) * (0.32 + 0.10 * math.exp(-((lt - 1.48) / 0.35) ** 2))
    add_glow_stamp(frame, assets.crest_halo_stamp, VID_W * 0.5, 340.0, GOLD_MAIN, halo_str)

    # 3. Ambient floating golden dust motes
    assets.draw_dust_motes(frame, t_global, ease_out_cubic(ramp(lt, 0.30, 1.10)))

    # 4. Machined HF Shield Crest scaling in + diagonal metallic specular sheen sweep (glinting cleanly at t=1.8s!)
    crest_p = ease_out_quint(ramp(lt, 0.25, 1.15))
    crest_a = ease_out_cubic(ramp(lt, 0.25, 0.80))
    scale = 0.78 + 0.22 * crest_p
    dy_c = int(round((1.0 - crest_p) * 24.0))
    sweep_p = ramp(lt, 1.32, 2.22)
    assets.apply_crest_with_sheen(
        frame, assets.crest_s1_rgba, assets.crest_s1_mask, assets.sheen_u_s1,
        VID_W // 2, 336 + dy_c, scale, crest_a, sweep_p,
    )

    # 5. HAYO FOOTBALL title reveal
    title_p = ease_out_cubic(ramp(lt, 0.72, 1.42))
    blit_sprite(frame, assets.s1_title, (VID_W - assets.s1_title.w) // 2, int(round(535 + (1.0 - title_p) * 24)), title_p)

    # 6. Gold diamond divider expanding horizontally from center
    div_p = ease_out_cubic(ramp(lt, 0.95, 1.55))
    if div_p > 0.02:
        sp = assets.s1_divider
        half_vis = max(6, int(round(sp.w * 0.5 * div_p)))
        cx_sp = sp.w // 2
        sl_rgb = sp.rgb[:, cx_sp - half_vis : cx_sp + half_vis]
        sl_a = sp.alpha[:, cx_sp - half_vis : cx_sp + half_vis]
        sl_rgba = np.concatenate([sl_rgb, sl_a], axis=2)
        blit_rgba_array(frame, sl_rgba, VID_W // 2 - half_vis, 668, div_p)

    # 7. CUSTOM HYBRID SKILL ENGINE · ARM64 RUST
    sub_p = ease_out_cubic(ramp(lt, 1.08, 1.72))
    blit_sprite(frame, assets.s1_sub, (VID_W - assets.s1_sub.w) // 2, int(round(716 + (1.0 - sub_p) * 18)), sub_p)

    # 8. Subtle footer: HAYO 26 · @Hayoyoyoj (strictly inside safe margin y <= 980)
    ft_p = ease_out_cubic(ramp(lt, 1.25, 1.85))
    blit_sprite(frame, assets.s1_footer, (VID_W - assets.s1_footer.w) // 2, 928, ft_p)

    # Initial 0.25s cold fade-in from deep obsidian
    g_in = ease_out_cubic(ramp(lt, 0.0, 0.25))
    if g_in < 0.998:
        frame = (frame.astype(np.float32) * g_in).astype(np.uint8)

    return frame


def render_scene_skill(assets: ShowcaseAssets, skill_idx: int, t_global: float, lt: float) -> np.ndarray:
    """Scenes 2..6: Broadcast two-column layout with staggered chips + live animated tactical simulation."""
    sa = assets.skill_assets[skill_idx]
    spec: SkillSpec = sa["spec"]
    frame = sa["bg"].copy()

    # Ambient gold/accent dust motes drifting softly in background
    assets.draw_dust_motes(frame, t_global, 0.72, lerp_color(GOLD_LIGHT, spec.accent_primary, 0.25))

    # --- LEFT COLUMN (x = 96..920) ---
    # 1. Eyebrow pill (y = 186)
    p_eye = ease_out_cubic(ramp(lt, 0.06, 0.44))
    blit_sprite(frame, sa["eyebrow"], int(round(96 - (1.0 - p_eye) * 28)), 186, p_eye)

    # 2. Big bold skill title (y = 242)
    p_tit = ease_out_cubic(ramp(lt, 0.14, 0.56))
    blit_sprite(frame, sa["title"], int(round(94 - (1.0 - p_tit) * 34)), 242, p_tit)

    # 3. Animated glowing accent underline bar (y = 342)
    p_bar = ease_out_cubic(ramp(lt, 0.26, 0.68))
    if p_bar > 0.02:
        bar_w = int(round(108 * p_bar))
        cv2.rectangle(frame, (96, 344), (96 + bar_w, 348), spec.accent_primary, -1)
        if bar_w > 14:
            cv2.rectangle(frame, (96 + bar_w + 10, 345), (96 + bar_w + 48, 347), GOLD_MAIN, -1)

    # 4. Tagline (y = 362)
    p_tag = ease_out_cubic(ramp(lt, 0.24, 0.66))
    blit_sprite(frame, sa["tagline"], int(round(96 - (1.0 - p_tag) * 24)), 362, p_tag)

    # 5. 2-Column Skill Chips Grid (vertical centering for 6 vs 7/8 chips so layout stays balanced!)
    chips: List[Sprite] = sa["chips"]
    n_chips = len(chips)
    if n_chips <= 6:
        y_start = 440
        row_step = 82
        telem_y = 746
    else:
        y_start = 424
        row_step = 74
        telem_y = 758

    for i, ch_sp in enumerate(chips):
        col = i % 2
        row = i // 2
        t0 = 0.34 + i * 0.065
        p_c = ease_out_cubic(ramp(lt, t0, t0 + 0.36))
        cx = 96 + col * 422
        cy = y_start + row * row_step
        blit_sprite(frame, ch_sp, int(round(cx - (1.0 - p_c) * 26)), cy, p_c)

    # 6. Telemetry Pill (y = telem_y)
    p_tel = ease_out_cubic(ramp(lt, 0.78, 1.22))
    blit_sprite(frame, sa["telemetry"], int(round(96 - (1.0 - p_tel) * 22)), int(round(telem_y + (1.0 - p_tel) * 10)), p_tel)

    # 7. Crisp 2x SSAA live engine armed status bar below telemetry
    p_stat = ease_out_cubic(ramp(lt, 0.96, 1.38))
    if p_stat > 0.05:
        sy_bar = telem_y + 92
        pulse = 0.65 + 0.35 * math.sin(lt * 6.5)
        dot_c = lerp_color(BG_CANVAS, spec.accent_primary, pulse * p_stat)
        cv2.circle(frame, (104, sy_bar), 5, dot_c, -1, cv2.LINE_AA)
        blit_sprite(frame, sa["status"], 120, sy_bar - 14, p_stat)
        cv2.line(frame, (96, sy_bar + 18), (920, sy_bar + 18), (26, 34, 49), 1)
        scan_x = 96 + int(((lt * 290.0) % 720.0))
        cv2.line(frame, (scan_x, sy_bar + 18), (min(920, scan_x + 110), sy_bar + 18), lerp_color(BG_CANVAS, spec.accent_primary, p_stat), 2)

    # --- RIGHT COLUMN: ANIMATED TACTICAL SIMULATION VIEWPORT (964, 184, 860x732) ---
    p_vp = ease_out_cubic(ramp(lt, 0.12, 0.56))
    vp_rgb = SIM_RENDERERS[skill_idx](sa["vp_bg"], lt, assets.hud_sprites)
    if p_vp >= 0.996:
        frame[VP_Y : VP_Y + VP_H, VP_X : VP_X + VP_W] = vp_rgb
    elif p_vp > 0.01:
        dx_vp = int(round((1.0 - p_vp) * 32.0))
        x_dst = VP_X + dx_vp
        vis_w = min(VP_W, VID_W - x_dst)
        if vis_w > 0:
            roi = frame[VP_Y : VP_Y + VP_H, x_dst : x_dst + vis_w]
            frame[VP_Y : VP_Y + VP_H, x_dst : x_dst + vis_w] = cv2.addWeighted(roi, 1.0 - p_vp, vp_rgb[:, :vis_w], p_vp, 0.0)

    # Live bottom-center continuous 28s playback progress bar
    prog_w = int(round(680.0 * clamp01(t_global / DURATION_SEC)))
    if prog_w > 2:
        cv2.rectangle(frame, (620, 972), (620 + prog_w, 976), GOLD_MAIN, -1)
        cv2.circle(frame, (620 + prog_w, 974), 4, GOLD_BRIGHT, -1, cv2.LINE_AA)

    return frame


def render_scene_outro(assets: ShowcaseAssets, t_global: float, lt: float) -> np.ndarray:
    """Scene 7 (25.4s - 28.0s): 5-badge horizontal lockup, glowing HF crest, HAYO 26, t.me/Hayoyoyoj, fade."""
    frame = assets.s7_bg.copy()

    # Warm gold studio backlight halo behind HF crest
    halo_str = ease_out_cubic(ramp(lt, 0.05, 0.65)) * 0.34
    add_glow_stamp(frame, assets.crest_halo_stamp, VID_W * 0.5, 250.0, GOLD_MAIN, halo_str)
    assets.draw_dust_motes(frame, t_global, 0.85, GOLD_LIGHT)

    # 1. Glowing machined HF shield crest (y center = 236) + diagonal metallic glint
    p_c = ease_out_quint(ramp(lt, 0.06, 0.62))
    scale = 0.86 + 0.14 * p_c
    sweep = ramp(lt, 0.55, 1.35)
    assets.apply_crest_with_sheen(
        frame, assets.crest_s7_rgba, assets.crest_s7_mask, assets.sheen_u_s7,
        VID_W // 2, 232, scale, ease_out_cubic(ramp(lt, 0.05, 0.45)), sweep,
    )

    # 2. HAYO FOOTBALL wordmark (y = 380)
    p_t = ease_out_cubic(ramp(lt, 0.18, 0.64))
    blit_sprite(frame, assets.s7_title, (VID_W - assets.s7_title.w) // 2, int(round(378 + (1.0 - p_t) * 18)), p_t)

    # 3. Gold diamond divider (y = 492)
    p_d = ease_out_cubic(ramp(lt, 0.28, 0.72))
    blit_sprite(frame, assets.s7_divider, (VID_W - assets.s7_divider.w) // 2, 492, p_d)

    # 4. HAYO 26 · RUST ARM64 EDITION (y = 532)
    p_s = ease_out_cubic(ramp(lt, 0.34, 0.78))
    blit_sprite(frame, assets.s7_sub, (VID_W - assets.s7_sub.w) // 2, int(round(532 + (1.0 - p_s) * 14)), p_s)

    # 5. Clean 5-Badge Horizontal Lockup (x = 96..1824, y = 620..718, 5 x 328px + 4 x 22px = 1728px!)
    for idx, b_sp in enumerate(assets.s7_badges):
        t0 = 0.38 + idx * 0.065
        p_b = ease_out_cubic(ramp(lt, t0, t0 + 0.34))
        bx = 96 + idx * (328 + 22)
        by = int(round(622 + (1.0 - p_b) * 20))
        blit_sprite(frame, b_sp, bx, by, p_b)

    # 6. Prominent t.me/Hayoyoyoj pill (y = 786..860)
    p_cta = ease_out_cubic(ramp(lt, 0.65, 1.05))
    cta_x = (VID_W - assets.s7_cta.w) // 2
    cta_y = int(round(786 + (1.0 - p_cta) * 16))
    blit_sprite(frame, assets.s7_cta, cta_x, cta_y, p_cta)

    # Subtle diagonal specular highlight sliding across CTA pill around lt=1.0..1.55s
    cta_sw = ramp(lt, 0.95, 1.55)
    if 0.0 < cta_sw < 1.0 and p_cta > 0.9:
        sx = int(round(cta_x + cta_sw * assets.s7_cta.w))
        add_glow_stamp(frame, assets.mote_stamp, float(sx), float(cta_y + 37), GOLD_BRIGHT, 0.55)

    # Smooth cinematic fade-out to deep obsidian (lt = 1.85..2.56s -> t = 27.25..27.96s)
    # Note: at t=27.6s (lt=2.20s), fade_vis is ~0.50 -> gorgeous recognizable studio fade-out!
    fade_out = 1.0 - ease_in_out_cubic(ramp(lt, 1.82, 2.56))
    if fade_out < 0.998:
        bg_end = np.array(BG_DEEP, dtype=np.float32)
        frame = np.clip(bg_end + (frame.astype(np.float32) - bg_end) * fade_out, 0, 255).astype(np.uint8)

    return frame


def render_single_scene(assets: ShowcaseAssets, scene_idx: int, t_global: float) -> np.ndarray:
    t_start = SCENE_BOUNDS[scene_idx][0]
    lt = max(0.0, t_global - t_start)
    if scene_idx == 0:
        return render_scene_cold_open(assets, t_global, lt)
    elif 1 <= scene_idx <= 5:
        return render_scene_skill(assets, scene_idx, t_global, lt)
    else:
        return render_scene_outro(assets, t_global, lt)


def render_frame_at_time(assets: ShowcaseAssets, t_global: float) -> np.ndarray:
    """Render exact 1920x1080 RGB24 frame at timestamp t_global with sleek gold-slash transitions."""
    # Determine primary scene
    scene_idx = len(SCENE_BOUNDS) - 1
    for idx, (s0, s1) in enumerate(SCENE_BOUNDS):
        if s0 <= t_global < s1:
            scene_idx = idx
            break

    # Check if inside a brief directional gold-light cross-transition right after a cut
    if scene_idx > 0:
        cut_t = SCENE_BOUNDS[scene_idx][0]
        dt = t_global - cut_t
        if 0.0 <= dt < TRANSITION_DUR:
            p = ease_in_out_cubic(dt / TRANSITION_DUR)
            f_prev = render_single_scene(assets, scene_idx - 1, cut_t - 0.001)
            f_next = render_single_scene(assets, scene_idx, t_global)
            blended = cv2.addWeighted(f_prev, 1.0 - p, f_next, p, 0.0)

            # Diagonal champagne-gold light slash sweeping swiftly across the cut
            slash_x = int(round(-240 + p * (VID_W + 480)))
            slash_col = GOLD_BRIGHT if scene_idx in (1, 6) else lerp_color(GOLD_BRIGHT, SKILLS[min(scene_idx - 1, 4)].accent_primary, 0.35)
            slash_buf = np.zeros((VID_H // 4, VID_W // 4, 3), dtype=np.uint8)
            cv2.line(
                slash_buf,
                (int(slash_x * 0.25) + 45, 0),
                (int(slash_x * 0.25) - 45, VID_H // 4),
                slash_col,
                6,
                cv2.LINE_AA,
            )
            slash_buf = cv2.GaussianBlur(slash_buf, (0, 0), sigmaX=7.0, sigmaY=7.0)
            slash_full = cv2.resize(slash_buf, (VID_W, VID_H), interpolation=cv2.INTER_LINEAR)
            beam_amp = math.sin(p * math.pi) * 0.55
            return cv2.addWeighted(blended, 1.0, slash_full, beam_amp, 0.0)

    return render_single_scene(assets, scene_idx, t_global)


# ---------------------------------------------------------------------------
# Bespoke 48kHz Stereo Studio Broadcast Soundtrack Synthesizer (NumPy)
# ---------------------------------------------------------------------------
def synthesize_broadcast_audio(out_wav_path: Path) -> Dict:
    """Synthesize a punchy 28.0s 48kHz stereo electronic-sports broadcast soundtrack."""
    t0 = time.perf_counter()
    print("[AUDIO] Synthesizing 28.0s 48kHz stereo broadcast soundtrack...")

    n_samples = int(round(AUDIO_SR * DURATION_SEC))
    t = np.arange(n_samples, dtype=np.float64) / AUDIO_SR
    left = np.zeros(n_samples, dtype=np.float64)
    right = np.zeros(n_samples, dtype=np.float64)

    # Helper to mix stereo envelopes safely within bounds
    def add_seg(start_s: float, sig_l: np.ndarray, sig_r: Optional[np.ndarray] = None) -> None:
        i0 = int(round(start_s * AUDIO_SR))
        if i0 >= n_samples:
            return
        i1 = min(n_samples, i0 + len(sig_l))
        if i1 <= 0:
            return
        src0 = max(0, -i0)
        dst0 = max(0, i0)
        cnt = i1 - dst0
        left[dst0:i1] += sig_l[src0 : src0 + cnt]
        right[dst0:i1] += (sig_l if sig_r is None else sig_r)[src0 : src0 + cnt]

    # 1. Chord Progression Map (D Minor Pentatonic / Modern Stadium Epic)
    # 4-bar cycle @ 120 BPM (each bar = 2.0s -> D minor -> Bb major7 -> C sus2 -> A minor7)
    chord_table = [
        (0.0, 3.5, 73.416, [146.83, 220.00, 293.66, 349.23]),     # Dm (Cold Open)
        (3.5, 8.2, 73.416, [146.83, 220.00, 261.63, 349.23]),     # Dm7 (Omega Finisher)
        (8.2, 12.8, 58.270, [116.54, 174.61, 220.00, 293.66]),    # Bbmaj7 (Phantom Dribbler)
        (12.8, 17.4, 65.406, [130.81, 196.00, 261.63, 293.66]),   # Csus2 (Maestro Playmaker)
        (17.4, 22.0, 55.000, [110.00, 164.81, 220.00, 261.63]),   # Am7 (Titan Wall)
        (22.0, 25.4, 65.406, [130.81, 196.00, 220.00, 329.63]),   # C6/Am (Iron Keeper)
        (25.4, 28.0, 73.416, [146.83, 220.00, 293.66, 440.00]),   # Dm9 resolve (Outro)
    ]

    # Build smooth atmospheric stadium pad & deep sub-bass pulse per scene
    for s0, s1, bass_hz, pad_freqs in chord_table:
        dur = s1 - s0 + 0.45
        ns = int(round(dur * AUDIO_SR))
        ts = np.arange(ns, dtype=np.float64) / AUDIO_SR
        # Smooth crossfade envelope
        env = np.clip(ts / 0.35, 0.0, 1.0) * np.clip((dur - ts) / 0.45, 0.0, 1.0)
        # Subtle breathing stadium modulation
        lfo = 0.85 + 0.15 * np.sin(2.0 * np.pi * 0.5 * ts)

        # Warm sub-bass pulse (ducked gently on half-second 120 BPM beat grid during skill scenes!)
        if 3.4 <= s0 < 25.3:
            beat_phase = ((ts + s0) % 0.5) / 0.5
            sidechain = 0.38 + 0.62 * np.clip(beat_phase / 0.35, 0.0, 1.0) ** 1.3
            # 8th-note rhythmic bass throb
            pulse_8 = 0.65 + 0.35 * np.sin(2.0 * np.pi * 2.0 * (ts + s0) - 0.6)
        else:
            sidechain = 1.0
            pulse_8 = 1.0

        sub = (
            0.22 * np.sin(2.0 * np.pi * bass_hz * ts)
            + 0.07 * np.sin(2.0 * np.pi * (bass_hz * 2.0) * ts)
            + 0.025 * np.sin(2.0 * np.pi * (bass_hz * 3.0) * ts)
        ) * env * sidechain * pulse_8
        add_seg(s0, sub, sub)

        # Wide stereo atmospheric pad
        pad_l = np.zeros(ns, dtype=np.float64)
        pad_r = np.zeros(ns, dtype=np.float64)
        for fi, fz in enumerate(pad_freqs):
            w_amp = 0.048 / (1.0 + fi * 0.16)
            pad_l += w_amp * (np.sin(2.0 * np.pi * fz * ts + fi * 0.7) + 0.22 * np.sin(2.0 * np.pi * (fz * 2.002) * ts))
            pad_r += w_amp * (np.sin(2.0 * np.pi * (fz * 1.0025) * ts + fi * 1.3) + 0.22 * np.sin(2.0 * np.pi * (fz * 1.997) * ts))
        add_seg(s0, pad_l * env * lfo * sidechain, pad_r * env * lfo * sidechain)

    # 2. Driving Sports-Broadcast Percussion & Minor-Pentatonic Pluck Arp (3.5s .. 25.4s)
    rng = np.random.default_rng(42026)
    pent_notes = [293.66, 349.23, 392.00, 440.00, 523.25, 587.33, 698.46, 523.25]  # D4 F4 G4 A4 C5 D5 F5 C5
    step_dt = 0.25  # 8th note @ 120 BPM
    step_idx = 0
    cur_t = 3.50
    while cur_t < 25.35:
        # Tight synthesized stadium kick on every 0.50s beat
        if step_idx % 2 == 0:
            kd = 0.24
            kn = int(kd * AUDIO_SR)
            tk = np.arange(kn, dtype=np.float64) / AUDIO_SR
            kf = 135.0 * np.exp(-tk * 26.0) + 46.0
            kp = np.cumsum(2.0 * np.pi * kf / AUDIO_SR)
            k_env = np.clip(tk / 0.003, 0.0, 1.0) * np.exp(-tk / 0.095)
            kick = (0.28 * np.sin(kp) + 0.06 * np.sin(2.0 * np.pi * 1600.0 * tk) * np.exp(-tk / 0.008)) * k_env
            add_seg(cur_t, kick, kick)

        # Crisp off-beat metallic broadcast hi-hat / tick
        hd = 0.065
        hn = int(hd * AUDIO_SR)
        th = np.arange(hn, dtype=np.float64) / AUDIO_SR
        noise = rng.standard_normal(hn)
        # Simple 2nd-order difference highpass for silky air hat
        hp = np.diff(noise, n=2, prepend=[0.0, 0.0]) * 0.25
        h_amp = 0.032 if (step_idx % 2 == 1) else 0.015
        hat = hp * h_amp * np.exp(-th / (0.022 if step_idx % 2 == 1 else 0.012))
        pan = 0.62 if (step_idx % 2 == 1) else 0.38
        add_seg(cur_t, hat * pan, hat * (1.0 - pan))

        # Subtle muted pentatonic synth pulse arp (melodic forward energy)
        if step_idx % 2 == 0 or (step_idx % 4 == 3):
            note_hz = pent_notes[step_idx % len(pent_notes)]
            ad = 0.30
            an = int(ad * AUDIO_SR)
            ta = np.arange(an, dtype=np.float64) / AUDIO_SR
            a_env = np.clip(ta / 0.008, 0.0, 1.0) * np.exp(-ta / 0.11)
            pluck = (
                0.044 * np.sin(2.0 * np.pi * note_hz * ta)
                + 0.020 * np.sin(2.0 * np.pi * note_hz * 2.0 * ta) * np.exp(-ta / 0.05)
            ) * a_env
            p_l = 0.65 if (step_idx % 4 < 2) else 0.35
            add_seg(cur_t, pluck * p_l, pluck * (1.0 - p_l))

        cur_t += step_dt
        step_idx += 1

    # 3. Synced Scene Transition Sub-Drops + Crystalline Metallic Whooshes at EVERY boundary!
    for cut_idx, ct in enumerate([0.0, 3.5, 8.2, 12.8, 17.4, 22.0, 25.4]):
        # Rising pre-transition crystalline whoosh leading INTO the cut (for cuts > 0)
        if ct > 0.3:
            wd = 0.32
            wn = int(wd * AUDIO_SR)
            tw = np.arange(wn, dtype=np.float64) / AUDIO_SR
            w_noise = rng.standard_normal(wn)
            # Swept resonant shimmer + air noise
            w_env = (tw / wd) ** 2.1 * np.clip((wd - tw) / 0.03, 0.0, 1.0)
            w_freq = 320.0 + 1800.0 * (tw / wd) ** 2
            w_phase = np.cumsum(2.0 * np.pi * w_freq / AUDIO_SR)
            whoosh_l = (0.045 * np.diff(w_noise, prepend=0.0) + 0.055 * np.sin(w_phase)) * w_env
            whoosh_r = (0.045 * np.diff(rng.standard_normal(wn), prepend=0.0) + 0.055 * np.sin(w_phase + 0.9)) * w_env
            add_seg(ct - wd + 0.04, whoosh_l, whoosh_r)

        # Exact-frame deep sub-drop impact (115 Hz -> 38 Hz)
        dd = 0.72
        dn = int(dd * AUDIO_SR)
        td = np.arange(dn, dtype=np.float64) / AUDIO_SR
        df = 112.0 * np.exp(-td * 7.5) + 38.0
        dp = np.cumsum(2.0 * np.pi * df / AUDIO_SR)
        d_env = np.clip(td / 0.008, 0.0, 1.0) * np.exp(-td / 0.28)
        drop_sig = 0.30 * np.sin(dp) * d_env
        add_seg(ct, drop_sig, drop_sig)

        # Crystalline metallic champagne chime accent right ON cut
        cd = 0.95
        cn = int(cd * AUDIO_SR)
        tc_s = np.arange(cn, dtype=np.float64) / AUDIO_SR
        c_env = np.clip(tc_s / 0.012, 0.0, 1.0) * np.exp(-tc_s / 0.36)
        root_ch = 880.0 if cut_idx in (0, 6) else [880.0, 1046.5, 1174.66, 987.77, 1318.5][(cut_idx - 1) % 5]
        ch_l = (0.062 * np.sin(2.0 * np.pi * root_ch * tc_s) + 0.036 * np.sin(2.0 * np.pi * root_ch * 1.5 * tc_s + 0.3)) * c_env
        ch_r = (0.062 * np.sin(2.0 * np.pi * (root_ch * 1.003) * tc_s + 0.6) + 0.036 * np.sin(2.0 * np.pi * root_ch * 1.497 * tc_s + 0.9)) * c_env
        add_seg(ct, ch_l, ch_r)

    # 4. Action-Synced Climax Impacts inside each scene!
    # Cold Open crest sheen chime at 1.25s
    climax_hits = [
        (1.25, 1174.66, 0.22, "chime"),   # Scene 1 HF sheen
        (4.20, 95.0, 0.32, "thump"),      # Scene 2 Blitz Curler kick
        (5.55, 88.0, 0.38, "impact"),     # Scene 2 Top-Corner Net Impact!
        (7.15, 105.0, 0.30, "thump"),     # Scene 2 Low Screamer strike
        (9.32, 980.0, 0.25, "zip"),       # Scene 3 Double Touch Burst 1
        (10.05, 1174.0, 0.26, "zip"),     # Scene 3 Double Touch Burst 2
        (10.72, 1318.0, 0.26, "zip"),     # Scene 3 Double Touch Burst 3
        (14.25, 1046.5, 0.22, "chime"),   # Scene 4 Visionary Through-Ball lock
        (14.80, 1174.6, 0.22, "chime"),   # Scene 4 Edged Cross lock
        (14.95, 1318.5, 0.22, "chime"),   # Scene 4 Switch lock
        (18.60, 78.0, 0.38, "impact"),    # Scene 5 Titan Wall Block 1
        (19.40, 74.0, 0.40, "impact"),    # Scene 5 Titan Wall Block 2
        (20.25, 82.0, 0.34, "impact"),    # Scene 5 Titan Wall Block 3
        (23.02, 120.0, 0.34, "deflect"),  # Scene 6 Iron Keeper Save 1
        (23.72, 130.0, 0.36, "deflect"),  # Scene 6 Iron Keeper Save 2
        (26.10, 880.0, 0.26, "chime"),    # Scene 7 Outro crest shimmer
    ]

    for ht, freq, amp, kind in climax_hits:
        dur = 0.55
        hn = int(dur * AUDIO_SR)
        th = np.arange(hn, dtype=np.float64) / AUDIO_SR
        if kind in ("thump", "impact"):
            f_sw = (freq * 1.8) * np.exp(-th * 16.0) + 42.0
            ph = np.cumsum(2.0 * np.pi * f_sw / AUDIO_SR)
            sig = amp * np.sin(ph) * np.clip(th / 0.004, 0.0, 1.0) * np.exp(-th / 0.16)
            if kind == "impact":
                # Metallic harmonic slam burst
                sig += (amp * 0.18) * np.sin(2.0 * np.pi * 660.0 * th) * np.exp(-th / 0.09)
                sig += (amp * 0.12) * np.diff(rng.standard_normal(hn), prepend=0.0) * np.exp(-th / 0.05)
            add_seg(ht, sig, sig)
        elif kind == "zip":
            f_sw = freq * (0.45 + 1.3 * np.exp(-th * 12.0))
            ph = np.cumsum(2.0 * np.pi * f_sw / AUDIO_SR)
            sig_l = amp * 0.35 * np.sin(ph) * np.clip(th / 0.006, 0.0, 1.0) * np.exp(-th / 0.11)
            sig_r = amp * 0.35 * np.sin(ph * 1.01 + 0.7) * np.clip(th / 0.006, 0.0, 1.0) * np.exp(-th / 0.11)
            add_seg(ht, sig_l, sig_r)
        elif kind == "deflect":
            f_sw = freq * 2.2 * np.exp(-th * 18.0) + 55.0
            ph = np.cumsum(2.0 * np.pi * f_sw / AUDIO_SR)
            punch = amp * 0.75 * np.sin(ph) * np.clip(th / 0.003, 0.0, 1.0) * np.exp(-th / 0.12)
            spark = amp * 0.22 * (np.sin(2.0 * np.pi * 1567.98 * th) + 0.6 * np.sin(2.0 * np.pi * 2349.32 * th)) * np.exp(-th / 0.14)
            add_seg(ht, punch + spark, punch + spark * 0.9)
        else:  # chime
            env = np.clip(th / 0.015, 0.0, 1.0) * np.exp(-th / 0.32)
            sl = amp * 0.32 * (np.sin(2.0 * np.pi * freq * th) + 0.45 * np.sin(2.0 * np.pi * freq * 1.5 * th)) * env
            sr = amp * 0.32 * (np.sin(2.0 * np.pi * (freq * 1.003) * th + 0.5) + 0.45 * np.sin(2.0 * np.pi * freq * 1.498 * th + 1.0)) * env
            add_seg(ht, sl, sr)

    # 5. Master Fade-In (0.00..0.06s), Smooth Fade-Out (27.20..28.00s), Warm Soft-Limiting to -1.5 dBFS!
    fade_in = 0.5 * (1.0 - np.cos(np.pi * np.clip(t / 0.06, 0.0, 1.0)))
    fade_out = np.where(
        t < 27.20,
        1.0,
        np.where(t < 27.96, 0.5 * (1.0 + np.cos(np.pi * (t - 27.20) / 0.76)), 0.0),
    )
    master = fade_in * fade_out
    left *= master
    right *= master

    # Gentle soft-clipper (tanh saturation knee) so transients stay musical and never digitally clip
    left = np.tanh(left * 1.35)
    right = np.tanh(right * 1.35)

    # Normalize peak cleanly to -1.5 dBFS (10^(-1.5/20) = 0.8414)
    peak = max(float(np.max(np.abs(left))), float(np.max(np.abs(right))), 1e-6)
    target_peak = 10.0 ** (-1.5 / 20.0)
    gain = target_peak / peak
    left *= gain
    right *= gain

    rms_l = math.sqrt(float(np.mean(left ** 2)))
    rms_r = math.sqrt(float(np.mean(right ** 2)))
    rms_db = 20.0 * math.log10(max((rms_l + rms_r) * 0.5, 1e-9))

    pcm_l = np.clip(np.round(left * 32767.0), -32768, 32767).astype("<i2")
    pcm_r = np.clip(np.round(right * 32767.0), -32768, 32767).astype("<i2")

    out_wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_wav_path), "wb") as wf:
        wf.setnchannels(AUDIO_CHANNELS)
        wf.setsampwidth(2)
        wf.setframerate(AUDIO_SR)
        wf.writeframes(np.column_stack([pcm_l, pcm_r]).tobytes())

    print(
        f"[AUDIO] Synthesized {out_wav_path.name} ({out_wav_path.stat().st_size:,} B, "
        f"peak=-1.5 dBFS, RMS={rms_db:.1f} dBFS) in {time.perf_counter() - t0:.2f}s"
    )
    return {"samples": n_samples, "rms_db": rms_db, "peak_db": -1.5}


# ---------------------------------------------------------------------------
# Contact Sheet Builder (From Decoded MP4 Frames or Preview Mode)
# ---------------------------------------------------------------------------
def compose_contact_sheet(
    frames_with_meta: Sequence[Tuple[Image.Image, float, str]],
    out_path: Path,
    header_subtitle: str,
) -> None:
    """Build a crisp 4x2 high-res broadcast contact sheet (8 frames) for visual verification."""
    tile_w, tile_h = 640, 360
    cols, rows = 4, 2
    pad = 24
    hdr_h = 92
    cap_h = 34

    sheet_w = pad + cols * (tile_w + pad)
    sheet_h = hdr_h + rows * (tile_h + cap_h + pad) + pad
    sheet = Image.new("RGB", (sheet_w, sheet_h), BG_CANVAS)
    d = ImageDraw.Draw(sheet)

    f_hdr = load_font(28, "Bold")
    f_sub = load_mono_font(15, "Medium")
    f_cap = load_font(16, "SemiBold")

    d.text((pad, 18), "HAYO FOOTBALL — CUSTOM SKILLS SHOWCASE (8-FRAME DECODED CONTACT SHEET)", font=f_hdr, fill=GOLD_LIGHT)
    d.text((pad, 56), header_subtitle, font=f_sub, fill=INK_SECONDARY)

    for idx, (img, ts, label) in enumerate(frames_with_meta):
        c = idx % cols
        r = idx // cols
        x0 = pad + c * (tile_w + pad)
        y0 = hdr_h + r * (tile_h + cap_h + pad)
        thumb = img.resize((tile_w, tile_h), Image.Resampling.LANCZOS)
        sheet.paste(thumb, (x0, y0))
        d.rectangle([x0 - 1, y0 - 1, x0 + tile_w, y0 + tile_h], outline=BORDER_HAIRLINE, width=1)
        d.text((x0 + 2, y0 + tile_h + 7), f"{ts:04.1f}s  ·  {label}", font=f_cap, fill=INK_SOFT)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG", optimize=True)
    print(f"[SHEET] Wrote contact sheet -> {out_path} ({out_path.stat().st_size:,} B)")


def extract_decoded_contact_sheet(mp4_path: Path, out_path: Path, header_subtitle: str) -> None:
    """Decode the exact 8 timestamps directly from the final encoded MP4 via FFmpeg rawvideo pipe."""
    decoded: List[Tuple[Image.Image, float, str]] = []
    for ts, label in CONTACT_TIMESTAMPS:
        cmd = [
            str(FFMPEG_EXE),
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{ts:.3f}",
            "-i",
            str(mp4_path),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
        expected = VID_W * VID_H * 3
        if len(res.stdout) != expected:
            raise RuntimeError(f"Decoded frame at {ts}s had {len(res.stdout)} bytes, expected {expected}")
        img = Image.frombytes("RGB", (VID_W, VID_H), res.stdout)
        decoded.append((img, ts, label))
    compose_contact_sheet(decoded, out_path, header_subtitle)


# ---------------------------------------------------------------------------
# Full Verification Suite (ffprobe + error-decode + volumedetect)
# ---------------------------------------------------------------------------
def verify_mp4(mp4_path: Path) -> Dict:
    print("[VERIFY] Running ffprobe, full-stream error check, and audio volumedetect...")

    # 1. ffprobe JSON inspection
    probe_cmd = [
        str(FFPROBE_EXE),
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(mp4_path),
    ]
    probe_res = subprocess.run(probe_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
    info = json.loads(probe_res.stdout)

    v_stream = next(s for s in info["streams"] if s["codec_type"] == "video")
    a_stream = next(s for s in info["streams"] if s["codec_type"] == "audio")
    fmt = info["format"]

    # 2. Full decode error check (ffmpeg -v error -i ... -f null -)
    err_cmd = [
        str(FFMPEG_EXE),
        "-hide_banner",
        "-v",
        "error",
        "-i",
        str(mp4_path),
        "-f",
        "null",
        "-",
    ]
    err_res = subprocess.run(err_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if err_res.returncode != 0 or err_res.stderr.strip():
        raise RuntimeError(f"FFmpeg decode error check failed (rc={err_res.returncode}): {err_res.stderr}")

    # 3. Audio volumedetect
    vol_cmd = [
        str(FFMPEG_EXE),
        "-hide_banner",
        "-i",
        str(mp4_path),
        "-af",
        "volumedetect",
        "-vn",
        "-f",
        "null",
        "-",
    ]
    vol_res = subprocess.run(vol_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True)
    mean_vol = max_vol = "unknown"
    for line in vol_res.stderr.splitlines():
        if "mean_volume:" in line:
            mean_vol = line.split("mean_volume:")[-1].strip()
        elif "max_volume:" in line:
            max_vol = line.split("max_volume:")[-1].strip()

    summary = {
        "file_bytes": mp4_path.stat().st_size,
        "duration": float(fmt["duration"]),
        "video_codec": v_stream["codec_name"],
        "video_profile": v_stream.get("profile"),
        "width": int(v_stream["width"]),
        "height": int(v_stream["height"]),
        "pix_fmt": v_stream["pix_fmt"],
        "r_frame_rate": v_stream["r_frame_rate"],
        "audio_codec": a_stream["codec_name"],
        "audio_sample_rate": int(a_stream["sample_rate"]),
        "audio_channels": int(a_stream["channels"]),
        "decode_rc": err_res.returncode,
        "decode_errors": len(err_res.stderr.strip()),
        "audio_mean_volume": mean_vol,
        "audio_max_volume": max_vol,
    }
    print(f"[VERIFY] PASS: {json.dumps(summary, indent=2)}")
    return summary


# ---------------------------------------------------------------------------
# Main Render Pipeline (Piped Directly into FFmpeg libx264 + AAC)
# ---------------------------------------------------------------------------
def run_full_render(fps: int = DEFAULT_FPS, auto_fps: bool = True) -> None:
    if (not FFMPEG_EXE.exists() and not shutil.which(str(FFMPEG_EXE))) or (
        not FFPROBE_EXE.exists() and not shutil.which(str(FFPROBE_EXE))
    ):
        raise FileNotFoundError(f"Expected FFmpeg/FFprobe executable (set HAYO_FFMPEG / HAYO_FFPROBE or add to PATH): {FFMPEG_EXE}")

    assets = ShowcaseAssets()

    # Quick 7-scene benchmark (1 frame per scene) to guarantee render finishes well within time budget
    bench_t0 = time.perf_counter()
    for ts, _ in CONTACT_TIMESTAMPS[:7]:
        _ = render_frame_at_time(assets, ts)
    avg_ms = (time.perf_counter() - bench_t0) * 1000.0 / 7.0
    est_60_s = (avg_ms * (DURATION_SEC * 60)) / 1000.0
    print(f"[BENCH] Avg frame render: {avg_ms:.1f} ms/frame -> Est. 60fps (1,680 frames): {est_60_s:.1f}s")
    if auto_fps and fps == 60 and est_60_s > 170.0:
        print(f"[BENCH] 60fps estimate ({est_60_s:.1f}s) exceeds 170s budget; switching cleanly to smooth 30fps!")
        fps = 30

    total_frames = int(round(DURATION_SEC * fps))
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    wav_path = TMP_DIR / "hayo_skills_ost.wav"

    try:
        synthesize_broadcast_audio(wav_path)

        OUT_MP4.parent.mkdir(parents=True, exist_ok=True)
        ffmpeg_cmd = [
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
            str(fps),
            "-i",
            "pipe:0",
            "-i",
            str(wav_path),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-preset",
            "medium",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-profile:v",
            "high",
            "-level",
            "4.2",
            "-color_primaries",
            "bt709",
            "-color_trc",
            "bt709",
            "-colorspace",
            "bt709",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-ac",
            "2",
            "-movflags",
            "+faststart",
            "-shortest",
            str(OUT_MP4),
        ]

        print(f"[ENCODE] Streaming {total_frames} frames ({VID_W}x{VID_H} @ {fps}fps) directly to FFmpeg libx264...")
        proc = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        assert proc.stdin is not None

        t_start = time.perf_counter()
        for fidx in range(total_frames):
            t_g = fidx / float(fps)
            frame = render_frame_at_time(assets, t_g)
            proc.stdin.write(frame.tobytes())
            if (fidx + 1) % max(fps * 4, 60) == 0 or fidx == total_frames - 1:
                el = time.perf_counter() - t_start
                cur_fps = (fidx + 1) / max(el, 1e-4)
                eta = (total_frames - (fidx + 1)) / max(cur_fps, 1e-4)
                print(f"  Frame {fidx + 1:4d}/{total_frames}  ({100.0 * (fidx + 1) / total_frames:5.1f}%)  {cur_fps:5.1f} fps  ETA {eta:4.1f}s")

        proc.stdin.close()
        stderr_out = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
        rc = proc.wait()
        if rc != 0:
            raise RuntimeError(f"FFmpeg encode failed (rc={rc}): {stderr_out}")
        if stderr_out.strip():
            print(f"[ENCODE] FFmpeg warnings:\n{stderr_out.strip()}")
        print(f"[ENCODE] Finished MP4 in {time.perf_counter() - t_start:.1f}s -> {OUT_MP4}")

        # Verification gates
        vinfo = verify_mp4(OUT_MP4)
        subtitle = (
            f"Decoded MP4: {vinfo['width']}x{vinfo['height']} {vinfo['pix_fmt']} · "
            f"{vinfo['video_codec'].upper()} ({vinfo['video_profile']}) @ {vinfo['r_frame_rate']} fps · "
            f"{vinfo['duration']:.2f}s · {vinfo['audio_codec'].upper()} {vinfo['audio_sample_rate']}Hz {vinfo['audio_channels']}ch "
            f"(Mean {vinfo['audio_mean_volume']}, Max {vinfo['audio_max_volume']}) · Size {vinfo['file_bytes'] / (1024 * 1024):.2f} MB"
        )
        extract_decoded_contact_sheet(OUT_MP4, CONTACT_SHEET_PATH, subtitle)
    finally:
        # Strict cleanup of $HAYO_TEMP_DIR/_skill_vid_tmp/
        if TMP_DIR.exists():
            shutil.rmtree(TMP_DIR, ignore_errors=True)
            print(f"[CLEANUP] Removed {TMP_DIR} (exists={TMP_DIR.exists()})")


def run_preview_sheet() -> None:
    """Fast 3-second visual preview of the 8 exact contact-sheet timestamps + speed benchmark."""
    assets = ShowcaseAssets()
    t0 = time.perf_counter()
    frames_meta: List[Tuple[Image.Image, float, str]] = []
    for ts, label in CONTACT_TIMESTAMPS:
        arr = render_frame_at_time(assets, ts)
        frames_meta.append((Image.fromarray(arr, mode="RGB"), ts, label))
    dt = time.perf_counter() - t0
    avg_ms = (dt * 1000.0) / len(CONTACT_TIMESTAMPS)
    print(f"[PREVIEW] Rendered 8 frames in {dt:.2f}s ({avg_ms:.1f} ms/frame -> Est. 60fps: {avg_ms * 1.68:.1f}s)")
    compose_contact_sheet(
        frames_meta,
        CONTACT_SHEET_PATH,
        f"PRE-ENCODE LAYOUT PREVIEW ({VID_W}x{VID_H} · {avg_ms:.1f} ms/frame · Est 60fps={avg_ms * 1.68:.1f}s)",
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="HAYO FOOTBALL Custom Skills Broadcast Showcase Video Generator")
    ap.add_argument("--preview-sheet", action="store_true", help="Render only the 8 contact-sheet frames quickly for visual QA")
    ap.add_argument("--fps", type=int, default=DEFAULT_FPS, help="Target FPS (default: 60)")
    ap.add_argument("--force-fps", action="store_true", help="Disable automatic 30fps fallback")
    args = ap.parse_args()

    if args.preview_sheet:
        run_preview_sheet()
    else:
        run_full_render(fps=args.fps, auto_fps=not args.force_fps)


if __name__ == "__main__":
    main()
