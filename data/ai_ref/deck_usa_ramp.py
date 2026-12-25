# 打法：美国 + 英国 加费控制（指挥部 华盛顿）
# 思路（2026-11 重置）：前期靠生产令/第 46 突击队/战争机器/第 332 工兵团/HX 175/美国军事研发跳费过牌并铺防线，
# 热带闪电师吃多次加槽收益（抽牌 -> 全体 +2+2 -> 升老兵 8/8），5 费游骑兵按场面选 0 行动费或 8/8 站场；
# 中后期用密苏里号、俄亥俄第 5、第 9 突击队+爆破、燃烧弹、轰炸机黑手党（>=9费开清全场2伤+开发轰炸机）、
# 战略轰炸、海战、海上入侵控场，靠 蚊式 B/F、加州第 2 步兵团、F7F 虎猫、B-29、曼哈顿计划与租借法案收尾。
# 这里只放“这套卡组看重什么”的数值；规则在 sim_rules.py，卡牌效果在 cards_*.py（引擎 effects.py）
NAME = 'usa_ramp'
DECK_CODE = '%%52|0jbCbEbicPDBDCfGjxoxpCpDtYv6vXyv;08czj1lgofsRyH;bKbPmU;'
HQ = 'card_location_washington_waw'
TITLE = '美英跳'                        # 卡组中文名（文档里用；对局里的套牌名仍是 AI-{NAME}）
COMMANDER = '生盐诺亚'                  # 对局里 AI 的玩家名
AVATAR = 'avatar_rosie'                 # 头像（游戏自带的 avatar_* 物品 id）：铆工罗茜
MAIN, ALLY = 'USA', 'britain'

# 评分权重：控制卡组，自保比打脸重要
W = {'my_hq': 1.2, 'en_hq': 0.85, 'threat': 1.3, 'front': 1.0, 'board': 1.0}
# 加槽估值：加费卡组对局拖得长，按 12 回合算，1 个指挥点值 1.5 分（第 1~2 回合的战争机器应优先于低费单位）
SLOT_R, SLOT_V = 12, 1.5
HOLD_FRAC = 0.5        # 手里的单位按“上场后价值”的这个比例算保留价值：早下只赚节奏，不是白赚整张牌

E_ = 'card_event_'
U_ = 'card_unit_'


def _r(ctx, n=5):
    return min(ctx.get('R', 6), n)


def _en(sim, side):
    return sim.units('left' if side == 'right' else 'right')


def _bomber_mafia_hold(sim, c, ctx):
    en = _en(sim, c.side)
    mkr = sim.side[c.side]['max_kredits']
    if mkr >= 9 and len(en) >= 2:
        return 1.2
    return 2.6 if en and mkr >= 7 else 1.8


# 手牌保留价值：打出这张牌的收益必须超过它，才会打。指令按“留着以后用”的价值估
HOLD = {
    E_ + 'the_war_machine': 0.0,
    E_ + 'in_hour_of_need': 0.0,
    E_ + 'war_bonds': 1.5,
    E_ + 'us_military_research': lambda sim, c, ctx: _chain(sim, c, ctx),
    E_ + 'expanded_us_research': lambda sim, c, ctx: _chain(sim, c, ctx),
    E_ + 'advanced_us_research': lambda sim, c, ctx: _chain(sim, c, ctx),
    E_ + 'depth_charges': 3.0,
    E_ + 'pressurized_cabin': lambda sim, c, ctx: 2.5 + (1.5 if _en(sim, c.side) else 0),
    E_ + 'penicillin': lambda sim, c, ctx: _rv().penicillin_v(sim, c.side, ctx),
    E_ + 'manhattan_project': lambda sim, c, ctx: _rv().manhattan_v(sim, c.side, ctx),
    E_ + 'production_order': 0.8,
    E_ + 'bomber_mafia': _bomber_mafia_hold,
    E_ + 'air_defense': lambda sim, c, ctx: 1.4 if any(u.atk for u in _en(sim, c.side)) else 3.2,
    E_ + 'for_freedom': 0.8,
    E_ + 'duress': 0.8,
    E_ + 'a_few_good_men': 1.2,
    E_ + 'convoy_175': 1.5,
    E_ + 'lend_lease': 2.2,
    E_ + 'uss_missouri': 3.0,
    E_ + 'firebomb': 2.2,
    E_ + 'strategic_bombing': 3.0,
    E_ + 'naval_battle': 4.0,
    E_ + 'seaborne_invasion': 3.5,
    E_ + 'blast': 0.6,
    E_ + 'production': 0.6,
    E_ + 'plan': 1.2,
    U_ + 'the_professionals': 1.0,
    U_ + 'b_29_super_fortress': 3.0,
    U_ + 'b_24_d': 2.2,
    U_ + 'b_24_j': 2.4,
    U_ + 'b_17': 2.8,
    U_ + 'b_17_f': 2.8,
}


DANGER_DMG = 7


def danger(ctx):
    return ctx.get('T', 0) >= DANGER_DMG or ctx.get('T', 0) >= ctx.get('H', 20)


