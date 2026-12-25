# -*- coding: utf-8 -*-
"""把项目里的卡编译成游戏资源（卡牌蓝图 + 卡图贴图）和卡牌信息记录。只在作者机器上运行。

每张卡：从官方 pak 取底板蓝图 -> 改名字/数值/卡文/标签 -> 改效果字节码 -> 改包路径和类名 -> 写进暂存目录。
套组（cardSet）不在这里改，由玩家机器上的合并器统一设置（以后 DIY 套组换编号时 mod 不用重编）。
做法照搬开发树 android/selfpack/integ/build_android_callback_pak.py 的 B 组流程。
"""
import importlib.util
import os

from PIL import Image

from kafaka import basecards, env, pak
from kafaka.sdk.project import NATION_BYTE, ProjectError, full_name
from kafaka.ue import diy_texture
import kafaka.ue.ue4_uasset as U

U.CARD_SHIFT = 1          # 1.62 基类新增 selectSecondTargetOnPlayedFromHand，CDO 属性序号整体后移 1

# 卡图骨架：官方 1024x1024 DXT1 卡图（只借结构，像素全换）
TEX_TPL = 'kards/Content/Assets/Textures/Images/Britain/CandidateArtwork/British_torpedoing_ship'
# 手机版卡图骨架：官方安卓包里的同一张卡图（ASTC 12x12、单 mip），放在 bases/_android/ 下（tools/export_bases.py 导出）
ANDROID_BASES = '_android'


def card_pkg(mod_id, name):
    return f'/Game/Blueprints/Cards/Mods/{mod_id}/{name}'


def tex_pkg(mod_id, short):
    return f'/Game/Assets/Textures/Mods/{mod_id}/t_{short}'


def _rel(pkg):
    """/Game/xxx -> kards/Content/xxx"""
    return 'kards/Content/' + pkg[len('/Game/'):]


# SDK 自带的底板：发布前从官方 1.62 包解出的全部卡牌蓝图 + 卡图骨架（tools/export_bases.py 生成）。
# 有它就不需要解包密钥；没有（开发树、或 bases/ 里缺某张）才用 local.toml 的密钥从官方包现取
BUNDLED = os.path.join(env.PLATFORM, 'bases')


def _proto_dir():
    if os.path.isdir(os.path.join(BUNDLED, 'kards')):
        return BUNDLED
    return os.path.join(env.cache_dir(), 'proto_pc')


def _official(files):
    """确保这些官方文件在 _proto_dir() 里；自带底板里没有的，才用密钥从官方包取"""
    d = _proto_dir()
    need = [f for f in files if not os.path.exists(os.path.join(d, f.replace('/', os.sep)))]
    if need:
        pak.extract(env.official_pak(), need, d, aes=env.aes_key())


def _base_files(bases):
    files = []
    for b in bases:
        files += [f'kards/Content/Blueprints/Cards/{b}.uasset', f'kards/Content/Blueprints/Cards/{b}.uexp']
    return files


def fetch_bases(cards):
    """把底板蓝图备好（自带底板或官方包）；返回取不到的底板列表"""
    bases = sorted({c['base'] for c in cards})
    missing = []
    for b in bases:
        try:
            _official(_base_files([b]))
        except RuntimeError:
            missing.append(b)
    return missing


def _apply_effect(ua, eff, proj_dir):
    if eff.startswith('kc:'):
        from kafaka.ue import kcomp
        kcomp.apply(ua, eff)
    elif eff.startswith('ch:'):
        from kafaka.ue import ch_logic
        ch_logic.apply(ua, eff[3:])
    elif eff.startswith('ka:'):
        from kafaka.ue import diy_logic
        diy_logic.apply(ua, eff[3:])
    elif eff.startswith('py:'):
        path = os.path.join(proj_dir, eff[3:])
        spec = importlib.util.spec_from_file_location('kafaka_effect_' + os.path.basename(path)[:-3], path)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        if not hasattr(m, 'apply'):
            raise ProjectError(f'{eff[3:]}: 效果脚本要定义 apply(ua) 函数')
        m.apply(ua)


def _square(im):
    w, h = im.size
    s = min(w, h)
    return im.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))


