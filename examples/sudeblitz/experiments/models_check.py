# -*- coding: utf-8 -*-
"""苏德快攻卡牌模型的内核实测（从 SDK 根目录运行：python -X utf8 examples/sudeblitz/experiments/models_check.py）。

不经过规划器，直接在本机 KAFAKA 内核里构造局面并执行动作，核对 ai/cards.py 与 deck.py 的
eval_extra 是否按官卡蓝图生效：511 团对战保底/受伤升老兵/老兵光环、陆战 2 营对战伤害翻倍、
主宰者与祖国在召唤的回合末结算、北方铁矿/强袭/SU-76M/P-39/99 团/272 团亡计等。
"""
import os
import random
import sys
import tempfile
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
REPO = PROJECT.parents[1]
sys.path.insert(0, str(REPO))
from kafaka import env  # noqa: E402

HOME = env.home()
for _d in ('proxy', 'native'):
    _p = os.path.join(HOME, _d)
    if _p not in sys.path:
        sys.path.insert(0, _p)
from kafaka.sdk import arena as sdk_arena  # noqa: E402

_TMP = tempfile.mkdtemp(prefix='sude_models_')
os.makedirs(os.path.join(_TMP, 'ai_mods'))
sdk_arena.stage(str(PROJECT), os.path.join(_TMP, 'ai_mods'))
os.environ['KARDS_AI_MODS'] = os.path.join(_TMP, 'ai_mods')
os.environ['KARDS_LOG_DIR'] = _TMP

import card_db  # noqa: E402,F401
import deck_mods  # noqa: E402
import decks  # noqa: E402
import live_ai  # noqa: E402
import planner  # noqa: E402
import sim_rules as R  # noqa: E402
from sim import Sim  # noqa: E402
import kafaka.ai_arena as ia  # noqa: E402

PLAN = decks.load('sudeblitz_rush')
assert PLAN is not None, '卡组没加载：' + str(deck_mods.STATUS)
STATE0, _ = ia.new_game({'left': PLAN, 'right': PLAN}, random.Random(1), 'left',
                        {'left': 'normal', 'right': 'normal'})


def make_world(left, right, turn=5, kredits=5, me='left'):
    """按 ai_arena.scenario 的格式造一个 Sim。left/right: {hq, kredits, hand, support, front}"""
    state, _ = ia.new_game({'left': PLAN, 'right': PLAN}, random.Random(1), me,
                           {'left': 'normal', 'right': 'normal'})
    nid = 1000
    for side, spec in (('left', left), ('right', right)):
        cur = state['side'][side]
        cur['hq'].df = spec.get('hq', 20)
        cur['kredits'] = cur['max_kredits'] = spec.get('kredits', kredits if side == me else 0)
        cur['hand'], cur['support'], cur['front'] = [], [], []
        for zone in ('hand', 'support', 'front'):
            for slot, item in enumerate(spec.get(zone, [])):
                name = item if isinstance(item, str) else item['name']
                kw = {} if isinstance(item, str) else {k: v for k, v in item.items() if k != 'name'}
                loc = 'front' if zone == 'front' else zone + '_' + side
                cur[zone].append(ia._real(ia._mk(name, loc, side, nid, **kw), slot))
                nid += 1
    state['turn'] = turn
    world = Sim(state, me, live_ai.TurnLog(state, me))
    world.ctx = {'plan': PLAN}
    return world


def act(world, kind, card_name, target_name=None, k=0):
    """找一张手牌/场上牌执行动作；target_name 为 'hq' 表示敌方总部。
    动作格式同 sim_rules.legal：play/deploy 的目标是 id（0 = 无目标），attack 的目标是对象或 None。"""
    c = next(x for x in world.side[world.me]['hand'] + world.units(world.me) if x.name == card_name)
    t = None
    if target_name == 'hq':
        t = world.side['right' if world.me == 'left' else 'left']['hq']
    elif target_name is not None:
        t = next(x for x in world.units(world.me) + world.units('right' if world.me == 'left' else 'left')
                 if x.name == target_name)
    if kind in ('play', 'deploy'):
        R.apply(world, (kind, c, 0 if t is None else t.id, k))
    elif kind == 'move':
        R.apply(world, (kind, c))
    else:
        # 攻击总部时 act[2] 传 None（apply 里 None 表示打对面总部）
        R.apply(world, (kind, c, None if target_name == 'hq' else t))


