# -*- coding: utf-8 -*-
"""维护者用：从开发树的 AI 内核（native/、proxy/）导出 AI 卡组 SDK 要用的数据。内核改了就重跑。

    python -X utf8 tools/export_ai_ref.py

产出（都在 platform/data 下，进试用包）：
  ai/modeled.json     每张卡 AI 认不认识效果（check 的覆盖率用，不需要内核）
  ai/api.json         ai_api 白名单每个成员的种类、签名、文档字符串、常量值
  ai/deck_hooks.json  卡组打法的钩子和常量：哪些内置卡组写了
  ai/card_hooks.json  卡牌 AI 模型的钩子（effects.py 文件头的一览）：签名、说明、哪些卡用了
  ai_ref/*.py         内置卡组打法、卡牌模型、effects 的源码副本（ai-show 和作者参考用）
"""
import ast
import inspect
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLAT = os.path.abspath(os.path.join(HERE, '..'))
KARDRE = os.path.abspath(os.path.join(PLAT, '..'))
NATIVE = os.path.join(KARDRE, 'native')
OUT = os.path.join(PLAT, 'data', 'ai')
REF = os.path.join(PLAT, 'data', 'ai_ref')

os.environ['KARDS_NEXT'] = '1'          # 1.62 新基座的卡表和卡组（britain_air、germany_riddle 依赖它）
os.environ['KARDS_AI_MODS'] = os.path.join(KARDRE, 'tmp_dbg', '_no_ai_mods')   # 不加载任何 mod 卡组
sys.path[:0] = [os.path.join(KARDRE, 'proxy'), NATIVE]

import ai_guard      # noqa: E402
import audit         # noqa: E402
import card_db       # noqa: E402
import card_rules    # noqa: E402
import decks         # noqa: E402
import effects       # noqa: E402
import importlib     # noqa: E402

# 卡组打法里内核会读的名字（docs/AI卡组接口调查.md §1）：种类 + 签名
DECK_NAMES = {
    'W': ('required', "{'my_hq','en_hq','threat','front','board'}"),
    'hold': ('required', 'hold(sim, c, ctx) -> float'),
    'persist': ('required', 'persist(sim, u, ctx) -> float'),
    'keep': ('required', 'keep(name, cost) -> bool'),
    'mulligan_keep': ('hook', 'mulligan_keep() -> keep 函数'),
    'allow': ('hook', 'allow(sim, c, ctx) -> bool'),
    'allow_option': ('hook', 'allow_option(sim, c, target_id, choice, ctx) -> bool'),
    'allow_move': ('hook', 'allow_move(sim, u) -> bool'),
    'allow_attack': ('hook', 'allow_attack(sim, u, t) -> bool'),
    'eval_extra': ('hook', 'eval_extra(sim, ctx) -> float'),
    'card_hold': ('hook', 'card_hold(sim, c, ctx) -> float'),
    'support_position': ('hook', 'support_position(my, c) -> int'),
    'search_key': ('hook', 'search_key(sim) -> 可哈希值'),
    'forecast_choice': ('hook', 'forecast_choice(sim, side) -> (天气序号, 费用档, 价值)'),
    'deck_copies': ('hook', 'deck_copies(sim, name) -> float'),
    'neutral_rounds': ('hook', 'neutral_rounds(sim, u, rounds) -> float'),
    'probe_loss': ('hook', 'probe_loss(sim, c) -> float'),
    'pick_develop': ('hook', 'pick_develop(state, side, candidates, planted) -> 卡名'),
    'OPENING': ('const', '卡名列表'), 'CORE': ('const', '卡名列表'), 'PLAY_FIRST': ('const', '卡名元组'),
    'EPHEMERAL': ('const', '卡名集合'), 'MOVE_RANGED': ('const', '兵种元组'),
    'MOVE_RANGED_PLANNER_ONLY': ('const', 'bool'), 'STACK_COUNTERS': ('const', 'bool'),
    'BURN_V': ('const', 'float'), 'ENEMY_BURN_V': ('const', 'float'), 'ENEMY_DRAW_V': ('const', 'float'),
    'SLOT_R': ('const', 'int'), 'SLOT_V': ('const', 'float'), 'KEEP_DAMAGE_LINES': ('const', 'int'),
    'DEVELOP_POOL': ('const', '卡名列表'),
    'METEOR_V': ('const', 'float'), 'SYNTHETIC_RUBBER_ANY': ('const', 'bool'), 'NEUTRAL_R': ('const', 'float'),
    'SIEGE_AVG': ('const', 'float'), 'ARADO_DRAW_BONUS': ('const', 'float'), 'FH_ODD': ('const', 'int'),
    'FH_DRAWS': ('const', 'int'), 'FH_V': ('const', 'float'), 'BANK_V': ('const', 'float'),
    'ALBACORE_MISS_V': ('const', 'float'), 'SUN_READY_V': ('const', 'float'),
}


