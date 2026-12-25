# -*- coding: utf-8 -*-
"""KAFAKA-DIY-SDK / KAFAKA-AI-SDK 命令行（两个包共用）。在包的根目录下运行：python -X utf8 -m kafaka.sdk <命令> ...

    capabilities                 查自动组装支持的类型、目标和事件
    compat 包.kmod [其他包.kmod ...]   离线检查模组共存，不执行模组代码
    arena 项目 [mode=classic|live|v7] [trace=off|steps|full] [out=报告.json]
    scenario 项目 局面.json       测试指定局面的首步
    replay 报告.json [game=1] [turn=1]   复盘轨迹
    analyze 报告.json             汇总对战
    compare 基准.json 新版.json   配对比较
    find    <关键词>               找底板官卡：按卡名、中文名、卡文搜，给出 base 要填的路径
    hooks   <底板路径|事件名[+事件名]> [目标]
                                   底板有哪些事件、能不能写 effects、打出时选什么目标；给事件名（多个用 + 连）
                                   则列出同时带这些事件的底板，目标可写「无」或目标键片段（如 enemy_unit、friendly）
    sig     <名字>                 查原语 / 卡牌方法的参数（▶ 是输出，=后面是不写时的默认值）
    show    <底板路径> [函数名]     打印一张官卡的反汇编，看官卡怎么写某个效果；只看一个函数就写函数名
                                   也能看核心蓝图：BP_CardFunctions（原语的实现）、BP_GameState_Battle、BP_Logic、BP_BoardCard
    enum    [枚举名]               查 b:N 每个数字的含义（如 enum EGameplayRestrictions）；不写名字列出全部
    new     <项目目录> <mod编号>   新建项目（带一张示例卡）
    check   <项目目录>             检查写法并试编译，不产出文件

  产出（.kmod，KAFAKA v2.6 起唯一的发布格式；卡进常设的 DIY 套组，不动回调包）：
    build   <项目目录>             编译，产出 <项目目录>/build/<编号>-<版本>.kmod。交给玩家，在启动器「模组」页导入启用
    try     <项目目录>             编译并装进本机 KAFAKA 试玩（要配 kafaka_home：复制到 mods/，再合并所有启用的 mod）
    merge                          只合并本机 KAFAKA mods/ 里启用的 mod（*.kmod；停用的改名为 *.kmod.off）

  AI 卡组（KAFAKA-AI-SDK，文档 docs/ai/）：
    ai-new  <项目目录> <卡组名> main=主国 ally=盟国 [hq=总部] [title=显示名]
                                   新建 AI 卡组骨架；from=<内置卡组> 改为复制一套内置卡组的卡表和打法
    arena   <项目目录> [deck=卡组] [opp=对手,…|all] [games=每个对手局数] [step=每步秒数] [level=难度]
                                   离线和内置卡组对打（用本机 KAFAKA 的 AI 内核，要配 kafaka_home）
    ai-hooks     [名字]            打法（deck.py）里能写的钩子和常量
    ai-api       [模块[.成员]]     deck.py / cards.py 能用的内核接口
    ai-cardhooks [钩子]            卡牌 AI 模型（ai/cards.py）的钩子
    ai-show <内置卡组> [函数名] | <卡名>   看内置卡组的打法 / 官卡的 AI 模型
"""
import glob
import os
import shutil
import sys
import tempfile

from kafaka import env, kmod, merge
from kafaka.sdk import ai as sdk_ai, compile as comp
from kafaka.sdk.project import ProjectError, load

EXAMPLE_MOD = '''id = "{id}"
name = "{id}"
version = "0.1.0"
author = ""
kafaka = "2.6"
description = ""
'''

EXAMPLE_CARD = '''# 一张卡一个文件。字段说明见 SDK 文档。
name = "supply_surge"                                   # 本 mod 内的短名：小写字母/数字/下划线，字母结尾
type = "order"
nation = "Britain"
kredits = 2
title_zh = "补给潮"
title_en = "SUPPLY SURGE"
text_zh = "抽 2 张牌。"
text_en = "Draw 2 cards."

[effects]
OnPlayedFromHand = "DrawCardsFromDeckBySide(numCards=2)"
'''


def cmd_new(proj, mod_id):
    if os.path.exists(os.path.join(proj, 'mod.toml')):
        raise SystemExit(f'{proj} 已经是一个项目')
    for d in ('cards', 'art', 'effects'):
        os.makedirs(os.path.join(proj, d), exist_ok=True)
    with open(os.path.join(proj, 'mod.toml'), 'w', encoding='utf-8') as f:
        f.write(EXAMPLE_MOD.format(id=mod_id))
    with open(os.path.join(proj, 'cards', 'supply_surge.toml'), 'w', encoding='utf-8') as f:
        f.write(EXAMPLE_CARD)
    print('已新建项目', os.path.abspath(proj))


