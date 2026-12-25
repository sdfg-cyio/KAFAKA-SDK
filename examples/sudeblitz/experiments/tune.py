# -*- coding: utf-8 -*-
"""苏德快攻打法调参（从 SDK 根目录运行：python -X utf8 examples/sudeblitz/experiments/tune.py [变体名,...]）。

每个变体在独立临时工程里往 deck.py 末尾追加一段补丁（覆盖常量或重定义函数），
用同一组对手、局数、种子与基线配对；报告存到 reports/tune-<变体>.json，可再用
`python -X utf8 -m kafaka.sdk compare 基线.json 变体.json` 做配对比较。
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

project = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path.cwd()))
from kafaka.sdk import arena  # noqa: E402

GAMES = 20
SEED = int(os.environ.get('TUNE_SEED', '7000'))

VARIANTS = {
    'baseline': '',
    # 更激进：更看重打脸、愿意拿血换节奏
    'race': "\nW['en_hq'] = 1.35\nW['my_hq'] = 0.85\n",
    'en_hq15': "\nW['en_hq'] = 1.5\n",
    'front20': "\nW['front'] = 2.0\n",
    'front30': "\nW['front'] = 3.0\n",
    'threat085': "\nW['threat'] = 0.85\n",
    'threat115': "\nW['threat'] = 1.15\n",
    'dmg_lines3': "\nKEEP_DAMAGE_LINES = 3\n",
    # 整体降低留牌分，让 AI 更愿意把费用打空
    'low_hold': ("\nHOLD.update({RIFLES: 0.2, MORSKOI: 0.5, KHOLM: 0.6, PZ35: 0.7, SU76: 1.5, R511: 1.0, "
                 "MARINES2: 0.9, COBRA: 1.4, INF22: 0.9, G272: 2.5, ENIGMA: 2.0, SUPPRESS: 0.8})\n"),
    'board11': "\nW['board'] = 1.1\n",
    'race_lowhold': ("\nW['en_hq'] = 1.35\nW['my_hq'] = 0.85\n"
                     "HOLD.update({RIFLES: 0.2, MORSKOI: 0.5, KHOLM: 0.6, PZ35: 0.7, SU76: 1.5, R511: 1.0, "
                     "MARINES2: 0.9, COBRA: 1.4, INF22: 0.9, G272: 2.5, ENIGMA: 2.0, SUPPRESS: 0.8})\n"),
    'blast15': "\nHOLD[BLAST] = 0.15\n",
    # 起手调度：只留 0~2 费单位 + 北方铁矿（换掉 3 费牌）
    'keep_low': ("\ndef keep(name, cost):\n    return name in {RIFLES, MORSKOI, KHOLM, R511, MARINES2, INF22, PZ35, IRON}\n"),
    'keep_ml': ("\ndef keep(name, cost):\n    return name in {RIFLES, MORSKOI, KHOLM, R511, MARINES2, INF22, PZ35, IRON, MOTHERLAND}\n"),
    'keep_nofront': ("\ndef keep(name, cost):\n    return name in {RIFLES, MORSKOI, KHOLM, R511, MARINES2, INF22, PZ35, MOTHERLAND, G216, SU76}\n"),
    # 216 团 persist 高低
    'p216_low': ("\n_p216_old = _persist\n"
                 "def _persist(sim, u, ctx):\n"
                 "    if u.name == G216:\n"
                 "        if sim.side[u.side]['hq'].df <= 8:\n            return -2.0\n"
                 "        others = sum(1 for x in sim.units(u.side) if x is not u)\n"
                 "        return 0.5 * _r(ctx, 2) + 0.6 + 0.15 * min(4, others)\n"
                 "    return _p216_old(sim, u, ctx)\n"),
    'p216_high': ("\n_p216_old = _persist\n"
                  "def _persist(sim, u, ctx):\n"
                  "    if u.name == G216:\n"
                  "        if sim.side[u.side]['hq'].df <= 8:\n            return -2.0\n"
                  "        others = sum(1 for x in sim.units(u.side) if x is not u)\n"
                  "        return 1.2 * _r(ctx, 2) + 1.2 + 0.3 * min(4, others)\n"
                  "    return _p216_old(sim, u, ctx)\n"),
    'su76_15': "\nHOLD[SU76] = 1.5\n",
    'p39_12': "\nHOLD[COBRA] = 1.2\n",
    'g272_25': "\nHOLD[G272] = 2.5\n",
    # 216 团叠加自伤：场上每多一张 216 团，血线要求再高 2 点（真实对局用；arena 不模拟回合开始效果）
    'allow216_stack': ("\n_old_allow = allow\n"
                       "def allow(sim, c, ctx):\n"
                       "    if c.name == G216 and sim.side[c.side]['hq'].df < 6 + 2 * sim.count(c.side, G216):\n"
                       "        return False\n"
                       "    return _old_allow(sim, c, ctx)\n"),
    # 组合候选
    'blast05': "\nHOLD[BLAST] = 0.05\n",
    'rush03': "\nHOLD[RUSH] = 0.3\n",
    'suppress08': "\nHOLD[SUPPRESS] = 0.8\n",
    'enigma20': "\nHOLD[ENIGMA] = 2.0\n",
    'combo_br': "\nW['en_hq'] = 1.35\nW['my_hq'] = 0.85\nHOLD[BLAST] = 0.15\n",
    'combo_brf': "\nW['en_hq'] = 1.35\nW['my_hq'] = 0.85\nW['front'] = 3.0\nHOLD[BLAST] = 0.15\n",
    'combo_blh': ("\nHOLD[BLAST] = 0.15\n"
                  "HOLD.update({RIFLES: 0.2, MORSKOI: 0.5, KHOLM: 0.6, PZ35: 0.7, SU76: 1.5, R511: 1.0, "
                  "MARINES2: 0.9, COBRA: 1.4, INF22: 0.9, G272: 2.5, ENIGMA: 2.0, SUPPRESS: 0.8})\n"),
    'combo_brlh': ("\nW['en_hq'] = 1.35\nW['my_hq'] = 0.85\nHOLD[BLAST] = 0.15\n"
                   "HOLD.update({RIFLES: 0.2, MORSKOI: 0.5, KHOLM: 0.6, PZ35: 0.7, SU76: 1.5, R511: 1.0, "
                   "MARINES2: 0.9, COBRA: 1.4, INF22: 0.9, G272: 2.5, ENIGMA: 2.0, SUPPRESS: 0.8})\n"),
    'race_f30': "\nW['en_hq'] = 1.35\nW['my_hq'] = 0.85\nW['front'] = 3.0\n",
    'race_blast': "\nW['en_hq'] = 1.35\nW['my_hq'] = 0.85\nHOLD[BLAST] = 0.15\n",
    'no_cross': "\nCOMRADES_CROSS_TURN = False\n",
    'no_216stack': ("\n_old_allow2 = allow\n"
                    "def allow(sim, c, ctx):\n"
                    "    if c.name == G216:\n        return sim.side[c.side]['hq'].df >= 6\n"
                    "    return _old_allow2(sim, c, ctx)\n"),
}


def score(report):
    return sum({'win': 1, 'draw': 0.5, 'loss': 0}[g['result']] for g in report['games'])


def trial(name, patch):
    with tempfile.TemporaryDirectory(prefix='sude_tune_') as temp:
        copy = Path(temp) / 'candidate'
        shutil.copytree(project, copy, ignore=shutil.ignore_patterns('build', 'reports', '__pycache__'))
        policy = copy / 'ai/decks/sudeblitz_rush/deck.py'
        with policy.open('a', encoding='utf8') as stream:
            stream.write(patch)
        report = arena.run(str(copy), opponents=None, games=GAMES, seed=SEED)
        if report.get('fatal') or any(g.get('error') or g.get('n_errors') for g in report['games']):
            raise RuntimeError(f'{name}: 规划异常，停止选参')
        out = project / 'reports' / f'tune-{name}{"" if SEED == 7000 else f"-s{SEED}"}.json'
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False), encoding='utf8')
        return report


if __name__ == '__main__':
    names = sys.argv[1].split(',') if len(sys.argv) > 1 else list(VARIANTS)
    for name in names:
        report = trial(name, VARIANTS[name])
        n = len(report['games'])
        s = score(report)
        print(f'{name:16s} {s / n:.2%} ({s:.1f}/{n})')
