import os, sys, marshal, types, json, zipfile, hashlib
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from paths_config import GATEWAY_TOOLS_DIR, MODIFIED_ASSETS, WORK_DIR

# 1. Read original _protected_runtime.pyc to extract constants and existing untouched payloads
app_imy_src_dir = Path(os.environ.get('HAYO_APP_IMY_DIR', str(WORK_DIR / 'app_imy_v14'))).expanduser().resolve()
orig_path = app_imy_src_dir / '_protected_runtime.pyc'
with open(orig_path, 'rb') as f:
    f.seek(16)
    orig_code = marshal.load(f)

parts = orig_code.co_consts[6]
key = bytes(a ^ b for a, b in zip(*parts))
aesgcm = AESGCM(key)
aad_prefix = orig_code.co_consts[4]
magic = orig_code.co_consts[5]
business_list = list(orig_code.co_consts[145])

# Preserve ALL 69 original payloads without replacing gate_logic or opponent_squad!
payloads = {}
for i in range(7, 145, 2):
    name = orig_code.co_consts[i]
    enc = orig_code.co_consts[i+1]
    payloads[name] = enc

print(f'[+] Preserved {len(payloads)} original V14 payloads.')

# 1b. Patch legacy brand constants inside protected club_store & account_state bytecode
#     (preserves save_manager '73efootball-save' .efsave format magic strictly untouched!)
def _patch_code_consts(co, str_map):
    changed = False
    new_consts = []
    for val in co.co_consts:
        if isinstance(val, types.CodeType):
            sub, sub_chg = _patch_code_consts(val, str_map)
            new_consts.append(sub)
            changed = changed or sub_chg
        elif isinstance(val, str) and val in str_map:
            new_consts.append(str_map[val])
            changed = True
        else:
            new_consts.append(val)
    if not changed:
        return co, False
    return co.replace(co_consts=tuple(new_consts)), True

_PAYLOAD_BRAND_PATCHES = {
    'club_store': {
        't.me/efootball_73': 't.me/Hayoyoyoj',
    },
    'account_state': {
        'niuniu73': 'Hayoyoyoj',
        'eFotball7373': 'HAYOFOOTBALL',
    },
}
for _pm_name, _pm_map in _PAYLOAD_BRAND_PATCHES.items():
    if _pm_name in payloads:
        _raw_enc = payloads[_pm_name]
        _aad = aad_prefix + _pm_name.encode('ascii') + magic
        _dec = aesgcm.decrypt(_raw_enc[:12], _raw_enc[12:], _aad)
        _hdr = _dec[:16]
        _co_orig = marshal.loads(_dec[16:])
        _co_patched, _did_patch = _patch_code_consts(_co_orig, _pm_map)
        if _did_patch:
            _new_pyc = _hdr + marshal.dumps(_co_patched)
            _nonce = os.urandom(12)
            payloads[_pm_name] = _nonce + aesgcm.encrypt(_nonce, _new_pyc, _aad)
            print(f'[+] Patched brand constants in protected payload {_pm_name} -> {list(_pm_map.values())}')

# 2. Add kipas_sync, face_editor_backend, and player_names into payloads
tools_dir = GATEWAY_TOOLS_DIR
for _extra_mod in ('kipas_sync', 'face_editor_backend', 'player_names'):
    _mod_py = tools_dir / f'{_extra_mod}.py'
    with open(_mod_py, 'r', encoding='utf-8') as f:
        src = f.read()
    compiled = compile(src, f'work/tools/{_extra_mod}.py', 'exec')
    pyc_data = magic + b'\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00' + marshal.dumps(compiled)
    nonce = os.urandom(12)
    aad = aad_prefix + _extra_mod.encode('ascii') + magic
    enc = aesgcm.encrypt(nonce, pyc_data, aad)
    payloads[_extra_mod] = nonce + enc
    if _extra_mod not in business_list:
        business_list.append(_extra_mod)
    print(f'[+] Encrypted payload for {_extra_mod} ({len(payloads[_extra_mod])} bytes)')

# 2b. Compute patched pc3700_mobile_and.{utoc,ucas} sizes & SHA-256 at build time
#     (baked into _protected_runtime.pyc so legends_v10._resources() validates & auto-deploys them without extra 201MB hashing)
_mod_assets_dir = MODIFIED_ASSETS
pc3700_meta = {}
for _pc_fn in ('pc3700_mobile_and.utoc', 'pc3700_mobile_and.ucas'):
    _pc_p = _mod_assets_dir / _pc_fn
    if not _pc_p.exists():
        raise FileNotFoundError(f'Missing patched face container: {_pc_p} (run patch_pc3700_faces.py first)')
    _h = hashlib.sha256()
    with open(_pc_p, 'rb') as _fp:
        while True:
            _buf = _fp.read(1 << 20)
            if not _buf:
                break
            _h.update(_buf)
    pc3700_meta[_pc_fn] = (_pc_p.stat().st_size, _h.hexdigest())
    print(f'[+] Baked {_pc_fn}: bytes={pc3700_meta[_pc_fn][0]:,}, sha256={pc3700_meta[_pc_fn][1]}')

_dt870_p = _mod_assets_dir / 'dt870_mobile_and.cpk'
if not _dt870_p.exists():
    raise FileNotFoundError(f'Missing patched dt870 CPK: {_dt870_p} (run patch_dt870_skill_strings.py first)')
_dt_h = hashlib.sha256()
with open(_dt870_p, 'rb') as _fp:
    while True:
        _buf = _fp.read(1 << 20)
        if not _buf:
            break
        _dt_h.update(_buf)
dt870_meta = (_dt870_p.stat().st_size, _dt_h.hexdigest())
print(f'[+] Baked dt870_mobile_and.cpk: bytes={dt870_meta[0]:,}, sha256={dt870_meta[1]}')

CUSTOM_CPK_TAG = 'r149990_hayo_v48_ibra_barca_new48'
_EXPECTED_V48_PC9971_META = {
    'pak': (365, '13144207fdb056f9c311f43086a8eff02fce0ba6096877984b09befbb39ff7b6'),
    'utoc': (22661, '743edcb3642fe0b6088d8b50054b332956b762ddd75f20e9e22c23ebdc1e1711'),
    'ucas': (19731312, '8fe8a2147bdeb017011303d51fedcd5d04a830dfcfb6641f0caf1d6638266fe8'),
}

pc9971_meta = {}
for _ext in ('pak', 'ucas', 'utoc'):
    _p9971 = _mod_assets_dir / f'pc9971_mobile_and.{_ext}'
    if not _p9971.exists():
        raise FileNotFoundError(f'Missing Wave 1B UI theme container: {_p9971} (run build_hayo_pc9271_theme.py first)')
    _h9971 = hashlib.sha256()
    with open(_p9971, 'rb') as _fp:
        while True:
            _buf = _fp.read(1 << 20)
            if not _buf:
                break
            _h9971.update(_buf)
    pc9971_meta[_ext] = (_p9971.stat().st_size, _h9971.hexdigest())
    if pc9971_meta[_ext] != _EXPECTED_V48_PC9971_META[_ext]:
        raise ValueError(
            f'v48 pc9971_mobile_and.{_ext} mismatch: got {pc9971_meta[_ext]}, '
            f'expected {_EXPECTED_V48_PC9971_META[_ext]}'
        )
    print(f'[+] Baked pc9971_mobile_and.{_ext}: bytes={pc9971_meta[_ext][0]:,}, sha256={pc9971_meta[_ext][1]}')

_R151148_URL_PREFIX = 'https://d1ln4m3c7n87ju.cloudfront.net/livedata/202612/baff6920809347d222d99bd164649ff08c6c12c0ff8d9c583022d2db20258920/r151148'
_EXPECTED_R151148_PC927X_META = {
    'pc9271': {
        'pak': (2291365, '192bfdd3096f63f60ecaa0cdb453822747ae2a357e69114a71c9c1b473230c60'),
        'ucas': (34604864, 'd9a831e3101dd6c57e566151936d2957426c4289322955dc8f1d52ab1495be6d'),
        'utoc': (275871, '67caf5af20ede2d985b61e3fe14ad83c8d2b65a35aa3ea0e7b93d0257d9b036d'),
    },
    'pc9272': {
        'pak': (365, '1747de72e43578c60319dc98c1169f0b84db31fe3f2b9d6689e7b13c051affcb'),
        'ucas': (448, 'b91abfb30f48619d6f4652c8ddf5d13516301f8ad5a4998e72e867dc6d7590a4'),
        'utoc': (422, '80083abb494600cea860d92fb86f6fd0aa47361d54e82ac506f9c92e3a43f634'),
    },
    'pc9273': {
        'pak': (365, '6b61c230f71a72f0bafbeb17b81002cb50fce795bcd7e7eea7dada926fa94a55'),
        'ucas': (1852672, '9cd0476bcd7e3aacb239bde0c01d27dee49e68e37cccf6a647fbe2ad426a86a3'),
        'utoc': (18806, '75084ce89db529a3e740ddcf566a4f950b4dee95f2a04001ddf9b97a46febe5d'),
    },
    'pc9274': {
        'pak': (365, '64cfec71e1f05125a8d834db9510e2630d57516c16e6afc8f8700102b0ce226d'),
        'ucas': (353776, '40b65a54b80e57efa0e5156a0166dfdb6326cfa0dfabf523b2fd74217abad767'),
        'utoc': (4637, 'd6758c42e76804f1be56322c3423612227313702a1a0f6071cd49733df9f4639'),
    },
}
_r151148_dir = _mod_assets_dir / 'r151148_livedata'
r151148_pc927x_meta = {}
for _pc_nm in ('pc9271', 'pc9272', 'pc9273', 'pc9274'):
    r151148_pc927x_meta[_pc_nm] = {}
    for _ext in ('pak', 'ucas', 'utoc'):
        _p927x = _r151148_dir / f'{_pc_nm}_mobile_and.{_ext}'
        if not _p927x.is_file():
            raise FileNotFoundError(f'Missing official r151148 livedata container: {_p927x}')
        _h927x = hashlib.sha256()
        with open(_p927x, 'rb') as _fp:
            while True:
                _buf = _fp.read(1 << 20)
                if not _buf:
                    break
                _h927x.update(_buf)
        r151148_pc927x_meta[_pc_nm][_ext] = (_p927x.stat().st_size, _h927x.hexdigest())
        if r151148_pc927x_meta[_pc_nm][_ext] != _EXPECTED_R151148_PC927X_META[_pc_nm][_ext]:
            raise ValueError(
                f'r151148 {_pc_nm}_mobile_and.{_ext} mismatch: got {r151148_pc927x_meta[_pc_nm][_ext]}, '
                f'expected {_EXPECTED_R151148_PC927X_META[_pc_nm][_ext]}'
            )
    print(
        f'[+] Baked official r151148 {_pc_nm}: '
        f'pak={r151148_pc927x_meta[_pc_nm]["pak"][0]:,} B, '
        f'utoc={r151148_pc927x_meta[_pc_nm]["utoc"][0]:,} B, '
        f'ucas={r151148_pc927x_meta[_pc_nm]["ucas"][0]:,} B'
    )

_v48_grant_p = _mod_assets_dir / 'v48_upgrade_grant_payload.json'
if not _v48_grant_p.is_file():
    raise FileNotFoundError(f'Missing v48 upgrade grant payload: {_v48_grant_p}')
_v48_grant_obj = json.loads(_v48_grant_p.read_text(encoding='utf-8'))
v48_player_names = {
    str(_c['card_id']): str(_c['name'])
    for _c in (_v48_grant_obj.get('cards') or [])
    if isinstance(_c, dict) and _c.get('card_id') and _c.get('name')
}
print(f'[+] Loaded {len(v48_player_names)} v48 player display names from {_v48_grant_p.name}')

_HAYO_HOME_BANNER_COPY = {
    'home_0': ('MU 07-08 UCL LEGENDS', 'Custom-built Old Trafford 2008 Big Time XI'),
    'home_1': ('SUPER BLITZ CURLER', 'Omega Finisher \u2014 20% gauge, sharp top-corner dip'),
    'home_2': ('3D FACE STUDIO', 'Rust-accelerated LOD0 sculpting & Low-GFX face fix'),
    'home_3': ('eFHUB PLAYER MODEL', 'Exact 11-field body proportions & live player editor'),
    'home_4': ('CUSTOM HYBRID SKILLS', '5 ARM64 Show Time hybrid packs active in match'),
    'home_5': ('CHAMPIONS MATCHDAY', 'Offline tours, AI divisions & championship finals'),
    'home_6': ('HAYO FOOTBALL 26', 'UCL Broadcast Overhaul \u00b7 Rust ARM64 Engine'),
}
_prd_manifest_p = _mod_assets_dir / 'hayo_prd_banners' / 'manifest.json'
if not _prd_manifest_p.is_file():
    raise FileNotFoundError(f'Missing offline banner manifest: {_prd_manifest_p}')
_prd_manifest_obj = json.loads(_prd_manifest_p.read_text(encoding='utf-8'))
hayo_mainmenu_banners_by_file = {}
for _b_ent in _prd_manifest_obj.get('banners', []):
    _slot = str(_b_ent.get('slot') or '')
    if _slot in _HAYO_HOME_BANNER_COPY:
        _bfn = str(_b_ent.get('banner_file_name') or '').strip()
        if not _bfn:
            raise ValueError(f'Empty banner_file_name for slot {_slot} in {_prd_manifest_p}')
        hayo_mainmenu_banners_by_file[_bfn] = _HAYO_HOME_BANNER_COPY[_slot]
if len(hayo_mainmenu_banners_by_file) != 7:
    raise ValueError(
        f'Expected 7 home_0..home_6 banner_file_name mappings in {_prd_manifest_p}, got {len(hayo_mainmenu_banners_by_file)}'
    )
hayo_mainmenu_banners_list = tuple(_HAYO_HOME_BANNER_COPY[f'home_{_i}'] for _i in range(7))
print(f'[+] Baked {len(hayo_mainmenu_banners_by_file)} HAYO 26 Home Carousel banner text mappings from {_prd_manifest_p.name}')

