# -*- coding: utf-8 -*-
"""把开发树里的 UE 资产/字节码库同步进 platform/kafaka/ue/（开源仓库要自包含，不能依赖 Kardre 的 pc/）。
运行（platform 目录）：python tools/vendor_ue.py
做的事：
  1. 原样复制库文件，把 `pc.xxx` 的导入改成 `kafaka.ue.xxx`；
  2. 从几个构建脚本里按函数名抽出共享表补丁函数，拼成 kafaka/ue/tables.py。
开发树里的原文件改了就重跑一次。不要手改 kafaka/ue/ 下的同步文件，改了会被下次同步覆盖。
"""
import ast
import os
import re
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
PLAT = os.path.abspath(os.path.join(HERE, '..'))
KARDRE = os.path.abspath(os.path.join(PLAT, '..'))
DST = os.path.join(PLAT, 'kafaka', 'ue')

LIBS = {
    'pc/ue4_uasset.py': 'ue4_uasset.py',
    'pc/ue4_ar.py': 'ue4_ar.py',
    'pc/kismet_scan.py': 'kismet_scan.py',
    'pc/kismet_dis.py': 'kismet_dis.py',
    'pc/proptable.py': 'proptable.py',
    'pc/kcomp.py': 'kcomp.py',
    'pc/kprog.py': 'kprog.py',
    'pc/diy_logic.py': 'diy_logic.py',
    'pc/bytecode_edit.py': 'bytecode_edit.py',
    'pc/diy_texture.py': 'diy_texture.py',
    'pc_exp/ch_logic.py': 'ch_logic.py',
    'pc/prop_templates.json': 'prop_templates.json',
    'pc/kfx.py': 'kfx.py',
    'pc/cardfn_sigs.json': 'cardfn_sigs.json',
    'pc/prop_templates2.json': 'prop_templates2.json',
    'pc/bco_sigs.json': 'bco_sigs.json',
}

# (源文件, 函数名)：共享表补丁函数，拼进 tables.py
TABLE_FUNCS = [
    ('pc/build_callback_pak.py', '_patch_deck_code_table'),
    ('pc/build_callback_pak.py', '_patch_gameplay_tags_table'),
    ('pc/build_callback_pak.py', '_patch_card_images_table'),
    ('pc/build_comet_diy_test.py', '_apply_custom_art'),
    ('android/selfpack/integ/build_android_callback_pak.py', '_patch_buff_text_table'),
]

TABLES_HEAD = '''# -*- coding: utf-8 -*-
"""共享表补丁函数（由 tools/vendor_ue.py 从开发树构建脚本抽取生成，勿手改）。"""
import os
import struct

from kafaka.ue.ue4_uasset import UAsset, read_fstring, write_fstring, parse_uv_header

BUFF_TEXT_TABLE = 'kards/Content/Structs/Localization/T_buffTextLocalize'
BUFF_TEXT_TEMPLATE_ROW = 'custom_card_event_front_formation'
'''


def rewrite(src):
    src = re.sub(r'\bfrom pc(?:_exp)?\.(\w+) import', r'from kafaka.ue.\1 import', src)
    src = re.sub(r'\bfrom pc(?:_exp)? import (\w+)', r'from kafaka.ue import \1', src)
    src = re.sub(r'\bimport pc\.(\w+)', r'import kafaka.ue.\1', src)
    return src


def main():
    os.makedirs(DST, exist_ok=True)
    open(os.path.join(DST, '__init__.py'), 'w', encoding='utf-8').write('# UE 资产与字节码库（tools/vendor_ue.py 同步，勿手改）\n')
    for rel, name in LIBS.items():
        sp = os.path.join(KARDRE, rel)
        dp = os.path.join(DST, name)
        if name.endswith('.py'):
            open(dp, 'w', encoding='utf-8', newline='\n').write(rewrite(open(sp, encoding='utf-8').read()))
        else:
            shutil.copy2(sp, dp)
        print('同步', rel)
    parts = [TABLES_HEAD]
    for rel, fn in TABLE_FUNCS:
        src = open(os.path.join(KARDRE, rel), encoding='utf-8').read()
        node = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == fn)
        seg = ast.get_source_segment(src, node)
        parts.append(f'\n\n# 来源：{rel}\n' + rewrite(seg) + '\n')
        print('抽取', rel, fn)
    open(os.path.join(DST, 'tables.py'), 'w', encoding='utf-8', newline='\n').write(''.join(parts))
    # AI 代码检查和 deck.json 规范：和 KAFAKA 运行时同一份（SDK 的 check 用它，见 kafaka/sdk/ai.py）
    src = open(os.path.join(KARDRE, 'native', 'ai_guard.py'), encoding='utf-8').read()
    open(os.path.join(PLAT, 'kafaka', 'ai_guard.py'), 'w', encoding='utf-8', newline='\n').write(
        '# 由 tools/vendor_ue.py 从开发树 native/ai_guard.py 同步，勿手改\n' + src)
    print('同步 native/ai_guard.py')


if __name__ == '__main__':
    main()
