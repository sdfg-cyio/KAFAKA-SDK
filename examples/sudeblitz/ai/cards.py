# -*- coding: utf-8 -*-
"""苏德快攻用到的官卡 AI 模型（原版 v2.6 内核里这些牌没有模型）。

按官卡蓝图与卡面补齐，模拟时双方共用：
  北方铁矿 iron_from_the_north：控制前线时 +3 指挥点
  强袭 rush：随机敌方单位 4 点伤害，再对指定友方单位 1 点伤害
  主宰者 comrades：友方坦克/步兵 +2+1；当回合没攻击则回合结束消灭（deck.py 的 eval_extra 结算）
  霍尔姆第 99 团 99th_kholm：部署后下个友方回合开始少 1 指挥点（gain 记账）
  SU-76M su_76：部署对友方总部 2 点伤害
  P-39 小蛇 p_39_airacobra：部署随机消灭另 1 个友方单位
  近卫步兵第 272 团 272nd_guards：亡计把 IS-2 加入支援线
  步兵第 511 团 511th_regiment：对战伤害最多打到剩 1 防；受伤后升老兵 3/3 伏击
  步兵第 511 团（老兵）511th_regiment_vet：防御力为 1 的友方步兵（含自己）+2 攻击力
  海军陆战队第 2 营 2nd_marines_battalion：受到的对战伤害翻倍
  祖国在召唤 motherland_calls：拉 272 团（闪击）到支援线，回合结束消灭（deck.py 的 eval_extra 结算）
  近卫步兵第 216 团 216th_guards / 老兵形态：回合开始抽牌、自伤与升老兵由客户端结算，在 deck.py 的
      persist/eval_extra 里按卡面估值，这里只登记模型避免被当成不认识的牌
"""
import sim_rules as R
from sim import other
from effects import P, U, card, on, gain, buff, spawn


# ---------- 指令 ----------
@on('play', P + 'iron_from_the_north')
def _iron_north(sim, c, t, k):
    # 控制前线（前线有友方单位）时获得 3 个指挥点（本回合可用）
    if sim.side[c.side]['front']:
        sim.side[c.side]['kredits'] += 3


@on('play', P + 'rush')
def _rush(sim, c, t, k):
    # 先随机打 4 点给一个敌方单位（不含总部），再对指定的友方单位打 1 点
    us = sim.units(other(c.side))
    if us:
        sim.random_used = True
        R.damage(sim, sim.rng.choice(us), 4, c.side)
    x = sim.find(t)
    if x is not None and x.side == c.side:
        R.damage(sim, x, 1, c.side)


@on('play', P + 'comrades')
def _comrades(sim, c, t, k):
    x = sim.find(t)
    if x is None or x.side != c.side or x.type not in ('tank', 'infantry'):
        return
    buff(x, 2, 1, sim, c)
    # 记下被贴的单位：deck.py 的 eval_extra 在“回合结束还没攻击”时扣掉它的价值（等于被消灭）
    sim.comrades_marked = frozenset(getattr(sim, 'comrades_marked', ())) | {x.id}


@on('play', P + 'motherland_calls')
def _motherland(sim, c, t, k):
    # 把卡组里的 272 团（本套唯一的苏联亡计单位）拉到支援线，给闪击；回合结束消灭（eval_extra 结算）
    u = spawn(sim, c.side, U + '272nd_guards', 'support', blitz=True)
    if u is not None:
        sim.motherland_ids = frozenset(getattr(sim, 'motherland_ids', ())) | {u.id}


def _friendly_units(sim, c):
    return [(u.id, 0) for u in sim.units(c.side)]


def _comrades_targets(sim, c):
    return [(u.id, 0) for u in sim.units(c.side) if u.type in ('tank', 'infantry')]


card(P + 'rush', options=_friendly_units)
card(P + 'comrades', options=_comrades_targets)


