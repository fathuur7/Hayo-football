"""Private in-process settings bridge. Called on the gateway's business executor."""
from __future__ import annotations
import json
import uuid
import club_store as store
import player_parameters
import player_operations
import player_skills
import player_names
import training_settings
import announcements
import project_info


def _integer(value, name, minimum=0):
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        value = int(value)
    if type(value) is not int or value < minimum:
        raise ValueError(name + '必须是有效整数')
    return value


def _player(conn, req):
    pid = _integer(req.get('id'), '球员ID', 1)
    serial = _integer(req.get('serial'), '球员实例', 1)
    player = store.player_by_key(conn, pid, serial)
    if not player:
        raise ValueError('找不到这份球员，请返回列表刷新')
    return player


POSITION_NAMES = {
    0: 'GK', 1: 'CB', 2: 'LB', 3: 'RB', 4: 'DMF', 5: 'CMF',
    6: 'LMF', 7: 'RMF', 8: 'AMF', 9: 'LWF', 10: 'RWF', 11: 'SS', 12: 'CF'
}

PLAYSTYLES = {
    0: {"name": "None", "desc": "No specific playing style"},
    1: {"name": "Goal Poacher", "desc": "A predatory striker who plays off the shoulders of the last defender."},
    2: {"name": "Dummy Runner", "desc": "A player who attracts defenders to create space for other players."},
    3: {"name": "Fox in the Box", "desc": "A striker who lurks in the opponent's 18-yard box waiting for the ball."},
    4: {"name": "Target Man", "desc": "A player who becomes the focal point of attack by holding up the ball."},
    5: {"name": "Creative Playmaker", "desc": "A player who takes advantage of any opening to initiate attacks and create goals."},
    6: {"name": "Prolific Winger", "desc": "A wide player who frequently cuts inside to score goals."},
    7: {"name": "Roaming Flank", "desc": "A winger who roams inside to receive passes and initiate attacking plays."},
    8: {"name": "Cross Specialist", "desc": "A player who hugs the touchline and delivers accurate crosses into the box."},
    9: {"name": "Classic No. 10", "desc": "An old-school playmaker who uses pinpoint passing rather than pace or movement."},
    10: {"name": "Hole Player", "desc": "A midfielder who looks to make incisive runs forward into attacking spaces."},
    11: {"name": "Box-to-Box", "desc": "A player who tirelessly covers every blade of grass for the full 90 minutes."},
    12: {"name": "Anchor Man", "desc": "A deep-lying midfielder who sits deep and shields the defensive line."},
    13: {"name": "The Destroyer", "desc": "A tenacious player who prevents attacks through tight marking and hard tackles."},
    14: {"name": "Orchestrator", "desc": "A deep player who dictates the tempo and distribution of the team from deep."},
    15: {"name": "Build Up", "desc": "A defender who drops back to receive the ball and trigger attacking transitions."},
    16: {"name": "Offensive Goalkeeper", "desc": "A sweeper-keeper who rushes out of the area to clear balls behind the line."},
    17: {"name": "Defensive Goalkeeper", "desc": "A solid shot-stopper who prefers to stay on or near their goal line."},
    18: {"name": "Extra Frontman", "desc": "A defender who loves to surge forward into the attacking third whenever possible."},
    19: {"name": "Offensive Fullback", "desc": "An attack-minded fullback who constantly makes overlapping runs down the flank."},
    20: {"name": "Fullback Finisher", "desc": "An attacking fullback who moves into advanced central areas to create overloads."},
    21: {"name": "Defensive Fullback", "desc": "A defensive-minded fullback who stays back to provide solid cover."},
}

PROGRESSION_GROUPS = {
    "SHOOT": {"name": "Shooting", "icon": "🎯", "stats": "Finishing, Place Kicking, Curl"},
    "PASS": {"name": "Passing", "icon": "👟", "stats": "Low Pass, Lofted Pass"},
    "DRIBLE": {"name": "Dribbling", "icon": "⚡", "stats": "Dribbling, Ball Control, Tight Possession"},
    "QUICKNESS": {"name": "Dexterity", "icon": "🏃", "stats": "Speed, Offensive Awareness, Acceleration"},
    "STRENGTH": {"name": "Lower Body Strength", "icon": "💪", "stats": "Kicking Power, Stamina, Speed"},
    "AERIAL": {"name": "Aerial Strength", "icon": "🦅", "stats": "Heading, Jumping, Physical Contact"},
    "DEFENCE": {"name": "Defending", "icon": "🛡️", "stats": "Defensive Awareness, Tackling, Aggression"},
    "GK1": {"name": "Goalkeeping 1", "icon": "🧤", "stats": "GK Awareness, Jumping"},
    "GK2": {"name": "Goalkeeping 2", "icon": "🧤", "stats": "GK Catching, GK Reach"},
    "GK3": {"name": "Goalkeeping 3", "icon": "🧤", "stats": "GK Parrying, GK Reflexes"},
}


