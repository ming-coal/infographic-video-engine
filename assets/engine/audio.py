# -*- coding: utf-8 -*-
"""合成配乐与音效，混入旁白，输出 work/mix.wav（48 kHz 立体声）。"""
import json, os, wave
import numpy as np
from scipy.signal import butter, sosfilt, oaconvolve
from script import TOKEN_SPLIT_STAGGER, PREDICT_OFFSET, PREDICT_DURS, token_split_time

HERE = os.path.dirname(os.path.abspath(__file__))
TL = json.load(open(os.path.join(HERE, 'work', 'timeline.json')))
SR = 48000
N = int((TL['total'] + 1.0) * SR)
SC = {s['id']: s for s in TL['scenes']}
rng = np.random.default_rng(42)


def hz(m): return 440.0 * 2 ** ((m - 69) / 12)


def lp(x, f, o=2): return sosfilt(butter(o, f, 'low', fs=SR, output='sos'), x, axis=-1)


def hp(x, f, o=2): return sosfilt(butter(o, f, 'high', fs=SR, output='sos'), x, axis=-1)


def add(buf, sig, t):
    i = int(t * SR)
    if i >= buf.shape[-1] or i + sig.shape[-1] <= 0:
        return
    j = min(buf.shape[-1], i + sig.shape[-1])
    buf[..., i:j] += sig[..., :j - i]


# ---------- 配乐：A 小调氛围铺底 ----------
BPM = 72
BAR = 4 * 60 / BPM
CHORDS = [[45, 57, 60, 64, 67, 71], [41, 53, 57, 60, 64, 69], [48, 55, 60, 62, 64, 67], [43, 55, 59, 62, 64, 69]]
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
            w = (np.sin(2 * np.pi * f * (1 + det) * tt + ph) + .28 * np.sin(4 * np.pi * f * tt + ph)
                 + .1 * np.sin(6 * np.pi * f * tt + ph))
            seg[side] += w * (1 + .18 * np.sin(2 * np.pi * .23 * tt + ph))
    seg *= .022
    bass = .09 * np.sin(2 * np.pi * hz(ch[0] - 12) * tt) * (1 - np.exp(-tt * 3))
    seg += bass
    add(music, seg * env, max(0, t0))
music = lp(music, 2600)

# 琶音：八分音符，跳过一部分保持稀疏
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
    note = (np.sin(2 * np.pi * hz(m) * tt) + .3 * np.sin(4 * np.pi * hz(m) * tt)) * np.exp(-tt * 4.5) * (1 - np.exp(-tt * 400))
    pan = .5 + .35 * np.sin(i * .9)
    add(arp, np.vstack([note * (1 - pan), note * pan]) * .05, t)

# 轻柔的心跳式底鼓与沙沙声
perc = np.zeros((2, N))
beat = 60 / BPM
k_n = int(.35 * SR)
kt = np.arange(k_n) / SR
kick = np.sin(2 * np.pi * (48 * kt + 60 * (1 - np.exp(-kt * 30)) / 30)) * np.exp(-kt * 9) * .32
hat = hp(rng.normal(0, 1, int(.06 * SR)), 7000) * np.exp(-np.arange(int(.06 * SR)) / SR * 70) * .05
k_start, k_end = SC['tokenize']['start'], SC['outro']['start']
for i in range(int(N / SR / beat)):
    t = i * beat
    if k_start <= t < k_end and i % 4 in (0, 2):
        add(perc, np.vstack([kick, kick]), t)
    if SC['embed']['start'] <= t < k_end:
        add(perc, np.vstack([hat * .7, hat]) if i % 2 else np.vstack([hat, hat * .7]), t + beat / 2)

# 混响
ir_n = int(2.4 * SR)
irt = np.arange(ir_n) / SR
ir = np.vstack([lp(rng.normal(0, 1, ir_n), 5000) * np.exp(-irt * 2.6) for _ in range(2)])
ir /= np.abs(ir).sum(axis=1, keepdims=True) / 6
dry = music + arp
wet = np.vstack([oaconvolve(dry[i], ir[i])[:N] for i in range(2)])
music = dry + .35 * wet + perc

