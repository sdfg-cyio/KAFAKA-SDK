# 打法：德国 + 美国 加费（指挥部 阿登）
# 思路（2026-11 用户重制版）：前期战争机器/战争需要/反潜巡逻跳费，158 补给营/He 115/三号 H/恩尼格玛过牌，
# 斩草除根清铺场；中期闪击战法+竞争战法铺坦克体系，20/40 装甲掷弹兵团、Fw 190、Hs 129、灰猎犬师控场，
# 转变攻击 0 费回手复用部署；提尔皮茨+希佩尔封锁对手展开；
# 后期阿尔卑斯要塞救命、一触即溃/利奥波德清/弹场，战争海军/俾斯麦/彗星收尾。
# 卡牌效果在 cards_germany.py；这里只放“这套卡组看重什么”的数值
NAME = 'germany_ramp'
# 2026-11 用户重制版
DECK_CODE = '%%15|2L2Q343b3N3Y4zeYgUianDoKtgu0wJz6;2Z3n4smInwofoPvh;j1;bK'
HQ = 'card_location_ardennes_waw'   # 客户端无正式版但泽，沿用阿登（无特效）
TITLE = '德美跳'
COMMANDER = '逸见艾丽卡'
AVATAR = 'avatar_blitzmadel'            # 闪电女孩
MAIN, ALLY = 'Germany', 'usa'

# 加费控制：前期自保跳费，后期靠封锁/弹回/直伤收尾
W = {'my_hq': 1.1, 'en_hq': 0.9, 'threat': 1.2, 'front': 1.2, 'board': 1.0}
FRONT_PRESSURE = 0.3
SLOT_R, SLOT_V = 12, 1.5
HOLD_FRAC = 0.5
DANGER_DMG = 7

E_, U_ = 'card_event_', 'card_unit_'
EPHEMERAL = {U_ + 'comet'}              # 回合结束回手：场上不计基础攻防，靠 eval_extra 保护不送死


def _r(ctx, n=5):
    return min(ctx.get('R', 6), n)


def _e(side):
    return 'left' if side == 'right' else 'right'


def eval_extra(sim, ctx):
    """彗星回合结束回手，保护其不白白送掉"""
    return sum(hold(sim, u, ctx) * _r(ctx, 3) for u in sim.units(sim.me) if u.name in EPHEMERAL)


def danger(ctx):
    """敌方下回合能打到总部 >= 7 点，或足以斩杀"""
    return ctx.get('T', 0) >= DANGER_DMG or ctx.get('T', 0) >= ctx.get('H', 20)


def _en_units(sim, side):
    return sim.units(_e(side))


def _en_value(sim, side):
    """敌方场面总价值（攻防和）"""
    return sum((u.atk or 0) + max(0, u.df or 0) for u in _en_units(sim, side))


def _bismarck_now(sim, side, ctx):
    """俾斯麦现在打出去的价值：对方总部掉 8 点（按 planner 的总部估值曲线）"""
    import planner
    e = sim.side[_e(side)]['hq'].df
    return W['en_hq'] * (planner.hq_value(e) - planner.hq_value(e - 8))


def _kriegsmarine_now(sim, side):
    import planner
    e = _e(side)
    n = len(sim.side[e]['hand'])
    hp = sim.side[e]['hq'].df
    return W['en_hq'] * (planner.hq_value(hp) - planner.hq_value(hp - n)) + (1.5 if n else 0.0)


def _big_in_hand(sim, side):
    return sum(1 for h in sim.side[side]['hand'] if (h.cost or 0) >= 9 and h.name != '?')


def _chain(sim, c, ctx):
    import research_v
    return research_v.chain_hold(sim, c, ctx, hold, allow_option)


# 有值得重复触发部署效果的高价值友军（供转变攻击 / 第 40 团判断用）
BOUNCE_ALLY_DEPLOY = {
    U_ + 'railway_gun_leopold', U_ + 'fw_190_f', U_ + 'henschel_he_129',
    U_ + 'panzer_iii_h', U_ + '20_panzergrenadier', U_ + 'b_24_j',
    U_ + '40_panzergrenadier',
}


