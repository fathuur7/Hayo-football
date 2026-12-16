"""Argentina factory plans and a narrow correction of untouched V1.3 tactics."""
from __future__ import annotations
import copy
import json
import hashlib
import club_store as store
import native_overall
import player_identity
import player_parameters

COACH_ID = 17594065194415
TEAM_ID = 50
NATION_ID = 144
# Native TEAM_STYLE_POSSESSION registration at 0x76192b4..0x76192d0
# writes zero. PLAY_TEAM_STYLE_POSSESION is a different enum (50).
POSSESSION_STYLE = 0
STYLE_MARKER = 'efootxi_argentina_style_v2'
# Canonical plan from the published V1.3 APK (4f808ec0...), omitting only
# formation[].team_style. Any renamed/rearranged/customized plan is skipped.
V13_FACTORY_FINGERPRINTS = frozenset((
    'b57b838f3b5a96dcfce203f7c37b9a938fb62467e69cc5256ab492cbb27fd0aa',
))
# Slot order is native GK, CB, CB, RB, LB, DMF, CMF, CMF, RWF, LWF, CF,
# followed by twelve substitutes. Card selection never changes allocation.
MEMBERS = (
    ('达米安·马丁内斯', 0, 23), ('克里斯蒂安·罗梅罗', 1, 13),
    ('利桑德罗·马丁内斯', 1, 25), ('哈维尔·萨内蒂', 3, 4),
    ('马科斯·阿库尼亚', 2, 8), ('恩佐·费尔南德斯', 4, 24),
    ('罗德里戈·德保罗', 5, 7), ('亚历克西斯·麦卡利斯特', 5, 20),
    ('利昂内尔·梅西', 10, 10), ('安赫尔·迪马利亚', 9, 11),
    ('胡利安·阿尔瓦雷斯', 12, 9), ('纳乌尔·古兹曼', 0, 12),
    ('胡安·福伊特', 3, 2), ('尼古拉斯·塔利亚菲科', 2, 3),
    ('尼古拉斯·奥塔门迪', 1, 19), ('马丁·德米凯利斯', 1, 6),
    ('希奥瓦尼·洛塞尔索', 8, 16), ('蒂亚戈·阿尔马达', 8, 18),
    ('劳塔罗·马丁内斯', 12, 22), ('保罗·迪巴拉', 11, 21),
    ('尼古拉斯·冈萨雷斯', 10, 15), ('安赫尔·科雷亚', 10, 17),
    ('卢卡斯·奥坎波斯', 9, 5),
)


def install_seed(conn, *, fresh_seed=False, policy=None):
    if fresh_seed is not True or conn.in_transaction:
        raise ValueError('Argentina starter requires an isolated committed fresh seed')
    marker = 'efootxi_argentina_factory_v1'
    if store.get_meta(conn, marker, '') == '1':
        return {'already_applied': True}
    if not player_identity.enabled(conn):
        raise ValueError('owned identity migration must precede starter setup')
    policy = player_parameters.card_policy() if policy is None else policy
    names = {str(cid): value[0] for cid,value in policy['labels'].items()}
    grouped = {}
    for player in store.squad_candidates(conn):
        cid = str(player['gameplayer_id']['id'])
        if player.get('_nation_id') == NATION_ID and cid in names:
            grouped.setdefault(names[cid], []).append(player)
    selected, seen, report = [], set(), []
    for name, role, number in MEMBERS:
        choices = grouped.get(name, [])
        if not choices:
            raise ValueError('missing complete owned Argentina player: '+name)
        player = max(choices, key=lambda p:(native_overall.rating(p['parameters'],role),
                     p['level_info']['level'],p['gameplayer_id']['id'],-p['gameplayer_id']['serial']))
        ref = copy.deepcopy(player['gameplayer_id'])
        if (ref['id'],ref['serial']) in seen:
            raise ValueError('duplicate starter identity')
        seen.add((ref['id'],ref['serial']))
        selected.append({'gameplayer_id':ref, 'uniform_number':number})
        report.append(dict(name=name,card_id=str(ref['id']),serial=ref['serial'],
                           position=role,shirt=number,level=player['level_info']['level'],
                           native_neutral_overall=native_overall.rating(player['parameters'],role)))
    coach = next((c for c in store.coaches(conn) if c['coach_id']['id']==COACH_ID),None)
    if coach is None:
        raise ValueError('verified 45-year Scaloni version is missing')
    plans = store.squads(conn)
    if not plans:
        raise ValueError('factory seed has no native plan template')
    base={'base_team_id':TEAM_ID,'base_team_license':'LICENSED',
          'team_name':'Argentina','team_name_short':'ARG'}
    conn.execute('BEGIN IMMEDIATE')
    try:
        for plan in plans:
            plan['name']='阿根廷队套' if plan['squad_id']==1 else '阿根廷队套 '+str(plan['squad_id'])
            plan['base_team']=[dict(base)]
            data=plan['squad_data']
            data['player_list']=copy.deepcopy(selected)
            data['coach']=[{'coach_id':copy.deepcopy(coach['coach_id'])}]
            if 'coach' in plan:
                plan['coach']=copy.deepcopy(data['coach'])
            # Preserve the known native formation/tactics shapes and replace
            # only their player-dependent references.
            settings=data['squad_gameplan']['match_plan_settings']
            for formation in data['squad_gameplan']['formation']:
                formation['team_style'] = POSSESSION_STYLE
            settings['order']=list(range(23))+[255]*17
            settings['captain']=8
            settings['set_piece_taker']=[8]*len(settings['set_piece_taker'])
            player_identity.validate_squad(conn,data)
            store.save_squad(conn,plan)
        store.set_meta(conn,'base_team',json.dumps(base,ensure_ascii=False))
        store.set_meta(conn,'base_team_id',str(TEAM_ID))
        store.set_meta(conn,'main_squad_id','1')
        store.set_uniforms(conn,store.default_uniforms(TEAM_ID))
        store.set_meta(conn,marker,'1')
        store.set_meta(conn,STYLE_MARKER,'1')
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {'already_applied':False,'team_id':TEAM_ID,'coach_id':str(COACH_ID),
            'coach_age':coach['age'],'players':report,'plans':len(plans),
            'team_style':POSSESSION_STYLE,'team_style_name':'控球游戏'}


def plan_fingerprint(plan):
    normalized = copy.deepcopy(plan)
    for formation in normalized.get('squad_data', {}).get('squad_gameplan', {}).get('formation', []):
        formation.pop('team_style', None)
    raw = json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def migrate_default_style(conn):
    """Correct only an exact, otherwise untouched published factory plan once.

    Never reinstall a squad, reselect a coach, or touch owned-player rows.
    Mark customized saves as checked too, so later edits remain authoritative.
    """
    if conn.in_transaction:
        raise ValueError('finish transaction before default style correction')
    if store.get_meta(conn, STYLE_MARKER, '') == '1':
        return {'already_applied': True, 'updated_plans': 0}
    changed = 0
    conn.execute('BEGIN IMMEDIATE')
    try:
        if store.get_meta(conn, 'efootxi_argentina_factory_v1', '') == '1':
            for plan in store.squads(conn):
                if plan_fingerprint(plan) not in V13_FACTORY_FINGERPRINTS:
                    continue
                formations = plan['squad_data']['squad_gameplan']['formation']
                if not formations or any(f.get('team_style') != 2 for f in formations):
                    continue
                for formation in formations:
                    formation['team_style'] = POSSESSION_STYLE
                store.save_squad(conn, plan)
                changed += 1
        store.set_meta(conn, STYLE_MARKER, '1')
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {'already_applied': False, 'updated_plans': changed}
