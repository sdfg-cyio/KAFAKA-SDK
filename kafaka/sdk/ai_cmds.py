# -*- coding: utf-8 -*-
"""AI 卡组相关的命令（__main__ 分派到这里）。arena 的参数用 键=值 写，顺序随意。

数据来自 platform/data/ai/（维护者用 tools/export_ai_ref.py 从内核导出）和 data/annotations/ai_*.json（说明）。
"""
import ast
import json
import os
import re

from kafaka import basecards, env
from kafaka.sdk.project import ProjectError

LEVELS = ('easy', 'normal', 'veteran', 'elite', 'hell')
DATA = os.path.join(env.PLATFORM, 'data')
REF = os.path.join(DATA, 'ai_ref')
MAX_COPIES = {'Standard': 4, 'Limited': 4, 'Special': 2, 'Elite': 1}
ALLY_MAX = 12          # KARDS 规则：盟国卡最多 12 张
NATIONS = {'germany': 'Germany', 'britain': 'Britain', 'soviet': 'Soviet', 'japan': 'Japan', 'usa': 'USA',
           'france': 'France', 'italy': 'Italy', 'poland': 'Poland', 'finland': 'Finland', 'anzac': 'Anzac'}
# 每个主国一张常用总部（ai-new 的默认值，内置卡组用过）
DEFAULT_HQ = {'Germany': 'card_location_villers_bocage', 'Britain': 'card_location_london',
              'Soviet': 'card_location_moscow', 'Japan': 'card_location_manila', 'USA': 'card_location_washington_waw'}


def _json(*parts):
    p = os.path.join(DATA, *parts)
    if not os.path.isfile(p):
        return {}
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def _ann(kind):
    """data/annotations/ai_<kind>.json：给人看的说明（可能还没写全）"""
    return _json('annotations', f'ai_{kind}.json')


def _opts(args, allowed):
    out, pos = {}, []
    for a in args:
        if '=' in a:
            k, v = a.split('=', 1)
            if k not in allowed:
                raise ProjectError(f'不认识的参数 {k}；可用：{"、".join(allowed)}')
            out[k] = v
        else:
            pos.append(a)
    return out, pos


# ---------- check 的补充：覆盖率和组卡规则（只警告，不拦） ----------
def deck_warnings(d, records, cards_py):
    """返回给作者看的警告行。records：本项目新卡的编译记录"""
    modeled = _json('ai', 'modeled.json')
    own = {r['name']: r for r in records}
    src = open(cards_py, encoding='utf-8').read() if cards_py else ''
    declared = set()
    for node in ast.walk(ast.parse(src.lstrip('\ufeff'))):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in ('card', 'register_missing', 'on'):
                args = node.args[1:] if node.func.id == 'on' else node.args[:1]
                declared.update(_name_expr(arg, {'P': 'card_event_', 'U': 'card_unit_'}) for arg in args)
    pending = []
    main, ally = d['main'], NATIONS.get(d['ally'].lower(), d['ally'])
    out, miss, nation_bad, ally_n, over = [], [], [], 0, []
    tables = [('cards', d['cards'])] + [(f'levels.{lv}', c) for lv, c in (d.get('levels') or {}).items()]
    for where, cards in tables:
        for name, n in cards.items():
            if name in own:
                info = own[name]['data']
                short = own[name]['short']
                if not (name in src or re.search(rf'[\'"]\w*__{re.escape(short)}[\'"]|[\'"]{re.escape(short)}[\'"]', src)):
                    miss.append((name, '本 mod 新卡，ai/cards.py 里没给它写模型'))
            else:
                info = basecards.get(name) or {}
                m = modeled.get(name)
                if m is not None and not m['ok'] and where == 'cards':
                    if name in declared:
                        pending.append(name)
                    else:
                        miss.append((name, m.get('text', '')[:60]))
            fac = info.get('faction')
            if where == 'cards':
                if fac == ally:
                    ally_n += n
                elif fac not in (main, 'Neutral', None):
                    nation_bad.append(f'{name}（{fac}）')
            cap = MAX_COPIES.get(info.get('rarity'), 4)
            if n > cap:
                over.append(f'{where}.{name} {n} 张（{info.get("rarity")} 最多 {cap}）')
    if pending:
        out.append(f'快照缺失、模组已声明模型 {len(pending)} 种，请用目标内核复验注册和效果：' + '、'.join(pending))
    if miss:
        out.append(f'SDK 静态检查未确认模型 {len(miss)} 种，请先核对目标内核，避免重复注册。见 docs/ai/A07：')
        out += [f'     {n}：{t}' for n, t in miss]
    if nation_bad:
        out.append('不是主国、盟国或中立的牌（游戏规则不允许，KAFAKA 照样能用）：' + '、'.join(nation_bad))
    if ally_n > ALLY_MAX:
        out.append(f'盟国卡 {ally_n} 张，超过 {ALLY_MAX} 张（游戏规则不允许，KAFAKA 照样能用）')
    if over:
        out.append('超过稀有度张数上限（游戏规则不允许，KAFAKA 照样能用）：' + '；'.join(over))
    return out


