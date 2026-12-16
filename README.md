# HAYO FOOTBALL — Season 26 (`v50 Full English`)

**Offline eFootball Mod Suite for Android (`arm64-v8a`, Android 12+)**  
Built on top of the **mod73 (`73efootball`)** offline revival foundation · Official Channel: https://t.me/HayoStudioOfficial · Community & Support: https://t.me/HayoStudioChat · Maintainer: `@Hayoyoyoj`

---

## In-Game Screenshots

### Season 26 Title Screen
![Season 26 Title Screen](docs/media/02_ingame_title_s26.png)

### Dream Team Home & Custom Banners (`99,999` Coins / GP)
![Dream Team Home](docs/media/08_ingame_home_menu.png)

### Game Plan — MU '08 UCL Legends Big Time XI
![Game Plan MU 08 Legends](docs/media/10_ingame_squad_mu08_legends.png)

### Live 3D Match Gameplay
![Live 3D Match Gameplay](docs/media/13_ingame_3d_match_gameplay.png)

### My Team, Contracts & Big Time Card Detail
![My Team](docs/media/09_ingame_my_team.png)

![Contracts & Packs](docs/media/12_ingame_contracts_packs.png)

![Big Time Card Detail](docs/media/11_ingame_bigtime_card_detail.png)

---

## Launcher, 3D Face Studio, Player & Card Editors (100% English)

| Launcher | 3D Face Studio (`Zlatan Barça '09`) | ARM64 Custom Hybrid Skills |
| :---: | :---: | :---: |
| <img src="docs/media/01_hayo_launcher.png" width="260" alt="HAYO FOOTBALL Launcher" /> | <img src="docs/media/03_3d_face_editor_zlatan.png" width="260" alt="3D Face Editor Zlatan" /> | <img src="docs/media/04_custom_arm64_skills.png" width="260" alt="Custom ARM64 Hybrid Skills" /> |

| DIY Card Studio | Foot Dominance & eFHUB Body Model | HAYO DATA Companion App |
| :---: | :---: | :---: |
| <img src="docs/media/05_diy_card_studio.png" width="260" alt="DIY Card Studio" /> | <img src="docs/media/06_body_efhub_banner.png" width="260" alt="Body and Foot Dominance Editor" /> | <img src="docs/media/07_hayo_data_pack.png" width="260" alt="HAYO DATA Companion Pack" /> |

---

## Skill Showcase Videos (`.mp4`)

- **Live In-Game Custom ARM64 Skill Gameplay** (`2712×1220`, `21.9s`, `18.88 MiB`):  
  [`docs/media/14_VIDEO_CUSTOM_SKILL_LIVE_GAMEPLAY.mp4`](docs/media/14_VIDEO_CUSTOM_SKILL_LIVE_GAMEPLAY.mp4)
- **Custom Hybrid Skills Showcase Reel** (`1920×1080`, `28.0s`, `9.23 MiB`):  
  [`docs/media/15_VIDEO_CUSTOM_SKILLS_SHOWCASE.mp4`](docs/media/15_VIDEO_CUSTOM_SKILLS_SHOWCASE.mp4)

---

## Key Features

- **100% English UI** across **HAYO DATA**, **HAYO FOOTBALL Launcher**, **3D Face & Appearance Editor**, **Player & Skill Studio**, **Card Banner & Theme**, **DIY Card Studio**, and **NoticeGate**.
- **Native Rust Engine & ARM64 Hooks (`libhayo_gateway.so`)**:
  - 5 Custom Hybrid Show Time Skills (`Omega Finisher`, `Phantom Dribbler`, `Maestro Playmaker`, `Titan Wall`, `Iron Keeper`) + boosted **Super Blitz Curler**.
  - Runtime ARM64 3D RealFace override hook & MU '08 card hooks.
  - Real-time F3D1 mesh + ETC2 texture extraction for in-app OpenGL ES 3D face preview (`~39 ms` per model).
  - Compiled with 16 KiB ELF page alignment (`-Wl,-z,max-page-size=16384`) for Android 15/16 compatibility.
- **Zlatan Ibrahimović Barça '09 (`89136418985308` / Face `56328`)**: Remastered photogrammetry 3D RealFace + ponytail hair (`Low-GFX Safe`), optional official scan preset (`2586ep01v0282`), Big Time double-exposure card, and frameless Camp Nou DIY Card Studio presets.
- **Player & Skill Studio**: OVR/level editor, Foot Dominance & Weak Foot controls, live eFHUB body model proportions, Card Banner switcher, and 2,278+ player database.
- **Companion Data Installer (`HAYO DATA`)**: Standalone offline resource pack (`com.efootball.revival.resources`) with `ContentProvider` ZIP streaming and battery exemption helper.

