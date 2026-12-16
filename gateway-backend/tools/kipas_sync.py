"""
kipas_sync.py - Dynamic eFHUB & Kipas Live Auto-Synchronizer for MOD73
1. Automatically checks https://efhub.com/en/new-players for brand-new Konami/eFHUB cards.
2. Fetches full stats, Playing Styles, Double Boosters, and Show Time skills from https://efhub.com/en/players/<cid>.
3. Dynamically synthesizes native Player.bin, PlayerVariationDetail.bin, PlayerAppearance.bin,
   PlayerVariationPrSkill.bin, and filenameConvTable.csv records into dt870_mobile_and.cpk.
4. Grants Official Max-Level + Condition A copies into local-club.sqlite3 (My Team + Banner 7000 + Standard Player List).
5. Also checks Kipas GitHub CDN for any new pc92xx livedata containers (.pak/.ucas/.utoc).
6. Seamlessly falls back to offline mode when no internet connection is available.
"""

import os
import re
import sys
import copy
import json
import time
import socket
import shutil
import struct
import zlib
import hashlib
import sqlite3
import threading
import urllib.request
import urllib.error
import ssl
import concurrent.futures
from pathlib import Path

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:
    AESGCM = None

KIPAS_KEY = bytes.fromhex('672586502146ea2838d9e1a4ad61184e06e733dbbb8937191c2d56abf7af6e5c')
BASE_GITHUB_RAW = 'https://raw.githubusercontent.com/KIPASGTS/kipasgts.github.io/main'
SERVER_ASSETS_URL = f'{BASE_GITHUB_RAW}/pes_assets/server_assets.json'
PROTECTED_URL_PREFIX = f'{BASE_GITHUB_RAW}/pes_assets_protected'
EFHUB_NEW_PLAYERS_URL = 'https://efhub.com/en/new-players'
EFHUB_PLAYER_URL_FMT = 'https://efhub.com/en/players/{cid}'

TIMEOUT_SEC = 6.0
_SYNC_LOCK = threading.Lock()
_LAST_SYNC_TS = 0.0

# Custom HAYO theme containers that [CDN-AutoSync] must NEVER overwrite or delete.
PROTECTED_LIVEDATA_PREFIXES = ('pc9971_mobile_and',)
CUSTOM_CPK_TAG = 'r149990_hayo_v48_ibra_barca_new48'

_WESYS_UNENC_ZLIB_MAGIC = b'\xff\x20\xd1WESYS'
_E15W_TABLE_ID = 0x0160
_E18T_TABLE_ID = 0x0161
_CUSTOM_SKILL_NAMES = {
    0x0093: 'Maestro Playmaker',
    0x0094: 'Phantom Dribbler',
    0x0095: 'Omega Finisher',
    0x0096: 'Iron Keeper',
    0x00A5: 'Titan Wall',
}
_CUSTOM_SKILL_DESCRIPTIONS = {
    0x00B5: (
        'Hybrid passing mastery: Visionary, Phenomenal & Game-changing Pass, '
        'Edged & Pinpoint Crossing, Attack Trigger, Through & One-touch Pass.'
    ),
    0x00B6: (
        'Hybrid dribbling mastery: Momentum Dribbling, Acceleration Burst, '
        'Magnetic Feet, Attacking Surge, Tap Trick, Double Touch, and Sole Control.'
    ),
    0x00B7: (
        'Super Blitz Curler (low-gauge banana dip): Phenomenal Finishing, '
        'Low Screamer, Willpower, Snap Strike, Long-range Curler & First-time Shot.'
    ),
    0x00B8: (
        'Hybrid goalkeeper command: GK Directing Defence, GK Spirit Roar, '
        'GK High Punt, GK Low Punt, GK Long Throw, and GK Penalty Saver.'
    ),
    0x00B9: (
        'Hybrid defensive mastery: Fortress, Aerial Fort, Long-reach Tackle, '
        'Power Tackle, Shadow Hunt, Interception, Blocker, and Aerial Superiority.'
    ),
}


def is_protected_livedata_filename(fname: str) -> bool:
    low = str(fname or '').lower()
    return any(low.startswith(p.lower()) for p in PROTECTED_LIVEDATA_PREFIXES)


def _ensure_all_diff_custom_skills(packed: bytes, fallback_packed: bytes | None = None) -> bytes:
    """Guarantee a WESYS v2 all_diff.str member carries all 5 HAYO Custom Hybrid Skill
    names (E15W 0x0160) & descriptions (E18T 0x0161) while preserving Any10T/Any11T/Any3W
    and existing E18T[0x00B4] (Power Tackle) verbatim. Returns packed unchanged when already patched."""
    try:
        if len(packed) < 16 or packed[:8] != _WESYS_UNENC_ZLIB_MAGIC:
            return fallback_packed if fallback_packed is not None else packed
        comp_sz, uncomp_sz = struct.unpack_from('<II', packed, 8)
        if len(packed) != 16 + comp_sz or uncomp_sz < 8 or uncomp_sz % 16 != 0:
            return fallback_packed if fallback_packed is not None else packed
        plain = zlib.decompress(packed[16:])
        if len(plain) != uncomp_sz:
            return fallback_packed if fallback_packed is not None else packed
        num_chunks, dir_off = struct.unpack_from('<II', plain, 0)
        if dir_off != 8:
            return fallback_packed if fallback_packed is not None else packed

        parsed = {}
        for i in range(num_chunks):
            c_off, c_sz, n_off = struct.unpack_from('<III', plain, dir_off + i * 12)
            if c_off % 16 != 0 or c_off + c_sz > len(plain):
                return fallback_packed if fallback_packed is not None else packed
            n_end = plain.index(0, n_off)
            cname = plain[n_off:n_end].decode('ascii')
            c_raw = plain[c_off : c_off + c_sz]
            n_ent, tid = struct.unpack_from('<II', c_raw, 0)
            ent_map = {}
            for j in range(n_ent):
                lid, b_sz, _clen, s_off = struct.unpack_from('<IHHI', c_raw, 8 + j * 12)
                if b_sz < 1 or s_off + b_sz > len(c_raw) or c_raw[s_off + b_sz - 1] != 0:
                    return fallback_packed if fallback_packed is not None else packed
                ent_map[lid] = c_raw[s_off : s_off + b_sz - 1].decode('utf-8')
            parsed[cname] = (tid, ent_map, c_raw)

        # Fast bit-exact NO-OP if all 5 names & 5 descriptions are already present!
        has_e15w = (
            'E15W' in parsed
            and parsed['E15W'][0] == _E15W_TABLE_ID
            and all(parsed['E15W'][1].get(k) == v for k, v in _CUSTOM_SKILL_NAMES.items())
        )
        has_e18t = (
            'E18T' in parsed
            and parsed['E18T'][0] == _E18T_TABLE_ID
            and all(parsed['E18T'][1].get(k) == v for k, v in _CUSTOM_SKILL_DESCRIPTIONS.items())
        )
        if has_e15w and has_e18t:
            return packed

        def _ser_chunk(table_id: int, entries: dict[int, str]) -> bytes:
            items = sorted(entries.items(), key=lambda kv: kv[0])
            hdr = bytearray(struct.pack('<II', len(items), table_id))
            s_base = 8 + len(items) * 12
            pool = bytearray()
            for lid, txt in items:
                u8 = txt.encode('utf-8')
                hdr.extend(struct.pack('<IHHI', lid, len(u8) + 1, len(txt), s_base + len(pool)))
                pool.extend(u8 + b'\x00')
            return bytes(hdr) + bytes(pool)

        chunks_raw = {cn: raw_c for cn, (_t, _m, raw_c) in parsed.items() if cn not in ('E15W', 'E18T')}
        e15w_ent = dict(parsed['E15W'][1]) if ('E15W' in parsed and parsed['E15W'][0] == _E15W_TABLE_ID) else {}
        e15w_ent.update(_CUSTOM_SKILL_NAMES)
        chunks_raw['E15W'] = _ser_chunk(_E15W_TABLE_ID, e15w_ent)

        e18t_ent = dict(parsed['E18T'][1]) if ('E18T' in parsed and parsed['E18T'][0] == _E18T_TABLE_ID) else {}
        e18t_ent.update(_CUSTOM_SKILL_DESCRIPTIONS)
        chunks_raw['E18T'] = _ser_chunk(_E18T_TABLE_ID, e18t_ent)

        ordered = sorted(chunks_raw.keys())
        dir_end = 8 + len(ordered) * 12
        n_pool = bytearray()
        n_offs = []
        for cn in ordered:
            n_offs.append(dir_end + len(n_pool))
            n_pool.extend(cn.encode('ascii') + b'\x00')
        hdr_pad = (-(dir_end + len(n_pool))) % 16
        cur_off = dir_end + len(n_pool) + hdr_pad
        dir_ents = []
        padded = []
        for cn, noff in zip(ordered, n_offs):
            cb = chunks_raw[cn]
            cpad = (-len(cb)) % 16
            dir_ents.append((cur_off, len(cb), noff))
            padded.append(cb + b'\x00' * cpad)
            cur_off += len(cb) + cpad
        out = bytearray(struct.pack('<II', len(ordered), 8))
        for coff, csz, noff in dir_ents:
            out.extend(struct.pack('<III', coff, csz, noff))
        out.extend(n_pool)
        out.extend(b'\x00' * hdr_pad)
        for pc in padded:
            out.extend(pc)
        new_plain = bytes(out)
        comp = zlib.compress(new_plain, 6)
        return _WESYS_UNENC_ZLIB_MAGIC + struct.pack('<II', len(comp), len(new_plain)) + comp
    except Exception:
        return fallback_packed if fallback_packed is not None else packed