# ---------- arena ----------
def _models(options):
    if options.get('models', 'off') not in ('off', 'experiment'):
        raise ProjectError('models=off|experiment')
    return options.get('models') == 'experiment'


def cmd_arena(args):
    from kafaka.sdk import arena
    o, pos = _opts(args, ('deck', 'opp', 'games', 'step', 'level', 'opp_level', 'workers', 'seed', 'mode', 'trace', 'out', 'models'))
    if len(pos) != 1:
        raise ProjectError('用法：arena <项目目录> [deck=卡组名] [opp=对手1,对手2|all] [games=每个对手局数] '
                           '[step=每步秒数] [level=难度] [opp_level=对手难度] [workers=进程数] [seed=种子]')
    try:
        games = int(o.get('games', 4))
        step = float(o.get('step', 0.2))
        workers = int(o['workers']) if 'workers' in o else None
        seed = int(o.get('seed', 7000))
    except ValueError:
        raise ProjectError('games、workers、seed 要写整数，step 要写数字')
    if games < 1 or games % 2:
        raise ProjectError('games 要写正的偶数（同一洗牌先后手各打一次）')
    for k in ('level', 'opp_level'):
        if o.get(k, 'normal') not in LEVELS:
            raise ProjectError(f'{k} 要是 {"/".join(LEVELS)} 之一')
    opp = o.get('opp', 'all')
    opps = None if opp == 'all' else [x for x in opp.split(',') if x]
    if o.get('trace', 'off') != 'off' and not o.get('out'):
        raise ProjectError('记录轨迹需要 out=报告.json')
    if not opps and opp != 'all' or opps and len(set(opps)) != len(opps):
        raise ProjectError('对手不能为空或重复')
    res = arena.run(pos[0], o.get('deck'), opps, games, step, o.get('level', 'normal'), workers, seed,
                    o.get('opp_level', 'normal'), mode=o.get('mode', 'classic'), trace=o.get('trace', 'off'), models=_models(o))
    _save(res, o.get('out'))
    if res.get('fatal'):
        raise ProjectError(res['fatal'])
    print(arena.report(res, games, step))
    if any(game.get('error') or game.get('n_errors') for game in res['games']):
        raise ProjectError('存在开局或规划异常，请检查报告')


def _save(result, path):
    if not path:
        return
    from pathlib import Path
    target = Path(path)
    if target.suffix.lower() != '.json':
        raise ProjectError('报告文件须使用 .json 后缀')
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding='utf8')
    except OSError as exc:
        raise ProjectError(str(exc)) from exc


def _read(path):
    try:
        with open(path, encoding='utf-8-sig') as stream:
            result = json.load(stream)
        if not isinstance(result, dict):
            raise ProjectError('JSON 顶层应为对象')
        return result
    except (OSError, ValueError) as exc:
        raise ProjectError(str(exc)) from exc


