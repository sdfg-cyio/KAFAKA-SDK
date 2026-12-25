# 打法：苏联 + 美国 “苏美人海”（指挥部 斯大林格勒，2026-11-30 用户卡组）
# 思路：围绕 1/1、0 行动费的“轻步兵（Light Infantry）”铺场+过牌+斩杀：
# 1) 轻步兵来源：预备役（2/3/4...）、海军步兵第3旅、交战线（1进前线+1进支援）、大纵深作战、形成战线、决不投降、人民军；
# 2) 手牌转化与过牌：无产者弃掉手里轻步兵换费用与真牌；工业力量接在本回合批量铺轻步兵之后抽牌；
# 3) 引擎滚动：猎狼犬团（步兵上场自身+1+1，到6攻升老兵全步兵+1+2）、第67团（轻步兵进场带山地）、第503团（全体轻步兵+1+1）、科尔孙122团减费、第15工兵营看前线单位跳槽加攻；
# 4) 控场与斩杀：严冬群体变形；胁迫 0 费抑制核心/守护；呜啦！（苏联单位+3攻且溢出打脸）和短兵相接（步兵+3攻）配合闪击轻步兵/前线单位抢脸收官
import sim_rules as R
from live_ai import guarded

NAME = 'soviet_light'
DECK_CODE = '%%45|7Ko0o5xk;7X8d8j9AbsiRnWohxAyDyVzC;7F;84o1'
HQ = 'card_location_stalingrad'
TITLE = '苏美人海'
COMMANDER = '凛冬'
AVATAR = 'avatar_no_surrender'
MAIN, ALLY = 'Soviet', 'usa'

# 铺场突击：看重场面单位、前线压制与对面总部伤害
W = {'my_hq': 1.0, 'en_hq': 1.15, 'threat': 1.15, 'front': 2.0, 'board': 1.1}
SLOT_R, SLOT_V = 9, 0.9
HOLD_FRAC = 0.5
DANGER_DMG = 7
FRONT_PRESSURE = 0.40       # 前线大量 0 行动费步兵随时打脸或配合呜啦/短兵相接斩杀

E_, U_ = 'card_event_', 'card_unit_'
LIGHT = U_ + 'light_infantry'
WOLF, WOLF_VET = U_ + 'wolfhounds', U_ + 'wolfhounds_vet'
BARANOVICHI = U_ + '67th_baranovichi'
KORSUN = U_ + '122nd_korsun'


def _e(side):
    return 'left' if side == 'right' else 'right'


def _r(ctx, n=4):
    return min(ctx.get('R', 6), n)


def danger(ctx):
    return ctx.get('T', 0) >= DANGER_DMG or ctx.get('T', 0) >= ctx.get('H', 20)


def _hand(sim, side):
    return [h for h in sim.side[side]['hand'] if h.name != '?']


def _lights_on_board(sim, side):
    return [u for u in sim.units(side) if u.name == LIGHT]


def _lights_in_hand(sim, side):
    return [h for h in _hand(sim, side) if h.name == LIGHT]


def _inf_on_board(sim, side):
    return [u for u in sim.units(side) if u.type == 'infantry']


def _sup_room(sim, side):
    return max(0, R.SUPPORT_MAX - len(sim.side[side]['support']) - (sim.extra_sup if side == sim.me else 0))


def _workers_v(sim, c, ctx):
    n = len(_lights_in_hand(sim, c.side))
    # 手里没轻步兵时不值钱；有 2 张以上轻步兵就很想立刻打掉换费换牌
    return 0.3 if n == 0 else max(0.3, 1.5 - 0.25 * n)


def _industrial_v(sim, c, ctx):
    # 本回合已经加过很多单位时留牌分低（立刻打掉抽牌），还没铺时留着等铺完单位再打
    added = getattr(sim, 'added_units', {}).get(c.side, 0)
    return 0.4 if added >= 2 else 2.2


