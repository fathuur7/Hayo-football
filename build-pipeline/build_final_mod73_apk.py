import os
import sys
import time
import json
import shutil
import tempfile
import zipfile
import subprocess
from pathlib import Path

from paths_config import (
    APKS_DIR,
    GATEWAY_TOOLS_DIR,
    KEYSTORE_PASS,
    KEYSTORE_PATH,
    KEY_ALIAS,
    MODIFIED_ASSETS,
    TEMP_ROOT,
    WORK_DIR,
    find_sdk_tool,
)

SRC_APK = Path(os.environ.get("HAYO_SRC_APK", str(APKS_DIR / "73efootball_V14.apk")))
OUT_APK = Path(os.environ.get("HAYO_OUT_APK", str(APKS_DIR / "HAYO_FOOTBALL_v50_FULL_EN.apk")))
MOD_BUILD_APK = Path(os.environ.get("HAYO_MOD_BUILD_APK", str(WORK_DIR / "test_mod73_build.apk")))
UBER_SIGNER = Path(os.environ.get("HAYO_UBER_SIGNER", str(WORK_DIR / "uber-apk-signer.jar")))
REBRAND_RES_DIR = MODIFIED_ASSETS / "rebrand_res"
REBRAND_PC0000_PAK = MODIFIED_ASSETS / "pc0000_mobile_and.pak"
REBRAND_PC0010_DIR = MODIFIED_ASSETS
HAYO_PRD_BANNERS_DIR = MODIFIED_ASSETS / "hayo_prd_banners"
HAYO_LAUNCHER_ASSETS_DIR = MODIFIED_ASSETS / "hayo_launcher_assets"
HAYO_GATEWAY_SO = MODIFIED_ASSETS / "libhayo_gateway.so"
R151148_LIVEDATA_DIR = MODIFIED_ASSETS / "r151148_livedata"
CARD_DESIGNER_V48_DIR = MODIFIED_ASSETS / "card_designer_v48"
V48_UPGRADE_PAYLOAD = MODIFIED_ASSETS / "v48_upgrade_grant_payload.json"

# Set ZIP64 limit to 4GB (standard unsigned 32-bit uint) instead of Python's default signed 2GB
zipfile.ZIP64_LIMIT = (1 << 32) - 1