def cmd_scenario(args):
    from . import arena
    options, paths = _opts(args, ('deck', 'mode', 'step', 'seed', 'out', 'models'))
    if len(paths) != 2:
        raise ProjectError('scenario 项目 局面.json [deck=…] [mode=…] [out=…]')
    try:
        step = float(options.get('step', 0.2))
        seed = int(options.get('seed', 7000))
    except ValueError:
        raise ProjectError('step 要填秒数，seed 要填整数')
    result = arena.run(paths[0], options.get('deck'), scenario=_read(paths[1]), trace='full',
                       mode=options.get('mode', 'classic'), step_s=step, seed=seed, models=_models(options))
    _save(result, options.get('out'))
    if result.get('fatal'):
        raise ProjectError(result['fatal'])
    case = result['scenario']
    print('首步：', case['action'], '路径：', case['routes'])
    if not case['passed']:
        raise ProjectError(f'首步不符合预期：{case["expected"]}')


def _report(path):
    result = _read(path)
    if not result.get('games') or not result.get('settings'):
        raise ProjectError(result.get('fatal') or '需要 arena 输出的 JSON 对战报告')
    return result


def cmd_analyze(args):
    from . import arena
    if len(args) != 1:
        raise ProjectError('analyze 报告.json')
    result = _report(args[0])
    settings = result['settings']
    print(arena.report(result, settings['games'], settings['step_s']))
    print('败局编号：', [index for index, game in enumerate(result['games'], 1) if game.get('result') == 'loss'])


def cmd_replay(args):
    options, paths = _opts(args, ('game', 'turn'))
    if len(paths) != 1 or any(not value.isdecimal() for value in options.values()):
        raise ProjectError('replay 报告.json [game=1] [turn=半回合编号]')
    result = _read(paths[0])
    games = [result['scenario']] if 'scenario' in result else result.get('games', [])
    index = int(options.get('game', 1)) - 1
    if not 0 <= index < len(games) or not games[index].get('trace'):
        raise ProjectError('找不到该局轨迹；用 trace=steps 或 full 重新运行')
    rows = [row for row in games[index]['trace'] if 'turn' not in options or row['turn'] == int(options['turn'])]
    if not rows:
        raise ProjectError('找不到该半回合')
    for row in rows:
        print(row['turn'], row['side'], row['via'], row['ms'], 'ms', row['action'], row['scores'], row['reason'] or '')
        if 'turn' in options:
            print(json.dumps(row['state'], ensure_ascii=False))
            if 'classic_one_step' in row:
                print('经典单步估值：', row['classic_one_step'][:5])


def cmd_compare(args):
    if len(args) != 2:
        raise ProjectError('compare 基准.json 新版.json')
    old, new = map(_report, args)
    if any(old['settings'][key] != new['settings'][key] for key in ('mode', 'step_s', 'level', 'opp_level')):
        raise ProjectError('模式、预算或难度不同，不能配对')
    def scores(report):
        values = {}
        for game in report['games']:
            if game.get('error') or game.get('n_errors'):
                raise ProjectError('存在异常局，先解决错误再比较')
            key = game['opp'], game['seed'], game['first']
            if key in values:
                raise ProjectError('重复的对局键')
            values[key] = {'win': 1, 'draw': 0.5, 'loss': 0}[game['result']]
        return values
    before, after = scores(old), scores(new)
    if before.keys() != after.keys():
        raise ProjectError('请使用相同对手、种子和先后手')
    changes = [after[key] - value for key, value in before.items()]
    print(f'配对 {len(changes)} 局，平局半分，得分率变化 {sum(changes)/len(changes):+.2%}；'
          f'改善 {sum(value > 0 for value in changes)}，持平 {changes.count(0)}，退步 {sum(value < 0 for value in changes)}')


# ---------- ai-new ----------
DECK_TOML = '''ai_api = 1
title = "{title}"
main = "{main}"
ally = "{ally}"
hq = "{hq}"
# commander = ""           # AI 玩家名
# avatar = ""              # 头像物品名（只能用游戏已有的）
archetype = "midrange"     # rush 快攻 / midrange 中速 / control 控制
# mix_weight = 1.0

# 卡表：内部卡名 = 张数，共 39 张（不含总部），最多 40。用 find 查卡名；本 mod 的新卡可写短名
[cards]

# [emotes]
# open = "emote_hello_stranger"
'''

