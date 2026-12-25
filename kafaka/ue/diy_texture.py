# -*- coding: utf-8 -*-
"""给自制卡生成 1.62 PC 版卡图贴图（Texture2D, PF_DXT1, 1024x1024 带 mip 链）。

做法：取一张官方同规格卡图（kards-Windows.pak 里的 CandidateArtwork 贴图，.uasset/.uexp/.ubulk 三件套）做骨架，
只换像素：大 mip（>=128）写进 .ubulk，小 mip 直接写在 .uexp 里，长度完全不变，所以官方的头部/偏移原样可用。
uexp 里每个 mip 的布局（实测）：[4 字节序号][内联时才有的像素数据][SizeX SizeY SizeZ 各 4 字节]。
"""
import os
import struct

import numpy as np
from PIL import Image

from kafaka.ue.ue4_uasset import UAsset


def encode_dxt1(img):
    """RGB 图（H、W 为 4 的倍数）-> DXT1 数据。主轴拟合端点 + 565 量化 + 最近色索引。"""
    a = np.asarray(img.convert('RGB'), dtype=np.float32)
    h, w, _ = a.shape
    nb = (h // 4) * (w // 4)
    blk = a.reshape(h // 4, 4, w // 4, 4, 3).transpose(0, 2, 1, 3, 4).reshape(nb, 16, 3)
    mean = blk.mean(1, keepdims=True)
    cen = blk - mean
    cov = np.einsum('nki,nkj->nij', cen, cen)
    axis = blk.max(1) - blk.min(1)                       # 初始方向：包围盒对角线
    axis = axis + 1e-3
    for _ in range(4):                                   # 幂迭代求主轴
        axis = np.einsum('nij,nj->ni', cov, axis)
        axis /= (np.linalg.norm(axis, axis=1, keepdims=True) + 1e-6)
    t = np.einsum('nki,ni->nk', cen, axis)
    lo = mean[:, 0] + axis * t.min(1, keepdims=True)
    hi = mean[:, 0] + axis * t.max(1, keepdims=True)

    def q565(c):
        c = np.clip(np.rint(c), 0, 255)
        r = np.rint(c[:, 0] * 31 / 255).astype(np.int32)
        g = np.rint(c[:, 1] * 63 / 255).astype(np.int32)
        b = np.rint(c[:, 2] * 31 / 255).astype(np.int32)
        return (r << 11) | (g << 5) | b

    def expand(v):
        r, g, b = (v >> 11) & 31, (v >> 5) & 63, v & 31
        return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], 1).astype(np.float32)

    c0, c1 = q565(hi), q565(lo)
    sw = c0 < c1
    c0, c1 = np.where(sw, c1, c0), np.where(sw, c0, c1)  # 保证 c0 >= c1，走 4 色模式
    flat = c0 == c1
    p0, p1 = expand(c0), expand(c1)
    pal = np.stack([p0, p1, (2 * p0 + p1) / 3, (p0 + 2 * p1) / 3], 1)     # (nb,4,3)
    d = ((blk[:, :, None, :] - pal[:, None, :, :]) ** 2).sum(-1)           # (nb,16,4)
    idx = d.argmin(-1).astype(np.uint32)
    idx[flat] = 0
    bits = np.zeros(nb, dtype=np.uint32)
    for k in range(16):
        bits |= idx[:, k] << (2 * k)
    out = np.zeros(nb, dtype=[('c0', '<u2'), ('c1', '<u2'), ('b', '<u4')])
    out['c0'], out['c1'], out['b'] = c0, c1, bits
    return out.tobytes()


def _mip_dims(w, h, m):
    return max(1, w >> m), max(1, h >> m)


def _mip_bytes(w, h):
    return max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * 8


def _encode_chain(img, w, h, n):
    """生成 n 层 mip 的 DXT1 数据列表；不足 4 的小 mip 补到 4x4 再编码（引擎同样按整块存）。"""
    base = img.convert('RGB').resize((w, h), Image.LANCZOS)
    out = []
    for m in range(n):
        mw, mh = _mip_dims(w, h, m)
        im = base.resize((mw, mh), Image.BOX if m else Image.LANCZOS) if (mw, mh) != (w, h) else base
        if mw < 4 or mh < 4:
            im = im.resize((max(4, mw), max(4, mh)), Image.NEAREST)
        out.append(encode_dxt1(im))
    return out


