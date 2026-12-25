# 苏+意控制卡组（含衍生牌）
# 结算细则以用户确认为准（2026-10-14）：修道院行动的词条数含闪击不含协力；冬季攻势/战略重心双方都打；
# 单刀直入在全场比攻击力；小国成员偷来的单位当回合可移动可攻击；BM-13N 被攻击时撤退回手牌
import sim_rules as R
import card_rules
from sim import SC, other
from effects import (P, U, card, on, gain, buff, temp_atk, all_units, rand_damage, unit_or_hq,
                     spawn, research, enemy_targets, once)

KW = ('guard', 'fury', 'shock', 'armor', 'smoke', 'ambush', 'blitz')   # 对战词条（协力不算）
GROUND = ('infantry', 'tank', 'artillery')
LIGHT = U + 'light_infantry'


def _kw(u):
    return sum(1 for k in KW if (getattr(u, k, 0) or 0))


def _enemies(sim, c, lines=('support', 'front')):
    """指令的敌方单位目标（排除隐蔽、不能被敌方指令指向的）"""
    return enemy_targets(sim, c.side, lines, smoke_ok=True, by_order=True)


def _targets(sim, c):
    return [(i, 0) for i in _enemies(sim, c)]


# ---------- 指令 ----------
@on('play', P + 'monastyr')
def _monastyr(sim, c, t, k):
    for u in all_units(sim):
        if _kw(u) <= 1:
            R.destroy(sim, u)


@on('play', P + 'winter_offensive')
def _winter(sim, c, t, k):
    for u in all_units(sim):
        R.damage(sim, u, 4, c.side)
    for s in ('left', 'right'):
        R.damage(sim, sim.side[s]['hq'], 4, c.side)


@on('play', P + 'strategic_focus')
def _focus(sim, c, t, k):
    kinds = GROUND if k == 0 else R.AIR    # 0 = 陆军，1 = 空军
    for u in all_units(sim):
        if u.type in kinds:
            R.damage(sim, u, 5, c.side)


@on('play', P + 'dagger_has_struck')
def _dagger(sim, c, t, k):
    x = sim.find(t)
    if x is None:
        return
    x.pinned = True
    others = [u.atk or 0 for u in all_units(sim) if u is not x]
    if (x.atk or 0) > max(others or [-1]):
        R.destroy(sim, x)


@on('play', P + 'attack_in_the_colonies')
def _colonies(sim, c, t, k):
    x = unit_or_hq(sim, c.side, t)
    if x is not None:
        R.damage(sim, x, 3, c.side)
    sim.side[c.side]['hq'].df += 5


@on('play', P + 'minority_recruits')
def _minority(sim, c, t, k):
    """控制敌方单位：原在支援线 -> 我方支援线（满了白控制）；原在前线且前线只有它 -> 原地归我；
    前线还有别的敌方单位 -> 我方支援线。当回合可以移动、攻击"""
    x = sim.find(t)
    if x is None:
        return
    me, e = c.side, other(c.side)
    was_front = x in sim.side[e]['front']
    if was_front and len(sim.side[e]['front']) == 1:
        sim.side[e]['front'].remove(x)
        R.place(sim, me, x, 'front')
        return
    if R.SUPPORT_MAX - len(sim.side[me]['support']) - (sim.extra_sup if me == sim.me else 0) <= 0:
        return
    sim.side[e]['front' if was_front else 'support'].remove(x)
    R.place(sim, me, x, 'support')


@on('play', P + 'front_formation')
def _front_formation(sim, c, t, k):
    # 永久：每个友方回合开始指挥部 -1，送一辆当回合有效的 5/5 闪击 T-34。按剩余回合估值
    gain(sim, c.side, 4.0 * min(sim.ctx.get('R', 6), 6))


@on('play', P + 'aerosani')
def _aerosani(sim, c, t, k):
    e = other(c.side)
    hq = sim.side[e]['hq']
    x = unit_or_hq(sim, c.side, t)
    if x is None:
        return
    line = sim.side[e]['support'] + [hq] if (x is hq or x in sim.side[e]['support']) else sim.side[e]['front']
    line = sorted(line, key=lambda u: u.slot if u.slot is not None else -1)
    i = line.index(x)
    for u in [x] + [line[j] for j in (i - 1, i + 1) if 0 <= j < len(line)]:
        R.damage(sim, u, 2, c.side)


@on('play', P + 'standard_ammo')
def _standard_ammo(sim, c, t, k):
    for h in sim.side[c.side]['hand']:
        if h.type in R.UNIT_TYPES:
            h.cost = max(0, (h.cost or 0) - 1)
            h.op = max(0, (h.op or 0) - 1)
    gain(sim, c.side, 1.0 * sim.ctx.get('deck_units', 8))     # 牌库里的单位也 -1 费