DECK_PY = '''# 打法：{title}（{main} + {ally}）
# 思路：（写这套卡组想怎么赢：靠什么打脸、怎么守、关键牌是哪几张、什么时候打出）
#
# NAME TITLE MAIN ALLY HQ DECK_CODE DECK_LIST MOD 由 deck.toml 注入，不要自己写。
# 钩子和内核接口见 docs/ai/A05、A06；看内置卡组怎么写：ai-show <内置卡组名> [函数名]

# 局面评分权重：我方总部血、敌方总部血、敌方下回合威胁、前线控制、场面。
# 快攻把 en_hq 调高、my_hq 调低；控制反过来，front 也调高
W = {{'my_hq': 1.0, 'en_hq': 1.0, 'threat': 1.0, 'front': 1.5, 'board': 1.0}}

OPENING = []       # 老兵及以上难度的起手候选池（卡名）
CORE = []          # 核心牌（地狱难度印牌、表情的招牌牌从这里取）


def hold(sim, c, ctx):
    """手牌 c 留在手里值多少分。太高 AI 攥着不出，太低会乱打。不认识的牌按费用给一点"""
    return 0.25 * (c.cost or 0)


def persist(sim, u, ctx):
    """我方场上单位 u 除攻防之外的持续价值（光环、每回合效果等）"""
    return 0.0


def keep(name, cost):
    """开局调度：留不留这张。不留的换牌库随机一张"""
    return (cost or 0) <= 3
'''


META_LINE = re.compile(r'^(NAME|TITLE|COMMANDER|AVATAR|HQ|DECK_CODE|ARCHETYPE|MAIN, ALLY|MIX_WEIGHT) = ')
RV_DEF = re.compile(r'^def _rv\(\):\r?\n    import research_v\r?\n    return research_v\r?\n(\r?\n)*', re.M)


def _tv(v):
    if isinstance(v, (list, tuple)):
        return '[' + ', '.join(json.dumps(x, ensure_ascii=False) for x in v) + ']'
    return json.dumps(v, ensure_ascii=False)


def _from_builtin(key, deck_id, o):
    """内置卡组 -> (deck.toml 文本, deck.py 文本, 代码检查问题)"""
    bd = _json('ai', 'builtin_decks.json')
    if key not in bd:
        raise ProjectError(f'没有内置卡组 {key}；有：{"、".join(sorted(bd))}')
    d = dict(bd[key])
    if o.get('title'):
        d['title'] = o['title']
    lines = [f'# 从内置卡组 {key} 复制（卡表和打法），改成你自己的', 'ai_api = 1']
    for k in ('title', 'main', 'ally', 'hq', 'commander', 'avatar', 'archetype', 'mix_weight'):
        if k in d:
            lines.append(f'{k} = {_tv(d[k])}')
    lines += ['', '[cards]'] + [f'{n} = {c}' for n, c in sorted(d['cards'].items())]
    if d.get('emotes'):
        lines += ['', '[emotes]'] + [f'{k} = {_tv(v)}' for k, v in d['emotes'].items()]
    src = open(os.path.join(REF, f'deck_{key}.py'), encoding='utf-8').read()
    body = '\n'.join(x for x in src.split('\n') if not META_LINE.match(x))
    # 内置卡组的 _rv()（函数里 import 再返回模块）mod 里不允许：换成文件开头 import research_v
    if RV_DEF.search(body):
        body = RV_DEF.sub('', body).replace('_rv().', 'research_v.')
        if not re.search(r'^import research_v\b', body, re.M):
            body = 'import research_v\n' + body
    # 内置卡组解析自己的卡组码要 import ai_decks（mod 不允许）：mod 里直接数注入的 DECK_LIST
    body = body.replace('        import ai_decks\n        cards, _ = ai_decks.parse_deck_code(DECK_CODE)\n',
                        '        cards = DECK_LIST\n')
    head = (f'# 从内置卡组 {key} 复制。NAME TITLE MAIN ALLY HQ DECK_CODE DECK_LIST MOD 由 deck.toml 注入，\n'
            f'# 原文件里这几行已删掉；别的常量和函数照抄，按你的卡表改。\n')
    text = head + body
    from kafaka import ai_guard
    return '\n'.join(lines) + '\n', text, ai_guard.check_source(text, 'deck.py')


