# 打法：苏德快攻（苏联 + 德国，指挥部 莫斯科）
# 思路：0~3 费高性价比单位铺场抢前线：554 团（0 费 1/1 闪击 0 行动）、霍尔姆第 99 团（1 费 2/2 闪击 0 行动）、
#   海军陆战队第 2 营（2 费 2/4 闪击 0 行动）、35(t) 坦克（有步兵时 0 行动）、SU-76M（3 费 5/4）。
#   前线是发动机：占住前线后北方铁矿 1 费换 3 费（净赚 2 费）、22 步兵团回合末抽 1、闪电战给前线 +3 攻。
#   过牌与续航：216 团回合开始自伤 2 抽 1（两次后升 3/6 守护，给其他友方和总部 +3 防）、
#   海军步兵第 3 旅送轻步兵 + 爆破、恩尼格玛在落后手牌时补牌；祖国在召唤拉 272 团（6/6 守护闪击）
#   当回合打完，回合末被消灭触发亡计拉 IS-2（8/8 重甲 2）。
#   关键配合：强袭 1 点伤害打 511 团触发老兵（3/3 伏击，1 防友方步兵 +2 攻）；主宰者 +2+1 给能攻击的单位；
#   P-39 小蛇 4/5 闪击，部署随机消灭另 1 个友方单位（用轻步兵/554 团垫，或空场直接下）。
#   怕：和快攻对拼时 216 团/SU-76M 的自伤会把血线压低；511 团的 1 防下限在模拟器里只覆盖对战伤害。
#
# NAME TITLE MAIN ALLY HQ DECK_CODE DECK_LIST MOD 由 deck.toml 注入，不要自己写。
from sim import card_db

W = {'my_hq': 0.85, 'en_hq': 1.35, 'threat': 1.0, 'front': 3.0, 'board': 1.0}
HOLD_FRAC = 0.5
FRONT_PRESSURE = 0.4       # 前线地面单位下回合打总部的威胁：每点攻击（不超过对面总部血）值多少分
KEEP_DAMAGE_LINES = 2      # 快攻：每层额外保留打脸线路
IS2_V = 10.0               # IS-2（8/8 重甲 2）的场上价值：0.5*8 + 0.5*8 + 2

E_, U_ = 'card_event_', 'card_unit_'
RIFLES = U_ + '554th_rifles'
MORSKOI = U_ + '3rd_morskoi_pekhoty'
KHOLM = U_ + '99th_kholm'
RUSH = E_ + 'rush'
COMRADES = E_ + 'comrades'
R511 = U_ + '511th_regiment'
MARINES2 = U_ + '2nd_marines_battalion'
G216, G216V = U_ + '216th_guards', U_ + '216th_guards_vet'
MOTHERLAND = E_ + 'motherland_calls'
COBRA = U_ + 'p_39_airacobra'
SU76 = U_ + 'su_76'
G272 = U_ + '272nd_guards'
IRON = E_ + 'iron_from_the_north'
SUPPRESS = E_ + 'suppression_fire'
PZ35 = U_ + 'panzer_35_t'
INF22 = U_ + '22_infantry'
BLITZ = E_ + 'blitzkrieg'
ENIGMA = E_ + 'enigma'
LIGHT = U_ + 'light_infantry'
BLAST = E_ + 'blast'


def _e(side):
    return 'left' if side == 'right' else 'right'


def _r(ctx, n=4):
    return min(ctx.get('R', 6), n)


def _can_act(sim, u):
    """本回合还能攻击（没被压制、能攻击、已过部署回合或带闪击、攻击次数没用完）"""
    return (not u.pinned and not u.cant_attack and (u.id not in sim.deployed or u.blitz)
            and sim.attacks.get(u.id, 0) < (2 if u.fury else 1))


def _can_attack_now(sim, u):
    """本回合确实有东西可打：支援线的陆军只能打敌方前线（敌方前线有单位时才行）"""
    if not _can_act(sim, u):
        return False
    if (u.loc or '') == 'front' or u.type in ('artillery', 'fighter', 'bomber'):
        return True
    return bool(sim.side[_e(u.side)]['front'])


def _front_attackers(sim, side):
    return [u for u in sim.side[side]['front'] if _can_act(sim, u)]


def _hand_diff(sim, side):
    """敌方手牌数 - 我方手牌数（不含正要打出的这张）"""
    return len(sim.side[_e(side)]['hand']) - (len(sim.side[side]['hand']) - 1)


