# -*- coding: utf-8 -*-
"""006 BGM：按 Claude 拆解期 audio.py 的「A 小调氛围铺底」合成，适配 006 时长（86s）。

只取音乐合成代码；混音链不取（那期 ducking + 峰值归一不符合 R-059，
006 的混音在 G4/G5 按 R-059 做：不 ducking、BGM 恒定 −23dBFS RMS、比人声低 6–8dB）。

段落门控按 006 结构映射（原片 tokenize/embed/outro → 006 frames/timeline/outro）：
  底鼓：正文第 1 镜（验收，10s）起 → 片尾（74s）止
  沙锤：第 2 镜（时间线，24s）起 → 片尾止
用法：python3 make_bgm.py  →  work/bgm-aminor.wav（48kHz 立体声，峰值 −6dBFS）
"""
import os, wave
import numpy as np
from scipy.signal import butter, sosfilt, oaconvolve

HERE = os.path.dirname(os.path.abspath(__file__))
SR = 48000
TOTAL = 86.0            # 兜底值；下面读到真实时间线后会覆盖

# 场景起点：实测时间线优先（make_voice.py 生成），无则用手工估算
import json as _json
_TLJ = os.path.join(HERE, 'work', 's6-timeline.json')
if os.path.exists(_TLJ):
    _t = _json.load(open(_TLJ))
    TOTAL = _t['total']
    starts = {sc['id']: sc['start'] for sc in _t['scenes']}
    print('BGM 对齐实测时间线：', TOTAL, 's')
else:
    DURS = [('cold', 10.0), ('frames', 14.0), ('timeline', 13.0), ('align', 12.0),
            ('one', 12.5), ('style', 12.5), ('outro', 12.0)]
    starts = {}
    acc = 0.0
    for name, d in DURS:
        starts[name] = acc
        acc += d
    TOTAL = acc

# 必须在拿到真实 TOTAL 之后再分配缓冲区，否则 BGM 会比成片短。
N = int((TOTAL + 1.0) * SR)
BODY = starts['frames']        # 底鼓起点（原 tokenize.start）
HAT_FROM = starts['timeline']  # 沙锤起点（原 embed.start）
OUTRO = starts['outro']        # 收束点


def hz(m): return 440.0 * 2 ** ((m - 69) / 12)


def lp(x, f, o=2): return sosfilt(butter(o, f, 'low', fs=SR, output='sos'), x, axis=-1)


def hp(x, f, o=2): return sosfilt(butter(o, f, 'high', fs=SR, output='sos'), x, axis=-1)


def add(buf, sig, t):
    i = int(t * SR)
    if i >= buf.shape[-1] or i + sig.shape[-1] <= 0:
        return
    j = min(buf.shape[-1], i + sig.shape[-1])
    buf[..., i:j] += sig[..., :j - i]


rng = np.random.default_rng(42)

# ---------- 和弦铺底：A 小调，72 BPM，两小节一换，90% 交叉淡化 ----------
BPM = 72
BAR = 4 * 60 / BPM
CHORDS = [[45, 57, 60, 64, 67, 71], [41, 53, 57, 60, 64, 69],
          [48, 55, 60, 62, 64, 67], [43, 55, 59, 62, 64, 69]]
SEGLEN = 2 * BAR
music = np.zeros((2, N))
nseg = int(N / SR / SEGLEN) + 2
XF = .9
for k in range(nseg):
    t0 = k * SEGLEN - XF / 2
    L = SEGLEN + XF
    n = int(L * SR)
    tt = np.arange(n) / SR
    env = np.minimum(1, np.minimum(tt / XF, (L - tt) / XF))
    env = env * env * (3 - 2 * env)
    ch = CHORDS[k % 4]
    seg = np.zeros((2, n))
    for m in ch[1:]:
        f = hz(m)
        for side, det in ((0, -.0018), (1, .0018)):
            ph = rng.uniform(0, 2 * np.pi)
            w = (np.sin(2 * np.pi * f * (1 + det) * tt + ph)
                 + .28 * np.sin(4 * np.pi * f * tt + ph)
                 + .1 * np.sin(6 * np.pi * f * tt + ph))
            seg[side] += w * (1 + .18 * np.sin(2 * np.pi * .23 * tt + ph))
    seg *= .022
    bass = .09 * np.sin(2 * np.pi * hz(ch[0] - 12) * tt) * (1 - np.exp(-tt * 3))
    seg += bass
    add(music, seg * env, max(0, t0))
