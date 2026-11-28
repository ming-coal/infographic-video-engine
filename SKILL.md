---
name: infographic-video-engine
description: 用 Python + Skia 逐帧渲染信息图讲解视频（深棕 #141210 + 橙 #E07A4F 风格，1920×1080/60fps），一套「薄应用层 + 厚引擎层」的完整制作方案。涵盖 TTS 词对齐生成时间线、逐帧镜头绘制、8 路并行编码、A 小调 BGM 合成与 ducking 混音、封面生成。当用户要求「做一期信息图/知识讲解视频」「套用 Claude 原理那期/006 那期的视频方案」「用 Skia 逐帧渲染视频」「把旁白词对齐到动画」「生成视频封面两版」时使用本 skill。也用于诊断这套管线的问题（字幕错位、时长对不上、混音响度、BGM 缺失、封面图形错位）。
agent_created: true
---

# 信息图视频引擎（Skia 逐帧 · 薄应用 + 厚引擎）

## 核心原则：机制可复用，物证每期自定

这是本 skill 最重要的区分，直接决定成败（006 期封面曾因此返工三次）：

- **机制（照搬，不要重写）**：Skia 逐帧渲染、色板与绘图原语、字体逐字回退、词对齐 Cue、
  时间线唯一事实源、分段并行编码、A 小调 BGM 合成与 ducking 混音、封面布局骨架
  （点阵 + 光晕 + 暗角 + chip 步进 + 页脚 + 尺寸与降采样）。
- **物证/内容（每期必须换成自己的）**：镜头文案 SCENES、每镜图形（讲什么就画什么）、
  封面中央图形、chip 文案、标题与页脚数字。**绝不能照抄上一期的专属图形**——
  Claude 期的 token 注意力弧和层叠卡片是讲 Claude 工作原理的专属物证，
  放到讲「改镜头怎么验收」的 006 里就是形对意错。

判断口诀：**机制是「怎么画」，物证是「画什么」。前者复用，后者重写。**

## 资产索引

本 skill 自带两套经过实战验证的代码，**直接复制到新项目即可用**：

| 路径 | 内容 | 用法 |
|---|---|---|
| `assets/engine/` | 厚引擎 7 个脚本：`render.py`（绘图原语 + 镜头注册 + 主循环）、`tts.py`、`audio.py`、`build.py`、`cover.py`、`stills.py`、`script.py` | 原样放进新期 `video/<name>/`，机制层不改动 |
| `assets/template/` | 薄应用层 8 个脚本（006 期 worked example）：`preview.py`、`make_voice.py`、`make_bgm.py`、`make_mix.py`、`build.py`、`render_chunk.py`、`cover_claude.py`、`sample.py` | 复制到新期目录后按本期文案/物证改写；含正确经验的实现 |
| `assets/shared/avatar.jpg` | 内置片尾头像 | 脚手架复制到新工程 `assets/`，别人安装后无需自带头像 |
| `scripts/doctor.py` | 环境自检 | 安装后先跑，列出缺的 Python 包 / 二进制 / 字体 / 素材 |

**路径已由脚手架处理**：模板脚本里的 `ENGINE` 默认取 `os.path.join(HERE, 'engine')`，
`AVATAR_PATH` 默认取 `os.path.join(HERE, 'assets', 'avatar.jpg')`。`scaffold.py` 会把引擎复制到
新工程 `engine/`、头像复制到 `assets/`，并生成 `engine/work/timeline.json` stub，
因此拷到别人机器也能 import，工程可整体搬走。

- 指向外部引擎：`export INFOGRAPHIC_ENGINE=/path/to/engine`，或传 `--engine` / `--avatar`。
- 旧工程沿用原绝对路径：`--legacy`，路径从环境变量 `INFOGRAPHIC_LEGACY_ENGINE/AVATAR`
  或 `scripts/legacy_paths.local.json`（已 gitignore）读取，不写死在仓库里。

详细文档（按需读，不要一次全读）：

| 参考 | 何时读 |
|---|---|
| `references/engine.md` | 要写镜头函数、用绘图原语、理解 Cue / timeline 数据结构时 |
| `references/pipeline.md` | 跑流水线、查命令参数、排查渲染/编码问题时 |
| `references/audio.md` | 调 BGM、混音、响度、音效时 |
| `references/pitfalls.md` | **开工前必读**：正确经验 + 踩坑反面清单 |

## 工作流（六步）

### 0. 前置检查

- 一键自检：`python3 scripts/doctor.py`；依赖清单见 `requirements.txt`
  （`python3 -m pip install -r requirements.txt`）。
