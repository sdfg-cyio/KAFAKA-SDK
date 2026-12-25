# 打法：苏联 + 意大利 “苏德战争”（挑战模式专用，指挥部 布良斯克；2026-12-16 用户卡组）
# 来自 soviet_control 的思路：低费守护挡线、站住前线；清场对己方伤害小；216 团/以剑之名/雅克补牌；
# 方面军、近卫 4 团、KV-1 1941、小国成员收尾。
# 这个模式里 AI 是防守方：开局就被空降一整排单位占满前线，玩家是侵略方，所以
#   1) 以剑之名（抽等同于敌方单位数）在对面铺满时价值高，按敌方单位数估，不再是固定 2.0；
#   2) 新增：STZ-5 喀秋莎（对战伤害换“爆破”）、伊尔-2M PL（重甲单位交战后 +1+1）、85 毫米野战炮（压制被伤害的单位及相邻）；
#   3) 没有意大利牌：去掉了 G.50、神射手、第十快艇、单刀直入、进攻殖民地、马基 C.205 的估值。
NAME = 'soviet_ch'
DECK_CODE = '%%47|919bg6h3jWppqLrjvewqyX;8C8W9aDZE0iJmtpkqTxm;frz0;9xwo'
HQ = 'card_location_bryansk_waw'
TITLE = '苏德战争'
COMMANDER = '喀秋莎'
AVATAR = 'avatar_to_arms'               # 拿起武器
MAIN, ALLY = 'Soviet', 'italy'

# 控制卡组：自保 > 打脸；守得住时尽量站住前线（防止对方前线单位打支援线和总部）
W = {'my_hq': 1.2, 'en_hq': 0.8, 'threat': 1.3, 'front': 2.5, 'board': 1.0}
HOLD_FRAC = 0.5
EPHEMERAL = {'card_unit_t_34eot'}   # 方面军送的 T-34：回合结束被消灭，留着没价值，每回合都该打出去
DANGER_DMG = 7
LATE_S, LATE_H, LATE_AGGR = 9, 25, 0.6

import sim_rules as R
from sim import SUPPORT_MAX

# 炮兵和飞机默认不上前线（sim_rules / live_ai 只让地面单位推进）。这套里 AI 常常支援线 4 格占满、手里单位放不下，
# 指挥点空着、每回合爆牌（313882 后期：喀秋莎/BM-13/雅克/蚊式占满支援线，手里 3 张 216 团一直没下）。
# 安全时允许它们上前线腾格子，具体条件见 allow_move
MOVE_RANGED = ('artillery', 'fighter', 'bomber')
MOVE_RANGED_PLANNER_ONLY = True   # 贪心兜底（live_ai.gen_actions）不让它们上前线

E_, U_ = 'card_event_', 'card_unit_'
CH = E_ + 'diy_ch_'                  # 挑战模式送的自制牌（效果见 cards_challenge.py）
FLIGHTS = {CH + 'flight_a'}
# 剧情/总部转换牌：在手里能打就回合最先打（live_ai.decide 在规划前先处理），不放到攻击之后
PLAY_FIRST = tuple(CH + n for n in ('moscow', 'homewar', 'berlin', 'winter', 'normandy', 'collapse', 'fuel'))
HEAVY = {U_ + 'kv_1', U_ + 'kv_1_1941', U_ + 't_34_85_1945', U_ + 'sturmovik_pol', U_ + 'is_i'}   # 伊尔-2M PL 能加成的重甲单位


def _r(ctx, n=5):
    return min(ctx.get('R', 6), n)


def danger(ctx):
    """敌方下回合能打到总部 >= 7 点，或足以斩杀"""
    return ctx.get('T', 0) >= DANGER_DMG or ctx.get('T', 0) >= ctx.get('H', 20)


def _en(sim, side):
    return sim.units('left' if side == 'right' else 'right')


def _small_ground(sim, side):
    return sum(1 for u in _en(sim, side) if u.type in ('infantry', 'tank', 'artillery') and (u.df or 0) <= 2)


def _standard_ammo(sim, c, ctx):
    """手牌和牌库里的单位部署、行动都 -1：手里的单位全算，牌库里的按这局还能抽到的比例"""
    hand = sum(1 for h in sim.side[c.side]['hand'] if h.type not in ('order', 'location'))
    return 0.6 * (hand + 0.4 * ctx.get('deck_units', 6))


