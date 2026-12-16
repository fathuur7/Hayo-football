"""Immutable local match history; reading a history never settles a match.

The AI round list and CMD_GET_GAMERESULT_LIST share the native 11.1.1 row
decoder (raw 0x75518f0). They need complete match objects, not WIN/DRAW enums.
Only new, frozen records with known opponents are projected to those rows.
Older receipts remain inspectable here without inventing their missing teams.
"""
from __future__ import annotations

import copy
import hashlib
import json
import time

import club_store as store
import match_protocol as match
import ziru_data

TABLE = 'match_history'
SCORE_FIELDS = match.SCORE_FIELDS + ('score_pk',)
SCHEMA = '''CREATE TABLE IF NOT EXISTS match_history(
    mode TEXT NOT NULL,
    game_id INTEGER NOT NULL,
    round_id INTEGER,
    played_at INTEGER NOT NULL,
    fingerprint TEXT NOT NULL,
    json TEXT NOT NULL,
    PRIMARY KEY(mode, game_id)
)'''


def _uint(value, default=None):
    return value if type(value) is int and 0 <= value < 2**32 else default


def _text(value):
    return value if isinstance(value, str) else ''


def freeze_own_team(conn, active):
    """Called at first START alongside the existing user/team identity snapshot."""
    name = store.get_meta(conn, 'team_name', '')
    short = store.get_meta(conn, 'team_name_short', '')
    # The shipped seed deliberately has empty custom club-name metadata, but
    # its saved base_team contains the real Arsenal FC/ARS display identity.
    # Resolve at START, then freeze it; later edits must not rename old games.
    for squad in store.squads(conn):
        base = squad.get('base_team')
        base = base[0] if isinstance(base, list) and base else base
        if isinstance(base, dict) and base.get('base_team_id') == active.get('team_id'):
            name = name or _text(base.get('team_name'))
            short = short or _text(base.get('team_name_short'))
            break
    if not name or not short:
        native = ziru_data.team_names().get(str(active.get('team_id'))) or {}
        name = name or _text(native.get('name'))
        short = short or _text(native.get('short'))
    active['history_team_name'] = name
    active['history_team_name_short'] = short


def _score_rows(req, resolved):
    if resolved['gave_up']:
        # A forfeit has the prescribed aggregate score, not played half scores.
        return [dict(zip(SCORE_FIELDS, (score, 0, 0, 0, 0)))
                for score in (resolved['home'], resolved['away'])]
    rows = req['score']  # Already validated by match.outcome, in this transaction.
    if resolved['score_source'] == 'explicit_row_side':
        by_side = {row['side']: row for row in rows}
        rows = [by_side['HOME'], by_side['AWAY']]
    # Optional PK metadata is not authority over the existing league outcome.
    # A malformed/missing optional PK counter is omitted from the saved detail.
    return [{key: _uint(row.get(key, 0), 0) for key in SCORE_FIELDS} for row in rows]


def record_result(conn, mode, req, active, resolved, *, round_id=None, played_at=None):
    """Write exactly once within the caller's result/stats/reward transaction."""
    if not conn.in_transaction:
        raise RuntimeError('match history requires the settlement transaction')
    gid = match.match_id(req)
    opponent = active.get('opponent') or {}
    team = opponent.get('team_data') or {}
    record = {
        'schema': 1, 'source': 'settlement', 'mode': mode, 'game_id': gid,
        'round_id': round_id, 'division': active.get('division'),
        'played_at': int(time.time()) if played_at is None else int(played_at),
        'side': resolved['side'], 'result': resolved['result'],
        'home_score': resolved['home'], 'away_score': resolved['away'],
        'gave_up': resolved['gave_up'], 'score': _score_rows(req, resolved),
        'gameend_reason': match.end_reasons(mode, resolved)[0],
        'match_category': _text(active.get('match_category')),
        'own': {'user_id': _uint(active.get('user_id')),
                'user_name': _text(active.get('user_name')),
                'team_id': _uint(active.get('team_id')),
                'team_name': _text(active.get('history_team_name')),
                'team_name_short': _text(active.get('history_team_name_short'))},
        'opponent': {'team_id': _uint(team.get('base_team_id')),
                     'team_name': _text(team.get('team_name')),
                     'team_name_short': _text(team.get('team_name_short')),
                     'cpu_level': _text(opponent.get('cpu_level'))},
    }
    # The timestamp is assigned once and survives a duplicate call or restart.
    content = {key: value for key, value in record.items() if key != 'played_at'}
    fingerprint = hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()
    conn.execute(SCHEMA)
    previous = conn.execute('SELECT fingerprint,json FROM match_history WHERE mode=? AND game_id=?',
                            (mode, gid)).fetchone()
    if previous:
        if previous[0] != fingerprint:
            raise match.MatchError('conflicting_result_retry')
        return json.loads(previous[1])
    conn.execute('INSERT INTO match_history VALUES(?,?,?,?,?,?)',
                 (mode, gid, round_id, record['played_at'], fingerprint,
                  json.dumps(record, ensure_ascii=False)))
    return record


def _has_table(conn):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                        (TABLE,)).fetchone() is not None


