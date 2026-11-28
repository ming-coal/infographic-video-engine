# 正确经验与踩坑反面清单（开工前必读）

## 一、必须这么做的正确经验

1. **时间线唯一事实源**：文案只在 `preview.py::SCENES` 存一份；`make_voice.py` 生成
   `work/<id>-timeline.json` 后，preview / make_bgm / make_mix / build 全读它。
   2026-11-25 曾因文案抄两份（LINES 两份）导致 words 新顺序、wav 旧顺序的错位事故。
2. **import 引擎后覆写四全局**：`R.SCENES / R.TOTAL / R.SUBS / R.CUES`，
   引擎的 `draw_subs` / `Cue` 就自动用新时间线，无需 fork 引擎。
3. **句级 start 加 lead 偏移**：`start = s['lead'] + t0`。首版漏加导致字幕提前 0.7s。
4. **词对齐 import preview 而非 ast 解析**：SCENES 用 `dict(...)` 构造，
   `ast.literal_eval` 解析不了；`importlib` + `reload` 取对象才安全。
5. **`cw(cu, sub)` 不假设固定行号**：逐行搜 `if sub in l['text']` 再 `cu.w(i,sub)`，
   文案改动不致动画错位；找不到返回 `cu.dur` 兜底（动画不触发）。
6. **`SamplingOptions` 显式传参**：`drawImageRect(..., skia.SamplingOptions(skia.FilterMode.kLinear), p)`。
   新版 skia-python 无 `FilterQuality` 枚举，不传会报错或锯齿。
7. **响度链迭代归一 + 软限幅，不用 tanh 全段限幅**：`normalize(rounds=6)` 收敛到 −16dBFS RMS / −1dBFS peak。
   语音 crest ≈19dB，一次乘上去会顶到 +3~+4dBFS 削波。008 的 tanh 整体限幅把能量推到 12kHz 以上，听感沙沙响。
8. **封面 native 高分辨率渲染 + LANCZOS 降采样**：1440×1920/1920×1440 → 1080×1440/1440×1080。
9. **8 路并行 + concat `-c copy` + aac 192k + faststart**：crf 14、bt709 全标记、`-g=fps*2`。
10. **`foot()` 用可变全局 `_now=[t]`** 读当前时刻做字幕让位（字幕区间内 alpha×0.35），
    避免把 t 层层传参。
11. **圆形头像裁剪要先精测 bbox**：卡通图主体延伸出的描边容易被检测窗口切掉。
    006 猫头实测：绿眼 x616–913、白下巴 y739–947、含耳 bbox x300–948/y274–947，
    最终裁剪框 `(245,198,840,840)`。检测后必须出放大特写人工复核，不能只看整帧。
12. **机械套用与实测时长冲突时以实测为准**：006 估 86s、TTS 实跑 91.8s——
    字数 ÷ 语速逐镜核预算，别用估算数进画面；进画面的数字要么实测要么标「示例」。

## 二、踩过的坑（反面清单，看到就修）

| 坑 | 现象 | 修法 |
|---|---|---|
| **BGM 缓冲用旧 TOTAL** | make_bgm 先 `N=int((86+1)*SR)` 后读 timeline 得 91.772 却没重算 N → BGM 只有 87s，比成片短 4.8s，靠 np.pad 补零掩盖 | 先读 timeline 拿 TOTAL，再算 N（**skill 模板已修**，老工程若拷贝过旧脚本仍需手动核对） |
| **注释与实现脱节** | make_voice 头写「ast 解析」实为 import；make_bgm 头写「不 ducking/R-059」实为 Claude ducking | 以代码为准，封装/迁移时更新 docstring |
| **函数定义但未注册** | 006 的 `s_parts`/`s_edge` 定义了却不在 `FUNCS`，SCENES 也无对应镜，是死代码 | 删掉或补全注册 |
| **丢掉引擎机制** | 006 `render_frame` 无 `layer(OVERLAP)` 交叉淡化、无全局首尾黑场 fade，且 hud 在 draw_subs 之后 | 通用引擎应做成可配置开关；要做交叉淡化就加回 `with layer(c,a)` |
| **时间线累加口径混用** | 引擎 `cursor += dur - OVERLAP(0.6)`（镜头交叠）；006 `cursor += dur`（无交叠） | 全片统一一种；换方案时画面/音频一起改 |
| **两种 loudnorm 叠加** | Python 侧已归一，ffmpeg 又加 `loudnorm=I=-16` → 响度二次压缩 | 二选一 |
| **CLI 只有句级字幕** | edge-tts 7.3.1 `--write-subtitles` 只给句级，无 WordBoundary | 要词级就用 Python 库 `Communicate(..., boundary='WordBoundary')`，或句内字数插值（±200ms） |
| **中文 TTS 吞字** | 「想试怎么点」的「试」被吞（ASR 听成「想事」） | 关键词放句尾/停顿前拉长，比改标点管用 |
| **脚注与字幕重叠** | 006 脚注 y858 与字幕顶 y954 交接瞬间重叠 | 脚注默认 y892 + 字幕区间内淡出到 0.35 + `min(y, sub_top-34)` |
| **词高亮文案失配** | `cw(cu,'标题基线')` 与新口播「基线在这儿」对不上 | 改词为口播里的实际词：`cw(cu,'基线在这儿')` |
| **封面照抄上一期物证** | 006 封面初版抄 Claude 的 token 弧 + 层叠卡片，形对意错，返工三次 | 机制照抄、物证换成讲本期命题的图形；「套用 XX 方案」先列候选源（引擎目录 cover.py vs 期目录 covers.html）确认 |
| **封面底部贴边** | 006 竖版 footer 距底仅 22px | 底部块整体上移，留白 ≥70px（006 调到 74px） |
| **封面右侧图形缩太小** | 006 横版物证 s=0.5 时字不可读 | 放大到 s=.92（切点两帧）/ .74（三轨），两图形不重叠 |
| **规则编号凭印象引用** | 004 曾凭印象写「R-048 不做术语墙」，实际不存在 | 引用规则前先 grep 原文；编号是索引不是记忆 |
| **「加了 X 就会 Y」无受控实验** | 004 v1 暗示加 schema→被 AI 引用，Ahrefs 受控实验测不出 | 因果主张先查受控实验；行业热卖的开关式技巧默认先怀疑 |

## 三、开工前 30 秒自检

- [ ] 文案是否只有一份 SCENES？
- [ ] timeline.json 会先生成、所有下游都读它吗？
- [ ] 文案里的每个词，画面/音效引用时是否同名（cw / word_t）？
- [ ] 本期物证是什么？封面中央图形、每镜画面画的是本期命题吗（不是上期的）？
- [ ] BGM 缓冲 N 是在读到真实 TOTAL 之后算的吗？
- [ ] 响度方案是本片口径（Claude ducking / R-059）二选一，没有叠加 loudnorm？
- [ ] 首屏能答出「谁 + 做什么 + 换来什么」？底部留白够吗？
