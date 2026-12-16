"""Place a controlled-first START reply on the native physical HOME/AWAY side.

Native requests list controlled players in player_list_home regardless of venue.
Native reply consumers apply squad_data_home/away to physical teams instead.
Call once after constructing the controlled squad and both teams' uniforms;
this changes no request identities, active-match sides, scores or statistics.
"""
import match_protocol


def place_controlled_start(response, controlled_side):
    side = match_protocol.side(controlled_side)
    if side == 'AWAY':
        for home, away in (('squad_data_home', 'squad_data_away'),
                           ('uniform_list_home', 'uniform_list_away')):
            response[home], response[away] = response.get(away), response.get(home)
    return response
