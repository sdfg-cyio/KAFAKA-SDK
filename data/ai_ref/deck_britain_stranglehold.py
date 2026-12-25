# 打法：英国 + 德国 “英德断水”（手牌/费用/牌库封锁控制；指挥部 伦敦，无特效）
# 思路：
#   1. 断水封锁：奇袭（敌手牌+2费）、截断（敌部署后清零余费）、空袭（弹回部署单位+随机弃1）、
#      军情五处/HMS 贝尔法斯特号/战争迷雾/女王直属（把牌/单位塞回牌库顶卡死对手抽牌）、
#      狼群战术（弹回+弃1）、道丁系统/ULTRA 反制、炮击（降槽+全敌压制1伤）；
#   2. 解场与防御：第 9 突击队压到 1 血配爆破/炮击/观察员/高潮迭起清场；魅力男孩（3/6 守护+总部4）与
#      诚挚问候（+6抽2）撑起血线；空中男爵抓空军；He 219 / Hs 129 部署效果战斗抢空优与返场；
#   3. 资源与收尾：46 突击队/第 20 装甲掷弹兵团/闪击战法+竞争战法补充生物群，蚊式 B/F 攻防转换，
#      RAF 野马（注意对友方非英国牌+2费的光环顺序），皇家研发链根据场面灵活取舍（雷达/合成橡胶/主动声呐/布莱切利），
#      贝尔法斯特/战争迷雾/女王直属也可清走敌方守护助大怪斩杀，或缺牌时回收友方高价值部署复用。
# 卡牌效果在 cards_britain.py / cards_germany.py；这里只放“这套卡组看重什么”（卡组隔离）
import sim_rules as R
import card_rules
from live_ai import guarded

NAME = 'britain_stranglehold'
DECK_CODE = '%%21|0B0m0w3b3deFgvhDlroosQw7;0l0s2N3j45mUnwoPoxqYsRtWvhyH;;;'
HQ = 'card_location_london'
TITLE = '英德断水'
COMMANDER = 'U-2501'
AVATAR = 'avatar_grey_wolf'
MAIN, ALLY = 'Britain', 'germany'
ARCHETYPE = 'control'                   # 控制卡组（不是快攻，开 KARDS_NO_RUSH 时仍会轮换到）
SYNTHETIC_RUBBER_ANY = True             # 本套无流星：允许合成橡胶在卡组内指向友方单位

# 控制卡组：自保和解场较重，同时靠高攻单位/清路压死对手
W = {'my_hq': 1.15, 'en_hq': 0.9, 'threat': 1.25, 'front': 1.0, 'board': 1.0}
SLOT_R, SLOT_V = 10, 1.0
HOLD_FRAC = 0.5
FRONT_PRESSURE = 0.3                    # 前线地面单位下回合打总部的威胁：每点攻击（不超过对面总部血量）值多少分
FACE_V = 0.4                            # 本回合每打掉敌方总部 1 点血的额外加分（让进攻单位愿意打脸而不是清废物）
EXPOSE_K = 0.6                          # 单位下回合大概率被打死时，场上价值打的折扣（没有闪击，放下来就是等着挨打）
DANGER_DMG = 7
BURN_V = 1.5

E_, U_ = 'card_event_', 'card_unit_'
AOE = {E_ + 'shelling', E_ + 'forward_observers', E_ + 'wave_after_wave'}
NEED_ENEMY = AOE | {E_ + 'monty', E_ + 'wolfpack'}
BOUNCE_ALLY_REUSE = {
    U_ + 'the_glamour_boys', U_ + '20_panzergrenadier', U_ + 'heinkel_he_219',
    U_ + 'henschel_he_129', U_ + 'no_9_commando', U_ + 'queens_own',
}
CHEAP_SPELL_COMBO = {E_ + 'blast', E_ + 'monty', E_ + 'raid', E_ + 'stranglehold', E_ + 'plan', E_ + 'blitz_doctrine'}


def _e(side):
    return 'left' if side == 'right' else 'right'


