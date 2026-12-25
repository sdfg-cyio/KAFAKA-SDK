# -*- coding: utf-8 -*-
"""合并器：把启用的 .kmod 合并成一个 DIY 包。在玩家机器上运行（启动器调用），只做拼表和打包，不编译。

共享表只由这里生成：以当前回调包里的版本为底，加上所有 DIY 卡的行，打进优先级更高的 DIY 包。
回调包本身不动，回调包更新后重新合并即可。

产物：
    Paks/KAFAKA_DIY_9_P.pak           DIY 卡资源 + 改过的共享表（_9_P 的挂载优先级高于回调包的 _P）
    work/diy_cards_data.json          代理侧卡牌数据（带卡组码），代理的 card_db 会读
    FreeDeck/Scripts/card_codes_mods.lua  FreeDeck 码表补充
    mods/code_registry.json           本机卡组码登记表（codes.py）
    mods/.merge_state.json            上次合并的输入指纹，没变就跳过
    work/ai_mods/<编号>/              mod 的 AI 卡组和卡牌模型（.kmod 的 ai/，KAFAKA 启动时由 native/deck_mods.py 加载）
"""
import hashlib
import json
import os
import shutil
import tempfile

from kafaka import codes, env, pak
from kafaka.kmod import Kmod
from kafaka.ue import tables
from kafaka.ue.ue4_ar import AssetRegistryEditor
import kafaka.ue.ue4_uasset as U

U.CARD_SHIFT = 1          # 1.62 基座：CDO 属性序号整体后移 1（见 sdk/compile.py）

DIY_PAK = 'KAFAKA_DIY_9_P.pak'
AI_DIR = 'ai_mods'
LOC_TARGET = 'KAFAKA_Mods'
LOC_NS = 'callback_cards'          # 卡牌 CDO 里文字的命名空间（ue4_uasset 写死），键是 {卡名}_title 等，按卡名不会撞
# DIY 卡归入的套组：v2.6 常设 DIY 套组（exe 补丁新增的 DIY=27；套组表的行、齿轮图标和收藏筛选按钮由回调包带）
CARD_SET, CARD_SET_NAME = 27, 'DIY'

SHARED = {
    'ar': 'kards/AssetRegistry.bin',
    'ini': 'kards/Config/DefaultGame.ini',
    'codes': 'kards/Content/Structs/deckCodeIDsTable2.uasset',
    'images': 'kards/Content/Structs/DT_CardImages.uasset',
    'buff': 'kards/Content/Structs/Localization/T_buffTextLocalize.uasset',
    # 回调包里可能已有同名本地化目标（SDK 的 install 把卡并进回调包时写的）：DIY 包的同路径文件会盖掉它，要并进来
    'loc_zh': f'kards/Content/Localization/{LOC_TARGET}/zh-Hans/{LOC_TARGET}.locres',
    'loc_en': f'kards/Content/Localization/{LOC_TARGET}/en/{LOC_TARGET}.locres',
}


# 手机：so 里把枚举 7 改名 DIY、6 改名 Rollback（ELF 加不了新枚举值，见 android/selfpack/integ/patch_enum_rollback.py）
ANDROID_SETS = {'DIY': 7, 'Rollback': 6}

# 合并逻辑改了就加 1：指纹带上它，玩家机器上旧的合并结果会自动重做
MERGER_VERSION = 5


class MergeError(Exception):
    pass


def _fingerprint(paths, callback_pak):
    h = hashlib.sha1()
    for p in sorted(paths) + [callback_pak]:
        if not os.path.exists(p):              # 回调包关着（只有 AI 卡组的 mod 不需要它）
            h.update(f'{os.path.basename(p)}|-\n'.encode())
            continue
        st = os.stat(p)
        h.update(f'{os.path.basename(p)}|{st.st_size}|{int(st.st_mtime)}\n'.encode())
    h.update(f'{CARD_SET}|{DIY_PAK}|{MERGER_VERSION}|{env.platform()}'.encode())
    return h.hexdigest()


def usable(k, platform=None):
    """这个 mod 有没有本端的资源（只有 AI 卡组、没有卡的 mod 两端都能用）"""
    platform = platform or env.platform()
    return not k.cards or platform in (k.manifest.get('platforms') or ['pc'])