# ---------- 部署 ----------
@on('deploy', U + '99th_kholm')
def _kholm(sim, c, t):
    # 下个友方回合开始失去 1 个指挥点：1 点指挥点按 0.7 分记账（同 55th_rifles 每点 0.8 的量级）
    gain(sim, c.side, -0.7)


@on('deploy', U + 'su_76')
def _su76(sim, c, t):
    R.damage(sim, sim.side[c.side]['hq'], 2, c.side)


@on('deploy', U + 'p_39_airacobra')
def _little_cobra(sim, c, t):
    # 随机消灭另 1 个友方单位（场上没有别的友方单位时不触发）
    us = [u for u in sim.units(c.side) if u is not c]
    if us:
        sim.random_used = True
        R.destroy(sim, sim.rng.choice(us))


# ---------- 亡计 ----------
@on('destroyed', U + '272nd_guards')
def _272nd(sim, u):
    spawn(sim, u.side, U + 'is_i', 'support')


# ---------- 步兵第 511 团 ----------
def _511_cap(sim, u):
    # 防御力无法降为 1 以下：单次对战伤害最多打到剩 1 防
    # （内核没有“效果伤害下限”钩子，指令/部署造成的伤害在模拟里仍可能把它打到 0 以下）
    return max(0, (u.df or 0) - 1)


@on('stat_bonus', U + '511th_regiment')
def _511_vet(sim, u):
    # 受到伤害后升为老兵：MakeVeteran 把攻防设为老兵卡面 3/3 并复制伏击词条。
    # 记录它见过的最大防御（含加防 buff），当前防御低于它就说明受过伤害。
    seen = dict(getattr(sim, 'h511_df', {}))
    base = seen.get(u.id)
    cur = u.df or 0
    if base is None or cur > base:
        seen[u.id] = cur
        sim.h511_df = seen
        return (0, 0)
    if cur < base:
        u.name = U + '511th_regiment_vet'
        u.atk = 3
        u.df = 3
        u.ambush = True
        u.vet = True
        # 老兵光环立刻生效：防御力为 1 的其他友方步兵 +2 攻（下一轮 refresh 由 aura 接手）
        for x in sim.units(u.side):
            if x is not u and x.type == 'infantry' and (x.df or 0) == 1:
                x.atk = (x.atk or 0) + 2
                x.stat_b = (2, 0)
    return (0, 0)


def _511_aura(sim, u, x):
    # 老兵：防御力为 1 的友方步兵（含自己）具有 +2 攻击力
    if x.type == 'infantry' and (x.df or 0) == 1:
        return (2, 0)
    return (0, 0)


_511_aura.includes_self = True
card(U + '511th_regiment', combat_cap=_511_cap)
card(U + '511th_regiment_vet', aura=_511_aura)


# ---------- 海军陆战队第 2 营：受到的对战伤害翻倍 ----------
def _marines_inc(sim, u, atk):
    sim.marines_inc = (u.id, max(0, atk or 0))


@on('attacking', U + '2nd_marines_battalion')
def _marines_attacking(sim, u, t):
    _marines_inc(sim, u, 0 if t.type == 'location' else (t.atk or 0))


@on('attacked', U + '2nd_marines_battalion')
def _marines_attacked(sim, u, a):
    _marines_inc(sim, u, a.atk or 0)
    return False


def _marines_double(sim, u, t, src_side, by_unit):
    # reduce 的返回值会从伤害里扣掉：返回负的 incoming 等于把这次对战伤害翻倍
    if by_unit and t is u and src_side != u.side:
        inc = getattr(sim, 'marines_inc', None)
        if inc is not None and inc[0] == u.id:
            return -inc[1]
    return 0


card(U + '2nd_marines_battalion', reduce=_marines_double)


# ---------- 回合开始/客户端结算的被动牌（在 deck.py 的 persist / eval_extra 估值） ----------
card(U + '216th_guards')
card(U + '216th_guards_vet')