---

## Repository Structure

| Directory | Description |
| --- | --- |
| [`native-rust/`](native-rust/) | Rust Cargo workspace (`hayo_assets`, `hayo_crypto`, `hayo_gateway`, `hayo_hooks`, `hayo_native`) building `libhayo_gateway.so` plus parity tests. |
| [`android-launcher/`](android-launcher/) | Android Java UI & studios (`BootScreenUi`, `FaceEditorPanel`, `Face3DPreviewView`, `PlayerEditorPanel`, `BodyEditor`, `SkillEditor`, `BannerEditor`, `CardDesignerPanel`, `UiStrings`). |
| [`android-data-companion/`](android-data-companion/) | Complete source & resources for the companion `HAYO DATA` APK (`ResourceActivity`, `ResourceProvider`, `BatteryPolicy`, adaptive icons). |
| [`gateway-backend/`](gateway-backend/) | Local offline Python gateway modules (`face_editor_backend.py`, `kipas_sync.py`, `club_store.py`, `gate_logic.py`, `player_operations.py`, etc.). |
| [`build-pipeline/`](build-pipeline/) | Production Python build, asset-patching, theming, and APK packaging scripts. |
| [`docs/`](docs/) | Architecture notes (`ARCHITECTURE.md`), English promo templates, individual screenshots, and skill showcase videos. |

---

## Official Downloads & Verification

Binary APKs are hosted externally due to GitHub's 2 GiB release asset limit. See [`SHA256SUMS.txt`](SHA256SUMS.txt) and https://t.me/HayoStudioOfficial for verified download mirrors:

| Artifact | Size | SHA-256 |
| --- | --- | --- |
| `HAYO_FOOTBALL_v50_FULL_EN.apk` | `2.12 GiB` (`2,275,081,555` B) | `623e696f39b389209da3788d4ec2f29c125eba8a2df0a83d468c44007b03a754` |
| `HAYO_FOOTBALL_DATA_v2_EN.apk` | `2.80 GiB` (`3,006,503,459` B) | `b9eab9fecf1cb31ce713328c493078a954bf10f9b30b7428cf2f77361d0ee727` |

---

## Building from Source

### Prerequisites
- **Rust** (`rustup target add aarch64-linux-android`) + **Android NDK r27+**
- **JDK 17+** & **Android SDK** (`android-34`, `build-tools 35.0.0`: `aapt2`, `d8`, `zipalign`, `apksigner`)
- **Python 3.12+** (`Pillow`, `numpy`, `cryptography`, `opencv-python` for face/theme scripts) & **apktool**
- **FFmpeg / FFprobe** *(optional, only required for intro/USM/showcase video pipelines — auto-discovered on `PATH` or configured via `HAYO_FFMPEG` / `HAYO_FFPROBE`)*

### 1. Build Native Rust Library (`libhayo_gateway.so`)
```bash
cd native-rust
cp .cargo/config.toml.example .cargo/config.toml
# Edit .cargo/config.toml with your local Android NDK path (git-ignored)

# Run host unit & parity tests
# (Optional proprietary game fixtures are read from HAYO_WORK_DIR when set and cleanly skipped when unset)
cargo test

# Cross-compile arm64-v8a release library (16 KiB page-aligned)
cargo build --release --target aarch64-linux-android -p hayo_gateway
```

### 2. Dynamic Workspace & Toolchain Configuration (`build-pipeline/paths_config.py`)
All scripts in [`build-pipeline/`](build-pipeline/) resolve paths dynamically through [`build-pipeline/paths_config.py`](build-pipeline/paths_config.py) relative to the repository root with cross-platform environment-variable overrides (zero hardcoded drive letters or usernames):

