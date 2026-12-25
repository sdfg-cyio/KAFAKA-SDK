# -*- coding: utf-8 -*-
"""Kismet 字节码反汇编器（只读）：把卡牌蓝图里每个函数展开成可读的表达式文本。
沿用 kismet_scan 的资产解析与脚本定位，操作码布局与其 Scanner 保持一致。

用法：python -m pc.kismet_dis <uasset 文件或目录> <输出目录>
  每个资产输出一份 <名>.txt；目录模式另出 _summary.json（每张卡的调用集合）。
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kafaka.ue.kismet_scan import Asset, Walk, find_script


def short(full):
    """全名只留最后两段（类.函数），读起来短一些。"""
    parts = full.split('.')
    return '.'.join(parts[-2:]) if len(parts) > 1 else full


class Dis:
    def __init__(self, asset, code, ptr=4, name=8, vec=24):
        self.a = asset
        self.c = code
        self.pos = 0
        self.ptr = ptr
        self.name = name
        self.vec = vec
        self.calls = set()
        # 内存/磁盘尺寸差统计：指针 4->8，FName 8->12，FField 路径 变长->8
        self.n_ptr = 0
        self.n_name = 0
        self.fprop_disk = 0
        self.n_fprop = 0

    def mem_size(self, disk_len):
        """把一段磁盘字节码长度换算成内存字节码长度（需先走完这段，计数才对）。"""
        return disk_len + 4 * self.n_ptr + 4 * self.n_name - self.fprop_disk + 8 * self.n_fprop

    # ---- 基本读取 ----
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
        self.n_ptr += 1
        return self.a.pkg_name(v)

    def fprop(self):
        n = struct.unpack_from('<i', self.c, self.pos)[0]
        self.n_fprop += 1
        self.fprop_disk += 4 + 8 * n + 4
        self.pos += 4
        segs = []
        for _ in range(n):
            i, k = struct.unpack_from('<ii', self.c, self.pos)
            self.pos += 8
            segs.append(self.a.name(i, k) if 0 <= i < len(self.a.ua.names) else f'?{i}')
        self.pos += 4
        return '.'.join(segs) if segs else '?'

    def fname(self):
        i, n = struct.unpack_from('<ii', self.c, self.pos)
        self.pos += self.name
        self.n_name += 1
        if not 0 <= i < len(self.a.ua.names):
            raise Walk(f'坏名字 {i}')
        return self.a.name(i, n)

    def params(self):
        out = []
        while self.c[self.pos] != 0x16:
            out.append(self.expr())
        self.pos += 1
        return out

    def until(self, end):
        out = []
        while self.c[self.pos] != end:
            out.append(self.expr())
        self.pos += 1
        return out

    # ---- 表达式 ----
    def expr(self):
        if self.pos >= len(self.c):
            raise Walk('越界')
        at = self.pos
        op = self.u8()
        if op == 0x00:
            return 'L:' + self.fprop()
        if op == 0x48:
            return 'Lout:' + self.fprop()
        if op == 0x01:
            return 'self.' + self.fprop()
        if op == 0x02:
            return 'def.' + self.fprop()
        if op == 0x33:
            return 'propconst:' + self.fprop()
        if op == 0x6C:
            return 'sparse:' + self.fprop()
        if op == 0x04:
            return 'return ' + self.expr()
        if op == 0x06:
            return f'jump @{self.u32():x}'
        if op == 0x07:
            t = self.u32()
            return f'if not ({self.expr()}) jump @{t:x}'
        if op == 0x09:
            self.u16(); self.u8()
            return f'assert({self.expr()})'
        if op in (0x0A, 0x0B):
            return 'nothing'
        if op == 0x0C:
            return f'nothingint({self.i32()})'
        if op in (0x0F, 0x64):
            v = self.fprop()
            if op == 0x0F:
                lhs = self.expr()
                return f'{v} = {self.expr()}' if False else f'{lhs} = {self.expr()}'
            return f'frame.{v} = {self.expr()}'
        if op in (0x14, 0x43, 0x44, 0x5C, 0x5D, 0x5F, 0x60, 0x62, 0x6B):
            lhs = self.expr()
            return f'{lhs} {"=" if op in (0x14, 0x5F, 0x60) else {0x43: "=mcd", 0x44: "=dlg", 0x5C: "+=mcd", 0x5D: "-clr", 0x62: "-=mcd", 0x6B: "[]"}[op]} {self.expr()}'
        if op == 0x11:
            p = self.fprop()
            return f'bitfield({p},{self.u8()})'
        if op in (0x12, 0x19, 0x1A):
            obj = self.expr()
            self.u32()
            self.fprop()
            inner = self.expr()
            return f'{obj}.{inner}' if op != 0x1A else f'{obj}?.{inner}'
        if op == 0x13:
            c = self.pointer()
            return f'metacast<{short(c)}>({self.expr()})'
        if op in (0x15, 0x16):
            return 'end'
        if op == 0x17:
            return 'self'
        if op == 0x18:
            self.u32()
            return f'skip({self.expr()})'
        if op in (0x1B, 0x45):
            nm = self.fname()
            self.calls.add('V:' + nm)
            return f'{nm}({", ".join(self.params())})'
        if op in (0x1C, 0x46):
            f = short(self.pointer())
            self.calls.add('F:' + f)
            return f'{f}({", ".join(self.params())})'
        if op == 0x68:
            f = short(self.pointer())
            self.calls.add('M:' + f)
            return f'{f}({", ".join(self.params())})'
        if op == 0x63:
            self.pointer()
            d = self.expr()
            return f'multicast {d}({", ".join(self.params())})'
        if op == 0x1D:
            return str(self.i32())
        if op == 0x1E:
            v = struct.unpack_from('<f', self.c, self.pos)[0]
            self.pos += 4
            return repr(round(v, 4))
        if op == 0x1F:
            e = self.pos
            while self.c[e]:
                e += 1
            s = self.c[self.pos:e].decode('latin-1')
            self.pos = e + 1
            return repr(s)
        if op == 0x34:
            e = self.pos
            while self.c[e] or self.c[e + 1]:
                e += 2
            s = self.c[self.pos:e].decode('utf-16-le', 'replace')
            self.pos = e + 2
            return repr(s)
        if op == 0x20:
            return 'obj:' + short(self.pointer())
        if op in (0x21, 0x4B):
            return 'name:' + self.fname()
        if op in (0x22, 0x23):
            n = 3
            fmt = '<%dd' % n if self.vec == 24 else '<%df' % n
            v = struct.unpack_from(fmt, self.c, self.pos)
            self.pos += self.vec
            return ('rot' if op == 0x22 else 'vec') + str(tuple(round(x, 3) for x in v))
        if op == 0x2B:
            self.pos += self.vec * 3
            return 'transform'
        if op == 0x24:
            return f'byte({self.u8()})'
        if op == 0x2C:
            return str(self.u8())
        if op == 0x25:
            return '0'
        if op == 0x26:
            return '1'
        if op == 0x27:
            return 'true'
        if op == 0x28:
            return 'false'
        if op == 0x2A:
            return 'null'
        if op == 0x2D:
            return 'nullintf'
        if op == 0x29:
            t = self.u8()
            if t == 0:
                return 'text(empty)'
            if t == 1:
                a, b, c = self.expr(), self.expr(), self.expr()
                return f'text(loc ns={a} key={b} src={c})'
            if t in (2, 3):
                return f'text({self.expr()})'
            if t == 4:
                self.pointer()
                a, b = self.expr(), self.expr()
                return f'text(table {a} {b})'
            raise Walk(f'坏 TextConst {t}')
        if op == 0x2E:
            c = self.pointer()
            return f'cast<{short(c)}>({self.expr()})'
        if op in (0x52, 0x54, 0x55):
            c = self.pointer()
            return f'icast<{short(c)}>({self.expr()})'
        if op == 0x2F:
            nm = short(self.pointer())
            self.i32()
            return f'{nm}{{{", ".join(self.until(0x30))}}}'
        if op == 0x31:
            arr = self.expr()
            return f'array<{arr}>[{", ".join(self.until(0x32))}]'
        if op in (0x35, 0x36):
            v = struct.unpack_from('<q', self.c, self.pos)[0]
            self.pos += 8
            return str(v)
        if op == 0x37:
            v = struct.unpack_from('<d', self.c, self.pos)[0]
            self.pos += 8
            return repr(round(v, 4))
        if op == 0x38:
            t = self.u8()
            return f'cast{t}({self.expr()})'
        if op in (0x39, 0x3B):
            p = self.expr()
            self.i32()
            return f'{"set" if op == 0x39 else "map"}<{p}>[{", ".join(self.until(0x3A if op == 0x39 else 0x3C))}]'
        if op == 0x3D:
            self.fprop(); self.i32()
            return 'setconst[' + ', '.join(self.until(0x3E)) + ']'
        if op == 0x3F:
            self.fprop(); self.fprop(); self.i32()
            return 'mapconst[' + ', '.join(self.until(0x40)) + ']'
        if op == 0x41:
            self.pos += 12
            return 'instrument'
        if op == 0x42:
            p = self.fprop()
            return f'{self.expr()}.{p}'
        if op == 0x4C:
            return f'push_flow @{self.u32():x}'
        if op == 0x4D:
            return 'pop_flow'
        if op == 0x4E:
            return f'computed_jump({self.expr()})'
        if op == 0x4F:
            return f'pop_flow_if_not({self.expr()})'
        if op in (0x50, 0x5A, 0x5E):
            return {0x50: 'breakpoint', 0x5A: 'wire', 0x5E: 'tracepoint'}[op]
        if op == 0x51:
            return f'intf_ctx({self.expr()})'
        if op == 0x53:
            return 'end_of_script'
        if op == 0x5B:
            return f'skipoff({self.u32():x})'
        if op == 0x61:
            nm = self.fname()
            return f'bind({nm}, {self.expr()}, {self.expr()})'
        if op == 0x65:
            self.fprop(); self.i32()
            return 'arrayconst[' + ', '.join(self.until(0x66)) + ']'
        if op in (0x67, 0x6D):
            return f'op{op:02x}({self.expr()})'
        if op == 0x69:
            ncase = self.u16()
            self.u32()
            idx = self.expr()
            cases = []
            for _ in range(ncase):
                v = self.expr()
                self.u32()
                cases.append(f'{v} -> {self.expr()}')
            d = self.expr()
            return f'switch({idx}) {{{"; ".join(cases)}; default -> {d}}}'
        if op == 0x6A:
            t = self.u8()
            if t == 4:
                self.fname()
            return f'instr{t}'
        raise Walk(f'未知操作码 0x{op:02x} @0x{at:x}')

    def statements_ex(self):
        """返回 [(磁盘偏移, 内存偏移, 文本)]。内存偏移 = 解析到这条语句之前的累计换算，
        与蓝图里跳转目标、ExecuteUbergraph(入口) 使用的偏移同一套。"""
        out = []
        while self.pos < len(self.c):
            at = self.pos
            mem = self.mem_size(at)
            out.append((at, mem, self.expr()))
        return out

    def statements(self):
        out = []
        while self.pos < len(self.c):
            at = self.pos
            out.append(f'{at:04x}: {self.expr()}')
        return out


def find_script_loose(blob):
    """比 kismet_scan.find_script 宽松：不要求 磁盘尺寸 >= 内存尺寸。
    只含 FName 常量、没有 FField 路径的函数，内存尺寸反而比磁盘大；候选是否真实由调用方用尺寸公式确认。"""
    n = len(blob)
    for p in range(0, n - 9):
        s, t = struct.unpack_from('<II', blob, p)
        if 0 < t <= n - p - 8 and 0 < s <= 4 * t and blob[p + 8 + t - 1] == 0x53:
            yield p + 8, t, s


def disasm_asset(path):
    """返回 (文本行, 调用集合, 失败函数名列表)。"""
    a = Asset(path)
    lines, calls, bad = [], set(), []
    for _, fname, blob in a.function_exports():
        done = False
        for start, size, mem in find_script_loose(blob):
            code = blob[start:start + size]
            for vec in (24, 12):
                try:
                    d = Dis(a, code, vec=vec)
                    st = d.statements()
                    if d.mem_size(len(code)) != mem:
                        continue          # 尺寸公式对不上：不是真脚本起点
                    lines.append(f'== {fname}')
                    lines.extend('  ' + s for s in st)
                    calls |= d.calls
                    done = True
                    break
                except (Walk, IndexError, struct.error, KeyError):
                    continue
            if done:
                break
        if not done:
            bad.append(fname)
    return lines, calls, bad


def main():
    src, dst = sys.argv[1], sys.argv[2]
    os.makedirs(dst, exist_ok=True)
    files = []
    if os.path.isdir(src):
        for dp, _, fs in os.walk(src):
            for f in fs:
                if f.endswith('.uasset') and os.path.exists(os.path.join(dp, f[:-7] + '.uexp')):
                    files.append(os.path.join(dp, f))
    else:
        files = [src]
    summary = {}
    for p in sorted(files):
        name = os.path.basename(p)[:-7]
        try:
            lines, calls, bad = disasm_asset(p)
        except Exception as e:
            lines, calls, bad = [f'资产解析失败: {e}'], set(), ['*']
        with open(os.path.join(dst, name + '.txt'), 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines) + '\n')
            if bad:
                f.write(f'## 展开失败: {bad}\n')
        summary[name] = {'path': p, 'calls': sorted(calls), 'bad': bad, 'lines': len(lines)}
    with open(os.path.join(dst, '_summary.json'), 'w', encoding='utf-8') as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    nb = sum(1 for v in summary.values() if v['bad'])
    print(f'{len(summary)} 个资产，含展开失败 {nb} 个')


if __name__ == '__main__':
    main()
