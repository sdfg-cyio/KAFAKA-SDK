import sim_rules as rules
from sim import other
from effects import card, buff, hook, P, U


def expansion_options(sim, order):
    return [(0, 0)] if any(unit.faction == 'Japan' for unit in sim.side[order.side]['front']) else []


def signal(sim, source, dead):
    rules.damage(sim, sim.side[other(source.side)]['hq'], 1, source.side)


def grow(sim, source, target, damage):
    if damage > 0 and target.type == 'location' and target.side != source.side:
        buff(source, 1, 0, sim)


def swaps(sim, source):
    return [item.id for item in sim.side[source.side]['hand']
            if item.id != source.id and item.name != rules.UNKNOWN] or [0]


def recon(sim, source, target):
    hand = sim.side[source.side]['hand']
    chosen = next((item for item in hand if item.id == target), None)
    if chosen is not None:
        hand.remove(chosen)
        rules.add_deck(sim, source.side, 1)
        rules.draw(sim, source.side)


def salvage(sim, source, dead):
    if dead.df <= 0 and any(unit.atk > 0 for unit in sim.units(source.side)):
        rules.draw(sim, source.side)


def register_missing(name, **models):
    if not any(hook(name, event) is not None for event in models):
        card(name, **models)


register_missing(P + 'rising_sun', options=expansion_options, play=lambda sim, order, target, choice: rules.draw(sim, order.side, 2))
register_missing(U + '1st_signal_regiment', ally_destroyed=signal)
register_missing(U + 'type_93', aura=lambda sim, source, unit: (1, 0))
register_missing(U + 'type_97_te_ke', dealt=grow)
register_missing(U + '10th_recon', deploy_targets=swaps, deploy=recon)
register_missing(U + 'marder_iii_h', enemy_destroyed=salvage)