def _en_units(sim, side):
    return sim.units(_e(side))


def _en_slots(sim, side):
    return sim.side[_e(side)]['max_kredits']


def _en_hand_n(sim, side):
    return len(sim.side[_e(side)]['hand'])


def _in_hand(sim, side, name):
    return any(h.name == name for h in sim.side[side]['hand'])


def danger(ctx):
    return ctx.get('T', 0) >= DANGER_DMG or ctx.get('T', 0) >= ctx.get('H', 20)


def _sweep(base, per_unit):
    """群伤留牌价值：场上敌方单位越多，越想先握手里打在最赚的时候（但威胁大/怪多时直接打掉）"""
    def f(sim, c, ctx):
        n = len(_en_units(sim, c.side))
        if danger(ctx) or n >= 3:
            return base
        return base + per_unit * (2 - min(2, n))
    return f


def _wave_hold(sim, c, ctx):
    en = _en_units(sim, c.side)
    big = sum(1 for u in en if 2 < (u.df or 0) <= 4)
    has_cheap = any(h.name in CHEAP_SPELL_COMBO and (h.cost or 0) + (c.cost or 6) <= sim.side[c.side]['kredits']
                    for h in sim.side[c.side]['hand'] if h is not c)
    if sim.played == 1 and len(en) >= 2:
        return 1.2
    if big >= 2 and has_cheap and sim.played == 0:
        return 3.4                        # 留着配合低费指令触发 4 伤清场
    return _sweep(1.5, 0.7)(sim, c, ctx)


def _bletchley(sim, c, ctx):
    en_u = [u for u in _en_units(sim, c.side) if (u.cost or 0) <= 5]
    cheap_val = sum(min(1.2, 0.35 * ((u.atk or 0) + (u.df or 0))) for u in en_u)
    return 1.8 + min(3.2, cheap_val)


def _rubber_hold(sim, c, ctx):
    best = 0.0
    for u in sim.units(c.side):
        gain_atk = max(0, ((u.df or 0) + 4) - (u.atk or 0))
        if gain_atk >= 4 or (u.guard and (u.df or 0) >= 5):
            best = max(best, 1.8 + 0.25 * gain_atk)
    return max(1.0, best * 0.7)


def _chain(sim, c, ctx):
    import research_v
    return research_v.chain_hold(sim, c, ctx, card_hold, allow_option)


HOLD = {
    # 断水与反制
    E_ + 'raid': lambda sim, c, ctx: 0.7 + 0.15 * min(4, _en_hand_n(sim, c.side)),
    E_ + 'mi_5': lambda sim, c, ctx: 1.4 if _en_hand_n(sim, c.side) > 0 else 2.2,
    E_ + 'stranglehold': lambda sim, c, ctx: 2.0 if _en_slots(sim, c.side) >= 5 else 2.6,
    E_ + 'airstrike_new': 1.8,
    E_ + 'dowding_system': 1.2,
    E_ + 'ultra': 2.0,
    E_ + 'wolfpack': lambda sim, c, ctx: 2.2 if _en_units(sim, c.side) else 2.8,
    E_ + 'hms_belfast': 2.1,
    E_ + 'fog_of_war': 2.2,
    # 解场 / 压制 / 续航
    E_ + 'monty': 1.0,
    E_ + 'blast': 0.5,
    E_ + 'plan': 0.5,
    E_ + 'forward_observers': lambda sim, c, ctx: _sweep(1.2, 0.6)(sim, c, ctx) - (0.3 if sim.memo.get('brit_last') else 0),
    E_ + 'shelling': _sweep(1.8, 0.7),
    E_ + 'wave_after_wave': _wave_hold,
    E_ + 'sky_barons': lambda sim, c, ctx: 1.6 if any(u.type in ('fighter', 'bomber') for u in _en_units(sim, c.side)) else 2.4,
    E_ + 'sincerely_yours': lambda sim, c, ctx: 1.2 if (sim.side[c.side]['hq'].df <= 14 or len(sim.side[c.side]['hand']) <= 4) else 2.0,
    # 德国坦克线
    E_ + 'blitz_doctrine': 1.0,
    E_ + 'contest_doctrine': 1.5,
    E_ + 'combined_arms': 1.1,
    # 研发链
    E_ + 'royal_research': _chain,
    E_ + 'expanded_royal_research': _chain,
    E_ + 'advanced_royal_research': _chain,
    E_ + 'radar': lambda sim, c, ctx: 0.9 if (sim.side[c.side]['hq'].df <= 15 or danger(ctx)) else 1.3,
    E_ + 'synthetic_rubber': _rubber_hold,
    E_ + 'active_sonar': lambda sim, c, ctx: 1.5 + 0.25 * min(4, _en_hand_n(sim, c.side)),
    E_ + 'bletchley_park': _bletchley,
}