def _spent_this_turn(sim, u):
    """单位本回合已经无法再攻击（或不是能打的单位）：避免未攻击就先被转变攻击/40团回手白亏攻击"""
    return bool(u.pinned or u.cant_attack or sim.attacks.get(u.id, 0) >= (2 if u.fury else 1)
                or (u.id in sim.deployed and not u.blitz))


def _sole_front(sim, u):
    return (u.loc or '') == 'front' and len(sim.side[u.side]['front']) <= 1


def _shifting_target_ok(sim, c, u):
    """转变攻击只回手真正赚的友军：
    - 绝不回手 1~2 费小身板（狮鹫/35t/二号A/He 115 等）或唯一守在前线的单位；
    - 从前线回手时必须支援线还有空位（否则回手后 0 费也放不下来）；
    - 要求目标已经打完（或本回合无法攻击），且属于以下之一：
      1) 残血（df<=2）的高价值单位（救命兼满血复用）；
      2) 有明确高收益的重复部署（利奥波德对面>=2怪、Fw 190 对面有陆军、B-24J 对面>=2怪、Hs 129 对面有怪、三号H/20团缺牌时）"""
    if u is None or u.side != c.side or _sole_front(sim, u):
        return False
    if (u.loc or '') == 'front' and len(sim.side[c.side]['support']) >= 4:
        return False
    if u.name not in BOUNCE_ALLY_DEPLOY and not ((u.cost or 0) >= 5 and (u.df or 0) <= 2):
        return False
    if not _spent_this_turn(sim, u):
        return False
    en = _en_units(sim, c.side)
    hand_n = len(sim.side[c.side]['hand'])
    if u.name == U_ + '20_panzergrenadier':
        return hand_n <= 6 and ((u.df or 0) <= 2 or sim.side[c.side]['kredits'] >= 4)
    if (u.df or 0) <= 2 and (u.cost or 0) >= 4:
        return True
    if u.name == U_ + 'railway_gun_leopold':
        return len(en) >= 2
    if u.name == U_ + 'fw_190_f':
        return any(x.type in ('infantry', 'tank', 'artillery') for x in en)
    if u.name == U_ + 'henschel_he_129':
        return bool(en)
    if u.name == U_ + 'b_24_j':
        return len(en) >= 2
    if u.name == U_ + '40_panzergrenadier':
        return bool(en)
    if u.name == U_ + 'panzer_iii_h':
        return hand_n <= 5
    return False


def _alpen_hold(sim, c, ctx):
    """阿尔卑斯要塞留牌价值：下回合有致命威胁时 0.0 必开；平时看血量<=10越往下越容易开，否则捏着"""
    H = sim.side[c.side]['hq'].df
    T = ctx.get('T', 0)
    if T >= H:
        return 0.0
    if danger(ctx) and H <= 16:
        return max(0.3, 1.5 - 0.15 * max(0, 14 - H))
    if H <= 10:
        return max(0.2, 2.0 - 0.35 * (10 - H))
    return 6.0