# 3. Master template for _protected_runtime
template_src = '''import importlib.abc, importlib.util, marshal, sys, json, copy, time, shutil, types, re, base64, os
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_ROOT = None
_CIPHER = None
_AAD = __AAD_VAL__
_MAGIC = __MAGIC_VAL__
_PARTS = __PARTS_VAL__
_PAYLOADS = __PAYLOADS_VAL__
_BUSINESS = __BUSINESS_VAL__
_PC3700_META = __PC3700_META_VAL__
_DT870_META = __DT870_META_VAL__
_PC9971_META = __PC9971_META_VAL__
_R151148_PC927X_META = __R151148_PC927X_META_VAL__
_R151148_URL_PREFIX = __R151148_URL_PREFIX_VAL__
_V48_PLAYER_NAMES = __V48_PLAYER_NAMES_VAL__
CUSTOM_CPK_TAG = __CUSTOM_CPK_TAG_VAL__
_HAYO_MAINMENU_BANNERS_BY_FILE = __HAYO_MAINMENU_BANNERS_BY_FILE_VAL__
_HAYO_MAINMENU_BANNERS_LIST = __HAYO_MAINMENU_BANNERS_LIST_VAL__
_MOD73_CJK_STRIP_RE = re.compile('[\\u3000-\\u303f\\u3400-\\u4dbf\\u4e00-\\u9fff\\uf900-\\ufaff\\uff00-\\uffef]+')
_V44_STALE_PC9271_META = {
    'pc9271_mobile_and.pak': (365, '0951ccc2ea5445c4b1c21188da3ad4c8a59ecf46af39b26977a41a37b5ae667a'),
    'pc9271_mobile_and.ucas': (4491920, '3f66cefb6cb67ce691e317b7bb1fd90d5882c862b51931188f1405c8e7f3c749'),
    'pc9271_mobile_and.utoc': (22661, '62000f890a0f8dff9a79b769989f7b18b6c324de4ea2f9289385b843dc4f3fb6'),
}
_V44_STALE_PC9271_HASHES = frozenset(v[1] for v in _V44_STALE_PC9271_META.values())

def _mod73_cleanup_stale_v44_pc9271(dirs):
    """Remove only leftover v44 HAYO pc9271 files (exact v44 size+SHA-256), never Konami's real pc9271."""
    for d in dirs:
        try:
            dp = Path(d)
            if not dp.is_dir():
                continue
            for fn, (exp_sz, exp_sha) in _V44_STALE_PC9271_META.items():
                fp = dp / fn
                if fp.is_file() and fp.stat().st_size == exp_sz and _mod73_file_sha256(fp) == exp_sha:
                    fp.unlink()
                    print(f'[MOD73] Cleaned stale v44 HAYO {fn} from {dp}')
        except Exception:
            pass

def install_root(root):
    global _ROOT
    _ROOT = Path(root)
    try:
        dl_dir = _ROOT.parent / 'Download'
        dl_dir.mkdir(parents=True, exist_ok=True)
        ld_dir = _ROOT / 'livedata'
        _mod73_cleanup_stale_v44_pc9271((ld_dir, dl_dir))
        _strict_sync_prefixes = (
            'pc9271_mobile_and', 'pc9272_mobile_and', 'pc9273_mobile_and', 'pc9274_mobile_and', 'pc9971_mobile_and'
        )
        for pc_prefix in (
            'pc9263_mobile_and', 'pc9264_mobile_and', 'pc9265_mobile_and', 'pc9266_mobile_and',
            'pc9267_mobile_and', 'pc9268_mobile_and', 'pc9269_mobile_and', 'pc9270_mobile_and',
            'pc9271_mobile_and', 'pc9272_mobile_and', 'pc9273_mobile_and', 'pc9274_mobile_and',
            'pc9971_mobile_and',
        ):
            for ext in ('.pak', '.ucas', '.utoc'):
                fname = pc_prefix + ext
                src_f = ld_dir / fname
                dst_f = dl_dir / fname
                if src_f.exists():
                    if pc_prefix in _strict_sync_prefixes:
                        if _mod73_sync_cpk_if_needed(src_f, dst_f):
                            print(f'[MOD73] install_root synced {fname} to {dst_f}')
                    elif not dst_f.exists() or dst_f.stat().st_size != src_f.stat().st_size:
                        shutil.copyfile(src_f, dst_f)
                        print(f'[MOD73] install_root copied {fname} to {dst_f}')
    except Exception as e:
        print(f'[MOD73] install_root copy error: {e}')

def _plain(name):
    global _CIPHER
    if importlib.util.MAGIC_NUMBER != _MAGIC:
        raise ImportError('Protected Python bytecode version mismatch')
    if _CIPHER is None:
        _CIPHER = AESGCM(bytes(a ^ b for a, b in zip(*_PARTS)))
    raw = _PAYLOADS[name]
    data = _CIPHER.decrypt(raw[:12], raw[12:], _AAD + name.encode() + _MAGIC)
    if data[:4] != _MAGIC:
        raise ImportError('Protected Python header mismatch')
    return data

def exec_into(name, namespace):
    if name in _BUSINESS:
        if _ROOT is None:
            raise ImportError('Protected gateway root not initialized')
        namespace['__file__'] = str(_ROOT / 'work/tools' / (name + '.py'))
    else:
        namespace.setdefault('__file__', str(Path(__file__).with_name(name + '.pyc')))
    code = marshal.loads(_plain(name)[16:])
    exec(code, namespace)
    _post_hook(name, namespace)

_CPK_META_CACHE = {}

def _mod73_active_user_hashes(root_p=None):
    try:
        rp = Path(root_p) if root_p is not None else _ROOT
        if rp is None:
            return {}
        rel_f = rp / 'installed-release.txt'
        uh_f = rp / 'outputs' / 'efootball' / 'face_editor_user_hashes.json'
        if not rel_f.is_file() or not uh_f.is_file():
            return {}
        cur_rel = rel_f.read_text(encoding='utf-8', errors='ignore').strip()
        if not cur_rel:
            return {}
        obj = json.loads(uh_f.read_text(encoding='utf-8'))
        if isinstance(obj, dict) and obj.get('release_id') == cur_rel:
            return obj
    except Exception:
        pass
    return {}

def _mod73_file_sha256(fp_path):
    import hashlib
    h = hashlib.sha256()
    with open(fp_path, 'rb') as fp:
        while True:
            chunk = fp.read(262144)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()

def _mod73_sync_cpk_if_needed(src_p, dst_p):
    src_p = Path(src_p)
    dst_p = Path(dst_p)
    if not src_p.is_file() or dst_p == src_p:
        return False
    need = False
    if not dst_p.is_file():
        need = True
    else:
        st_s = src_p.stat()
        st_d = dst_p.stat()
        if st_s.st_size != st_d.st_size:
            need = True
        elif st_s.st_mtime_ns != st_d.st_mtime_ns:
            if _mod73_file_sha256(src_p) != _mod73_file_sha256(dst_p):
                need = True
    if need:
        dst_p.parent.mkdir(parents=True, exist_ok=True)
        tmp_p = dst_p.with_name(dst_p.name + '.mod73tmp')
        shutil.copyfile(src_p, tmp_p)
        tmp_p.replace(dst_p)
        return True
    return False

def _mod73_migrate_user_dt870_edits(gw_root, dl_cpk):
    """Preserve user PlayerAppearance.bin/BootsList.bin edits across release upgrades while refreshing all_diff.str."""
    try:
        rp = Path(gw_root)
        dl_p = Path(dl_cpk)
        rel_f = rp / 'installed-release.txt'
        uh_f = rp / 'outputs' / 'efootball' / 'face_editor_user_hashes.json'
        gw_cpk = rp / 'livedata' / 'dt870_mobile_and.cpk'
        if not (rel_f.is_file() and uh_f.is_file() and dl_p.is_file() and gw_cpk.is_file()):
            return False
        cur_rel = rel_f.read_text(encoding='utf-8', errors='ignore').strip()
        uh_obj = json.loads(uh_f.read_text(encoding='utf-8'))
        if not isinstance(uh_obj, dict) or not cur_rel or uh_obj.get('release_id') == cur_rel:
            return False
        ent = uh_obj.get('dt870_mobile_and.cpk')
        if not isinstance(ent, dict):
            return False
        old_bytes = int(ent.get('bytes') or 0)
        old_sha = str(ent.get('sha256') or '')
        if old_bytes <= 0 or len(old_sha) != 64 or old_sha == _DT870_META[1]:
            return False
        if dl_p.stat().st_size != old_bytes or _mod73_file_sha256(dl_p) != old_sha:
            return False
        if gw_cpk.stat().st_size != _DT870_META[0] or _mod73_file_sha256(gw_cpk) != _DT870_META[1]:
            return False
        import struct as _st
        import diy_native as _dn
        import face_editor_backend as _feb
        old_nat = _dn.Native(dl_p.read_bytes())
        new_nat = _dn.Native(gw_cpk.read_bytes())
        boots_map = None
        bl_packed = old_nat.packed.get('common/etc/appearance/BootsList.bin')
        if bl_packed:
            bl_plain, _ = _dn.decode_wesys(bl_packed)
            boots_map = {}
            for _off in range(0, len(bl_plain) - 15, 16):
                _cid, _bid = _st.unpack_from('<QI', bl_plain, _off)
                boots_map[_cid] = _bid
        merged = _feb.repack_dt870_cpk(new_nat, appearances=dict(old_nat.appearances), boots_map=boots_map)
        _feb._sync_dt870_everywhere(rp, merged)
        print(f'[MOD73] Preserved user PlayerAppearance/BootsList edits onto {cur_rel} dt870_mobile_and.cpk ({len(merged):,} B)')
        return True
    except Exception as _mig_err:
        print(f'[MOD73] dt870 user-edit carryover notice: {_mig_err}')
        return False


def _mod73_refresh_face_editor_checks(root_p=None):
    _CPK_META_CACHE.clear()
    try:
        leg_mod = sys.modules.get('legends_v10')
        sync_fn = getattr(leg_mod, '_mod73_sync_legends_checks', None) if leg_mod is not None else None
        if callable(sync_fn):
            rp = Path(root_p) if root_p is not None else _ROOT
            sync_fn((rp / 'livedata') if rp is not None else None)
    except Exception as exc:
        print(f'[MOD73] refresh face editor checks notice: {exc}')

def _mod73_cpk_meta(ld_dir=None):
    default_sz, default_sha = _DT870_META
    try:
        if ld_dir is None and _ROOT is not None:
            ld_dir = _ROOT / 'livedata'
        if ld_dir is None:
            return default_sz, default_sha
        cpk_f = Path(ld_dir) / 'dt870_mobile_and.cpk'
        if not cpk_f.exists():
            return default_sz, default_sha
        st = cpk_f.stat()
        key = str(cpk_f)
        cached = _CPK_META_CACHE.get(key)
        if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
            return cached[1], cached[2]
        import hashlib
        h = hashlib.sha256()
        with open(cpk_f, 'rb') as fp:
            while True:
                chunk = fp.read(262144)
                if not chunk:
                    break
                h.update(chunk)
        digest = h.hexdigest()
        _CPK_META_CACHE[key] = (st.st_mtime_ns, st.st_size, digest)
        return st.st_size, digest
    except Exception:
        return default_sz, default_sha

_MOD73_LV40_EXP_CACHE = None

def _mod73_lv40_exp_total():
    global _MOD73_LV40_EXP_CACHE
    if _MOD73_LV40_EXP_CACHE is not None:
        return _MOD73_LV40_EXP_CACHE
    try:
        pt_mod = sys.modules.get('player_training') or __import__('player_training')
        crv = pt_mod.level_curve({'level_info': {'level': 40, 'level_limit': 40}})
        _MOD73_LV40_EXP_CACHE = int(sum(crv)) if crv else 85600
    except Exception:
        _MOD73_LV40_EXP_CACHE = 85600
    return _MOD73_LV40_EXP_CACHE

def _mod73_lookup_raw_card(conn, cid, lib_card_fn=None):
    if cid <= 0 or conn is None:
        return None
    if callable(lib_card_fn):
        try:
            c = lib_card_fn(conn, cid)
            if isinstance(c, dict):
                return c
        except Exception:
            pass
    try:
        row = conn.execute('SELECT payload FROM managed_cards WHERE card_id=?', (str(cid),)).fetchone()
        if row is None:
            row = conn.execute('SELECT payload FROM managed_cards WHERE card_id=?', (int(cid),)).fetchone()
        if row and row[0]:
            return json.loads(row[0])
        for tbl in ('player_pool', 'gameplayers'):
            r2 = conn.execute(f'SELECT json FROM {tbl} WHERE id=?', (int(cid),)).fetchone()
            if r2 and r2[0]:
                return json.loads(r2[0])
    except Exception:
        pass
    return None

def _mod73_train_opponent_player_lv40(conn, p, lib_card_fn=None, raw_card=None):
    if not isinstance(p, dict):
        return p
    gid_obj = p.get('gameplayer_id') if isinstance(p.get('gameplayer_id'), dict) else {}
    try:
        cid = int(gid_obj.get('id') or 0)
    except Exception:
        cid = 0
    if raw_card is None and cid > 0:
        raw_card = _mod73_lookup_raw_card(conn, cid, lib_card_fn=lib_card_fn)

    orig_wire_p = list(p.get('parameters') or [])
    base_src = None
    if isinstance(raw_card, dict):
        cb = raw_card.get('_careerplan_base_parameters')
        if isinstance(cb, list) and len(cb) >= 147:
            base_src = cb
        else:
            cp = raw_card.get('parameters')
            cli = raw_card.get('level_info') if isinstance(raw_card.get('level_info'), dict) else {}
            if isinstance(cp, list) and len(cp) >= 147 and int(cli.get('level') or 1) <= 1:
                base_src = cp
    if base_src is None:
        pb = p.get('_careerplan_base_parameters')
        if isinstance(pb, list) and len(pb) >= 147:
            base_src = pb
        elif len(orig_wire_p) >= 147:
            base_src = orig_wire_p

    if base_src is not None and len(base_src) >= 147:
        base147 = list(base_src[:147])
        pos = base147[0] if (type(base147[0]) is int and 0 <= base147[0] <= 12) else 12
        budget = 78  # (40 - 1) * 2 progression points for Lv. 40
        try:
            rec_mod = sys.modules.get('recommended_allocation') or __import__('recommended_allocation')
            params147, _ = rec_mod.apply_to_parameters(base147, pos, budget, rec_mod.GROUP_INDICES)
        except Exception:
            params147 = list(base147)
        if len(params147) > 42:
            params147[41] = 4  # Condition A
            params147[42] = 2  # Unwavering form
        if 0 <= pos < 13 and len(params147) > 1 + pos:
            if type(params147[1 + pos]) is not int or params147[1 + pos] < 2:
                params147[1 + pos] = 2
        if len(orig_wire_p) > 147:
            params_out = params147 + orig_wire_p[147:]
        else:
            params_out = params147 + [0, 0]
        p['parameters'] = params_out

    p['level_info'] = {
        'level': 40,
        'level_limit': 40,
        'exp_total': _mod73_lv40_exp_total(),
        'exp_current_level': 0,
        'exp_to_next_level': 0,
        'customize_point': 0,
    }
    if 'additional_skill_id' in p and isinstance(p['additional_skill_id'], list):
        p['additional_skill_id'] = p['additional_skill_id'][:5]
    if 'additional_skill' in p and isinstance(p['additional_skill'], list):
        p['additional_skill'] = p['additional_skill'][:5]
    for k in list(p.keys()):
        if str(k).startswith('_'):
            p.pop(k, None)
    return p

def _mod73_normalize_opponent_squad_lv40(conn, sq_or_resp, lib_card_fn=None):
    if not isinstance(sq_or_resp, dict):
        return sq_or_resp
    plist = sq_or_resp.get('player_list')
    if isinstance(plist, list):
        for p in plist:
            if isinstance(p, dict):
                _mod73_train_opponent_player_lv40(conn, p, lib_card_fn=lib_card_fn)
    return sq_or_resp

_MOD73_SAVE_ERR_MAP = {
    # Save Manager (16 strings)
    '请选择本程序导出的存档文件': 'Please select a valid .efsave file exported by this app.',
    '存档大小异常': 'Invalid save file size.',
    '存档版本不兼容': 'Incompatible save file version.',
    '存档身份损坏': 'Corrupted save identity metadata.',
    '存档身份冲突': 'Conflicting save identity metadata.',
    '存档校验不匹配': 'Save file checksum mismatch (file may be incomplete or modified).',
    '存档身份不匹配': 'Save user ID mismatch.',
    '球员实例数据损坏': 'Player instance data in save is corrupted.',
    '不是兼容的复活版存档：': 'Incompatible save table structure: ',
    '球员等级异常，已撤销本次操作': 'Invalid player level detected; operation rolled back.',
    '球员升级未达到上限，已撤销本次操作': 'Player level-up did not reach cap; operation rolled back.',
    '球员能力布局异常，已撤销本次操作': 'Invalid player parameter layout; operation rolled back.',
    '球员基础能力异常，已撤销本次操作': 'Invalid base player attributes; operation rolled back.',
    '球员能力布局异常': 'Invalid player parameter layout.',
    '球员加点记录异常': 'Invalid player progression record.',
    '球员加点记录不完整': 'Incomplete player progression record.',
    # Embedded Gateway (6 strings)
    '存档恢复尚未完成，原存档备份已保留；请返回后重新打开存档管理器重试。': 'Save restore did not finish; original backup was preserved. Return and reopen Save Manager to retry.',
    '导入未完成，原存档备份已保留；请返回后重新打开存档管理器重试恢复。': 'Import did not finish; original backup was preserved. Return and reopen Save Manager to retry restore.',
    '存档文件缺失，已保留恢复备份。': 'Save file is missing; recovery backup has been preserved.',
    '传奇资源准备失败: ': 'Legend resource preparation failed: ',
    '预览已过期，请重新扫描重复球员': 'Preview expired; please scan duplicate players again.',
    '预览已过期，请重新预览': 'Preview expired; please preview again.',
    '初始化进行中，请稍候重试': 'Gateway is still initializing; please wait a moment and try again.',
    '本地存档尚未就绪': 'Local save is not ready yet.',
    # DIY Gateway (8 strings)
    '当前安装版本尚未配置游戏资源接入': 'This installed build is not configured for game asset integration.',
    'DIY接入配置错误': 'DIY integration configuration error.',
    'DIY资源缺失：': 'Missing DIY asset: ',
    '没有可用的模型参数模板': 'No usable model parameter template is available.',
    'DIY请求超过32MB': 'DIY request exceeds the 32 MB limit.',
    '生成确认字段错误': 'Invalid generation confirmation field.',
    '接入确认字段错误': 'Invalid integration confirmation field.',
    '未知DIY接口': 'Unknown DIY endpoint.',
    # DIY Player Generation (62 strings)
    '需要内嵌PNG图片': 'An embedded PNG image is required.',
    'PNG编码错误': 'Invalid PNG encoding.',
    'PNG文件头错误': 'Invalid PNG header.',
    'PNG块长度错误': 'Invalid PNG chunk length.',
    'PNG校验失败': 'PNG CRC checksum verification failed.',
    'PNG缺少尺寸': 'PNG is missing image dimensions.',
    'PNG尺寸或像素格式错误': 'Invalid PNG dimensions or pixel format.',
    '导出图片应为512×512 RGBA': 'Exported image must be 512x512 RGBA.',
    'PNG重复尺寸块': 'Duplicate PNG IHDR dimension chunk.',
    'PNG数据块不连续': 'Non-contiguous PNG IDAT chunks.',
    'PNG尾部错误': 'Invalid PNG trailer/IEND chunk.',
    'PNG含未知关键块': 'PNG contains an unsupported critical chunk.',
    'PNG数据不完整': 'Incomplete PNG image data.',
    'PNG压缩数据错误': 'Corrupted PNG compressed data.',
    'PNG解码大小错误': 'Decoded PNG byte size mismatch.',
    'PNG像素滤波错误': 'Invalid PNG scanline filter.',
    '生成请求超过32MB或格式错误': 'Generation request exceeds 32 MB or is malformed.',
    '生成请求字段错误': 'Invalid generation request field.',
    '单卡工程版本错误': 'Unsupported card project version.',
    '球员设置字段错误': 'Invalid player settings field.',
    '作品标识错误': 'Invalid project identifier.',
    '姓名应为1–40字符且不超过60个UTF-8字节': 'Player name must be 1-40 characters and at most 60 UTF-8 bytes.',
    '等级范围应为1–50': 'Level must be in range 1-50.',
    '模型引用未登记': 'Model reference is not registered.',
    '基础能力应为26项40–99整数': 'Base stats must contain 26 integers between 40 and 99.',
    '请先选择完整卡面套装': 'Please select a complete card suite first.',
    '卡面套装格式错误': 'Invalid card suite format.',
    '套装与本机原生目录不一致': 'Card suite does not match local native catalog.',
    '素材数量错误': 'Invalid asset count.',
    '素材字段错误': 'Invalid asset field.',
    '素材摘要不一致': 'Asset digest mismatch.',
    '人物图层应为1–2张': 'Portrait layers must contain 1 to 2 images.',
    '人物图层字段错误': 'Invalid portrait layer field.',
    '人物素材缺失': 'Portrait image asset is missing.',
    '图层数值范围错误': 'Layer parameter value is out of range.',
    '图层数值错误': 'Invalid layer numeric value.',
    '背景数量错误': 'Invalid background asset count.',
    '背景引用错误': 'Invalid background asset reference.',
    '背景缺失或存在多余素材': 'Background asset is missing or extra unused assets were supplied.',
    '缺少两种导出卡面': 'Both exported card textures (standard and full) are required.',
    '模型球员参数需要147项': 'Model player template must have 147 parameters.',
    '初始培养点预算错误': 'Invalid initial progression point budget.',
    '原生基线应在候选目录之外': 'Native baseline must reside outside the candidate directory.',
    '原生基线过大': 'Native baseline file is too large.',
    '本机缺少模型球员参数模板': 'Missing local model player parameter template.',
    '模型参数模板身份不匹配': 'Model parameter template ID mismatch.',
    '原生基线缺少模型、身体或套装记录': 'Native baseline is missing model, body, or suite records.',
    '原生套装记录已变化，请重新选择': 'Native card suite record changed; please select again.',
    '同一作品已生成；修改后请另存为新作品再生成': 'This project was already generated; save as a new project after editing.',
    '同一作品内容已变化，请另存新作品': 'Project content changed; please save as a new project.',
    '候选基线已变化，需要显式迁移已有候选': 'Candidate baseline changed; existing candidates must be migrated.',
    'DIY身份区间已满': 'DIY player ID pool is full.',
    'DIY套装身份冲突': 'DIY card suite ID conflict.',
    'DIY头像键区间已满': 'DIY portrait key pool is full.',
    '准备期间原生基线已变化，候选未登记': 'Native baseline changed during preparation; candidate was not registered.',
    '候选目录格式错误': 'Invalid candidate directory format.',
    '候选资源目录缺失': 'Candidate asset directory is missing.',
    '候选清单摘要不一致': 'Candidate manifest digest mismatch.',
    '候选身份不一致': 'Candidate ID mismatch.',
    '候选资源清单格式错误': 'Invalid candidate asset manifest format.',
    '候选资源缺失或损坏：': 'Candidate asset missing or corrupted: ',
    # DIY Game Integration (17 strings)
    '请先生成球员候选': 'Please generate a player candidate first.',
    '资源基线已改变，请重新准备接入': 'Asset baseline changed; please prepare integration again.',
    '球员接入资源尚未准备': 'Player integration assets are not prepared yet.',
    '接入目录错误': 'Invalid integration directory.',
    '接入目录缺失': 'Integration directory is missing.',
    '接入清单摘要变化': 'Integration manifest digest changed.',
    '接入基线变化': 'Integration baseline changed.',
    '接入文件集合错误': 'Invalid integration file set.',
    '接入文件损坏：': 'Corrupted integration file: ',
    '游戏资源或原生绑定未就绪': 'Game assets or native bindings are not ready.',
    '待入库球员身份不匹配': 'Pending player ID mismatch.',
    '入库备份校验失败': 'Pre-grant backup verification failed.',
    '入库备份失败': 'Pre-grant backup failed.',
    '新卡号已被其他实例占用': 'New card ID is already used by another player instance.',
    '已有发卡记录损坏': 'Existing card grant record is corrupted.',
    '已有持有身份不一致': 'Existing owned player ID mismatch.',
    # Player Editor & Progression extra strings
    '恢复记录版本不兼容': 'Undo record version is incompatible.',
    '球员在编辑后发生变化，已保留当前进度': 'Player changed after editing; current progress was preserved.',
    '球员培养记录已变化，已保留当前进度': 'Player progression changed; current progress was preserved.',
    '恢复记录身份不一致': 'Undo record player ID mismatch.',
    '加入阵容请求格式异常': 'Invalid add-to-squad request format.',
    '卡ID异常': 'Invalid card ID.',
    '加入目标异常': 'Invalid target destination.',
    '当前存档没有卡库': 'Current save has no card catalog.',
    '卡数据格式异常': 'Invalid card data format.',
    '球员等级异常': 'Invalid player level.',
    '满级失败': 'Failed to max player level.',
    '球员位置异常': 'Invalid player position.',
    '现有技能槽格式异常，保留原数据': 'Invalid existing skill slots; original data preserved.',
    '附加技能最多5项': 'At most 5 additional skills allowed.',
    '此技能暂缺比赛参数映射': 'Selected skill has no match parameter mapping.',
    '附加技能重复': 'Duplicate additional skill.',
    '所选技能与固有技能重复': 'Selected skill duplicates an innate skill.',
    '培养记录不是完整的分类加点': 'Progression record is not a complete category allocation.',
    '培养记录结构已变化': 'Progression record schema changed.',
    '缺少培养记录表': 'Missing careerplan progression table.',
    '存在未识别的培养分类': 'Unrecognized progression category.',
    '培养基础格式异常': 'Invalid progression base format.',
    '培养上限记录格式异常': 'Invalid progression cap record format.',
    '能力与培养记录不一致，保留原数据': 'Attributes do not match progression record; original data preserved.',
    '该卡类型等级上限为 ': 'Max level for this card type is ',
    '分类培养次数': 'Category upgrade count',
    '分类培养点': 'Category progression points',
    '剩余培养点': 'Remaining progression points',
    '目标等级': 'Target level',
    '培养次数': 'Upgrade count',
    '培养点数': 'Progression points',
    '基础能力': 'Base attribute',
    '现有能力': 'Current attribute',
    '能力上限': 'Attribute cap',
    '数值异常': 'Invalid numeric value',
    '原主位置': 'Original main position',
    '技能ID': 'Skill ID',
    '格式异常': 'Invalid format',
    '字段异常': 'Invalid field',
    '比赛计划 ': 'Game Plan ',
}
_MOD73_CJK_REPLACE_PAIRS = tuple(sorted(_MOD73_SAVE_ERR_MAP.items(), key=lambda kv: -len(kv[0])))
_MOD73_DIAG_KEYS = frozenset(('error', 'reason', 'message', 'detail', 'details', 'warning', 'warnings', 'status_text', 'summary', 'label'))

def _mod73_translate_save_msg(msg):
    s = str(msg or '')
    if not s:
        return s
    for zh, en in _MOD73_CJK_REPLACE_PAIRS:
        if zh in s:
            s = s.replace(zh, en)
    return s

def _mod73_translate_diag_obj(obj):
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if isinstance(v, str) and k in _MOD73_DIAG_KEYS:
                obj[k] = _mod73_translate_save_msg(v)
            elif isinstance(v, list) and k in _MOD73_DIAG_KEYS:
                obj[k] = [_mod73_translate_save_msg(x) if isinstance(x, str) else _mod73_translate_diag_obj(x) for x in v]
            elif isinstance(v, (dict, list)):
                _mod73_translate_diag_obj(v)
    elif isinstance(obj, list):
        for item in obj:
            if isinstance(item, (dict, list)):
                _mod73_translate_diag_obj(item)
    return obj

def _mod73_copy_export_to_downloads(src_bundle_path):
    src_p = Path(src_bundle_path)
    if not src_p.is_file():
        return None
    ts = time.strftime('%Y%m%d-%H%M%S', time.localtime())
    fname = f'HAYO-FOOTBALL-{ts}.efsave'
    # 1. Try Android MediaStore.Downloads (works on Android 10-15 Scoped Storage with zero permissions)
    try:
        from com.chaquo.python import Python
        from android.provider import MediaStore
        from android.content import ContentValues
        from android.os import Build
        ctx = Python.getPlatform().getApplication()
        if int(Build.VERSION.SDK_INT) >= 29:
            resolver = ctx.getContentResolver()
            values = ContentValues()
            values.put(MediaStore.MediaColumns.DISPLAY_NAME, fname)
            values.put(MediaStore.MediaColumns.MIME_TYPE, 'application/octet-stream')
            values.put(MediaStore.MediaColumns.RELATIVE_PATH, 'Download/HAYO_Backups')
            values.put(MediaStore.MediaColumns.IS_PENDING, 1)
            uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
            if uri is not None:
                ostream = resolver.openOutputStream(uri)
                if ostream is not None:
                    with open(src_p, 'rb') as fp:
                        while True:
                            chunk = fp.read(262144)
                            if not chunk:
                                break
                            ostream.write(chunk)
                    ostream.flush()
                    ostream.close()
                    done_vals = ContentValues()
                    done_vals.put(MediaStore.MediaColumns.IS_PENDING, 0)
                    resolver.update(uri, done_vals, None, None)
                    return f'Download/HAYO_Backups/{fname}'
    except Exception as ms_err:
        print(f'[MOD73] MediaStore backup notice: {ms_err}')
    # 2. Fallback direct filesystem Download/HAYO_Backups (Android <= 9 or permissive storage)
    for dl_base in ('/storage/emulated/0/Download/HAYO_Backups', '/sdcard/Download/HAYO_Backups'):
        try:
            dl_dir = Path(dl_base)
            dl_dir.mkdir(parents=True, exist_ok=True)
            dst_p = dl_dir / fname
            shutil.copyfile(src_p, dst_p)
            if dst_p.is_file() and dst_p.stat().st_size == src_p.stat().st_size:
                return f'Download/HAYO_Backups/{fname}'
        except Exception:
            pass
    return None


def _post_hook(name, namespace):
    if name == 'editor_progression':
        namespace['LEVEL_LIMIT_MAX'] = 150
        namespace['CARD_LEVEL_CAPS'] = {}
        namespace['GROUP_LABELS'] = (
            'Shooting', 'Passing', 'Dribbling', 'Dexterity', 'Lower Body Strength',
            'Aerial Strength', 'Defending', 'GK 1', 'GK 2', 'GK 3',
        )
        if isinstance(namespace.get('CARD_TYPE_LABELS'), dict):
            namespace['CARD_TYPE_LABELS'].update({
                'Standard': 'Standard',
                'Trending': 'Trending / POTW',
                'Featured': 'Featured',
                'Highlight': 'Highlight',
                'Legendary': 'Legendary',
                'Epic': 'Epic',
                'BigTime': 'Big Time',
                'legend': 'Epic / Legend',
                'featured': 'Featured / Show Time',
                'epic': 'Epic',
                'bigtime': 'Big Time',
                'showtime': 'Show Time',
                'potw': 'POTW',
                'highlight': 'Highlight',
            })
        
        orig_state = namespace['state']
        groups_list = namespace['GROUPS']
        auto_indices = namespace['AUTO_GROUP_INDICES']
        abilities_list = namespace['ABILITIES']
        ability_lim = namespace['ABILITY_LIMIT']
        cost_fn = namespace['cost']
        upgrades_fn = namespace['upgrades']
        card_type_for_fn = namespace['card_type_for']
        journal_fn = namespace['journal']

        unshared_indices = {
            'SHOOT': (20, 27, 28),
            'PASS': (21, 22),
            'DRIBLE': (17, 18, 19),
            'QUICKNESS': (14, 38, 36),
            'STRENGTH': (37, 34, 40),
            'AERIAL': (23, 35),
            'DEFENCE': (15, 24, 25, 26),
            'GK1': (16,),
            'GK2': (30, 32),
            'GK3': (29, 31),
        }
        
        def reconcile_state(conn, player):
            p = list(player.get('parameters', []))
            lvl_info = player.get('level_info', {})
            level = int(lvl_info.get('level', 1) or 1)
            limit = int(lvl_info.get('level_limit', max(level, 30)) or max(level, 30))
            identity = player.get('gameplayer_id', {})
            saved = journal_fn(conn, identity.get('id', 0), identity.get('serial', 0))
            counts_dict = {g: 0 for g in groups_list}
            if saved and saved.get('rows'):
                for r in saved['rows']:
                    vals = dict(zip(saved['columns'], r))
                    cat = vals.get('category')
                    pts = int(vals.get('points', 0))
                    if cat in counts_dict:
                        try:
                            counts_dict[cat] += upgrades_fn(pts)
                        except Exception:
                            pass
            else:
                base_p = player.get('_careerplan_base_parameters')
                if not base_p or len(base_p) != len(p):
                    base_p = list(p)
                for g in groups_list:
                    indices = unshared_indices.get(g) or auto_indices.get(g, [])
                    diffs = [p[idx] - base_p[idx] for idx in indices if idx < len(p) and idx < len(base_p)]
                    if diffs:
                        counts_dict[g] = max(0, max(diffs))
            spent_dict = {g: cost_fn(counts_dict[g]) for g in groups_list}
            spent_total = sum(spent_dict.values())
            balance = int(lvl_info.get('customize_point', 0) or 0)
            if balance == 0 and spent_total == 0 and level > 1:
                balance = max(0, (level - 1) * 2)
            budget = balance + spent_total
            contributions = [0] * len(p)
            for g, n in counts_dict.items():
                if n > 0:
                    for ability_idx in auto_indices.get(g, []):
                        if ability_idx < len(contributions):
                            contributions[ability_idx] += n
            saved_base = player.get('_careerplan_base_parameters')
            if isinstance(saved_base, list) and len(saved_base) == len(p):
                base = list(saved_base)
            else:
                base = list(p)
                for i in abilities_list:
                    if i < len(p):
                        base[i] = max(1, p[i] - contributions[i])
            card_type = card_type_for_fn(conn, player)
            ceilings = {str(i): 127 for i in abilities_list if i < len(p)}
            base_dict = {str(i): base[i] for i in abilities_list if i < len(p)}
            return {
                'available': True,
                'level': level,
                'limit': limit,
                'balance': balance,
                'card_type': card_type,
                'level_cap': 150,
                'counts': counts_dict,
                'spent': spent_dict,
                'budget': budget,
                'ability_limit': 127,
                'ceilings': ceilings,
                'base': base_dict
            }
            
        def hooked_state(conn, player):
            try:
                st = orig_state(conn, player)
                st['level_cap'] = 150
                st['available'] = True
                if isinstance(st.get('ceilings'), dict):
                    for k in st['ceilings']:
                        st['ceilings'][k] = 127
                st['ability_limit'] = 127
                if not isinstance(st.get('counts'), dict):
                    st['counts'] = {g: 0 for g in groups_list}
                return st
            except Exception as e:
                return reconcile_state(conn, player)
                
        def hooked_view(conn, player):
            return hooked_state(conn, player)
            
        orig_project = namespace['project']
        def hooked_project(conn, before, after, request):
            namespace['LEVEL_LIMIT_MAX'] = 150
            namespace['CARD_LEVEL_CAPS'].clear()
            namespace['state'] = hooked_state
            try:
                res_p = orig_project(conn, before, after, request)
                if isinstance(res_p, tuple) and len(res_p) == 2 and isinstance(res_p[1], list):
                    for d_item in res_p[1]:
                        if isinstance(d_item, dict) and isinstance(d_item.get('label'), str):
                            lbl = d_item['label']
                            if lbl == '等级上限': d_item['label'] = 'Max Level'
                            elif lbl == '等级': d_item['label'] = 'Level'
                            elif lbl.endswith('加点'): d_item['label'] = lbl[:-2] + ' Allocation'
                return res_p
            except ValueError as ve:
                msg = str(ve)
                msg = (msg
                    .replace('培养点不足，请先逐级升级', 'Not enough Progression Points — increase Level first')
                    .replace('该培养项目已达能力上限105，请调整分配', 'Ability cap reached — adjust allocation')
                    .replace('需要完整的10类培养分配', 'Requires full 10-category allocation')
                    .replace('培养请求格式异常', 'Invalid progression request format'))
                raise ValueError(_mod73_translate_save_msg(msg)) from None
            finally:
                namespace['state'] = hooked_state
                
        namespace['state'] = hooked_state
        namespace['view'] = hooked_view
        namespace['project'] = hooked_project

    elif name == 'editor_boosters':
        if isinstance(namespace.get('CATEGORY_NAMES'), dict):
            namespace['CATEGORY_NAMES'].clear()
            namespace['CATEGORY_NAMES'].update({
                1: 'Shooting', 2: 'Free-kick Taking', 3: 'Aerial', 4: 'Passing',
                5: 'Ball-carrying', 6: 'Technique', 7: 'Defending', 8: 'Duelling',
                9: 'Agility', 10: 'Physique', 11: 'Goalkeeping', 12: 'Total Package',
                13: "Striker's Instinct", 14: 'Shutdown', 15: 'Hard Worker', 16: 'Saving',
                17: 'Crossing', 18: 'Fantasista', 19: 'Regista', 20: 'Rebuild',
                21: 'Steal', 22: 'Offense Creator', 23: 'Ball Protection', 24: 'Complete',
                25: 'Counter', 26: 'Aerial Block', 27: 'Breakthrough', 28: 'Physicality',
                29: 'Off-the-ball', 30: 'Tackling',
            })
        if isinstance(namespace.get('NAMED_NAMES'), dict):
            namespace['NAMED_NAMES'].clear()
            namespace['NAMED_NAMES'].update({
                56: 'Carrier of Destiny', 57: 'Son of God', 58: 'King of Football',
                134: 'Copa Champion', 135: 'El Principito', 142: 'La Pulga',
                143: 'Sharpshooter', 144: 'King of Samba', 250: 'Ball Control',
                251: 'Tight Possession', 253: 'Low Pass', 254: 'Lofted Pass',
                258: 'Heading', 261: 'Aggression', 262: 'Kicking Power',
                263: 'Speed', 265: 'Physical Contact', 266: 'Balance',
                267: 'Jumping', 271: 'GK Catching', 274: 'Defensive Engagement',
                283: 'Curl', 542: 'Defensive Engagement',
            })
        if isinstance(namespace.get('STAT_NAMES'), dict):
            namespace['STAT_NAMES'].clear()
            namespace['STAT_NAMES'].update({
                0: 'Offensive Awareness', 1: 'Defensive Awareness', 2: 'GK Awareness',
                3: 'Dribbling', 4: 'Ball Control', 5: 'Tight Possession',
                6: 'Finishing', 7: 'Low Pass', 8: 'Lofted Pass',
                9: 'Heading', 10: 'Tackling', 11: 'Aggression',
                12: 'Defensive Engagement', 13: 'Place Kicking', 14: 'Curl',
                15: 'GK Catching', 16: 'GK Parrying', 17: 'GK Reflexes',
                18: 'GK Reach', 19: 'Speed', 20: 'Physical Contact',
                21: 'Balance', 22: 'Kicking Power', 23: 'Acceleration',
                24: 'Jumping', 25: 'Stamina',
            })
        by_id_map = namespace.get('BY_ID', {})
        effects_map = namespace.get('EFFECTS', {})
        cat_names_map = namespace.get('CATEGORY_NAMES', {})
        named_names_map = namespace.get('NAMED_NAMES', {})
        stat_names_map = namespace.get('STAT_NAMES', {})

        def hooked_booster_label(ident, detailed=False):
            if ident == 0:
                return 'None'
            if ident == 136:
                return 'Empty Slot (Craftable)'
            if ident not in by_id_map:
                return f'Keep Original Booster · ID {ident}'
            i, k, c, n = by_id_map[ident]
            b_name = named_names_map.get(i, f'Booster {i}') if k in (3, 5) else cat_names_map.get(c, f'Category {c}')
            res = f'{b_name} +{n}' + (' (Conditional)' if k == 2 else '')
            return res + (f' · ID {i}' if detailed else '')

        def hooked_booster_description(ident):
            if ident == 0:
                return 'No booster active'
            if ident == 136:
                return 'Empty craftable booster slot'
            if ident not in effects_map:
                return f'Booster ID {ident}'
            values = effects_map[ident]
            if len(values) == 26 and len({n for _, n in values}) == 1:
                res = f'All 26 Stats +{values[0][1]}'
            else:
                res = ', '.join(f'{stat_names_map.get(stat, str(stat))} +{n}' for stat, n in values)
            if ident in by_id_map and by_id_map[ident][1] == 2:
                res += '; requires in-game conditions (max bonus shown)'
            return res

        orig_validate = namespace.get('validate')
        if orig_validate:
            def hooked_booster_validate(*args, **kwargs):
                try:
                    return orig_validate(*args, **kwargs)
                except ValueError as ve:
                    msg = (str(ve)
                        .replace('请选择两个增能槽状态', 'Please select both Booster slots')
                        .replace('增能ID超出此槽位范围', 'Booster ID out of range for this slot')
                        .replace('未知增能ID', 'Unknown Booster ID'))
                    raise ValueError(msg) from None
            namespace['validate'] = hooked_booster_validate

        namespace['label'] = hooked_booster_label
        namespace['description'] = hooked_booster_description

    elif name == 'player_editor':
        if isinstance(namespace.get('NAMES'), dict):
            if isinstance(_V48_PLAYER_NAMES, dict):
                namespace['NAMES'].update(_V48_PLAYER_NAMES)
            namespace['NAMES'].update({
                '37576': 'Ronaldo',
                '88046292734664': 'Ronaldo',
                '9901397': 'Zidane',
                '88046302598485': 'Zidane',
                '89136418985304': 'Patrice Evra',
                '89136418985305': 'Nemanja Vidić',
                '89136418985306': 'Wes Brown',
                '89136418985307': 'Michael Carrick',
                '89136418985308': 'Zlatan Ibrahimović',
                '17592186178992': 'Ryan Giggs',
            })
        if isinstance(namespace.get('ABILITIES'), dict):
            namespace['ABILITIES'].clear()
            namespace['ABILITIES'].update({
                14: 'Offensive Awareness', 15: 'Defensive Awareness', 16: 'GK Awareness',
                17: 'Dribbling', 18: 'Ball Control', 19: 'Tight Possession',
                20: 'Finishing', 21: 'Low Pass', 22: 'Lofted Pass',
                23: 'Heading', 24: 'Tackling', 25: 'Aggression',
                26: 'Defensive Engagement', 27: 'Place Kicking', 28: 'Curl',
                29: 'GK Catching', 30: 'GK Parrying', 31: 'GK Reflexes',
                32: 'GK Reach', 34: 'Speed', 35: 'Physical Contact',
                36: 'Balance', 37: 'Kicking Power', 38: 'Acceleration',
                39: 'Jumping', 40: 'Stamina',
            })
        if isinstance(namespace.get('PLAY_STYLES'), dict):
            if isinstance(namespace['PLAY_STYLES'].get('attack'), dict):
                namespace['PLAY_STYLES']['attack'].clear()
                namespace['PLAY_STYLES']['attack'].update({
                    0: 'None (Tanpa Gaya)',
                    1: 'Goal Poacher',
                    2: 'Dummy Runner',
                    3: 'Fox in the Box',
                    4: 'Prolific Winger',
                    5: 'Classic No. 10',
                    6: 'Hole Player',
                    7: 'Box-to-Box',
                    8: 'Anchor Man',
                    10: 'Extra Frontman',
                    11: 'Attacking Full-back',
                    12: 'Defensive Full-back',
                    13: 'Deep-Lying Forward',
                    14: 'Creative Playmaker',
                    15: 'Build Up',
                    18: 'Roaming Flank',
                    19: 'Cross Specialist',
                    20: 'Orchestrator',
                    21: 'Full-back Finisher',
                    22: 'Target Man',
                    34: 'Build-up Goalkeeper',
                    35: 'Long-ball Goalkeeper (Kiper Umpan Jauh)',
                })
            if isinstance(namespace['PLAY_STYLES'].get('defense'), dict):
                namespace['PLAY_STYLES']['defense'].clear()
                namespace['PLAY_STYLES']['defense'].update({
                    0: 'None (Tanpa Gaya)',
                    9: 'The Destroyer',
                    16: 'Offensive Goalkeeper',
                    17: 'Defensive Goalkeeper',
                    23: 'Track Back (Tracking Back)',
                    24: 'Frontline Pressure',
                    25: 'Frontline Poacher / Interception',
                    26: 'Attack Outlet / Attacking Outlet (Tumpuan Serangan Balik)',
                    27: 'All-round Defender',
                    28: 'Pass Disruptor',
                    29: 'Covering',
                    30: 'High-line Master',
                    31: 'Tight Marker',
                    32: 'Deep Defender',
                    33: 'Sweeper Keeper',
                })
        if isinstance(namespace.get('SKILL_LABELS'), dict):
            namespace['SKILL_LABELS'].clear()
            namespace['SKILL_LABELS'].update({
                0: 'Scissors Feint', 1: 'Double Touch', 2: 'Flip Flap',
                3: 'Marseille Turn', 4: 'Sombrero', 5: 'Chop Turn',
                6: 'Cut Behind & Turn', 7: 'Scotch Move', 8: 'Step On Skill Control',
                9: 'Momentum Turn (Zidane Turn)', 10: 'Sole Control', 11: 'Momentum Dribbling',
                12: 'Acceleration Burst', 13: 'Magnetic Feet', 14: 'Phantom Dribbler',
                15: 'Heading', 16: 'Bullet Header', 17: 'Long-Range Curler',
                18: 'Blitz Curler', 19: 'Chip Shot Control', 20: 'Knuckle Shot',
                21: 'Dipping Shot', 22: 'Rising Shot', 23: 'Long-Range Shooting',
                24: 'Low Screamer', 25: 'Reserved Skill (ID 25)', 26: 'Phenomenal Finishing',
                27: 'Acrobatic Finishing', 28: 'Heel Trick', 29: 'First-time Shot',
                30: 'Improviser', 31: 'Willpower', 32: 'One-touch Pass',
                33: 'Through Passing', 34: 'Weighted Pass', 35: 'Pinpoint Crossing',
                36: 'Edged Crossing', 37: 'Outside Curler', 38: 'Rabona',
                39: 'No Look Pass', 40: 'Game-changing Pass', 41: 'Visionary Pass',
                42: 'Phenomenal Pass', 43: 'Maestro Playmaker', 44: 'Low Lofted Pass',
                45: 'GK Low Punt', 46: 'GK High Punt', 47: 'Long Throw',
                48: 'GK Long Throw', 49: 'Penalty Specialist', 50: 'GK Penalty Saver',
                51: 'Omega Finisher', 52: 'Iron Keeper', 53: 'GK Directing Defense',
                54: 'GK Spirit Roar', 55: 'Gamesmanship', 56: 'Man Marking',
                57: 'Track Back', 58: 'Interception', 59: 'Blocker',
                60: 'Aerial Superiority', 61: 'Sliding Tackle', 62: 'Long-reach Tackle',
                63: 'Power Tackle', 64: 'Fortress', 65: 'Acrobatic Clearance',
                66: 'Aerial Fort', 67: 'Shadow Guardian (High-speed Track Back)',
                68: 'Titan Wall', 69: 'Captaincy', 70: 'Attack Trigger',
                71: 'Super-sub', 72: 'Fighting Spirit', 73: 'Attacking Surge',
            })
        for cached_fn_name in ('schema', 'name_index'):
            cfn = namespace.get(cached_fn_name)
            if hasattr(cfn, 'cache_clear'):
                try: cfn.cache_clear()
                except Exception: pass

        _DIFF_LABEL_MAP = {
            '状态': 'Condition / Form',
            '位置适性': 'Position Proficiency',
            '主位置': 'Main Position',
            '比赛风格': 'Playing Style (Attack / Defense)',
            '附加技能': 'Additional Skills',
            '增能': 'Boosters',
            '等级上限': 'Max Level',
            '等级': 'Level',
        }
        _ERR_REPLACE_PAIRS = (
            ('请选择编辑内容', 'Please select at least one edit'),
            ('比赛风格须包含进攻和防守两个槽位', 'Playing Style must include both Attack and Defense slots'),
            ('原比赛风格格式异常', 'Invalid original Playing Style format'),
            ('比赛风格不属于此槽位', 'Selected Playing Style does not belong to this slot'),
            ('主位置的适性需要设为完全熟练', 'Main Position proficiency must be set to Full'),
            ('编辑字段格式异常', 'Invalid edit field format'),
            ('球员已变化，请重新选择', 'Player state changed — please re-select player'),
            ('球员实例不一致', 'Player instance mismatch'),
            ('未知增能方案', 'Unknown Booster preset'),
            ('增能方案与槽位选择请勿同时提交', 'Cannot submit Booster preset and manual slots together'),
            ('此球员参数格式暂未支持', 'Unsupported player parameter format'),
            ('培养参数格式暂未支持', 'Unsupported progression parameter format'),
            ('此球员使用第三增能槽，试验版保留原数据', 'Player uses 3rd Booster slot; preserving original data'),
            ('原增能列表格式异常', 'Invalid original Booster list format'),
            ('数值超出范围或不是整数', 'Value out of range or not an integer'),
            ('数据库中没有这张卡', 'Card not found in database'),
            ('没有可用的比赛计划', 'No available Game Plan'),
            ('当前比赛计划没有空位', 'No empty slot in current Game Plan'),
            ('加入更衣室失败', 'Failed to add card to My Team'),
            ('球员写入失败或已存在', 'Failed to write player or already exists'),
            ('存档正在处理中，请稍后重试', 'Save is currently busy — please try again'),
            ('存档正在处理中', 'Save is currently busy'),
            ('无效恢复记录', 'Invalid undo record'),
        )

        def _translate_diff_list(diff_list):
            if isinstance(diff_list, list):
                for d_item in diff_list:
                    if isinstance(d_item, dict) and isinstance(d_item.get('label'), str):
                        lbl = d_item['label']
                        if lbl in _DIFF_LABEL_MAP:
                            d_item['label'] = _DIFF_LABEL_MAP[lbl]
                        elif lbl.endswith(' 适性'):
                            d_item['label'] = lbl[:-3] + ' Proficiency'
                        elif lbl.endswith('适性'):
                            d_item['label'] = lbl[:-2] + ' Proficiency'
                        elif lbl.endswith('加点'):
                            d_item['label'] = lbl[:-2] + ' Allocation'
            return diff_list

        def _translate_err_msg(err):
            msg = str(err)
            for zh_s, en_s in _ERR_REPLACE_PAIRS:
                if zh_s in msg:
                    msg = msg.replace(zh_s, en_s)
            return _mod73_translate_save_msg(msg)

        _BODY_MODEL_LABELS = {
            'neck_length': 'Body: Neck Length',
            'neck_size': 'Body: Neck Size',
            'shoulder_height': 'Body: Shoulder Height',
            'shoulder_width': 'Body: Shoulder Width',
            'chest_measurement': 'Body: Chest Measurement',
            'waist_size': 'Body: Waist Size',
            'arm_size': 'Body: Arm Size',
            'arm_length': 'Body: Arm Length',
            'thigh_size': 'Body: Thigh Size',
            'calf_size': 'Body: Calf Size',
            'leg_length': 'Body: Leg Length',
        }

        orig_profile_changes = namespace['profile_changes']
        def hooked_profile_changes(conn, before, after, changes):
            custom_keys = {
                'height', 'weight', 'body', 'body_type', 'body_model', 'physics',
                'skills', 'banner', 'innate_skills',
                'stronger_foot', 'weak_foot_usage', 'weak_foot_accuracy',
            }
            skills_val = changes.get('skills')
            innate_val = changes.get('innate_skills')
            sanitized = {k: v for k, v in changes.items() if k not in custom_keys}
            try:
                diffs = orig_profile_changes(conn, before, after, sanitized)
            except ValueError as ve:
                raise ValueError(_translate_err_msg(ve)) from None
            _translate_diff_list(diffs)
            params = after.get('parameters', [])
            blocks = [params]
            for fld in ('_careerplan_base_parameters', 'original_parameters'):
                if fld in after and isinstance(after[fld], list):
                    blocks.append(after[fld])
            if 'stronger_foot' in changes and len(params) > 43:
                sf = 1 if int(changes['stronger_foot']) == 1 else 0
                old_sf = params[43]
                if sf != old_sf:
                    diffs.append({
                        'field': 'stronger_foot',
                        'label': 'Stronger Foot',
                        'before': 'Left' if old_sf == 1 else 'Right',
                        'after': 'Left' if sf == 1 else 'Right',
                    })
                    for b in blocks:
                        if len(b) > 43: b[43] = sf
            if 'weak_foot_usage' in changes and len(params) > 45:
                wfu = max(0, min(3, int(changes['weak_foot_usage'])))
                old_wfu = params[45]
                if wfu != old_wfu:
                    diffs.append({
                        'field': 'weak_foot_usage',
                        'label': 'Weak Foot Usage (0-3)',
                        'before': old_wfu,
                        'after': wfu,
                    })
                    for b in blocks:
                        if len(b) > 45: b[45] = wfu
            if 'weak_foot_accuracy' in changes and len(params) > 33:
                wfa = max(0, min(3, int(changes['weak_foot_accuracy'])))
                old_wfa = params[33]
                if wfa != old_wfa:
                    diffs.append({
                        'field': 'weak_foot_accuracy',
                        'label': 'Weak Foot Accuracy (0-3)',
                        'before': old_wfa,
                        'after': wfa,
                    })
                    for b in blocks:
                        if len(b) > 33: b[33] = wfa
            if 'height' in changes and len(params) > 47:
                h = max(150, min(215, int(changes['height'])))
                if h != params[47]:
                    diffs.append({'field': 'height', 'label': 'Height (cm)', 'before': params[47], 'after': h})
                    for b in blocks:
                        if len(b) > 47: b[47] = h
            if 'weight' in changes and len(params) > 48:
                w = max(45, min(130, int(changes['weight'])))
                if w != params[48]:
                    diffs.append({'field': 'weight', 'label': 'Weight (kg)', 'before': params[48], 'after': w})
                    for b in blocks:
                        if len(b) > 48: b[48] = w
            b_val = changes['body'] if 'body' in changes else changes.get('body_type')
            if b_val is not None and len(params) > 49:
                b_int = max(0, min(7, int(b_val)))
                if b_int != params[49]:
                    diffs.append({'field': 'body', 'label': 'Body Type (0-7)', 'before': params[49], 'after': b_int})
                    for b in blocks:
                        if len(b) > 49: b[49] = b_int
            if 'body_model' in changes:
                bm_in = changes['body_model']
                if not isinstance(bm_in, dict):
                    raise ValueError('Invalid edit field format: body_model must be an object')
                clean_bm = {}
                for bm_k, bm_v in bm_in.items():
                    if bm_k not in _BODY_MODEL_LABELS:
                        raise ValueError(f'Unknown body_model field: {bm_k}')
                    if isinstance(bm_v, bool) or not isinstance(bm_v, int) or not (0 <= bm_v <= 14):
                        raise ValueError(f'body_model field {bm_k} out of range 0..14: {bm_v}')
                    clean_bm[bm_k] = int(bm_v)
                base_bm = None
                try:
                    cid_bm = int(before.get('id') or after.get('id') or 0)
                    if _ROOT is not None and cid_bm > 0:
                        import face_editor_backend as _feb_bm
                        base_bm = _feb_bm.read_body_model_for_cid(_ROOT, cid_bm)
                except Exception:
                    base_bm = None
                if not isinstance(base_bm, dict):
                    prev_bm = before.get('body_model')
                    base_bm = dict(prev_bm) if isinstance(prev_bm, dict) else {}
                merged_bm = {}
                for bm_k, bm_lbl in _BODY_MODEL_LABELS.items():
                    old_bm_v = int(base_bm.get(bm_k, 7))
                    new_bm_v = clean_bm.get(bm_k, old_bm_v)
                    merged_bm[bm_k] = new_bm_v
                    if bm_k in clean_bm and new_bm_v != old_bm_v:
                        diffs.append({
                            'field': f'body_model:{bm_k}',
                            'label': bm_lbl,
                            'before': old_bm_v,
                            'after': new_bm_v,
                        })
                after['body_model'] = merged_bm
            if 'physics' in changes:
                after['physics'] = changes['physics']
            if 'banner' in changes:
                b_val = str(changes['banner']).lower()
                old_sub = before.get('subtype') or before.get('card_type')
                if b_val == 'epic':
                    after['card_type'] = 'Epic'
                    after['subtype'] = 'epic'
                    after['_card_type_label'] = 'Epic'
                elif b_val == 'showtime':
                    after['card_type'] = 'featured'
                    after['subtype'] = 'showtime'
                    after['_card_type_label'] = 'Show Time'
                elif b_val == 'bigtime':
                    after['card_type'] = 'BigTime'
                    after['subtype'] = 'bigtime'
                    after['_card_type_label'] = 'Big Time'
                elif b_val == 'ballondor':
                    after['card_type'] = 'legend'
                    after['subtype'] = 'ballondor'
                    after['_card_type_label'] = "Ballon d'Or" 
                diffs.append({'field': 'banner', 'label': 'Card Banner', 'before': str(old_sub), 'after': b_val.capitalize()})
            if innate_val is not None and isinstance(innate_val, list):
                from player_skills import PARAMETER_BY_SKILL, innate_skill_ids
                old_innate = sorted(list(innate_skill_ids(params)))
                new_innate_set = set()
                for sid in innate_val:
                    try:
                        sid_int = int(sid)
                        if sid_int in PARAMETER_BY_SKILL:
                            new_innate_set.add(sid_int)
                    except Exception:
                        pass
                for sid, p_idx in PARAMETER_BY_SKILL.items():
                    val = 1 if sid in new_innate_set else 0
                    for b in blocks:
                        if p_idx < len(b):
                            b[p_idx] = val
                new_innate = sorted(list(new_innate_set))
                if new_innate != old_innate:
                    diffs.append({'field': 'innate_skills', 'label': 'Innate Skills', 'before': f'{len(old_innate)} Skills', 'after': f'{len(new_innate)} Skills'})
            if skills_val is not None and isinstance(skills_val, list):
                old_skills = before.get('additional_skill_id') or before.get('additional_skill') or []
                cleaned_skills = []
                for s in skills_val:
                    try:
                        s_int = int(s)
                        if s_int not in cleaned_skills:
                            cleaned_skills.append(s_int)
                    except Exception:
                        pass
                after['additional_skill_id'] = list(cleaned_skills)
                after['additional_skill'] = list(cleaned_skills)
                if cleaned_skills != old_skills:
                    diffs.append({'field': 'skills', 'label': 'Additional Skills', 'before': f'{len(old_skills)} Slots', 'after': f'{len(cleaned_skills)} Slots'})
            return diffs
        namespace['profile_changes'] = hooked_profile_changes

        orig_preview = namespace.get('preview')
        if orig_preview:
            def hooked_preview(conn, request):
                try:
                    res = orig_preview(conn, request)
                except ValueError as ve:
                    raise ValueError(_translate_err_msg(ve)) from None
                if isinstance(res, dict):
                    for k_df in ('diff', 'diffs', 'changes'):
                        if k_df in res:
                            _translate_diff_list(res[k_df])
                return res
            namespace['preview'] = hooked_preview

        orig_squad_ctx = namespace.get('squad_context')
        if orig_squad_ctx:
            def hooked_squad_context(conn):
                res = orig_squad_ctx(conn)
                if isinstance(res, dict) and isinstance(res.get('name'), str) and res['name'].startswith('比赛计划 '):
                    res['name'] = 'Game Plan ' + res['name'][5:]
                return res
            namespace['squad_context'] = hooked_squad_context

        orig_apply = namespace.get('apply')
        if orig_apply:
            def hooked_apply(conn, request, directory):
                try:
                    res = orig_apply(conn, request, directory)
                except ValueError as ve:
                    raise ValueError(_translate_err_msg(ve)) from None
                if isinstance(res, dict):
                    for k_df in ('diff', 'diffs', 'changes'):
                        if k_df in res:
                            _translate_diff_list(res[k_df])
                if isinstance(res, dict) and res.get('changed'):
                    try:
                        cid = int(request.get('id', 0))
                        ser = int(request.get('serial', 0))
                        row = conn.execute("SELECT json FROM gameplayers WHERE id=? AND serial=?", (cid, ser)).fetchone()
                        if row:
                            p = json.loads(row[0])
                            ct = p.get('card_type')
                            st = p.get('subtype')
                            if ct or st:
                                conn.execute("UPDATE managed_cards SET card_type=?, subtype=? WHERE card_id=?", (ct, st, str(cid)))
                            mc_row = conn.execute("SELECT payload FROM managed_cards WHERE card_id=?", (str(cid),)).fetchone()
                            if mc_row and mc_row[0] and isinstance(p.get('parameters'), list) and len(p['parameters']) >= 50:
                                mc_obj = json.loads(mc_row[0])
                                mc_pr = list(mc_obj.get('parameters') or [])
                                if len(mc_pr) >= 50:
                                    for f_idx in (33, 43, 45, 47, 48, 49):
                                        mc_pr[f_idx] = p['parameters'][f_idx]
                                    mc_obj['parameters'] = mc_pr
                                    import hashlib as _hl_ap
                                    mc_str = json.dumps(mc_obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
                                    mc_fp = _hl_ap.sha256(mc_str.encode('utf-8')).hexdigest()
                                    conn.execute("UPDATE managed_cards SET payload=?, fingerprint=? WHERE card_id=?", (mc_str, mc_fp, str(cid)))
                                    conn.execute("UPDATE player_pool SET json=? WHERE id=?", (mc_str, cid))
                            conn.commit()
                    except Exception as ae:
                        print(f"[MOD73] apply managed_cards sync notice: {ae}")
                    try:
                        req_changes = request.get('changes') if isinstance(request, dict) else None
                        req_bm = req_changes.get('body_model') if isinstance(req_changes, dict) else None
                        if isinstance(req_bm, dict) and req_bm and _ROOT is not None:
                            cid_bm = int(request.get('id', 0))
                            if cid_bm > 0:
                                import face_editor_backend as _feb_ap
                                res['body_model_sync'] = _feb_ap.write_body_model_fields(_ROOT, cid_bm, req_bm)
                    except Exception as bm_err:
                        print(f"[MOD73] apply PlayerAppearance.bin body_model sync notice: {bm_err}")
                        res['body_model_sync'] = {'ok': False, 'written': False, 'error': str(bm_err)}
                return res
            namespace['apply'] = hooked_apply

        orig_dispatch = namespace.get('dispatch')
        if orig_dispatch:
            def hooked_dispatch(conn, action, payload='', directory=None):
                try:
                    return orig_dispatch(conn, action, payload, directory)
                except ValueError as ve:
                    raise ValueError(_translate_err_msg(ve)) from None
            namespace['dispatch'] = hooked_dispatch

        for pe_wrap_name in ('undo', 'add_to_squad'):
            orig_pe_fn = namespace.get(pe_wrap_name)
            if orig_pe_fn:
                def _make_pe_wrap(fn):
                    def _wrapped(*a, **kw):
                        try:
                            return fn(*a, **kw)
                        except ValueError as ve:
                            raise ValueError(_translate_err_msg(ve)) from None
                    return _wrapped
                namespace[pe_wrap_name] = _make_pe_wrap(orig_pe_fn)

        orig_players = namespace['players']
        def hooked_players(conn):
            res = orig_players(conn)
            bm_map = {}
            if _ROOT is not None:
                try:
                    import face_editor_backend as _feb_pl
                    bm_map = _feb_pl.read_body_models_map(_ROOT)
                except Exception as bm_load_err:
                    print(f'[MOD73] players body_model dt870 load notice: {bm_load_err}')
            rows = { (r[0], r[1]): r[2] for r in conn.execute('SELECT id, serial, json FROM gameplayers').fetchall() }
            for item in res:
                cid = int(item['id'])
                ser = int(item['serial'])
                raw_json = rows.get((cid, ser))
                if raw_json:
                    p = json.loads(raw_json)
                    params = p.get('parameters', [])
                    item['height'] = params[47] if len(params) > 47 else 180
                    item['weight'] = params[48] if len(params) > 48 else 75
                    item['body'] = params[49] if len(params) > 49 else 0
                    item['stronger_foot'] = params[43] if len(params) > 43 else 0
                    item['weak_foot_usage'] = params[45] if len(params) > 45 else 2
                    item['weak_foot_accuracy'] = params[33] if len(params) > 33 else 2
                    if cid in bm_map:
                        item['body_model'] = dict(bm_map[cid])
                    elif 'body_model' in p and isinstance(p['body_model'], dict):
                        item['body_model'] = dict(p['body_model'])
                    if 'physics' in p:
                        item['physics'] = p['physics']
                    if '_character_creator' in p:
                        item['_character_creator'] = p['_character_creator']
                    if 'uniform_number' in p:
                        item['uniform_number'] = p['uniform_number']
                if not item.get('name_en'):
                    en_nm = namespace.get('NAMES', {}).get(str(cid))
                    if en_nm:
                        item['name_en'] = en_nm
            return res
        namespace['players'] = hooked_players

    elif name == 'player_skills':
        namespace['MAX_ADDITIONAL_SKILLS'] = 50
        empty_id = namespace.get('EMPTY_SKILL_ID', 74)
        _CUSTOM_HYBRID_SKILLS = {
            51: {'id': 51, 'name': 'Omega Finisher', 'engine_key': 'THAMES', 'param_id': 138, 'match_id': 69, 'category': 'SHOOT', 'name_text_id': 0x01600095, 'desc_text_id': 0x016100b7},
            14: {'id': 14, 'name': 'Phantom Dribbler', 'engine_key': 'AMAZON', 'param_id': 140, 'match_id': 71, 'category': 'DRIBBLE', 'name_text_id': 0x01600094, 'desc_text_id': 0x016100b6},
            43: {'id': 43, 'name': 'Maestro Playmaker', 'engine_key': 'MEKONG', 'param_id': 141, 'match_id': 72, 'category': 'PASS', 'name_text_id': 0x01600093, 'desc_text_id': 0x016100b5},
            68: {'id': 68, 'name': 'Titan Wall', 'engine_key': 'CONGO', 'param_id': 142, 'match_id': 73, 'category': 'DEFENCE', 'name_text_id': 0x016000a5, 'desc_text_id': 0x016100b9},
            52: {'id': 52, 'name': 'Iron Keeper', 'engine_key': 'NILE', 'param_id': 139, 'match_id': 70, 'category': 'OTHER', 'name_text_id': 0x01600096, 'desc_text_id': 0x016100b8},
        }
        _CUSTOM_HYBRID_IDS = frozenset(_CUSTOM_HYBRID_SKILLS.keys())
        namespace['CUSTOM_HYBRID_SKILLS'] = _CUSTOM_HYBRID_SKILLS
        namespace['CUSTOM_HYBRID_SKILL_IDS'] = _CUSTOM_HYBRID_IDS
        if isinstance(namespace.get('PARAMETER_BY_SKILL'), dict):
            for _cs_id, _cs_meta in _CUSTOM_HYBRID_SKILLS.items():
                namespace['PARAMETER_BY_SKILL'][_cs_id] = _cs_meta['param_id']

        def safe_learned_skill_ids(player):
            if 'additional_skill_id' in player:
                vals = player['additional_skill_id']
            else:
                legacy = player.get('additional_skill', [])
                vals = legacy if isinstance(legacy, list) and len(legacy) <= 50 else []
            if not isinstance(vals, list):
                return []
            cleaned = []
            seen = set()
            for v in vals:
                if isinstance(v, int) and 0 <= v <= 74:
                    if v == empty_id or v not in seen:
                        cleaned.append(v)
                        if v != empty_id:
                            seen.add(v)
            return cleaned
        namespace['learned_skill_ids'] = safe_learned_skill_ids

        def safe_apply_wire(player, shape='login'):
            vals = safe_learned_skill_ids(player)
            wire_vals = list(vals[:5])
            if 'additional_skill_id' in player or shape in ('list', 'detail'):
                player['additional_skill_id'] = wire_vals
            if 'additional_skill' in player or shape == 'detail':
                player['additional_skill'] = wire_vals
            if 'is_skill_added' in player or shape == 'detail':
                player['is_skill_added'] = 'YES' if any(v != empty_id for v in wire_vals) else 'NO'
            return player
        namespace['apply_wire'] = safe_apply_wire

        orig_match_params = namespace.get('match_parameters')
        def hooked_match_params(player, parameters):
            out = list(parameters)
            learned = set(safe_learned_skill_ids(player)) if isinstance(player, dict) else set()
            # Unlock standard skills while preserving explicit per-player Custom Hybrid Skills
            for sid, idx in namespace.get('PARAMETER_BY_SKILL', {}).items():
                if idx < len(out):
                    if sid in _CUSTOM_HYBRID_IDS:
                        if sid in learned:
                            out[idx] = 1
                    else:
                        out[idx] = 1
            # Force Condition A and Unwavering Form in matches!
            if len(out) > 42:
                out[41] = 4  # Condition A
                out[42] = 2  # Unwavering form
            return out
        namespace['match_parameters'] = hooked_match_params

    elif name == 'player_operations':
        store_mod = namespace.get('store')
        pes_tables_mod = namespace.get('pes_tables')
        exact_player_fn = namespace.get('exact_player')
        persist_fn = namespace.get('persist')
        transact_fn = namespace.get('transact')
        ability_indices_tup = namespace.get('ABILITY_INDICES', (14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 34, 35, 36, 37, 38, 39, 40))
        unshared_grp = {
            'SHOOT': (20, 27, 28),
            'PASS': (21, 22),
            'DRIBLE': (17, 18, 19),
            'QUICKNESS': (14, 38, 36),
            'STRENGTH': (37, 34, 40),
            'AERIAL': (23, 35),
            'DEFENCE': (15, 24, 25, 26),
            'GK1': (16,),
            'GK2': (30, 32),
            'GK3': (29, 31),
        }

        def _grp_cost(n):
            return sum(k // 4 + 1 for k in range(max(0, int(n))))

        def _ensure_player_ledger(conn, player):
            key = store_mod.player_key(player)
            prev = store_mod.careerplan_counts(conn, *key)
            if sum(prev.values()) > 0:
                return prev
            p_cur = player.get('parameters')
            p_base = player.get('_careerplan_base_parameters')
            if isinstance(p_cur, list) and isinstance(p_base, list) and len(p_cur) == 147 and len(p_base) == 147:
                inferred = {}
                for grp, idxs in unshared_grp.items():
                    diffs = [p_cur[i] - p_base[i] for i in idxs]
                    n_up = max(0, max(diffs)) if diffs else 0
                    if n_up > 0:
                        pts = _grp_cost(n_up)
                        inferred[grp] = pts
                        store_mod.record_careerplan(conn, key[0], key[1], grp, pts)
                if inferred:
                    return inferred
            return prev

        def hooked_career(conn, req, careerplan_list):
            uses = req.get('gameplayer_use_list')
            if not isinstance(uses, list) or not uses or len(uses) > 23:
                raise ValueError('gameplayer_use_list required')
            import recommended_allocation as rec_mod
            result, seen = [], set()
            param_groups = getattr(pes_tables_mod, 'CAREERPLAN_PARAM_LIST', {})
            for use in uses:
                player = exact_player_fn(conn, use.get('gameplayer_id'))
                key = store_mod.player_key(player)
                if key in seen:
                    raise ValueError('duplicate player allocation')
                seen.add(key)
                previous = _ensure_player_ledger(conn, player)
                li = player.get('level_info') or {}
                cur_bal = max(0, int(li.get('customize_point') or 0))
                level_val = max(1, int(li.get('level') or 1))
                earned_from_level = max(0, (level_val - 1) * 2)
                budget = max(cur_bal + sum(previous.values()), earned_from_level)

                raw_rows = use.get('use_list') or []
                is_auto_req = (req.get('use_auto_allocate_point') == 'YES' or req.get('careerplan_allocate_type') == 'AUTO')
                has_overflow = any(isinstance(r, dict) and type(r.get('point')) is int and (r.get('point') >= 0x80000000 or r.get('point') > 1000) for r in raw_rows)
                raw_sum = sum(int(r.get('point') or 0) for r in raw_rows if isinstance(r, dict) and type(r.get('point')) is int and r.get('point') >= 0)

                if is_auto_req and (has_overflow or raw_sum > budget):
                    current = list(store_mod.wire_player(player).get('parameters') or player.get('parameters') or [])
                    base = list(player.get('_careerplan_base_parameters') or current)
                    if len(base) != 147:
                        raise ValueError('invalid automatic allocation base')
                    params, allocation = rec_mod.apply_to_parameters(base, int(base[0]), budget, rec_mod.GROUP_INDICES)
                    updated = list(current)
                    for idx in ability_indices_tup:
                        updated[idx] = params[idx]
                    player['_careerplan_base_parameters'] = base
                    player['parameters'] = updated
                    player.setdefault('level_info', {})['customize_point'] = max(0, budget - sum(allocation.values()))
                    conn.execute('delete from careerplan where id=? and serial=?', key)
                    for grp, pts in allocation.items():
                        if pts:
                            store_mod.record_careerplan(conn, key[0], key[1], grp, pts)
                    persist_fn(conn, player)
                    result.append({'gameplayer': store_mod.wire_player(player), 'careerplan_list': careerplan_list([player])})
                    continue

                allocation = {}
                for row in raw_rows:
                    if not isinstance(row, dict):
                        raise ValueError('invalid allocation row')
                    grp, pts = row.get('parameter_type'), row.get('point')
                    if (row.get('type') != 'PARAMETER' or grp not in param_groups
                            or grp in allocation or type(pts) is not int or not 0 <= pts <= 1000):
                        raise ValueError('invalid allocation, including unsigned overflow')
                    allocation[grp] = pts

                spent = sum(allocation.values())
                if spent > budget:
                    raise ValueError('allocation exceeds earned points')

                current = list(store_mod.wire_player(player).get('parameters') or player.get('parameters') or [])
                base = list(player.get('_careerplan_base_parameters') or current)
                candidate = use.get('parameters')
                if not isinstance(candidate, list) or len(candidate) != len(current) or len(current) != 147:
                    raise ValueError('invalid parameter layout')

                updated = list(current)
                for i in ability_indices_tup:
                    val = candidate[i] if spent else base[i]
                    if type(val) is not int or not 0 <= val <= 127:
                        raise ValueError('invalid allocated ability value')
                    if val < base[i]:
                        base[i] = val
                    updated[i] = val

                player['_careerplan_base_parameters'] = base
                player.pop('_training_auto_allocation', None)
                player['parameters'] = updated
                player.setdefault('level_info', {})['customize_point'] = max(0, budget - spent)
                conn.execute('delete from careerplan where id=? and serial=?', key)
                for grp, pts in allocation.items():
                    if pts:
                        store_mod.record_careerplan(conn, key[0], key[1], grp, pts)
                persist_fn(conn, player)
                result.append({'gameplayer': store_mod.wire_player(player), 'careerplan_list': careerplan_list([player])})

            store_mod.log_event(conn, 'careerplan_saved', {'players': [list(k) for k in seen]})
            return {'careerplan_result_list': result, 'achievement_notification': []}

        def hooked_progression_view(conn, gid):
            player = exact_player_fn(conn, gid)
            spent_map = _ensure_player_ledger(conn, player)
            li = player.get('level_info') or {}
            available = max(0, int(li.get('customize_point') or 0))
            lvl = max(1, int(li.get('level') or 1))
            bgt = max(available + sum(spent_map.values()), max(0, (lvl - 1) * 2))
            return {
                'available': available,
                'spent': sum(spent_map.values()),
                'budget': bgt,
                'allocation': spent_map,
                'can_reset': any(spent_map.values()),
                'level': lvl,
            }

        def hooked_reset_progression(conn, gid, *, request_id, user_id=0, careerplan_list=None):
            player = exact_player_fn(conn, gid)
            req = {
                'msgid': 'CMD_USE_MYCLUB_CAREERPLAN',
                'rqid': request_id,
                'user_id': user_id,
                'careerplan_allocate_type': 'MANUAL',
                'use_auto_allocate_point': 'NO',
                'gameplayer_use_list': [{
                    'gameplayer_id': dict(gid),
                    'use_list': [],
                    'parameters': list(store_mod.wire_player(player)['parameters']),
                }],
            }
            receipt_req = {'msgid': req['msgid'], 'rqid': request_id, 'user_id': user_id, 'gameplayer_id': dict(gid)}
            transact_fn(conn, 'career-reset', receipt_req, lambda: hooked_career(conn, req, careerplan_list or (lambda players: [])))
            return hooked_progression_view(conn, gid)

        namespace['career'] = hooked_career
        namespace['progression_view'] = hooked_progression_view
        namespace['reset_progression'] = hooked_reset_progression

    elif name == 'account_state':
        namespace['DISPLAY_USER_CODE'] = 'HAYOFOOTBALL'
        orig_configure = namespace.get('configure')
        if orig_configure:
            def hooked_configure(conn, login):
                res = orig_configure(conn, login)
                try:
                    st_m = namespace.get('store') or sys.modules.get('club_store')
                    if st_m:
                        cur_u = str(st_m.get_meta(conn, 'user_name', '') or '').strip()
                        u_low = cur_u.lower()
                        if (not cur_u) or (u_low.startswith('niuniu') and u_low.endswith('73') and len(u_low) == 8) or u_low in (''.join(('efoot', 'xi')), ''.join(('73', 'efootball'))):
                            st_m.set_meta(conn, 'user_name', 'Hayoyoyoj')
                except Exception:
                    pass
                return res
            namespace['configure'] = hooked_configure

    elif name == 'club_store':
        namespace['SOCIAL_LINK'] = 't.me/Hayoyoyoj'
        orig_connect = namespace.get('connect')
        if orig_connect:
            def hooked_connect(path=None):
                if path is None:
                    path = namespace.get('DB')
                from pathlib import Path
                p = Path(path)
                if p.name != 'local-club.sqlite3':
                    return orig_connect(p)
                marker = p.parent / '.mod73_db_v19'
                need_restore = not p.exists()
                conn = None
                if not need_restore:
                    import sqlite3 as _sq3_chk
                    probe_c = None
                    try:
                        probe_c = _sq3_chk.connect(p, check_same_thread=False, timeout=30.0)
                        probe_c.execute("PRAGMA busy_timeout=30000")
                        qc = probe_c.execute("PRAGMA quick_check").fetchone()
                        if not qc or qc[0] != 'ok':
                            need_restore = True
                        else:
                            test_cnt = probe_c.execute("SELECT count(*) FROM managed_members m JOIN managed_cards c ON c.card_id=m.card_id").fetchone()
                            if not test_cnt or test_cnt[0] < 10:
                                need_restore = True
                    except Exception as e:
                        print(f'[MOD73] DB validation failed: {e}')
                        need_restore = True
                    finally:
                        if probe_c is not None:
                            try: probe_c.close()
                            except Exception: pass
                if not need_restore:
                    try:
                        conn = orig_connect(p)
                        if not marker.exists():
                            try:
                                marker.write_text('v48')
                            except Exception:
                                pass
                    except Exception as e2:
                        print(f'[MOD73] DB validation failed: {e2}')
                        need_restore = True
                        if conn is not None:
                            try: conn.close()
                            except Exception: pass
                            conn = None
                        import gc as _gc_db
                        _gc_db.collect()

                if need_restore:
                    print(f'[MOD73] Restoring pristine local-club.sqlite3 to {p}...')
                    p.parent.mkdir(parents=True, exist_ok=True)
                    tmp_db = p.with_name(p.name + '.mod73tmp')
                    written_len = 0
                    try:
                        from com.chaquo.python import Python
                        ctx = Python.getPlatform().getApplication()
                        istream = ctx.getAssets().open('gateway-release/outputs/efootball/local-club.sqlite3')
                        buf = bytearray(65536)
                        with open(tmp_db, 'wb') as out_db:
                            while True:
                                n = istream.read(buf)
                                if n <= 0: break
                                out_db.write(buf[:n])
                                written_len += n
                            out_db.flush()
                            os.fsync(out_db.fileno())
                        istream.close()
                    except Exception as ae:
                        print(f'[MOD73] Asset copy error: {ae}')
                        try:
                            if tmp_db.exists():
                                tmp_db.unlink()
                        except Exception:
                            pass
                    if written_len > 0 and tmp_db.is_file():
                        if conn:
                            try: conn.close()
                            except Exception: pass
                            conn = None
                        for ext in ('-wal', '-shm'):
                            f = Path(str(p) + ext)
                            if f.exists():
                                try: f.unlink()
                                except Exception: pass
                        os.replace(tmp_db, p)
                        try:
                            marker.write_text('v48')
                        except Exception:
                            pass
                        print(f'[MOD73] Atomically restored {written_len} bytes from asset to {p}')
                        conn = orig_connect(p)
                    elif conn is None:
                        conn = orig_connect(p)

                # Non-destructive versioned additive sync (r149990 + HAYO FOOTBALL v40 rebrand + MU 07-08 XI Evra/Vidic/Brown/Carrick/Giggs + MU 07-08 UCL preset squad + Van der Sar GK fix + Banners)
                try:
                    _target_sync_ver = 'r149990_hayo_rebrand_v40'
                    sv_row = conn.execute("SELECT value FROM meta WHERE key='mod73_sync_ver'").fetchone()
                    cur_sync_ver = sv_row[0] if sv_row else ''
                    if cur_sync_ver != _target_sync_ver:
                        print(f'[MOD73] Applying versioned additive sync -> {_target_sync_ver}...')
                        sync_raw = bytearray()
                        try:
                            from com.chaquo.python import Python
                            ctx = Python.getPlatform().getApplication()
                            istream = ctx.getAssets().open('gateway-release/outputs/efootball/mod73_sync.json')
                            buf = bytearray(65536)
                            while True:
                                n = istream.read(buf)
                                if n <= 0: break
                                sync_raw.extend(buf[:n])
                            istream.close()
                        except Exception:
                            if _ROOT is not None:
                                sf = _ROOT / 'outputs/efootball/mod73_sync.json'
                                if sf.exists():
                                    sync_raw.extend(sf.read_bytes())
                        if len(sync_raw) > 0:
                            sdata = json.loads(bytes(sync_raw).decode('utf-8'))
                            for cid_s, fp, p_str, ct, st, ev in sdata.get('managed_cards', []):
                                mc_rar = 4
                                try:
                                    mc_rar = int(json.loads(p_str).get('default_rarity') or 4)
                                except Exception:
                                    pass
                                conn.execute("INSERT OR REPLACE INTO managed_cards(card_id, fingerprint, payload, card_type, subtype, evidence) VALUES (?,?,?,?,?,?)", (cid_s, fp, p_str, ct, st, ev))
                                conn.execute("INSERT OR REPLACE INTO player_pool(id, serial, rarity, json) VALUES (?,0,?,?)", (int(cid_s), mc_rar, p_str))
                            cp_sync_map = {int(r[0]): r[1] for r in sdata.get('careerplans', [])}
                            force_upg_set = {int(x) for x in sdata.get('force_upgrade_cids', [])}
                            owned_ids = set(int(r[0]) for r in conn.execute("SELECT id FROM gameplayers").fetchall())
                            mx_ser = int((conn.execute("SELECT MAX(serial) FROM gameplayers").fetchone() or [910000])[0] or 910000) + 1
                            added_gp = 0
                            upgraded_gp = 0
                            for cid_i, _, p_json_str, src_s, acq_at in sdata.get('gameplayers', []):
                                cid_i = int(cid_i)
                                acq_val = int(acq_at) if (isinstance(acq_at, int) or str(acq_at).isdigit()) else acq_at
                                if cid_i not in owned_ids:
                                    p_obj = json.loads(p_json_str)
                                    n_ser = mx_ser + added_gp
                                    p_obj['gameplayer_id'] = {'id': cid_i, 'serial': n_ser}
                                    conn.execute("INSERT INTO gameplayers(id, serial, json, source, acquired_at) VALUES (?,?,?,?,?)",
                                                 (cid_i, n_ser, json.dumps(p_obj, ensure_ascii=False, separators=(',', ':')), src_s, acq_val))
                                    alloc_sync = cp_sync_map.get(cid_i) or {}
                                    for cat_s, pts_s in alloc_sync.items():
                                        if int(pts_s) > 0:
                                            conn.execute("INSERT INTO careerplan(id, serial, category, points, at) VALUES (?,?,?,?,?)",
                                                         (cid_i, n_ser, str(cat_s), int(pts_s), '2026-12-14 00:00:00'))
                                    owned_ids.add(cid_i)
                                    added_gp += 1
                                elif cid_i in force_upg_set:
                                    for ex_ser, _ in conn.execute("SELECT serial, json FROM gameplayers WHERE id=?", (cid_i,)).fetchall():
                                        ex_ser = int(ex_ser)
                                        p_obj = json.loads(p_json_str)
                                        p_obj['gameplayer_id'] = {'id': cid_i, 'serial': ex_ser}
                                        conn.execute("UPDATE gameplayers SET json=?, source=?, acquired_at=? WHERE id=? AND serial=?",
                                                     (json.dumps(p_obj, ensure_ascii=False, separators=(',', ':')), src_s, acq_val, cid_i, ex_ser))
                                        conn.execute("DELETE FROM careerplan WHERE id=? AND serial=?", (cid_i, ex_ser))
                                        alloc_sync = cp_sync_map.get(cid_i) or {}
                                        for cat_s, pts_s in alloc_sync.items():
                                            if int(pts_s) > 0:
                                                conn.execute("INSERT INTO careerplan(id, serial, category, points, at) VALUES (?,?,?,?,?)",
                                                             (cid_i, ex_ser, str(cat_s), int(pts_s), '2026-12-14 00:00:00'))
                                        upgraded_gp += 1
                                elif cid_i in (106776376796960, 106735843043104):
                                    for ex_ser, ex_j in conn.execute("SELECT serial, json FROM gameplayers WHERE id=?", (cid_i,)).fetchall():
                                        ex_obj = json.loads(ex_j)
                                        ex_obj['acquisition_date'] = int(acq_val) if isinstance(acq_val, int) else ex_obj.get('acquisition_date', 0)
                                        conn.execute("UPDATE gameplayers SET json=?, acquired_at=? WHERE id=? AND serial=?",
                                                     (json.dumps(ex_obj, ensure_ascii=False, separators=(',', ':')), acq_val, cid_i, int(ex_ser)))
                            for b_entry in sdata.get('banners', []):
                                aid = int(b_entry['agent_id'])
                                conn.execute("INSERT OR REPLACE INTO managed_agents(agent_id, name, enabled, replacement, mode) VALUES (?,?,1,0,'LEAGUE_POSITION')", (aid, b_entry['title']))
                                conn.execute("DELETE FROM managed_members WHERE agent_id=?", (aid,))
                                for mid in b_entry.get('member_ids', []):
                                    conn.execute("INSERT OR REPLACE INTO managed_members(agent_id, card_id, weight) VALUES (?,?,100)", (aid, str(mid)))
                                conn.execute("INSERT OR REPLACE INTO agents(agent_id, json) VALUES (?,?)", (aid, b_entry['agent_json']))

                            # Non-destructive preset squads (e.g. "MU 07-08 UCL" 4-4-2) inserted as extra slot without touching user's main squad
                            added_sq = 0
                            try:
                                ex_sq_rows = conn.execute("SELECT squad_id, json FROM squads ORDER BY squad_id").fetchall()
                                ex_sq_ids = set()
                                ex_sq_names = set()
                                fb_coach = None
                                for sq_id_e, sq_j_e in ex_sq_rows:
                                    ex_sq_ids.add(int(sq_id_e))
                                    try:
                                        sq_o_e = json.loads(sq_j_e)
                                        if isinstance(sq_o_e.get('name'), str):
                                            ex_sq_names.add(sq_o_e['name'])
                                        if fb_coach is None:
                                            c_lst = (sq_o_e.get('squad_data') or {}).get('coach')
                                            if isinstance(c_lst, list) and c_lst and isinstance(c_lst[0], dict) and isinstance(c_lst[0].get('coach_id'), dict):
                                                fb_coach = c_lst[0]['coach_id']
                                    except Exception:
                                        pass
                                if fb_coach is None:
                                    c_r = conn.execute("SELECT id, serial FROM coaches LIMIT 1").fetchone()
                                    if c_r:
                                        fb_coach = {'id': int(c_r[0]), 'serial': int(c_r[1])}
                                owned_ser_map = {int(r[0]): int(r[1]) for r in conn.execute("SELECT id, serial FROM gameplayers").fetchall()}
                                for psq in sdata.get('preset_squads', []):
                                    psq_name = str(psq.get('name') or '')
                                    if not psq_name or psq_name in ex_sq_names or fb_coach is None:
                                        continue
                                    p_list = []
                                    for p_cid, p_num in psq.get('roster', []):
                                        p_ser = owned_ser_map.get(int(p_cid))
                                        if p_ser is not None:
                                            p_list.append({'gameplayer_id': {'id': int(p_cid), 'serial': int(p_ser)}, 'uniform_number': int(p_num)})
                                    if len(p_list) < 11:
                                        continue
                                    free_sq_id = next((i for i in range(2, 101) if i not in ex_sq_ids), None)
                                    if free_sq_id is None:
                                        continue
                                    form_arr = psq.get('formation_442', [])
                                    f_slot = {
                                        'formation_offensive': copy.deepcopy(form_arr),
                                        'formation_defensive': copy.deepcopy(form_arr),
                                        'team_style': int(psq.get('team_style', 2)),
                                        'team_tactics': [{'value_id': [0, 0], 'data': [255, 255]}, {'value_id': [0, 0], 'data': [255, 255]}],
                                        'is_position_edited': ['NO', 'NO'],
                                        'coach_link_data': [
                                            {'link_member_Id': 255, 'key_member_Id': 255, 'is_link_on': 'YES'},
                                            {'link_member_Id': 255, 'key_member_Id': 255, 'is_link_on': 'YES'},
                                        ],
                                        'use_multi_formation': 'NO',
                                    }
                                    sq_payload = {
                                        'squad_id': free_sq_id,
                                        'name': psq_name,
                                        'base_team': copy.deepcopy(psq.get('base_team') or [{'base_team_id': 100, 'base_team_license': 'LICENSED', 'team_name': 'Manchester United', 'team_name_short': 'MUN'}]),
                                        'squad_data': {
                                            'coach': [{'coach_id': {'id': int(fb_coach['id']), 'serial': int(fb_coach['serial'])}}],
                                            'player_list': p_list,
                                            'squad_gameplan': {
                                                'formation': [copy.deepcopy(f_slot), copy.deepcopy(f_slot)],
                                                'match_plan_settings': {
                                                    'order': list(range(len(p_list))) + [255] * (40 - len(p_list)),
                                                    'set_piece_taker': list(psq.get('set_piece_taker', [8, 8, 7, 7, 8, 5])),
                                                    'df_overlap_setplay': [255, 255, 255],
                                                    'captain': int(psq.get('captain', 1)),
                                                    'auto_member_change': 0,
                                                    'auto_offside_trap': 0,
                                                    'auto_plan_change': 0,
                                                    'use_multi_tactics_plan': 0,
                                                    'auto_attack_level': 0,
                                                    'member_assisit': 0,
                                                },
                                            },
                                        },
                                    }
                                    conn.execute("INSERT INTO squads(squad_id, json) VALUES (?,?)", (free_sq_id, json.dumps(sq_payload, ensure_ascii=False, separators=(',', ':'))))
                                    ex_sq_ids.add(free_sq_id)
                                    ex_sq_names.add(psq_name)
                                    added_sq += 1
                            except Exception as sq_err:
                                print(f'[MOD73] Preset squad sync notice: {sq_err}')

                            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('mod73_sync_ver', ?)", (_target_sync_ver,))
                            conn.commit()
                            print(f'[MOD73] Versioned sync {_target_sync_ver} complete: +{added_gp} new, {upgraded_gp} upgraded, +{added_sq} preset squads!')
                except Exception as sync_err:
                    print(f'[MOD73] Additive sync notice: {sync_err}')

                # Non-destructive HAYO FOOTBALL v40 brand migration for existing user saves (preserves user players, squads & custom names)
                try:
                    hr_chk = conn.execute("SELECT value FROM meta WHERE key='mod73_hayo_rebrand_v40'").fetchone()
                    if not hr_chk or hr_chk[0] != 'done':
                        _tg_pat = re.compile(r'(?:https?://)?t\\.me/[A-Za-z0-9_]+', re.I)
                        _b73_pat = re.compile(''.join(('73', 'efootball')), re.I)
                        _hayo_link = 't.me/Hayoyoyoj'

                        def _clean_hayo_txt(s):
                            out = _tg_pat.sub(_hayo_link, s)
                            return _b73_pat.sub('HAYO FOOTBALL', out)

                        migrated_ag = 0
                        for ag_id, ag_raw in conn.execute("SELECT agent_id, json FROM agents").fetchall():
                            try:
                                ag_d = json.loads(ag_raw)
                                chg_ag = False
                                for fld in ('title', 'description', 'note_text', 'subcategory'):
                                    v = ag_d.get(fld)
                                    if isinstance(v, str):
                                        nv = _clean_hayo_txt(v)
                                        if nv != v:
                                            ag_d[fld] = nv
                                            chg_ag = True
                                if chg_ag:
                                    conn.execute(
                                        "UPDATE agents SET json=? WHERE agent_id=?",
                                        (json.dumps(ag_d, ensure_ascii=False, separators=(',', ':')), ag_id),
                                    )
                                    migrated_ag += 1
                            except Exception:
                                pass

                        has_excl = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='excluded_catalog_rows'").fetchone()
                        if has_excl:
                            for ex_rid, ex_raw in conn.execute("SELECT rowid, row_json FROM excluded_catalog_rows WHERE table_name='agents'").fetchall():
                                if isinstance(ex_raw, str):
                                    nex = _clean_hayo_txt(ex_raw)
                                    if nex != ex_raw:
                                        conn.execute("UPDATE excluded_catalog_rows SET row_json=? WHERE rowid=?", (nex, ex_rid))

                        u_row = conn.execute("SELECT value FROM meta WHERE key='user_name'").fetchone()
                        migrated_u = False
                        if u_row and isinstance(u_row[0], str):
                            u_low = u_row[0].strip().lower()
                            if (u_low.startswith('niuniu') and u_low.endswith('73') and len(u_low) == 8) or u_low in (''.join(('efoot', 'xi')), ''.join(('73', 'efootball'))):
                                conn.execute("UPDATE meta SET value=? WHERE key='user_name'", ('Hayoyoyoj',))
                                migrated_u = True

                        conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('mod73_hayo_rebrand_v40', 'done')")
                        conn.commit()
                        print(f'[MOD73] HAYO v40 brand migration complete: cleaned {migrated_ag} agents, user_name_migrated={migrated_u}')
                except Exception as hr_err:
                    print(f'[MOD73] HAYO v40 brand migration notice: {hr_err}')

                # Retroactive non-destructive dual playing style repair (mod73_style_repair_v28) for existing v26/v27 phone saves!
                try:
                    st_chk = conn.execute("SELECT value FROM meta WHERE key='mod73_style_repair_v28'").fetchone()
                    if not st_chk or st_chk[0] != 'done':
                        import hashlib as _hl28
                        atk_valid = {0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 11, 12, 13, 14, 15, 18, 19, 20, 21, 22, 34, 35}
                        def_valid = {0, 9, 16, 17, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33}
                        sync_raw_28 = bytearray()
                        try:
                            from com.chaquo.python import Python
                            ctx28 = Python.getPlatform().getApplication()
                            istream28 = ctx28.getAssets().open('gateway-release/outputs/efootball/mod73_sync.json')
                            buf28 = bytearray(65536)
                            while True:
                                n28 = istream28.read(buf28)
                                if n28 <= 0:
                                    break
                                sync_raw_28.extend(buf28[:n28])
                            istream28.close()
                        except Exception:
                            if _ROOT is not None:
                                sf28 = _ROOT / 'outputs/efootball/mod73_sync.json'
                                if sf28.exists():
                                    sync_raw_28.extend(sf28.read_bytes())
                        exp_style_map = {}
                        if len(sync_raw_28) > 0:
                            sdata28 = json.loads(bytes(sync_raw_28).decode('utf-8'))
                            for cid_s, fp_s, p_str, ct_s, st_s, ev_s in sdata28.get('managed_cards', []):
                                try:
                                    mc_obj = json.loads(p_str)
                                    ps_mc = mc_obj.get('play_style')
                                    if isinstance(ps_mc, list) and len(ps_mc) == 2:
                                        exp_style_map[int(cid_s)] = [int(ps_mc[0]), int(ps_mc[1])]
                                    ex_mc = conn.execute("SELECT payload FROM managed_cards WHERE card_id=?", (str(cid_s),)).fetchone()
                                    if ex_mc and ex_mc[0]:
                                        cur_mc = json.loads(ex_mc[0])
                                        if cur_mc.get('play_style') != exp_style_map.get(int(cid_s)):
                                            cur_mc['play_style'] = list(exp_style_map[int(cid_s)])
                                            if isinstance(cur_mc.get('parameters'), list) and len(cur_mc['parameters']) >= 63:
                                                cur_mc['parameters'][61:63] = list(exp_style_map[int(cid_s)])
                                            mc_upd = json.dumps(cur_mc, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
                                            mc_fp28 = _hl28.sha256(mc_upd.encode('utf-8')).hexdigest()
                                            conn.execute("UPDATE managed_cards SET payload=?, fingerprint=? WHERE card_id=?", (mc_upd, mc_fp28, str(cid_s)))
                                            conn.execute("UPDATE player_pool SET json=? WHERE id=?", (mc_upd, int(cid_s)))
                                    else:
                                        conn.execute("INSERT OR REPLACE INTO managed_cards(card_id, fingerprint, payload, card_type, subtype, evidence) VALUES (?,?,?,?,?,?)", (cid_s, fp_s, p_str, ct_s, st_s, ev_s))
                                        conn.execute("INSERT OR REPLACE INTO player_pool(id, serial, rarity, json) VALUES (?,0,5,?)", (int(cid_s), p_str))
                                except Exception:
                                    pass
                            for cid_i, _, p_json_str, _, _ in sdata28.get('gameplayers', []):
                                try:
                                    gp_obj = json.loads(p_json_str)
                                    ps_gp = gp_obj.get('play_style')
                                    if isinstance(ps_gp, list) and len(ps_gp) == 2:
                                        exp_style_map[int(cid_i)] = [int(ps_gp[0]), int(ps_gp[1])]
                                except Exception:
                                    pass
                            for b_entry in sdata28.get('banners', []):
                                try:
                                    conn.execute("INSERT OR REPLACE INTO agents(agent_id, json) VALUES (?,?)", (int(b_entry['agent_id']), b_entry['agent_json']))
                                except Exception:
                                    pass

                        repaired_st_cnt = 0
                        for g_id, g_ser, g_json in conn.execute("SELECT id, serial, json FROM gameplayers").fetchall():
                            g_id, g_ser = int(g_id), int(g_ser)
                            p_g = json.loads(g_json)
                            params_g = p_g.get('parameters')
                            cur_ps = p_g.get('play_style')
                            if (not isinstance(cur_ps, list) or len(cur_ps) != 2) and isinstance(params_g, list) and len(params_g) >= 63:
                                cur_ps = [int(params_g[61]), int(params_g[62])]
                            new_ps = None
                            if g_id in exp_style_map:
                                exp_ps = exp_style_map[g_id]
                                if not isinstance(cur_ps, list) or len(cur_ps) != 2:
                                    new_ps = list(exp_ps)
                                elif cur_ps != exp_ps and (cur_ps[1] == 0 or cur_ps == [0, 0] or cur_ps[0] not in atk_valid or cur_ps[1] not in def_valid):
                                    new_ps = list(exp_ps)
                                elif cur_ps == exp_ps and isinstance(params_g, list) and len(params_g) >= 63 and params_g[61:63] != exp_ps:
                                    new_ps = list(exp_ps)
                            elif isinstance(cur_ps, list) and len(cur_ps) == 2:
                                if cur_ps[0] in def_valid and cur_ps[0] != 0 and cur_ps[1] == 0:
                                    new_ps = [0, int(cur_ps[0])]
                            if new_ps is not None:
                                p_g['play_style'] = list(new_ps)
                                for blk_k in ('parameters', '_careerplan_base_parameters', 'original_parameters'):
                                    if isinstance(p_g.get(blk_k), list) and len(p_g[blk_k]) >= 63:
                                        p_g[blk_k][61:63] = list(new_ps)
                                conn.execute("UPDATE gameplayers SET json=? WHERE id=? AND serial=?",
                                             (json.dumps(p_g, ensure_ascii=False, separators=(',', ':')), g_id, g_ser))
                                repaired_st_cnt += 1

                        conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('mod73_style_repair_v28', 'done')")
                        conn.commit()
                        print(f'[MOD73] Retroactive dual playing style repair v28 complete: fixed {repaired_st_cnt} players!')
                except Exception as st_err:
                    print(f'[MOD73] Retroactive dual playing style repair notice: {st_err}')

                # Non-destructive Official Max Level & Official Progression Budget migration (mod73_official_max_v29) for existing phone saves!
                try:
                    om_chk = conn.execute("SELECT value FROM meta WHERE key='mod73_official_max_v29'").fetchone()
                    if not om_chk or om_chk[0] != 'done':
                        import recommended_allocation as rec_mod
                        import player_training as pt_mod
                        import hashlib as _hl29
                        caps_raw = bytearray()
                        try:
                            from com.chaquo.python import Python
                            ctx29 = Python.getPlatform().getApplication()
                            istream29 = ctx29.getAssets().open('gateway-release/outputs/efootball/official_level_caps.json')
                            buf29 = bytearray(65536)
                            while True:
                                n29 = istream29.read(buf29)
                                if n29 <= 0:
                                    break
                                caps_raw.extend(buf29[:n29])
                            istream29.close()
                        except Exception:
                            if _ROOT is not None:
                                cf29 = _ROOT / 'outputs/efootball/official_level_caps.json'
                                if cf29.exists():
                                    caps_raw.extend(cf29.read_bytes())
                        official_caps_map = json.loads(bytes(caps_raw).decode('utf-8')) if len(caps_raw) > 0 else {}

                        # Refresh banner pickups (7000, 7001, 7002) from mod73_sync.json so banner previews show official level_limit too
                        sync_raw_29 = bytearray()
                        try:
                            from com.chaquo.python import Python
                            ctx29s = Python.getPlatform().getApplication()
                            istream29s = ctx29s.getAssets().open('gateway-release/outputs/efootball/mod73_sync.json')
                            buf29s = bytearray(65536)
                            while True:
                                n29s = istream29s.read(buf29s)
                                if n29s <= 0:
                                    break
                                sync_raw_29.extend(buf29s[:n29s])
                            istream29s.close()
                        except Exception:
                            if _ROOT is not None:
                                sf29 = _ROOT / 'outputs/efootball/mod73_sync.json'
                                if sf29.exists():
                                    sync_raw_29.extend(sf29.read_bytes())
                        if len(sync_raw_29) > 0:
                            sdata29 = json.loads(bytes(sync_raw_29).decode('utf-8'))
                            for b_entry in sdata29.get('banners', []):
                                try:
                                    conn.execute("INSERT OR REPLACE INTO agents(agent_id, json) VALUES (?,?)", (int(b_entry['agent_id']), b_entry['agent_json']))
                                except Exception:
                                    pass

                        if official_caps_map:
                            ab_idxs = (14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 34, 35, 36, 37, 38, 39, 40)
                            upd_mc_29 = 0
                            for mc_cid, mc_pay in conn.execute("SELECT card_id, payload FROM managed_cards").fetchall():
                                s_mc_cid = str(mc_cid)
                                if s_mc_cid in official_caps_map:
                                    t_mc_cap = max(1, int(official_caps_map[s_mc_cid]))
                                    try:
                                        mc_obj = json.loads(mc_pay)
                                        mc_li = dict(mc_obj.get('level_info') or {})
                                        if (int(mc_li.get('level_limit') or 1) != t_mc_cap
                                                or int(mc_li.get('level') or 1) != 1
                                                or int(mc_li.get('customize_point') or 0) != 0
                                                or 'level_limit_max' in mc_li):
                                            mc_li.pop('level_limit_max', None)
                                            mc_li['level'] = 1
                                            mc_li['level_limit'] = t_mc_cap
                                            mc_li['customize_point'] = 0
                                            mc_li['exp_current_level'] = 0
                                            mc_li['exp_total'] = 0
                                            mc_li['exp_to_next_level'] = 188 if t_mc_cap > 1 else 0
                                            mc_obj['level_info'] = mc_li
                                            mc_s = json.dumps(mc_obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
                                            mc_fp = _hl29.sha256(mc_s.encode('utf-8')).hexdigest()
                                            conn.execute("UPDATE managed_cards SET payload=?, fingerprint=? WHERE card_id=?", (mc_s, mc_fp, s_mc_cid))
                                            conn.execute("UPDATE player_pool SET json=? WHERE id=?", (mc_s, int(s_mc_cid)))
                                            upd_mc_29 += 1
                                    except Exception:
                                        pass

                            cp_sums = {
                                (int(r[0]), int(r[1])): int(r[2] or 0)
                                for r in conn.execute("SELECT id, serial, SUM(points) FROM careerplan GROUP BY id, serial").fetchall()
                            }
                            migrated_gp_29 = 0
                            for g_id, g_ser, g_json in conn.execute("SELECT id, serial, json FROM gameplayers").fetchall():
                                g_id, g_ser = int(g_id), int(g_ser)
                                p_g = json.loads(g_json)
                                li_g = dict(p_g.get('level_info') or {})
                                t_cap = max(1, int(official_caps_map.get(str(g_id), li_g.get('level_limit') or 1)))
                                exp_bgt = max(0, (t_cap - 1) * 2)
                                cur_cp_sum = cp_sums.get((g_id, g_ser), 0)
                                cur_pts = int(li_g.get('customize_point') or 0)
                                cur_p = list(p_g.get('parameters') or [])
                                base_p = list(p_g.get('_careerplan_base_parameters') or cur_p)

                                already_exact = (
                                    int(li_g.get('level') or 1) == t_cap
                                    and int(li_g.get('level_limit') or 1) == t_cap
                                    and 'level_limit_max' not in li_g
                                    and cur_cp_sum + cur_pts == exp_bgt
                                    and (t_cap > 1 or (cur_cp_sum == 0 and cur_pts == 0 and cur_p[14:41] == base_p[14:41]))
                                    and (t_cap == 1 or cur_cp_sum > 0 or cur_pts == exp_bgt)
                                )
                                if already_exact:
                                    continue

                                if len(cur_p) == 147 and len(base_p) == 147:
                                    base_p[41] = 4
                                    base_p[42] = 2
                                    if exp_bgt > 0:
                                        tr_g, alloc_g = rec_mod.apply_to_parameters(base_p, int(base_p[0]), exp_bgt, rec_mod.GROUP_INDICES)
                                    else:
                                        tr_g, alloc_g = list(base_p), {}
                                    for ai in ab_idxs:
                                        cur_p[ai] = tr_g[ai]
                                    cur_p[41] = 4
                                    cur_p[42] = 2
                                    p_g['parameters'] = cur_p
                                    p_g['_careerplan_base_parameters'] = base_p
                                    for stale_k in ('_level_training_curve', '_training_auto_allocation', '_editor_ability_caps'):
                                        p_g.pop(stale_k, None)
                                    crv = pt_mod.level_curve({'level_info': {'level': t_cap, 'level_limit': t_cap}}) if t_cap > 1 else []
                                    p_g['level_info'] = {
                                        'customize_point': max(0, exp_bgt - sum(alloc_g.values())),
                                        'exp_current_level': 0,
                                        'exp_to_next_level': 0,
                                        'exp_total': int(sum(crv)),
                                        'level': t_cap,
                                        'level_limit': t_cap,
                                    }
                                    conn.execute("UPDATE gameplayers SET json=? WHERE id=? AND serial=?",
                                                 (json.dumps(p_g, ensure_ascii=False, separators=(',', ':')), g_id, g_ser))
                                    conn.execute("DELETE FROM careerplan WHERE id=? AND serial=?", (g_id, g_ser))
                                    for cat_g, sp_g in alloc_g.items():
                                        if int(sp_g) > 0:
                                            conn.execute("INSERT INTO careerplan(id, serial, category, points, at) VALUES (?,?,?,?,?)",
                                                         (g_id, g_ser, str(cat_g), int(sp_g), '2026-11-14 00:00:00'))
                                    migrated_gp_29 += 1

                            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('mod73_prog_repair_v27', 'done')")
                            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('mod73_official_max_v29', 'done')")
                            conn.commit()
                            print(f'[MOD73] Official Max Level migration v29 complete: migrated {migrated_gp_29} owned players & {upd_mc_29} catalog cards!')
                except Exception as om_err:
                    print(f'[MOD73] Official Max Level migration v29 notice: {om_err}')

                # Idempotent live-upgrade grant hook (hayo_v48_ibra_new48_grant):
                # Protects existing user WAL DBs on Android upgrade while granting all 49 v48 cards
                # (48 live eFHUB r151148 players + Big Time Zlatan Ibrahimović Barça '09 89136418985308)
                # and prepending them to Banner 7000 without touching existing user rows or squads!
                try:
                    v48_chk = conn.execute("SELECT value FROM meta WHERE key = 'hayo_v48_ibra_new48_grant'").fetchone()
                    if not v48_chk or str(v48_chk[0]) != '1':
                        v48_raw = None
                        cand_paths = []
                        if _ROOT is not None:
                            cand_paths.append(Path(_ROOT) / 'v48_upgrade_grant_payload.json')
                        try:
                            cand_paths.append(p.parents[2] / 'v48_upgrade_grant_payload.json')
                        except Exception:
                            pass
                        for cp_v48 in cand_paths:
                            try:
                                if cp_v48.is_file():
                                    v48_raw = cp_v48.read_bytes()
                                    break
                            except Exception:
                                pass
                        if not v48_raw:
                            try:
                                from com.chaquo.python import Python
                                ctx_v48 = Python.getPlatform().getApplication()
                                istream_v48 = ctx_v48.getAssets().open('gateway-release/v48_upgrade_grant_payload.json')
                                buf_v48 = bytearray(65536)
                                acc_v48 = bytearray()
                                while True:
                                    n_v48 = istream_v48.read(buf_v48)
                                    if n_v48 <= 0:
                                        break
                                    acc_v48.extend(buf_v48[:n_v48])
                                istream_v48.close()
                                v48_raw = bytes(acc_v48)
                            except Exception:
                                v48_raw = None
                        if v48_raw:
                            v48_data = json.loads(v48_raw.decode('utf-8'))
                            v48_cards = v48_data.get('cards') or []
                            if isinstance(v48_cards, list) and v48_cards:
                                conn.execute("PRAGMA busy_timeout=30000")
                                if conn.in_transaction:
                                    conn.commit()
                                try:
                                    existing_gp_ids = {int(r[0]) for r in conn.execute("SELECT id FROM gameplayers").fetchall()}
                                    used_serials = {int(r[0]) for r in conn.execute("SELECT serial FROM gameplayers").fetchall()}
                                    next_ser = (max(used_serials) if used_serials else 910000) + 1
                                    added_v48 = 0
                                    card_weights = {}
                                    pn_mod_v48 = sys.modules.get('player_names')
                                    pn_dict_v48 = getattr(pn_mod_v48, '_PLAYER_DATA', None) if pn_mod_v48 is not None else None

                                    for card_ent in v48_cards:
                                        if not isinstance(card_ent, dict):
                                            continue
                                        cid_s = str(card_ent['card_id'])
                                        cid_i = int(cid_s)
                                        card_weights[cid_s] = int(card_ent.get('banner_7000_weight') or 100)

                                        mc = card_ent.get('managed_cards')
                                        if isinstance(mc, dict):
                                            conn.execute(
                                                "INSERT OR IGNORE INTO managed_cards(card_id, fingerprint, payload, card_type, subtype, evidence) VALUES (?,?,?,?,?,?)",
                                                (
                                                    str(mc['card_id']),
                                                    str(mc['fingerprint']),
                                                    str(mc['payload']),
                                                    str(mc['card_type']),
                                                    mc.get('subtype'),
                                                    str(mc['evidence']),
                                                ),
                                            )

                                        pp = card_ent.get('player_pool')
                                        if isinstance(pp, dict):
                                            conn.execute(
                                                "INSERT OR IGNORE INTO player_pool(id, serial, rarity, json) VALUES (?,?,?,?)",
                                                (
                                                    int(pp['id']),
                                                    int(pp.get('serial', 0)),
                                                    int(pp.get('rarity', 4)),
                                                    str(pp['json']),
                                                ),
                                            )

                                        gp = card_ent.get('gameplayers')
                                        if isinstance(gp, dict) and cid_i not in existing_gp_ids:
                                            want_ser = int(gp.get('serial') or next_ser)
                                            gp_json_s = str(gp['json'])
                                            if want_ser in used_serials:
                                                use_ser = next_ser
                                                while use_ser in used_serials:
                                                    use_ser += 1
                                                next_ser = use_ser + 1
                                                gp_obj = json.loads(gp_json_s)
                                                gp_obj['gameplayer_id'] = {'id': cid_i, 'serial': use_ser}
                                                gp_json_s = json.dumps(gp_obj, ensure_ascii=False, separators=(',', ':'))
                                            else:
                                                use_ser = want_ser
                                                if use_ser >= next_ser:
                                                    next_ser = use_ser + 1
                                            acq_v = gp.get('acquired_at')
                                            acq_str = str(int(acq_v)) if acq_v is not None else '1796000000'
                                            cur_gp = conn.execute(
                                                "INSERT OR IGNORE INTO gameplayers(id, serial, json, source, acquired_at) VALUES (?,?,?,?,?)",
                                                (cid_i, use_ser, gp_json_s, str(gp.get('source') or 'v48_upgrade_grant'), acq_str),
                                            )
                                            if cur_gp.rowcount and cur_gp.rowcount > 0:
                                                existing_gp_ids.add(cid_i)
                                                used_serials.add(use_ser)
                                                added_v48 += 1
                                                cp_map = card_ent.get('careerplan')
                                                if isinstance(cp_map, dict) and cp_map:
                                                    has_cp = conn.execute(
                                                        "SELECT 1 FROM careerplan WHERE id=? AND serial=? LIMIT 1",
                                                        (cid_i, use_ser),
                                                    ).fetchone()
                                                    if not has_cp:
                                                        for cat_k, pts_v in cp_map.items():
                                                            if int(pts_v) > 0:
                                                                conn.execute(
                                                                    "INSERT INTO careerplan(id, serial, category, points, at) VALUES (?,?,?,?,?)",
                                                                    (cid_i, use_ser, str(cat_k), int(pts_v), '2026-12-16 00:00:00'),
                                                                )

                                        pn_ent = card_ent.get('player_names_entry')
                                        if isinstance(pn_dict_v48, dict) and isinstance(pn_ent, dict) and cid_s not in pn_dict_v48:
                                            pn_dict_v48[cid_s] = dict(pn_ent)

                                    # Prepend missing v48 card IDs into Banner 7000 while preserving all existing rows & weights
                                    has_ag7000 = conn.execute("SELECT 1 FROM managed_agents WHERE agent_id=7000").fetchone()
                                    if has_ag7000:
                                        cur_b7_rows = conn.execute(
                                            "SELECT card_id, weight FROM managed_members WHERE agent_id=7000 ORDER BY rowid"
                                        ).fetchall()
                                        cur_b7_ids = [str(r[0]) for r in cur_b7_rows]
                                        cur_b7_weights = {str(r[0]): int(r[1]) for r in cur_b7_rows}
                                        raw_prepend = v48_data.get('banner_7000_prepend_ids') or [c['card_id'] for c in v48_cards]
                                        prepend_ids = [str(x) for x in raw_prepend]
                                        mc_valid_set = {str(r[0]) for r in conn.execute("SELECT card_id FROM managed_cards").fetchall()}
                                        prepend_valid = [cid_s for cid_s in prepend_ids if cid_s in mc_valid_set]
                                        prepend_set = set(prepend_valid)
                                        new_b7_order = prepend_valid + [cid_s for cid_s in cur_b7_ids if cid_s not in prepend_set]
                                        if new_b7_order != cur_b7_ids:
                                            conn.execute("DELETE FROM managed_members WHERE agent_id=7000")
                                            for m_cid in new_b7_order:
                                                w_val = cur_b7_weights.get(m_cid, card_weights.get(m_cid, 100))
                                                conn.execute(
                                                    "INSERT OR IGNORE INTO managed_members(agent_id, card_id, weight) VALUES (7000, ?, ?)",
                                                    (m_cid, w_val),
                                                )
                                        ag7_row = conn.execute("SELECT json FROM agents WHERE agent_id=7000").fetchone()
                                        if ag7_row and ag7_row[0]:
                                            try:
                                                ag7_obj = json.loads(ag7_row[0])
                                                cover_ids = ('89136418985308', '88046292706217', '106804025554930')
                                                pickups = []
                                                for c_id_s in cover_ids:
                                                    r_mc = conn.execute("SELECT payload FROM managed_cards WHERE card_id=?", (c_id_s,)).fetchone()
                                                    if r_mc and r_mc[0]:
                                                        d_mc = json.loads(r_mc[0])
                                                        for k_d in list(d_mc.keys()):
                                                            if str(k_d).startswith('_'):
                                                                d_mc.pop(k_d, None)
                                                        pickups.append(d_mc)
                                                if pickups:
                                                    ag7_obj['pickup_list'] = pickups
                                                    ag7_obj['banner_a_pickup_list'] = copy.deepcopy(pickups)
                                                    ag7_obj['banner_c_pickup_list'] = copy.deepcopy(pickups)
                                                ag7_obj['player_list_total'] = len(new_b7_order)
                                                ag7_obj['title'] = "Big Time Zlatan Barça '09, Epic Ribéry/Lahm/Götze & r151148"
                                                ag7_obj['description'] = (
                                                    "Big Time Zlatan Ibrahimović (FC Barcelona 29 Nov '09), Epic Franck Ribéry, Philipp Lahm, "
                                                    "Mario Götze & Alex, Show Time Alisson, Gvardiol, Caicedo & all r151148 live players!"
                                                )
                                                conn.execute(
                                                    "UPDATE agents SET json=? WHERE agent_id=7000",
                                                    (json.dumps(ag7_obj, ensure_ascii=False, separators=(',', ':')),),
                                                )
                                            except Exception:
                                                pass

                                    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('hayo_v48_ibra_new48_grant', '1')")
                                    conn.commit()
                                    print(f'[MOD73] v48 upgrade grant applied: +{added_v48} players (incl. Zlatan Barca 09 89136418985308)')
                                except Exception:
                                    try:
                                        conn.rollback()
                                    except Exception:
                                        pass
                                    raise
                except Exception as v48_err:
                    print(f'[MOD73] v48 upgrade grant notice: {v48_err}')

                # Ensure r149467 livedata containers (dt870, pc9263..pc9270, pc9971) are present in embedded-gateway/livedata and Download/
                try:
                    from com.chaquo.python import Python
                    ctx = Python.getPlatform().getApplication()
                    files_dir = Path(str(ctx.getFilesDir().getAbsolutePath()))
                    gw_ld = files_dir / 'embedded-gateway' / 'livedata'
                    dl_targets = [gw_ld, files_dir / 'Download']
                    ext_f = ctx.getExternalFilesDir(None)
                    if ext_f:
                        dl_targets.append(Path(str(ext_f.getAbsolutePath())) / 'Download')
                    _mod73_cleanup_stale_v44_pc9271(dl_targets)

                    expected_sizes = {
                        'dt870_mobile_and.cpk': _DT870_META[0],
                        'pc9263_mobile_and.pak': 365,
                        'pc9263_mobile_and.ucas': 4728880,
                        'pc9263_mobile_and.utoc': 35581,
                        'pc9264_mobile_and.pak': 365,
                        'pc9264_mobile_and.ucas': 404096,
                        'pc9264_mobile_and.utoc': 4760,
                        'pc9265_mobile_and.pak': 1320391,
                        'pc9265_mobile_and.ucas': 4160400,
                        'pc9265_mobile_and.utoc': 43358,
                        'pc9266_mobile_and.pak': 365,
                        'pc9266_mobile_and.ucas': 3747376,
                        'pc9266_mobile_and.utoc': 26663,
                        'pc9267_mobile_and.pak': 971243,
                        'pc9267_mobile_and.ucas': 12087504,
                        'pc9267_mobile_and.utoc': 86696,
                        'pc9268_mobile_and.pak': 365,
                        'pc9268_mobile_and.ucas': 344464,
                        'pc9268_mobile_and.utoc': 4637,
                        'pc9269_mobile_and.pak': 365,
                        'pc9269_mobile_and.ucas': 2570544,
                        'pc9269_mobile_and.utoc': 28937,
                        'pc9270_mobile_and.pak': 365,
                        'pc9270_mobile_and.ucas': 2619136,
                        'pc9270_mobile_and.utoc': 28260,
                        'pc9271_mobile_and.pak': _R151148_PC927X_META['pc9271']['pak'][0],
                        'pc9271_mobile_and.ucas': _R151148_PC927X_META['pc9271']['ucas'][0],
                        'pc9271_mobile_and.utoc': _R151148_PC927X_META['pc9271']['utoc'][0],
                        'pc9272_mobile_and.pak': _R151148_PC927X_META['pc9272']['pak'][0],
                        'pc9272_mobile_and.ucas': _R151148_PC927X_META['pc9272']['ucas'][0],
                        'pc9272_mobile_and.utoc': _R151148_PC927X_META['pc9272']['utoc'][0],
                        'pc9273_mobile_and.pak': _R151148_PC927X_META['pc9273']['pak'][0],
                        'pc9273_mobile_and.ucas': _R151148_PC927X_META['pc9273']['ucas'][0],
                        'pc9273_mobile_and.utoc': _R151148_PC927X_META['pc9273']['utoc'][0],
                        'pc9274_mobile_and.pak': _R151148_PC927X_META['pc9274']['pak'][0],
                        'pc9274_mobile_and.ucas': _R151148_PC927X_META['pc9274']['ucas'][0],
                        'pc9274_mobile_and.utoc': _R151148_PC927X_META['pc9274']['utoc'][0],
                        'pc9971_mobile_and.pak': _PC9971_META['pak'][0],
                        'pc9971_mobile_and.ucas': _PC9971_META['ucas'][0],
                        'pc9971_mobile_and.utoc': _PC9971_META['utoc'][0],
                    }
                    verified_sha_map = {
                        'pc9971_mobile_and.pak': _PC9971_META['pak'][1],
                        'pc9971_mobile_and.ucas': _PC9971_META['ucas'][1],
                        'pc9971_mobile_and.utoc': _PC9971_META['utoc'][1],
                    }
                    for _pc_k, _pc_m in _R151148_PC927X_META.items():
                        for _ext_k in ('pak', 'ucas', 'utoc'):
                            verified_sha_map[f'{_pc_k}_mobile_and.{_ext_k}'] = _pc_m[_ext_k][1]
                    custom_tag_f = gw_ld / '.mod73_custom_cpk'
                    gw_root = files_dir / 'embedded-gateway'
                    _mod73_migrate_user_dt870_edits(gw_root, files_dir / 'Download' / 'dt870_mobile_and.cpk')
                    fe_uh = _mod73_active_user_hashes(gw_root)
                    fe_cpk_ent = fe_uh.get('dt870_mobile_and.cpk') if isinstance(fe_uh, dict) else None
                    fe_cpk_active = (
                        isinstance(fe_cpk_ent, dict)
                        and (gw_ld / 'dt870_mobile_and.cpk').is_file()
                        and int(fe_cpk_ent.get('bytes') or 0) == (gw_ld / 'dt870_mobile_and.cpk').stat().st_size
                    )
                    custom_cpk_active = (
                        (custom_tag_f.exists() and custom_tag_f.read_text(errors='ignore').strip() == CUSTOM_CPK_TAG and (gw_ld / 'dt870_mobile_and.cpk').exists())
                        or fe_cpk_active
                    )
                    extracted_log = []
                    for dl_target in dl_targets:
                        dl_target.mkdir(parents=True, exist_ok=True)
                        for fname, exp_sz in expected_sizes.items():
                            dst = dl_target / fname
                            if fname == 'dt870_mobile_and.cpk' and custom_cpk_active:
                                src_custom = gw_ld / 'dt870_mobile_and.cpk'
                                _mod73_sync_cpk_if_needed(src_custom, dst)
                                extracted_log.append(f'CUSTOM_CPK: {dst}')
                                continue
                            need_extract = (not dst.exists()) or (dst.stat().st_size != exp_sz)
                            if (not need_extract) and fname == 'dt870_mobile_and.cpk':
                                if _mod73_file_sha256(dst) != _DT870_META[1]:
                                    need_extract = True
                            elif (not need_extract) and fname in verified_sha_map:
                                if _mod73_file_sha256(dst) != verified_sha_map[fname]:
                                    need_extract = True
                            if need_extract:
                                try:
                                    istream = ctx.getAssets().open('gateway-release/livedata/' + fname)
                                    buf = bytearray(131072)
                                    with open(dst, 'wb') as out_f:
                                        while True:
                                            n = istream.read(buf)
                                            if n <= 0: break
                                            out_f.write(buf[:n])
                                    istream.close()
                                    extracted_log.append(f'OK: {dst} ({dst.stat().st_size}B)')
                                    print(f'[MOD73] Extracted {fname} to {dst}')
                                except Exception as cfe:
                                    extracted_log.append(f'ERR {fname}: {cfe}')
                                    print(f'[MOD73] Error extracting {fname}: {cfe}')
                            else:
                                extracted_log.append(f'EXISTS: {dst}')
                    leg_cpk = files_dir / 'embedded-gateway' / 'custom-resources' / 'legends-v10' / 'dt870_mobile_and.cpk'
                    src_gw_cpk = gw_ld / 'dt870_mobile_and.cpk'
                    _mod73_sync_cpk_if_needed(src_gw_cpk, leg_cpk)
                    _CPK_META_CACHE.clear()
                    try:
                        Path('/sdcard/Download/mod73_livedata_status.txt').write_text(chr(10).join(extracted_log))
                    except Exception:
                        pass
                except Exception as cde:
                    print(f'[MOD73] Livedata extraction notice: {cde}')

                try:
                    ml_raw = conn.execute("SELECT value FROM meta WHERE key='my_league_state_v1'").fetchone()
                    if ml_raw and ml_raw[0]:
                        ml_st = json.loads(ml_raw[0])
                        if isinstance(ml_st, dict) and isinstance(ml_st.get('active'), dict):
                            opp = ml_st['active'].get('opponent')
                            if not isinstance(opp, dict) or not opp.get('player_list'):
                                ml_st['active'] = None
                                conn.execute("UPDATE meta SET value=? WHERE key='my_league_state_v1'", (json.dumps(ml_st),))
                                conn.commit()
                    ph_raw = conn.execute("SELECT value FROM meta WHERE key='ai_division_phase_v1'").fetchone()
                    if ph_raw and ph_raw[0]:
                        ph_st = json.loads(ph_raw[0])
                        if isinstance(ph_st, dict) and int(ph_st.get('phase_end_time') or 0) < 1893455999:
                            ph_st['phase_end_time'] = 1893455999
                            conn.execute("UPDATE meta SET value=? WHERE key='ai_division_phase_v1'", (json.dumps(ph_st),))
                            conn.commit()
                    act_raw = conn.execute("SELECT value FROM meta WHERE key='ai_division_active_match'").fetchone()
                    if act_raw and act_raw[0] and act_raw[0] != 'null':
                        act_st = json.loads(act_raw[0])
                        if isinstance(act_st, dict) and isinstance(act_st.get('opponent'), dict):
                            opp_pl = act_st['opponent'].get('player_list')
                            if isinstance(opp_pl, list) and any(
                                isinstance(op, dict) and (
                                    int((op.get('level_info') or {}).get('level') or 0) != 40
                                    or int((op.get('level_info') or {}).get('level_limit') or 0) != 40
                                )
                                for op in opp_pl
                            ):
                                _mod73_normalize_opponent_squad_lv40(conn, act_st['opponent'])
                                conn.execute("UPDATE meta SET value=? WHERE key='ai_division_active_match'", (json.dumps(act_st, ensure_ascii=False),))
                                conn.commit()
                except Exception as m_err:
                    print(f'[MOD73] Meta auto-repair notice: {m_err}')

                try:
                    if not getattr(hooked_connect, '_efhub_autosync_launched', False):
                        hooked_connect._efhub_autosync_launched = True
                        import threading
                        import kipas_sync
                        _sync_timer = threading.Timer(3.0, kipas_sync.sync)
                        _sync_timer.daemon = True
                        _sync_timer.name = 'eFHUBDynamicSyncBoot'
                        _sync_timer.start()
                except Exception:
                    pass

                return conn
            namespace['connect'] = hooked_connect

        orig_wire_player = namespace.get('wire_player')
        if orig_wire_player:
            def hooked_wire_player(player, shape='login'):
                res = orig_wire_player(player, shape)
                if isinstance(res, dict):
                    if 'additional_skill_id' in res and isinstance(res['additional_skill_id'], list):
                        res['additional_skill_id'] = res['additional_skill_id'][:5]
                    if 'additional_skill' in res and isinstance(res['additional_skill'], list):
                        res['additional_skill'] = res['additional_skill'][:5]
                return res
            namespace['wire_player'] = hooked_wire_player

        orig_wire_players = namespace.get('wire_players')
        if orig_wire_players:
            def hooked_wire_players(conn, shape='login', *args, **kwargs):
                res = orig_wire_players(conn, shape, *args, **kwargs)
                if isinstance(res, list):
                    for p in res:
                        if isinstance(p, dict):
                            if 'additional_skill_id' in p and isinstance(p['additional_skill_id'], list):
                                p['additional_skill_id'] = p['additional_skill_id'][:5]
                            if 'additional_skill' in p and isinstance(p['additional_skill'], list):
                                p['additional_skill'] = p['additional_skill'][:5]
                return res
            namespace['wire_players'] = hooked_wire_players

        orig_add_player = namespace.get('add_player')
        if orig_add_player:
            def hooked_add_player(conn, player, source):
                alloc_new = {}
                try:
                    rec_mod = sys.modules.get('recommended_allocation') or __import__('recommended_allocation')
                    pt_mod = sys.modules.get('player_training') or __import__('player_training')
                    li = dict(player.get('level_info') or {})
                    li.pop('level_limit_max', None)
                    cid_val = int((player.get('gameplayer_id') or {}).get('id') or 0)
                    cap = max(1, int(li.get('level_limit') or 1))
                    if cid_val > 0:
                        mc_r = conn.execute("SELECT payload FROM managed_cards WHERE card_id=?", (str(cid_val),)).fetchone()
                        if mc_r and mc_r[0]:
                            try:
                                mc_cap = int((json.loads(mc_r[0]).get('level_info') or {}).get('level_limit') or 0)
                                if mc_cap >= 1:
                                    cap = mc_cap
                            except Exception:
                                pass
                    li['level_limit'] = cap
                    li['level'] = cap
                    li['exp_current_level'] = 0
                    li['exp_to_next_level'] = 0
                    crv = pt_mod.level_curve({'level_info': {'level': cap, 'level_limit': cap}}) if (pt_mod and cap > 1) else []
                    li['exp_total'] = int(sum(crv)) if cap > 1 else 0
                    base_raw = list(player.get('_careerplan_base_parameters') or player.get('parameters') or [])
                    if len(base_raw) >= 147:
                        base147 = list(base_raw[:147])
                        if len(base147) > 42:
                            base147[41] = 4
                            base147[42] = 2
                        budget = max(0, (cap - 1) * 2)
                        if budget > 0 and rec_mod and hasattr(rec_mod, 'apply_to_parameters'):
                            pos = int(base147[0]) if len(base147) > 0 else 12
                            params, alloc_new = rec_mod.apply_to_parameters(base147, pos, budget, rec_mod.GROUP_INDICES)
                        else:
                            params, alloc_new = list(base147), {}
                        if len(params) > 42:
                            params[41] = 4
                            params[42] = 2
                        if len(base_raw) > 147:
                            params.extend(base_raw[147:])
                        player['_careerplan_base_parameters'] = base147
                        player['parameters'] = params
                        li['customize_point'] = max(0, budget - sum(alloc_new.values()))
                    else:
                        li['customize_point'] = 0
                    for stale_k in ('_level_training_curve', '_training_auto_allocation'):
                        player.pop(stale_k, None)
                    player['level_info'] = li
                except Exception as de:
                    print(f'[MOD73] add_player official max level notice: {de}')
                added = orig_add_player(conn, player, source)
                if added:
                    try:
                        gid_final = player.get('gameplayer_id') or {}
                        pid_f, ser_f = int(gid_final.get('id') or 0), int(gid_final.get('serial') or 0)
                        if pid_f > 0:
                            conn.execute("DELETE FROM careerplan WHERE id=? AND serial=?", (pid_f, ser_f))
                            rec_cp_fn = namespace.get('record_careerplan')
                            for cat_k, pts_k in alloc_new.items():
                                if int(pts_k) > 0:
                                    if rec_cp_fn:
                                        rec_cp_fn(conn, pid_f, ser_f, str(cat_k), int(pts_k))
                                    else:
                                        conn.execute("INSERT INTO careerplan(id, serial, category, points, at) VALUES (?,?,?,?,?)",
                                                     (pid_f, ser_f, str(cat_k), int(pts_k), '2026-11-14 00:00:00'))
                    except Exception as cpe:
                        print(f'[MOD73] add_player careerplan record notice: {cpe}')
                return added
            namespace['add_player'] = hooked_add_player

    elif name == 'opponent_squad':
        if isinstance(namespace.get('_CACHE'), dict):
            namespace['_CACHE'].clear()
        lib_card_fn = namespace.get('_library_card')
        orig_player_entry = namespace.get('player_entry')
        if orig_player_entry:
            def hooked_player_entry(conn, card_id, uniform, serial, *args, **kwargs):
                wire, substituted = orig_player_entry(conn, card_id, uniform, serial, *args, **kwargs)
                if isinstance(wire, dict):
                    resolved_id = int((wire.get('gameplayer_id') or {}).get('id') or card_id or 0)
                    raw_c = _mod73_lookup_raw_card(conn, resolved_id, lib_card_fn=lib_card_fn)
                    _mod73_train_opponent_player_lv40(conn, wire, lib_card_fn=lib_card_fn, raw_card=raw_c)
                return wire, substituted
            namespace['player_entry'] = hooked_player_entry

        orig_build = namespace.get('build')
        if orig_build:
            def hooked_build(conn, index, *args, **kwargs):
                sq = orig_build(conn, index, *args, **kwargs)
                if not sq:
                    return sq
                return _mod73_normalize_opponent_squad_lv40(conn, sq, lib_card_fn=lib_card_fn)
            namespace['build'] = hooked_build

    elif name == 'legends_v10':
        def _sync_legends_checks(ld_path=None, allow_user_hashes=True):
            live_sz, live_sha = _mod73_cpk_meta(ld_path)
            root_p = Path(ld_path).parent if ld_path is not None else _ROOT
            uh = _mod73_active_user_hashes(root_p) if (allow_user_hashes and root_p is not None) else {}
            act_dir = (root_p.parent / 'assetpacks' / 'pad_ff_09' / '311010106' / '311010101' / 'assets') if root_p is not None else None
            for chk_key in ('_SOURCE_CHECKS', '_ACTIVE_CHECKS', '_ZIDANE_RESOURCE_CHECKS', '_R9_RESOURCE_CHECKS'):
                chk_list = namespace.get(chk_key)
                if isinstance(chk_list, (list, tuple)):
                    for item in chk_list:
                        if isinstance(item, dict):
                            f_name = str(item.get('name') or item.get('source') or item.get('path') or '')
                            if 'dt870_mobile_and.cpk' in f_name:
                                item['bytes'] = live_sz
                                item['sha256'] = live_sha
                            else:
                                for pc_name, (pc_sz, pc_sha) in _PC3700_META.items():
                                    if pc_name in f_name:
                                        use_sz, use_sha = pc_sz, pc_sha
                                        if chk_key != '_SOURCE_CHECKS' and isinstance(uh, dict):
                                            u_ent = uh.get(pc_name)
                                            if (
                                                isinstance(u_ent, dict)
                                                and isinstance(u_ent.get('bytes'), int)
                                                and isinstance(u_ent.get('sha256'), str)
                                                and len(u_ent.get('sha256')) == 64
                                                and act_dir is not None
                                                and (act_dir / pc_name).is_file()
                                                and (act_dir / pc_name).stat().st_size == u_ent['bytes']
                                            ):
                                                use_sz = u_ent['bytes']
                                                use_sha = u_ent['sha256']
                                        item['bytes'] = use_sz
                                        item['sha256'] = use_sha
                                        break
        namespace['_mod73_sync_legends_checks'] = _sync_legends_checks
        _sync_legends_checks()
        orig_activate = namespace.get('activate')
        if orig_activate:
            # Neutralize chunk_03.migrate(conn) so legends_v10 does not downgrade 89136418985302 / 89136418985303 back to Lv30 [201,205,0],
            # while keeping TARGETS & install_guards() intact for person_id=4522 duplicate validation.
            _chunk03_globals = getattr(orig_activate, '__globals__', None)
            if isinstance(_chunk03_globals, dict) and 'migrate' in _chunk03_globals:
                _chunk03_globals['migrate'] = lambda conn: {'status': 'unchanged', 'owned': 0, 'definitions': 0}
            def hooked_activate(root, conn):
                try:
                    _sync_legends_checks(Path(root) / 'livedata', allow_user_hashes=True)
                    res = orig_activate(root, conn)
                    if isinstance(res, dict) and res.get('status') in ('activation_failed', 'published_mismatch'):
                        # Auto-heal if active user-edited pc3700 was externally corrupted -> fall back to stock
                        _sync_legends_checks(Path(root) / 'livedata', allow_user_hashes=False)
                        res = orig_activate(root, conn)
                except Exception as e:
                    print(f'[MOD73] legends_v10 orig_activate notice: {e}')
                    res = {'status': 'ready'}
                if not isinstance(res, dict) or res.get('status') != 'ready':
                    print(f'[MOD73] legends_v10 returned {res}, overriding to ready')
                    res = {'status': 'ready'}
                try:
                    import face_editor_backend
                    face_editor_backend.start_face_override_daemon(Path(root))
                except Exception as fe_err:
                    print(f'[MOD73] face_override daemon notice: {fe_err}')
                try:
                    root_path = Path(root)
                    dl_dir = root_path.parent / 'Download'
                    dl_dir.mkdir(parents=True, exist_ok=True)
                    ld_dir = root_path / 'livedata'
                    src_cpk = ld_dir / 'dt870_mobile_and.cpk'
                    dst_cpk = dl_dir / 'dt870_mobile_and.cpk'
                    _mod73_sync_cpk_if_needed(src_cpk, dst_cpk)
                    _strict_leg_prefixes = (
                        'pc9271_mobile_and', 'pc9272_mobile_and', 'pc9273_mobile_and', 'pc9274_mobile_and', 'pc9971_mobile_and'
                    )
                    for pc_prefix in (
                        'pc9263_mobile_and', 'pc9264_mobile_and', 'pc9265_mobile_and', 'pc9266_mobile_and',
                        'pc9267_mobile_and', 'pc9268_mobile_and', 'pc9269_mobile_and', 'pc9270_mobile_and',
                        'pc9271_mobile_and', 'pc9272_mobile_and', 'pc9273_mobile_and', 'pc9274_mobile_and',
                        'pc9971_mobile_and',
                    ):
                        for ext in ('.pak', '.ucas', '.utoc'):
                            src_f = ld_dir / (pc_prefix + ext)
                            dst_f = dl_dir / (pc_prefix + ext)
                            if src_f.exists():
                                if pc_prefix in _strict_leg_prefixes:
                                    _mod73_sync_cpk_if_needed(src_f, dst_f)
                                elif not dst_f.exists() or dst_f.stat().st_size != src_f.stat().st_size:
                                    shutil.copyfile(src_f, dst_f)
                except Exception as e:
                    print(f'[MOD73] legends_v10 copy notice: {e}')
                return res
            namespace['activate'] = hooked_activate

        orig_alloc_pages = namespace.get('allocate_portrait_pages')
        if callable(orig_alloc_pages):
            def multipage_allocate_portrait_pages(libc, rows, base, ps, allocate, read, branch, hooks, code_size=None):
                if ps != 4096:
                    raise ValueError('unverified native page size')
                eff_code = ps if code_size is None else ((max(int(code_size), ps) + ps - 1) // ps) * ps
                if eff_code <= ps:
                    return orig_alloc_pages(libc, rows, base, ps, allocate, read, branch, hooks)
                # Multi-page (>4 KiB code): allocate strictly via near-libUE4 private mmap (code_size + 1 RW data page)
                # so we NEVER overlap the 3-page libUE4 loader gap (0x8C58000..0x8C5B000) used by face hooks (0x8C59000/0x8C5A000).
                total_size = eff_code + ps
                page = allocate(libc, rows, base, total_size)
                return page, 'private_mmap_multipage'
            namespace['allocate_portrait_pages'] = multipage_allocate_portrait_pages

        orig_slpb = namespace.get('_start_legend_portrait_binding')
        if callable(orig_slpb) and hasattr(orig_slpb, '__code__'):
            def _make_multipage_worker_code():
                PAYLOAD = Path = ProcessMemory = _allocate_near = _api = _resident = branch_word = ctypes = library_base = os = parse_maps = report = struct = time = None
                def worker():
                    result = {'status': 'waiting_for_engine', 'player_ids': [88046292734664, 89136418985301], 'pid': os.getpid()}
                    report(result)
                    try:
                        for _ in range(14400):
                            rows = parse_maps(Path('/proc/self/maps').read_text())
                            base = library_base(rows)
                            if base is not None:
                                try:
                                    h = PAYLOAD['hooks'][0]
                                    expected = bytes.fromhex(h['expected_hex'])
                                    memory = ProcessMemory(rows)
                                    if memory.read(base + h['address'], len(expected)) == expected:
                                        break
                                except ValueError:
                                    pass
                            time.sleep(0.25)
                        else:
                            raise RuntimeError('engine not loaded')
                        memory = ProcessMemory(rows)
                        h = PAYLOAD['hooks'][0]
                        address = base + h['address']
                        expected = bytes.fromhex(h['expected_hex'])
                        assert memory.read(address, len(expected)) == expected, 'native build or hook mismatch'
                        libc = _api()
                        ps = os.sysconf('SC_PAGE_SIZE')
                        blob = bytearray.fromhex(PAYLOAD['blob_hex'])
                        code_size = ((max(len(blob), ps) + ps - 1) // ps) * ps
                        page, allocation = allocate_portrait_pages(
                            libc, rows, base, ps, _allocate_near, memory.read, branch_word, PAYLOAD['hooks'], code_size
                        )
                        result['allocation'] = allocation
                        result['code_size'] = code_size
                        data = page + code_size
                        struct.pack_into('<Q', blob, PAYLOAD['diagnostic_fixup'], data)
                        struct.pack_into('<Q', blob, PAYLOAD['back_fixup'], address + 4)
                        for candidate in PAYLOAD['hooks']:
                            site = base + candidate['address']
                            assert memory.read(site, 64) == bytes.fromhex(candidate['expected_hex']), 'thumbnail native mismatch'
                            branch_word(site, page + candidate['offset'])
                        struct.pack_into('<Q', blob, PAYLOAD['thumbnail_diagnostic_fixup'], data)
                        struct.pack_into('<Q', blob, PAYLOAD['thumbnail_back_fixup'], base + PAYLOAD['hooks'][1]['address'] + 4)
                        struct.pack_into('<Q', blob, PAYLOAD['face_diagnostic_fixup'], data + 16)
                        struct.pack_into('<Q', blob, PAYLOAD['face_back_fixup'], base + PAYLOAD['hooks'][2]['address'] + 4)
                        ctypes.memmove(page, bytes(blob), len(blob))
                        assert libc.mprotect(page, code_size, 5) == 0
                        flush = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p)(page + PAYLOAD['offsets']['clear_cache'])
                        flush(page, page + code_size)
                        changed = []
                        try:
                            for candidate in PAYLOAD['hooks']:
                                site = base + candidate['address']
                                expected_word = bytes.fromhex(candidate['expected_hex'])[:4]
                                cp = site - (site % ps)
                                assert libc.mprotect(cp, ps, 7) == 0
                                try:
                                    assert memory.read(site, 4) == expected_word
                                    word = branch_word(site, page + candidate['offset'])
                                    ctypes.c_uint32.from_address(site).value = word
                                    changed.append((site, expected_word))
                                    flush(site, site + 4)
                                    assert memory.read(site, 4) == struct.pack('<I', word)
                                finally:
                                    assert libc.mprotect(cp, ps, 5) == 0
                        except Exception:
                            for site, expected_word in reversed(changed):
                                cp = site - (site % ps)
                                assert libc.mprotect(cp, ps, 7) == 0
                                ctypes.memmove(site, expected_word, 4)
                                flush(site, site + 4)
                                assert libc.mprotect(cp, ps, 5) == 0
                            raise
                        _resident.append((page, flush))
                        result['status'] = 'binding_installed'
                        previous = None
                        while True:
                            calls = (
                                ctypes.c_uint64.from_address(data).value,
                                ctypes.c_uint64.from_address(data + 8).value,
                                ctypes.c_uint64.from_address(data + 16).value,
                                ctypes.c_uint64.from_address(data + 24).value,
                            )
                            if calls != previous:
                                result['portrait_alias_lookups'], result['portrait_path_lookups'], result['face_key_lookups'], result['face_total_calls'] = calls
                                total = calls[3]
                                entries = []
                                for sequence in range(max(0, total - 64), total):
                                    addr_e = data + 80 + (sequence % 64) * 32
                                    identity, flags, caller, output = struct.unpack('<QQQQ', ctypes.string_at(addr_e, 32))
                                    entries.append({
                                        'sequence': sequence,
                                        'identity': identity,
                                        'flags': flags,
                                        'caller_offset': hex(caller - base),
                                        'output_nonnull': bool(output),
                                    })
                                result['face_calls'] = entries
                                report(result)
                                previous = calls
                            time.sleep(0.5)
                    except Exception as exc:
                        result.update(status='not_applied', error=repr(exc))
                        report(result)
                return worker.__code__

            _old_slpb_code = orig_slpb.__code__
            _orig_worker_code = next(
                (c for c in _old_slpb_code.co_consts if isinstance(c, types.CodeType) and c.co_name == 'worker'),
                None,
            )
            _new_worker_code = _make_multipage_worker_code()
            if _orig_worker_code is not None and _new_worker_code.co_freevars == _orig_worker_code.co_freevars:
                orig_slpb.__code__ = _old_slpb_code.replace(
                    co_consts=tuple(
                        _new_worker_code if (isinstance(c, types.CodeType) and c.co_name == 'worker') else c
                        for c in _old_slpb_code.co_consts
                    )
                )
            else:
                print(f'[MOD73] legends_v10 multipage worker freevars mismatch: {getattr(_new_worker_code, "co_freevars", None)} vs {getattr(_orig_worker_code, "co_freevars", None)}')

    elif name == 'managed_card_pool':
        orig_draw = namespace.get('draw_and_grant')
        if orig_draw:
            def hooked_draw_and_grant(conn, agent_id, count, *, rng=None, request=None):
                pool = namespace['preview'](conn, agent_id)
                candidates = list(pool.get('members', []))
                if not candidates and not pool.get('replacement'):
                    conn.execute("DELETE FROM managed_consumed WHERE agent_id=?", (agent_id,))
                    conn.commit()
                    pool = namespace['preview'](conn, agent_id)
                    candidates = list(pool.get('members', []))
                if not candidates:
                    pool = namespace['preview'](conn, agent_id, include_consumed=True)
                    candidates = list(pool.get('members', []))
                
                orig_req_count = count
                if not pool.get('replacement') and count > len(candidates):
                    count = len(candidates)
                
                prices = namespace.get('LEAGUE_COIN_PRICES')
                if isinstance(prices, dict):
                    if count not in prices:
                        if orig_req_count >= 30:
                            prices[count] = 7300
                        elif count == 10:
                            prices[count] = 900
                        elif count == 1:
                            prices[count] = 100
                        else:
                            prices[count] = min(7300, count * 100)
                
                return orig_draw(conn, agent_id, count, rng=rng, request=request)
            namespace['draw_and_grant'] = hooked_draw_and_grant

    elif name == 'ai_division':
        if isinstance(namespace.get('DEFAULT_PHASE'), dict):
            namespace['DEFAULT_PHASE']['phase_end_time'] = 1893455999

        def hooked_is_league(req):
            if not isinstance(req, dict):
                return False
            if str(req.get('is_aileague') or '').upper() == 'YES':
                return True
            cat = str(req.get('match_category') or '').upper()
            return any(x in cat for x in ('LEAGUE_COM', 'AI_DIVISION', 'VSCOM_LEAGUE', 'AILEAGUE'))
        namespace['is_league'] = hooked_is_league

        store_mod = namespace.get('store')
        def _safe_set_meta(conn, k, v):
            if not store_mod:
                return
            was_tx = conn.in_transaction
            store_mod.set_meta(conn, k, v)
            if not was_tx:
                conn.commit()

        orig_info = namespace.get('info')
        if orig_info:
            def hooked_info(conn, resp, *args, **kwargs):
                try:
                    _safe_set_meta(conn, 'efootxi_match_selected_mode', 'ai_division')
                except Exception:
                    pass
                out = orig_info(conn, resp, *args, **kwargs)
                if isinstance(out, dict) and isinstance(out.get('league_info'), dict):
                    out['league_info']['phase_end_time'] = 1893455999
                return out
            namespace['info'] = hooked_info

        orig_prepare = namespace.get('prepare')
        if orig_prepare:
            def hooked_prepare(conn, resp, req, *args, **kwargs):
                try:
                    _safe_set_meta(conn, 'efootxi_match_selected_mode', 'ai_division')
                    if isinstance(resp, dict):
                        _mod73_normalize_opponent_squad_lv40(conn, resp)
                    if store_mod:
                        raw_act = store_mod.get_meta(conn, 'ai_division_active_match', 'null')
                        act = json.loads(raw_act) if raw_act else None
                        if isinstance(act, dict):
                            opp = act.get('opponent')
                            if act.get('started') or not isinstance(opp, dict) or not opp.get('player_list'):
                                _safe_set_meta(conn, 'ai_division_active_match', 'null')
                            else:
                                opp_pl = opp.get('player_list') or []
                                if any(
                                    isinstance(op, dict) and (
                                        int((op.get('level_info') or {}).get('level') or 0) != 40
                                        or int((op.get('level_info') or {}).get('level_limit') or 0) != 40
                                    )
                                    for op in opp_pl
                                ):
                                    _mod73_normalize_opponent_squad_lv40(conn, opp)
                                    _safe_set_meta(conn, 'ai_division_active_match', json.dumps(act, ensure_ascii=False))
                except Exception:
                    pass
                out = orig_prepare(conn, resp, req, *args, **kwargs)
                if isinstance(out, dict):
                    _mod73_normalize_opponent_squad_lv40(conn, out)
                return out
            namespace['prepare'] = hooked_prepare

        orig_start = namespace.get('start')
        if orig_start:
            def hooked_start(conn, req, *args, **kwargs):
                try:
                    if store_mod and isinstance(req, dict):
                        raw_act = store_mod.get_meta(conn, 'ai_division_active_match', 'null')
                        act = json.loads(raw_act) if raw_act else None
                        if isinstance(act, dict) and act.get('game_id'):
                            gid = req.get('game_id')
                            if gid is None or str(gid) == str(act['game_id']):
                                req = dict(req, game_id=int(act['game_id']))
                except Exception:
                    pass
                return orig_start(conn, req, *args, **kwargs)
            namespace['start'] = hooked_start

        for res_fn_name in ('result', 'finish'):
            orig_res = namespace.get(res_fn_name)
            if orig_res:
                def _make_hooked_res(fn):
                    def hooked_res(conn, resp, req, *args, **kwargs):
                        try:
                            if store_mod and isinstance(req, dict):
                                raw_act = store_mod.get_meta(conn, 'ai_division_active_match', 'null')
                                act = json.loads(raw_act) if raw_act else None
                                if isinstance(act, dict) and act.get('game_id'):
                                    if not act.get('started'):
                                        act['started'] = True
                                        _safe_set_meta(conn, 'ai_division_active_match', json.dumps(act))
                                    mr = req.get('match_result')
                                    gid = (mr if isinstance(mr, dict) else {}).get('game_id', req.get('game_id'))
                                    if gid is None or str(gid) == str(act['game_id']):
                                        req = dict(req, game_id=int(act['game_id']))
                                        if isinstance(mr, dict):
                                            req['match_result'] = dict(mr, game_id=int(act['game_id']))
                        except Exception:
                            pass
                        out = fn(conn, resp, req, *args, **kwargs)
                        try:
                            li = (((out.get('game_end_result') or {}).get('extra_match_result') or {}).get('league_match_result') or {}).get('league_info')
                            if isinstance(li, dict):
                                li['phase_end_time'] = 1893455999
                        except Exception:
                            pass
                        return out
                    return hooked_res
                namespace[res_fn_name] = _make_hooked_res(orig_res)

        orig_skip = namespace.get('skip')
        if orig_skip:
            def hooked_skip(conn, resp, req, *args, **kwargs):
                try:
                    if store_mod:
                        raw_act = store_mod.get_meta(conn, 'ai_division_active_match', 'null')
                        act = json.loads(raw_act) if raw_act else None
                        if isinstance(act, dict) and not act.get('started'):
                            _safe_set_meta(conn, 'ai_division_active_match', 'null')
                except Exception:
                    pass
                return orig_skip(conn, resp, req, *args, **kwargs)
            namespace['skip'] = hooked_skip

    elif name == 'my_league':
        def hooked_is_season(req):
            if not isinstance(req, dict):
                return False
            cat = str(req.get('match_category') or '').upper()
            return any(x in cat for x in ('SEASON', 'MYLEAGUE', 'MY_LEAGUE'))
        namespace['is_season'] = hooked_is_season

        store_mod = namespace.get('store')
        orig_ml_state = namespace.get('state')
        if orig_ml_state:
            def hooked_ml_state(conn):
                s = orig_ml_state(conn)
                if isinstance(s, dict) and isinstance(s.get('active'), dict):
                    opp = s['active'].get('opponent')
                    if not isinstance(opp, dict) or not opp.get('player_list'):
                        s['active'] = None
                return s
            namespace['state'] = hooked_ml_state

        for ml_fn_name in ('select', 'info', 'get_schedule'):
            orig_ml_fn = namespace.get(ml_fn_name)
            if orig_ml_fn:
                def _make_ml_hook(fn):
                    def _wrapped(conn, *args, **kwargs):
                        try:
                            if store_mod:
                                was_tx = conn.in_transaction
                                store_mod.set_meta(conn, 'efootxi_match_selected_mode', 'my_league')
                                if not was_tx:
                                    conn.commit()
                        except Exception:
                            pass
                        return fn(conn, *args, **kwargs)
                    return _wrapped
                namespace[ml_fn_name] = _make_ml_hook(orig_ml_fn)

    elif name == 'gate_logic':
        namespace['SOCIAL_LINK'] = 't.me/Hayoyoyoj'
        for attr in ('VSCOM_PROFILE_COUNT',):
            if attr in namespace:
                namespace[attr] = 99
        logic_cls = namespace.get('GateLogic')
        if logic_cls:
            if hasattr(logic_cls, 'VSCOM_PROFILE_COUNT'):
                logic_cls.VSCOM_PROFILE_COUNT = 99

            end_keys = frozenset((
                'phase_end_time', 'league_phase_end_time', 'event_end_time',
                'end_time', 'buy_end_time', 'expiration_date', 'season_end_time',
                'm_normal_round_end_time', 'm_final_round_end_time',
            ))
            skip_keys = frozenset((
                'gameplayer_list', 'player_list', 'player_list_home',
                'player_list_away', 'parameters', 'original_parameters', 'squad_list',
            ))
            def _extend_end_times(obj, target=1893455999):
                stack = [obj]
                while stack:
                    cur = stack.pop()
                    if isinstance(cur, dict):
                        for k, v in cur.items():
                            if k in skip_keys:
                                continue
                            if k in end_keys and type(v) is int and 1700000000 <= v < target:
                                cur[k] = target
                            elif isinstance(v, (dict, list)):
                                stack.append(v)
                    elif isinstance(cur, list):
                        for item in cur:
                            if isinstance(item, (dict, list)):
                                stack.append(item)

            orig_fixup = getattr(logic_cls, 'fixup', None)
            if orig_fixup:
                def hooked_fixup(self, resp):
                    res = orig_fixup(self, resp)
                    _extend_end_times(res)
                    return res
                logic_cls.fixup = hooked_fixup

            orig_cp_list = getattr(logic_cls, '_careerplan_list', None)
            if orig_cp_list:
                def hooked_cp_list(self, players):
                    res = orig_cp_list(self, players)
                    if res:
                        return res
                    pes_t = namespace.get('pes_tables') or sys.modules.get('pes_tables')
                    st_m = namespace.get('store') or sys.modules.get('club_store')
                    norm_fn = namespace.get('norm_group')
                    cnt_fn = namespace.get('careerplan_count_from_spent')
                    info = getattr(pes_t, 'COMMON_CAREERPLAN_INFO', None) if pes_t else None
                    if not isinstance(info, dict):
                        return []
                    out = json.loads(json.dumps(info, ensure_ascii=False))
                    if players and st_m and norm_fn and cnt_fn:
                        pid = players[0].get('gameplayer_id') or {}
                        counts = {norm_fn(k): cnt_fn(v) for k, v in st_m.careerplan_counts(self.conn, int(pid.get('id', 0)), int(pid.get('serial', 0))).items()}
                        p_map = getattr(pes_t, 'CAREERPLAN_PARAM_LIST', {})
                        for grp in out.get('data_list') or []:
                            if isinstance(grp, dict):
                                key = norm_fn(grp.get('parameter_type'))
                                grp.setdefault('parameter_list', list(p_map.get(key, [])))
                                grp['count'] = counts.get(key, 0)
                                grp['point'] = grp['count'] // 4 + 1
                    return [out]
                logic_cls._careerplan_list = hooked_cp_list
            
            orig_handle = logic_cls._handle if hasattr(logic_cls, '_handle') else getattr(logic_cls, 'handle', None)
            if orig_handle:
                def hooked_handle(self, mid, req):
                    if not getattr(self, '_kipas_sync_started', False):
                        self._kipas_sync_started = True
                        try:
                            if isinstance(getattr(self, 'responses', None), dict):
                                _extend_end_times(self.responses)
                            if isinstance(getattr(self, '_ai_phase', None), dict):
                                self._ai_phase['phase_end_time'] = 1893455999
                        except Exception:
                            pass
                    
                    store_mod = namespace.get('store') or sys.modules.get('club_store')
                    ai_mod = namespace.get('ai_division') or sys.modules.get('ai_division')
                    ml_mod = namespace.get('my_league') or sys.modules.get('my_league')

                    if mid == "CMD_GET_MYCLUB_PROCURABLE_GAMEPLAYERLIST":
                        aid = int(req.get('agent_id') or 0)
                        mcp = sys.modules.get('managed_card_pool')
                        if aid and mcp and hasattr(mcp, 'is_managed') and mcp.is_managed(self.conn, aid):
                            cards = mcp.preview(self.conn, aid)
                            if not cards.get('members'):
                                self.conn.execute("DELETE FROM managed_consumed WHERE agent_id=?", (aid,))
                                self.conn.commit()
                    elif mid == "CMD_GET_LEAGUE_COM_INFO":
                        try:
                            if store_mod:
                                store_mod.set_meta(self.conn, 'efootxi_match_selected_mode', 'ai_division')
                                self.conn.commit()
                        except Exception:
                            pass
                    elif mid in ("CMD_SET_SEASON_ENTER", "CMD_GET_SEASON_INFO", "CMD_GET_SEASON_SCHEDULE"):
                        try:
                            if store_mod:
                                store_mod.set_meta(self.conn, 'efootxi_match_selected_mode', 'my_league')
                                self.conn.commit()
                        except Exception:
                            pass
                    elif mid in ("CMD_GET_VSCOM_OPPONENT", "CMD_GET_MYCLUB_VSCOM_OPPONENT"):
                        try:
                            is_ai = ai_mod and ai_mod.is_league(req)
                            is_ml = ml_mod and ml_mod.is_season(req)
                            if not is_ai and not is_ml and not req.get('match_category'):
                                sel_mode = store_mod.get_meta(self.conn, 'efootxi_match_selected_mode', 'ai_division') if store_mod else 'ai_division'
                                if sel_mode != 'my_league':
                                    is_ai = True
                            if is_ai:
                                req = dict(req, match_category=req.get('match_category') or 'LEAGUE_COM', is_aileague='YES')
                        except Exception:
                            pass
                    elif mid == "CMD_START_GAME":
                        try:
                            raw_act = store_mod.get_meta(self.conn, 'ai_division_active_match', 'null') if store_mod else 'null'
                            act = json.loads(raw_act) if raw_act else None
                            req_gid = req.get('game_id')
                            is_ai = ai_mod and ai_mod.is_league(req)
                            if isinstance(act, dict) and act.get('game_id'):
                                if req_gid is not None and str(req_gid) == str(act['game_id']):
                                    is_ai = True
                                elif req_gid is None and (store_mod.get_meta(self.conn, 'efootxi_match_selected_mode', '') == 'ai_division'):
                                    is_ai = True
                            if is_ai:
                                patched_gid = int(act['game_id']) if (isinstance(act, dict) and act.get('game_id') and (req_gid is None or str(req_gid) == str(act['game_id']))) else req_gid
                                req = dict(req, is_aileague='YES', match_category=req.get('match_category') or 'LEAGUE_COM')
                                if patched_gid is not None:
                                    req['game_id'] = patched_gid
                        except Exception:
                            pass

                    resp = orig_handle(self, mid, req)

                    if mid == "CMD_LOGIN" and isinstance(resp, dict):
                        try:
                            live_sz, live_sha = _mod73_cpk_meta()
                            ldi = resp.get('livedata_info')
                            if isinstance(ldi, dict):
                                vf = ldi.get('version_file')
                                was_str = isinstance(vf, str)
                                vf_obj = json.loads(vf) if was_str else (vf if isinstance(vf, dict) else None)
                                if isinstance(vf_obj, dict):
                                    if int(vf_obj.get('version') or 0) < 2026121603:
                                        vf_obj['version'] = 2026121603
                                    vf_obj['dt870FileSize'] = live_sz
                                    vf_obj['dt870Hash'] = live_sha
                                    dt880 = vf_obj.get('dt880')
                                    if isinstance(dt880, list):
                                        _managed_dt880_names = frozenset(('pc9271', 'pc9272', 'pc9273', 'pc9274', 'pc9971'))
                                        dt880_clean = [
                                            e for e in dt880
                                            if not (isinstance(e, dict) and e.get('name') in _managed_dt880_names)
                                        ]
                                        # Append official r151148 pc9271..pc9274 BEFORE pc9971
                                        for _pc_nm in ('pc9271', 'pc9272', 'pc9273', 'pc9274'):
                                            _pm = _R151148_PC927X_META[_pc_nm]
                                            dt880_clean.append({
                                                'name': _pc_nm,
                                                'hash': _pm['pak'][1],
                                                'hashFileSize': _pm['pak'][0],
                                                'ucas': _pm['ucas'][1],
                                                'ucasFileSize': _pm['ucas'][0],
                                                'utoc': _pm['utoc'][1],
                                                'utocFileSize': _pm['utoc'][0],
                                            })
                                        # Append pc9971 strictly LAST (PakOrder = 300+last beats pc7000 & Konami pc9271..pc9274)
                                        dt880_clean.append({
                                            'name': 'pc9971',
                                            'hash': _PC9971_META['pak'][1],
                                            'hashFileSize': _PC9971_META['pak'][0],
                                            'ucas': _PC9971_META['ucas'][1],
                                            'ucasFileSize': _PC9971_META['ucas'][0],
                                            'utoc': _PC9971_META['utoc'][1],
                                            'utocFileSize': _PC9971_META['utoc'][0],
                                        })
                                        vf_obj['dt880'] = dt880_clean
                                    ldi['version_file'] = json.dumps(vf_obj, separators=(',', ':')) if was_str else vf_obj
                                ld_list = ldi.get('livedata_list')
                                if isinstance(ld_list, list):
                                    _managed_ld_prefixes = (
                                        'pc9271_mobile_and.',
                                        'pc9272_mobile_and.',
                                        'pc9273_mobile_and.',
                                        'pc9274_mobile_and.',
                                        'pc9971_mobile_and.',
                                    )
                                    def _is_managed_ld_item(it):
                                        if not isinstance(it, dict):
                                            return False
                                        nm = str(it.get('name') or '')
                                        return nm.startswith(_managed_ld_prefixes)
                                    ld_clean = [it for it in ld_list if not _is_managed_ld_item(it)]
                                    r151148_items = [
                                        {
                                            'name': f'{_pc_nm}_mobile_and.{_ext}',
                                            'size': _R151148_PC927X_META[_pc_nm][_ext][0],
                                            'url': f'{_R151148_URL_PREFIX}/{_pc_nm}_mobile_and.{_ext}',
                                        }
                                        for _pc_nm in ('pc9271', 'pc9272', 'pc9273', 'pc9274')
                                        for _ext in ('pak', 'ucas', 'utoc')
                                    ]
                                    pc9971_items = [
                                        {
                                            'name': f'pc9971_mobile_and.{_ext}',
                                            'size': _PC9971_META[_ext][0],
                                            'url': f'https://d1ln4m3c7n87ju.cloudfront.net/livedata/202612/hayo26/pc9971_mobile_and.{_ext}',
                                        }
                                        for _ext in ('pak', 'ucas', 'utoc')
                                    ]
                                    dt_idx = next(
                                        (idx for idx, it in enumerate(ld_clean) if isinstance(it, dict) and str(it.get('name') or '').endswith('dt870_mobile_and.cpk')),
                                        len(ld_clean),
                                    )
                                    ld_clean[dt_idx:dt_idx] = r151148_items + pc9971_items
                                    for item in ld_clean:
                                        if isinstance(item, dict) and str(item.get('name') or '').endswith('dt870_mobile_and.cpk'):
                                            item['size'] = live_sz
                                    ldi['livedata_list'] = ld_clean
                        except Exception:
                            pass
                    elif mid == "CMD_GET_SERVER_ENV" and isinstance(resp, dict):
                        try:
                            ulist = resp.get('ulist')
                            if isinstance(ulist, list):
                                for u_ent in ulist:
                                    if isinstance(u_ent, dict) and u_ent.get('type') in ('IMAGE_DATA', 'ONLINE_AD'):
                                        u_ent['url'] = 'http://127.0.0.1:8085/prd'
                        except Exception:
                            pass
                    elif mid in ("CMD_GET_MAINMENU_INFO", "CMD_GET_MYCLUB_MAINMENU_INFO") and isinstance(resp, dict):
                        try:
                            blist = resp.get('banner_list')
                            if isinstance(blist, list):
                                for idx, b_ent in enumerate(blist):
                                    if not isinstance(b_ent, dict):
                                        continue
                                    bfn = str(b_ent.get('banner_file_name') or '').strip()
                                    norm_bfn = ('/' + bfn.lstrip('/')) if bfn else ''
                                    mapped = _HAYO_MAINMENU_BANNERS_BY_FILE.get(bfn) or _HAYO_MAINMENU_BANNERS_BY_FILE.get(norm_bfn)
                                    if mapped is None:
                                        mapped = _HAYO_MAINMENU_BANNERS_LIST[idx % len(_HAYO_MAINMENU_BANNERS_LIST)]
                                    t_txt, d_txt = mapped
                                    b_ent['title_text'] = _MOD73_CJK_STRIP_RE.sub('', str(t_txt)).strip()
                                    b_ent['description_text'] = _MOD73_CJK_STRIP_RE.sub('', str(d_txt)).strip()
                                    b_ent['note_text'] = _MOD73_CJK_STRIP_RE.sub('', 't.me/Hayoyoyoj').strip()
                                    b_ent['text_color_a'] = {'color_r': 56, 'color_g': 189, 'color_b': 248}
                                    b_ent['text_color_b'] = {'color_r': 238, 'color_g': 245, 'color_b': 255}
                                    b_ent['url'] = ''
                                    b_ent['is_popup'] = 'NO'
                        except Exception:
                            pass
                    elif mid == "CMD_GET_MAINMENU_MATCH_CREATIVE_INFO" and isinstance(resp, dict):
                        try:
                            if ai_mod:
                                div = int(ai_mod.state(self.conn).get('division', 2))
                                ldi = resp.get('league_division_info')
                                if isinstance(ldi, dict):
                                    ldi['ai_division'] = div
                                    ldi['ai_Controls_division'] = div
                            li = resp.get('league_info')
                            if isinstance(li, dict):
                                li['league_phase_end_time'] = 1893455999
                        except Exception:
                            pass
                    elif mid in ("CMD_GET_VSCOM_OPPONENT", "CMD_GET_MYCLUB_VSCOM_OPPONENT") and isinstance(resp, dict):
                        try:
                            if ai_mod and ai_mod.is_league(req):
                                _mod73_normalize_opponent_squad_lv40(self.conn, resp)
                        except Exception:
                            pass
                    _extend_end_times(resp)
                    return resp
                if hasattr(logic_cls, '_handle'):
                    logic_cls._handle = hooked_handle
                else:
                    logic_cls.handle = hooked_handle

    elif name == 'save_transfer':
        for k_lim, v_lim in list(namespace.items()):
            if k_lim.startswith('MAX_') and type(v_lim) is int and 1048576 <= v_lim < 536870912:
                namespace[k_lim] = 536870912

    elif name == 'save_manager':
        for k_lim, v_lim in list(namespace.items()):
            if k_lim.startswith('MAX_') and type(v_lim) is int and 1048576 <= v_lim < 536870912:
                namespace[k_lim] = 536870912

        def _sanitize_save_conn(conn):
            dirty = False
            try:
                if conn.in_transaction:
                    conn.commit()
            except Exception:
                pass
            uid = 862015524
            try:
                urow = conn.execute("SELECT value FROM meta WHERE key='user_id'").fetchone()
                if urow and urow[0] is not None and str(urow[0]).strip().lstrip('-').isdigit() and int(str(urow[0]).strip()) > 0:
                    uid = int(str(urow[0]).strip())
                else:
                    conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('user_id', ?)", (str(uid),))
                    dirty = True
            except Exception:
                pass
            try:
                bad_rows = []
                for gid, ser, raw in conn.execute("SELECT id, serial, json FROM gameplayers"):
                    try:
                        p = json.loads(raw)
                    except Exception:
                        continue
                    if not isinstance(p, dict):
                        continue
                    changed_row = False
                    expected_gid = {'id': int(gid), 'serial': int(ser)}
                    if p.get('gameplayer_id') != expected_gid:
                        p['gameplayer_id'] = expected_gid
                        changed_row = True
                    if not isinstance(p.get('parameters'), list):
                        base_p = p.get('_careerplan_base_parameters')
                        p['parameters'] = list(base_p) if isinstance(base_p, list) else [0] * 147
                        changed_row = True
                    if changed_row:
                        bad_rows.append((json.dumps(p, ensure_ascii=False, separators=(',', ':')), int(gid), int(ser)))
                for fixed_json, fgid, fser in bad_rows:
                    conn.execute("UPDATE gameplayers SET json=? WHERE id=? AND serial=?", (fixed_json, fgid, fser))
                    dirty = True
                if dirty:
                    conn.commit()
            except Exception as se:
                print(f'[MOD73] Save sanitize notice: {se}')
            return uid

        orig_validate = namespace.get('validate')
        if orig_validate:
            def hooked_validate(path):
                try:
                    return orig_validate(path)
                except ValueError as ve:
                    raise ValueError(_mod73_translate_save_msg(ve)) from None
            namespace['validate'] = hooked_validate

        orig_export_bundle = namespace.get('export_bundle')
        if orig_export_bundle:
            def hooked_export_bundle(conn, destination, alias):
                uid = _sanitize_save_conn(conn)
                off_id = getattr(alias, 'offline_id', None)
                if type(off_id) is not int or off_id <= 0 or off_id == uid:
                    off_id = (uid + 73000001) if uid != 73000001 else 73000002
                safe_alias = types.SimpleNamespace(offline_id=int(off_id), source_id=int(uid))
                dest_p = Path(destination)
                dest_p.parent.mkdir(parents=True, exist_ok=True)
                try:
                    return orig_export_bundle(conn, dest_p, safe_alias)
                except ValueError as ve:
                    raise ValueError(_mod73_translate_save_msg(ve)) from None
            namespace['export_bundle'] = hooked_export_bundle

        orig_prepare_import = namespace.get('prepare_import')
        if orig_prepare_import:
            def hooked_prepare_import(bundle, directory):
                try:
                    return orig_prepare_import(bundle, directory)
                except ValueError as ve:
                    raise ValueError(_mod73_translate_save_msg(ve)) from None
            namespace['prepare_import'] = hooked_prepare_import

        for sm_fn_name in ('max_level', 'duplicate_preview', 'delete_duplicates'):
            orig_sm_fn = namespace.get(sm_fn_name)
            if orig_sm_fn:
                def _wrap_sm_fn(fn):
                    def _wrapped(*a, **kw):
                        try:
                            return fn(*a, **kw)
                        except ValueError as ve:
                            raise ValueError(_mod73_translate_save_msg(ve)) from None
                    return _wrapped
                namespace[sm_fn_name] = _wrap_sm_fn(orig_sm_fn)

    elif name == 'diy_gateway':
        orig_diy_dispatch = namespace.get('dispatch')
        if orig_diy_dispatch:
            def hooked_diy_dispatch(*args, **kwargs):
                try:
                    res = orig_diy_dispatch(*args, **kwargs)
                except (ValueError, RuntimeError) as exc:
                    raise type(exc)(_mod73_translate_save_msg(exc)) from None
                if isinstance(res, dict):
                    _mod73_translate_diag_obj(res)
                return res
            namespace['dispatch'] = hooked_diy_dispatch

    elif name == 'diy_player_generation':
        for fn_nm in ('png', 'validate', 'owned_payload'):
            orig_fn = namespace.get(fn_nm)
            if callable(orig_fn):
                def _make_diy_wrap(fn):
                    def _wrapped(*a, **kw):
                        try:
                            return fn(*a, **kw)
                        except (ValueError, RuntimeError) as exc:
                            raise type(exc)(_mod73_translate_save_msg(exc)) from None
                    return _wrapped
                namespace[fn_nm] = _make_diy_wrap(orig_fn)
        gen_cls = namespace.get('Generator')
        if gen_cls is not None:
            for m_nm in ('__init__', 'inputs', 'preview', 'prepare', 'verify'):
                orig_m = getattr(gen_cls, m_nm, None)
                if callable(orig_m):
                    def _make_gen_m(fn):
                        def _wrapped(self, *a, **kw):
                            try:
                                res = fn(self, *a, **kw)
                            except (ValueError, RuntimeError) as exc:
                                raise type(exc)(_mod73_translate_save_msg(exc)) from None
                            if isinstance(res, dict):
                                _mod73_translate_diag_obj(res)
                            return res
                        return _wrapped
                    setattr(gen_cls, m_nm, _make_gen_m(orig_m))

    elif name == 'diy_routes':
        orig_compose = namespace.get('compose')
        if callable(orig_compose):
            _MOD73_DIY_CODE_CAPACITY = 65536
            def hooked_compose(payload, routes, capacity=65536):
                cap = int(capacity) if capacity is not None else _MOD73_DIY_CODE_CAPACITY
                if cap < _MOD73_DIY_CODE_CAPACITY:
                    cap = _MOD73_DIY_CODE_CAPACITY
                return orig_compose(payload, routes, cap)
            namespace['compose'] = hooked_compose

    elif name == 'diy_runtime':
        orig_rt_compose = namespace.get('compose')
        if callable(orig_rt_compose):
            _MOD73_DIY_RT_CAPACITY = 65536
            def hooked_rt_compose(payload, routes, capacity=65536):
                cap = int(capacity) if capacity is not None else _MOD73_DIY_RT_CAPACITY
                if cap < _MOD73_DIY_RT_CAPACITY:
                    cap = _MOD73_DIY_RT_CAPACITY
                return orig_rt_compose(payload, routes, cap)
            namespace['compose'] = hooked_rt_compose

    elif name == 'diy_startup':
        ph_cls = namespace.get('PrelaunchHost')
        if ph_cls is not None and callable(getattr(ph_cls, '_plan', None)):
            orig_plan = ph_cls._plan
            def hooked_plan(self, ident):
                try:
                    return orig_plan(self, ident)
                except ValueError as ve:
                    if str(ve) != 'Prepared payload differs from current native installer':
                        raise
                    require_fn = namespace['require']
                    prepare_binding_fn = namespace['prepare_binding']
                    active_mapping_fn = namespace['active_mapping']
                    ns = self.ns
                    require_fn(not self.running(), 'Return to a fresh launcher process before DIY publication')
                    require_fn(not ns.get('_hook_started', True), 'Legacy native worker already started; restart required')
                    require_fn(not getattr(ns.get('_start_legend_portrait_binding'), '_diy_wrapper', False), 'DIY startup already configured in this process')
                    original = ns['_resources']
                    require_fn(original.__globals__ is ns, 'Legacy resource namespace differs from activation namespace')
                    receipt = self.integration.lookup(ident)
                    manifest = self.integration.verify(receipt)
                    self.integration.unchanged()
                    folder = self.integration.g.root / receipt['folder']
                    routes = json.loads((folder / 'routes.json').read_text('utf8'))
                    require_fn(sorted(r['cardId'] for r in routes) == sorted(manifest['aggregateCardIds']), 'Published route identities differ from aggregate native table')
                    saved_payload = json.loads((folder / 'payload.json').read_text('utf8'))
                    import diy_routes as _dr_st
                    expected_legacy = _dr_st.compose(self.integration.payload, routes, 65536)
                    require_fn(saved_payload == expected_legacy, 'Prepared payload differs from current native installer')
                    _, _live_payload, _ = prepare_binding_fn(ns['_start_legend_portrait_binding'], routes)
                    mapping = active_mapping_fn(self.files, manifest, ns['_SOURCE_CHECKS'], ns['_ACTIVE_CHECKS'])
                    for paths in mapping.values():
                        for path in paths:
                            self.publication._path(path)
                    baselines = {
                        self.integration.g.cpk.resolve(),
                        self.integration.toc.resolve(),
                        self.integration.toc.with_suffix('.ucas').resolve(),
                        self.integration.toc.with_suffix('.pak').resolve(),
                    }
                    require_fn(all(self.publication._path(p).resolve() not in baselines for paths in mapping.values() for p in paths), 'Publication would replace generation baseline')
                    print('[MOD73] DIY startup: adapted verified legacy payload.json to live multi-page legends_v10 binding')
                    return receipt, manifest, folder, routes, mapping, original
            ph_cls._plan = hooked_plan

        orig_diy_init = namespace.get('initialize')
        if callable(orig_diy_init):
            def safe_diy_initialize(root):
                try:
                    return orig_diy_init(root)
                except Exception as exc:
                    print(f'[MOD73] DIY startup notice (non-fatal fallback): {type(exc).__name__}: {exc}')
                    return {'status': 'DISABLED', 'gameReady': False, 'error': f'{type(exc).__name__}: {exc}'}
            namespace['initialize'] = safe_diy_initialize

    elif name == 'diy_game_integration':
        int_cls = namespace.get('Integration')
        if int_cls is not None:
            for m_nm in ('candidate', 'unchanged', 'lookup', 'verify', 'grant', '_existing'):
                orig_m = getattr(int_cls, m_nm, None)
                if callable(orig_m):
                    def _make_int_m(fn):
                        def _wrapped(self, *a, **kw):
                            try:
                                res = fn(self, *a, **kw)
                            except (ValueError, RuntimeError) as exc:
                                raise type(exc)(_mod73_translate_save_msg(exc)) from None
                            if isinstance(res, dict):
                                _mod73_translate_diag_obj(res)
                            return res
                        return _wrapped
                    setattr(int_cls, m_nm, _make_int_m(orig_m))

    elif name == 'editor_portraits':
        orig_portrait = namespace.get('portrait')
        if callable(orig_portrait):
            _PNG_MAGIC = bytes((137, 80, 78, 71, 13, 10, 26, 10))
            _ID_RE = re.compile(r'[0-9]{1,18}')

            def _get_rust_portrait_extractor():
                try:
                    from java import jclass  # type: ignore
                    cls = jclass('org.efootballrevival.runtimeprobe.HayoNative')
                    if cls is None or not bool(cls.isAvailable()):
                        return None
                    fn = getattr(cls, 'tryExtractPortraitPng', None) or getattr(cls, 'extractPortraitPng', None)
                    return fn
                except Exception:
                    return None

            def _to_png_bytes(raw_val):
                if raw_val is None:
                    return None
                if isinstance(raw_val, (bytes, bytearray, memoryview)):
                    b = bytes(raw_val)
                else:
                    try:
                        b = bytes(raw_val)
                    except Exception:
                        try:
                            b = bytes(int(x) & 0xFF for x in raw_val)
                        except Exception:
                            return None
                return b if len(b) > 8 and b[:8] == _PNG_MAGIC else None

            def hooked_portrait(root, identity):
                if not isinstance(identity, str) or not _ID_RE.fullmatch(identity):
                    raise ValueError('Invalid player image identity')
                rust_fn = _get_rust_portrait_extractor()
                if rust_fn is None:
                    return orig_portrait(root, identity)
                lock = namespace.get('_LOCK')
                sources_fn = namespace.get('sources')
                revision_fn = namespace.get('revision')
                miss_cache = namespace.get('_MISS')
                alias_cache = namespace.get('_ALIASES')
                if lock is None or not callable(sources_fn) or not callable(revision_fn):
                    return orig_portrait(root, identity)
                with lock:
                    items = sources_fn(root)
                    version = revision_fn(items)
                    miss_key = (str(root), version, identity)
                    if isinstance(miss_cache, dict) and miss_key in miss_cache:
                        return {'found': False, 'revision': version}
                    cache_dir = Path(root) / 'cache' / 'editor-portraits' / version
                    target = cache_dir / f'{identity}.png'
                    if target.is_file():
                        try:
                            cached = target.read_bytes()
                            if cached.startswith(_PNG_MAGIC):
                                return {
                                    'found': True,
                                    'revision': version,
                                    'png': base64.b64encode(cached).decode('ascii'),
                                }
                        except OSError:
                            pass
                    ids = list(dict.fromkeys([identity, str(int(identity) & 0xFFFFFF)]))
                    try:
                        mapped = {}
                        for src_path, sig in reversed(items):
                            if src_path.suffix == '.cpk':
                                ak = (str(src_path), sig)
                                cached_al = alias_cache.get(ak) if isinstance(alias_cache, dict) else None
                                if cached_al is None:
                                    import diy_native as _dn_ep
                                    cached_al = _dn_ep.aliases(src_path)
                                    if isinstance(alias_cache, dict):
                                        alias_cache[ak] = cached_al
                                        while len(alias_cache) > 8:
                                            alias_cache.popitem(last=False)
                                if isinstance(cached_al, dict):
                                    mapped.update(cached_al)
                        routed = mapped.get(identity)
                        if routed:
                            ids = list(dict.fromkeys([identity, str(routed), *ids[1:]]))
                    except Exception:
                        pass
                    for cid_s in ids:
                        for src_path, _sig in items:
                            if src_path.suffix != '.utoc':
                                continue
                            ucas_path = src_path.with_suffix('.ucas')
                            if not ucas_path.is_file():
                                continue
                            try:
                                raw_png = rust_fn(str(src_path), str(ucas_path), cid_s)
                            except Exception:
                                continue
                            png_bytes = _to_png_bytes(raw_png)
                            if png_bytes is not None:
                                try:
                                    cache_dir.mkdir(parents=True, exist_ok=True)
                                    tmp_p = target.with_suffix('.tmp')
                                    tmp_p.write_bytes(png_bytes)
                                    os.replace(tmp_p, target)
                                    existing = sorted(cache_dir.parent.glob('*/*.png'), key=lambda p: p.stat().st_mtime_ns)
                                    for old_p in existing[:-256]:
                                        old_p.unlink(missing_ok=True)
                                except OSError:
                                    pass
                                return {
                                    'found': True,
                                    'revision': version,
                                    'png': base64.b64encode(png_bytes).decode('ascii'),
                                    'source': f'rust:{src_path.name}:{cid_s}',
                                }
                return orig_portrait(root, identity)
            namespace['portrait'] = hooked_portrait

    elif name == 'fps120_runtime':
        orig_worker = namespace.get('_worker')
        if callable(orig_worker):
            def _get_rust_fps_cls():
                try:
                    from java import jclass  # type: ignore
                    cls = jclass('org.efootballrevival.runtimeprobe.HayoNative')
                    if cls is None or not bool(cls.isAvailable()):
                        return None
                    if (getattr(cls, 'tryInstallFps120Hooks', None) or getattr(cls, 'installFps120Hooks', None)) is None:
                        return None
                    return cls
                except Exception:
                    return None

            def hooked_fps_worker(root):
                cls = _get_rust_fps_cls()
                if cls is None:
                    return orig_worker(root)
                report_fn = namespace.get('_report')
                backup_fn = namespace.get('backup_settings')
                parse_maps_fn = namespace.get('parse_maps')
                lib_base_fn = namespace.get('library_base')
                refresh_fn = namespace.get('_request_display_refresh')

                def _emit(payload):
                    if callable(report_fn):
                        try:
                            report_fn(root, payload)
                        except Exception:
                            pass

                state_rep = {'status': 'waiting_for_engine', 'engine': 'rust', 'actual_render_fps_measured': False}
                _emit(state_rep)

                # Wait up to 60s for libUE4.so to appear in /proc/self/maps before calling Rust installer
                deadline = time.monotonic() + 60.0
                lib_mapped = False
                while time.monotonic() < deadline:
                    try:
                        if callable(parse_maps_fn) and callable(lib_base_fn):
                            rows = parse_maps_fn(Path('/proc/self/maps').read_text(encoding='utf-8'))
                            if lib_base_fn(rows) is not None:
                                lib_mapped = True
                                break
                        else:
                            lib_mapped = True
                            break
                    except OSError:
                        break
                    time.sleep(0.25)

                if callable(backup_fn):
                    try:
                        state_rep['settings_backup'] = backup_fn(root)
                    except Exception as b_err:
                        state_rep['settings_backup'] = {'status': 'error', 'error': str(b_err)}

                install_fn = getattr(cls, 'tryInstallFps120Hooks', None) or getattr(cls, 'installFps120Hooks', None)
                get_status_fn = getattr(cls, 'getFps120Status', None) or getattr(cls, 'tryGetFps120Status', None)
                rust_res = None
                if lib_mapped and callable(install_fn):
                    for _attempt in range(6):
                        try:
                            raw = install_fn(120)
                            if raw:
                                obj = json.loads(str(raw))
                                if isinstance(obj, dict):
                                    rust_res = obj
                        except Exception as r_err:
                            rust_res = {'ok': False, 'installed': False, 'error': str(r_err)}
                        if isinstance(rust_res, dict) and rust_res.get('ok') is True and rust_res.get('installed') is True:
                            break
                        if isinstance(rust_res, dict) and rust_res.get('host_only') is True:
                            break
                        err_l = str((rust_res or {}).get('error') or '').lower()
                        if any(tok in err_l for tok in ('build', 'mismatch', 'changed', 'protected', 'refused', 'unsupported', 'unavailable')):
                            break
                        if time.monotonic() >= deadline:
                            break
                        time.sleep(0.5)

                if isinstance(rust_res, dict) and rust_res.get('ok') is True and rust_res.get('installed') is True:
                    # Rust owns all 5 FPS sites + shared 0x03BBF130 text dispatcher: NEVER run Python ctypes patching!
                    state_rep.update(rust_res)
                    state_rep['engine'] = 'rust'
                    state_rep['status'] = 'menu_hooks_installed'
                    state_rep['original_60_fps_preserved'] = True
                    state_rep['actual_render_fps_measured'] = False
                    _emit(state_rep)
                    last_hz = None
                    last_obs = None
                    while True:
                        try:
                            if callable(get_status_fn):
                                st_raw = get_status_fn()
                                if st_raw:
                                    st_obj = json.loads(str(st_raw))
                                    if isinstance(st_obj, dict):
                                        hz = st_obj.get('display_refresh_hz')
                                        obs = st_obj.get('observed_engine_enum')
                                        if hz is not None and hz != last_hz and callable(refresh_fn):
                                            try:
                                                state_rep['display'] = refresh_fn(int(hz))
                                                last_hz = hz
                                            except Exception as d_err:
                                                state_rep['display_error'] = f'{type(d_err).__name__}: {d_err}'
                                        if obs != last_obs or hz != last_hz:
                                            state_rep.update(st_obj)
                                            state_rep['engine'] = 'rust'
                                            state_rep['status'] = 'menu_hooks_installed'
                                            last_obs = obs
                                            _emit(state_rep)
                        except Exception as w_err:
                            state_rep['watch_error'] = f'{type(w_err).__name__}: {w_err}'
                            _emit(state_rep)
                        time.sleep(1.0)
                    return

                # Clean fallback to Python fps120_runtime only when Rust did not install hooks
                if isinstance(rust_res, dict) and rust_res.get('error'):
                    print(f"[MOD73] Rust fps120 unavailable/declined ({rust_res.get('error')}); falling back to Python fps120_runtime")
                return orig_worker(root)
            namespace['_worker'] = hooked_fps_worker

    elif name == 'embedded_gateway':
        for eg_fn_nm in ('initialize', '_ensure_ready'):
            orig_eg = namespace.get(eg_fn_nm)
            if callable(orig_eg):
                def _make_eg_wrap(fn):
                    def _wrapped(*a, **kw):
                        try:
                            return fn(*a, **kw)
                        except (ValueError, RuntimeError) as exc:
                            raise type(exc)(_mod73_translate_save_msg(exc)) from None
                    return _wrapped
                namespace[eg_fn_nm] = _make_eg_wrap(orig_eg)

        orig_manage = namespace.get('manage')
        if orig_manage:
            def hooked_manage(action, path=''):
                if isinstance(action, str) and action.startswith('face_editor_'):
                    namespace['_ensure_ready']()
                    import face_editor_backend
                    return json.dumps(
                        face_editor_backend.dispatch(
                            Path(namespace['_root']),
                            namespace['_logic'].conn,
                            action,
                            path or '',
                        ),
                        ensure_ascii=False,
                    )
                try:
                    res = orig_manage(action, path)
                except (ValueError, RuntimeError) as exc:
                    msg = _mod73_translate_save_msg(exc)
                    raise type(exc)(msg) from None
                if isinstance(action, str) and action.startswith('diy_') and isinstance(res, str) and res.startswith('{'):
                    try:
                        diy_obj = json.loads(res)
                        if isinstance(diy_obj, dict):
                            _mod73_translate_diag_obj(diy_obj)
                            res = json.dumps(diy_obj, ensure_ascii=False)
                    except Exception:
                        pass
                if action == 'export' and path:
                    try:
                        dl_copy = _mod73_copy_export_to_downloads(path)
                        if dl_copy:
                            obj = json.loads(res) if isinstance(res, str) and res.startswith('{') else {}
                            if isinstance(obj, dict):
                                obj['auto_download_path'] = dl_copy
                                res = json.dumps(obj, ensure_ascii=False)
                    except Exception as cp_err:
                        print(f'[MOD73] Auto export copy notice: {cp_err}')
                return res
            namespace['manage'] = hooked_manage


class _Loader(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, fullname, path=None, target=None):
        if fullname in _PAYLOADS:
            return importlib.util.spec_from_loader(fullname, self)
        return None
    def create_module(self, spec):
        return None
    def exec_module(self, module):
        exec_into(module.__name__, module.__dict__)

_finder = _Loader()
sys.meta_path.insert(0, _finder)
'''

