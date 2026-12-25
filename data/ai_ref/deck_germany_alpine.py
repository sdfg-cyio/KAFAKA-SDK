# 打法：德国 + 意大利 山地流（指挥部 维莱博卡日）
# 思路（2026-11-12 与用户讨论）：山地单位越铺越大。1~2 费山地（第 3/2 山地团、95 工兵、141、山地人营）开局铺场，
# 第 13 团（每个新山地单位进场 +1+1）和第 139 团（每个新山地单位进场打敌方总部 2 点）是两台引擎，
# 山地攻势一张拉 3 个山地单位进支援线、包围复制一个前线单位，都是一次触发多次；
# 75/13 山炮让山地单位先动后打，闪电战收割，帝国银行攒一个大回合，提尔皮茨/进攻殖民地/彗星补伤害。
# 卡牌效果在 cards_germany.py / cards_italy.py（山地词条本身在 effects.on_enter）；这里只放这套卡组的用法和估值
import sim_rules as R

NAME = 'germany_alpine'
DECK_CODE = '%%17|2S3d3N3Yu0;2Y2Z373M5njijMnAnyzd;5etr;5hnx'
HQ = 'card_location_villers_bocage'   # 取自德芬车（德国卡组已有的指挥部，无特效）
TITLE = '德意山地'
COMMANDER = '明日香'                  # 用户指定
AVATAR = 'avatar_feldgrau'           # 头像我选的：德军灰（普通步兵向）
MAIN, ALLY = 'Germany', 'italy'
ARCHETYPE = 'midrange'

# 中速滚雪球：前线和自己总部都看，打脸靠引擎自己烧
W = {'my_hq': 1.0, 'en_hq': 1.1, 'threat': 1.0, 'front': 2.0, 'board': 1.0}
SLOT_R, SLOT_V = 8, 1.0
BANK_V = 0.5              # 帝国银行：下回合多的 1 点指挥点值多少分（cards_germany._reichsbank 读）
DANGER_DMG = 7

E_, U_ = 'card_event_', 'card_unit_'
ALPINE_ENGINES = (U_ + '13_gebirgsjager', U_ + '139_gebirgsjager')
BLUE = U_ + 'blue_legion'
EPHEMERAL = {U_ + 'comet'}       # 回合结束回手：场上不计价值，留在手里照常估


def _e(side):
    return 'left' if side == 'right' else 'right'


def eval_extra(sim, ctx):
    """彗星回合结束回手，所以场上不计价值（EPHEMERAL）；但它战死就永久没了。
    活着的彗星按“回手后的留牌价值”计，战死这份就丢了，AI 才不会拿它去换"""
    me = sim.me
    # 每回合都能再部署一次，所以战死丢的是后面每一回合的份：按剩余回合数折算（最多算 3 回合）
    return sum(hold(sim, u, ctx) * _r(ctx, 3) for u in sim.units(me) if u.name in EPHEMERAL)


def _r(ctx, n=4):
    return min(ctx.get('R', 6), n)


def danger(ctx):
    return ctx.get('T', 0) >= DANGER_DMG or ctx.get('T', 0) >= ctx.get('H', 20)


def _alpine(sim, side, u=None):
    return [x for x in sim.units(side) if getattr(x, 'alpine', False) and x is not u]


def _alpine_in_hand(sim, side):
    """手里还能打出的山地单位数（费用够的）：引擎在场时，每个都是一次触发"""
    my = sim.side[side]
    return sum(1 for h in my['hand'] if h.type not in ('order',) and h.cost is not None
               and h.cost <= my['kredits'] and 'alpine' in (_attrs(h.name)))


def _attrs(name):
    import card_db
    return (card_db.get(name) or {}).get('attrs') or ()


def _engines(sim, side):
    return [x for x in sim.units(side) if x.name in ALPINE_ENGINES]


def _hand_diff(sim, side):
    """敌方手牌数 - 我方手牌数（不含正要打出的这张）"""
    return len(sim.side[_e(side)]['hand']) - (len(sim.side[side]['hand']) - 1)


def _support_room(sim, side):
    return R.SUPPORT_MAX - len(sim.side[side]['support']) - (sim.extra_sup if side == sim.me else 0)


HOLD = {
    E_ + 'enigma': 3.0,                    # 手牌差 >= 2 才打（allow），差得越多越值
    E_ + 'blitzkrieg': 2.5,                # 只到回合结束：要能打出伤害才值
    E_ + 'attack_in_the_colonies': 2.5,
    E_ + 'tirpitz': 3.0,                   # 随时能打，敌方单位少时更合适（hold 里按场面调）
    E_ + 'stranglehold': 2.0,              # 越后期越值（hold 里随回合调）
    U_ + 'comet': 2.5,
}