def _atomic_write_cpk(dst: Path, data: bytes) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + '.tmp')
    tmp.write_bytes(data)
    tmp.replace(dst)


def _notify_cpk_updated(gw_root: Path) -> None:
    try:
        import _protected_runtime
        fn = getattr(_protected_runtime, '_mod73_refresh_face_editor_checks', None)
        if callable(fn):
            fn(gw_root)
    except Exception:
        pass

POS_NAME_TO_CODE = {
    'GK': 0, 'CB': 1, 'LB': 2, 'RB': 3, 'DMF': 4, 'CMF': 5,
    'LMF': 6, 'RMF': 7, 'AMF': 8, 'LWF': 9, 'RWF': 10, 'SS': 11, 'CF': 12,
}
POS_PROF_BOFFS = {
    0: 414, 1: 584, 2: 318, 3: 592, 4: 594, 5: 510, 6: 588,
    7: 576, 8: 580, 9: 590, 10: 596, 11: 598, 12: 586,
}
ATK_STYLE_MAP = {
    'goal poacher': 1, 'adv. striker': 1,
    'dummy runner': 2,
    'fox in the box': 3, 'poacher': 3,
    'prolific winger': 4,
    'classic no. 10': 5, 'classic no.10': 5,
    'hole player': 6,
    'box-to-box': 7, 'box to box': 7,
    'anchor man': 8,
    'extra frontman': 10,
    'attacking full-back': 11, 'offensive wingback': 11, 'offensive full-back': 11,
    'defensive full-back': 12, 'defensive wingback': 12,
    'deep-lying forward': 13, 'deep lying forward': 13,
    'creative playmaker': 14,
    'build up': 15,
    'roaming flank': 18,
    'cross specialist': 19,
    'orchestrator': 20,
    'full-back finisher': 21, 'wingback finisher': 21,
    'target man': 22,
    'build-up goalkeeper': 34,
    'long-ball goalkeeper': 35,
}
DEF_STYLE_MAP = {
    'the destroyer': 9, 'destroyer': 9,
    'offensive goalkeeper': 16,
    'defensive goalkeeper': 17,
    'track back': 23, 'press back': 23, 'tracking back': 23,
    'frontline pressure': 24, 'front line pressure': 24,
    'frontline poacher': 25, 'front line poacher': 25, 'interception': 25,
    'attack outlet': 26, 'attacking outlet': 26, 'counter target': 26,
    'all-round defender': 27,
    'pass disruptor': 28,
    'covering': 29,
    'high-line master': 30, 'high line master': 30,
    'tight marker': 31,
    'deep defender': 32, 'defensive line': 32,
    'sweeper keeper': 33,
}
B1_EXACT_MAP = {
    1016: 16, 1019: 19, 1022: 22, 1034: 34, 1036: 36, 1037: 37, 1038: 38, 1039: 39,
    1041: 41, 1042: 42, 1044: 44, 1071: 71, 1076: 76, 1081: 81, 1082: 82, 1083: 83,
    1084: 84, 1085: 85, 1086: 86, 1087: 87, 1096: 96, 1101: 101, 1115: 115, 1117: 117,
    1133: 133, 1151: 157, 1164: 170, 1184: 190, 1190: 197, 1191: 198, 1192: 199,
    1193: 200, 1194: 201, 1195: 202, 1196: 203, 1197: 204, 1198: 205, 1199: 206,
    1200: 207, 1203: 241,
}
B2_EXACT_MAP = {
    1203: 249, 1205: 250, 1208: 255, 1209: 255, 1210: 258,
    1212: 260, 1214: 262, 1216: 265, 1221: 281,
}
EFHUB_STAT_BITFIELDS = {
    'offensiveAwareness': (492, 6, 40),
    'defensiveAwareness': (390, 6, 40),
    'gkAwareness': (466, 6, 40),
    'dribbling': (486, 6, 40),
    'ballControl': (396, 6, 40),
    'tightPossession': (550, 6, 40),
    'finishing': (524, 6, 40),
    'lowPass': (518, 6, 40),
    'loftedPass': (530, 6, 40),
    'heading': (402, 6, 40),
    'ballWinning': (448, 6, 40),
    'aggression': (504, 6, 40),
    'defensiveEngagement': (544, 6, 40),
    'setPieceTaking': (368, 6, 40),
    'curl': (428, 6, 40),
    'gkCatching': (416, 6, 40),
    'gkClearing': (460, 6, 40),
    'gkReflexes': (454, 6, 40),
    'gkReach': (422, 6, 40),
    'speed': (434, 6, 40),
    'physicalContact': (512, 6, 40),
    'balance': (498, 6, 40),
    'kickingPower': (384, 6, 40),
    'acceleration': (480, 6, 40),
    'jump': (408, 6, 40),
    'stamina': (472, 6, 40),
}
SKILL_MAP = {
    'scissorsFeint': 70, 'doubleTouch': 107, 'flipFlap': 71, 'marseilleTurn': 72, 'roulette': 72,
    'sombrero': 73, 'cutBehindTurn': 74, 'crossOverTurn': 108, 'scotchMove': 75,
    'stepOnSkillControl': 102, 'soleControl': 102, 'headingSkill': 76, 'heading': 76,
    'longRangeDrive': 77, 'knuckleShot': 78, 'acrobaticFinishing': 79, 'acrobaticShot': 79,
    'hellTrick': 80, 'heelTrick': 80, 'firstTimeShot': 81, 'chipShotControl': 101,
    'dippingShot': 103, 'risingShots': 104, 'risingShot': 104, 'longRangeShooting': 109,
    'oneTouchPass': 82, 'weightedPass': 83, 'pinpointCrossing': 84, 'outsideCurler': 85,
    'rabona': 86, 'lowLoftedPass': 87, 'noLookPass': 98, 'throughPassing': 110,
    'gkLowPunt': 88, 'gkLongThrow': 90, 'gkPenaltySaver': 100, 'gkHighPunt': 105,
    'gkCoaching': 126, 'gkAlert': 129, 'longThrow': 89, 'gamesmanship': 91,
    'manMarking': 92, 'trackBack': 93, 'acrobaticClear': 94, 'captaincy': 95,
    'superSub': 96, 'fightingSpirit': 97, 'willPower': 97, 'penaltySpecialist': 99,
    'interception': 106, 'blocker': 111, 'aerialSuperiority': 112, 'slidingTackle': 113,
    'physicalTackle': 125, 'longReachTackle': 125, 'incisiveRun': 67, 'shadowHunt': 67,
    'fortress': 115, 'momentumDribbling': 116, 'gameChangingPass': 117, 'visionaryPass': 118,
    'blitzCrossing': 119, 'edgedCrossing': 119, 'blitzCurler': 120, 'bulletHeader': 121,
    'phenomenalPass': 122, 'phenomenalPassing': 122, 'dfSkyHigh': 123, 'aerialForte': 123,
    'accelerationBurst': 124, 'lowScreamer': 127, 'phenomenalFinishing': 128,
    'breakthroughDribble': 130, 'maestroSignal': 131, 'shadowGuardian': 132,
    'breakSprint': 133, 'tone': 134, 'tapFake': 135, 'tapTrick': 135, 'springCut': 136,
    'ganges': 137, 'magneticFeet': 137, 'thames': 138, 'nile': 139, 'amazon': 140,
    'snapStrike': 140, 'mekong': 141, 'congo': 142, 'indus': 143,
}
INV_SKILL_NAME = {}
for _k, _v in SKILL_MAP.items():
    INV_SKILL_NAME.setdefault(_v, _k)

