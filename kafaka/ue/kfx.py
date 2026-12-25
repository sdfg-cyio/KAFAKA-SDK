# -*- coding: utf-8 -*-
"""效果语言 kfx（路线 B 第三档）：在克隆卡上给某个事件（OnPlayedFromHand、OnStartOfTurn……）写新效果。

和 kcomp 的区别：
  kcomp.apply   整段重写 ubergraph，只认纯顺序的底板，只有一个入口（打出时）
  kfx           用 kprog 把新代码追加到 ubergraph 末尾，再把指定事件的入口改指过去；
                底板其余事件照旧。支持任意 cardFunction 原语（签名见 cardfn_sigs.json）、if/else、return

代码一行一条语句（也可以用 ; 隔开），# 开头是注释：
  GetLocationCardBySide(card->hq, side=enemy)     原语调用：参数按名字或按位置写，不写的用官卡最常见的写法
  DamageCard(card=$hq, amount=3)                  $名字 引用变量；输出参数自动建变量，名字=参数名，或用 ->名字 自己起
  if $targetDestroyed                              条件：$布尔变量 / not X / valid $卡 / A > B（> < >= <= == !=，整数）
      draw=1                                       kcomp 的老原语照样能用
  elif $n > 2                                      elif 和外层 if 共用一个 end
      return                                       结束这个事件
  else
      return
  end
  add $pool card_xxx / remove $pool[$i]            数组加一项 / 删掉第 i 项（从 0 数）
值的写法：self  self.cardID  self.side  enemy（对方阵营）  null  newtext  true/false  整数  小数  b:N（字节/枚举）
         "字符串"  card_xxx（卡名常量）  $变量  $变量.字段（如 $card.cardID）  $event.参数（事件自带参数，如 $event.targetCard）
         len($数组)  $数组[下标]  $数组[下标].字段
"""
import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kafaka.ue.kcomp import Comp
from kafaka.ue.kismet_dis import Dis
from kafaka.ue.kprog import Prog, RET
from kafaka.ue.proptable import parse_function

SIGS = json.load(open(os.path.join(HERE, 'cardfn_sigs.json'), encoding='utf-8'))
BCO_SIGS = json.load(open(os.path.join(HERE, 'bco_sigs.json'), encoding='utf-8'))
BCO = '/Script/kards.BaseCardObject.'
ARR = '/Script/Engine.KismetArrayLibrary'
TPL2 = json.load(open(os.path.join(HERE, 'prop_templates2.json'), encoding='utf-8'))
LEGACY = {'draw', 'gain_slot', 'lose_slot', 'kredits', 'spawn_hand', 'spawn_deck', 'spawn_field', 'give', 'discover',
          'hq_clear', 'discard_random', 'hit', 'def_add', 'def_set'}
CMP = {'>': 'Greater_IntInt', '<': 'Less_IntInt', '>=': 'GreaterEqual_IntInt', '<=': 'LessEqual_IntInt',
       '==': 'EqualEqual_IntInt', '!=': 'NotEqual_IntInt'}
MATH = '/Script/Engine.KismetMathLibrary.'


class FxError(Exception):
    pass

# ---------------- 解析（不需要底板，check 也用它） ----------------
def _split(s, sep):
    """按 sep 切分，跳过引号和括号里面的。"""
    out, cur, depth, q = [], '', 0, False
    for ch in s:
        if ch == '"':
            q = not q
        elif not q and ch == '(':
            depth += 1
        elif not q and ch == ')':
            depth -= 1
        if ch == sep and not q and depth == 0:
            out.append(cur)
            cur = ''
        else:
            cur += ch
    out.append(cur)
    return out


def _lines(code):
    for no, line in enumerate(code.splitlines(), 1):
        line = _split(line, '#')[0]
        for part in _split(line, ';'):
            part = part.strip()
            if part:
                yield no, part


CALL_RE = re.compile(r'^([A-Za-z_]\w*)\s*\((.*)\)$', re.S)
METHOD_RE = re.compile(r'^(self|\$[A-Za-z_][\w.]*)\.([A-Za-z_]\w*)\s*\((.*)\)$', re.S)
FOR_RE = re.compile(r'^for\s+\$([A-Za-z_]\w*)\s+in\s+(\$[A-Za-z_][\w.]*)$')
SET_RE = re.compile(r'^set\s+\$([A-Za-z_]\w*)\s*=\s*(.+?)(?:\s*([+-])\s*(.+))?$')
ADD_RE = re.compile(r'^add\s+\$([A-Za-z_]\w*)\s+(.+)$')
REMOVE_RE = re.compile(r'^remove\s+\$([A-Za-z_]\w*)\[(.+)\]$')
LEN_RE = re.compile(r'^len\(\s*\$([A-Za-z_]\w*)\s*\)$')
INDEX_RE = re.compile(r'^\$([A-Za-z_]\w*)\[(.+)\](?:\.([A-Za-z_][\w.]*))?$')