def eval_extra(sim, ctx):
    """截断埋下的价值：cards_germany 里截断 play 没有即时收益（估值 0），只扣掉手牌 HOLD 就永远不埋。
    这里按敌方槽位折算（对方大回合部署后剩余指挥点全清）；之前埋的也在 cm_names 里，对各方案是同一常数，不影响取舍"""
    v = 0.0
    if E_ + 'stranglehold' in sim.cm_names:
        v += 1.0 + 0.3 * min(10, sim.side[_e(sim.me)]['max_kredits'])
    # 本回合已打掉的敌方总部血，每点额外加分：基础估值里总部 10 血以上每点只值 0.45，
    # 而清掉一个 1/3 的废物突击队（攻防 + 威胁 + “前线有人”）能到 3 分以上，轰炸机宁可去清废物也不打脸
    # （手机日志 281168：蚊式 B 4 攻不打总部，去打 1 费突击队）。总部危险时不加（先保命）
    if not danger(ctx):
        v += FACE_V * max(0, min(24, ctx.get('E', 0) - sim.side[_e(sim.me)]['hq'].df))
    return v


def card_hold(sim, c, ctx):
    n = c.name
    h = HOLD.get(n)
    if h is not None:
        return h(sim, c, ctx) if callable(h) else h
    if c.type == 'order':
        return 0.3 * (c.cost or 0)
    v = 0.5 * (c.atk or 0) + 0.5 * (c.df or 0) + (1.0 if c.guard else 0) + (c.armor or 0) + _persist(sim, c, ctx)
    if n == U_ + 'no_46_commando':
        v += 1.2
    elif n == U_ + 'no_9_commando':
        v += 1.4
    elif n == U_ + 'the_glamour_boys':
        v += 1.6
    elif n == U_ + '20_panzergrenadier':
        v += 1.8
    elif n in (U_ + 'heinkel_he_219', U_ + 'henschel_he_129'):
        v += 2.2
    elif n == U_ + 'queens_own':
        v += 2.8
    elif n == U_ + 'raf_mustang':
        # 手里德国牌多时稍微扣减野马急着留/急着拍的冲动
        de_n = sum(1 for x in sim.side[c.side]['hand'] if x is not c and (x.faction or '') != 'Britain')
        v -= 0.35 * min(3, de_n)
    return HOLD_FRAC * v


def hold(sim, c, ctx):
    return card_hold(sim, c, ctx)


def _front_pressure(sim, u):
    """前线地面单位下回合能打对面总部。步兵/坦克在支援线打不到总部，不给这一项它们就一直站在后排
    （手机日志 148587：魅力男孩 3/6 在支援线站了 4 回合没动；别的卡组的 persist 都有这一项）"""
    if not (u.loc or '').startswith('front') or u.type not in ('infantry', 'tank', 'artillery'):
        return 0.0
    atk = max(0, (u.atk or 0) - sim.temp.get(u.id, 0))
    return FRONT_PRESSURE * min(atk, max(0, sim.side[_e(u.side)]['hq'].df))


