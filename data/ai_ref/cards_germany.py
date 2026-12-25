# 德+美加费卡组（含研发链衍生牌）
# 结算细则（2026-10-15）：但泽与柏林没有区别；鼠式“每消灭一个造成 2 点伤害”可指向目标
# 让对方弃牌的效果（狼群战术、XXI 型潜艇、第 169 掷弹兵团）由客户端本地随机结算，这里只按张数估
import sim_rules as R
import card_rules
from sim import SC, other
from effects import (P, U, card, on, gain, buff, temp_atk, temp_op, once, unit_or_hq, research, enemy_targets,
                     all_units, rand_discard, suppress, spawn)

GROUND = ('infantry', 'tank', 'artillery')
NON_TANK = ('infantry', 'artillery', 'fighter', 'bomber')


def _enemies(sim, c, lines=('support', 'front')):
    """指令的敌方单位目标（排除隐蔽、不能被敌方指令指向的；烟幕挡不住指令）"""
    return enemy_targets(sim, c.side, lines, smoke_ok=True, by_order=True)


def _targets(sim, c, pred=None):
    return [(i, 0) for i in _enemies(sim, c) if pred is None or pred(sim.find(i))]


def _discard(sim, side, n):
    """side 随机弃 n 张：按张数结算（先丢未知牌，模拟里不分是哪张）"""
    h = sim.side[side]['hand']
    for _ in range(min(n, len(h))):
        h.sort(key=lambda c: c.name != '?')
        h.pop(0)
        gain(sim, other(side), 1.5)


def _bounce_value(u):
    """敌方单位回手：对方要再花费用和一回合重新部署，按卡面数值的一半估，再加“部署：”效果（对方能再享受一次）"""
    return card_rules.bounce_value(u)


def _can_act(sim, u):
    """本回合还能攻击（老兔子/闪电战只给能打的单位才有用）"""
    return (not u.pinned and not u.cant_attack and (u.id not in sim.deployed or u.blitz)
            and sim.attacks.get(u.id, 0) < (2 if u.fury else 1))


# ---------- 指令 ----------
@on('play', P + 'buzz_bomb')
def _buzz(sim, c, t, k):
    x = unit_or_hq(sim, c.side, t)
    if x is None:
        return
    R.damage(sim, x, 1, c.side)
    if x.type == 'location':
        R.draw(sim, c.side, 1)


@on('play', P + 'enigma')
def _enigma(sim, c, t, k):
    n = len(sim.side[other(c.side)]['hand']) - len(sim.side[c.side]['hand'])
    if c.side == sim.me:
        n -= sim.hand_extra
    if n > 0:
        R.draw(sim, c.side, n)


@on('play', P + 'sky_barons')
def _sky_barons(sim, c, t, k):
    x = sim.find(t)
    if x is not None:
        R.destroy(sim, x)
    R.draw(sim, c.side, 1)


@on('play', P + 'wolfpack')
def _wolfpack(sim, c, t, k):
    x = sim.find(t)
    if x is None:
        return
    e = x.side
    full = len(sim.side[e]['hand']) >= R.HAND_MAX
    R.to_hand(sim, x)
    if not full:
        gain(sim, c.side, -_bounce_value(x))   # 回手不是消灭：对方还能再打出来（手牌满则直接爆掉）
    _discard(sim, e, 1)


@on('play', P + 'blitzkrieg')
def _blitzkrieg(sim, c, t, k):
    # 前线友方 +3 攻、-1 行动费，都到回合结束
    for u in sim.side[c.side]['front']:
        temp_atk(sim, u, 3, c)
        temp_op(sim, u, -1)


def _german_tanks(sim, side):
    return [u for u in sim.units(side) if u.type == 'tank' and u.faction == 'Germany']


@on('play', P + 'tank_wedge')
def _tank_wedge(sim, c, t, k):
    """目标德国坦克和同一战线上相邻的单位 +1+1（相邻按格子号排序；支援线的指挥部不算单位）"""
    x = sim.find(t)
    if x is None:
        return
    d = sim.side[x.side]
    line = sorted(d['front'] if x in d['front'] else d['support'], key=lambda u: u.slot if u.slot is not None else 99)
    i = line.index(x)
    for u in [x] + [line[j] for j in (i - 1, i + 1) if 0 <= j < len(line)]:
        buff(u, 1, 1, sim, c)


