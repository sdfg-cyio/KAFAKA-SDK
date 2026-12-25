# -*- coding: utf-8 -*-
"""生成 docs/07-事件钩子.md 和 docs/08-原语参考/*.md。
输入：kafaka/ue/cardfn_sigs.json、kafaka/ue/bco_sigs.json（签名）、data/annotations/*.json（语义标注）、
     data/底板事件.json（每个事件有多少张能改写的底板）。
标注改了、签名表重建了，都重跑一次（platform 目录）：python -X utf8 tools/gen_docs.py
"""
import glob
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PLAT = os.path.abspath(os.path.join(HERE, '..'))
UE = os.path.join(PLAT, 'kafaka', 'ue')
DOCS = os.path.join(PLAT, 'docs')
REF = os.path.join(DOCS, '08-原语参考')

# 积木字典的类别 -> 文件名
CAT_FILE = {'抽牌与牌库': '抽牌与牌库', '手牌': '手牌', '指挥点': '指挥点', '攻防数值': '攻防数值',
            '伤害与消灭': '伤害与消灭', '生成与转化': '生成与转化', '位置与控制': '位置与控制',
            '关键词与状态': '关键词与状态', '自定义能力与规则': '自定义能力与规则', '查询卡牌': '查询卡牌',
            '查询战局': '查询战局', '持久状态(JSON)': '持久状态', '倒计时与计数': '倒计时与计数',
            '提示与文本': '提示与文本', '战局控制': '战局控制'}
CONF = {'high': '高', 'medium': '中', 'low': '低'}
HEAD = '<!-- 本文件由 tools/gen_docs.py 生成，不要手改；改标注 data/annotations/ 或签名表后重跑 -->\n'


def load(p):
    return json.load(open(p, encoding='utf-8'))


def annotations():
    ann = {}
    for f in glob.glob(os.path.join(PLAT, 'data', 'annotations', '*.json')):
        if os.path.basename(f) == 'hooks.json':
            continue
        try:
            ann.update(load(f))
        except json.JSONDecodeError as e:
            print('标注文件解析失败，跳过：', f, e)
    return ann


def md(s):
    return str(s).replace('|', '\\|').replace('\n', ' ')


def sig_line(name, params, recv=''):
    ps = []
    for p in params:
        s = ('▶' if p['dir'] == 'out' else '') + p['name']
        if p.get('default') is not None:
            s += '=' + p['default']
        ps.append(s)
    return f'`{recv}{name}({", ".join(ps)})`'


def usage(name, params, recv=''):
    """最短写法：只写没有默认值的输入参数"""
    req = [p for p in params if p['dir'] == 'in' and p.get('default') is None]
    if recv:       # 方法的输入参数没有名字（p1…），按位置写；输出参数不写也会自动建变量
        args = ['…' for _ in req]
    else:
        args = [f'{p["name"]}=…' for p in req]
    return f'`{recv}{name}({", ".join(args)})`'


def entry(name, info, a, recv=''):
    out = [f'### {name}', '']
    summ = a.get('summary') if a else None
    conf = CONF.get((a or {}).get('confidence'), '')
    if summ:
        out.append(f'{summ}' + (f'（标注可信度：{conf}）' if conf else ''))
    else:
        out.append('（还没有语义标注，含义请对照官卡例子推断）')
    out.append('')
    out.append('签名：' + sig_line(name, info['params'], recv))
    out.append('')
    out.append('最短写法：' + usage(name, info['params'], recv))
    if info.get('calls'):
        out.append('')
        out.append(f'官卡用量：{info["calls"]} 次' + (f' / {info["cards"]} 张卡' if info.get('cards') else ''))
    pa = (a or {}).get('params', {})
    out += ['', '| 参数 | 类型 | 默认 | 含义 |', '|---|---|---|---|']
    for p in info['params']:
        nm = ('▶' if p['dir'] == 'out' else '') + p['name']
        dflt = p.get('default') if p.get('default') is not None else ('（输出）' if p['dir'] == 'out' else '必填')
        ex = ''
        if not pa.get(p['name']) and p.get('examples'):
            ex = '官卡写法：' + '、'.join(p['examples'])
        out.append(f'| {nm} | {md(p["type"])} | {md(dflt)} | {md(pa.get(p["name"], ex))} |')
    if a:
        if a.get('returns'):
            out += ['', f'**输出**：{a["returns"]}']
        for key, label in (('notes', '注意'), ('use_for', '适合做'), ('examples', '官卡例子')):
            items = a.get(key) or []
            if items:
                out += ['', f'**{label}**：', ''] + [f'- {x}' for x in items]
    out.append('')
    return out


def gen_prims(ann):
    sigs = load(os.path.join(UE, 'cardfn_sigs.json'))
    os.makedirs(REF, exist_ok=True)
    by_cat = {}
    for fn, info in sigs.items():
        by_cat.setdefault(info.get('category') or '其它', []).append(fn)
    index = []
    for cat, fns in by_cat.items():
        fname = CAT_FILE.get(cat, cat)
        fns.sort(key=lambda f: -sigs[f].get('calls', 0))
        lines = [HEAD, f'# {cat}', '',
                 '签名里 ▶ 是输出参数（不用写，SDK 自动建变量，变量名 = 参数名；要自己起名写 `参数名->名字`）；'
                 '`=` 后面是不写时的默认值（官卡最常见的写法）；没有默认值的必须写。写法总说明见 `../06-effects语言.md`。', '']
        lines += ['| 原语 | 作用 |', '|---|---|']
        for fn in fns:
            lines.append(f'| [{fn}](#{fn.lower()}) | {md((ann.get(fn) or {}).get("summary", ""))} |')
        lines.append('')
        for fn in fns:
            lines += entry(fn, sigs[fn], ann.get(fn))
        open(os.path.join(REF, fname + '.md'), 'w', encoding='utf-8').write('\n'.join(lines))
        index.append((cat, fname, fns))
    return sigs, index


