# 音频链参考（engine/audio.py + 006 make_bgm / make_mix）

## 一、总公式

最终混音（`audio.py` L174-182 / `make_mix.py`）：
```
mix = voice*1.0 + music*duck*0.5 + sfx*0.8
mix /= max(1e-9, |mix|.max()) / 0.89        # 峰值归一到 0.89
```
采样率 `SR=48000`，立体声 16-bit PCM。随机种子 `rng=default_rng(42)`（引擎）/ `11`（006 mix）——可复现。

**先读时间线拿 TOTAL 再分配缓冲**：`N = int((TOTAL+1)*SR)`。006 曾先用估算 86s 算出 N，
之后 timeline 更新到 91.772s 却没重算 N，导致 BGM 只有 87s、比成片短 4.8s，靠 `np.pad` 补零掩盖。

## 二、BGM：A 小调氛围铺底（make_bgm.py 逐字搬引擎 algorithm）

- `BPM=72`, `BAR=4*60/72≈3.333s`, `SEGLEN=2*BAR≈6.667s`, `XF=.9`（段间交叉淡化）
- 和弦循环 `CHORDS`（MIDI 四组）：`[45,57,60,64,67,71]` / `[41,53,57,60,64,69]` /
  `[48,55,60,62,64,67]` / `[43,55,59,62,64,69]`
- 每段 `t0=k*SEGLEN - XF/2`, `L=SEGLEN+XF`；包络 `env=min(1, tt/XF, (L-tt)/XF)` 再 smoothstep。
- 上方音 `m∈ch[1:]`：双声道 detune `±.0018`；波形 `sin(2πft)+.28sin(4πft)+.1sin(6πft)`；
  颤音 `(1+.18sin(2π·.23t+ph))`；整段 `seg *= .022`。
- 低音 `bass=.09·sin(2π·hz(ch[0]-12)·t)·(1-exp(-3t))`。
- 收尾 `music = lp(music, 2600)`。
- 琶音：八分音符 `step=60/BPM/2≈.4167s`；`t<12s` 或 `rng.random()<.35` 时跳过（保持稀疏）；
  音高 `ch[[2,3,4,5,4,3][i%6]]+12`；包络 `exp(-4.5t)·(1-exp(-400t))`；声像 `pan=.5+.35sin(.9i)`，`*.05`。
- 打击：kick `sin(2π(48t+60(1-exp(-30t))/30))·exp(-9t)·.32`；hat `hp(noise,7000)·exp(-70t)·.05`（.06s）。
- 混响：IR 长 2.4s，`lp(noise,5000)·exp(-2.6t)` 双声道，`ir /= sum(|ir|)/6`；`oaconvolve` 后 `dry+.35wet+perc`。
- 段落起伏 `shape`：4s 渐入 × 中段轻压 × outro 微抬 × 结尾 3.5s 淡出，`music *= shape`。

**006 的段落门控改动（读时间线）**：底鼓从 `starts['frames']` 镜起，沙锤从 `starts['timeline']` 镜起，
收尾从 `starts['outro']` 起。换期把这三个 id 换成新 SCENES 的对应镜。

**电平策略**：引擎原方案在混音总线统一归一；006 的 `make_bgm.py` 只防削波
（`if pk>0.99: music /= pk/0.99`），BGM 电平交给 `make_mix.py`。
口径：BGM 恒定 −23dBFS RMS、比人声低 6–8dB。

## 三、人声与 Ducking（make_mix.py）

- 摆放：`t = s['start'] + s['lead']`（引擎按行存 wav 是 `s['start']+l['start']`，006 按镜存 wav）。
- `voice = hp(voice, 90)`（切 90Hz 以下）。
- **RMS 归一到 −19 dBFS**：`voice *= 10**(-19/20) / sqrt(mean(voice[|voice|>1e-4]²))`。
- **Ducking**：说话区 `duck[a:b] = .5`，再用 `0.25s` 盒式移动平均
  `np.convolve(duck, ones(int(.25*SR))/(.25*SR), 'same')` 平滑包络（避免字句抽动）。
  ⚠️ 这是 Claude 期口径。若项目规则要求 R-059「不 ducking + 恒定 BGM」，以当期用户决定为准
  （006 用户 11-27 点名「完全套用 Claude 方案」覆盖 R-059）。

## 四、音效（whoosh / blip / chime）

- `whoosh(d=1.1)`：白噪声分 8 段低通扫频 400→2200Hz，高斯包络
  `exp(-((tt-.55d)/(.22d))²)*.07`；左右声道反相（右 `w[::-1]*.6 + w*.4`）。放每个非首镜起点前 0.55s。
- `blip(f, d=.09, amp=.06)`：`sin(2πft)·exp(-45t)·(1-exp(-2000t))·amp`。
  006 按**词对齐**落点：frames「基线在这儿」900Hz、frames「跑了两个像素」1000Hz、
  align「第四个人」1320Hz(d=.12,amp=.05)——用 `word_t(scene_id, sub)` 与画面 `cw()` 同源。
  引擎原方案是 tokenize 16 连 blip（`900+i*45`，间隔 .07）与 predict 8 连 blip。
- chime 片尾：四音 `(880,.05,1.2)+(1318.5,.03,1.6)+(1760,.02,2.2)+(2637,.01,3)` 叠加，放 `outro.start+.4`。

## 五、响度口径对照（不要混用）

| 口径 | 人声 | BGM | 总线 | 用在哪 |
|---|---|---|---|---|
| Claude 期 / 006（用户点名） | make_voice 链归一 −16dBFS → mix 再压 −19dBFS | ducking ×.5 + .25s 平滑 | `voice+music*duck*.5+sfx*.8` 峰值 .89，**无 loudnorm** | 006、Claude 原理期 |
| 引擎 build.py 原版 | — | 同上 | 合流时 `-af loudnorm=I=-16:TP=-1.5:LRA=11` | 引擎原方案 |
| 项目默认 R-059 | 逐镜 −16dBFS RMS | 恒定 −23dBFS、比人声低 6–8dB、不 ducking | 软限幅后整体降 | 大多数期，除非用户点名覆盖 |

**两种 loudnorm 不可叠加**：Python 侧已归一就不要在 ffmpeg 再加 loudnorm，否则响度二次压缩。
