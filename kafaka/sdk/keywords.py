# -*- coding: utf-8 -*-
"""卡牌关键词（守护、奋战、闪击……）的增删。

关键词不是事件，是卡牌 CDO（BaseCardObject 的默认值）里的布尔字段 hasGuard、hasFury 等，重装甲是整数 heavyArmor。
卡面上的关键词、游戏里的行为都按这些字段来，卡文（text）里不写关键词。

1.62 的资产是无版本序列化：CDO 开头是属性头（哪些属性有值），后面按属性序号依次放值；布尔为 true 时占 1 字节，
为 false 时不出现。所以加关键词 = 在头里登记这个属性并插入 1 字节，去关键词 = 从头里和值区删掉它。
为了找到插入位置，要从 Name 起按类型逐个走过前面的属性（类型表见 FIELDS，来自 native/cls_BaseCardObject.txt）。
"""
import re
import struct

from kafaka.ue import ue4_uasset as U

# BaseCardObject 在 1.62 里的属性顺序和值的类型（到 hasSalvage 为止；之后的属性不用走）
FIELDS = [
    ('GameplayTags', 'struct'), ('Name', 'name'), ('title', 'text'), ('Type', 'byte'), ('attack', 'int'),
    ('attackBuff', 'int'), ('defense', 'int'), ('range', 'int'), ('faction', 'byte'), ('kredits', 'int'),
    ('kreditsBuff', 'int'), ('KreditsTax_AsEnemyTarget', 'int'), ('Text', 'text'), ('flavorText', 'text'),
    ('operationCost', 'int'), ('operationCostBuff', 'int'), ('buffsFromCards', '?'), ('cardsBuffedByThisCard', '?'),
    ('effectDamage', 'int'), ('rarity', 'byte'), ('selectTargetOnPlayedFromHand', 'bool'),
    ('selectSecondTargetOnPlayedFromHand', 'bool'), ('waitWithOnOtherCardPlayedUntilHandTargetSelected', 'bool'),
    ('selectHandCardNotifyText', 'text'), ('cardSet', 'byte'), ('returnSet', 'byte'), ('isReserved', 'bool'),
    ('isInPermanentPool', 'bool'), ('showBoostIcon', 'bool'), ('EffectType', 'byte'), ('chooseOneCards', 'texts'),
    ('usedTriggers', 'names'), ('extraHelpTextBubbleTypes', 'nameset'), ('campaignUpgradable', 'bool'),
    ('campaignName', 'text'), ('draftBaseWeight', 'int'), ('draftAllyWeight', 'int'),
    ('suppressionExceptionTriggers', 'names'), ('hasDeployment', 'bool'), ('hasDestruction', 'bool'),
    ('hasBlitz', 'bool'), ('hasAmbush', 'bool'), ('heavyArmor', 'int'), ('heavyArmorBuff', 'int'),
    ('hasSmokescreen', 'bool'), ('hasMobilize', 'bool'), ('hasAlpine', 'bool'), ('hasFury', 'bool'),
    ('hasGuard', 'bool'), ('hasShock', 'bool'), ('hasCovert', 'bool'), ('spawnCardName', 'str'),
    ('hasScrying', 'bool'), ('receivedAbilitiesFromCards', '?'), ('hasPincer', 'bool'), ('cipher', 'int'),
    ('cardSeen', 'bool'), ('exileNation', 'byte'), ('hasSalvage', 'bool'),
]
FIELD_NO = {n: i for i, (n, _t) in enumerate(FIELDS)}

# 卡牌文件里的关键词名 -> CDO 字段。名字和卡牌数据（basecards 的 attrs）一致；重装甲写 heavy_armor = N
KEYWORDS = {
    'blitz': 'hasBlitz', 'ambush': 'hasAmbush', 'smokescreen': 'hasSmokescreen', 'mobilize': 'hasMobilize',
    'alpine': 'hasAlpine', 'fury': 'hasFury', 'guard': 'hasGuard', 'shock': 'hasShock', 'covert': 'hasCovert',
    'pincer': 'hasPincer', 'salvage': 'hasSalvage',
}
# 已在游戏里验证过增删都生效的关键词（其余能写进卡，但要请用户重点测）
VERIFIED = {'guard'}                       # 12-21：去掉守护（第6空降师）


class KeywordError(Exception):
    pass