def points_to_upgrades(points):
    u = 0
    pts = points
    while pts >= (u // 4 + 1):
        pts -= (u // 4 + 1)
        u += 1
    return u


def update_player_specs(player, *, play_style=None, level_limit=None, target_level=None, instant_max=False):
    import copy
    import pes_tables

    out = copy.deepcopy(player)
    if play_style is not None:
        ps_id = int(play_style)
        if 0 <= ps_id <= 35:
            sub = out.get('play_style', [0, 0])[1] if isinstance(out.get('play_style'), list) and len(out['play_style']) > 1 else 0
            out['play_style'] = [ps_id, sub]
            params = list(out.get('parameters') or [])
            if len(params) >= 63:
                params[61] = ps_id
                params[62] = sub
                out['parameters'] = params

    li = copy.deepcopy(out.get('level_info') or {})
    old_lv = max(1, int(li.get('level', 1)))
    old_cap = max(1, int(li.get('level_limit', 1)))

    cap = int(level_limit) if level_limit is not None else old_cap
    cap = max(1, min(100, cap))

    costs = [0, 0] + [exp for _, exp in pes_tables.EXPERIENCE_LIST]
    while len(costs) <= cap:
        delta = (costs[-1] - costs[-2]) * 105 // 100
        costs.append(costs[-1] + max(1, delta))
    costs = costs[:cap + 1]

    if instant_max:
        target_level = cap
    elif target_level is not None:
        target_level = max(1, min(cap, int(target_level)))
    else:
        target_level = min(old_lv, cap)

    old_pts = int(li.get('customize_point', 0))
    point_diff = 2 * (target_level - old_lv)
    new_pts = max(0, old_pts + point_diff)

    exp_total = sum(costs[2:target_level + 1])
    if target_level >= cap:
        exp_curr = 0
        exp_next = 0
    else:
        exp_curr = 0
        exp_next = costs[target_level + 1]

    li['level'] = target_level
    li['level_limit'] = cap
    if 'level_limit_max' in li:
        li['level_limit_max'] = cap
    li['exp_total'] = exp_total
    li['exp_current_level'] = exp_curr
    li['exp_to_next_level'] = exp_next
    li['customize_point'] = new_pts

    out['level_info'] = li
    out['_level_training_curve'] = costs
    return out


def _summary(player):
    gid = player['gameplayer_id']
    p_info = player_names.get_player_info(gid['id'], player)
    card = player_parameters.card_details(gid['id']) or {}
    li = player.get('level_info') or {}
    ps = player.get('play_style') or [0, 0]
    ps_id = ps[0] if isinstance(ps, (list, tuple)) and len(ps) > 0 else 0
    ps_name = PLAYSTYLES.get(ps_id, {}).get("name", f"Style {ps_id}")
    pos_idx = (player.get('parameters') or [None])[0]
    position = p_info.get("position") or (POSITION_NAMES.get(pos_idx, "") if pos_idx is not None else "")
    player_name = p_info.get("name") or card.get('name') or str(gid['id'])
    team_name = p_info.get("team") or ""
    return dict(id=gid['id'], serial=gid['serial'], name=player_name, team=team_name,
                age=p_info.get('age') or card.get('age'), kind=card.get('kind') or player.get('type') or '',
                position=position,
                overall=player.get('_overall', 0),
                level=li.get('level', 1),
                level_limit=li.get('level_limit', 1),
                customize_point=li.get('customize_point', 0),
                play_style=ps,
                play_style_name=ps_name,
                learned=player_skills.learned_skill_ids(player),
                games=int(player.get('games') or 0), goals=int(player.get('goal') or 0),
                assists=int(player.get('assist') or 0))


def handle(conn, command, req, *, match_running=False):
    if command == 'info':
        return dict(version=project_info.VERSION, author=project_info.AUTHOR,
                    project=project_info.PROJECT_URL, provenance=project_info.PROVENANCE,
                    training_mode=training_settings.get(conn), news=announcements.news(conn))
    if command == 'read_news':
        announcements.mark_read(conn, req)
        return {'saved': True}
    if command == 'players':
        query = str(req.get('query') or '').strip().casefold()[:100]
        pos_filter = str(req.get('pos') or '').strip().upper()
        scope = req.get('scope', 'active')
        offset = max(0, int(req.get('offset', 0)))
        limit_val = req.get('limit')
        if limit_val is None or str(limit_val).lower() == 'all' or int(limit_val) <= 0:
            limit = 48 if limit_val is None else 2000
        else:
            limit = max(1, min(2000, int(limit_val)))

        rows = conn.execute(
            'SELECT g.id, g.serial, w.id, g.json FROM gameplayers g '
            'LEFT JOIN warehouse w ON g.id=w.id AND g.serial=w.serial '
            'ORDER BY (w.id IS NOT NULL), g.id, g.serial'
        ).fetchall()

        total_club = len(rows)
        matched_items = []

        fw_pos = {'CF', 'SS', 'LWF', 'RWF'}
        mf_pos = {'AMF', 'CMF', 'DMF', 'LMF', 'RMF'}
        df_pos = {'CB', 'LB', 'RB'}
        gk_pos = {'GK'}

        for pid, serial, warehouse_id, jstr in rows:
            if scope == 'active' and warehouse_id is not None:
                continue
            if scope == 'warehouse' and warehouse_id is None:
                continue

            try:
                player = json.loads(jstr)
            except Exception:
                continue

            p_info = player_names.get_player_info(pid, player)
            p_name = p_info.get('name', '')
            p_team = p_info.get('team', '')

            if query and query not in p_name.casefold() and query not in p_team.casefold() and query not in str(pid):
                continue

            pos_str = p_info.get('position') or player_parameters.position_name(player)
            if pos_filter:
                if pos_filter == 'FW' and pos_str not in fw_pos:
                    continue
                elif pos_filter == 'MF' and pos_str not in mf_pos:
                    continue
                elif pos_filter == 'DF' and pos_str not in df_pos:
                    continue
                elif pos_filter == 'GK' and pos_str not in gk_pos:
                    continue

            matched_items.append((player, warehouse_id is not None))

        total_matched = len(matched_items)
        slice_items = matched_items[offset:offset + limit]
        more = (offset + limit) < total_matched

        selected = []
        for p, is_wh in slice_items:
            item = _summary(p)
            item['warehouse'] = is_wh
            selected.append(item)

        return dict(
            players=selected,
            offset=offset,
            limit=limit,
            next_offset=offset + len(selected),
            more=more,
            total=total_matched,
            total_club=total_club
        )
    if command == 'player':
        player = _player(conn, req)
        return dict(player=_summary(player), skills=player_skills.catalog(player))
    if command == 'set_skill':
        # In-match changes cannot refresh the native engine safely at half-time.
        # A persisted unfinished match is not proof that this process has a
        # running native match. GateLogic supplies its explicit session flag.
        if match_running:
            raise ValueError('请先结束当前比赛，再调整附加技能')
        player = _player(conn, req)
        sid = _integer(req.get('skill'), '技能ID')
        slot = _integer(req.get('slot'), '技能槽位', 1)
        if sid not in player_skills.SELECTABLE_SKILL_IDS:
            raise ValueError('当前版本不支持该技能')
        # Learned/innate checks belong inside the transaction, after receipt
        # replay. Rejecting an already learned ID here made a successful
        # request's transport retry look like a failure before deduplication.
        if slot < 1 or slot > min(player_skills.MAX_ADDITIONAL_SKILLS, len(player_skills.learned_skill_ids(player)) + 1):
            raise ValueError(f'Please select slot 1 to {player_skills.MAX_ADDITIONAL_SKILLS}')
        request = dict(msgid='CMD_USE_MYCLUB_ITEM', user_id=int(store.get_meta(conn, 'user_id', '0')),
                       rqid='panel-' + str(req.get('request_id') or uuid.uuid4()),
                       gameplayer_id_list=[dict(player['gameplayer_id'])], training_index=slot - 1,
                       ability_id=sid,
                       item_list=[dict(item=dict(item_type='SKILL_TRAINING_SELECT', grade=0, effect=sid), present_num=1)])
        reply = player_operations.transact(conn, 'skill', request,
                                            lambda: player_operations.skill(conn, request))
        if (reply.get('skill_training_result') or {}).get('is_success') != 'YES':
            raise ValueError('Skill training failed, please retry')
        return dict(saved=True, player=_summary(_player(conn, req)),
                    message='Skill saved successfully!')
    if command == 'delete_skill':
        if match_running:
            raise ValueError('Please finish the current match before adjusting skills')
        player = _player(conn, req)
        slot = _integer(req.get('slot'), 'Slot', 1)
        skills = player_skills.learned_skill_ids(player)
        if slot < 1 or slot > len(skills):
            raise ValueError('Invalid skill slot')
        index = slot - 1
        request = dict(gameplayer_id=player['gameplayer_id'], delete_skill_index=index)
        player_operations.delete_skill(conn, request)
        conn.commit()
        return dict(saved=True, player=_summary(_player(conn, req)),
                    message='Skill removed successfully!')
    if command == 'get_player_skills':
        player = _player(conn, req)
        learned_ids = player_skills.learned_skill_ids(player)
        all_catalog = player_skills.catalog(player)
        slots = []
        for i in range(player_skills.MAX_ADDITIONAL_SKILLS):
            sid = learned_ids[i] if i < len(learned_ids) else player_skills.EMPTY_SKILL_ID
            sname = player_skills.SKILL_NAMES[sid] if (isinstance(sid, int) and 0 <= sid < len(player_skills.SKILL_NAMES)) else 'Empty'
            from skill_names import CHINESE_NAMES
            dname = CHINESE_NAMES.get(sid, sname.replace('_', ' ').title()) if sid != player_skills.EMPTY_SKILL_ID else 'Empty Slot'
            slots.append({
                'slot': i + 1,
                'skill_id': sid,
                'is_empty': (sid == player_skills.EMPTY_SKILL_ID),
                'name': dname,
                'native_name': sname
            })
        return dict(
            id=player['gameplayer_id']['id'],
            serial=player['gameplayer_id']['serial'],
            max_slots=player_skills.MAX_ADDITIONAL_SKILLS,
            learned_count=len([s for s in learned_ids if s != player_skills.EMPTY_SKILL_ID]),
            slots=slots,
            catalog=all_catalog
        )
    if command == 'set_player_skills':
        if match_running:
            raise ValueError('Please finish the current match before adjusting skills')
        player = _player(conn, req)
        new_skills = req.get('skills') or []
        cleaned = []
        for s in new_skills[:player_skills.MAX_ADDITIONAL_SKILLS]:
            try:
                s_int = int(s)
                if s_int in player_skills.SELECTABLE_SKILL_IDS and s_int not in cleaned:
                    cleaned.append(s_int)
            except (ValueError, TypeError):
                continue
        player['additional_skill_id'] = cleaned
        player.pop('additional_skill', None)
        player['is_skill_added'] = 'YES' if cleaned else 'NO'
        player_operations.persist(conn, player)
        conn.commit()
        return dict(saved=True, player=_summary(_player(conn, req)), message='Player skills updated successfully!')
    if command == 'reset_progression':
        if match_running:
            raise ValueError('请先结束当前比赛，再重置加点')
        player = _player(conn, req)
        result = player_operations.reset_progression(conn, player['gameplayer_id'],
            request_id='panel-' + str(req.get('request_id') or uuid.uuid4()),
            user_id=int(store.get_meta(conn, 'user_id', '0')))
        return dict(saved=True, progression=result, player=_summary(_player(conn, req)),
                    message='加点已重置，当前手动/自动模式保持不变。重新打开游戏加点页面后可分配。')
    if command == 'training_mode':
        result = training_settings.handle(conn, {'msgid': 'CMD_SET_MYCLUB_CAREERPLAN_ALLOCATE_TYPE',
                                                'rqid': 'panel-' + str(uuid.uuid4()),
                                                'careerplan_allocate_type': req.get('mode')})
        if result.get('result') != 'NOERR':
            raise ValueError('加点模式无效')
        return dict(mode=training_settings.get(conn))
    if command == 'playstyles':
        return dict(playstyles=[dict(id=k, name=v['name'], desc=v['desc']) for k, v in sorted(PLAYSTYLES.items())])
    if command == 'edit_player':
        if match_running:
            raise ValueError('Please finish the current match before editing players')
        player = _player(conn, req)
        ps = req.get('play_style')
        cap = req.get('level_limit') or req.get('max_level')
        instant = bool(req.get('instant_max', False))
        lv = req.get('level')
        updated = update_player_specs(player, play_style=ps, level_limit=cap, target_level=lv, instant_max=instant)
        player_operations.persist(conn, updated)
        conn.commit()
        return dict(saved=True, player=_summary(updated), message='Player updated successfully!')
    if command == 'batch_max_level':
        if match_running:
            raise ValueError('Please finish the current match before updating players')
        boost_cap = req.get('boost_cap')
        cursor = conn.cursor()
        rows = cursor.execute("SELECT id, serial, json FROM gameplayers").fetchall()
        updated_count = 0
        for pid, ser, jstr in rows:
            p = json.loads(jstr)
            cap = int(boost_cap) if boost_cap else p.get('level_info', {}).get('level_limit', 1)
            up = update_player_specs(p, level_limit=cap, instant_max=True)
            cursor.execute("UPDATE gameplayers SET json=? WHERE id=? AND serial=?",
                           (json.dumps(up, ensure_ascii=False), pid, ser))
            updated_count += 1
        conn.commit()
        return dict(saved=True, count=updated_count, message=f'Successfully maxed out {updated_count} players!')
    if command == 'get_progression':
        player = _player(conn, req)
        key = (player['gameplayer_id']['id'], player['gameplayer_id']['serial'])
        prev_spent = store.careerplan_counts(conn, *key)
        budget = int((player.get('level_info') or {}).get('customize_point') or 0) + sum(prev_spent.values())
        available = int((player.get('level_info') or {}).get('customize_point') or 0)
        base = list(player.get('_careerplan_base_parameters') or store.wire_player(player)['parameters'])
        current = list(store.wire_player(player)['parameters'])
        pos = int(base[0])
        import native_overall
        ovr = native_overall.rating(current, pos)
        upgrades = {g: points_to_upgrades(pts) for g, pts in prev_spent.items()}
        is_gk = (pos == 0)
        groups = ["GK1", "GK2", "GK3", "AERIAL", "STRENGTH"] if is_gk else ["SHOOT", "PASS", "DRIBLE", "QUICKNESS", "STRENGTH", "AERIAL", "DEFENCE"]
        groups_data = []
        for g in groups:
            u = upgrades.get(g, 0)
            spent = prev_spent.get(g, 0)
            next_cost = u // 4 + 1
            meta = PROGRESSION_GROUPS.get(g, {"name": g, "icon": "⭐", "stats": ""})
            groups_data.append({
                "group": g,
                "name": meta["name"],
                "icon": meta["icon"],
                "stats": meta["stats"],
                "upgrades": u,
                "spent": spent,
                "next_cost": next_cost
            })
        return dict(
            id=key[0], serial=key[1], budget=budget, available=available,
            spent=sum(prev_spent.values()), overall=ovr, position=POSITION_NAMES.get(pos, "UNK"),
            is_gk=is_gk, groups=groups_data
        )
    if command == 'auto_allocate':
        if match_running:
            raise ValueError('Please finish the current match before allocating points')
        player = _player(conn, req)
        key = (player['gameplayer_id']['id'], player['gameplayer_id']['serial'])
        prev_spent = store.careerplan_counts(conn, *key)
        budget = int((player.get('level_info') or {}).get('customize_point') or 0) + sum(prev_spent.values())
        base = list(player.get('_careerplan_base_parameters') or store.wire_player(player)['parameters'])
        pos = int(base[0])
        import recommended_allocation, native_overall
        developed, spent = recommended_allocation.apply_to_parameters(base, pos, budget)
        current = list(store.wire_player(player)['parameters'])
        for index in player_operations.ABILITY_INDICES:
            current[index] = developed[index]
        player['_careerplan_base_parameters'] = base
        player['parameters'] = current
        player.setdefault('level_info', {})['customize_point'] = budget - sum(spent.values())
        conn.execute('DELETE FROM careerplan WHERE id=? AND serial=?', key)
        for group, points in spent.items():
            if points:
                store.record_careerplan(conn, *key, group, points)
        player_operations.persist(conn, player)
        conn.commit()
        ovr = native_overall.rating(current, pos)
        return dict(saved=True, overall=ovr, spent=spent, available=budget - sum(spent.values()),
                    message=f'Auto-allocation successful! Projected OVR: {ovr}')
    if command == 'allocate_stats':
        if match_running:
            raise ValueError('Please finish the current match before allocating points')
        player = _player(conn, req)
        key = (player['gameplayer_id']['id'], player['gameplayer_id']['serial'])
        prev_spent = store.careerplan_counts(conn, *key)
        budget = int((player.get('level_info') or {}).get('customize_point') or 0) + sum(prev_spent.values())
        base = list(player.get('_careerplan_base_parameters') or store.wire_player(player)['parameters'])
        pos = int(base[0])
        upgrades = req.get('upgrades') or {}
        import recommended_allocation, native_overall
        total_cost = sum(recommended_allocation.cost(int(u)) for u in upgrades.values())
        if total_cost > budget:
            raise ValueError(f'Total points needed ({total_cost}) exceeds budget ({budget})')
        current = list(base)
        spent_dict = {}
        for group, u in upgrades.items():
            u = max(0, int(u))
            if u > 0 and group in player_operations.AUTO_GROUP_INDICES:
                spent_dict[group] = recommended_allocation.cost(u)
                for idx in player_operations.AUTO_GROUP_INDICES[group]:
                    current[idx] = min(127, base[idx] + u)
        player['_careerplan_base_parameters'] = base
        player['parameters'] = current
        player.setdefault('level_info', {})['customize_point'] = budget - total_cost
        conn.execute('DELETE FROM careerplan WHERE id=? AND serial=?', key)
        for group, pts in spent_dict.items():
            store.record_careerplan(conn, *key, group, pts)
        player_operations.persist(conn, player)
        conn.commit()
        ovr = native_overall.rating(current, pos)
        return dict(saved=True, overall=ovr, spent=spent_dict, available=budget - total_cost,
                    message=f'Stat allocation saved! Current OVR: {ovr}')
    if command == 'batch_auto_allocate':
        if match_running:
            raise ValueError('Please finish the current match before allocating points')
        import recommended_allocation, native_overall
        cursor = conn.cursor()
        rows = cursor.execute("SELECT id, serial, json FROM gameplayers").fetchall()
        count = 0
        for pid, ser, jstr in rows:
            p = json.loads(jstr)
            key = (pid, ser)
            prev_spent = store.careerplan_counts(conn, *key)
            budget = int((p.get('level_info') or {}).get('customize_point') or 0) + sum(prev_spent.values())
            base = list(p.get('_careerplan_base_parameters') or store.wire_player(p)['parameters'])
            pos = int(base[0])
            developed, spent = recommended_allocation.apply_to_parameters(base, pos, budget)
            current = list(store.wire_player(p)['parameters'])
            for index in player_operations.ABILITY_INDICES:
                current[index] = developed[index]
            p['_careerplan_base_parameters'] = base
            p['parameters'] = current
            p.setdefault('level_info', {})['customize_point'] = budget - sum(spent.values())
            cursor.execute('DELETE FROM careerplan WHERE id=? AND serial=?', key)
            for group, points in spent.items():
                if points:
                    store.record_careerplan(conn, *key, group, points)
            cursor.execute("UPDATE gameplayers SET json=? WHERE id=? AND serial=?",
                           (json.dumps(p, ensure_ascii=False), pid, ser))
            count += 1
        conn.commit()
        return dict(saved=True, count=count, message=f'Successfully auto-allocated {count} players to peak OVR!')
    raise ValueError('Unsupported setting command')


def dispatch(command, request_json='{}'):
    try:
        import embedded_gateway
        logic = getattr(embedded_gateway, '_logic', None)
        if logic is None:
            raise ValueError('本地游戏服务尚未就绪，请进入游戏后重试')
        request = json.loads(str(request_json))
        if not isinstance(request, dict):
            raise ValueError('无效设置请求')
        result = handle(logic.conn, str(command), request,
                        match_running=bool(getattr(logic, 'session_match_running', False)))
        return json.dumps(dict(ok=True, data=result), ensure_ascii=False)
    except Exception as exc:
        return json.dumps(dict(ok=False, error=str(exc)), ensure_ascii=False)
