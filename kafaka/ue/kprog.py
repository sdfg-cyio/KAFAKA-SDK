# -*- coding: utf-8 -*-
"""可重定位的字节码程序（路线 B 的汇编层）。

把克隆卡的 ExecuteUbergraph 拆成“语句块”，块之间的跳转（Jump / JumpIfNot / PushExecutionFlow）
不再记偏移而是记目标语句块，这样可以在任意位置插入、替换、删除语句，保存时重新计算每块的内存偏移，
回填所有跳转目标，并把事件函数里 ExecuteUbergraph(入口偏移) 的入口常量改到新位置。

用法见 pc/diy_logic.py。限制：只认 Jump(0x06)/JumpIfNot(0x07)/PushExecutionFlow(0x4C) 三种带目标的指令，
遇到 Switch(0x31) 等其它带偏移的指令直接断言失败。
"""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kafaka.ue.kcomp import Comp
from kafaka.ue.kismet_dis import Dis, find_script_loose
from kafaka.ue.proptable import parse_function

JUMP, JNOT, PUSH = 0x06, 0x07, 0x4C
RET = b'\x04\x0b'          # Return nothing
END = b'\x53'              # EndOfScript


class Stmt:
    __slots__ = ('raw', 'target', 'text', 'old_mem', 'new_mem', 'tag')

    def __init__(self, raw, target=None, text='', old_mem=None, tag=None):
        self.raw = bytearray(raw)
        self.target = target          # 跳转目标：Stmt
        self.text = text
        self.old_mem = old_mem
        self.new_mem = None
        self.tag = tag                # 自己取的标签，方便按名字找

    @property
    def op(self):
        return self.raw[0]