def _shared_files():
    out = []
    for rel in SHARED.values():
        out.append(rel)
        if rel.endswith('.uasset'):
            out.append(rel[:-7] + '.uexp')
    return out


def check(kmods):
    """冲突检查：mod 编号重复、卡名重复。返回错误列表"""
    errs, ids, names, decks = [], {}, {}, {}
    for k in kmods:
        if k.id in ids:
            errs.append(f'mod 编号 {k.id} 重复：{os.path.basename(ids[k.id])} 和 {os.path.basename(k.path)}')
        ids[k.id] = k.path
        for c in k.cards:
            if c['name'] in names:
                errs.append(f'卡名 {c["name"]} 重复：{names[c["name"]]} 和 {k.id}')
            names[c['name']] = k.id
        for d in k.manifest.get('ai_decks') or ():
            if d in decks:
                errs.append(f'AI 卡组名 {d} 重复：{decks[d]} 和 {k.id}')
            decks[d] = k.id
    return errs


def _clear(home):
    for p in (os.path.join(env.paks_dir(home), DIY_PAK), os.path.join(env.freedeck_dir(home), 'card_codes_mods.lua')):
        if os.path.exists(p):
            os.remove(p)
    with open(os.path.join(env.work_dir(home), 'diy_cards_data.json'), 'w', encoding='utf-8') as f:
        f.write('{}')


def _sync_ai(home, kmods, log):
    """work/ai_mods 整个由这里生成：先清空，再解出每个 mod 的 ai/"""
    dst = os.path.join(env.work_dir(home), AI_DIR)
    shutil.rmtree(dst, ignore_errors=True)
    os.makedirs(dst, exist_ok=True)       # 空目录也留着：merge() 靠它判断上次的结果还在不在
    n = 0
    for k in kmods:
        if k.extract_ai(os.path.join(dst, k.id)):
            n += 1
    if n:
        log(f'{n} 个 mod 带 AI 部分，已解到 {dst}')


def _write_lua(path, n2c):
    lines = ['-- 由 KAFAKA 合并器按启用的 mod 生成，勿手改', 'return {', '  n2c = {']
    lines += [f"    ['{n}'] = '{c}'," for n, c in sorted(n2c.items())]
    lines += ['  },', '  c2n = {']
    lines += [f"    ['{c}'] = '{n}'," for n, c in sorted(n2c.items())]
    lines += ['  },', '}', '']
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n'.join(lines))


def merge(home, kmod_paths, force=False, log=print):
    """合并 kmod_paths 里的 mod 并装进 home。返回报告字典。"""
    home = os.path.abspath(home)
    cb_pak = env.callback_pak(home)
    mods_dir = env.mods_dir(home)
    os.makedirs(mods_dir, exist_ok=True)
    state_path = os.path.join(mods_dir, '.merge_state.json')
    if not kmod_paths:
        _clear(home)
        shutil.rmtree(os.path.join(env.work_dir(home), AI_DIR), ignore_errors=True)   # 一个 mod 都没有就不留目录
        if os.path.exists(state_path):
            os.remove(state_path)
        log('没有启用的 mod，已清除 DIY 包')
        return {'cards': 0}

    fp = _fingerprint(kmod_paths, cb_pak)
    # 沿用上次结果：DIY 包和 work/ai_mods 都得还在（手机升级 payload 会清空 work/，ai_mods 跟着没了）
    ai_ok = os.path.isdir(os.path.join(env.work_dir(home), AI_DIR))
    if not force and ai_ok and os.path.exists(state_path) and os.path.exists(os.path.join(env.paks_dir(home), DIY_PAK)):
        with open(state_path, encoding='utf-8') as f:
            if json.load(f).get('fingerprint') == fp:
                log('mod 没有变化，沿用上次的 DIY 包')
                return {'cards': None, 'skipped': True}

    kmods = [Kmod(p) for p in kmod_paths]
    skip = [k for k in kmods if not usable(k)]
    for k in skip:                                   # 启动器不让启用另一端专用的 mod；万一启用了也只跳过它
        log(f'{k.id} 没有{"手机" if env.platform() == "android" else "电脑"}版资源，跳过')
        k.close()
    kmods = [k for k in kmods if k not in skip]
    try:
        errs = check(kmods)
        if errs:
            raise MergeError('\n'.join(errs))
        _sync_ai(home, kmods, log)
        if not any(k.cards for k in kmods):          # 只有 AI 卡组的 mod：不需要 DIY 包
            _clear(home)
            with open(state_path, 'w', encoding='utf-8') as f:
                json.dump({'fingerprint': fp, 'mods': [k.id for k in kmods], 'codes': {}}, f, ensure_ascii=False, indent=1)
            return {'cards': 0}
        tmp = tempfile.mkdtemp(prefix='kafaka_merge_')
        try:
            return _merge(home, kmods, cb_pak, tmp, state_path, fp, log)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    finally:
        for k in kmods:
            k.close()