def exposure(sim, u):
    """u 下个敌方回合被打死的粗估概率（0~1）。这套的单位几乎都没有闪击：放下来的当回合不能动，
    对面回合先挨打。能打到它的：火炮/轰炸机（无视守护）、战斗机、对面前线的单位打我方支援线、
    对面支援线的单位打我方前线（坦克还能先上前线再打支援线）；被相邻守护单位挡住时只算火炮/轰炸机"""
    e = _e(u.side)
    in_front = (u.loc or '').startswith('front')
    my = sim.side[u.side]
    line = my['front'] if in_front else my['support']
    shielded = (not u.guard and u in line and any(x.guard for x in line)
                and id(u) in guarded(line, None if in_front else my['hq']))
    dmg = 0
    for x in sim.units(e):
        if x.pinned or x.cant_attack or not x.atk:
            continue
        a = max(0, (x.atk or 0) - sim.temp.get(x.id, 0) - (u.armor or 0))
        if x.type in ('artillery', 'bomber'):
            dmg += a
        elif shielded:
            continue
        elif x.type == 'fighter':
            dmg += a
        elif (x.loc or '').startswith('front'):
            dmg += 0 if in_front else a          # 前线单位打对面支援线
        elif in_front or x.type == 'tank':
            dmg += a                             # 支援线单位打对面前线；坦克可以先上前线再打支援线
    risk = min(1.0, dmg / max(1, u.df or 1)) ** 1.5
    return min(1.0, risk + 0.05 * min(3, len(sim.side[e]['hand'])))


def _body(u):
    return 0.5 * (u.atk or 0) + 0.5 * (u.df or 0) + (1.0 if u.guard else 0)


def persist(sim, u, ctx):
    v = _front_pressure(sim, u) + _persist(sim, u, ctx)
    if u.type != 'location':
        # 1~2 费的小单位（部署效果已经拿到了）死了不心疼，按费用折算：4 费以上才全额扣
        v -= EXPOSE_K * exposure(sim, u) * _body(u) * min(1.0, (u.cost or 0) / 4.0)
    return v


def _persist(sim, u, ctx):
    """在场单位持续价值：蚊式攻防互换、野马被指/攻抽牌（注意对非英国手牌+2费光环）、高威胁大怪"""
    n = u.name
    if n == U_ + 'mosquito_bomber':
        return 1.2                            # 回合结束转 4/4 伏击
    if n == U_ + 'mosquito_fighter':
        return 1.2                            # 回合结束转 4/3 闪击
    if n == U_ + 'raf_mustang':
        de_n = sum(1 for h in sim.side[u.side]['hand'] if (h.faction or '') != 'Britain')
        return 0.9 - 0.35 * min(3, de_n)      # 抽牌收益 vs 非英国手牌+2费惩罚
    return 0.0


def _ally_reuse_ok(sim, c, u, ctx):
    """HMS 贝尔法斯特号 / 战争迷雾 什么时候允许指向友方单位：
    - 不能拆掉己方唯一前线防线（且敌方没前线外危险或我方危险时）
    - 仅在缺牌（手牌<=3）或目标属于高价值部署/大身材且残血（df<=2）或非危险局主动回洗高价值部署时允许"""
    if u is None or u.side != c.side:
        return False
    my = sim.side[c.side]
    sole_front = (u.loc or '') == 'front' and len(my['front']) <= 1
    if sole_front and _en_units(sim, c.side):
        return False
    hand_n = len(my['hand'])
    if danger(ctx) and (u.df or 0) > 2:
        return False
    if (u.df or 0) <= 2 and ((u.cost or 0) >= 4 or u.name in BOUNCE_ALLY_REUSE):
        return True
    # 回手/回牌库再部署能赚：受过伤（数值回到卡面）或“部署：”效果强（能再享受一次），不是单位越大越值
    if card_rules.friendly_reuse_value(u) >= REUSE_MIN_V:
        return True
    if hand_n <= 3 and u.name in BOUNCE_ALLY_REUSE and len(sim.units(c.side)) >= 2:
        return True
    return False