class Prog:
    def __init__(self, ua, name=None):
        """name 为 None 时编辑 ExecuteUbergraph_*，否则编辑同名函数（如 CanPlayFromHand）。"""
        self.ua = ua
        self.c = Comp(ua)             # 借它的编码器、局部变量和 import 管理
        self.ei = self.c.ei
        if name:
            eis = [i for i in range(len(ua.exports)) if ua.get_export_name(i) == name]
            assert len(eis) == 1, f'找不到函数 {name}'
            self.ei = eis[0]
        blob = bytes(ua.export_blobs[self.ei])
        info = parse_function(ua, self.ei)
        self.hdr, self.count_at = info['hdr'], info['count_at']
        self.sbc, ssz = struct.unpack_from('<II', blob, self.hdr)
        st = self.hdr + 8
        self.code = bytes(blob[st:st + ssz])
        assert self.code.endswith(b'\x04\x0b\x53'), '脚本没有以 return+end 结尾'
        self.head_blob = bytes(blob[:self.hdr])
        self.tail_blob = bytes(blob[st + ssz:])
        self.stmts = []
        self._parse()

    # ---- 解析 ----
    def _parse(self):
        d = Dis(self.c.a, self.code)
        raw = []
        while d.pos < len(self.code):
            at = d.pos
            mem = d.mem_size(at)
            text = d.expr()
            raw.append((at, d.pos, mem, text))
        assert d.mem_size(len(self.code)) == self.sbc, '尺寸公式与原脚本不符'
        by_mem = {}
        for at, end, mem, text in raw:
            s = Stmt(self.code[at:end], None, text, mem)
            by_mem[mem] = s
            self.stmts.append(s)
        # 脚本末尾（end_of_script 之后）的偏移也可能被跳到，映射到最后一条
        for s in self.stmts:
            if s.op in (JUMP, JNOT, PUSH):
                t = struct.unpack_from('<I', s.raw, 1)[0]
                assert t in by_mem, f'跳转目标 0x{t:x} 不是语句起点'
                s.target = by_mem[t]
            else:
                # 0x31 是 MakeArray（EX_SetArray），里面没有偏移，可以挪；SwitchValue（0x69）内含绝对偏移，挪了会坏
                assert 'switch(' not in s.text, f'含 SwitchValue（内含绝对偏移），不支持：{s.text[:80]}'
        self.by_old = by_mem
        self._gone = {}                       # 被删语句的旧偏移 -> 接替它的语句（事件入口可能正是被删的那句）
        heads = [s for s in self.stmts if s.op == 0x4E]
        self.head = heads[0] if heads else None      # 普通函数（如 CanPlayFromHand）没有 computed_jump

    # ---- 查找 ----
    def idx(self, sub, nth=0):
        """按反汇编文本里的子串找语句下标（第 nth 个匹配）。"""
        hits = [i for i, s in enumerate(self.stmts) if sub in s.text]
        assert len(hits) > nth, f'找不到语句：{sub}（命中 {len(hits)} 条）'
        return hits[nth]

    def stmt(self, sub, nth=0):
        return self.stmts[self.idx(sub, nth)]

    def at_old(self, mem):
        return self.by_old[mem]

    # ---- 编辑 ----
    def new(self, raw, tag=None):
        return Stmt(raw, None, '<new>', None, tag)

    def news(self, raw, tag=None):
        """一段字节里可能含多条语句（如 p_hit 先取总部再伤害），按语句拆成 Stmt 列表。"""
        raw = bytes(raw)
        d = Dis(self.c.a, raw)
        out = []
        while d.pos < len(raw):
            at = d.pos
            d.expr()
            out.append(self.new(raw[at:d.pos], tag))
        return out

    def insert_before(self, ref, items):
        i = self.stmts.index(ref) if isinstance(ref, Stmt) else ref
        self.stmts[i:i] = items
        return items

    def insert_after(self, ref, items):
        i = (self.stmts.index(ref) if isinstance(ref, Stmt) else ref) + 1
        self.stmts[i:i] = items
        return items

    def replace(self, ref, items):
        """替换一条语句；指向旧语句的跳转自动改指向替换序列的第一条。"""
        old = ref if isinstance(ref, Stmt) else self.stmts[ref]
        i = self.stmts.index(old)
        self.stmts[i:i + 1] = items
        for s in self.stmts:
            if s.target is old:
                s.target = items[0]
        for k, v in self._gone.items():
            if v is old:
                self._gone[k] = items[0]
        if old.old_mem is not None and old not in items:
            self._gone[old.old_mem] = items[0]       # 事件入口同样跟到替换序列的第一条
        return items

    def delete(self, ref):
        """删除一条语句；指向它的跳转改指向后一条。"""
        old = ref if isinstance(ref, Stmt) else self.stmts[ref]
        i = self.stmts.index(old)
        nxt = self.stmts[i + 1]
        del self.stmts[i]
        for s in self.stmts:
            if s.target is old:
                s.target = nxt
        # 事件入口落在被删语句上时，入口改到后一条（否则入口常量不变、落进别的语句中间）
        for k, v in self._gone.items():
            if v is old:
                self._gone[k] = nxt
        if old.old_mem is not None:
            self._gone[old.old_mem] = nxt

    def jump(self, target, tag=None):
        s = self.new(struct.pack('<BI', JUMP, 0), tag)
        s.target = target
        return s

    def jump_if_not(self, cond_bytes, target, tag=None):
        s = self.new(struct.pack('<BI', JNOT, 0) + cond_bytes, tag)
        s.target = target
        return s

    def ret(self, tag=None):
        return self.new(RET, tag)

    # ---- 装配 ----
    def _mem_of(self, raw):
        d = Dis(self.c.a, bytes(raw))
        d.expr()
        assert d.pos == len(raw), f'语句块不是一条完整语句：{bytes(raw).hex()}'
        return d.mem_size(len(raw))

    def assemble(self):
        # 保证末尾是 return；end_of_script 单独追加
        assert self.stmts[-1].raw[:2] == RET or self.stmts[-1].op == 0x53
        m = 0
        for s in self.stmts:
            s.new_mem = m
            m += self._mem_of(s.raw)
        total = m
        code = b''
        for s in self.stmts:
            if s.target is not None:
                struct.pack_into('<I', s.raw, 1, s.target.new_mem)
            code += bytes(s.raw)
        return code, total

    def _retarget_events(self):
        """事件函数里 ExecuteUbergraph(入口) 的整数常量改成入口语句的新偏移。"""
        ua = self.ua
        mapping = {s.old_mem: s.new_mem for s in self.stmts if s.old_mem is not None and s.old_mem != s.new_mem}
        for old, s in self._gone.items():
            if old not in mapping and old != s.new_mem:
                mapping[old] = s.new_mem
        # 显式改道：事件入口改到指定语句（kfx 把新效果放在脚本末尾，入口要指过去），优先于上面两种
        for old, s in getattr(self, 'entry_override', {}).items():
            mapping[old] = s.new_mem
        if not mapping:
            return 0
        n = 0
        for ei in range(len(ua.exports)):
            if ei == self.ei:
                continue
            blob = bytearray(ua.export_blobs[ei])
            try:
                info = parse_function(ua, ei)
                hdr = info['hdr']
                sbc, ssz = struct.unpack_from('<II', blob, hdr)
                start = hdr + 8
            except Exception:
                # 属性表解析失败的事件函数（如 gunboat_run 的 OnCreateCard）不能跳过，
                # 否则入口常量停在旧偏移、运行时跳进指令中间崩溃；退回整段扫描，下面仍要求 04 0b 53 收尾
                if ua.get_export_name(ei).startswith('Default__') or ua.get_export_name(ei).endswith('_C'):
                    continue
                start, ssz = 0, len(blob)
            code = bytes(blob[start:start + ssz])
            changed = False
            for old, new in mapping.items():
                pat = b'\x1d' + struct.pack('<i', old) + b'\x16'
                pos = code.find(pat)
                # 只认“调用 ubergraph 的收尾”：整数常量后紧跟 04 0b 53
                if pos != -1 and code[pos + 6:pos + 9] == b'\x04\x0b\x53':
                    blob[start + pos + 1:start + pos + 5] = struct.pack('<i', new)
                    changed = True
                    n += 1
                    break                     # 每个事件函数只有一个入口，避免新旧偏移撞车后被二次替换
            if changed:
                ua.export_blobs[ei] = blob
        return n

    def apply(self):
        code, total = self.assemble()
        if code[-1:] != END:
            code += END
        props = b''.join(self.c.new_props)
        out = bytearray(self.head_blob) + props + struct.pack('<II', total, len(code)) + code + self.tail_blob
        n0 = struct.unpack_from('<i', out, self.count_at)[0]
        struct.pack_into('<i', out, self.count_at, n0 + len(self.c.new_props))
        self.ua.export_blobs[self.ei] = out
        if self.ei != self.c.ei:
            return total, len(code), 0        # 改的是 CanPlayFromHand 这类普通函数：事件入口指的是 ubergraph，不能按它的偏移改
        n = self._retarget_events()
        return total, len(code), n

    def dump(self):
        for s in self.stmts:
            t = f'  -> {s.target.new_mem if s.target.new_mem is not None else "?"}' if s.target else ''
            print(f'{s.new_mem if s.new_mem is not None else (s.old_mem if s.old_mem is not None else "新")!s:>5}  {s.text}{t}')
