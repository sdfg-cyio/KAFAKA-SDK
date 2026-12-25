# -*- coding: utf-8 -*-
"""mod 项目：读 mod.toml 和 cards/*.toml，检查写法，给出每张卡的完整定义。

目录结构：
    <项目>/mod.toml          mod 信息
    <项目>/cards/*.toml      每张卡一个文件
    <项目>/art/              卡图原图（png/jpg，方图最好；不是方图就居中裁成方图）
    <项目>/effects/*.py      第 3 档效果脚本（可选）
"""
import os
import re
import tomllib

ID_RE = re.compile(r'^[a-z][a-z0-9]{1,15}$')
# 卡名不能以数字结尾：FName 会把 _数字 当序号拆开，卡名出空白卡（见 skill 坑清单）
NAME_RE = re.compile(r'^[a-z][a-z0-9_]*[a-z]$')
# 改阵营时写进卡牌 CDO 的阵营字节
# 1～6 六大国已在游戏里验证；7～10、12 的数值来自官卡比对（docs/12），改了之后游戏里的表现（盟国卡组限制、AI 识别）还没实测
NATION_BYTE = {'Germany': 1, 'Britain': 2, 'Japan': 3, 'Soviet': 4, 'USA': 5, 'France': 6,
               'Italy': 7, 'Poland': 8, 'Finland': 9, 'Anzac': 10, 'Neutral': 12}
TEXT_KEYS = ('title', 'text', 'history', 'hint', 'hq')
CARD_KEYS = {'name', 'base', 'nation', 'kredits', 'attack', 'defense', 'operation_cost', 'art', 'effect', 'effects',
             'tags', 'choose', 'reserved', 'keep_history', 'keep_related', 'keywords', 'heavy_armor'} | {f'{k}_{lang}' for k in TEXT_KEYS for lang in ('zh', 'en')}
MOD_KEYS = {'id', 'name', 'version', 'author', 'kafaka', 'description', 'requires', 'platforms'}
PLATFORMS = ('pc', 'android')      # .kmod 能出的平台：电脑版、手机版（卡牌蓝图两端相同，卡图格式不同）


class ProjectError(Exception):
    pass


def _check_effects(where, effs, eff):
    """effects 表：{事件名: "代码"} 或 {事件名: {code = "代码", mode = "replace"|"before"}}；只查写法和原语签名，
    底板有没有这个事件要到编译时才知道（check 也会试编译）"""
    from kafaka.ue import kfx
    if eff:
        return [f'{where}: effect 和 effects 只能写一个']
    if not isinstance(effs, dict) or not effs:
        return [f'{where}: effects 写成 [effects] 表，键是事件名（如 OnPlayedFromHand），值是代码']
    errs = []
    for ev, spec in effs.items():
        code = spec if isinstance(spec, str) else (spec.get('code') if isinstance(spec, dict) else None)
        if not isinstance(code, str):
            errs.append(f'{where}: effects.{ev} 要么是代码字符串，要么是 {{code = "…", mode = "replace"}}')
            continue
        if isinstance(spec, dict):
            bad = set(spec) - {'code', 'mode'}
            if bad:
                errs.append(f'{where}: effects.{ev} 多了 {", ".join(sorted(bad))}；只有 code 和 mode')
            if spec.get('mode', 'replace') not in ('replace', 'before'):
                errs.append(f'{where}: effects.{ev}.mode 只能是 replace 或 before')
        errs += [f'{where}: effects.{ev}：{e}' for e in kfx.lint(code)]
    return errs


def _load(path):
    try:
        with open(path, 'rb') as f:
            return tomllib.load(f)
    except tomllib.TOMLDecodeError as e:
        raise ProjectError(f'{path}: TOML 写法错误：{e}')


def full_name(mod_id, base_name, short):
    """卡的游戏内名字：沿用底板的类型前缀（card_event_ / card_unit_ ...），再加 mod 前缀，保证全局不重名"""
    prefix = base_name.split('_')[0] + '_' + base_name.split('_')[1] + '_'
    return f'{prefix}{mod_id}__{short}'


