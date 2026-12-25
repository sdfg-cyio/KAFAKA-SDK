# 打法：美英堡垒（美国 + 英国，控制）
# 思路：前 5 回合用战争机器 / 战争债券 / 危急时刻 / 第 332 工兵营加指挥点槽，本土守备队和魅力男孩给总部加血；
# 清场靠燃烧弹、密苏里号、第五俄亥俄、轰炸机黑手党；8 点以后 B-29、专业军团、海上入侵、租借法案收尾。
# 怕快攻：总部血少时加槽牌让位给清场和守护。
# NAME TITLE MAIN ALLY HQ DECK_CODE DECK_LIST MOD 由 deck.toml 注入
import research_v

E_, U_ = 'card_event_', 'card_unit_'
SURGE = E_ + 'aist__supply_surge'
HOME_GUARD = U_ + 'aist__home_guard'

# 控制：自己总部和威胁看得重，对方总部轻一些
W = {'my_hq': 1.2, 'en_hq': 0.85, 'threat': 1.3, 'front': 1.0, 'board': 1.0}
SLOT_R, SLOT_V = 9, 0.9          # 加槽卡组：槽的价值按更长的对局算

RAMP = {E_ + 'the_war_machine', E_ + 'war_bonds', E_ + 'in_hour_of_need'}
REMOVAL = {E_ + 'firebomb', E_ + 'uss_missouri', E_ + 'bomber_mafia', E_ + 'naval_battle'}
FINISHERS = {U_ + 'b_29_super_fortress', U_ + 'the_professionals', E_ + 'seaborne_invasion', E_ + 'lend_lease'}


def _enemy(side):
    return 'left' if side == 'right' else 'right'


def _danger(ctx):
    """敌方下回合能打我 7 点以上，或者打得死我"""
    return ctx.get('T', 0) >= 7 or ctx.get('T', 0) >= ctx.get('H', 20)


def hold(sim, c, ctx):
    n = c.name
    if n in RAMP:
        # 加槽越早越值；危险时让位给清场（留牌分压低，AI 先打别的）
        return 0.5 if _danger(ctx) else 1.0 + 0.2 * max(0, 8 - sim.side[c.side]['max_kredits'])
    if n in REMOVAL:
        # 清场留着等目标：敌方场上没东西时值高（别空打），有大单位时值低（该用了）
        en = sim.units(_enemy(c.side))
        big = max(((u.atk or 0) + (u.df or 0) for u in en), default=0)
        return 3.0 if not en else max(0.5, 3.0 - 0.25 * big)
    if n in FINISHERS:
        return 0.4 * (c.cost or 0)
    if n == SURGE:
        # 补给潮本身就是换牌：打出去拿到的牌比它值钱，留着没意义。原来给 1.5，游戏里一直攥着不打
        return 0.4
    if n in (E_ + 'production_order', E_ + 'us_military_research'):
        return research_v.chain_hold(sim, c, ctx, hold)
    if c.type == 'order':
        return 0.3 * (c.cost or 0)
    return 0.4 * (0.5 * (c.atk or 0) + 0.5 * (c.df or 0))


def persist(sim, u, ctx):
    if u.name == U_ + 'tigercat':                    # 每回合送一架无畏
        return 0.8 * min(ctx.get('R', 6), 4)
    if u.guard and _danger(ctx):                       # 危险时守护单位更值钱
        return 1.0
    return 0.0


def allow(sim, c, ctx):
    if c.name in REMOVAL and not sim.units(_enemy(c.side)):
        return False                                   # 对面没单位不打清场
    return True


def keep(name, cost):
    """起手留加槽牌和 1～3 费单位"""
    return name in RAMP or name == E_ + 'production_order' or ((cost or 0) <= 3 and name.startswith(U_))


OPENING = [E_ + 'the_war_machine', E_ + 'war_bonds', U_ + 'no_46_commando', U_ + '332nd_engineers',
           E_ + 'production_order', HOME_GUARD, SURGE]
CORE = [U_ + 'b_29_super_fortress', U_ + 'the_professionals', E_ + 'war_bonds', HOME_GUARD]
