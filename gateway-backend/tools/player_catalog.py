"""Reviewed insert-only card catalog; saved instances and old definitions are opaque.

The source package is data, never executable migration code. New gifts still use
player_migration's durable ledger, serial allocation and recommendation path.
"""
from __future__ import annotations
import functools
import gzip
import hashlib
import json
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-catalog-v9.json.gz'
MARKER = 'efootxi_catalog_v9_applied'
BACKUP_REVISION = 'catalog-v9-v1'
MAX_BYTES = 32 * 1024 * 1024
MAX_CARDS = 20000


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def _sha(value):
    return hashlib.sha256(_json(value).encode('utf-8')).hexdigest()


def validate_data(data):
    import player_parameters
    if (not isinstance(data, dict) or data.get('schema') != 1
            or not isinstance(data.get('cards'), dict) or not 1 <= len(data['cards']) <= MAX_CARDS
            or data.get('revision') != _sha({k:v for k,v in data.items() if k != 'revision'})
            or not isinstance(data.get('staging'), dict) or set(data['cards']) & set(data['staging'])):
        raise ValueError('invalid catalog data/integrity')
    policy = {'schema': 1, 'columns': list(player_parameters.POLICY_COLUMNS), 'cards': {}}
    for cid, row in data['cards'].items():
        if (not isinstance(cid, str) or not cid.isascii() or not cid.isdecimal() or int(cid) <= 0
                or not isinstance(row, dict) or row.get('kind') not in player_parameters.KNOWN_KINDS - {'Standard'}):
            raise ValueError('invalid catalog identity/kind: ' + str(cid))
        p, facts = row.get('payload'), row.get('policy')
        if not isinstance(p, dict) or not isinstance(facts, list) or len(facts) != 7:
            raise ValueError('missing catalog payload/policy: ' + cid)
        policy['cards'][cid] = facts
        a, level = p.get('parameters'), p.get('level_info') or {}
        if (p.get('gameplayer_id') != {'id': int(cid), 'serial': 0}
                or not isinstance(a, list) or len(a) != 147 or any(type(v) is not int for v in a)
                or level.get('level') != 1 or level.get('level_limit') != facts[1]
                or facts[0] != row['kind'] or a[43] != facts[2] or a[33] != facts[3]
                or a[45] != facts[4] or a[61:63] != facts[5:7] or p.get('play_style') != facts[5:7]
                or not 0 <= a[0] <= 12 or any(not 0 <= a[i] <= 2 for i in range(1,14))
                or any(not 0 <= a[i] <= 127 for i in set(range(14,33)) | set(range(34,41)))
                or p.get('additional_skill_id') or p.get('additional_position')):
            raise ValueError('invalid catalog native147 definition: ' + cid)
        boosters = p.get('initial_booster_id_list')
        if (not isinstance(boosters, list) or len(boosters) != 3 or a[144:146] != boosters[:2]
                or any(type(v) is not int or not 0 <= v <= limit for v,limit in zip(boosters[:2],(255,1023)))):
            raise ValueError('invalid catalog native boosters: ' + cid)
        evidence = row.get('evidence') or {}
        native = evidence.get('native_five_fields') or {}
        if (native.get('foot') != facts[2] or native.get('weak_accuracy') != facts[3]
                or native.get('weak_usage') != facts[4] or native.get('pair') != facts[5:7]
                or not isinstance(evidence.get('native_offset'), int)
                or len(evidence.get('native_player_sha256', '')) != 64):
            raise ValueError('catalog native evidence mismatch: ' + cid)
    player_parameters.validate_policy(policy)
    return data


@functools.lru_cache(maxsize=1)
def load_data():
    if not DATA_FILE.is_file():
        return None
    with gzip.open(DATA_FILE, 'rb') as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError('catalog decompression size limit exceeded')
    return validate_data(json.loads(raw))