def _apply_keywords(ua, base_name, c, info, where):
    """卡牌文件的 keywords / heavy_armor：改 CDO 里的关键词字段（见 keywords.py）。返回新卡的 attrs（代理和 AI 读）"""
    from kafaka.sdk import keywords as kwm
    kws, ha = c.get('keywords'), c.get('heavy_armor')
    if kws is None and ha is None:
        return info['attrs']
    try:
        cur = kwm.current(ua, base_name)
        want = {}
        if kws is not None:
            want = {k: (k in kws) for k in kwm.KEYWORDS if (k in kws) != bool(cur.get(k))}
        if ha is not None and ha != cur.get('heavy_armor', 0):
            want['heavy_armor'] = ha
        if want:
            kwm.apply(ua, base_name, want)
        new = kwm.current(ua, base_name)
    except kwm.KeywordError as e:
        raise ProjectError(f'{where}: 改关键词失败：{e}')
    attrs = [a for a in info['attrs'] if a not in kwm.KEYWORDS and not a.startswith('heavyArmor')]
    attrs += [k for k in new if k != 'heavy_armor']
    if new.get('heavy_armor'):
        attrs.append(f'heavyArmor{new["heavy_armor"]}')
    return sorted(attrs)


def compile_card(mod, c, stage):
    """编译一张卡，资源写进 stage（以 kards/Content/... 相对路径），返回卡牌信息记录"""
    mod_id, proj = mod['id'], mod['_dir']
    where = c['_file']
    base_name = c['base'].rsplit('/', 1)[-1]
    name = full_name(mod_id, base_name, c['name'])
    info = basecards.get(base_name)
    if info is None:
        raise ProjectError(f'{where}: 底板 {base_name} 不在卡牌数据里（检查拼写；卡名以游戏内部名为准，不要照抄网站 json 的 id）')

    kred = c.get('kredits')
    nation = c.get('nation') or info['faction']
    faction_byte = None
    if nation != info['faction']:
        faction_byte = NATION_BYTE[nation]

    src_u = os.path.join(_proto_dir(), 'kards', 'Content', 'Blueprints', 'Cards', c['base'].replace('/', os.sep) + '.uasset')
    ua = U.UAsset.from_file(src_u)
    from kafaka.sdk import keywords as kwm
    try:
        kw_before = kwm.current(ua, base_name)
    except kwm.KeywordError:
        kw_before = None
    U.patch_card_cdo(
        ua, base_name, name,
        kredits=kred if kred != info['kredits'] else None,
        attack=c.get('attack') if c.get('attack') not in (None, info['attack']) else None,
        defense=c.get('defense') if c.get('defense') not in (None, info['defense']) else None,
        operation_cost=c.get('operation_cost') if c.get('operation_cost') not in (None, info['op']) else None,
        faction=faction_byte,
        add_callback_tag=True,
        new_title_en=c['title_en'], new_text_en=c['text_en'],
        extra_tags=c.get('tags'),
        clear_reserved=not c.get('reserved', False),
        clear_related=not c.get('keep_related', False),
    )
    # 自检：改完属性后关键词还要读得出原样，读不出说明 CDO 值区错位了（进游戏会序列化失败崩溃）
    if kw_before is not None and kwm.current(ua, base_name) != kw_before:
        raise ProjectError(f'{where}: 内部错误：改底板属性后 CDO 错位（关键词 {kw_before} 读成 {kwm.current(ua, base_name)}），请告诉维护者')
    attrs = _apply_keywords(ua, base_name, c, info, where)
    choose = c.get('choose')
    # 默认不沿用底板的历史：历史简介换成作者写的（没写就清空），历史照片和照片说明去掉；keep_history = true 才保留底板的
    keep_hist = c.get('keep_history', False)
    history = c.get('history_en') if keep_hist else (c.get('history_en') or '')
    if not keep_hist:
        U.clear_history_photo(ua)
    if history is not None or not keep_hist or c.get('hint_en') or choose:
        U.patch_card_texts(ua, base_name, name, history=history, photo=None if keep_hist else '',
                           hint=c.get('hint_en'), choose=[x[1] for x in choose] if choose else None,
                           skip_missing=True)
    if c.get('effect'):
        _apply_effect(ua, c['effect'], proj)
    warn = []
    if c.get('effects'):
        from kafaka.sdk import assembly
        from kafaka.ue.proptable import PropErr
        from kafaka.ue import kfx
        try:
            added = assembly.compile_effects(ua, c, info['type'], _proto_dir())
            if added:
                warn.append('新增事件（结构已回读，对局待测）：' + '、'.join(added))
        except (kfx.FxError, PropErr, kwm.KeywordError, OSError, ValueError, AssertionError) as e:
            raise ProjectError(f'{where}: effects：{e}')
    if 'OnlySpawnable' in info['attrs']:
        warn.append(f'{where}: 底板 {base_name} 是衍生卡，新卡也只能由别的卡生成，收藏里没有')

    old_pkg = f'/Game/Blueprints/Cards/{c["base"]}'
    new_pkg = card_pkg(mod_id, name)
    ua.folder_name = new_pkg
    ua.replace_name(old_pkg, new_pkg)
    ua.replace_name(base_name, name)
    ua.replace_name(f'{base_name}_C', f'{name}_C')
    ua.replace_name(f'Default__{base_name}_C', f'Default__{name}_C')
    ua.replace_name(f'ExecuteUbergraph_{base_name}', f'ExecuteUbergraph_{name}')
    dst = os.path.join(stage, _rel(new_pkg).replace('/', os.sep) + '.uasset')
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    ua.save_file(dst)
    chk = U.UAsset.from_file(dst)
    assert chk.find_name(name) != -1, f'{where}: 改名后校验失败'
    files = [_rel(new_pkg) + '.uasset', _rel(new_pkg) + '.uexp']

    art = None
    if c.get('art'):
        tpl = os.path.join(_proto_dir(), TEX_TPL.replace('/', os.sep))
        _official([TEX_TPL + e for e in ('.uasset', '.uexp', '.ubulk')])
        im = _square(Image.open(os.path.join(proj, c['art'])).convert('RGB'))
        pkg = tex_pkg(mod_id, c['name'])
        stem = pkg.rsplit('/', 1)[-1]
        diy_texture.build_texture(tpl, im, pkg, stem, os.path.join(stage, _rel(pkg).replace('/', os.sep)))
        art = {'pkg': pkg, 'obj': stem}
        files += [_rel(pkg) + e for e in ('.uasset', '.uexp', '.ubulk')]

    loc = {'title': [c['title_zh'], c['title_en']], 'text': [c['text_zh'], c['text_en']]}
    for k in ('history', 'hint', 'hq'):
        if c.get(f'{k}_en'):
            loc[k] = [c[f'{k}_zh'], c[f'{k}_en']]
    if not keep_hist:
        loc.setdefault('history', ['', ''])
        loc['photo'] = ['', '']
    for i, (zh, en) in enumerate(choose or ()):
        loc[f'choose{i + 1}'] = [zh, en]

    data = {
        'type': info['type'], 'kredits': kred if kred is not None else info['kredits'],
        'attack': c.get('attack', info['attack']), 'defense': c.get('defense', info['defense']),
        'op': c.get('operation_cost', info['op']), 'attrs': attrs, 'faction': nation,
        'rarity': info['rarity'], 'title_zh': c['title_zh'], 'title_en': c['title_en'],
        'text_zh': c['text_zh'], 'text': c['text_en'],
    }
    return {
        'name': name, 'short': c['name'], 'base': c['base'], 'base_name': base_name,
        'pkg': new_pkg, 'files': {'pc': files}, 'art': art,
        'ar_override': dict({'faction': nation} if faction_byte else {},
                            **({} if c.get('reserved') else {'isReserved': 'False'}),
                            **({} if keep_hist else {'historyPhoto': 'None'})),
        'loc': loc, 'data': data, 'warn': warn,
    }


