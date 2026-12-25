# -*- coding: utf-8 -*-
"""DIY 卡的卡组码分配（本地分配，方案乙）。

卡组码 2 位、62 个字符。DIY 只用首字符为 T～Z 的码（7×62=434 个），其余留给官方新卡和回调卡。
- 按卡名哈希定位到码池里的一个位置，被占就往后顺延：同一张卡在不同机器上绝大多数时候是同一个码。
- 分配过的码记在本机登记表里，永不改，玩家存的卡组不会因为加装 mod 而乱。
- 唯一例外：基座更新后官方/回调卡占了某个 DIY 码，这张 DIY 卡改分新码，并在结果里报告。
"""
import hashlib
import json
import os

ALPHABET = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz'
DIY_FIRST = 'TUVWXYZ'
POOL = [a + b for a in DIY_FIRST for b in ALPHABET]


def _slot(name):
    return int.from_bytes(hashlib.sha1(name.encode('utf-8')).digest()[:4], 'big') % len(POOL)


def allocate(names, base_codes, registry_path):
    """names：本次启用的 DIY 卡名；base_codes：基座已用的码，{码: [卡名…]}（deck_codes_all.json 原样）或码的集合。
    返回 ({卡名: 码}, [改码报告])，并把新分配写回登记表。码不够时抛 RuntimeError。"""
    reg = {}
    if os.path.exists(registry_path):
        with open(registry_path, encoding='utf-8') as f:
            reg = json.load(f)
    owners = base_codes if isinstance(base_codes, dict) else {}
    moved = []
    for n, c in list(reg.items()):
        # 码在基座里、但就是这张卡自己（用 SDK 的 install 并进回调包的卡）不算被占
        if c in base_codes and n not in (owners.get(c) or ()):
            moved.append(f'{n}：码 {c} 被基座占用，改分新码')
            del reg[n]
    taken = set(reg.values()) | set(base_codes)
    for n in sorted(names):
        if n in reg:
            continue
        i = _slot(n)
        for k in range(len(POOL)):
            c = POOL[(i + k) % len(POOL)]
            if c not in taken:
                reg[n] = c
                taken.add(c)
                break
        else:
            raise RuntimeError(f'DIY 卡组码用完了（共 {len(POOL)} 个），请停用一些 mod')
    os.makedirs(os.path.dirname(registry_path), exist_ok=True)
    with open(registry_path, 'w', encoding='utf-8') as f:
        json.dump(reg, f, ensure_ascii=False, indent=1, sort_keys=True)
    return {n: reg[n] for n in names}, moved