HOLD = {
    E_ + 'the_war_machine': 0.0,          # 加槽价值由 slot_value 算
    E_ + 'in_hour_of_need': 0.0,
    E_ + 'asw_patrol': 0.0,
    E_ + 'production_order': 0.6,
    E_ + 'blitz_doctrine': 1.0,
    E_ + 'contest_doctrine': 1.0,         # 原 2.5 == play gain 导致差值 -0.05 永远不打
    E_ + 'shifting_attack': 2.0,
    E_ + 'spoils_of_war': 1.0,
    E_ + 'combined_arms': 0.8,
    E_ + 'root_out_the_enemy': 1.5,
    E_ + 'enigma': 2.5,
    E_ + 'sky_barons': 2.5,
    E_ + 'tirpitz': lambda sim, c, ctx: max(0.5, 2.5 - (1.5 if sim.side[_e(c.side)]['hand'] else 0.0)),
    E_ + 'admiral_hipper': 3.5,
    # 阿尔卑斯要塞：救命牌，健康血量且无威胁时留着别空烧 10 张牌库
    E_ + 'alpenfestung': _alpen_hold,
    # 战争海军：对方手牌越多直伤越高，捏到对方手牌 >= 4 或能斩杀时再轰
    E_ + 'kriegsmarine': lambda sim, c, ctx: 0.8 * _kriegsmarine_now(sim, c.side)
        if len(sim.side[_e(c.side)]['hand']) >= 4 else 3.5,
    E_ + 'bismarck': lambda sim, c, ctx: 0.85 * _bismarck_now(sim, c.side, ctx),
    E_ + 'capitulation': 6.0,
    E_ + 'reich_research': lambda sim, c, ctx: _chain(sim, c, ctx),
    E_ + 'expanded_reich_research': lambda sim, c, ctx: _chain(sim, c, ctx),
    E_ + 'advanced_reich_research': lambda sim, c, ctx: _chain(sim, c, ctx),
    E_ + 'v1_flying_bomb': lambda sim, c, ctx: 1.0 + 0.5 * max(
        [0.5 * ((u.atk or 0) + (u.df or 0)) for u in _en_units(sim, c.side) if (u.cost or 0) <= 3] or [0]),
    E_ + 'synthetic_oil': lambda sim, c, ctx: 1.0 + 2.0 * min(2, _big_in_hand(sim, c.side)),
    E_ + 'type_xxi_boat': lambda sim, c, ctx: 3.5 + 0.5 * max(
        [0.5 * ((u.atk or 0) + (u.df or 0)) for u in _en_units(sim, c.side)] or [0]),
    E_ + 'uranium_club': lambda sim, c, ctx: 4.5 + 1.0 * len(_en_units(sim, c.side)),
    U_ + 'comet': 2.5,
    U_ + 'railway_gun_leopold': 3.5,      # 不能等于场上 6/4 的 5.0，否则 40 团以为无损回手利奥波德
    U_ + 'b_24_d': 2.5,
    U_ + 'b_24_j': 2.2,
}


def allow(sim, c, ctx):
    """打法层面禁止的出牌"""
    import effects
    n = c.name
    H = sim.side[c.side]['hq'].df
    en = _en_units(sim, c.side)
    if n == E_ + 'capitulation':
        return len(en) >= 2
    if n == U_ + 'railway_gun_leopold':
        return len(en) >= 2 or effects.cost(sim, c) == 0
    if n == E_ + 'enigma':
        return len(sim.side[_e(c.side)]['hand']) - (len(sim.side[c.side]['hand']) - 1) >= 2
    if n == E_ + 'alpenfestung':
        # 救命牌：下回合有致命/严重场面危险（danger(ctx) 且 H < 20），或血量降到 <=10（越往下越容易开）
        left = sim.deck_n.get(c.side)
        T = ctx.get('T', 0)
        if left is not None and left <= 3 and T < H and H > 6:
            return False
        return T >= H or (H < 20 and danger(ctx)) or H <= 10
    if n == E_ + 'root_out_the_enemy':
        # 全场 -1-2：对面至少有 2 个单位、且不会清掉我方更多单位时可打（压大怪血线也算）
        kills_en = sum(1 for u in en if (u.df or 0) <= 2)
        kills_me = sum(1 for u in sim.units(c.side) if (u.df or 0) <= 2)
        return len(en) >= 2 and (kills_en >= kills_me or len(en) >= len(sim.units(c.side)) + 1)
    if n == E_ + 'kriegsmarine':
        eh = len(sim.side[_e(c.side)]['hand'])
        ehq = sim.side[_e(c.side)]['hq'].df
        return eh >= ehq or eh >= 3
    if n == E_ + 'shifting_attack':
        return any(_shifting_target_ok(sim, c, u) for u in sim.units(c.side))
    return True