def build_texture(tpl_prefix, img, new_pkg, new_stem, out_prefix):
    """tpl_prefix：模板贴图路径（不带扩展名）；img：PIL 图；new_pkg：新的 /Game/... 包路径；
    out_prefix：产物路径（不带扩展名），写出 .uasset/.uexp/.ubulk。"""
    ua = UAsset.from_file(tpl_prefix + '.uasset')
    blob = bytearray(ua.export_blobs[0])
    i = blob.find(b'PF_DXT1')
    assert i > 16, '模板不是 DXT1'
    w, h = struct.unpack_from('<ii', blob, i - 16)
    assert w % 4 == 0 and h % 4 == 0, (w, h)
    p = i + 8
    first, nmip = struct.unpack_from('<ii', blob, p)
    p += 8
    assert first == 0
    mips = _encode_chain(img, w, h, nmip)
    bulk = bytearray()
    for m in range(nmip):
        mw, mh = _mip_dims(w, h, m)
        n = _mip_bytes(mw, mh)
        assert len(mips[m]) == n, (m, len(mips[m]), n)
        (idx,) = struct.unpack_from('<I', blob, p)
        assert idx == m, ('mip 序号不符', m, idx)
        p += 4
        if bytes(blob[p:p + 12]) == struct.pack('<iii', mw, mh, 1):    # 数据在 .ubulk
            bulk += mips[m]
        else:                                                           # 数据内联在 uexp
            blob[p:p + n] = mips[m]
            p += n
            assert bytes(blob[p:p + 12]) == struct.pack('<iii', mw, mh, 1), ('内联 mip 尺寸校验失败', m)
        p += 12
    old_bulk = open(tpl_prefix + '.ubulk', 'rb').read()
    assert len(bulk) == len(old_bulk), (len(bulk), len(old_bulk))

    old_pkg = next(n for n in ua.names if n.startswith('/Game/'))
    old_stem = old_pkg.rsplit('/', 1)[-1]
    ua.export_blobs[0] = blob
    ua.replace_name(old_pkg, new_pkg)
    ua.replace_name(old_stem, new_stem)
    os.makedirs(os.path.dirname(out_prefix), exist_ok=True)
    ua.save_file(out_prefix + '.uasset')
    open(out_prefix + '.ubulk', 'wb').write(bytes(bulk))
    chk = UAsset.from_file(out_prefix + '.uasset')
    assert chk.find_name(new_stem) != -1 and chk.find_name(new_pkg) != -1
    return (w, h, nmip)


def build_texture_astc(tpl_prefix, img, new_pkg, new_stem, out_prefix):
    """手机版卡图：骨架是官方安卓包的同一张卡图（PF_ASTC_12x12、1024x1024、单 mip、像素内联在 .uexp，没有 .ubulk），
    只换像素，长度不变。写出 .uasset/.uexp。要 astc-encoder-py（pip 包名，模块名 astc_encoder）"""
    import astc_encoder as ac
    ua = UAsset.from_file(tpl_prefix + '.uasset')
    blob = bytearray(ua.export_blobs[0])
    i = blob.find(b'PF_ASTC_')
    assert i > 16, '模板不是 ASTC'
    n = struct.unpack_from('<i', blob, i - 4)[0]
    pf = bytes(blob[i:i + n - 1]).decode()
    bx, by = (int(v) for v in pf[len('PF_ASTC_'):].split('x'))
    w, h = struct.unpack_from('<ii', blob, i - 16)
    p = i + n
    first, nmip = struct.unpack_from('<ii', blob, p)
    assert first == 0 and nmip == 1, ('安卓模板应只有 1 个 mip', first, nmip)
    p += 8
    assert struct.unpack_from('<I', blob, p)[0] == 0
    p += 4
    size = ((w + bx - 1) // bx) * ((h + by - 1) // by) * 16
    assert bytes(blob[p + size:p + size + 12]) == struct.pack('<iii', w, h, 1), '像素应内联在 uexp'
    im = img.convert('RGBA').resize((w, h), Image.LANCZOS)
    cfg = ac.ASTCConfig(ac.ASTCProfile.LDR, bx, by, 1, ac.ASTCQualityPreset.MEDIUM)
    data = ac.ASTCContext(cfg).compress(ac.ASTCImage(ac.ASTCType.U8, w, h, 1, im.tobytes()), ac.ASTCSwizzle.from_str('RGBA'))
    assert len(data) == size, (len(data), size)
    blob[p:p + size] = data

    old_pkg = next(nm for nm in ua.names if nm.startswith('/Game/'))
    old_stem = old_pkg.rsplit('/', 1)[-1]
    ua.export_blobs[0] = blob
    ua.replace_name(old_pkg, new_pkg)
    ua.replace_name(old_stem, new_stem)
    os.makedirs(os.path.dirname(out_prefix), exist_ok=True)
    ua.save_file(out_prefix + '.uasset')
    chk = UAsset.from_file(out_prefix + '.uasset')
    assert chk.find_name(new_stem) != -1 and chk.find_name(new_pkg) != -1
    return (w, h, pf)
