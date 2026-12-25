# -*- coding: utf-8 -*-
"""卡牌蓝图 Ubergraph 字节码的结构化改写（试验用）。
已有的 _apply_bytecode_patch 只做等长原地改字节；这里补“改变长度”的编辑：
  - set_draw_count / set_int_const：改数值常量（同长）
  - duplicate_effect：把效果语句再复制一份插在 return 之前（变长，需同步两个尺寸字段）
尺寸规则：函数导出里脚本前有 [ScriptBytecodeSize 内存尺寸 u32][ScriptStorageSize 磁盘尺寸 u32]，
内存尺寸 = 磁盘尺寸 + 4×指针数 + 4×FName 数 − FField 路径磁盘字节 + 8×FField 数（已在 471 个函数上核对）。
跳转目标/入口偏移都是内存偏移；本模块只在最后一条 return 之前插入，不影响任何已有偏移。
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kafaka.ue.kismet_dis import Dis
from kafaka.ue.kismet_scan import find_script

RET_TAIL = b'\x04\x0b\x53'   # return nothing + EndOfScript


class _Ctx:
    pass


def _ubergraph(ua):
    """返回 (导出下标, blob, 脚本起点, 磁盘长度)；要求恰好一个 ExecuteUbergraph_*。"""
    hits = []
    for ei in range(len(ua.exports)):
        if ua.get_export_name(ei).startswith('ExecuteUbergraph_'):
            blob = ua.export_blobs[ei]
            for st, sz in find_script(bytes(blob)):
                hits.append((ei, blob, st, sz))
                break
    assert len(hits) == 1, f'ExecuteUbergraph 个数 {len(hits)}'
    return hits[0]


def _first_statement_bounds(ua, code):
    """用反汇编器切出语句边界：返回 [(起点, 终点)] 与 Dis 对象（已走完整段）。"""
    from kafaka.ue.kismet_scan import Asset
    a = Asset.__new__(Asset)
    a.path = ''
    a.ua = ua
    a._full = {}
    d = Dis(a, code)
    bounds = []
    while d.pos < len(code):
        at = d.pos
        d.expr()
        bounds.append((at, d.pos))
    return bounds, d, a


def set_int_const(ua, old, new, ctx_after=b''):
    """把脚本里唯一一处 IntConst(old)（后面紧跟 ctx_after 以保证唯一）改成 new，同长。"""
    ei, blob, st, sz = _ubergraph(ua)
    pat = b'\x1d' + struct.pack('<i', old) + ctx_after
    sc = bytes(blob[st:st + sz])
    assert sc.count(pat) == 1, f'IntConst({old}) 出现 {sc.count(pat)} 次'
    at = st + sc.find(pat) + 1
    blob[at:at + 4] = struct.pack('<i', new)
    ua.export_blobs[ei] = blob


def duplicate_effect(ua, times=1):
    """把第一条语句之后、return 之前的全部语句再复制 times 份，插在 return 之前。"""
    ei, blob, st, sz = _ubergraph(ua)
    code = bytes(blob[st:st + sz])
    assert code.endswith(RET_TAIL), '末尾不是 return nothing + EndOfScript'
    bounds, d, a = _first_statement_bounds(ua, code)
    # 第 0 条是 computed_jump(EntryPoint)，最后两条是 return 与 end_of_script
    assert code[bounds[0][0]] == 0x4E
    body_start, body_end = bounds[1][0], bounds[-2][0]
    assert body_start < body_end, '没有可复制的效果语句'
    body = code[body_start:body_end]
    # 复制片段的内存尺寸：单独再走一遍这段，统计指针/FName/FField 个数
    d2 = Dis(a, body)
    while d2.pos < len(body):
        d2.expr()
    mem_add = d2.mem_size(len(body)) * times
    disk_add = len(body) * times
    sbc, ssz = struct.unpack_from('<II', blob, st - 8)
    assert ssz == sz and d.mem_size(sz) == sbc, '尺寸公式与实际不符，拒绝改写'
    new_code = code[:body_end] + body * times + code[body_end:]
    blob[st - 8:st + sz] = struct.pack('<II', sbc + mem_add, ssz + disk_add) + new_code
    ua.export_blobs[ei] = blob
    return mem_add, disk_add


def apply(ua, kind):
    """供 _apply_bytecode_patch 分发：kind 形如 'exp:draw_to:6'、'exp:dup:1'。"""
    parts = kind.split(':')
    assert parts[0] == 'exp'
    if parts[1] == 'draw_to':
        # DrawCardsFromDeckBySide 的张数：IntConst(old) 后面紧跟两个 False(0x28)
        new = int(parts[2])
        ei, blob, st, sz = _ubergraph(ua)
        sc = bytes(blob[st:st + sz])
        olds = [struct.unpack_from('<i', sc, i + 1)[0] for i in range(len(sc) - 7)
                if sc[i] == 0x1D and sc[i + 5:i + 7] == b'\x28\x28']
        assert len(olds) == 1, f'抽牌张数常量个数 {len(olds)}'
        set_int_const(ua, olds[0], new, b'\x28\x28')
    elif parts[1] == 'dup':
        duplicate_effect(ua, int(parts[2]))
    else:
        raise ValueError(kind)
