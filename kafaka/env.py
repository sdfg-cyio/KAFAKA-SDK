# -*- coding: utf-8 -*-
"""本机环境：KAFAKA 安装目录、官方 pak、解包密钥、repak 工具。
优先读环境变量，其次读 platform/local.toml（本机私有，不进仓库）。

local.toml 示例：
    kafaka_home = "D:/games/KAFAKA-2.5"     # KAFAKA 安装目录（里面有 KAFAKA/、work/、proxy/）
    aes_key     = "..."                     # 官方 pak 的解包密钥（作者编译时从官卡克隆要用）
    repak       = "D:/tools/repak/repak.exe"
"""
import os
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
PLATFORM = os.path.abspath(os.path.join(HERE, '..'))
LOCAL = os.path.join(PLATFORM, 'local.toml')

_cfg = None


def _load():
    global _cfg
    if _cfg is None:
        _cfg = {}
        if os.path.exists(LOCAL):
            with open(LOCAL, 'rb') as f:
                _cfg = tomllib.load(f)
    return _cfg


def get(key, env, required=True):
    v = os.environ.get(env) or _load().get(key)
    if required and not v:
        raise SystemExit(f'缺少配置 {key}：设置环境变量 {env}，或写进 {LOCAL}')
    return v


def home(required=True):
    v = get('kafaka_home', 'KAFAKA_HOME', required)
    return os.path.abspath(v) if v else None


def aes_key():
    return get('aes_key', 'KAFAKA_AES')


def repak():
    bundled = os.path.join(PLATFORM, 'tools', 'repak', 'repak.exe')      # 试用包里自带的 repak
    v = get('repak', 'KAFAKA_REPAK', required=not os.path.exists(bundled))
    return v or bundled


# ---- 安装目录里的固定位置 ----
# 手机上目录布局和电脑不同：手机启动器（PyService）用环境变量 KAFAKA_PAKS_DIR / KAFAKA_WORK_DIR / KAFAKA_MODS_DIR
# 指定，KAFAKA_PLATFORM=android（合并器据此取 .kmod 的手机版资源、用手机的套组编号）
def platform():
    return 'android' if os.environ.get('KAFAKA_PLATFORM') == 'android' else 'pc'


def paks_dir(h=None):
    if os.environ.get('KAFAKA_PAKS_DIR'):
        return os.environ['KAFAKA_PAKS_DIR']
    return os.path.join(h or home(), 'KAFAKA', 'kards', 'Content', 'Paks')


def official_pak(h=None):
    return os.path.join(paks_dir(h), 'kards-Windows.pak')


def callback_pak(h=None):
    return os.path.join(paks_dir(h), 'KAFAKA_Callback_P.pak')


# SDK 自带的 KAFAKA 2.6 卡表和卡组码（work/ 下 5 个 json，按安装目录布局放）：没配 kafaka_home 时 find、AI 卡组检查用它
SNAPSHOT = os.path.join(PLATFORM, 'kafaka_base')


def work_dir(h=None):
    if os.environ.get('KAFAKA_WORK_DIR'):
        return os.environ['KAFAKA_WORK_DIR']
    return os.path.join(h or home(required=False) or SNAPSHOT, 'work')


def mods_dir(h=None):
    if os.environ.get('KAFAKA_MODS_DIR'):
        return os.environ['KAFAKA_MODS_DIR']
    return os.path.join(h or home(), 'mods')


def freedeck_dir(h=None):
    """FreeDeck 码表目录；手机没有 UE4SS（自由组卡在 so 里），返回一个不存在的路径，合并器就不写码表"""
    if platform() == 'android':
        return os.path.join(work_dir(h), '_no_freedeck')
    return os.path.join(h or home(), 'KAFAKA', 'kards', 'Binaries', 'Win64', 'ue4ss', 'Mods', 'FreeDeck', 'Scripts')


def cache_dir():
    d = os.path.join(PLATFORM, '.cache')
    os.makedirs(d, exist_ok=True)
    return d
