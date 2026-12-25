# -*- coding: utf-8 -*-
"""维护者用：从官方包解出全部卡牌蓝图和卡图骨架到 platform/bases/，打进 SDK 包后作者不需要解包密钥。
官方包版本更新后重跑一次。需要 local.toml 里的 aes_key 和 kafaka_home（只读官方包，不改安装目录）。

    python -X utf8 tools/export_bases.py [官方安卓包 kards-Android_ASTC.pak 的路径]
"""
import os
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
from kafaka import env
from kafaka.sdk.compile import BUNDLED, TEX_TPL


def main():
    tmp = BUNDLED + '.new'
    shutil.rmtree(tmp, ignore_errors=True)
    inc = ['kards/Content/Blueprints/Cards'] + [TEX_TPL + e for e in ('.uasset', '.uexp', '.ubulk')]
    # 核心蓝图：给 show 看原语实现和对局规则（Blueprints/Cards 下的 BP_CardFunctions、BP_BoardCard 已包含）
    inc += [p + e for p in ('kards/Content/BP_GameState_Battle', 'kards/Content/Blueprints/Logic/BP_Logic') for e in ('.uasset', '.uexp')]
    cmd = [env.repak(), '-a', env.aes_key(), 'unpack', '-q', '-o', tmp]
    for i in inc:
        cmd += ['-i', i]
    r = subprocess.run(cmd + [env.official_pak()], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit('解包失败：' + r.stderr)
    n = sum(f.endswith('.uasset') for _, _, fs in os.walk(tmp) for f in fs)
    shutil.rmtree(BUNDLED, ignore_errors=True)
    os.replace(tmp, BUNDLED)
    print(f'已导出 {n} 个蓝图到 {BUNDLED}')
    # 手机卡图骨架（编 android 平台的 .kmod 用）：卡牌蓝图两端字节相同，只有贴图格式不同（安卓是 ASTC）。
    # 参数给官方安卓包 kards-Android_ASTC.pak 的路径；不给就不导，编不了带卡图的手机版
    if len(sys.argv) > 1:
        out = os.path.join(BUNDLED, compile_android_dir())
        r = subprocess.run([env.repak(), '-a', env.aes_key(), 'unpack', '-q', '-o', out,
                            '-i', TEX_TPL + '.uasset', '-i', TEX_TPL + '.uexp', sys.argv[1]], capture_output=True, text=True)
        if r.returncode != 0:
            raise SystemExit('解安卓包失败：' + r.stderr)
        print('已导出手机卡图骨架到', out)


def compile_android_dir():
    from kafaka.sdk.compile import ANDROID_BASES
    return ANDROID_BASES


if __name__ == '__main__':
    main()