def _merge(home, kmods, cb_pak, tmp, state_path, fp, log):
    base, stage = os.path.join(tmp, 'base'), os.path.join(tmp, 'stage')
    cards = []
    for k in kmods:
        k.extract_assets(env.platform(), stage)
        cards += k.cards
    log(f'{len(kmods)} 个 mod，{len(cards)} 张卡')

    # 卡组码
    with open(os.path.join(env.work_dir(home), 'deck_codes_all.json'), encoding='utf-8') as f:
        base_codes = json.load(f)
    in_base = {n for v in base_codes.values() for n in (v if isinstance(v, list) else [v])}
    dup = sorted(c['name'] for c in cards if c['name'] in in_base)
    if dup:
        raise MergeError('这些卡已经在回调包里（用 SDK 的 install 装过），和 mod 重复：' + '、'.join(dup) +
                         '。停用这个 mod，或者 restore 回调包')
    n2c, moved = codes.allocate([c['name'] for c in cards], base_codes, os.path.join(env.mods_dir(home), 'code_registry.json'))
    for m in moved:
        log('注意：' + m)

    patch_tables(cards, n2c, cb_pak, base, stage)
    out_pak = os.path.join(env.paks_dir(home), DIY_PAK)
    pak.pack(stage, out_pak)
    log(f'DIY 包：{out_pak}（{os.path.getsize(out_pak)} 字节）')

    # 代理侧数据与 FreeDeck 码表
    diy = {c['name']: dict(c['data'], code=n2c[c['name']], mod=k_id) for k_id, c in
           ((k.id, c) for k in kmods for c in k.cards)}
    with open(os.path.join(env.work_dir(home), 'diy_cards_data.json'), 'w', encoding='utf-8') as f:
        json.dump(diy, f, ensure_ascii=False, indent=1)
    if os.path.isdir(env.freedeck_dir(home)):
        _write_lua(os.path.join(env.freedeck_dir(home), 'card_codes_mods.lua'), n2c)

    with open(state_path, 'w', encoding='utf-8') as f:
        json.dump({'fingerprint': fp, 'mods': [k.id for k in kmods], 'codes': n2c}, f, ensure_ascii=False, indent=1)
    return {'cards': len(cards), 'codes': n2c, 'moved': moved}


def card_set_of(cb_pak, platform=None):
    """DIY 卡归哪个套组：回调包的套组表带常设 DIY 行（v2.6 起，行里文字的键是 KafakDIY.*）就归 DIY（PC 27、手机 7），
    否则（旧回调包）退回回调套组 Rollback（PC 28、手机 6），免得卡面挂一个没名字没图标的套组"""
    platform = platform or env.platform()
    has_diy = False
    try:
        with open(cb_pak, 'rb') as f:
            has_diy = b'KafakDIY.DisplayName' in f.read()
    except OSError:
        pass
    name = CARD_SET_NAME if has_diy else 'Rollback'
    if platform == 'android':
        return ANDROID_SETS[name], name
    return (CARD_SET, CARD_SET_NAME) if has_diy else (28, 'Rollback')