def cmd_ai_new(args):
    o, pos = _opts(args, ('main', 'ally', 'hq', 'title', 'from'))
    if len(pos) != 2:
        raise ProjectError('用法：ai-new <项目目录> <卡组名> main=主国 ally=盟国 [hq=总部卡名] [title=显示名]\n'
                           '      ai-new <项目目录> <卡组名> from=<内置卡组名> [title=显示名]   从内置卡组复制')
    proj, deck_id = pos
    from kafaka import ai_guard
    if not re.match(ai_guard.DECK_ID_RE, deck_id):
        raise ProjectError('卡组名只能用小写字母、数字、下划线，字母开头，3～41 个字符')
    if deck_id in _json('ai', 'builtin_decks.json'):
        raise ProjectError(f'{deck_id} 和内置卡组重名，换个名字（建议带作者或 mod 前缀）')
    ddir = os.path.join(proj, 'ai', 'decks', deck_id)
    if os.path.exists(ddir):
        raise ProjectError(f'{ddir} 已经存在')
    guard_errs = []
    if o.get('from'):
        toml_text, py_text, guard_errs = _from_builtin(o['from'], deck_id, o)
        title = o.get('title') or deck_id
    else:
        main = NATIONS.get(o.get('main', '').lower())
        if main not in ai_guard.FACTIONS:
            raise ProjectError(f'main 要是 {"/".join(ai_guard.FACTIONS)} 之一（或用 from=内置卡组 复制一套）')
        ally = o.get('ally', '').lower()
        if ally not in ai_guard.ALLIES or ally == main.lower():
            raise ProjectError(f'ally 要是 {"/".join(ai_guard.ALLIES)} 之一，且不能和主国相同')
        title = o.get('title', deck_id)
        fmt = dict(title=title, main=main, ally=ally, hq=o.get('hq') or DEFAULT_HQ[main])
        toml_text, py_text = DECK_TOML.format(**fmt), DECK_PY.format(**fmt)
    new_proj = not os.path.isfile(os.path.join(proj, 'mod.toml'))
    if new_proj:
        mod_id = re.sub(r'[^a-z0-9]', '', deck_id)[:8] or 'aideck'
        os.makedirs(proj, exist_ok=True)
        with open(os.path.join(proj, 'mod.toml'), 'w', encoding='utf-8') as f:
            f.write(f'id = "{mod_id}"\nname = "{title}"\nversion = "0.1.0"\nauthor = ""\n'
                    f'kafaka = "2.6"\ndescription = ""\n')
    os.makedirs(ddir)
    with open(os.path.join(ddir, 'deck.toml'), 'w', encoding='utf-8') as f:
        f.write(toml_text)
    with open(os.path.join(ddir, 'deck.py'), 'w', encoding='utf-8') as f:
        f.write(py_text)
    print(('已新建项目 ' + os.path.abspath(proj) + '，' if new_proj else '') + f'已新建卡组 {os.path.abspath(ddir)}')
    if guard_errs:
        print('这套内置卡组的代码有几处 mod 不允许的写法，check 会报，按 docs/ai/A09 常见问题改：')
        print('\n'.join('   ' + e for e in guard_errs))
    if o.get('from'):
        print('下一步：改 deck.toml 的卡表和 deck.py 的打法，check，再 arena 和原版对比')
    else:
        print('下一步：在 deck.toml 的 [cards] 填 39 张卡（find 查卡名），check；打法写在 deck.py，arena 测')


# ---------- 查询 ----------
def _wrap(s, ind='     '):
    return '\n'.join(ind + x for x in s.splitlines() if x.strip())