def gen_methods(ann):
    sigs = load(os.path.join(UE, 'bco_sigs.json'))
    names = sorted(sigs, key=lambda f: -sigs[f]['calls'])
    lines = [HEAD, '# 卡牌方法（BaseCardObject）', '',
             '卡牌对象自己的方法：查自己写 `self.方法(…)`，查别的卡写 `$卡.方法(…)`。'
             '这些是 C++ 函数，形参名不在游戏文件里，输入参数一律按位置写（签名里记作 p1、p2…），'
             '签名是从官卡调用点归纳的。', '',
             '| 方法 | 作用 |', '|---|---|']
    for n in names:
        lines.append(f'| [{n}](#{n.lower()}) | {md((ann.get(n) or {}).get("summary", ""))} |')
    lines.append('')
    for n in names:
        lines += entry(n, sigs[n], ann.get(n), recv='self.')
    open(os.path.join(REF, '卡牌方法.md'), 'w', encoding='utf-8').write('\n'.join(lines))
    return names


def gen_index(sigs, index, methods, ann):
    n_ann = sum(1 for f in sigs if f in ann)
    lines = [HEAD, '# 原语参考', '',
             f'effects 代码能调用的全部原语：{len(sigs)} 个 cardFunction 原语（官卡调用过的全部），'
             f'{len(methods)} 个卡牌方法。已有语义标注的原语 {n_ann} 个。', '',
             '按类别找。每个原语有：一句话作用、签名、最短写法、每个参数的类型、默认值和含义、注意事项、官卡例子。'
             '「标注可信度」低的，含义是推测的，用之前对照官卡例子（`show`）确认。', '',
             '| 类别 | 文件 | 原语 |', '|---|---|---|']
    for cat, fname, fns in index:
        lines.append(f'| {cat} | [{fname}.md]({fname}.md) | {"、".join(fns[:8])}{"…" if len(fns) > 8 else ""} |')
    lines.append(f'| 卡牌方法 | [卡牌方法.md](卡牌方法.md) | {"、".join(methods[:8])}… |')
    lines += ['', '命令行速查：`python -X utf8 -m kafaka.sdk sig <名字>`。']
    open(os.path.join(REF, 'README.md'), 'w', encoding='utf-8').write('\n'.join(lines) + '\n')


def gen_hooks():
    p = os.path.join(PLAT, 'data', 'annotations', 'hooks.json')
    h = load(p) if os.path.exists(p) else {'events': {}, 'helpers': [], 'registration': ''}
    bases = load(os.path.join(PLAT, 'data', '底板事件.json'))
    cnt = {}
    for v in bases.values():
        if v['ok']:
            for e in v['events']:
                cnt[e] = cnt.get(e, 0) + 1
    evs = h.get('events', {})
    names = sorted(set(cnt) | set(evs), key=lambda e: -cnt.get(e, 0))
    lines = [HEAD, '# 事件钩子', '',
             '事件 = 卡牌在某个时机被引擎调用的函数。用 `capabilities` 查可补入的事件。'
             '「可改写底板数」是有这个事件、能写 effects 的官卡张数；0 表示这个事件在官卡里不走 ubergraph（逻辑写在函数本体里），effects 改不了。'
             '查具体底板：`hooks <事件名>`。', '',
             '参数在 effects 里写成 `$event.参数名`。', '',
             '| 事件 | 可改写底板数 | 何时触发 |', '|---|---|---|']
    for e in names:
        lines.append(f'| [{e}](#{e.lower()}) | {cnt.get(e, 0)} | {md((evs.get(e) or {}).get("when", ""))} |')
    lines.append('')
    for e in names:
        a = evs.get(e) or {}
        lines += [f'### {e}', '']
        lines.append(f'可改写底板：{cnt.get(e, 0)} 张' + (f'；标注可信度：{CONF.get(a.get("confidence"), "")}' if a.get('confidence') else ''))
        lines.append('')
        if a.get('when'):
            lines += [f'**何时触发**：{a["when"]}', '']
        if a.get('params'):
            lines += ['| 参数（$event.…） | 含义 |', '|---|---|'] + [f'| {k} | {md(v)} |' for k, v in a['params'].items()] + ['']
        if a.get('returns'):
            lines += [f'**要写回**：{a["returns"]}', '']
        for key, label in (('notes', '注意'), ('use_for', '适合做'), ('examples', '官卡例子')):
            if a.get(key):
                lines += [f'**{label}**：', ''] + [f'- {x}' for x in a[key]] + ['']
    if h.get('registration'):
        lines += ['## 事件注册', '', h['registration'], '']
    if h.get('helpers'):
        lines += ['## 不是事件的函数', '', '下面这些只是个别官卡自己写的辅助函数，不是引擎事件，effects 不能当事件写：', '',
                  '、'.join(sorted(h['helpers'])), '']
    open(os.path.join(DOCS, '07-事件钩子.md'), 'w', encoding='utf-8').write('\n'.join(lines))
    return len(names)


def main():
    ann = annotations()
    sigs, index = gen_prims(ann)
    methods = gen_methods(ann)
    gen_index(sigs, index, methods, ann)
    n = gen_hooks()
    print(f'原语 {len(sigs)}（已标注 {sum(1 for f in sigs if f in ann)}），卡牌方法 {len(methods)}，事件 {n}')


if __name__ == '__main__':
    main()