def units(world, side):
    return world.units(side)


def check(name, cond, detail=''):
    print(('PASS ' if cond else 'FAIL ') + name + (f'  {detail}' if detail else ''))
    assert cond, name


# 1) 511 团：对战伤害最多打到剩 1 防，受伤后升老兵 3/3 伏击
w = make_world({'front': ['card_unit_511th_regiment']},
               {'front': [{'name': 'card_unit_panzer_35_t', 'atk': 2, 'df': 2, 'op': 1}]})
act(w, 'attack', 'card_unit_511th_regiment', 'card_unit_panzer_35_t')
u = units(w, 'left')[0] if units(w, 'left') else None
check('511 对战保底并升老兵', u is not None and u.name == 'card_unit_511th_regiment_vet'
      and u.atk == 3 and u.df == 3 and u.ambush, f'{u and (u.name, u.atk, u.df, u.ambush)}')
check('511 攻击击杀 2/2', not units(w, 'right'), str([x.name for x in units(w, 'right')]))

# 2) 511 团：强袭的 1 点伤害也能触发升老兵（对战伤害之外的效果伤害）
w = make_world({'hand': ['card_event_rush'], 'support': ['card_unit_511th_regiment'], 'kredits': 1},
               {'support': [{'name': 'card_unit_22_infantry', 'atk': 2, 'df': 3, 'op': 1}]})
act(w, 'play', 'card_event_rush', 'card_unit_511th_regiment')
u = units(w, 'left')[0]
check('强袭触发 511 升老兵', u.name == 'card_unit_511th_regiment_vet' and u.df == 3, f'{u.name} {u.atk}/{u.df}')
check('强袭 4 点随机打死 2/3 敌方', not units(w, 'right'), str([(x.name, x.df) for x in units(w, 'right')]))

# 3) 511 团老兵光环：1 防友方步兵（含自己）具有 +2 攻击力（部署 1/1 步兵后自动吃到 +2 攻）
w = make_world({'hand': ['card_unit_554th_rifles'], 'front': ['card_unit_511th_regiment_vet'], 'kredits': 1}, {})
act(w, 'deploy', 'card_unit_554th_rifles')
rif = next(x for x in units(w, 'left') if x.name == 'card_unit_554th_rifles')
check('511 老兵光环给 1 防步兵 +2 攻', rif.atk == 3, f'{rif.name} atk={rif.atk}')

# 4) 陆战第 2 营：攻击时受到的反击伤害翻倍（2/4 撞 2/2 同归于尽）
w = make_world({'front': ['card_unit_2nd_marines_battalion']},
               {'front': [{'name': 'card_unit_panzer_35_t', 'atk': 2, 'df': 2, 'op': 1}]})
act(w, 'attack', 'card_unit_2nd_marines_battalion', 'card_unit_panzer_35_t')
check('陆战 2 营攻击：反击伤害翻倍同归于尽', not units(w, 'left') and not units(w, 'right'),
      f'left={[x.name for x in units(w, "left")]} right={[x.name for x in units(w, "right")]}')

# 5) 陆战第 2 营：被 3 攻单位攻击时受到 6 点伤害死亡（2/4 只该扛 3 点，翻倍后直接死）
w = make_world({'front': ['card_unit_2nd_marines_battalion']},
               {'front': [{'name': 'card_unit_216th_guards', 'atk': 3, 'df': 5, 'op': 1}]})
R.fight(w, units(w, 'right')[0], units(w, 'left')[0])
check('陆战 2 营被攻击：受到伤害翻倍死亡', not units(w, 'left') and units(w, 'right')[0].df == 3,
      f'left={[(x.name, x.df) for x in units(w, "left")]} right={[(x.name, x.df) for x in units(w, "right")]}')

# 6) 陆战第 2 营：打总部不吃反击
w = make_world({'front': ['card_unit_2nd_marines_battalion']}, {})
act(w, 'attack', 'card_unit_2nd_marines_battalion', 'hq')
u = units(w, 'left')[0]
check('陆战 2 营打总部不掉血', u.df == 4 and w.side['right']['hq'].df == 18, f'df={u.df} hq={w.side["right"]["hq"].df}')

