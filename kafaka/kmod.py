# -*- coding: utf-8 -*-
""".kmod 文件：zip 包，内容规范如下（format 1）。

    manifest.json      mod 信息：format、id、name、version、author、kafaka（基座版本）、requires、platforms、cards，
                       以及 ai_decks（AI 卡组名列表）、ai_code（带不带 AI 代码；启动器据此在首次启用时让玩家确认）
    cards.json         卡牌信息记录列表（编译器产出，合并器据此往共享表里加行）
    assets/<平台>/...  编译好的资源，路径同游戏内 kards/Content/...；平台是 pc（电脑版）、android（手机版），
                       manifest 的 platforms 列出这个 mod 带了哪几个（v2.6 起可以只带一端）
    ai/...             AI 部分（可选）：cards.py、decks/<卡组名>/deck.json + deck.py，合并器解到 work/ai_mods/<编号>/
    src/...            源文件（mod.toml、cards/、art/、effects/、ai/），供别人修改或基座升级后重编

不含任何共享表，不含卡组码。
"""
import json
import os
import zipfile

FORMAT = 1


def write(out_path, manifest, records, stages, src_dir, ai_files=()):
    """stages：{平台: 暂存目录}，每个平台的资源按记录里的 files[平台] 从对应目录取"""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with zipfile.ZipFile(out_path, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=1))
        z.writestr('cards.json', json.dumps(records, ensure_ascii=False, indent=1))
        for platform, stage in stages.items():
            for r in records:
                for rel in r['files'][platform]:
                    z.write(os.path.join(stage, rel.replace('/', os.sep)), f'assets/{platform}/{rel}')
        for arc, data in ai_files:                 # (zip 内路径, 本地路径或 bytes)
            if isinstance(data, bytes):
                z.writestr(arc, data)
            else:
                z.write(data, arc)
        for root, dirs, files in os.walk(src_dir):
            if os.path.relpath(root, src_dir) == '.':
                dirs[:] = [folder for folder in dirs if folder.lower() not in {'experiments', 'scenarios', 'reports'}]
            dirs[:] = [d for d in dirs if not d.startswith(('.', '__pycache__', 'build'))]
            for fn in files:
                p = os.path.join(root, fn)
                z.write(p, 'src/' + os.path.relpath(p, src_dir).replace(os.sep, '/'))
    return out_path


class Kmod:
    def __init__(self, path):
        self.path = path
        self.z = zipfile.ZipFile(path)
        self.manifest = json.loads(self.z.read('manifest.json'))
        self.cards = json.loads(self.z.read('cards.json'))
        if self.manifest.get('format') != FORMAT:
            raise ValueError(f'{os.path.basename(path)}: 格式版本 {self.manifest.get("format")} 不支持（需要 {FORMAT}）')

    @property
    def id(self):
        return self.manifest['id']

    def extract_assets(self, platform, stage):
        """把本平台的资源解到 stage（kards/Content/... 相对路径）"""
        pre = f'assets/{platform}/'
        for n in self.z.namelist():
            if n.startswith(pre) and not n.endswith('/'):
                dst = os.path.join(stage, n[len(pre):].replace('/', os.sep))
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, 'wb') as f:
                    f.write(self.z.read(n))

    @property
    def ai_code(self):
        return any(n.startswith('ai/') and n.endswith('.py') for n in self.z.namelist())

    def extract_ai(self, dst):
        """把 ai/ 下的文件解到 dst（work/ai_mods/<编号>/），返回解出的文件数"""
        n = 0
        for name in self.z.namelist():
            if not name.startswith('ai/') or name.endswith('/'):
                continue
            rel = name[3:]
            if '..' in rel.split('/') or rel.startswith('/') or ':' in rel:
                raise ValueError(f'{os.path.basename(self.path)}: 非法路径 {name}')
            out = os.path.join(dst, rel.replace('/', os.sep))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, 'wb') as f:
                f.write(self.z.read(name))
            n += 1
        return n

    def close(self):
        self.z.close()
