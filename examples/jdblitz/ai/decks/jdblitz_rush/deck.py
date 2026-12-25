W = {'my_hq': 0.8, 'en_hq': 1.55, 'threat': 0.85, 'front': 1.5, 'board': 1.0}
OPENING = ['card_unit_15th_cavalry_regiment', 'card_unit_type_97_te_ke',
           'card_unit_type94_tk', 'card_unit_211th_tokyo', 'card_unit_10th_recon']
CORE = ['card_event_rising_sun', 'card_unit_type_93', 'card_unit_ki_30_ann']


def keep(name, cost):
    return name in OPENING or name == 'card_unit_panzer_35_t'


def hold(sim, card, ctx):
    if card.name == 'card_event_rising_sun':
        return 0.4 if any(unit.faction == 'Japan' for unit in sim.side[card.side]['front']) else 1.6
    if card.name == 'card_unit_type_93':
        return 0.3 if sim.units(card.side) else 1.5
    if card.name in ('card_event_suppression_fire', 'card_event_ferocious_assault'):
        return 1.4
    if card.name == 'card_event_desperate_measures':
        return 2.6
    return 0.3 * (card.cost or 0)


def persist(sim, unit, ctx):
    if unit.name == 'card_unit_ki_30_ann':
        return 1.2
    if unit.name == 'card_unit_1st_signal_regiment':
        return 0.5 * min(3, len(sim.units(unit.side)) - 1)
    return 0.0