def _sloped_armor(sim, c, ctx):
    best = max((0.5 * ((u.atk or 0) + (u.df or 0)) + 0.3 * (u.atk or 0) for u in _en(sim, c.side)), default=0)
    return max(2.5, 1.5 + 0.6 * best)


def _chain(sim, c, ctx):
    import research_v
    return research_v.chain_hold(sim, c, ctx, hold, allow_option)


def _ready_attackers(sim, side):
    """本回合还能攻击的友方单位数（规则同 sim_rules 的攻击生成：没被压制、本回合没攻击过、
    不是刚部署（有闪击除外）、行动花费付得起；巴格拉季昂会 -1 行动花费，所以按多 1 点指挥点算）"""
    kr = sim.side[side]['kredits'] + 1
    return sum(1 for u in sim.units(side)
               if not u.pinned and u.cant_attack is not None and not u.cant_attack and u.op is not None
               and not sim.attacks.get(u.id, 0) and (u.id not in sim.deployed or u.blitz)
               and (u.op or 0) <= kr)


def _by_the_sword(sim, c, ctx):
    """抽等同于敌方单位数的牌：对面铺得越满越值，手牌空时更值；手牌已快满（>=7）则贬值（抽了也烧牌）"""
    n = len(_en(sim, c.side))
    room = max(0, R.hand_room(sim, c.side))
    return 0.6 * min(n, room, 6)


HOLD = {
    E_ + 'monastyr': 5.0,
    E_ + 'winter_offensive': 4.5,
    E_ + 'strategic_focus': 4.5,
    E_ + 'minority_recruits': 5.0,
    E_ + 'by_the_sword': _by_the_sword,
    E_ + 'front_formation': 4.0,
    E_ + 'soviet_military_research': _chain,
    E_ + 'expanded_soviet_research': _chain,
    E_ + 'advanced_soviet_research': _chain,
    E_ + 'aerosani': lambda sim, c, ctx: 1.0 + 0.5 * min(3, _small_ground(sim, c.side)),
    E_ + 'standard_ammo': _standard_ammo,
    E_ + 'sloped_armor': _sloped_armor,
    E_ + 'stalin_organ': lambda sim, c, ctx: 0.75 * (1.5 + 0.6 * min(5, len(_en(sim, c.side)))) + (
        1.5 if ctx['E'] <= 12 else 0.0),
    # 挑战牌：0 费的柏林会战留到场上有 2 个以上单位再打；迟滞留着等能消灭的目标（行动花费 >=3）
    CH + 'bob': 4.0,
    CH + 'delay': 1.0,
    # 巴格拉季昂：攻击力加成只到回合结束、估值时会扣掉，只有接着打出去的攻击才算数。
    # 原来不留分，0 费没事干时随手打掉（打完单位已攻击过 / 刚部署动不了），12-19 用户说“意义不明”
    CH + 'bagration': 2.5,
}


def allow_move(sim, u):
    """地面单位照旧；炮兵/飞机只在“支援线已满、手里有付得起的单位、上前线不会被对面一回合打死”时推进"""
    if u.type not in MOVE_RANGED:
        return True
    me = sim.me
    my = sim.side[me]
    if len(my['support']) < SUPPORT_MAX:
        return False
    left = my['kredits'] - (u.op or 0)
    if not any(h.type not in (None, 'order', 'countermeasure', 'location') and (h.cost or 0) <= left for h in my['hand']):
        return False
    threat = sum(x.atk or 0 for x in _en(sim, me))
    return threat < (u.df or 0)


def allow(sim, c, ctx):
    """打法层面禁止的出牌"""
    n = c.name
    H = sim.side[c.side]['hq'].df
    if n == E_ + 'front_formation':
        return H >= 10                  # 每回合自伤 1 点，血少时不开
    if n == U_ + '216th_guards':
        return H >= 12                  # 每回合自伤 2 点
    if n == E_ + 'winter_offensive':
        return H > 4 or sim.side['left' if c.side == 'right' else 'right']['hq'].df <= 4
    if n == E_ + 'by_the_sword':
        # 抽等同于敌方单位数：对面单位少时不打；抽完还要给下回合开始的自然抽 1 张留位，不能爆牌
        # （313882 AI 第 12 回合手里 5 张时打出，对面 7 个单位，爆掉 2 张）
        k = len(_en(sim, c.side))
        return k >= 3 and k <= R.hand_room(sim, c.side)      # 打出腾 1 格、自然抽占 1 格，正好抵消
    if n == CH + 'bagration':
        return _ready_attackers(sim, c.side) >= 2   # 本回合还能动手的单位至少 2 个再开
    if n == CH + 'lastfight':
        # 消灭自己支援线再召集 4 个精锐：支援线本身不值钱（或总部告急）才换
        sup = sum((u.atk or 0) + (u.df or 0) for u in sim.side[c.side]['support'])
        return sup <= 14 or H <= 10
    return True


