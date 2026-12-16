"""Dynamic cross-platform path and toolchain resolver for HAYO FOOTBALL build scripts.

All scripts in `build-pipeline/` resolve paths relative to this repository by default,
with environment-variable overrides so any developer can build on Windows, Linux, or macOS
without hardcoded drive letters or usernames.

Key environment variables:
  HAYO_WORK_DIR             Base workspace containing untracked binaries/staging dirs (default: repo root)
  HAYO_APKS_DIR             Directory holding base & output APKs (default: $HAYO_WORK_DIR/apks)
  HAYO_ASSETS_DIR           Directory holding modified_assets/ (default: $HAYO_WORK_DIR/modified_assets)
  HAYO_GATEWAY_TOOLS_DIR    Directory holding Python gateway tools (default: $REPO_ROOT/gateway-backend/tools)
  HAYO_GATEWAY_RELEASE_DIR  Extracted gateway-release staging directory (default: $HAYO_WORK_DIR/gateway-release)
  HAYO_DATA_APP_DIR         Companion HAYO DATA Android project dir (default: $REPO_ROOT/android-data-companion)
  HAYO_ARTIFACTS_DIR        Directory for optional generated artwork/previews (default: $HAYO_WORK_DIR/artifacts)
  HAYO_TEMP_DIR             Temporary staging directory (default: system temp dir)
  HAYO_FONTS_DIR            System fonts directory override (default: OS fonts folder)
  HAYO_SRC_APK              Base main APK input path
  HAYO_OUT_APK              Signed output main APK path
  HAYO_DATA_SRC_APK         Base companion data APK input path
  HAYO_DATA_OUT_APK         Signed output companion data APK path
  ANDROID_SDK_ROOT          Android SDK root (falls back to ANDROID_HOME or platform default)
  HAYO_KS_PATH              Signing keystore path (never commit keystores!)
  HAYO_KS_PASS              Signing keystore password (never hardcode!)
  HAYO_KEY_ALIAS            Optional signing key alias passed to apksigner
  HAYO_FFMPEG / FFMPEG_BIN  Optional explicit path to ffmpeg executable (falls back to PATH)
  HAYO_FFPROBE / FFPROBE_BIN Optional explicit path to ffprobe executable (falls back to PATH)
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

PIPELINE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PIPELINE_DIR.parent

WORK_DIR = Path(os.environ.get("HAYO_WORK_DIR", str(REPO_ROOT))).expanduser().resolve()
APKS_DIR = Path(os.environ.get("HAYO_APKS_DIR", str(WORK_DIR / "apks"))).expanduser().resolve()
MODIFIED_ASSETS = Path(os.environ.get("HAYO_ASSETS_DIR", str(WORK_DIR / "modified_assets"))).expanduser().resolve()
GATEWAY_TOOLS_DIR = Path(
    os.environ.get("HAYO_GATEWAY_TOOLS_DIR", str(REPO_ROOT / "gateway-backend" / "tools"))
).expanduser().resolve()
GATEWAY_RELEASE_DIR = Path(
    os.environ.get("HAYO_GATEWAY_RELEASE_DIR", str(WORK_DIR / "gateway-release"))
).expanduser().resolve()
DATA_APP_DIR = Path(
    os.environ.get("HAYO_DATA_APP_DIR", str(REPO_ROOT / "android-data-companion"))
).expanduser().resolve()
ARTIFACTS_DIR = Path(os.environ.get("HAYO_ARTIFACTS_DIR", str(WORK_DIR / "artifacts"))).expanduser().resolve()
TEMP_ROOT = Path(os.environ.get("HAYO_TEMP_DIR", tempfile.gettempdir())).expanduser().resolve()


def _default_android_sdk() -> Path:
    for env_key in ("ANDROID_SDK_ROOT", "ANDROID_HOME"):
        val = os.environ.get(env_key)
        if val:
            return Path(val).expanduser().resolve()
    if os.name == "nt":
        local_app = os.environ.get("LOCALAPPDATA")
        if local_app:
            return Path(local_app) / "Android" / "Sdk"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Android" / "sdk"
    return Path.home() / "Android" / "Sdk"


ANDROID_SDK_ROOT = _default_android_sdk()


def find_build_tools_dir(preferred: str = "35.0.0") -> Path:
    bt_root = ANDROID_SDK_ROOT / "build-tools"
    pref = bt_root / preferred
    if pref.is_dir():
        return pref
    if bt_root.is_dir():
        versions = sorted((p for p in bt_root.iterdir() if p.is_dir()), reverse=True)
        if versions:
            return versions[0]
    return pref


def find_sdk_tool(name: str, preferred_bt: str = "35.0.0") -> Path:
    bt_dir = find_build_tools_dir(preferred_bt)
    exts = (".exe", ".bat", ".cmd", "") if os.name == "nt" else ("",)
    for ext in exts:
        cand = bt_dir / f"{name}{ext}"
        if cand.is_file():
            return cand
    found = shutil.which(name)
    if found:
        return Path(found)
    return bt_dir / (f"{name}.exe" if os.name == "nt" else name)


def find_platform_jar(api_level: int = 34) -> Path:
    return ANDROID_SDK_ROOT / "platforms" / f"android-{api_level}" / "android.jar"


KEYSTORE_PATH = Path(
    os.environ.get("HAYO_KS_PATH", str(Path.home() / ".android" / "hayo-release.keystore"))
).expanduser()
KEYSTORE_PASS = os.environ.get("HAYO_KS_PASS", "")
KEY_ALIAS = os.environ.get("HAYO_KEY_ALIAS", "")


def _resolve_executable(env_keys: tuple[str, ...], default_cmd: str) -> Path:
    for key in env_keys:
        val = os.environ.get(key)
        if val:
            cand = Path(val).expanduser()
            if cand.is_file():
                return cand.resolve()
            found = shutil.which(val)
            if found:
                return Path(found)
            return cand
    found = shutil.which(default_cmd)
    if found:
        return Path(found)
    return Path(default_cmd)


FFMPEG_BIN = _resolve_executable(("HAYO_FFMPEG", "FFMPEG_BIN"), "ffmpeg")
FFPROBE_BIN = _resolve_executable(("HAYO_FFPROBE", "FFPROBE_BIN"), "ffprobe")


def _default_fonts_dir() -> Path:
    env = os.environ.get("HAYO_FONTS_DIR")
    if env:
        return Path(env).expanduser()
    if os.name == "nt":
        windir = os.environ.get("WINDIR") or os.environ.get("SystemRoot")
        if windir:
            return Path(windir) / "Fonts"
    if sys.platform == "darwin":
        return Path("/System/Library/Fonts")
    return Path("/usr/share/fonts")


FONTS_DIR = _default_fonts_dir()


def default_font_candidates() -> list[Path]:
    if os.name == "nt":
        return [
            FONTS_DIR / "segoeuib.ttf",
            FONTS_DIR / "arialbd.ttf",
            FONTS_DIR / "calibrib.ttf",
            FONTS_DIR / "bahnschrift.ttf",
        ]
    if sys.platform == "darwin":
        return [
            FONTS_DIR / "Supplemental" / "Arial Bold.ttf",
            Path("/Library/Fonts/Arial Bold.ttf"),
            FONTS_DIR / "Helvetica.ttc",
        ]
    return [
        FONTS_DIR / "truetype" / "dejavu" / "DejaVuSans-Bold.ttf",
        FONTS_DIR / "truetype" / "liberation" / "LiberationSans-Bold.ttf",
        FONTS_DIR / "TTF" / "DejaVuSans-Bold.ttf",
    ]