def hold(sim, c, ctx):
    n = c.name
    my = sim.side[c.side]
    if n == E_ + 'mountain_offense':
        # 3 个山地单位直接进支援线：每个都触发在场的 13/139。没有引擎、没有空位就留着
        room = min(3, _support_room(sim, c.side))
        eng = _engines(sim, c.side)
        return 2.0 + (1.5 * room * len(eng) if eng else 0.0) if room >= 2 else 4.0
    if n == E_ + 'encirclement':
        return 2.5                          # 复制谁由 allow_option 限定（引擎优先）
    if n == E_ + 'reichsbank':
        # 下回合 +5 指挥点但不能下指令：手里的单位够多才值，指令越多越不值
        orders = sum(1 for h in my['hand'] if h is not c and h.type == 'order')
        return 1.0 if orders >= 2 else 2.0
    if n == E_ + 'stranglehold':
        return 1.0 + 0.4 * min(8, my['max_kredits'])      # 前期不下：槽越多越值（对方大回合才有东西可截）
    if n == E_ + 'tirpitz':
        enemy = len(sim.units(_e(c.side)))
        v = 3.0 + (1.0 if enemy <= 2 else 0.0) + (2.0 if sim.side[_e(c.side)]['hq'].df <= 8 else 0.0)
        # “对方下回合不能部署”：敌方手里有牌时，打出去就是白赚一回合，留着的价值相应下降（模拟器不跟踪这个效果，在这里折算）
        if sim.side[_e(c.side)]['hand']:
            v -= 3.0
        # 指挥点用不完还留着它，等于白白浪费：花得起就别再按“留着有用”估
        if my['kredits'] >= (c.cost or 0):
            v -= 1.5
        return max(0.5, v)
    h = HOLD.get(n)
    if h is not None:
        return h(sim, c, ctx) if callable(h) else h
    if c.type == 'order':
        return 0.3 * (c.cost or 0)
    v = 0.5 * (c.atk or 0) + 0.5 * (c.df or 0) + (1.0 if c.guard else 0) + (c.armor or 0) + _persist(sim, c, ctx)
    return 0.5 * v


def persist(sim, u, ctx):
    return _persist(sim, u, ctx)


def _persist(sim, u, ctx):
    n = u.name
    if n == ALPINE_ENGINES[0]:               # 13 团：手里每有一个山地单位就是一次 +1+1
        return 0.6 * _r(ctx, 4) * 2          # 固定值：不能按手牌里山地数算，出一张山地牌手牌数就少一张，反而扣分、AI 不肯出牌
    if n == ALPINE_ENGINES[1]:               # 139 团：每个新山地单位进场打总部 2 点
        return 1.0 * _r(ctx, 4) * 2
    if n == U_ + 'gebirger_pionier_95':
        return 0.8 * _r(ctx, 4)              # 每回合多 1 指挥点
    if n == U_ + '158_nachschub':
        return 0.8 * _r(ctx, 4)              # 每回合杀一个敌方单位就 +2 指挥点
    if n == BLUE:
        return 0.6 * _r(ctx, 4) * max(1, min(3, len(sim.units(u.side)) - 1))
    if n == U_ + 'obice_da_75_13':
        return 0.6 * _r(ctx, 3) * min(4, len(_alpine(sim, u.side)))   # 山地单位先动后打
    return 0.0


def allow(sim, c, ctx):
    n = c.name
    if n == E_ + 'enigma':
        return _hand_diff(sim, c.side) >= 2
    if n == E_ + 'mountain_offense':
        return _support_room(sim, c.side) >= 1
    if n == E_ + 'stranglehold':
        return sim.side[c.side]['max_kredits'] >= 6        # 前期不下
    if n == E_ + 'encirclement':
        return bool(sim.side[c.side]['front'])
    return True


def allow_option(sim, c, t, k, ctx):
    if c.name == E_ + 'encirclement':
        u = sim.find(t)
        # 只复制山地单位；有引擎时优先复制引擎（复制体进场本身又是一次触发）
        if u is None or not getattr(u, 'alpine', False):
            return False
        engines = [x for x in sim.side[c.side]['front'] if x.name in ALPINE_ENGINES]
        return u.name in ALPINE_ENGINES or not engines
    return True


def allow_attack(sim, u, t):
    if u.name == U_ + '158_nachschub':
        return _emergency_158(sim, u)
    return True


def allow_move(sim, u):
    if u.name == U_ + '158_nachschub':
        return _emergency_158(sim, u)
    return True


def _emergency_158(sim, u):
    """158 补给营 0 攻，平时留在支援线加费；紧急（总部要被打死）并且场上有蓝色军团时才参战（用户确认）"""
    ctx = sim.ctx or {}
    return danger(ctx) and any(x.name == BLUE for x in sim.units(u.side))


KEEP = {U_ + '3rd_alpini', U_ + '2nd_alpini', U_ + 'gebirger_pionier_95', U_ + '141_gebirgsjager',
        U_ + 'bergmann_battalion', U_ + '13_gebirgsjager', U_ + 'obice_da_75_13', U_ + '158_nachschub'}


def keep(name, cost):
    """起手调度：留 1~3 费山地单位和引擎"""
    return name in KEEP


# 难度加成（native/buffs.py）：OPENING = 老兵及以上的起手候选池；CORE = 地狱档手牌少时打印的核心牌
OPENING = [U_ + '3rd_alpini', U_ + '2nd_alpini', U_ + 'gebirger_pionier_95', U_ + '141_gebirgsjager',
           U_ + '13_gebirgsjager', U_ + 'bergmann_battalion']
CORE = [U_ + '13_gebirgsjager', U_ + '139_gebirgsjager', U_ + '3rd_alpini', U_ + '2nd_alpini']