def _walk(ua, cdo, card_name):
    """返回 (头结束位置, 属性列表, 序号偏移, {属性序号: (值起点, 值终点)}, 走到的字段号上限)。
    走到 hasSalvage 为止；遇到 SDK 不会解析的字段就停在那里，上限之后的关键词改不了"""
    cur, props = U.parse_uv_header(cdo, 0)
    idx, num = ua.find_name(card_name), 0
    m = re.match(r'^(.*)_(\d+)$', card_name)
    if idx == -1 and m:                            # 卡名以 _数字 结尾：FName 存成 (基名, 数字+1)
        idx, num = ua.find_name(m.group(1)), int(m.group(2)) + 1
    if idx == -1:
        raise KeywordError(f'{card_name} 不在名字表里')
    name_pos = cdo.find(struct.pack('<ii', idx, num), cur)
    if name_pos == -1:
        raise KeywordError(f'CDO 里找不到 {card_name} 的 Name')
    # Name 之前：事件图帧（00 01）、蓝图子类自己的变量、GameplayTags。只数它们占了几个属性（同 patch_card_cdo）
    has_uber = props and props[0][0] == 0 and cdo[cur:cur + 2] == b'\x00\x01'
    between, pos_b, pi = cdo[cur:name_pos], (2 if has_uber else 0), (1 if has_uber else 0)
    while pos_b < len(between):
        rem = len(between) - pos_b
        if rem >= 12 and (rem - 4) % 8 == 0:
            cnt = struct.unpack_from('<i', between, pos_b)[0]
            if 1 <= cnt <= 10 and 4 + cnt * 8 == rem:
                pi += 1
                break
        pos_b, _s = U.read_fstring(between, pos_b)
        pi += 1
    name_pidx = props[pi][0]
    shift = name_pidx - FIELD_NO['Name']
    spans, limit = {}, len(FIELDS)
    p = name_pos
    for pidx, is_z in props[pi:]:
        if is_z:
            continue
        f = pidx - shift
        if f >= len(FIELDS):
            break
        fname, t = FIELDS[f]
        s = p
        try:
            if t == 'name':
                p += 8
            elif t == 'text':
                p, _ft = U._read_ftext_raw(cdo, p)
            elif t in ('byte', 'bool'):
                p += 1
            elif t == 'int':
                p += 4
            elif t == 'str':
                p, _s = U.read_fstring(cdo, p)
            elif t == 'texts':                     # 部署抉择的选项文字（TArray<FText>）；指令卡的抉择不是这个格式，解析不了就停
                n = struct.unpack_from('<i', cdo, p)[0]
                assert 1 <= n <= 8
                p += 4
                for _k in range(n):
                    p, _ft = U._read_ftext_raw(cdo, p)
            elif t == 'names':
                n = struct.unpack_from('<i', cdo, p)[0]
                assert 0 <= n <= 64
                p += 4 + 8 * n
            elif t == 'nameset':                   # TSet：先是要删的个数（0），再是元素个数
                n = struct.unpack_from('<i', cdo, p + 4)[0]
                assert struct.unpack_from('<i', cdo, p)[0] == 0 and 0 <= n <= 64
                p += 8 + 8 * n
            else:
                raise ValueError(t)
            assert p <= len(cdo)
        except (AssertionError, ValueError, struct.error, IndexError, UnicodeDecodeError):
            limit = f                              # SDK 不会解析的字段：停在这里，它后面的关键词改不了
            break
        spans[pidx] = (s, p)
    return cur, props, shift, spans, limit


def current(ua, card_name):
    """底板现有的关键词 {关键词: True}，重装甲是 {'heavy_armor': N}"""
    cdo = bytes(ua.export_blobs[1])
    _cur, _props, shift, spans, _limit = _walk(ua, cdo, card_name)
    out = {kw: True for kw, f in KEYWORDS.items() if FIELD_NO[f] + shift in spans and cdo[spans[FIELD_NO[f] + shift][0]]}
    ha = FIELD_NO['heavyArmor'] + shift
    if ha in spans:
        v = struct.unpack_from('<i', cdo, spans[ha][0])[0]
        if v:
            out['heavy_armor'] = v
    return out


def apply(ua, card_name, want):
    """want：{'guard': False, 'fury': True, 'heavy_armor': 2, ...}，没写的关键词不动。改的是 ua 的 CDO"""
    cdo = bytes(ua.export_blobs[1])
    cur, props, shift, spans, limit = _walk(ua, cdo, card_name)
    ops, new_props = [], {pidx: z for pidx, z in props}
    for kw, val in want.items():
        if kw == 'heavy_armor':
            pidx, data = FIELD_NO['heavyArmor'] + shift, (struct.pack('<i', val) if val else None)
        else:
            pidx, data = FIELD_NO[KEYWORDS[kw]] + shift, (b'\x01' if val else None)
        if pidx - shift >= limit:
            raise KeywordError(f'底板的 {FIELDS[limit][0]} 有值，SDK 不会解析，改不了在它后面的关键词 {kw}；换一张底板')
        if pidx in spans:                          # 底板有这个值：改或删
            s, e = spans[pidx]
            ops.append((s, e, pidx, data or b''))
            if data is None:
                del new_props[pidx]
        elif data is not None:                     # 底板没有：插在前一个有值的属性后面
            before = [q for q in spans if q < pidx]
            at = spans[max(before)][1] if before else cur
            ops.append((at, at, pidx, data))
            new_props[pidx] = 0
    body = bytearray()
    prev = cur
    for s, e, _pidx, data in sorted(ops):     # 同一位置插入多个时按属性序号排
        body += cdo[prev:s] + data
        prev = e
    body += cdo[prev:]
    hdr = U.encode_uv_header(sorted(new_props.items()))
    old = current(ua, card_name)
    ua.export_blobs[1] = bytearray(hdr + bytes(body))
    # 写完重读核对：要改的变成目标值，没要求改的保持原样
    exp = dict(old)
    for kw, val in want.items():
        if val:
            exp[kw] = val if kw == 'heavy_armor' else True
        else:
            exp.pop(kw, None)
    got = current(ua, card_name)
    if got != exp:
        ua.export_blobs[1] = bytearray(cdo)
        raise KeywordError(f'改关键词后核对不上（想要 {exp}，读出 {got}），没改；换一张底板并告诉维护者')
