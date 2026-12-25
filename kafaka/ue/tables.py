# -*- coding: utf-8 -*-
"""共享表补丁函数（由 tools/vendor_ue.py 从开发树构建脚本抽取生成，勿手改）。"""
import os
import struct

from kafaka.ue.ue4_uasset import UAsset, read_fstring, write_fstring, parse_uv_header

BUFF_TEXT_TABLE = 'kards/Content/Structs/Localization/T_buffTextLocalize'
BUFF_TEXT_TEMPLATE_ROW = 'custom_card_event_front_formation'


# 来源：pc/build_callback_pak.py
def _patch_deck_code_table(uasset_path: str, out_uasset_path: str, add_rows: list):
    """
    基于现版 deckCodeIDsTable2.uasset/.uexp，在末尾增量追加 add_rows=[(card_name, code2), ...]
    注意若 card_name 已存在则覆盖其 code2；若不存在则新增 Row。
    """
    ua = UAsset.from_file(uasset_path)
    e = bytes(ua.export_blobs[0])
    # Format: 00 03 fb ff ff ff 00 00 00 00 [row_count(4)] [rows...] c1 83 2a 9e
    hdr_prefix = e[:10]
    row_count = struct.unpack_from('<i', e, 10)[0]
    cur = 14
    rows = []
    for _ in range(row_count):
        r_idx, r_num = struct.unpack_from('<ii', e, cur); cur += 8
        # read unversioned header
        u16 = struct.unpack_from('<H', e, cur)[0]; cur += 2
        has_zero = (u16 >> 7) & 1
        if has_zero:
            mask = e[cur]; cur += 1
        else:
            mask = 0
        s1 = ''
        s2 = ''
        v3 = None
        if not (has_zero and (mask & 1)):
            cur, s1 = read_fstring(e, cur)
        if not (has_zero and (mask & 2)):
            cur, s2 = read_fstring(e, cur)
        if not (has_zero and (mask & 4)):
            v3 = struct.unpack_from('<i', e, cur)[0]; cur += 4
        rows.append((ua.names[r_idx], r_num, s1, s2, v3))
    assert cur == len(e), (cur, len(e))

    add_codes = {code2: card_name for card_name, code2 in add_rows}
    rows = [
        r for r in rows
        if not (r[3] in add_codes and r[2] != add_codes[r[3]] and r[2].startswith('test_card_'))
    ]
    existing = {r[2]: i for i, r in enumerate(rows)}
    for card_name, code2 in add_rows:
        if card_name in existing:
            idx = existing[card_name]
            rn, rnum, s1, _, v3 = rows[idx]
            rows[idx] = (rn, rnum, card_name, code2, v3)
        else:
            rows.append((card_name, 0, card_name, code2, None))

    out_e = bytearray(hdr_prefix)
    out_e += struct.pack('<i', len(rows))
    for rname, rnum, s1, s2, v3 in rows:
        nidx = ua.add_name(rname)
        out_e += struct.pack('<ii', nidx, rnum)
        if v3 is None:
            # 0x80 0x07 0x04 -> HasAnyZeroes=1, IsLast=1, ValueNum=3, ZeroMask=0x04 (field 2 is zero)
            out_e += b'\x80\x07\x04'
            out_e += write_fstring(s1) + write_fstring(s2)
        else:
            out_e += b'\x00\x07'
            out_e += write_fstring(s1) + write_fstring(s2) + struct.pack('<i', v3)

    ua.export_blobs[0] = out_e
    ua.save_file(out_uasset_path)
    return len(rows)


