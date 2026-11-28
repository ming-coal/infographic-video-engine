#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把本 skill 安装到 agent 的 skills 目录（或任意目录）。

用法：
    python3 scripts/install.py                      # 默认装到 WorkBuddy
    python3 scripts/install.py --target claude
    python3 scripts/install.py --dest ~/my-skills/infographic-video-engine
    python3 scripts/install.py --dry-run            # 只看会复制什么
    python3 scripts/install.py --with-docs          # 连展示页一起装
"""
import argparse
import shutil
import sys
from pathlib import Path

SKILL_NAME = "infographic-video-engine"
REPO = Path(__file__).resolve().parent.parent

TARGETS = {
    "workbuddy": Path.home() / ".workbuddy" / "skills",
    "claude": Path.home() / ".claude" / "skills",
    "opencode": Path.home() / ".config" / "opencode" / "skill",
}

SKIP_DIRS = {"__pycache__", ".git", ".github", "work", "out"}
SKIP_FILES = {"legacy_paths.local.json", ".DS_Store"}


def collect(with_docs=False, with_tests=False):
    """列出要安装的文件（相对仓库根）。"""
    out = []
    for p in sorted(REPO.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(REPO)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if p.suffix in (".pyc", ".pyo"):
            continue
        if p.name in SKIP_FILES:
            continue
        if rel.parts and rel.parts[0] == "docs" and not with_docs:
            continue
        if rel.parts and rel.parts[0] == "tests" and not with_tests:
            continue
        out.append(rel)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--target", choices=sorted(TARGETS), default="workbuddy",
                    help="安装目标（默认 workbuddy）")
    ap.add_argument("--dest", default=None,
                    help="直接指定安装后的 skill 目录，覆盖 --target")
    ap.add_argument("--dry-run", action="store_true", help="只打印，不写文件")
    ap.add_argument("--force", action="store_true", help="目标已存在时覆盖")
    ap.add_argument("--with-docs", action="store_true", help="连 docs/ 展示页一起装")
    ap.add_argument("--print-prompt", action="store_true", help="安装后打印一段可直接粘贴给 agent 的提示")
    args = ap.parse_args()

    dest = (Path(args.dest).expanduser().resolve()
            if args.dest else TARGETS[args.target] / SKILL_NAME)
    files = collect(args.with_docs)

    if dest.exists() and not args.force:
        if not args.dry_run:
            sys.exit(f"目标已存在：{dest}\n加 --force 覆盖，或用 --dest 换个位置。")
        print(f"提示：目标已存在（{dest}），实跑需 --force")
    if dest.exists() and args.dry_run:
        print(f"[dry-run] 将删除并重建：{dest}")

    print(f"来源：{REPO}")
    print(f"目标：{dest}")
    print(f"文件：{len(files)} 个" + ("（含 docs）" if args.with_docs else ""))
    if args.dry_run:
        for rel in files[:12]:
            print(f"  + {rel}")
        if len(files) > 12:
            print(f"  ... 其余 {len(files) - 12} 个")
        print("[dry-run] 未写入任何文件。")
        return

    if dest.exists():
        shutil.rmtree(dest)
    for rel in files:
        dst = dest / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / rel, dst)

    print(f"已安装 → {dest}")
    print("\n下一步：")
    print(f"  python3 {dest}/scripts/doctor.py")
    if args.print_prompt:
        print("\n可粘贴给 agent 的提示：")
        print(f"  读取 {dest}/SKILL.md，按里面的六步工作流帮我做一期视频。"
              f"先跑 {dest}/scripts/doctor.py 确认环境。")


if __name__ == "__main__":
    main()