def cmd_ai_hooks(args):
    """卡组打法的钩子和常量"""
    hooks, ann = _json('ai', 'deck_hooks.json'), _ann('deck_hooks')
    kinds = {'required': '必须有', 'hook': '可选钩子', 'const': '可选常量'}
    if not args:
        for kind, label in kinds.items():
            print(f'{label}：')
            for k, v in hooks.items():
                if v['kind'] == kind:
                    a = ann.get(k, {})
                    head = k if kind == 'const' else ('W = ' + v['sig'] if k == 'W' else v['sig'])
                    print(f'  {head}  （{len(v["decks"])} 套内置卡组写了）' +
                          (f'\n      {a["summary"]}' if a.get('summary') else ''))
        print('\n看一个的详情：ai-hooks <名字>；看内置卡组怎么写：ai-show <内置卡组名> <名字>')
        return
    k = args[0]
    v = hooks.get(k)
    if v is None:
        raise ProjectError(f'没有 {k}；有：{"、".join(hooks)}')
    a = ann.get(k, {})
    print(f'{k}（{kinds[v["kind"]]}）  {v["sig"]}')
    for key, label in (('summary', ''), ('when', '何时用到'), ('path', '生效的路'), ('default', '不写时'),
                       ('returns', '返回')):
        if a.get(key):
            print(f'{label + "：" if label else ""}{a[key]}')
    for key, label in (('notes', '注意'), ('tips', '怎么写')):
        for x in a.get(key, []):
            print(f'{label}：{x}')
    print('内置卡组写了它的：' + ('、'.join(v['decks']) or '（没有）'))
    if v['decks']:
        print(f'例：ai-show {v["decks"][0]} {k}')


def cmd_ai_cardhooks(args):
    """卡牌 AI 模型（ai/cards.py）的钩子"""
    hooks, ann = _json('ai', 'card_hooks.json'), _ann('card_hooks')
    if not args:
        for k, v in sorted(hooks.items(), key=lambda x: -len(x[1]['cards'])):
            a = ann.get(k, {})
            print(f'  {v["sig"]:<52} {v["label"] or a.get("label", "")}（{len(v["cards"])} 张卡用）')
        print('\n看一个的详情：ai-cardhooks <钩子>；看一张卡的模型：ai-show <卡名>')
        return
    k = args[0]
    v = hooks.get(k)
    if v is None:
        raise ProjectError(f'没有钩子 {k}；有：{"、".join(sorted(hooks))}')
    a = ann.get(k, {})
    print(f'{k}  {v["sig"]}  {v["label"]}')
    if v['note']:
        print(v['note'])
    for key, label in (('summary', ''), ('params', '参数'), ('returns', '返回')):
        x = a.get(key)
        if isinstance(x, dict):
            for pk, pv in x.items():
                print(f'{label}：{pk} = {pv}')
        elif x:
            print(f'{label + "：" if label else ""}{x}')
    for x in a.get('notes', []):
        print(f'注意：{x}')
    print(f'用到它的卡 {len(v["cards"])} 张：' + '、'.join(v['cards'][:12]) + ('……' if len(v['cards']) > 12 else ''))
    if v['cards']:
        print(f'例：ai-show {v["cards"][0]}')


def cmd_ai_api(args):
    """ai_api 白名单：deck.py / cards.py 能 import 的内核成员"""
    api, ann = _json('ai', 'api.json'), _ann('api')
    want = args[0] if args else ''
    mod, _, mem = want.partition('.')
    if mod and mod not in api:
        raise ProjectError(f'没有模块 {mod}；能用的：{"、".join(api)}')
    for m, v in api.items():
        if mod and m != mod:
            continue
        if v.get('stdlib'):
            if not mod:
                print(f'{m}（标准库，除下划线开头的都能用）')
            continue
        print(f'{m}：')
        for k, e in v['members'].items():
            if mem and k != mem:
                continue
            a = ann.get(f'{m}.{k}', {})
            head = e.get('sig') or (f'{k} = {e["value"]}' if e['kind'] == 'const' else f'{k}（{e["kind"]}）')
            print(f'  {head}')
            text = a.get('summary') or ('' if mem else (e.get('doc') or '').split('\n')[0])
            if text:
                print(f'      {text}')
            if mem:
                if e.get('doc'):
                    print(_wrap(e['doc'], '      '))
                for x in a.get('notes', []):
                    print(f'      注意：{x}')
                if e.get('src_file'):
                    print(f'      源码：{e["src_file"]}:{e["src_line"]}（v2.6 起随 KAFAKA 开源）')
    if not want:
        print('\n看一个的详情：ai-api 模块.成员（如 ai-api research_v.chain_hold）')


