# -*- coding: utf-8 -*-
"""DIY 卡的逻辑（汇编层，见 pc/kprog.py）。每张卡一个函数，在克隆底板的字节码上做“插入/替换/删除语句”。

入口：apply(ua, 名字)，由 build_callback_pak._apply_bytecode_patch 的 'ka:名字' 分发。
卡牌文字与逻辑的对应写在每个函数的文档字符串里。
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kafaka.ue.kcomp import Comp
from kafaka.ue.kismet_dis import Dis
from kafaka.ue.kprog import Prog


# ---- 补充原语（官方写法见 docs/KARDS积木字典/原语.md） ----
def j_get_bool(c, key):
    """JSON_GetBool(self, key, value, found)：返回 (语句字节, found 局部变量名)"""
    val = c.new_local('BoolProperty', 'CallFunc_JSON_GetBool_value')
    found = c.new_local('BoolProperty', 'CallFunc_JSON_GetBool_found')
    return c.call('JSON_GetBool', [c.SELF, c.string(key), c.local(val), c.local(found)]), found


def j_set_bool(c, key, v=True):
    out = c.new_local('BoolProperty', 'CallFunc_JSON_SetBool_found')
    return c.call('JSON_SetBool', [c.SELF, c.string(key), c.T if v else c.F, c.local(out)])


def j_clear(c, key):
    out = c.new_local('BoolProperty', 'CallFunc_JSON_Clear_found')
    return c.call('JSON_Clear', [c.SELF, c.string(key), c.local(out)])


def persist(c):
    return c.call('PersistCustomFields', [c.self_field('cardID'), c.F])


def ctx_final(c, obj, func_full, args):
    """obj.BaseCardObject.Xxx(args)：对任意卡牌对象表达式调用 FinalFunction（官方 IsUnit/IsOrder 的写法）。"""
    ptr = c.ensure_import(func_full)
    inner = b'\x1c' + struct.pack('<i', ptr) + b''.join(args) + b'\x16'
    d = Dis(c.a, inner)
    d.expr()
    assert d.pos == len(inner)
    skip = d.mem_size(len(inner))           # 官方 IsUnit：skip = 内层内存长度（不含空属性路径的 8 字节）
    return b'\x19' + obj + struct.pack('<I', skip) + struct.pack('<ii', 0, 0) + inner


def ctx_field(c, obj, field):
    """读对象局部变量的成员：obj.self.field（官方 L:xxx.self.cardID 的写法：属性路径出现两次，skip = 9）。"""
    fp = c.fprop(field, c.owner_card)
    return b'\x19' + obj + struct.pack('<I', 9) + fp + b'\x01' + fp


def is_unit(c, obj):
    """返回 (语句字节, 结果局部变量名)"""
    out = c.new_local('BoolProperty', 'CallFunc_IsUnit_isIt')
    return ctx_final(c, obj, '/Script/kards.BaseCardObject.IsUnit', [c.local(out)]), out


def clear_body(p):
    """删掉 computed_jump 与末尾 return/end 之间的所有语句（只用于没有内部跳转的直线底板）。"""
    body = [s for s in p.stmts[p.stmts.index(p.head) + 1:-2]]
    assert not any(s.target is not None for s in body), '底板含跳转，不能整段清空'
    for s in body:
        p.delete(s)


# ---- 各卡逻辑 ----
def gi(ua):
    """分秒必争（底板 reichsbank，德国基础套装）：下个回合开始时获得 1 个指挥点并抽 1 张牌。
    reichsbank 本身是“打出后第 2 个回合序号（= 我方下个回合）开始时给指挥点”，这里把 5 改成 1，加抽牌，去掉附带的出牌限制。"""
    p = Prog(ua)
    c = p.c
    give = p.stmt('GiveKreditsBySide')
    new_give = p.new(c.p_kredits(1))
    p.replace(give, [new_give])
    p.insert_after(new_give, [p.new(c.p_draw(1))])
    p.delete(p.stmt('AddGameplayRestriction'))
    return p.apply()


def gj(ua):
    """铁路轰炸（底板 embargo，美国联盟套装）：下个敌方回合开始时，敌方失去 1 个指挥点。下个友方回合开始时，抽 1 张牌。
    embargo：打出时置标记 inEffect；下一次回合开始（敌方回合）时敌方失去 2 点并清标记。
    改动：2 -> 1；清标记后再置 drawNext；新增一段“若有 drawNext 则抽牌并清掉”，挂在原来“没有 inEffect 就返回”的分支上。"""
    p = Prog(ua)
    c = p.c
    ret = [s for s in p.stmts if s.raw[:2] == b'\x04\x0b'][0]
    first_jnot = p.stmt('if not (L:CallFunc_JSON_GetBool_found)')
    # 敌方失去 2 -> 1（整数常量 -2 改成 -1，长度不变）
    give = p.stmt('GiveKreditsBySide')
    assert bytes(give.raw).count(b'\x1d\xfe\xff\xff\xff') == 1
    give.raw = bytearray(bytes(give.raw).replace(b'\x1d\xfe\xff\xff\xff', b'\x1d\xff\xff\xff\xff'))
    # 清标记之后再置 drawNext（后面原有的 PersistCustomFields 会一并存盘）
    clear = p.stmt('JSON_Clear')
    p.insert_after(clear, [p.new(j_set_bool(c, 'drawNext', True))])
    # 新分支：放在“jump 返回”之后、OnPlayedFromHand 入口之前
    old_jump = [s for s in p.stmts if s.op == 0x06][0]
    get_b, found = j_get_bool(c, 'drawNext')
    x_get = p.new(get_b)
    x_jnot = p.jump_if_not(c.local(found), ret)
    x_draw = p.new(c.p_draw(1))
    x_clear = p.new(j_clear(c, 'drawNext'))
    x_persist = p.new(persist(c))
    x_back = p.jump(ret)
    p.insert_after(old_jump, [x_get, x_jnot, x_draw, x_clear, x_persist, x_back])
    first_jnot.target = x_get             # 没有 inEffect 时转去检查 drawNext
    return p.apply()


def gl(ua):
    """临时资金（底板 last_rites，日本基础套装）：获得等同于友方单位类型数的指挥点。"""
    p = Prog(ua)
    c = p.c
    clear_body(p)
    cnt = c.new_local('IntProperty', 'CallFunc_GetUnitTypeCountOnBoard_TypeCount')
    out = c.new_local('BoolProperty', 'CallFunc_GiveKreditsBySide_qqq')
    s1 = p.new(c.call('GetUnitTypeCountOnBoard', [c.self_field('side'), c.local(cnt)]))
    s2 = p.new(c.call('GiveKreditsBySide', [c.self_field('side'), c.local(cnt), c.self_field('cardID'), c.local(out)]))
    p.insert_before(p.stmts[-2], [s1, s2])
    return p.apply()


def gm(ua):
    """风雨欲来（底板 bloody_sickle，苏联基础套装）：造成 1 点伤害，对友方总部造成 2 点伤害。
    若是单位，抽 1 张牌，否则使友方总部获得 +1 防御力。
    原卡：只能选单位，对目标 1 点、对友方总部 1 点，抽 1。改动见代码；CanPlayFromHand 另行放开“必须是单位”的限制。"""
    p = Prog(ua)
    c = p.c
    tgt = c.local('K2Node_Event_targetCard')
    # 去掉“对友方总部 1 点 + 抽牌”三条（取总部、伤害、抽牌），换成 2 点 + 条件分支
    for key in ('GetLocationCardBySide', 'DamageCard(L:CallFunc_GetLocationCardBySide_card', 'DrawCardsFromDeckBySide'):
        p.delete(p.stmt(key))
    ret = [s for s in p.stmts if s.raw[:2] == b'\x04\x0b'][0]
    hit = p.news(c.p_hit(2, 'self'))                 # 取友方总部 + 伤害 两条
    unit_b, isu = is_unit(c, tgt)
    s_unit = p.new(unit_b)
    s_def = p.news(c.p_def_add(1, 'self'))[0]        # 总部变量已缓存，只剩 ChangeDefense 一条
    s_jnot = p.jump_if_not(c.local(isu), s_def)
    s_draw = p.new(c.p_draw(1))
    s_end = p.jump(ret)
    p.insert_before(ret, hit + [s_unit, s_jnot, s_draw, s_end, s_def])
    return p.apply()


def gm_can_play(ua):
    """放开 CanPlayFromHand：目标不必是单位（原来 IsUnit 为假时走 canIt=false 分支）。"""
    p = Prog(ua, 'CanPlayFromHand')
    jn = [s for s in p.stmts if s.op == 0x07 and 'IsUnit' in s.text]
    assert len(jn) == 1
    s = jn[0]
    s.target = p.stmts[p.stmts.index(s) + 1]       # 条件为假也照样往下走（canIt=true）
    return p.apply()


def draw_side(c, side_expr, n):
    out = c.new_local('ArrayProperty<Int>', 'CallFunc_DrawCardsFromDeckBySide_cardsIDs')
    return c.call('DrawCardsFromDeckBySide', [c.self_field('cardID'), side_expr, c.i(n), c.F, c.F, c.local(out), c.f(0.4)])


def to_top_and_shuffle(c, card_id_expr, side_expr):
    """把 card_id 放到所属卡组顶，再洗该方卡组（官方 reorganize 的写法）。返回两条语句字节。"""
    o1 = c.new_local('IntProperty', 'CallFunc_MoveCardToTopOfOwnersDeck_qqq')
    o2 = c.new_local('BoolProperty', 'CallFunc_ShuffleDeckBySide_qqq')
    a = c.call('MoveCardToTopOfOwnersDeck', [card_id_expr, c.self_field('cardID'), c.i(0), c.local(o1)])
    b = c.call('ShuffleDeckBySide', [side_expr, c.F, c.self_field('cardID'), c.local(o2)])
    return a, b


def open_check(ua, fn, key):
    """把函数里含 key 的那条 JumpIfNot 改成条件为假也照走“真”分支（放开合法性检查）。"""
    p = Prog(ua, fn)
    jn = [s for s in p.stmts if s.op == 0x07 and key in s.text]
    assert len(jn) == 1, (fn, key, len(jn))
    s = jn[0]
    s.target = p.stmts[p.stmts.index(s) + 1]
    return p.apply()


def gk(ua):
    """望乡（底板 eagle_day，德国世界大战套装，阵营字节改成英国）：
    选择 1 张手牌洗入卡组，敌方抽 1 张牌。回合结束时，敌方把手牌最左的 1 张洗入其卡组，己方抽 1 张牌（一次）。
    文字里“下个敌方回合开始时，敌方执行一次”由于敌方无法弹出选牌界面，取最左手牌，并在己方回合结束处理（紧接敌方回合开始前）。
    eagle_day 的三个入口：10 打出 -> 选手牌；514 手牌被选中；855 回合结束。改写 514 与回合结束段，打出段不动。"""
    p = Prog(ua)
    c = p.c
    ret = [s for s in p.stmts if s.raw[:2] == b''][0]
    # ---- 回合结束段：IsSideActive + jnot 之后到下一段 Greater 之前，整段换掉 ----
    i0 = p.idx('IsSideActive')
    i_c = p.idx('Greater_IntInt')
    for s in list(p.stmts[i0 + 2:i_c]):
        p.delete(s)
    end_anchor = p.stmts[i0 + 1]
    g_b, found = j_get_bool(c, 'echo')
    x_get = p.new(g_b)
    x_jnot = p.jump_if_not(c.local(found), ret)
    hq_b = p.news(c.p_hq('enemy'))                 # GetOppositeSide + 取敌方总部（敌方卡的“代表”，用来定位敌方手牌）
    opp = c.opp
    hq = c.hq['enemy']
    lm = c.new_object_local('CallFunc_GetLeftMostCardInHand_LeftMostCard')
    lm_found = c.new_local('BoolProperty', 'CallFunc_GetLeftMostCardInHand_WasFound')
    s_lm = p.new(c.call('GetLeftMostCardInHand', [c.local(hq), c.local(lm_found), c.local(lm)]))
    a, b = to_top_and_shuffle(c, ctx_field(c, c.local(lm), 'cardID'), c.local(opp))
    s_move, s_shuf = p.new(a), p.new(b)
    s_draw = p.new(c.p_draw(1))
    s_clear = p.new(j_clear(c, 'echo'))
    s_pers = p.new(persist(c))
    s_back = p.jump(ret)
    s_lm_jnot = p.jump_if_not(c.local(lm_found), s_draw)
    p.insert_after(end_anchor, [x_get, x_jnot] + hq_b + [s_lm, s_lm_jnot, s_move, s_shuf, s_draw, s_clear, s_pers, s_back])
    # ---- 手牌被选中段：Greater + jnot 之后到“jump 返回”为止，整段换掉 ----
    i_g = p.idx('Greater_IntInt')
    # 找到这段末尾：下一条“指向 ret 的无条件 jump”（Greater 之后的第一条 op==0x06）
    j = next(k for k in range(i_g, len(p.stmts)) if p.stmts[k].op == 0x06)
    for s in list(p.stmts[i_g + 2:j + 1]):
        p.delete(s)
    anchor = p.stmts[i_g + 1]
    c.opp = None                                    # 另一个入口：对方阵营要重新取
    c.hq = {}
    o_b, opp2 = c._opp_side()
    a2, b2 = to_top_and_shuffle(c, c.local('K2Node_Event_handTargetCardID'), c.self_field('side'))
    t_set = p.new(j_set_bool(c, 'echo', True))
    t_pers = p.new(persist(c))
    t_back = p.jump(ret)
    p.insert_after(anchor, [p.new(o_b), p.new(a2), p.new(b2), p.new(draw_side(c, c.local(opp2), 1)), t_set, t_pers, t_back])
    r = p.apply()
    open_check(ua, 'IsValidHandTarget', 'BooleanAND')     # 原来要求“己方空军单位”，放开为任意手牌
    return r


LOGIC = {'gi': gi, 'gj': gj, 'gl': gl, 'gm': gm, 'gk': gk}
EXTRA = {'gm': gm_can_play}


def apply(ua, name):
    """name 如 'gm'；返回主函数的 (内存尺寸, 磁盘尺寸, 改写的事件入口数)。"""
    r = LOGIC[name](ua)
    if name in EXTRA:
        EXTRA[name](ua)
    return r