def build():
    print(f"=== BUILDING MOD73 APK ===")
    print(f"Source: {SRC_APK}")
    print(f"Destination: {OUT_APK}")
    
    if OUT_APK.exists():
        OUT_APK.unlink()

    # Extract AndroidManifest.xml and resources.arsc from test_mod73_build.apk
    with zipfile.ZipFile(MOD_BUILD_APK, 'r') as zmod:
        manifest_data = zmod.read('AndroidManifest.xml')
        arsc_data = zmod.read('resources.arsc')
    
    import hashlib

    def _assert_bytes_hash(label, data, exp_size, exp_sha):
        got_sha = hashlib.sha256(data).hexdigest()
        if len(data) != exp_size or got_sha != exp_sha:
            raise ValueError(
                f"{label} integrity mismatch: got ({len(data)}, {got_sha}), expected ({exp_size}, {exp_sha})"
            )

    # Read modified classes5.dex (v50: 100% English UI across FaceEditorPanel, SkillEditor, BannerEditor, NoticeGate, CardDesignerPanel, PlayerEditorPanel, UiStringsData, GatewayBootActivity)
    classes5_path = MODIFIED_ASSETS / "classes5.dex"
    classes5_data = classes5_path.read_bytes()
    _assert_bytes_hash(
        'classes5.dex', classes5_data,
        728304, '705505c6ad8fdd7b92599f7f7134ca49ef666b294a60e9e2b1bfd424649d416a'
    )
    
    # Read modified app.imy (built with Python 3.12 and v48 payloads: kipas_sync, face_editor_backend, player_names)
    app_imy_path = MODIFIED_ASSETS / "app.imy"
    app_imy_data = app_imy_path.read_bytes()
    
    # Read modified local-club.sqlite3 (#197: 2,225 gameplayers = +49 v48 cards incl. Zlatan Barca 09 89136418985308)
    db_path = MODIFIED_ASSETS / "local-club.sqlite3"
    db_data = db_path.read_bytes()
    _assert_bytes_hash(
        'local-club.sqlite3', db_data,
        46800896, '6f1839e4d7411c9edf3a6b31fb462b38d3140fafb52285f51ee0336c8d0288fa'
    )

    # Read v48 idempotent upgrade grant payload (#197)
    if not V48_UPGRADE_PAYLOAD.is_file():
        raise FileNotFoundError(f"Missing v48 upgrade grant payload: {V48_UPGRADE_PAYLOAD}")
    v48_upgrade_payload_data = V48_UPGRADE_PAYLOAD.read_bytes()
    _assert_bytes_hash(
        'v48_upgrade_grant_payload.json', v48_upgrade_payload_data,
        216389, 'fa2e1cdddf16ed816acea18013f752e59ffcdd21a096686e9c5bd6d7f2221008'
    )

    # Read modified PACK_DISPLAY.json
    pack_display_path = MODIFIED_ASSETS / "PACK_DISPLAY.json"
    pack_display_data = pack_display_path.read_bytes()

    # Read modified mod73_sync.json & official_level_caps.json
    mod73_sync_path = MODIFIED_ASSETS / "mod73_sync.json"
    mod73_sync_data = mod73_sync_path.read_bytes()
    official_caps_path = MODIFIED_ASSETS / "official_level_caps.json"
    official_caps_data = official_caps_path.read_bytes()

    # Read patched v48 dt870_mobile_and.cpk (#197: 18/18 shortened <= 141-char all_diff.str + 47,572 players)
    merged_cpk_path = MODIFIED_ASSETS / "dt870_mobile_and.cpk"
    merged_cpk_data = merged_cpk_path.read_bytes()
    _assert_bytes_hash(
        'dt870_mobile_and.cpk', merged_cpk_data,
        16149410, 'd9f3530f01a7b4360163616f921044f1865e3504ea952300a4c6467a1e15f4d1'
    )

    # Read patched custom-face IoStore container pc3700_mobile_and.{utoc,ucas} (v49 photogrammetry 56328 + Big Time card)
    pc3700_utoc_path = MODIFIED_ASSETS / "pc3700_mobile_and.utoc"
    pc3700_ucas_path = MODIFIED_ASSETS / "pc3700_mobile_and.ucas"
    pc3700_utoc_data = pc3700_utoc_path.read_bytes()
    pc3700_ucas_data = pc3700_ucas_path.read_bytes()
    _assert_bytes_hash(
        'pc3700_mobile_and.utoc', pc3700_utoc_data,
        587972, '6513b2d2c27904317f1991603d2a4df49c692d053cdebebd1cff023d1127f028'
    )
    _assert_bytes_hash(
        'pc3700_mobile_and.ucas', pc3700_ucas_data,
        209104224, 'cfbb430c6150102e5ff7365c55ec075f647c879cad1788a3c426d891ddc68ebb'
    )

    # Read updated CMD_LOGIN_LIVEDATA.json, 004_gate_CMD_LOGIN_resp.txt & cleaned brand fixtures
    cmd_login_ld_path = MODIFIED_ASSETS / "CMD_LOGIN_LIVEDATA.json"
    cmd_login_ld_data = cmd_login_ld_path.read_bytes()
    cmd_login_resp_path = MODIFIED_ASSETS / "004_gate_CMD_LOGIN_resp.txt"
    cmd_login_resp_data = cmd_login_resp_path.read_bytes()
    fix_071_data = (MODIFIED_ASSETS / "071_gate_CMD_GET_EVENT_LIST_AND_LOG_resp.txt").read_bytes()
    fix_093_data = (MODIFIED_ASSETS / "093_gate_CMD_GET_MYCLUB_PACK_LIST_resp.txt").read_bytes()
    fix_212_data = (MODIFIED_ASSETS / "212_gate_CMD_ZIRU_GET_VSCOM_GAME_RESULT_TEMPLATE_resp.txt").read_bytes()
    fix_ml_res_data = (MODIFIED_ASSETS / "ml_game_result.json").read_bytes()
    fix_vscom_res_data = (MODIFIED_ASSETS / "vscom_game_result_template.json").read_bytes()

    # Read gateway python tools
    club_store_path = GATEWAY_TOOLS_DIR / "club_store.py"
    club_store_data = club_store_path.read_bytes()
    managed_card_pool_path = GATEWAY_TOOLS_DIR / "managed_card_pool.py"
    managed_card_pool_data = managed_card_pool_path.read_bytes()
    player_catalog_path = GATEWAY_TOOLS_DIR / "player_catalog.py"
    player_catalog_data = player_catalog_path.read_bytes()
    player_migration_path = GATEWAY_TOOLS_DIR / "player_migration.py"
    player_migration_data = player_migration_path.read_bytes()
    gate_logic_path = GATEWAY_TOOLS_DIR / "gate_logic.py"
    gate_logic_data = gate_logic_path.read_bytes()
    entry_info_path = GATEWAY_TOOLS_DIR / "entry_info.py"
    entry_info_data = entry_info_path.read_bytes()
    player_operations_path = GATEWAY_TOOLS_DIR / "player_operations.py"
    player_operations_data = player_operations_path.read_bytes()
    pes_tables_path = GATEWAY_TOOLS_DIR / "pes_tables.py"
    pes_tables_data = pes_tables_path.read_bytes()
    player_skills_path = GATEWAY_TOOLS_DIR / "player_skills.py"
    player_skills_data = player_skills_path.read_bytes()
    ai_division_path = GATEWAY_TOOLS_DIR / "ai_division.py"
    ai_division_data = ai_division_path.read_bytes()
    match_protocol_path = GATEWAY_TOOLS_DIR / "match_protocol.py"
    match_protocol_data = match_protocol_path.read_bytes()
    my_league_path = GATEWAY_TOOLS_DIR / "my_league.py"
    my_league_data = my_league_path.read_bytes()
    player_names_path = GATEWAY_TOOLS_DIR / "player_names.py"
    player_names_data = player_names_path.read_bytes()
    kipas_sync_path = GATEWAY_TOOLS_DIR / "kipas_sync.py"
    kipas_sync_data = kipas_sync_path.read_bytes()
    face_editor_backend_path = GATEWAY_TOOLS_DIR / "face_editor_backend.py"
    face_editor_backend_data = face_editor_backend_path.read_bytes()
    pe_names_gz_path = MODIFIED_ASSETS / "player_editor_names.json.gz"
    pe_names_gz_data = pe_names_gz_path.read_bytes()

    # Read livedata pak/ucas/utoc files (pc9263..pc9270 + official r151148 pc9271..pc9274 + v48 pc9971) & v48 grant payload
    extra_gateway_files = {
        'outputs/efootball/PACK_DISPLAY.json': pack_display_data,
        'outputs/efootball/mod73_sync.json': mod73_sync_data,
        'outputs/efootball/official_level_caps.json': official_caps_data,
        'outputs/reference/player_editor_names.json.gz': pe_names_gz_data,
        'work/tools/player_names.py': player_names_data,
        'work/tools/kipas_sync.py': kipas_sync_data,
        'work/tools/face_editor_backend.py': face_editor_backend_data,
        'v48_upgrade_grant_payload.json': v48_upgrade_payload_data,
    }
    for pc_prefix in ('pc9263_mobile_and', 'pc9264_mobile_and', 'pc9265_mobile_and', 'pc9266_mobile_and', 'pc9267_mobile_and', 'pc9268_mobile_and', 'pc9269_mobile_and', 'pc9270_mobile_and'):
        for ext in ('.pak', '.ucas', '.utoc'):
            fname = pc_prefix + ext
            fpath = MODIFIED_ASSETS / fname
            extra_gateway_files[f'livedata/{fname}'] = fpath.read_bytes()

    _EXPECTED_R151148_FILES = {
        'pc9271_mobile_and.pak': (2291365, '192bfdd3096f63f60ecaa0cdb453822747ae2a357e69114a71c9c1b473230c60'),
        'pc9271_mobile_and.ucas': (34604864, 'd9a831e3101dd6c57e566151936d2957426c4289322955dc8f1d52ab1495be6d'),
        'pc9271_mobile_and.utoc': (275871, '67caf5af20ede2d985b61e3fe14ad83c8d2b65a35aa3ea0e7b93d0257d9b036d'),
        'pc9272_mobile_and.pak': (365, '1747de72e43578c60319dc98c1169f0b84db31fe3f2b9d6689e7b13c051affcb'),
        'pc9272_mobile_and.ucas': (448, 'b91abfb30f48619d6f4652c8ddf5d13516301f8ad5a4998e72e867dc6d7590a4'),
        'pc9272_mobile_and.utoc': (422, '80083abb494600cea860d92fb86f6fd0aa47361d54e82ac506f9c92e3a43f634'),
        'pc9273_mobile_and.pak': (365, '6b61c230f71a72f0bafbeb17b81002cb50fce795bcd7e7eea7dada926fa94a55'),
        'pc9273_mobile_and.ucas': (1852672, '9cd0476bcd7e3aacb239bde0c01d27dee49e68e37cccf6a647fbe2ad426a86a3'),
        'pc9273_mobile_and.utoc': (18806, '75084ce89db529a3e740ddcf566a4f950b4dee95f2a04001ddf9b97a46febe5d'),
        'pc9274_mobile_and.pak': (365, '64cfec71e1f05125a8d834db9510e2630d57516c16e6afc8f8700102b0ce226d'),
        'pc9274_mobile_and.ucas': (353776, '40b65a54b80e57efa0e5156a0166dfdb6326cfa0dfabf523b2fd74217abad767'),
        'pc9274_mobile_and.utoc': (4637, 'd6758c42e76804f1be56322c3423612227313702a1a0f6071cd49733df9f4639'),
    }
    for fname, (exp_sz, exp_sha) in _EXPECTED_R151148_FILES.items():
        fpath = R151148_LIVEDATA_DIR / fname
        if not fpath.is_file():
            raise FileNotFoundError(f"Missing official r151148 livedata file: {fpath}")
        fdata = fpath.read_bytes()
        _assert_bytes_hash(fname, fdata, exp_sz, exp_sha)
        extra_gateway_files[f'livedata/{fname}'] = fdata
    print(f"[*] Loaded 12/12 verified official r151148 livedata containers (pc9271..pc9274) from {R151148_LIVEDATA_DIR}")

    _EXPECTED_V48_PC9971_FILES = {
        'pc9971_mobile_and.pak': (365, '13144207fdb056f9c311f43086a8eff02fce0ba6096877984b09befbb39ff7b6'),
        'pc9971_mobile_and.utoc': (22661, '743edcb3642fe0b6088d8b50054b332956b762ddd75f20e9e22c23ebdc1e1711'),
        'pc9971_mobile_and.ucas': (19731312, '8fe8a2147bdeb017011303d51fedcd5d04a830dfcfb6641f0caf1d6638266fe8'),
    }
    for fname, (exp_sz, exp_sha) in _EXPECTED_V48_PC9971_FILES.items():
        fpath = MODIFIED_ASSETS / fname
        if not fpath.is_file():
            raise FileNotFoundError(f"Missing v48 pc9971 file: {fpath}")
        fdata = fpath.read_bytes()
        _assert_bytes_hash(fname, fdata, exp_sz, exp_sha)
        extra_gateway_files[f'livedata/{fname}'] = fdata
    print(f"[*] Loaded 3/3 verified v48 pc9971 scoreboard-contrast containers")

    # Read 11 offline Home & Match carousel JPEGs from modified_assets/hayo_prd_banners/ -> gateway-release/prd/banner/...
    prd_manifest_path = HAYO_PRD_BANNERS_DIR / "manifest.json"
    if not prd_manifest_path.is_file():
        raise FileNotFoundError(f"Missing offline carousel manifest: {prd_manifest_path}")
    prd_manifest = json.loads(prd_manifest_path.read_text(encoding='utf-8'))
    prd_banner_count = 0
    for b_ent in prd_manifest.get('banners', []):
        rel_p = str(b_ent['relative_disk_path']).lstrip('/').replace('\\', '/')
        b_file = HAYO_PRD_BANNERS_DIR / rel_p
        if not b_file.is_file():
            raise FileNotFoundError(f"Missing offline carousel banner: {b_file}")
        b_bytes = b_file.read_bytes()
        if len(b_bytes) != int(b_ent['bytes']) or hashlib.sha256(b_bytes).hexdigest() != str(b_ent['sha256']):
            raise ValueError(f"Offline carousel banner integrity mismatch: {b_file}")
        extra_gateway_files[f'prd/{rel_p}'] = b_bytes
        prd_banner_count += 1
    if prd_banner_count != 11:
        raise ValueError(f"Expected 11 offline carousel banners, loaded {prd_banner_count}")
    print(f"[*] Loaded {prd_banner_count} verified offline /prd/ carousel banners from {HAYO_PRD_BANNERS_DIR}")

    # Read the original release-manifest.json and assets/chaquopy/build.json FROM 73efootball_V14.apk
    with zipfile.ZipFile(SRC_APK, 'r') as zin:
        orig_rel_manifest = json.loads(zin.read('assets/gateway-release/release-manifest.json'))
        chaquopy_build = json.loads(zin.read('assets/chaquopy/build.json'))

    # Bump release_id for HAYO FOOTBALL v50 (100% English UI across launcher, Face/Player/Skill/Banner editors, DIY Card Studio, NoticeGate, and gateway diff labels)
    orig_rel_manifest['release_id'] = '20261216-HAYO-r149990-v50-full-en'
    app_imy_sha1 = hashlib.sha1(app_imy_data).hexdigest()
    chaquopy_build['assets']['app.imy'] = app_imy_sha1
    chaquopy_build_bytes = (json.dumps(chaquopy_build, indent=2) + '\n').encode('utf-8')
    print(f"[*] Updated assets/chaquopy/build.json app.imy SHA-1: {app_imy_sha1}")
    print(f"[*] Packaging classes5.dex ({len(classes5_data):,} B, sha256={hashlib.sha256(classes5_data).hexdigest()})")

    manifest_updates = {
        'outputs/efootball/local-club.sqlite3': db_data,
        'outputs/reference/PACK_DISPLAY.json': pack_display_data,
        'work/templates/CMD_LOGIN_LIVEDATA.json': cmd_login_ld_data,
        'outputs/reference/decrypted/004_gate_CMD_LOGIN_resp.txt': cmd_login_resp_data,
        'outputs/reference/decrypted/071_gate_CMD_GET_EVENT_LIST_AND_LOG_resp.txt': fix_071_data,
        'outputs/reference/decrypted/093_gate_CMD_GET_MYCLUB_PACK_LIST_resp.txt': fix_093_data,
        'outputs/reference/decrypted/212_gate_CMD_ZIRU_GET_VSCOM_GAME_RESULT_TEMPLATE_resp.txt': fix_212_data,
        'outputs/reference/ziru-data/ml_game_result.json': fix_ml_res_data,
        'outputs/reference/ziru-data/vscom_game_result_template.json': fix_vscom_res_data,
        'work/tools/club_store.py': club_store_data,
        'work/tools/managed_card_pool.py': managed_card_pool_data,
        'work/tools/player_catalog.py': player_catalog_data,
        'work/tools/player_migration.py': player_migration_data,
        'work/tools/gate_logic.py': gate_logic_data,
        'work/tools/entry_info.py': entry_info_data,
        'work/tools/player_operations.py': player_operations_data,
        'work/tools/pes_tables.py': pes_tables_data,
        'work/tools/player_skills.py': player_skills_data,
        'work/tools/ai_division.py': ai_division_data,
        'work/tools/match_protocol.py': match_protocol_data,
        'work/tools/my_league.py': my_league_data,
        'livedata/dt870_mobile_and.cpk': merged_cpk_data,
        'custom-resources/legends-v10/dt870_mobile_and.cpk': merged_cpk_data,
        'custom-resources/legends-v10/pc3700_mobile_and.utoc': pc3700_utoc_data,
        'custom-resources/legends-v10/pc3700_mobile_and.ucas': pc3700_ucas_data,
    }
    manifest_updates.update(extra_gateway_files)

    # Exclude ONLY local-club.sqlite3 (fresh installs/corrupt recovery extract it atomically inside club_store.connect,
    # preventing EmbeddedGateway's legacy nonexistent.save04 patch from overwriting a live WAL DB without clearing -wal/-shm;
    # existing user saves receive the 49 v48 cards idempotently via hayo_v48_ibra_new48_grant).
    # Official r151148 pc9271..pc9274, v48 pc9971, and v48_upgrade_grant_payload.json ARE registered in release-manifest.json!
    _OMIT_MANIFEST_PATHS = {
        'outputs/efootball/local-club.sqlite3',
    }
    filtered_manifest_files = []
    seen_manifest_paths = set()
    for fentry in orig_rel_manifest.get('files', []):
        p_str = fentry.get('path')
        if p_str in _OMIT_MANIFEST_PATHS:
            continue
        if p_str in manifest_updates:
            b_val = manifest_updates[p_str]
            fentry['bytes'] = len(b_val)
            fentry['sha256'] = hashlib.sha256(b_val).hexdigest()
            seen_manifest_paths.add(p_str)
        filtered_manifest_files.append(fentry)

    for p_str, b_val in extra_gateway_files.items():
        if p_str in _OMIT_MANIFEST_PATHS:
            continue
        if p_str not in seen_manifest_paths:
            filtered_manifest_files.append({
                'path': p_str,
                'bytes': len(b_val),
                'sha256': hashlib.sha256(b_val).hexdigest(),
            })
    orig_rel_manifest['files'] = filtered_manifest_files

    rel_manifest_bytes = json.dumps(orig_rel_manifest, separators=(',', ':')).encode('utf-8')
    print(f"[*] Release manifest bumped: {orig_rel_manifest['release_id']} ({len(orig_rel_manifest['files'])} files)")

    replacements = {
        'AndroidManifest.xml': manifest_data,
        'resources.arsc': arsc_data,
        'classes5.dex': classes5_data,
        'assets/chaquopy/app.imy': app_imy_data,
        'assets/chaquopy/build.json': chaquopy_build_bytes,
        'assets/gateway-release/outputs/efootball/local-club.sqlite3': db_data,
        'assets/gateway-release/outputs/reference/PACK_DISPLAY.json': pack_display_data,
        'assets/gateway-release/work/templates/CMD_LOGIN_LIVEDATA.json': cmd_login_ld_data,
        'assets/gateway-release/outputs/reference/decrypted/004_gate_CMD_LOGIN_resp.txt': cmd_login_resp_data,
        'assets/gateway-release/outputs/reference/decrypted/071_gate_CMD_GET_EVENT_LIST_AND_LOG_resp.txt': fix_071_data,
        'assets/gateway-release/outputs/reference/decrypted/093_gate_CMD_GET_MYCLUB_PACK_LIST_resp.txt': fix_093_data,
        'assets/gateway-release/outputs/reference/decrypted/212_gate_CMD_ZIRU_GET_VSCOM_GAME_RESULT_TEMPLATE_resp.txt': fix_212_data,
        'assets/gateway-release/outputs/reference/ziru-data/ml_game_result.json': fix_ml_res_data,
        'assets/gateway-release/outputs/reference/ziru-data/vscom_game_result_template.json': fix_vscom_res_data,
        'assets/gateway-release/work/tools/club_store.py': club_store_data,
        'assets/gateway-release/work/tools/managed_card_pool.py': managed_card_pool_data,
        'assets/gateway-release/work/tools/player_catalog.py': player_catalog_data,
        'assets/gateway-release/work/tools/player_migration.py': player_migration_data,
        'assets/gateway-release/work/tools/gate_logic.py': gate_logic_data,
        'assets/gateway-release/work/tools/entry_info.py': entry_info_data,
        'assets/gateway-release/work/tools/player_operations.py': player_operations_data,
        'assets/gateway-release/work/tools/pes_tables.py': pes_tables_data,
        'assets/gateway-release/work/tools/player_skills.py': player_skills_data,
        'assets/gateway-release/work/tools/ai_division.py': ai_division_data,
        'assets/gateway-release/work/tools/match_protocol.py': match_protocol_data,
        'assets/gateway-release/work/tools/my_league.py': my_league_data,
        'assets/gateway-release/livedata/dt870_mobile_and.cpk': merged_cpk_data,
        'assets/gateway-release/custom-resources/legends-v10/dt870_mobile_and.cpk': merged_cpk_data,
        'assets/gateway-release/custom-resources/legends-v10/pc3700_mobile_and.utoc': pc3700_utoc_data,
        'assets/gateway-release/custom-resources/legends-v10/pc3700_mobile_and.ucas': pc3700_ucas_data,
        'assets/gateway-release/release-manifest.json': rel_manifest_bytes,
    }
    for p_str, b_val in extra_gateway_files.items():
        replacements[f'assets/gateway-release/{p_str}'] = b_val

    # Collect all branded replacement icon & splash PNGs from modified_assets/rebrand_res/res/...
    rebrand_png_count = 0
    rebrand_res_sub = REBRAND_RES_DIR / "res"
    if rebrand_res_sub.is_dir():
        for png_p in sorted(rebrand_res_sub.rglob("*")):
            if png_p.is_file():
                rel_zip = "res/" + png_p.relative_to(rebrand_res_sub).as_posix()
                replacements[rel_zip] = png_p.read_bytes()
                rebrand_png_count += 1
    print(f"[*] Loaded {rebrand_png_count} branded res/ assets from {rebrand_res_sub}")

    # Collect 3 runtime launcher UI assets from modified_assets/hayo_launcher_assets/ -> assets/hayo_ui/ (ZIP_STORED)
    _EXPECTED_LAUNCHER_UI_ASSETS = {
        'launcher_hero_portrait.jpg': (262503, 'd1632876e0dedb63c9ff2465df570b4c30a7d2294d785ea1de4f40a2c1b90b38'),
        'launcher_hero_landscape.jpg': (313124, '438c155285d63c3e1efdfd2ddef24dadbd8f4b09a4d3368f4b4099e0fae25927'),
        'crest_3d.png': (89700, '2f6ccbe9878b488813971cbe6facf6004314a61b8855c9e86c520d4916eb70c5'),
    }
    for ui_name, (exp_sz, exp_sha) in _EXPECTED_LAUNCHER_UI_ASSETS.items():
        ui_path = HAYO_LAUNCHER_ASSETS_DIR / ui_name
        if not ui_path.is_file():
            raise FileNotFoundError(f"Missing v46 launcher runtime asset: {ui_path}")
        ui_bytes = ui_path.read_bytes()
        ui_sha = hashlib.sha256(ui_bytes).hexdigest()
        if len(ui_bytes) != exp_sz or ui_sha != exp_sha:
            raise ValueError(
                f"Launcher runtime asset integrity mismatch for {ui_path}: "
                f"got ({len(ui_bytes)}, {ui_sha}), expected ({exp_sz}, {exp_sha})"
            )
        replacements[f'assets/hayo_ui/{ui_name}'] = ui_bytes
        print(f"[*] Staging assets/hayo_ui/{ui_name} ({len(ui_bytes):,} B, sha256={ui_sha})")

    # Collect all 261 DIY Card Studio v48 files from modified_assets/card_designer_v48/ -> assets/card-designer/**
    if not CARD_DESIGNER_V48_DIR.is_dir():
        raise FileNotFoundError(f"Missing DIY Card Studio v48 directory: {CARD_DESIGNER_V48_DIR}")
    cd_manifest_path = CARD_DESIGNER_V48_DIR / "MANIFEST.json"
    if not cd_manifest_path.is_file():
        raise FileNotFoundError(f"Missing DIY Card Studio v48 MANIFEST.json: {cd_manifest_path}")
    cd_manifest = json.loads(cd_manifest_path.read_text(encoding='utf-8'))
    card_designer_files = {}
    for cd_p in sorted(CARD_DESIGNER_V48_DIR.rglob("*")):
        if cd_p.is_file():
            rel_cd = cd_p.relative_to(CARD_DESIGNER_V48_DIR).as_posix()
            cd_bytes = cd_p.read_bytes()
            card_designer_files[f'assets/card-designer/{rel_cd}'] = cd_bytes
            replacements[f'assets/card-designer/{rel_cd}'] = cd_bytes
    if len(card_designer_files) != 261:
        raise ValueError(f"Expected 261 files in {CARD_DESIGNER_V48_DIR}, found {len(card_designer_files)}")
    # Verify MANIFEST.json parity (bytes + sha256) for all 260 non-manifest files before packing
    if not isinstance(cd_manifest, dict) or len(cd_manifest) != 260:
        raise ValueError(f"Expected 260 entries in card_designer_v48/MANIFEST.json, found {len(cd_manifest)}")
    for cd_rel, cd_meta in cd_manifest.items():
        z_key = f"assets/card-designer/{str(cd_rel).lstrip('/').replace(chr(92), '/')}"
        if z_key not in card_designer_files:
            raise FileNotFoundError(f"MANIFEST.json entry missing on disk: {z_key}")
        got_cd_bytes = card_designer_files[z_key]
        got_cd_sha = hashlib.sha256(got_cd_bytes).hexdigest()
        exp_cd_sz = int(cd_meta['bytes']) if isinstance(cd_meta, dict) else None
        exp_cd_sha = str(cd_meta['sha256']) if isinstance(cd_meta, dict) else str(cd_meta)
        if (exp_cd_sz is not None and len(got_cd_bytes) != exp_cd_sz) or got_cd_sha != exp_cd_sha:
            raise ValueError(
                f"card_designer_v48 mismatch on {cd_rel}: got ({len(got_cd_bytes)}, {got_cd_sha}), "
                f"expected ({exp_cd_sz}, {exp_cd_sha})"
            )
    print(f"[*] Loaded {len(card_designer_files)} verified DIY Card Studio v48 assets (260/260 MANIFEST.json SHA-256 matched)")

    # Collect unified Tier 1 + Tier 2A + Custom Skills + 5-slot ARM64 trampoline Rust arm64-v8a library (ZIP_STORED + 16 KiB aligned!)
    if not HAYO_GATEWAY_SO.is_file():
        raise FileNotFoundError(f"Missing Rust gateway native library: {HAYO_GATEWAY_SO}")
    hayo_gateway_bytes = HAYO_GATEWAY_SO.read_bytes()
    _assert_bytes_hash(
        'libhayo_gateway.so', hayo_gateway_bytes,
        839960, '63633a2144ef6135d9b9443deb6509305bda5e7d543360f1c971885b7db7cc83'
    )
    replacements['lib/arm64-v8a/libhayo_gateway.so'] = hayo_gateway_bytes
    print(f"[*] Staging lib/arm64-v8a/libhayo_gateway.so ({len(hayo_gateway_bytes):,} B, sha256={hashlib.sha256(hayo_gateway_bytes).hexdigest()})")

    # Streamed file replacements (large uncompressed containers: pc0000_mobile_and.pak + Wave 1A pc0010_mobile_and.*)
    file_replacements = {}
    if REBRAND_PC0000_PAK.is_file():
        pc0_h = hashlib.sha256()
        with open(REBRAND_PC0000_PAK, 'rb') as fp_pc0:
            while True:
                buf_pc0 = fp_pc0.read(4 << 20)
                if not buf_pc0:
                    break
                pc0_h.update(buf_pc0)
        file_replacements['assets/pc0000_mobile_and.pak'] = REBRAND_PC0000_PAK
        print(f"[*] Staging rebranded assets/pc0000_mobile_and.pak ({REBRAND_PC0000_PAK.stat().st_size:,} B, sha256={pc0_h.hexdigest()})")
    else:
        print(f"[*] No modified pc0000_mobile_and.pak at {REBRAND_PC0000_PAK}; keeping original entry from {SRC_APK.name}")

    for pc10_ext in ('.pak', '.utoc', '.ucas'):
        pc10_name = f'pc0010_mobile_and{pc10_ext}'
        pc10_path = REBRAND_PC0010_DIR / pc10_name
        if not pc10_path.is_file():
            raise FileNotFoundError(f"Missing Wave 1A pre-Title theme asset: {pc10_path}")
        pc10_h = hashlib.sha256()
        with open(pc10_path, 'rb') as fp_pc10:
            while True:
                buf_pc10 = fp_pc10.read(4 << 20)
                if not buf_pc10:
                    break
                pc10_h.update(buf_pc10)
        file_replacements[f'assets/{pc10_name}'] = pc10_path
        print(f"[*] Staging Wave 1A assets/{pc10_name} ({pc10_path.stat().st_size:,} B, sha256={pc10_h.hexdigest()})")

    t0 = time.time()

    # Stage large intermediate unsigned/aligned APKs in TEMP_ROOT when output volume has < 6 GB free
    OUT_APK.parent.mkdir(parents=True, exist_ok=True)
    out_free_gb = shutil.disk_usage(OUT_APK.parent).free / (1024 ** 3)
    if out_free_gb < 6.0:
        TEMP_ROOT.mkdir(parents=True, exist_ok=True)
        stage_parent = str(TEMP_ROOT)
    else:
        stage_parent = str(OUT_APK.parent)
    with tempfile.TemporaryDirectory(prefix="hayo_apk_stage_", dir=stage_parent) as stage_dir_str:
        stage_dir = Path(stage_dir_str)
        unsigned_apk = stage_dir / (OUT_APK.stem + ".unsigned.apk")
        aligned_apk = stage_dir / (OUT_APK.stem + ".aligned.apk")
        print(f"[*] Staging temp APKs in {stage_dir} (output drive free: {out_free_gb:.2f} GB)")

        with zipfile.ZipFile(SRC_APK, 'r') as zin:
            infolist = zin.infolist()
            total = len(infolist)
            existing_zip_names = {item.filename for item in infolist}

            with zipfile.ZipFile(unsigned_apk, 'w', compression=zipfile.ZIP_DEFLATED) as zout:
                replaced_count = 0
                stripped_cd_count = 0
                for idx, item in enumerate(infolist, 1):
                    if idx % 1500 == 0 or idx == total:
                        print(f"  Processing entries: {idx}/{total} ({idx/total*100:.1f}%)...")

                    if item.filename.startswith('assets/card-designer/') and item.filename not in card_designer_files:
                        stripped_cd_count += 1
                        continue
                    if item.filename in file_replacements:
                        src_fp = file_replacements[item.filename]
                        ct = zipfile.ZIP_STORED if item.compress_type == zipfile.ZIP_STORED else zipfile.ZIP_DEFLATED
                        zout.write(src_fp, arcname=item.filename, compress_type=ct)
                        replaced_count += 1
                    elif item.filename in replacements:
                        data = replacements[item.filename]
                        new_info = zipfile.ZipInfo(item.filename)
                        new_info.date_time = time.localtime()[:6]
                        if item.compress_type == zipfile.ZIP_STORED:
                            new_info.compress_type = zipfile.ZIP_STORED
                        else:
                            new_info.compress_type = zipfile.ZIP_DEFLATED
                        new_info.create_system = item.create_system
                        new_info.external_attr = item.external_attr
                        zout.writestr(new_info, data)
                        replaced_count += 1
                    else:
                        data = zin.read(item.filename)
                        zout.writestr(item, data)

                added_count = 0
                for zip_path, data in replacements.items():
                    if zip_path not in existing_zip_names:
                        new_info = zipfile.ZipInfo(zip_path)
                        new_info.date_time = time.localtime()[:6]
                        if zip_path.endswith('.so') or zip_path.startswith('assets/hayo_ui/'):
                            new_info.compress_type = zipfile.ZIP_STORED
                            new_info.create_system = 3
                            new_info.external_attr = 0o100644 << 16
                        else:
                            new_info.compress_type = zipfile.ZIP_DEFLATED
                        zout.writestr(new_info, data)
                        added_count += 1

        print(f"[1/3] Pack complete in {time.time()-t0:.1f}s. Replaced {replaced_count} components, added {added_count} new files, stripped {stripped_cd_count} stale card-designer files.")
        print(f"  Unsigned APK size: {unsigned_apk.stat().st_size / (1024**3):.2f} GB")

        zipalign = find_sdk_tool("zipalign")
        print(f"[2/3] Aligning APK (4B uncompressed / 16 KiB .so pages) via zipalign -f -P 16 4...")
        try:
            res_al = subprocess.run([str(zipalign), "-f", "-P", "16", "4", str(unsigned_apk), str(aligned_apk)], capture_output=True, text=True)
            if res_al.returncode != 0:
                print("[ERROR]", res_al.stdout, res_al.stderr)
                raise RuntimeError("zipalign failed!")
        finally:
            if unsigned_apk.exists():
                unsigned_apk.unlink()

        print(f"[3/3] Signing APK via Android SDK apksigner...")
        apksigner = find_sdk_tool("apksigner")
        keystore = KEYSTORE_PATH
        if not KEYSTORE_PASS:
            raise RuntimeError("HAYO_KS_PASS environment variable is not set; export your keystore password before signing.")
        sign_env = dict(os.environ)
        sign_env["TEMP"] = str(stage_dir)
        sign_env["TMP"] = str(stage_dir)
        cmd = [
            str(apksigner), "sign",
            "--ks", str(keystore),
            "--ks-pass", f"pass:{KEYSTORE_PASS}",
            "--key-pass", f"pass:{KEYSTORE_PASS}",
        ]
        if KEY_ALIAS:
            cmd.extend(["--ks-key-alias", KEY_ALIAS])
        cmd.extend([
            "--in", str(aligned_apk),
            "--out", str(OUT_APK),
        ])
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, env=sign_env)
            print(res.stdout)
            if res.returncode != 0:
                print("[ERROR]", res.stderr)
                raise RuntimeError("apksigner failed!")
        finally:
            if aligned_apk.exists():
                aligned_apk.unlink()

        # Verify signature & certificates
        cmd_verify = [str(apksigner), "verify", "--verbose", "--print-certs", str(OUT_APK)]
        res_v = subprocess.run(cmd_verify, capture_output=True, text=True, env=sign_env)
        print(res_v.stdout)
        if res_v.returncode != 0:
            print("[ERROR]", res_v.stderr)
            raise RuntimeError("apksigner verification failed!")

        # Verify 4-byte / 16KB page alignment for Android 15/16
        res_za = subprocess.run([str(zipalign), "-c", "-P", "16", "4", str(OUT_APK)], capture_output=True, text=True)
        if res_za.returncode != 0:
            print("[WARN] zipalign -c -P 16 4 failed:", res_za.stdout, res_za.stderr)
            raise RuntimeError("zipalign 16KB page alignment check failed!")
        print("[*] zipalign -c -P 16 4 verified cleanly (exit 0)")

    print(f"=== ALL DONE! Output signed APK: {OUT_APK} ({OUT_APK.stat().st_size:,} B / {OUT_APK.stat().st_size / (1024**3):.2f} GB) ===")

if __name__ == '__main__':
    build()