SHOWTIME_PR_SKILL_IDS = {
    'momentumDribbling': 11,
    'accelerationBurst': 12,
    'magneticFeet': 13, 'ganges': 13,
    'bulletHeader': 16,
    'blitzCurler': 18,
    'lowScreamer': 24,
    'phenomenalFinishing': 26,
    'willPower': 31,
    'blitzCrossing': 36, 'edgedCrossing': 36,
    'gameChangingPass': 40,
    'visionaryPass': 41,
    'phenomenalPass': 42, 'phenomenalPassing': 42,
    'gkCoaching': 53,
    'gkAlert': 54,
    'longReachTackle': 62, 'physicalTackle': 62,
    'fortress': 64,
    'aerialForte': 66, 'dfSkyHigh': 66,
    'shadowGuardian': 67,
    'incisiveRun': 70, 'shadowHunt': 70,
}


def _ssl_ctx():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def is_online(host="efhub.com", port=443, timeout=3.0):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def decrypt_kfa(data: bytes, path_str: str = "") -> bytes:
    if not data.startswith(b'KFASSET1'):
        return data
    if AESGCM is None:
        raise ImportError("cryptography library not available; cannot decrypt KFASSET1")
    if len(data) < 48:
        raise ValueError("KFA data too short")
    iv = data[16:28]
    ct = data[32:]
    aesgcm = AESGCM(KIPAS_KEY)
    candidates = []
    if path_str:
        candidates.extend(["/" + path_str.lstrip("/"), path_str.lstrip("/"), path_str])
    candidates.append("")
    last_err = None
    for cand in candidates:
        try:
            aad = data[0:32] + cand.encode('utf-8')
            return aesgcm.decrypt(iv, ct, aad)
        except Exception as e:
            last_err = e
    raise last_err


def fetch_server_assets():
    req = urllib.request.Request(SERVER_ASSETS_URL, headers={'User-Agent': 'KipasAssets'})
    with urllib.request.urlopen(req, timeout=TIMEOUT_SEC, context=_ssl_ctx()) as resp:
        enc_data = resp.read()
    plain_json = decrypt_kfa(enc_data, "")
    return json.loads(plain_json.decode('utf-8'))


def get_gateway_root() -> Path:
    try:
        import _protected_runtime
        if getattr(_protected_runtime, '_ROOT', None) is not None:
            return Path(_protected_runtime._ROOT)
    except Exception:
        pass
    try:
        cand = Path(__file__).resolve().parents[2]
        if (cand / 'livedata').exists():
            return cand
    except Exception:
        pass
    return Path('.')


def get_livedata_dir() -> Path:
    return get_gateway_root() / 'livedata'


def get_active_meta():
    try:
        meta_file = get_livedata_dir() / 'kipas_sync_meta.json'
        if meta_file.exists():
            return json.loads(meta_file.read_text(encoding='utf-8'))
    except Exception:
        pass
    return None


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
    elif b0 > 0 and s_cid.startswith(('8804', '8913', '1067', '1068')):
        b1 = 136
    return int(b0), int(b1)


def fetch_efhub_new_player_ids(max_cards: int = 48) -> list[int]:
    req = urllib.request.Request(
        EFHUB_NEW_PLAYERS_URL,
        headers={'User-Agent': 'Mozilla/5.0 (Linux; Android 14) Chrome/126.0.0.0 Mobile Safari/537.36'}
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_SEC, context=_ssl_ctx()) as resp:
        html = resp.read().decode('utf-8', errors='ignore')
    seen = set()
    out = []
    for m in re.finditer(r'player_cards/(\d{12,16})_l\.png', html):
        cid = int(m.group(1))
        if cid not in seen:
            seen.add(cid)
            out.append(cid)
            if len(out) >= max_cards:
                break
    return out


