# -*- coding: utf-8 -*-
"""纯 Python 读写 UE4.27 pak（V11，不加密、不压缩）。手机上没有 repak，合并器靠它打 DIY 包、读回调包。

布局（照 repak 产出的包逐字节核对过，见 tmp_dbg/test_pakpy.py）：
    [文件记录 × N]   每条 = 53 字节头（偏移 0、大小、原始大小、压缩方式 0、SHA1、标志 0、块大小 0）+ 数据
    [主索引]         挂载点、文件数、路径哈希种子、路径哈希索引和完整目录索引的位置/大小/SHA1、编码后的文件条目
    [路径哈希索引]   {FNV64(小写相对路径 UTF-16LE, 种子): 条目位置}
    [完整目录索引]   {目录: {文件名: 条目位置}}
    [包尾 221 字节]  加密 GUID、是否加密索引、魔数、版本、主索引偏移/大小/SHA1、5 个压缩方式名
"""
import hashlib
import os
import struct

MAGIC = 0x5A6F12E1
VERSION = 11
SEED = 466886451
MOUNT = '../../../'
FOOTER = 16 + 1 + 4 + 4 + 8 + 8 + 20 + 5 * 32


def _fstr(s):
    b = s.encode('ascii') + b'\0'          # 包里路径都是 ASCII（游戏资源路径）
    return struct.pack('<i', len(b)) + b


