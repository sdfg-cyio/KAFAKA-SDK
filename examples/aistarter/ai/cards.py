# 本 mod 两张新卡的 AI 模型：AI 试打它们时，模拟器按这里改局面，评分才看得到效果。
# 卡名写全名（check 的输出里有）。照着做类似事的官卡写：ai-show card_unit_the_glamour_boys
import sim_rules as R
from effects import card, P, U


def _supply_surge(sim, c, t, k):
    """补给潮：将 1 张生产和 1 张计划加入手牌，抽 1 张牌"""
    R.add_hand(sim, c.side, P + 'production')
    R.add_hand(sim, c.side, P + 'plan')
    R.draw(sim, c.side, 1)


def _home_guard(sim, c, t):
    """本土守备队：部署时友方总部 +4 防御（同魅力男孩高地人团）"""
    sim.side[c.side]['hq'].df += 4


card(P + 'aist__supply_surge', play=_supply_surge)
card(U + 'aist__home_guard', deploy=_home_guard)
