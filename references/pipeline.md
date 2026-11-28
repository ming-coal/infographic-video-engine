# 流水线与命令参考

## 一、执行顺序（强依赖，不可乱序）

```
script.py / preview.py::SCENES  (文案，唯一文本源)
   │
   ▼ make_voice.py  或  engine/tts.py
work/voice/*.wav + work/<id>-timeline.json  (唯一事实源)
   │                    │
   │                    ├──► preview.py / render_chunk.py  (逐帧画面)
   │                    ├──► make_bgm.py / make_mix.py     (音频)
   │                    └──► build.py                       (帧数 = total*fps)
   ▼
build.py: 8 路并行渲染 → concat → mux → 最终 MP4
cover_claude.py: 独立封面两版
```

**铁律**：`timeline.json` 必须由配音步骤先生成；render/audio/build 在 import 期就 `json.load`，
文件不存在会直接报错。文案只存 SCENES 一份，杜绝抄两份导致词序错乱。

## 二、TTS 与词对齐

### 方案 A：Python 库（引擎 `tts.py`，真词边界，精度高）
- `VOICE='zh-CN-YunxiNeural'`, `RATE='+6%'`, `LEAD=0.8`, `GAP=0.32`, `TAIL=1.1`, `OVERLAP=0.6`, `FPS=60`
- `Communicate(text, VOICE, rate=RATE, boundary='WordBoundary')`，从 `WordBoundary` 事件取
  `(offset/1e7, duration/1e7, text)`，用 `text.find(w, pos)` 对回原文字符位置，产出 `{'i','text','t','d'}`。
- 场景时间：`local = lead`，每句 `local += dur + GAP`；场景 `dur = local-GAP+tail`；
  `cursor += dur - OVERLAP`（**相邻镜头交叠 0.6s**）；`total = 末场景 start + dur`。

### 方案 B：系统 CLI（006 `make_voice.py`，本机可用，句级 + 插值）
- `EDGE` 由 `make_voice.py::resolve_edge()` 解析：环境变量 `EDGE_TTS` → PATH 里的 `edge-tts` →
  旧版 `~/Library/Python/3.9/bin/edge-tts`（保留对老机器的兼容）
- `VOICE='zh-CN-YunxiNeural'`, `RATE='+8%'`, `PITCH='-6Hz'`, `SR=48000`, `HEAD=0.5`
- 命令：`edge-tts --voice ... --rate=... --pitch=... --text ... --write-media x.mp3 --write-subtitles x.vtt`
  再转 wav：有 `afconvert`（macOS）就用它，否则自动用 `ffmpeg -ar 48000 -ac 1 -c:a pcm_s16le`。
- **句级 start 加 lead**：`start = s['lead'] + t0`（t0 来自 VTT cue）——漏加会让字幕提前约 0.7s。
- 词级 = 句内字数比例插值：`t = dur*i/len(body)`, `d = dur/len(body)`（±200ms）。
- 场景时间：`dur_scene = lead + audio_dur + tail`；`cursor += dur_scene`（**006 无 OVERLAP，逐镜累加**）。
- 文案来源用 `importlib` 导入 preview 再 `reload`（SCENES 用 `dict(...)` 构造，`ast.literal_eval` 解析不了）。
- 词对齐要 `import preview` 同源，不要抄第二份。

## 三、人声响度链（make_voice.py，R-059 口径）

```
hp(80) → shelf(200,1.8,low) → shelf(3000,2.4,high) → shelf(6500,-2.5,high)
       → comp(th=.2, r=3.5, at=.004, rel=.1) → rev(sec=.5, mix=.13) → 峰值归一
```
- `normalize(rounds=6)`：RMS 迭代提到 **−16 dBFS**，每轮 `soft_clip(ceiling=0.891, knee=0.62)`，
  峰值上限 −1 dBFS。**语音 crest factor ≈19dB，不能一次乘上去**（会削波），必须迭代限幅。
