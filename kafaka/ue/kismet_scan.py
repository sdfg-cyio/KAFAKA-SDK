# -*- coding: utf-8 -*-
"""Kismet 字节码遍历器：扫卡牌蓝图里每次函数调用传了几个实参。
用途：查“旧蓝图调用的函数在新基座里形参变了”导致的 ProcessScriptFunction 空指针闪退
（崩溃点读被调函数形参链，实参比形参多时取到空指针）。

用法：python -m pc.kismet_scan <回调卡目录> <官方蓝图目录>
  输出：回调卡里 “同一函数的实参个数与官方卡里出现过的都不同” 的调用点。
"""
import os
import struct
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kafaka.ue.ue4_uasset import UAsset


class Walk(Exception):
    pass


class Asset:
    def __init__(self, path):
        self.path = path
        self.ua = UAsset.from_file(path)
        self._full = {}

    def name(self, i, n=0):
        s = self.ua.names[i]
        return s if not n else f'{s}_{n - 1}'

    def pkg_name(self, idx):
        """FPackageIndex -> 全名（包.外层.对象）。"""
        if idx == 0:
            return ''
        if idx in self._full:
            return self._full[idx]
        if idx < 0:
            r = self.ua.imports[-idx - 1]
            nm = self.name(r[5], r[6])
            outer = self.pkg_name(r[4]) if r[4] else ''
        else:
            row = self.ua.exports[idx - 1]
            oi, on = struct.unpack_from('<ii', row, 16)
            outer_idx = struct.unpack_from('<i', row, 12)[0]
            nm = self.name(oi, on)
            outer = self.pkg_name(outer_idx) if outer_idx else ''
        full = f'{outer}.{nm}' if outer else nm
        self._full[idx] = full
        return full

    def function_exports(self):
        """返回 [(导出下标, 函数名, blob)]：类为 Function 的导出。"""
        out = []
        for i, row in enumerate(self.ua.exports):
            ci = struct.unpack_from('<i', row, 0)[0]
            if ci < 0:
                r = self.ua.imports[-ci - 1]
                if self.name(r[5], r[6]) == 'Function':
                    oi, on = struct.unpack_from('<ii', row, 16)
                    out.append((i, self.name(oi, on), bytes(self.ua.export_blobs[i])))
        return out


def find_script(blob):
    """在函数导出的 blob 里定位 (起点, 长度)：[ScriptBytecodeSize u32][ScriptStorageSize u32][脚本]，脚本以 0x53 结尾。"""
    n = len(blob)
    for p in range(0, n - 9):
        s, t = struct.unpack_from('<II', blob, p)
        # 文件里实际存的是 ScriptStorageSize（第二个）字节；第一个是内存里的字节数
        if 0 < t <= n - p - 8 and t >= s and blob[p + 8 + t - 1] == 0x53:
            yield p + 8, t


