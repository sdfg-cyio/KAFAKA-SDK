# -*- coding: utf-8 -*-
"""arena：不进游戏，让项目里的 AI 卡组和 KAFAKA 内置卡组在离线模拟器里对打，报胜率、出错、没模拟的牌。

AI 内核用本机 KAFAKA 安装目录里的（<kafaka_home>/native、proxy，由它自带的 runtime\\python 运行），
所以要先配好 kafaka_home，且 KAFAKA 要带 AI 卡组 mod 支持（v2.6 起）。对局进程见 kafaka/ai_arena.py。
"""
import json
import os
import shutil
import subprocess
import tempfile

from kafaka import basecards, env
from kafaka.sdk import ai, project
from kafaka.sdk.project import ProjectError, full_name

RUNNER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'ai_arena.py')


def kernel(home):
    """本机 KAFAKA 的 python 和内核；不满足就抛 ProjectError 说清楚缺什么"""
    py = os.path.join(home, 'runtime', 'python', 'python.exe')
    if not os.path.isfile(py):
        raise ProjectError(f'{home} 里没有 runtime\\python\\python.exe，kafaka_home 要指向 KAFAKA 安装目录')
    nat = os.path.join(home, 'native')
    if not any(os.path.isfile(os.path.join(nat, f)) for f in ('deck_mods.pyc', 'deck_mods.py')):
        raise ProjectError(f'{home} 的 KAFAKA 没有 AI 卡组 mod 支持（缺 native/deck_mods），要 v2.6 或更新的版本')
    return py


def card_data(mod, c):
    """新卡在 AI 眼里的数值（和装进游戏后 diy_cards_data.json 里的一样），不用编译资源"""
    base = c['base'].rsplit('/', 1)[-1]
    info = basecards.get(base) or {}
    attrs = list(info.get('attrs') or ())
    if c.get('keywords') is not None:
        from kafaka.sdk import keywords as kwm
        attrs = [a for a in attrs if a not in kwm.KEYWORDS] + list(c['keywords'])
    if c.get('heavy_armor') is not None:
        attrs = [a for a in attrs if not a.startswith('heavyArmor')] + ([f'heavyArmor{c["heavy_armor"]}'] if c['heavy_armor'] else [])
    return {'type': info.get('type'), 'kredits': c.get('kredits', info.get('kredits')),
            'attack': c.get('attack', info.get('attack')), 'defense': c.get('defense', info.get('defense')),
            'op': c.get('operation_cost', info.get('op')), 'attrs': sorted(attrs),
            'faction': c.get('nation') or info.get('faction'), 'rarity': info.get('rarity'),
            'title_zh': c.get('title_zh'), 'text_zh': c.get('text_zh'), 'text': c.get('text_en')}


