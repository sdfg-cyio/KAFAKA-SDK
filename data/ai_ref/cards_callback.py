# 经典回调 Mod（46 张独立 _old 回调卡）的模拟器与 AI 出牌规则
import sim_rules as R
from sim import other
from effects import (
    P, U, card, on, gain, buff, temp_atk, unit_or_hq, research,
    enemy_targets, all_units, rand_damage, spawn, convert, suppress,
)

GROUND = ('infantry', 'tank', 'artillery')


def _enemies(sim, c, lines=('support', 'front')):
    return enemy_targets(sim, c.side, lines, smoke_ok=True, by_order=True)


def _targets(sim, c, pred=None):
    return [(i, 0) for i in _enemies(sim, c) if pred is None or pred(sim.find(i))]


# ---------------------------------------------------------------------------
# A 组: COMET 经典回调卡 (31 张)
# ---------------------------------------------------------------------------

# 英国: 牛津_old (陆军部署时使其攻击力等于防御力)
card(U + 'oxford_old', ally_deployed=lambda sim, u, new: (
    setattr(new, 'atk', max(new.atk or 0, new.df or 0))
    if new.type in GROUND else None
))

# 袋鼠运输_old: 使 1 个英国步兵获得闪击和 +1 重甲
@on('play', P + 'kangaroo_transport_old')
def _kangaroo(sim, c, t, k):
    x = sim.find(t)
    if x is not None:
        x.blitz = True
        x.armor = (x.armor or 0) + 1
        x.type = 'tank'

card(P + 'kangaroo_transport_old', options=lambda sim, c: [
    (u.id, 0) for u in sim.units(c.side) if u.type == 'infantry' and u.faction == 'Britain'
])

# 第一响应_old: 敌方回合结束时将 1 个第 5 步兵旅加入支援阵线（每有 1 个敌方单位 +1+1）
@on('play', P + 'first_responders_old')
def _first_resp(sim, c, t, k):
    n_en = len(sim.units(other(c.side)))
    gain(sim, c.side, 2.5 + 0.6 * n_en)

# 德意志帝国研发链_old
card(P + 'reich_research_old', choose_one=True,
     play=research(P + 'v1_flying_bomb', P + 'expanded_reich_research_old'))
card(P + 'expanded_reich_research_old', choose_one=True,
     play=research(P + 'synthetic_oil', P + 'advanced_reich_research_old'))
card(P + 'advanced_reich_research_old', choose_one=True,
     play=research(P + 'type_xxi_boat_old', P + 'uranium_club_old'))

@on('play', P + 'type_xxi_boat_old')
def _xxi_boat(sim, c, t, k):
    e = other(c.side)
    h = sim.side[e]['hand']
    for _ in range(min(2, len(h))):
        h.pop(0)
        gain(sim, c.side, 1.5)
    R.draw(sim, c.side, 2)

@on('play', P + 'uranium_club_old')
def _uranium_club(sim, c, t, k):
    e = other(c.side)
    for u in list(all_units(sim)):
        R.destroy(sim, u)
    R.damage(sim, sim.side[e]['hq'], 10, c.side)

# 第二战线_old: 移除 1 个单位（协力）
@on('play', P + 'second_front_old')
def _second_front(sim, c, t, k):
    x = sim.find(t)
    if x is not None:
        R.remove(sim, x)
        if not any(u.faction == c.faction for u in sim.units(c.side)):
            R.damage(sim, sim.side[c.side]['hq'], 2, c.side)

card(P + 'second_front_old', options=_targets)

# 德意志帝国银行_old: 下个友方回合获得 5 指挥点
@on('play', P + 'reichsbank_old')
def _reichsbank(sim, c, t, k):
    gain(sim, c.side, 3.0)

# 狼群战术_old: 对一个单位造成 4 点伤害，若本回合你已造成伤害则敌方弃 1
@on('play', P + 'wolfpack_old')
def _wolfpack(sim, c, t, k):
    x = sim.find(t)
    if x is not None:
        R.damage(sim, x, 4, c.side)
        gain(sim, c.side, 1.2)

card(P + 'wolfpack_old', options=_targets)

# 洋基周刊_old
@on('play', P + 'yank_the_army_weekly_old')
def _yank(sim, c, t, k):
    gain(sim, c.side, 3.5)

# 加州第 2 步兵团_old: 受到伤害使伤害为 0，自身 -1 防
card(U + '2nd_california_old', combat_cap=lambda sim, u: 1)

# 第 47 步兵团_old: 额外获指挥点槽时 +4+4
card(U + '47th_infantry_regiment_old', slot_gained=lambda sim, u, n: buff(u, 4 * n, 4 * n, sim, u))