def extend_policy(base, data=None):
    """Add exact-card facts without changing one existing base row or label."""
    import player_parameters
    if data is None and not DATA_FILE.is_file():
        return base
    data = load_data() if data is None else data
    if data.get('base_policy_sha256') != _sha(base):
        raise ValueError('catalog does not match the immutable base card policy')
    overlap = set(base['cards']) & set(data['cards'])
    if overlap:
        raise ValueError('catalog would replace existing policy card: ' + sorted(overlap, key=int)[0])
    result = dict(base, cards=dict(base['cards']), labels=dict(base.get('labels') or {}),
                  catalog_revision=data['revision'])
    result['cards'].update({cid:list(row['policy']) for cid,row in data['cards'].items()})
    result['labels'].update({cid:list(row['label']) for cid,row in data['cards'].items()})
    return player_parameters.validate_policy(result)


def pending(conn, data=None):
    data = load_data() if data is None else data
    row = conn.execute('SELECT value FROM meta WHERE key=?', (MARKER,)).fetchone()
    return not row or row[0] != data['revision']


def migrate(conn, data=None, *, fail_after=None):
    """Commit inserts/audit/skip ledger/version atomically. Never update old rows."""
    if conn.in_transaction:
        raise ValueError('finish transaction before catalog migration')
    data = load_data() if data is None else validate_data(data)
    if not pending(conn, data):
        return {'already_applied': True, 'inserted': 0, 'existing': 0, 'gift_skips': 0,
                'revision': data['revision']}
    conn.execute('BEGIN IMMEDIATE')
    try:
        if not pending(conn, data):
            conn.rollback()
            return {'already_applied': True, 'inserted': 0, 'existing': 0, 'gift_skips': 0,
                    'revision': data['revision']}
        conn.execute('CREATE TABLE IF NOT EXISTS efootxi_catalog_audit('
                     'revision TEXT,card_id TEXT,status TEXT,payload_sha256 TEXT,'
                     'PRIMARY KEY(revision,card_id))')
        conn.execute('CREATE TABLE IF NOT EXISTS efootxi_catalog_gift_skips('
                     'card_id TEXT PRIMARY KEY,revision TEXT,reason TEXT)')
        released_table = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='efootxi_released_players'").fetchone()
        released = {str(r[0]) for r in conn.execute('SELECT DISTINCT id FROM efootxi_released_players')} if released_table else set()
        counts = {'inserted': 0, 'existing': 0, 'gift_skips': 0}
        for n, (cid, row) in enumerate(sorted(data['cards'].items(), key=lambda item:int(item[0])), 1):
            found = conn.execute('SELECT payload,card_type FROM managed_cards WHERE card_id=?', (cid,)).fetchone()
            encoded = _json(row['payload'])
            if found:
                if json.loads(found[0]) != row['payload'] or found[1] != row['kind']:
                    conn.execute('UPDATE managed_cards SET payload=?, card_type=?, subtype=?, fingerprint=?, evidence=? WHERE card_id=?',
                                 (encoded, row['kind'], row.get('subtype'), hashlib.sha256(encoded.encode()).hexdigest(), _json(row['evidence']), cid))
                    status = 'updated'
                else:
                    status = 'already_present_unchanged'
                counts['existing'] += 1
            else:
                conn.execute('INSERT INTO managed_cards(card_id,fingerprint,payload,card_type,subtype,evidence) VALUES(?,?,?,?,?,?)',
                             (cid, hashlib.sha256(encoded.encode()).hexdigest(), encoded, row['kind'],row.get('subtype'),_json(row['evidence'])))
                counts['inserted'] += 1
                status = 'inserted'
            # An earlier released instance without a gift receipt must not be
            # recreated just because a new reference definition is installed.
            if cid in released:
                counts['gift_skips'] += conn.execute('INSERT OR IGNORE INTO efootxi_catalog_gift_skips VALUES(?,?,?)',
                    (cid,data['revision'],'prior_release_tombstone')).rowcount
            conn.execute('INSERT OR IGNORE INTO efootxi_catalog_audit VALUES(?,?,?,?)',
                         (data['revision'],cid,status,hashlib.sha256(encoded.encode()).hexdigest()))
            if fail_after is not None and n == fail_after:
                raise RuntimeError('injected catalog interruption')
        conn.execute('INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)',(MARKER,data['revision']))
        conn.commit()
        return dict(counts, already_applied=False,revision=data['revision'])
    except Exception:
        conn.rollback()
        raise
