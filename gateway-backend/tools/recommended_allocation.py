"""Native recommendation for newly developed cards; historical plan recognition.

The current path follows ARM64 11.1.0 raw 0x7b95394 and 0x7b972b0 in
libUE4.so SHA256 2cea0c85344d7d7f295aea1c2353621f02db78dbccd888a0a21a0508ac330659.
The position weights, integer priority/tie rules, four-upgrade price tiers,
and ability-99 re-evaluation were checked against those actual instructions.
Only new gifts/previews/explicit allocation operations use this path. Existing
saved development is not silently rewritten.

The legacy fitted template below is retained solely to recognize old saves.
It was learned from captured client allocations on 2026-10-15:
  * CMD_USE_MYCLUB_CAREERPLAN requests (the client computes the recommendation
    locally and sends the resulting distribution), and
  * the club's recorded careerplan rows for cards the account developed.

That template approximated the samples using fixed position bundles. It did
not reproduce native ties or changes after individual abilities reached 99,
which caused preset development to differ from the native recommendation.

Evidence samples (card id -> group upgrades):
  CF  89139630444046 QUICK 12 SHOOT 11 STR 8 DRI 4 AER 4 GK1 1     (budget 66)
  CF  88046292730790 QUICK 12 SHOOT 10 STR 8 DRI 4 AER 4           (62)
  CF  89138556678270 QUICK 12 SHOOT  9 STR 8 DRI 5 AER 4 DEF 1     (62)
  CF  88046292831745 QUICK 12 SHOOT  8 STR 8 DRI 4 AER 4           (56)
  RWF 89136409091415 DRI 12 QUICK 11 STR 8 SHOOT 4 PASS 4 AER 1    (66)
  SS  89138556575063 DRI 12 SHOOT 8 QUICK 8 STR 7 PASS 4           (62)
  CMF 89138019805599 PASS 12 DRI 8 STR 8 DEF 7 QUICK 4             (62)
  CB  88045755960770 STR 11 DEF 8 PASS 4 DRI 4 QUICK 4 AER 4 SHOOT 1 (50)
  GK  88045755829367 GK1 9 GK2 9 GK3 9 STR 4 AER 4 DRI 1           (54)
"""
from __future__ import annotations

from player_operations import AUTO_GROUP_INDICES

# group -> the parameter slots one upgrade raises (single source: player_operations)
GROUP_INDICES = AUTO_GROUP_INDICES

# position index -> (fixed bundle {group: upgrades}, primary groups in order)
LEGACY_RECOMMENDED = {
    12: ({"QUICKNESS": 12, "STRENGTH": 8, "DRIBLE": 4, "AERIAL": 4}, ["SHOOT"]),  # CF
    10: ({"DRIBLE": 12, "STRENGTH": 8, "SHOOT": 4, "PASS": 4}, ["QUICKNESS"]),   # RWF
    9:  ({"DRIBLE": 12, "STRENGTH": 8, "SHOOT": 4, "PASS": 4}, ["QUICKNESS"]),   # LWF (镜像 RWF, 有官方卡实证)
    11: ({"SHOOT": 8, "QUICKNESS": 8, "STRENGTH": 7, "PASS": 4}, ["DRIBLE"]),    # SS
    8:  ({"PASS": 8, "QUICKNESS": 8, "SHOOT": 4}, ["DRIBLE"]),                  # AMF
    5:  ({"DRIBLE": 8, "STRENGTH": 8, "DEFENCE": 7, "QUICKNESS": 4}, ["PASS"]),  # CMF
    6:  ({"PASS": 8, "DRIBLE": 8, "QUICKNESS": 8}, ["STRENGTH"]),                # LMF
    7:  ({"PASS": 8, "DRIBLE": 8, "QUICKNESS": 8}, ["STRENGTH"]),                # RMF (镜像 LMF, 依 LWF↔RWF 先例)
    4:  ({"STRENGTH": 8, "PASS": 4, "DRIBLE": 4, "QUICKNESS": 4, "AERIAL": 4}, ["DEFENCE"]),  # DMF
    1:  ({"DEFENCE": 8, "PASS": 4, "DRIBLE": 4, "QUICKNESS": 4, "AERIAL": 4}, ["STRENGTH"]),  # CB
    2:  ({"DEFENCE": 8, "QUICKNESS": 8, "DRIBLE": 4, "AERIAL": 4, "PASS": 4}, ["STRENGTH"]),  # LB
    3:  ({"DEFENCE": 8, "QUICKNESS": 8, "DRIBLE": 4, "AERIAL": 4}, ["STRENGTH"]),  # RB
    0:  ({"GK1": 9, "GK2": 9, "GK3": 9, "STRENGTH": 4, "AERIAL": 4}, []),        # GK
}
# Every position now has either an in-game capture or an official-account card.
# LWF = RWF's template (left/right mirror): verified by official-account card
# 89068226588798 (level 31, 60 points) whose own allocation - derived from the
# card's stats minus ZIRU's level-1 base for the same card id - is exactly
# {DRIBLE 12, QUICKNESS 9, STRENGTH 8, SHOOT 4, PASS 4, AERIAL 1}. RMF = LMF's
# mirror on the same precedent (no direct sample yet; either a capture or a
# mirrored official card would confirm it).
# Captures (2026-10-15, budgets = 2*(level-1) points):
#   RB 89138288138433 (62/64)  DEFENCE 12 QUICKNESS 12 DRIBLE 4 AERIAL 4 => STRENGTH, PASS fill
#   DMF 105716056708070 (56)   STRENGTH 8 PASS 4 DRIBLE 4 QUICKNESS 4 AERIAL 4 => DEFENCE, PASS fill
#   LB  (64)                   DEFENCE 12 QUICKNESS 12 DRIBLE 4 AERIAL 4 PASS 4 => STRENGTH
#   LMF (48)                   PASS 12 DRIBLE 12 QUICKNESS 12 => STRENGTH
#   AMF (58)                   PASS 12 QUICKNESS 12 SHOOT 4 => DRIBLE, STRENGTH fill
# The fitted template's last points were not exact native optimizer evidence.

