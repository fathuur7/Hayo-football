"""Exact-version coach catalogue and durable one-time ownership grants."""
from __future__ import annotations
import copy
import gzip
import hashlib
import json
import io
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-weekly-content.json.gz'
TACTICS = ('possession', 'short_counter', 'long_counter', 'side_attack', 'long_ball', 'overload')
BOOST_PARAMETERS = (14,18,19,17,21,22,20,27,28,23,15,24,25,37,34,38,35,36,39,40,16,32,29,30,31,26)


def boosts_for_abilities(abilities):
    """Native CoachBooster parameters; the last two slots are link-up IDs."""
    result = {}
    for value in list(abilities or [])[:2]:
        if type(value) is int and 1 <= value <= 52:
            slot = BOOST_PARAMETERS[(value-1) % 26]
            result[slot] = result.get(slot, 0) + (1 if value <= 26 else 2)
    return result


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def validate(document):
    if document.get('schema') != 1:
        raise ValueError('unsupported weekly catalogue')
    body = {key: value for key, value in document.items() if key != 'revision'}
    if hashlib.sha256(canonical(body).encode()).hexdigest() != document.get('revision'):
        raise ValueError('weekly catalogue revision mismatch')
    seen = set()
    for record in document.get('coaches', []):
        cid = record.get('id')
        if (not isinstance(cid, str) or not cid.isascii() or not cid.isdecimal()
                or str(int(cid)) != cid or not 0 < int(cid) < 2**63 or cid in seen):
            raise ValueError('invalid or duplicate full coach version')
        seen.add(cid)
        payload = record.get('payload') or {}
        if (payload.get('coach_id') != {'id': int(cid), 'serial': 0}
                or type(payload.get('age')) is not int
                or not 15 <= payload['age'] <= 100
                or any(type(payload.get(k)) is not int or not 0 <= payload[k] <= 100 for k in TACTICS)):
            raise ValueError('incomplete coach definition')
        abilities = payload.get('ability_id')
        if (not isinstance(abilities, list) or len(abilities) != 4
                or any(type(v) is not int for v in abilities)
                or any(not 0 <= v <= 52 for v in abilities[:2])
                or any(not 0 <= v <= 32 for v in abilities[2:])
                or not record.get('native_verified')):
            raise ValueError('unverified coach ability definition')
        linkups = record.get('linkups') or []
        if [p['id'] for p in linkups] != [v for v in abilities[2:] if v]:
            raise ValueError('coach link-up identity mismatch')
    return document


@lru_cache(maxsize=1)
def load_data():
    if not DATA.exists():
        return None
    compressed = DATA.read_bytes()
    if len(compressed) > 4*1024*1024:
        raise ValueError('weekly catalogue compressed size limit')
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
        raw = stream.read(16*1024*1024+1)
    if len(raw) > 16*1024*1024:
        raise ValueError('weekly catalogue expanded size limit')
    return validate(json.loads(raw))


def install(conn, document=None):
    """Commit definitions and own each full coach version once; preserve serials."""
    document = load_data() if document is None else validate(document)
    if document is None:
        return {'added': 0, 'updated': 0, 'already_applied': True}
    if conn.in_transaction:
        raise ValueError('coach catalogue requires a clean transaction')
    conn.execute('CREATE TABLE IF NOT EXISTS efootxi_coach_grants('
                 'coach_id TEXT PRIMARY KEY,serial INTEGER NOT NULL,revision TEXT NOT NULL)')
    conn.execute('CREATE TABLE IF NOT EXISTS efootxi_coach_catalogue('
                 'coach_id TEXT PRIMARY KEY,revision TEXT NOT NULL,payload TEXT NOT NULL,metadata TEXT NOT NULL)')
    conn.execute('CREATE TABLE IF NOT EXISTS efootxi_weekly_receipts('
                 'revision TEXT PRIMARY KEY,coaches_added INTEGER NOT NULL)')
    added = updated = 0
    try:
        conn.execute('BEGIN IMMEDIATE')
        if conn.execute('SELECT 1 FROM efootxi_weekly_receipts WHERE revision=?', (document['revision'],)).fetchone():
            conn.commit()
            return {'added': 0, 'updated': 0, 'already_applied': True}
        serial = int(conn.execute('SELECT coalesce(max(serial),0) FROM coaches').fetchone()[0])
        for record in document['coaches']:
            cid = record['id']
            definition = copy.deepcopy(record['payload'])
            conn.execute('INSERT INTO efootxi_coach_catalogue VALUES(?,?,?,?) ON CONFLICT(coach_id) '
                         'DO UPDATE SET revision=excluded.revision,payload=excluded.payload,metadata=excluded.metadata',
                         (cid, document['revision'], canonical(definition), canonical(record)))
            existing = conn.execute('SELECT serial,json FROM coaches WHERE coach_id=? ORDER BY serial', (int(cid),)).fetchall()
            receipt = conn.execute('SELECT serial FROM efootxi_coach_grants WHERE coach_id=?', (cid,)).fetchone()
            if existing:
                # Exact-version field corrections retain every owned identity and lock.
                for current_serial, raw in existing:
                    current = json.loads(raw)
                    candidate = dict(current, **{k: copy.deepcopy(v) for k, v in definition.items()
                                                if k not in ('coach_id', 'is_lock')})
                    if candidate != current:
                        conn.execute('UPDATE coaches SET json=? WHERE coach_id=? AND serial=?',
                                     (canonical(candidate), int(cid), current_serial))
                        updated += 1
                current_serial = existing[0][0]
            elif receipt:
                continue  # A released coach is never silently re-granted.
            else:
                serial += 1
                if serial >= 2**63:
                    raise ValueError('coach serial range exhausted')
                current_serial = serial
                definition['coach_id']['serial'] = serial
                conn.execute('INSERT INTO coaches VALUES(?,?,?)', (int(cid), serial, canonical(definition)))
                added += 1
            conn.execute('INSERT OR IGNORE INTO efootxi_coach_grants VALUES(?,?,?)',
                         (cid, current_serial, document['revision']))
        conn.execute('INSERT INTO efootxi_weekly_receipts VALUES(?,?)', (document['revision'], added))
        conn.commit()
        return {'added': added, 'updated': updated, 'already_applied': False}
    except Exception:
        conn.rollback()
        raise


def metadata(conn):
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='efootxi_coach_catalogue'").fetchone():
        return []
    return [json.loads(raw) for raw, in conn.execute('SELECT metadata FROM efootxi_coach_catalogue ORDER BY coach_id')]