def patch_tables(cards, n2c, cb_pak, base, stage):
    """以回调包里的共享表为底，加上 cards 的行，写进 stage。cards 的卡牌资源须已在 stage 里。
    n2c：{卡名: 卡组码}。base：放回调包原表的临时目录。"""
    got = set(pak.extract(cb_pak, _shared_files(), base, missing_ok=True))
    for key in ('ar', 'ini', 'codes', 'images'):
        if SHARED[key] not in got:
            raise MergeError(f'回调包里缺少共享表 {SHARED[key]}，回调包版本不对')
    bp = lambda key: os.path.join(base, SHARED[key].replace('/', os.sep))
    sp = lambda key: os.path.join(stage, SHARED[key].replace('/', os.sep))

    # 套组：写进卡牌蓝图，衍生卡（OnlySpawnable）保持原样
    cset, cset_name = card_set_of(cb_pak)
    spawn_only = set()
    for c in cards:
        p = os.path.join(stage, ('kards/Content/' + c['pkg'][len('/Game/'):]).replace('/', os.sep) + '.uasset')
        ua = U.UAsset.from_file(p)
        old, _ = U.set_card_set_in_uasset(ua, c['name'], cset, only_if_not_spawnable=True)
        if old == 3:
            spawn_only.add(c['name'])
        ua.save_file(p)

    # 资产注册表
    with open(bp('ar'), 'rb') as f:
        ar = AssetRegistryEditor(f.read())
    for c in cards:
        ov = dict(c.get('ar_override') or {})
        if c['name'] not in spawn_only:
            ov['cardSet'] = cset_name
        ar.clone_blueprint_card(f'/Game/Blueprints/Cards/{c["base"]}', c['pkg'].rsplit('/', 1)[0], c['pkg'], c['name'],
                                override_tags=ov or None)
    os.makedirs(os.path.dirname(sp('ar')), exist_ok=True)
    data = ar.build()
    assert AssetRegistryEditor(data).build() == data, '资产注册表往返校验失败'
    with open(sp('ar'), 'wb') as f:
        f.write(data)

    # 本地化：单独的本地化目标 KAFAKA_Mods，不碰回调卡的 Callback_Cards
    zh = U.read_locres(bp('loc_zh')) if SHARED['loc_zh'] in got else {}
    en = U.read_locres(bp('loc_en')) if SHARED['loc_en'] in got else {}
    for c in cards:
        for key, (t_zh, t_en) in c['loc'].items():
            h = U.locres_source_hash(t_en)
            zh[(LOC_NS, f'{c["name"]}_{key}')] = (h, t_zh)
            en[(LOC_NS, f'{c["name"]}_{key}')] = (h, t_en)
    loc = os.path.join(stage, 'kards', 'Content', 'Localization', LOC_TARGET)
    for cult, ent in (('zh-Hans', zh), ('en', en)):
        os.makedirs(os.path.join(loc, cult), exist_ok=True)
        with open(os.path.join(loc, cult, f'{LOC_TARGET}.locres'), 'wb') as f:
            f.write(U.write_locres(ent))
    with open(os.path.join(loc, f'{LOC_TARGET}.locmeta'), 'wb') as f:
        f.write(U.make_locmeta(LOC_TARGET, ['zh-Hans', 'en']))
    with open(bp('ini'), encoding='utf-8') as f:
        ini = f.read()
    line = f'+LocalizationPaths=%GAMEDIR%Content/Localization/{LOC_TARGET}'
    if line not in ini:
        anchor = '+LocalizationPaths=%GAMEDIR%Content/Localization/Callback_Cards'
        if anchor in ini:
            ini = ini.replace(anchor, anchor + '\n' + line, 1)
        else:
            ini = ini.rstrip() + '\n\n[Internationalization]\n' + line + '\n'
    os.makedirs(os.path.dirname(sp('ini')), exist_ok=True)
    with open(sp('ini'), 'w', encoding='utf-8', newline='\r\n') as f:
        f.write(ini.replace('\r\n', '\n'))

    # 卡组码表、卡图表、总部效果说明表
    tables._patch_deck_code_table(bp('codes'), sp('codes'), [(c['name'], n2c[c['name']]) for c in cards])
    tables._patch_card_images_table(bp('images'), sp('images'), {c['name']: c['base_name'] for c in cards})
    art = {c['name']: (c['art']['pkg'], c['art']['obj']) for c in cards if c.get('art')}
    if art:
        tables._apply_custom_art(sp('images'), art)
    hq = [('custom_' + c['name'], LOC_NS, c['name'] + '_hq', c['loc']['hq'][1]) for c in cards if 'hq' in c['loc']]
    if hq:
        if SHARED['buff'] not in got:
            raise MergeError('回调包里没有 T_buffTextLocalize，带总部效果说明（hq）的卡暂时装不了')
        tables._patch_buff_text_table(bp('buff'), sp('buff'), hq)
