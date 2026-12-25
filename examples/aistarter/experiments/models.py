from effects import card


def guard(sim, unit, target):
    sim.side[unit.side]['hq'].df += 2


card('card_unit_aist__home_guard', deploy=guard)