def _rubber_target_ok(sim, u):
    """合成橡胶目标筛选：+4 防后攻击=防御，必须能明显抬高战力（或给高防守护变成大墙/当回合打脸）"""
    if u is None:
        return False
    new_df = (u.df or 0) + 4
    gain_atk = new_df - (u.atk or 0)
    can_hit = (not u.pinned and not u.cant_attack and sim.attacks.get(u.id, 0) < (2 if u.fury else 1)
               and (u.id not in sim.deployed or u.blitz))
    return gain_atk >= 4 or (can_hit and gain_atk >= 3) or (u.guard and (u.df or 0) >= 5)


def allow(sim, c, ctx):
    n = c.name
    if n in NEED_ENEMY:
        return bool(_en_units(sim, c.side))
    if n == E_ + 'sky_barons':
        return any(u.type in ('fighter', 'bomber') for u in _en_units(sim, c.side))
    if n == E_ + 'stranglehold':
        # 前期敌方槽位<5且不危险时没必要早挂截断；满手时允许打出防爆牌
        return _en_slots(sim, c.side) >= 5 or danger(ctx) or len(sim.side[c.side]['hand']) >= 8
    if n == E_ + 'raid':
        return _en_hand_n(sim, c.side) > 0 or len(sim.side[c.side]['hand']) >= 8
    if n == E_ + 'mi_5':
        return _en_hand_n(sim, c.side) > 0 or len(sim.side[c.side]['hand']) <= 3
    if n == E_ + 'combined_arms':
        return any(u.type == 'tank' for u in sim.units(c.side))
    if n == E_ + 'synthetic_rubber':
        return any(_rubber_target_ok(sim, u) for u in sim.units(c.side))
    if n == U_ + '20_panzergrenadier':
        # 避免满 8/9 手牌时白白爆掉送的两张牌（紧急情况除外）
        return len(sim.side[c.side]['hand']) <= 8 or danger(ctx)
    if n == U_ + 'no_9_commando':
        return _commando9_ok(sim, c)
    return True


def _junk(x):
    """打掉也没什么意义的敌方小单位：1 费左右、1 攻以下、没有持续效果、不是守护
    （部署效果已经用过的突击队 / 通信兵那一类，不挡路时不值得浪费一次攻击）"""
    import planner
    return ((x.atk or 0) <= 1 and (x.cost or 0) <= 2 and not x.guard and x.type != 'location'
            and planner.enemy_engine_v(x) < 1.0)


def allow_attack(sim, u, t):
    """总部打得到时，不拿攻击去清废物（手机日志 281168：4 攻的蚊式 B 去打 1 费突击队，对面总部满血）。
    总部危险时放开；废物挡在前面、总部被守护/打不到时照常清（那是在开路）。
    注意：贪心兜底（live_ai.gen_actions）传进来的是快照不是 Sim，没有 ctx"""
    if t is None or not _junk(t):
        return True
    if danger(getattr(sim, 'ctx', None) or {}):
        return True
    import live_ai
    return None not in live_ai.attack_targets(sim, u.side, u)


def _key_target(x):
    """第 9 突击队的值得目标：又大又重要的单位（高防，或高攻/高费，或有持续效果的引擎）。
    1~2 费的小单位压到 1 血没意义，这张牌留着对付大的"""
    if x.type == 'location' or x.covert or (x.df or 0) <= 1:
        return False
    import planner
    if (x.df or 0) >= 3 and ((x.atk or 0) >= 3 or (x.cost or 0) >= 4):
        return True
    return (x.df or 0) >= 2 and planner.enemy_engine_v(x) >= 1.5


# 能给压到 1 血的单位补最后一刀的伤害指令（费用够才算）
FINISH_ORDERS = {E_ + 'blast', E_ + 'forward_observers', E_ + 'shelling', E_ + 'wave_after_wave'}