# 来源：pc/build_callback_pak.py
def _patch_gameplay_tags_table(uasset_path: str, out_uasset_path: str):
    ua = UAsset.from_file(uasset_path)
    e = bytes(ua.export_blobs[0])
    # Format: e[:10] + row_count(4) + rows...
    hdr = e[:10]
    row_count = struct.unpack_from('<i', e, 10)[0]
    cur = 14
    rows = []
    for _ in range(row_count):
        r_idx, r_num = struct.unpack_from('<ii', e, cur); cur += 8
        u16 = struct.unpack_from('<H', e, cur)[0]; cur += 2
        has_zero = (u16 >> 7) & 1
        mask = e[cur] if has_zero else 0
        if has_zero:
            cur += 1
        tag_f = None
        dev_s = ''
        if not (has_zero and (mask & 1)):
            tag_f = struct.unpack_from('<ii', e, cur); cur += 8
        if not (has_zero and (mask & 2)):
            cur, dev_s = read_fstring(e, cur)
        rows.append((ua.names[r_idx], r_num, ua.names[tag_f[0]] if tag_f else None, tag_f[1] if tag_f else 0, dev_s))
    assert cur == len(e), (cur, len(e))

    if not any(r[2] == 'subtype.callback' for r in rows):
        rows.append(('subtype14', 0, 'subtype.callback', 0, 'Callback card subtype'))

    out_e = bytearray(hdr)
    out_e += struct.pack('<i', len(rows))
    for rname, rnum, tname, tnum, dev_s in rows:
        ridx = ua.add_name(rname)
        out_e += struct.pack('<ii', ridx, rnum)
        # ValueNum=2 -> (2 << 9) | (1 << 8) = 0x0500
        if dev_s:
            out_e += b'\x00\x05'
            tidx = ua.add_name(tname)
            out_e += struct.pack('<ii', tidx, tnum)
            out_e += write_fstring(dev_s)
        else:
            out_e += b'\x80\x05\x02'
            tidx = ua.add_name(tname)
            out_e += struct.pack('<ii', tidx, tnum)
    ua.export_blobs[0] = out_e
    ua.save_file(out_uasset_path)


# 来源：pc/build_callback_pak.py
def _patch_card_images_table(uasset_path: str, out_uasset_path: str, new_to_orig: dict):
    """
    基于现版 DT_CardImages 增量克隆 46 张回调卡的图片映射行。
    new_to_orig: {callback_card_name: orig_card_name}
    """
    ua = UAsset.from_file(uasset_path)
    e = bytes(ua.export_blobs[0])
    hdr = e[:10]
    row_count = struct.unpack_from('<I', e, 10)[0]
    cur = 14
    rows = []
    orig_payloads = {}
    for _ in range(row_count):
        ni, nn = struct.unpack_from('<ii', e, cur); cur += 8
        rname = ua.names[ni] + (f'_{nn - 1}' if nn else '')
        row_start = cur
        p, props = parse_uv_header(e, cur)
        cur = p
        for pidx, is_z in props:
            if is_z:
                continue
            if pidx in (0, 2):
                cur += 16
                cur, _ = read_fstring(e, cur)
            elif pidx == 1:
                cur += 1
            elif pidx == 4:
                cur, _ = read_fstring(e, cur)
            else:
                raise ValueError(f'DT_CardImages unexpected pidx={pidx} in {rname}')
        payload = e[row_start:cur]
        rows.append((ua.names[ni], nn, payload))
        orig_payloads[rname] = payload
    assert cur == len(e), (cur, len(e))

    existing = {r[0] + (f'_{r[1] - 1}' if r[1] else ''): i for i, r in enumerate(rows)}
    added = 0
    for cb_name, orig_name in sorted(new_to_orig.items()):
        assert orig_name in orig_payloads, f'Original card missing in DT_CardImages: {orig_name}'
        payload = orig_payloads[orig_name]
        if cb_name in existing:
            idx = existing[cb_name]
            rn, rnum, _ = rows[idx]
            rows[idx] = (rn, rnum, payload)
        else:
            rows.append((cb_name, 0, payload))
            added += 1

    out_e = bytearray(hdr)
    out_e += struct.pack('<I', len(rows))
    for rname, rnum, payload in rows:
        nidx = ua.add_name(rname)
        out_e += struct.pack('<ii', nidx, rnum)
        out_e += payload
    ua.export_blobs[0] = out_e
    ua.save_file(out_uasset_path)
    return len(rows), added


