"""Offline JPEGs in the game's original main-menu horizontal banner list."""
from __future__ import annotations
import functools
import hashlib
import json
from pathlib import Path
import club_store as store

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / 'outputs/reference/efootxi-home-assets.json'
HOME_COMMANDS = frozenset(('CMD_GET_MAINMENU_INFO', 'CMD_GET_MYCLUB_MAINMENU_INFO'))
ASSETS = ('efootxi-home-players.jpg', 'efootxi-home-coaches.jpg')
PUBLISH_LINKS = ('Telegram  https://t.me/efootxi',
                 'GitHub  https://github.com/maxlzyver/efootxi')


@functools.lru_cache(maxsize=1)
def assets():
    rows = json.loads(MANIFEST.read_text(encoding='utf8'))
    by_name = {row['file']: row for row in rows}
    if set(by_name) != set(ASSETS):
        raise ValueError('home carousel asset manifest does not match the offline banners')
    out = []
    for name in ASSETS:
        row = by_name[name]
        data = (ROOT / 'livedata' / name).read_bytes()
        if (not data.startswith(b'\xff\xd8\xff') or not data.endswith(b'\xff\xd9')
                or len(data) != row['bytes'] or hashlib.sha256(data).hexdigest() != row['sha256']
                or (row['width'], row['height']) != (1536, 420)
                or tuple(row.get('footer_links',[])) != PUBLISH_LINKS):
            raise ValueError('home carousel image is missing or changed: ' + name)
        out.append((name, row['sha256']))
    return tuple(out)


def apply(conn, mid, response):
    if mid not in HOME_COMMANDS or response.get('result') != 'NOERR':
        return response
    # Read the current committed pool ID. A later weekly pool can rotate its
    # ID without an APK change; never send players to a nonexistent old pack.
    try:
        newest = int(store.get_meta(conn, 'efootxi_newest_agent_id', '0'))
    except (ValueError, TypeError):
        return response
    if not 0 < newest < 2**31 or conn.execute('select 1 from agents where agent_id=?', (newest,)).fetchone() is None:
        return response
    try:
        verified = assets()
    except Exception:
        return response
    text = (
        ('本周特殊球员', '夸雷斯马、范德芬、库尔图瓦等新卡', '新卡可在「球员」查看，也可以前往本周卡池抽取。'),
        ('本周增能教练', '克洛普、齐沃、里卡多·罗德里格斯、槙野智章', '请在「主教练」中查看新教练；点击此处可查看本周新卡。'),
    )
    banners = []
    for (filename, digest), (title, description, note) in zip(verified, text):
        banners.append(dict(
            announcement_type='AGENT', entity_id=newest,
            # The runtime wrapper replaces this controlled local path with
            # the dynamically bound Java loopback listener. url is a movie
            # field in the captured schema, so it stays empty for these JPEGs.
            banner_file_name='/livedata/' + filename + '?rev=' + digest[:16],
            url='', title_text=title, description_text=description,
            note_text=note+'\nTelegram：https://t.me/efootxi\nGitHub：https://github.com/maxlzyver/efootxi',
            text_color_a=dict(color_r=255, color_g=255, color_b=255),
            text_color_b=dict(color_r=194, color_g=219, color_b=255),
            is_popup='NO', is_event_custom='NO', event_major_category='NONE',
            event_match_entry_type='NONE', event_ch_type='NONE',
            event_is_vs_user='NO', event_has_ranking='NO',
            start_time=0, end_time=2147483647, is_time_hidden='YES', reward=[]))
    response['banner_list'] = banners
    response['banner_control_setting'] = 'ON'
    response['is_news_popup'] = 'NO'
    return response