def allow_option(sim, c, t, k, ctx):
    """研发第一层：有压力时选气动雪橇当回合解场，没压力往下研发；第二层标准弹药只在前期且手里有 3 张以上单位时选"""
    n = c.name
    if n in FLIGHTS:
        # 跨越北极的航班：敌方空军 >= 2 选 P-51 野马（战斗机），否则选蚊式 B Mk IV（轰炸机）
        air = sum(1 for u in _en(sim, c.side) if u.type in ('fighter', 'bomber'))
        return k == (0 if air >= 2 else 1)
    if n == E_ + 'soviet_military_research':
        return k == (0 if danger(ctx) else 1)
    if n == E_ + 'expanded_soviet_research':
        units = sum(1 for h in sim.side[c.side]['hand'] if h.type not in ('order', 'location'))
        return k == 1 or (sim.side[c.side]['max_kredits'] < 7 and units >= 3)
    return True


def hold(sim, c, ctx):
    n = c.name
    if n == U_ + '4th_guards_rifles':
        # 在手里会随对面抽牌降费：费用高时等一等更值
        base = HOLD_FRAC * (0.5 * (c.atk or 0) + 0.5 * (c.df or 0) + 1.0)
        return base + (1.5 if (c.cost or 0) > 6 else 0)
    h = HOLD.get(n)
    if h is not None:
        return h(sim, c, ctx) if callable(h) else h
    if c.type == 'order':
        return 0.3 * (c.cost or 0)
    v = 0.5 * (c.atk or 0) + 0.5 * (c.df or 0) + (1.0 if c.guard else 0) + (c.armor or 0) + persist(sim, c, ctx)
    return HOLD_FRAC * v


def persist(sim, u, ctx):
    """我方单位在场上的持续价值（攻防之外）"""
    n = u.name
    mine = [x for x in sim.units(u.side) if x is not u]
    # 216 团/KV-1/装甲列车：在场上时下回合的结算由 eval_extra 精确推演（自伤、抽牌、敌方抽牌伤害、送轻步兵），
    # 这里只给手牌里的它们估一个长期价值（场上的返回 0，免得重复算）
    onboard = not str(u.loc).startswith('hand')
    if n == U_ + '216th_guards':
        if onboard:
            return 0.0
        H = sim.side[u.side]['hq'].df
        if H <= 8:
            return -3.0                 # 血少时每回合自伤是负担
        return 0.5 * _r(ctx) + 1.2 * min(4, len(mine) + 1)   # 每回合抽 1 张；第二次触发升老兵 +3 防御
    if n == U_ + 'kv_1_1941':
        return 0.0 if onboard else 1.2 * _r(ctx)            # 敌方每抽 1 张，打其总部 2 点
    if n == U_ + 'armored_train':
        return 0.0 if onboard else 1.5 * _r(ctx, 4)         # 每回合送 1 个轻步兵
    if n == U_ + '11th_signal_battalion':
        return 1.0 + 0.8 * min(4, len(mine))   # 其他友方阵亡时总部 +2
    if n == U_ + '75th_rifle_regiment':
        return 1.5                      # 被敌方效果指向会复制，对面单体解场打它亏
    if n == U_ + 'bm_13n_us6':
        return 1.0                      # 被攻击时撤退回手牌，对面打它只能换掉一次攻击
    if n == U_ + 'ilyushin_10':
        return 1.5                      # 亡计复活上一个阵亡的陆军
    if n == U_ + 'is_i' and getattr(u, 'returns', False):
        return 3.0                      # 倾斜装甲的 IS-2：回合末回手，同时再复制一个上支援线
    if n == U_ + 'stz_5_katyusha':
        return 1.0 + 0.4 * min(3, len(_en(sim, u.side)))   # 造成对战伤害时按伤害送“爆破”：对面越多越容易触发
    if n == U_ + 'sturmovik_pol':
        return 0.8 * min(4, sum(1 for x in mine if x.name in HEAVY))   # 重甲单位交战后存活 +1+1
    if n == U_ + '85mm_d44':
        return 1.5 + 0.3 * min(4, len(_en(sim, u.side)))   # 压制被伤害的单位和相邻单位：对面铺得满时一炮压一片
    if n == U_ + 'yak_9':
        return 0.8                      # 亡计抽 1 张苏联牌，不怕被换
    if n == U_ + '178th_guard_rifles':
        return 0.8                      # 亡计补一个 89 团到支援线
    return 0.0


