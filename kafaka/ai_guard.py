# 由 tools/vendor_ue.py 从开发树 native/ai_guard.py 同步，勿手改
# mod 里的 AI 代码（deck.py / cards.py）加载前的语法树检查。
# 这不是沙箱：Python 没法真正隔离，这里只挡常见的恶意写法和误用（读写文件、联网、执行任意代码、
# 顺着对象的双下划线属性摸到内部）。第二层是启动器首次启用含代码的 mod 时让玩家确认信任。
#
# 白名单同时就是 ai_api 的公开接口：这里列出的内核成员保证兼容，没列的内部函数随时可能改。
# 改动规则：只增不删；要删或改语义就升 AI_API 版本号，并同步 docs/AI卡组接口调查.md。
import ast
import re

AI_API = 1

# 模块 -> 允许 import / 访问的成员（None 表示标准库模块，除下划线开头的成员外都可用）
ALLOWED = {
    'sim': {'other', 'FRONT_MAX', 'SUPPORT_MAX', 'SC', 'UNKNOWN', 'card_db'},   # card_db 是模块，按 card_db 的规则查
    'sim_rules': {'AIR', 'DRAW_V', 'FRONT_MAX', 'HAND_MAX', 'SUPPORT_MAX', 'UNIT_TYPES', 'UNKNOWN',
                  'hand_room', 'legal', 'destroy', 'damage', 'draw', 'fight', 'retreat', 'place',
                  'add_deck', 'add_hand', 'to_hand', 'gain_slot'},
    'effects': {'card', 'on', 'hook', 'cost', 'is_weather', 'P', 'U', 'gain', 'buff', 'temp_atk', 'temp_op',
                'spawn', 'convert', 'converted', 'suppress', 'research', 'forecast', 'once', 'on_intel',
                'all_units', 'enemy_targets', 'unit_or_hq', 'adjacent_group', 'damage_reduction',
                'rand_damage', 'rand_discard', 'rand_kill', 'refresh_stats'},
    'planner': {'threat', 'hq_value', 'enemy_engine_v'},
    'research_v': {'chain_hold', 'big_hitter', 'torpedo_danger', 'balloon_v', 'imperial_no2_v', 'manhattan_v',
                   'penicillin_v'},
    'card_rules': {'bounce_value', 'deploy_effect_v', 'friendly_reuse_value', 'front_max', 'order_immune'},
    'live_ai': {'attack_targets', 'combat', 'guarded'},
    'cards_britain': {'meteor_value', 'meteor_attack_ok', 'meteor_deploy_ok', 'has_pincer', 'neutral_v'},
    'cards_japan': {'kamikaze_lethal'},
    'card_db': {'get', 'code'},
    'math': None, 'random': None, 'itertools': None, 'functools': None, 'collections': None, 'heapq': None,
}

# 不许出现的名字（内置函数里能执行代码、读写文件、拿到全局表的）
BANNED_NAMES = {'eval', 'exec', 'compile', 'open', '__import__', 'globals', 'locals', 'vars', 'dir',
                'breakpoint', 'input', 'help', 'exit', 'quit', 'memoryview', 'delattr', '__builtins__'}
# 不带下划线、却能摸到全局表或内置函数的属性（生成器/协程的帧、帧和回溯对象、代码对象）
BANNED_ATTRS = {'gi_frame', 'gi_code', 'gi_yieldfrom', 'cr_frame', 'cr_code', 'cr_await', 'ag_frame', 'ag_code',
                'f_globals', 'f_locals', 'f_builtins', 'f_back', 'f_code', 'tb_frame', 'tb_next', 'func_globals',
                'mro'}
# 这几个只许第二个参数写字符串常量（不能拼出双下划线名字）
ATTR_FUNCS = {'getattr', 'hasattr', 'setattr'}


class GuardError(Exception):
    pass


def _fail(node, msg, errs):
    errs.append(f'第 {getattr(node, "lineno", "?")} 行：{msg}')


