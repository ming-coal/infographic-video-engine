#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""公开仓库的自检：脱敏、语法、脚手架可用性。

不依赖 skia / ffmpeg，可在无渲染环境的 CI 里跑。
    python3 tests/test_public.py
"""
import json
import os
import py_compile
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXT_EXT = {".py", ".md", ".txt", ".json", ".html", ".yml", ".yaml", ".sh", ""}
BAD_PATTERNS = ["/Users/", "/home/", "duanmingxin", "video&content"]


def iter_text_files():
    for p in ROOT.rglob("*"):
        if not p.is_file():
            continue
        if any(part in {"__pycache__", ".git", "work", "out", "docs", "tests"} for part in p.relative_to(ROOT).parts):
            continue
        if p.suffix not in TEXT_EXT:
            continue
        try:
            yield p, p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue


class TestPublicRepo(unittest.TestCase):
    def test_no_local_absolute_paths(self):
        hits = []
        for p, text in iter_text_files():
            for bad in BAD_PATTERNS:
                if bad in text:
                    line = next(i for i, l in enumerate(text.splitlines(), 1) if bad in l)
                    hits.append(f"{p.relative_to(ROOT)}:{line} 含 {bad!r}")
        self.assertEqual(hits, [], "仓库里不能出现本机绝对路径：\n" + "\n".join(hits))

    def test_skill_frontmatter(self):
        text = (ROOT / "SKILL.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---"), "SKILL.md 需要 frontmatter")
        head = text.split("---")[1]
        self.assertIn("name:", head)
        self.assertIn("description:", head)
        self.assertIn("infographic-video-engine", head)

    def test_requirements_present(self):
        text = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        for pkg in ("skia-python", "numpy", "scipy", "Pillow"):
            self.assertIn(pkg, text)

    def test_all_python_compiles(self):
        bad = []
        for p in ROOT.rglob("*.py"):
            if "__pycache__" in p.parts:
                continue
            try:
                py_compile.compile(str(p), doraise=True, cfile=str(Path(tempfile.gettempdir()) / "pycheck.pyc"))
            except py_compile.PyCompileError as e:
                bad.append(f"{p.relative_to(ROOT)}: {e.msg}")
        self.assertEqual(bad, [], "\n".join(bad))

    def test_scaffold_default_is_self_contained(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "ep007"
            r = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "scaffold.py"),
                 str(dest), "--episode", "7", "--slug", "ep007"],
                capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)

            preview = (dest / "preview.py").read_text(encoding="utf-8")
            self.assertIn("os.path.join(HERE, 'engine')", preview)
            self.assertNotIn("/Users/", preview)

            self.assertTrue((dest / "engine" / "render.py").exists())
            self.assertTrue((dest / "engine" / "work" / "timeline.json").exists())
            stub = json.loads((dest / "engine" / "work" / "timeline.json").read_text())
            self.assertEqual(stub["scenes"], [])

            # 头像复制到工程内，工程可整体搬走
            self.assertTrue((dest / "assets" / "avatar.jpg").exists())

    def test_scaffold_rejects_legacy_without_paths(self):
        if (ROOT / "scripts" / "legacy_paths.local.json").exists():
            self.skipTest("本机有 legacy_paths.local.json，跳过")
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("INFOGRAPHIC_LEGACY_")}
        with tempfile.TemporaryDirectory() as tmp:
            r = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "scaffold.py"),
                 str(Path(tmp) / "ep008"), "--episode", "8", "--slug", "ep008", "--legacy"],
                capture_output=True, text=True, env=env)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("--legacy 需要旧工程路径", r.stderr)

    def test_install_dry_run(self):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "install.py"), "--dry-run"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("文件：", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