def _parse_call(no, text):
    m = CALL_RE.match(text)
    func, body = m.group(1), m.group(2).strip()
    if func not in SIGS:
        raise FxError(f'第 {no} 行：没有原语 {func}（原语表见 docs/原语/）')
    given = _parse_args(no, func, body, SIGS[func]['params'])
    return ('call', no, func, given)


def _parse_method(no, text):
    m = METHOD_RE.match(text)
    recv, meth, body = m.group(1), m.group(2), m.group(3).strip()
    if meth not in BCO_SIGS:
        raise FxError(f'第 {no} 行：BaseCardObject 没有方法 {meth}（方法表见 docs/原语/卡牌方法.md）')
    given = _parse_args(no, meth, body, BCO_SIGS[meth]['params'])
    return ('method', no, recv, meth, given)


def _parse_args(no, func, body, params):
    names = [p['name'] for p in params]
    given = {}
    pos = 0
    for a in (_split(body, ',') if body else []):
        a = a.strip()
        m = re.fullmatch(r'([A-Za-z_]\w*)\s*->\s*([A-Za-z_]\w*)', a)     # 输出参数->变量名
        if m:
            if m.group(1) not in names:
                raise FxError(f'第 {no} 行：{func} 没有参数 {m.group(1)}；参数有 {", ".join(names)}')
            given[m.group(1)] = '->' + m.group(2)
            continue
        k, eq, v = a.partition('=')
        if eq and re.fullmatch(r'[A-Za-z_]\w*', k.strip()) and not v.startswith('='):
            k = k.strip()
            if k not in names:
                raise FxError(f'第 {no} 行：{func} 没有参数 {k}；参数有 {", ".join(names)}')
            given[k] = v.strip()
        else:
            if pos >= len(names):
                raise FxError(f'第 {no} 行：{func} 只有 {len(names)} 个参数')
            given[names[pos]] = a
            pos += 1
    for p in params:
        v = given.get(p['name'])
        if p['dir'] == 'out':
            # 引用参数（GetRandomCard 的 cards、DestroyMultipleCards 的 ID 数组）签名里也标成输出，实际是传入：允许 $变量
            if v is not None and not (v == '_' or v.startswith('->') or v.startswith('$')):
                raise FxError(f'第 {no} 行：{func}.{p["name"]} 是输出参数，只能写 ->变量名、不写，或传入已有的 $变量（引用参数）')
        else:
            if v is not None and v.startswith('->'):
                raise FxError(f'第 {no} 行：{func}.{p["name"]} 是输入参数，不能写 ->')
            if (v is None or v == '_') and p['default'] is None:
                raise FxError(f'第 {no} 行：{func} 的参数 {p["name"]}（{p["type"]}）必须写')
    return given


def _parse_legacy(no, text):
    op, _, arg = text.partition('=')
    op = op.strip()
    vals = [int(x) if x.strip().lstrip('-').isdigit() else x.strip() for x in arg.split(',')] if arg else []
    return ('prim', no, op, vals)


