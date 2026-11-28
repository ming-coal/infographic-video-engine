#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键搭建新一期的信息图视频工程目录。

从本 skill 的 assets/engine + assets/template 复制脚本到新期目录，
替换期号标记（s6-/006），并可选地覆盖引擎路径与头像路径。

默认使用**新工程自己的 engine/** 与 skill 内置头像（复制到新工程的 assets/），
因此拷到别人机器也能跑，工程自身可整体移动。

旧用法保留：--legacy 复刻旧版绝对路径行为，路径从环境变量或本地
scripts/legacy_paths.local.json 读取（该文件已在 .gitignore，不会随仓库发布）。

用法：
    python3 scaffold.py <新期目录> --episode 7 --slug ep007
    python3 scaffold.py /path/to/ep007 --episode 7 --slug ep007 \
        --engine /path/to/engine --avatar /path/to/avatar.jpg
    python3 scaffold.py <新期目录> --episode 7 --slug ep007 --legacy

不覆盖已存在的文件（除非 --force）。
"""
import argparse
import json
import os
import re
import shutil
import sys

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINE_SRC = os.path.join(SKILL, 'assets', 'engine')
TEMPLATE_SRC = os.path.join(SKILL, 'assets', 'template')
BUNDLED_AVATAR = os.path.join(SKILL, 'assets', 'shared', 'avatar.jpg')
LEGACY_FILE = os.path.join(SKILL, 'scripts', 'legacy_paths.local.json')

ENGINE_LINE = re.compile(r'^ENGINE = .*$', re.M)
AVATAR_LINE = re.compile(r'^AVATAR_PATH = .*$', re.M)


def legacy_paths():
    """旧工程路径：环境变量优先，其次本地 legacy_paths.local.json。"""
    eng = os.environ.get('INFOGRAPHIC_LEGACY_ENGINE')
    av = os.environ.get('INFOGRAPHIC_LEGACY_AVATAR')
    if eng and av:
        return eng, av
    if os.path.exists(LEGACY_FILE):
        try:
            with open(LEGACY_FILE, encoding='utf-8') as f:
                d = json.load(f)
        except Exception:
            d = {}
        eng = eng or d.get('engine')
        av = av or d.get('avatar')
    return eng, av


def replacements(ep, slug, engine=None, avatar=None):
    """期号替换 + 可选的引擎/头像覆盖。engine/avatar 为 None 时保留模板默认（相对路径）。"""
    repls = [
        (re.compile(r's6-timeline\.json'), f'{slug}-timeline.json'),
        (re.compile(r's6-1080p60'), f'{slug}-1080p60'),
        (re.compile(r's6-motion-sample'), f'{slug}-motion-sample'),
        (re.compile(r's6-'), f'{slug}-'),
        (re.compile(r'\b006\b'), f'{ep:03d}'),
        # 场景 id 里的 006 落款/字幕期号已由上面处理；此处处理中文文案中的「006 期」
        (re.compile(r'006 期'), f'{ep:03d} 期'),
    ]
    if engine:
        repls.insert(0, (ENGINE_LINE, f'ENGINE = {json.dumps(engine, ensure_ascii=False)}'))
    if avatar:
        repls.insert(0, (AVATAR_LINE, f'AVATAR_PATH = {json.dumps(avatar, ensure_ascii=False)}'))
    return repls


def rewrite(text, repls):
    for old, new in repls:
        text = old.sub(new, text) if hasattr(old, 'sub') else text.replace(old, new)
    return text


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('dest', help='新期工程目录（不存在则创建）')
    ap.add_argument('--episode', type=int, required=True, help='期号数字，如 7')
    ap.add_argument('--slug', required=True, help='文件标识，如 ep007')
    ap.add_argument('--engine', default=None, help='引擎目录绝对路径；默认用新工程自己的 engine/')
    ap.add_argument('--avatar', default=None, help='头像绝对路径；默认复制 skill 内置头像到新工程')
    ap.add_argument('--legacy', action='store_true', help='复刻旧版默认值（旧工程绝对路径），兼容老工程')
    ap.add_argument('--force', action='store_true', help='覆盖已存在文件')
    args = ap.parse_args()

    dest = os.path.abspath(args.dest)
    engine_dir = os.path.join(dest, 'engine')
    os.makedirs(dest, exist_ok=True)
    os.makedirs(engine_dir, exist_ok=True)
    os.makedirs(os.path.join(dest, 'work'), exist_ok=True)
    os.makedirs(os.path.join(dest, 'work', 'stills'), exist_ok=True)
    os.makedirs(os.path.join(dest, 'work', 'voice'), exist_ok=True)
    os.makedirs(os.path.join(dest, 'out'), exist_ok=True)

    if args.legacy:
        engine_arg, avatar_arg = legacy_paths()
        if not engine_arg or not avatar_arg:
            sys.exit(
                '--legacy 需要旧工程路径，但本机未配置。\n'
                '  方式一：export INFOGRAPHIC_LEGACY_ENGINE=/path/to/engine\n'
                '          export INFOGRAPHIC_LEGACY_AVATAR=/path/to/avatar.jpg\n'
                f'  方式二：写 {LEGACY_FILE}（已在 .gitignore，不会随仓库发布）\n'
                '  方式三：直接用 --engine / --avatar 显式指定。'
            )
        engine_arg = os.path.abspath(engine_arg)
        avatar_arg = os.path.abspath(avatar_arg)
        for p, label in ((engine_arg, '引擎目录'), (avatar_arg, '头像文件')):
            if not os.path.exists(p):
                sys.exit(f'--legacy 指定的{label}不存在：{p}')
        copy_avatar = False
    else:
        engine_arg = os.path.abspath(args.engine) if args.engine else None
        avatar_arg = os.path.abspath(args.avatar) if args.avatar else None
        copy_avatar = avatar_arg is None

    # engine/render.py 在 import 期就读 engine/work/timeline.json；
    # 先放一个最小 stub，保证新工程 import 即成功（之后由 make_voice.py 的真实时间线接管）。
    eng_work = os.path.join(engine_dir, 'work')
    os.makedirs(eng_work, exist_ok=True)
    tl_stub = os.path.join(eng_work, 'timeline.json')
    if not os.path.exists(tl_stub) or args.force:
        with open(tl_stub, 'w', encoding='utf-8') as f:
            json.dump({'fps': 60, 'total': 0.0, 'scenes': []}, f,
                      ensure_ascii=False, indent=1)

    # 内置头像复制到新工程，工程可整体搬走
    if copy_avatar:
        dst_av = os.path.join(dest, 'assets', 'avatar.jpg')
        os.makedirs(os.path.dirname(dst_av), exist_ok=True)
        if os.path.exists(BUNDLED_AVATAR):
            shutil.copy2(BUNDLED_AVATAR, dst_av)
            avatar_display = dst_av
        else:
            avatar_display = '(未找到内置头像，片尾会画占位圆环)'
            print('WARN: 未找到内置头像 assets/shared/avatar.jpg', file=sys.stderr)
    else:
        avatar_display = avatar_arg

    repls = replacements(args.episode, args.slug, engine_arg, avatar_arg)

    copied = []
    for src_dir, dst_dir in ((ENGINE_SRC, engine_dir), (TEMPLATE_SRC, dest)):
        for name in sorted(os.listdir(src_dir)):
            src = os.path.join(src_dir, name)
            if not os.path.isfile(src) or not name.endswith('.py'):
                continue
            dst = os.path.join(dst_dir, name)
            if os.path.exists(dst) and not args.force:
                print(f'SKIP (exists) {dst}', file=sys.stderr)
                continue
            with open(src, encoding='utf-8') as f:
                text = f.read()
            text = rewrite(text, repls)
            with open(dst, 'w', encoding='utf-8') as f:
                f.write(text)
            copied.append(dst)

    print(f'Scaffolded {len(copied)} files into {dest}')
    print('Engine:', engine_arg or engine_dir)
    print('Avatar:', avatar_display)
    print('App scripts:', dest)
    print('\nNext:')
    print('  1. Rewrite preview.py::SCENES for this episode (only source of text)')
    print('  2. Replace every scene function graphic with THIS episode evidence')
    print('  3. Run: python3 make_voice.py → preview.py → make_bgm.py → make_mix.py → build.py → cover_claude.py')


if __name__ == '__main__':
    main()