def load(proj_dir):
    """返回 (mod 信息, [卡定义])；有问题抛 ProjectError，消息里带文件名和改法"""
    proj_dir = os.path.abspath(proj_dir)
    mp = os.path.join(proj_dir, 'mod.toml')
    if not os.path.exists(mp):
        raise ProjectError(f'{proj_dir} 下没有 mod.toml')
    mod = _load(mp)
    errs = []
    for k in set(mod) - MOD_KEYS:
        errs.append(f'mod.toml: 不认识的字段 {k}')
    for k in ('id', 'name', 'version'):
        if not mod.get(k):
            errs.append(f'mod.toml: 缺少 {k}')
    if mod.get('id') and not ID_RE.match(mod['id']):
        errs.append(f'mod.toml: id「{mod["id"]}」只能用小写字母和数字，字母开头，2～16 个字符')
    plats = mod.setdefault('platforms', list(PLATFORMS))       # 不写 = 电脑和手机都出
    if (not isinstance(plats, list) or not plats or any(p not in PLATFORMS for p in plats)
            or len(set(plats)) != len(plats)):
        errs.append('mod.toml: platforms 只能写 ["pc"]、["android"] 或 ["pc", "android"]（不写 = 两端都出）')
    cards = []
    cdir = os.path.join(proj_dir, 'cards')
    files = sorted(f for f in os.listdir(cdir) if f.endswith('.toml')) if os.path.isdir(cdir) else []
    if not files and not os.path.isdir(os.path.join(proj_dir, 'ai')):
        errs.append('cards/ 下没有卡（每张卡一个 .toml 文件）；只做 AI 卡组的项目放 ai/decks/')
    seen = set()
    for fn in files:
        c = _load(os.path.join(cdir, fn))
        where = f'cards/{fn}'
        for k in set(c) - CARD_KEYS - {'type', 'target'}:
            errs.append(f'{where}: 不认识的字段 {k}')
        if 'type' in c or 'target' in c:
            from .assembly import resolve
            try:
                resolve(c)
            except ProjectError as error:
                errs.append(f'{where}: {error}')
                continue
        for k in ('name', 'base', 'title_zh', 'title_en', 'text_zh', 'text_en'):
            if not c.get(k):
                errs.append(f'{where}: 缺少 {k}')
        n = c.get('name', '')
        if n and (not NAME_RE.match(n) or '__' in n):
            errs.append(f'{where}: name「{n}」只能用小写字母、数字、单下划线，字母开头、字母结尾（不能以数字结尾）')
        if n in seen:
            errs.append(f'{where}: name「{n}」和别的卡重复')
        seen.add(n)
        base = c.get('base', '')
        if base and (base.startswith('/') or base.endswith(('.uasset', '.uexp')) or '/' not in base):
            errs.append(f'{where}: base 写官卡在 Blueprints/Cards/ 下的路径，不带扩展名，如 Britain/Allegiance/events/card_event_lend_lease')
        if c.get('nation') and c['nation'] not in NATION_BYTE:
            errs.append(f'{where}: nation 目前只支持 {"、".join(NATION_BYTE)}')
        for k in TEXT_KEYS[2:]:
            if bool(c.get(f'{k}_zh')) != bool(c.get(f'{k}_en')):
                errs.append(f'{where}: {k}_zh 和 {k}_en 要成对写')
        ch = c.get('choose')
        if ch is not None and not (isinstance(ch, list) and len(ch) == 2 and all(isinstance(x, list) and len(x) == 2 for x in ch)):
            errs.append(f'{where}: choose 写成 [["选项1中文", "选项1英文"], ["选项2中文", "选项2英文"]]')
        if c.get('art') and not os.path.exists(os.path.join(proj_dir, c['art'])):
            errs.append(f'{where}: 找不到卡图 {c["art"]}')
        eff = c.get('effect')
        if eff:
            if eff.startswith('py:'):
                if not os.path.exists(os.path.join(proj_dir, eff[3:])):
                    errs.append(f'{where}: 找不到效果脚本 {eff[3:]}')
            elif not eff.startswith(('kc:', 'ch:', 'ka:')):
                errs.append(f'{where}: effect 以 kc:（原语序列）或 py:（效果脚本路径）开头')
        effs = c.get('effects')
        if effs is not None:
            errs += _check_effects(where, effs, eff)
        kws = c.get('keywords')
        if kws is not None:
            from kafaka.sdk.keywords import KEYWORDS
            if not (isinstance(kws, list) and all(isinstance(k, str) for k in kws)):
                errs.append(f'{where}: keywords 写成列表，如 ["fury"]；写 [] 表示去掉底板的全部关键词')
            else:
                bad = [k for k in kws if k not in KEYWORDS]
                if bad:
                    errs.append(f'{where}: keywords 里的 {"、".join(bad)} 不认识；可用 {"、".join(KEYWORDS)}（重装甲用 heavy_armor = N）')
        ha = c.get('heavy_armor')
        if ha is not None and not (isinstance(ha, int) and not isinstance(ha, bool) and 0 <= ha <= 9):
            errs.append(f'{where}: heavy_armor 写 0～9 的整数（0 = 去掉重装甲）')
        for k in ('reserved', 'keep_history', 'keep_related'):
            if k in c and not isinstance(c[k], bool):
                errs.append(f'{where}: {k} 写 true 或 false')
        for k in ('kredits', 'attack', 'defense', 'operation_cost'):
            if k in c and not (isinstance(c[k], int) and 0 <= c[k] <= 99):
                errs.append(f'{where}: {k} 要写 0～99 的整数')
        c['_file'] = where
        cards.append(c)
    if errs:
        raise ProjectError('\n'.join(errs))
    mod['_dir'] = proj_dir
    return mod, cards