def _commando9_ok(sim, c):
    """只有场上有值得压的大单位、并且这回合能补上最后一刀时才下第 9 突击队
    （手机日志里它开局 1 费就随手下在没用的目标上；它的价值是给爆破/炮击/观察员/高潮迭起清大怪铺路）"""
    import live_ai
    my = sim.side[c.side]
    targets = [x for x in _en_units(sim, c.side) if _key_target(x)]
    if not targets:
        return False
    left = my['kredits'] - (c.cost or 0)
    if any(h.name in FINISH_ORDERS and (h.cost or 0) <= left for h in my['hand']):
        return True
    for u in sim.units(c.side):          # 场上已有能动手的单位也行
        if u.pinned or u.cant_attack or not u.atk or u.id in sim.deployed or (u.op or 0) > left:
            continue
        if any(t is not None and t in targets for t in live_ai.attack_targets(sim, c.side, u)):
            return True
    return False


BOUNCE_MIN_COST = {E_ + 'hms_belfast': 4, E_ + 'fog_of_war': 3, E_ + 'wolfpack': 3}


def _buffed(x):
    """目标比卡面多了多少攻防（被加成过的单位，弹回能把增益一起清掉）"""
    import card_db
    d = card_db.get(x.name) or {}
    return (x.atk or 0) + (x.df or 0) - (d.get('attack') or 0) - (d.get('defense') or 0)


HIGH_BOUNCE_V = 3.6        # 对方重新部署的价值（card_rules.bounce_value）达到这个数 = 高价值单位
REUSE_MIN_V = 0.8          # 友方回手再部署的净收益（card_rules.friendly_reuse_value）至少这么多才值得


def _high_value(x):
    """高价值敌方单位：身材大 / 部署效果强 / 有持续效果的引擎 / 费用高。弹回它等于白送对方一次（甚至两次）部署"""
    import planner
    return (card_rules.bounce_value(x) >= HIGH_BOUNCE_V or card_rules.deploy_effect_v(x.name) >= 1.5
            or planner.enemy_engine_v(x) >= 1.5 or (x.cost or 0) >= 6)


def _lethal_if_removed(sim, c, x):
    """拿掉 x（守护/挡路单位）之后，这回合剩下的指挥点够不够把对方总部直接打死"""
    import effects
    s2 = sim.clone()
    c2, x2 = s2.find(c.id), s2.find(x.id)
    if c2 is None or x2 is None:
        return False
    s2.side[c.side]['kredits'] -= effects.cost(s2, c2)
    if s2.side[c.side]['kredits'] < 0:
        return False
    R.destroy(s2, x2, removed=True)
    need = s2.side[_e(c.side)]['hq'].df
    hits = {}
    for a in R.legal(s2):
        if a[0] == 'attack' and a[2] is None:
            hits[a[1].id] = a[1]
    kr, total = s2.side[c.side]['kredits'], 0
    for u in sorted(hits.values(), key=lambda u: -(u.atk or 0) / max(1, u.op or 1)):
        if (u.op or 0) <= kr:
            kr -= u.op or 0
            total += (u.atk or 0) * (2 if u.fury else 1)
    return total >= need


def _saves_me(sim, c, x):
    """不拿掉 x 我方总部下回合就被打死（或只剩 3 血以内），拿掉它能明显降威胁（planner.threat 估敌方下回合伤害）"""
    import planner
    s2 = sim.clone()
    x2 = s2.find(x.id)
    if x2 is None:
        return False
    H = sim.side[c.side]['hq'].df
    t1 = planner.threat(sim)
    if t1 < H - 3:
        return False
    R.destroy(s2, x2, removed=True)
    t2 = planner.threat(s2)
    return (t1 >= H and t2 < H) or t1 - t2 >= 3


