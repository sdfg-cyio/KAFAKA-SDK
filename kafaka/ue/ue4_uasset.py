# -*- coding: utf-8 -*-
"""
UE4.27 资产读写工具库：
- .uasset / .uexp 解析与重打包 (NameMap 增改、Export Offset/Size 重算、TotalHeaderSize 自动更新)
- FUnversionedHeader 与常见属性修补
- DataTable (.uasset/.uexp) 解析与新增行
- .locres (ver 3) 解析与生成
- AssetRegistry.bin (v21 + FNameBatch + FStore + FAssetData) 完整解析与增量追加
"""
import os
import re
import struct
import zlib

_K0 = 0xc3a5c85c97cb3127
_K1 = 0xb492b66fbe98f273
_K2 = 0x9ae16a3b2f90404f
_M64 = 0xffffffffffffffff


def _rotr64(v: int, n: int) -> int:
    return ((v >> n) | (v << (64 - n))) & _M64


def _u64(b: bytes, off: int) -> int:
    return int.from_bytes(b[off:off + 8], 'little')


def _u32(b: bytes, off: int) -> int:
    return int.from_bytes(b[off:off + 4], 'little')


def _shift_mix(v: int) -> int:
    return (v ^ (v >> 47)) & _M64


def _bswap64(v: int) -> int:
    return int.from_bytes(v.to_bytes(8, 'little'), 'big')


def _hash_len_16(u: int, v: int, mul: int) -> int:
    a = ((u ^ v) * mul) & _M64
    a ^= (a >> 47)
    b = ((v ^ a) * mul) & _M64
    b ^= (b >> 47)
    return (b * mul) & _M64


def _weak_hash_len_32_with_seeds(w: int, x: int, y: int, z: int, a: int, b: int):
    a = (a + w) & _M64
    b = _rotr64((b + a + z) & _M64, 21)
    c = a
    a = (a + x) & _M64
    a = (a + y) & _M64
    b = (b + _rotr64(a, 44)) & _M64
    return (a + z) & _M64, (b + c) & _M64


def _weak_hash_len_32(s: bytes, off: int, a: int, b: int):
    return _weak_hash_len_32_with_seeds(
        _u64(s, off), _u64(s, off + 8), _u64(s, off + 16), _u64(s, off + 24), a, b
    )


def _cityhash64_33_64(s: bytes) -> int:
    n = len(s)
    mul = (_K2 + n * 2) & _M64
    a = (_u64(s, 0) * _K2) & _M64
    b = _u64(s, 8)
    c = _u64(s, n - 24)
    d = _u64(s, n - 32)
    e = (_u64(s, 16) * _K2) & _M64
    f = (_u64(s, 24) * 9) & _M64
    g = _u64(s, n - 8)
    h = (_u64(s, n - 16) * mul) & _M64
    u = (_rotr64((a + g) & _M64, 43) + ((_rotr64(b, 30) + c) * 9)) & _M64
    v = (((a + g) ^ d) + f + 1) & _M64
    w = (_bswap64(((u + v) * mul) & _M64) + h) & _M64
    x = (_rotr64((e + f) & _M64, 42) + c) & _M64
    y = ((_bswap64(((v + w) * mul) & _M64) + g) * mul) & _M64
    z = (e + f + c) & _M64
    a = (_bswap64(((x + z) * mul + y) & _M64) + b) & _M64
    b = (_shift_mix((((z + a) * mul + d + h)) & _M64) * mul) & _M64
    return (b + x) & _M64


def _cityhash64_gt64(s: bytes) -> int:
    n = len(s)
    x = _u64(s, n - 40)
    y = (_u64(s, n - 16) + _u64(s, n - 56)) & _M64
    z = _hash_len_16((_u64(s, n - 48) + n) & _M64, _u64(s, n - 24), 0x9ddfea08eb382d69)
    v = _weak_hash_len_32(s, n - 64, n, z)
    w = _weak_hash_len_32(s, n - 32, (y + _K1) & _M64, x)
    x = (x * _K1 + _u64(s, 0)) & _M64
    pos = 0
    rem = (n - 1) & ~63
    while rem > 0:
        x = (_rotr64((x + y + v[0] + _u64(s, pos + 8)) & _M64, 37) * _K1) & _M64
        y = (_rotr64((y + v[1] + _u64(s, pos + 48)) & _M64, 42) * _K1) & _M64
        x ^= w[1]
        y = (y + v[0] + _u64(s, pos + 40)) & _M64
        z = (_rotr64((z + w[0]) & _M64, 33) * _K1) & _M64
        v = _weak_hash_len_32(s, pos, (v[1] * _K1) & _M64, (x + w[0]) & _M64)
        w = _weak_hash_len_32(s, pos + 32, (z + w[1]) & _M64, (y + _u64(s, pos + 16)) & _M64)
        z, x = x, z
        pos += 64
        rem -= 64
    return _hash_len_16(
        (_hash_len_16(v[0], w[0], 0x9ddfea08eb382d69) + _shift_mix(y) * _K1 + z) & _M64,
        (_hash_len_16(v[1], w[1], 0x9ddfea08eb382d69) + x) & _M64,
        0x9ddfea08eb382d69,
    )


def cityhash64(s: bytes) -> int:
    n = len(s)
    if n <= 16:
        if n >= 8:
            mul = (_K2 + n * 2) & _M64
            a = (_u64(s, 0) + _K2) & _M64
            b = _u64(s, n - 8)
            c = (_rotr64(b, 37) * mul + a) & _M64
            d = ((_rotr64(a, 25) + b) * mul) & _M64
            return _hash_len_16(c, d, mul)
        if n >= 4:
            mul = (_K2 + n * 2) & _M64
            a = _u32(s, 0)
            return _hash_len_16((n + (a << 3)) & _M64, _u32(s, n - 4), mul)
        if n > 0:
            a, b, c = s[0], s[n >> 1], s[n - 1]
            y = a + (b << 8)
            z = n + (c << 2)
            return (_shift_mix((y * _K2) ^ (z * _K0)) * _K2) & _M64
        return _K2
    if n <= 32:
        mul = (_K2 + n * 2) & _M64
        a = (_u64(s, 0) * _K1) & _M64
        b = _u64(s, 8)
        c = (_u64(s, n - 8) * mul) & _M64
        d = (_u64(s, n - 16) * _K2) & _M64
        return _hash_len_16(
            (_rotr64((a + b) & _M64, 43) + _rotr64(c, 30) + d) & _M64,
            (a + _rotr64((b + _K2) & _M64, 18) + c) & _M64,
            mul,
        )
    if n <= 64:
        return _cityhash64_33_64(s)
    return _cityhash64_gt64(s)


def ar_name_hash(s: str) -> int:
    try:
        bs = s.lower().encode('ascii')
    except UnicodeEncodeError:
        bs = s.lower().encode('utf-16-le')
    return cityhash64(bs)


# UE4.27 FCrc::CRCTable_DEPRECATED (0x04c11db7, non-reflected)
def _build_ue4_crc_table():
    tbl = []
    for i in range(256):
        c = i << 24
        for _ in range(8):
            c = (((c << 1) ^ 0x04c11db7) & 0xffffffff) if (c & 0x80000000) else ((c << 1) & 0xffffffff)
        tbl.append(c)
    return tbl


_UE4_CRC_TABLE = _build_ue4_crc_table()


def ue4_strihash_deprecated(s: str) -> int:
    h = 0
    for ch in s:
        c = ord(ch.upper()) & 0xff
        h = (((h >> 8) & 0x00ffffff) ^ _UE4_CRC_TABLE[(h ^ c) & 0xff]) & 0xffffffff
        c2 = (ord(ch.upper()) >> 8) & 0xff
        h = (((h >> 8) & 0x00ffffff) ^ _UE4_CRC_TABLE[(h ^ c2) & 0xff]) & 0xffffffff
    return h