def _compile(proj, stage):
    mod, cards = load(proj)
    ai = sdk_ai.load(mod['_dir'], mod['id'], cards)
    records = comp.compile_all(mod, cards, stage) if cards else []
    return mod, records, ai


def cmd_compat(paths):
    import zipfile
    packages = []
    try:
        for path in paths:
            packages.append(kmod.Kmod(path))
        errors = merge.check(packages)
        for package in packages:
            for platform in package.manifest.get('platforms', []):
                for record in package.cards:
                    for rel in record['files'][platform]:
                        package.z.getinfo(f'assets/{platform}/{rel}')
            for deck in package.manifest.get('ai_decks', []):
                for filename in ('deck.json', 'deck.py'):
                    package.z.getinfo(f'ai/decks/{deck}/{filename}')
        if errors:
            raise ProjectError('\n'.join(errors))
        print(f'{len(packages)} 个包的编号、卡名、卡组名及声明文件检查通过；未执行代码，请另测运行时模型。')
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile) as exc:
        raise ProjectError(f'包检查失败：{exc}') from exc
    finally:
        for package in packages:
            package.close()


def cmd_check(proj):
    import json
    with tempfile.TemporaryDirectory(prefix='kafaka_check_') as stage:
        mod, records, ai = _compile(proj, stage)
    _m, cards = load(proj)
    hooks = json.load(open(os.path.join(os.path.dirname(env.__file__), '..', 'data', '底板事件.json'), encoding='utf-8'))
    print(f'检查通过：{mod["id"]}，{len(records)} 张卡，{len(ai["decks"])} 套 AI 卡组' +
          ('，带 AI 卡牌模型' if ai['cards_py'] else ''))
    for deck_id, d, _p in ai['decks']:
        print(f'   AI 卡组 {deck_id}「{d.get("title", deck_id)}」{d["main"]}+{d["ally"]}，{sum(d["cards"].values())} 张' +
              (f'，按难度另配：{"、".join(d["levels"])}' if d.get('levels') else ''))
        from kafaka.sdk import ai_cmds
        for w in ai_cmds.deck_warnings(d, records, ai['cards_py']):
            print('     注意：' + w if not w.startswith('     ') else w)
    for r, c in zip(records, cards):
        print('  ', r['name'], '←', r['base_name'])
        h = hooks.get(c['base']) or {}
        if c.get('effects'):
            mine = set(c['effects'])
            kept = [e for e in h.get('events', []) if e not in mine]
            print('     编译的事件：' + '、'.join(sorted(mine)))
            if kept:
                print('     沿用底板的事件：' + '、'.join(kept) + '（这些照底板原样执行，卡文要写到，或者改写成空代码）')
        if 'target' in h:
            print('     打出时：' + _target_text(h['target']) + ('（自动组装）' if 'type' in c else '（手选底板）'))
        for w in r.get('warn') or ():
            print('   注意：' + w)


def cmd_build(proj):
    with tempfile.TemporaryDirectory(prefix='kafaka_build_') as stage, \
            tempfile.TemporaryDirectory(prefix='kafaka_build_an_') as stage_an:
        mod, records, ai = _compile(proj, stage)
        plats = mod['platforms']
        _mod, cards = load(proj)
        if 'android' in plats:
            comp.add_android(mod, cards, records, stage, stage_an)
        for r in records:                          # 不出的平台不留记录
            r['files'] = {p: r['files'][p] for p in plats}
        manifest = {
            'format': kmod.FORMAT, 'id': mod['id'], 'name': mod['name'], 'version': mod['version'],
            'author': mod.get('author', ''), 'kafaka': mod.get('kafaka', ''), 'description': mod.get('description', ''),
            'requires': mod.get('requires', []), 'platforms': plats, 'cards': [r['name'] for r in records],
            'ai_decks': [x[0] for x in ai['decks']], 'ai_code': sdk_ai.has_code(ai),
        }
        out = os.path.join(mod['_dir'], 'build', f'{mod["id"]}-{mod["version"]}.kmod')
        kmod.write(out, manifest, records, {p: {'pc': stage, 'android': stage_an}[p] for p in plats},
                   mod['_dir'], sdk_ai.files(ai))
    names = {'pc': '电脑版', 'android': '手机版'}
    print(f'已产出 {out}（{len(records)} 张卡，{len(ai["decks"])} 套 AI 卡组；{"、".join(names[p] for p in plats)}）')
    return out


def enabled_kmods(home):
    return sorted(glob.glob(os.path.join(env.mods_dir(home), '*.kmod')))


def cmd_merge():
    home = env.home()
    merge.merge(home, enabled_kmods(home))