def compile_all(mod, cards, stage):
    missing = fetch_bases(cards)
    if missing:
        raise ProjectError('官方 pak 里找不到这些底板（检查 base 路径）：\n  ' + '\n  '.join(missing))
    return [compile_card(mod, c, stage) for c in cards]


def add_android(mod, cards, records, stage, stage_an):
    """手机版资源写进 stage_an，记进每条记录的 files['android']。
    卡牌蓝图两端字节相同（12-22 对比官方 PC 包和安卓包），直接复用 PC 编出来的；有卡图的另编一张 ASTC 贴图，包路径不变"""
    import shutil
    tpl = os.path.join(BUNDLED, ANDROID_BASES, TEX_TPL.replace('/', os.sep))
    for r, c in zip(records, cards):
        art_rel = _rel(r['art']['pkg']) if r.get('art') else None
        files = []
        for rel in r['files']['pc']:
            if art_rel and rel.startswith(art_rel + '.'):
                continue
            dst = os.path.join(stage_an, rel.replace('/', os.sep))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(os.path.join(stage, rel.replace('/', os.sep)), dst)
            files.append(rel)
        if art_rel:
            if not os.path.exists(tpl + '.uasset'):
                raise ProjectError('SDK 里没有手机卡图骨架（bases/_android/），编不了带卡图的手机版。'
                                   '只出电脑版就在 mod.toml 写 platforms = ["pc"]')
            try:
                import astc_encoder  # noqa: F401
            except ImportError:
                raise ProjectError('编手机版卡图要 astc-encoder-py（pip install astc-encoder-py）；'
                                   '只出电脑版就在 mod.toml 写 platforms = ["pc"]')
            im = _square(Image.open(os.path.join(mod['_dir'], c['art'])).convert('RGB'))
            diy_texture.build_texture_astc(tpl, im, r['art']['pkg'], r['art']['obj'],
                                           os.path.join(stage_an, art_rel.replace('/', os.sep)))
            files += [art_rel + '.uasset', art_rel + '.uexp']
        r['files']['android'] = files
