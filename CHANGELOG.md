# Changelog

## 0.1.0 — 2026-11-28

首个公开版本。

### 新增
- `scripts/install.py`：安装到 `workbuddy` / `claude` / `opencode`，支持 `--dest`、`--dry-run`、`--with-docs`。
- `scripts/doctor.py`：环境自检（Python 包、ffmpeg、字体、头像、时间线）。
- `tests/test_public.py` + GitHub Actions：脱敏检查、`py_compile`、脚手架冒烟。
- `docs/showcase.html`：交互式能力展示页（12 镜悬停播放 + 连续时间轴）。

### 修复
- **脚手架不再写死作者本机路径**：`ENGINE` 默认指向新工程 `engine/`，头像自动复制到 `assets/`，
  并生成 `engine/work/timeline.json` stub，别人安装后可直接 import。
- **`make_mix.word_t` 按词索引取时间**：原先用字符下标索引 `words`，
  遇到 WordBoundary 的多字词（如「第四个」）会整体错位。
- **BGM 缓冲区顺序**：先读真实 `TOTAL` 再算 `N`，不再固定 86s 导致 BGM 比成片短。
- **TTS / 转码跨平台**：`edge-tts` 按 `EDGE_TTS → PATH → 旧 macOS 路径` 解析；
  `afconvert` 缺失时自动改用 `ffmpeg`。
- **字体回退**：新增 Noto Sans CJK / 微软雅黑 / DejaVu，可用 `INFOGRAPHIC_SANS/MONO` 覆盖。
- **头像缺失兜底**：片尾画占位圆环，不再整段崩掉。
- `--legacy` 改用环境变量或 `scripts/legacy_paths.local.json` 读取旧路径，仓库内不含个人路径。