def _dump(name, obj):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), 'w', encoding='utf-8', newline='\n') as f:
        json.dump(obj, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write('\n')


def modeled():
    out = {}
    for n, v in sorted(card_db.DB.items()):
        if not n.startswith('card_') or n.startswith('card_location_'):
            continue
        out[n] = {'ok': bool(audit.modeled(n)), 'hooks': sorted(effects.CARDS.get(n, {}))}
        if not out[n]['ok']:
            out[n]['text'] = card_rules.text(n)[:200]
    return out


def _sig(obj):
    try:
        return str(inspect.signature(obj))
    except (TypeError, ValueError):
        return ''


def api():
    out = {}
    for mod, members in sorted(ai_guard.ALLOWED.items()):
        if members is None:
            out[mod] = {'stdlib': True}
            continue
        m = importlib.import_module(mod)
        ent = {}
        for name in sorted(members):
            v = getattr(m, name, None)
            e = {}
            if inspect.ismodule(v):
                e['kind'] = 'module'
            elif inspect.isclass(v):
                e['kind'] = 'class'
                e['doc'] = (inspect.getdoc(v) or '')[:600]
            elif callable(v):
                e['kind'] = 'function'
                e['sig'] = name + _sig(v)
                e['doc'] = (inspect.getdoc(v) or '')[:600]
                try:
                    e['src_file'] = os.path.basename(inspect.getsourcefile(v))
                    e['src_line'] = inspect.getsourcelines(v)[1]
                except (TypeError, OSError):
                    pass
            else:
                e['kind'] = 'const'
                r = repr(v)
                e['value'] = r if len(r) <= 200 else r[:200] + '…'
            ent[name] = e
        out[mod] = {'members': ent}
    return out


def deck_hooks():
    """每个名字：种类、签名、写了它的内置卡组（AST 扫顶层赋值和函数定义）"""
    defined = {}
    for key in sorted(decks.listed()):
        path = os.path.join(NATIVE, decks.PLANS[key] + '.py')
        tree = ast.parse(open(path, encoding='utf-8').read())
        names = set()
        for n in tree.body:
            if isinstance(n, ast.FunctionDef):
                names.add(n.name)
            elif isinstance(n, ast.Assign):
                names |= {t.id for t in n.targets if isinstance(t, ast.Name)}
            elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
                names.add(n.target.id)
        defined[key] = names
    return {k: {'kind': kind, 'sig': sig, 'decks': sorted(d for d, ns in defined.items() if k in ns)}
            for k, (kind, sig) in DECK_NAMES.items()}


def card_hooks():
    """effects.py 文件头的钩子一览：「  标签  钩子(参数) -> 返回  说明」，多行说明并进上一条"""
    head = []
    for line in open(os.path.join(NATIVE, 'effects.py'), encoding='utf-8'):
        if not line.startswith('#'):
            break
        head.append(line[1:].rstrip('\n'))
    out, last = {}, None
    for line in head:
        m = re.match(r'\s+(\S+(?:[ ：]\S+)*?)\s{2,}(\w+)(\(.*?\))?(\s*->\s*[^ ]+(?: [^ ]+)?)?(\s*=\s*\S+)?\s*(.*)$', line)
        if m and m.group(2) in effects.HOOKS:
            name = m.group(2)
            sig = name + (m.group(3) or '') + (m.group(4) or '') + (m.group(5) or '')
            if name in out and '(' in out[name]['sig'] and not m.group(3):     # 后文顺带提到这个钩子：并进说明
                out[name]['note'] = (out[name]['note'] + '；' + m.group(1) + '：' + m.group(6).strip()).strip('；')
            else:
                out[name] = {'label': m.group(1), 'sig': sig.strip(), 'note': m.group(6).strip()}
            last = name
        elif last and line.strip() and line.startswith('    ') and not re.match(r'\s+\S+\s{2,}\w+\(', line):
            out[last]['note'] = (out[last]['note'] + ' ' + line.strip()).strip()
    for h in effects.HOOKS:
        users = sorted(n for n, hs in effects.CARDS.items() if h in hs)
        out.setdefault(h, {'label': '', 'sig': h, 'note': ''})
        out[h]['cards'] = users
    return out


META = re.compile(r'^(NAME|TITLE|COMMANDER|AVATAR|HQ|DECK_CODE|ARCHETYPE|MAIN, ALLY|MIX_WEIGHT) = ')


def builtin_decks():
    """内置卡组的元数据和卡表（ai-new from=<内置卡组> 用），以及去掉元数据行后能不能过 mod 代码检查"""
    import ai_decks
    import emote
    out = {}
    for key in decks.listed():
        p = decks.load(key)
        cards, _ = ai_decks.parse_deck_code(p.DECK_CODE)
        counts = {}
        for n in cards:
            counts[n] = counts.get(n, 0) + 1
        d = {'title': p.TITLE, 'main': p.MAIN, 'ally': p.ALLY, 'hq': p.HQ, 'cards': counts}
        for k in ('COMMANDER', 'AVATAR', 'ARCHETYPE', 'MIX_WEIGHT'):
            if hasattr(p, k):
                d[k.lower()] = getattr(p, k)
        if key in getattr(emote, 'DECK', {}):
            d['emotes'] = emote.DECK[key]
        src = open(p.__file__, encoding='utf-8').read()
        body = '\n'.join(x for x in src.split('\n') if not META.match(x))
        d['guard_errors'] = ai_guard.check_source(body, key)
        out[key] = d
    return out


def refs():
    if os.path.isdir(REF):
        shutil.rmtree(REF)
    os.makedirs(REF)
    files = [decks.PLANS[k] + '.py' for k in decks.listed()]
    files += sorted(f for f in os.listdir(NATIVE) if re.fullmatch(r'cards_\w+\.py', f) and f != 'cards_challenge.py')
    files += ['effects.py']
    for f in files:
        shutil.copy(os.path.join(NATIVE, f), os.path.join(REF, f))
    return files


def main():
    m = modeled()
    _dump('modeled.json', m)
    _dump('api.json', api())
    _dump('deck_hooks.json', deck_hooks())
    ch = card_hooks()
    _dump('card_hooks.json', ch)
    bd = builtin_decks()
    _dump('builtin_decks.json', bd)
    for k, v in bd.items():
        if v['guard_errors']:
            print(f'  内置卡组 {k} 搬成 mod 过不了代码检查：{v["guard_errors"][:2]}')
    fs = refs()
    print(f'卡 {len(m)} 张（AI 认识 {sum(v["ok"] for v in m.values())}）；卡牌钩子 {len(ch)} 个'
          f'（有说明 {sum(1 for v in ch.values() if v["label"])}）；参考源码 {len(fs)} 个')


if __name__ == '__main__':
    main()
