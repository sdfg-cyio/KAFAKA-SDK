# -*- coding: utf-8 -*-
"""生成 docs/ai/A05-打法钩子.md、A06-内核接口.md、A07-卡牌模型.md。

数据：data/ai/*.json（tools/export_ai_ref.py 从内核导出）+ data/annotations/ai_*.json（说明）。
    python -X utf8 tools/gen_ai_docs.py
"""
import json
import os

PLAT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
DATA = os.path.join(PLAT, 'data')
OUT = os.path.join(PLAT, 'docs', 'ai')
HEAD = '<!-- 由 tools/gen_ai_docs.py 生成，改说明请改 data/annotations/ai_*.json -->'
CONF = {'high': '高', 'medium': '中', 'low': '低'}


def load(*p):
    path = os.path.join(DATA, *p)
    if not os.path.isfile(path):
        return {}
    with open(path, encoding='utf-8') as f:
        return json.load(f)


def md(s):
    return str(s).replace('|', '\\|').replace('\n', ' ')


def bullets(label, xs):
    return [f'**{label}**：', ''] + [f'- {x}' for x in xs] + [''] if xs else []


def write(name, lines):
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name), 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines).rstrip() + '\n')


def deck_hooks():
    hooks, ann = load('ai', 'deck_hooks.json'), load('annotations', 'ai_deck_hooks.json')
    kinds = [('required', '必须有'), ('hook', '可选钩子'), ('const', '可选常量')]
    lines = [HEAD, '# A05 打法钩子参考', '',
             'deck.py 里内核会读的名字。函数的参数：`sim` 是模拟器里的局面（字段见 A06），`c` 是手牌，`u` 是场上单位，'
             '`ctx` 是这次搜索的上下文（`H` 我方总部血、`E` 敌方总部血、`T` 敌方下回合威胁、`R` 估计还剩几回合）。'
             '评分怎么用到它们见 A03。', '',
             '命令行查：`ai-hooks <名字>`；看内置卡组怎么写：`ai-show <内置卡组> <名字>`。', '']
    for kind, label in kinds:
        lines += [f'## {label}', '', '| 名字 | 签名 / 类型 | 作用 | 内置卡组写了 |', '|---|---|---|---|']
        for k, v in hooks.items():
            if v['kind'] == kind:
                lines.append(f'| [{k}](#{k.lower()}) | `{md(v["sig"])}` | {md(ann.get(k, {}).get("summary", ""))} | {len(v["decks"])} |')
        lines.append('')
    lines += ['## 详细', '']
    for k, v in hooks.items():
        a = ann.get(k, {})
        lines += [f'### {k}', '', f'`{v["sig"]}`' + (f'（说明可信度：{CONF.get(a.get("confidence"), "")}）' if a.get('confidence') else ''), '']
        if a.get('summary'):
            lines += [a['summary'], '']
        for key, label in (('when', '何时用到'), ('path', '生效的路'), ('default', '不写时'), ('returns', '返回')):
            if a.get(key):
                lines += [f'**{label}**：{a[key]}', '']
        lines += bullets('注意', a.get('notes')) + bullets('怎么写', a.get('tips')) + bullets('内置卡组的写法', a.get('examples'))
        if v['decks']:
            lines += [f'写了它的内置卡组：{"、".join(v["decks"])}。例：`ai-show {v["decks"][0]} {k}`', '']
    write('A05-打法钩子.md', lines)


def api():
    api, ann, fields = load('ai', 'api.json'), load('annotations', 'ai_api.json'), load('annotations', 'ai_fields.json')
    lines = [HEAD, '# A06 内核接口参考', '',
             'deck.py 和 cards.py 只能 import 下面这些模块，每个模块只能用列出的成员（这就是 `ai_api = 1` 的公开接口，'
             'KAFAKA 升级保证它们不变；没列的内部函数随时可能改，所以不让用）。代码规则：', '',
             '- 只能 `import 模块` / `from 模块 import 成员`；不能 `import *`、不能相对导入。',
             '- 模块只能写成 `模块.成员`，不能当值传来传去（不能 `return research_v`）。',
             '- 不能用 `eval exec compile open __import__ globals locals vars dir input` 等内置函数；'
             '不能访问下划线开头的属性；`getattr`/`hasattr`/`setattr` 的属性名只能写不以下划线开头的字符串常量，且只能直接调用。',
             '- 字符串里不能有双下划线开头或结尾的名字（mod 新卡的全名 `card_event_mc__surge` 可以）。', '',
             '这些检查挡得住常见的危险写法，但不是沙箱；玩家第一次启用带代码的 mod 时，启动器会提示风险、要玩家确认。', '',
             '**会改局面的函数**（`sim_rules.damage`、`destroy`、`draw`、`effects.buff`、`spawn` 等）只该在卡牌模型的钩子里调用；'
             '在 `hold`、`persist` 这类估值函数里调用会把搜索中的局面改乱。', '',
             '命令行查：`ai-api 模块.成员`。', '']
    lines += ['## 一览', '', '| 模块 | 成员 |', '|---|---|']
    for m, v in api.items():
        lines.append(f'| `{m}` | ' + ('标准库，除下划线开头的都能用' if v.get('stdlib') else
                                     ' '.join(f'`{k}`' for k in v['members'])) + ' |')
    lines.append('')
    for m, v in api.items():
        if v.get('stdlib'):
            continue
        lines += [f'## {m}', '']
        for k, e in v['members'].items():
            a = ann.get(f'{m}.{k}', {})
            head = e.get('sig') or (f'{k} = {e["value"]}' if e['kind'] == 'const' else f'{k}（{e["kind"]}）')
            lines += [f'### {m}.{k}', '', f'`{head}`', '']
            summary = a.get('summary') or (e.get('doc') or '').split('\n')[0]
            if summary:
                lines += [summary, '']
            if a.get('params'):
                lines += ['| 参数 | 含义 |', '|---|---|'] + [f'| {pk} | {md(pv)} |' for pk, pv in a['params'].items()] + ['']
            if a.get('returns'):
                lines += [f'**返回**：{a["returns"]}', '']
            lines += bullets('注意', a.get('notes')) + bullets('用来', a.get('use_for')) + bullets('例子', a.get('examples'))
    if fields:
        titles = {'sim': '局面 sim', 'card': '卡 / 单位（c、u）', 'ctx': '搜索上下文 ctx', 'card_db': 'card_db.get(卡名) 的字段'}
        lines += ['## 常用字段', '']
        for key, title in titles.items():
            if fields.get(key):
                lines += [f'### {title}', '', '| 字段 | 含义 |', '|---|---|']
                lines += [f'| `{md(fk)}` | {md(fv)} |' for fk, fv in fields[key].items()] + ['']
    write('A06-内核接口.md', lines)


