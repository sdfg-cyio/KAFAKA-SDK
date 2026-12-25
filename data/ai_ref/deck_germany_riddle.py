from sim import other, FRONT_MAX, SUPPORT_MAX
from sim_rules import UNIT_TYPES, hand_room

NAME = 'germany_riddle'
TITLE = '德芬谜语'
COMMANDER = '伊蕾娜'
AVATAR = 'avatar_blitzmadel'
MAIN, ALLY = 'Germany', 'finland'
HQ = 'card_location_reykjavik_neutral'
DECK_CODE = '%%19|2Q31344zngoOu0;2U2ZeWeZf4nou1;nmoN;oDoQoX'
ARCHETYPE = 'midrange'
W = {'my_hq': 1.05, 'en_hq': 1.12, 'threat': 1.0, 'front': 1.45, 'board': 1.0}
STACK_COUNTERS = True
UNIT, EVENT = 'card_unit_', 'card_event_'
SCOUT, GREN, RHODES = UNIT+'15_aufklarungs', UNIT+'87_grenadier', UNIT+'sturm_brigade_rhodos'
LEO = UNIT+'railway_gun_leopold'
TALK, DEEP, HUNT, EUGEN = [EVENT+name for name in ('careless_talk', 'from_the_deep', 'sea_hunters', 'prinz_eugen')]
PLANS, STRIKE, BRIDGE = EVENT+'foiled_plans', EVENT+'lightning_strike', EVENT+'bridge_too_far'
TRAP, FIRE, SISU = EVENT+'cold_trap', EVENT+'friendly_fire_fin', EVENT+'sisu'
WHITE, ENIGMA, TIRPITZ = EVENT+'white_death', EVENT+'enigma', EVENT+'tirpitz'
NAVY, BISMARCK = EVENT+'kriegsmarine', EVENT+'bismarck'
DEPLOY = (TALK, DEEP, HUNT, EUGEN)
DEVELOP_POOL = DEPLOY + (PLANS, STRIKE, BRIDGE)
OPENING = [RHODES, SCOUT, GREN, TALK, DEEP, FIRE, PLANS]
CORE = [RHODES, GREN, SCOUT, HUNT, EUGEN, SISU, ENIGMA, NAVY, BISMARCK]


def keep(name, cost):
    return name in OPENING


def mulligan_keep():
    counts = {}

    def select(name, cost):
        counts[name] = counts.get(name, 0) + 1
        return keep(name, cost) and counts[name] <= (2 if name == RHODES else 1)
    return select


def pick_develop(state, side, candidates, planted):
    own = state['side'][side]
    enemy = state['side'][other(side)]
    early = enemy['max_kredits'] < 4
    values = {TALK: 4 if early else 1.6, DEEP: 3.6, HUNT: 4.2, EUGEN: 3.9,
              PLANS: 2.7, STRIKE: 3 if len(enemy['hand']) < 3 else 1.8,
              BRIDGE: 5 if enemy['front'] else 1.7}
    held = {card.name for card in own['hand']}
    budget = own['kredits'] - 2
    from sim import card_db

    def value(name):
        ready = card_db.get(name)['kredits'] <= budget
        overlap = name in DEPLOY and any(active in DEPLOY for active in planted)
        return values[name] + 1.3 * ready - 1.6 * (name in held) - 2.1 * overlap
    return max(candidates, key=value)


def search_key(sim):
    return sim.armed_order, sim.deploy_lock


def allow(sim, card, ctx):
    enemy = sim.side[other(sim.me)]
    if card.name == ENIGMA:
        count = len(enemy['hand']) - len(sim.side[sim.me]['hand']) - sim.hand_extra + 1
        if count <= 0 and hand_room(sim, sim.me) < 1 + getattr(sim, 'extra_draw', 0):
            return sim.deck_n.get(sim.me) != 0
        return count >= 2 or (count == 1 and ctx['H'] <= ctx['T'] + 3)
    if card.name in DEPLOY:
        return not sim.deploy_lock
    if card.name == BRIDGE:
        return len(sim.side[sim.me]['front']) < FRONT_MAX
    if card.name == LEO:
        return bool(sim.units(other(sim.me)))
    if card.name == NAVY:
        return bool(enemy['hand'])
    return True


