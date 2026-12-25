import effects
import sim_rules as rules
from sim import other, SUPPORT_MAX
from cards_britain import has_pincer

NAME = 'britain_air'
TITLE = '英日小飞机'
COMMANDER = '光辉'
AVATAR = 'avatar_black_beret'
MAIN, ALLY = 'Britain', 'japan'
HQ = 'card_location_crete_neutral'
DECK_CODE = '%%23|0h0j0m0wEBEwgFlrw7zo;0A1a5XFJFLjCv9;1O1ogwwb;07'
ARCHETYPE = 'rush'
MOVE_RANGED = ('fighter',)
W = {'my_hq': 0.95, 'en_hq': 1.35, 'threat': 1.1, 'front': 0.4, 'board': 1.0}
BURN_V = 1.4
ALBACORE_MISS_V = -3.5     # 青花鱼没有目标时白下：cards_britain 读
SUN_READY_V = 0.5          # 旭日东升：每多一架能出击的飞机加分，cards_japan 读

UNIT, ORDER = 'card_unit_', 'card_event_'
SWORD, GLAD, ALBA = UNIT + 'swordfish', UNIT + 'gladiator', UNIT + 'albacore'
PARA, MOTH, CLAUDE = UNIT + '2nd_para_c', UNIT + 'tiger_moth', UNIT + 'a5m4_claude'
MUSTANG, WELLINGTON = UNIT + 'raf_mustang', UNIT + 'short_wellington'
FINAL, CARRIER, SHADOW = ORDER + 'final_attack', ORDER + 'hms_illustrious', ORDER + 'shadow_scheme'
SUPPLY, SUN, CLOSE = ORDER + 'naval_supply_run', ORDER + 'out_of_the_sun', ORDER + 'close_air_support'
PATROL, EMPIRE, ROW = ORDER + 'sea_patrol', ORDER + 'the_empire', ORDER + 'battleship_row'
DAWN, GIRLS = ORDER + 'dawn_and_dusk', ORDER + 'the_land_girls'
PAIRS = {FINAL, CARRIER, SHADOW}
OPENING = [SWORD, GLAD, ALBA, FINAL, CARRIER, CLOSE]
CORE = [FINAL, CARRIER, SUPPLY, EMPIRE, PATROL, SUN]


def keep(name, cost):
    return name in {SWORD, GLAD, ALBA, FINAL, CARRIER, SHADOW}


def search_key(sim):
    return (sim.pincers, sim.supply_discards, sim.silenced,
            tuple((unit.id, unit.slot, unit.op, unit.pinned) for side in sim.side for unit in sim.units(side)))


def _air(sim):
    return [unit for unit in sim.units(sim.me) if unit.type in rules.AIR]


def _danger(ctx):
    return ctx['H'] <= ctx['T'] + 3


def allow_move(sim, unit):
    hand = sim.side[sim.me]['hand']
    room = SUPPORT_MAX - sim.sup_count()
    budget = sim.side[sim.me]['kredits'] - unit.op
    if unit.type != 'fighter' or room >= 2:
        return False
    return any((card.name in PAIRS or (room == 0 and (card.type in rules.UNIT_TYPES or card.name == DAWN)))
               and effects.cost(sim, card) <= budget for card in hand)


KEEP_DAMAGE_LINES = 2

def support_position(board, incoming):
    from sim import card_db
    cells = board['support'] + [board['hq']]
    cells.sort(key=lambda unit: unit.slot if unit.slot is not None else 99)
    if incoming.type not in rules.AIR:
        return len(cells)
    def kind(unit):
        if unit.type not in rules.AIR:
            return 0
        return 2 if (card_db.get(unit.name) or {}).get('faction') == 'Britain' else 1
    row = list(map(kind, cells))
    def rank(position):
        line = row[:position] + [kind(incoming)] + row[position:]
        coverage = [sum(bool(value) for value in line[max(0, index-1):index+2])
                    for index, value in enumerate(line) if value == 2]
        return max(coverage, default=0), sum(coverage), position
    return max(range(cells.index(board['hq']) + 1, len(cells) + 1), key=rank)