@on('play', P + 'suppression_fire')
def _suppression(sim, c, t, k):
    # 抑制 ≠ 压制：抹除词条和数值变化、特效失效（Kards规则.txt）
    suppress(sim, sim.find(t), c.side)
    if any(u.type in R.AIR for u in sim.units(c.side)):
        R.draw(sim, c.side, 1)


@on('play', P + 'capitulation')
def _capitulation(sim, c, t, k):
    """敌方全部单位变成溃兵（1/1 步兵、无词条）：不算消灭（不触发亡语）。
    实测客户端是移除原卡、在同一位置换成新编号的溃兵，所以这里也换新 id"""
    e = other(c.side)
    for line in ('support', 'front'):
        row = sim.side[e][line]
        for i, u in enumerate(row):
            n = SC.new(U + 'routed_troops', e, sim.new_id(), line)
            n.slot = u.slot
            row[i] = n
            sim.temp.pop(u.id, None)


@on('play', P + 'type_xxi_boat')
def _xxi(sim, c, t, k):
    x = sim.find(t)
    if x is not None:
        R.destroy(sim, x)
    _discard(sim, other(c.side), 2)


@on('play', P + 'uranium_club')
def _uranium(sim, c, t, k):
    n = 0
    for u in list(sim.units(other(c.side))):
        if R.destroy(sim, u):
            n += 1
    sim.side[c.side]['kredits'] += n


@on('play', P + 'synthetic_oil')
def _synthetic_oil(sim, c, t, k):
    # 下回合多 10 点指挥点并多抽 1 张：只有手里有大牌时多出的指挥点才用得上
    hand = [h for h in sim.side[c.side]['hand'] if h.name != '?']
    big = sum(1 for h in hand if (h.cost or 0) >= 6)
    first = once(sim, 'synthetic_oil')       # 同一回合打第二张：多出的 10 点基本花不完，只算抽牌
    gain(sim, c.side, 0.8 * R.DRAW_V + (min(10, 3.0 * big) if first else 0))


@on('play', P + 'from_the_deep')
def _from_the_deep(sim, c, t, k):
    if getattr(sim.ctx.get('plan'), 'STACK_COUNTERS', False):
        return
    # 反制：敌方下一个部署的单位直接被消灭。对方指挥点越多，越可能是大单位
    gain(sim, c.side, 1.0 + 0.4 * min(10, sim.side[other(c.side)]['max_kredits']))


card(P + 'buzz_bomb', options=lambda sim, c: _targets(sim, c) + [(sim.side[other(c.side)]['hq'].id, 0)])
card(P + 'old_hares',                  # 友方步兵/坦克本回合 +5 攻（只给还能攻击的）
     play=lambda sim, c, t, k: temp_atk(sim, sim.find(t), 5, c),
     options=lambda sim, c: [(u.id, 0) for u in sim.units(c.side) if u.type in ('infantry', 'tank') and _can_act(sim, u)])
card(P + 'sky_barons', options=lambda sim, c: _targets(sim, c, lambda u: u.type in R.AIR))
card(P + 'wolfpack', options=_targets)
card(P + 'the_alliance', play=lambda sim, c, t, k: [buff(u, 2, 2) for u in sim.units(c.side) if u.faction != 'USA'])
card(P + 'bismarck', play=lambda sim, c, t, k: R.damage(sim, sim.side[other(c.side)]['hq'], 8, c.side),
     options=lambda sim, c: [(sim.side[other(c.side)]['hq'].id, 0)])
card(P + 'reich_research', choose_one=True,
     play=research(P + 'v1_flying_bomb', P + 'expanded_reich_research'))
card(P + 'expanded_reich_research', choose_one=True,
     play=research(P + 'synthetic_oil', P + 'advanced_reich_research'))
card(P + 'advanced_reich_research', choose_one=True,
     play=research(P + 'type_xxi_boat', P + 'uranium_club'))
card(P + 'v1_flying_bomb', play=lambda sim, c, t, k: R.destroy(sim, sim.find(t)) if sim.find(t) else None,
     options=lambda sim, c: _targets(sim, c, lambda u: (u.cost or 0) <= 3))