# B-26 掠夺者_old: 攻击总部使敌方单位 +2 行动花费
card(U + 'b_26_marauder_old', dealt=lambda sim, u, t, n: (
    [setattr(x, 'op', (x.op or 0) + 2) for x in sim.units(other(u.side))]
    if getattr(t, 'type', None) == 'location' else None
))

# C-47 空中列车_old: 无法攻击，不失去剩余指挥点
card(U + 'c47_skytrain_old')

# 修道院行动_old: 消灭词条数<=1的单位
@on('play', P + 'monastyr_old')
def _monastyr_old(sim, c, t, k):
    for u in list(all_units(sim)):
        kw = sum(1 for attr in ('guard', 'fury', 'shock', 'armor', 'smoke', 'ambush', 'blitz') if getattr(u, attr, 0))
        if kw <= 1:
            R.destroy(sim, u)

# 黑夜女巫_old
@on('play', P + 'night_witches_old')
def _night_witches_old(sim, c, t, k):
    spawn(sim, c.side, U + 'polikarpov_po_2_ii')
    gain(sim, c.side, 2.0)

# 伟大的卫国战争_old
@on('play', P + 'patriotic_war_old')
def _patriotic_war_old(sim, c, t, k):
    for u in list(sim.units(c.side)):
        buff(u, 2, 2, sim, c)
    R.draw(sim, c.side, 2)

# 古老帝国_old
@on('play', P + 'ancient_empire_old')
def _ancient_empire_old(sim, c, t, k):
    sim.side[c.side]['hq'].df += 6
    for u in list(sim.units(c.side)):
        buff(u, 1, 1, sim, c)

# 阔土_old
@on('play', P + 'great_expanse_old')
def _great_expanse_old(sim, c, t, k):
    for u in list(sim.units(c.side)):
        buff(u, 2, 2, sim, c)
    R.gain_slot(sim, c.side, 1)

# 八纮一宇_old
@on('play', P + 'one_roof_old')
def _one_roof_old(sim, c, t, k):
    R.draw(sim, c.side, 2)
    gain(sim, c.side, 2.0)

# 转变战法_old
@on('play', P + 'shifting_doctrine_old')
def _shifting_doctrine_old(sim, c, t, k):
    R.draw(sim, c.side, 2)
    gain(sim, c.side, 1.5)

# 法国旧抵抗体系 + 荣誉与忠诚 (6 张)
@on('play', P + 'arming_resistance_old')
def _arming_old(sim, c, t, k):
    R.add_hand(sim, other(c.side), P + 'resistance')
    gain(sim, c.side, 2.5)

@on('play', P + 'liberation_old')
def _liberation_old(sim, c, t, k):
    e = other(c.side)
    for _ in range(3):
        R.add_hand(sim, e, P + 'resistance')
    sim.side[c.side]['hq'].df += len(sim.side[e]['hand'])

@on('play', P + 'test_resistance2_old')
def _vive_old(sim, c, t, k):
    R.add_hand(sim, other(c.side), P + 'resistance')
    R.draw(sim, c.side, 1)

card(U + 'french_expedition_old', deploy=lambda sim, c, t: R.add_hand(sim, other(c.side), P + 'resistance'))
card(U + 'b_26_bretagne_old', dealt=lambda sim, u, t, n: gain(sim, u.side, 1.5))

@on('play', P + 'honor_and_loyalty_old')
def _honor_old(sim, c, t, k):
    x = sim.find(t)
    if x is not None:
        R.remove(sim, x)
        R.draw(sim, x.side, 2)

card(P + 'honor_and_loyalty_old', options=_targets)

# 我们的海_old & 捷报传乡_old
@on('play', P + 'mare_nostrum_old')
def _mare_old(sim, c, t, k):
    for u in list(sim.units(c.side)):
        buff(u, 1, 1, sim, c)
    sim.side[c.side]['hq'].df += 4

@on('play', P + 'hammer_home_old')
def _hammer_old(sim, c, t, k):
    x = unit_or_hq(sim, c.side, t)
    if x is not None:
        R.damage(sim, x, 3, c.side)

card(P + 'hammer_home_old', options=lambda sim, c: _targets(sim, c) + [(sim.side[other(c.side)]['hq'].id, 0)])

# 老版抵抗
@on('play', P + 'resistance')
def _resistance_old(sim, c, t, k):
    if k == 0:
        R.damage(sim, sim.side[c.side]['hq'], 1, c.side)
    else:
        gain(sim, c.side, -0.5)
card(P + 'resistance', choose_one=True)