def _legacy_receipts(conn, mode, seen):
    """Recover only facts in old receipts; no fabricated opponent/date or writes."""
    prefix = mode + '_result_'
    for key, raw in conn.execute('SELECT key,value FROM meta WHERE key GLOB ?', (prefix + '*',)):
        try:
            gid = match.positive_id(key[len(prefix):])
            if gid in seen:
                continue
            data = json.loads(raw)['game_end_result']['match_result']
            if not isinstance(data, dict):
                continue
            score = data['score_data']
            if not isinstance(score, dict):
                continue
            home, away = _uint(score['home_score']), _uint(score['away_score'])
            player = data.get('player_data') or {}
            if not isinstance(player, dict):
                continue
            side = player.get('side')
            if home is None or away is None or side not in ('HOME', 'AWAY'):
                continue
            ours, theirs = (home, away) if side == 'HOME' else (away, home)
            result = 'WIN' if ours > theirs else 'DRAW' if ours == theirs else 'LOSE'
            yield {'schema': 1, 'source': 'legacy_receipt', 'mode': mode, 'game_id': gid,
                   'round_id': None, 'division': None, 'played_at': None,
                   'side': side, 'result': result, 'home_score': home, 'away_score': away,
                   'gave_up': data.get('gameend_reason') == 'NORMAL_GIVEUP',
                   'match_category': None, 'score': None,
                   'own': {'user_id': _uint(player.get('user_id')),
                           'team_id': _uint(player.get('team_id'))},
                   'opponent': None, 'gameend_reason': data.get('gameend_reason')}
        except (KeyError, TypeError, ValueError):
            continue


def entries(conn, mode, *, round_id=None, include_legacy=True):
    """Read persisted facts; pre-ledger saves are supported without migration."""
    records = []
    if _has_table(conn):
        sql = 'SELECT json FROM match_history WHERE mode=?'
        args = [mode]
        if round_id is not None:
            sql += ' AND round_id=?'
            args.append(round_id)
        for raw, in conn.execute(sql, args):
            records.append(json.loads(raw))
    # An old receipt has no round identifier or opponent. Do not assign it to
    # the current division just because that is the division currently open.
    if include_legacy and round_id is None:
        records.extend(_legacy_receipts(conn, mode, {row['game_id'] for row in records}))
    return sorted(records, key=lambda row: (row.get('played_at') or 0, row['game_id']), reverse=True)


def native_row(record):
    """Project the verified 0x130B native shape, without foreign account data."""
    own, opponent = record.get('own'), record.get('opponent')
    if (record.get('source') != 'settlement' or not own or not opponent or
            own.get('user_id') is None or not own.get('team_id') or not opponent.get('team_id') or
            not own.get('team_name') or not opponent.get('team_name') or
            not record.get('played_at') or not record.get('match_category')):
        return None
    own_player = {'user_info': {'user_id': own['user_id'], 'user_name': own['user_name'],
                                'is_deleted': 'NO', 'platform': 'ANDROID'},
                  'side': record['side'], 'is_com': 'NO', 'cpu_level': 'NORMAL',
                  'is_side_leader': 'YES'}
    opponent_player = {'user_info': {'user_id': 0, 'user_name': opponent['team_name'],
                                     'is_deleted': 'NO', 'platform': 'ANDROID'},
                       'side': 'AWAY' if record['side'] == 'HOME' else 'HOME',
                       'is_com': 'YES', 'cpu_level': opponent['cpu_level'],
                       'is_side_leader': 'YES'}
    teams = [own, opponent] if record['side'] == 'HOME' else [opponent, own]
    players = [own_player, opponent_player] if record['side'] == 'HOME' else [opponent_player, own_player]
    return {'date': record['played_at'], 'game_id': record['game_id'],
            'ex_type': 'YES' if any(score['score_ex1st'] or score['score_ex2nd']
                                  for score in record['score']) else 'NO',
            'pk_flag': 'YES' if any(score['score_pk'] for score in record['score']) else 'NO',
            'no_match': 'NO', 'is_com_match': 'YES', 'player': players,
            'team': [team['team_id'] for team in teams],
            'team_name': [team['team_name'] for team in teams],
            'team_name_short': [team['team_name_short'] for team in teams],
            'emblem_team': [team['team_id'] for team in teams],
            'score': copy.deepcopy(record['score']), 'match_category': record['match_category'],
            'gameend_reason': record['gameend_reason']}


def native_rows(conn, mode, *, round_id=None):
    return [row for record in entries(conn, mode, round_id=round_id, include_legacy=False)
            if (row := native_row(record)) is not None]


def query(conn, resp, req, *, mode=match.AI):
    """Native history selectors; selectors never trigger replay or settlement."""
    out = copy.deepcopy(resp)
    out.update(msgid='CMD_GET_GAMERESULT_LIST', rqid=req.get('rqid'), result='NOERR',
               game_result_list=[], player_stats_list=[])
    categories = req.get('match_category')
    categories = [] if categories is None else categories
    is_all = req.get('is_all', 'YES')
    target = req.get('target_user_id', 0)
    if (not isinstance(categories, list) or any(not isinstance(c, str) for c in categories) or
            is_all not in ('YES', 'NO') or _uint(target) is None):
        out['result'] = 'ERR_INVALID_PARAM'
        return out
    # Entity/event histories belong to other modes and are not our AI ledger.
    # Native constructor raw 0x76eeba0 initializes event_ch_mission to
    # NotImplement, ch_event_type to NONE, entity_id/target_user_id to zero.
    if req.get('entity_id') not in (None, 0) or req.get('event_ch_mission') not in (None, '', 'NotImplement') or \
            req.get('ch_event_type') not in (None, '', 'NONE'):
        return out
    for record in entries(conn, mode, include_legacy=False):
        if target and target != record['own']['user_id']:
            continue
        if is_all == 'NO' and categories and record['match_category'] not in categories:
            continue
        row = native_row(record)
        if row is not None:
            out['game_result_list'].append(row)
    return out