def ue4_strcrc32(s: str) -> int:
    h = 0xffffffff
    for ch in s:
        c = ord(ch) & 0xff
        h = (((h >> 8) & 0x00ffffff) ^ _UE4_CRC_TABLE[(h ^ c) & 0xff]) & 0xffffffff
        c2 = (ord(ch) >> 8) & 0xff
        h = (((h >> 8) & 0x00ffffff) ^ _UE4_CRC_TABLE[(h ^ c2) & 0xff]) & 0xffffffff
    return h ^ 0xffffffff


def ue4_name_hashes(s: str):
    # UE4 FNameEntrySerialized: NonCasePreservingHash, CasePreservingHash (16-bit)
    # 实测校验: UE4.27 使用 Strihash_DEPRECATED & StrCrc32 或 CityHash，即使不一致引擎加载 NameMap 也会自动重算
    h1 = ue4_strihash_deprecated(s) & 0xffff
    h2 = ue4_strcrc32(s) & 0xffff
    return h1, h2


# ---------------------------------------------------------------------------
# FString helpers
# ---------------------------------------------------------------------------
def read_fstring(buf: bytes, pos: int):
    slen = struct.unpack_from('<i', buf, pos)[0]
    pos += 4
    if slen == 0:
        return pos, ''
    if slen < 0:
        n = -slen
        s = buf[pos:pos + n * 2].decode('utf-16-le', 'replace').rstrip('\x00')
        return pos + n * 2, s
    s = buf[pos:pos + slen].decode('utf-8', 'replace').rstrip('\x00')
    return pos + slen, s