- Python 包：`skia-python`、`numpy`、`scipy`、`Pillow`（接触表）；`edge_tts`（走 Python 库方案时）。
- 外部二进制：`ffmpeg` / `ffprobe` 在 PATH。`edge-tts` 解析顺序为环境变量 `EDGE_TTS` →
  PATH → 旧版 `~/Library/Python/3.9/bin/edge-tts`；mp3→wav 优先 `afconvert`，
  缺失时自动用 `ffmpeg`。edge-tts 需要联网访问微软语音服务。
- 字体：默认仍是 `PingFang SC` / `Menlo`，逐字回退链已加入 `Noto Sans CJK SC`、
  `Microsoft YaHei`、`DejaVu Sans Mono` 等；可用环境变量 `INFOGRAPHIC_SANS` /
  `INFOGRAPHIC_MONO` 改首选字体，非 macOS 安装对应字体即可。
- 先读 `references/pitfalls.md`。

### 1. 写文案（唯一文本源）

在新期应用层 `preview.py` 定义 `SCENES`：每个场景一个 `dict(id, step, dur, lead, tail, text)`，
`text` 是这一镜的全部旁白。**只在这里存一份文案**，配音/字幕/画面都从它派生——
2026-11-25 曾因文案抄两份导致词序与音频错位。

### 2. TTS → 时间线（唯一事实源）

跑 `make_voice.py`：逐句合成旁白（本机走 `edge-tts` CLI），产出每镜 wav + 句级 SRT/VTT，
落地 `work/<id>-timeline.json`。**一切时间以这个 JSON 为准**，render/audio/build 都读它。
- 句级 `start` 必须加场景 `lead` 偏移（`start = s['lead'] + t0`），否则字幕提前。
- 要更高精度走引擎 `tts.py` 的 `edge_tts` Python 库 + `WordBoundary` 真词边界；
  CLI 的 `--write-subtitles` 只有句级，词级靠句内字数比例插值（±200ms）。

### 3. 逐镜写画面

在 `preview.py` 写镜头函数（统一签名 `(c, t, sc, cu)`，`t` 是相对场景起点的秒数），
注册进 `FUNCS = {id: fn}`。`t` 上用 `seg(t, a, b)` / `ease()` 做动画，
用 `cu.w(i, sub)` 把关键帧钉在旁白词上（006 的 `cw(cu, sub)` 会自动搜行，更稳）。

import 引擎后**覆写四个全局**：`R.SCENES / R.TOTAL / R.SUBS / R.CUES`，
这样引擎的 `draw_subs` / `Cue` 自动用新时间线，无需改引擎一行代码。

### 4. 音频

`make_bgm.py` 合成 A 小调氛围铺底（段落门控起点读时间线），`make_mix.py` 混入人声 +
ducking + 音效。**先读时间线拿 TOTAL，再分配缓冲区**——006 曾因先用估算时长分配导致
BGM 比成片短 4.8s。参数与公式见 `references/audio.md`。

### 5. 渲染出片

`build.py` 起 8 个 `render_chunk.py` 并行逐帧渲染 → concat → 与 mix.wav 合流。
交付口径：1920×1080 / 60fps / crf 14 / bt709 全标记；命令见 `references/pipeline.md`。
出片前用 `stills.py <id>:<lt>` 抽关键帧自检（首屏 / 最复杂一镜 / 片尾）。

### 6. 封面两版

`cover_claude.py`：沿用引擎 `cover_bg` / `spark` / `chip` / 页脚 / 尺寸的**机制**，
中央图形换成**本期物证**（006 是切点两帧 + 三轨时间线）。
原生 1440×1920 / 1920×1440 渲染后 LANCZOS 降采样到 1080×1440 / 1440×1080。
自检查底部留白（≥70px）与物证可辨性（缩到 150px 宽仍能看出有东西）。

## 快速命令

```bash
# 安装后先自检（缺依赖会逐条列出）
python3 scripts/doctor.py

# 一键建新期目录（复制引擎 + 模板 + 内置头像，自动替换路径）
python3 scripts/scaffold.py <新期目录> --episode <期号> --slug <英文标识>
# 老工程沿用旧路径：加 --legacy，或显式 --engine /path/to/engine --avatar /path/to/avatar.jpg

# 新期目录里的标准流水线
python3 make_voice.py                 # 1. 配音 + 时间线（先跑，其他都依赖它）
python3 preview.py                    # 2. 出静帧样张（work/stills + 接触表）
python3 make_bgm.py                   # 3. BGM
python3 make_mix.py                   # 4. 混音
python3 build.py                      # 5. 8 路并行渲染 + 合流出片
python3 cover_claude.py               # 6. 封面两版
```