def _bounce_worth(sim, c, x, ctx):
    """弹回/移除敌方单位值不值。优先级（用户 2026-12-12）：
      1. 对方的低价值单位：它们的复制占掉对方 2 次抽牌（战争迷雾）而对方赚不到什么；
      2. 己方受伤 / 部署效果强的单位（_ally_reuse_ok，另一个分支）；
      3. 对方的高价值单位：只在“必需”时才动——不回手我方下回合就要被打死（danger），
         或者拿掉它这回合就能直接打死对方（_lethal_if_removed）。
    原来人机一怕某个大单位就把它弹走，等于白送对方 2 次部署（部署效果还会再触发）。
    低价值里仍要求费用够高：这类牌自己要 3~4 费还搭一张牌，打 1~2 费的小单位亏节奏
    （手机日志 281168：4 费贝尔法斯特/狼群对一个 2 费突击队用了 3 次，我方 4 费白花）。"""
    if x.type == 'location' or x.side == c.side:
        return False
    if _saves_me(sim, c, x) or _lethal_if_removed(sim, c, x):
        return True
    if _high_value(x):
        return False
    if danger(ctx):
        return True
    return (x.cost or 0) >= BOUNCE_MIN_COST.get(c.name, 4) or _buffed(x) >= 3


def allow_option(sim, c, t, k, ctx):
    n = c.name
    if n == E_ + 'royal_research':
        # 低血或受威胁时选雷达(0)，局面平稳选扩展皇家研发(1)
        safe = not danger(ctx) and sim.side[c.side]['hq'].df >= 15
        return k == (1 if safe else 0)
    if n == E_ + 'expanded_royal_research':
        # 场上有优质橡胶目标或槽位偏少且需节奏支撑时选合成橡胶(0)，否则冲高级研发(1)
        has_rubber_tgt = any(_rubber_target_ok(sim, u) for u in sim.units(c.side))
        S = sim.side[c.side]['max_kredits']
        if has_rubber_tgt and (danger(ctx) or S < 9 or any(u.guard and (u.df or 0) >= 5 for u in sim.units(c.side))):
            return k == 0
        return k == 1 or (S < 8 and has_rubber_tgt)
    if n == E_ + 'advanced_royal_research':
        # 11 槽以上且敌方小费牌多选布莱切利(1)，其余（需要立刻 0 费压场+加费断水）选主动声呐(0)
        S = sim.side[c.side]['max_kredits']
        en_small = sum(1 for u in _en_units(sim, c.side) if (u.cost or 0) <= 5)
        if S >= 11 and not danger(ctx) and (en_small >= 2 or _en_hand_n(sim, c.side) >= 4):
            return k == 1
        return k == 0
    if n == E_ + 'synthetic_rubber':
        return _rubber_target_ok(sim, sim.find(t))
    if n in (E_ + 'hms_belfast', E_ + 'fog_of_war', E_ + 'wolfpack'):
        x = sim.find(t)
        if x is None:
            return False
        if x.side != c.side:
            return _bounce_worth(sim, c, x, ctx)
        return n != E_ + 'wolfpack' and _ally_reuse_ok(sim, c, x, ctx)
    if n == U_ + 'no_9_commando':
        x = sim.find(t)
        # 尽量把敌方单位防>1的变成1，避免全部本来就1血时浪费目标（全员1血则允许随便点一个）
        if x is not None and (x.df or 0) <= 1:
            return not any((u.df or 0) > 1 for u in _en_units(sim, c.side))
        return True
    return True


def keep(name, cost):
    """起手调度保留：低费站场、断水干扰与研发启动牌"""
    return name in KEEP or ((cost or 0) <= 3 and name not in {E_ + 'dowding_system', E_ + 'ultra', E_ + 'mi_5'})


KEEP = {
    U_ + 'no_46_commando', U_ + 'no_9_commando', E_ + 'raid', E_ + 'monty',
    E_ + 'blitz_doctrine', E_ + 'royal_research', E_ + 'airstrike_new', E_ + 'mi_5',
}

# 老兵及以上难度起手候选池
OPENING = [
    U_ + 'no_46_commando', U_ + 'no_9_commando', E_ + 'raid', E_ + 'blitz_doctrine',
    E_ + 'royal_research', E_ + 'mi_5', E_ + 'airstrike_new', U_ + 'mosquito_bomber',
]

# 地狱难度核心打印池（费用最高 Queens Own 同时作为默认招牌牌候选）
CORE = [
    U_ + 'queens_own', E_ + 'wave_after_wave', E_ + 'shelling',
    U_ + 'heinkel_he_219', U_ + 'henschel_he_129',
]
