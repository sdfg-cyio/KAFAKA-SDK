import random
import re
from collections import Counter
from functools import lru_cache

import audit
import card_db
import decks
import effects
import offline


COMMANDERS = (
    ('avatar_grey_wolf', 'britain_stranglehold', (
        '蒙哥马利', '斯普鲁恩斯', '尼米兹', '布拉德利', '亚历山大',
        '华西列夫斯基', '沙波什尼科夫', '奥金莱克', '巴多格里奥', '斯利姆')),
    ('avatar_black_beret', 'britain_air', (
        '巴顿', '哈尔西', '麦克阿瑟', '隆美尔', '山本五十六',
        '小泽治三郎', '山口多闻', '哈里斯', '李梅', '陈纳德')),
    ('avatar_monty', 'britain_buffs', (
        '朱可夫', '科涅夫', '罗科索夫斯基', '曼施坦因', '瓦图京',
        '马利诺夫斯基', '托尔布欣', '梅列茨科夫', '安德斯', '勒克莱尔')),
    ('avatar_rosie', 'usa_ramp', (
        '艾森豪威尔', '马歇尔', '艾伦·布鲁克', '庞德', '阿诺德',
        '史迪威', '魏德迈', '坎宁安', '邓尼茨', '雷德尔')),
    ('avatar_feldgrau', 'germany_alpine', (
        '古德里安', '霍特', '克莱斯特', '莫德尔', '里巴尔科',
        '卡图科夫', '切尔尼亚霍夫斯基', '马切克', '山下奉文', '戴高乐')),
    ('avatar_land_girl', 'britain_commonwealth', (
        '曼纳海姆', '崔可夫', '彼得罗夫', '戈沃罗夫', '魏刚',
        '道丁', '凯塞林', '栗林忠道', '梅塞', '西拉斯沃')),
)
IDENTITIES = tuple(
    (name, avatar, profile)
    for avatar, profile, names in COMMANDERS for name in names
)
DEPENDENT = re.compile(r'\b(alpine|convert|converted|research|resistance|navy|salvaged|exile|meteor|forecast|weather|veteran|intel|pincer|develop|bond)\b', re.I)
REMOVAL = re.compile(r'\b(destroy|retreat|suppress|pin|deal \d+ damage)\b', re.I)
CURVE = (1,)*4 + (2,)*7 + (3,)*8 + (4,)*7 + (5,)*6 + (6,)*4 + (7,)*3
RISK = re.compile(r'destroy (another |a |all )?(random )?friendly|enemy gains|your opponent draws|destroy this unit|your hq takes', re.I)
IMPACT = re.compile(r'deployment: (?:deal|destroy|draw|remove|suppress)|draw (?:a|2|two) cards?|double damage', re.I)


@lru_cache(None)
def pool(nation):
    run = dict(main=nation, ally=None, cards=[])
    eligible = []
    for name, info in card_db.DB.items():
        if not offline._draft_remaining(run, name) or not audit.modeled(name):
            continue
        if info['type'] == 'countermeasure' or DEPENDENT.search(info['text']) or 'research' in name:
            continue
        if not card_db.is_unit(name) and not effects.hook(name, 'play'):
            continue
        eligible.append(name)
    return tuple(eligible)


LEVELS = {
    'easy': (-.6, 4.5, .18), 'normal': (1.1, 3, .08),
    'veteran': (1.45, 2.8, .04), 'elite': (1.85, 2.5, 0), 'hell': (2.25, 2.2, 0),
}
STYLE = {
    'britain_stranglehold': ('threat', 'en_hq'), 'britain_air': ('en_hq', 'my_hq'),
    'britain_buffs': ('front', 'threat'), 'usa_ramp': ('board', 'front'),
    'germany_alpine': ('front', 'board'), 'britain_commonwealth': ('my_hq', 'en_hq'),
}


def build(main, ally, rng, level='normal'):
    quality, noise, _ = LEVELS[level]
    candidates = pool(main) + pool(ally)
    counts = Counter()
    cards = []
    slots = list(CURVE)
    rng.shuffle(slots)
    unit_count = ally_count = removal_count = 0
    for index, cost in enumerate(slots):
        want_unit = unit_count < (index + 1) * .73
        choices = []
        for name in candidates:
            info = card_db.DB[name]
            foreign = info['faction'] == ally
            if (foreign and ally_count >= 12) or counts[name] >= card_db.max_copies(name):
                continue
            unit = card_db.is_unit(name)
            score = 3 * (unit == want_unit) - 1.65 * abs(cost - min(7, info['kredits']))
            score += 1.8 * (foreign and ally_count < (index + 1) * .21)
            score += quality * {'Elite': 1, 'Special': .55}.get(info['rarity'], 0) - counts[name] * .65
            if RISK.search(info['text']):
                score -= 3
            if IMPACT.search(info['text']):
                score += 1.25
            if unit:
                score += .33 * (info['attack'] + info['defense'] - 2 * info['kredits'])
                score += .65 * len(info['attrs'] & {'blitz', 'guard', 'shock', 'fury', 'ambush'})
                score -= .7 * info['op']
                score += .85 * (info['type'] in ('tank', 'artillery', 'bomber'))
            elif REMOVAL.search(info['text']):
                score += 2.5 if removal_count < 7 else .6
                if 'enemy unit' in info['text'].lower():
                    score += 1.2
            choices.append((score + rng.uniform(0, noise), name))
        if not choices:
            raise ValueError('insufficient draft pool: ' + main)
        name = max(choices)[1]
        cards.append(name)
        counts[name] += 1
        unit_count += card_db.is_unit(name)
        ally_count += card_db.DB[name]['faction'] == ally
        removal_count += int(not card_db.is_unit(name) and bool(REMOVAL.search(card_db.DB[name]['text'])))
    return cards


class DraftPlan(decks.Generic):
    NAME = 'draft'

    def __init__(self, seed, main=None, ally=None, level='normal'):
        rng = random.Random(seed)
        self.MAIN = main or rng.choice(list(offline._DRAFT_HQ))
        allies = list(offline._DRAFT_HQ) + ['Italy', 'Finland', 'France', 'Poland']
        self.ALLY = ally or rng.choice([nation for nation in allies if nation != self.MAIN and pool(nation)])
        self.HQ = offline._DRAFT_HQ[self.MAIN]
        self.COMMANDER, self.AVATAR, self.PROFILE = rng.choice(IDENTITIES)
        self.CARDS = build(self.MAIN, self.ALLY, rng, level)
        self.CORE = [name for name in self.CARDS if card_db.is_unit(name)]
        self.W = dict(self.W, board=1.25, front=1.65, en_hq=1.05)
        preference, blind_spot = STYLE[self.PROFILE]
        self.W[preference] *= 1.08
        self.W[blind_spot] *= 1 - LEVELS[level][2]

    @staticmethod
    def keep(name, cost):
        return cost <= 3 and (card_db.is_unit(name) or bool(REMOVAL.search(card_db.DB[name]['text'])))