def path_hash(rel, seed=SEED):
    """UE4.27 FPakFile::HashPath（V11 修过的 FNV64）：小写相对路径的 UTF-16LE 字节"""
    h = (0xcbf29ce484222325 + seed) & 0xFFFFFFFFFFFFFFFF
    for c in rel.lower().encode('utf-16-le'):
        h ^= c
        h = (h * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return h


def _encode_entry(offset, size):
    """不压缩、不加密条目的编码：标志位 31/30/29 = 偏移、原始大小、大小都放得进 32 位"""
    if offset < 1 << 32 and size < 1 << 32:
        return struct.pack('<III', 0xE0000000, offset, size)
    flags = (0x80000000 if offset < 1 << 32 else 0) | (0x40000000 if size < 1 << 32 else 0) | 0x20000000
    return (struct.pack('<I', flags) + struct.pack('<I' if offset < 1 << 32 else '<Q', offset)
            + struct.pack('<I' if size < 1 << 32 else '<Q', size))


def _walk(stage):
    out = []
    for root, _dirs, files in os.walk(stage):
        for fn in files:
            p = os.path.join(root, fn)
            out.append(os.path.relpath(p, stage).replace(os.sep, '/'))
    return sorted(out)


def pack(stage_dir, out_pak, mount=MOUNT, seed=SEED, order=None):
    """把 stage_dir 下的所有文件（相对路径即包内路径）打成 out_pak。order：文件写入顺序（自测对照 repak 用），默认按路径排序"""
    rels = sorted(order or _walk(stage_dir))
    tmp = out_pak + '.tmp'
    enc, locs, pos = bytearray(), {}, {}
    with open(tmp, 'wb') as f:
        for rel in (order or rels):                       # 数据按 order 写；编码条目和两个索引都按路径排序（同 repak）
            with open(os.path.join(stage_dir, rel.replace('/', os.sep)), 'rb') as g:
                data = g.read()
            pos[rel] = (f.tell(), len(data))
            f.write(struct.pack('<qqqI', 0, len(data), len(data), 0) + hashlib.sha1(data).digest() + b'\0' + struct.pack('<I', 0))
            f.write(data)
        for rel in rels:
            locs[rel] = len(enc)
            enc += _encode_entry(*pos[rel])
        index_off = f.tell()

        phi = bytearray(struct.pack('<i', len(rels)))
        for rel in rels:
            phi += struct.pack('<Qi', path_hash(rel, seed), locs[rel])
        phi += struct.pack('<i', 0)                       # 剪枝目录索引：空
        dirs = {'/': {}}
        for rel in rels:
            parts = rel.split('/')
            for i in range(1, len(parts)):
                dirs.setdefault('/'.join(parts[:i]) + '/', {})
            dirs['/'.join(parts[:-1]) + '/' if len(parts) > 1 else '/'][parts[-1]] = locs[rel]
        fdi = bytearray(struct.pack('<i', len(dirs)))
        for d in sorted(dirs):
            fdi += _fstr(d) + struct.pack('<i', len(dirs[d]))
            for fn in sorted(dirs[d]):
                fdi += _fstr(fn) + struct.pack('<i', dirs[d][fn])

        head = _fstr(mount) + struct.pack('<iQ', len(rels), seed)
        prim_len = len(head) + 4 + 36 + 4 + 36 + 4 + len(enc) + 4
        phi_off = index_off + prim_len
        fdi_off = phi_off + len(phi)
        prim = (head + struct.pack('<I', 1) + struct.pack('<qq', phi_off, len(phi)) + hashlib.sha1(phi).digest()
                + struct.pack('<I', 1) + struct.pack('<qq', fdi_off, len(fdi)) + hashlib.sha1(fdi).digest()
                + struct.pack('<i', len(enc)) + enc + struct.pack('<i', 0))
        assert len(prim) == prim_len
        f.write(prim)
        f.write(phi)
        f.write(fdi)
        f.write(bytes(16) + b'\0' + struct.pack('<Iiqq', MAGIC, VERSION, index_off, len(prim))
                + hashlib.sha1(prim).digest() + bytes(5 * 32))
    os.replace(tmp, out_pak)
    return out_pak


class PakReader:
    """读不加密索引的 V11 pak（KAFAKA 自己打的回调包、DIY 包）：文件列表和不压缩文件的内容"""

    def __init__(self, path):
        self.path = path
        with open(path, 'rb') as f:
            f.seek(0, 2)
            n = f.tell()
            f.seek(n - FOOTER)
            ft = f.read(FOOTER)
            enc_idx = ft[16]
            magic, ver, ioff, isize = struct.unpack_from('<Iiqq', ft, 17)
            if magic != MAGIC or ver != VERSION:
                raise ValueError(f'{os.path.basename(path)}: 不是 V11 pak（魔数 {magic:#x} 版本 {ver}）')
            if enc_idx:
                raise ValueError(f'{os.path.basename(path)}: 索引加密了')
            f.seek(ioff)
            prim = f.read(isize)
            p = 0
            ln = struct.unpack_from('<i', prim, p)[0]
            self.mount = prim[p + 4:p + 4 + ln - 1].decode('ascii', 'replace')
            p += 4 + ln
            self.count, self.seed = struct.unpack_from('<iQ', prim, p)
            p += 12
            has_phi = struct.unpack_from('<I', prim, p)[0]
            p += 4 + (36 if has_phi else 0)
            has_fdi = struct.unpack_from('<I', prim, p)[0]
            fdi_off, fdi_size = struct.unpack_from('<qq', prim, p + 4) if has_fdi else (0, 0)
            p += 4 + (36 if has_fdi else 0)
            elen = struct.unpack_from('<i', prim, p)[0]
            self._enc = prim[p + 4:p + 4 + elen]
            if not has_fdi:
                raise ValueError(f'{os.path.basename(path)}: 没有完整目录索引')
            f.seek(fdi_off)
            fdi = f.read(fdi_size)
        self.files = {}
        p = 0
        nd = struct.unpack_from('<i', fdi, p)[0]
        p += 4
        for _ in range(nd):
            ln = struct.unpack_from('<i', fdi, p)[0]
            d = fdi[p + 4:p + 4 + ln - 1].decode('utf-8', 'replace')
            p += 4 + ln
            nf = struct.unpack_from('<i', fdi, p)[0]
            p += 4
            for _ in range(nf):
                ln = struct.unpack_from('<i', fdi, p)[0]
                fn = fdi[p + 4:p + 4 + ln - 1].decode('utf-8', 'replace')
                p += 4 + ln
                loc = struct.unpack_from('<i', fdi, p)[0]
                p += 4
                self.files[(d if d != '/' else '') + fn] = loc

    def _entry(self, loc):
        flags = struct.unpack_from('<I', self._enc, loc)[0]
        p = loc + 4
        if flags & 0x80000000:
            off = struct.unpack_from('<I', self._enc, p)[0]
            p += 4
        else:
            off = struct.unpack_from('<Q', self._enc, p)[0]
            p += 8
        if flags & 0x40000000:
            usize = struct.unpack_from('<I', self._enc, p)[0]
        else:
            usize = struct.unpack_from('<Q', self._enc, p)[0]
        method = (flags >> 23) & 0x3f
        encrypted = (flags >> 22) & 1
        return off, usize, method, encrypted

    def read(self, rel):
        loc = self.files.get(rel)
        if loc is None:
            return None
        if loc < 0:
            raise ValueError(f'{rel}: 条目不在编码表里（这个 pak 不是 KAFAKA 打的）')
        off, usize, method, encrypted = self._entry(loc)
        if method or encrypted:
            raise ValueError(f'{rel}: 压缩或加密的文件读不了')
        with open(self.path, 'rb') as f:
            f.seek(off + 53)
            return f.read(usize)