def stage(proj_dir, root):
    """把项目的 ai/ 整理成 KAFAKA 运行时的 ai_mods 布局（同合并器的产物），返回 (mod 编号, 卡组列表, 新卡数值)"""
    mod, cards = project.load(proj_dir)
    a = ai.load(proj_dir, mod['id'], cards)
    if not a['decks']:
        raise ProjectError('项目里没有 AI 卡组（ai/decks/<卡组名>/）')
    mdir = os.path.join(root, mod['id'])
    os.makedirs(mdir)
    if a['cards_py']:
        with open(os.path.join(mdir, 'cards.py'), 'wb') as target:
            target.write(ai.model_bytes(a['cards_py']))
    for deck_id, d, pp in a['decks']:
        dd = os.path.join(mdir, 'decks', deck_id)
        os.makedirs(dd)
        with open(os.path.join(dd, 'deck.json'), 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        shutil.copy(pp, os.path.join(dd, 'deck.py'))
    data = {full_name(mod['id'], c['base'].rsplit('/', 1)[-1], c['name']): card_data(mod, c) for c in cards}
    return mod['id'], [x[0] for x in a['decks']], data


def run(proj_dir, deck_id=None, opponents=None, games=4, step_s=0.2, level='normal', workers=None, seed=7000,
        opp_level='normal', *, mode='classic', trace='off', scenario=None, models=False):
    if mode not in ('classic', 'live', 'v7') or trace not in ('off', 'steps', 'full'):
        raise ProjectError('mode=classic|live|v7，trace=off|steps|full')
    if games < 2 or games % 2 or not 0 < step_s < float('inf') or (workers is not None and workers < 1):
        raise ProjectError('games 要正偶数，step 和 workers 要大于 0')
    home = env.home()
    py = kernel(home)
    tmp = tempfile.mkdtemp(prefix='kafaka_arena_')
    try:
        root = os.path.join(tmp, 'ai_mods')
        os.makedirs(root)
        mod_id, deck_ids, data = stage(proj_dir, root)
        overlay = None
        if models:
            source = os.path.join(proj_dir, 'experiments', 'models.py')
            if not os.path.isfile(source):
                raise ProjectError('缺少 experiments/models.py')
            errors = ai._code_errs(source, 'experiments/models.py')
            if errors:
                raise ProjectError('\n'.join(errors))
            overlay = shutil.copy(source, tmp)
        if deck_id is None:
            if len(deck_ids) > 1:
                raise ProjectError(f'项目里有 {len(deck_ids)} 套卡组，指定一套：{"、".join(deck_ids)}')
            deck_id = deck_ids[0]
        elif deck_id not in deck_ids:
            raise ProjectError(f'项目里没有卡组 {deck_id}；有：{"、".join(deck_ids)}')
        job = {'home': home, 'ai_mods': root, 'cards': data, 'deck': deck_id, 'opponents': opponents,
               'mode': mode, 'trace': trace, 'scenario': scenario, 'overlay': overlay,
               'games': games, 'step_s': step_s, 'level': level, 'opp_level': opp_level, 'workers': workers, 'seed': seed}
        jp, rp = os.path.join(tmp, 'job.json'), os.path.join(tmp, 'result.json')
        with open(jp, 'w', encoding='utf-8') as f:
            json.dump(job, f, ensure_ascii=False)
        r = subprocess.run([py, '-X', 'utf8', RUNNER, jp, rp], cwd=tmp, capture_output=True, text=True,
                           encoding='utf-8', errors='replace')
        if r.returncode or not os.path.isfile(rp):
            raise ProjectError('对局进程异常退出：\n' + (r.stderr or r.stdout)[-3000:])
        with open(rp, encoding='utf-8') as f:
            res = json.load(f)
        res['deck'], res['mod'] = deck_id, mod_id
        return res
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _short(n):
    return n.split('_', 2)[-1] if n.startswith('card_') else n


def report(res, games, step_s):
    """把结果整理成给作者看的几段文字"""
    if res.get('fatal'):
        return f'卡组没能加载：{res["fatal"]}'
    gs = res['games']
    bad = [g for g in gs if g.get('error')]
    gs = [g for g in gs if not g.get('error')]
    out = []
    w = sum(g['result'] == 'win' for g in gs)
    l = sum(g['result'] == 'loss' for g in gs)
    d = len(gs) - w - l
    opps = sorted({g['opp'] for g in gs})
    from collections import Counter
    routes = Counter()
    for game in gs:
        routes.update(game.get('routes', {}))
    mode = res.get('settings', {}).get('mode', 'classic')
    budget = '实战预算' if mode == 'live' else f'每步 {step_s} 秒'
    out.append(f'{mode} 决策统计（双方）：{dict(routes)}')
    if res.get('settings', {}).get('experimental_models'):
        out.append('使用了实验模型，双方共享；交付前须关闭并复测。')
    out.append(f'卡组 {res["deck"]} 对 {len(opps)} 套卡组各 {games} 局（同种子轮换先后手），{budget}，'
               f'用时 {res.get("seconds", 0):.0f} 秒')
    out.append(f'总胜率 {w / max(1, w + l):.0%}（胜 {w} 负 {l} 平 {d}，平局不计）')
    per = []
    for o in opps:
        og = [g for g in gs if g['opp'] == o]
        ow, ol = sum(g['result'] == 'win' for g in og), sum(g['result'] == 'loss' for g in og)
        per.append(f'{o} {ow / max(1, ow + ol):.0%}')
    out.append('分对手：' + '  '.join(per))
    if gs:
        out.append(f'平均 {sum(g["turns"] for g in gs) / len(gs):.1f} 回合结束；赢的局平均剩总部 '
                   f'{sum(g["hq"][0] for g in gs if g["result"] == "win") / max(1, w):.1f} 血')
    for g in bad[:3]:
        out.append(f'有对局没打起来：{g["error"]}' + ('\n    ' + '\n    '.join(g.get('where') or []) if g.get('where') else ''))
    for owner, skipped in res.get('status', {}).get('skipped_models', {}).items():
        for name, gaps in skipped.items():
            out.append(f'{owner} 复用已有模型 {name}；' + ('未补入：' + '、'.join(gaps) if gaps else '注册项已存在'))
    cov = res.get('coverage') or {}
    if cov:
        out.append(f'\n没模拟的牌 {len(cov)} 种（AI 不认识效果，只按攻防和费用估值；给新卡写 ai/cards.py，见 docs/ai/A07）：')
        out += [f'  {n}：{t}' for n, t in cov.items()]
    errs = [e for g in gs for e in g['errors']]
    n_err = sum(g['n_errors'] for g in gs)
    mine = [e for e in errs if e['side'] == 'mine']
    if n_err:
        out.append(f'\n规划出错 {n_err} 次（线上这时退回兜底打法，AI 会变笨；这里直接结束该回合）：')
        seen = {}
        for e in errs:
            k = (e['side'], e['msg'], tuple(e['where']))
            seen[k] = seen.get(k, 0) + 1
        for (side, msg, where), k in sorted(seen.items(), key=lambda x: -x[1])[:6]:
            who = '本卡组' if side == 'mine' else '对手卡组'
            out.append(f'  [{who}] ×{k} {msg}')
            out += [f'      {x}' for x in where]
        if not mine:
            out.append('  （都出在对手卡组或内核里，不是你的代码；可以报给维护者）')
    else:
        out.append('\n规划没出错')
    idle = [sum(g['idle'][i] for g in gs) for i in range(3)]
    if idle[1]:
        out.append(f'后期（8 点以上）每回合平均剩 {idle[0] / idle[1]:.1f} 指挥点；剩 4 点以上、手里有打得起的牌却结束回合的回合占 '
                   f'{idle[2] / idle[1]:.0%}（高了说明 hold 把牌估得太值钱）')
    plays = {}
    for g in gs:
        for n, k in g['plays'].items():
            plays[n] = plays.get(n, 0) + k
    if plays:
        top = sorted(plays.items(), key=lambda x: -x[1])
        out.append('每局平均打出：' + '  '.join(f'{_short(n)} {k / max(1, len(gs)):.1f}' for n, k in top[:12]))
    never = sorted(set(res.get('deck_list') or ()) - set(plays))
    if never:
        out.append('一次都没打出：' + '、'.join(_short(n) for n in never))
    # 拿到了却攥着：打出不到一半，或每张平均在手里留 3 回合以上（一次没打出的也在这里，能看出是没抽到还是抽到了不打）
    got, held = {}, {}
    for g in gs:
        for n, k in (g.get('got') or {}).items():
            got[n] = got.get(n, 0) + k
        for n, k in (g.get('held') or {}).items():
            held[n] = held.get(n, 0) + k
    stuck = sorted(((n, k) for n, k in got.items()
                    if k >= 3 and (plays.get(n, 0) / k < 0.5 or held.get(n, 0) / k >= 3)),
                   key=lambda x: -held.get(x[0], 0) / x[1])
    if stuck:
        out.append('攥着不打的牌（打出/拿到，每张平均在手里留几回合）：' + '  '.join(
            f'{_short(n)} {plays.get(n, 0)}/{k} 留{held.get(n, 0) / k:.1f}' for n, k in stuck[:12]))
        out.append('  （清场、斩杀牌等时机是正常的；别的牌留得久多半是 hold 太高或 allow 挡住了。arena 对局比游戏里长，'
                   '这里留 3 回合的牌在游戏里可能一直不打）')
    return '\n'.join(out)
