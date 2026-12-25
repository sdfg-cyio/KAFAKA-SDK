# -*- coding: utf-8 -*-
"""效果编译器（路线 B）：在克隆的官方事件卡里，把 ExecuteUbergraph 的效果段整段重写成指定的原语序列。

输入一串步骤，如  [('draw', 2), ('gain_slot',), ('spawn_hand', 'card_event_production')]
做三件事：
  1. 按原语签名表生成语句字节码（Context + LocalVirtualFunction），形参取值参照官方卡的实际写法
  2. 给函数属性表追加所需的局部变量（输出参数；属性记录模板见 prop_templates.json）
  3. 重算脚本的内存/磁盘尺寸（公式见 bytecode_edit，已在 471 个函数上核对）
限制（当前版本）：底板卡的 ubergraph 必须是 computed_jump + 顺序语句 + return，不含跳转/分支；
  只处理顺序效果，条件/遍历/目标选择留给后续模板。
"""
import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..'))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from kafaka.ue.kismet_dis import Dis
from kafaka.ue.kismet_scan import Asset, find_script
from kafaka.ue.proptable import parse_function

RET_TAIL = b'\x04\x0b\x53'
TEMPLATES = json.load(open(os.path.join(HERE, 'prop_templates.json'), encoding='utf-8'))


