# infographic-video-engine

用 Python + Skia 逐帧渲染信息图讲解视频。深棕 `#141210` + 橙 `#E07A4F`，1920×1080 / 60fps，
一套「薄应用层 + 厚引擎层」的完整制作方案：TTS 词级时间线 → 逐帧绘制 → 8 路并行编码 →
BGM 合成与 ducking 混音 → 双比例封面。

> **English**: A Skia-based frame-by-frame infographic video engine (1920×1080/60fps) with
> word-level TTS alignment, parallel chunk encoding, procedural BGM/ducking mix and
> dual-ratio covers. Chinese-first docs; code comments are in Chinese.

![能力展示](docs/hero.png)

**[在线能力展示页 →](https://ming-coal.github.io/infographic-video-engine/showcase.html)**（也可克隆后打开 `docs/showcase.html`） —— 12 个镜头悬停即播、点击放大、底部连续时间轴可跳转。
所有片段都是从真实成片按帧抽出来的，不是手绘模拟。

---

## 这是什么

这不是「一键生成视频」的工具。它把一期信息图视频拆成两层：

| 层 | 内容 | 是否可复用 |
|---|---|---|
| **机制层**（`assets/engine/`） | Skia 绘图原语、色板、字体回退、`Cue` 词对齐、背景网格、HUD、字幕、片尾 | 照搬，不要重写 |
| **应用层**（`assets/template/`） | 每期 8 个脚本：`preview.py` 的 `SCENES`、每镜图形、封面中央图形、chip 文案 | **每期必须换** |

核心原则只有一条：**机制复用，物证重写**。
Claude 期的 token 注意力弧是为了讲 Claude 才画的；把它搬到「改镜头怎么验收」那期，
形对意错。这也是本仓库只提供机制、不提供可直接套用的成片内容的原因。

## 能做什么

- **逐帧矢量绘制**：3D 点云、注意力弧、层叠卡片、概率条、热力图、思考树、百万 token 矩阵、
  智能体循环、代码高亮缩略网格 —— 全部是代码画出来的，改参数即可重排。
- **词级对齐**：`edge-tts` 的 WordBoundary 直接给每个词的 `offset/duration`，
  时间线是唯一事实源，画面与字幕读同一份数据。
- **8 路并行分片编码**：长片按帧区间切块并行渲染，再无损拼接，避免单进程跑满一小时。
- **程序化 BGM + ducking**：A 小调合成，旁白出现时自动压低音乐，不需要版权素材。
- **双比例封面**：3:4 与 4:3，原生渲染而非裁切。

## 安装

```bash
# 方式一：skills CLI
npx skills add ming-coal/infographic-video-engine

# 方式二：克隆后本地安装
git clone https://github.com/ming-coal/infographic-video-engine
python3 infographic-video-engine/scripts/install.py --target workbuddy

# 方式三：不安装，直接用脚本
python3 infographic-video-engine/scripts/scaffold.py ./ep007 --episode 7 --slug ep007
```

`install.py` 支持 `workbuddy` / `claude` / `opencode` 三个目标，也可用 `--dest` 指定任意目录。
`--dry-run` 只打印将要复制的文件。

### 依赖（诚实清单）

```bash
python3 -m pip install -r requirements.txt
# skia-python / numpy / scipy / Pillow / edge-tts
```

外部二进制（不在 pip 里）：

| 依赖 | 用途 | 缺失后果 |
|---|---|---|
| `ffmpeg` / `ffprobe` | 逐帧编码、拼接、混流、抽帧 | 完全无法出片 |
| `edge-tts`（可选） | 默认走 CLI 生成配音 | 自动回退到 Python 库；两者都没有则无法配音 |
| `afconvert`（仅 macOS） | mp3 → wav | 自动回退到 ffmpeg |

先跑自检，确认环境齐不齐：

```bash
python3 scripts/doctor.py
```

## 快速开始

```bash
# 1. 建工程（复制引擎 + 模板，生成 timeline stub，复制示例头像）
python3 scripts/scaffold.py ./ep007 --episode 7 --slug ep007

# 2. 改写这一期的文案与图形
#    preview.py::SCENES 是唯一文案源；每个 s_* 函数画这一期的物证

# 3. 流水线
cd ep007
python3 make_voice.py        # TTS + WordBoundary → work/ep007-timeline.json
python3 preview.py           # 出关键静帧，先验画面
python3 make_bgm.py          # 按真实 TOTAL 生成 BGM
python3 make_mix.py          # 旁白 + BGM + 音效，ducking 混音
python3 build.py 8           # 8 路并行渲染 + 拼接 → work/ep007-1080p60.mp4
python3 cover_claude.py      # 3:4 / 4:3 双封面
```

工程是**自包含**的：`ENGINE` 默认指向 `./engine`，头像默认 `./assets/avatar.jpg`，
整个目录可以搬走或打包给别人。要指向外部引擎时用 `export INFOGRAPHIC_ENGINE=/path/to/engine`。

### 兼容旧工程

老工程用的是作者本机的绝对路径。`--legacy` 保留了这个行为，但路径不再写死在仓库里，
而是从环境变量或 `scripts/legacy_paths.local.json`（已在 `.gitignore`）读取：

```bash
export INFOGRAPHIC_LEGACY_ENGINE=/path/to/old/engine
export INFOGRAPHIC_LEGACY_AVATAR=/path/to/old/avatar.jpg
python3 scripts/scaffold.py ./ep008 --episode 8 --slug ep008 --legacy
```

## 目录结构

```text
SKILL.md                    # skill 定义（触发词、六步工作流、验收清单）
assets/engine/              # 厚引擎层：绘图原语、Cue、背景、HUD、字幕
assets/template/            # 薄应用层：8 个示例脚本（006 期 worked example）
assets/shared/avatar.jpg    # 片尾示例头像（可替换/删除，缺失时画占位圆环）
references/                 # engine / pipeline / audio / pitfalls 四份深入文档
scripts/scaffold.py         # 建新期工程
scripts/doctor.py           # 环境自检
scripts/install.py          # 安装到 skills 目录
docs/showcase.html          # 交互式能力展示页
tests/test_public.py        # 脱敏检查 + 冒烟测试
```

## 已知限制

- **不是开箱即用的内容生成器**。文案、图形、封面的「物证」每期都要自己写，这是设计意图。
- **字体依赖**：默认 `PingFang SC` / `Menlo`，非 macOS 会回退到 Noto Sans CJK / 微软雅黑 / DejaVu，
  字形宽度会变，极端情况下需要微调排版。可用 `INFOGRAPHIC_SANS` / `INFOGRAPHIC_MONO` 覆盖。
- **TTS 需要联网**，且会把旁白文本发给微软语音服务。静帧、BGM、编码都离线可跑。
- **容器比时间线长约 1s**：`mix.wav` 按 `TOTAL + 1.0` 分配缓冲区，这是既定口径，不是 bug。
- **BGM 是程序合成的**，适合讲解片，不适合需要真实乐器的场合。
- 无遥测、无网络回传（除 TTS）。

## 验证

```bash
python3 tests/test_public.py
```

覆盖：仓库内无本机绝对路径、`py_compile` 全部脚本、脚手架默认路径与头像复制、
`timeline.json` stub 生成、`preview.py` 可 import。

## 商标与素材

`Claude`、`Gemini` 等名称是各自所有者的商标，仓库中的示例仅用于技术演示，
不包含任何官方素材或音频。`assets/shared/avatar.jpg` 是示例头像，
可自由替换或删除（删除后片尾会画一个占位圆环）。

## License

MIT。见 [LICENSE](LICENSE)。