def cmd_try(proj):
    out = cmd_build(proj)
    home = env.home()
    d = env.mods_dir(home)
    os.makedirs(d, exist_ok=True)
    mod_id = kmod.Kmod(out).id
    for old in glob.glob(os.path.join(d, f'{mod_id}-*.kmod*')):     # 同一 mod 的旧版本
        os.remove(old)
    shutil.copy2(out, d)
    merge.merge(home, enabled_kmods(home), force=True)
    print('已装进', home, '——重新启动 KAFAKA 生效')


def cmd_find(keyword):
    from kafaka import basecards
    hits = basecards.find(keyword)
    if not hits:
        print('没找到。换个关键词（卡名的英文片段、中文名、卡文里的词都行）')
    for p, i in hits:
        stats = f'{i["kredits"]}费' + (f' {i["attack"]}/{i["defense"]} 行动{i["op"]}' if i['type'] != 'order' else '')
        print(f'{p}\n    {i["title_zh"]}｜{i["faction"]} {i["type"]} {stats}｜{i["text_zh"]}')


def _target_text(t):
    return '不选目标' if t is None else '选目标（' + '、'.join(t) + '）'


def cmd_hooks(arg, target=None):
    """查底板有哪些事件、能不能写 effects、打出时选什么目标。
    arg 是底板路径；或事件名，多个用 + 连（列出同时带这些事件、能改写的底板）；
    target 可选，按目标规则筛：「无」=不选目标，否则是目标键的一部分，如 enemy_unit、friendly、any_target"""
    import json
    data = json.load(open(os.path.join(os.path.dirname(env.__file__), '..', 'data', '底板事件.json'), encoding='utf-8'))
    if arg in data or '/' in arg:
        v = data.get(arg)
        if v is None:
            print('底板路径不对，用 find 查，原样复制')
            return
        print(('能写 effects。' if v['ok'] else f'不能写 effects：{v["why"]}') + '\n事件：' + ('、'.join(v['events']) or '（无）') +
              '\n打出时：' + _target_text(v.get('target')))
        return
    from kafaka import basecards
    want = [e.strip() for e in arg.split('+') if e.strip()]

    def tgt_ok(t):
        if target is None:
            return True
        if target == '无':
            return t is None
        return t is not None and any(target.lower() in x.lower() for x in t)
    rows = [k for k, v in data.items() if v['ok'] and all(e in v['events'] for e in want) and tgt_ok(v.get('target'))]
    cond = ' + '.join(want) + (f'，目标 {target}' if target else '')
    if not rows:
        print(f'没有能改写、且满足（{cond}）的底板。事件名区分大小写，如 OnStartOfTurn；目标键见 docs/04-选底板.md')
        return
    rows.sort(key=lambda k: len(data[k]['events']))
    print(f'满足（{cond}）且能写 effects 的底板 {len(rows)} 张（事件少的在前，改起来干净）：')
    for k in rows[:40]:
        i = basecards.get(k.rsplit('/', 1)[-1]) or {}
        print(f'{k}\n    {i.get("title_zh", "?")}｜{i.get("type", "?")} {i.get("kredits", "?")}费｜'
              f'{_target_text(data[k].get("target"))}｜事件：{"、".join(data[k]["events"])}')
    if len(rows) > 40:
        print(f'……还有 {len(rows) - 40} 张，加目标条件或多写一个事件缩小范围')


# show 能看的核心蓝图（不在 Blueprints/Cards/ 下的要写全路径）：原语的实现、对局状态、规则逻辑
CORE_BP = {
    'BP_CardFunctions': 'kards/Content/Blueprints/Cards/BP_CardFunctions',
    'BP_BoardCard': 'kards/Content/Blueprints/Cards/BP_BoardCard',
    'BP_GameState_Battle': 'kards/Content/BP_GameState_Battle',
    'BP_Logic': 'kards/Content/Blueprints/Logic/BP_Logic',
}


def cmd_show(base, func=None):
    """打印一张官卡（或核心蓝图）的反汇编：看官卡怎么写某个效果、原语内部怎么实现。func 只看这一个函数"""
    from kafaka.ue import kismet_dis
    rel = CORE_BP.get(base) or f'kards/Content/Blueprints/Cards/{base}'
    try:
        comp._official([rel + '.uasset', rel + '.uexp'])
    except (RuntimeError, SystemExit):
        print('取不到这张卡，路径不对？用 find 查，原样复制；核心蓝图可写：' + '、'.join(CORE_BP))
        return
    lines, _calls, bad = kismet_dis.disasm_asset(os.path.join(comp._proto_dir(), rel.replace('/', os.sep) + '.uasset'))
    if func:
        out, on, names = [], False, []
        for ln in lines:
            if ln.startswith('== '):
                names.append(ln[3:].strip())
                on = ln[3:].strip() == func
            if on:
                out.append(ln)
        if not out:
            print(f'没有函数 {func}。有：' + '、'.join(names))
            return
        lines = out
    print('\n'.join(lines))
    if bad:
        print(f'## 展开失败的函数: {bad}')


