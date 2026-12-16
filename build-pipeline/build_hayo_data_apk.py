"""Repeatable Builder: HAYO FOOTBALL DATA Companion APK (com.efootball.revival.resources).

Rebrands orig_resources_V9.apk completely into HAYO DATA (HAYO 26):
  - Keeps package="com.efootball.revival.resources" & provider authority="com.efootball.revival.resources.files"
    so HAYO FOOTBALL (com.efootball.revival.mod73) streams assets seamlessly with zero breakage.
  - Replaces "73efootball离线资源" with "HAYO DATA", bumps versionCode 10 -> 11, versionName "V9" -> "HAYO 26".
  - Crafts full adaptive + legacy mipmap icons from the official HAYO 3D metallic crest with a crisp gold DATA badge.
  - Rebuilds ResourceActivity, BatteryPolicy, and ResourceProvider cleanly in native Java (dark navy + gold UCL Broadcast UI,
    launches & monitors com.efootball.revival.mod73, replaces Chinese/QQ/efootball_73 links with @Hayoyoyoj / t.me/Hayoyoyoj).
  - Streams assets/resource-bootstrap/resources.zip (3.0 GB, ZIP_STORED) and manifest.tsv bit-for-bit identically from source.
  - Aligns (zipalign -f -P 16 4) and signs with the keystore configured via HAYO_KS_PATH for seamless in-place upgrade.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Dict, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from paths_config import (
    ANDROID_SDK_ROOT,
    APKS_DIR,
    ARTIFACTS_DIR,
    DATA_APP_DIR,
    KEYSTORE_PASS,
    KEYSTORE_PATH,
    KEY_ALIAS,
    MODIFIED_ASSETS,
    TEMP_ROOT,
    default_font_candidates,
    find_build_tools_dir,
    find_platform_jar,
    find_sdk_tool,
)

SRC_APK = Path(os.environ.get("HAYO_DATA_SRC_APK", str(APKS_DIR / "orig_resources_V9.apk")))
OUT_APK = Path(os.environ.get("HAYO_DATA_OUT_APK", str(APKS_DIR / "HAYO_FOOTBALL_DATA_v2_EN.apk")))
PROJECT_DIR = DATA_APP_DIR
JAVA_SRC_DIR = PROJECT_DIR / "src" / "org" / "efootballrevival" / "resources"

REBRAND_RES = MODIFIED_ASSETS / "rebrand_res" / "res"
CREST_3D = MODIFIED_ASSETS / "hayo_launcher_assets" / "crest_3d.png"

SDK_ROOT = ANDROID_SDK_ROOT
ANDROID_JAR = find_platform_jar(34)
BUILD_TOOLS = find_build_tools_dir("35.0.0")
AAPT2 = find_sdk_tool("aapt2")
D8_BAT = find_sdk_tool("d8")
ZIPALIGN = find_sdk_tool("zipalign")
APKSIGNER = find_sdk_tool("apksigner")
KEYSTORE = KEYSTORE_PATH

PREVIEW_DIR = ARTIFACTS_DIR / "resources_rebrand"

# Use 4 GiB unsigned ZIP64 threshold so 3.0 GB APKs stay standard 32-bit ZIP for zipalign/apksigner!
zipfile.ZIP64_LIMIT = (1 << 32) - 1


def _load_bold_font(size: int) -> ImageFont.FreeTypeFont:
    for cand in default_font_candidates():
        if cand.is_file():
            return ImageFont.truetype(str(cand), size)
    return ImageFont.load_default()


def _make_data_pill(w: int, h: int) -> Image.Image:
    """Metallic champagne-gold 'DATA' pill badge with crisp deep-navy lettering & subtle drop shadow."""
    pad = 16
    im = Image.new("RGBA", (w + pad * 2, h + pad * 2), (0, 0, 0, 0))

    # Drop shadow
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    sdr = ImageDraw.Draw(sh)
    r = h // 2
    sdr.rounded_rectangle([pad, pad + 3, pad + w, pad + h + 3], radius=r, fill=(2, 6, 16, 185))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=6))
    im.alpha_composite(sh)

    # Gold gradient pill body
    pill = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    yy = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    # Rich champagne gold top (#FCE18E) -> warm metallic gold bottom (#B97E1F)
    r_ch = (252.0 * (1.0 - yy) + 185.0 * yy)
    g_ch = (225.0 * (1.0 - yy) + 126.0 * yy)
    b_ch = (142.0 * (1.0 - yy) + 31.0 * yy)
    grad = np.stack([
        np.broadcast_to(r_ch, (h, w)),
        np.broadcast_to(g_ch, (h, w)),
        np.broadcast_to(b_ch, (h, w)),
        np.full((h, w), 255.0, dtype=np.float32),
    ], axis=2).astype(np.uint8)
    grad_im = Image.fromarray(grad, "RGBA")

    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=r, fill=255)
    pill.paste(grad_im, (0, 0), mask)

    # Crisp thin dark-navy outer rim + subtle bright gold inner specular stroke
    pdr = ImageDraw.Draw(pill)
    pdr.rounded_rectangle([1, 1, w - 2, h - 2], radius=r, outline=(255, 245, 200, 180), width=2)
    pdr.rounded_rectangle([0, 0, w - 1, h - 1], radius=r, outline=(6, 16, 36, 235), width=2)

    # Tracked bold "DATA" typography centered vertically
    font = _load_bold_font(int(round(h * 0.62)))
    letters = "DATA"
    spacing = max(2, int(round(h * 0.08)))
    widths = []
    bboxes = []
    for ch in letters:
        bb = pdr.textbbox((0, 0), ch, font=font)
        bboxes.append(bb)
        widths.append(bb[2] - bb[0])
    total_w = sum(widths) + spacing * (len(letters) - 1)
    max_h = max(bb[3] - bb[1] for bb in bboxes)
    min_top = min(bb[1] for bb in bboxes)

    cx = (w - total_w) / 2.0
    cy = (h - max_h) / 2.0 - min_top
    for ch, bw, bb in zip(letters, widths, bboxes):
        # Subtle light gold emboss below text
        pdr.text((cx - bb[0], cy + 1), ch, font=font, fill=(255, 238, 175, 130))
        pdr.text((cx - bb[0], cy), ch, font=font, fill=(8, 18, 38, 255))
        cx += bw + spacing

    im.alpha_composite(pill, (pad, pad))
    return im


def craft_hayo_data_icons(res_out_dir: Path, preview_out: Path) -> None:
    """Generate adaptive (432px master -> mdpi..xxxhdpi) & legacy/round icons + crest drawable + visual preview."""
    bg_src = Image.open(REBRAND_RES / "mipmap-xxxhdpi" / "ic_launcher_background.png").convert("RGBA")
    fg_src = Image.open(REBRAND_RES / "mipmap-xxxhdpi" / "ic_launcher_foreground.png").convert("RGBA")
    crest_im = Image.open(CREST_3D).convert("RGBA")

    # Master 432x432 adaptive layers (safe inner circle is radius 132px centered at (216, 216), i.e. [84..348])
    bg_master = bg_src.resize((432, 432), Image.Resampling.LANCZOS)
    # Slightly enrich midnight-navy rim glow with subtle warm champagne-gold arc at bottom of background
    bg_arr = np.array(bg_master, dtype=np.float32)
    yy, xx = np.mgrid[0:432, 0:432].astype(np.float32)
    gold_glow = np.exp(-(((xx - 216.0) / 150.0) ** 2 + ((yy - 325.0) / 85.0) ** 2)) * 0.24
    bg_arr[:, :, 0] = np.clip(bg_arr[:, :, 0] + gold_glow * 210.0, 0, 255)
    bg_arr[:, :, 1] = np.clip(bg_arr[:, :, 1] + gold_glow * 155.0, 0, 255)
    bg_arr[:, :, 2] = np.clip(bg_arr[:, :, 2] + gold_glow * 45.0, 0, 255)
    bg_master = Image.fromarray(bg_arr.astype(np.uint8), "RGBA")

    # Foreground layer: official HAYO 3D metallic crest scaled slightly up & centered slightly higher + crisp gold DATA pill!
    fg_master = Image.new("RGBA", (432, 432), (0, 0, 0, 0))
    crest_scaled = fg_src.resize((384, 384), Image.Resampling.LANCZOS)
    fg_master.alpha_composite(crest_scaled, (24, 6))

    pill = _make_data_pill(144, 46)
    fg_master.alpha_composite(pill, ((432 - pill.width) // 2, 266))

    # Full-bleed flat 512x512 composite (cropped nicely to safe zone 316x316 -> 512x512 for crisp legacy icons!)
    comp_432 = bg_master.copy()
    comp_432.alpha_composite(fg_master)
    crop_box = (58, 58, 374, 374)  # 316x316 inner safe frame
    flat_512 = comp_432.crop(crop_box).resize((512, 512), Image.Resampling.LANCZOS)

    # Rounded-square legacy icon with crisp cyan-gold subtle border
    sq_mask = Image.new("L", (512, 512), 0)
    ImageDraw.Draw(sq_mask).rounded_rectangle([12, 12, 500, 500], radius=108, fill=255)
    legacy_sq = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    legacy_sq.paste(flat_512, (0, 0), sq_mask)
    ImageDraw.Draw(legacy_sq).rounded_rectangle([14, 14, 498, 498], radius=106, outline=(228, 188, 92, 220), width=6)

    # Circular round icon
    circ_mask = Image.new("L", (512, 512), 0)
    ImageDraw.Draw(circ_mask).ellipse([12, 12, 500, 500], fill=255)
    legacy_rd = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    legacy_rd.paste(flat_512, (0, 0), circ_mask)
    ImageDraw.Draw(legacy_rd).ellipse([14, 14, 498, 498], outline=(228, 188, 92, 220), width=6)

    # Write all standard Android mipmap densities
    densities = [
        ("mdpi", 48, 108),
        ("hdpi", 72, 162),
        ("xhdpi", 96, 216),
        ("xxhdpi", 144, 324),
        ("xxxhdpi", 192, 432),
    ]
    for dpi, leg_sz, adp_sz in densities:
        mdir = res_out_dir / f"mipmap-{dpi}"
        mdir.mkdir(parents=True, exist_ok=True)
        legacy_sq.resize((leg_sz, leg_sz), Image.Resampling.LANCZOS).save(mdir / "ic_launcher.png", optimize=True)
        legacy_rd.resize((leg_sz, leg_sz), Image.Resampling.LANCZOS).save(mdir / "ic_launcher_round.png", optimize=True)
        bg_master.resize((adp_sz, adp_sz), Image.Resampling.LANCZOS).save(mdir / "ic_launcher_background.png", optimize=True)
        fg_master.resize((adp_sz, adp_sz), Image.Resampling.LANCZOS).save(mdir / "ic_launcher_foreground.png", optimize=True)

    # Adaptive icon XMLs (Android 8+ / API 26+)
    anydpi = res_out_dir / "mipmap-anydpi-v26"
    anydpi.mkdir(parents=True, exist_ok=True)
    adaptive_xml = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
        '    <background android:drawable="@mipmap/ic_launcher_background"/>\n'
        '    <foreground android:drawable="@mipmap/ic_launcher_foreground"/>\n'
        '</adaptive-icon>\n'
    )
    (anydpi / "ic_launcher.xml").write_text(adaptive_xml, encoding="utf-8")
    (anydpi / "ic_launcher_round.xml").write_text(adaptive_xml, encoding="utf-8")

    # In-app 3D Crest drawable for ResourceActivity header (256x256 crisp RGBA)
    dr_dir = res_out_dir / "drawable-nodpi"
    dr_dir.mkdir(parents=True, exist_ok=True)
    crest_im.resize((256, 256), Image.Resampling.LANCZOS).save(dr_dir / "hayo_crest_data.png", optimize=True)

    # Strings resource
    val_dir = res_out_dir / "values"
    val_dir.mkdir(parents=True, exist_ok=True)
    (val_dir / "strings.xml").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<resources>\n'
        '    <string name="app_name">HAYO DATA</string>\n'
        '</resources>\n',
        encoding="utf-8",
    )

    # Render clean 1x4 preview sheet for mandatory visual inspection
    preview_out.parent.mkdir(parents=True, exist_ok=True)
    sheet = Image.new("RGB", (1040, 310), (12, 18, 30))
    dr = ImageDraw.Draw(sheet)
    dr.text((16, 12), "HAYO DATA Companion APK Icons Preview (Square / Circle / Adaptive Full / Launcher Comparison)", fill=(242, 214, 130))

    main_icon = Image.open(REBRAND_RES / "mipmap-xxxhdpi" / "ic_launcher.png").convert("RGBA").resize((220, 220), Image.Resampling.LANCZOS)
    tiles = [
        ("HAYO DATA (Squircle)", legacy_sq.resize((220, 220), Image.Resampling.LANCZOS)),
        ("HAYO DATA (Circle)", legacy_rd.resize((220, 220), Image.Resampling.LANCZOS)),
        ("Adaptive 432 Full", comp_432.resize((220, 220), Image.Resampling.LANCZOS)),
        ("Main App (HAYO FOOTBALL)", main_icon),
    ]
    for i, (lbl, tim) in enumerate(tiles):
        x0 = 20 + i * 255
        sheet.paste(tim, (x0, 56), tim)
        dr.text((x0 + 10, 284), lbl, fill=(225, 235, 248))
    sheet.save(preview_out)
    print(f"[icons] Generated mipmaps + adaptive XMLs + crest drawable -> {res_out_dir}")
    print(f"[icons] Saved visual preview -> {preview_out}")


def write_manifest(manifest_path: Path) -> None:
    manifest_xml = """<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://schemas.android.com/apk/res/android"
    package="com.efootball.revival.resources"
    android:versionCode="12"
    android:versionName="HAYO 26">

    <uses-sdk android:minSdkVersion="24" android:targetSdkVersion="34" />
    <uses-permission android:name="android.permission.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS" />

    <queries>
        <package android:name="com.efootball.revival.mod73" />
        <package android:name="com.efootball.revival.local" />
    </queries>

    <application
        android:allowBackup="false"
        android:icon="@mipmap/ic_launcher"
        android:roundIcon="@mipmap/ic_launcher_round"
        android:label="@string/app_name"
        android:theme="@android:style/Theme.Material.NoActionBar">

        <provider
            android:name="org.efootballrevival.resources.ResourceProvider"
            android:authorities="com.efootball.revival.resources.files"
            android:exported="true" />

        <activity
            android:name="org.efootballrevival.resources.ResourceActivity"
            android:exported="true">
            <intent-filter>
                <action android:name="android.intent.action.MAIN" />
                <category android:name="android.intent.category.LAUNCHER" />
            </intent-filter>
        </activity>
    </application>
