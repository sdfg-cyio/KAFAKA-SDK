# -*- coding: utf-8 -*-
"""
AssetRegistry.bin (UE4.27) 解析与增量追加模块
验证 FStore 的完整结构并支持追加 Blueprint / BlueprintGeneratedClass 条目
"""
import struct
from kafaka.ue.ue4_uasset import ar_name_hash


class AssetRegistryEditor:
    def __init__(self, raw: bytes):
        self.raw = raw
        self._parse()

    def _parse(self):
        b = self.raw
        self.guid = b[:16]
        self.version, self.filter_editor = struct.unpack_from('<II', b, 16)
        assert self.version == 21, self.version
        num_names, num_str_bytes = struct.unpack_from('<II', b, 0x18)
        self.hash_version = struct.unpack_from('<Q', b, 0x20)[0]
        hash_off = 0x28
        hdr_off = hash_off + num_names * 8
        str_off = hdr_off + num_names * 2
        end_names = str_off + num_str_bytes

        self.name_hashes = list(struct.unpack_from(f'<{num_names}Q', b, hash_off))
        self.names = []
        self.name_is_u16 = []
        p = str_off
        for i in range(num_names):
            h0, h1 = b[hdr_off + i * 2], b[hdr_off + i * 2 + 1]
            is_u16 = (h0 >> 7) & 1
            slen = ((h0 & 0x7f) << 8) | h1
            if is_u16:
                s = b[p:p + slen * 2].decode('utf-16-le')
                p += slen * 2
            else:
                s = b[p:p + slen].decode('utf-8', 'replace')
                p += slen
            self.names.append(s)
            self.name_is_u16.append(is_u16)
        assert p == end_names
        self.name_to_idx = {n: i for i, n in enumerate(self.names)}

        # Parse FStore: starts with 0x12345679 and ends at 0x87654321
        assert struct.unpack_from('<I', b, end_names)[0] == 0x12345679
        self.store_hdr = list(struct.unpack_from('<13I', b, end_names + 4))
        # FStore header (UE4.27 FixedTagPrivate::FStoreData):
        #   [0] NumNumberlessNames (2137)     -> 4B each (uint32 FMinimalName)
        #   [1] NumNames (113)                -> 8B each (uint32 idx, uint32 num)
        #   [2] NumNumberlessExportTextPaths (2972) -> 12B each
        #   [3] NumExportTextPaths (108)      -> 16B each
        #   [4] NumLocalizedTexts (2029)      -> 4B each (uint32 offset into TextData) -> Wait: let's verify exact order!
        #   [5] NumAnsiStringOffsets (11365)  -> 4B each
        #   [6] NumWideStringOffsets (37)     -> 4B each
        #   [7] NumTextBytes (760466)
        #   [8] NumAnsiBytes (556498)
        #   [9] NumPairs (262539)             -> 8B each (uint32 Key, uint32 ValueId)
        #  [10] NumNumberlessPairs (0)
        #  [11] NumWideBytes? (160616) -> No, let's inspect in _parse_store!
        pos_end_store_magic = b.find(b'\x21\x43\x65\x87', end_names + 56)
        assert pos_end_store_magic != -1
        self.store_raw_mid = b[end_names + 56:pos_end_store_magic]
        self._parse_store()

        # Parse AssetData array starting right after 0x87654321
        pos = pos_end_store_magic + 4
        cnt = struct.unpack_from('<I', b, pos)[0]
        pos += 4
        self.assets = []
        for _ in range(cnt):
            p0 = pos
            pos, pkg_path = self._read_min_name(b, pos)
            pos, cls_pkg = self._read_min_name(b, pos)
            pos, cls_name = self._read_min_name(b, pos)
            pos, pkg_name = self._read_min_name(b, pos)
            pos, asset_name = self._read_min_name(b, pos)
            tags_handle = struct.unpack_from('<Q', b, pos)[0]
            pos += 8
            bundle_cnt = struct.unpack_from('<I', b, pos)[0]
            pos += 4
            bundles_raw_start = pos
            for _ in range(bundle_cnt):
                pos, _bn = self._read_min_name(b, pos)
                scnt = struct.unpack_from('<I', b, pos)[0]
                pos += 4
                for _ in range(scnt):
                    pos, _sp = self._read_min_name(b, pos)
                    pos, _sa = self._read_min_name(b, pos)
                    slen = struct.unpack_from('<i', b, pos)[0]
                    pos += 4
                    if slen > 0:
                        pos += slen
                    elif slen < 0:
                        pos += (-slen) * 2
            bundles_raw = b[bundles_raw_start:pos]
            chunk_cnt = struct.unpack_from('<I', b, pos)[0]
            pos += 4
            chunks = list(struct.unpack_from(f'<{chunk_cnt}i', b, pos))
            pos += chunk_cnt * 4
            pkg_flags = struct.unpack_from('<I', b, pos)[0]
            pos += 4
            self.assets.append({
                'pkg_path': pkg_path,
                'cls_pkg': cls_pkg,
                'cls_name': cls_name,
                'pkg_name': pkg_name,
                'asset_name': asset_name,
                'tags_handle': tags_handle,
                'bundle_cnt': bundle_cnt,
                'bundles_raw': bundles_raw,
                'chunks': chunks,
                'pkg_flags': pkg_flags,
            })
        self.tail = b[pos:]

    def _parse_store(self):
        h = self.store_hdr
        m = self.store_raw_mid
        self.pairs_off = len(m) - h[9] * 8 - h[10] * 8
        self.pairs = [list(struct.unpack_from('<II', m, self.pairs_off + i * 8)) for i in range(h[9])]
        wide_start = self.pairs_off - h[8] * 2
        ansi_start = wide_start - h[7]
        wide_offs_start = ansi_start - h[6] * 4
        ansi_offs_start = wide_offs_start - h[5] * 4
        etp_start = (h[11] - 4) + h[0] * 4 + h[1] * 8
        assert etp_start <= ansi_offs_start

        self.store_text_data = bytearray(m[:h[11] - 4])
        self.numberless_names = list(struct.unpack_from(f"<{h[0]}I", m, h[11] - 4))
        names_off = (h[11] - 4) + h[0] * 4
        etp_off = names_off + h[1] * 8
        self.store_names_raw = bytearray(m[names_off:etp_off])
        self.num_etps_raw = bytearray(m[etp_off:etp_off + h[2] * 16])
        self.etp_tail_raw = bytearray(m[etp_off + h[2] * 16:ansi_offs_start])
        self.ansi_offsets = list(struct.unpack_from(f'<{h[5]}I', m, ansi_offs_start))
        self.wide_offsets_raw = bytearray(m[wide_offs_start:ansi_start])
        self.ansi_data = bytearray(m[ansi_start:wide_start])
        self.wide_data = bytearray(m[wide_start:self.pairs_off])

    def _add_numberless_name(self, name_str: str) -> int:
        nidx = self.add_name(name_str)
        nn_idx = len(self.numberless_names)
        self.numberless_names.append(nidx)
        return (nn_idx << 3) | 2  # ValueType=2 (NumberlessName)

    def _add_numberless_etp(self, cls_pkg: str, cls_name: str, obj_name: str, pkg_name: str) -> int:
        e_idx = len(self.num_etps_raw) // 16
        self.num_etps_raw += struct.pack(
            '<4I',
            self.add_name(cls_pkg),
            self.add_name(cls_name),
            self.add_name(obj_name),
            self.add_name(pkg_name),
        )
        return (e_idx << 3) | 4  # ValueType=4 (NumberlessExportTextPath)

    def _add_ansi_string(self, s: str) -> int:
        off = len(self.ansi_data)
        self.ansi_data += s.encode('utf-8') + b'\x00'
        aidx = len(self.ansi_offsets)
        self.ansi_offsets.append(off)
        return (aidx << 3) | 0  # ValueType=0 (AnsiString)

    def _read_ansi_by_vid(self, vid: int) -> str:
        if (vid & 7) != 0:
            return ''
        aidx = vid >> 3
        off = self.ansi_offsets[aidx]
        end = self.ansi_data.find(b'\x00', off)
        return self.ansi_data[off:end].decode('utf-8', 'replace')

    def clone_blueprint_card(self, src_pkg_name: str, dst_pkg_path: str, dst_pkg_name: str, dst_card_name: str,
                             override_tags: dict = None):
        """
        基于现有卡牌的 AssetData (Blueprint + BlueprintGeneratedClass) 克隆出新回调卡的资产索引条目。
        override_tags: 可选覆盖标签 (如 {'faction': '...', 'cardSet': '...'})
        """
        src_bp = self.find_asset(src_pkg_name, 'Blueprint')
        src_cls = self.find_asset(src_pkg_name, 'BlueprintGeneratedClass')
        assert src_bp and src_cls, f'Source asset not found in AssetRegistry: {src_pkg_name}'

        dst_cls_name = dst_card_name + '_C'
        p_path = (self.add_name(dst_pkg_path), 0)
        p_name = (self.add_name(dst_pkg_name), 0)
        a_bp = (self.add_name(dst_card_name), 0)
        a_cls = (self.add_name(dst_cls_name), 0)

        vid_primary_name = self._add_numberless_name(dst_card_name)
        vid_card_name_str = self._add_ansi_string(dst_card_name)
        vid_gen_cls = self._add_numberless_etp('/Script/Engine', 'BlueprintGeneratedClass', dst_cls_name, dst_pkg_name)
        extra_vids = {}
        if override_tags:
            for k, v in override_tags.items():
                extra_vids[k] = self._add_ansi_string(v)

        def _clone_pairs(src_th: int, is_bp: bool) -> int:
            s_idx = src_th & 0xffffffff
            s_cnt = (src_th >> 32) & 0x7fffffff
            new_start = len(self.pairs)
            for k in range(s_cnt):
                ki, vp = self.pairs[s_idx + k]
                kname = self.names[ki]
                if kname == 'PrimaryAssetName':
                    vp = vid_primary_name
                elif kname in ('name', 'BlueprintPath', 'ModuleName'):
                    vp = vid_card_name_str
                elif kname in extra_vids:
                    vp = extra_vids[kname]
                elif kname == 'GeneratedClass':
                    vp = vid_gen_cls
                self.pairs.append([ki, vp])
            return (1 << 63) | (s_cnt << 32) | new_start

        bp_th = _clone_pairs(src_bp['tags_handle'], True)
        cls_th = _clone_pairs(src_cls['tags_handle'], False)

        self.assets.append({
            'pkg_path': p_path,
            'cls_pkg': src_bp['cls_pkg'],
            'cls_name': src_bp['cls_name'],
            'pkg_name': p_name,
            'asset_name': a_bp,
            'tags_handle': bp_th,
            'bundle_cnt': 0,
            'bundles_raw': b'',
            'chunks': list(src_bp['chunks']),
            'pkg_flags': src_bp['pkg_flags'],
        })
        self.assets.append({
            'pkg_path': p_path,
            'cls_pkg': src_cls['cls_pkg'],
            'cls_name': src_cls['cls_name'],
            'pkg_name': p_name,
            'asset_name': a_cls,
            'tags_handle': cls_th,
            'bundle_cnt': 0,
            'bundles_raw': b'',
            'chunks': list(src_cls['chunks']),
            'pkg_flags': src_cls['pkg_flags'],
        })

    def build(self) -> bytes:
        # 1. NameBatch
        num_names = len(self.names)
        hashes_buf = struct.pack(f'<{num_names}Q', *self.name_hashes)
        hdrs_buf = bytearray()
        strs_buf = bytearray()
        for s, is_u16 in zip(self.names, self.name_is_u16):
            raw = s.encode('utf-16-le') if is_u16 else s.encode('utf-8')
            slen = len(s)
            h0 = ((is_u16 & 1) << 7) | ((slen >> 8) & 0x7f)
            h1 = slen & 0xff
            hdrs_buf.append(h0)
            hdrs_buf.append(h1)
            strs_buf += raw

        out = bytearray()
        out += self.guid
        out += struct.pack('<II', self.version, self.filter_editor)
        out += struct.pack('<IIQ', num_names, len(strs_buf), self.hash_version)
        out += hashes_buf
        out += hdrs_buf
        out += strs_buf

        # 2. FStore
        h = list(self.store_hdr)
        h[0] = len(self.numberless_names)
        h[2] = len(self.num_etps_raw) // 16
        h[5] = len(self.ansi_offsets)
        h[7] = len(self.ansi_data)
        h[9] = len(self.pairs)

        out += struct.pack('<I13I', 0x12345679, *h)
        out += self.store_text_data
        out += struct.pack(f'<{h[0]}I', *self.numberless_names)
        out += self.store_names_raw
        out += self.num_etps_raw
        out += self.etp_tail_raw
        out += struct.pack(f'<{h[5]}I', *self.ansi_offsets)
        out += self.wide_offsets_raw
        out += self.ansi_data
        out += self.wide_data
        for ki, vp in self.pairs:
            out += struct.pack('<II', ki, vp)
        out += struct.pack('<I', 0x87654321)

        # 3. AssetData array
        out += struct.pack('<I', len(self.assets))
        for a in self.assets:
            out += self._write_min_name(*a['pkg_path'])
            out += self._write_min_name(*a['cls_pkg'])
            out += self._write_min_name(*a['cls_name'])
            out += self._write_min_name(*a['pkg_name'])
            out += self._write_min_name(*a['asset_name'])
            out += struct.pack('<Q', a['tags_handle'])
            out += struct.pack('<I', a['bundle_cnt'])
            out += a['bundles_raw']
            out += struct.pack('<I', len(a['chunks']))
            if a['chunks']:
                out += struct.pack(f'<{len(a["chunks"])}i', *a['chunks'])
            out += struct.pack('<I', a['pkg_flags'])

        out += self.tail
        return bytes(out)

    def find_store_boundaries(self):
        m = self.store_raw_mid
        h = self.store_hdr
        # Scan where ASCII/Wide strings start
        first_bool = m.find(b'False\x00', 250000)
        first_utf16 = -1
        for i in range(500000, self.pairs_off - 4):
            if m[i:i + 4] == b'\x7b\x00\x22\x00':
                first_utf16 = i
                break
        # Note: in UE4.27 FStore::Save:
        #   1) NumberlessNames? No, m[0:160612] was NSLOCTEXT!
        #   Let's check exact boundaries around 261000..320000 and 800000..1400000
        return {
            'first_bool': first_bool,
            'first_utf16': first_utf16,
            'm_261k': m[261000:261300].hex(' '),
            'm_306k': m[306000:307000],
            'pairs_off': self.pairs_off,
        }

    def verify_store_layout(self):
        h = self.store_hdr
        m = self.store_raw_mid
        # Try locating exact offset of every FStore section!
        # Known:
        #   pairs_off = len(m) - h[9]*8
        #   wide_start = pairs_off - h[8]*2
        #   ansi_start = wide_start - h[7]
        wide_start = self.pairs_off - h[8] * 2
        ansi_start = wide_start - h[7]
        print('h=', h)
        print('ansi_start=', ansi_start, 'wide_start=', wide_start, 'pairs_off=', self.pairs_off)
        # Look at ansi_start - h[5]*4:
        # In UE4.27 FStoreData:
        #   h[0] = NumberlessNames (4B)
        #   h[1] = Names (8B)
        #   h[2] = NumberlessExportTextPaths (12B)
        #   h[3] = ExportTextPaths (16B)
        #   h[4] = LocalizedTexts (4B? Wait: 2029 entries! What size each? TextData len=160612!)
        #   h[5] = AnsiStringOffsets (4B? Or WideStringOffsets before AnsiStringOffsets?)
        #   Let's check AnsiStringOffsets[0] = 0! Find 0x00000000 followed by len(first ansi string)!
        # First ansi string at ansi_start = b'TA_Wrap\x00' (len 8 -> second offset = 8!)
        first_off = struct.pack('<II', 0, 8)
        hits = [i for i in range(200000, ansi_start, 4) if m[i:i+8] == first_off]
        print('AnsiStringOffsets start cand (0, 8):', hits)
        for ht in hits:
            print('  ht + h[5]*4 =', ht + h[5]*4, 'diff to ansi_start =', ansi_start - (ht + h[5]*4))
        # Check WideStringOffsets[0]:
        # First wide string at wide_start: let's see length in chars of first wide string
        w0_end = m.find(b'\x00\x00', wide_start)
        print('wide_start first bytes:', m[wide_start:wide_start+32].hex(' '), 'h[6]*4=', h[6]*4, 'h[12]=', h[12])
        # Notice: h[11] = 160616? Wait: what is 265384 - 160612 = 104772!
        # Compare 104772 with: h[0]*4 + h[1]*8 + h[2]*12 + h[3]*16 + h[4]*4 + h[5]*4 + h[6]*4 = 100,568!
        # Difference = 104772 - 100568 = 4204!
        # Wait: 4204 / 4 = 1051! Look: h[2] = 2972 -> 2972*12 = 35664, what if ExportTextPath is 12B or 16B or h[4] is 6B/8B?
        # Look: 4204 ~ h[4]*2 = 2029*2 = 4058! Wait: what is 2029*6 = 12174 vs 2029*4 = 8116? 4204!
        # Let's check m[205728:222000] to find exact boundaries!
        for off in range(160612, 265384, 4):
            v0, v1 = struct.unpack_from('<II', m, off)
            if v0 == 0 and v1 == 8:
                print('Exact (0, 8) at', off, '-> +h[5]*4 =', off + h[5]*4, '-> +h[6]*4 =', off + h[5]*4 + h[6]*4)
        # Also check ExportTextPaths end (where h[3]*16 ends)
        p_etp = 160612 + h[0]*4 + h[1]*8 + h[2]*12
        print('p_etp=', p_etp, 'm[p_etp:p_etp+32]=', m[p_etp:p_etp+32].hex(' '))
        p_after_etp = p_etp + h[3]*16
        print('p_after_etp=', p_after_etp, 'm[p_after_etp:p_after_etp+32]=', m[p_after_etp:p_after_etp+32].hex(' '))
        # Check where LocalizedText offsets end (from p_after_etp)
        print('p_after_etp + h[4]*4 =', p_after_etp + h[4]*4, 'diff to 219924:', 219924 - (p_after_etp + h[4]*4))

    @staticmethod
    def _read_min_name(buf: bytes, pos: int):
        v = struct.unpack_from('<I', buf, pos)[0]
        pos += 4
        if v & 0x80000000:
            num = struct.unpack_from('<I', buf, pos)[0]
            pos += 4
            return pos, (v & 0x7fffffff, num)
        return pos, (v, 0)

    @staticmethod
    def _write_min_name(idx: int, num: int) -> bytes:
        if num != 0:
            return struct.pack('<II', idx | 0x80000000, num)
        return struct.pack('<I', idx)

    def add_name(self, s: str) -> int:
        if s in self.name_to_idx:
            return self.name_to_idx[s]
        idx = len(self.names)
        self.names.append(s)
        try:
            s.encode('ascii')
            is_u16 = 0
        except UnicodeEncodeError:
            is_u16 = 1
        self.name_is_u16.append(is_u16)
        self.name_hashes.append(ar_name_hash(s))
        self.name_to_idx[s] = idx
        return idx

    def find_asset(self, pkg_name: str, cls_name: str):
        pidx = self.name_to_idx.get(pkg_name)
        cidx = self.name_to_idx.get(cls_name)
        pnum = None
        if pidx is None:
            # 以 _数字 结尾的包名（…/card_unit_henschel_he_129）在注册表里存成「基名 + 序号（数字 + 1）」
            import re
            mt = re.match(r'^(.*)_(\d+)$', pkg_name)
            if mt and mt.group(1) in self.name_to_idx:
                pidx, pnum = self.name_to_idx[mt.group(1)], int(mt.group(2)) + 1
        for a in self.assets:
            if a['pkg_name'][0] == pidx and a['cls_name'][0] == cidx and (pnum is None or a['pkg_name'][1] == pnum):
                return a
        return None


if __name__ == '__main__':
    import sys
    with open(sys.argv[1], 'rb') as registry:
        b = registry.read()
    ed = AssetRegistryEditor(b)
    out = ed.build()
    assert out == b, f'AssetRegistry round-trip mismatch: {len(out)} vs {len(b)}'
    print('AssetRegistryEditor lossless round-trip PASSED! len=', len(out))