def check_source(src, filename='<mod>'):
    """检查源码，返回问题列表（空列表 = 通过）"""
    try:
        tree = ast.parse(src, filename)
    except SyntaxError as e:
        return [f'第 {e.lineno} 行：语法错误 {e.msg}']
    errs = []
    alias = {}                     # 本文件里绑定到模块的名字 -> 模块名
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                if a.name not in ALLOWED:
                    _fail(n, f'不能 import {a.name}（可用：{"、".join(sorted(ALLOWED))}）', errs)
                else:
                    alias[a.asname or a.name] = a.name
        elif isinstance(n, ast.ImportFrom):
            if n.level or n.module not in ALLOWED:
                _fail(n, f'不能从 {n.module or "相对路径"} import', errs)
                continue
            allow = ALLOWED[n.module]
            for a in n.names:
                if a.name == '*':
                    _fail(n, f'不能 from {n.module} import *', errs)
                elif a.name.startswith('_') or (allow is not None and a.name not in allow):
                    _fail(n, f'{n.module}.{a.name} 不是公开接口', errs)
                elif a.name in ALLOWED:
                    alias[a.asname or a.name] = a.name        # from sim import card_db：拿到的是白名单里的模块
    # 模块名只能用来取成员（R.hand_room），不能当值传来传去，否则就绕过了成员检查
    module_value_ok = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute):
            if n.attr.startswith('_') or n.attr in BANNED_ATTRS or n.attr.startswith('co_'):
                _fail(n, f'不能访问属性 .{n.attr}', errs)
            if isinstance(n.value, ast.Name) and n.value.id in alias:
                module_value_ok.add(id(n.value))
                allow = ALLOWED[alias[n.value.id]]
                if allow is not None and n.attr not in allow:
                    _fail(n, f'{alias[n.value.id]}.{n.attr} 不是公开接口', errs)
            if n.attr in ('format', 'format_map') and not _safe_format(n):
                _fail(n, 'str.format 只能用在不含 . 和 [ 字段的字符串常量上（改用 f-string）', errs)
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ATTR_FUNCS:
            if len(n.args) < 2 or not isinstance(n.args[1], ast.Constant) or not isinstance(n.args[1].value, str) \
                    or n.args[1].value.startswith('_') or n.args[1].value in BANNED_ATTRS:
                _fail(n, f'{n.func.id} 的属性名必须是不以下划线开头的字符串常量', errs)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and \
                re.search(r'(^|[^A-Za-z0-9])__|__($|[^A-Za-z0-9])', n.value):
            # 挡 '__class__'、'{0.__globals__}'、'_class__' 这类；mod 新卡的卡名（card_event_mc__surge）
            # 里的 __ 两边都是字母数字，放行
            _fail(n, '字符串里不能有双下划线开头或结尾的名字', errs)
    # getattr / hasattr / setattr 只能直接调用：当值传出去（reduce(getattr, …)、f = getattr）就绕过了属性名检查
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and n.id in ATTR_FUNCS and id(n) not in called:
            _fail(n, f'{n.id} 只能直接调用，不能当值使用', errs)
        if isinstance(n, ast.Name):
            if n.id in BANNED_NAMES or (n.id.startswith('__') and n.id != '__name__'):
                _fail(n, f'不能使用 {n.id}', errs)
            elif n.id in alias and id(n) not in module_value_ok and isinstance(n.ctx, ast.Load):
                _fail(n, f'模块 {n.id} 只能用来取成员（{n.id}.xxx），不能当值使用', errs)
            elif n.id in alias and isinstance(n.ctx, ast.Store):
                _fail(n, f'不能给模块名 {n.id} 重新赋值', errs)
        elif isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) and n.name.startswith('__'):
            _fail(n, f'不能定义双下划线名字 {n.name}', errs)
    return errs


def _safe_format(n):
    v = n.value
    if not (isinstance(v, ast.Constant) and isinstance(v.value, str)):
        return False
    import string
    try:
        fields = [f for _t, f, _s, _c in string.Formatter().parse(v.value) if f]
    except ValueError:
        return False
    return all('.' not in f and '[' not in f for f in fields)


def check_file(path):
    with open(path, encoding='utf-8') as f:
        return check_source(f.read(), path)


# ---- deck.json 规范（运行时加载器 deck_mods 和 SDK 的 check 共用，SDK 由 platform/tools/vendor_ue.py 同步本文件）----
FACTIONS = ('Germany', 'Britain', 'Soviet', 'Japan', 'USA')
ALLIES = ('germany', 'britain', 'soviet', 'japan', 'usa', 'france', 'italy', 'poland', 'finland', 'anzac')
LEVELS = ('easy', 'normal', 'veteran', 'elite', 'hell')
DECK_SIZES = (39, 40)     # 官方是 39 张 + 总部；自由组卡下 40 张也能用（内置英德断水就是 40 张）
DECK_ID_RE = r'[a-z][a-z0-9_]{2,40}$'
DECK_KEYS = {'ai_api', 'id', 'title', 'main', 'ally', 'hq', 'cards', 'levels',
             'commander', 'avatar', 'archetype', 'mix_weight', 'emotes'}