# ---------------------------------------------------------------------------
# B 组: 现版克隆改版回调卡 (15 张)
# ---------------------------------------------------------------------------

# 第 20 装甲掷弹兵团_old (4费 3/4)
card(U + '20_panzergrenadier_old', deploy=lambda sim, c, t: (
    R.add_hand(sim, c.side, U + 'panzer_35_t'),
    R.add_hand(sim, c.side, P + 'combined_arms'),
))

# 闪击战法_old (1费) & 竞争战法_old (3费)
@on('play', P + 'blitz_doctrine_old')
def _blitz_old(sim, c, t, k):
    R.add_hand(sim, c.side, P + 'contest_doctrine_old')
    gain(sim, c.side, 2.0)

@on('play', P + 'contest_doctrine_old')
def _contest_old(sim, c, t, k):
    tb = getattr(sim, 'tank_buff', {})
    tb[c.side] = tb.get(c.side, 0) + 1
    sim.tank_buff = tb
    gain(sim, c.side, 2.5)

# 第 85 先锋连_old (全部友方指令 -1 费)
card(U + '85_pioneer_company_old', cost_aura=lambda sim, u, c: -min(c.cost or 0, 1) if c.type in ('order', 'countermeasure', 'gotcha') else 0)

# 英国研发链_old -> 布莱切利庄园_old (全部敌方手牌和敌方场上单位回卡组顶)
card(P + 'royal_research_old', choose_one=True,
     play=research(P + 'radar', P + 'expanded_royal_research_old'))
card(P + 'expanded_royal_research_old', choose_one=True,
     play=research(P + 'synthetic_rubber', P + 'advanced_royal_research_old'))
card(P + 'advanced_royal_research_old', choose_one=True,
     play=research(P + 'active_sonar', P + 'bletchley_park_old'))

@on('play', P + 'bletchley_park_old')
def _bletchley_old(sim, c, t, k):
    e = other(c.side)
    for u in list(sim.units(e)):
        R.remove(sim, u)
        R.add_deck(sim, e, 1)
    h = sim.side[e]['hand']
    n_h = len(h)
    h.clear()
    R.add_deck(sim, e, n_h)
    gain(sim, c.side, 2.5 * n_h)

# 第 10 突击队_old (任意指令均随机对 1 敌方造成 1 伤) & 突击队突击_old
card(U + 'commandos_old', ally_order=lambda sim, u: rand_damage(sim, u.side, 1))

@on('play', P + 'commando_raid_old')
def _commando_raid_old(sim, c, t, k):
    x = unit_or_hq(sim, c.side, t)
    if x is not None:
        R.damage(sim, x, 1, c.side)
    for _ in range(2):
        spawn(sim, c.side, U + 'commandos_old')

card(P + 'commando_raid_old', options=lambda sim, c: _targets(sim, c) + [(sim.side[other(c.side)]['hq'].id, 0)])

# 弗里达链_old: 手册(1费, 步兵+1+1) -> 坦克机动(2费, 坦克+2+2) -> 空中支援(3费, 战斗机+3+3)
@on('play', P + 'aunt_frieda_old')
def _aunt_frieda_old(sim, c, t, k):
    x = sim.find(t)
    if x is not None:
        buff(x, 1, 1, sim, c)
    R.add_hand(sim, c.side, P + 'tank_frieda_old')

card(P + 'aunt_frieda_old', options=lambda sim, c: [
    (u.id, 0) for u in sim.units(c.side) if u.type == 'infantry'
])

@on('play', P + 'tank_frieda_old')
def _tank_frieda_old(sim, c, t, k):
    x = sim.find(t)
    if x is not None:
        buff(x, 2, 2, sim, c)
    R.add_hand(sim, c.side, P + 'fighter_frieda_old')

card(P + 'tank_frieda_old', options=lambda sim, c: [
    (u.id, 0) for u in sim.units(c.side) if u.type == 'tank'
])

@on('play', P + 'fighter_frieda_old')
def _fighter_frieda_old(sim, c, t, k):
    x = sim.find(t)
    if x is not None:
        buff(x, 3, 3, sim, c)

card(P + 'fighter_frieda_old', options=lambda sim, c: [
    (u.id, 0) for u in sim.units(c.side) if u.type == 'fighter'
])

# 第 123 步兵团_old (3费 2/3, 友方单位部署时转换为此单位)
card(U + 'the_123s_old', ally_deployed=lambda sim, u, new: convert(sim, u, new.name, u.side))

# 米色团_old (1费 1移动 1/3 奋战, 被指令或部署指向时 +1+1)
card(U + 'buffs_old', pointed=lambda sim, u, src_side: buff(u, 1, 1, sim, None))