card(P + 'type_xxi_boat', options=_targets)
card(P + 'fast_heinz', play=lambda sim, c, t, k: [buff(u, 2, 1, sim, c) for u in _german_tanks(sim, c.side)])
card(P + 'tank_wedge', options=lambda sim, c: [(u.id, 0) for u in _german_tanks(sim, c.side)])
card(P + 'suppression_fire', options=_targets)


# ---------- 部署 ----------
@on('deploy', U + 'arado_ar_196')
def _arado(sim, c, t):
    # 实测：友方单位数包含阿拉多自己（两局都是"不算自己时满足、算上就不满足"而没抽到）
    if len(sim.units(c.side)) <= len(sim.units(other(c.side))):
        R.draw(sim, c.side, 1)               # 抽一张指令（按普通抽牌算）
        if c.side == sim.me:
            # 卡组可以给"触发抽牌"额外加分（德国加费：平时捏着，满足条件才放）
            sim.bonus += getattr((sim.ctx or {}).get('plan'), 'ARADO_DRAW_BONUS', 0)


@on('deploy', U + 'henschel_he_129')
def _hs129(sim, c, t):
    x = sim.find(t)
    if x is not None:
        R.fight(sim, c, x, effect=True)    # 效果战斗无视重甲（用户确认，实测装甲列车 7 防被 6 点打到 1）


@on('deploy', U + 'heinkel_he_219')
def _he219(sim, c, t):
    x = sim.find(t)
    if x is not None:
        R.fight(sim, c, x, effect=True)    # 部署与 1 个敌方单位战斗（同 Hs 129，效果战斗无视重甲）


@on('deploy', U + 'maus')
def _maus(sim, c, t):
    """消灭所有 3 费及以下的单位（双方），每消灭一个对目标造成 2 点伤害（目标在部署时选定，按同一个目标结算）"""
    n = 0
    for u in [u for u in all_units(sim) if u is not c and (u.cost or 0) <= 3]:
        if R.destroy(sim, u):
            n += 1
    x = unit_or_hq(sim, c.side, t)
    if x is not None and n and (x.type == 'location' or x in sim.units(x.side)):
        R.damage(sim, x, 2 * n, c.side)


@on('deploy', U + 'railway_gun_leopold')
def _leopold(sim, c, t):
    e = other(c.side)
    for u in list(sim.units(e)):
        full = len(sim.side[e]['hand']) >= R.HAND_MAX
        R.to_hand(sim, u)
        if not full:
            gain(sim, c.side, -_bounce_value(u))   # 回手不是消灭：对方还能再打出来


card(U + 'henschel_he_129',             # 部署时与一个敌方单位战斗；对地面目标 +2 攻（实测打总部也 +2）
     deploy_targets=lambda sim, c: enemy_targets(sim, c.side, ('support', 'front')),
     dmg_bonus=lambda sim, u, t: 2 if t.type in GROUND + ('location',) else 0)
card(U + 'heinkel_he_219',             # 部署时与一个敌方单位战斗（效果战斗无视重甲，无对地面 +2）
     deploy_targets=lambda sim, c: enemy_targets(sim, c.side, ('support', 'front')))
card(U + 'maus',                        # 伤害目标：敌方总部或敌方费用 > 3 的单位（3 费及以下的会先被消灭）
     deploy_targets=lambda sim, c: [sim.side[other(c.side)]['hq'].id] + [
         i for i in enemy_targets(sim, c.side, ('support', 'front')) if (sim.find(i).cost or 0) > 3])


# ---------- 光环 / 持续效果 ----------
@on('ally_deployed', U + '96_infantry_regiment')
def _96th(sim, u, new):
    R.destroy(sim, u)                       # 我方再部署任何单位，第 96 步兵团被消灭


@on('enemy_destroyed', U + '158_nachschub')
def _158(sim, u, dead):
    # 我方回合敌方单位被消灭：+2 指挥点，每回合一次（只模拟我方回合）
    if u.side == sim.me and once(sim, ('158', u.id)):
        sim.side[u.side]['kredits'] += 2


@on('ally_operated', U + 'blue_legion')
def _blue_legion(sim, u, x, paid):
    buff(x, paid, paid, sim, u)              # 行动后每花 1 点行动费 +1+1


# 第 30 步兵团：友方德国单位（含自己，用户确认 2026-10-16）行动后，行动费 -1（永久、最低 0）
@on('ally_operated', U + '30_infantry_regiment')
def _30th(sim, u, x, paid):
    if x.faction == 'Germany' and u.op:
        u.op -= 1