def fetch_efhub_player_profile(cid: int) -> dict | None:
    url = EFHUB_PLAYER_URL_FMT.format(cid=cid)
    req = urllib.request.Request(
        url,
        headers={'User-Agent': 'Mozilla/5.0 (Linux; Android 14) Chrome/126.0.0.0 Mobile Safari/537.36'}
    )
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_SEC, context=_ssl_ctx()) as resp:
                html = resp.read().decode('utf-8', errors='ignore')
            q = chr(34)
            clean = html.replace(chr(92) + q, q)
            m_bs = re.search(r'baseStats' + q + r':(\{[^\}]+\})', clean)
            m_sk = re.search(r'playerSkills' + q + r':(\[[^\]]*\])', clean)
            m_pl = re.search(r'player' + q + r':(\{' + q + r'id' + q + r':' + q + str(cid) + r'.*?levelCap' + q + r':\d+\})', clean)
            if not m_bs or not m_pl:
                return None
            bs = json.loads(m_bs.group(1))
            sk = json.loads(m_sk.group(1)) if m_sk else []
            pl = json.loads(m_pl.group(1))
            age = int(pl.get('age') or 24)
            ovr = int(pl.get('overallRating') or 82)
            raw_cap = int(pl.get('levelCap') or 1)
            s_cid = str(cid)
            if raw_cap > 1:
                calc_cap = raw_cap
            elif s_cid.startswith(('528', '529')) or ovr >= 89:
                calc_cap = 1
            else:
                calc_cap = max(28, min(39, int(round(33 - (age - 24) * 0.5 + (84 - max(75, ovr)) * 0.8))))
            return {
                'card_id': cid,
                'name': pl.get('name') or f'Player {cid}',
                'nameJa': pl.get('nameJa') or pl.get('name') or '',
                'nameZh': pl.get('nameZh') or pl.get('name') or '',
                'position': pl.get('position') or 'CF',
                'levelCap': calc_cap,
                'boostId': int(pl.get('boostId') or 0),
                'boostId2': int(pl.get('boostId2') or 0),
                'skills': sk,
                'overallRating': ovr,
                'weakFootAccuracy': int(pl.get('weakFootAccuracy') if pl.get('weakFootAccuracy') is not None else 2),
                'weakFootUsage': int(pl.get('weakFootUsage') if pl.get('weakFootUsage') is not None else 2),
                'preferredFoot': 1 if str(pl.get('preferredFoot') or '').lower().startswith('l') else 0,
                'form': int(pl.get('form') if pl.get('form') is not None else 2),
                'condition': int(pl.get('condition') if pl.get('condition') is not None else 4),
                'age': age,
                'height': int(pl.get('height') or 180),
                'weight': int(pl.get('weight') or 75),
                'playingStyle': str(pl.get('playingStyle') or ''),
                'playingStyleDefensive': str(pl.get('playingStyleDefensive') or ''),
                'baseStats': bs,
                'teamId': int(pl.get('teamId') or 109),
            }
        except Exception:
            time.sleep(0.5)
    return None


def _encode_name_slots(pb_template: bytes, name_en: str, name_ja: str = "", name_zh: str = "") -> bytes:
    buf = bytearray(pb_template[88:])
    s0 = (name_ja or name_en)[:60].encode('utf-8', errors='ignore')
    s1 = name_en.upper()[:60].encode('utf-8', errors='ignore')
    s2 = (name_zh or name_en)[:60].encode('utf-8', errors='ignore')
    s3 = name_en.upper()[:60].encode('utf-8', errors='ignore')
    s4 = name_en[:60].encode('utf-8', errors='ignore')
    for idx, sb in enumerate((s0, s1, s2, s3, s4)):
        off = idx * 61
        buf[off:off+61] = b'\x00' * 61
        buf[off:off+len(sb)] = sb
    return bytes(buf)


def _derive_param_map(nat, conn):
    rows = conn.execute("SELECT card_id, payload FROM managed_cards LIMIT 300").fetchall()
    samples = []
    for cid_str, raw_j in rows:
        cid = int(cid_str)
        if cid < 890000000000000 and cid in nat.players:
            d = json.loads(raw_j)
            if len(d.get('parameters', [])) == 147:
                bits = int.from_bytes(nat.players[cid][:88], 'little')
                samples.append((cid, bits, d))
                if len(samples) >= 80:
                    break
    param_map = {}
    for idx in range(147):
        if idx in (50, 59, 61, 62, 144, 145, 146):
            continue
        vals = [d['parameters'][idx] for _, _, d in samples]
        if len(set(vals)) == 1:
            param_map[idx] = ('CONST', vals[0])
            continue
        found = None
        for width in range(1, 16):
            mask = (1 << width) - 1
            for boff in range(0, 704 - width + 1):
                b0 = (samples[0][1] >> boff) & mask
                bias = vals[0] - b0
                if all(((bits >> boff) & mask) + bias == v for (_, bits, _), v in zip(samples[:45], vals[:45])):
                    found = ('BITS', boff, width, bias)
                    break
            if found:
                break
        param_map[idx] = found if found else ('CONST', 0)
    return param_map


