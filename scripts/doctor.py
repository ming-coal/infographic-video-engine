#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""环境自检：别人安装 skill 后先跑这个，缺什么一目了然。

用法：
    python3 scripts/doctor.py
    python3 scripts/doctor.py --avatar /path/to/avatar.jpg
"""
import argparse
import importlib.util
import os
import shutil
import sys

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BUNDLED_AVATAR = os.path.join(SKILL, 'assets', 'shared', 'avatar.jpg')

CORE_MODULES = ['skia', 'numpy', 'scipy', 'PIL']
OPTIONAL_MODULES = ['edge_tts']
BINARIES = ['ffmpeg', 'ffprobe']
FONTS = ['PingFang SC', 'Menlo', 'Hiragino Sans GB', 'Noto Sans CJK SC',
         'Microsoft YaHei', 'DejaVu Sans Mono']


def module_status(name):
    try:
        return bool(importlib.util.find_spec(name))
    except (ImportError, ValueError):
        return False


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--avatar', default=BUNDLED_AVATAR, help='要检查的头像路径')
    args = ap.parse_args()

    problems = []
    print('== Python 模块 ==')
    for m in CORE_MODULES:
        ok = module_status(m)
        print(f'  {"OK  " if ok else "MISS"} {m}')
        if not ok:
            problems.append(f'pip install {"Pillow" if m == "PIL" else m}')

    print('== 可选模块 ==')
    edge_cli = (os.environ.get('EDGE_TTS') and os.path.exists(os.environ['EDGE_TTS'])) \
        or shutil.which('edge-tts') \
        or os.path.exists(os.path.expanduser('~/Library/Python/3.9/bin/edge-tts'))
    for m in OPTIONAL_MODULES:
        ok = module_status(m)
        print(f'  {"OK  " if ok else "MISS"} {m}' + ('' if ok else '  （CLI 可用则不影响）'))
    print(f'  {"OK  " if edge_cli else "MISS"} edge-tts CLI / EDGE_TTS')
    if not module_status('edge_tts') and not edge_cli:
        problems.append('pip install edge-tts 或设置 EDGE_TTS')

    print('== 外部二进制 ==')
    for b in BINARIES:
        ok = bool(shutil.which(b))
        print(f'  {"OK  " if ok else "MISS"} {b}: {shutil.which(b) or ""}')
        if not ok:
            problems.append(f'安装 {b} 并加入 PATH')
    afc = bool(shutil.which('afconvert'))
    ffm = bool(shutil.which('ffmpeg'))
    print(f'  {"OK  " if afc or ffm else "MISS"} mp3→wav: '
          f'{"afconvert" if afc else ("ffmpeg" if ffm else "都需要")}')
    if not afc and not ffm:
        problems.append('安装 afconvert(macOS) 或 ffmpeg')

    print('== 字体（按 Skia 匹配，缺字会逐字回退） ==')
    try:
        import skia
        for fam in FONTS:
            tf = skia.Typeface(fam, skia.FontStyle(400, skia.FontStyle.kNormal_Width,
                                                   skia.FontStyle.kUpright_Slant))
            print(f'  {"OK  " if tf else "MISS"} {fam}')
    except ImportError:
        print('  SKIP 未装 skia，无法检查字体')

    print('== 素材 ==')
    ok = os.path.isfile(args.avatar)
    print(f'  {"OK  " if ok else "MISS"} avatar: {args.avatar}')
    if not ok:
        problems.append(f'头像不存在：{args.avatar}；可传 --avatar 指定')

    if problems:
        print('\n待处理：')
        for p in dict.fromkeys(problems):
            print('  -', p)
        sys.exit(1)
    print('\n环境就绪。')


if __name__ == '__main__':
    main()