def _has_272_in_deck(sim, side):
    """祖国在召唤：卡组里还有没有 272 团（本套唯一的苏联亡计单位，只带 1 张）"""
    deck = getattr(sim, 'my_deck', None)
    if deck is not None and side == sim.me:
        return G272 in deck
    # 离线模拟读不到真实牌库：272 团已经露面（在手/在场）就当作不在牌库
    if any(u.name == G272 for u in sim.units(side)):
        return False
    return not any(h.name == G272 for h in sim.side[side]['hand'])


def _iron_hold(sim, c, ctx):
    # 控制前线时 1 费换 3 费（净赚 2 费）立刻打；没前线时留着等占线
    return 0.2 if sim.side[c.side]['front'] else 2.4


def _rush_hold(sim, c, ctx):
    # 强袭：随机 4 + 友方 1。有敌方单位时模型自己会算收益，给低 hold；空场留着
    return 0.5 if sim.units(_e(c.side)) else 1.8


def _comrades_ready(sim, side):
    return [u for u in sim.units(side) if u.type in ('tank', 'infantry') and _can_attack_now(sim, u)]


def _comrades_hold(sim, c, ctx):
    # 主宰者：有本回合能攻击的友方坦克/步兵时才值得打
    return 0.4 if _comrades_ready(sim, c.side) else 2.2


def _blitz_hold(sim, c, ctx):
    # 闪电战：前线能攻击的单位越多越值得打；没有能打的前线单位就留着
    n = len(_front_attackers(sim, c.side))
    if n == 0:
        return 3.0
    return max(0.4, 2.6 - 1.0 * n)


def _motherland_hold(sim, c, ctx):
    return 0.6 if _has_272_in_deck(sim, c.side) else 6.0


def _blast_hold(sim, c, ctx):
    # 0 费爆破：能补刀优先，否则也尽量蹭掉 1 防
    if any((u.df or 0) <= 1 for u in sim.units(_e(c.side))):
        return 0.1
    return 0.35


HOLD = {
    IRON: _iron_hold,
    RUSH: _rush_hold,
    COMRADES: _comrades_hold,
    BLITZ: _blitz_hold,
    ENIGMA: 3.0,
    MOTHERLAND: _motherland_hold,
    SUPPRESS: 1.2,
    BLAST: _blast_hold,
    RIFLES: 0.4,
    MORSKOI: 0.8,
    KHOLM: 0.8,
    LIGHT: 0.35,
    R511: 1.3,
    MARINES2: 1.2,
    SU76: 2.0,
    COBRA: 2.0,
    G272: 3.5,
    INF22: 1.2,
    PZ35: 1.0,
}


def hold(sim, c, ctx):
    n = c.name
    h = HOLD.get(n)
    if h is not None:
        return h(sim, c, ctx) if callable(h) else h
    if c.type == 'order':
        return 0.3 * (c.cost or 0)
    v = 0.5 * (c.atk or 0) + 0.5 * (c.df or 0) + (1.0 if c.guard else 0) + (c.armor or 0) + persist(sim, c, ctx)
    return HOLD_FRAC * v


def _front_pressure(sim, u):
    if (u.loc or '') != 'front' or not u.atk or u.type not in ('infantry', 'tank', 'artillery'):
        return 0.0
    atk = max(0, (u.atk or 0) - sim.temp.get(u.id, 0))
    return FRONT_PRESSURE * min(atk, max(0, sim.side[_e(u.side)]['hq'].df))


def persist(sim, u, ctx):
    return _front_pressure(sim, u) + _persist(sim, u, ctx)


def _persist(sim, u, ctx):
    n = u.name
    hq = sim.side[u.side]['hq'].df
    if n == G216:
        # 接下来两次回合开始各自伤 2 抽 1，之后升 3/6 守护并给其他友方和总部 +3 防；血少时是负担。
        # 在手里时按打出去算（下回合多一张 216 团自伤）；场上每多一张 216 团，下回合自伤 +2。
        on_board = sim.count(u.side, G216)
        n_self = on_board if not str(u.loc or '').startswith('hand') else on_board + 1
        if hq <= 8 or hq <= 2 * n_self + 4:
            return -2.0
        others = sum(1 for x in sim.units(u.side) if x is not u)
        return 0.8 * _r(ctx, 2) - 0.3 * _r(ctx, 2) + 1.0 + 0.2 * min(4, others)
    if n == G216V:
        return 0.4
    if n == INF22:
        # 回合结束若控制前线就抽 1 张
        return 0.7 * _r(ctx, 3) if sim.side[u.side]['front'] else 0.0
    if n == R511:
        return 0.4
    if n == U_ + '511th_regiment_vet':
        return 0.5
    if n == MARINES2:
        return -0.3          # 受到对战伤害翻倍，模拟器只翻倍攻击力本身，估值上再打个折
    if n == G272:
        return 0.3
    return 0.0