def allow(sim, c, ctx):
    n = c.name
    if n == E_ + 'depth_charges':
        return danger(ctx)
    if n == E_ + 'air_defense':
        return any(u.atk and not u.pinned for u in _en(sim, c.side))
    if n == E_ + 'lend_lease':
        return len(sim.side[c.side]['hand']) <= 6
    return True


def allow_move(sim, u):
    if u.name == U_ + 'garrison' and (u.atk or 0) <= 0:
        return False
    return True


def allow_attack(sim, u, t):
    if u.name == U_ + 'garrison' and (u.atk or 0) <= 0:
        return False
    return True


def _pathfinder_can_kill(sim, side):
    e = 'left' if side == 'right' else 'right'
    dmg = 2 - sim.count(e, U_ + 'seahawk')
    return any(not u.covert and 0 < (u.df or 0) <= dmg for u in sim.units(e))


FREEDOM_MAX_OP = 2


def allow_option(sim, c, t, k, ctx):
    n = c.name
    if n == E_ + 'us_military_research':
        return k == (0 if danger(ctx) else 1)
    if n == E_ + 'expanded_us_research':
        return k == 1 or danger(ctx) or sim.side[c.side]['max_kredits'] < 8
    if n == E_ + 'advanced_us_research':
        need_pen = len(sim.side[c.side]['hand']) <= 3 or ctx.get('H', 20) <= 12
        if not need_pen and len(_en(sim, c.side)) >= 1:
            return k == 1
        return True
    if n == E_ + 'for_freedom':
        u = sim.find(t)
        return u is None or (u.op or 0) <= FREEDOM_MAX_OP
    return True


def _rv():
    import research_v
    return research_v


def _chain(sim, c, ctx):
    return _rv().chain_hold(sim, c, ctx, hold, allow_option)


def hold(sim, c, ctx):
    if c.name == U_ + '327th_pathfinders':
        base = HOLD_FRAC * (0.5 * (c.atk or 0) + 0.5 * (c.df or 0))
        return base + (0.0 if _pathfinder_can_kill(sim, c.side) else 5.0)
    if c.name == U_ + 'no_9_commando':
        has_fat = any((u.df or 0) >= 3 and not u.covert for u in _en(sim, c.side))
        return 0.8 if has_fat else 2.2
    h = HOLD.get(c.name)
    if h is not None:
        return h(sim, c, ctx) if callable(h) else h
    if c.type == 'order':
        return 0.3 * (c.cost or 0)
    v = 0.5 * (c.atk or 0) + 0.5 * (c.df or 0) + (1.0 if c.guard else 0) + (c.armor or 0) + persist(sim, c, ctx)
    if c.name == U_ + 'no_46_commando':
        v += 1.6
    elif c.name == U_ + '332nd_engineers':
        v += 2.0
    elif c.name == U_ + 'tropic_lightning':
        v += 2.5
    return HOLD_FRAC * v


def persist(sim, u, ctx):
    n = u.name
    en = [x for x in _en(sim, u.side) if x.atk]
    if n == U_ + 'tigercat':
        room = len(sim.side[u.side]['support']) < 4
        return 2.5 * min(ctx.get('R', 6), 3) * (1.0 if room else 0.2)
    if n == U_ + '2nd_california':
        return 2.0
    if n == U_ + 'tropic_lightning':
        cnt = getattr(sim, 'tropic_cnt', {}).get(u.id, 0)
        return max(0.0, (3 - cnt) * 1.2)
    if n == U_ + 'tropic_lightning_vet':
        return 2.5
    if n == U_ + 'mosquito_bomber':
        return 0.8
    if n == U_ + 'mosquito_fighter':
        return 0.8
    if n == U_ + 'm3a3_honey_desert':
        return 0.4 * _r(ctx)
    if n == U_ + 'garrison':
        return 0.3 * _r(ctx)
    if n == U_ + 'us_signal_corps':
        return 0.2 * _r(ctx) * max(1, len(en))
    if n == U_ + 'seahawk':
        bombers = any(x.type == 'bomber' for x in en)
        return 0.2 * _r(ctx) * max(1, len(en)) + (2.0 if bombers else 0)
    if n == U_ + 'm26_pershing' and u.loc == 'front':
        return 3.0
    if n == U_ + 'm18_hellcat':
        return 1.5 if any(x.type == 'tank' for x in en) else 0
    if getattr(u, 'vet', False) or n == U_ + '327th_pathfinders_vet':
        return 3.5
    return 0.0


KEEP = {E_ + 'production_order', U_ + 'no_46_commando', E_ + 'the_war_machine',
        U_ + '332nd_engineers', E_ + 'us_military_research', E_ + 'convoy_175'}


def keep(name, cost):
    return name in KEEP or (cost or 0) <= 2


OPENING = [E_ + 'production_order', U_ + 'no_46_commando', U_ + 'no_9_commando', E_ + 'the_war_machine',
           E_ + 'convoy_175', E_ + 'us_military_research', U_ + '332nd_engineers', U_ + 'fifth_ohio']
CORE = [U_ + 'b_29_super_fortress', E_ + 'us_military_research', E_ + 'war_bonds',
        U_ + 'tropic_lightning', U_ + 'tigercat']