def allow(sim, card, ctx):
    name = card.name
    allies = sim.units(sim.me)
    room = SUPPORT_MAX - sim.sup_count()
    if name in PAIRS or name == DAWN:
        return room > 0
    if name == SUN:
        return any((unit.op or sim.sunny_played) and not unit.pinned
                   and sim.attacks.get(unit.id, 0) < (2 if unit.fury else 1)
                   and (unit.id not in sim.deployed or unit.blitz or unit.id in sim.free)
                   for unit in _air(sim))
    if name in (SUPPLY, MOTH):
        return bool(allies)
    if name == PARA:
        return bool(allies) or _danger(ctx)
    if name == ORDER + 'shelling':
        return bool(sim.units(other(sim.me)))
    return True


def allow_option(sim, card, target, choice, ctx):
    if card.name == ROW:
        return sim.find(target).side != sim.me
    return True


def hold(sim, card, ctx):
    name = card.name
    if name in PAIRS:
        return 0.4 if name == FINAL else 1.0
    if name == SUN:
        return 2.4 if sum(bool(unit.op) for unit in _air(sim)) < 2 else 0.55
    if name == SUPPLY:
        return 4.0 if len(sim.units(sim.me)) < 3 and not _danger(ctx) else 1.3
    if name == CLOSE:
        return 1.9 if not _danger(ctx) else 0.75
    if name == EMPIRE:
        return 3.2 if not _danger(ctx) else 1.0
    if name == PATROL:
        return 3.4 if sim.side[other(sim.me)]['hq'].df > 9 and effects.cost(sim, card) else 1.5
    if name == MUSTANG:
        return 1.6 + sum(0.85 for held in sim.side[sim.me]['hand'] if held.faction == 'Japan')
    if name == WELLINGTON:
        return 1.5 + max(0, 7 - card.cost) * 0.25
    if name == GIRLS:
        return 1.1 if len(sim.side[sim.me]['hand']) <= 4 else 2.3
    if name == ORDER + 'sincerely_yours':
        return 1.2 if ctx['H'] <= 13 else 4.8
    if name == ORDER + 'lend_lease':
        return 1.4 if len(sim.side[sim.me]['hand']) <= 4 else 4.5
    return {SWORD: 0.25, GLAD: 0.45, ALBA: 0.7, MOTH: 1.8, PARA: 2.1, ROW: 1.7,
            DAWN: 1.0, ORDER + 'monty': 1.4, ORDER + 'shelling': 2.8}.get(name, 0.6)


def persist(sim, unit, ctx):
    value = 0.0
    if unit.type in rules.AIR:
        value += 0.85 if unit.type == 'bomber' else 0.35
        if unit.type == 'bomber':
            value += 0.22 * max(0, unit.atk - 1)
        if unit.op == 0:
            value += 0.85
    if unit.id not in sim.silenced:
        if unit.id in sim.shadow_ids:
            value += 0.95
        if unit.name == CLAUDE:
            value += 0.45
        if has_pincer(sim, unit):
            value += 1.8 if unit.type == 'bomber' else 0.4
    return value


def eval_extra(sim, ctx):
    board = sim.side[sim.me]
    enemy = sim.side[other(sim.me)]
    planes = _air(sim)
    score = 0.55 * (ctx['E'] - enemy['hq'].df)
    if DAWN in sim.cm_names and sim.sup_count() < SUPPORT_MAX:
        score += 2.7 if enemy['hand'] else 1.25
    score -= 1.6 * min(sim.supply_discards, len(board['hand']))
    risks = []
    for foe in enemy['front']:
        if foe.pinned or foe.cant_attack or not foe.atk:
            continue
        at_risk = max((unit.atk for unit in planes if unit.df <= foe.atk and not unit.smoke), default=0)
        if at_risk:
            risks.append(min(1.8, 0.45 + 0.3 * at_risk) / (1 + 0.25 * (foe.op or 0)))
    score -= max(risks, default=0.0)
    if len(planes) >= 3 and enemy['max_kredits'] >= 4 and not _danger(ctx):
        reserve = any(card.name in PAIRS for card in board['hand'])
        exposed = [unit for unit in planes if unit.df <= 3]
        initial = ctx['initial_units']
        added = sum(unit.id not in initial for unit in exposed)
        score -= min(added, max(0, len(exposed) - 2)) * (0.7 if reserve else 1.4)
        if added and len(planes) == 4 and not reserve and enemy['hq'].df > 6:
            score -= 2.4
    return score