# 第 3 装甲掷弹兵团：其他友方德国单位行动后 +1+1（2026-10 改版：自己行动不再触发）
@on('ally_operated', U + '3_panzergrenadier')
def _3pzg(sim, u, x, paid):
    if x.faction == 'Germany' and x is not u:
        buff(u, 1, 1, sim, u)


@on('ally_operated', U + 'panther_a_zimm')
def _zimmerit(sim, u, x, paid):
    # 自己行动后，攻防都 +本局累计行动次数（第 1 次 +1、第 2 次 +2……，用户确认只加攻防）
    if x is u:
        n = sim.op_count.get(u.id, 1)
        buff(u, n, n, sim, u)


@on('atk_raised', U + 'sd_kfz_10_38')
def _sdkfz(sim, u, n):
    # 蓝图 OnAfterChangeAttack：别的牌每提升一次攻击力，再 +1 攻到回合结束（自己这 +1 不再触发）
    temp_atk(sim, u, 1, u)


@on('deploy', U + 'panzer_i_a')
def _panzer_ia(sim, c, t):
    if any(u.type == 'infantry' for u in sim.units(c.side) if u is not c):
        R.draw(sim, c.side, 1)


# 169 掷弹兵：对方每下一道指令，随机弃一张手牌。指令结算后还活着才触发（用这道指令打死它就不弃）。
# 原来没模拟（AI 下指令不知道会弃牌）；现在规划时按抽样算弃掉的牌，AI 会先用攻击/部署清掉它再下指令
# 用户确认：这道指令打死它或压制它都不弃
card(U + '169_grenadiers', enemy_order=lambda sim, u: None if u.pinned else rand_discard(sim, other(u.side)))
card(U + '22_infantry')       # 回合结束我方控制前线就抽 1 张：客户端结算，AI 按 persist 估值


@on('play', P + 'front_and_homeland')
def _front_and_homeland(sim, c, t, k):
    # 牌库里奇数费的德国牌全部 -1 费（牌库不模拟，按“剩余张数 × 抽到的比例 × 每张的价值”估）
    # 第四回合自动抽到这张是客户端的事，AI 只管什么时候打。用最大指挥点当进度，越晚打牌库里剩得越少
    # 实测（对局 797458）：原来每张只算 0.5 分，第 5 回合起一直攥在手里，第 13 回合才打，几乎没用上。
    # 张数、过牌量、每张价值随卡组不同，由卡组给（FH_ODD / FH_DRAWS / FH_V）；缺省是德美加费的数
    plan = sim.ctx.get('plan')
    odd, draws, per = getattr(plan, 'FH_ODD', 14), getattr(plan, 'FH_DRAWS', 18), getattr(plan, 'FH_V', 1.3)
    names = getattr(sim, 'my_deck', None)
    if names is not None and c.side == sim.me:
        # 读到了真实牌库：直接数牌库里还剩几张奇数费德国牌 × 以后能抽到的比例（不再按槽数猜）
        from sim import card_db
        left = sum(1 for n in names if n and (card_db.get(n) or {}).get('faction') == 'Germany'
                   and (card_db.get(n) or {}).get('kredits', 0) % 2 == 1)
        # 以后还能抽几张：卡组给的 FH_DRAWS 是第 4 回合时的估计，随槽数推进线性减少；除以真实牌库张数
        S = min(14, sim.side[c.side]['max_kredits'])
        n = sim.deck_n.get(c.side) or len(names)
        drawn = min(1.0, draws * max(0.1, (14 - S) / 10) / max(1, n)) if names else 0.0
        gain(sim, c.side, per * left * drawn)
        return
    S = min(14, sim.side[c.side]['max_kredits'])
    left = odd * max(0.0, (14 - S) / 11)          # 4 槽时约 0.9 × odd，13 槽时约 0.1 × odd
    drawn = min(1.0, draws / max(1.0, 39 - 5 - S))
    gain(sim, c.side, per * left * drawn)


@on('stat_bonus', U + 'panzer_iii_e')
def _panzer3(sim, u):
    kinds = {x.type for x in sim.units(u.side) if x.type in NON_TANK}
    return len(kinds), 0


