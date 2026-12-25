# 意大利（盟国）的牌：山地部队
# 山地词条本身（部署/刷出时按场上其他山地单位数 +1+1）是通用规则，在 effects.on_enter；这里只写牌自己的效果
# 进攻殖民地早就在 cards_soviet.py（苏意控）里，这里不重复
import sim_rules as R
from effects import U, card


def _alpini_2(sim, c, t):
    """第 2 山地团：部署时若有其他友方山地单位，抽 1 张（c 自己已在场上，要排除）"""
    if any(x is not c and getattr(x, 'alpine', False) for x in sim.units(c.side)):
        R.draw(sim, c.side, 1)


def _mountain_gun(sim, u, x):
    """75/13 式山炮：友方山地单位可以同回合移动并攻击。
    刚进场的单位仍受 sim.deployed 限制（没闪击不能行动），这里只放开“先动后打”"""
    return {'move_and_attack': True} if getattr(x, 'alpine', False) else {}


card(U + '2nd_alpini', deploy=_alpini_2)
card(U + 'obice_da_75_13', kw_aura=_mountain_gun)