@on('play', P + 'sloped_armor')
def _sloped_armor(sim, c, t, k):
    u = spawn(sim, c.side, U + 'is_i')
    x = sim.find(t)
    if u is None or x is None:
        return
    u.returns = True                       # 回合结束回手（回手时再复制一个上支援线）
    R.fight(sim, u, x, effect=True)        # 效果战斗无视重甲


card(P + 'by_the_sword', play=lambda sim, c, t, k: R.draw(sim, c.side, len(sim.units(other(c.side)))))
card(P + 'stalin_organ', play=lambda sim, c, t, k: rand_damage(sim, c.side, 8))
card(P + 'soviet_military_research', choose_one=True,
     play=research(P + 'aerosani', P + 'expanded_soviet_research'))
card(P + 'expanded_soviet_research', choose_one=True,
     play=research(P + 'standard_ammo', P + 'advanced_soviet_research'))
card(P + 'advanced_soviet_research', choose_one=True,
     play=research(P + 'sloped_armor', P + 'stalin_organ', 3))
card(P + 'strategic_focus', choose_one=True)

# 指向目标
card(P + 'dagger_has_struck', options=_targets)
card(P + 'minority_recruits', options=_targets)
card(P + 'attack_in_the_colonies',
     options=lambda sim, c: _targets(sim, c) + [(sim.side[other(c.side)]['hq'].id, 0)])
card(P + 'aerosani',                    # 气动雪橇：敌方陆军或总部（连同相邻目标）
     options=lambda sim, c: [(i, 0) for i in [u.id for line in ('support', 'front')
                                              for u in sim.side[other(c.side)][line]
                                              if u.type in GROUND and not u.covert
                                              and not card_rules.order_immune(u.name)]
                             + [sim.side[other(c.side)]['hq'].id]])
card(P + 'sloped_armor',                # 倾斜装甲：支援线要有空位放 IS-2
     options=lambda sim, c: _targets(sim, c) if sim.sup_count() < R.SUPPORT_MAX else [])


# ---------- 部署 ----------
@on('deploy', U + 'la_decima')
def _la_decima(sim, c, t):
    x = sim.find(t)
    if x is not None and x in sim.side[other(c.side)]['support']:
        R.destroy(sim, x)


card(U + 'la_decima', deploy_targets=lambda sim, c: enemy_targets(sim, c.side, ('support',)))
card(U + '18th_bersaglieri', deploy=lambda sim, c, t: gain(sim, c.side, 1.0))   # 把第 9 神射手洗入卡组


# ---------- 亡计 ----------
@on('destroyed', U + 'ilyushin_10')
def _ilyushin(sim, u):
    last = sim.last_dead.get(u.side)
    if last is not None and spawn(sim, u.side, last.name) is not None:
        return
    gain(sim, u.side, 2.0)                 # 不知道上一个阵亡的陆军是谁（跨回合）：按 2 分估


@on('destroyed', U + '289th_gatchina')
def _gatchina(sim, u):
    R.draw(sim, u.side, 1)
    sim.side[u.side]['hq'].df += u.cost or 2


card(U + '97th_rifles', destroyed=lambda sim, u: (gain(sim, u.side, 2.0), R.draw(sim, u.side, 1)))  # 洗入 414 团 + 抽 1
card(U + '414th_rifles', destroyed=lambda sim, u: (gain(sim, u.side, 1.0), R.draw(sim, u.side, 3),
                                                   R.damage(sim, sim.side[u.side]['hq'], 3, u.side)))
card(U + '178th_guard_rifles', destroyed=lambda sim, u: spawn(sim, u.side, U + '89th_infantry'))
card(U + '55th_rifles', destroyed=lambda sim, u: gain(sim, u.side, 3 * 0.8))          # 下回合 +3 指挥点
card(U + '9th_bersaglieri', destroyed=lambda sim, u: gain(sim, u.side, 2.5))          # 洗入第 18 神射手
card(U + 'yak_9', destroyed=lambda sim, u: R.draw(sim, u.side, 1))


# ---------- 被指向 / 被攻击 / 战斗 ----------
card(U + '75th_rifle_regiment', targeted=lambda sim, u: spawn(sim, u.side, u.name))   # 被敌方效果指向：复制一个


@on('attacked', U + 'bm_13n_us6')
def _bm13(sim, u, a):
    # BM-13N：被攻击时在伤害造成前撤退回手牌（攻击方照样消耗攻击；手牌满则丢弃）
    d = sim.side[u.side]
    for line in ('support', 'front'):
        if u in d[line]:
            d[line].remove(u)
            R.add_hand(sim, u.side, u.name, cid=u.id)   # 回手是同一张牌（id 不变），数值按卡面重置
            break
    return True