# 7) 主宰者：+2+1；当回合没攻击则 eval_extra 扣掉它的价值
w = make_world({'hand': ['card_event_comrades'], 'front': ['card_unit_panzer_35_t'], 'kredits': 1}, {})
act(w, 'play', 'card_event_comrades', 'card_unit_panzer_35_t')
u = units(w, 'left')[0]
ctx = planner.make_ctx(w, PLAN)
v_no_attack = PLAN.eval_extra(w, ctx)
check('主宰者 +2+1', (u.atk, u.df) == (4, 3), f'{u.atk}/{u.df}')
check('主宰者未攻击扣分', v_no_attack < -2.5, f'eval_extra={v_no_attack}')
act(w, 'attack', 'card_unit_panzer_35_t', 'hq')
v_attacked = PLAN.eval_extra(w, ctx)
check('主宰者攻击后不扣分', abs(v_attacked) < 1e-6, f'eval_extra={v_attacked}')
# 跨回合：新回合里 4/3 的 35(t)（卡面 2/2 + 主宰者 +2+1）没攻击 -> 仍按会回合末被消灭扣分
w2 = make_world({'front': [{'name': 'card_unit_panzer_35_t', 'atk': 4, 'df': 3, 'op': 1}]}, {})
v_next = PLAN.eval_extra(w2, planner.make_ctx(w2, PLAN))
check('主宰者跨回合识别未攻击', v_next < -2.5, f'eval_extra={v_next}')

# 8) 祖国在召唤：拉 272 团（闪击）到支援线；eval_extra 记回合末变 IS-2；272 团亡计拉 IS-2
w = make_world({'hand': ['card_event_motherland_calls'], 'kredits': 3}, {})
act(w, 'play', 'card_event_motherland_calls')
u = units(w, 'left')[0] if units(w, 'left') else None
check('祖国在召唤拉 272 团带闪击', u is not None and u.name == 'card_unit_272nd_guards' and u.blitz,
      f'{u and (u.name, u.blitz)}')
ctx = planner.make_ctx(w, PLAN)
v = PLAN.eval_extra(w, ctx)
check('祖国在召唤 eval_extra 记 IS-2', 1.5 < v < 4.0, f'eval_extra={v}')
R.destroy(w, u)
check('272 团亡计拉 IS-2', any(x.name == 'card_unit_is_i' for x in units(w, 'left')),
      str([x.name for x in units(w, 'left')]))

# 9) 北方铁矿：控制前线 +3 指挥点
w = make_world({'hand': ['card_event_iron_from_the_north'], 'front': ['card_unit_554th_rifles'], 'kredits': 1}, {})
act(w, 'play', 'card_event_iron_from_the_north')
check('北方铁矿控制前线 +3 费', w.side['left']['kredits'] == 3, f'kredits={w.side["left"]["kredits"]}')

# 10) P-39 小蛇：部署随机消灭另 1 个友方单位（这里只有 1 个友方，必定是它）
w = make_world({'hand': ['card_unit_p_39_airacobra'], 'support': ['card_unit_554th_rifles'], 'kredits': 3}, {})
act(w, 'deploy', 'card_unit_p_39_airacobra')
names = sorted(x.name for x in units(w, 'left'))
check('P-39 部署消灭另 1 个友方单位', names == ['card_unit_p_39_airacobra'], str(names))

# 11) SU-76M：部署对友方总部 2 点伤害
w = make_world({'hand': ['card_unit_su_76'], 'kredits': 3}, {})
act(w, 'deploy', 'card_unit_su_76')
check('SU-76M 部署自伤 2', w.side['left']['hq'].df == 18, f'hq={w.side["left"]["hq"].df}')

# 12) 霍尔姆第 99 团：部署后下回合少 1 指挥点（gain 记账 -0.7）
w = make_world({'hand': ['card_unit_99th_kholm'], 'kredits': 1}, {})
act(w, 'deploy', 'card_unit_99th_kholm')
check('99 团下回合少 1 费记账', abs(w.bonus + 0.7) < 1e-6, f'bonus={w.bonus}')

# 13) 216 团已登记模型（避免被当成不认识的牌），效果在 deck.py 估值
import audit  # noqa: E402
check('216 团已登记模型', audit.modeled('card_unit_216th_guards') and audit.modeled('card_unit_216th_guards_vet'))
check('卡组无未模拟牌', all(audit.modeled(n) for n in PLAN.DECK_LIST if n != '?'),
      str([n for n in PLAN.DECK_LIST if not audit.modeled(n)]))

print('\n全部模型检查通过')
