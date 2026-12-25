# -*- coding: utf-8 -*-
"""生成 data/底板事件.json：每张官卡实现了哪些事件、能不能用 effects（kfx）改写。
维护者在有官方解包的机器上跑，结果随 SDK 分发；作者用 `kafaka.sdk hooks` 查。
用法（platform 目录）: python -X utf8 tools/export_hooks.py [Cards 目录，默认 bases/ 里自带的]

每张卡还记下打出时的目标规则 target：None=不选目标；否则是 CanPlayFromHand 里写出的不合法原因键
（如 unit、enemy_unit、friendly_infantry、any_target），这些键本身就说明了能选什么。
"""
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PLAT = os.path.abspath(os.path.join(HERE, '..'))
sys.path.insert(0, PLAT)

from kafaka.ue.ue4_uasset import UAsset
from kafaka.ue import kfx, kismet_dis


def target_rule(path):
    """CanPlayFromHand 里调了 GetTargetedCard 就是要选目标的牌，目标规则取它写出的 reason 键"""
    try:
        lines, _c, _b = kismet_dis.disasm_asset(path)
    except Exception:
        return None
    cur, tgt, rs = None, False, set()
    for ln in lines:
        if ln.startswith('== '):
            cur = ln[3:].strip()
        elif cur == 'CanPlayFromHand':
            tgt = tgt or 'GetTargetedCard' in ln
            m = re.search(r"Lout:reason = '([^']+)'", ln)
            if m:
                rs.add(m.group(1))
    return (sorted(rs) or ['?']) if tgt else None


def main(cards_dir):
    out = {}
    n_ok = 0
    for f in sorted(glob.glob(os.path.join(cards_dir, '**', 'card_*.uasset'), recursive=True)):
        rel = os.path.relpath(f, cards_dir).replace('\\', '/')[:-7]
        try:
            ua = UAsset.from_file(f)
            ok, why, evs = kfx.describe(ua)
        except Exception as e:          # 个别资产读不了，记下原因
            ok, why, evs = False, f'{type(e).__name__}: {e}', {}
        out[rel] = {'ok': ok, 'why': why, 'events': sorted(evs), 'target': target_rule(f)}
        n_ok += ok
    path = os.path.join(PLAT, 'data', '底板事件.json')
    json.dump(out, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=0)
    print(f'{len(out)} 张，能用 effects 的 {n_ok} 张 -> {path}')


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(PLAT, 'bases', 'kards', 'Content', 'Blueprints', 'Cards'))