card(U + 't_34_85_1945', keeps_shock=True)                               # 冲击后不失去冲击
card(U + 'macchi_c205', dmg_bonus=lambda sim, u, t: 2 if t.type in R.AIR else 0)   # 对空军伤害 +2
card(U + 'fiat_g50',                    # 造成伤害时友方总部获得同等防御
     dealt=lambda sim, u, t, n: setattr(sim.side[u.side]['hq'], 'df', sim.side[u.side]['hq'].df + n))


# ---------- 光环 ----------
card(U + '11th_signal_battalion',       # 329 通信营：其他友方单位被消灭时，友方总部 +2
     ally_destroyed=lambda sim, u, dead: setattr(sim.side[u.side]['hq'], 'df', sim.side[u.side]['hq'].df + 2))
card(U + 'kv_1_1941',                   # KV-1 1941：敌方每抽 1 张，对其总部 2 点
     enemy_draw=lambda sim, u: R.damage(sim, sim.side[other(u.side)]['hq'], 2, u.side))
card(U + '4th_guards_rifles',           # 近卫 4 团在手中：敌方每抽 1 张，-1 花费
     hand_enemy_draw=lambda sim, c: setattr(c, 'cost', c.cost - 1) if c.cost else None)


# ---------- 苏美人海卡组（轻步兵铺场体系） ----------
def _add_light_hand(sim, side, n, blitz=False):
    """往手牌塞 n 张轻步兵；blitz=True 时登记到 sim.blitz_hand（部署上场带闪击）"""
    for _ in range(n):
        h = R.add_hand(sim, side, LIGHT)
        if h is not None and blitz:
            h.blitz = True
            sim.blitz_hand.add(h.id)


@on('play', P + 'reserves')
def _reserves(sim, c, t, k):
    """预备役：将 2 张轻步兵加入手牌；本局每打出过一次预备役（含对手/自己各自算），多加 1 张"""
    rp = dict(getattr(sim, 'reserves_played', {}))
    cnt = rp.get(c.side, 0)
    rp[c.side] = cnt + 1
    sim.reserves_played = rp
    _add_light_hand(sim, c.side, 2 + cnt)


@on('play', P + 'deep_operation')
def _deep_operation(sim, c, t, k):
    """大纵深作战：将 2 张轻步兵加入手牌，使手牌中的所有轻步兵获得闪击"""
    _add_light_hand(sim, c.side, 2, blitz=True)
    for h in sim.side[c.side]['hand']:
        if h.name == LIGHT:
            h.blitz = True
            sim.blitz_hand.add(h.id)


@on('play', P + 'close_combat')
def _close_combat(sim, c, t, k):
    """短兵相接：本回合所有友方步兵获得 +3 攻击力"""
    for u in sim.units(c.side):
        if u.type == 'infantry':
            temp_atk(sim, u, 3, c)


@on('play', P + 'line_of_engagement')
def _line_of_engagement(sim, c, t, k):
    """交战线：将 2 个轻步兵加入战场；若前线可入（未满且非敌占），固定 1 个进前线、1 个进支援线；否则 2 个都进支援线"""
    e = other(c.side)
    en_front = sim.side[e]['front']
    front_n = len(sim.side[c.side]['front']) + len(en_front)
    f_max = card_rules.front_max(sim, R.FRONT_MAX)
    if not en_front and front_n < f_max:
        spawn(sim, c.side, LIGHT, 'front')
        spawn(sim, c.side, LIGHT, 'support')
    else:
        spawn(sim, c.side, LIGHT, 'support')
        spawn(sim, c.side, LIGHT, 'support')


@on('play', P + 'workers_unite')
def _workers_unite(sim, c, t, k):
    """无产者，联合起来！：先弃掉手牌中所有轻步兵，每弃 1 张获得 +1 指挥点并抽 1 张牌"""
    hand = sim.side[c.side]['hand']
    lights = [h for h in hand if h.name == LIGHT]
    if not lights:
        return
    for h in lights:
        hand.remove(h)
        sim.blitz_hand.discard(h.id)
    sim.side[c.side]['kredits'] += len(lights)
    R.draw(sim, c.side, len(lights))


@on('play', P + 'assault')
def _assault(sim, c, t, k):
    """正面突击：使场上所有友方轻步兵获得 +1+2；若场上没有友方轻步兵，改为将 2 张轻步兵加入手牌"""
    lights = [u for u in sim.units(c.side) if u.name == LIGHT]
    if lights:
        for u in lights:
            buff(u, 1, 2, sim, c)
    else:
        _add_light_hand(sim, c.side, 2)