- **禁止 tanh 全段软限幅**（008 教训：低频被削、能量跑到 12kHz，听感沙沙响）。

## 四、渲染与编码（render_chunk.py / build.py）

`render_chunk.py` 单帧管道：
```python
buf = np.zeros((H, W, 4), np.uint8)
surf = skia.Surface(buf)
cmd = ['ffmpeg','-y','-v','error','-f','rawvideo','-pix_fmt','rgba',
       '-s',f'{W}x{H}','-r',str(FPS),'-i','-',
       '-vf','scale=out_color_matrix=bt709:out_range=tv,format=yuv420p',
       '-c:v','libx264','-preset','medium','-crf','14','-threads','2',
       '-g',str(FPS*2), '-color_primaries','bt709','-color_trc','bt709',
       '-colorspace','bt709', out]
for f in range(f0, f1):
    P.render_frame(canvas, f/FPS)
    enc.stdin.write(buf.tobytes())
```
- 关键：`-crf 14`（交付口径；引擎原方案是 18）、`-g = fps*2`、bt709 三标记齐全。
- Skia 版 `drawImageRect` 要显式传 `skia.SamplingOptions(skia.FilterMode.kLinear)`，否则新版 skia-python 报错/锯齿。

`build.py` 并行编排：
```python
frames = int(TL['total']*FPS)
NP = 8  # 或 argv[1]
step = (frames + NP - 1)//NP
# 8 个 render_chunk.py 进程并行；engine 原方案还并行跑 audio.py
```
拼接：`ffmpeg -y -v error -f concat -safe 0 -i chunks.txt -c copy video.mp4`
合流：`ffmpeg -y -v error -i video.mp4 -i mix.wav -map 0:v -map 1:a -c:v copy -c:a aac -b:a 192k -movflags +faststart out.mp4`
- 引擎原方案合流额外带 `-af loudnorm=I=-16:TP=-1.5:LRA=11 -ar 48000 -shortest`；
  006 全程 Python 侧归一，**不叠加 loudnorm**（避免二次压缩）。
- `chunks.txt` 用绝对路径，跨环境需重新生成。

## 五、封面（cover_claude.py）

- 机制照抄引擎 `cover.py`：`cover_bg`（48px 点阵 + 双 glow + 径向暗角）、`spark`、
  `steps_row`（chip 步进，`k in (2,4)` 强调）、`footer`、色板、尺寸。
- 中央图形换本期物证：006 = `cut_frames`（切点两帧 + 基线虚线 + 红 2px / 橙对齐）
  + `timeline`（配音/镜头/字幕三轨 + 竖线绑同一句）。**不要照抄 token 弧/层叠卡片**（那是 Claude 专属）。
- 尺寸：原生 1440×1920 / 1920×1440 直出 `*-native.png`，
  LANCZOS 降采样到 1080×1440（3:4）/ 1440×1080（4:3）作交付。
- 自检：① 缩到 150px 宽仍能看出有具体图形物证；② 底部留白 ≥70px；③ 无文字裁切/重叠。
- 006 布局坐标（原生 1440×1920）：spark y180 / pill y300 / kicker y430 / 标题 y580、750 /
  副标 y880 / cut_frames y1120 / timeline y1430 / 两行 chip y1680、1750 / footer y1810
  （底部留白 74px）。4:3 是左文右图：标题+chip 在左 x0=130，物证在右 cx=1470，footer 左对齐 y1330。

## 六、自检工具

- `stills.py <id>:<lt>`：按场景 id + 相对秒出单帧到 `work/stills/`（引擎版）。
- 006 `preview.py` 的 `__main__`：`SHOTS = ['cold:5.0','frames:7.0',...]`，出样张 + 3 列接触表 `s6-sheet.png`。
- 出片后抽关键帧：首屏（0–3s）、最复杂一镜（切点/时间线镜）、片尾，人工看无重叠/裁切。