# ---- 山地（德意山地流）。“加入或部署”= 新进场的山地单位（部署、刷出、复制），不含自己（用户确认 2026-11-12）----
@on('ally_entered', U + '13_gebirgsjager')
def _13th(sim, u, new):
    if getattr(new, 'alpine', False):
        buff(u, 1, 1, sim, u)


@on('ally_entered', U + '139_gebirgsjager')
def _139th(sim, u, new):
    if getattr(new, 'alpine', False):
        R.damage(sim, sim.side[other(u.side)]['hq'], 2, u.side)


def _encircle_targets(sim, c):
    """包围：前线上花费不大于 3 的友方单位（复制体进同一阵线，前线要有空位）"""
    if R.FRONT_MAX - len(sim.side['left']['front']) - len(sim.side['right']['front']) <= 0:
        return []
    return [(u.id, 0) for u in sim.side[c.side]['front'] if (u.cost or 0) <= 3]


@on('play', P + 'encirclement')
def _encirclement(sim, c, t, k):
    # 复制体是新加入的单位（用户确认 2026-11-12）：按卡面数值、不带原来的加成，但吃山地进场加成、触发 13/139；闪击
    src = sim.find(t)
    n = spawn(sim, c.side, src.name, 'front') if src is not None else None
    if n is not None:
        n.blitz = True


card(P + 'encirclement', options=_encircle_targets)


def _alpine_pool(cost):
    """所有带山地词条、指定费用的单位（不分国家、不分是否现役：客户端刷出池拿不准，当成“数值不同的山地单位”）"""
    from sim import card_db
    return sorted(n for n, i in card_db.DB.items()
                  if 'alpine' in i['attrs'] and i['kredits'] == cost and card_db.is_unit(n))


@on('play', P + 'mountain_offense')
def _mountain_offense(sim, c, t, k):
    # 随机把 1、2、3 费山地单位各一个直接拉进支援线（用户确认 2026-11-12）；支援线放不下的就不进。
    # 刷出的单位算“加入”：吃山地进场加成，触发 13/139；当回合不能行动
    for cost in (1, 2, 3):
        pool = _alpine_pool(cost)
        if pool:
            sim.random_used = True
            spawn(sim, c.side, sim.rng.choice(pool), 'support')


@on('play', P + 'reichsbank')
def _reichsbank(sim, c, t, k):
    # 下个友方回合 +5 指挥点但不能下指令。+5 点客户端结算；“不能下指令”由驱动记 memo['reichsbank_next']，
    # 下回合变成 tlog.no_orders（sim_rules.legal 里过滤）。这 5 点值多少由卡组给（BANK_V，缺省每点 0.5）
    gain(sim, c.side, 5 * getattr(sim.ctx.get('plan'), 'BANK_V', 0.5))


@on('play', P + 'tirpitz')
def _tirpitz(sim, c, t, k):
    sim.deploy_lock = True
    # 敌方总部 4 点。“对方下回合不能部署”由合法性层处理（card_rules.NO_DEPLOY_NEXT）；
    # 它对 AI 值多少、什么时候打是卡组的事（hold/allow）
    R.damage(sim, sim.side[other(c.side)]['hq'], 4, c.side)


# 客户端结算的被动效果，AI 只按 persist/EPHEMERAL 估值（用法在 deck_germany_alpine.py）
card(U + 'gebirger_pionier_95')    # 友方回合开始 +1 指挥点
card(U + 'bergmann_battalion')     # 每回合一次，转换牌时抽 1 张（本套没有转换，等于白板闪击）
card(U + 'comet')                  # 回合结束回手：客户端结算；卡组把它列入 EPHEMERAL，场上不计价值，手里照常留牌


# 截断（反制）：对方部署时剩余指挥点清零。结算在 effects.on_deploy 的 STRANGLEHOLD；
# 埋下时没有即时效果，什么时候埋由卡组决定
card(P + 'stranglehold', play=lambda sim, c, t, k: None)
# 空袭（反制）：对方部署单位时弹回手牌 + 随机弃 1 张（触发结算在 effects.on_deploy 的 AIRSTRIKE）
card(P + 'airstrike_new', play=lambda sim, c, t, k: gain(
    sim, c.side, 2.2 + 0.25 * min(4, len(sim.side[other(c.side)]['hand']))))


