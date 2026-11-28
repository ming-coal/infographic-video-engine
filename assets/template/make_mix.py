# -*- coding: utf-8 -*-
"""006 混音 —— 完全套用 Claude 拆解期 audio.py 的链路（用户 2026-11-27 点名，覆盖 R-059 当期口径）：
  人声：逐镜摆放 → HPF 90Hz → 说话区 RMS 归一 −19dBFS（Claude 口径）
  ducking：说话区间音乐 ×0.5，0.25s 盒式平滑
  总线：mix = voice + music*duck*.5 + sfx*.8 → 峰值归一 0.89
唯一保留的 R 系口径：人声本身的 chain 处理与逐镜归一（make_voice.py，−16dBFS RMS），
进本脚本后再按 Claude 的 −19dBFS 统一放低——与系列音色一致，与 Claude 混音比例一致。

音效（同 audio.py，适配 006 结构）：
  whoosh：每个正文镜开始前 0.55s（左右声道相位处理）
  blip：词对齐时刻（frames「基线在这儿」900Hz /「跑了两个像素」1000Hz；align「第四个人」1320Hz）
  chime：片尾四音上行
输出：work/mix.wav（48kHz 立体声，与视频等长 +1s）
"""
import json, os, wave
import numpy as np
from scipy.signal import butter, sosfilt

HERE = os.path.dirname(os.path.abspath(__file__))
SR = 48000
TL = json.load(open(os.path.join(HERE, 'work', 's6-timeline.json')))
SC = {s['id']: s for s in TL['scenes']}
N = int((TL['total'] + 1.0) * SR)
rng = np.random.default_rng(11)


def hp(x, f, o=2): return sosfilt(butter(o, f, 'high', fs=SR, output='sos'), x, axis=-1)


def add(buf, sig, t):
    i = int(t * SR)
    if i >= buf.shape[-1] or i + sig.shape[-1] <= 0:
        return
    j = min(buf.shape[-1], i + sig.shape[-1])
    buf[..., i:j] += sig[..., :j - i]


# ---------- 人声 ----------
voice = np.zeros(N)
speech = []
for s in TL['scenes']:
    with wave.open(os.path.join(HERE, 'work', 'voice', s['id'] + '.wav')) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float64) / 32768
    t = s['start'] + s['lead']
    add(voice, x, t)
    speech.append((t, t + len(x) / SR))
voice = hp(voice, 90)
# Claude 口径：人声归一到固定 RMS，配乐比例才稳定
voice *= 10 ** (-19.0 / 20) / np.sqrt(np.mean(voice[np.abs(voice) > 1e-4] ** 2))

# ---------- ducking（Claude 原样）----------
duck = np.ones(N)
for a, b in speech:
    duck[int(a * SR):int(b * SR)] = .5
duck = np.convolve(duck, np.ones(int(.25 * SR)) / int(.25 * SR), mode='same')

# ---------- 配乐 ----------
with wave.open(os.path.join(HERE, 'work', 'bgm-aminor.wav')) as w:
    assert w.getframerate() == SR and w.getnchannels() == 2
    music = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float64) / 32768
    music = music.reshape(-1, 2).T
if music.shape[-1] < N:
    music = np.pad(music, ((0, 0), (0, N - music.shape[-1])))
music = music[:, :N]

# ---------- 音效（Claude 同款合成 + 006 词对齐时刻）----------
sfx = np.zeros((2, N))


def whoosh(d=1.1):
    from scipy.signal import sosfilt as _sf
    n = int(d * SR)
    tt = np.arange(n) / SR
    x = rng.normal(0, 1, n)
    out = np.zeros(n)
    for f0, f1 in ((400, 2200),):
        for k in range(8):
            a, b = k * n // 8, (k + 1) * n // 8
            fc = f0 + (f1 - f0) * (k + .5) / 8
            out[a:b] = _sf(butter(2, fc, 'low', fs=SR, output='sos'), x)[a:b]
    env = np.exp(-((tt - d * .55) / (d * .22)) ** 2)
    return out * env * .07


def blip(f, d=.09, amp=.06):
    n = int(d * SR)
    tt = np.arange(n) / SR
    return np.sin(2 * np.pi * f * tt) * np.exp(-tt * 45) * (1 - np.exp(-tt * 2000)) * amp


def word_t(scene_id, sub):
    """sub 被念到的全局时刻（时间线词对齐，与画面 cw() 同源）。

    注意：WordBoundary 的 words 按「词」编号，不是按字符编号，
    不能用字符下标直接索引 words（多字词会整体错位）。
    按 w['i'] <= idx < w['i'] + len(w['text']) 找 sub 首个字符所属的词。
    """
    sc = SC[scene_id]
    for l in sc['lines']:
        if sub in l['text']:
            idx = l['text'].index(sub)
            wt = 0.0
            for w in l['words']:
                if w['i'] <= idx < w['i'] + len(w['text']):
                    wt = w['t']
                    break
            else:
                wt = l['words'][-1]['t'] if l['words'] else 0.0
            return sc['start'] + l['start'] + wt
    return sc['start'] + sc['dur'] / 2


# 转场 whoosh：每个正文镜（含片尾）开始前 0.55s
for s in TL['scenes'][1:]:
    w = whoosh()
    add(sfx, np.vstack([w, w[::-1] * .6 + w * .4]), s['start'] - .55)
# 词对齐 blip
add(sfx, np.vstack([blip(900), blip(900)]), word_t('frames', '基线在这儿'))
add(sfx, np.vstack([blip(1000), blip(1000)]), word_t('frames', '跑了两个像素'))
add(sfx, np.vstack([blip(1320, .12, .05), blip(1320, .12, .05)]), word_t('align', '第四个人'))
# 片尾 chime：四音上行泛音列
n = int(4 * SR)
tt = np.arange(n) / SR
chime = sum(a * np.sin(2 * np.pi * f * tt) * np.exp(-tt * dec) for f, a, dec in
            ((880, .05, 1.2), (1318.5, .03, 1.6), (1760, .02, 2.2), (2637, .01, 3)))
add(sfx, np.vstack([chime, chime]), SC['outro']['start'] + .4)

# ---------- 总线（Claude 原样）----------
mix = voice[None, :] * 1.0 + music * duck[None, :] * .5 + sfx * .8
mix /= max(1e-9, np.abs(mix).max()) / .89

out = os.path.join(HERE, 'work', 'mix.wav')
with wave.open(out, 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((mix.T * 32767).astype(np.int16).tobytes())
v_rms = np.sqrt(np.mean(voice[voice != 0] ** 2))
m_rms = np.sqrt(np.mean((music * duck) ** 2))
print(f'wrote {out}  voice {20 * np.log10(v_rms):.1f}dB  ducked-music {20 * np.log10(m_rms):.1f}dB'
      f'  差 {20 * np.log10(v_rms) - 20 * np.log10(m_rms):.1f}dB  总长 {N / SR:.1f}s')
