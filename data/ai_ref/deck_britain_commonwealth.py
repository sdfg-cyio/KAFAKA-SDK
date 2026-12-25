# 打法：英国 + 美国 “英美跳邦”（英联邦 ramp 控制；指挥部 伦敦，无特效）
# 赢法同防火墙一家：攒到 12 槽下英联邦（我方总部 >= 30 时对敌方总部 20 点 + 抽 4）。三件事：
#   1. 冲槽到 12：战争机器 +1、战争需要 +2、反潜巡逻 +3；生产令搜 B-24 补轰炸机
#   2. 总部堆到 30：甜心（抽牌 +1）、诚挚问候 +6、魅力男孩 +4、工事 +7、皇家研发选雷达 +4
#   3. 活到那一刻：高防守护墙（戈登 3/10、魅力/汉普郡 3/6）、群伤（炮击/前进观察员/高潮迭起）、
#      季风侵袭（敌全体防 1）配群伤一波清台、丘吉尔/黑王子撤退扰乱、蒙蒂压制、ULTRA 反制
#   次要压制：流星滚雪球、旋风（6/6，被碰就打脸 3）、兰开斯特/威灵顿轰炸机无视守护戳脸
# 卡牌效果在 cards_britain.py / cards_usa.py；这里只放“这套看重什么”（卡组隔离，只在本卡组生效）
from cards_britain import meteor_value, meteor_attack_ok, meteor_deploy_ok

NAME = 'britain_commonwealth'
DECK_CODE = '%%25|0B0j0m0w0z1xgFgvjejzlrooq0sQsTv8w2w7yJ;j1mIofqY;1VbKmUwb;'
HQ = 'card_location_london'               # 硫磺岛不在客户端数据里，用户指定换成伦敦（无特效）
TITLE = '英美跳邦'
COMMANDER = '阿拉曼'
AVATAR = 'avatar_land_girl'               # 土地女孩
MAIN, ALLY = 'Britain', 'usa'             # 反潜巡逻“美国是盟国”判定靠 ALLY
ARCHETYPE = 'control'

# 中速控制：总部要堆到 30 很重（兼顾续航和保命），场面/前线也有真实单位，比纯堡垒看重一些
W = {'my_hq': 1.1, 'en_hq': 0.9, 'threat': 1.3, 'front': 0.7, 'board': 1.0}
SLOT_R, SLOT_V = 12, 1.2       # 攒到 12 下英联邦
HOLD_FRAC = 0.5
DANGER_DMG = 6
METEOR_V = 0.5
BURN_V = 1.0
FORT_HQ = 30                   # 英联邦门槛
LEAK_V = 0.4                   # 下回合预计漏到总部的每 1 点（总部是要堆到 30 的资源）

E_, U_ = 'card_event_', 'card_unit_'
METEOR = U_ + 'meteor'
CW = E_ + 'the_commonwealth'
AOE = {E_ + 'shelling', E_ + 'forward_observers', E_ + 'wave_after_wave'}
NEED_ENEMY = AOE | {E_ + 'monty'}
GUARDS = {U_ + 'gordon_highlanders', U_ + 'the_glamour_boys', U_ + 'hampshire_regiment'}
BOMBERS = {U_ + 'lancaster_biii', U_ + 'short_wellington', U_ + 'b_24_d', U_ + 'b_24_j'}


def _e(side):
    return 'left' if side == 'right' else 'right'


def danger(ctx):
    return ctx.get('T', 0) >= DANGER_DMG or ctx.get('T', 0) >= ctx.get('H', 20)


def _en_units(sim, side):
    return sim.units(_e(side))


def _in_hand(sim, side, name):
    return any(h.name == name for h in sim.side[side]['hand'])


def _monsoon_ok(sim, c, ctx):
    """季风侵袭（敌全体防御 1）：有群伤接着清台、或敌方多个/高防单位值得缩小，才打；否则留着等连招"""
    en = _en_units(sim, c.side)
    if not en:
        return False
    aoe = any(h.name in AOE for h in sim.side[c.side]['hand'] if h is not c)
    return aoe or len(en) >= 2 or any((u.df or 0) >= 4 for u in en)


def allow(sim, c, ctx):
    n = c.name
    my = sim.side[c.side]
    if n == CW:
        return my['hq'].df >= FORT_HQ or len(my['hand']) <= 2      # 不到 30 只抽 4：手快空了才这么用
    if n == METEOR:
        return meteor_deploy_ok(sim, c)                            # 防空放（cards_britain）
    if n == E_ + 'monsoon_rot':
        return _monsoon_ok(sim, c, ctx)
    if n in NEED_ENEMY:
        return bool(_en_units(sim, c.side))                        # 群伤/蒙蒂：没敌方单位不打
    if n in (U_ + 'churchill_mk_iii_avre', U_ + 'black_prince'):
        return bool(sim.side[_e(c.side)]['front'])                 # 撤退扰乱：前线有敌人才值得
    return True