GROUPS = ("SHOOT", "PASS", "DRIBLE", "QUICKNESS", "STRENGTH", "AERIAL",
          "DEFENCE", "GK1", "GK2", "GK3")


def price(upgrades_in_group: int) -> int:
    """Points for the next upgrade in a group (price rises every four)."""
    return upgrades_in_group // 4 + 1


def cost(upgrades_in_group: int) -> int:
    return sum(i // 4 + 1 for i in range(upgrades_in_group))


def legacy_recommended(position: int, budget: int) -> dict[str, int]:
    """The former fitted plan, used only for lossless historical recognition.

    Fixed bundle first (in table order), then one upgrade at a time cycling the
    primary groups, then any leftover point on the cheapest affordable upgrade.
    """
    spec = LEGACY_RECOMMENDED.get(int(position))
    if spec is None or budget <= 0:
        return {}
    bundle, primaries = spec
    counts = dict.fromkeys(GROUPS, 0)
    remaining = int(budget)

    def buy(group: str) -> bool:
        nonlocal remaining
        p = price(counts[group])
        if p > remaining:
            return False
        counts[group] += 1
        remaining -= p
        return True

    for group, n in bundle.items():
        while n and buy(group):
            n -= 1
    while primaries:
        bought = False
        for group in primaries:
            bought = buy(group) or bought
        if not bought:
            break
    while remaining:
        options = [g for g in GROUPS if price(counts[g]) <= remaining]
        if not options:
            break
        buy(min(options, key=lambda g: (price(counts[g]), GROUPS.index(g))))
    return {g: v for g, v in ((g, cost(counts[g])) for g in GROUPS) if v}


POLICY = 'native_recommendation_v2'
# raw 0x82a1ee4's native attribute -> owned parameter-slot table.
NATIVE_PARAMETER_ORDER = (14, 18, 17, 19, 21, 22, 20, 23, 27, 28, 34, 38, 37,
                          39, 35, 36, 40, 15, 24, 25, 26, 16, 29, 30, 31, 32,
                          45, 33, 41, 42)
# Extracted from relocated native tables raw 0x9926a90/0x9926af8 and executed
# through 0x7b972b0. Rows use the native GK/CB/LB/.../CF position order.
NATIVE_POSITION_WEIGHTS = (
    (0, 13, 0, 0, 27, 40, 0, 0, 0, 0, 13, 40, 53, 133, 80, 0, 0, 13, 0, 0, 0, 279, 226, 173, 173, 226, 0, 4, 0, 0),
    (14, 27, 14, 0, 41, 68, 27, 55, 14, 14, 136, 150, 27, 109, 204, 0, 68, 286, 191, 82, 14, 0, 0, 0, 0, 0, 0, 4, 0, 0),
    (61, 86, 61, 37, 61, 147, 24, 24, 24, 24, 220, 184, 24, 37, 98, 24, 196, 147, 86, 37, 24, 0, 0, 0, 0, 0, 0, 4, 0, 0),
    (61, 86, 61, 37, 61, 147, 24, 24, 24, 24, 220, 184, 24, 37, 98, 24, 196, 147, 86, 37, 24, 0, 0, 0, 0, 0, 0, 4, 0, 0),
    (61, 122, 37, 24, 122, 122, 37, 61, 12, 12, 61, 61, 49, 37, 122, 12, 196, 220, 122, 98, 24, 0, 0, 0, 0, 0, 0, 4, 0, 0),
    (98, 171, 98, 49, 208, 159, 73, 24, 12, 12, 61, 86, 73, 12, 49, 24, 196, 86, 86, 37, 24, 0, 0, 0, 0, 0, 0, 4, 0, 0),
    (98, 171, 122, 61, 135, 196, 86, 12, 24, 24, 196, 159, 24, 12, 24, 61, 147, 49, 24, 12, 24, 0, 0, 0, 0, 0, 0, 4, 0, 0),
    (98, 171, 110, 73, 135, 196, 86, 12, 24, 24, 196, 159, 24, 12, 24, 61, 147, 49, 24, 12, 24, 0, 0, 0, 0, 0, 0, 4, 0, 0),
    (171, 196, 122, 73, 196, 159, 184, 24, 12, 12, 98, 86, 73, 12, 24, 24, 86, 24, 24, 12, 24, 0, 0, 0, 0, 0, 0, 4, 0, 0),
    (159, 159, 159, 86, 73, 98, 159, 24, 12, 12, 220, 159, 61, 24, 37, 73, 49, 12, 12, 12, 24, 0, 0, 0, 0, 0, 0, 4, 0, 0),
    (159, 159, 159, 86, 73, 98, 159, 24, 12, 12, 220, 159, 61, 24, 37, 73, 49, 12, 12, 12, 24, 0, 0, 0, 0, 0, 0, 4, 0, 0),
    (173, 210, 123, 86, 99, 74, 284, 25, 12, 12, 86, 99, 99, 37, 37, 74, 49, 0, 12, 12, 12, 0, 0, 0, 0, 0, 0, 4, 0, 0),
    (210, 123, 62, 37, 37, 12, 358, 62, 12, 12, 99, 123, 123, 62, 86, 86, 37, 0, 12, 12, 12, 0, 0, 0, 0, 0, 0, 4, 0, 0),
)


def recommended(position: int, budget: int, *, parameters=None,
                ability_indices=None) -> dict[str, int]:
    """Return the native screen's spent points for a fresh allocation.

    The native evaluation copy stops raising attributes after they reach 99;
    this only affects category priorities. Final owned abilities still use
    the normal group upgrades and the native 7-bit parameter ceiling.
    """
    if type(position) is not int or not 0 <= position < len(NATIVE_POSITION_WEIGHTS):
        return {}
    if type(budget) is not int or budget < 0:
        raise ValueError('invalid recommendation point budget')
    if budget == 0:
        return {}
    groups = ability_indices or GROUP_INDICES
    values = list(parameters) if parameters is not None else [60] * 147
    if len(values) != 147 or any(type(values[i]) is not int or not 0 <= values[i] <= 127
                                 for indices in groups.values() for i in indices):
        raise ValueError('invalid recommendation base parameters')
    weights = dict(zip(NATIVE_PARAMETER_ORDER, NATIVE_POSITION_WEIGHTS[position]))

    def score(group):
        return 1000 * sum(weights.get(i, 0) for i in groups[group] if values[i] < 99)

    original = {group: score(group) for group in GROUPS}
    priorities = dict(original)
    counts = dict.fromkeys(GROUPS, 0)
    spent = dict.fromkeys(GROUPS, 0)
    remaining = budget
    while remaining:
        # Native uses strict unsigned comparisons; a tie keeps the earlier enum.
        group = max(GROUPS, key=priorities.__getitem__)
        next_price = price(counts[group])
        if next_price > remaining:
            priorities[group] = 0
            if not any(priorities.values()):
                break
            continue
        remaining -= next_price
        spent[group] += next_price
        counts[group] += 1
        crossed = False
        for index in groups[group]:
            if values[index] < 99:
                values[index] += 1
                crossed |= values[index] >= 99
        if crossed and original[group]:
            original[group] = score(group)
            priorities[group] = original[group] // price(counts[group])
        elif counts[group] % 4 == 0:
            priorities[group] = original[group] // price(counts[group])
    return {group: points for group, points in spent.items() if points}


def apply_to_parameters(base: list, position: int, budget: int,
                        ability_indices: dict | None = None, *, legacy=False) -> tuple[list, dict]:
    """Return (parameters with the recommended upgrades, points spent per group)."""
    ability_indices = ability_indices or GROUP_INDICES
    spent = (legacy_recommended(position, budget) if legacy else
             recommended(position, budget, parameters=base, ability_indices=ability_indices))
    params = list(base)
    for group, points in spent.items():
        n = 0
        while points >= price(n):
            n += 1
            points -= price(n - 1)
        for index in ability_indices[group]:
            params[index] = min(127, params[index] + n)
    return params, spent