def allow_move(sim, unit):
    if unit.name != GREN or unit.atk >= 4 or sim.sup_count() >= SUPPORT_MAX:
        return True
    return sim.side[other(sim.me)]['hq'].df <= unit.atk


def hold(sim, card, ctx):
    if card.counter:
        return 0.0
    if card.name == RHODES:
        return 1.1 + 0.63 * max(0, card.cost - 3)
    if card.name == NAVY:
        return 5.8 if len(sim.side[other(sim.me)]['hand']) < 5 else 1.7
    if card.name == SCOUT:
        return 0.1 if ctx['S'] <= 4 or len(sim.side[sim.me]['hand']) <= 3 else 0.6
    return {GREN: 0.7, LEO: 5.5, WHITE: 3.4, ENIGMA: 2.3,
            TIRPITZ: 3.6, BISMARCK: 5.4}.get(card.name, 0.6)


def persist(sim, unit, ctx):
    if unit.name == GREN and unit.id not in sim.silenced:
        return 1.8 if sim.armed_order else 0.85
    return 0.45 if unit.name == RHODES else 0.0


def eval_extra(sim, ctx):
    own = sim.side[sim.me]
    enemy = sim.side[other(sim.me)]
    foes = sim.units(other(sim.me))
    attackers = sorted((unit.atk for unit in foes if not unit.pinned and unit.atk > 0))
    growth = sum(1.15 for unit in sim.units(sim.me) if unit.name == GREN and unit.id not in sim.silenced)
    growth += sum(0.42 * min(2, card.cost) for card in own['hand'] if card.name == RHODES)
    score = 1.9 * sim.deploy_lock if enemy['hand'] else 0.0
    coverage = {}
    hint = 0.0
    attack_cover = sum(name in (FIRE, TRAP) for name in sim.armed_order)
    ranged = max((unit.atk for unit in enemy['support'] if not unit.pinned
                  and unit.type in ('fighter', 'bomber', 'artillery')), default=0)
    if ranged >= 4:
        if attack_cover or SISU in sim.armed_order:
            score += 1.35 if own['hq'].df <= 2 * ranged else 0.75
        if own['hq'].df <= 2 * ranged:
            score += 0.18 * max(0, ctx['E'] - enemy['hq'].df)
    for name in sim.armed_order:
        group = 'deploy' if name in DEPLOY else 'attack' if name in (TRAP, FIRE) else name
        index = coverage.get(group, 0)
        coverage[group] = index + 1
        if name in DEPLOY:
            if sim.deploy_lock:
                continue
            early = enemy['max_kredits'] < 4
            value = {TALK: 2.9 if early else 1.65, DEEP: 2.7, HUNT: 3.85, EUGEN: 3.55}[name]
            if index and name == TALK:
                value -= 0.45
            if index and not foes and not early:
                value *= 0.5
            if any(card.type in UNIT_TYPES for card in enemy['hand']):
                hint += 0.12
        elif name in (TRAP, FIRE):
            if index >= len(attackers):
                continue
            value = 1.1 + 0.8 * attackers[index]
            if name == TRAP:
                if sim.sup_count() >= SUPPORT_MAX and not own['front']:
                    continue
                value += 1.3 if all(unit.type not in ('artillery', 'bomber') for unit in foes) else -0.65
            elif len(foes) == 1:
                value += 1.5
        elif name == SISU:
            hits = attackers[attack_cover:]
            value = 0.7 + (1.45 * hits[index] if index < len(hits) else 0.0)
            if ctx['H'] <= ctx['T'] + 3:
                value += 2.1
        elif name == BRIDGE:
            value = 2.8 + sum(unit.atk * 0.65 for unit in enemy['front'])
            if len(own['front']) >= FRONT_MAX:
                value = -sum(unit.atk for unit in own['front'])
        elif name == PLANS:
            value = 0.7 + 0.27 * min(8, enemy['max_kredits'])
            if any(card.type == 'order' and not card.counter for card in enemy['hand']):
                hint += 0.12
        elif name == STRIKE:
            value = 1.85 if len(enemy['hand']) <= 3 else 1.35
            if enemy['hq'].df <= 4:
                value += 0.85
        else:
            value = 1.55 if len(enemy['hand']) <= 3 else 0.85
        if group == 'attack' or name == SISU:
            index = 0 if index < len(attackers) else index
        score += (value + min(3.6, growth)) * (0.31 ** index)
    return score + min(0.18, hint)