| Variable | Purpose | Default |
| --- | --- | --- |
| `HAYO_WORK_DIR` | Base staging directory for untracked game binaries/assets *(also used by Rust parity tests for optional proprietary fixtures; skipped cleanly when unset)* | Repository root |
| `HAYO_APKS_DIR` | Directory holding base input & signed output APKs | `$HAYO_WORK_DIR/apks` |
| `HAYO_ASSETS_DIR` | Staging directory holding `modified_assets/` build artifacts | `$HAYO_WORK_DIR/modified_assets` |
| `HAYO_GATEWAY_TOOLS_DIR` | Python gateway modules directory | `gateway-backend/tools` |
| `HAYO_GATEWAY_RELEASE_DIR` | Extracted `gateway-release` staging directory for sync/runtime tools | `$HAYO_WORK_DIR/gateway-release` |
| `HAYO_DATA_APP_DIR` | Companion `HAYO DATA` Android project directory | `android-data-companion` |
| `HAYO_ARTIFACTS_DIR` | Optional generated artwork & visual QA contact sheets | `$HAYO_WORK_DIR/artifacts` |
| `HAYO_TEMP_DIR` | Temporary staging directory for multi-GB APK/PAK/video builds | OS temp directory |
| `HAYO_SRC_APK` / `HAYO_OUT_APK` | Explicit input / signed output path for the main APK | `$HAYO_APKS_DIR/73efootball_V14.apk` / `$HAYO_APKS_DIR/HAYO_FOOTBALL_v50_FULL_EN.apk` |
| `HAYO_DATA_SRC_APK` / `HAYO_DATA_OUT_APK` | Explicit input / signed output path for `HAYO DATA` APK | `$HAYO_APKS_DIR/orig_resources_V9.apk` / `$HAYO_APKS_DIR/HAYO_FOOTBALL_DATA_v2_EN.apk` |
| `ANDROID_SDK_ROOT` | Android SDK root (falls back to `ANDROID_HOME` or OS default) | Platform default (`%LOCALAPPDATA%\Android\Sdk`, `~/Library/Android/sdk`, or `~/Android/Sdk`) |
| `HAYO_KS_PATH`, `HAYO_KS_PASS`, `HAYO_KEY_ALIAS` | Signing keystore path, password, and optional key alias *(never commit!)* | `~/.android/hayo-release.keystore` / empty |
| `HAYO_FFMPEG`, `HAYO_FFPROBE` *(or `FFMPEG_BIN`, `FFPROBE_BIN`)* | Optional explicit paths to `ffmpeg` / `ffprobe` for USM & video scripts | Auto-discovered on `PATH` |
| `HAYO_FONTS_DIR` | Optional fonts directory override for artwork/video scripts | OS system fonts directory |

### 3. Configure Local Signing Credentials (Never Commit)
Set signing credentials strictly through environment variables (never hardcode keystores or passwords in tracked files):
```powershell
$env:HAYO_WORK_DIR = "path\to\your\staging_workspace"
$env:ANDROID_SDK_ROOT = "path\to\Android\Sdk"
$env:HAYO_KS_PATH = "path\to\your.keystore"
$env:HAYO_KS_PASS = "your_keystore_password"
$env:HAYO_KEY_ALIAS = "your_key_alias"
```

### 4. Build Companion `HAYO DATA` APK & Main APK
Place your local base assets in your untracked staging directory (`HAYO_WORK_DIR` / `HAYO_APKS_DIR` / `HAYO_ASSETS_DIR`), then run the Python builders in [`build-pipeline/`](build-pipeline/):
- `build_hayo_data_apk.py` — compiles `android-data-companion/` + streams `resources.zip` (`ZIP_STORED`, 4-byte aligned) and signs with `apksigner`.
- `build_protected_runtime_v5.py` — packs `app.imy` gateway runtime.
- `build_final_mod73_apk.py` — packages, 16 KiB `zipalign`s (`-P 16 4`), and v3-signs the main APK.

---

## Credits & Acknowledgments

- **mod73 / `73efootball` (`73@7othree`)**: Original offline eFootball revival foundation (`V14` base, local Chaquopy offline gateway architecture, companion `ContentProvider` offline data-pack design, and base DIY Card Designer tooling) that made this project possible.
- **`efootxi` (`maxlzyver`)**: Upstream community gateway improvements and tooling carried forward in `gateway-backend/tools/`.
- **HAYO STUDIO (`@Hayoyoyoj`)**: Native Rust engine & ARM64 hooks (`libhayo_gateway.so` — 5 Custom Hybrid Skills, Super Blitz Curler, 120 FPS, RealFace runtime overrides, pure-Rust F3D1/ETC2/IoStore/CPK decoders), OpenGL ES 3D Face Studio, eFHUB body-model & foot-dominance editor, full English localization, Season 26 rebrand, custom MU '08 UCL Legends & Zlatan Barça '09 remasters, and `HAYO DATA` companion rebrand.
- **Konami Digital Entertainment**: Original *eFootball* game engine and proprietary assets (no proprietary game binaries are hosted in this repository).

---

## Security & Hygiene
- No signing keystores, passwords, session cookies, API tokens, or proprietary game binaries are stored in this repository.
- See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for system design details.