def allow(sim, c, ctx):
    n = c.name
    H = sim.side[c.side]['hq'].df
    if n == IRON:
        return bool(sim.side[c.side]['front'])
    if n == ENIGMA:
        return _hand_diff(sim, c.side) >= 2
    if n == MOTHERLAND:
        return _has_272_in_deck(sim, c.side)
    if n == RUSH:
        return bool(sim.units(c.side)) and bool(sim.units(_e(c.side)))
    if n == SU76:
        return H > 2
    if n == G216:
        # 每张 216 团回合开始自伤 2：场上已有的 216 团越多，血线要求越高
        return H >= 6 + 2 * sim.count(c.side, G216)
    if n == COMRADES:
        return bool(_comrades_ready(sim, c.side))
    if n == BLITZ:
        return bool(_front_attackers(sim, c.side))
    return True


def allow_option(sim, c, t, k, ctx):
    n = c.name
    if n == SUPPRESS:
        u = sim.find(t)
        return u is not None and u.id not in sim.silenced
    if n == COMRADES:
        u = sim.find(t)
        return (u is not None and u.side == c.side and u.type in ('tank', 'infantry')
                and _can_attack_now(sim, u))
    return True


def allow_attack(sim, u, t):
    if (u.atk or 0) <= 0:
        return False
    if u.name == MARINES2 and t is not None and t.type != 'bomber':
        # 受到的对战伤害翻倍：会死在反击里又打不死对面时不去送（模拟器只翻倍了攻击力本身）
        if 2 * (t.atk or 0) >= (u.df or 0) and (u.atk or 0) < (t.df or 0):
            return False
    return True


def allow_move(sim, u):
    if u.name == INF22:
        # 2/1 脆皮留在支援线，靠前线别的友军触发回合末抽牌；只有它是唯一地面单位时才去占线
        return not any(x is not u and x.type in ('infantry', 'tank', 'artillery') for x in sim.units(u.side))
    return True


def _looks_comrades_buffed(sim, u):
    """跨回合识别被主宰者贴过的单位：卡面攻防正好 +2/+1（含再被 216 老兵加防的情况）"""
    info = card_db.get(u.name) or {}
    base_a, base_d = info.get('attack', 0), info.get('defense', 0)
    atk = (u.atk or 0) - sim.temp.get(u.id, 0)
    return atk >= base_a + 2 and (u.df or 0) >= base_d + 1


COMRADES_CROSS_TURN = True


def eval_extra(sim, ctx):
    me = sim.me
    v = 0.0
    marked = getattr(sim, 'comrades_marked', ())
    for u in sim.units(me):
        if ((u.id in marked or (COMRADES_CROSS_TURN and _looks_comrades_buffed(sim, u)))
                and sim.attacks.get(u.id, 0) == 0):
            # 主宰者：回合结束还没攻击 -> 被消灭（当回合靠 marked，之后每回合靠卡面 +2/+1 识别）
            v -= 0.5 * (u.atk or 0) + 0.5 * (u.df or 0) + (1.0 if u.guard else 0) + (u.armor or 0)
    called = getattr(sim, 'motherland_ids', ())
    if called:
        for u in sim.units(me):
            if u.id in called:
                # 祖国在召唤拉出的 272 团：回合结束被消灭 -> 亡计把 IS-2 拉进支援线
                cur = (0.5 * (u.atk or 0) + 0.5 * (u.df or 0) + (1.0 if u.guard else 0)
                       + (u.armor or 0) + persist(sim, u, ctx))
                v += IS2_V - cur
    return v


KEEP_CARDS = {RIFLES, MORSKOI, KHOLM, R511, MARINES2, INF22, PZ35, IRON, MOTHERLAND, G216, SU76}


def keep(name, cost):
    """起手调度：留 0~3 费能直接打的单位、北方铁矿和祖国在召唤；272 团（留给祖国在召唤拉）、恩尼格玛、P-39 等换掉"""
    return name in KEEP_CARDS


# 难度加成（native/buffs.py）：OPENING = 老兵及以上的起手候选池；CORE = 地狱档手牌少时打印的核心牌
OPENING = [RIFLES, MORSKOI, KHOLM, R511, MARINES2, INF22, PZ35, IRON, MOTHERLAND, G216]
CORE = [G216, SU76, COBRA, MOTHERLAND, BLITZ]
