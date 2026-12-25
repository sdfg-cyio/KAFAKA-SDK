# -*- coding: utf-8 -*-
"""函数导出头部的属性表解析（只读验证用，后续用于给 ExecuteUbergraph 新增局部变量）。

布局（已在 fix_on_played_from_hand_params 里用过）：
  [前缀 6 或 13 字节][SuperStruct i32][子对象数 i32][属性数 i32][属性记录 × N][脚本大小 u32][存储大小 u32]…
属性记录 = 类型 FName(8) + FField(名字 FName 8, 对象标志 4) + FProperty 公共部分
  (ArrayDim 4, ElementSize 4, PropertyFlags 8, RepIndex 2, RepNotifyFunc FName 8, 复制条件 1) + 类型专有部分。
用法: python -X utf8 -m pc.proptable <uasset 目录>   # 统计能否对齐到脚本起点
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kafaka.ue.ue4_uasset import UAsset

COMMON = 8 + 4 + 4 + 4 + 8 + 2 + 8 + 1   # FField 名字+标志 之后到类型专有部分前 = 39


class PropErr(Exception):
    pass


def parse_prop(ua, blob, p):
    """解析一条属性记录，返回 (类型名, 属性名, 起点, 终点, 子属性记录列表)。p 指向类型 FName。"""
    start = p
    ti, tn = struct.unpack_from('<ii', blob, p)
    if not (0 <= ti < len(ua.names)):
        raise PropErr(f'类型名下标非法 @{p}')
    t = ua.names[ti]
    ni, nn = struct.unpack_from('<ii', blob, p + 8)
    if not (0 <= ni < len(ua.names)):
        raise PropErr(f'属性名下标非法 @{p}')
    name = ua.names[ni] if nn == 0 else f'{ua.names[ni]}_{nn - 1}'
    q = p + 16 + 4 + COMMON - 8 - 4 + 4   # 跳过 类型8+名字8+标志4，再接公共部分
    # 公共部分起点：类型(8)+名字(8)+对象标志(4) = 20；公共部分长度 4+4+8+2+8+1 = 27
    q = p + 20 + 27
    subs = []
    if t in ('ObjectProperty', 'WeakObjectProperty', 'LazyObjectProperty', 'InterfaceProperty'):
        q += 4
    elif t in ('ClassProperty', 'SoftClassProperty'):
        q += 8
    elif t == 'SoftObjectProperty':
        q += 4
    elif t == 'StructProperty':
        q += 4
    elif t == 'BoolProperty':
        q += 6
    elif t == 'ByteProperty':
        q += 4
    elif t == 'EnumProperty':
        q += 4
        s = parse_prop(ua, blob, q)   # 底层数值属性
        subs.append(s)
        q = s[3]
    elif t in ('IntProperty', 'FloatProperty', 'NameProperty', 'StrProperty', 'TextProperty',
               'Int64Property', 'UInt32Property', 'DoubleProperty', 'UInt64Property', 'Int16Property',
               'UInt16Property', 'Int8Property'):
        pass
    elif t in ('ArrayProperty', 'SetProperty'):
        s = parse_prop(ua, blob, q)
        subs.append(s)
        q = s[3]
    elif t == 'MapProperty':
        s1 = parse_prop(ua, blob, q)
        s2 = parse_prop(ua, blob, s1[3])
        subs += [s1, s2]
        q = s2[3]
    elif t in ('MulticastInlineDelegateProperty', 'MulticastSparseDelegateProperty', 'DelegateProperty'):
        q += 4
    else:
        raise PropErr(f'未知属性类型 {t}')
    return (t, name, start, q, subs)


def parse_function(ua, ei):
    """解析函数导出头部，返回 dict(pre, nprops, props, script_hdr)；对不齐则抛 PropErr。"""
    blob = bytes(ua.export_blobs[ei])
    last = None
    for pre in (6, 13):
        try:
            if pre + 12 > len(blob):
                continue
            n = struct.unpack_from('<i', blob, pre + 8)[0]
            if not (0 <= n < 400):
                continue
            q = pre + 12
            props = []
            for _ in range(n):
                r = parse_prop(ua, blob, q)
                props.append(r)
                q = r[3]
            if q + 8 > len(blob):
                continue
            sbc, ssz = struct.unpack_from('<II', blob, q)
            if ssz >= sbc > 0 and q + 8 + ssz <= len(blob) and blob[q + 8 + ssz - 1] == 0x53:
                return {'pre': pre, 'n': n, 'props': props, 'hdr': q, 'count_at': pre + 8}
        except (PropErr, struct.error) as e:
            last = e
    raise PropErr(f'对不齐 {last}')


def main(root):
    ok = bad = 0
    types = {}
    errs = {}
    for dp, _, fs in os.walk(root):
        for f in fs:
            if not f.endswith('.uasset'):
                continue
            try:
                ua = UAsset.from_file(os.path.join(dp, f))
            except Exception:
                continue
            for ei in range(len(ua.exports)):
                if not ua.get_export_name(ei).startswith('ExecuteUbergraph_'):
                    continue
                try:
                    r = parse_function(ua, ei)
                    ok += 1
                    for pr in r['props']:
                        types[pr[0]] = types.get(pr[0], 0) + 1
                except PropErr as e:
                    bad += 1
                    errs[str(e)[:40]] = errs.get(str(e)[:40], 0) + 1
    print('ubergraph 对齐成功', ok, '失败', bad)
    print(sorted(types.items(), key=lambda kv: -kv[1]))
    print(sorted(errs.items(), key=lambda kv: -kv[1])[:8])


if __name__ == '__main__':
    main(sys.argv[1])