def parse(code):
    """代码 -> 语句树：('call'…) ('method'…) ('prim'…) ('set'…) ('add'…) ('remove'…) ('return', no)
    ['if', no, 条件, 主体, 否则]  ['for', no, 变量, 数组, 主体]
    elif 展开成 else 里套一个 if，和外层 if 共用一个 end"""
    root = []
    stack = [(root, None, False)]  # (当前语句列表, 所属 if/for 节点, 是否 elif 生成的、要随外层一起 end)
    for no, text in _lines(code):
        head = text.split(None, 1)
        kw = head[0]
        cur = stack[-1][0]
        if kw == 'if':
            if len(head) < 2:
                raise FxError(f'第 {no} 行：if 后面要写条件')
            node = ['if', no, head[1].strip().rstrip(':'), [], []]
            cur.append(node)
            stack.append((node[3], node, False))
        elif kw == 'for':
            m = FOR_RE.match(text.rstrip(':'))
            if not m:
                raise FxError(f'第 {no} 行：for 要写成 for $变量 in $数组')
            node = ['for', no, m.group(1), m.group(2), []]
            cur.append(node)
            stack.append((node[4], node, False))
        elif kw in ('else', 'else:', 'elif'):
            top = stack[-1][1]
            if top is None or top[0] != 'if' or stack[-1][0] is not top[3]:
                raise FxError(f'第 {no} 行：{kw.rstrip(":")} 前面没有对应的 if')
            _, node, chained = stack.pop()
            stack.append((node[4], node, chained))
            if kw == 'elif':
                if len(head) < 2:
                    raise FxError(f'第 {no} 行：elif 后面要写条件')
                sub = ['if', no, head[1].strip().rstrip(':'), [], []]
                node[4].append(sub)
                stack.append((sub[3], sub, True))
        elif kw == 'end':
            if stack[-1][1] is None:
                raise FxError(f'第 {no} 行：end 前面没有对应的 if 或 for')
            while stack.pop()[2]:
                pass
        elif kw == 'return':
            cur.append(('return', no))
        elif kw == 'set':
            m = SET_RE.match(text)
            if not m:
                raise FxError(f'第 {no} 行：set 要写成 set $变量 = 值，或 set $变量 = 值 + 值（整数）')
            cur.append(('set', no, m.group(1), m.group(2), m.group(3), m.group(4)))
        elif kw == 'add':
            m = ADD_RE.match(text)
            if not m:
                raise FxError(f'第 {no} 行：add 要写成 add $数组 值')
            cur.append(('add', no, m.group(1), m.group(2).strip()))
        elif kw == 'remove':
            m = REMOVE_RE.match(text)
            if not m:
                raise FxError(f'第 {no} 行：remove 要写成 remove $数组[下标]')
            cur.append(('remove', no, m.group(1), m.group(2).strip()))
        elif METHOD_RE.match(text):
            cur.append(_parse_method(no, text))
        elif CALL_RE.match(text):
            cur.append(_parse_call(no, text))
        else:
            op = text.partition('=')[0].strip()
            if op not in LEGACY:
                raise FxError(f'第 {no} 行：看不懂「{text}」。原语调用要写成 名字(参数)，老原语有 {", ".join(sorted(LEGACY))}')
            cur.append(_parse_legacy(no, text))
    if len(stack) > 1:
        raise FxError(f'第 {stack[-1][1][1]} 行的 {stack[-1][1][0]} 没有 end')
    return root


def lint(code):
    """只查语法和原语签名，返回错误列表（空=通过）。"""
    try:
        parse(code)
        return []
    except FxError as e:
        return [str(e)]

# ---------------- 生成 ----------------
class Label:
    """跳转目标占位：装配前解析成它后面的第一条语句。"""


