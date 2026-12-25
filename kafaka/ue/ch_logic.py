# -*- coding: utf-8 -*-
"""挑战模式卡牌的字节码改写（实验版）。每张卡一个函数，作用在克隆底板的 uasset 上。
分发入口 apply(ua, 名字)，由 build_challenge_cards 的 'ch:名字' 调用。
底板与改法：
  blitz      gunboat_hit：目标友方单位无闪击则给闪击，已有则 +2+1；回合结束弃掉
  hitler     gunboat_hit：目标友方单位 50% 守护 +1+1，50% 消灭；回合结束弃掉
  barbarossa grim_day：打出挂到总部；友方单位部署时 +2+1 -1 行动花费；友方回合开始送“闪击”（严冬移除后都失效）
  delay      gunboat_hit：指向 1 个敌方单位：行动花费 >=3 消灭，否则变成 4；回合结束弃掉
  homewar    mother_russia：打出挂到总部，总部 JSON 写 kafaka_hand_bonus=3（手牌上限 12，一直有效）；
             友方回合开始送“迟滞”、任何单位被消灭时总部 +2（这两条在向柏林进军后停止）
  staff      contest_doctrine + CDO 补抉择：选步兵（部署时守护）或坦克（部署时 +1+1），挂友方总部；分支记在本卡 JSON
  flight     call_to_the_colonies：抉择，P-51 野马 / 蚊式 B Mk IV 加入手中
  lastfight  naval_engagement：消灭己方支援线所有单位，再召集 4 个精锐（无法撤退、无法被压制）
  lastdefense us_weather_bureau：抉择，总部免疫 + 失去 2 个指挥点槽 / 总部免疫 + 随机弃 2 张牌；下个友方回合开始移除免疫；还在手里就在下个回合开始弃掉
  prod / normandy  front_formation：打出时把本卡挂到总部（trigger），回合开始时若总部上还挂着就结算
  nero       embargo：下个回合敌方失去 6 个指挥点、随机弃 1 张；把“城市废墟”加入手中
  surrender  front_and_homeland：若在手中，友方回合开始时 -12 花费；打出时消灭敌方总部
  collapse   raid：本局对战中敌方手牌 +2 花费（去掉“只限下个回合”和回合结束的撤销）
  reinforce  colossus：随机把开局卡组一半的牌的复制洗入卡组（不重复），抽 2 张
  berlin     lend_lease：总部 +20，送“柏林之路”，总部 JSON 记 ch_berlin（卫国战争据此停发迟滞、停阵亡回血）
  kiev       gunboat_run：友方控制前线时对所有敌方支援阵线单位造成 4 点伤害；回合结束弃掉
  satellites / prokhorovka / west  lend_lease：随机 3 个仆从国稀有单位 / 友方坦克 +2+1 和溢出伤害 /
             弃手中单位换总部防御
  airlift    front_formation：友方回合开始随机 1 个单位（不论敌我）+2+2
  newtank    contest_doctrine：开发豹式 D / 虎式 E / 鼠式，总部挂“部署这几种坦克时前线全体撤退”
  bagration  for_the_emperor：直到回合结束所有友方单位 +3 攻击、-1 行动花费
  fuel       contest_doctrine：挂到敌方总部，敌方单位部署 +1 行动花费，敌方打出合成机油时移除
  moscow_cm  hms_talbot（反制）：友方总部受到致命伤害时免疫 + 补血，送“莫斯科保卫战”
  moscow     Comet wards_campaign_frostbite：手工把总部换成 card_location_moscow（官方 ConvertCard 跳过地点卡），送卫国战争
原则：效果全部写在卡里，照官方同类卡的结构改；关卡引擎只负责发牌。
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kafaka.ue.diy_logic import ctx_final, ctx_field
from kafaka.ue.kcomp import TEMPLATES
from kafaka.ue.kismet_dis import Dis
from kafaka.ue.kprog import Prog, Stmt
from kafaka.ue.proptable import parse_function

RET2 = b'\x04\x0b'
BCO = '/Script/kards.BaseCardObject.'
HAND_KEY = 'kafaka_hand_bonus'       # 总部 JSON 整数：手牌上限 9 + 它（pc_exp/hand_cap.py 的 KEY）


def math(c, func, args):
    """KismetMathLibrary / KismetSystemLibrary 的静态函数调用表达式（0x68 CallMath）"""
    lib = 'KismetSystemLibrary' if func == 'IsValid' else 'KismetMathLibrary'
    ptr = c.ensure_import('/Script/Engine.%s.%s' % (lib, func))
    return b'\x68' + struct.pack('<i', ptr) + b''.join(args) + b'\x16'


def _ret(p):
    return [s for s in p.stmts if bytes(s.raw[:2]) == RET2][-1]


def _open_can_play(ua):
    """CanPlayFromHand：目标是友方单位就合法（去掉“英国步兵”限制，照官方 stealth_mission 用 IsSameSideUnit）；
    不合法时提示 friendly_unit。第一个“没有目标”的分支保持不变"""
    p = Prog(ua, 'CanPlayFromHand')
    c = p.c
    c.owner_local = p.ei + 1                                   # 这里的局部变量属于 CanPlayFromHand，不是 ubergraph
    first_jnot = [s for s in p.stmts if s.op == 0x07][0]       # if not (hasTarget) jump 否
    true_blk = p.stmt('Lout:canIt = true')
    false_blk = p.stmt('Lout:canIt = false')
    reason = p.stmt("Lout:reason = 'must_target_british_infantry'")
    reason.raw = bytearray(bytes(reason.raw).replace(b'must_target_british_infantry\x00', b'friendly_unit\x00'))
    ok = _bool(c, 'CallFunc_IsSameSideUnit_isIt')
    chk = ctx_final(c, c.local('CallFunc_GetTargetedCard_card'), BCO + 'IsSameSideUnit', [c.self_field('side'), c.local(ok)])
    p.insert_after(first_jnot, [p.new(chk), p.jump_if_not(c.local(ok), false_blk), p.jump(true_blk)])
    return p.apply()


def _tmp(c):
    return c.self_field('tmpCard')


# ---- 通用积木 ----
def _entry(p, event):
    """事件函数 event 调 ExecuteUbergraph(入口) 的入口偏移对应的语句"""
    ua = p.ua
    ei = [i for i in range(len(ua.exports)) if ua.get_export_name(i) == event]
    assert len(ei) == 1, f'找不到事件 {event}'
    info = parse_function(ua, ei[0])
    blob = bytes(ua.export_blobs[ei[0]])
    sbc, ssz = struct.unpack_from('<II', blob, info['hdr'])
    code = blob[info['hdr'] + 8:info['hdr'] + 8 + ssz]
    i = code.rfind(b'\x04\x0b\x53')
    assert code[i - 6] == 0x1d and code[i - 1] == 0x16, f'{event} 结尾不是 ExecuteUbergraph(常量)'
    return p.at_old(struct.unpack_from('<i', code, i - 5)[0])


def _lead(p, entry, items):
    """让入口语句执行 items：入口语句的身份保留（事件的入口偏移跟着它走），内容换成 items[0]，其余接在后面"""
    entry.raw = bytearray(items[0].raw)
    entry.target = items[0].target
    p.insert_after(entry, items[1:])


def _pop_flow(p):
    return [s for s in p.stmts if s.text == 'pop_flow'][0]


def _cards_local(c, base):
    """Array<BaseCardObject> 局部变量（GetCardsOnBoardBySide 等的输出），记录格式照官方 naval_engagement"""
    c.n_local += 1
    name = f'{base}_kc{c.n_local}'
    none = c.fname('None')
    tpl = TEMPLATES['ArrayProperty<Int>']
    rec = c.fname('ArrayProperty') + c.fname(name) + bytes.fromhex(tpl['mid']) + none + bytes.fromhex(tpl['tail'])
    rec += (c.fname('ObjectProperty') + c.fname(name) + bytes.fromhex('01000000010000000800000000000000000000000000')
            + none + b'\x00' + struct.pack('<i', c.owner_card))
    c.new_props.append(rec)
    return name


def _array_lib(c, func, args, ret=None):
    """KismetArrayLibrary 的数组函数：官方写法是对 Default__KismetArrayLibrary 对象常量做 Context 调用；
    ret 给了就包成 ret = ...（Array_Add 返回新下标）"""
    full = '/Script/Engine.Default__KismetArrayLibrary'
    cdo = None
    for i in range(len(c.ua.imports)):
        if c.a.pkg_name(-(i + 1)) == full:
            cdo = -(i + 1)
    if cdo is None:
        c.ensure_import('/Script/Engine.KismetArrayLibrary', cls='Class')
        row = [c.ua.add_name('/Script/Engine'), 0, c.ua.add_name('KismetArrayLibrary'), 0,
               c._find_import('/Script/Engine'), c.ua.add_name('Default__KismetArrayLibrary'), 0, 0]
        c.ua.imports.append(row)
        c.a._full.clear()
        cdo = -len(c.ua.imports)
    fn = c.ensure_import('/Script/Engine.KismetArrayLibrary.' + func)
    inner = b'\x1c' + struct.pack('<i', fn) + b''.join(args) + b'\x16'
    d = Dis(c.a, inner)
    d.expr()
    rv = c.fprop(ret, c.owner_local) if ret else struct.pack('<ii', 0, 0)
    e = b'\x19\x20' + struct.pack('<i', cdo) + struct.pack('<I', d.mem_size(len(inner))) + rv + inner
    if ret:
        return b'\x0f' + c.fprop(ret, c.owner_local) + c.local(ret) + e
    return e


def _hq_get(c, who):
    """取 who('self'/'enemy') 方总部；每个分支各取一次（不走 Comp 的缓存）。返回 (语句字节, 卡变量, 编号变量)"""
    if who not in c.hq:
        c._hq(who)                                  # 只为建好变量
    card, cid = c.hq[who], c.hq_id[who]
    if who == 'enemy':
        pre = c.final_call(BCO + 'GetOppositeSide', [c.local(c.opp)])
        side = c.local(c.opp)
    else:
        pre, side = b'', c.self_field('side')
    return pre + c.call('GetLocationCardBySide', [c.local(card), c.local(cid), side]), card, cid


def _bool(c, base):
    return c.new_local('BoolProperty', base)


def _foreach(p, c, arr, body, after):
    """遍历 Array<BaseCardObject> 局部变量 arr（官方 ForEachLoop 展开后的形状）：
    body(item_expr, nxt) 返回循环体语句列表，跳过本项就跳到 nxt；循环结束落到 after（调用方负责把 after 放在后面）"""
    i = c.new_local('IntProperty', 'Temp_int_Loop_Counter_Variable')
    n = c.new_local('IntProperty', 'CallFunc_Array_Length_ReturnValue')
    item = c.new_object_local('CallFunc_Array_Get_Item')
    s_len = p.new(_array_lib(c, 'Array_Length', [c.local(arr)], ret=n))
    s_chk = p.jump_if_not(math(c, 'Less_IntInt', [c.local(i), c.local(n)]), after)
    s_get = p.new(_array_lib(c, 'Array_Get', [c.local(arr), c.local(i), c.local(item)]))
    nxt = p.new(_let(c, i, math(c, 'Add_IntInt', [c.local(i), c.i(1)])))
    return [p.new(_let(c, i, c.i(0))), s_len, s_chk, s_get] + body(c.local(item), nxt) + [nxt, p.jump(s_len)]


def _hq_json_bool(c, key, value=None):
    """友方总部 JSON 布尔：value 给了就写（并 PersistCustomFields），否则读，返回 (语句字节, 值变量)"""
    hq_b, card, cid = _hq_get(c, 'self')
    found = _bool(c, 'CallFunc_JSON_GetBool_Found')
    if value is None:
        v = _bool(c, 'CallFunc_JSON_GetBool_Value')
        return hq_b + c.call('JSON_GetBool', [c.local(card), c.string(key), c.local(v), c.local(found)]), v
    b = hq_b + c.call('JSON_SetBool', [c.local(card), c.string(key), c.T if value else c.F, c.local(found)])
    return b + c.call('PersistCustomFields', [c.local(cid), c.F]), None


def _lend_body(ua, build):
    """lend_lease 底板（打出：抽 N 张）整段换成 build(p, c, ret) 返回的语句列表，最后回到 return"""
    p = Prog(ua)
    c = p.c
    ret = _ret(p)
    entry = p.stmt('DrawCardsFromDeckBySide')
    p.replace(entry, build(p, c, ret) + [p.jump(ret)])       # replace：入口和指向它的跳转都跟到新序列第一条
    p.apply()


def _hit_card(ua, friendly, build):
    """gunboat_hit 底板（指向 1 个单位；手牌里的这张在回合结束时弃掉，官方原样）：
    打出效果（伤害 + 送炮艇突袭）整段换成 build(p, c, 目标, ret) 返回的语句列表；
    CanPlayFromHand 改成“友方单位 / 敌方单位”（去掉“只限支援阵线”），伤害预览改成 0"""
    p = Prog(ua)
    c = p.c
    ret = _ret(p)
    tg = c.local('K2Node_Event_targetCard')
    p.replace(p.stmt('GetPlayFromHandDamage(L:K2Node_Event_targetCard'), build(p, c, tg, ret) + [p.jump(ret)])
    p.delete(p.stmt('DamageCard(L:K2Node_Event_targetCard'))
    p.delete(p.stmt('SpawnCardInHandBySide'))
    p.apply()
    # 指向条件：照官方 depot_raid / stealth_mission 用 IsSameSideUnit
    p = Prog(ua, 'CanPlayFromHand')
    c = p.c
    c.owner_local = p.ei + 1                                   # 这里的局部变量属于 CanPlayFromHand，不是 ubergraph
    opp = p.stmt('GetOppositeSide(L:CallFunc_GetOppositeSide_oppositeSide)')
    true_blk = p.stmt('Lout:canIt = true')
    false_blk = p.stmt('Lout:canIt = false')
    reason = p.stmt("Lout:reason = 'enemy_unit_in_supply_line'")
    word = b'friendly_unit' if friendly else b'enemy_unit'
    reason.raw = bytearray(bytes(reason.raw).replace(b'enemy_unit_in_supply_line\x00', word + b'\x00'))
    ok = _bool(c, 'CallFunc_IsSameSideUnit_isIt')
    side = c.self_field('side') if friendly else c.local('CallFunc_GetOppositeSide_oppositeSide')
    chk = ctx_final(c, c.local('CallFunc_GetTargetedCard_card'), BCO + 'IsSameSideUnit', [side, c.local(ok)])
    p.insert_after(opp, [p.new(chk), p.jump_if_not(c.local(ok), false_blk), p.jump(true_blk)])
    p.apply()
    p = Prog(ua, 'GetPlayFromHandDamage')
    _const_i(p.stmt('Lout:damage = 2'), 2, 0)
    p.apply()


def blitz(ua):
    """闪击（gunboat_hit 底板，回合结束弃掉）：目标友方单位无闪击则给闪击，已有则 +2+1"""
    def build(p, c, tg, ret):
        has = c.new_local('BoolProperty', 'CallFunc_getHasBlitz_doesIt')
        o1 = c.new_local('BoolProperty', 'CallFunc_ChangeAttack_qqq')
        o2 = c.new_local('BoolProperty', 'CallFunc_ChangeDefense_qqq')
        give = p.new(c.call('GiveBlitz', [ctx_field(c, tg, 'cardID'), c.self_field('cardID')]))
        return ([p.new(ctx_final(c, tg, BCO + 'getHasBlitz', [c.local(has)])), p.jump_if_not(c.local(has), give)]
                + p.news(c.call('ChangeAttack', [tg, c.self_field('cardID'), c.i(2), c.byte(1), c.F, c.local(o1)])
                         + c.call('ChangeDefense', [tg, c.self_field('cardID'), c.i(1), c.byte(1), c.F, c.local(o2)]))
                + [p.jump(ret), give])
    _hit_card(ua, True, build)


def hitler(ua):
    """希特勒指示（gunboat_hit 底板，回合结束弃掉）：目标友方单位 50% 守护 +1+1，50% 消灭"""
    def build(p, c, tg, ret):
        r = c.new_local('IntProperty', 'CallFunc_RandomIntFromRangeWithStream_randomResult')
        o1 = c.new_local('BoolProperty', 'CallFunc_ChangeAttack_qqq')
        o2 = c.new_local('BoolProperty', 'CallFunc_ChangeDefense_qqq')
        s_destroy = p.new(c.call('DestroyCard', [tg, c.SELF]))
        return (p.news(c.call('RandomIntFromRangeWithStream', [c.i(0), c.i(1), c.local(r)]))
                + [p.jump_if_not(math(c, 'EqualEqual_IntInt', [c.local(r), c.i(0)]), s_destroy)]
                + p.news(c.call('GiveGuard', [ctx_field(c, tg, 'cardID'), c.self_field('cardID')])
                         + c.call('ChangeAttack', [tg, c.self_field('cardID'), c.i(1), c.byte(1), c.F, c.local(o1)])
                         + c.call('ChangeDefense', [tg, c.self_field('cardID'), c.i(1), c.byte(1), c.F, c.local(o2)]))
                + [p.jump(ret), s_destroy])
    _hit_card(ua, True, build)


def _delay_block(p, c, obj, end):
    """对 obj 做迟滞：行动花费 >=3 消灭，否则设为 4。返回语句列表，最后落到 end"""
    op = c.new_local('IntProperty', 'CallFunc_getTotalOperationCost_totalOperationCost')
    s_read = p.new(ctx_final(c, obj, '/Script/kards.BaseCardObject.getTotalOperationCost', [c.local(op)]))
    s_set = p.new(c.call('ChangeOperationCost', [obj, c.self_field('cardID'), c.i(4), c.byte(2), c.F, c.F, c.F]))
    s_jn = p.jump_if_not(math(c, 'GreaterEqual_IntInt', [c.local(op), c.i(3)]), s_set)
    s_kill = p.new(c.call('DestroyCard', [obj, c.SELF]))
    s_over = p.jump(end)
    s_over2 = p.jump(end)
    return [s_read, s_jn, s_kill, s_over, s_set, s_over2]


def delay(ua):
    """迟滞（gunboat_hit 底板，回合结束弃掉）：指向 1 个敌方单位，若其行动花费不小于 3，将其消灭，否则，使其行动花费为 4"""
    _hit_card(ua, False, lambda p, c, tg, ret: _delay_block(p, c, tg, ret))


def _let(c, name, rhs):
    """局部变量赋值 name = rhs"""
    return b'\x0f' + c.fprop(name, c.owner_local) + c.local(name) + rhs


def homewar(ua):
    """伟大的卫国战争（mother_russia 底板：它正好有 打出 / 回合开始 / 其他卡被消灭 三个钩子）。
    打出：把本卡挂到友方总部（'trigger'，总部上显示本卡卡面）；
    友方回合开始：若总部上还挂着本卡，将 1 张“迟滞”加入手中；
    其他卡被消灭：若是单位（不分敌我；底板原有的 IsUnit 判断，去掉“友方”“苏联阵营”条件）且总部上还挂着本卡，友方总部 +2 防御力；
    两个持续效果都在“向柏林进军！”（总部 JSON ch_berlin）之后停止。
    底板原来的 JSON 记录/回手逻辑全部不再走到（成为死代码）"""
    p = Prog(ua)
    c = p.c
    pop = _pop_flow(p)

    def end():
        return p.new(bytes(pop.raw))

    def hq_def(n):
        hq_b, card, _ = _hq_get(c, 'self')
        o = _bool(c, 'CallFunc_ChangeDefense_qqq')
        return hq_b + c.call('ChangeDefense', [c.local(card), c.self_field('cardID'), c.i(n), c.byte(1), c.F, c.local(o)])

    def still_on(fail):
        """总部上是否还挂着本卡（没被移除）；不在就跳到 fail"""
        hq_b, card, _ = _hq_get(c, 'self')
        has = _bool(c, 'CallFunc_HasCustomAbilityFromCard_doesIt')
        chk = ctx_final(c, c.local(card), BCO + 'HasCustomAbilityFromCard', [c.string('trigger'), c.self_field('cardID'), c.local(has)])
        return p.news(hq_b + chk) + [p.jump_if_not(c.local(has), fail)]

    # 打出：挂到总部，并在总部 JSON 写整数 kafaka_hand_bonus = 3（手牌上限 12，原“战时总动员”并进来，12-19 用户）。
    # 手牌判满由核心蓝图补丁读这个 JSON（pc_exp/hand_cap.py），不看总部上挂没挂本卡，所以向柏林进军、严冬都消不掉它
    hq_b, card, cid = _hq_get(c, 'self')
    o = _bool(c, 'CallFunc_CustomAbilityAdd_qqq')
    found = _bool(c, 'CallFunc_JSON_SetInt_found')
    add = (c.call('CustomAbilityAdd', [c.string('trigger'), c.local(cid), c.self_field('cardID'), c.F, c.F, c.F, c.local(o)])
           + c.call('JSON_SetInt', [c.local(card), c.string(HAND_KEY), c.i(3), c.local(found)])
           + c.call('PersistCustomFields', [c.local(cid), c.F]))
    _lead(p, _entry(p, 'OnPlayedFromHand'), p.news(hq_b + add) + [end()])      # 12-19 起打出不再加总部防御
    # 友方回合开始（“向柏林进军！”在总部 JSON 记了 ch_berlin 之后不再送迟滞）
    e1 = end()
    berlin_b, berlin_v = _hq_json_bool(c, 'ch_berlin')
    act = _bool(c, 'CallFunc_IsSideActive_active')
    seq = (p.news(c.final_call(BCO + 'IsSideActive', [c.self_field('side'), c.local(act)])) + [p.jump_if_not(c.local(act), e1)]
           + still_on(e1) + p.news(berlin_b) + [p.jump_if_not(math(c, 'Not_PreBool', [c.local(berlin_v)]), e1)]
           + p.news(c.p_spawn_hand('card_event_diy_ch_delay')) + [e1])
    _lead(p, _entry(p, 'OnStartOfTurn'), seq)
    # 其他卡被消灭（入口的“TriggerNotDestroyed 就跳过”保留，从它跳到的那句开始换）
    e2 = end()
    unit = [p.new(bytes(p.stmt('IsUnit(L:CallFunc_IsUnit_isIt)').raw))]
    berlin_b2, berlin_v2 = _hq_json_bool(c, 'ch_berlin')               # 向柏林进军之后阵亡回血也停（12-19 用户）
    seq = (unit + [p.jump_if_not(c.local('CallFunc_IsUnit_isIt'), e2)]
           + still_on(e2) + p.news(berlin_b2) + [p.jump_if_not(math(c, 'Not_PreBool', [c.local(berlin_v2)]), e2)]
           + p.news(hq_def(2)) + [e2])
    _lead(p, p.stmt('EqualEqual_ByteByte(L:K2Node_Event_cardDestroyed.self.faction'), seq)
    p.apply()


def flight(ua):
    """跨越北极的航班（call_to_the_colonies 底板，抉择）：分支 0 原为总部 +8 -> P-51 野马；分支 1 原为抽 2 张 -> 蚊式 B Mk IV"""
    p = Prog(ua)
    c = p.c
    p.delete(p.stmt('GetLocationCardBySide'))
    p.replace(p.stmt('ChangeDefense'), p.news(c.p_spawn_hand('card_unit_p51_mustang')))
    p.replace(p.stmt('DrawCardsFromDeckBySide'), p.news(c.p_spawn_hand('card_unit_mosquito_bomber')))
    p.apply()


STAFF_KEY = 'kafaka_staff_inf'      # 总参谋部计划选了哪支：记在这张卡自己的 customJson（同局两张各选各的也不串）


def staff(ua):
    """总参谋部计划（contest_doctrine 底板，CDO 里补了抉择选项，见 build_challenge_cards._add_choose）：
    打出：WhichChooseOne 分支 0（步兵）/ 1（坦克）写进本卡 JSON，本卡挂到友方总部（底板原样）；
    其他卡打出：总部还挂着本卡时，选步兵 -> 友方步兵部署时获得守护；选坦克 -> 友方坦克部署时 +1+1（底板原样）。
    12-19 前是抉择后送“（步兵）/（坦克）”两张自动打出的牌，用户要一张完整的抉择牌"""
    p = Prog(ua)
    c = p.c
    end = _ret(p)
    # 打出：原“选牌抽牌”换成记下抉择分支（替换保留事件入口）
    br = c.new_side_local('CallFunc_WhichChooseOne_Branches')          # 枚举（底层 byte），和官方抉择卡的输出同形
    inf = _bool(c, 'KafakaStaffInf')
    f1 = _bool(c, 'CallFunc_JSON_SetBool_found')
    play = (c.final_call(BCO + 'WhichChooseOne', [c.local(br)])
            + b'\x14' + c.local(inf) + math(c, 'EqualEqual_ByteByte', [c.local(br), c.byte(0)])
            + c.call('JSON_SetBool', [c.SELF, c.string(STAFF_KEY), c.local(inf), c.local(f1)])
            + c.call('PersistCustomFields', [c.self_field('cardID'), c.F]))
    p.replace(p.stmt('selectCardToDraw'), p.news(play))
    # 其他卡打出：总部检查之后先读分支；选的坦克就落到底板原来的坦克 +1+1
    on_board, is_tank = p.stmt('IsLocatedOnBoard'), p.stmt('IsTank')
    band = p.stmt('L:CallFunc_BooleanAND_ReturnValue = ')
    v, f2 = _bool(c, 'KafakaStaffInfRead'), _bool(c, 'CallFunc_JSON_GetBool_Found')
    read = c.call('JSON_GetBool', [c.SELF, c.string(STAFF_KEY), c.local(v), c.local(f2)])
    i_board, i_inf, i_and = p.new(bytes(on_board.raw)), p.new(bytes(is_tank.raw)), p.new(bytes(band.raw))
    _swap_func(p, i_inf, BCO + 'IsTank', BCO + 'IsInfantry')            # 写进同一个 isIt 局部变量，后面的 AND 原样用
    guard = c.call('GiveGuard', [ctx_field(c, c.self_field('tempCard'), 'cardID'), c.self_field('cardID')])
    p.insert_before(on_board, p.news(read) + [p.jump_if_not(c.local(v), on_board), i_board, i_inf, i_and,
                                              p.jump_if_not(c.local('CallFunc_BooleanAND_ReturnValue'), end)]
                    + p.news(guard) + [p.jump(end)])
    p.apply()


def lastfight(ua):
    p = Prog(ua)
    c = p.c
    # 1. 把“消灭敌方支援线”改成“消灭己方支援线”
    s = p.stmt('GetCardsInSupportLineBySide(L:CallFunc_GetOppositeSide_oppositeSide')
    old = c.local('CallFunc_GetOppositeSide_oppositeSide')
    assert bytes(s.raw).count(old) == 1
    s.raw = bytearray(bytes(s.raw).replace(old, c.self_field('side')))
    # 2. 去掉治疗（己方单位马上要被消灭）
    p.delete(p.stmt('FullyHealCard'))
    # 3. 末尾召集 4 个精锐（ret 的跳转要落到新语句上，所以用 replace）
    ret = _ret(p)
    # 每个精锐都给“无法撤退、无法被压制”（官方 no_retreat 的三条 CustomAbilityAdd + PersistCustomFields）
    steps = b''
    for n in ('card_unit_4th_guards_rifles', 'card_unit_t_34', 'card_unit_yak_9', 'card_unit_light_anti_air_battery'):
        steps += c.p_spawn_field(n)
        uid = c.local('CallFunc_SpawnCardOnBattlefield_spawnedCardID_kc%d' % c.n_local)
        for ab, perm in (('cantRetreat', c.T), ('cantBeSuppressed', c.T), ('passive', c.F)):
            o = _bool(c, 'CallFunc_CustomAbilityAdd_qqq')
            steps += c.call('CustomAbilityAdd', [c.string(ab), uid, c.self_field('cardID'), perm, c.F, c.F, c.local(o)])
        steps += c.call('PersistCustomFields', [uid, c.F])
    items = p.news(steps) + [p.new(bytes(ret.raw))]
    p.replace(ret, items)
    p.apply()


def lastdefense(ua):
    """us_weather_bureau 底板（抉择 + 回合开始钩子）：分支 0 原为预报，分支 1 原为抽 1 张。
    两个分支都给友方总部免疫并记 JSON；下个友方回合开始（底板原样判断 enterPlayOnTurn+2）时移除免疫"""
    p = Prog(ua)
    c = p.c

    def immune():
        hq_b, _, cid = _hq_get(c, 'self')
        o = _bool(c, 'CallFunc_GiveImmune_qqq')
        return hq_b + c.call('GiveImmune', [c.local(cid), c.self_field('cardID'), c.local(o)])
    # 分支 0：免疫 + 失去 2 个指挥点槽（后面原有的 JSON_SetBool/Persist 保留）
    p.replace(p.stmt('Forecast(self'), p.news(immune() + c.p_lose_slot() + c.p_lose_slot()))
    # 分支 1：免疫 + 随机弃 2 张，再补上分支 0 那样的 JSON 记录
    js = p.stmt("JSON_SetBool(self, 'didForecast'")
    ps = p.stmt('PersistCustomFields', 0)
    p.replace(p.stmt('RemoveGameplayTag'), p.news(immune() + c.p_discard_random(2)) + [p.new(bytes(js.raw)), p.new(bytes(ps.raw))])
    p.delete(p.stmt('DrawCardsFromDeckBySide'))
    # 回合开始：移除免疫
    hq_b, _, cid = _hq_get(c, 'self')
    o = _bool(c, 'CallFunc_RemoveImmune_qqq')
    p.insert_before(p.stmt('AddToBattleLog'), p.news(hq_b + c.call('RemoveImmune', [c.local(cid), c.self_field('cardID'), c.local(o), c.F])))
    # 只在手里留一回合：任一回合开始时若本卡还在手牌里就弃掉（底板没有回合结束钩子；
    # 本卡在友方回合开始后才送到，下一个回合开始就是敌方回合，等于“回合结束时弃掉”）
    entry = _entry(p, 'OnStartOfTurn')
    keep = p.new(bytes(entry.raw))
    inh, ok = _bool(c, 'CallFunc_IsLocatedInHand_isIt'), _bool(c, 'CallFunc_DiscardCardFromHand_success')
    ret = _ret(p)
    _lead(p, entry, p.news(c.final_call(BCO + 'IsLocatedInHand', [c.local(inh)])) + [p.jump_if_not(c.local(inh), keep)]
          + p.news(c.call('DiscardCardFromHand', [c.self_field('cardID'), c.self_field('cardID'), c.F, c.F, c.local(ok)]))
          + [p.jump(ret), keep])
    p.apply()


def people(ua):
    """naval_engagement 底板：数敌方场上单位数 N（GetCardsOnBoardBySide，官方“每有 1 个敌方单位”的写法），
    将 4 个溃军加入支援阵线，各获得守护和 +N+N"""
    p = Prog(ua)
    c = p.c
    entry = p.stmt('GetCardsInSupportLineBySide(self.side')
    opp_stmt = p.stmt('GetOppositeSide')
    opp = 'CallFunc_GetOppositeSide_oppositeSide'
    len_a = p.stmt('Array_Length(L:CallFunc_GetCardsInSupportLineBySide_cards)')
    ret = _ret(p)
    n_expr = c.local('CallFunc_Array_Length_ReturnValue')
    entry.raw = bytearray(opp_stmt.raw)
    s_a = p.new(c.call('GetCardsOnBoardBySide', [c.local(opp), c.T, c.F, c.local('CallFunc_GetCardsInSupportLineBySide_cards')]))
    s_la = p.new(bytes(len_a.raw))
    spawns = p.news(b''.join(c.p_spawn_field('card_unit_routed_troops', 1, n_expr, n_expr) for _ in range(4)))
    s_back = p.jump(ret)
    p.insert_after(entry, [s_a, s_la] + spawns + [s_back])
    p.apply()


def _swap_func(p, stmt, old_full, new_full):
    """把语句里调用的函数导入换成另一个（参数形态相同，如 IsTank -> IsUnit）"""
    c = p.c
    old = struct.pack('<i', c._find_import(old_full))
    new = struct.pack('<i', c.ensure_import(new_full))
    assert bytes(stmt.raw).count(old) == 1, old_full
    stmt.raw = bytearray(bytes(stmt.raw).replace(old, new))


def _int_const_replace(stmt, old, new):
    m = b'' + struct.pack('<i', old)
    assert bytes(stmt.raw).count(m) == 1, ('常量不唯一', old)
    stmt.raw = bytearray(bytes(stmt.raw).replace(m, b'' + struct.pack('<i', new)))


def _doctrine_base(p):
    """contest_doctrine 底板：去掉“选牌抽牌”，返回触发时给 +1+1 的 ChangeAttack / ChangeDefense 语句"""
    p.delete(p.stmt('selectCardToDraw'))
    return p.stmt('ChangeAttack'), p.stmt('ChangeDefense')


def _still_on(p, c, fail):
    """友方总部上是否还挂着本卡（'trigger'，没被“严冬”之类移除）；不在就跳到 fail。返回语句列表"""
    hq_b, card, _ = _hq_get(c, 'self')
    has = _bool(c, 'CallFunc_HasCustomAbilityFromCard_doesIt')
    chk = ctx_final(c, c.local(card), BCO + 'HasCustomAbilityFromCard', [c.string('trigger'), c.self_field('cardID'), c.local(has)])
    return p.news(hq_b + chk) + [p.jump_if_not(c.local(has), fail)]


def barbarossa(ua):
    """巴巴罗萨计划（grim_day 底板：它有 打出 / 其他卡进场 / 回合开始 三个钩子，结构同 homewar 的 pop_flow 写法）。
    打出：把本卡挂到友方总部（'trigger'）；
    其他卡进场：是友方单位、在场上，且总部上还挂着本卡 -> +2+1、行动花费 -1；
    友方回合开始：总部上还挂着本卡 -> 将 1 张“闪击”加入手中。
    “严冬”移除总部持续效果后，两个效果都随之消失。底板原来的加税逻辑全部成为死代码"""
    p = Prog(ua)
    c = p.c
    pop = _pop_flow(p)

    def end():
        return p.new(bytes(pop.raw))

    # 打出
    hq_b, _, cid = _hq_get(c, 'self')
    o = _bool(c, 'CallFunc_CustomAbilityAdd_qqq')
    add = c.call('CustomAbilityAdd', [c.string('trigger'), c.local(cid), c.self_field('cardID'), c.F, c.F, c.F, c.local(o)])
    _lead(p, _entry(p, 'OnPlayedFromHand'), p.news(hq_b + add) + [end()])
    # 其他卡进场
    e1 = end()
    u = c.local('K2Node_Event_cardPlayed')
    isu = _bool(c, 'CallFunc_IsUnit_isIt')
    onb = _bool(c, 'CallFunc_IsLocatedOnBoard_isIt')
    o1 = _bool(c, 'CallFunc_ChangeAttack_qqq')
    o2 = _bool(c, 'CallFunc_ChangeDefense_qqq')
    seq = (p.news(ctx_final(c, u, BCO + 'IsUnit', [c.local(isu)])) + [p.jump_if_not(c.local(isu), e1)]
           + p.news(ctx_final(c, u, BCO + 'IsLocatedOnBoard', [c.local(onb)])) + [p.jump_if_not(c.local(onb), e1)]
           + [p.jump_if_not(math(c, 'EqualEqual_ByteByte', [ctx_field(c, u, 'side'), c.self_field('side')]), e1)]
           + _still_on(p, c, e1)
           + p.news(c.call('ChangeAttack', [u, c.self_field('cardID'), c.i(2), c.byte(1), c.F, c.local(o1)])
                    + c.call('ChangeDefense', [u, c.self_field('cardID'), c.i(1), c.byte(1), c.F, c.local(o2)])
                    + c.call('ChangeOperationCost', [u, c.self_field('cardID'), c.i(-1), c.byte(1), c.F, c.F, c.T]))
           + [e1])
    _lead(p, _entry(p, 'OnOtherCardEnterPlay'), seq)
    # 友方回合开始
    e2 = end()
    act = _bool(c, 'CallFunc_IsSideActive_active')
    seq = (p.news(c.final_call(BCO + 'IsSideActive', [c.self_field('side'), c.local(act)])) + [p.jump_if_not(c.local(act), e2)]
           + _still_on(p, c, e2) + p.news(c.p_spawn_hand('card_event_diy_ch_blitz')) + [e2])
    _lead(p, _entry(p, 'OnStartOfTurn'), seq)
    p.apply()


def rtb_marker(ua):
    """柏林之路底板：只留“给敌方总部挂一条持续效果”的外壳，真正的效果由关卡引擎执行；把原来的 +3 防御改成 0"""
    p = Prog(ua)
    _int_const_replace(p.stmt('ChangeDefense'), 3, 0)
    p.apply()


def bob(ua):
    """柏林会战：标准弹药底板，对象从“手牌/牌库里的友方单位”改成“场上的友方单位”，+2+3，行动花费 -1"""
    p = Prog(ua)
    c = p.c
    _swap_func(p, p.stmt('IsLocatedInHand'), '/Script/kards.BaseCardObject.IsLocatedInHand',
               '/Script/kards.BaseCardObject.IsLocatedOnBoard')
    _swap_func(p, p.stmt('IsLocatedInDeck'), '/Script/kards.BaseCardObject.IsLocatedInDeck',
               '/Script/kards.BaseCardObject.IsLocatedOnBoard')
    o1 = c.new_local('BoolProperty', 'CallFunc_ChangeAttack_qqq')
    o2 = c.new_local('BoolProperty', 'CallFunc_ChangeDefense_qqq')
    a = p.new(c.call('ChangeAttack', [c.self_field('tempCard'), c.self_field('cardID'), c.i(2), c.byte(1), c.F, c.local(o1)]))
    d = p.new(c.call('ChangeDefense', [c.self_field('tempCard'), c.self_field('cardID'), c.i(3), c.byte(1), c.F, c.local(o2)]))
    p.replace(p.stmt('ChangeKreditCost'), [a, d])
    p.apply()


def randhand(ua, cards):
    """lend_lease 底板：随机把 cards 里的一张加入手牌"""
    p = Prog(ua)
    c = p.c
    entry = p.stmt('DrawCardsFromDeckBySide')
    ret = _ret(p)
    n = len(cards)
    r = c.new_local('IntProperty', 'CallFunc_RandomIntFromRangeWithStream_randomResult')
    entry.raw = bytearray(c.call('RandomIntFromRangeWithStream', [c.i(0), c.i(n - 1), c.local(r)]))
    blocks = [p.news(c.p_spawn_hand(x)) for x in cards]
    seq = list(blocks[-1])
    for i in range(n - 2, -1, -1):
        jn = p.jump_if_not(math(c, 'EqualEqual_IntInt', [c.local(r), c.i(i)]), seq[0])
        seq = [jn] + blocks[i] + [p.jump(ret)] + seq
    p.insert_after(entry, seq)
    p.apply()


def _hq_lasting(ua, who, turn_of, effect, play=None):
    """front_formation（方面军）底板：打出时先执行 play(c) 返回的字节，再把本卡挂到 who 方总部（CustomAbilityAdd 'trigger'），
    总部上显示的就是本卡卡面；之后 turn_of 方回合开始时，若该总部上还挂着本卡（没被“严冬”移除），
    执行 effect(p, c, ret) 返回的语句列表"""
    p = Prog(ua)
    c = p.c
    ret = _ret(p)
    # 打出
    entry = p.stmt('GetLocationCardBySide(L:CallFunc_GetLocationCardBySide_card, ')
    old_add = p.stmt("CustomAbilityAdd('trigger'")
    hq_b, _, cid = _hq_get(c, who)
    o = _bool(c, 'CallFunc_CustomAbilityAdd_qqq')
    add = c.call('CustomAbilityAdd', [c.string('trigger'), c.local(cid), c.self_field('cardID'), c.F, c.F, c.F, c.local(o)])
    _lead(p, entry, p.news((play(c) if play else b'') + hq_b + add))
    p.delete(old_add)
    # 回合开始（底板：enterPlayOnTurn>0 后跳到 IsSideActive(self.side) 这句）
    old_act = p.stmt('IsSideActive(self.side')
    old_body = p.stmts[p.stmts.index(old_act) + 1:p.stmts.index(p.stmt("GetLocationCardBySide(L:CallFunc_GetLocationCardBySide_card, "))]
    if turn_of == 'enemy':
        c._opp_side()
        side_b, side = c.final_call(BCO + 'GetOppositeSide', [c.local(c.opp)]), c.local(c.opp)
    else:
        side_b, side = b'', c.self_field('side')
    act = _bool(c, 'CallFunc_IsSideActive_active')
    hq_b, card, _ = _hq_get(c, who)
    has = _bool(c, 'CallFunc_HasCustomAbilityFromCard_doesIt')
    chk = ctx_final(c, c.local(card), BCO + 'HasCustomAbilityFromCard', [c.string('trigger'), c.self_field('cardID'), c.local(has)])
    seq = (p.news(side_b + c.final_call(BCO + 'IsSideActive', [side, c.local(act)])) + [p.jump_if_not(c.local(act), ret)]
           + p.news(hq_b + chk) + [p.jump_if_not(c.local(has), ret)] + effect(p, c, ret) + [p.jump(ret)])
    p.replace(old_act, seq)
    for s in old_body:                         # 原来的“受到 1 点伤害、加入 T-34”整段删掉
        p.delete(s)
    p.apply()


def prod(ua):
    """改进生产流程：额外获得 2 个指挥点槽。使友方总部获得：“友方回合开始时，获得 1 个指挥点。”"""
    _hq_lasting(ua, 'self', 'self', lambda p, c, ret: p.news(c.p_kredits(1)),
                play=lambda c: c.p_gain_slot() + c.p_gain_slot())


def normandy(ua):
    """诺曼底登陆：使敌方总部获得：“友方回合开始时，随机使 1 个友方单位获得 -2-2。”
    攻击力照 root_out_the_enemy 用 ChangeAttack(-2)；防御力照官方用 AddDefenseToMultipleCards(-2)（会正常结算阵亡）"""
    def eff(p, c, ret):
        arr = _cards_local(c, 'CallFunc_GetCardsOnBoardBySide_cards')
        obj = c.new_object_local('CallFunc_GetRandomCard_randomCard')
        ids = c.new_local('ArrayProperty<Int>', 'Temp_affected_ids')
        r = c.new_local('IntProperty', 'CallFunc_Array_Add_ReturnValue')
        o1 = _bool(c, 'CallFunc_ChangeAttack_qqq')
        o2 = c.new_local('IntProperty', 'CallFunc_AddDefenseToMultipleCards_qqq')
        pick = (c.call('GetCardsOnBoardBySide', [c.local(c.opp), c.T, c.F, c.local(arr)])
                + c.call('GetRandomCard', [c.local(arr), c.F, c.local(obj)]))
        hit = (c.call('ChangeAttack', [c.local(obj), c.self_field('cardID'), c.i(-2), c.byte(1), c.F, c.local(o1)])
               + _array_lib(c, 'Array_Clear', [c.local(ids)])
               + _array_lib(c, 'Array_Add', [c.local(ids), ctx_field(c, c.local(obj), 'cardID')], ret=r)
               + c.call('AddDefenseToMultipleCards', [c.local(ids), c.i(-2), c.self_field('cardID'), c.local(o2)]))
        return p.news(pick) + [p.jump_if_not(math(c, 'IsValid', [c.local(obj)]), ret)] + p.news(hit)
    _hq_lasting(ua, 'enemy', 'enemy', eff)


def nero(ua):
    """尼禄计划（embargo 底板）：下个回合，敌方失去 6 个指挥点，随机弃 1 张牌。将 1 张“城市废墟”加入手中"""
    p = Prog(ua)
    c = p.c
    give = p.stmt('GiveKreditsBySide')
    _int_const_replace(give, -2, -6)
    out = c.new_local('IntProperty', 'CallFunc_DiscardRandomCardFromHand_discardedCardID')
    p.insert_after(give, [p.new(c.call('DiscardRandomCardFromHand', [c.local('CallFunc_GetOppositeSide_oppositeSide'),
                                                                     c.self_field('cardID'), c.local(out)]))])
    p.insert_after(p.stmt('PersistCustomFields', 1), p.news(c.p_spawn_hand('card_event_diy_ch_ruins')))
    p.apply()


def surrender(ua):
    """向西方投降（front_and_homeland 底板）：若在手中，友方回合开始时，获得 -12 花费。打出：消灭敌方总部"""
    p = Prog(ua)
    c = p.c
    ret = _ret(p)
    # 回合开始：原“在卡组中 + 第 7/8 回合 -> 抽出本卡”改成“在手中 -> -12 花费”
    _swap_func(p, p.stmt('IsLocatedInDeck'), BCO + 'IsLocatedInDeck', BCO + 'IsLocatedInHand')
    for sub in ('EqualEqual_IntInt(L:K2Node_Event_turnnumber, 7)', 'EqualEqual_IntInt(L:K2Node_Event_turnnumber, 8)',
                'BooleanOR', 'pop_flow_if_not(L:CallFunc_BooleanOR_ReturnValue)'):
        p.delete(p.stmt(sub))
    o = _bool(c, 'CallFunc_ChangeKreditCost_qqq')
    p.replace(p.stmt('DrawSpecificCardFromDeckBySide'),
              [p.new(c.call('ChangeKreditCost', [c.SELF, c.self_field('cardID'), c.i(-12), c.byte(1), c.F, c.local(o)]))])
    # 打出：原“卡组中奇数花费德国牌 -1”整段不走了，改成对敌方总部造成 999 点伤害
    _lead(p, _entry(p, 'OnPlayedFromHand'), p.news(c.p_hit(999, 'enemy')) + [p.jump(ret)])
    p.apply()


def collapse(ua):
    """帝国经济崩溃（raid 底板）：本局对战中，敌方手牌具有 +2 花费。
    底板只管“下个回合”：把三处 enterPlayOnTurn+1 == 回合数 改成 <=，回合结束时撤销加费的那段不再执行"""
    p = Prog(ua)
    for s in [s for s in p.stmts if 'EqualEqual_IntInt(L:CallFunc_Add_IntInt_ReturnValue_' in s.text]:
        _swap_func(p, s, '/Script/Engine.KismetMathLibrary.EqualEqual_IntInt', '/Script/Engine.KismetMathLibrary.LessEqual_IntInt')
    end = _entry(p, 'OnEndOfTurn')
    end.raw = bytearray(_pop_flow(p).raw)       # 外层 push_flow 指向 return：弹栈即结束
    end.target = None
    p.apply()


START_ID_MAX = 1000     # 开局卡组（含总部）的卡牌编号从 1 起；效果生成的牌编号是 生成者编号*1000+n（对局日志实测）


def reinforce(ua):
    """后方增援（colossus 底板）：随机将开局卡组中一半的牌的复制洗入卡组，抽 2 张牌。
    底板：扫敌方卡组（编号数组）里的指令进 possibleOrders -> 随机 3 次复制洗入，并给复制挂“抽 1 张”。
    改成：扫 GetAllCards（全部卡牌对象，官方 mobilization 的写法）里的友方开局牌：
      友方、编号 < START_ID_MAX、是单位或指令（排除总部）、不是本卡同名牌（免得复制出新的后方增援连环触发）；
    次数 = 池子张数的一半，每次随机取 1 张复制洗入后移出池子（不重复）；
    去掉挂能力和“卡组里没有指令”的提示；洗牌后抽 2 张"""
    p = Prog(ua)
    c = p.c
    arr = _cards_local(c, 'CallFunc_GetAllCards_cards')
    card = 'CallFunc_GetCardFromID_card'
    cd = c.local(card)
    # 收集循环：卡组编号数组 -> 全部卡牌对象数组；Array_Get 直接取到卡牌变量里，不再 GetCardFromID
    for s in [s for s in p.stmts if 'GetDeckByside(' in s.text]:
        p.replace(s, [p.new(c.call('GetAllCards', [c.local(arr)]))])
    p.replace(p.stmt('Array_Length(L:CallFunc_GetDeckByside_deckCardIDs)'),
              [p.new(_array_lib(c, 'Array_Length', [c.local(arr)], ret='CallFunc_Array_Length_ReturnValue_1'))])
    for s in [s for s in p.stmts if 'Array_Get(L:CallFunc_GetDeckByside_deckCardIDs' in s.text]:
        p.replace(s, [p.new(_array_lib(c, 'Array_Get', [c.local(arr), c.local('Temp_int_Array_Index_Variable_2'), cd]))])
    for s in [s for s in p.stmts if 'GetCardFromID(L:CallFunc_Array_Get_Item' in s.text]:
        p.delete(s)
    # 过滤：结果写进底板原来的 IsOrder 输出，后面的 pop_flow_if_not 照用
    ok = 'CallFunc_IsOrder_isIt'
    bu, bo = _bool(c, 'CallFunc_IsUnit_isIt'), _bool(c, 'CallFunc_IsOrder_isIt')
    b1, b2, b3 = (_bool(c, 'CallFunc_EqualEqual_ByteByte_ReturnValue'), _bool(c, 'CallFunc_Less_IntInt_ReturnValue'),
                  _bool(c, 'CallFunc_NotEqual_NameName_ReturnValue'))
    filt = (ctx_final(c, cd, BCO + 'IsUnit', [c.local(bu)]) + ctx_final(c, cd, BCO + 'IsOrder', [c.local(bo)])
            + _let(c, ok, math(c, 'BooleanOR', [c.local(bu), c.local(bo)]))
            + _let(c, b1, math(c, 'EqualEqual_ByteByte', [ctx_field(c, cd, 'side'), c.self_field('side')]))
            + _let(c, b2, math(c, 'Less_IntInt', [ctx_field(c, cd, 'cardID'), c.i(START_ID_MAX)]))
            + _let(c, b3, math(c, 'NotEqual_NameName', [ctx_field(c, cd, 'name'), c.self_field('name')]))
            + b''.join(_let(c, ok, math(c, 'BooleanAND', [c.local(ok), c.local(b)])) for b in (b1, b2, b3)))
    p.replace(p.stmt('IsOrder(L:CallFunc_IsOrder_isIt)'), p.news(filt))
    # 次数：池子张数的一半（在“池子非空 -> 开始抽取”那句跳转前算好）
    half = c.new_local('IntProperty', 'CallFunc_Divide_IntInt_ReturnValue')
    go = p.stmts[p.idx('if not (L:CallFunc_Greater_IntInt_ReturnValue)') + 1]
    assert go.op == 0x06
    p.insert_before(go, p.news(_let(c, half, math(c, 'Divide_IntInt', [c.local('CallFunc_Array_Length_ReturnValue'), c.i(2)]))))
    p.replace(p.stmt('LessEqual_IntInt(L:Temp_int_Variable, 2)'),
              p.news(_let(c, 'CallFunc_LessEqual_IntInt_ReturnValue', math(c, 'Less_IntInt', [c.local('Temp_int_Variable'), c.local(half)]))))
    # 抽中的移出池子
    rm = _bool(c, 'CallFunc_Array_RemoveItem_ReturnValue')
    p.insert_after(p.stmt('SpawnCardInDeckBySide(self.side, L:CallFunc_GetRandomCard_randomCard'),
                   p.news(_array_lib(c, 'Array_RemoveItem', [c.self_field('possibleOrders'), c.local('CallFunc_GetRandomCard_randomCard')], ret=rm)))
    for sub in ("JSON_AddToIntArray(self, 'cardsThatDraw'", 'PersistCustomFields', 'Array_Get(L:CallFunc_SpawnCardInDeckBySide_spawnedCardIDs',
                "CustomAbilityAdd('passive'", 'Temp_text_Variable = text(', 'ShowNotification'):
        p.delete(p.stmt(sub))
    p.insert_after(p.stmt('ShuffleDeckBySide'), p.news(c.p_draw(2)))
    p.apply()


# ---- 第三批：随机事件池 + 保卫莫斯科 ----
def _const_i(stmt, old, new):
    """把语句里唯一的 int 常量 old（0x1d 前缀）改成 new"""
    m = b'\x1d' + struct.pack('<i', old)
    assert bytes(stmt.raw).count(m) == 1, ('int 常量不唯一', old, stmt.text[:80])
    stmt.raw = bytearray(bytes(stmt.raw).replace(m, b'\x1d' + struct.pack('<i', new)))


def _name_in(c, expr, names, out):
    """out = (expr == names[0]) OR (expr == names[1]) ...；返回字节"""
    b = _let(c, out, math(c, 'EqualEqual_NameName', [expr, c.name_const(names[0])]))
    for n in names[1:]:
        t = _bool(c, 'CallFunc_EqualEqual_NameName_ReturnValue')
        b += _let(c, t, math(c, 'EqualEqual_NameName', [expr, c.name_const(n)]))
        b += _let(c, out, math(c, 'BooleanOR', [c.local(out), c.local(t)]))
    return b


def _hq_def_expr(c, who, amt):
    """who 方总部 +amt 防御（amt 是表达式字节）"""
    hq_b, card, _ = _hq_get(c, who)
    o = _bool(c, 'CallFunc_ChangeDefense_qqq')
    return hq_b + c.call('ChangeDefense', [c.local(card), c.self_field('cardID'), amt, c.byte(1), c.F, c.local(o)])


def kiev(ua):
    """基辅大合围（gunboat_run 底板：回合结束时弃掉此牌）：若友方控制前线，对所有敌方支援阵线单位造成 4 点伤害。
    底板“对敌方总部造成 1 点伤害”那句换掉，前面的 GetOppositeSide 照用"""
    p = Prog(ua)
    c = p.c
    dmg = p.stmt('DamageCard(L:CallFunc_GetLocationCardBySide_card, 1')
    nxt = p.stmts[p.stmts.index(dmg) + 1]              # 原来的 jump return
    ctl = _bool(c, 'CallFunc_DoesSideControlTheFrontline_doesHe')
    arr = _cards_local(c, 'CallFunc_GetCardsInSupportLineBySide_cards')
    ids = c.new_local('ArrayProperty<Int>', 'Temp_damage_ids')
    gone = c.new_local('ArrayProperty<Int>', 'CallFunc_DamageMultipleCards_cardsDestroyed')
    r = c.new_local('IntProperty', 'CallFunc_Array_Add_ReturnValue')
    hit = p.new(c.call('DamageMultipleCards', [c.local(ids), c.i(4), c.self_field('cardID'), c.local(gone)]))
    body = lambda it, n: p.news(_array_lib(c, 'Array_Add', [c.local(ids), ctx_field(c, it, 'cardID')], ret=r))
    seq = (p.news(c.call('DoesSideControlTheFrontline', [c.self_field('side'), c.local(ctl)])) + [p.jump_if_not(c.local(ctl), nxt)]
           + p.news(c.call('GetCardsInSupportLineBySide', [c.local('CallFunc_GetOppositeSide_oppositeSide'), c.T, c.F, c.local(arr)]))
           + _foreach(p, c, arr, body, hit) + [hit])
    p.replace(dmg, seq)
    p.apply()


def _rand_spawn(p, c, pool, target):
    """从 pool 随机召集 1 个到己方支援阵线，然后跳到 target"""
    n = len(pool)
    r = c.new_local('IntProperty', 'CallFunc_RandomIntFromRangeWithStream_randomResult')
    blocks = [p.news(c.p_spawn_field(x)) for x in pool]
    seq = blocks[-1] + [p.jump(target)]
    for i in range(n - 2, -1, -1):
        seq = [p.jump_if_not(math(c, 'EqualEqual_IntInt', [c.local(r), c.i(i)]), seq[0])] + blocks[i] + [p.jump(target)] + seq
    return p.news(c.call('RandomIntFromRangeWithStream', [c.i(0), c.i(n - 1), c.local(r)])) + seq


SATELLITES = ['card_unit_185th_folgore', 'card_unit_wolves_of_tuscany', 'card_unit_9th_bersaglieri', 'card_unit_m13_40',
              'card_unit_i_stridsgruppan', 'card_unit_infantry_regiment_25', 'card_unit_coastal_battalion_7', 'card_unit_white_guard']


def satellites(ua):
    """侧翼的仆从军（lend_lease 底板）：随机将 3 个意大利 / 芬兰稀有单位加入支援阵线"""
    def build(p, c, ret):
        seq = [p.jump(ret)]
        for _ in range(3):
            seq = _rand_spawn(p, c, SATELLITES, seq[0]) + seq
        return seq
    _lend_body(ua, build)


def prokhorovka(ua):
    """普罗霍罗夫卡（lend_lease 底板）：使所有友方坦克获得 +2+1 和“溢出伤害打到总部”（官方 ura 的 'excess' 自定义能力，
    结算由游戏核心的 ApplyDamageToCard 读 HasCustomAbility('excess') 完成）"""
    def build(p, c, ret):
        arr = _cards_local(c, 'CallFunc_GetCardsOnBoardBySide_cards')
        done = p.jump(ret)

        def body(it, nxt):
            tank = _bool(c, 'CallFunc_IsTank_isIt')
            o1, o2, o3 = _bool(c, 'CallFunc_ChangeAttack_qqq'), _bool(c, 'CallFunc_ChangeDefense_qqq'), _bool(c, 'CallFunc_CustomAbilityAdd_qqq')
            return (p.news(ctx_final(c, it, BCO + 'IsTank', [c.local(tank)])) + [p.jump_if_not(c.local(tank), nxt)]
                    + p.news(c.call('ChangeAttack', [it, c.self_field('cardID'), c.i(2), c.byte(1), c.F, c.local(o1)])
                             + c.call('ChangeDefense', [it, c.self_field('cardID'), c.i(1), c.byte(1), c.F, c.local(o2)])
                             + c.call('CustomAbilityAdd', [c.string('excess'), ctx_field(c, it, 'cardID'), c.self_field('cardID'),
                                                           c.T, c.F, c.F, c.local(o3)])
                             + c.call('PersistCustomFields', [ctx_field(c, it, 'cardID'), c.F])))
        return (p.news(c.call('GetCardsOnBoardBySide', [c.self_field('side'), c.T, c.F, c.local(arr)]))
                + _foreach(p, c, arr, body, done) + [done])
    _lend_body(ua, build)


def _hand_discard(build_match, per):
    """lend_lease 底板：遍历己方手牌，build_match(c, item, out) 判定为真的弃掉并计数；
    之后 per(p, c, cnt_expr, ret) 返回结算语句"""
    def build(p, c, ret):
        arr = _cards_local(c, 'CallFunc_GetCardsInHandBySide_cards')
        cnt = c.new_local('IntProperty', 'Temp_discard_count')
        after = per(p, c, c.local(cnt), ret)

        def body(it, nxt):
            ok = _bool(c, 'CallFunc_match_ReturnValue')
            d = _bool(c, 'CallFunc_DiscardCardFromHand_success')
            return (p.news(build_match(c, it, ok)) + [p.jump_if_not(c.local(ok), nxt)]
                    + p.news(c.call('DiscardCardFromHand', [ctx_field(c, it, 'cardID'), c.self_field('cardID'), c.F, c.F, c.local(d)])
                             + _let(c, cnt, math(c, 'Add_IntInt', [c.local(cnt), c.i(1)]))))
        return (p.news(_let(c, cnt, c.i(0)) + c.call('GetCardsInHandBySide', [c.self_field('side'), c.local(arr)]))
                + _foreach(p, c, arr, body, after[0]) + after)
    return build


def west(ua):
    """奔向西方（lend_lease 底板）：弃掉手中所有单位，每弃掉 1 张，使友方总部获得 +3 防御力"""
    def per(p, c, cnt, ret):
        amt = c.new_local('IntProperty', 'CallFunc_Multiply_IntInt_ReturnValue')
        return p.news(_let(c, amt, math(c, 'Multiply_IntInt', [cnt, c.i(3)])) + _hq_def_expr(c, 'self', c.local(amt))) + [p.jump(ret)]
    _lend_body(ua, _hand_discard(lambda c, it, out: ctx_final(c, it, BCO + 'IsUnit', [c.local(out)]), per))


def airlift(ua):
    """戈林的空运承诺（front_formation 底板）：使友方总部获得：“友方回合开始时，随机使 1 个单位（不论双方）获得 +2+2。”"""
    def eff(p, c, ret):
        arr = _cards_local(c, 'CallFunc_GetAllUnitsOnBoard_cards')
        obj = c.new_object_local('CallFunc_GetRandomCard_randomCard')
        o1, o2 = _bool(c, 'CallFunc_ChangeAttack_qqq'), _bool(c, 'CallFunc_ChangeDefense_qqq')
        pick = c.call('GetAllUnitsOnBoard', [c.F, c.local(arr)]) + c.call('GetRandomCard', [c.local(arr), c.F, c.local(obj)])
        hit = (c.call('ChangeAttack', [c.local(obj), c.self_field('cardID'), c.i(2), c.byte(1), c.F, c.local(o1)])
               + c.call('ChangeDefense', [c.local(obj), c.self_field('cardID'), c.i(2), c.byte(1), c.F, c.local(o2)]))
        return p.news(pick) + [p.jump_if_not(math(c, 'IsValid', [c.local(obj)]), ret)] + p.news(hit)
    _hq_lasting(ua, 'self', 'self', eff)


NEW_TANKS = ['card_unit_panther_d_winter', 'card_unit_tiger_i_e', 'card_unit_maus']


def newtank(ua):
    """新坦克亮相（contest_doctrine 底板）：从豹式 D / 虎式 E / 鼠式中开发 1 张。
    使友方总部获得：“部署这几种坦克时，使前线所有单位撤退。”（底板的“部署坦克时 +1+1”换成撤退，坦克过滤换成这三个卡名）"""
    # 开发候选：GetChooseSpawnCards 里“德国、花费 >= 4、坦克”的过滤换成卡名
    p = Prog(ua, 'GetChooseSpawnCards')
    c = p.c
    c.owner_local = p.ei + 1
    filt = p.stmt('L:CallFunc_BooleanAND_ReturnValue_1 = ')
    p.replace(filt, p.news(_name_in(c, ctx_field(c, c.local('CallFunc_Array_Get_Item'), 'name'), NEW_TANKS, 'CallFunc_BooleanAND_ReturnValue_1')))
    # 候选池不用 GetAllActiveStaticCards：它按 DT_CardSets 的 bIsActive 和黑名单过滤，
    # 豹式 D（WinterWar）、鼠式（BloodAndIron）进不了池，实机只剩虎式 E（12-19 用户截图）。
    # 改成按卡名逐张 FunctionLibrary.GetStaticCard 拼数组（写法照 BP_CardFunctions.CreateCardObject：0x5f LetObj + 0x68 静态调用）
    pool = p.stmt('GetAllActiveStaticCards(')
    arr = c.local('CallFunc_GetAllActiveStaticCards_cards')
    gsc = c.ensure_import('/Script/kards.FunctionLibrary.GetStaticCard')
    obj = c.new_object_local('CallFunc_GetStaticCard_ReturnValue')
    n_add = c.new_local('IntProperty', 'CallFunc_Array_Add_ReturnValue')
    build = [_array_lib(c, 'Array_Clear', [arr])]
    for name in NEW_TANKS:
        build.append(b'\x5f' + c.local(obj) + b'\x68' + struct.pack('<i', gsc) + c.name_const(name) + b'\x16')
        build.append(_array_lib(c, 'Array_Add', [arr, c.local(obj)], ret=n_add))
    p.replace(pool, p.news(b''.join(build)))
    p.apply()
    # 部署时
    p = Prog(ua)
    c = p.c
    p.replace(p.stmt('IsTank(L:CallFunc_IsTank_isIt)'),
              p.news(_name_in(c, ctx_field(c, c.self_field('tempCard'), 'name'), NEW_TANKS, 'CallFunc_IsTank_isIt')))
    arr = _cards_local(c, 'CallFunc_GetAllCardsInFrontline_cards')
    p.replace(p.stmt('ChangeAttack'), p.news(c.call('GetAllCardsInFrontline', [c.F, c.local(arr)])
                                             + c.call('MakeCardRetreat', [c.local(arr), c.self_field('cardID')])))
    p.delete(p.stmt('ChangeDefense'))
    p.apply()


def bagration(ua):
    """巴格拉季昂行动（for_the_emperor 底板）：直到回合结束，使所有友方单位获得 +3 攻击力和 -1 行动花费。
    底板只给日本单位：把阵营判断的跳转改成无条件跳到加成那句，+1 改 +3（回合结束撤销行动花费的逻辑原样）"""
    p = Prog(ua)
    br = p.stmt('if not (L:K2Node_SwitchEnum_CmpSuccess)')
    p.replace(br, [p.jump(br.target)])
    _const_i(p.stmt('AddAttackUntilEndOfTurn'), 1, 3)
    p.apply()


def fuel(ua):
    """燃料枯竭（contest_doctrine 底板）：使敌方总部获得：“友方单位部署时，使其获得 +1 行动花费。打出‘合成机油’时，移除此效果。”
    底板的触发检查本来就是“打出者那一方的总部上挂着本卡”，挂到敌方总部后自然只对敌方生效"""
    p = Prog(ua)
    c = p.c
    atk, df = _doctrine_base(p)
    # 打出：挂到敌方总部
    old_get = p.stmt('GetLocationCardBySide(L:CallFunc_GetLocationCardBySide_card, L:CallFunc_GetLocationCardBySide_locationCardID, self.side')
    old_add = p.stmt("CustomAbilityAdd('trigger'")
    hq_b, _, cid = _hq_get(c, 'enemy')
    o = _bool(c, 'CallFunc_CustomAbilityAdd_qqq')
    p.replace(old_get, p.news(hq_b + c.call('CustomAbilityAdd', [c.string('trigger'), c.local(cid), c.self_field('cardID'), c.F, c.F, c.F, c.local(o)])))
    p.delete(old_add)
    # 其他卡打出：合成机油 -> 移除；单位 -> +1 行动花费
    ret = _ret(p)
    tc = c.self_field('tempCard')
    is_oil = _bool(c, 'CallFunc_EqualEqual_NameName_ReturnValue')
    rm = _bool(c, 'CallFunc_CustomAbilityRemove_qqq')
    on_board = p.stmt('IsLocatedOnBoard(L:CallFunc_IsLocatedOnBoard_isIt)')
    p.insert_before(on_board, p.news(_let(c, is_oil, math(c, 'EqualEqual_NameName', [ctx_field(c, tc, 'name'), c.name_const('card_event_synthetic_oil')])))
                    + [p.jump_if_not(c.local(is_oil), on_board)]
                    + p.news(c.call('CustomAbilityRemove', [c.string('trigger'), c.local('CallFunc_GetLocationCardBySide_locationCardID_1'),
                                                            c.self_field('cardID'), c.F, c.local(rm)])) + [p.jump(ret)])
    _swap_func(p, p.stmt('IsTank'), BCO + 'IsTank', BCO + 'IsUnit')
    p.replace(atk, p.news(c.call('ChangeOperationCost', [tc, c.self_field('cardID'), c.i(1), c.byte(1), c.F, c.F, c.T])))
    p.delete(df)
    p.apply()


def moscow_cm(ua):
    """保卫莫斯科（hms_talbot 底板，反制）：友方总部受到致命伤害时，使其获得免疫和“这次伤害 + 10”的防御力
    （免疫挡不挡得住正在结算的这次伤害不确定，所以把伤害也补上，保证扛下来后至少剩原血量 + 10），
    将 1 张“莫斯科保卫战”加入手中（下个友方回合打出：总部变成莫斯科、防御力设为 25、开启伟大的卫国战争）。
    免疫的给予者记成总部自己（转换卡里按同样的编号移除）"""
    p = Prog(ua)
    c = p.c
    to = c.local('K2Node_Event_toCard')
    o1, o2 = _bool(c, 'CallFunc_GiveImmune_qqq'), _bool(c, 'CallFunc_ChangeDefense_qqq')
    p.replace(p.stmt('ChangeDefense(L:K2Node_Event_toCard'),
              p.news(c.call('GiveImmune', [ctx_field(c, to, 'cardID'), ctx_field(c, to, 'cardID'), c.local(o1)])
                     + c.call('ChangeDefense', [to, c.self_field('cardID'), math(c, 'Add_IntInt', [c.local('K2Node_Event_damage'), c.i(10)]),
                                                c.byte(1), c.F, c.local(o2)])
                     + c.p_spawn_hand('card_event_diy_ch_moscow')))
    p.apply()


def moscow(ua):
    """莫斯科保卫战（Comet 的 wards_campaign_frostbite 底板：手工把友方总部换成 card_location_moscow，
    官方 ConvertCard 遇到地点卡直接跳过，所以只能这样换）。防御力设为 25（原 20），换之前移除“保卫莫斯科”给的免疫，
    换完把“伟大的卫国战争”加入手中"""
    p = Prog(ua)
    c = p.c
    for s in [s for s in p.stmts if s.text.startswith('self.cardFunction.ChangeDefense(')]:
        _const_i(s, 20, 25)
    hq_b, _, cid = _hq_get(c, 'self')
    o = _bool(c, 'CallFunc_RemoveImmune_qqq')
    entry = _entry(p, 'OnPlayedFromHand')
    keep = p.new(bytes(entry.raw))
    _lead(p, entry, p.news(hq_b + c.call('RemoveImmune', [c.local(cid), c.local(cid), c.local(o), c.F])) + [keep])
    p.insert_after(p.stmt('ChangeDefense(L:CallFunc_CreateCardObject_cardObject'), p.news(c.p_spawn_hand('card_event_diy_ch_homewar')))
    p.apply()


def berlin(ua):
    """向柏林进军！（lend_lease 底板）：总部 +20，把“柏林之路”加入手中，在友方总部 JSON 记 ch_berlin（卫国战争据此停发迟滞、停阵亡回血）"""
    def build(p, c, ret):
        flag, _ = _hq_json_bool(c, 'ch_berlin', True)
        return p.news(c.p_spawn_hand('card_event_road_to_berlin') + _hq_def_expr(c, 'self', c.i(20)) + flag)
    _lend_body(ua, build)


LOGIC = {'kiev': kiev, 'satellites': satellites, 'prokhorovka': prokhorovka, 'west': west, 'airlift': airlift,
         'newtank': newtank, 'bagration': bagration, 'fuel': fuel, 'moscow_cm': moscow_cm, 'moscow': moscow, 'berlin': berlin,
         'barbarossa': barbarossa, 'staff': staff, 'rtb_marker': rtb_marker, 'bob': bob,
         'people': people, 'blitz': blitz, 'hitler': hitler, 'delay': delay, 'lastfight': lastfight, 'lastdefense': lastdefense,
         'prod': prod, 'normandy': normandy, 'nero': nero, 'surrender': surrender, 'collapse': collapse, 'reinforce': reinforce,
         'homewar': homewar, 'flight': flight}


def apply(ua, name):
    if name.startswith('randhand='):
        return randhand(ua, name[len('randhand='):].split(','))
    LOGIC[name](ua)