def cmd_sig(name):
    """查原语（cardFunction）或卡牌方法（BaseCardObject）的签名"""
    from kafaka.ue import kfx
    for table, label in ((kfx.SIGS, '原语'), (kfx.BCO_SIGS, '卡牌方法（写成 self.名字() 或 $卡.名字()）')):
        hits = [k for k in table if k.lower() == name.lower()] or [k for k in table if name.lower() in k.lower()]
        for k in hits[:20]:
            ps = []
            for p in table[k]['params']:
                s = f'{"▶" if p["dir"] == "out" else ""}{p["name"]}:{p["type"]}'
                if p.get('default') is not None:
                    s += f'={p["default"]}'
                ps.append(s)
            print(f'[{label}] {k}({", ".join(ps)})')


def cmd_enum(name):
    """打印 docs/12-枚举速查.md 里对应枚举的一节；name 可以只写一部分，不写列出全部枚举名"""
    import re
    path = os.path.join(os.path.dirname(env.__file__), '..', 'docs', '12-枚举速查.md')
    secs = re.split(r'^(?=## )', open(path, encoding='utf-8').read(), flags=re.M)[1:]
    titles = [s.splitlines()[0][3:].strip() for s in secs]
    if not name:
        print('枚举：' + '、'.join(titles))
        return
    hits = [s for s, t in zip(secs, titles) if t.lower() == name.lower()] or \
           [s for s, t in zip(secs, titles) if name.lower() in t.lower()]
    if not hits:
        print(f'没有 {name}。枚举有：' + '、'.join(titles))
    for s in hits:
        print(s.rstrip() + '\n')


AI_CMDS = {'arena': 'cmd_arena', 'ai-new': 'cmd_ai_new', 'ai-hooks': 'cmd_ai_hooks', 'ai-cardhooks': 'cmd_ai_cardhooks',
           'ai-api': 'cmd_ai_api', 'ai-show': 'cmd_ai_show'}


AI_CMDS.update({cmd: 'cmd_' + cmd for cmd in ('scenario', 'analyze', 'compare', 'replay')})


def main(argv):
    if not argv or argv[0] in ('-h', '--help', 'help'):
        print(__doc__)
        return 0
    cmd, args = argv[0], argv[1:]
    try:
        if cmd == 'capabilities' and not args:
            from .assembly import SHELLS, DIRECT, LISTEN
            print('type → target（默认 none；自动组装会清除骨架部署效果）')
            for kind, targets in SHELLS.items():
                print(kind, '→', '、'.join(targets))
            print('直接事件：' + '、'.join(DIRECT))
            print('需登记的事件（SDK 自动登记）：' + '、'.join(LISTEN))
            print('新增入口尚需对局验证。参数见 docs/07；手选 base 还可改写其原有事件。')
        elif cmd == 'new' and len(args) == 2:
            cmd_new(*args)
        elif cmd in ('check', 'build', 'try') and len(args) == 1:
            {'check': cmd_check, 'build': cmd_build, 'try': cmd_try}[cmd](args[0])
        elif cmd == 'compat' and args:
            cmd_compat(args)
        elif cmd == 'merge' and not args:
            cmd_merge()
        elif cmd in ('pack', 'install', 'restore'):
            # v2.6 前的过渡做法（把卡并进回调包、整包覆盖）已去掉：回调包一更新自制卡就没了，还会把新版回调包换回旧的
            print('KAFAKA v2.6 起不再直接改回调包。用 build 产出 .kmod 交给玩家导入；本机试玩用 try（要配 kafaka_home）')
            return 2
        elif cmd == 'find' and len(args) == 1:
            cmd_find(args[0])
        elif cmd == 'hooks' and len(args) in (1, 2):
            cmd_hooks(*args)
        elif cmd == 'sig' and len(args) == 1:
            cmd_sig(args[0])
        elif cmd == 'show' and len(args) in (1, 2):
            cmd_show(*args)
        elif cmd == 'enum' and len(args) <= 1:
            cmd_enum(args[0] if args else '')
        elif cmd in AI_CMDS and (args or cmd in ('ai-hooks', 'ai-cardhooks', 'ai-api')):
            from kafaka.sdk import ai_cmds
            getattr(ai_cmds, AI_CMDS[cmd])(args)
        else:
            print(__doc__)
            return 2
    except (ProjectError, merge.MergeError) as e:
        print('错误：\n' + str(e))
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