# 表情触发点（proxy/emote.py）：开局、低血、打掉总部、清场、打出招牌牌；key_card 是招牌牌卡名；
# armed 是埋了反制时的表情，armed_alts 是它的备选列表
EMOTE_KEYS = ('open', 'low_hp', 'kill_hq', 'wipe', 'key', 'key_card', 'armed', 'armed_alts')


def _check_cards(cards, where, known):
    if not isinstance(cards, dict) or not cards:
        return [f'{where} 必须是「卡名: 张数」表']
    errs = []
    for name, n in cards.items():
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= 4:
            errs.append(f'{where} {name} 张数要在 1～4')
        elif not known(name):
            errs.append(f'缺卡 {name}（没有这张卡，或提供它的 mod 没启用）')
    total = sum(n for n in cards.values() if isinstance(n, int))
    if not errs and total not in DECK_SIZES:
        errs.append(f'{where} 共 {total} 张（不含总部），要 39 张，最多 40 张')
    return errs


def check_deck(d, deck_id, known_card, known_hq):
    """校验 deck.json 的内容，返回问题列表。known_card(卡名) / known_hq(总部卡名) 判断本机有没有这张卡"""
    import re
    if not isinstance(d, dict):
        return ['deck.json 要是一个表']
    errs = [f'不认识的字段 {k}' for k in sorted(set(d) - DECK_KEYS)]
    if not re.match(DECK_ID_RE, deck_id):
        errs.append('卡组名只能用小写字母、数字、下划线，字母开头，3～41 个字符')
    if d.get('ai_api') != AI_API:
        errs.append(f'卡组要求 ai_api = {d.get("ai_api")}，本机 KAFAKA 是 {AI_API}')
    if d.get('id') != deck_id:
        errs.append(f'id（{d.get("id")}）和目录名（{deck_id}）不一致')
    main, ally, hq = d.get('main'), str(d.get('ally') or '').lower(), d.get('hq')
    if main not in FACTIONS:
        errs.append(f'main 要是 {"/".join(FACTIONS)} 之一')
    if ally not in ALLIES or ally == str(main).lower():
        errs.append(f'ally 要是 {"/".join(ALLIES)} 之一，且不能和主国相同')
    if not str(hq).startswith('card_location_') or not known_hq(hq):
        errs.append(f'缺总部卡 {hq}')
    errs += _check_cards(d.get('cards'), 'cards', known_card)
    levels = d.get('levels') or {}
    if not isinstance(levels, dict):
        errs.append('levels 要写成「难度: 卡牌表」')
        levels = {}
    for lv, cards in levels.items():
        if lv not in LEVELS:
            errs.append(f'levels 里的难度 {lv} 不认识（可用 {"/".join(LEVELS)}）')
        else:
            errs += _check_cards(cards, f'levels.{lv}', known_card)
    for k in ('title', 'commander', 'avatar', 'archetype'):
        if d.get(k) is not None and not isinstance(d[k], str):
            errs.append(f'{k} 要写字符串')
    mw = d.get('mix_weight')
    if mw is not None and (isinstance(mw, bool) or not isinstance(mw, (int, float)) or not 0 <= mw <= 10):
        errs.append('mix_weight 要写 0～10 的数')
    em = d.get('emotes')
    if em is not None:
        if not isinstance(em, dict):
            errs.append('emotes 要写成「触发点: 表情名」表')
            em = {}
        for k, v in em.items():
            if k not in EMOTE_KEYS:
                errs.append(f'emotes.{k} 不认识（可用 {"/".join(EMOTE_KEYS)}）')
            elif not (isinstance(v, str) if k != 'armed_alts' else
                      isinstance(v, list) and v and all(isinstance(x, str) for x in v)):
                errs.append(f'emotes.{k} 要写' + ('表情名列表' if k == 'armed_alts' else '字符串'))
    return errs


def verify_api():
    """自检：白名单里的内核成员都还在、都不是模块（内核改名/删函数时这里先报出来）。返回问题列表"""
    import importlib, types
    errs = []
    for mod, names in ALLOWED.items():
        if names is None:
            continue
        try:
            m = importlib.import_module(mod)
        except Exception as e:
            errs.append(f'{mod}: 导入失败 {e!r}')
            continue
        for name in sorted(names):
            if not hasattr(m, name):
                errs.append(f'{mod}.{name}: 不存在')
            elif isinstance(getattr(m, name), types.ModuleType) and name not in ALLOWED:
                errs.append(f'{mod}.{name}: 是模块，不能公开')
    return errs
