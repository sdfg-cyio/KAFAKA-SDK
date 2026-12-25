# -*- coding: utf-8 -*-
"""直接挂载的 pak（美化包等）：查文件列表、找和 KAFAKA 自己的包撞了哪些文件，并生成保护包。

美化包一般只换贴图、声音、界面，不加卡，和 KAFAKA 不冲突。麻烦的是带了共享表的包（AssetRegistry.bin、
DT_CardImages、DefaultGame.ini、卡组码表……）或者改了回调卡蓝图的包：它们和回调包同为 _P 包，挂载优先级相同，
谁盖谁不确定，盖错了回调卡、DIY 卡就出不来。

规则：和 KAFAKA 撞的文件一律以 KAFAKA 为准，美化包的其余文件照常生效。做法是把这些文件从 KAFAKA 自己的包里
取出来，打成优先级最高的 KAFAKA_Guard_99_P.pak。没有冲突就不生成。

挂载优先级（UE4.27 FPakPlatformFile::GetPakOrderFromPakFilePath，同一目录下）：
文件名以 _P.pak 结尾 +100×版本号，版本号取 _数字_P 里的数字 +1（没有数字算 1）；不以 _P 结尾为 0。
例：xxx.pak = 0，xxx_P.pak = 100，KAFAKA_DIY_9_P.pak = 1000，KAFAKA_Guard_99_P.pak = 10000。
优先级相同的两个包谁为准不确定。
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile

from kafaka import env, pak

GUARD_PAK = 'KAFAKA_Guard_99_P.pak'
OFFICIAL_PAK = 'kards-windows.pak'
# KAFAKA 自己的包（不当美化包扫，撞了以它们为准）
OWN_PAKS = ('KAFAKA_P.pak', 'KAFAKA_Callback_P.pak', 'KAFAKA_DIY_P.pak', 'KAFAKA_DIY_9_P.pak', 'KAFAKA_Emote_P.pak')
_VER_RE = re.compile(r'_(\d+)_P\.pak$', re.I)
# 报告里点名的共享表（撞了就说明这个包不只是美化）
TABLE_HINTS = ('AssetRegistry.bin', 'DefaultGame.ini', 'DefaultGameplayTags.ini', 'DT_CardImages', 'deckCodeIDsTable2',
               'DT_CardSets', 'DT_GamePlayTagsCards', 'T_buffTextLocalize', 'emojiList', '.locres')


def priority(fn):
    if not fn.lower().endswith('_p.pak'):
        return 0
    m = _VER_RE.search(fn)
    v = int(m.group(1)) if m else 0
    return 100 * (v + 1 if v >= 1 else 1)


def _norm(p):
    """repak 列出的完整路径（带挂载点）→ 以 kards/ 或 Engine/ 开头的相对路径"""
    p = p.replace('\\', '/')
    while p.startswith('../'):
        p = p[3:]
    return p.lstrip('/')


def _list(path):
    """pak 里的文件列表；读不了返回 (None, 原因)"""
    r = subprocess.run([env.repak(), 'list', '-s', '', path], capture_output=True,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if r.returncode != 0:
        msg = (r.stderr.decode('utf-8', 'replace').strip().splitlines() or ['未知错误'])[-1]
        return None, '加密了，或者不是这个游戏版本的 pak' if 'encrypted' in msg else msg
    return [_norm(x) for x in r.stdout.decode('utf-8', 'replace').splitlines() if x.strip()], ''


def _scan_cache(home):
    return os.path.join(env.mods_dir(home), '.pak_scan.json')


def scan_all(home):
    """Paks 目录里所有启用的 pak → {文件名: {'prio', 'files' 或 None, 'error'}}；按大小和修改时间缓存"""
    pd = env.paks_dir(home)
    cp = _scan_cache(home)
    try:
        with open(cp, encoding='utf-8') as f:
            cache = json.load(f)
    except Exception:
        cache = {}
    out, dirty = {}, False
    for fn in sorted(os.listdir(pd)) if os.path.isdir(pd) else []:
        p = os.path.join(pd, fn)
        if not fn.lower().endswith('.pak') or fn.lower() in (OFFICIAL_PAK, GUARD_PAK.lower()) or not os.path.isfile(p):
            continue
        st = os.stat(p)
        sig = f'{st.st_size}|{int(st.st_mtime)}'
        ent = cache.get(fn)
        if not ent or ent.get('sig') != sig:
            files, err = _list(p)
            ent = {'sig': sig, 'files': files, 'error': err}
            cache[fn] = ent
            dirty = True
        out[fn] = {'prio': priority(fn), 'files': ent['files'], 'error': ent['error']}
    if dirty:
        os.makedirs(os.path.dirname(cp), exist_ok=True)
        with open(cp, 'w', encoding='utf-8') as f:
            json.dump({k: v for k, v in cache.items() if k in out}, f, ensure_ascii=False)
    return out


def _is_own(fn):
    return fn.lower() in (x.lower() for x in OWN_PAKS)


def analyze(home):
    """返回 (每个美化包的报告 {文件名: {...}}, 要放进保护包的 {相对路径: 取自哪个 KAFAKA 包})"""
    paks = scan_all(home)
    # UE 的路径不分大小写：比较一律用小写，取文件时用 KAFAKA 包里的原写法
    own = {}                 # 小写路径 → (优先级最高的那个 KAFAKA 包, 原写法)
    for fn, it in paks.items():
        if _is_own(fn) and it['files']:
            for f in it['files']:
                k = f.lower()
                if k not in own or it['prio'] > paks[own[k][0]]['prio']:
                    own[k] = (fn, f)
    owner_of = {}            # 美化包之间：小写路径 → [包]
    for fn, it in paks.items():
        if not _is_own(fn) and it['files']:
            for f in it['files']:
                owner_of.setdefault(f.lower(), []).append(fn)
    reports, guard = {}, {}
    for fn, it in paks.items():
        if _is_own(fn):
            continue
        rep = {'prio': it['prio'], 'error': it['error'], 'files': len(it['files'] or ()), 'kafaka': [], 'tables': [],
               'cards': 0, 'others': {}}
        for f in it['files'] or ():
            k = f.lower()
            if k in own:
                src, orig = own[k]
                rep['kafaka'].append(f)
                if it['prio'] >= paks[src]['prio']:
                    guard[orig] = src
                leaf = f.rsplit('/', 1)[-1]
                if any(h.lower() in leaf.lower() for h in TABLE_HINTS):
                    rep['tables'].append(leaf)
            if '/content/blueprints/cards/' in k and k.endswith('.uasset'):
                rep['cards'] += 1
            for o in owner_of.get(k, ()):
                if o != fn:
                    rep['others'].setdefault(o, 0)
                    rep['others'][o] += 1
        names = {}
        for x in rep['tables']:
            x = x if x.lower().endswith(('.bin', '.ini', '.locres')) else x.rsplit('.', 1)[0]
            names.setdefault(x.lower(), x)            # 大小写不同算同一个表
        rep['tables'] = sorted(names.values())
        reports[fn] = rep
    return reports, guard


def describe(fn, rep, all_reports):
    """一句话说明（启动器显示）；返回 (文字, 级别 ok/warn/bad/muted)"""
    if rep['error']:
        return f'读不了文件列表（{rep["error"]}），没法检查和 KAFAKA 是否冲突', 'muted'
    parts, level = [], 'ok'
    if rep['kafaka']:
        what = '、'.join(rep['tables'][:4]) + ('等' if len(rep['tables']) > 4 else '') if rep['tables'] else ''
        parts.append(f'和 KAFAKA 撞了 {len(rep["kafaka"])} 个文件' + (f'（{what}）' if what else '') +
                     '，这些以 KAFAKA 为准，其余照常生效')
        level = 'warn'
    if rep['cards']:
        parts.append(f'改了 {rep["cards"]} 张卡的蓝图（不只是美化）')
        level = 'warn'
    if not parts:
        parts.append(f'美化包，{rep["files"]} 个文件，和 KAFAKA 不冲突')
    for o, n in sorted(rep['others'].items()):
        po = all_reports[o]['prio']
        who = fn if rep['prio'] > po else o if po > rep['prio'] else None
        parts.append(f'和 {o} 撞了 {n} 个文件，' + (f'以 {who} 为准' if who else '两个包优先级相同，谁为准不确定'))
        level = 'warn'
    if rep['prio'] >= priority(GUARD_PAK):
        parts.append('优先级高于 KAFAKA 的保护包，可能盖掉回调卡数据；建议把文件名里 _P 前的数字改小')
        level = 'bad'
    return '；'.join(parts), level


def guard(home, log=print):
    """按当前启用的 pak 生成或删除保护包。返回保护的文件数"""
    pd = env.paks_dir(home)
    dst = os.path.join(pd, GUARD_PAK)
    _reports, files = analyze(home)
    state = os.path.join(env.mods_dir(home), '.guard_state.json')
    if not files:
        for p in (dst, state):
            if os.path.exists(p):
                os.remove(p)
        return 0
    h = hashlib.sha1()
    for f, src in sorted(files.items()):
        st = os.stat(os.path.join(pd, src))
        h.update(f'{f}|{src}|{st.st_size}|{int(st.st_mtime)}\n'.encode())
    fp = h.hexdigest()
    try:
        with open(state, encoding='utf-8') as f:
            if json.load(f).get('fingerprint') == fp and os.path.exists(dst):
                return len(files)
    except Exception:
        pass
    tmp = tempfile.mkdtemp(prefix='kafaka_guard_')
    try:
        by_src = {}
        for f, src in files.items():
            by_src.setdefault(src, []).append(f)
        for src, fs in by_src.items():
            # KAFAKA 自己的包挂载点都是 ../../../，相对路径直接能取
            pak.extract(os.path.join(pd, src), fs, tmp)
        pak.pack(tmp, dst)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(os.path.dirname(state), exist_ok=True)
    with open(state, 'w', encoding='utf-8') as f:
        json.dump({'fingerprint': fp, 'files': sorted(files)}, f, ensure_ascii=False)
    log(f'美化包和 KAFAKA 撞了 {len(files)} 个文件，已生成保护包（这些文件以 KAFAKA 为准）')
    return len(files)
