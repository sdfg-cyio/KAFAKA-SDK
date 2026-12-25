# -*- coding: utf-8 -*-
"""维护者用：打两个试用包到 ../platform_dist/：
    KAFAKA-DIY-SDK-试用版-<日期>.zip   做 DIY 卡
    KAFAKA-AI-SDK-试用版-<日期>.zip    做 AI 卡组（入口手册、README 取自 ai_sdk/）
两个包的 kafaka/ 代码、bases/、kafaka_base/、repak 相同；都不含 local.toml（密钥）、维护脚本、标注任务说明、各种 build/ 和缓存。
各带一个 skill（.claude/skills/<名>/SKILL.md，正文 = 那个包的 AGENTS.md）：DIY 包 kafaka-card，AI 包 kafaka-ai-deck。

    python -X utf8 tools/build_sdk_zip.py 1222            两个都打
    python -X utf8 tools/build_sdk_zip.py 1222 ai         只打一个（diy / ai）
"""
import os
import sys
import zipfile

P = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
OUT_DIR = os.path.abspath(os.path.join(P, '..', 'platform_dist'))

COMMON = ['kafaka', 'bases', 'kafaka_base', 'tools/repak']
SKIP_PARTS = {'__pycache__', 'build', '.cache', 'reports'}
SKIP_NAMES = {'local.toml', '_任务说明.md'}
AI_DATA = ('data/ai/', 'data/ai_ref/', 'data/annotations/ai_')

PACKS = {
    'diy': {
        'name': 'KAFAKA-DIY-SDK',
        'top': {'README.md': 'README.md', 'AGENTS.md': 'AGENTS.md', 'local.toml.example': 'local.toml.example'},
        'trees': COMMON + ['docs', 'data', 'examples/demo', 'examples/zhaomu', 'examples/effects', 'examples/compose'],
        'skip': lambda f: f.startswith('docs/ai/') or f.startswith(AI_DATA),
        'skill': ('kafaka-card', 'AGENTS.md',
                  '用 KAFAKA-DIY-SDK 给 KARDS 离线版 KAFAKA 做自制卡（DIY 卡）：按需求自动组装事件、写 cards/*.toml、'
                  '编效果（effects）、check / build / try 出 .kmod。用户要做新卡、改卡效果、做卡牌 mod 时用。'
                  '做 AI 卡组不归这里，用 KAFAKA-AI-SDK。'),
    },
    'ai': {
        'name': 'KAFAKA-AI-SDK',
        'top': {'ai_sdk/README.md': 'README.md', 'ai_sdk/AGENTS.md': 'AGENTS.md', 'local.toml.example': 'local.toml.example'},
        # data：AI 数据 + check / find 要用的卡牌数据（编译项目里的新卡也要）；docs 只带 docs/ai
        'trees': COMMON + ['docs/ai', 'data', 'examples/aidecks', 'examples/aistarter'],
        'skip': lambda f: False,
        'skill': ('kafaka-ai-deck', 'ai_sdk/AGENTS.md',
                  '用 KAFAKA-AI-SDK 给 KARDS 离线版 KAFAKA 做 AI 卡组：人机对战时 AI 用的卡表和打法（deck.toml、deck.py），'
                  '以及 mod 新卡的 AI 模型（ai/cards.py）；check / arena 离线对打 / try 进游戏、按日志一轮轮调。'
                  '用户要做或调 AI 卡组、让 AI 会用某张新卡时用。做新卡本身用 KAFAKA-DIY-SDK。'),
    },
}


def files(pack):
    for src, dst in pack['top'].items():
        yield src, dst
    for t in pack['trees']:
        if not os.path.isdir(os.path.join(P, t)):
            raise SystemExit(f'缺少 {t}/（bases 用 tools/export_bases.py 导出；kafaka_base、tools/repak 见 README 维护一节）')
        for root, dirs, fs in os.walk(os.path.join(P, t)):
            dirs[:] = [d for d in dirs if d not in SKIP_PARTS]
            for f in fs:
                if f in SKIP_NAMES or f.endswith(('.pyc', '.kmod')):
                    continue
                rel = os.path.relpath(os.path.join(root, f), P).replace(os.sep, '/')
                if not pack['skip'](rel):
                    yield rel, rel


def build(key, tag):
    pack = PACKS[key]
    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, f'{pack["name"]}-试用版-{tag}.zip')
    items = sorted(dict((dst, src) for src, dst in files(pack)).items())
    bad = [d for d, _s in items if 'local.toml' in d and not d.endswith('.example')]
    if bad:
        raise SystemExit(f'包里混进了 {bad}，删掉重打')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for dst, src in items:
            z.write(os.path.join(P, src), f'{pack["name"]}/{dst}')
        # skill：Agent Skills 格式（Claude Code 在包根目录打开时自动发现），正文就是 AGENTS.md，
        # 只加 frontmatter，两份不会改着改着对不上。别的 agent 直接读包根目录的 AGENTS.md
        name, src, desc = pack['skill']
        body = open(os.path.join(P, src), encoding='utf-8').read()
        for folder in ('.claude', '.agents'):
            z.writestr(f'{pack["name"]}/{folder}/skills/{name}/SKILL.md',
                       f'---\nname: {name}\ndescription: "{desc}"\n---\n\n{body}')
    print(f'{out}：{len(z.namelist())} 个文件（含 skill {name}），{os.path.getsize(out) // 1024 // 1024} MB')


def main(tag='dev', which=None):
    for key in ([which] if which else PACKS):
        build(key, tag)


if __name__ == '__main__':
    main(*sys.argv[1:3])