def allow_move(sim, u):
    if u.name == U_ + 'garrison' and (u.atk or 0) <= 0:
        return False
    return True


def allow_attack(sim, u, t):
    """流星防坠毁（cards_britain.meteor_attack_ok）"""
    if u.name == U_ + 'garrison' and (u.atk or 0) <= 0:
        return False
    if u.name != METEOR:
        return True
    return meteor_attack_ok(sim, u, t)


def allow_option(sim, c, t, k, ctx):
    n = c.name
    if n == E_ + 'royal_research':
        return k == 0                         # 雷达：抽 1 + 总部 +4，正好堆 30
    if n == E_ + 'expanded_royal_research':
        return k == 0
    if n == U_ + 'hampshire_regiment':
        # 没到 30 先开发工事（+7），到了就开发 HX175（抽 2）；沙漠之鼠最后考虑
        return k == 2 if sim.side[c.side]['hq'].df < FORT_HQ else k == 0
    return True


def eval_extra(sim, ctx):
    """总部堆到 30 的进度：20 以上每点 +0.3；到 30 且手里有英联邦再 +6（没有也 +2）；减去下回合预计漏血"""
    me = sim.me
    h = sim.side[me]['hq'].df
    v = 0.3 * max(0, min(h, FORT_HQ) - 20)
    if h >= FORT_HQ:
        v += 6.0 if _in_hand(sim, me, CW) else 2.0
    import planner
    v -= LEAK_V * planner.threat(sim)
    return v


def _cw_hold(sim, c, ctx):
    e = sim.side[_e(c.side)]['hq'].df
    return 6.0 + (4.0 if e <= 26 else 0)      # 一局一张，留到能斩杀/接近斩杀


def _monsoon_hold(sim, c, ctx):
    en = _en_units(sim, c.side)
    aoe = any(h.name in AOE for h in sim.side[c.side]['hand'] if h is not c)
    return (2.5 if aoe else 1.0) + 0.3 * len(en)


def hold(sim, c, ctx):
    n = c.name
    if n == METEOR:
        return 0.5 * meteor_value(sim, c.side, 2 * (c.atk or 0), 2 * (c.df or 0)) + 0.3 * (c.atk or 0)
    if n == CW:
        return _cw_hold(sim, c, ctx)
    if n == E_ + 'monsoon_rot':
        return _monsoon_hold(sim, c, ctx)
    if n in (E_ + 'the_war_machine', E_ + 'in_hour_of_need', E_ + 'asw_patrol'):
        return 0.0                            # 加槽：越早打越好，不留手
    if c.type == 'order':
        return 0.3 * (c.cost or 0)
    return HOLD_FRAC * (0.5 * (c.atk or 0) + 0.5 * (c.df or 0) + persist(sim, c, ctx))


def persist(sim, u, ctx):
    n = u.name
    if n == METEOR:
        return -0.5 * ((u.atk or 0) + (u.df or 0)) - 1.0
    if n in GUARDS:
        return 0.3 * max(0, u.df or 0)        # 高防守护替总部挡刀：防御 = 备用血
    if n == U_ + 'whirlwind':
        return 1.5                            # 反击震慑：敌方不敢碰它
    if n in BOMBERS:
        return 0.3 * min(ctx.get('R', 6), 4)  # 无视守护戳脸，每回合稳定输出
    return 0.0


KEEP = {E_ + 'the_war_machine', E_ + 'production_order', U_ + 'm3a3_honey_desert', E_ + 'the_land_girls',
        E_ + 'in_hour_of_need', U_ + 'the_glamour_boys', E_ + 'monty', E_ + 'royal_research'}


def keep(name, cost):
    """起手调度：留加槽/堆血/过牌/低费守护，大牌和英联邦换掉"""
    return name in KEEP


# 难度加成（native/buffs.py）：OPENING = 老兵及以上的起手候选池；CORE = 地狱档手牌少时打印的核心牌
OPENING = [E_ + 'the_war_machine', E_ + 'production_order', U_ + 'm3a3_honey_desert', E_ + 'the_land_girls',
           E_ + 'in_hour_of_need', E_ + 'monty', E_ + 'royal_research', U_ + 'the_glamour_boys']
CORE = [CW, E_ + 'the_war_machine', E_ + 'in_hour_of_need', U_ + 'the_glamour_boys', U_ + 'gordon_highlanders']