# ---------- 2026-11 新版德美跳新卡 ----------
def _my_units(sim, c):
    return [(u.id, 0) for u in sim.units(c.side)]


@on('play', P + 'blitz_doctrine')
def _blitz_doctrine(sim, c, t, k):
    # 开发 1 张德国轻型坦克（按典型 2 费轻坦占位并算作手牌），并把“竞争战法”加入手牌
    R.add_hand(sim, c.side, U + 'panzer_35_t')
    R.add_hand(sim, c.side, P + 'contest_doctrine')
    gain(sim, c.side, 0.5)


@on('play', P + 'contest_doctrine')
def _contest_doctrine(sim, c, t, k):
    # 开发 1 张德国中/重型坦克 + 友方总部永久获得“部署坦克 +1+1”
    R.add_hand(sim, c.side, U + 'panzer_iii_j')
    sim.tank_buff = dict(getattr(sim, 'tank_buff', {}),
                         **{c.side: getattr(sim, 'tank_buff', {}).get(c.side, 0) + 1})
    gain(sim, c.side, 1.0)


@on('play', P + 'shifting_attack')
def _shifting_attack(sim, c, t, k):
    # 友方单位回手并洗净数值，本回合部署费用为 0
    x = sim.find(t)
    if x is None or x.side != c.side:
        return
    h = R.to_hand(sim, x)
    if h is not None:
        h.cost = 0
        tc = dict(getattr(sim, 'temp_cost', {}))
        tc[h.id] = 0
        sim.temp_cost = tc


@on('play', P + 'spoils_of_war')
def _spoils_of_war(sim, c, t, k):
    # 卡组顶 3 选 1 抽（比盲抽 1 质量更好）
    R.draw(sim, c.side, 1)
    gain(sim, c.side, 0.5)


@on('play', P + 'root_out_the_enemy')
def _root_out(sim, c, t, k):
    # 所有单位获得 -1-2（含敌我）
    for u in all_units(sim):
        u.atk = max(0, (u.atk or 0) - 1)
        u.df = (u.df or 0) - 2
        if u.df <= 0:
            R.destroy(sim, u)


@on('play', P + 'admiral_hipper')
def _admiral_hipper(sim, c, t, k):
    # 将 1 个单位返回手牌；下个敌方回合开始时，敌方无法增加指挥点槽或抽牌
    x = sim.find(t)
    if x is not None:
        full = len(sim.side[x.side]['hand']) >= R.HAND_MAX
        R.to_hand(sim, x)
        if x.side != c.side and not full:
            gain(sim, c.side, -_bounce_value(x))
    # 封锁对手下回合涨槽 + 抽牌（对方少 1 点未来槽差折现 + 少抽 1 张）
    e = other(c.side)
    S = sim.side[e]['max_kredits']
    if S < 12:
        gain(sim, c.side, 1.5)
    gain(sim, c.side, R.DRAW_V)


@on('play', P + 'alpenfestung')
def _alpenfestung(sim, c, t, k):
    # 使友方总部防御力为 25；从卡组顶移除 10 张牌（不算抽牌，不触发疲惫）
    sim.side[c.side]['hq'].df = 25
    left = sim.deck_n.get(c.side)
    if left is not None:
        sim.deck_n = dict(sim.deck_n, **{c.side: max(0, left - 10)})


@on('play', P + 'kriegsmarine')
def _kriegsmarine(sim, c, t, k):
    # 对敌方总部造成等同于其手牌数的伤害，敌方随机弃 1 张牌
    e = other(c.side)
    n = len(sim.side[e]['hand'])
    if n:
        R.damage(sim, sim.side[e]['hq'], n, c.side)
    _discard(sim, e, 1)


@on('play', P + 'combined_arms')
def _combined_arms(sim, c, t, k):
    # 友方单位每有一种单位类型，使 1 个友方坦克获得一次 +1+1
    x = sim.find(t)
    if x is not None:
        kinds = {u.type for u in sim.units(c.side) if u.type in R.UNIT_TYPES}
        n = len(kinds)
        if n:
            buff(x, n, n, sim, c)


@on('deploy', U + 'panzer_35_t')
def _panzer35t(sim, c, t):
    if any(u.type == 'infantry' for u in sim.units(c.side) if u is not c):
        c.op = max(0, (c.op or 0) - 1)