def _sync_konami_cdn_livedata(ld_dir: Path, cpk_path: Path, gw_root: Path, diy_native) -> list[int]:
    """Check Kipas server_assets.json for newest rXXXXX revision, download any new pc92XX_mobile_and.{pak,ucas,utoc}
    from Konami CloudFront CDN, and merge any new official dt870_mobile_and.cpk players/variations."""
    new_cdn_var_cids = []
    try:
        sa = fetch_server_assets()
        files = sa.get('files') or []
        rev_map = {}
        for f in files:
            p = str(f.get('path') or '')
            m = re.search(r'/(r(\d+))/', p)
            if m:
                rev_num = int(m.group(2))
                rev_map.setdefault(rev_num, []).append(f)
        if not rev_map:
            return []
        latest_rev_num = max(rev_map.keys())
        latest_rev_str = f"r{latest_rev_num}"
        latest_files = rev_map[latest_rev_num]

        dl_dir = gw_root.parent / 'Download'
        dl_dir.mkdir(parents=True, exist_ok=True)

        # 1. Download any missing pc92XX_mobile_and.{pak,ucas,utoc} containers
        #    Strictly skip protected HAYO theme slots (PROTECTED_LIVEDATA_PREFIXES).
        for f in latest_files:
            p = str(f.get('path') or '')
            fname = p.rsplit('/', 1)[-1]
            exp_sz = int(f.get('size') or 0)
            if is_protected_livedata_filename(fname):
                continue
            if fname.startswith('pc9') and '_mobile_and.' in fname and exp_sz > 0:
                dst_ld = ld_dir / fname
                if not dst_ld.exists() or dst_ld.stat().st_size != exp_sz:
                    url = f"https://d1ln4m3c7n87ju.cloudfront.net/{p}"
                    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
                    with urllib.request.urlopen(req, timeout=25, context=_ssl_ctx()) as resp:
                        data = resp.read()
                    if len(data) == exp_sz:
                        tmp_f = ld_dir / (fname + '.tmp')
                        tmp_f.write_bytes(data)
                        tmp_f.replace(dst_ld)
                        print(f"[CDN-AutoSync] Downloaded new livedata container {fname} ({len(data):,} bytes) from {latest_rev_str}")
                if dst_ld.exists():
                    dst_dl = dl_dir / fname
                    if not dst_dl.exists() or dst_dl.stat().st_size != dst_ld.stat().st_size:
                        try:
                            shutil.copy2(dst_ld, dst_dl)
                        except Exception:
                            pass

        # 2. Check if latest_rev_str dt870_mobile_and.cpk has already been merged
        meta_file = ld_dir / 'kipas_sync_meta.json'
        meta = {}
        if meta_file.exists():
            try:
                meta = json.loads(meta_file.read_text(encoding='utf-8'))
            except Exception:
                meta = {}
        if meta.get('last_cdn_rev') == latest_rev_str or latest_rev_num <= 149990:
            return []

        cpk_entry = next((f for f in latest_files if str(f.get('path') or '').endswith('/dt870_mobile_and.cpk')), None)
        if not cpk_entry:
            return []

        url_cpk = f"https://d1ln4m3c7n87ju.cloudfront.net/{cpk_entry['path']}"
        req_cpk = urllib.request.Request(url_cpk, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req_cpk, timeout=30, context=_ssl_ctx()) as resp:
            cdn_cpk_bytes = resp.read()

        if len(cdn_cpk_bytes) < 32 or cdn_cpk_bytes[:4] != b'CPK ':
            print(f"[CDN-AutoSync] Skipping non-CPK response for {latest_rev_str} dt870_mobile_and.cpk ({len(cdn_cpk_bytes)} B)")
            return []

        try:
            cdn_nat = diy_native.Native(cdn_cpk_bytes)
        except (KeyError, ValueError) as cpk_err:
            print(f"[CDN-AutoSync] Skipping incompatible {latest_rev_str} dt870_mobile_and.cpk ({cpk_err})")
            meta['last_cdn_rev'] = latest_rev_str
            meta_file.write_text(json.dumps(meta), encoding='utf-8')
            return []
        cur_nat = diy_native.Native(cpk_path.read_bytes())
        new_cdn_var_cids = sorted(set(cdn_nat.variations.keys()) - set(cur_nat.variations.keys()))
        new_cdn_p_cids = sorted(set(cdn_nat.players.keys()) - set(cur_nat.players.keys()))

        if new_cdn_p_cids or new_cdn_var_cids:
            # Merge our existing custom cards on top of the new official CDN CPK
            players = dict(cdn_nat.players)
            versions = dict(cdn_nat.variations)
            appearance = dict(cdn_nat.appearances)
            for k, v in cur_nat.players.items():
                if k not in players:
                    players[k] = v
            for k, v in cur_nat.variations.items():
                if k not in versions:
                    versions[k] = v
            for k, v in cur_nat.appearances.items():
                if k not in appearance:
                    appearance[k] = v

            pr_cdn, _ = diy_native.decode_wesys(cdn_nat.packed['common/etc/pesdb/PlayerVariationPrSkill.bin'])
            pr_cur, _ = diy_native.decode_wesys(cur_nat.packed['common/etc/pesdb/PlayerVariationPrSkill.bin'])
            pr_records = {
                struct.unpack_from('<Q', pr_cur, off)[0]: pr_cur[off:off+16]
                for off in range(0, len(pr_cur) - 15, 16)
            }
            for off in range(0, len(pr_cdn) - 15, 16):
                pr_records[struct.unpack_from('<Q', pr_cdn, off)[0]] = pr_cdn[off:off+16]

            cdn_names = cdn_nat.plain[diy_native.NAMES]
            cdn_lines_set = set(cdn_names.decode('utf-8', errors='replace').splitlines())
            cur_lines = cur_nat.plain[diy_native.NAMES].decode('utf-8', errors='replace').splitlines()
            extra_lines = [ln + '\r\n' for ln in cur_lines if ln.strip() and ln not in cdn_lines_set]
            sep = b'' if cdn_names.endswith((b'\r', b'\n')) else b'\r\n'
            new_names = cdn_names + sep + ''.join(extra_lines).encode('ascii')

            changes = {
                diy_native.PLAYER: b''.join(players[k] for k in sorted(players)),
                diy_native.VAR: b''.join(versions[k] for k in sorted(versions)),
                diy_native.APP: b''.join(appearance[k] for k in sorted(appearance)),
                diy_native.NAMES: new_names,
                'common/etc/pesdb/PlayerVariationPrSkill.bin': b''.join(pr_records[k] for k in sorted(pr_records)),
            }
            h = cdn_nat.h
            updates = {}
            raw = bytearray(cdn_nat.raw[:h['ContentOffset']])
            base_off = min(h['TocOffset'], h['ContentOffset'])
            total = 0
            for i, row in enumerate(cdn_nat.rows):
                path = row['DirName'] + '/' + row['FileName']
                if path in changes:
                    payload = diy_native.wesys_like(cdn_nat.packed[path], changes[path])
                elif path.endswith('/string/all_diff.str'):
                    payload = _ensure_all_diff_custom_skills(cdn_nat.packed[path], cur_nat.packed.get(path))
                else:
                    payload = cdn_nat.packed[path]
                raw.extend(bytes((-len(raw)) % h['Align']))
                updates[(i, 'FileOffset')] = len(raw) - base_off
                sz = len(payload)
                updates[(i, 'FileSize')] = sz
                updates[(i, 'ExtractSize')] = sz
                raw.extend(payload)
                total += sz
            header_updates = {
                (0, 'ContentSize'): len(raw) - h['ContentOffset'],
                (0, 'EnabledPackedSize'): total,
                (0, 'EnabledDataSize'): total,
            }
            for offset, plain, cells in ((h['TocOffset'], cdn_nat.tp, updates), (0, cdn_nat.hp, header_updates)):
                length = struct.unpack_from('<Q', cdn_nat.raw, offset + 8)[0]
                raw[offset + 16 : offset + 16 + length] = diy_native.encode_utf_like(
                    cdn_nat.raw[offset + 16 : offset + 16 + length],
                    diy_native.patch_utf(plain, cells),
                )
            merged_bytes = bytes(raw)
            _atomic_write_cpk(cpk_path, merged_bytes)
            (ld_dir / '.mod73_custom_cpk').write_text(CUSTOM_CPK_TAG)
            for extra_cpk in (
                dl_dir / 'dt870_mobile_and.cpk',
                gw_root / 'custom-resources' / 'legends-v10' / 'dt870_mobile_and.cpk',
            ):
                try:
                    _atomic_write_cpk(extra_cpk, merged_bytes)
                except Exception:
                    pass
            _notify_cpk_updated(gw_root)
            print(f"[CDN-AutoSync] Merged {latest_rev_str} dt870_mobile_and.cpk (+{len(new_cdn_p_cids)} players, +{len(new_cdn_var_cids)} variations, 18 all_diff.str custom skills preserved)")

        meta['last_cdn_rev'] = latest_rev_str
        meta_file.write_text(json.dumps(meta), encoding='utf-8')
    except Exception as e:
        print(f"[CDN-AutoSync] Notice: {e}")
    return new_cdn_var_cids


