# -*- coding: utf-8 -*-
"""mod 里的 AI 部分：AI 卡组和新卡的 AI 效果模型。

目录结构（都可选；有 ai/ 的项目可以没有 cards/）：
    <项目>/ai/cards.py                  本 mod 新卡的 AI 效果模型（effects.card / @on 注册）
    <项目>/ai/decks/<卡组名>/deck.toml   卡组信息和卡表
    <项目>/ai/decks/<卡组名>/deck.py     打法：W、hold、persist、keep 和各钩子

build 把 deck.toml 编成 deck.json，和 .py 一起放进 .kmod 的 ai/ 下；玩家机器上的合并器解到 work/ai_mods/<mod 编号>/，
KAFAKA 启动时加载（native/deck_mods.py）。代码规则和 deck.json 规范都在 kafaka/ai_guard.py（从开发树同步，勿手改）。
"""
import ast
import json
import os
import tomllib

from kafaka import ai_guard, env
from kafaka.sdk.project import ProjectError, full_name

REQUIRED_FUNCS = ('hold', 'persist')


def _base_names():
    """本机（或 SDK 自带快照）卡组码表里的全部卡名"""
    with open(os.path.join(env.work_dir(), 'deck_codes_all.json'), encoding='utf-8') as f:
        codes = json.load(f)
    return {n for v in codes.values() for n in (v if isinstance(v, list) else [v])}


def _code_errs(path, rel):
    try:
        errs = ai_guard.check_file(path)
    except SyntaxError as e:
        return [f'{rel}: 语法错误：第 {e.lineno} 行 {e.msg}']
    return [f'{rel}: {e}' for e in errs]