A07_INTRO = '''# A07 卡牌模型（ai/cards.py）

AI 在模拟器里试打一张牌时，效果来自这张牌的**模型**：一组按时机注册的 Python 函数。mod 的新卡没有模型时，AI 把它当白板单位，指令卡根本不会打（A04）。`ai/cards.py` 就是给新卡写模型的地方。

```python
# ai/cards.py
import sim_rules as R
from effects import card, P


def _supply_surge(sim, c, t, k):
    """将 1 张生产和 1 张计划加入手牌，抽 1 张牌"""
    R.add_hand(sim, c.side, P + 'production')
    R.add_hand(sim, c.side, P + 'plan')
    R.draw(sim, c.side, 1)


card(P + 'mc__supply_surge', play=_supply_surge)
```

- 卡名写全名（`check` 的输出里有）；`P = 'card_event_'`、`U = 'card_unit_'`。
- 钩子函数在模拟里执行：要真的改 `sim`（加伤害、加手牌、加攻防），评分才会看到效果。
- 模拟不了的跨回合收益（「下回合多抽 1 张」）用 `effects.gain(sim, c.side, 分数)` 直接记分。
- **只能给没有模型的牌注册**。改到已有模型的官卡，整份 cards.py 作废，用到它的卡组也灰掉。
- 写完 `arena` 看这张牌有没有被打出、打出后对局有没有变好；`ai-show <官卡名>` 看做类似事的官卡怎么写。
'''


def card_hooks():
    hooks, ann = load('ai', 'card_hooks.json'), load('annotations', 'ai_card_hooks.json')
    lines = [HEAD, A07_INTRO]
    if ann.get('_guide'):
        lines += ['## 要点', ''] + [f'- {x}' for x in ann['_guide']] + ['']
    order = sorted(hooks, key=lambda k: -len(hooks[k]['cards']))
    lines += ['## 钩子一览', '', '| 钩子 | 签名 | 做什么 | 用到的官卡 |', '|---|---|---|---|']
    for k in order:
        v, a = hooks[k], ann.get(k, {})
        sig = a.get('sig') or v['sig']
        lines.append(f'| [{k}](#{k.lower()}) | `{md(sig)}` | {md(a.get("summary") or v["note"])} | {len(v["cards"])} |')
    lines += ['', '## 详细', '']
    for k in order:
        v, a = hooks[k], ann.get(k, {})
        label = a.get('label') or v['label']
        lines += [f'### {k}', '', f'`{a.get("sig") or v["sig"]}`' + (f'　{label}' if label else '') +
                  (f'（说明可信度：{CONF.get(a.get("confidence"), "")}）' if a.get('confidence') else ''), '']
        if a.get('summary') or v['note']:
            lines += [a.get('summary') or v['note'], '']
        if a.get('params'):
            lines += ['| 参数 | 含义 |', '|---|---|'] + [f'| {pk} | {md(pv)} |' for pk, pv in a['params'].items()] + ['']
        if a.get('returns'):
            lines += [f'**返回**：{a["returns"]}', '']
        lines += bullets('注意', a.get('notes')) + bullets('官卡例子', a.get('examples'))
        if v['cards']:
            lines += [f'用到它的官卡（{len(v["cards"])} 张）：' + '、'.join(f'`{n}`' for n in v['cards'][:10]) +
                      ('……' if len(v['cards']) > 10 else '') + f'。看实现：`ai-show {v["cards"][0]}`', '']
    write('A07-卡牌模型.md', lines)


def main():
    deck_hooks()
    api()
    card_hooks()
    print('已生成 A05、A06、A07')


if __name__ == '__main__':
    main()
