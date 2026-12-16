"""Exact-card affiliation corrections with guarded, auditable save migration.

This policy never derives a club from a name, nationality or current transfer.
Only the two affiliation fields may change; skill/training/stat state is opaque.
"""
from __future__ import annotations

import functools
import hashlib
import json
from pathlib import Path

POLICY_FILE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-affiliation-policy.json'
MARKER = 'efootxi_affiliation_policy_applied'
BACKUP_REVISION = 'affiliations-v1'
FIELDS = ('initial_base_team_id', 'initial_base_national_team_id')
MAX_CARDS = 47


def _json(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True)


def signature(document):
    return hashlib.sha256(_json(document).encode('utf-8')).hexdigest()


def validate_policy(document):
    if (not isinstance(document, dict) or document.get('schema') != 1
            or not isinstance(document.get('revision'), str)
            or not isinstance(document.get('entries'), dict)
            or not 1 <= len(document['entries']) <= MAX_CARDS):
        raise ValueError('invalid affiliation policy')
    for cid, entry in document['entries'].items():
        if (not isinstance(cid, str) or not cid.isdecimal() or int(cid) <= 0
                or not isinstance(entry, dict) or not isinstance(entry.get('sources'), dict)):
            raise ValueError('invalid affiliation card entry: ' + str(cid))
        for key in ('expected_old', 'proposed'):
            pair = entry.get(key)
            if (not isinstance(pair, dict) or set(pair) != {'club', 'national'}
                    or any(type(v) is not int or not 0 <= v <= 2147483647 for v in pair.values())):
                raise ValueError('invalid affiliation pair: ' + cid)
        if entry['expected_old'] == entry['proposed']:
            raise ValueError('affiliation policy contains no-op entry: ' + cid)
    return document


@functools.lru_cache(maxsize=1)
def policy():
    if not POLICY_FILE.is_file():
        return {'schema': 1, 'revision': 'none', 'entries': {}}
    return validate_policy(json.loads(POLICY_FILE.read_text(encoding='utf-8')))


def _source_agrees(cid, entry):
    source, target = entry['sources'], entry['proposed']
    return (source.get('efhub_card_id') == cid and source.get('ziru_card_id') == cid
            and source.get('efhub_team_id') == (target['club'] or target['national'])
            and source.get('ziru_pair') == target
            and source.get('native_team_namespace_verified') is True
            and all(isinstance(source.get(k), str) and len(source[k]) == 64
                    and all(ch in '0123456789abcdef' for ch in source[k])
                    for k in ('efhub_cache_sha256', 'ziru_records_sha256')))


def repair(player, document=None):
    """Return (player/copy, status); a third live pair is always left intact."""
    document = policy() if document is None else document
    identity = player.get('gameplayer_id') or {}
    cid = str(identity.get('id')) if isinstance(identity, dict) else ''
    entry = document['entries'].get(cid)
    if entry is None:
        return player, 'unlisted'
    if not _source_agrees(cid, entry):
        return player, 'source_conflict'
    values = [player.get(field, 0) for field in FIELDS]
    if any(type(v) is not int or v < 0 for v in values):
        return player, 'invalid_pair'
    actual = dict(zip(('club', 'national'), values))
    if actual == entry['proposed']:
        return player, 'already_target'
    if actual != entry['expected_old']:
        return player, 'pair_conflict'
    out = dict(player)
    out[FIELDS[0]], out[FIELDS[1]] = entry['proposed']['club'], entry['proposed']['national']
    return out, 'updated'


def apply_known(player):
    """Shared generation/projection guard, without changing the caller's object."""
    return repair(player)[0]


def pending(conn, document=None):
    document = policy() if document is None else document
    row = conn.execute('SELECT value FROM meta WHERE key=?', (MARKER,)).fetchone()
    return not row or row[0] != signature(document)