class Fx:
    def __init__(self, ua):
        self.ua = ua
        if not any(ua.get_export_name(i).startswith('ExecuteUbergraph_') for i in range(len(ua.exports))):
            raise FxError('底板没有任何事件（白板卡），effects 只能改写底板已有的事件；换一张底板（用 kafaka.sdk hooks 查）')
        try:
            self.p = Prog(ua)
        except AssertionError as e:
            raise FxError(f'底板的 ubergraph 改不了：{e}。换一张底板（用 kafaka.sdk hooks 查）')
        self.c = self.p.c
        self.vars = {}                   # 变量名 -> (局部变量名, 类型)
        self.p.entry_override = {}
        info = parse_function(ua, self.c.ei)
        self.base_locals = {n: t for t, n, *_ in info['props']}
        self.done = set()
        self.fresh_arrays = []
        self.ev_params = None            # 当前事件的 {参数名: 帧变量名}，add() 里设

    def event_params(self, event):
        """事件桩函数里写入的帧变量：{参数名: 帧变量名}。属性引用是 FFieldPath：[路径长 1][FName 下标][FName 数字]"""
        for ei in range(len(self.ua.exports)):
            if self.ua.get_export_name(ei) != event:
                continue
            b, names, out = bytes(self.ua.export_blobs[ei]), self.ua.names, {}
            for k in range(len(b) - 12):
                if b[k:k + 4] != b'\x01\x00\x00\x00':
                    continue
                idx, num = struct.unpack_from('<ii', b, k + 4)
                if 0 <= idx < len(names) and names[idx].startswith('K2Node_Event_') and 0 <= num < 64:
                    out.setdefault(names[idx][13:], names[idx] + (f'_{num - 1}' if num else ''))
            return out
        return None

    # ---- 事件入口 ----
    def events(self):
        """底板实现了的事件 -> ubergraph 入口偏移。"""
        out = {}
        for ei in range(len(self.ua.exports)):
            nm = self.ua.get_export_name(ei)
            if ei == self.c.ei or nm.startswith(('Default__', 'ExecuteUbergraph_')) or nm.endswith('_C'):
                continue
            b = bytes(self.ua.export_blobs[ei])
            k = b.rfind(b'\x16\x04\x0b\x53')
            # 事件函数收尾：LocalFinalFunction(0x46) ExecuteUbergraph_X(IntConst 入口) + return nothing + end
            if k >= 10 and b[k - 5] == 0x1d and b[k - 10] == 0x46:
                out[nm] = struct.unpack_from('<i', b, k - 4)[0]
        return out

    # ---- 局部变量 ----
    def _ref(self, short, cls):
        full = TPL2['refs'].get(short) or ('/Script/kards.' + short)
        return self.import_(full, cls)

    def import_(self, full, cls='Function'):
        try:
            return self.c.ensure_import(full, cls)
        except KeyError:
            # 连包都没导入（如 /Script/Engine）：补一行 Package 导入再来
            pkg = full.split('.', 1)[0]
            ua = self.ua
            ua.imports.append([ua.add_name('/Script/CoreUObject'), 0, ua.add_name('Package'), 0, 0,
                               ua.add_name(pkg), 0, 0])
            self.c.a._full.clear()
            return self.c.ensure_import(full, cls)

    def _rec(self, typ, name, role):
        c = self.c
        m = re.fullmatch(r'(\w+)(?:<(.*)>)?', typ)
        kind, inner = m.group(1), m.group(2)
        simple = {'Int': 'IntProperty', 'Bool': 'BoolProperty', 'Text': 'TextProperty', 'Str': 'StrProperty',
                  'Name': 'NameProperty'}
        def one(cls, ref=0, sub=b''):
            t = TPL2['classes'][cls].get(role) or TPL2['classes'][cls]['top']
            tail = bytearray.fromhex(t['tail'])
            if ref:
                struct.pack_into('<i', tail, 1, ref)
            return c.fname(cls) + c.fname(name) + bytes.fromhex(t['mid']) + c.fname('None') + bytes(tail) + sub
        if kind in simple:
            return one(simple[kind])
        if kind == 'Object':
            return one('ObjectProperty', self._ref(inner, 'Class'))
        if kind == 'Enum':
            return one('EnumProperty', self._ref(inner, 'Enum'), self._rec_byte(name))
        if kind == 'Array':
            return one('ArrayProperty', 0, self._rec(inner, name, 'inner'))
        raise FxError(f'不支持新建 {typ} 类型的变量')

    def _rec_byte(self, name):
        t = TPL2['classes']['ByteProperty']['inner']
        c = self.c
        return c.fname('ByteProperty') + c.fname(name) + bytes.fromhex(t['mid']) + c.fname('None') + bytes.fromhex(t['tail'])

    def new_var(self, typ, base):
        self.c.n_local += 1
        name = f'{base}_kc{self.c.n_local}'
        self.c.new_props.append(self._rec(typ, name, 'top'))
        return name

    # ---- 值 ----
    def _local_of(self, no, ref):
        """$x / $event.x / 底板原有局部变量名 -> (局部变量名, 类型或 None)"""
        if ref in self.vars:
            return self.vars[ref]
        if ref.startswith('event.'):
            # 按当前事件桩函数实际写入的帧变量取：两个事件有同名参数时，后一个会叫 K2Node_Event_X_1，
            # 直接拼 K2Node_Event_X 会读到别的事件的变量（喷火 Mk Vb 的 defenseGained 恒为 0 就是这样）
            if self.ev_params is not None:
                if ref[6:] in self.ev_params:
                    return self.ev_params[ref[6:]], None
                raise FxError(f'第 {no} 行：这个事件没有参数 {ref[6:]}；有 {", ".join(sorted(self.ev_params)) or "（无）"}')
            nm = 'K2Node_Event_' + ref[6:]
            if nm in self.base_locals:
                return nm, None
            evs = sorted(n[13:] for n in self.base_locals if n.startswith('K2Node_Event_'))
            raise FxError(f'第 {no} 行：底板事件没有参数 {ref[6:]}；有 {", ".join(evs) or "（无）"}')
        if ref in self.base_locals:
            return ref, None
        raise FxError(f'第 {no} 行：变量 ${ref} 还没有定义（输出参数才会建变量）')

    def _array_of(self, no, name):
        """$名字 必须是 SDK 知道元素类型的数组（原语输出的数组，或 add 建的数组）"""
        local, typ = self._local_of(no, name)
        if not typ or not typ.startswith('Array<'):
            raise FxError(f'第 {no} 行：${name} 不是数组（只能用原语输出的数组或 add 建的数组）')
        return local, typ

    def _prop_read(self, local, field):
        """局部变量.字段（BaseCardObject 的成员，如 cardID/side）：Context(局部变量, 跳过量, 字段路径, 读字段)"""
        c = self.c
        inner = b'\x01' + c.fprop(field, c.owner_card)
        d = Dis(c.a, inner)
        d.expr()
        return b'\x19' + c.local(local) + struct.pack('<I', d.mem_size(len(inner))) + c.fprop(field, c.owner_card) + inner

    def value(self, no, tok, typ):
        """返回 (前置语句字节, 表达式字节)。typ 是参数类型（决定整数写成 int 还是 byte）。"""
        c = self.c
        tok = tok.strip()
        if tok == 'self':
            return b'', c.SELF
        if tok.startswith('self.'):
            return b'', c.self_field(tok[5:])
        if tok == 'enemy':
            pre, side = c._opp_side()
            return pre, c.local(side)
        if tok == 'null':
            return b'', b'\x2a'
        if tok == 'newtext':
            return b'', c.local(self.new_var('Text', 'Temp_text_Variable'))
        if tok in ('true', 'false'):
            return b'', c.T if tok == 'true' else c.F
        m = LEN_RE.match(tok)
        if m:       # len($数组)：先 Array_Length 存进临时变量
            local, _t = self._array_of(no, m.group(1))
            ln = self.new_var('Int', 'CallFunc_Array_Length_ReturnValue')
            return self.let_int(ln, self._arr_call('Array_Length', [c.local(local)], c.fprop(ln, c.owner_local))), c.local(ln)
        m = INDEX_RE.match(tok)
        if m:       # $数组[下标] 或 $数组[下标].字段：先 Array_Get 取到临时变量
            local, typ = self._array_of(no, m.group(1))
            pre, ei = self.value(no, m.group(2), 'Int')
            item = self.new_var(typ[6:-1], 'CallFunc_Array_Get_Item')
            pre += self._arr_call('Array_Get', [c.local(local), ei, c.local(item)])
            return pre, (self._prop_read(item, m.group(3)) if m.group(3) else c.local(item))
        if tok.startswith('$'):
            parts = tok[1:].split('.')
            if parts[0] == 'event' and len(parts) >= 2:
                base, field = 'event.' + parts[1], '.'.join(parts[2:])
            else:
                base, field = parts[0], '.'.join(parts[1:])
            local, _t = self._local_of(no, base)
            return b'', (self._prop_read(local, field) if field else c.local(local))
        if tok.startswith('b:'):
            return b'', c.byte(int(tok[2:]))
        if re.fullmatch(r'-?\d+', tok):
            v = int(tok)
            if typ.startswith('Enum'):
                return b'', c.byte(v)
            if typ == 'Float':
                return b'', c.f(float(v))
            return b'', c.i(v)
        if re.fullmatch(r'-?\d+\.\d*', tok):
            return b'', c.f(float(tok))
        if tok.startswith('"') and tok.endswith('"') and len(tok) >= 2:
            s = tok[1:-1]
            try:
                return b'', c.string(s)
            except UnicodeEncodeError:
                return b'', b'\x34' + s.encode('utf-16-le') + b'\x00\x00'
        if re.fullmatch(r'[A-Za-z_]\w*', tok) and (typ == 'Name' or tok.startswith('card_')):
            return b'', c.name_const(tok)
        raise FxError(f'第 {no} 行：看不懂的值「{tok}」（参数类型 {typ}）')

    # ---- 语句 ----
    def gen_call(self, no, func, given):
        pre, args = self._args(no, func, SIGS[func]['params'], given)
        return pre + self.c.call(func, args)

    def gen_method(self, no, recv, meth, given):
        """BaseCardObject 的 C++ 方法：self 上直接 FinalFunction；别的卡外面包 Context（官方 IsTank 的写法）"""
        c = self.c
        pre, args = self._args(no, meth, BCO_SIGS[meth]['params'], given)
        call = b'\x1c' + struct.pack('<i', self.import_(BCO + meth)) + b''.join(args) + b'\x16'
        if recv == 'self':
            return pre + call
        p0, obj = self.value(no, recv, 'Object<BaseCardObject>')
        return pre + p0 + self._ctx(obj, call)

    def _ctx(self, obj, inner, rvalue=None):
        """Context(对象, 跳过量=内层内存长度, 返回值属性路径(空或目标变量), 内层)"""
        d = Dis(self.c.a, inner)
        d.expr()
        rv = rvalue if rvalue is not None else struct.pack('<ii', 0, 0)
        return b'\x19' + obj + struct.pack('<I', d.mem_size(len(inner))) + rv + inner

    def _args(self, no, func, params, given):
        c = self.c
        pre, args = b'', []
        for p in params:
            v = given.get(p['name'])
            if p['dir'] == 'out' and v and v.startswith('$'):
                local, _t = self._local_of(no, v[1:])      # 引用参数传入已有变量
                args.append(c.local(local))
                continue
            if p['dir'] == 'out':
                local = self.new_var(p['type'], f'CallFunc_{func}_{p["name"]}')
                var = v[2:].strip() if v and v.startswith('->') else p['name']
                self.vars[var] = (local, p['type'])
                args.append(c.local(local))
                continue
            if v is None or v == '_':
                v = p['default']
            b0, e = self.value(no, v, p['type'])
            pre += b0
            args.append(e)
        return pre, args

    # ---- 赋值、数组 ----
    def let_int(self, var, rhs):
        c = self.c
        return b'\x0f' + c.fprop(var, c.owner_local) + c.local(var) + rhs

    def _cdo(self, lib_full):
        """库类的 CDO 导入（如 /Script/Engine.Default__KismetArrayLibrary），数组函数要拿它当 Context"""
        pkg, cls = lib_full.rsplit('.', 1)
        full = f'{pkg}.Default__{cls}'
        for i in range(len(self.ua.imports)):
            if self.c.a.pkg_name(-(i + 1)) == full:
                return -(i + 1)
        self.import_(lib_full, 'Class')
        outer = self.c._find_import(pkg)
        ua = self.ua
        ua.imports.append([ua.add_name(pkg), 0, ua.add_name(cls), 0, outer, ua.add_name('Default__' + cls), 0, 0])
        self.c.a._full.clear()
        return -len(ua.imports)

    def _arr_call(self, fn, args, rvalue=None):
        inner = b'\x1c' + struct.pack('<i', self.import_(f'{ARR}.{fn}')) + b''.join(args) + b'\x16'
        return self._ctx(b'\x20' + struct.pack('<i', self._cdo(ARR)), inner, rvalue)

    def gen_set(self, no, name, a, op, b):
        c = self.c
        if name not in self.vars:
            self.vars[name] = (self.new_var('Int', f'Temp_int_{name}'), 'Int')
        local, typ = self.vars[name]
        if typ != 'Int':
            raise FxError(f'第 {no} 行：set 只能给整数变量赋值，${name} 是 {typ}')
        p1, ea = self.value(no, a, 'Int')
        if not op:
            return p1 + self.let_int(local, ea)
        p2, eb = self.value(no, b, 'Int')
        return p1 + p2 + self.let_int(local, self._math(MATH + ('Add_IntInt' if op == '+' else 'Subtract_IntInt'), [ea, eb]))

    def _let_bool(self, rhs):
        local = self.new_var('Bool', 'CallFunc_kfx_cond')
        return b'\x14' + self.c.local(local) + rhs, self.c.local(local)

    def _math(self, func_full, args):
        return b'\x68' + struct.pack('<i', self.import_(func_full)) + b''.join(args) + b'\x16'

    def cond(self, no, text):
        """条件 -> (前置语句字节, 布尔表达式字节)"""
        text = text.strip()
        for word, fn in ((' or ', 'BooleanOR'), (' and ', 'BooleanAND')):     # or 优先级最低，先拆
            if word in text:
                left, right = text.split(word, 1)
                p1, a = self.cond(no, left)
                p2, b = self.cond(no, right)
                s, out = self._let_bool(self._math(MATH + fn, [a, b]))
                return p1 + p2 + s, out
        if text.startswith('not '):
            pre, e = self.cond(no, text[4:])
            s, out = self._let_bool(self._math(MATH + 'Not_PreBool', [e]))
            return pre + s, out
        if text.startswith('valid '):
            pre, e = self.value(no, text[6:], 'Object<BaseCardObject>')
            s, out = self._let_bool(self._math('/Script/Engine.KismetSystemLibrary.IsValid', [e]))
            return pre + s, out
        m = re.fullmatch(r'(.+?)\s*(>=|<=|==|!=|>|<)\s*(.+)', text)
        if m:
            l, op, r = m.group(1).strip(), m.group(2), m.group(3).strip()
            if self._is_enum(no, l) or self._is_enum(no, r):
                # 阵营、位置这类枚举按字节比（官方 3_fallschirmjager：EqualEqual_ByteByte(卡.side, self.side)）
                if op not in ('==', '!='):
                    raise FxError(f'第 {no} 行：阵营/位置只能比 == 或 !=')
                fn = 'EqualEqual_ByteByte' if op == '==' else 'NotEqual_ByteByte'
                typ = 'Enum<?>'
            else:
                fn, typ = CMP[op], 'Int'
            p1, a = self.value(no, l, typ)
            p2, b = self.value(no, r, typ)
            s, out = self._let_bool(self._math(MATH + fn, [a, b]))
            return p1 + p2 + s, out
        return self.value(no, text, 'Bool')

    ENUM_FIELDS = {'side', 'location'}

    def _is_enum(self, no, tok):
        if tok in ('enemy', 'self.side', 'self.location') or tok.startswith('b:'):
            return True
        if tok.startswith('$'):
            parts = tok[1:].split('.')
            if parts[-1] in self.ENUM_FIELDS and len(parts) > 1:
                return True
            v = self.vars.get(parts[0])
            return bool(v and len(parts) == 1 and v[1].startswith('Enum'))
        return False

    def _snap(self):
        c = self.c
        return c.opp, dict(c.hq), dict(c.hq_id), c.last

    def _restore(self, s):
        c = self.c
        c.opp, c.hq, c.hq_id, c.last = s[0], dict(s[1]), dict(s[2]), s[3]

    def block(self, nodes):
        """语句树 -> [Stmt | Label]"""
        p, out = self.p, []
        for n in nodes:
            kind, no = n[0], n[1]
            try:
                if kind == 'call':
                    out += p.news(self.gen_call(no, n[2], n[3]))
                elif kind == 'method':
                    out += p.news(self.gen_method(no, n[2], n[3], n[4]))
                elif kind == 'set':
                    out += p.news(self.gen_set(no, *n[2:]))
                elif kind == 'add':
                    out += p.news(self.gen_add(no, n[2], n[3]))
                elif kind == 'remove':
                    out += p.news(self.gen_remove(no, n[2], n[3]))
                elif kind == 'for':
                    out += self.gen_for(no, n[2], n[3], n[4])
                elif kind == 'prim':
                    out += p.news(self.c.step((n[2], *n[3])))
                elif kind == 'return':
                    out.append(p.ret())
                elif kind == 'if':
                    pre, e = self.cond(no, n[2])
                    if pre:
                        out += p.news(pre)
                    l_else, l_end = Label(), Label()
                    out.append(p.jump_if_not(e, l_else))
                    snap = self._snap()
                    out += self.block(n[3])
                    self._restore(snap)
                    if n[4]:
                        out.append(p.jump(l_end))
                        out.append(l_else)
                        out += self.block(n[4])
                        self._restore(snap)
                        out.append(l_end)
                    else:
                        out.append(l_else)
            except FxError:
                raise
            except (AssertionError, KeyError, ValueError, TypeError) as e:
                raise FxError(f'第 {no} 行：{type(e).__name__} {e}')
        return out

    def gen_add(self, no, name, val):
        """add $数组 值：往数组末尾加一项（官方 anzac_spirit 的 Array_Add 写法）。数组不存在就新建：
        值是卡（$卡）建卡对象数组，否则建整数数组（多数 *Multiple* 原语要的是卡编号数组，写 $卡.cardID）"""
        c = self.c
        if name not in self.vars:
            v = self.vars.get(val[1:]) if val.startswith('$') and '.' not in val else None
            if v and v[1].startswith('Object'):
                elem = 'Object<BaseCardObject>'
            elif re.fullmatch(r'card_\w+', val):
                elem = 'Name'           # 卡名数组：配合 $数组[下标] 从几张牌里随机给
            else:
                elem = 'Int'
            self.vars[name] = (self.new_var(f'Array<{elem}>', f'Temp_array_{name}'), f'Array<{elem}>')
            self.fresh_arrays.append(self.vars[name][0])
        local, typ = self.vars[name]
        if not typ.startswith('Array<'):
            raise FxError(f'第 {no} 行：${name} 不是数组')
        pre, e = self.value(no, val, typ[6:-1])
        ret = self.new_var('Int', 'CallFunc_Array_Add_ReturnValue')
        return pre + self.let_int(ret, self._arr_call('Array_Add', [c.local(local), e], c.fprop(ret, c.owner_local)))

    def gen_remove(self, no, name, idx):
        """remove $数组[下标]：Array_Remove，后面的项前移（从卡池里不重复地抽）"""
        local, _t = self._array_of(no, name)
        pre, ei = self.value(no, idx, 'Int')
        return pre + self._arr_call('Array_Remove', [self.c.local(local), ei])

    def gen_for(self, no, var, arr_tok, body):
        """for $x in $数组：照官方 ForEachLoop 展开（计数器、Array_Length、Less_IntInt、Array_Get、+1、跳回）"""
        c, p = self.c, self.p
        local, typ = self._local_of(no, arr_tok[1:].split('.')[0])
        if not typ or not typ.startswith('Array<') or '.' in arr_tok[1:]:
            raise FxError(f'第 {no} 行：for 只能遍历原语输出的数组变量，{arr_tok} 不是')
        elem = typ[6:-1]
        idx = self.new_var('Int', 'Temp_int_Loop_Counter_Variable')
        ln = self.new_var('Int', 'CallFunc_Array_Length_ReturnValue')
        item = self.new_var(elem, 'CallFunc_Array_Get_Item')
        self.vars[var] = (item, elem)
        arr = c.local(local)
        l_top, l_end = Label(), Label()
        out = p.news(self.let_int(idx, c.i(0)))
        out.append(l_top)
        out += p.news(self.let_int(ln, self._arr_call('Array_Length', [arr], c.fprop(ln, c.owner_local))))
        s, cond = self._let_bool(self._math(MATH + 'Less_IntInt', [c.local(idx), c.local(ln)]))
        out += p.news(s)
        out.append(p.jump_if_not(cond, l_end))
        out += p.news(self._arr_call('Array_Get', [arr, c.local(idx), c.local(item)]))
        snap = self._snap()
        out += self.block(body)
        self._restore(snap)
        out += p.news(self.let_int(idx, self._math(MATH + 'Add_IntInt', [c.local(idx), c.i(1)])))
        out.append(p.jump(l_top))
        out.append(l_end)
        return out

    # ---- 装配 ----
    def add(self, event, code, mode='replace', *, added=False):
        """给 event 写新效果。mode: replace=原效果不再执行；before=先执行新效果，再接着执行原效果。"""
        if event in self.done:
            raise FxError(f'{event} 写了两次')
        evs = self.events()
        if event not in evs:
            raise FxError(f'底板没有事件 {event}，只能用它有的：{", ".join(sorted(evs)) or "（无）"}')
        if mode not in ('replace', 'before'):
            raise FxError(f'mode 只能是 replace 或 before，不是 {mode}')
        entry = evs[event]
        if added and mode != 'replace':
            raise FxError(f'{event} 是新增事件，没有可沿用的原效果，请用 replace')
        if not added and entry not in self.p.by_old:
            raise FxError(f'{event} 的入口 {entry} 不在语句起点上，底板结构不认识')
        self.fresh_arrays = []
        self.ev_params = self.event_params(event)
        items = self.block(parse(code))
        # ubergraph 的局部变量存在持久帧里，上次触发留下的值还在：add 建的数组每次进事件先清空（官方同样先 Array_Clear）
        clears = []
        for arr in self.fresh_arrays:
            clears += self.p.news(self._arr_call('Array_Clear', [self.c.local(arr)]))
        items = clears + items
        items.append(self.p.ret() if mode == 'replace' else self.p.jump(self.p.by_old[entry]))
        # 解析 Label：指向它后面的第一条语句（末尾一定是 return/jump，不会悬空）
        stmts = []
        pending = []
        for it in items:
            if isinstance(it, Label):
                pending.append(it)
                continue
            for lb in pending:
                lb.stmt = it
            pending = []
            stmts.append(it)
        for s in stmts:
            if isinstance(s.target, Label):
                s.target = s.target.stmt
        # 放在 end_of_script 前面，避免前一段代码顺序落进来
        st = self.p.stmts
        at = len(st) - 1 if st[-1].op == 0x53 else len(st)
        st[at:at] = stmts
        self.p.entry_override[entry] = stmts[0]
        self.done.add(event)

    def apply(self):
        return self.p.apply()


def apply(ua, effects, *, added=()):
    """effects: {事件名: 代码字符串 或 {'code': …, 'mode': 'replace'|'before'}}"""
    fx = Fx(ua)
    for ev, spec in effects.items():
        if isinstance(spec, str):
            fx.add(ev, spec, added=ev in added)
        else:
            fx.add(ev, spec.get('code', ''), spec.get('mode', 'replace'), added=ev in added)
    return fx.apply()


def describe(ua):
    """底板能写哪些事件、能不能用 kfx。返回 (能否, 说明, {事件: 入口})"""
    try:
        fx = Fx(ua)
    except FxError as e:
        return False, str(e), {}
    return True, '', fx.events()