def eval_extra(sim, ctx):
    """回合开始/结束效果的推演（客户端自己结算，模拟器没有这个阶段：这里把“我方下回合开始、敌方下回合开始、
    我方回合结束”三个时点的结算折成局面分，只在本卡组生效）。
      216 团：我方下回合开始自伤 2 点 + 抽 1 张（手牌满了就白抽）；血线不够会把自己打死
      KV-1 1941：敌方下回合开始自然抽 1 张 -> 其总部 -2；够斩杀就给大分
      装甲列车：我方回合结束往同一前线送 1 个轻步兵（没位置就没有）"""
    me, e = sim.me, 'left' if sim.me == 'right' else 'right'
    W_ = ctx['plan'].W if ctx.get('plan') else W
    live = [u for u in sim.units(me) if not u.pinned and u.id not in sim.silenced]
    v = 0.0
    n216 = sum(1 for u in live if u.name == U_ + '216th_guards')
    if n216:
        H = sim.side[me]['hq'].df
        sd = 2 * n216
        left = H - ctx.get('T', 0)
        if left - sd <= 0:
            v -= 30                        # 敌方打完剩的血不够自己的 216 团自伤
        v -= W_['my_hq'] * (hq_value_(H) - hq_value_(H - sd))
        room = R.hand_room(sim, me) - 1 - getattr(sim, 'extra_draw', 0)
        v += n216 * 0.5 * _r(ctx) * (1.0 if room >= n216 else 0.2)
    nkv = sum(1 for u in live if u.name == U_ + 'kv_1_1941')
    if nkv:
        E = sim.side[e]['hq'].df
        dmg = 2 * nkv
        if E <= dmg:
            v += 40                        # 敌方回合开始一抽就死
        v += W_['en_hq'] * (hq_value_(E) - hq_value_(E - dmg))
        v += nkv * 0.3 * _r(ctx)           # 之后几回合的持续打脸
    # 后期进攻（12-19 用户）：开到 LATE_S 个指挥点槽以后、本回合开始时自家总部还有 LATE_H 以上，
    # 敌方总部每点血额外加权（基础 en_hq 0.8 -> 1.4），换子不如打脸
    if ctx.get('S', 0) >= LATE_S and ctx.get('H', 0) >= LATE_H:
        v -= LATE_AGGR * hq_value_(sim.side[e]['hq'].df)
    ntr = sum(1 for u in live if u.name == U_ + 'armored_train')
    if ntr:
        free = max(0, 6 - len(sim.side[me]['front']))
        v += min(ntr, free) * 1.0 + ntr * 0.4 * _r(ctx, 4)   # 本回合末的 1/1 + 之后几回合的持续送兵
    return v


def hq_value_(h):
    h = max(0, h)
    return h * 1.0 if h <= 10 else 10 + (h - 10) * 0.5       # 与 planner.hq_value 一致（避免循环导入）


KEEP = {U_ + '97th_rifles', U_ + '178th_guard_rifles', U_ + '55th_rifles', U_ + '289th_gatchina',
        U_ + '11th_signal_battalion', E_ + 'soviet_military_research', U_ + 'bm_13n_us6', U_ + 'stz_5_katyusha'}


def keep(name, cost):
    """起手调度：留低费守线牌，清场和大单位换掉"""
    return name in KEEP or ((cost or 0) <= 3 and not name.startswith(E_))


# 难度加成（native/buffs.py）：挑战模式固定普通档，这两项只为接口完整
OPENING = [U_ + '178th_guard_rifles', U_ + '97th_rifles', U_ + '55th_rifles', U_ + '289th_gatchina',
           U_ + '11th_signal_battalion', U_ + 'stz_5_katyusha', U_ + 'bm_13n_us6']
CORE = [E_ + 'front_formation', U_ + '4th_guards_rifles', U_ + 'kv_1_1941', E_ + 'monastyr', U_ + '216th_guards']