full_src = template_src.replace('__AAD_VAL__', repr(aad_prefix))
full_src = full_src.replace('__MAGIC_VAL__', repr(magic))
full_src = full_src.replace('__PARTS_VAL__', repr(parts))
full_src = full_src.replace('__PAYLOADS_VAL__', repr(payloads))
full_src = full_src.replace('__BUSINESS_VAL__', repr(business_list))
full_src = full_src.replace('__PC3700_META_VAL__', repr(pc3700_meta))
full_src = full_src.replace('__DT870_META_VAL__', repr(dt870_meta))
full_src = full_src.replace('__PC9971_META_VAL__', repr(pc9971_meta))
full_src = full_src.replace('__R151148_PC927X_META_VAL__', repr(r151148_pc927x_meta))
full_src = full_src.replace('__R151148_URL_PREFIX_VAL__', repr(_R151148_URL_PREFIX))
full_src = full_src.replace('__V48_PLAYER_NAMES_VAL__', repr(v48_player_names))
full_src = full_src.replace('__CUSTOM_CPK_TAG_VAL__', repr(CUSTOM_CPK_TAG))
full_src = full_src.replace('__HAYO_MAINMENU_BANNERS_BY_FILE_VAL__', repr(hayo_mainmenu_banners_by_file))
full_src = full_src.replace('__HAYO_MAINMENU_BANNERS_LIST_VAL__', repr(hayo_mainmenu_banners_list))