def sync(livedata_dir: Path = None) -> dict:
    global _LAST_SYNC_TS
    now = time.time()
    if now - _LAST_SYNC_TS < 45.0:
        return {"status": "throttled"}
    if not _SYNC_LOCK.acquire(blocking=False):
        return {"status": "busy"}

    try:
        _LAST_SYNC_TS = now
        if not is_online("efhub.com", 443, timeout=3.0):
            return {"status": "offline"}

        gw_root = get_gateway_root()
        ld_dir = Path(livedata_dir) if livedata_dir else (gw_root / 'livedata')
        cpk_path = ld_dir / 'dt870_mobile_and.cpk'
        if not cpk_path.exists():
            return {"status": "no_cpk"}

        import club_store
        import diy_native
        import player_teams
        import player_skills
        import player_training
        import recommended_allocation
        import developed_preview

        db_path = getattr(club_store, 'DB', None) or (gw_root / 'outputs' / 'efootball' / 'local-club.sqlite3')
        db_path = Path(db_path)
        if not db_path.exists():
            return {"status": "no_db"}

        # First check Konami CloudFront CDN via Kipas server_assets.json for new pc92XX containers & CPK revisions
        cdn_new_vars = _sync_konami_cdn_livedata(ld_dir, cpk_path, gw_root, diy_native)

        efhub_ids = fetch_efhub_new_player_ids(max_cards=100)
        for c_v in cdn_new_vars:
            if c_v not in efhub_ids:
                efhub_ids.append(c_v)
        if not efhub_ids:
            return {"status": "empty_feed"}

        conn = sqlite3.connect(db_path, timeout=30.0)
        try:
            conn.execute("PRAGMA busy_timeout=30000")
            qc = conn.execute("PRAGMA quick_check").fetchone()
            if not qc or qc[0] != 'ok':
                return {"status": "db_unhealthy"}
            owned_ids = {int(r[0]) for r in conn.execute("SELECT id FROM gameplayers").fetchall()}
            mc_ids = {int(r[0]) for r in conn.execute("SELECT card_id FROM managed_cards").fetchall()}
        finally:
            conn.close()

        nat = diy_native.Native(cpk_path.read_bytes())
        missing_cids = [
            cid for cid in efhub_ids
            if cid not in owned_ids or cid not in mc_ids or cid not in nat.players or cid not in nat.variations
        ]
        if not missing_cids:
            return {"status": "up_to_date", "checked": len(efhub_ids)}

        print(f"[eFHUB-AutoSync] Found {len(missing_cids)} new eFHUB cards to sync: {missing_cids[:10]}...")
        profiles = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            fmap = {ex.submit(fetch_efhub_player_profile, cid): cid for cid in missing_cids}
            for fut in concurrent.futures.as_completed(fmap):
                cid = fmap[fut]
                try:
                    prof = fut.result()
                    if prof:
                        profiles[cid] = prof
                except Exception:
                    pass

        if not profiles:
            return {"status": "no_profiles_fetched"}

        ordered_sync_cids = [cid for cid in missing_cids if cid in profiles]

        # 1. Dynamically synthesize any missing native records into dt870_mobile_and.cpk
        need_cpk_repack = any(cid not in nat.players or cid not in nat.variations for cid in ordered_sync_cids)
        if need_cpk_repack:
            players = dict(nat.players)
            versions = dict(nat.variations)
            appearance = dict(nat.appearances)
            pr_plain_orig, _ = diy_native.decode_wesys(nat.packed['common/etc/pesdb/PlayerVariationPrSkill.bin'])
            pr_records = {
                struct.unpack_from('<Q', pr_plain_orig, off)[0]: pr_plain_orig[off:off+16]
                for off in range(0, len(pr_plain_orig) - 15, 16)
            }
            orig_names_bytes = nat.plain[diy_native.NAMES]
            base_names_set = set(orig_names_bytes.decode('utf-8', errors='replace').splitlines())
            new_alias_lines = []

            # Reference donor cards for u64[8] top 16 bits by card family
            bg_donors = {
                'bigtime': 89139361874801 if 89139361874801 in players else next((k for k in players if str(k).startswith('8913')), 106735843043104),
                'epic': 88046292831706 if 88046292831706 in players else next((k for k in players if str(k).startswith('8804')), 106735843043104),
                'showtime': 106735843043104 if 106735843043104 in players else next((k for k in players if str(k).startswith(('1067', '1068'))), 106735843043104),
                'highlight': 105850005992818 if 105850005992818 in players else next((k for k in players if str(k).startswith(('1058', '1059'))), 106735843043104),
                'potw': 52897354245920 if 52897354245920 in players else next((k for k in players if str(k).startswith(('528', '529'))), 106735843043104),
            }

            for cid in ordered_sync_cids:
                if cid in players and cid in versions:
                    continue
                prof = profiles[cid]
                s_cid = str(cid)
                base_id = cid & 0x3FFFF
                same_player_cands = sorted(k for k in players if (k & 0x3FFFF) == base_id and k != cid)
                if same_player_cands:
                    tmpl_cid = same_player_cands[-1]
                    has_same_player = True
                else:
                    tmpl_cid = bg_donors['showtime']
                    has_same_player = False

                if s_cid.startswith('8913'):
                    fam = 'bigtime'
                elif s_cid.startswith('8804'):
                    fam = 'epic'
                elif s_cid.startswith(('1067', '1068')):
                    fam = 'showtime'
                elif s_cid.startswith(('528', '529')):
                    fam = 'potw'
                else:
                    fam = 'highlight'

                tmpl_pb = players[tmpl_cid]
                bits = int.from_bytes(tmpl_pb[:88], 'little')
                donor_bits = int.from_bytes(players[bg_donors[fam]][:88], 'little')
                bits = _set_bits(bits, 560, 16, (donor_bits >> 560) & 0xFFFF)
                bits = _set_bits(bits, 64, 64, cid)
                bits = _set_bits(bits, 128, 16, int(prof.get('teamId') or 109))

                b0, b1 = _map_boosters(cid, int(prof.get('boostId') or 0), int(prof.get('boostId2') or 0))
                bits = _set_bits(bits, 308, 8, b0)
                bits = _set_bits(bits, 288, 10, b1)

                s1 = ATK_STYLE_MAP.get(str(prof.get('playingStyle') or '').strip().lower(), (bits >> 374) & 0x3F)
                s2_str = str(prof.get('playingStyleDefensive') or '').strip().lower()
                s2 = DEF_STYLE_MAP.get(s2_str, (bits >> 440) & 0x3F) if s2_str and s2_str != '$undefined' else ((bits >> 440) & 0x3F)
                bits = _set_bits(bits, 374, 6, s1)
                bits = _set_bits(bits, 440, 6, s2)

                pos_code = POS_NAME_TO_CODE.get(str(prof.get('position') or 'CF').upper(), 12)
                bits = _set_bits(bits, 556, 4, pos_code)
                if pos_code in POS_PROF_BOFFS:
                    bits = _set_bits(bits, POS_PROF_BOFFS[pos_code], 2, 2)

                bs = prof.get('baseStats') or {}
                for stat_k, (boff, width, bias) in EFHUB_STAT_BITFIELDS.items():
                    if stat_k in bs:
                        raw_v = max(0, min((1 << width) - 1, int(bs[stat_k]) - bias))
                        bits = _set_bits(bits, boff, width, raw_v)

                bits = _set_bits(bits, 536, 5, max(5, min(31, int(prof.get('age') or 24) - 10)))
                bits = _set_bits(bits, 248, 6, max(0, min(63, int(prof.get('height') or 180) - 164)))
                bits = _set_bits(bits, 280, 5, max(0, min(31, int(prof.get('weight') or 75) - 62)))
                bits = _set_bits(bits, 654, 1, int(prof.get('preferredFoot') or 0))
                bits = _set_bits(bits, 478, 2, max(0, min(3, int(prof.get('weakFootUsage') or 2))))
                bits = _set_bits(bits, 578, 2, max(0, min(3, int(prof.get('weakFootAccuracy') or 2))))

                name_tail = tmpl_pb[88:] if has_same_player else _encode_name_slots(tmpl_pb, prof['name'], prof.get('nameJa', ''), prof.get('nameZh', ''))
                players[cid] = bits.to_bytes(88, 'little') + name_tail

                var_rec = bytearray(168)
                struct.pack_into('<Q', var_rec, 0, cid)
                pack_label = b"eFHUB Live Dynamic Update"
                var_rec[12:12+len(pack_label)] = pack_label
                versions[cid] = bytes(var_rec)

                app_src = appearance.get(tmpl_cid) or appearance.get(base_id) or next(iter(appearance.values()))
                appearance[cid] = struct.pack('<Q', cid) + app_src[8:]

                pr_sids = []
                for sk_name in prof.get('skills') or []:
                    if sk_name in SHOWTIME_PR_SKILL_IDS:
                        sid = SHOWTIME_PR_SKILL_IDS[sk_name]
                        if sid not in pr_sids:
                            pr_sids.append(sid)
                while len(pr_sids) < 3:
                    pr_sids.append(74)
                packed_sk = (pr_sids[0] & 0x7F) | ((pr_sids[1] & 0x7F) << 7) | ((pr_sids[2] & 0x7F) << 14)
                pr_records[cid] = struct.pack('<QII', cid, packed_sk, 0)

                # Portrait & pack background fallback aliases in filenameConvTable.csv
                pack_num = (cid >> 28) & 0xFFF
                if fam == 'showtime':
                    for sfx, tgt in (('b02', '0601_540_b02'), ('f01', '0601_527_f01'), ('f02', '0601_493_f02'), ('f04', '0601_493_f04'), ('m01', '0601_536_m01')):
                        ln = f"0601_{pack_num}_{sfx},{tgt}\r\n"
                        if ln.strip() not in base_names_set and ln not in new_alias_lines:
                            new_alias_lines.append(ln)
                elif fam == 'highlight':
                    for sfx, tgt in (('b02', '0600_1313_b02'), ('f01', '0600_1313_f01'), ('f02', '0600_1313_f02'), ('f04', '0600_1313_f04'), ('m01', '0600_1315_m01')):
                        ln = f"0600_{pack_num}_{sfx},{tgt}\r\n"
                        if ln.strip() not in base_names_set and ln not in new_alias_lines:
                            new_alias_lines.append(ln)

                if tmpl_cid < 1000000:
                    l1 = f"{cid}_,{tmpl_cid}_\r\n"
                    l2 = f"{cid}_l,{tmpl_cid}_\r\n"
                else:
                    l1 = f"{cid}_,{tmpl_cid}_\r\n"
                    l2 = f"{cid}_l,{tmpl_cid}_l\r\n"
                for ln in (l1, l2):
                    if ln.strip() not in base_names_set and ln not in new_alias_lines:
                        new_alias_lines.append(ln)

            sep = b'' if orig_names_bytes.endswith((b'\r', b'\n')) else b'\r\n'
            new_names_bytes = orig_names_bytes + sep + ''.join(new_alias_lines).encode('ascii')
            new_pr_bytes = b''.join(pr_records[k] for k in sorted(pr_records))

            changes = {
                diy_native.PLAYER: b''.join(players[k] for k in sorted(players)),
                diy_native.VAR: b''.join(versions[k] for k in sorted(versions)),
                diy_native.APP: b''.join(appearance[k] for k in sorted(appearance)),
                diy_native.NAMES: new_names_bytes,
                'common/etc/pesdb/PlayerVariationPrSkill.bin': new_pr_bytes,
            }
            h = nat.h
            updates = {}
            raw = bytearray(nat.raw[:h['ContentOffset']])
            base_off = min(h['TocOffset'], h['ContentOffset'])
            total = 0
            for i, row in enumerate(nat.rows):
                path = row['DirName'] + '/' + row['FileName']
                if path in changes:
                    payload = diy_native.wesys_like(nat.packed[path], changes[path])
                elif path.endswith('/string/all_diff.str'):
                    payload = _ensure_all_diff_custom_skills(nat.packed[path])
                else:
                    payload = nat.packed[path]
                raw.extend(bytes((-len(raw)) % h['Align']))
                updates[(i, 'FileOffset')] = len(raw) - base_off
                sz = len(payload)
                updates[(i, 'FileSize')] = sz
                updates[(i, 'ExtractSize')] = sz
                raw.extend(payload)
                total += sz

            header_updates = {
                (0, 'ContentSize'): len(raw) - h['ContentOffset'],
                (0, 'EnabledPackedSize'): total,
                (0, 'EnabledDataSize'): total,
            }
            for offset, plain, cells in ((h['TocOffset'], nat.tp, updates), (0, nat.hp, header_updates)):
                length = struct.unpack_from('<Q', nat.raw, offset + 8)[0]
                raw[offset + 16 : offset + 16 + length] = diy_native.encode_utf_like(
                    nat.raw[offset + 16 : offset + 16 + length],
                    diy_native.patch_utf(plain, cells),
                )

            new_cpk_bytes = bytes(raw)
            _atomic_write_cpk(cpk_path, new_cpk_bytes)
            (ld_dir / '.mod73_custom_cpk').write_text(CUSTOM_CPK_TAG)

            # Mirror updated CPK atomically to Download/ and custom-resources/legends-v10/
            for extra_cpk in (
                gw_root.parent / 'Download' / 'dt870_mobile_and.cpk',
                gw_root / 'custom-resources' / 'legends-v10' / 'dt870_mobile_and.cpk',
            ):
                try:
                    _atomic_write_cpk(extra_cpk, new_cpk_bytes)
                except Exception:
                    pass
            _notify_cpk_updated(gw_root)

            nat = diy_native.Native(new_cpk_bytes)
            print(f"[eFHUB-AutoSync] Repacked dt870_mobile_and.cpk ({len(new_cpk_bytes):,} bytes) with {len(ordered_sync_cids)} new cards!")

        # 2. Insert into local-club.sqlite3 (managed_cards, player_pool, gameplayers, careerplan, Banner 7000)
        conn = sqlite3.connect(db_path, timeout=30.0)
        try:
            conn.execute("PRAGMA busy_timeout=30000")
            qc2 = conn.execute("PRAGMA quick_check").fetchone()
            if not qc2 or qc2[0] != 'ok':
                return {"status": "db_unhealthy"}
            param_map = _derive_param_map(nat, conn)
            pr_plain, _ = diy_native.decode_wesys(nat.packed['common/etc/pesdb/PlayerVariationPrSkill.bin'])
            pr_skills_by_cid = {}
            for off in range(0, len(pr_plain) - 15, 16):
                cid_v = struct.unpack_from('<Q', pr_plain, off)[0]
                pk_v = struct.unpack_from('<I', pr_plain, off + 8)[0]
                s_list = []
                for sh in (0, 7, 14):
                    sid = (pk_v >> sh) & 0x7F
                    if sid != 74 and sid in player_skills.PARAMETER_BY_SKILL:
                        s_list.append(sid)
                if s_list:
                    pr_skills_by_cid[cid_v] = s_list

            ATK_IDS = {1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15, 18, 19, 20, 21, 22, 34, 35}
            DEF_IDS = {9, 16, 17, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33}

            mx_ser = int((conn.execute("SELECT MAX(serial) FROM gameplayers").fetchone() or [920000])[0] or 920000) + 1
            max_acq = int((conn.execute("SELECT MAX(acquired_at) FROM gameplayers WHERE typeof(acquired_at)='integer'").fetchone() or [1795600000])[0] or 1795600000)
            base_acq = max(int(time.time()), max_acq + 100)
            total_to_add = len(ordered_sync_cids)
            added_count = 0

            for rank_idx, cid in enumerate(ordered_sync_cids):
                if cid not in nat.players:
                    continue
                prof = profiles[cid]
                s_cid = str(cid)
                lvl_limit = max(1, int(prof.get('levelCap') or 33))
                p_bin = nat.players[cid]
                bits = int.from_bytes(p_bin[:88], 'little')
                params = [0] * 147
                for idx, spec in param_map.items():
                    if spec[0] == 'CONST':
                        params[idx] = spec[1]
                    else:
                        _, boff, width, bias = spec
                        params[idx] = ((bits >> boff) & ((1 << width) - 1)) + bias

                s1 = (bits >> 374) & 63
                s2 = (bits >> 440) & 63
                atk = s1 if s1 in ATK_IDS else (s2 if s2 in ATK_IDS else 0)
                dfn = s2 if s2 in DEF_IDS else (s1 if s1 in DEF_IDS else 0)
                play_style = [int(atk), int(dfn)]
                params[61] = play_style[0]
                params[62] = play_style[1]
                params[50] = 0
                params[59] = 0

                for sid in pr_skills_by_cid.get(cid, []):
                    p_idx = player_skills.PARAMETER_BY_SKILL.get(sid)
                    if p_idx is not None and p_idx < 147:
                        params[p_idx] = 1
                for sk_name in prof.get('skills') or []:
                    if sk_name in SKILL_MAP:
                        params[SKILL_MAP[sk_name]] = 1

                skills = sorted({INV_SKILL_NAME[i] for i in range(67, 144) if params[i] == 1 and i in INV_SKILL_NAME})
                team_or_nat = (bits >> 128) & 0xFFFF
                base_team_id, base_nat_id = player_teams.split_base_teams(team_or_nat, 0)
                b0 = (bits >> 308) & 0xFF
                b1 = (bits >> 288) & 0x3FF
                booster_list = [int(b0), int(b1), 0]
                params[144] = booster_list[0]
                params[145] = booster_list[1]
                params[146] = 0

                card_def = {
                    "_nation_id": int(params[43]),
                    "_overall": int(prof.get('overallRating') or 85),
                    "_skills": skills,
                    "acquisition_date": 0,
                    "additional_position": [],
                    "additional_skill_id": [],
                    "assist": 0,
                    "default_rarity": 5,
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
                    "play_style": play_style,
                    "red_card": 0,
                    "sell_gp": 0,
                    "sell_item_list": [],
                    "type": "NORMAL",
                    "uniform_number": 0,
                }
                dev_c = developed_preview.developed(copy.deepcopy(card_def), {})
                card_def["_overall"] = int(dev_c.get("_overall") or prof.get("overallRating") or 95)

                if s_cid.startswith('8913'):
                    ct, st = 'BigTime', 'bigtime'
                elif s_cid.startswith('8804'):
                    ct, st = 'legend', 'epic'
                elif s_cid.startswith(('1067', '1068')):
                    ct, st = 'featured', 'showtime'
                elif s_cid.startswith(('528', '529')):
                    ct, st = 'featured', 'potw'
                else:
                    ct, st = 'featured', 'highlight'

                payload_str = json.dumps(card_def, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
                fp = hashlib.sha256(payload_str.encode('utf-8')).hexdigest()
                ev = json.dumps({"source": "efhub_live_autosync", "version": "dynamic"}, separators=(',', ':'))
                conn.execute(
                    "INSERT OR REPLACE INTO managed_cards(card_id, fingerprint, payload, card_type, subtype, evidence) VALUES (?,?,?,?,?,?)",
                    (s_cid, fp, payload_str, ct, st, ev)
                )
                conn.execute(
                    "INSERT OR REPLACE INTO player_pool(id, serial, rarity, json) VALUES (?,0,5,?)",
                    (int(cid), payload_str)
                )

                # Build Max-Level Condition-A owned card
                owned = copy.deepcopy(card_def)
                bgt = max(0, (lvl_limit - 1) * 2)
                base_p = list(owned["parameters"])
                base_p[41] = 4
                base_p[42] = 2
                if bgt > 0:
                    tr_p, alloc = recommended_allocation.apply_to_parameters(base_p, base_p[0], bgt)
                else:
                    tr_p, alloc = list(base_p), {}
                tr_p[41] = 4
                tr_p[42] = 2
                tr_p[144] = booster_list[0]
                tr_p[145] = booster_list[1]
                tr_p[146] = 0
                owned["parameters"] = tr_p
                owned["_careerplan_base_parameters"] = base_p
                crv = player_training.level_curve({"level_info": {"level": lvl_limit, "level_limit": lvl_limit}}) if lvl_limit > 1 else []
                owned["level_info"] = {
                    "customize_point": max(0, bgt - sum(alloc.values())),
                    "exp_current_level": 0,
                    "exp_to_next_level": 0,
                    "exp_total": int(sum(crv)),
                    "level": lvl_limit,
                    "level_limit": lvl_limit,
                }
                acq_ts = base_acq + (total_to_add - rank_idx) * 10
                ser_row = conn.execute("SELECT serial FROM gameplayers WHERE id=?", (int(cid),)).fetchone()
                ser = int(ser_row[0]) if ser_row else (mx_ser + added_count)
                owned["gameplayer_id"] = {"id": int(cid), "serial": ser}
                owned["acquisition_date"] = int(acq_ts)
                owned["is_lock"] = "YES"
                for k_pop in ("additional_position", "additional_skill_id", "additional_skill", "is_skill_added",
                              "_level_training_curve", "_training_auto_allocation", "_editor_ability_caps"):
                    owned.pop(k_pop, None)

                conn.execute(
                    "INSERT OR REPLACE INTO gameplayers(id, serial, json, source, acquired_at) VALUES (?,?,?,?,?)",
                    (int(cid), ser, json.dumps(owned, ensure_ascii=False, separators=(',', ':')), "efhub_live_autosync", int(acq_ts))
                )
                conn.execute("DELETE FROM careerplan WHERE id=? AND serial=?", (int(cid), ser))
                for cat_k, pts_k in alloc.items():
                    if int(pts_k) > 0:
                        conn.execute(
                            "INSERT INTO careerplan(id, serial, category, points, at) VALUES (?,?,?,?,?)",
                            (int(cid), ser, str(cat_k), int(pts_k), "2026-11-16 00:00:00")
                        )
                added_count += 1

                # Update in-memory player_names if loaded
                try:
                    pn_mod = sys.modules.get('player_names')
                    if pn_mod and hasattr(pn_mod, '_PLAYER_DATA') and isinstance(pn_mod._PLAYER_DATA, dict):
                        pn_mod._PLAYER_DATA[s_cid] = {"name": prof['name'], "team": "", "position": prof['position']}
                except Exception:
                    pass

            # Prepend newly synced cards to Banner 7000
            if added_count > 0:
                cur_members = [int(r[0]) for r in conn.execute("SELECT card_id FROM managed_members WHERE agent_id=7000").fetchall()]
                new_members = list(ordered_sync_cids) + [m for m in cur_members if m not in ordered_sync_cids]
                new_members = new_members[:50]
                conn.execute("DELETE FROM managed_members WHERE agent_id=7000")
                for m_cid in new_members:
                    conn.execute("INSERT INTO managed_members(agent_id, card_id, weight) VALUES (7000, ?, 100)", (str(m_cid),))

                cover_ids = new_members[:3]
                pickups = []
                for c_id in cover_ids:
                    r_mc = conn.execute("SELECT payload FROM managed_cards WHERE card_id=?", (str(c_id),)).fetchone()
                    if r_mc:
                        d_mc = json.loads(r_mc[0])
                        for k_d in list(d_mc.keys()):
                            if str(k_d).startswith('_'):
                                d_mc.pop(k_d, None)
                        pickups.append(d_mc)
                ag_row = conn.execute("SELECT json FROM agents WHERE agent_id=7000").fetchone()
                if ag_row and pickups:
                    ag_obj = json.loads(ag_row[0])
                    ag_obj["pickup_list"] = pickups
                    ag_obj["banner_a_pickup_list"] = copy.deepcopy(pickups)
                    ag_obj["banner_c_pickup_list"] = copy.deepcopy(pickups)
                    ag_obj["player_list_total"] = len(new_members)
                    conn.execute("UPDATE agents SET json=? WHERE agent_id=7000", (json.dumps(ag_obj, ensure_ascii=False, separators=(',', ':')),))

            conn.commit()
            print(f"[eFHUB-AutoSync] Successfully synced and granted {added_count} new eFHUB cards!")
            return {"status": "synced", "added": added_count, "cids": ordered_sync_cids}
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise
        finally:
            conn.close()
    except Exception as exc:
        print(f"[eFHUB-AutoSync] Notice: {exc}")
        return {"status": "error", "reason": str(exc)}
    finally:
        _SYNC_LOCK.release()


if __name__ == "__main__":
    print(sync())