# 段落起伏：开场渐入、片尾收住
ts = np.arange(N) / SR
outro = SC['outro']['start']
shape = np.clip(ts / 4.0, 0, 1) * (1 - .35 * np.clip((ts - 1) / 2, 0, 1) * np.clip((SC['tokenize']['start'] - ts) / 2, 0, 1))
shape *= 1 + .25 * np.clip((ts - outro) / 1.5, 0, 1) * np.clip((TL['total'] - 3 - ts) / 1.5, 0, 1)
shape *= np.clip((TL['total'] - ts) / 3.5, 0, 1)
music *= shape

# ---------- 旁白 ----------
voice = np.zeros(N)
speech = []
for s in TL['scenes']:
    for l in s['lines']:
        with wave.open(l['wav']) as w:
            x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float64) / 32768
        t = s['start'] + l['start']
        add(voice, x, t)
        speech.append((t, t + len(x) / SR))
voice = hp(voice, 90)
# 不同配音引擎响度差异大，先把人声归一到固定 RMS，配乐比例才稳定
voice *= 10 ** (-19.0 / 20) / np.sqrt(np.mean(voice[np.abs(voice) > 1e-4] ** 2))
# 闪避：旁白期间音乐压低
duck = np.ones(N)
for a, b in speech:
    duck[int(a * SR):int(b * SR)] = .5
duck = np.convolve(duck, np.ones(int(.25 * SR)) / int(.25 * SR), mode='same')

# ---------- 音效 ----------
sfx = np.zeros((2, N))


def whoosh(d=1.1):
    n = int(d * SR)
    tt = np.arange(n) / SR
    x = rng.normal(0, 1, n)
    out = np.zeros(n)
    for f0, f1 in ((400, 2200),):
        for k in range(8):
            a, b = k * n // 8, (k + 1) * n // 8
            fc = f0 + (f1 - f0) * (k + .5) / 8
            out[a:b] = lp(x, fc)[a:b]
    env = np.exp(-((tt - d * .55) / (d * .22)) ** 2)
    return out * env * .07


def blip(f, d=.09, amp=.06):
    n = int(d * SR)
    tt = np.arange(n) / SR
    return np.sin(2 * np.pi * f * tt) * np.exp(-tt * 45) * (1 - np.exp(-tt * 2000)) * amp


for s in TL['scenes'][1:]:
    w = whoosh()
    add(sfx, np.vstack([w, w[::-1] * .6 + w * .4]), s['start'] - .55)
tk = SC['tokenize']
t_split = tk['start'] + token_split_time(tk)
for i in range(16):
    b = blip(900 + i * 45, amp=.035)
    add(sfx, np.vstack([b, b]), t_split + i * TOKEN_SPLIT_STAGGER + .45)
pr = SC['predict']
t0 = pr['start'] + pr['lines'][0]['start'] + PREDICT_OFFSET
acc = 0
for d in PREDICT_DURS:
    b = blip(1320, .12, .05)
    add(sfx, np.vstack([b, b]), t0 + acc + d * .85)
    acc += d
n = int(4 * SR)
tt = np.arange(n) / SR
chime = sum(a * np.sin(2 * np.pi * f * tt) * np.exp(-tt * dec) for f, a, dec in
            ((880, .05, 1.2), (1318.5, .03, 1.6), (1760, .02, 2.2), (2637, .01, 3)))
add(sfx, np.vstack([chime, chime]), outro + .4)

mix = voice[None, :] * 1.0 + music * duck[None, :] * .5 + sfx * .8
mix /= max(1e-9, np.abs(mix).max()) / .89
out = os.path.join(HERE, 'work', 'mix.wav')
with wave.open(out, 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes((mix.T * 32767).astype(np.int16).tobytes())
v_rms = np.sqrt(np.mean(voice[voice != 0] ** 2))
m_rms = np.sqrt(np.mean((music * duck) ** 2))
print(f'wrote {out}  voice rms {20 * np.log10(v_rms):.1f} dB  music rms {20 * np.log10(m_rms):.1f} dB')