class Scanner:
    """遍历一段脚本，记录函数调用 (操作码, 被调标识, 实参个数)。"""

    def __init__(self, asset, code, ptr=4, name=8, vec=24):
        self.a = asset
        self.c = code
        self.pos = 0
        self.ptr = ptr
        self.name = name
        self.vec = vec
        self.calls = []

    def u8(self):
        v = self.c[self.pos]
        self.pos += 1
        return v

    def u16(self):
        v = struct.unpack_from('<H', self.c, self.pos)[0]
        self.pos += 2
        return v

    def u32(self):
        v = struct.unpack_from('<I', self.c, self.pos)[0]
        self.pos += 4
        return v

    def i32(self):
        v = struct.unpack_from('<i', self.c, self.pos)[0]
        self.pos += 4
        return v

    def pointer(self):
        v = struct.unpack_from('<i', self.c, self.pos)[0]
        self.pos += self.ptr
        return v

    def fprop(self):
        # FField 路径：int32 段数 + 每段 FName(8) + 所属对象 FPackageIndex(4)
        n = struct.unpack_from('<i', self.c, self.pos)[0]
        self.pos += 4 + 8 * n + 4

    def fname(self):
        i, n = struct.unpack_from('<ii', self.c, self.pos)
        self.pos += self.name
        if not 0 <= i < len(self.a.ua.names):
            raise Walk(f'坏名字 {i}')
        return self.a.name(i, n)

    def params(self):
        n = 0
        while self.c[self.pos] != 0x16:
            self.expr()
            n += 1
        self.pos += 1
        return n

    def until(self, end):
        while self.c[self.pos] != end:
            self.expr()
        self.pos += 1

    def expr(self):
        if self.pos >= len(self.c):
            raise Walk('越界')
        at = self.pos
        op = self.u8()
        if op in (0x00, 0x01, 0x02, 0x48, 0x33, 0x6C):
            self.fprop()
        elif op == 0x20:
            self.pointer()
        elif op == 0x04 or op in (0x4E, 0x4F, 0x51, 0x67, 0x6D):
            self.expr()
        elif op == 0x06 or op in (0x4C, 0x5B):
            self.u32()
        elif op == 0x07:
            self.u32(); self.expr()
        elif op == 0x09:
            self.u16(); self.u8(); self.expr()
        elif op in (0x0B, 0x0A, 0x15, 0x16, 0x17, 0x25, 0x26, 0x27, 0x28, 0x2A, 0x2D, 0x4D, 0x50, 0x5A, 0x5E):
            pass
        elif op == 0x0C:
            self.i32()
        elif op == 0x0F:
            self.fprop(); self.expr(); self.expr()
        elif op == 0x11:
            self.fprop(); self.u8()
        elif op in (0x12, 0x19, 0x1A):
            self.expr(); self.u32(); self.fprop(); self.expr()
        elif op in (0x13, 0x2E, 0x52, 0x54, 0x55):
            self.pointer(); self.expr()
        elif op in (0x14, 0x43, 0x44, 0x5C, 0x5D, 0x5F, 0x60, 0x62, 0x6B):
            self.expr(); self.expr()
        elif op == 0x18:
            self.u32(); self.expr()
        elif op in (0x1B, 0x45):
            nm = self.fname()
            n = self.params()
            self.calls.append((op, 'V:' + nm, n))
        elif op in (0x1C, 0x46):
            idx = self.pointer()
            n = self.params()
            self.calls.append((op, 'F:' + self.a.pkg_name(idx), n))
        elif op == 0x68:
            idx = self.pointer()
            n = self.params()
            self.calls.append((op, 'M:' + self.a.pkg_name(idx), n))
        elif op == 0x63:
            self.pointer(); self.expr()
            n = self.params()
            self.calls.append((op, 'D', n))
        elif op in (0x1D, 0x1E):
            self.pos += 4
        elif op == 0x1F:
            while self.c[self.pos]:
                self.pos += 1
            self.pos += 1
        elif op == 0x34:
            while self.c[self.pos] or self.c[self.pos + 1]:
                self.pos += 2
            self.pos += 2
        elif op in (0x21, 0x4B):
            self.fname()
        elif op == 0x22:
            self.pos += self.vec
        elif op == 0x23:
            self.pos += self.vec
        elif op == 0x41:
            self.pos += 12
        elif op in (0x24, 0x2C):
            self.pos += 1
        elif op == 0x29:
            t = self.u8()
            if t == 1:
                self.expr(); self.expr(); self.expr()
            elif t in (2, 3):
                self.expr()
            elif t == 4:
                self.pointer(); self.expr(); self.expr()
            elif t != 0:
                raise Walk(f'坏 TextConst {t}')
        elif op == 0x2B:
            self.pos += self.vec * 2 + self.vec
        elif op == 0x2F:
            self.pointer(); self.i32(); self.until(0x30)
        elif op == 0x31:
            self.expr(); self.until(0x32)
        elif op in (0x35, 0x36, 0x37):
            self.pos += 8
        elif op == 0x38:
            self.u8(); self.expr()
        elif op in (0x39, 0x3B):
            self.expr(); self.i32(); self.until(0x3A if op == 0x39 else 0x3C)
        elif op == 0x3D:
            self.fprop(); self.i32(); self.until(0x3E)
        elif op == 0x3F:
            self.fprop(); self.fprop(); self.i32(); self.until(0x40)
        elif op == 0x42:
            self.fprop(); self.expr()
        elif op == 0x61:
            self.fname(); self.expr(); self.expr()
        elif op == 0x64:
            self.fprop(); self.expr()
        elif op == 0x65:
            self.fprop(); self.i32(); self.until(0x66)
        elif op == 0x69:
            ncase = self.u16(); self.u32(); self.expr()
            for _ in range(ncase):
                self.expr(); self.u32(); self.expr()
            self.expr()
        elif op == 0x6A:
            t = self.u8()
            if t == 4:
                self.fname()
        else:
            raise Walk(f'未知操作码 0x{op:02x} @0x{at:x}')

    def run(self):
        while self.pos < len(self.c):
            self.expr()
            if self.c[self.pos - 1] == 0x53 and self.pos == len(self.c):
                break
        return self.calls


def scan_asset(path):
    """返回 [(函数名, 调用列表)]；定位脚本失败的函数名记入 bad。"""
    a = Asset(path)
    res, bad = [], []
    for _, fname, blob in a.function_exports():
        ok = False
        for start, size in find_script(blob):
            code = blob[start:start + size]
            for vec, ptr in ((24, 4), (12, 4)):
                try:
                    s = Scanner(a, code, ptr=ptr, vec=vec)
                    # EndOfScript 本身也当一条表达式读
                    s.run_ok = None
                    while s.pos < len(code):
                        if code[s.pos] == 0x53 and s.pos == len(code) - 1:
                            s.pos += 1
                            break
                        s.expr()
                    if s.pos == len(code):
                        res.append((fname, s.calls))
                        ok = True
                        break
                except (Walk, IndexError, struct.error):
                    continue
            if ok:
                break
        if not ok:
            bad.append(fname)
    return res, bad


def scan_dir(root):
    out = {}
    for dp, _, fs in os.walk(root):
        for f in fs:
            if f.endswith('.uasset') and os.path.exists(os.path.join(dp, f[:-7] + '.uexp')):
                p = os.path.join(dp, f)
                try:
                    out[p] = scan_asset(p)
                except Exception as e:  # 单个资产坏了不拖累全局
                    out[p] = ([], [f'资产解析失败: {e}'])
    return out


def main():
    cb_root, off_root = sys.argv[1], sys.argv[2]
    off = scan_dir(off_root)
    seen = defaultdict(set)      # 被调标识 -> {官方出现过的实参个数}
    nbad = 0
    for p, (funcs, bad) in off.items():
        nbad += len(bad)
        for _, calls in funcs:
            for op, key, n in calls:
                seen[key].add(n)
    print(f'官方蓝图 {len(off)} 个资产，{sum(len(v) for v in seen.values())} 种(函数,实参数)，遍历失败函数 {nbad}')
    cb = scan_dir(cb_root)
    total = 0
    for p, (funcs, bad) in sorted(cb.items()):
        name = os.path.basename(p)[:-7]
        if bad:
            print(f'[遍历失败] {name}: {bad[:3]}')
        for fname, calls in funcs:
            for op, key, n in calls:
                if key in seen and n not in seen[key]:
                    total += 1
                    print(f'[参数数不符] {name}.{fname}: {key} 传 {n} 个，官方只有 {sorted(seen[key])}')
    print('可疑调用点共', total)


if __name__ == '__main__':
    main()
