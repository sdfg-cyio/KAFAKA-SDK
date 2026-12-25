# -*- coding: utf-8 -*-
"""pak 读写。打包和读 KAFAKA 自己的包（不加密、不压缩的 V11）用纯 Python 的 pakpy，手机上也能跑；
读加密的官方包（作者编译时取底板，要密钥）还是调 repak。"""
import os
import subprocess

from kafaka import env, pakpy

PACK_ARGS = ['--version', 'V11', '--path-hash-seed', '466886451', '--mount-point', '../../../']


def extract(pak_path, rel_files, out_dir, aes=None, missing_ok=False):
    """从 pak 取出文件到 out_dir（保持相对路径），已存在的跳过。返回实际取到的相对路径列表。"""
    reader = None
    if not aes:
        try:
            reader = pakpy.PakReader(pak_path)
        except (ValueError, OSError):
            reader = None                       # 不是 KAFAKA 打的包（压缩、加密索引等），交给 repak
    got = []
    for f in rel_files:
        dst = os.path.join(out_dir, f.replace('/', os.sep))
        if os.path.exists(dst):
            got.append(f)
            continue
        data, err = None, ''
        if reader is not None:
            try:
                data = reader.read(f)
            except ValueError as e:
                err = str(e)
            if data is None and not err:          # 包里没有这个文件
                if missing_ok:
                    continue
                raise RuntimeError(f'{os.path.basename(pak_path)} 里没有 {f}')
        if data is None:
            cmd = [env.repak()] + (['-a', aes] if aes else []) + ['get', pak_path, f]
            r = subprocess.run(cmd, capture_output=True)
            if r.returncode != 0 or not r.stdout:
                if missing_ok:
                    continue
                raise RuntimeError(f'从 {os.path.basename(pak_path)} 取不到 {f}：{err or r.stderr.decode(errors="replace").strip()}')
            data = r.stdout
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        with open(dst, 'wb') as fp:
            fp.write(data)
        got.append(f)
    return got


def pack(stage_dir, out_pak):
    """打不加密、不压缩的 V11 包（和 repak pack PACK_ARGS 的产物格式相同，见 pakpy）"""
    if os.path.exists(out_pak):
        os.remove(out_pak)
    return pakpy.pack(stage_dir, out_pak)