def migrate(conn, document=None):
    """Repair definitions/all existing serials/pool copies in one transaction.

    A marker means this policy was examined, including conflicts; audit rows
    record those skipped entries. It never claims every conflict was repaired.
    No card is created, released, gifted or moved by this migration.
    """
    document = validate_policy(policy() if document is None else document)
    if conn.in_transaction:
        raise ValueError('finish transaction before affiliation migration')
    digest = signature(document)
    if not pending(conn, document):
        return {'already_applied': True, 'policy_sha256': digest, 'updated': 0, 'conflicts': 0}
    conn.execute('BEGIN IMMEDIATE')
    try:
        if not pending(conn, document):
            conn.rollback()
            return {'already_applied': True, 'policy_sha256': digest, 'updated': 0, 'conflicts': 0}
        conn.execute('CREATE TABLE IF NOT EXISTS efootxi_affiliation_audit('
                     'policy_sha256 TEXT,scope TEXT,card_id TEXT,serial TEXT,status TEXT,detail TEXT,'
                     'PRIMARY KEY(policy_sha256,scope,card_id,serial))')
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        counts = {'updated': 0, 'conflicts': 0, 'already_target': 0, 'missing': 0}

        def audit(scope, cid, serial, status, before=None, after=None, reason=None):
            detail = {'expected_old': document['entries'][cid]['expected_old'],
                      'proposed': document['entries'][cid]['proposed']}
            if before is not None:
                detail['observed_pair'] = {k: before.get(field, 0) for k, field in zip(('club', 'national'), FIELDS)}
                detail['before_sha256'] = hashlib.sha256(_json(before).encode()).hexdigest()
                detail['after_sha256'] = hashlib.sha256(_json(after if after is not None else before).encode()).hexdigest()
            if reason:
                detail['reason'] = reason
            # A lost/repaired marker may cause a re-examination of a completed
            # policy. Keep the first audit evidence instead of replacing it.
            conn.execute('INSERT OR IGNORE INTO efootxi_affiliation_audit VALUES(?,?,?,?,?,?)',
                         (digest, scope, cid, str(serial), status, _json(detail)))
            bucket = status if status in ('updated', 'already_target', 'missing') else 'conflicts'
            counts[bucket] += 1

        for cid, entry in document['entries'].items():
            if not _source_agrees(cid, entry):
                audit('policy', cid, '', 'source_conflict', reason='source identity/target/namespace digest checks failed')
                continue
            found = conn.execute('SELECT payload FROM managed_cards WHERE card_id=?', (cid,)).fetchone() if 'managed_cards' in tables else None
            if not found:
                audit('definition', cid, '', 'missing')
            else:
                before = json.loads(found[0])
                if str((before.get('gameplayer_id') or {}).get('id')) != cid:
                    audit('definition', cid, '', 'identity_conflict', before)
                else:
                    after, status = repair(before, document)
                    if status == 'updated':
                        encoded = _json(after)
                        cur = conn.execute('UPDATE managed_cards SET payload=?,fingerprint=? WHERE card_id=? AND payload=?',
                                           (encoded, hashlib.sha256(encoded.encode()).hexdigest(), cid, found[0]))
                        if cur.rowcount != 1:
                            raise RuntimeError('card definition changed during affiliation migration')
                    audit('definition', cid, '', status, before, after)
            for table in ('gameplayers', 'player_pool'):
                if table not in tables:
                    continue
                for pid, serial, raw in conn.execute('SELECT id,serial,json FROM ' + table + ' WHERE id=?', (int(cid),)).fetchall():
                    before = json.loads(raw)
                    identity = before.get('gameplayer_id') or {}
                    if identity != {'id': pid, 'serial': serial}:
                        audit(table, cid, serial, 'identity_conflict', before)
                        continue
                    after, status = repair(before, document)
                    if status == 'updated':
                        cur = conn.execute('UPDATE ' + table + ' SET json=? WHERE id=? AND serial=? AND json=?',
                                           (_json(after), pid, serial, raw))
                        if cur.rowcount != 1:
                            raise RuntimeError('owned instance changed during affiliation migration')
                    audit(table, cid, serial, status, before, after)
        conn.execute('INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)', (MARKER, digest))
        conn.commit()
        return dict(counts, already_applied=False, policy_sha256=digest)
    except Exception:
        conn.rollback()
        raise