def _depths_v(sim, c, ctx):
    # 严冬：敌方大哥多而我方质量低时值钱；我方本身质量很高时别乱打
    my_v = sum(0.5 * ((u.atk or 0) + (u.df or 0)) for u in sim.units(c.side))
    en_v = sum(0.5 * ((u.atk or 0) + (u.df or 0)) for u in sim.units(_e(c.side)))
    return 1.2 if en_v >= my_v + 4 else 2.8


def _buff_hold(base, sim, side):
    """铺场增益/斩杀指令：场上步兵/轻步兵多时随时打，空场时留着别空打"""
    n_inf = len(_inf_on_board(sim, side))
    return base if n_inf < 2 else max(0.4, base - 0.4 * min(4, n_inf - 1))


HOLD = {
    E_ + 'duress': 0.5,                     # 0 费抑制：见到威胁/守护引擎就交
    E_ + 'blast': 0.3,                      # 0 费补刀
    E_ + 'reserves': 0.7,                   # 越早打越早把后续预备役养大
    E_ + 'deep_operation': 0.8,
    E_ + 'line_of_engagement': 0.6,
    E_ + 'workers_unite': _workers_v,
    E_ + 'industrial_might': _industrial_v,
    E_ + 'assault': lambda sim, c, ctx: 0.6 if len(_lights_on_board(sim, c.side)) >= 2 else 1.2,
    E_ + 'close_combat': lambda sim, c, ctx: _buff_hold(2.4, sim, c.side),
    E_ + 'ura': lambda sim, c, ctx: _buff_hold(3.0, sim, c.side),
    E_ + 'form_battle_line': 1.1,
    E_ + 'no_surrender': 1.3,
    E_ + 'the_peoples_army': 1.5,
    E_ + 'depths_of_winter': _depths_v,
    U_ + 'light_infantry': lambda sim, c, ctx: 0.35 if getattr(c, 'blitz', False) else 0.65,
    U_ + '3rd_morskoi_pekhoty': 0.9,
    U_ + '67th_baranovichi': 1.8,           # 山地光环引擎：尽早下场再去铺轻步兵
    U_ + '503rd_motors': lambda sim, c, ctx: 1.2 if len(_lights_on_board(sim, c.side)) >= 2 else 2.2,
    U_ + '15th_engineers': lambda sim, c, ctx: 1.5 if (len(sim.side['left']['front']) + len(sim.side['right']['front'])) >= 2 else 3.2,
    WOLF: 2.2,
    WOLF_VET: 2.5,
}


def hold(sim, c, ctx):
    n = c.name
    if n == KORSUN:
        # 科尔孙第 122 团：能减费到 3 费以下就非常有性价比
        return HOLD_FRAC * (0.5 * 5 + 0.5 * 7 + 1.0) - (0.5 if len(sim.units(c.side)) >= 3 else 0.0)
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
    hand = _hand(sim, u.side)
    if n == WOLF:
        # 猎狼犬团越早站场越能靠后续步兵滚雪球升级老兵
        inf_hand = sum(1 for h in hand if h.type == 'infantry' or h.name in (
            E_ + 'line_of_engagement', E_ + 'form_battle_line', E_ + 'no_surrender', E_ + 'the_peoples_army'))
        return 1.2 + 0.6 * min(4, inf_hand)
    if n == WOLF_VET:
        n_inf = len(_inf_on_board(sim, u.side))
        return 1.8 + 0.4 * min(5, n_inf)
    if n == BARANOVICHI:
        # 67 团在场时轻步兵进场自带山地联动
        spawners = sum(1 for h in hand if h.name in (
            LIGHT, U_ + '3rd_morskoi_pekhoty', E_ + 'line_of_engagement', E_ + 'form_battle_line',
            E_ + 'no_surrender', E_ + 'the_peoples_army'))
        return 1.0 + 0.5 * min(4, spawners)
    return 0.0