@on('deploy', U + 'panzer_iii_h')
def _panzer3h(sim, c, t):
    R.draw(sim, c.side, 1)
    gain(sim, c.side, 0.5)


@on('deploy', U + '40_panzergrenadier')
def _40pzg(sim, c, t):
    # 刚下的第 40 团不能指向自己；回手友方则抽 1 张牌
    x = sim.find(t)
    if x is None or x is c or x not in sim.units(x.side):
        return
    ally = x.side == c.side
    full = len(sim.side[x.side]['hand']) >= R.HAND_MAX
    R.to_hand(sim, x)
    if ally:
        R.draw(sim, c.side, 1)
    elif not full:
        gain(sim, c.side, -_bounce_value(x))


@on('deploy', U + '20_panzergrenadier')
def _20pzg(sim, c, t):
    R.add_hand(sim, c.side, U + 'panzer_35_t')
    R.add_hand(sim, c.side, P + 'combined_arms')


@on('deploy', U + 'fw_190_f')
def _fw190f(sim, c, t):
    x = sim.find(t)
    if x is not None and x.side != c.side:
        full = len(sim.side[x.side]['hand']) >= R.HAND_MAX
        R.to_hand(sim, x)
        if not full:
            gain(sim, c.side, -_bounce_value(x))


@on('attacking', U + 'heinkel_he_115_inv')
def _he115(sim, u, t):
    R.add_hand(sim, u.side, P + 'spoils_of_war')


card(P + 'blitz_doctrine', play=_blitz_doctrine)
card(P + 'contest_doctrine', play=_contest_doctrine)
card(P + 'shifting_attack', options=_my_units)
card(P + 'spoils_of_war', play=_spoils_of_war)
card(P + 'root_out_the_enemy', play=_root_out)
card(P + 'admiral_hipper', options=lambda sim, c: _my_units(sim, c) + _targets(sim, c))
card(P + 'alpenfestung', play=_alpenfestung)
card(P + 'kriegsmarine', play=_kriegsmarine)


@on('deploy', U + '15_aufklarungs')
def _scout_develop(sim, source, target):
    from sim import UNKNOWN
    if R.add_hand(sim, source.side, UNKNOWN):
        gain(sim, source.side, 1.5)


card(U + '87_grenadier')
card(U + 'sturm_brigade_rhodos')


@on('play', P+'careless_talk', P+'sea_hunters', P+'prinz_eugen', P+'foiled_plans',
    P+'lightning_strike', P+'bridge_too_far')
def _arm_german(sim, source, target, choice):
    return None
card(P + 'combined_arms', options=lambda sim, c: [(u.id, 0) for u in sim.units(c.side) if u.type == 'tank'])
card(U + '40_panzergrenadier',
     deploy_targets=lambda sim, c: [u.id for u in sim.units(c.side) if u is not c]
     + enemy_targets(sim, c.side, ('support', 'front')))
card(U + 'fw_190_f',
     deploy_targets=lambda sim, c: [i for i in enemy_targets(sim, c.side, ('support', 'front'))
                                    if sim.find(i).type in GROUND])
@on('deploy', U + 'panzer_iii_f')
def _panzer_iiif(sim, c, t):
    for u in sim.units(c.side):
        if u is not c and u.type == 'tank':
            buff(u, 1, 1, sim, c)


@on('deploy', U + 'flammpanzer')
def _flammpanzer(sim, c, t):
    x = sim.find(t)
    if x is not None:
        R.destroy(sim, x)


@on('attacking', U + 'panzer_iv_home')
def _panzer_iv_home(sim, u, t):
    if u.op is not None:
        u.op += 1


@on('moved', U + 'panther_a')
def _panther_a(sim, u):
    # 移至前线时，下个敌方回合开始时敌方无法抽牌（对方少抽 1 张牌）
    gain(sim, u.side, R.DRAW_V)


card(U + 'panzer_iii_f', kw_aura=lambda sim, u, x: {'blitz': True} if x.type == 'tank' and x.faction == 'Germany' else None)
card(U + 'flammpanzer',
     deploy_targets=lambda sim, c: _enemies(sim, c) and [i for i in _enemies(sim, c) if (sim.find(i).cost or 0) <= 1])
card(U + 'windhund_division')            # 击杀后重置攻击/移动限制：在 sim_rules.apply 与 live_ai.record 处理
