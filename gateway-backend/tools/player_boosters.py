"""Craft real booster IDs for one owned card, preserving innate metadata."""
from __future__ import annotations

import functools
import hashlib
import json
from pathlib import Path
import random

import club_store as store
import player_operations
from player_parameters import owned_parameters
import ziru_data

CATALOG_FILE = Path(__file__).resolve().parents[2] / 'outputs/reference/efootxi-booster-catalog.json'


@functools.lru_cache(maxsize=1)
def catalog():
    document = json.loads(CATALOG_FILE.read_text(encoding='utf8'))
    rows = document.get('boosters')
    if document.get('schema') != 2 or not isinstance(rows, dict) or not rows:
        raise ValueError('invalid booster catalog')
    for bid, row in rows.items():
        if (not bid.isdecimal() or not 0 < int(bid) <= 1023
                or not isinstance(row, dict) or row.get('category') not in (0, 1, 2, 3, 5)
                or type(row.get('type')) is not int or not 0 <= row['type'] < 64
                or type(row.get('strength')) is not int or not 1 <= row['strength'] <= 63
                or not isinstance(row.get('attributes'), list) or len(row['attributes']) != 26
                or not all(type(v) is int and 0 <= v <= 31 for v in row['attributes'])
                or not any(row['attributes']) or row.get('native_name_branch') not in (
                    'special-subtype', 'first-attribute', 'named-type')):
            raise ValueError('invalid booster catalog entry')
    return rows


def train(conn, req):
    refs, items = req.get('gameplayer_id_list'), req.get('item_list')
    if (not isinstance(refs, list) or len(refs) != 1
            or not isinstance(items, list) or len(items) != 1 or not isinstance(items[0], dict)):
        raise ValueError('one exact player and one booster item required')
    player = player_operations.exact_player(conn, refs[0])
    item = items[0].get('item')
    if not isinstance(item, dict) or item.get('item_type') not in (
            'ABILITY_TRAINING_SELECT', 'ABILITY_TRAINING_RANDOM'):
        raise ValueError('invalid booster item')
    # effect identifies inventory. ability_id is the separate native full-ID
    # selection; a zero inventory effect must never replace that selection.
    if type(item.get('effect', 0)) is not int or item.get('effect', 0) < 0:
        raise ValueError('invalid booster inventory effect')
    count = items[0].get('present_num', items[0].get('use_num'))
    if type(count) is not int or not 1 <= count <= 999:
        raise ValueError('invalid booster item quantity')
    slot = req.get('training_index', 1)
    if type(slot) is not int or slot not in (1, 2):
        raise ValueError('invalid booster slot')
    initial = player.get('initial_booster_id_list')
    if (not isinstance(initial, list) or len(initial) != 3
            or type(initial[slot]) is not int or initial[slot] not in (0, 136)):
        raise ValueError('innate booster slots cannot be trained')
    params = owned_parameters(player)
    if len(params) != 147:
        raise ValueError('unknown owned booster parameter layout')
    if slot == 2 and params[145] in (0, 136):
        raise ValueError('train the first additional slot before the second')
    limit = 1023
    known = catalog()
    if item['item_type'] == 'ABILITY_TRAINING_SELECT':
        ability = req.get('ability_id')
        if type(ability) is not int or str(ability) not in known or ability > limit:
            raise ValueError('selected booster is absent or exceeds slot width')
    else:
        pool = [bid for bid in ziru_data.random_boosters()['ability_ids']
                if type(bid) is int and str(bid) in known and bid <= limit]
        if not pool:
            raise ValueError('no real random booster candidates')
        ability = random.choice(pool)
    before = params[144 + slot]
    params[144 + slot] = ability
    player['parameters'] = params
    # Do not restore Ziru's initial_booster_id_list: that is card-specific
    # innate metadata, while this action updates one active crafted slot.
    store.upsert_player(conn, player)
    store.log_event(conn, 'booster_training', dict(id=refs[0]['id'], serial=refs[0]['serial'],
        slot=slot, before=before, ability_id=ability, item_type=item['item_type'],
        actual_strength=known[str(ability)]['strength']))
    return dict(ability_training_result={'ability_Id': ability, 'is_success': 'YES'},
                gameplayer_list=[store.wire_player(player)])


def transact(conn, req):
    # The native request counter can restart in a new login. Same-session
    # transport retries return the first draw; later sessions can craft again.
    session = json.dumps(req.get('session_id'), sort_keys=True).encode()
    kind = 'booster@' + hashlib.sha256(session).hexdigest()
    reply = player_operations.transact(conn, kind, req, lambda: train(conn, req))
    # A delayed retry after a newer craft must not send an old booster back to
    # the live native model. Keep the recorded operation, project current data.
    current = player_operations.exact_player(conn, req['gameplayer_id_list'][0])
    slot = req.get('training_index', 1)
    params = owned_parameters(current)
    out = dict(reply)
    out['gameplayer_list'] = [store.wire_player(current)]
    out['ability_training_result'] = {'ability_Id': params[144 + slot], 'is_success': 'YES'}
    return out
