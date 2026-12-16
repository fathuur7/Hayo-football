"""
sync_v48_players_and_ibra.py - Repeatable v48 Offline Asset & Database Builder

1. Downloads & AES-GCM decrypts all 12 official Kipas CDN `r151148` Android containers
   (`pc9271..pc9274_mobile_and.{pak,utoc,ucas}`) into `modified_assets/r151148_livedata/`,
   verifies every `.utoc` (IoStore v2 `-==--==--==--==-`), `.pak` (UE4 Pak v11 footer),
   size, and SHA-256 hash, and emits ready-to-paste `version_file.dt880` JSON entries.
2. Fetches all 48 live new players from `https://efhub.com/en/new-players` + per-player pages
   and synthesizes native `Player.bin`, `PlayerVariationDetail.bin`, `PlayerAppearance.bin`,
   `PlayerVariationPrSkill.bin`, `PlayerWeekly.bin`, and `filenameConvTable.csv` records
   directly into `modified_assets/dt870_mobile_and.cpk` (preserving ALL existing players,
   all 18/18 shortened `all_diff.str` custom skills, and all native `r151148` portraits!).
3. Creates & bakes Custom Big Time **Zlatan Ibrahimović — FC Barcelona 29 Nov '09**
   (`89136418985308`, `base_id = 464220`, `pack_id = 283`, face key `56328`, `team_id = 108`,
   `league_id = 119`, `nation_id = 237`, `uniform_number = 9`, Double Booster `[45, 136, 0]`,
   Permanent Form B in `PlayerWeekly.bin`, 7 normal + 3 Show Time signature skills,
   Level 34/34 maxed + Condition A) into `dt870_mobile_and.cpk` and `local-club.sqlite3`.
4. Grants Official Max-Level + Condition A copies of all 49 cards (`48` eFHUB + Zlatan Barça '09)
   into `modified_assets/local-club.sqlite3` (`gameplayers`, `managed_cards`, `player_pool`,
   `careerplan`, `managed_members` Banner `7000`, `agents` Banner `7000`) and updates
   `gateway-backend/tools/player_names.py` (resolved via `GATEWAY_TOOLS_DIR`).
5. Exports compact idempotent `modified_assets/v48_upgrade_grant_payload.json` for `v48-packer`.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import copy
import hashlib
import json
import re
import sqlite3
import ssl
import struct
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

from paths_config import GATEWAY_RELEASE_DIR, GATEWAY_TOOLS_DIR, MODIFIED_ASSETS, PIPELINE_DIR, WORK_DIR

ROOT = WORK_DIR
MOD_DIR = MODIFIED_ASSETS
GW_DIR = GATEWAY_RELEASE_DIR
TOOLS_DIR = GATEWAY_TOOLS_DIR

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(MOD_DIR))
sys.path.insert(0, str(TOOLS_DIR))

import _protected_runtime  # noqa: E402

_protected_runtime.install_root(str(GW_DIR))

import club_store  # noqa: E402
import developed_preview  # noqa: E402
import diy_native  # noqa: E402
import face_editor_backend as feb  # noqa: E402
import kipas_sync  # noqa: E402
import player_skills  # noqa: E402
import player_teams  # noqa: E402
import player_training  # noqa: E402
import recommended_allocation  # noqa: E402

from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes  # noqa: E402

CPK_PATH = MOD_DIR / "dt870_mobile_and.cpk"
DB_PATH = MOD_DIR / "local-club.sqlite3"
PLAYER_NAMES_PATH = TOOLS_DIR / "player_names.py"
R151148_DIR = MOD_DIR / "r151148_livedata"
UPGRADE_PAYLOAD_PATH = MOD_DIR / "v48_upgrade_grant_payload.json"

REQUIRED_16_EFHUB_CIDS = (
    88046292706217,   # Franck Ribéry
    88046292703425,   # Philipp Lahm
    88046292740128,   # Mario Götze
    88046561134183,   # Alex
    106804025554930,  # Alisson Becker
    106804025623648,  # Joško Gvardiol
    106804025634652,  # Moisés Caicedo (Show Time)
    106792482830455,  # Fabinho
    106792482880131,  # Alexander Nübel
    106792482887854,  # İrfan Can Kahveci
    106792482927039,  # Gift Orban
    52906212519008,   # Bruno Fernandes
    52906212591252,   # Nuno Mendes
    52906212600733,   # Nico Schlotterbeck
    52906212601692,   # Moisés Caicedo (POTW)
    52906212605731,   # Gavi
)

# ---------------------------------------------------------------------------
# Verified Native Bitfield, Playing Style, Booster & Skill Tables
# (All cross-checked against shipped dt870_mobile_and.cpk + player_skills.py)
# ---------------------------------------------------------------------------

POS_NAME_TO_CODE = {
    "GK": 0, "CB": 1, "LB": 2, "RB": 3, "DMF": 4, "CMF": 5,
    "LMF": 6, "RMF": 7, "AMF": 8, "LWF": 9, "RWF": 10, "SS": 11, "CF": 12,
}

POS_PROF_BOFFS = {
    0: 414, 1: 584, 2: 318, 3: 592, 4: 594, 5: 510, 6: 588,
    7: 576, 8: 580, 9: 590, 10: 596, 11: 598, 12: 586,
}

EFHUB_STAT_BITFIELDS = {
    "offensiveAwareness": (492, 6, 40),
    "defensiveAwareness": (390, 6, 40),
    "gkAwareness": (466, 6, 40),
    "dribbling": (486, 6, 40),
    "ballControl": (396, 6, 40),
    "tightPossession": (550, 6, 40),
    "finishing": (524, 6, 40),
    "lowPass": (518, 6, 40),
    "loftedPass": (530, 6, 40),
    "heading": (402, 6, 40),
    "ballWinning": (448, 6, 40),
    "aggression": (504, 6, 40),
    "defensiveEngagement": (544, 6, 40),
    "setPieceTaking": (368, 6, 40),
    "curl": (428, 6, 40),
    "gkCatching": (416, 6, 40),
    "gkClearing": (460, 6, 40),
    "gkReflexes": (454, 6, 40),
    "gkReach": (422, 6, 40),
    "speed": (434, 6, 40),
    "physicalContact": (512, 6, 40),
    "balance": (498, 6, 40),
    "kickingPower": (384, 6, 40),
    "acceleration": (480, 6, 40),
    "jump": (408, 6, 40),
    "stamina": (472, 6, 40),
}

ATK_STYLE_MAP = {
    "goal poacher": 1, "adv. striker": 1,
    "dummy runner": 2,
    "fox in the box": 3, "poacher": 3,
    "prolific winger": 4,
    "classic no. 10": 5, "classic no.10": 5,
    "hole player": 6,
    "box-to-box": 7, "box to box": 7,
    "anchor man": 8,
    "extra frontman": 10,
    "attacking full-back": 11, "offensive wingback": 11, "offensive full-back": 11,
    "defensive full-back": 12, "defensive wingback": 12,
    "deep-lying forward": 13, "deep lying forward": 13,
    "creative playmaker": 14,
    "build up": 15,
    "roaming flank": 18,
    "cross specialist": 19,
    "orchestrator": 20,
    "full-back finisher": 21, "wingback finisher": 21,
    "target man": 22,
    "build-up goalkeeper": 34, "build-up gk": 34,
    "long-ball goalkeeper": 35, "long-ball gk": 35,
}

DEF_STYLE_MAP = {
    "the destroyer": 9, "destroyer": 9,
    "offensive goalkeeper": 16,
    "defensive goalkeeper": 17,
    "track back": 23, "press back": 23, "tracking back": 23,
    "frontline pressure": 24, "front line pressure": 24,
    "frontline poacher": 25, "front line poacher": 25, "interception": 25,
    "attack outlet": 26, "attacking outlet": 26, "counter target": 26,
    "all-round defender": 27, "all action defender": 27,
    "pass disruptor": 28,
    "covering": 29, "covering role": 29,
    "high-line master": 30, "high line master": 30,
    "tight marker": 31,
    "deep defender": 32, "defensive line": 32,
    "sweeper keeper": 33,
}

ATK_STYLE_IDS = {1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15, 18, 19, 20, 21, 22, 34, 35}
DEF_STYLE_IDS = {9, 16, 17, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33}

B1_EXACT_MAP = dict(kipas_sync.B1_EXACT_MAP)
B2_EXACT_MAP = dict(kipas_sync.B2_EXACT_MAP)
B2_EXACT_MAP[1220] = 271  # Verified on Petr Čech 88045755829367 (b0=85, b1=271)

# All 46 verified Player.bin normal skill bit offsets (cleared before writing card skills)
ALL_NORMAL_SKILL_BOFFS = (
    351, 647, 665, 611, 620, 603, 679, 673, 624, 677, 653, 666, 641, 651,
    645, 610, 605, 622, 657, 615, 617, 668, 669, 618, 639, 662, 661, 619,
    660, 612, 652, 667, 415, 642, 676, 655, 630, 223, 637, 670, 287, 663,
    613, 674, 606, 636,
)

# Verified eFHUB skill key -> Player.bin bit offset (44 normal skills)
NORMAL_SKILL_TO_BOFF = {
    "scissorsFeint": 665,
    "flipFlap": 611,
    "marseilleTurn": 620, "roulette": 620,
    "sombrero": 603,
    "cutBehindTurn": 679,
    "scotchMove": 673,
    "headingSkill": 624, "heading": 624,
    "longRangeDrive": 677,
    "knuckleShot": 653,
    "acrobaticFinishing": 666, "acrobaticShot": 666,
    "hellTrick": 641, "heelTrick": 641,
    "firstTimeShot": 651,
    "oneTouchPass": 645,
    "weightedPass": 610,
    "pinpointCrossing": 605,
    "outsideCurler": 622,
    "rabona": 657,
    "lowLoftedPass": 615,
    "gkLowPunt": 617,
    "longThrow": 668,
    "gkLongThrow": 669,
    "gamesmanship": 618,
    "manMarking": 639,
    "trackBack": 662,
    "acrobaticClear": 661,
    "captaincy": 619,
    "superSub": 660,
    "fightingSpirit": 612,
    "noLookPass": 652,
    "penaltySpecialist": 667,
    "gkPenaltySaver": 415,
    "chipShotControl": 642,
    "stepOnSkillControl": 676, "soleControl": 676,
    "dippingShot": 655,
    "risingShots": 630, "risingShot": 630,
    "gkHighPunt": 223,
    "interception": 637,
    "doubleTouch": 670,
    "crossOverTurn": 287,
    "longRangeShooting": 663,
    "throughPassing": 613,
    "blocker": 674,
    "aerialSuperiority": 606,
    "slidingTackle": 636,
}

# Verified eFHUB Show Time / Special skill key -> native PlayerVariationPrSkill.bin skill_id (0..73)
# Verified directly against official cards in dt870_mobile_and.cpk + player_skills.py + skill_names.py!
SHOWTIME_PR_SKILL_IDS = {
    "tapFake": 8, "tapTrick": 8,
    "momentumDribbling": 11,
    "accelerationBurst": 12,
    "magneticFeet": 13, "breakthroughDribble": 13,
    "bulletHeader": 16,
    "blitzCurler": 18,
    "lowScreamer": 24,
    "tone": 26, "instantShot": 26,
    "phenomenalFinishing": 30,     # IMPROVISER (param 114) — verified on Zlatan 89136140651034, Endrick, Eto'o
    "willPower": 31,               # AGGRESSIVE_SHOOTER (param 128) — verified on Zlatan 89136140651034, Romário, Tévez
    "blitzCrossing": 36, "edgedCrossing": 36,
    "gameChangingPass": 40,
    "visionaryPass": 41,
    "phenomenalPass": 42, "phenomenalPassing": 42,
    "gkCoaching": 53, "gkDirectDefending": 53,
    "gkAlert": 54,
    "longReachTackle": 62, "physicalTackle": 62,
    "ganges": 63, "strongTackle": 63,
    "fortress": 64,
    "aerialForte": 66, "dfSkyHigh": 66,
    "shadowHunt": 67, "shadowGuardian": 67,
    "attackTrigger": 70, "maestroSignal": 70,
    "attackingSurge": 73, "breakSprint": 73,
}

# Verified eFHUB skill key -> 147-element `parameters` index
SKILL_PARAM_MAP = {
    "scissorsFeint": 70, "doubleTouch": 107, "flipFlap": 71, "marseilleTurn": 72, "roulette": 72,
    "sombrero": 73, "cutBehindTurn": 74, "crossOverTurn": 108, "scotchMove": 75,
    "stepOnSkillControl": 102, "soleControl": 102, "headingSkill": 76, "heading": 76,
    "longRangeDrive": 77, "knuckleShot": 78, "acrobaticFinishing": 79, "acrobaticShot": 79,
    "hellTrick": 80, "heelTrick": 80, "firstTimeShot": 81, "chipShotControl": 101,
    "dippingShot": 103, "risingShots": 104, "risingShot": 104, "longRangeShooting": 109,
    "oneTouchPass": 82, "weightedPass": 83, "pinpointCrossing": 84, "outsideCurler": 85,
    "rabona": 86, "lowLoftedPass": 87, "noLookPass": 98, "throughPassing": 110,
    "gkLowPunt": 88, "gkLongThrow": 90, "gkPenaltySaver": 100, "gkHighPunt": 105,
    "longThrow": 89, "gamesmanship": 91, "manMarking": 92, "trackBack": 93,
    "acrobaticClear": 94, "captaincy": 95, "superSub": 96, "fightingSpirit": 97,
    "penaltySpecialist": 99, "interception": 106, "blocker": 111, "aerialSuperiority": 112,
    "slidingTackle": 113,
    # Show Time / Special skills mapped identically to player_skills.PARAMETER_BY_SKILL
    "phenomenalFinishing": 114,
    "fortress": 115,
    "momentumDribbling": 116,
    "gameChangingPass": 117,
    "visionaryPass": 118,
    "blitzCrossing": 119, "edgedCrossing": 119,
    "blitzCurler": 120,
    "bulletHeader": 121,
    "phenomenalPass": 122, "phenomenalPassing": 122,
    "aerialForte": 123, "dfSkyHigh": 123,
    "accelerationBurst": 124,
    "longReachTackle": 125, "physicalTackle": 125,
    "gkCoaching": 126, "gkDirectDefending": 126,
    "lowScreamer": 127,
    "willPower": 128,
    "gkAlert": 129,
    "magneticFeet": 130, "breakthroughDribble": 130,
    "attackTrigger": 131, "maestroSignal": 131,
    "shadowHunt": 132, "shadowGuardian": 132,
    "attackingSurge": 133, "breakSprint": 133,
    "tone": 134, "instantShot": 134,
    "tapFake": 135, "tapTrick": 135,
    "springCut": 136,
    "ganges": 137, "strongTackle": 137,
}

INV_SKILL_PARAM = {}
for _k, _v in SKILL_PARAM_MAP.items():
    INV_SKILL_PARAM.setdefault(_v, _k)

# ---------------------------------------------------------------------------
# Custom Big Time Zlatan Ibrahimović — FC Barcelona 29 Nov '09 Specification
# ---------------------------------------------------------------------------

IBRA_BARCA_09 = {
    "cid": 89136418985308,          # base_id = 464220 (& 0xFFFFF), pack_id = 283 ((>> 28) & 0xFFF)
    "template_cid": 89136140651034, # Real Big Time Zlatan AC Milan '10 (base_id=2586: callname, body, 5-lang names)
    "face_key": "56328",            # filenameConvTable.csv -> 56328_ (matching 56324..56327 MU '08 series)
    "full_name": "Zlatan Ibrahimović",
    "team_id": 108,                 # FC Barcelona
    "team_name": "FC Barcelona",
    "league_id": 119,               # Spanish League
    "nation_id": 237,               # Sweden
    "uniform_number": 9,
    "pos_name": "CF",
    "pos": 12,
    "profs": {12: 2, 11: 2},        # Full familiarity at CF (12) and SS (11)
    "age": 28,
    "height": 195,
    "weight": 95,
    "left_foot": 0,                 # Strong Right Foot
    "wf_usage": 3,                  # Very High
    "wf_acc": 3,                    # Very High
    "form": 2,                      # Unwavering
    "default_rarity": 4,            # 5-star Big Time
    "level_cap": 34,                # Level 34/34 Maxed (66 progression points)
    "boosters": (45, 136),          # Double Booster: Striker's Instinct (45) + Agility (136)
    "styles": (1, 0),               # Goal Poacher (1)
    "pack_label": b"Big Time FC Barcelona 29 Nov '09",
    "boot_id": 52,                  # Authentic Zlatan boot ID from 89136140651034
    "overall_base": 102,
    # 7 Normal Signature Skills in Player.bin + 3 Show Time PrSkills = 10 Signature Skills:
    # Acrobatic Finishing, First-time Shot, Long-range Shooting, Long-range Curler,
    # One-touch Pass, Aerial Superiority, Fighting Spirit
    "normal_skills": [
        "acrobaticFinishing",
        "firstTimeShot",
        "longRangeShooting",
        "longRangeDrive",
        "oneTouchPass",
        "aerialSuperiority",
        "fightingSpirit",
    ],
    # Phenomenal Finishing (30 / IMPROVISER / param 114),
    # Bullet Header (16 / BULLET_HEADER / param 121),
    # Willpower (31 / AGGRESSIVE_SHOOTER / param 128)
    "pr_skills": (30, 16, 31),
    # Lv.1 Base Stats engineered so recommended_allocation(budget=66) at Lv.34 hits:
    # Finishing 98, Kicking Power 99, Physical Contact 96, Ball Control 95, Tight Possession 93,
    # Curl 92, Offensive Awareness 96, Heading 92, Jump 90, Acceleration 88, Speed 90,
    # Stamina 88, Balance 87, Low/Lofted Pass 86, Dribbling 91 (base OVR 102 -> squad OVR ~108-112)
    "base_stats": {
        "offensiveAwareness": 84,
        "defensiveAwareness": 45,
        "gkAwareness": 40,
        "dribbling": 87,
        "ballControl": 91,
        "tightPossession": 89,
        "finishing": 87,
        "lowPass": 85,
        "loftedPass": 85,
        "heading": 88,
        "ballWinning": 46,
        "aggression": 62,
        "defensiveEngagement": 48,
        "setPieceTaking": 83,
        "curl": 81,
        "gkCatching": 40,
        "gkClearing": 40,
        "gkReflexes": 40,
        "gkReach": 40,
        "speed": 82,
        "physicalContact": 92,
        "balance": 75,
        "kickingPower": 91,
        "acceleration": 76,
        "jump": 86,
        "stamina": 80,
    },
}


def _ssl_ctx() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _set_bits(bits: int, boff: int, width: int, val: int) -> int:
    mask = (1 << width) - 1
    return (bits & ~(mask << boff)) | ((int(val) & mask) << boff)


def _map_boosters(cid: int, eb1: int, eb2: int) -> tuple[int, int]:
    s_cid = str(cid)
    b0 = 0
    if eb1 in B1_EXACT_MAP:
        b0 = B1_EXACT_MAP[eb1]
    elif 1001 <= eb1 <= 1140:
        b0 = eb1 - 1000
    elif 1141 <= eb1 <= 1189:
        b0 = eb1 - 994
    elif 1190 <= eb1 <= 1205:
        b0 = eb1 - 993
    elif eb1 > 0:
        b0 = max(1, min(254, eb1 - 1000))

    b1 = 0
    if eb2 in B2_EXACT_MAP:
        b1 = B2_EXACT_MAP[eb2]
    elif eb2 >= 1200:
        b1 = max(249, min(285, 249 + int(round((eb2 - 1203) * 1.25))))
    elif b0 > 0 and s_cid.startswith(("8804", "8913", "1067", "1068")):
        b1 = 136
    return int(b0), int(b1)


def _load_ue4_aes_key() -> bytes:
    """Read verified UE4 IoStore AES-256-ECB key from build_hayo_pc9271_theme.py (read-only)."""
    src = (PIPELINE_DIR / "build_hayo_pc9271_theme.py").read_text(encoding="utf-8")
    m = re.search(r"bytes\.fromhex\(\s*(['\"0-9a-fA-F\s\+]+)\)", src)
    if not m:
        raise RuntimeError("Could not locate UE4 AES key in build_hayo_pc9271_theme.py")
    key = bytes.fromhex("".join(re.findall(r"[0-9a-fA-F]{8,}", m.group(1))))
    if len(key) != 32:
        raise RuntimeError(f"Invalid UE4 AES key length: {len(key)}")
    return key


def _decrypt_utoc_dir_index(utoc: bytes, aes_key: bytes) -> bytes:
    if len(utoc) < 144 or utoc[:16] != b"-==--==--==--==-":
        raise ValueError("Invalid IoStore .utoc magic")
    ver, hdr_sz, n_ent, n_blk, blk_sz, n_cm, cm_len, _cblk_sz, dir_sz, _part_cnt, _cid = struct.unpack_from(
        "<B3xIIIIIIIIIQ", utoc, 16
    )
    if ver != 2:
        raise ValueError(f"Unexpected IoStore .utoc version: {ver}")
    flags = utoc[80]
    off = hdr_sz + n_ent * 12 + n_ent * 10 + n_blk * blk_sz + n_cm * cm_len
    if flags & 0x04:
        sig_sz = struct.unpack_from("<I", utoc, off)[0]
        off += 4 + sig_sz * 2 + n_blk * 20
    dir_raw = utoc[off : off + dir_sz]
    if flags & 0x02:
        dec = Cipher(algorithms.AES(aes_key), modes.ECB()).decryptor()
        return dec.update(dir_raw) + dec.finalize()
    return dir_raw


# ---------------------------------------------------------------------------
# Step 1: Download, Decrypt & Verify Official Kipas CDN r151148 pc9271..pc9274
# ---------------------------------------------------------------------------

def sync_r151148_cdn() -> tuple[list[dict[str, Any]], list[dict[str, Any]], set[str]]:
    print("\n=== [1/5] Downloading, Decrypting & Verifying Official Kipas CDN r151148 (pc9271..pc9274) ===")
    R151148_DIR.mkdir(parents=True, exist_ok=True)
    sa = kipas_sync.fetch_server_assets()
    r151148_files = sorted(
        (
            f for f in (sa.get("files") or [])
            if "/r151148/" in str(f.get("path") or "")
            and re.search(r"pc927[1-4]_mobile_and\.(pak|utoc|ucas)$", str(f.get("path") or ""))
        ),
        key=lambda x: x["path"],
    )
    if len(r151148_files) != 12:
        raise RuntimeError(f"Expected 12 r151148 Android files, found {len(r151148_files)}")

    path_by_name: dict[str, str] = {}
    for entry in r151148_files:
        rel_path = str(entry["path"])
        fname = rel_path.rsplit("/", 1)[-1]
        exp_sz = int(entry["size"])
        exp_sha = str(entry["sha256"]).lower()
        path_by_name[fname] = rel_path
        dst = R151148_DIR / fname

        if dst.exists() and dst.stat().st_size == exp_sz:
            cur_sha = hashlib.sha256(dst.read_bytes()).hexdigest().lower()
            if cur_sha == exp_sha:
                print(f"  [VERIFIED] {fname:24s} {exp_sz:10,d} B  sha256={exp_sha}")
                continue

        url = f"{kipas_sync.PROTECTED_URL_PREFIX}/{rel_path}"
        req = urllib.request.Request(url, headers={"User-Agent": "KipasAssets"})
        with urllib.request.urlopen(req, timeout=180, context=_ssl_ctx()) as resp:
            enc = resp.read()
        dec = kipas_sync.decrypt_kfa(enc, rel_path)
        got_sha = hashlib.sha256(dec).hexdigest().lower()
        if len(dec) != exp_sz or got_sha != exp_sha:
            raise RuntimeError(f"Hash/size mismatch for {fname}: got ({len(dec)}, {got_sha}) != ({exp_sz}, {exp_sha})")
        tmp = dst.with_name(dst.name + ".tmp")
        tmp.write_bytes(dec)
        tmp.replace(dst)
        print(f"  [DECRYPT]  {fname:24s} {exp_sz:10,d} B  sha256={got_sha}")

    # Verify every .pak footer (UE4 Pak v11), every .utoc header (IoStore v2), and collect real assets!
    aes_key = _load_ue4_aes_key()
    native_assets: set[str] = set()
    dt880_entries: list[dict[str, Any]] = []
    livedata_entries: list[dict[str, Any]] = []

    for pc in ("pc9271", "pc9272", "pc9273", "pc9274"):
        pak_p = R151148_DIR / f"{pc}_mobile_and.pak"
        ucas_p = R151148_DIR / f"{pc}_mobile_and.ucas"
        utoc_p = R151148_DIR / f"{pc}_mobile_and.utoc"
        pak_b = pak_p.read_bytes()
        ucas_b = ucas_p.read_bytes()
        utoc_b = utoc_p.read_bytes()

        mpos = pak_b.rfind(b"\xe1\x12\x6f\x5a")
        if mpos == -1:
            raise RuntimeError(f"{pak_p.name}: missing UE4 Pak magic 0x5A6F12E1")
        pver, idx_off, idx_sz = struct.unpack_from("<IQQ", pak_b, mpos + 4)
        if pver != 11 or idx_off + idx_sz > len(pak_b):
            raise RuntimeError(f"{pak_p.name}: invalid Pak v11 footer (ver={pver}, idx={idx_off}+{idx_sz})")

        if utoc_b[:16] != b"-==--==--==--==-":
            raise RuntimeError(f"{utoc_p.name}: invalid IoStore magic")
        uver, hdr_sz, n_ent = struct.unpack_from("<B3xII", utoc_b, 16)
        if uver != 2 or hdr_sz != 144:
            raise RuntimeError(f"{utoc_p.name}: unexpected IoStore header (ver={uver}, hdr={hdr_sz})")

        dir_plain = _decrypt_utoc_dir_index(utoc_b, aes_key)
        for m in re.findall(rb"[A-Za-z0-9_.-]+\.uasset", dir_plain):
            native_assets.add(m.decode("ascii", "replace"))

        pak_sha = hashlib.sha256(pak_b).hexdigest()
        ucas_sha = hashlib.sha256(ucas_b).hexdigest()
        utoc_sha = hashlib.sha256(utoc_b).hexdigest()

        dt880_entries.append({
            "name": pc,
            "hash": pak_sha,
            "hashFileSize": len(pak_b),
            "ucas": ucas_sha,
            "ucasFileSize": len(ucas_b),
            "utoc": utoc_sha,
            "utocFileSize": len(utoc_b),
        })
        for fpath in (pak_p, ucas_p, utoc_p):
            rel_p = path_by_name[fpath.name]
            livedata_entries.append({
                "name": fpath.name,
                "size": fpath.stat().st_size,
                "url": f"https://d1ln4m3c7n87ju.cloudfront.net/{rel_p}",
            })
        print(
            f"  [HEADER OK] {pc}: Pak v{pver} ({len(pak_b):,} B, idx@{idx_off}+{idx_sz}) | "
            f"IoStore v{uver} ({len(utoc_b):,} B, {n_ent} chunks) | UCAS ({len(ucas_b):,} B)"
        )

    # Also include existing pc9263..pc9270 assets for completeness
    for old_pc in range(9263, 9271):
        uf = MOD_DIR / f"pc{old_pc}_mobile_and.utoc"
        if uf.exists():
            try:
                dir_plain = _decrypt_utoc_dir_index(uf.read_bytes(), aes_key)
                for m in re.findall(rb"[A-Za-z0-9_.-]+\.uasset", dir_plain):
                    native_assets.add(m.decode("ascii", "replace"))
            except Exception:
                pass

    print(f"  Total verified native .uasset names across pc9263..pc9274: {len(native_assets):,}")
    return dt880_entries, livedata_entries, native_assets


# ---------------------------------------------------------------------------
# Step 2: Fetch All 48 Live eFHUB New Players
# ---------------------------------------------------------------------------

def _fetch_rich_efhub_profile(cid: int) -> dict[str, Any] | None:
    url = kipas_sync.EFHUB_PLAYER_URL_FMT.format(cid=cid)
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (Linux; Android 14) Chrome/126.0.0.0 Mobile Safari/537.36"},
    )
    q = chr(34)
    for _attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=12, context=_ssl_ctx()) as resp:
                html = resp.read().decode("utf-8", errors="ignore")
            clean = html.replace(chr(92) + q, q)
            m_bs = re.search(r"baseStats" + q + r":(\{[^\}]+\})", clean)
            m_sk = re.search(r"playerSkills" + q + r":(\[[^\]]*\])", clean)
            m_pl = re.search(
                r"player" + q + r":(\{" + q + r"id" + q + r":" + q + str(cid) + r".*?levelCap" + q + r":\d+\})",
                clean,
            )
            m_ap = re.search(r"additionalPositions" + q + r":(\[[^\]]*\])", clean)
            if not m_bs or not m_pl:
                time.sleep(0.4)
                continue
            bs = json.loads(m_bs.group(1))
            sk = json.loads(m_sk.group(1)) if m_sk else []
            pl = json.loads(m_pl.group(1))
            ap = json.loads(m_ap.group(1)) if m_ap else []
            age = int(pl.get("age") or 24)
            ovr = int(pl.get("overallRating") or 82)
            raw_cap = int(pl.get("levelCap") or 1)
            s_cid = str(cid)
            if raw_cap > 1:
                calc_cap = raw_cap
            elif s_cid.startswith(("528", "529")) or ovr >= 89:
                calc_cap = 1
            else:
                calc_cap = max(28, min(39, int(round(33 - (age - 24) * 0.5 + (84 - max(75, ovr)) * 0.8))))
            return {
                "card_id": cid,
                "name": str(pl.get("name") or f"Player {cid}"),
                "nameJa": str(pl.get("nameJa") or pl.get("name") or ""),
                "nameZh": str(pl.get("nameZh") or pl.get("name") or ""),
                "position": str(pl.get("position") or "CF"),
                "additionalPositions": ap if isinstance(ap, list) else [],
                "levelCap": calc_cap,
                "boostId": int(pl.get("boostId") or 0),
                "boostId2": int(pl.get("boostId2") or 0),
                "skills": sk,
                "overallRating": ovr,
                "weakFootAccuracy": int(pl.get("weakFootAccuracy") if pl.get("weakFootAccuracy") is not None else 2),
                "weakFootUsage": int(pl.get("weakFootUsage") if pl.get("weakFootUsage") is not None else 2),
                "preferredFoot": 1 if str(pl.get("preferredFoot") or "").lower().startswith("l") else 0,
                "form": int(pl.get("form") if pl.get("form") is not None else 2),
                "condition": int(pl.get("condition") if pl.get("condition") is not None else 4),
                "age": age,
                "height": int(pl.get("height") or 180),
                "weight": int(pl.get("weight") or 75),
                "playingStyle": str(pl.get("playingStyle") or ""),
                "playingStyleDefensive": str(pl.get("playingStyleDefensive") or ""),
                "baseStats": bs,
                "teamId": int(pl.get("teamId") or 109),
                "team": str(pl.get("team") or ""),
                "leagueId": int(pl.get("leagueId") or 0),
                "countryId": int(pl.get("countryId") or 0),
                "playerModel": pl.get("playerModel") if isinstance(pl.get("playerModel"), dict) else {},
            }
        except Exception:
            time.sleep(0.5)
    return None


def fetch_48_efhub_profiles(cache_path: Path | None = None) -> tuple[list[int], dict[int, dict[str, Any]]]:
    print("\n=== [2/5] Fetching ALL 48 Live New Players from efhub.com ===")
    if cache_path is not None and cache_path.exists():
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        ids48 = [int(k) for k in raw.keys()][:48]
        profiles = {int(k): v for k, v in raw.items()}
        print(f"  Loaded {len(ids48)} cached profiles from {cache_path}")
    else:
        ids48 = kipas_sync.fetch_efhub_new_player_ids(max_cards=48)
        if len(ids48) != 48:
            raise RuntimeError(f"Expected 48 eFHUB IDs, got {len(ids48)}")
        profiles = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
            fmap = {ex.submit(_fetch_rich_efhub_profile, cid): cid for cid in ids48}
            for fut in concurrent.futures.as_completed(fmap):
                cid = fmap[fut]
                prof = fut.result()
                if prof is None:
                    raise RuntimeError(f"Failed to fetch eFHUB profile for {cid}")
                profiles[cid] = prof
        if cache_path is not None:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(
                json.dumps({str(c): profiles[c] for c in ids48}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        print(f"  Fetched {len(profiles)}/48 live eFHUB profiles cleanly.")

    missing_req = [c for c in REQUIRED_16_EFHUB_CIDS if c not in profiles]
    if missing_req:
        raise RuntimeError(f"Missing required headline eFHUB IDs: {missing_req}")
    print("  Verified all 16 headline eFHUB cards + 32 remaining cards = 48/48 present.")
    return ids48, profiles


# ---------------------------------------------------------------------------
# Step 3: Patch dt870_mobile_and.cpk (48 eFHUB + Custom Big Time Zlatan Barça '09)
# ---------------------------------------------------------------------------

def _encode_name_slots_5(name_en: str, name_ja: str, name_zh: str, tail7: bytes) -> bytes:
    shirt = name_en.upper()[:60]
    slots = (
        (name_ja or name_en)[:60].encode("utf-8", errors="ignore"),
        shirt.encode("utf-8", errors="ignore"),
        (name_zh or name_en)[:60].encode("utf-8", errors="ignore"),
        shirt.encode("utf-8", errors="ignore"),
        name_en[:60].encode("utf-8", errors="ignore"),
    )
    out = bytearray()
    for sb in slots:
        out.extend(sb + b"\x00" * (61 - len(sb)))
    out.extend(tail7[:7] if len(tail7) >= 7 else tail7.ljust(7, b"\x00"))
    if len(out) != 312:
        raise AssertionError(f"Name block length {len(out)} != 312")
    return bytes(out)


def _card_family(cid: int) -> str:
    s = str(cid)
    if s.startswith("8913"):
        return "bigtime"
    if s.startswith("8804"):
        return "epic"
    if s.startswith(("1067", "1068")):
        return "showtime"
    if s.startswith(("528", "529")):
        return "potw"
    return "highlight"


def _apply_player_model_to_app(app_bytes: bytes, pm: dict[str, Any]) -> bytes:
    if not pm:
        return app_bytes
    fields = {}
    keymap = {
        "neckLength": "neck_length",
        "neckSize": "neck_size",
        "shoulderHeight": "shoulder_height",
        "shoulderWidth": "shoulder_width",
        "chestMeasurement": "chest_measurement",
        "waistSize": "waist_size",
        "armSize": "arm_size",
        "armLength": "arm_length",
        "thighSize": "thigh_size",
        "calfSize": "calf_size",
        "legLength": "leg_length",
    }
    for ek, fk in keymap.items():
        if ek in pm and pm[ek] is not None:
            fields[fk] = max(0, min(15, int(pm[ek])))
    return feb.encode_appearance_fields(app_bytes, fields) if fields else app_bytes


def patch_dt870_cpk(
    ids48: list[int],
    profiles: dict[int, dict[str, Any]],
    native_assets: set[str],
) -> tuple[diy_native.Native, int, str]:
    print("\n=== [3/5] Synthesizing 48 eFHUB Players + Big Time Zlatan Barça '09 into dt870_mobile_and.cpk ===")
    orig_bytes = CPK_PATH.read_bytes()
    nat = diy_native.Native(orig_bytes)

    players = dict(nat.players)
    versions = dict(nat.variations)
    appearance = dict(nat.appearances)

    pr_plain_orig, _ = diy_native.decode_wesys(nat.packed["common/etc/pesdb/PlayerVariationPrSkill.bin"])
    pr_records: dict[int, bytes] = {
        struct.unpack_from("<Q", pr_plain_orig, off)[0]: pr_plain_orig[off : off + 16]
        for off in range(0, len(pr_plain_orig) - 15, 16)
    }

    wk_plain_orig, _ = diy_native.decode_wesys(nat.packed["common/etc/pesdb/PlayerWeekly.bin"])
    wk_records: dict[int, bytes] = {}
    max_wk_idx = 0
    for off in range(0, len(wk_plain_orig) - 15, 16):
        k_cid, k_idx, _k_cond = struct.unpack_from("<QII", wk_plain_orig, off)
        wk_records[k_cid] = wk_plain_orig[off : off + 16]
        if k_idx > max_wk_idx:
            max_wk_idx = k_idx

    bt_plain_orig, _ = diy_native.decode_wesys(nat.packed["common/etc/appearance/BootsList.bin"])
    bt_records: dict[int, bytes] = {
        struct.unpack_from("<Q", bt_plain_orig, off)[0]: bt_plain_orig[off : off + 16]
        for off in range(0, len(bt_plain_orig) - 15, 16)
    }

    bg_donors = {
        "bigtime": 89136140651034,
        "epic": 88046292831706,
        "showtime": 106735843043104,
        "highlight": 105850005992818,
        "potw": 52897354245920,
    }
    for fam, dcid in bg_donors.items():
        if dcid not in players:
            raise RuntimeError(f"Missing bg_donor {dcid} for family {fam}")

    # Collect existing filenameConvTable.csv lines cleanly (key -> line)
    orig_names_text = nat.plain[diy_native.NAMES].decode("utf-8", errors="replace")
    orig_lines = [ln for ln in orig_names_text.splitlines() if ln.strip()]
    existing_keys = {ln.split(",", 1)[0].strip() for ln in orig_lines if "," in ln}
    alias_updates: dict[str, str] = {}  # key -> "key,target"

    # A. Synthesize all 48 new live eFHUB players
    for cid in ids48:
        prof = profiles[cid]
        fam = _card_family(cid)
        base_id = cid & 0x3FFFF
        same_player_cands = sorted(k for k in nat.players if (k & 0x3FFFF) == base_id and k != cid)
        if same_player_cands:
            tmpl_cid = same_player_cands[-1]
            has_same_player = True
        else:
            tmpl_cid = bg_donors[fam]
            has_same_player = False

        tmpl_pb = nat.players[tmpl_cid]
        bits = int.from_bytes(tmpl_pb[:88], "little")
        donor_bits = int.from_bytes(nat.players[bg_donors[fam]][:88], "little")

        # Card family header bits (u64[8] bits 560..575 including rarity)
        bits = _set_bits(bits, 560, 16, (donor_bits >> 560) & 0xFFFF)
        bits = _set_bits(bits, 64, 64, cid)
        bits = _set_bits(bits, 128, 16, int(prof["teamId"]))
        if int(prof.get("countryId") or 0) > 0:
            bits = _set_bits(bits, 329, 9, int(prof["countryId"]))

        b0, b1 = _map_boosters(cid, int(prof["boostId"]), int(prof["boostId2"]))
        bits = _set_bits(bits, 308, 8, b0)
        bits = _set_bits(bits, 288, 10, b1)

        atk_str = str(prof.get("playingStyle") or "").strip().lower()
        def_str = str(prof.get("playingStyleDefensive") or "").strip().lower()
        s1 = ATK_STYLE_MAP.get(atk_str, 0) if atk_str and atk_str != "$undefined" else 0
        s2 = DEF_STYLE_MAP.get(def_str, 0) if def_str and def_str != "$undefined" else 0
        # If an old-style card has a defensive style stored in playingStyle (e.g. Destroyer / Offensive GK)
        if s1 == 0 and atk_str in DEF_STYLE_MAP:
            s2 = DEF_STYLE_MAP[atk_str]
        bits = _set_bits(bits, 374, 6, s1)
        bits = _set_bits(bits, 440, 6, s2)

        pos_code = POS_NAME_TO_CODE.get(str(prof["position"]).upper(), 12)
        bits = _set_bits(bits, 556, 4, pos_code)
        # Write exact primary + additional position proficiencies from eFHUB
        for p_boff in POS_PROF_BOFFS.values():
            bits = _set_bits(bits, p_boff, 2, 0)
        bits = _set_bits(bits, POS_PROF_BOFFS[pos_code], 2, 2)
        for ap in prof.get("additionalPositions") or []:
            if isinstance(ap, dict):
                ap_code = POS_NAME_TO_CODE.get(str(ap.get("position") or "").upper())
                ap_fam = max(0, min(2, int(ap.get("familiarity") or 0)))
                if ap_code is not None and ap_fam > 0:
                    bits = _set_bits(bits, POS_PROF_BOFFS[ap_code], 2, ap_fam)

        bs = prof.get("baseStats") or {}
        for stat_k, (boff, width, bias) in EFHUB_STAT_BITFIELDS.items():
            if stat_k in bs:
                raw_v = max(0, min((1 << width) - 1, int(bs[stat_k]) - bias))
                bits = _set_bits(bits, boff, width, raw_v)

        bits = _set_bits(bits, 536, 5, max(5, min(31, int(prof["age"]) - 10)))
        bits = _set_bits(bits, 248, 6, max(0, min(63, int(prof["height"]) - 164)))
        bits = _set_bits(bits, 280, 7, max(0, min(127, int(prof["weight"]) - 30)))
        bits = _set_bits(bits, 654, 1, int(prof["preferredFoot"]))
        bits = _set_bits(bits, 478, 2, max(0, min(3, int(prof["weakFootUsage"]))))
        bits = _set_bits(bits, 578, 2, max(0, min(3, int(prof["weakFootAccuracy"]))))
        bits = _set_bits(bits, 542, 2, max(0, min(2, int(prof["form"]))))

        # Clear all 46 normal skill bits and set exact normal skills from eFHUB
        for clr_boff in ALL_NORMAL_SKILL_BOFFS:
            bits = _set_bits(bits, clr_boff, 1, 0)
        for sk_name in prof.get("skills") or []:
            if sk_name in NORMAL_SKILL_TO_BOFF:
                bits = _set_bits(bits, NORMAL_SKILL_TO_BOFF[sk_name], 1, 1)

        if has_same_player:
            name_tail = tmpl_pb[88:]
        else:
            name_tail = _encode_name_slots_5(prof["name"], prof.get("nameJa", ""), prof.get("nameZh", ""), tmpl_pb[393:])
        players[cid] = bits.to_bytes(88, "little") + name_tail

        var_rec = bytearray(168)
        struct.pack_into("<Q", var_rec, 0, cid)
        pack_label = b"eFHUB Live Update r151148"
        var_rec[12 : 12 + len(pack_label)] = pack_label
        versions[cid] = bytes(var_rec)

        app_src = nat.appearances.get(tmpl_cid) or nat.appearances.get(base_id) or next(iter(nat.appearances.values()))
        new_app = struct.pack("<Q", cid) + app_src[8:]
        if not has_same_player:
            # New base_id (e.g. Alex 88046561134183 -> SK_1639ep00v0319_Face in pc9271): apply exact body proportions
            new_app = _apply_player_model_to_app(new_app, prof.get("playerModel") or {})
            if cid == 88046561134183:
                new_app = feb.encode_appearance_fields(
                    new_app, {"skin_color": 3, "eye_color": 1, "hair_color_rgb6": [6, 4, 3]}
                )
        appearance[cid] = new_app

        # Verified native Show Time PrSkill record (up to 3 slots, 74 = EMPTY)
        pr_sids: list[int] = []
        for sk_name in prof.get("skills") or []:
            if sk_name in SHOWTIME_PR_SKILL_IDS:
                sid = SHOWTIME_PR_SKILL_IDS[sk_name]
                if sid not in pr_sids and len(pr_sids) < 3:
                    pr_sids.append(sid)
        while len(pr_sids) < 3:
            pr_sids.append(74)
        packed_sk = (pr_sids[0] & 0x7F) | ((pr_sids[1] & 0x7F) << 7) | ((pr_sids[2] & 0x7F) << 14)
        pr_records[cid] = struct.pack("<QII", cid, packed_sk, 0)

        # Permanent Form B in PlayerWeekly.bin for new Epics (8804*) matching 242/244 official Epics
        if fam == "epic" and cid not in wk_records:
            max_wk_idx += 1
            wk_records[cid] = struct.pack("<QII", cid, max_wk_idx, 3)

        # Preserve boots from template player if available
        if tmpl_cid in bt_records and cid not in bt_records:
            bt_id = struct.unpack_from("<I", bt_records[tmpl_cid], 8)[0]
            bt_records[cid] = struct.pack("<QII", cid, bt_id, 0)

        # Pack background f02 aliases ONLY where missing from r151148 pc9271..pc9274!
        # NEVER override {cid}_ / {cid}_l when native portraits exist in r151148 pc9273/pc9274!
        pack_num = (cid >> 28) & 0xFFF
        if fam == "showtime":
            for sfx, tgt in (("f02", "0601_493_f02"),):
                key = f"0601_{pack_num}_{sfx}"
                if f"{key}.uasset" not in native_assets and key not in existing_keys:
                    alias_updates[key] = f"{key},{tgt}"
        elif fam == "epic":
            key = f"0500_{pack_num}_f02"
            if f"{key}.uasset" not in native_assets and key not in existing_keys:
                alias_updates[key] = f"{key},0500_316_f02"

        # Only add portrait fallback if native asset truly absent (all 48 small & 37/37 non-POTW large are in pc9273/74!)
        if f"{cid}_.uasset" not in native_assets and f"{cid}_" not in existing_keys:
            alias_updates[f"{cid}_"] = f"{cid}_,{tmpl_cid}_"
        if fam != "potw" and f"{cid}_l.uasset" not in native_assets and f"{cid}_l" not in existing_keys:
            tgt_l = f"{tmpl_cid}_" if tmpl_cid < 1000000 else f"{tmpl_cid}_l"
            alias_updates[f"{cid}_l"] = f"{cid}_l,{tgt_l}"

    # B. Create & Bake Custom Big Time Zlatan Ibrahimović — FC Barcelona 29 Nov '09 (89136418985308)
    iz = IBRA_BARCA_09
    iz_cid = iz["cid"]
    iz_tmpl = nat.players[iz["template_cid"]]
    bits = int.from_bytes(iz_tmpl[:88], "little")
    # Preserves authentic Zlatan 2586 commentary/callname fields (u32[0], u32[5]=0x513463c6, u32[6]=0x28000000)
    # and all 5 localized name slots from 89136140651034!
    bits = _set_bits(bits, 64, 64, iz_cid)                  # CID 89136418985308 (pack_id=283 -> 0501_283 Big Time frame)
    bits = _set_bits(bits, 128, 16, iz["team_id"])          # 108 = FC Barcelona
    bits = _set_bits(bits, 329, 9, iz["nation_id"])         # 237 = Sweden
    bits = _set_bits(bits, 566, 3, iz["default_rarity"])    # 4 = 5-star Big Time rarity
    bits = _set_bits(bits, 308, 8, iz["boosters"][0])       # 45 = Striker's Instinct
    bits = _set_bits(bits, 288, 10, iz["boosters"][1])      # 136 = Agility
    bits = _set_bits(bits, 374, 6, iz["styles"][0])         # 1 = Goal Poacher
    bits = _set_bits(bits, 440, 6, iz["styles"][1])         # 0
    bits = _set_bits(bits, 556, 4, iz["pos"])               # 12 = CF
    for p_boff in POS_PROF_BOFFS.values():
        bits = _set_bits(bits, p_boff, 2, 0)
    for p_code, p_val in iz["profs"].items():
        bits = _set_bits(bits, POS_PROF_BOFFS[p_code], 2, p_val)

    bits = _set_bits(bits, 536, 5, iz["age"] - 10)          # 28
    bits = _set_bits(bits, 248, 6, iz["height"] - 164)      # 195 cm
    bits = _set_bits(bits, 280, 7, iz["weight"] - 30)       # 95 kg (7-bit field, bias=30)
    bits = _set_bits(bits, 654, 1, iz["left_foot"])         # 0 = Right Foot
    bits = _set_bits(bits, 478, 2, iz["wf_usage"])          # 3 = Very High
    bits = _set_bits(bits, 578, 2, iz["wf_acc"])            # 3 = Very High
    bits = _set_bits(bits, 542, 2, iz["form"])              # 2 = Unwavering

    for stat_k, stat_v in iz["base_stats"].items():
        boff, width, bias = EFHUB_STAT_BITFIELDS[stat_k]
        raw_v = max(0, min((1 << width) - 1, int(stat_v) - bias))
        bits = _set_bits(bits, boff, width, raw_v)

    # Clear all 46 normal skill bits, then set exact 7 normal signature skills
    for clr_boff in ALL_NORMAL_SKILL_BOFFS:
        bits = _set_bits(bits, clr_boff, 1, 0)
    for sk_name in iz["normal_skills"]:
        bits = _set_bits(bits, NORMAL_SKILL_TO_BOFF[sk_name], 1, 1)

    players[iz_cid] = bits.to_bytes(88, "little") + iz_tmpl[88:]

    iz_var = bytearray(168)
    struct.pack_into("<Q", iz_var, 0, iz_cid)
    iz_var[12 : 12 + len(iz["pack_label"])] = iz["pack_label"]
    versions[iz_cid] = bytes(iz_var)

    # Authentic Zlatan body proportions & hair/skin from 89136140651034
    iz_app_src = nat.appearances[iz["template_cid"]]
    appearance[iz_cid] = struct.pack("<Q", iz_cid) + iz_app_src[8:]

    # 3 Show Time signature skills: Phenomenal Finishing (30), Bullet Header (16), Willpower (31)
    pr0, pr1, pr2 = iz["pr_skills"]
    packed_iz_pr = (pr0 & 0x7F) | ((pr1 & 0x7F) << 7) | ((pr2 & 0x7F) << 14)
    pr_records[iz_cid] = struct.pack("<QII", iz_cid, packed_iz_pr, 0)

    # Permanent Form B (3) in PlayerWeekly.bin
    if iz_cid not in wk_records:
        max_wk_idx += 1
        wk_records[iz_cid] = struct.pack("<QII", iz_cid, max_wk_idx, 3)

    # Authentic Zlatan boot ID
    bt_records[iz_cid] = struct.pack("<QII", iz_cid, iz["boot_id"], 0)

    # Map 89136418985308 -> face key 56328 (matching 89136418985304..307 -> 56324..56327)
    alias_updates[f"{iz_cid}_"] = f"{iz_cid}_,{iz['face_key']}_"
    alias_updates[f"{iz_cid}_l"] = f"{iz_cid}_l,{iz['face_key']}_"

    # Rebuild filenameConvTable.csv idempotently (updating any matching keys in place, appending new ones)
    final_lines: list[str] = []
    handled_keys: set[str] = set()
    for ln in orig_lines:
        k = ln.split(",", 1)[0].strip() if "," in ln else ""
        if k in alias_updates:
            if k not in handled_keys:
                final_lines.append(alias_updates[k])
                handled_keys.add(k)
        else:
            final_lines.append(ln)
    for k, new_ln in alias_updates.items():
        if k not in handled_keys:
            final_lines.append(new_ln)
            handled_keys.add(k)
    new_names_bytes = ("\r\n".join(final_lines) + "\r\n").encode("ascii")

    changes = {
        diy_native.PLAYER: b"".join(players[k] for k in sorted(players)),
        diy_native.VAR: b"".join(versions[k] for k in sorted(versions)),
        diy_native.APP: b"".join(appearance[k] for k in sorted(appearance)),
        diy_native.NAMES: new_names_bytes,
        "common/etc/pesdb/PlayerVariationPrSkill.bin": b"".join(pr_records[k] for k in sorted(pr_records)),
        "common/etc/pesdb/PlayerWeekly.bin": b"".join(wk_records[k] for k in sorted(wk_records)),
        "common/etc/appearance/BootsList.bin": b"".join(bt_records[k] for k in sorted(bt_records)),
    }

    # Lossless CriWare CPK compacting repack (preserves all 18 all_diff.str + 80 other members bit-for-bit!)
    h = nat.h
    if h["TocOffset"] + h["TocSize"] > h["ContentOffset"]:
        raise RuntimeError("CPK layout not compactable")
    raw = bytearray(nat.raw[: h["ContentOffset"]])
    base_off = min(h["TocOffset"], h["ContentOffset"])
    updates: dict[tuple[int, str], int] = {}
    total = 0

    for i, row in enumerate(nat.rows):
        path = f"{row['DirName']}/{row['FileName']}"
        if path in changes:
            payload = diy_native.wesys_like(nat.packed[path], changes[path])
        else:
            payload = nat.packed[path]  # Bit-exact preservation of all 18 all_diff.str + 80 other files!
        raw.extend(bytes((-len(raw)) % h["Align"]))
        updates[(i, "FileOffset")] = len(raw) - base_off
        sz = len(payload)
        updates[(i, "FileSize")] = sz
        updates[(i, "ExtractSize")] = sz
        raw.extend(payload)
        total += sz

    header_updates = {
        (0, "ContentSize"): len(raw) - h["ContentOffset"],
        (0, "EnabledPackedSize"): total,
        (0, "EnabledDataSize"): total,
    }
    for offset, plain, cells in ((h["TocOffset"], nat.tp, updates), (0, nat.hp, header_updates)):
        length = struct.unpack_from("<Q", nat.raw, offset + 8)[0]
        raw[offset + 16 : offset + 16 + length] = diy_native.encode_utf_like(
            nat.raw[offset + 16 : offset + 16 + length],
            diy_native.patch_utf(plain, cells),
        )

    out_bytes = bytes(raw)
    check = diy_native.Native(out_bytes)
    for path, orig_payload in nat.packed.items():
        if path in changes:
            dec_plain = check.plain[path] if path in check.plain else diy_native.decode_wesys(check.packed[path])[0]
            if dec_plain != changes[path]:
                raise RuntimeError(f"CPK round-trip mismatch on changed member: {path}")
        else:
            if check.packed[path] != orig_payload:
                raise RuntimeError(f"CPK unrelated member altered: {path}")

    tmp_cpk = CPK_PATH.with_name(CPK_PATH.name + ".tmp")
    tmp_cpk.write_bytes(out_bytes)
    tmp_cpk.replace(CPK_PATH)

    cpk_sha = hashlib.sha256(out_bytes).hexdigest()
    print(
        f"  Repacked {CPK_PATH.name}: {len(out_bytes):,} B, sha256={cpk_sha}\n"
        f"  Players={len(check.players):,} (was {len(nat.players):,}), "
        f"Variations={len(check.variations):,}, Appearances={len(check.appearances):,}\n"
        f"  Added filenameConvTable aliases ({len(alias_updates)}): {sorted(alias_updates.values())}"
    )
    return check, len(out_bytes), cpk_sha


# ---------------------------------------------------------------------------
# Step 4: Grant All 49 Cards into local-club.sqlite3, Update player_names.py,
#         and Export v48_upgrade_grant_payload.json
# ---------------------------------------------------------------------------

def _derive_param_map(nat: diy_native.Native, conn: sqlite3.Connection) -> dict[int, tuple]:
    rows = conn.execute("SELECT card_id, payload FROM managed_cards LIMIT 350").fetchall()
    samples = []
    for cid_str, raw_j in rows:
        cid = int(cid_str)
        if cid < 890000000000000 and cid in nat.players:
            d = json.loads(raw_j)
            if len(d.get("parameters", [])) == 147:
                bits = int.from_bytes(nat.players[cid][:88], "little")
                samples.append((cid, bits, d))
                if len(samples) >= 160:
                    break
    param_map: dict[int, tuple] = {}
    for idx in range(147):
        if idx in (50, 59, 61, 62, 144, 145, 146):
            continue
        vals = [d["parameters"][idx] for _, _, d in samples]
        if len(set(vals)) == 1:
            param_map[idx] = ("CONST", vals[0])
            continue
        found = None
        for width in range(1, 16):
            mask = (1 << width) - 1
            for boff in range(0, 704 - width + 1):
                b0 = (samples[0][1] >> boff) & mask
                bias = vals[0] - b0
                if all(((bits >> boff) & mask) + bias == v for (_, bits, _), v in zip(samples[:60], vals[:60])):
                    found = ("BITS", boff, width, bias)
                    break
            if found:
                break
        if found:
            param_map[idx] = found
        elif 67 <= idx <= 143:
            param_map[idx] = ("CONST", 0)
        else:
            raise RuntimeError(f"Could not map parameter[{idx}]")
    param_map[13] = ("BITS", POS_PROF_BOFFS[0], 2, 0)
    return param_map


def _estimate_ovr(pr_list: list[int]) -> int:
    pos_map = {
        0: (16, 29, 30, 31, 32),
        1: (15, 24, 25, 26, 35, 39),
        2: (15, 22, 24, 37, 38, 40),
        3: (15, 22, 24, 37, 38, 40),
        4: (15, 21, 22, 24, 25, 35, 40),
        5: (17, 18, 19, 21, 22, 40),
        6: (17, 18, 22, 37, 38),
        7: (17, 18, 22, 37, 38),
        8: (14, 17, 18, 19, 20, 21),
        9: (14, 17, 18, 20, 37, 38),
        10: (14, 17, 18, 20, 37, 38),
        11: (14, 17, 18, 19, 20, 38),
        12: (14, 17, 20, 23, 37, 38),
    }
    pos = int(pr_list[0]) if pr_list else 12
    idxs = pos_map.get(pos, (14, 17, 20, 37, 38))
    avg_v = sum(pr_list[i] for i in idxs if i < len(pr_list)) / max(1, len(idxs))
    return max(82, min(106, int(round(avg_v + 8))))


def _extract_dual_play_style(bits: int) -> list[int]:
    s1 = (bits >> 374) & 63
    s2 = (bits >> 440) & 63
    atk = 0
    dfn = 0
    for s in (s1, s2):
        if s in ATK_STYLE_IDS and atk == 0:
            atk = int(s)
        elif s in DEF_STYLE_IDS and dfn == 0:
            dfn = int(s)
    return [atk, dfn]


def update_db_names_and_payload(
    nat: diy_native.Native,
    ids48: list[int],
    profiles: dict[int, dict[str, Any]],
) -> dict[str, Any]:
    print("\n=== [4/5] Updating local-club.sqlite3, player_names.py & Exporting v48_upgrade_grant_payload.json ===")
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    try:
        ic0 = conn.execute("PRAGMA integrity_check").fetchone()
        if not ic0 or ic0[0] != "ok":
            raise RuntimeError(f"Pre-update DB integrity_check failed: {ic0}")

        param_map = _derive_param_map(nat, conn)

        pr_plain, _ = diy_native.decode_wesys(nat.packed["common/etc/pesdb/PlayerVariationPrSkill.bin"])
        pr_skills_by_cid: dict[int, list[int]] = {}
        empty_sk = getattr(player_skills, "EMPTY_SKILL_ID", 74)
        for off in range(0, len(pr_plain) - 15, 16):
            cid_v = struct.unpack_from("<Q", pr_plain, off)[0]
            pk_v = struct.unpack_from("<I", pr_plain, off + 8)[0]
            s_list = []
            for sh in (0, 7, 14):
                sid = (pk_v >> sh) & 0x7F
                if sid != empty_sk and sid in player_skills.PARAMETER_BY_SKILL:
                    s_list.append(sid)
            if s_list:
                pr_skills_by_cid[cid_v] = s_list

        # Build priority ordering for the 49 cards:
        # #1 = Zlatan Ibrahimović Barça '09 (89136418985308), then Epics, Show Times, POTW, Highlights
        iz_cid = IBRA_BARCA_09["cid"]
        ordered_48: list[int] = []
        for pfx_group in (("8804",), ("1068", "1067"), ("529", "528"), ("1059", "1058")):
            for c in ids48:
                if c not in ordered_48 and str(c).startswith(pfx_group):
                    ordered_48.append(c)
        for c in ids48:
            if c not in ordered_48:
                ordered_48.append(c)
        ordered_49 = [iz_cid] + ordered_48
        if len(ordered_49) != 49 or len(set(ordered_49)) != 49:
            raise RuntimeError(f"Expected 49 unique cards, got {len(ordered_49)}")

        existing_serials = {int(r[0]): int(r[1]) for r in conn.execute("SELECT id, serial FROM gameplayers").fetchall()}
        next_serial = int((conn.execute("SELECT MAX(serial) FROM gameplayers").fetchone() or [910000])[0] or 910000) + 1
        base_acq_ts = 1796000000  # Strictly above existing v47 max (1795503550) so Zlatan + 48 appear at #1..49!

        # Load player_names.py dictionary so we update both _PLAYER_DATA and look up canonical team names
        import importlib
        import player_names as pn_mod
        importlib.reload(pn_mod)
        p_data = dict(getattr(pn_mod, "_PLAYER_DATA", {}))
        t_names = dict(getattr(pn_mod, "_TEAM_NAMES", {}))

        payload_cards: list[dict[str, Any]] = []
        for rank_idx, cid in enumerate(ordered_49):
            s_cid = str(cid)
            is_ibra = (cid == iz_cid)
            p_bin = nat.players[cid]
            bits = int.from_bytes(p_bin[:88], "little")

            params = [0] * 147
            for idx, spec in param_map.items():
                if spec[0] == "CONST":
                    params[idx] = spec[1]
                else:
                    _, boff, width, bias = spec
                    params[idx] = ((bits >> boff) & ((1 << width) - 1)) + bias

            play_style = _extract_dual_play_style(bits)
            params[61] = play_style[0]
            params[62] = play_style[1]
            params[50] = 0
            params[59] = 0

            # Sync Show Time PrSkills from PlayerVariationPrSkill.bin
            for sid in pr_skills_by_cid.get(cid, []):
                p_idx = player_skills.PARAMETER_BY_SKILL.get(sid)
                if p_idx is not None and p_idx < 147:
                    params[p_idx] = 1

            # Sync eFHUB / Zlatan skills (guaranteed parity with Player.bin + PlayerVariationPrSkill.bin)
            if is_ibra:
                for sk_name in IBRA_BARCA_09["normal_skills"]:
                    params[SKILL_PARAM_MAP[sk_name]] = 1
                lvl_limit = IBRA_BARCA_09["level_cap"]
                team_id = IBRA_BARCA_09["team_id"]
                league_id = IBRA_BARCA_09["league_id"]
                nation_id = IBRA_BARCA_09["nation_id"]
                uniform_num = IBRA_BARCA_09["uniform_number"]
                card_type, subtype = "BigTime", "bigtime"
                ev_source = "v48_custom_ibra_barca09"
                gp_source = "v48_ibra_barca09_grant"
                card_name = IBRA_BARCA_09["full_name"]
                team_name = IBRA_BARCA_09["team_name"]
                pos_name = IBRA_BARCA_09["pos_name"]
                age_val = IBRA_BARCA_09["age"]
                ef_ovr_hint = IBRA_BARCA_09["overall_base"]
            else:
                prof = profiles[cid]
                for sk_name in prof.get("skills") or []:
                    if sk_name in SKILL_PARAM_MAP:
                        params[SKILL_PARAM_MAP[sk_name]] = 1
                lvl_limit = max(1, int(prof["levelCap"]))
                team_id = int(prof["teamId"])
                league_id = int(prof.get("leagueId") or 0)
                nation_id = int(prof.get("countryId") or ((bits >> 329) & 0x1FF))
                uniform_num = 0
                fam = _card_family(cid)
                if fam == "bigtime":
                    card_type, subtype = "BigTime", "bigtime"
                elif fam == "epic":
                    card_type, subtype = "legend", "epic"
                elif fam == "showtime":
                    card_type, subtype = "featured", "showtime"
                elif fam == "potw":
                    card_type, subtype = "featured", "potw"
                else:
                    card_type, subtype = "featured", "highlight"
                ev_source = "v48_efhub_r151148_sync"
                gp_source = "v48_efhub_r151148_grant"
                card_name = prof["name"]
                team_name = t_names.get(str(team_id)) or prof.get("team") or ""
                pos_name = prof["position"]
                age_val = int(prof["age"])
                ef_ovr_hint = int(prof["overallRating"])

            skills_list = sorted({INV_SKILL_PARAM[i] for i in range(67, 144) if params[i] == 1 and i in INV_SKILL_PARAM})

            base_team_id, base_nat_id = player_teams.split_base_teams(team_id, 0)
            default_rarity = (bits >> 566) & 7
            if default_rarity <= 0:
                default_rarity = 4 if is_ibra else 5

            b0 = (bits >> 308) & 0xFF
            b1 = (bits >> 288) & 0x3FF
            booster_list = [int(b0), int(b1), 0]
            params[144] = booster_list[0]
            params[145] = booster_list[1]
            params[146] = 0

            card_def: dict[str, Any] = {
                "_nation_id": int(nation_id),
                "_overall": 0,
                "_skills": skills_list,
                "acquisition_date": 0,
                "additional_position": [],
                "additional_skill_id": [],
                "assist": 0,
                "default_rarity": int(default_rarity),
                "gameplayer_id": {"id": int(cid), "serial": 0},
                "games": 0,
                "goal": 0,
                "initial_base_national_team_id": int(base_nat_id),
                "initial_base_team_id": int(base_team_id),
                "initial_booster_id_list": booster_list,
                "is_lock": "NO",
                "level_info": {
                    "customize_point": 0,
                    "exp_current_level": 0,
                    "exp_to_next_level": 188 if lvl_limit > 1 else 0,
                    "exp_total": 0,
                    "level": 1,
                    "level_limit": int(lvl_limit),
                },
                "parameters": list(params),
                "play_style": list(play_style),
                "red_card": 0,
                "sell_gp": 0,
                "sell_item_list": [],
                "type": "NORMAL",
                "uniform_number": int(uniform_num),
            }
            if league_id > 0:
                card_def["_league_id"] = int(league_id)

            dev_mc = developed_preview.developed(copy.deepcopy(card_def), {})
            if is_ibra:
                mc_ovr = IBRA_BARCA_09["overall_base"]
            else:
                mc_ovr = int(dev_mc.get("_overall") or (ef_ovr_hint if lvl_limit <= 1 else _estimate_ovr(dev_mc.get("parameters") or params)))
            card_def["_overall"] = mc_ovr

            payload_str = json.dumps(card_def, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            fp = hashlib.sha256(payload_str.encode("utf-8")).hexdigest()
            ev = json.dumps({"source": ev_source, "version": "v48_r151148"}, separators=(",", ":"))

            conn.execute(
                "INSERT OR REPLACE INTO managed_cards(card_id, fingerprint, payload, card_type, subtype, evidence) VALUES (?,?,?,?,?,?)",
                (s_cid, fp, payload_str, card_type, subtype, ev),
            )
            conn.execute(
                "INSERT OR REPLACE INTO player_pool(id, serial, rarity, json) VALUES (?,0,?,?)",
                (int(cid), int(card_def["default_rarity"]), payload_str),
            )

            # Build Official Max-Level + Condition A owned copy
            owned = copy.deepcopy(card_def)
            budget = max(0, (lvl_limit - 1) * 2)
            base_p = list(owned["parameters"])
            base_p[41] = 4  # Condition A
            base_p[42] = 2  # Unwavering Form
            base_p[144] = booster_list[0]
            base_p[145] = booster_list[1]
            base_p[146] = 0
            if budget > 0:
                tr_p, alloc = recommended_allocation.apply_to_parameters(base_p, int(base_p[0]), budget)
            else:
                tr_p, alloc = list(base_p), {}
            tr_p[41] = 4
            tr_p[42] = 2
            tr_p[144] = booster_list[0]
            tr_p[145] = booster_list[1]
            tr_p[146] = 0
            owned["parameters"] = tr_p
            owned["_careerplan_base_parameters"] = base_p

            curve = player_training.level_curve({"level_info": {"level": lvl_limit, "level_limit": lvl_limit}}) if lvl_limit > 1 else []
            unspent = max(0, budget - sum(alloc.values()))
            owned["level_info"] = {
                "customize_point": unspent,
                "exp_current_level": 0,
                "exp_to_next_level": 0,
                "exp_total": int(sum(curve)),
                "level": int(lvl_limit),
                "level_limit": int(lvl_limit),
            }

            acq_ts = base_acq_ts + (len(ordered_49) - rank_idx) * 10
            ser = existing_serials.get(cid)
            if ser is None:
                ser = next_serial
                next_serial += 1
                existing_serials[cid] = ser
            owned["gameplayer_id"] = {"id": int(cid), "serial": int(ser)}
            owned["acquisition_date"] = int(acq_ts)
            owned["is_lock"] = "YES"
            dev_gp = developed_preview.developed(copy.deepcopy(owned), {})
            if is_ibra:
                owned["_overall"] = IBRA_BARCA_09["overall_base"]
            else:
                owned["_overall"] = int(dev_gp.get("_overall") or (ef_ovr_hint if lvl_limit <= 1 else _estimate_ovr(tr_p)))

            # Keep additional_skill_id clean & editable in Player Editor (all 10 innate skills in parameters!)
            for k_pop in (
                "additional_position", "additional_skill", "is_skill_added",
                "_level_training_curve", "_training_auto_allocation", "_editor_ability_caps",
            ):
                owned.pop(k_pop, None)
            owned["additional_skill_id"] = []

            # Validate wire schema before writing!
            club_store.wire_player(copy.deepcopy(owned), shape="login")
            club_store.wire_player(copy.deepcopy(owned), shape="list")
            club_store.wire_player(copy.deepcopy(owned), shape="detail")

            owned_json = json.dumps(owned, ensure_ascii=False, separators=(",", ":"))
            conn.execute(
                "INSERT OR REPLACE INTO gameplayers(id, serial, json, source, acquired_at) VALUES (?,?,?,?,?)",
                (int(cid), int(ser), owned_json, gp_source, str(int(acq_ts))),
            )
            conn.execute("DELETE FROM careerplan WHERE id=? AND serial=?", (int(cid), int(ser)))
            for cat_k, pts_k in alloc.items():
                if int(pts_k) > 0:
                    conn.execute(
                        "INSERT INTO careerplan(id, serial, category, points, at) VALUES (?,?,?,?,?)",
                        (int(cid), int(ser), str(cat_k), int(pts_k), "2026-12-16 00:00:00"),
                    )

            pn_entry = {
                "name": card_name,
                "team": team_name,
                "position": pos_name,
                "age": int(age_val),
                "overall": int(owned["_overall"]),
            }
            p_data[s_cid] = pn_entry

            payload_cards.append({
                "card_id": s_cid,
                "name": card_name,
                "gameplayers": {
                    "id": int(cid),
                    "serial": int(ser),
                    "json": owned_json,
                    "source": gp_source,
                    "acquired_at": int(acq_ts),
                },
                "managed_cards": {
                    "card_id": s_cid,
                    "fingerprint": fp,
                    "payload": payload_str,
                    "card_type": card_type,
                    "subtype": subtype,
                    "evidence": ev,
                },
                "player_pool": {
                    "id": int(cid),
                    "serial": 0,
                    "rarity": int(card_def["default_rarity"]),
                    "json": payload_str,
                },
                "careerplan": {str(k): int(v) for k, v in alloc.items() if int(v) > 0},
                "banner_7000_weight": 100,
                "player_names_entry": pn_entry,
            })

            if is_ibra:
                print(
                    f"  [ZLATAN] 89136418985308 {card_name} (FC Barcelona, #9, Lv.{lvl_limit}/{lvl_limit}, "
                    f"OVR={owned['_overall']}, boost={booster_list}, ps={play_style}, "
                    f"innate_skills={len(player_skills.innate_skill_ids(tr_p))}, "
                    f"FIN={tr_p[20]}, KP={tr_p[37]}, PC={tr_p[35]}, BC={tr_p[18]}, TP={tr_p[19]}, "
                    f"CURL={tr_p[28]}, OA={tr_p[14]}, HEAD={tr_p[23]}, JMP={tr_p[39]}, "
                    f"ACC={tr_p[38]}, SPD={tr_p[34]}, STA={tr_p[40]}, BAL={tr_p[36]}, LP={tr_p[21]})"
                )

        # Update Banner 7000: prepend all 49 new cards while preserving all existing Banner 7000 members!
        cur_b7000 = [
            int(r[0]) for r in conn.execute("SELECT card_id FROM managed_members WHERE agent_id=7000 ORDER BY rowid").fetchall()
        ]
        new_b7000 = list(ordered_49) + [m for m in cur_b7000 if m not in set(ordered_49)]
        conn.execute("DELETE FROM managed_members WHERE agent_id=7000")
        for m_cid in new_b7000:
            conn.execute(
                "INSERT INTO managed_members(agent_id, card_id, weight) VALUES (7000, ?, 100)",
                (str(m_cid),),
            )

        ag_row = conn.execute("SELECT json FROM agents WHERE agent_id=7000").fetchone()
        if ag_row:
            ag_obj = json.loads(ag_row[0])
            cover_ids = [iz_cid, 88046292706217, 106804025554930]  # Zlatan Barça '09, Epic Ribéry, Show Time Alisson
            pickups = []
            for c_id in cover_ids:
                r_mc = conn.execute("SELECT payload FROM managed_cards WHERE card_id=?", (str(c_id),)).fetchone()
                if r_mc:
                    d_mc = json.loads(r_mc[0])
                    for kd in list(d_mc.keys()):
                        if str(kd).startswith("_"):
                            d_mc.pop(kd, None)
                    pickups.append(d_mc)
            if pickups:
                ag_obj["pickup_list"] = pickups
                ag_obj["banner_a_pickup_list"] = copy.deepcopy(pickups)
                ag_obj["banner_c_pickup_list"] = copy.deepcopy(pickups)
            ag_obj["player_list_total"] = len(new_b7000)
            ag_obj["title"] = "Big Time Zlatan Barça '09, Epic Ribéry/Lahm/Götze & r151148"
            ag_obj["description"] = (
                "Big Time Zlatan Ibrahimović (FC Barcelona 29 Nov '09), Epic Franck Ribéry, Philipp Lahm, "
                "Mario Götze & Alex, Show Time Alisson, Gvardiol, Caicedo & all r151148 live players!"
            )
            conn.execute(
                "UPDATE agents SET json=? WHERE agent_id=7000",
                (json.dumps(ag_obj, ensure_ascii=False, separators=(",", ":")),),
            )

        conn.commit()

        # Verify DB integrity & wire_player across ALL gameplayers!
        ic1 = conn.execute("PRAGMA integrity_check").fetchone()
        if not ic1 or ic1[0] != "ok":
            raise RuntimeError(f"Post-update DB integrity_check failed: {ic1}")
        gp_cnt = conn.execute("SELECT COUNT(*) FROM gameplayers").fetchone()[0]
        mc_cnt = conn.execute("SELECT COUNT(*) FROM managed_cards").fetchone()[0]
        b7_cnt = conn.execute("SELECT COUNT(*) FROM managed_members WHERE agent_id=7000").fetchone()[0]
        all_gp = [json.loads(r[0]) for r in conn.execute("SELECT json FROM gameplayers").fetchall()]
        for p in all_gp:
            club_store.wire_player(copy.deepcopy(p), shape="login")
            club_store.wire_player(copy.deepcopy(p), shape="list")
        print(
            f"  Updated {DB_PATH.name}: integrity_check=ok, gameplayers={gp_cnt:,}, "
            f"managed_cards={mc_cnt:,}, banner_7000={b7_cnt} (wire_player 0 errors across all {len(all_gp):,} cards!)"
        )
    finally:
        conn.close()

    # Update player_names.py cleanly
    pn_src = PLAYER_NAMES_PATH.read_text(encoding="utf-8")
    prefix_marker = "_PLAYER_DATA = "
    suffix_marker = "\n\n\nPOSITION_NAMES"
    if suffix_marker not in pn_src:
        suffix_marker = "\n\nPOSITION_NAMES"
    i1 = pn_src.find(prefix_marker)
    i2 = pn_src.find(suffix_marker, i1)
    if i1 == -1 or i2 == -1:
        raise RuntimeError("Could not locate _PLAYER_DATA markers in player_names.py")
    new_pn_src = pn_src[:i1] + prefix_marker + json.dumps(p_data, ensure_ascii=False, separators=(",", ":")) + pn_src[i2:]
    tmp_pn = PLAYER_NAMES_PATH.with_name(PLAYER_NAMES_PATH.name + ".tmp")
    tmp_pn.write_text(new_pn_src, encoding="utf-8")
    tmp_pn.replace(PLAYER_NAMES_PATH)
    print(f"  Updated {PLAYER_NAMES_PATH.name}: {len(p_data):,} total entries ({len(new_pn_src):,} chars)")

    # Write compact idempotent v48_upgrade_grant_payload.json
    upgrade_payload = {
        "version": "v48_r151148_ibra_barca09",
        "count": len(payload_cards),
        "banner_7000_prepend_ids": [int(c["card_id"]) for c in payload_cards],
        "cards": payload_cards,
    }
    payload_bytes = json.dumps(upgrade_payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    tmp_pl = UPGRADE_PAYLOAD_PATH.with_name(UPGRADE_PAYLOAD_PATH.name + ".tmp")
    tmp_pl.write_bytes(payload_bytes)
    tmp_pl.replace(UPGRADE_PAYLOAD_PATH)
    print(
        f"  Exported {UPGRADE_PAYLOAD_PATH.name}: {len(payload_bytes):,} B, "
        f"{len(payload_cards)} cards (48 eFHUB + Zlatan 89136418985308)"
    )

    return {
        "gameplayers_count": gp_cnt,
        "managed_cards_count": mc_cnt,
        "banner_7000_count": b7_cnt,
        "player_names_count": len(p_data),
        "payload_count": len(payload_cards),
        "payload_size": len(payload_bytes),
        "payload_sha256": hashlib.sha256(payload_bytes).hexdigest(),
        "db_size": DB_PATH.stat().st_size,
        "db_sha256": hashlib.sha256(DB_PATH.read_bytes()).hexdigest(),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Bake v48 48 live eFHUB players + Big Time Zlatan Barça '09 + r151148 CDN")
    ap.add_argument("--efhub-cache", type=Path, default=None, help="Optional JSON cache path for the 48 eFHUB profiles")
    args = ap.parse_args()

    dt880_entries, livedata_entries, native_assets = sync_r151148_cdn()
    ids48, profiles = fetch_48_efhub_profiles(args.efhub_cache)
    nat, cpk_size, cpk_sha = patch_dt870_cpk(ids48, profiles, native_assets)
    db_meta = update_db_names_and_payload(nat, ids48, profiles)

    print("\n=== [5/5] Final v48 Summary & Ready-to-Paste r151148 version_file.dt880 JSON ===")
    print(f"  dt870_mobile_and.cpk:          {cpk_size:,} B  sha256={cpk_sha}")
    print(f"  local-club.sqlite3:            {db_meta['db_size']:,} B  sha256={db_meta['db_sha256']}")
    print(f"  v48_upgrade_grant_payload.json:{db_meta['payload_size']:,} B  sha256={db_meta['payload_sha256']}  count={db_meta['payload_count']}")
    print(f"  gameplayers={db_meta['gameplayers_count']:,}, managed_cards={db_meta['managed_cards_count']:,}, banner_7000={db_meta['banner_7000_count']}")
    print("\n--- Ready-to-Paste r151148 version_file.dt880 entries ---")
    print(json.dumps(dt880_entries, indent=2))
    print("\n--- Ready-to-Paste r151148 livedata_list entries ---")
    print(json.dumps(livedata_entries, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