@on('play', P + 'ura')
def _ura(sim, c, t, k):
    """呜啦！：本回合所有友方苏联单位 +3 攻击力且战斗溢出伤害转移给敌方总部"""
    ex = set(getattr(sim, 'excess_hq', ()))
    for u in sim.units(c.side):
        if u.faction == 'Soviet':
            temp_atk(sim, u, 3, c)
            ex.add(u.id)
    sim.excess_hq = frozenset(ex)


@on('play', P + 'form_battle_line')
def _form_battle_line(sim, c, t, k):
    """形成战线：抉择——将 3 个轻步兵加入支援线，使其获得闪击（k=0）或 +1+1（k=1）"""
    for _ in range(3):
        u = spawn(sim, c.side, LIGHT, 'support', blitz=(k == 0))
        if u is not None and k == 1:
            buff(u, 1, 1, sim, c)


@on('play', P + 'no_surrender')
def _no_surrender(sim, c, t, k):
    """决不投降：将轻步兵加入支援线直到满（4 格），新加入的获得闪击"""
    while R.SUPPORT_MAX - len(sim.side[c.side]['support']) - (sim.extra_sup if c.side == sim.me else 0) > 0:
        if spawn(sim, c.side, LIGHT, 'support', blitz=True) is None:
            break


@on('play', P + 'depths_of_winter')
def _depths_of_winter(sim, c, t, k):
    """严冬：移除全场所有单位（不算消灭），按原双方、原阵线数量替换为 1/1 轻步兵（触发己方加入步兵计数与猎狼犬）"""
    counts = []
    for s in ('left', 'right'):
        for line in ('support', 'front'):
            us = list(sim.side[s][line])
            counts.append((s, line, len(us)))
            for u in us:
                R.destroy(sim, u, removed=True)
    for s, line, n in counts:
        for _ in range(n):
            spawn(sim, s, LIGHT, line)


@on('play', P + 'the_peoples_army')
def _the_peoples_army(sim, c, t, k):
    """人民军：将轻步兵填满手牌和支援阵线，并使手牌中和新加入支援线的轻步兵全部获得闪击"""
    while R.hand_room(sim, c.side) > 0:
        _add_light_hand(sim, c.side, 1, blitz=True)
    for h in sim.side[c.side]['hand']:
        if h.name == LIGHT:
            h.blitz = True
            sim.blitz_hand.add(h.id)
    while R.SUPPORT_MAX - len(sim.side[c.side]['support']) - (sim.extra_sup if c.side == sim.me else 0) > 0:
        if spawn(sim, c.side, LIGHT, 'support', blitz=True) is None:
            break


def _korsun_cost(sim, c):
    import card_db
    base = (card_db.get(c.name) or {}).get('kredits', c.cost)
    return max(0, base - len(sim.units(c.side)))


card(P + 'form_battle_line', choose_one=True)
card(U + 'light_infantry')
card(U + '67th_baranovichi', alpine_aura=lambda sim, x: x.name == LIGHT)   # 光环：轻步兵视为山地，自身不算山地
card(U + '503rd_motors',
     deploy=lambda sim, c, t: [buff(u, 1, 1, sim, c) for u in sim.units(c.side) if u.name == LIGHT])
card(U + '122nd_korsun', cost=_korsun_cost)


# ---------- 苏德战争卡组（挑战模式）新增 ----------
@on('dealt', U + 'stz_5_katyusha')
def _stz5(sim, u, t, n):
    """STZ-5 喀秋莎：造成对战伤害时，将等量的“爆破”加入手牌（手牌满了丢弃，R.add_hand 里计爆牌损失）"""
    for _ in range(max(0, n or 0)):
        R.add_hand(sim, u.side, P + 'blast')


@on('dealt', U + '85mm_d44')
def _d44(sim, u, t, n):
    """85 毫米野战炮：压制被本单位伤害的单位和其相邻单位（总部不算单位，adjacent_group 已排除）"""
    if n and t.type != 'location' and t in sim.units(t.side):
        for x in effects_adjacent(sim, t):
            x.pinned = True


@on('ally_survived', U + 'sturmovik_pol')
def _sturmovik(sim, v, x, t):
    """伊尔-2M PL：友方重甲单位交战并存活后 +1+1（飞机自己有重甲 1，也算）"""
    if (x.armor or 0) > 0:
        buff(x, 1, 1, sim, v)


def effects_adjacent(sim, t):
    import effects
    return effects.adjacent_group(sim, t)