def allow(sim, c, ctx):
    n = c.name
    side = c.side
    if n == E_ + 'workers_unite':
        # 只有手牌有轻步兵时才打无产者（至少 1 张，以免白花 2 费空过）
        return bool(_lights_in_hand(sim, side))
    if n == E_ + 'industrial_might':
        # 本回合至少部署/加入过 1 个单位才值得打（最好 >=2 个，避免 2 费只抽 1 或空放抽 0）
        added = getattr(sim, 'added_units', {}).get(side, 0)
        return added >= (1 if R.hand_room(sim, side) >= 4 else 2)
    if n in (E_ + 'close_combat', E_ + 'ura'):
        # 短兵相接/呜啦！：要有能在本回合攻击的步兵/苏联单位，否则纯白花费用
        can_hit = [u for u in sim.units(side)
                   if ((u.type == 'infantry') if n == E_ + 'close_combat' else u.faction == 'Soviet')
                   and not u.pinned and not u.cant_attack
                   and (u.id not in sim.deployed or u.blitz)
                   and sim.attacks.get(u.id, 0) < (2 if getattr(u, 'fury', False) else 1)]
        return bool(can_hit)
    if n == E_ + 'line_of_engagement':
        en_f = sim.side[_e(side)]['front']
        can_front = (not en_f) and (len(sim.side[side]['front']) < R.FRONT_MAX)
        return can_front or _sup_room(sim, side) > 0
    if n in (E_ + 'form_battle_line', E_ + 'no_surrender'):
        return _sup_room(sim, side) > 0
    if n == E_ + 'the_peoples_army':
        return _sup_room(sim, side) > 0 or R.hand_room(sim, side) >= 2
    if n == E_ + 'depths_of_winter':
        # 严冬：敌方总场面明显强于我方时才开（避免把己方养大的步兵群清成 1/1）
        my_s = sum((u.atk or 0) + (u.df or 0) for u in sim.units(side))
        en_s = sum((u.atk or 0) + (u.df or 0) for u in sim.units(_e(side)))
        return len(sim.units(_e(side))) >= 2 and en_s >= my_s + 2
    if n == E_ + 'reserves':
        return R.hand_room(sim, side) >= 1
    return True


def allow_option(sim, c, t, k, ctx):
    n = c.name
    if n == E_ + 'form_battle_line':
        # 形成战线：0=给闪击（有猎狼犬/配合斩杀/急着解场或打脸时选闪击），1=给+1+1（场上有67团或纯粹站场打后期）
        # 危险或手里有呜啦/短兵相接且想当回合输出时选闪击；其余情况下两者都允许搜索比对，但这里先返回 True 让搜索自行比较
        return True
    if n == E_ + 'duress':
        u = sim.find(t)
        return u is not None and u.side != c.side and u.id not in sim.silenced
    return True


def allow_move(sim, u):
    # 猎狼犬团与 67 团这类纯光环引擎尽量留在支援线，不主动推上前线送死（除非前线需要抢占/没别的单位）
    if u.name in (WOLF, BARANOVICHI):
        return False
    return True


KEEP = {U_ + '3rd_morskoi_pekhoty', E_ + 'reserves', E_ + 'line_of_engagement', E_ + 'deep_operation',
        WOLF, BARANOVICHI, U_ + '503rd_motors', E_ + 'duress'}


def keep(name, cost):
    """起手调度：留 1~3 费轻步兵源与核心铺场引擎（海军步兵、预备役、交战线、猎狼犬、第 67 团、第 503 团）"""
    return name in KEEP


# 难度加成（native/buffs.py）：OPENING = 老兵及以上的起手候选池；CORE = 地狱档手牌少时打印的核心牌
OPENING = [U_ + '3rd_morskoi_pekhoty', E_ + 'reserves', E_ + 'line_of_engagement', WOLF,
           BARANOVICHI, U_ + '503rd_motors', E_ + 'deep_operation', E_ + 'industrial_might']
CORE = [E_ + 'the_peoples_army', E_ + 'no_surrender', E_ + 'form_battle_line', WOLF,
        U_ + '15th_engineers']
