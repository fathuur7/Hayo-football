# Changelog

## `v50 Full English` & `HAYO DATA v2 EN` (2026-12-16)
- **Full English Localization**: Converted 100% of UI copy across `HAYO DATA` (`ResourceActivity`, `BatteryPolicy`), `FaceEditorPanel`, `SkillEditor`, `BannerEditor`, `NoticeGate`, `CardDesignerPanel` WebView translation tables, `PlayerEditorPanel`, `UiStringsData`, `GatewayBootActivity`, and Python gateway diff labels.
- **HAYO DATA Companion Rebrand (`v2 EN`, `versionCode=12`)**: Standalone dark-navy & gold offline asset installer (`com.efootball.revival.resources`) with `ContentProvider` streaming (`resources.zip`, 3.0 GB `ZIP_STORED`) and battery exemption helper.
- **Live Device Verified**: Installed and tested in-place on Android 16 (`arm64-v8a`, `24090RA29G`) with 0 fatal errors and 0 database errors (`909573`).

## `v49 Zlatan Barça '09 Pro` (2026-12-16)
- Remastered **Zlatan Ibrahimović Barça '09 (`89136418985308` / Face `56328`)**: photogrammetry 3D RealFace mapped to 43 UV landmarks + ponytail hair (`Low-GFX Safe`), optional official scan preset (`2586ep01v0282`), Big Time double-exposure card, and frameless Camp Nou DIY Card Studio presets.

## `v48` (2026-12-16)
- Added 49 synced player cards with idempotent upgrade grant payload (`v48_upgrade_grant_payload.json`), official `r151148` livedata containers (`pc9271`–`pc9274`), and high-contrast scoreboard (`pc9971`).

## `v47 MU '08 UCL Legends & Broadcast Rebrand` (2026-12-15)
- Built custom **MU 07-08 UCL Legends Big Time XI** (CR7, Evra, Vidić, Carrick, Wes Brown + full squad), HAYO FOOTBALL Season 26 launcher/title/banner rebrand, and custom offline `/prd/` home carousel banners.

## `Rust Native Gateway & ARM64 Custom Skills`
- Replaced heavy Python/Java parsing hot paths with `libhayo_gateway.so` (Rust workspace with 16 KiB alignment).
- Implemented 5 ARM64 Custom Hybrid Show Time Skills (`Omega Finisher`, `Phantom Dribbler`, `Maestro Playmaker`, `Titan Wall`, `Iron Keeper`) and tuned **Super Blitz Curler** hooks.
- Added OpenGL ES real-time 3D Face Preview (`Face3DPreviewView`) and eFHUB Body Model Proportions + Foot Dominance editor (`BodyEditor`).