def allow_option(sim, c, t, k, ctx):
    n = c.name
    if n == E_ + 'reich_research':
        v1_target = any((u.cost or 0) <= 3 for u in _en_units(sim, c.side))
        return k == (0 if danger(ctx) and v1_target else 1)
    if n == E_ + 'expanded_reich_research':
        return k == 1 or _big_in_hand(sim, c.side) >= 1
    if n == E_ + 'production_order':
        # 场上有行动费 >= 3 的单位（158 补给营/利奥波德等）选 B-24D，否则 B-24J 抑制敌方单位
        hi = any((u.op or 0) >= 3 for u in sim.units(c.side))
        return k == (0 if hi else 1)
    if n == E_ + 'shifting_attack':
        return _shifting_target_ok(sim, c, sim.find(t))
    if n == E_ + 'admiral_hipper':
        # 优先弹对面单位；只在对面完全没单位且我方有低费高部署价值的已打完单位时才弹友军
        u = sim.find(t)
        if u is None:
            return False
        en = _en_units(sim, c.side)
        if u.side != c.side:
            return True
        return not en and not _sole_front(sim, u) and _spent_this_turn(sim, u) and (u.cost or 0) <= 5 and u.name in BOUNCE_ALLY_DEPLOY
    if n == U_ + '40_panzergrenadier':
        u = sim.find(t)
        if u is None or u is c:
            return False
        if u.side != c.side:
            return True
        # 回手友军只作为备选：不能破坏协力（至少还留着 1 个其他德国单位）、不能断唯一前线、
        # 不能回手还没进攻的单位，也不能把健康高费主力（利奥波德/B-24J/灰猎犬/Fw 190）回手只为抽 1 张
        if _sole_front(sim, u) or not _spent_this_turn(sim, u):
            return False
        other_ger = sum(1 for x in sim.units(c.side) if x is not u and x is not c and x.faction == 'Germany')
        if other_ger == 0:
            return False
        if (u.cost or 0) >= 5 and (u.df or 0) > 2:
            return False
        return u.name in (U_ + 'panzer_iii_h', U_ + 'heinkel_he_115_inv', U_ + '20_panzergrenadier') or (u.df or 0) <= 2
    return True


def allow_move(sim, u):
    # 0 攻 158 补给营不主动上前线送死
    if u.name == U_ + '158_nachschub' and (u.atk or 0) <= 0:
        return False
    return True


def hold(sim, c, ctx):
    if c.id in getattr(sim, 'temp_cost', ()) and sim.temp_cost[c.id] == 0:
        return 0.0
    if (c.cost or 0) == 0 and c.type in ('infantry', 'tank', 'artillery', 'fighter', 'bomber'):
        return 0.0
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
    """我方单位在场上的持续价值（攻防之外）"""
    v = _front_pressure(sim, u)
    n = u.name
    if n == U_ + '158_nachschub':
        return v + 0.8 * _r(ctx, 4)      # 每回合杀一个敌方单位就 +2 指挥点
    if n == U_ + 'windhund_division':
        return v + 0.6                   # 击杀后再行动的 5/8 大身板
    return v


KEEP = {E_ + 'the_war_machine', E_ + 'in_hour_of_need', U_ + '158_nachschub',
        U_ + 'heinkel_he_115_inv', E_ + 'blitz_doctrine', E_ + 'reich_research',
        U_ + 'panzer_iii_h'}


def keep(name, cost):
    """起手调度：留跳费、前期过牌（He 115 / 三号 H）、158 补给营、闪击战法与研发，大牌换掉"""
    return name in KEEP


# 难度加成（native/buffs.py）：OPENING = 老兵及以上的起手候选池；CORE = 地狱档手牌少时打印的核心牌
OPENING = [E_ + 'the_war_machine', E_ + 'in_hour_of_need', U_ + '158_nachschub',
           U_ + 'heinkel_he_115_inv', E_ + 'blitz_doctrine', U_ + 'panzer_iii_h',
           E_ + 'reich_research', E_ + 'production_order']
CORE = [U_ + 'railway_gun_leopold', E_ + 'admiral_hipper', E_ + 'kriegsmarine',
        E_ + 'bismarck', U_ + 'windhund_division']