class Comp:
    def __init__(self, ua):
        self.ua = ua
        a = Asset.__new__(Asset)
        a.path = ''
        a.ua = ua
        a._full = {}
        self.a = a
        eis = [i for i in range(len(ua.exports)) if ua.get_export_name(i).startswith('ExecuteUbergraph_')]
        assert len(eis) == 1
        self.ei = eis[0]
        self.owner_local = self.ei + 1          # 局部变量路径的 owner：ubergraph 的导出包索引
        self.owner_card = self._find_import('/Script/kards.BaseCardObject')
        self.new_props = []                     # 待追加的属性记录字节
        self.used = set()
        self.n_local = 0
        self.opp = None                         # 对方阵营局部变量名（GetOppositeSide 的输出）
        self.hq = {}                            # 'self'/'enemy' -> 总部卡局部变量名
        self.hq_id = {}                         # 'self'/'enemy' -> 总部卡编号局部变量名（GetLocationCardBySide 的第二个输出）
        self.last = None                        # 上一条 spawn_hand/spawn_field 生成的卡编号局部变量名（give 用）

    # ---- 名字/路径 ----
    def _find_import(self, full):
        for i in range(len(self.ua.imports)):
            if self.a.pkg_name(-(i + 1)) == full:
                return -(i + 1)
        raise KeyError(full)

    def fname(self, s, num=0):
        # FName 结尾的 _数字 是序号：Temp_int_Array_Index_Variable_2 存成「基名 Temp_int_Array_Index_Variable + 序号 3」。
        # 整串当基名写会指向一个不存在的属性（读写都落空），引用底板里带序号的局部变量时尤其要拆
        if not num:
            import re
            m = re.match(r'^(.*)_(0|[1-9]\d*)$', s)
            if m:
                return struct.pack('<ii', self.ua.add_name(m.group(1)), int(m.group(2)) + 1)
        return struct.pack('<ii', self.ua.add_name(s), num)

    def fprop(self, name, owner):
        return struct.pack('<i', 1) + self.fname(name) + struct.pack('<i', owner)

    # ---- 表达式编码（磁盘格式） ----
    def self_field(self, name):
        return b'\x01' + self.fprop(name, self._field_owner(name))

    def _field_owner(self, name):
        """成员变量属性路径的 owner。继承自 BaseCardObject 的（cardID/side…）是导入，
        蓝图自己声明的（tmpCard/tempCard/possibleOrders…）是本类导出（包索引 1）。
        按底板现有字节码里同名路径的 owner 认；底板里没出现过的按继承成员处理。"""
        cache = self.__dict__.setdefault('_owners', {})
        if name in cache:
            return cache[name]
        idx = self.ua.find_name(name)
        owner = self.owner_card
        if idx != -1:
            pat = struct.pack('<iii', 1, idx, 0)
            seen = {}
            for blob in self.ua.export_blobs:
                b = bytes(blob)
                i = b.find(pat)
                while i != -1:
                    o = struct.unpack_from('<i', b, i + 12)[0]
                    if o in (1, self.owner_card):
                        seen[o] = seen.get(o, 0) + 1
                    i = b.find(pat, i + 1)
            if seen:
                owner = max(seen, key=seen.get)
        cache[name] = owner
        return owner

    def local(self, name):
        return b'\x00' + self.fprop(name, self.owner_local)

    @staticmethod
    def i(v):
        return b'\x1d' + struct.pack('<i', v)

    @staticmethod
    def f(v):
        return b'\x1e' + struct.pack('<f', v)

    T = b'\x27'
    F = b'\x28'
    SELF = b'\x17'

    @staticmethod
    def byte(v):
        return b'\x24' + bytes([v])

    def name_const(self, s):
        # UE 的 FName 把结尾的 _数字 拆成「基名 + 序号+1」（如 card_unit_t_34 -> card_unit_t #35）。
        # 整串当基名写会指向另一个名字，游戏里就查不到这张卡（表现为 0 费 0/0 的空白卡）
        import re
        m = re.match(r'^(.*)_(0|[1-9]\d*)$', s)
        if m:
            return b'\x21' + self.fname(m.group(1), int(m.group(2)) + 1)
        return b'\x21' + self.fname(s)

    @staticmethod
    def string(s):
        return b'\x1f' + s.encode('latin-1') + b'\x00'

    # ---- 局部变量 ----
    def new_local(self, kind, base):
        """追加一个局部变量属性记录并返回它的名字。kind: IntProperty/BoolProperty/TextProperty/ArrayProperty<Int>"""
        self.n_local += 1
        name = f'{base}_kc{self.n_local}'
        tpl = TEMPLATES[kind]
        ptype = kind.split('<')[0]
        none = self.fname('None')
        rec = (self.fname(ptype) + self.fname(name) + bytes.fromhex(tpl['mid']) + none + bytes.fromhex(tpl['tail']))
        if tpl['inner']:
            it = tpl['inner']
            rec += (self.fname(it['type']) + self.fname(name) + bytes.fromhex(it['mid']) + none + bytes.fromhex(it['tail']))
        self.new_props.append(rec)
        return name

    def new_object_local(self, base):
        """ObjectProperty（类 = BaseCardObject）局部变量，如 GetLocationCardBySide 的输出卡牌。"""
        self.n_local += 1
        name = f'{base}_kc{self.n_local}'
        none = self.fname('None')
        mid = bytes.fromhex('01000000010000000800000000000000000000000000')
        self.new_props.append(self.fname('ObjectProperty') + self.fname(name) + mid + none + b'\x00'
                              + struct.pack('<i', self.owner_card))
        return name

    def new_side_local(self, base):
        """EnumProperty(ESideEnum, 底层 ByteProperty) 局部变量，如 GetOppositeSide 的输出。"""
        self.n_local += 1
        name = f'{base}_kc{self.n_local}'
        none = self.fname('None')
        mid = bytes.fromhex('01000000010000000100000000000000000000000000')
        enum_idx = self.ensure_import('/Script/kards.ESideEnum', cls='Enum')
        self.new_props.append(self.fname('EnumProperty') + self.fname(name) + mid + none + b'\x00'
                              + struct.pack('<i', enum_idx)
                              + self.fname('ByteProperty') + self.fname(name) + mid + none + b'\x00'
                              + struct.pack('<i', 0))
        return name

    # ---- import ----
    def ensure_import(self, full, cls='Function'):
        """返回 full 对应的 import 包索引；没有就追加一行（保存时整个导入表会重写）。"""
        for i in range(len(self.ua.imports)):
            if self.a.pkg_name(-(i + 1)) == full:
                return -(i + 1)
        outer_full, _, leaf = full.rpartition('.')
        try:
            outer = self._find_import(outer_full)
        except KeyError:
            if '.' not in outer_full:
                raise
            # 类本身还没被导入（如 KismetSystemLibrary）：先补类的导入，它的外层是 /Script/Engine 之类的包
            outer = self.ensure_import(outer_full, cls='Class')
        row = [self.ua.add_name('/Script/CoreUObject'), 0, self.ua.add_name(cls), 0, outer,
               self.ua.add_name(leaf), 0, 0]
        self.ua.imports.append(row)
        self.a._full.clear()
        return -len(self.ua.imports)

    # ---- 调用语句 ----
    def final_call(self, func_full, args):
        """无 Context 的 FinalFunction 调用（作用在 self 上，如 BaseCardObject.GetOppositeSide）。"""
        ptr = self.ensure_import(func_full)
        return b'\x1c' + struct.pack('<i', ptr) + b''.join(args) + b'\x16'

    def call(self, func, args):
        inner = b'\x45' + self.fname(func) + b''.join(args) + b'\x16'
        d = Dis(self.a, inner)
        d.expr()
        assert d.pos == len(inner)
        # 跳过量 = 内层调用表达式的内存长度，不含后面那段空的返回值 FField 路径（官方 lend_lease 实测 53=53）。
        # 只在 cardFunction 为空时才用到；12-20 以前这里多加了 8，因为 cardFunction 从不为空，游戏里没出过问题
        skip = d.mem_size(len(inner))
        return (b'\x19' + self.self_field('cardFunction') + struct.pack('<I', skip)
                + struct.pack('<ii', 0, 0) + inner)

    # ---- 原语库（参数形态取自 primitive_sigs.json 的官方用法） ----
    def p_draw(self, n):
        out = self.new_local('ArrayProperty<Int>', 'CallFunc_DrawCardsFromDeckBySide_cardsIDs')
        return self.call('DrawCardsFromDeckBySide',
                         [self.self_field('cardID'), self.self_field('side'), self.i(n), self.F, self.F,
                          self.local(out), self.f(0.4)])

    def p_gain_slot(self):
        return self.call('GainKreditSlot', [self.SELF, self.self_field('side')])

    def p_lose_slot(self):
        return self.call('LoseKreditSlot', [self.self_field('side')])

    def p_kredits(self, n):
        out = self.new_local('BoolProperty', 'CallFunc_GiveKreditsBySide_qqq')
        return self.call('GiveKreditsBySide',
                         [self.self_field('side'), self.i(n), self.self_field('cardID'), self.local(out)])

    def p_spawn_hand(self, card):
        txt = self.new_local('TextProperty', 'Temp_text_Variable')
        out = self.new_local('IntProperty', 'CallFunc_SpawnCardInHandBySide_spawnedCardID')
        self.last = out
        return self.call('SpawnCardInHandBySide',
                         [self.self_field('side'), self.name_const(card), self.self_field('cardID'),
                          self.T, self.F, self.F, self.string(''), self.local(txt), self.byte(0), self.local(out)])

    def p_spawn_deck(self, card, n):
        """把 n 张 card 洗入己方卡组（官方“最后的仪式”的写法：Shuffle=true）"""
        out = self.new_local('ArrayProperty<Int>', 'CallFunc_SpawnCardinDeckbySide_spawnedCardIDs')
        return self.call('SpawnCardInDeckBySide',
                         [self.self_field('side'), self.name_const(card), self.self_field('cardID'), self.i(n),
                          self.byte(0), self.F, self.F, self.T, self.F, self.F, self.local(out)])

    def p_spawn_field(self, card, guard=0, atk=0, df=0):
        """往己方支援阵线召集 1 个 card；guard=1 再给守护；atk/df 非 0 则再加数值（官方“方面军”“塞瓦斯托波尔”的写法）"""
        txt = self.new_local('TextProperty', 'Temp_text_Variable')
        out = self.new_local('IntProperty', 'CallFunc_SpawnCardOnBattlefield_spawnedCardID')
        self.last = out
        b = self.call('SpawnCardOnBattlefield',
                      [self.self_field('side'), self.F, self.name_const(card), self.self_field('cardID'),
                       self.local(txt), self.F, self.i(-1), self.byte(0), self.F, self.F, self.local(out), self.F])
        if guard:
            b += self.call('GiveGuard', [self.local(out), self.self_field('cardID')])
        amt = lambda v: bytes(v) if isinstance(v, (bytes, bytearray)) else self.i(v)   # 数值也可以是现成的表达式字节
        if atk or df:
            obj = self.new_object_local('CallFunc_GetCardFromID_card')
            b += self.call('GetCardFromID', [self.local(out), self.local(obj)])
            if atk:
                o1 = self.new_local('BoolProperty', 'CallFunc_ChangeAttack_qqq')
                b += self.call('ChangeAttack', [self.local(obj), self.self_field('cardID'), amt(atk), self.byte(1),
                                                self.F, self.local(o1)])
            if df:
                o2 = self.new_local('BoolProperty', 'CallFunc_ChangeDefense_qqq')
                b += self.call('ChangeDefense', [self.local(obj), self.self_field('cardID'), amt(df), self.byte(1),
                                                 self.F, self.local(o2)])
        return b

    # 关键词函数名；GiveShock 多一个 bool 输出参数，单独处理
    GIVE = {'blitz': 'GiveBlitz', 'ambush': 'GiveAmbush', 'guard': 'GiveGuard', 'smokescreen': 'GiveSmokescreen',
            'fury': 'GiveFury'}

    def p_give(self, kw):
        """给上一条 spawn_hand / spawn_field 生成的卡加关键词（官方“大纵深作战”“龙卷师”的写法）"""
        assert self.last, 'give 前面要先有 spawn_hand 或 spawn_field'
        if kw == 'shock':
            o = self.new_local('BoolProperty', 'CallFunc_GiveShock_qqq')
            return self.call('GiveShock', [self.local(self.last), self.self_field('cardID'), self.local(o)])
        assert kw in self.GIVE, f'give 只支持 {", ".join(list(self.GIVE) + ["shock"])}'
        return self.call(self.GIVE[kw], [self.local(self.last), self.self_field('cardID')])

    def p_discover(self, *cards):
        """开发：从写死的几张卡里选 1 张加入手牌（官方“挺进集团”“第 92 步兵团”的写法）。
        候选卡不在 ubergraph 里，在底板自带的 GetChooseSpawnCards 函数里（GetStaticCard(name:...) 常量），
        这里按出现顺序把它们换成 cards；底板必须有这个函数，候选张数也要一样"""
        fi = [i for i in range(len(self.ua.exports)) if self.ua.get_export_name(i) == 'GetChooseSpawnCards']
        assert fi, '底板没有 GetChooseSpawnCards 函数，discover 要用自带固定候选的开发卡当底板（如挺进集团）'
        blob = bytearray(self.ua.export_blobs[fi[0]])
        pos = []
        for j in range(len(blob) - 8):
            if blob[j] != 0x21:
                continue
            idx, num = struct.unpack_from('<ii', blob, j + 1)
            if 0 <= idx < len(self.ua.names) and 0 <= num < 100 and self.ua.names[idx].startswith('card_'):
                pos.append(j)
        assert len(pos) == len(cards), f'底板有 {len(pos)} 张候选卡，discover 给了 {len(cards)} 张'
        # 界面上的顺序按后面 MakeArray 里的元素顺序，不一定是调用顺序（挺进集团是 [_1, 无后缀, _2]）。
        # 每次调用的返回值局部变量同名、FName 序号不同：按序号把 cards 对到数组位置上；对不上就按调用顺序
        rv = self.ua.find_name('CallFunc_GetStaticCard_ReturnValue')
        if rv != -1:
            pat = struct.pack('<i', rv)
            keys = []
            for j in pos:
                k = blob.rfind(pat, 0, j)
                keys.append(struct.unpack_from('<i', blob, k + 4)[0] if k != -1 else None)
            order, k = [], blob.find(pat, pos[-1])
            while k != -1 and len(order) < len(cards):
                order.append(struct.unpack_from('<i', blob, k + 4)[0])
                k = blob.find(pat, k + 1)
            if sorted(order) == sorted(keys) and len(set(keys)) == len(keys):
                cards = [cards[order.index(key)] for key in keys]
        for j, c in zip(pos, cards):
            blob[j:j + 9] = self.name_const(c)          # 都是 1 字节操作码 + 8 字节 FName，长度不变
        self.ua.export_blobs[fi[0]] = blob
        out = self.new_local('IntProperty', 'CallFunc_selectCardToDraw_drawnCardID')
        return self.call('selectCardToDraw', [self.self_field('cardID'), self.F, self.F, self.local(out)])

    def p_hq_clear(self, who='enemy'):
        """移除 who 一方总部上所有用 'trigger' 键挂的持续效果（方面军、竞争战法这类；联合国那种自己的键不受影响）"""
        pre, _card = self._hq(who)
        out = self.new_local('BoolProperty', 'CallFunc_CustomAbilityRemove_qqq')
        return pre + self.call('CustomAbilityRemove', [self.string('trigger'), self.local(self.hq_id[who]), self.i(0),
                                                       self.T, self.local(out)])

    def p_discard_random(self, n=1):
        """己方随机弃 n 张手牌"""
        b = b''
        for _ in range(n):
            out = self.new_local('IntProperty', 'CallFunc_DiscardRandomCardFromHand_discardedCardID')
            b += self.call('DiscardRandomCardFromHand', [self.self_field('side'), self.self_field('cardID'), self.local(out)])
        return b

    # ---- 总部相关：取总部卡再作用（对应官方 kamikaze / radar / patriotic_war 的写法） ----
    def _opp_side(self):
        """返回 (语句字节, 对方阵营局部变量名)；同一张卡里只算一次。"""
        if self.opp:
            return b'', self.opp
        self.opp = self.new_side_local('CallFunc_GetOppositeSide_oppositeSide')
        return self.final_call('/Script/kards.BaseCardObject.GetOppositeSide', [self.local(self.opp)]), self.opp

    def _hq(self, who):
        """取 who('self'|'enemy') 一方的总部卡，缓存局部变量；返回 (语句字节, 卡牌变量名)。"""
        if who in self.hq:
            return b'', self.hq[who]
        pre = b''
        if who == 'enemy':
            pre, side = self._opp_side()
            side_expr = self.local(side)
        else:
            side_expr = self.self_field('side')
        card = self.new_object_local('CallFunc_GetLocationCardBySide_card')
        loc = self.new_local('IntProperty', 'CallFunc_GetLocationCardBySide_locationCardID')
        self.hq[who] = card
        self.hq_id[who] = loc
        return pre + self.call('GetLocationCardBySide', [self.local(card), self.local(loc), side_expr]), card

    def p_hq(self, who):
        return self._hq(who)[0]

    def p_hit(self, n, who='enemy'):
        """对 who 一方的总部造成 n 点伤害"""
        pre, card = self._hq(who)
        out = self.new_local('BoolProperty', 'CallFunc_DamageCard_targetDestroyed')
        return pre + self.call('DamageCard', [self.local(card), self.i(n), self.self_field('cardID'),
                                              self.F, self.F, self.F, self.local(out)])

    def _def(self, n, who, mode):
        pre, card = self._hq(who)
        out = self.new_local('BoolProperty', 'CallFunc_ChangeDefense_qqq')
        return pre + self.call('ChangeDefense', [self.local(card), self.self_field('cardID'), self.i(n),
                                                 self.byte(mode), self.F, self.local(out)])

    def p_def_add(self, n, who='self'):
        """总部防御力 +n（byte 1 = 增加）"""
        return self._def(n, who, 1)

    def p_def_set(self, n, who='self'):
        """总部防御力设为 n（byte 2 = 设为）"""
        return self._def(n, who, 2)

    def step(self, s):
        op, *a = s
        return getattr(self, 'p_' + op)(*a)

    # ---- 装配 ----
    def apply(self, steps):
        ua = self.ua
        blob = bytearray(ua.export_blobs[self.ei])
        info = parse_function(ua, self.ei)
        hdr = info['hdr']
        sbc, ssz = struct.unpack_from('<II', blob, hdr)
        st = hdr + 8
        code = bytes(blob[st:st + ssz])
        assert code.endswith(RET_TAIL) and code[0] == 0x4E
        # 第一条语句（computed_jump）长度
        d = Dis(self.a, code)
        d.expr()
        head = code[:d.pos]
        body = b''.join(self.step(s) for s in steps)
        new_code = head + body + RET_TAIL
        # 先过一遍 Dis，确认能完整解析并算出内存尺寸
        d2 = Dis(self.a, new_code)
        while d2.pos < len(new_code):
            d2.expr()
        new_mem = d2.mem_size(len(new_code))
        # 公式自检：对原脚本也要成立
        d0 = Dis(self.a, code)
        while d0.pos < len(code):
            d0.expr()
        assert d0.mem_size(len(code)) == sbc, '尺寸公式与原脚本不符，拒绝改写'
        props = b''.join(self.new_props)
        tail = bytes(blob[st + ssz:])
        out = bytearray(blob[:hdr]) + props + struct.pack('<II', new_mem, len(new_code)) + new_code + tail
        n0 = struct.unpack_from('<i', out, info['count_at'])[0]
        struct.pack_into('<i', out, info['count_at'], n0 + len(self.new_props))
        ua.export_blobs[self.ei] = out
        return new_mem, len(new_code)


def parse_steps(spec):
    """'draw=2;gain_slot;spawn_hand=card_event_production' -> 步骤列表"""
    steps = []
    for part in spec.split(';'):
        part = part.strip()
        if not part:
            continue
        op, _, arg = part.partition('=')
        # 多个参数用逗号分隔，如 hit=4,enemy
        vals = [int(x) if x.lstrip('-').isdigit() else x for x in arg.split(',')] if arg else []
        steps.append((op, *vals))
    return steps


def apply(ua, kind):
    """供 _apply_bytecode_patch 分发：kind 形如 'kc:draw=2;gain_slot'"""
    assert kind.startswith('kc:')
    Comp(ua).apply(parse_steps(kind[3:]))