</manifest>
"""
    manifest_path.write_text(manifest_xml, encoding="utf-8")


def _run(cmd: list[str], label: str, env: dict | None = None) -> subprocess.CompletedProcess:
    res = subprocess.run(cmd, capture_output=True, text=True, env=env)
    if res.returncode != 0:
        print(f"[ERROR] {label} failed (exit {res.returncode}):")
        if res.stdout:
            print(res.stdout)
        if res.stderr:
            print(res.stderr)
        raise RuntimeError(f"{label} failed")
    return res


def _stream_copy_zip_entry(
    zin: zipfile.ZipFile,
    zout: zipfile.ZipFile,
    src_info: zipfile.ZipInfo,
    compress_type: int,
    buf_size: int = 16 << 20,
) -> Tuple[int, str]:
    """Stream-copy a multi-GB entry from zin to zout while computing its SHA-256 on the fly."""
    new_info = zipfile.ZipInfo(src_info.filename)
    new_info.date_time = src_info.date_time
    new_info.compress_type = compress_type
    new_info.create_system = src_info.create_system
    new_info.external_attr = src_info.external_attr
    if compress_type == zipfile.ZIP_STORED:
        new_info.file_size = src_info.file_size
        new_info.CRC = src_info.CRC

    h = hashlib.sha256()
    total = 0
    t0 = time.time()
    with zin.open(src_info, "r") as fin, zout.open(new_info, "w", force_zip64=False) as fout:
        while True:
            chunk = fin.read(buf_size)
            if not chunk:
                break
            fout.write(chunk)
            h.update(chunk)
            total += len(chunk)
            if total % (512 << 20) == 0:
                print(f"  Streamed {src_info.filename}: {total / (1024**3):.2f} GiB ({time.time() - t0:.1f}s)...")
    return total, h.hexdigest()


def build_all(icons_only: bool = False) -> int:
    t0 = time.time()
    res_dir = PROJECT_DIR / "res"
    if res_dir.exists():
        shutil.rmtree(res_dir)
    res_dir.mkdir(parents=True, exist_ok=True)
    preview_out = PREVIEW_DIR / "preview_hayo_data_icons.png"

    craft_hayo_data_icons(res_dir, preview_out)
    manifest_path = PROJECT_DIR / "AndroidManifest.xml"
    write_manifest(manifest_path)

    if icons_only:
        print("[icons-only] Done! Visually inspect preview_hayo_data_icons.png before full build.")
        return 0

    assert SRC_APK.is_file(), f"Missing source data APK: {SRC_APK}"
    for req in (ANDROID_JAR, AAPT2, D8_BAT, ZIPALIGN, APKSIGNER, KEYSTORE):
        assert req.is_file(), f"Missing required build tool/file: {req}"

    OUT_APK.parent.mkdir(parents=True, exist_ok=True)
    out_free_gb = shutil.disk_usage(OUT_APK.parent).free / (1024 ** 3)
    if out_free_gb >= 8.0:
        stage_parent = str(OUT_APK.parent)
    else:
        TEMP_ROOT.mkdir(parents=True, exist_ok=True)
        stage_parent = str(TEMP_ROOT)
    print(f"[build] Output volume free: {out_free_gb:.2f} GB | Staging in: {stage_parent}")

    with tempfile.TemporaryDirectory(prefix="hayo_data_build_", dir=stage_parent) as td_str:
        td = Path(td_str)
        compiled_res = td / "compiled_res.zip"
        gen_java = td / "gen_java"
        gen_java.mkdir()
        base_res_apk = td / "base_res.apk"
        classes_dir = td / "classes"
        classes_dir.mkdir()
        dex_dir = td / "dex"
        dex_dir.mkdir()

        # 1. aapt2 compile + link
        print("[1/5] Compiling & linking Android resources + manifest via aapt2...")
        _run([str(AAPT2), "compile", "--dir", str(res_dir), "-o", str(compiled_res)], "aapt2 compile")
        _run([
            str(AAPT2), "link",
            "-I", str(ANDROID_JAR),
            "--manifest", str(manifest_path),
            "--java", str(gen_java),
            "--min-sdk-version", "24",
            "--target-sdk-version", "34",
            "--version-code", "12",
            "--version-name", "HAYO 26",
            "-o", str(base_res_apk),
            str(compiled_res),
        ], "aapt2 link")

        # 2. javac + d8
        java_files = sorted(str(p) for p in JAVA_SRC_DIR.glob("*.java")) + sorted(str(p) for p in gen_java.rglob("*.java"))
        print(f"[2/5] Compiling {len(java_files)} Java sources -> classes.dex via javac + d8...")
        _run([
            "javac", "-encoding", "UTF-8", "-source", "8", "-target", "8",
            "-cp", str(ANDROID_JAR), "-d", str(classes_dir), *java_files,
        ], "javac")

        cls_jar = td / "hayo_data_classes.jar"
        with zipfile.ZipFile(cls_jar, "w", compression=zipfile.ZIP_STORED) as zjar:
            for cf in sorted(classes_dir.rglob("*.class")):
                zjar.write(cf, cf.relative_to(classes_dir).as_posix())
        _run([
            str(D8_BAT), "--min-api", "24", "--output", str(dex_dir),
            "--lib", str(ANDROID_JAR), str(cls_jar),
        ], "d8")
        dex_bytes = (dex_dir / "classes.dex").read_bytes()
        assert b"HAYO DATA PACK" in dex_bytes and b"t.me/Hayoyoyoj" in dex_bytes
        assert b"73efootball" not in dex_bytes and b"efootball_73" not in dex_bytes and b"3798416052" not in dex_bytes
        print(f"  classes.dex built: {len(dex_bytes):,} B (sha256={hashlib.sha256(dex_bytes).hexdigest()})")

        # 3. Assemble unsigned APK (base_res + classes.dex + streamed 3.0 GB resources.zip & manifest.tsv)
        unsigned_apk = td / "hayo_data.unsigned.apk"
        aligned_apk = td / "hayo_data.aligned.apk"
        print("[3/5] Packing HAYO DATA APK (streaming 3.0 GB resources.zip uncompressed)...")
        with zipfile.ZipFile(base_res_apk, "r") as zres, \
             zipfile.ZipFile(SRC_APK, "r") as zsrc, \
             zipfile.ZipFile(unsigned_apk, "w", compression=zipfile.ZIP_DEFLATED) as zout:

            # Copy compiled AndroidManifest.xml, resources.arsc, res/** from aapt2 link output
            for info in zres.infolist():
                ct = zipfile.ZIP_STORED if info.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
                zi = zipfile.ZipInfo(info.filename)
                zi.date_time = time.localtime()[:6]
                zi.compress_type = ct
                zout.writestr(zi, zres.read(info.filename))

            # Add freshly compiled classes.dex
            zi_dex = zipfile.ZipInfo("classes.dex")
            zi_dex.date_time = time.localtime()[:6]
            zi_dex.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(zi_dex, dex_bytes)

            # Copy manifest.tsv verbatim (DEFLATED)
            man_info = zsrc.getinfo("assets/resource-bootstrap/manifest.tsv")
            man_bytes = zsrc.read(man_info.filename)
            man_sha = hashlib.sha256(man_bytes).hexdigest()
            zi_man = zipfile.ZipInfo(man_info.filename)
            zi_man.date_time = man_info.date_time
            zi_man.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(zi_man, man_bytes)
            print(f"  Copied manifest.tsv: {len(man_bytes):,} B (sha256={man_sha})")

            # Stream resources.zip verbatim (ZIP_STORED)
            rz_info = zsrc.getinfo("assets/resource-bootstrap/resources.zip")
            rz_len, rz_sha = _stream_copy_zip_entry(zsrc, zout, rz_info, zipfile.ZIP_STORED)
            assert rz_len == rz_info.file_size, f"resources.zip length mismatch: {rz_len} != {rz_info.file_size}"
            print(f"  Streamed resources.zip: {rz_len:,} B (sha256={rz_sha})")

        print(f"  Unsigned APK size: {unsigned_apk.stat().st_size:,} B ({unsigned_apk.stat().st_size / (1024**3):.2f} GiB)")

        # 4. zipalign -f -P 16 4
        print("[4/5] Aligning APK via zipalign -f -P 16 4...")
        try:
            _run([str(ZIPALIGN), "-f", "-P", "16", "4", str(unsigned_apk), str(aligned_apk)], "zipalign")
        finally:
            if unsigned_apk.exists():
                unsigned_apk.unlink()

        # 5. apksigner sign + verify + zipalign -c
        print("[5/5] Signing & verifying APK via apksigner (using HAYO_KS_PATH)...")
        if not KEYSTORE_PASS:
            raise RuntimeError("HAYO_KS_PASS environment variable is not set; export your keystore password before signing.")
        sign_env = dict(os.environ)
        sign_env["TEMP"] = str(td)
        sign_env["TMP"] = str(td)
        if OUT_APK.exists():
            OUT_APK.unlink()
        sign_cmd = [
            str(APKSIGNER), "sign",
            "--ks", str(KEYSTORE),
            "--ks-pass", f"pass:{KEYSTORE_PASS}",
            "--key-pass", f"pass:{KEYSTORE_PASS}",
        ]
        if KEY_ALIAS:
            sign_cmd.extend(["--ks-key-alias", KEY_ALIAS])
        sign_cmd.extend([
            "--in", str(aligned_apk),
            "--out", str(OUT_APK),
        ])
        try:
            _run(sign_cmd, "apksigner sign", env=sign_env)
        finally:
            if aligned_apk.exists():
                aligned_apk.unlink()

        ver = _run([str(APKSIGNER), "verify", "--verbose", "--print-certs", str(OUT_APK)], "apksigner verify", env=sign_env)
        print(ver.stdout)
        _run([str(ZIPALIGN), "-c", "-P", "16", "4", str(OUT_APK)], "zipalign verify")

        # Verify aapt2 dump badging on final signed APK!
        badging = _run([str(AAPT2), "dump", "badging", str(OUT_APK)], "aapt2 dump badging")
        for line in badging.stdout.splitlines()[:12]:
            print("  [badging]", line)

        # Compute final APK SHA-256
        h_final = hashlib.sha256()
        with open(OUT_APK, "rb") as fp:
            while True:
                b = fp.read(16 << 20)
                if not b:
                    break
                h_final.update(b)
        print(
            f"\n=== ALL DONE in {time.time() - t0:.1f}s ===\n"
            f"  Output APK: {OUT_APK}\n"
            f"  Size:       {OUT_APK.stat().st_size:,} B ({OUT_APK.stat().st_size / (1024**3):.2f} GiB)\n"
            f"  SHA-256:    {h_final.hexdigest()}\n"
            f"  manifest:   {man_sha}\n"
            f"  resources:  {rz_sha}"
        )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Build & rebrand HAYO FOOTBALL DATA companion APK")
    ap.add_argument("--icons-only", action="store_true")
    args = ap.parse_args()
    return build_all(icons_only=args.icons_only)


if __name__ == "__main__":
    raise SystemExit(main())
