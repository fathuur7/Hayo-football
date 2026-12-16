# HAYO FOOTBALL — Technical Architecture

## Component Overview

```mermaid
flowchart LR
    DATA["HAYO DATA Companion APK\ncom.efootball.revival.resources\n(ContentProvider · 2.8 GiB ZIP)"]
    LAUNCHER["Android Java Launcher & Studios\nBootScreenUi · FaceEditor · PlayerEditor · CardDesigner"]
    RUST["Native Rust Library\nlibhayo_gateway.so (arm64-v8a · 16 KiB aligned)"]
    PY["Offline Python Gateway\nChaquopy app.imy + SQLite save store"]
    UE4["UE4 Game Engine\nlibUE4.so + IoStore (pc3700 / pc9271 / dt870)"]

    DATA -- "content://.../resources\nZIP stream" --> LAUNCHER
    LAUNCHER -- "JNI (HayoNative)" --> RUST
    LAUNCHER -- "Localhost HTTP / RPC" --> PY
    PY -- "SQLite + IoStore/CPK edits" --> UE4
    RUST -- "ARM64 inline hooks\n(Skills · Faces · 120 FPS)" --> UE4
    RUST -- "F3D1 mesh + ETC2 decode\n(~39 ms)" --> LAUNCHER
```

## Layers

1. **Android Companion (`android-data-companion/`)**
   - Keeps the `com.efootball.revival.resources` package and `com.efootball.revival.resources.files` authority intact so the main app streams `assets/resource-bootstrap/resources.zip` (`ZIP_STORED`, 4-byte aligned) directly without external storage permissions.
   - Guides users to set both apps to *Unrestricted* battery mode during the 2.8 GB import.

2. **Android Launcher & Studios (`android-launcher/`)**
   - Pure Java Android UI (`org.efootballrevival.runtimeprobe`) using the Season 26 Matchday Broadcast dark-navy & cyan design tokens (`BootScreenUi`).
   - Includes `FaceEditorPanel` + `Face3DPreviewView` (OpenGL ES), `PlayerEditorPanel` + `BodyEditor` + `SkillEditor` + `BannerEditor`, and `CardDesignerPanel` (local WebView bridge with full English localization tables).

3. **Native Rust Workspace (`native-rust/`)**
   - `hayo_assets`: CPK/UTF parser, ETC2 RGB/RGBA decoder, portrait helpers.
   - `hayo_crypto`: AES, gzip, msgpack, `pes_msg`, SHA-256 primitives.
   - `hayo_hooks`: ARM64 assembler + build-ID-validated inline hooks for 5 Custom Hybrid Skills, Super Blitz Curler, RealFace overrides, and 120 FPS.
   - `hayo_native`: F3D1 3D face mesh/hair extractor, `Player.bin` parser, JNI bridge.
   - `hayo_gateway`: Unified `cdylib` (`libhayo_gateway.so`) built with `-Wl,-z,max-page-size=16384`.

4. **Offline Python Gateway (`gateway-backend/`) & Build Pipeline (`build-pipeline/`)**
   - Handles offline club database (`local-club.sqlite3`), player progression/skills/boosters/body-model edits, `dt870` CPK updates, and `pc3700` IoStore RealFace container management.
   - Save protection: `patch_classes5_dex.py` guards against destructive overwrites of existing user WAL databases (`outputs/efootball/nonexistent.save04`), delivering new cards idempotently via upgrade grant payloads.