# 来源：pc/build_comet_diy_test.py
def _apply_custom_art(path, art):
    """把 DT_CardImages 里这些卡的行换成指向 Comet DIY 贴图（以牛津行为模板，改 4 个 FName 索引）。"""
    ua = UAsset.from_file(path)
    e = bytes(ua.export_blobs[0])
    hdr = e[:10]
    rc = struct.unpack_from('<I', e, 10)[0]
    cur = 14
    rows = []
    for _ in range(rc):
        ni, nn = struct.unpack_from('<ii', e, cur)
        cur += 8
        s = cur
        p, props = parse_uv_header(e, cur)
        cur = p
        for pidx, z in props:
            if z:
                continue
            if pidx in (0, 2):
                cur += 16
                cur, _ = read_fstring(e, cur)
            elif pidx == 1:
                cur += 1
            elif pidx == 4:
                cur, _ = read_fstring(e, cur)
        rows.append([ni, nn, e[s:cur]])
    assert cur == len(e)
    tpl = None
    for ni, nn, pl in rows:
        if ua.names[ni] == 'card_unit_oxford' and nn == 0:
            tpl = pl
    assert tpl is not None and len(tpl) == 47, 'oxford 模板行异常'
    done = 0
    for r in rows:
        nm = ua.names[r[0]] + (f'_{r[1] - 1}' if r[1] else '')
        if nm in art:
            pkg, stem = art[nm]
            pi, si = ua.add_name(pkg), ua.add_name(stem)
            pl = bytearray(tpl)
            for off in (3, 23):                 # 两处软引用：包路径
                struct.pack_into('<ii', pl, off, pi, 0)
            for off in (11, 31):                # 两处软引用：资产名
                struct.pack_into('<ii', pl, off, si, 0)
            r[2] = bytes(pl)
            done += 1
    out = bytearray(hdr) + struct.pack('<I', len(rows))
    for ni, nn, pl in rows:
        out += struct.pack('<ii', ni, nn) + pl
    ua.export_blobs[0] = out
    ua.save_file(path)
    return done


# 来源：android/selfpack/integ/build_android_callback_pak.py
def _patch_buff_text_table(uasset_path: str, out_uasset_path: str, rows: list):
    """T_buffTextLocalize 末尾追加行。rows: [(行名, 本地化命名空间, 键, 英文原文)]。
    行结构照模板行：无版本属性头 + 零值掩码，第 1 个属性是 FText（Base 历史：命名空间/键/原文），其后的字节原样照抄。
    行名已存在的跳过。返回总行数"""
    from kafaka.ue.ue4_uasset import UAsset

    def fstr(s):
        b = s.encode('ascii') + b'\x00'
        return struct.pack('<i', len(b)) + b

    def skip_fstr(b, p):
        n = struct.unpack_from('<i', b, p)[0]
        return p + 4 + (n if n >= 0 else -2 * n)

    ua = UAsset.from_file(uasset_path)
    e = bytes(ua.export_blobs[0])
    n_rows = struct.unpack_from('<I', e, 10)[0]
    tpl = struct.pack('<ii', ua.find_name(BUFF_TEXT_TEMPLATE_ROW), 0)
    i = e.find(tpl)
    assert i > 0, '模板行不存在'
    p = i + 8
    head = e[p:p + 3]
    assert head[:2] == b'\x80\x07', head.hex()           # 3 个属性、带零值掩码（掩码 1 字节）
    q = p + 3 + 4 + 1                                      # FText：flags(4) + 历史类型(1, 0=Base)
    assert e[q - 1] == 0
    for _ in range(3):                                     # 命名空间、键、原文
        q = skip_fstr(e, q)
    tail_len = 1                                           # 模板行在 FText 后只有 1 字节（第 3 个属性）
    tail = e[q:q + tail_len]
    existing = set(ua.names)
    out = bytearray(e)
    added = 0
    for rname, ns, key, src in rows:
        if rname in existing:
            continue
        out += struct.pack('<ii', ua.add_name(rname), 0) + head + b'\x00\x00\x00\x00\x00' + fstr(ns) + fstr(key) + fstr(src) + tail
        added += 1
    struct.pack_into('<I', out, 10, n_rows + added)
    ua.export_blobs[0] = bytes(out)
    os.makedirs(os.path.dirname(out_uasset_path), exist_ok=True)
    ua.save_file(out_uasset_path)
    return n_rows + added