# ---------- ai-show ----------
def _ref_files():
    return sorted(f for f in os.listdir(REF) if f.endswith('.py')) if os.path.isdir(REF) else []


def _src(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def _node_text(src, node):
    lines = src.splitlines()
    start = min([node.lineno] + [d.lineno for d in getattr(node, 'decorator_list', [])])
    return '\n'.join(lines[start - 1:node.end_lineno])


def _name_expr(node, consts):
    """card(P + 'xxx') / 'card_unit_xxx' / U + 'xxx' -> 卡名"""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        a, b = _name_expr(node.left, consts), _name_expr(node.right, consts)
        return a + b if a is not None and b is not None else None
    if isinstance(node, ast.Name) and node.id in consts:
        return consts[node.id]
    return None


def _card_model(name):
    """在 cards_*.py 里找注册了这张卡的代码：card(...) 调用、@on(...) 装饰的函数、以及被引用的函数"""
    out = []
    short = name.split('_', 2)[-1]
    for f in _ref_files():
        if not f.startswith('cards_'):
            continue
        src = _src(os.path.join(REF, f))
        if short not in src:
            continue
        tree = ast.parse(src)
        consts = {'P': 'card_event_', 'U': 'card_unit_'}
        for n in tree.body:
            if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
                consts.update({t.id: n.value.value for t in n.targets if isinstance(t, ast.Name)})
        funcs = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        hits = []
        for n in tree.body:
            if isinstance(n, ast.FunctionDef):
                for d in n.decorator_list:
                    if isinstance(d, ast.Call) and any(_name_expr(a, consts) == name for a in d.args[1:]):
                        hits.append(_node_text(src, n))
            for c in ast.walk(n) if not isinstance(n, ast.FunctionDef) else ():
                if isinstance(c, ast.Call) and getattr(c.func, 'id', None) == 'card' and c.args \
                        and _name_expr(c.args[0], consts) == name:
                    hits.append(ast.get_source_segment(src, n) or '')
                    for kw in c.keywords:
                        if isinstance(kw.value, ast.Name) and kw.value.id in funcs:
                            hits.append(_node_text(src, funcs[kw.value.id]))
        if not hits and re.search(rf'[\'"]{re.escape(short)}[\'"]|{re.escape(name)}', src):
            lines = src.splitlines()
            for i, l in enumerate(lines):
                if short in l:
                    hits.append('\n'.join(lines[max(0, i - 2):i + 8]))
                    break
        for h in dict.fromkeys(hits):
            out.append(f'# {f}\n{h}')
    return out


def cmd_ai_show(args):
    if not args or len(args) > 2:
        raise ProjectError('用法：ai-show <内置卡组名> [函数或常量名] | ai-show <卡名>')
    key = args[0]
    path = os.path.join(REF, f'deck_{key}.py')
    if os.path.isfile(path):
        src = _src(path)
        if len(args) == 1:
            print(src)
            return
        tree = ast.parse(src)
        for n in tree.body:
            names = [n.name] if isinstance(n, ast.FunctionDef) else \
                [t.id for t in getattr(n, 'targets', []) if isinstance(t, ast.Name)]
            if args[1] in names:
                print(_node_text(src, n) if isinstance(n, ast.FunctionDef) else ast.get_source_segment(src, n))
                return
        raise ProjectError(f'deck_{key}.py 里没有 {args[1]}')
    if key.startswith('card_'):
        hits = _card_model(key)
        if not hits:
            m = _json('ai', 'modeled.json').get(key)
            if m is None:
                raise ProjectError(f'卡牌数据里没有 {key}（用 find 查卡名）')
            print(f'{key} 没有专门的模型。' + ('卡面没有特殊效果或由通用规则处理，AI 认识它。' if m['ok']
                                             else f'AI 不认识它的效果：{m.get("text", "")}'))
            return
        print('\n\n'.join(hits))
        return
    decks = [f[5:-3] for f in _ref_files() if f.startswith('deck_')]
    raise ProjectError(f'没有内置卡组 {key}，卡名要以 card_ 开头。内置卡组：{"、".join(decks)}')