music = lp(music, 2600)

# ---------- 琶音：八分音符，跳过一部分保持稀疏 ----------
arp = np.zeros((2, N))
step = 60 / BPM / 2
for i in range(int(N / SR / step)):
    t = i * step
    if t < 12 or rng.random() < .35:
        continue
    ch = CHORDS[int(t / SEGLEN) % 4]
    m = ch[[2, 3, 4, 5, 4, 3][i % 6]] + 12
    n = int(1.2 * SR)
    tt = np.arange(n) / SR
    note = (np.sin(2 * np.pi * hz(m) * tt) + .3 * np.sin(4 * np.pi * hz(m) * tt)) \
        * np.exp(-tt * 4.5) * (1 - np.exp(-tt * 400))
    pan = .5 + .35 * np.sin(i * .9)
    add(arp, np.vstack([note * (1 - pan), note * pan]) * .05, t)

# ---------- 心跳式底鼓与沙锤 ----------
perc = np.zeros((2, N))
beat = 60 / BPM
k_n = int(.35 * SR)
kt = np.arange(k_n) / SR
kick = np.sin(2 * np.pi * (48 * kt + 60 * (1 - np.exp(-kt * 30)) / 30)) * np.exp(-kt * 9) * .32
hat = hp(rng.normal(0, 1, int(.06 * SR)), 7000) \
    * np.exp(-np.arange(int(.06 * SR)) / SR * 70) * .05
for i in range(int(N / SR / beat)):
    t = i * beat
    if BODY <= t < OUTRO and i % 4 in (0, 2):
        add(perc, np.vstack([kick, kick]), t)
    if HAT_FROM <= t < OUTRO:
        add(perc, np.vstack([hat * .7, hat]) if i % 2 else np.vstack([hat, hat * .7]),
            t + beat / 2)

# ---------- 混响 ----------
ir_n = int(2.4 * SR)
irt = np.arange(ir_n) / SR
ir = np.vstack([lp(rng.normal(0, 1, ir_n), 5000) * np.exp(-irt * 2.6) for _ in range(2)])
ir /= np.abs(ir).sum(axis=1, keepdims=True) / 6
dry = music + arp
wet = np.vstack([oaconvolve(dry[i], ir[i])[:N] for i in range(2)])
music = dry + .35 * wet + perc

# ---------- 段落起伏：开场渐入、片尾收住 ----------
ts = np.arange(N) / SR
shape = np.clip(ts / 4.0, 0, 1) \
    * (1 - .35 * np.clip((ts - 1) / 2, 0, 1) * np.clip((BODY - ts) / 2, 0, 1))
shape *= 1 + .25 * np.clip((ts - OUTRO) / 1.5, 0, 1) * np.clip((TOTAL - 3 - ts) / 1.5, 0, 1)
shape *= np.clip((TOTAL - ts) / 3.5, 0, 1)
music *= shape

# ---------- 仅防削波，不改相对电平（完全套用 Claude 口径：电平由混音总线统一归一）----------
_pk = float(np.abs(music).max())
if _pk > 0.99:
    music /= _pk / 0.99

out = os.path.join(HERE, 'work', 'bgm-aminor.wav')
with wave.open(out, 'wb') as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes((music.T * 32767).astype(np.int16).tobytes())

rms = 20 * np.log10(max(1e-9, np.sqrt((music ** 2).mean())))
print(f'saved {out}  {TOTAL + 1:.1f}s  peak {20 * np.log10(_pk + 1e-9):.1f}dBFS  rms {rms:.1f}dBFS')