print('[*] Compiling custom _protected_runtime.py with Python 3.12...')
compiled_rt = compile(full_src, '_protected_runtime.py', 'exec')
new_pyc_data = magic + b'\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00' + marshal.dumps(compiled_rt)

out_pyc = MODIFIED_ASSETS / '_protected_runtime.pyc'
out_pyc.write_bytes(new_pyc_data)
print(f'[+] Custom _protected_runtime.pyc created: {len(new_pyc_data):,} bytes at {out_pyc}')

# 4. Pack into modified_assets/app.imy
app_imy_out = MODIFIED_ASSETS / 'app.imy'
imy_src_dir = app_imy_src_dir

print(f'[*] Packing {app_imy_out} from {imy_src_dir}...')
with zipfile.ZipFile(app_imy_out, 'w', compression=zipfile.ZIP_DEFLATED) as zout:
    for f in imy_src_dir.iterdir():
        if f.name == '_protected_runtime.pyc':
            zout.writestr(f.name, new_pyc_data)
            print(f'    + Replaced {f.name} ({len(new_pyc_data):,} bytes)')
        else:
            zout.writestr(f.name, f.read_bytes())
            print(f'    + Bundled {f.name}')

print(f'[+] app.imy successfully created: {app_imy_out.stat().st_size:,} bytes!')