def write_fstring(s: str) -> bytes:
    if not s:
        return b'\x00\x00\x00\x00'
    try:
        raw = s.encode('ascii') + b'\x00'
        return struct.pack('<i', len(raw)) + raw
    except UnicodeEncodeError:
        raw = s.encode('utf-16-le') + b'\x00\x00'
        return struct.pack('<i', -(len(raw) // 2)) + raw


# ---------------------------------------------------------------------------
# UE4 .uasset / .uexp container (UE4.27 cooked unversioned)
# ---------------------------------------------------------------------------
class UAsset:
    """精确解析与回写 UE4.27 cooked .uasset + .uexp"""

    def __init__(self, uasset_bytes: bytes, uexp_bytes: bytes):
        self.raw_uasset = uasset_bytes
        self.raw_uexp = uexp_bytes
        self._parse()

    @classmethod
    def from_file(cls, uasset_path: str):
        with open(uasset_path, 'rb') as f:
            b = f.read()
        with open(uasset_path[:-7] + '.uexp', 'rb') as f:
            e = f.read()
        return cls(b, e)

    def save_file(self, uasset_path: str):
        b, e = self.build()
        os.makedirs(os.path.dirname(uasset_path), exist_ok=True)
        with open(uasset_path, 'wb') as f:
            f.write(b)
        with open(uasset_path[:-7] + '.uexp', 'wb') as f:
            f.write(e)

    def _parse(self):
        b = self.raw_uasset
        tag, legacy = struct.unpack_from('<Ii', b, 0)
        assert tag == 0x9E2A83C1, hex(tag)
        self.header_prefix = b[:0x2c]
        self.total_header_size = struct.unpack_from('<i', b, 0x2c)[0]
        cv_count = struct.unpack_from('<i', b, 0x30)[0]
        cv_end = 0x34 + cv_count * 20
        self.custom_versions_raw = b[0x30:cv_end]
        pos, self.folder_name = read_fstring(b, cv_end)
        self.pkg_flags = struct.unpack_from('<I', b, pos)[0]; pos += 4
        (
            self.name_count, self.name_off,
            self.soft_count, self.soft_off,
            self.gather_count, self.gather_off,
            self.exp_count, self.exp_off,
            self.imp_count, self.imp_off,
            self._unk_pad,
            self.dep_off,
        ) = struct.unpack_from('<12i', b, pos)
        self.mid_meta_pos = pos
        # Notice between pos+48 (dep_off) and name_off:
        self.summary_tail = b[pos + 48:self.name_off]

        # Parse NameMap
        p = self.name_off
        self.names = []
        self.name_hashes = []
        for _ in range(self.name_count):
            p, s = read_fstring(b, p)
            h1, h2 = struct.unpack_from('<HH', b, p); p += 4
            self.names.append(s)
            self.name_hashes.append((h1, h2))
        assert p == self.imp_off, (p, self.imp_off)

        # Parse ImportMap (each 32 bytes in UE4.27)
        self.imports = []
        for i in range(self.imp_count):
            ip = self.imp_off + i * 32
            self.imports.append(list(struct.unpack_from('<iiiiiiii', b, ip)))

        # Parse ExportMap (96 bytes cooked or 112 bytes with PackageGuid)
        self.exp_stride = (self.dep_off - self.exp_off) // self.exp_count
        if self.exp_stride not in (96, 112) and self.exp_off + self.exp_count * 96 <= len(b):
            # Comet 改过的蓝图：导出表挪了位置，文件头里的 DependsMap 偏移没跟着改（还是官方原值），按 96 字节一行推回
            self.exp_stride = 96
            self.dep_off = self.exp_off + self.exp_count * 96
        assert self.exp_stride in (96, 112), self.exp_stride
        self.exports = []
        self.export_blobs = []
        for i in range(self.exp_count):
            ep = self.exp_off + i * self.exp_stride
            row = bytearray(b[ep:ep + self.exp_stride])
            self.exports.append(row)
            serial_size, serial_off = struct.unpack_from('<qq', row, 28)
            rel = serial_off - self.total_header_size
            self.export_blobs.append(bytearray(self.raw_uexp[rel:rel + serial_size]))

        # Parse trailing tables in .uasset after ExportMap (DependsMap .. end of uasset)
        # Note: DependsMap starts at dep_off, followed by SoftPkgRefs, PreloadDependencies, etc.
        self.trailing_uasset = bytearray(b[self.dep_off:])
        self.uexp_footer = self.raw_uexp[-4:]
        assert self.uexp_footer == b'\xc1\x83*\x9e', self.uexp_footer.hex()

    def find_name(self, s: str) -> int:
        try:
            return self.names.index(s)
        except ValueError:
            return -1

    def add_name(self, s: str) -> int:
        idx = self.find_name(s)
        if idx != -1:
            return idx
        self.names.append(s)
        self.name_hashes.append(ue4_name_hashes(s))
        return len(self.names) - 1

    def replace_name(self, old_s: str, new_s: str) -> bool:
        replaced = False
        for i, n in enumerate(self.names):
            if n == old_s:
                self.names[i] = new_s
                self.name_hashes[i] = ue4_name_hashes(new_s)
                replaced = True
        return replaced

    def get_export_name(self, exp_idx: int) -> str:
        obj_idx = struct.unpack_from('<i', self.exports[exp_idx], 16)[0]
        return self.names[obj_idx]

    def build(self):
        # 1. Serialize NameMap
        name_buf = bytearray()
        for s, (h1, h2) in zip(self.names, self.name_hashes):
            name_buf += write_fstring(s)
            name_buf += struct.pack('<HH', h1, h2)

        # 2. Serialize ImportMap
        imp_buf = bytearray()
        for row in self.imports:
            imp_buf += struct.pack('<iiiiiiii', *row)

        # 3. Compute new offsets in .uasset
        # Rebuild prefix up to name_off (including potentially changed folder_name!)
        pre = bytearray()
        pre += self.header_prefix
        pre += struct.pack('<i', 0)  # placeholder total_header_size
        pre += self.custom_versions_raw
        pre += write_fstring(self.folder_name)
        pre += struct.pack('<I', self.pkg_flags)
        meta_pos = len(pre)
        pre += b'\x00' * 48
        pre += self.summary_tail

        # Notice in summary_tail (which starts at pos+48), check if there are offsets referencing imp/exp/dep!
        # Wait: let's preserve relative deltas of soft_pkg_refs_off, searchable_names_off, preload_dep_off!
        new_name_off = len(pre)
        new_imp_off = new_name_off + len(name_buf)
        new_exp_off = new_imp_off + len(imp_buf)
        new_dep_off = new_exp_off + len(self.exports) * self.exp_stride
        new_total_hdr = new_dep_off + len(self.trailing_uasset)
        delta_hdr = new_total_hdr - self.total_header_size
        delta_dep = new_dep_off - self.dep_off

        # Adjust offsets stored in summary_tail (SoftPackageReferencesOffset, AssetRegistryDataOffset, BulkDataStartOffset, etc.)
        # Let's inspect summary_tail offsets relative to old total_header_size / dep_off!
        # In UE4.27 FPackageFileSummary after DepOff:
        #   +0: SoftPackageReferencesCount (4)
        #   +4: SoftPackageReferencesOffset (4) == old dep_off (when empty) or >= old dep_off
        #   +8: SearchableNamesOffset (4) (0)
        #   +12: ThumbnailTableOffset (4) (0)
        #   +16: Guid (16)
        #   +32: Generations (count=1 -> 4 + 2*4 = 12)
        #   ...
        #   AssetRegistryDataOffset (4) -> == old dep_off or after dep_off
        #   BulkDataStartOffset (8) -> == old total_header_size + sum(export_blobs) !!
        #   PreloadDependencyCount (4), PreloadDependencyOffset (4) -> >= old dep_off !
        tail = bytearray(self.summary_tail)
        old_uexp_size = len(self.raw_uexp) - 4
        new_uexp_size = sum(len(x) for x in self.export_blobs)
        new_bulk_end = new_total_hdr + new_uexp_size

        # Patch int32 offsets in tail that matched old_dep_off..old_total_header_size
        # (Safe heuristic: check 4-byte aligned values in tail matching old_dep_off, old_total_header_size, or old_preload_off)
        old_bulk_end = self.total_header_size + old_uexp_size
        for off in range(0, len(tail) - 3, 4):
            v = struct.unpack_from('<i', tail, off)[0]
            if self.dep_off <= v <= self.total_header_size and v > 200:
                struct.pack_into('<i', tail, off, v + delta_dep)
        # Also check int64 BulkDataStartOffset == old_bulk_end
        for off in range(0, len(tail) - 7, 4):
            v64 = struct.unpack_from('<q', tail, off)[0]
            if v64 == old_bulk_end:
                struct.pack_into('<q', tail, off, new_bulk_end)

        if len(self.exports) != self.exp_count and len(tail) == 132:
            struct.pack_into('<ii', tail, 36, len(self.exports), len(self.names))
            struct.pack_into('<i', tail, 88, new_dep_off + 4 * len(self.exports))
            struct.pack_into('<q', tail, 92, new_bulk_end)
            struct.pack_into('<i', tail, 112, new_dep_off + 4 * (len(self.exports) + 1))

        # Write ExportMap serial_size & serial_off and build .uexp
        uexp_buf = bytearray()
        exp_buf = bytearray()
        for row, blob in zip(self.exports, self.export_blobs):
            row_copy = bytearray(row)
            struct.pack_into('<qq', row_copy, 28, len(blob), new_total_hdr + len(uexp_buf))
            exp_buf += row_copy
            uexp_buf += blob
        uexp_buf += self.uexp_footer

        # Patch header fields
        struct.pack_into('<i', pre, 0x2c, new_total_hdr)
        struct.pack_into(
            '<12i', pre, meta_pos,
            len(self.names), new_name_off,
            self.soft_count, new_imp_off if self.soft_off == self.imp_off else (self.soft_off + (new_imp_off - self.imp_off)),
            self.gather_count, self.gather_off,
            len(self.exports), new_exp_off,
            len(self.imports), new_imp_off,
            self._unk_pad,
            new_dep_off,
        )
        pre[meta_pos + 48:] = tail

        out_uasset = bytes(pre) + bytes(name_buf) + bytes(imp_buf) + bytes(exp_buf) + bytes(self.trailing_uasset)
        assert len(out_uasset) == new_total_hdr, (len(out_uasset), new_total_hdr)
        return out_uasset, bytes(uexp_buf)


# ---------------------------------------------------------------------------
# Unversioned Header Helpers
# ---------------------------------------------------------------------------
def parse_uv_header(buf: bytes, pos: int = 0):
    frags = []
    zero_num = 0
    while True:
        u16 = struct.unpack_from('<H', buf, pos)[0]
        pos += 2
        skip = u16 & 0x7f
        has_zero = (u16 >> 7) & 1
        is_last = (u16 >> 8) & 1
        val_num = (u16 >> 9) & 0x7f
        frags.append((skip, val_num, has_zero))
        if has_zero:
            zero_num += val_num
        if is_last:
            break
    mask_bytes = (zero_num + 7) // 8
    mask = int.from_bytes(buf[pos:pos + mask_bytes], 'little') if mask_bytes else 0
    pos += mask_bytes
    props = []
    bit = 0
    z_bit = 0
    for skip, val_num, has_zero in frags:
        bit += skip
        for _ in range(val_num):
            is_z = ((mask >> z_bit) & 1) if has_zero else 0
            if has_zero:
                z_bit += 1
            props.append((bit, is_z))
            bit += 1
    return pos, props


def encode_uv_header(props):
    """props: sorted list of (prop_idx, is_zero)"""
    if not props:
        return b'\x00\x01'
    # Group consecutive indices into fragments (max skip 127, max val_num 127)
    groups = []
    cur = []
    prev = -1
    for idx, is_z in sorted(props):
        if not cur or (idx == prev + 1 and len(cur) < 127):
            cur.append((idx, is_z))
        else:
            groups.append(cur)
            cur = [(idx, is_z)]
        prev = idx
    if cur:
        groups.append(cur)

    # Split if skip > 127
    frags = []
    last_end = 0
    for grp in groups:
        skip = grp[0][0] - last_end
        while skip > 127:
            # emit dummy zero-val fragment? No, in UE4 max skip is handled by emitting 1 zeroed dummy at +127, wait our indices are <127 apart
            raise ValueError(f'skip > 127: {skip}')
        has_zero = 1 if any(z for _, z in grp) else 0
        frags.append((skip, grp, has_zero))
        last_end = grp[-1][0] + 1

    out = bytearray()
    mask_bits = []
    for fi, (skip, grp, has_zero) in enumerate(frags):
        is_last = 1 if fi == len(frags) - 1 else 0
        val_num = len(grp)
        u16 = (skip & 0x7f) | ((has_zero & 1) << 7) | ((is_last & 1) << 8) | ((val_num & 0x7f) << 9)
        out += struct.pack('<H', u16)
        if has_zero:
            for _, z in grp:
                mask_bits.append(z & 1)
    if mask_bits:
        mask_val = 0
        for bi, b in enumerate(mask_bits):
            if b:
                mask_val |= (1 << bi)
        nbytes = (len(mask_bits) + 7) // 8
        out += mask_val.to_bytes(nbytes, 'little')
    return bytes(out)


# ---------------------------------------------------------------------------
# .locres v3 reader & writer
# ---------------------------------------------------------------------------
def read_locres(path_or_bytes):
    b = open(path_or_bytes, 'rb').read() if isinstance(path_or_bytes, str) else path_or_bytes
    ver = b[16]
    str_off = struct.unpack_from('<q', b, 17)[0]
    p = str_off
    cnt = struct.unpack_from('<i', b, p)[0]; p += 4
    strs = []
    for _ in range(cnt):
        p, s = read_fstring(b, p)
        if ver >= 2:
            p += 4
        strs.append(s)
    p = 25
    if ver >= 2:
        p += 4
    ns_cnt = struct.unpack_from('<i', b, p)[0]; p += 4
    entries = {}
    for _ in range(ns_cnt):
        if ver >= 2:
            p += 4
        p, ns = read_fstring(b, p)
        k_cnt = struct.unpack_from('<i', b, p)[0]; p += 4
        for _ in range(k_cnt):
            if ver >= 2:
                p += 4
            p, k = read_fstring(b, p)
            src_hash = struct.unpack_from('<I', b, p)[0]; p += 4
            idx = struct.unpack_from('<i', b, p)[0]; p += 4
            entries[(ns, k)] = (src_hash, strs[idx])
    return entries


def locres_name_hash(s: str) -> int:
    """UE4.27 .locres v3 FTextKey 哈希: GetTypeHash(CityHash64(UTF-16-LE))，空串为 0"""
    if not s:
        return 0
    h64 = cityhash64(s.encode('utf-16-le'))
    return ((h64 & 0xffffffff) + ((h64 >> 32) * 23)) & 0xffffffff


def write_locres(entries: dict) -> bytes:
    """生成 UE4 .locres v3: entries={(ns, key): (src_hash, text)}"""
    # Build deduplicated string table
    strs = []
    str_ref = []
    str_map = {}
    for (ns, k), (sh, txt) in entries.items():
        if txt not in str_map:
            str_map[txt] = len(strs)
            strs.append(txt)
            str_ref.append(0)
        str_ref[str_map[txt]] += 1

    # Group by namespace
    by_ns = {}
    for (ns, k), (sh, txt) in entries.items():
        by_ns.setdefault(ns, []).append((k, sh, str_map[txt]))

    # Header magic (UE4 FTextLocalizationResource locres magic)
    magic = bytes.fromhex('0e147475674a03fc4a15909dc3377f1b')
    body = bytearray()
    body += struct.pack('<I', len(entries))
    body += struct.pack('<I', len(by_ns))
    for ns, items in by_ns.items():
        body += struct.pack('<I', locres_name_hash(ns))
        body += write_fstring(ns)
        body += struct.pack('<I', len(items))
        for k, sh, sidx in items:
            body += struct.pack('<I', locres_name_hash(k))
            body += write_fstring(k)
            body += struct.pack('<Ii', sh, sidx)

    str_off = 16 + 1 + 8 + len(body)
    str_tbl = bytearray()
    str_tbl += struct.pack('<I', len(strs))
    for s, rc in zip(strs, str_ref):
        str_tbl += write_fstring(s)
        str_tbl += struct.pack('<i', rc)

    return magic + bytes([3]) + struct.pack('<q', str_off) + bytes(body) + bytes(str_tbl)


def make_locmeta(target_name: str, cultures: list) -> bytes:
    magic = bytes.fromhex('4fee4ca1684855836c4c46bd70da507c')
    out = bytearray(magic)
    out += bytes([1])
    out += write_fstring('en')
    out += write_fstring(f'en/{target_name}.locres')
    out += struct.pack('<I', len(cultures))
    for c in cultures:
        out += write_fstring(c)
    return bytes(out)


def locres_source_hash(s: str) -> int:
    """UE4 FTextLocalizationResource::HashString: CRC32 over UTF-32-LE code units"""
    if not s:
        return 0
    return zlib.crc32(s.encode('utf-32-le')) & 0xffffffff


# ---------------------------------------------------------------------------
# BaseCardObject CDO 精确解析与修补工具
# ---------------------------------------------------------------------------
def _read_ftext_raw(buf: bytes, pos: int):
    flags, hist = struct.unpack_from('<ib', buf, pos)
    p = pos + 5
    if hist == 0:
        p, ns = read_fstring(buf, p)
        p, key = read_fstring(buf, p)
        p, src = read_fstring(buf, p)
        return p, (flags, hist, ns, key, src)
    elif hist == -1:
        has_s = struct.unpack_from('<i', buf, p)[0]; p += 4
        if has_s:
            p, s = read_fstring(buf, p)
            return p, (flags, hist, s)
        return p, (flags, hist, '')
    elif hist == 11:
        t_idx, t_num = struct.unpack_from('<ii', buf, p); p += 8
        p, key = read_fstring(buf, p)
        return p, (flags, hist, t_idx, t_num, key)
    elif hist in (1, 2, 3):
        # NamedFormat / OrderedFormat / ArgumentFormat：源格式文本 + 参数表（参数值可能再嵌套 FText）
        p, src = _read_ftext_raw(buf, p)
        cnt = struct.unpack_from('<i', buf, p)[0]; p += 4
        if not (0 <= cnt <= 64):
            raise ValueError(f'FText format arg count abnormal {cnt} at {pos}')
        for _ in range(cnt):
            if hist != 2:                       # Named / Argument 有参数名
                p, _k = read_fstring(buf, p)
            vt = struct.unpack_from('<b', buf, p)[0]; p += 1
            if vt in (0, 1, 5):                 # Int / UInt / Gender（64 位）
                p += 8
            elif vt == 2:
                p += 4
            elif vt == 3:
                p += 8
            elif vt == 4:
                p, _t = _read_ftext_raw(buf, p)
            else:
                raise ValueError(f'FText arg type {vt} unsupported at {pos}')
        return p, (flags, hist, src)
    raise ValueError(f'Unsupported FText historyType={hist} at {pos}')


def _write_ftext_base(flags: int, ns: str, key: str, src: str) -> bytes:
    return struct.pack('<ib', flags, 0) + write_fstring(ns) + write_fstring(key) + write_fstring(src)


def clear_history_photo(ua: UAsset):
    """去掉卡牌 CDO 里的历史照片（historyPhoto）：软引用写成 [包名 FName][资产名 FName][子路径]，两个 FName 都改成 None。
    返回清掉了几处（底板没有历史照片时为 0）"""
    cdo = bytearray(ua.export_blobs[1])
    none = ua.find_name('None')
    if none == -1:
        none = ua.add_name('None')
    n = 0
    for i, nm in enumerate(ua.names):
        if not nm.startswith('/Game/Assets/Textures/HistoricalPhotos/'):
            continue
        a = ua.find_name(nm.rsplit('/', 1)[1])
        pat = struct.pack('<iiii', i, 0, a, 0)
        k = cdo.find(pat)
        if a != -1 and k != -1 and cdo.find(pat, k + 1) == -1:
            cdo[k:k + 16] = struct.pack('<iiii', none, 0, none, 0)
            n += 1
    ua.export_blobs[1] = cdo
    return n


def patch_card_texts(ua: UAsset, old_card_name: str, new_card_name: str, *, history: str = None,
                     photo: str = None, hint: str = None, choose: list = None, skip_missing: bool = False):
    """改卡牌 CDO 里除标题/效果外的三段本地化文字，改成 callback_cards 命名空间下 {新卡名}_history/_photo/_hint：
    history 右侧历史简介；photo 配图说明；hint 选牌时屏幕上方的提示（只有带选牌的卡才有，空命名空间 + 32 位十六进制键）。
    参数给的是英文源文本；中文由调用方写进 locres。找不到对应文字就断言失败。"""
    cdo = bytes(ua.export_blobs[1])

    def span(key_bytes):
        pat = struct.pack('<i', len(key_bytes) + 1) + key_bytes + b'\x00'
        i = cdo.find(pat)
        assert i != -1, f'{old_card_name} 里没有文字键 {key_bytes!r}'
        for st in range(i - 40, i):
            try:
                e, t = _read_ftext_raw(cdo, st)
            except Exception:
                continue
            if t[1] == 0 and t[3].encode() == key_bytes and e > i:
                return st, e, t[0]
        raise AssertionError(f'{old_card_name} 的文字 {key_bytes!r} 起点没找到')

    jobs = []
    for suffix, text in (('history', history), ('photo', photo)):
        if text is None:
            continue
        key = f'{old_card_name}_{suffix}'.encode()
        # skip_missing：底板没有这段文字（有的卡没写历史简介）就跳过，不报错
        if skip_missing and struct.pack('<i', len(key) + 1) + key + b'\x00' not in cdo:
            continue
        jobs.append((span(key), suffix, text))
    if hint is not None:
        import re as _re
        keys = [m.group(1) for m in _re.finditer(rb'!\x00\x00\x00([0-9A-F]{32})\x00', cdo)]
        assert len(keys) == 1, f'{old_card_name} 的选牌提示键数量 {len(keys)}，不能确定'
        jobs.append((span(keys[0]), 'hint', hint))
    if choose is not None:
        # 抉择牌的选项文字：有的底板用 {卡名}_choose1/2 键（呼叫殖民地），有的用空命名空间 + 32 位十六进制键（气象局）
        named = [f'{old_card_name}_choose{i + 1}'.encode() for i in range(len(choose))]
        if all(struct.pack('<i', len(k) + 1) + k + b'\x00' in cdo for k in named):
            keys = named
        else:
            import re as _re
            keys = [m.group(1) for m in _re.finditer(rb'!\x00\x00\x00([0-9A-F]{32})\x00', cdo)]
            assert len(keys) == len(choose), f'{old_card_name} 的抉择选项键数量 {len(keys)}，和给的 {len(choose)} 段对不上'
        for i, (k, text) in enumerate(zip(keys, choose)):
            jobs.append((span(k), f'choose{i + 1}', text))
    out = bytearray(cdo)
    for (st, e, flags), suffix, text in sorted(jobs, key=lambda j: -j[0][0]):
        out[st:e] = _write_ftext_base(flags, 'callback_cards', f'{new_card_name}_{suffix}', text)
    ua.export_blobs[1] = out


def patch_card_cdo(
    ua: UAsset,
    old_card_name: str,
    new_card_name: str,
    *,
    kredits: int = None,
    attack: int = None,
    defense: int = None,
    operation_cost: int = None,
    faction: int = None,
    add_has_fury: bool = False,
    add_callback_tag: bool = True,
    new_title_en: str = None,
    new_text_en: str = None,
    spawn_card_replacements: dict = None,
    extra_tags: list = None,
    clear_reserved: bool = False,
    clear_related: bool = False,
):
    """
    精确修改继承自 BaseCardObject 的 CDO (Default__*) 属性（基于统一偏移公式）。
    extra_tags：除 subtype.callback 外再加进 GameplayTags 的标签名（如 'autoplay'，抽到/入手即自动打出）。
    """
    cdo = bytes(ua.export_blobs[1])
    cur, props = parse_uv_header(cdo, 0)

    # 定位 old_card_name 的 FName 所在偏移（即 BaseCardObject::Name 属性）
    old_name_idx = ua.find_name(old_card_name)
    assert old_name_idx != -1, f'{old_card_name} not in NameMap'
    pat_name = struct.pack('<ii', old_name_idx, 0)
    name_pos = cdo.find(pat_name, cur)
    assert name_pos != -1, f'{old_card_name} FName not found in CDO'

    # 判断在 cur..name_pos 之间有哪些属性
    # 固定顺序: [0]=UberGraphFrame(00 01), ..., [N-1]=GameplayTags(12+8*k), [N]=Name
    # 先把 cdo 拆分成头部前的 prop 和 [Name, title, Type, attack, ..., operationCost] 之后的尾部!
    # 找出 Name 在 props 中的序号
    # 注意: cur..name_pos 之间除了 00 01 (2B), 可能还有 BP 变量 (如 85_pioneer_company 的 buffActive FString) 以及 GameplayTags (4B cnt + 8B*cnt)
    # 扫描 props 找哪些索引落在 Name 之前:
    between = cdo[cur:name_pos]
    # 没有事件图的卡（如只有 OnCounterMeasureTriggered 函数的第 87 掷弹兵团）没有 UberGraphFrame 属性，Name 之前直接是标签或什么都没有
    has_ubergraph = any(ua.get_export_name(k).startswith('ExecuteUbergraph_') for k in range(len(ua.exports)))
    if has_ubergraph:
        assert between.startswith(b'\x00\x01'), between.hex()

    # 定位 Name 的精确属性编号 name_pidx:
    # 我们通过 title 后面的 Type/attack/defense/faction/kredits 等与 props 对应，或直接从 props 中识别！
    # Wait: 在已确认的 15 张卡中:
    # - 如果 `len(between) == 2`: 没有 GameplayTags，没有 non-zero BP 变量，所以 `props[0]` 是 `0` (UberGraphFrame), `props[1]` 就是 `Name`!
    # - 如果 `between` 末尾是 `cnt(int32) + cnt*8B FName` (即 `len(between) >= 14` 且 `between[2:]` 是 TArray<FName>):
    #   例如 blitz/contest/royal/commandos -> `props` 里紧靠 `Name` 前一个是 `GameplayTags` (`props[k-1]`)!
    # - `85_pioneer_company`: `between` = `00 01` + FString('buffActive') (15B), `props` = `[0, 2, 5, 6, 7...]` -> `Name` 是 `props[2] = 5`!
    # 更通用的方法: 只要跳过 `between`, `Name` 后的下一个属性就是 `title` (`name_pidx + 1`), 再下一个就是 `Type` (`name_pidx + 2`)!
    # 让我们用 `name_pidx` = 在 `props` 里对应位置的值：
    p = name_pos + 8  # skip Name (8B)
    # 判断 props 里哪个是 Name:
    # 已知 `between` 里占用了几个 props:
    # 0 = UberGraphFrame (2B)
    pos_b = 2 if has_ubergraph else 0
    consumed_props = [props[0][0]] if has_ubergraph else []
    pi = 1 if has_ubergraph else 0
    has_existing_tags = False
    existing_tags_pos = None
    existing_tags_pidx = None
    while pos_b < len(between):
        pidx = props[pi][0]
        consumed_props.append(pidx)
        # 检查 remaining bytes 是否刚好是 TArray<FName> (count=1..5 and 4 + count*8 == len(between)-pos_b)
        rem = len(between) - pos_b
        if rem >= 12 and (rem - 4) % 8 == 0:
            cnt = struct.unpack_from('<i', between, pos_b)[0]
            if 1 <= cnt <= 10 and 4 + cnt * 8 == rem:
                has_existing_tags = True
                existing_tags_pos = cur + pos_b
                existing_tags_pidx = pidx
                pos_b = len(between)
                pi += 1
                break
        # 否则可能是 FString (如 85_pioneer_company 的 buffActive)
        new_pos_b, _s = read_fstring(between, pos_b)
        pos_b = new_pos_b
        pi += 1
    name_pidx = props[pi][0]
    tags_pidx = name_pidx - 1
    assert props[pi + 1][0] == name_pidx + 1, (props[pi:pi + 3], name_pidx)  # title
    assert props[pi + 2][0] == name_pidx + 2, (props[pi:pi + 3], name_pidx)  # Type

    # 读取从 Name 之后到 operationCost (及之后) 的所有属性块，按 prop_idx 记录 (start, end)
    # 依次解析 Name(+0) 之后的每个 prop 直到 prop_idx > name_pidx + 45
    prop_spans = {}  # prop_idx -> (start_off, end_off)
    # 先记录 between 里的每个 prop
    # 若仅修改/追加 GameplayTags, 可单独处理 cur..name_pos 段
    p = name_pos + 8
    prop_spans[name_pidx] = (name_pos, p)

    # Walk properties from pi+1 onwards up to name_pidx + 45
    # Known relative offsets from name_pidx:
    #   +1: title (FText)
    #   +2: Type (1B)
    #   +3: attack (4B)
    #   +5: defense (4B)
    #   +6: range (4B)
    #   +7: faction (1B)
    #   +8: kredits (4B)
    #  +11: Text (FText)
    #  +12: flavorText (FText)
    #  +13: operationCost (4B)
    #  +14: effectDamage (4B) ? or rarity? Let's walk carefully!
    # Wait: we only NEED to parse up to +13 (operationCost) cleanly, and for +45 (hasFury) in buffs we know exact end of +29 (`usedTriggers`)!
    for j in range(pi + 1, len(props)):
        pidx, is_z = props[j]
        if is_z:
            continue
        rel = pidx - name_pidx
        if rel > 13:
            break
        s_off = p
        if rel in (1, 11, 12):  # title, Text, flavorText
            p, _ft = _read_ftext_raw(cdo, p)
        elif rel in (2, 7):  # Type, faction
            p += 1
        elif rel in (3, 5, 6, 8, 13):  # attack, defense, range, kredits, operationCost
            p += 4
        else:
            raise ValueError(f'Unexpected rel={rel} (pidx={pidx}) in {old_card_name}')
        prop_spans[pidx] = (s_off, p)

    # isReserved（预备池）跟着底板走：底板是预备卡时新卡也显示「预备」。clear_reserved 把它去掉（值区删 1 字节、头里删条目）
    # 1.62 字段序（work_next/basecard_fields.json）相对 Name：+13 operationCost +14 operationCostBuff +15 buffsFromCards
    # +16 cardsBuffedByThisCard +17 effectDamage +18 rarity +19~21 三个 bool +22 selectHandCardNotifyText +23 cardSet
    # +24 returnSet +25 isReserved
    drop_pidx = None
    if clear_reserved and CARD_SHIFT and any(pi_ == name_pidx + 25 and not z for pi_, z in props):
        q = p
        for pidx, is_z in props:
            rel = pidx - name_pidx
            if is_z or rel <= 13:
                continue
            if rel > 25:
                break
            s_off = q
            if rel in (14, 17):
                q += 4
            elif rel in (18, 19, 20, 21, 23, 24, 25):
                q += 1
            elif rel == 22:
                q, _ft = _read_ftext_raw(cdo, q)
            else:                       # +15/+16 是 buff 容器，CDO 里不该有值
                raise ValueError(f'{old_card_name}: isReserved 之前有不认识的属性 rel={rel}')
            if rel == 25:
                assert cdo[s_off] == 1, f'{old_card_name}: isReserved 的值不是 1（{cdo[s_off]}），字段序可能不对'
                drop_pidx = pidx
                prop_spans[pidx] = (s_off, q)
    drops = {drop_pidx} if drop_pidx is not None else set()

    # clear_related：去掉底板的「相关卡」展示（卡牌详情左侧）。都只管展示，效果里生成哪张卡是字节码另写的。
    # +31 extraHelpTextBubbleTypes：TSet<FName>，元素都是 EHelpBubbleTypes::*（关键词说明，如召集、亡计）
    #     序列化是 [要删的个数 0][元素个数][元素...]，前面那 4 字节 0 也要一起删，否则后面的值全错位（12-22 第6空降师崩溃）
    # +50 spawnCardName：FString，卡名，多张用 ; 分隔（衍生卡预览）
    # 两者之间的属性种类多，不逐个走，按值的形状找，必须恰好一处
    if clear_related and CARD_SHIFT:
        present = {pi_ for pi_, z in props if not z}
        if name_pidx + 31 in present:
            help_ids = {i for i, n in enumerate(ua.names) if n.startswith('EHelpBubbleTypes::')}
            hits = []
            for k in range(p, len(cdo) - 12):
                cnt = struct.unpack_from('<i', cdo, k)[0]
                if 1 <= cnt <= 16 and k + 4 + cnt * 8 <= len(cdo) and all(
                        struct.unpack_from('<ii', cdo, k + 4 + j * 8) in {(h, 0) for h in help_ids} for j in range(cnt)):
                    hits.append((k - 4, k + 4 + cnt * 8))
            assert len(hits) == 1, f'{old_card_name}: 关键词说明数组找到 {len(hits)} 处'
            assert cdo[hits[0][0]:hits[0][0] + 4] == b'\0\0\0\0', f'{old_card_name}: 关键词说明集合前面不是 0（要删的个数）'
            prop_spans[name_pidx + 31] = hits[0]
            drops.add(name_pidx + 31)
        # 效果里读了 spawnCardName 的底板（只有战役卡 reserves_cam1）不清，否则生成不出卡
        if name_pidx + 50 in present and ua.find_name('spawnCardName') == -1:
            hits = []
            for k in range(p, len(cdo) - 5):
                slen = struct.unpack_from('<i', cdo, k)[0]
                if 6 <= slen <= 1000 and k + 4 + slen <= len(cdo) and cdo[k + 3 + slen] == 0:
                    s = cdo[k + 4:k + 3 + slen]
                    # 排除 FText 的命名空间（card_britain）和本卡文字的键（{卡名}_title 等）
                    own_key = re.fullmatch(re.escape(old_card_name.encode()) +
                                           rb'_(title|text|history|photo|header|hint|hq|choose\d*|\w*desc\w*)', s)
                    if re.fullmatch(rb'card_[a-z]+_\w+(;\s*card_[a-z]+_\w+)*', s) and not own_key:
                        hits.append((k, k + 4 + slen))
            assert len(hits) == 1, f'{old_card_name}: 衍生卡名字符串找到 {len(hits)} 处'
            prop_spans[name_pidx + 50] = hits[0]
            drops.add(name_pidx + 50)

    # 1) 构建补丁映射: {prop_idx: new_bytes}
    patches = {}

    # 1a) GameplayTags -> 加入 subtype.callback
    add_tag_names = (['subtype.callback'] if add_callback_tag else []) + list(extra_tags or [])
    if add_tag_names:
        add_idx = [ua.add_name(t) for t in add_tag_names]
        if has_existing_tags:
            old_tbytes = cdo[existing_tags_pos:name_pos]
            old_cnt = struct.unpack_from('<i', old_tbytes, 0)[0]
            existing_indices = [struct.unpack_from('<ii', old_tbytes, 4 + k * 8) for k in range(old_cnt)]
            new_ids = [i for i in add_idx if (i, 0) not in existing_indices]
            new_tbytes = (struct.pack('<i', old_cnt + len(new_ids)) + old_tbytes[4:]
                          + b''.join(struct.pack('<ii', i, 0) for i in new_ids))
            patches[existing_tags_pidx] = new_tbytes
            prop_spans[existing_tags_pidx] = (existing_tags_pos, name_pos)
        else:
            # 插入全新的 GameplayTags 属性在 name_pos 之前
            new_tbytes = struct.pack('<i', len(add_idx)) + b''.join(struct.pack('<ii', i, 0) for i in add_idx)
            patches[tags_pidx] = new_tbytes
            prop_spans[tags_pidx] = (name_pos, name_pos)

    # 1b) title & Text (使用 callback_cards namespace + new_card_name_title / _text)
    if new_title_en is not None and (name_pidx + 1) in prop_spans:
        s_off, e_off = prop_spans[name_pidx + 1]
        flags = struct.unpack_from('<i', cdo, s_off)[0]
        patches[name_pidx + 1] = _write_ftext_base(flags, 'callback_cards', f'{new_card_name}_title', new_title_en)

    if new_text_en is not None and (name_pidx + 11) in prop_spans:
        s_off, e_off = prop_spans[name_pidx + 11]
        flags = struct.unpack_from('<i', cdo, s_off)[0]
        patches[name_pidx + 11] = _write_ftext_base(flags, 'callback_cards', f'{new_card_name}_text', new_text_en)

    for relative, value in ((3, attack), (5, defense), (7, faction), (8, kredits), (13, operation_cost)):
        if value is None:
            continue
        field = name_pidx + relative
        if field not in prop_spans:
            previous = max(index for index in prop_spans if name_pidx < index < field)
            offset = prop_spans[previous][1]
            prop_spans[field] = (offset, offset)
        patches[field] = struct.pack('<B' if relative == 7 else '<i', value)

    # 1d) buffs 专用: 插入 hasFury = True (rel = +45,即 pidx = name_pidx + 45 = 47)
    fury_insert = None
    if add_has_fury:
        # 1.62 基类在 hasFury 之前多了一个新属性（selectSecondTargetOnPlayedFromHand），序号后移 1；写成 +45 会把 hasAlpine（山地）打开
        fury_pidx = name_pidx + (46 if CARD_SHIFT else 45)
        # 定位 usedTriggers (pidx = name_pidx + 29 = 31) 的结束位置（即 SoftObjectProperty `Image` `01 00 00 00 00 00 00 00` 之前）
        # 在 buffs 中, prop 31 (usedTriggers) 结束在 `t_buffs` SoftObjectPath 之前 (`01 00 00 00 00 00 00 00 <t_buffs_idx>`)
        t_idx = ua.find_name('/Game/Assets/Textures/Images/Britain/NavalWarfare/t_buffs')
        if t_idx == -1:
            t_idx = ua.find_name('t_buffs')
        # 直接按 buffs props 从 prop 15 走到 prop 31 结束:
        q = p  # right after prop 13 (operationCost)
        q += 1  # prop 20 (rarity = 01)
        q += 1  # prop 24 (cardSet = 13)
        q += 1  # prop 29 (EffectType = 0d)
        ut_cnt = struct.unpack_from('<i', cdo, q)[0]
        q += 4 + ut_cnt * 8  # prop 31 (usedTriggers)
        fury_insert = (fury_pidx, q, b'\x01')

    # 2) 重建新 props 列表与新 CDO 体
    new_props = [(index, 0 if index in patches else zero) for index, zero in props]
    for d in drops:
        patches[d] = b''
    new_props = [x for x in new_props if x[0] not in drops]
    existing_pidxs = {idx for idx, _ in new_props}
    for pidx in patches:
        if pidx not in existing_pidxs and pidx not in drops:
            new_props.append((pidx, 0))
    if fury_insert is not None:
        fury_pidx, fury_off, fury_bytes = fury_insert
        if fury_pidx not in existing_pidxs:
            new_props.append((fury_pidx, 0))
        patches[fury_pidx] = fury_bytes
        prop_spans[fury_pidx] = (fury_off, fury_off)
    new_props.sort(key=lambda x: x[0])

    # 按 span 偏移顺序替换 CDO body (cdo[cur:])
    body_ops = []
    for pidx, new_b in patches.items():
        s_off, e_off = prop_spans[pidx]
        body_ops.append((s_off, e_off, new_b))
    body_ops.sort(key=lambda x: (x[0], x[1]))

    new_body = bytearray()
    prev = cur
    for s_off, e_off, new_b in body_ops:
        assert s_off >= prev
        new_body += cdo[prev:s_off]
        new_body += new_b
        prev = e_off
    new_body += cdo[prev:]

    # 3) 若有 spawnCardName 替换需求，在 new_body 中按 FString length-prefixed 方式替换
    if spawn_card_replacements:
        nb_bytes = bytes(new_body)
        # 查找含 ; 或 card_ 的 FString
        for old_s, new_s in spawn_card_replacements.items():
            # 在 CDO 的 spawnCardName FString 中查找 old_s（注意可能是单独一个，也可能是分号分隔的多个）
            # 遍历所有以 int32 len 开头的 ASCII 字符串位置，或者精准匹配带分号边界
            idx_pos = 0
            while True:
                hit = nb_bytes.find(old_s.encode('ascii'), idx_pos)
                if hit == -1:
                    break
                # 往前找该 FString 的 length 头（最多回溯 300 字节）
                found_hdr = -1
                for back in range(4, min(300, hit + 1)):
                    cand = hit - back
                    slen = struct.unpack_from('<i', nb_bytes, cand)[0]
                    if 8 <= slen <= 300 and cand + 4 + slen <= len(nb_bytes) and nb_bytes[cand + 4 + slen - 1] == 0:
                        raw_str = nb_bytes[cand + 4:cand + 4 + slen - 1]
                        if all(32 <= ch < 127 for ch in raw_str):
                            s_full = raw_str.decode('ascii')
                            # 仅替换 spawnCardName（避免误伤 _title/_text/_history/_photo）
                            if not s_full.endswith(('_title', '_text', '_history', '_photo')) and s_full != 'card_britain' and s_full != 'card_germany':
                                found_hdr = cand
                                break
                if found_hdr != -1:
                    slen = struct.unpack_from('<i', nb_bytes, found_hdr)[0]
                    s_full = nb_bytes[found_hdr + 4:found_hdr + 4 + slen - 1].decode('ascii')
                    parts = s_full.split(';')
                    new_parts = [spawn_card_replacements.get(pt, pt) for pt in parts]
                    new_full = ';'.join(new_parts)
                    if new_full != s_full:
                        nb_bytes = nb_bytes[:found_hdr] + write_fstring(new_full) + nb_bytes[found_hdr + 4 + slen:]
                        idx_pos = found_hdr + 4 + len(new_full) + 1
                        continue
                idx_pos = hit + len(old_s)
        new_body = bytearray(nb_bytes)

    new_hdr = encode_uv_header(new_props)
    ua.export_blobs[1] = bytearray(new_hdr + bytes(new_body))


def remap_card_props_to_new_base(ua, fields_json_path):
    """把旧基座（1.61）上烤出的卡牌蓝图 CDO 的无版本属性序号，映射到新官方基座（1.62）的 BaseCardObject 属性序。
    原因：无版本序列化按“属性在类里的序号”存取，1.62 在 BaseCardObject 里插入了 3 个属性
    （selectSecondTargetOnPlayedFromHand / secondTarget / secondTargetOverride），旧资产不重映射会整体错位读取。
    映射规则：序号 0 是 DataAsset 的字段（不变）；1..N 是 BaseCardObject 的字段，按字段名在新旧顺序表里换算；
    N 之后是蓝图子类自己的字段，整体后移新旧字段数之差。值区不变（顺序保持单调）。fields_json 见 work_next/basecard_fields.json。"""
    import json as _json
    j = _json.load(open(fields_json_path, encoding='utf-8'))
    old, new = j['old'], j['new']
    newidx = {n: i for i, n in enumerate(new)}
    if (ua.pkg_flags & 0x2000) == 0:
        return          # 带版本的属性标签资产（按名字存取）无需也不能按无版本头重映射
    cdo = bytes(ua.export_blobs[1])
    pos, props = parse_uv_header(cdo, 0)
    # 个别 COMET 卡（如 B-26 布列塔尼大队）的基类属性序整体比常规卡高若干位：Name/title/Type 三个属性必存在且连续，
    # 以此锚定偏移 sh（常规卡 Name=2,title=3,Type=4 → sh=0）
    pset = {p for p, _ in props}
    sh = next((k for k in range(0, 8) if {2 + k, 3 + k, 4 + k} <= pset), 0)
    out = []
    for p, z in props:
        if p == 0:
            q = 0
        elif p - sh <= len(old):
            q = newidx[old[p - sh - 1]] + 1
        else:
            q = p - sh + len(new) - len(old)
        out.append((q, z))
    # 旧基座里未写出 rarity 的卡沿用基类默认值（Standard=0）；1.62 基类默认值变了会导致稀有度显示异常，
    # 所以缺失时显式补一个“零值”条目（零标记不占值区，不影响后续字节）
    ridx = newidx['rarity'] + 1
    if ridx not in {q for q, _ in out}:
        out.append((ridx, 1))
        out.sort()
    assert [q for q, _ in out] == sorted(q for q, _ in out), '映射后序号不再单调'
    ua.export_blobs[1] = bytearray(encode_uv_header(out) + cdo[pos:])


# 构建新官方基座（1.62+）的卡牌资产时置 1：基类属性序号整体偏移，见 set_card_set_in_uasset（名字表里不一定带新属性名，所以由构建脚本显式指定）
CARD_SHIFT = 0


# 手机端“改名版”：libUnreal.so 里把枚举项 4 的名字 Candidate 就地改成 Rollback（值不变），
# 构建脚本把 4 映射到 'ECardSetEnum::Rollback' 即可，不影响默认行为
ENUM_STR_OVERRIDE = {}


def set_card_set_in_uasset(ua: UAsset, card_name: str, new_card_set: int = 4, only_if_not_spawnable: bool = True):
    """
    修改卡牌蓝图 CDO 的 cardSet 枚举值 (例如 4 = ECardSetEnum::Candidate)。
    若 only_if_not_spawnable=True，则保留原 cardSet == 3 (OnlySpawnable) 的衍生卡不动。
    返回 (old_val, new_val)。
    """
    cdo = bytearray(ua.export_blobs[1])
    if (ua.pkg_flags & 0x2000) == 0:
        # Versioned PropertyTag (如部分 COMET 资产)
        idx_cs = ua.find_name('cardSet')
        assert idx_cs != -1, f'{card_name} versioned CDO missing cardSet'
        # 可能有多处字节恰好等于 cardSet 的 FName（落在别的数据里），取其 +61 处确实是枚举值名的那一处
        pos = -1
        scan = bytes(cdo).find(struct.pack('<ii', idx_cs, 0))
        while scan != -1:
            if scan + 65 <= len(cdo):
                ci = struct.unpack_from('<i', cdo, scan + 61)[0]
                if 0 <= ci < len(ua.names) and ua.names[ci].startswith('ECardSetEnum::'):
                    pos = scan
                    break
            scan = bytes(cdo).find(struct.pack('<ii', idx_cs, 0), scan + 1)
        assert pos != -1, f'{card_name} cardSet tag not found'
        old_idx = struct.unpack_from('<i', cdo, pos + 61)[0]
        old_name = ua.names[old_idx]
        if only_if_not_spawnable and old_name == 'ECardSetEnum::OnlySpawnable':
            return (3, 3)
        new_enum_str = ENUM_STR_OVERRIDE.get(new_card_set) or {
            4: 'ECardSetEnum::Candidate',
            6: 'ECardSetEnum::Rollback',   # 手机改名版：枚举 6（原 Expansion1，无人使用）改名 Rollback
            28: 'ECardSetEnum::Rollback',   # 回调套组（PC exe 补丁新增的枚举值）
            27: 'ECardSetEnum::DIY',        # v2.6 常设 DIY 套组（PC exe 补丁新增的枚举值），.kmod 的卡归这里
            7: 'ECardSetEnum::DIY',         # 手机 v2.6 改名版：枚举 7（原 Expansion2）改名 DIY（patch_enum_rollback.patch_diy）
        }[new_card_set]
        new_idx = ua.add_name(new_enum_str)
        cdo[pos + 61:pos + 69] = struct.pack('<ii', new_idx, 0)
        ua.export_blobs[1] = cdo
        return (old_name, new_enum_str)

    cur, props = parse_uv_header(bytes(cdo), 0)
    idx_cn = ua.find_name(card_name)
    np = -1
    if idx_cn != -1:
        np = bytes(cdo).find(struct.pack('<ii', idx_cn, 0), cur)
    if np == -1:
        # 名字以 _数字 结尾时，引擎把它存成 (基名, 数字+1)，NameMap 里只有基名
        mm = re.match(r'^(.+)_([1-9]\d*)$', card_name)
        if mm:
            bi = ua.find_name(mm.group(1))
            if bi != -1:
                np = bytes(cdo).find(struct.pack('<ii', bi, int(mm.group(2)) + 1), cur)
    assert np != -1, f'{card_name} Name FName not found in CDO'

    between = bytes(cdo[cur:np])
    # 第 0 号属性是 UberGraphFrame（2 字节）；没有事件图的卡没有它，第 0 号会是标签（patch_card_cdo 新加的）
    has_ubergraph = any(ua.get_export_name(k).startswith('ExecuteUbergraph_') for k in range(len(ua.exports)))
    pos_b = 2 if props[0][0] == 0 and has_ubergraph else 0
    pi = 1 if props[0][0] == 0 and has_ubergraph else 0
    while pos_b < len(between):
        rem = len(between) - pos_b
        if rem >= 12 and (rem - 4) % 8 == 0:
            cnt = struct.unpack_from('<i', between, pos_b)[0]
            if 1 <= cnt <= 10 and 4 + cnt * 8 == rem:
                pos_b = len(between)
                pi += 1
                break
        pos_b, _ = read_fstring(between, pos_b)
        pi += 1

    name_pidx = props[pi][0]
    pos = np + 8
    cset_off = None
    old_val = None
    # 官方 1.62 起 BaseCardObject 在 selectTargetOnPlayedFromHand 之后新增了 selectSecondTargetOnPlayedFromHand（Bool），
    # 其后的属性序号整体 +1：cardSet 22 -> 23，selectHandCardNotifyText(Text) 21 -> 22，新增的 Bool 在 20，waitWith... 变 21
    shift = 1 if (CARD_SHIFT or ua.find_name('selectSecondTargetOnPlayedFromHand') != -1) else 0
    cset_rel = 22 + shift
    for j in range(pi + 1, len(props)):
        pidx, is_z = props[j]
        if is_z:
            continue
        rel = pidx - name_pidx
        if rel > cset_rel:
            break
        if rel == cset_rel:
            cset_off = pos
            old_val = cdo[pos]
            break
        if rel in (1, 11, 12, 21 + shift):
            pos, _ = _read_ftext_raw(bytes(cdo), pos)
        elif rel in (2, 7, 18, 19, 20) or (shift and rel == 21):
            pos += 1
        elif rel in (3, 4, 5, 6, 8, 9, 10, 13, 14, 17):
            pos += 4
        else:
            raise ValueError(f'{card_name} unexpected rel={rel}')

    assert cset_off is not None, f'{card_name} cardSet prop (rel=22) not found in CDO'
    if only_if_not_spawnable and old_val == 3:
        return (3, 3)
    cdo[cset_off] = new_card_set
    ua.export_blobs[1] = cdo
    return (old_val, new_card_set)


def fix_on_played_from_hand_params(ua: UAsset) -> bool:
    """1.62 的 BaseCardObject.OnPlayedFromHand 有 2 个形参(targetCard, secondTargetCard)，
    Comet 旧卡的覆盖函数只声明 1 个：游戏蓝图按 2 个实参调用，CallFunction 读第 2 个实参时被调函数
    形参链已取空，空指针闪退。这里给只有 1 个形参的覆盖补上 secondTargetCard（ObjectProperty，
    复制第 1 个形参的记录，只换名字）。脚本不读第 2 个参数，不需要改字节码。返回是否做了修改。

    函数导出头部布局（已用官方 2 参覆盖核对）：
      [前缀 6 或 13 字节][SuperStruct int32][子对象数 int32][属性数 int32][属性记录 × N][脚本大小 u32][存储大小 u32]…
    每条属性记录 51 字节：类型 FName(8) 名字 FName(8) 对象标志(4) ArrayDim(4) ElementSize(4)
      PropertyFlags(8) RepIndex(2) RepNotifyFunc FName(8) 复制条件(1) PropertyClass 包索引(4)。
    """
    REC = 51
    changed = False
    for ei in range(len(ua.exports)):
        if ua.get_export_name(ei) != 'OnPlayedFromHand':
            continue
        cls_idx = struct.unpack_from('<i', ua.exports[ei], 0)[0]
        if cls_idx >= 0 or ua.names[ua.imports[-cls_idx - 1][5]] != 'Function':
            continue
        blob = bytearray(ua.export_blobs[ei])
        # 前缀长度：常规资产 6 字节；带版本属性标签的资产(yank/monastyr 等，pkg_flags & 0x2000 == 0)是 13 字节
        hit = None
        for pre in (6, 13):
            if pre + 12 > len(blob):
                continue
            n = struct.unpack_from('<i', blob, pre + 8)[0]
            end = pre + 12 + REC * n
            if 0 < n < 64 and end + 8 <= len(blob):
                sbc, ssz = struct.unpack_from('<II', blob, end)
                if ssz >= sbc > 0 and end + 8 + ssz <= len(blob) and blob[end + 8 + ssz - 1] == 0x53:
                    hit = (pre, n, end)
                    break
        assert hit, 'OnPlayedFromHand 头部布局与预期不符'
        pre, nprops, end = hit
        if nprops != 1:
            continue
        rec = bytearray(blob[pre + 12:pre + 12 + REC])
        assert ua.names[struct.unpack_from('<i', rec, 0)[0]] == 'ObjectProperty'
        name2 = ua.add_name('secondTargetCard')
        struct.pack_into('<ii', rec, 8, name2, 0)
        blob[end:end] = rec
        struct.pack_into('<i', blob, pre + 8, 2)
        ua.export_blobs[ei] = blob
        changed = True
    return changed