def _deck_py_errs(path, rel):
    """deck.py 的必备项（静态检查；真正执行要在 KAFAKA 里）：W、hold、persist、keep 或 mulligan_keep"""
    tree = ast.parse(open(path, encoding='utf-8').read())
    funcs = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    names = {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
    errs = [f'{rel}: 缺函数 {f}' for f in REQUIRED_FUNCS if f not in funcs]
    if 'keep' not in funcs and 'mulligan_keep' not in funcs:
        errs.append(f'{rel}: 缺函数 keep（或 mulligan_keep）')
    if 'W' not in names:
        errs.append(f'{rel}: 缺 W（局面权重，要有 my_hq/en_hq/threat/front/board 五项）')
    return errs


def _resolve(cards, own):
    """卡表里可以用本 mod 新卡的短名，换成游戏内全名"""
    if not isinstance(cards, dict):
        return cards
    return {own.get(k, k): v for k, v in cards.items()}


def load(proj_dir, mod_id, cards):
    """返回 {'cards_py': 路径或 None, 'decks': [(卡组名, deck.json 内容, deck.py 路径)]}；有问题抛 ProjectError。
    cards 是本项目的卡定义（project.load 的结果），卡组里可以直接写它们的短名"""
    adir = os.path.join(proj_dir, 'ai')
    out = {'cards_py': None, 'decks': []}
    if not os.path.isdir(adir):
        return out
    errs = []
    cpy = os.path.join(adir, 'cards.py')
    if os.path.isfile(cpy):
        errs += _code_errs(cpy, 'ai/cards.py')
        out['cards_py'] = cpy
    own = {c['name']: full_name(mod_id, c['base'].rsplit('/', 1)[-1], c['name']) for c in cards}
    known = _base_names() | set(own.values())
    ddir = os.path.join(adir, 'decks')
    for deck_id in sorted(os.listdir(ddir)) if os.path.isdir(ddir) else ():
        rel = f'ai/decks/{deck_id}'
        tp, pp = os.path.join(ddir, deck_id, 'deck.toml'), os.path.join(ddir, deck_id, 'deck.py')
        if not os.path.isfile(tp) or not os.path.isfile(pp):
            errs.append(f'{rel}: 要有 deck.toml 和 deck.py')
            continue
        try:
            with open(tp, 'rb') as f:
                d = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            errs.append(f'{rel}/deck.toml: TOML 写法错误：{e}')
            continue
        d.setdefault('id', deck_id)
        d['cards'] = _resolve(d.get('cards'), own)
        if isinstance(d.get('levels'), dict):
            d['levels'] = {lv: _resolve(c, own) for lv, c in d['levels'].items()}
        errs += [f'{rel}/deck.toml: {e}' for e in
                 ai_guard.check_deck(d, deck_id, known.__contains__, known.__contains__)]
        code_errs = _code_errs(pp, f'{rel}/deck.py')
        errs += code_errs or _deck_py_errs(pp, f'{rel}/deck.py')
        out['decks'].append((deck_id, d, pp))
    if errs:
        raise ProjectError('\n'.join(errs))
    return out


def has_code(ai):
    return bool(ai['cards_py'] or ai['decks'])


def model_bytes(path):
    with open(path, encoding='utf-8-sig') as source:
        tree = ast.parse(source.read(), path)
    aliases = {item.asname or item.name for node in ast.walk(tree) if isinstance(node, ast.Import)
               for item in node.names if item.name == 'effects'}
    class BindModels(ast.NodeTransformer):
        def visit_Attribute(self, node):
            if (isinstance(node.value, ast.Name) and node.value.id in aliases
                    and node.attr in ('card', 'on') and isinstance(node.ctx, ast.Load)):
                return ast.Name(id='_kmod_' + node.attr, ctx=ast.Load())
            return self.generic_visit(node)

        def visit_ImportFrom(self, node):
            if node.module != 'effects':
                return node
            binds = [ast.parse(f'{item.asname or item.name} = _kmod_{item.name}').body[0]
                     for item in node.names if item.name in ('card', 'on')]
            return [node, *binds]

    BindModels().visit(tree)
    events = ('after_deploy ally_converted ally_deployed ally_destroyed ally_draw ally_entered ally_forecast '
              'ally_intel ally_operated ally_order ally_survived ally_unit_added alpine_aura atk_raised attacked '
              'attacking aura choose_one combat_cap cost cost_aura dealt deploy deploy_choose_one deploy_targets '
              'destroyed dmg_bonus enemy_destroyed enemy_draw enemy_order gone_after_attack hand_enemy_draw '
              'hand_value hq_floor intel_spawns keeps_shock kw_aura moved options play pointed reduce shield_hq '
              'slot_gained stat_bonus survived targeted').split()
    helper = ast.parse(f'''
from effects import hook as _kmod_hook, card as _kmod_register
_kmod_owned = set()
_kmod_skipped = {{}}
def _kmod_card(name, **hooks):
    if name not in _kmod_owned:
        if any(_kmod_hook(name, event) is not None for event in {events!r}):
            gaps = _kmod_skipped.setdefault(name, [])
            gaps.extend(key for key in hooks if key not in gaps and _kmod_hook(name, key) is None)
            return
        _kmod_owned.add(name)
    _kmod_register(name, **hooks)
def _kmod_on(hook, *names):
    def register(func):
        for name in names:
            _kmod_card(name, **{{hook: func}})
        return func
    return register
''')
    start = int(ast.get_docstring(tree) is not None)
    while start < len(tree.body) and isinstance(tree.body[start], ast.ImportFrom) and tree.body[start].module == '__future__':
        start += 1
    tree.body[start:start] = helper.body
    payload = ast.unparse(tree) + '\n'
    errors = ai_guard.check_source(payload, path)
    if errors:
        raise ProjectError('\n'.join(errors))
    return payload.encode('utf-8')


def files(ai):
    """要打进 .kmod 的 (zip 内路径, 本地路径或 bytes)"""
    out = []
    if ai['cards_py']:
        out.append(('ai/cards.py', model_bytes(ai['cards_py'])))
    for deck_id, d, pp in ai['decks']:
        out.append((f'ai/decks/{deck_id}/deck.json', json.dumps(d, ensure_ascii=False, indent=1).encode('utf-8')))
        out.append((f'ai/decks/{deck_id}/deck.py', pp))
    return out
