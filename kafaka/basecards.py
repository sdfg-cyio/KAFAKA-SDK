# -*- coding: utf-8 -*-
"""底板卡的数值信息（类型、费用、攻防、稀有度、关键词），读 KAFAKA 安装目录 work/ 下的卡牌数据。
算法照搬代理的 card_db.py：社区站数据按旧码表对应卡名，官方新卡用 pak_cards_data.json 补，回调卡用 callback_cards_data.json。"""
import json
import os

from kafaka import env

_DB = None


def _load_json(p, default=None):
    if not os.path.exists(p):
        return default
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def _entry(v):
    return {
        'type': v.get('type') or 'order', 'kredits': v.get('kredits') or 0,
        'attack': v.get('attack') or 0, 'defense': v.get('defense') or 0, 'op': v.get('op') or 0,
        'attrs': sorted(v.get('attrs') or ()), 'faction': v.get('faction'),
        'rarity': v.get('rarity') or 'Standard',
        'title_zh': v.get('title_zh') or '', 'text_zh': v.get('text_zh') or '', 'text': v.get('text') or '',
    }


def db():
    global _DB
    if _DB is not None:
        return _DB
    w = env.work_dir()
    codes = _load_json(os.path.join(w, 'deck_codes_all.json'), {})
    codes_c = _load_json(os.path.join(w, 'deck_codes_community.json')) or codes
    out = {}
    for c in (_load_json(os.path.join(w, 'kards_cards_data.json'), {}) or {}).get('cards', []):
        j = c.get('json') or {}
        t, x = j.get('title') or {}, j.get('text') or {}
        e = _entry({'type': j.get('type'), 'kredits': j.get('kredits'), 'attack': j.get('attack'),
                    'defense': j.get('defense'), 'op': j.get('operationCost'), 'attrs': j.get('attributes'),
                    'faction': j.get('faction'), 'rarity': j.get('rarity'),
                    'title_zh': t.get('zh-Hans'), 'text_zh': x.get('zh-Hans'), 'text': x.get('en-EN')})
        for n in codes_c.get(c.get('importId'), []):
            out.setdefault(n, e)
    pk = _load_json(os.path.join(w, 'pak_cards_data.json'), {}) or {}
    for n, v in (pk.get('cards') or {}).items():
        out[n] = _entry(v)
    for n, p in (pk.get('stat_patch') or {}).items():
        if n in out:
            out[n] = dict(out[n], **p)
    for n, v in (_load_json(os.path.join(w, 'callback_cards_data.json'), {}) or {}).items():
        out[n] = _entry(v)
    _DB = out
    return out


def get(name):
    return db().get(name)


def card_paths():
    """官方 pak 里所有卡牌蓝图的路径（Blueprints/Cards/ 下，不带扩展名），缓存到 .cache/card_paths.txt"""
    import subprocess
    bundled = os.path.join(env.PLATFORM, 'bases', 'kards', 'Content', 'Blueprints', 'Cards')
    if os.path.isdir(bundled):        # SDK 自带底板：直接列目录，不需要密钥
        return sorted(os.path.relpath(os.path.join(r, f), bundled)[:-7].replace(os.sep, '/')
                      for r, _, fs in os.walk(bundled) for f in fs if f.endswith('.uasset'))
    cache = os.path.join(env.cache_dir(), 'card_paths.txt')
    if not os.path.exists(cache):
        r = subprocess.run([env.repak(), '-a', env.aes_key(), 'list', env.official_pak()], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError('读官方 pak 文件列表失败：' + r.stderr)
        pre = 'kards/Content/Blueprints/Cards/'
        paths = sorted({ln[len(pre):-7] for ln in r.stdout.splitlines() if ln.startswith(pre) and ln.endswith('.uasset')})
        with open(cache, 'w', encoding='utf-8') as f:
            f.write('\n'.join(paths))
    with open(cache, encoding='utf-8') as f:
        return f.read().split('\n')


def find(keyword, limit=30):
    """按卡名、中文名或卡文找官卡，返回 [(路径, 信息)]"""
    kw = keyword.lower()
    out = []
    for p in card_paths():
        name = p.rsplit('/', 1)[-1]
        info = get(name)
        if not info:
            continue
        if kw in name.lower() or kw in info['title_zh'] or kw in info['text_zh'] or kw in info['text'].lower():
            out.append((p, info))
            if len(out) >= limit:
                break
    return out
