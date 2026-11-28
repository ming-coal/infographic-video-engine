# -*- coding: utf-8 -*-
"""006 配音 + 时间线生成（G4 第一步：声音定时间线）。

文本单一来源 = preview.py 的 SCENES（ast 解析），绝不抄一份 —— 2026-11-25 s3 出过
「words.json 新顺序、wav 旧顺序」的事故，根源就是 LINES 抄了两份。

edge-tts 解析顺序：环境变量 EDGE_TTS → PATH 里的 edge-tts → 旧版
~/Library/Python/3.9/bin/edge-tts。mp3→wav 优先 afconvert（macOS），
无 afconvert 时自动回退 ffmpeg。音色 = 系列口径 zh-CN-YunxiNeural +8% −6Hz。

响度链逐字搬 studio/scripts/make_narration_s3.py（R-059）：chain 处理 → 迭代
（提增益到 −16dBFS RMS → 软限幅 −1dBFS → 复测）。不用 tanh 全段限幅（008 教训）。

句级时间：edge-tts --write-subtitles（7.x 给句级）；词级 = 句内字数比例插值，
误差 ±200ms，人眼够用（R 系口径）。

输出：
  work/voice/<id>.wav         每镜人声（48k mono，−16dBFS RMS）
  work/s6-timeline.json       全片唯一时间线事实源（preview.py / make_bgm.py / build.py / mix 都读它）
"""
import ast, json, os, re, shutil, subprocess, tempfile
import numpy as np
from scipy.io import wavfile
from scipy.signal import butter, lfilter

HERE = os.path.dirname(os.path.abspath(__file__))
SR = 48000
def resolve_edge():
    """跨平台找 edge-tts：显式环境变量 > PATH > 旧版 macOS 固定路径。"""
    env = os.environ.get('EDGE_TTS')
    if env and os.path.exists(env):
        return env
    found = shutil.which('edge-tts')
    if found:
        return found
    legacy = os.path.expanduser('~/Library/Python/3.9/bin/edge-tts')
    if os.path.exists(legacy):
        return legacy
    raise SystemExit('找不到 edge-tts。请 pip install edge-tts，或设置 EDGE_TTS=/path/to/edge-tts')


EDGE = resolve_edge()
VOICE, RATE, PITCH = 'zh-CN-YunxiNeural', '+8%', '-6Hz'
TMP = os.path.join(tempfile.gettempdir(), 'infographic_voice_%x' % (abs(hash(HERE)) & 0xffff))
os.makedirs(TMP, exist_ok=True)
rng = np.random.default_rng(23)

TARGET_RMS_DB = -16.0
PEAK_CEIL_DB = -1.0
HEAD = 0.5          # 片头留白，与原 preview 构造一致


# ---------- 文本单一来源 ----------
def load_scenes():
    """import preview 拿 SCENES（dict() 构造调用无法 ast 解析）。模块级只建时间线不渲染，安全。"""
    import importlib, sys
    sys.path.insert(0, HERE)
    import preview
    importlib.reload(preview)
    return preview.SCENES


# ---------- R-059 链（逐字搬自 make_narration_s3.py）----------
def lp(x, fc, o=2):
    b, a = butter(o, min(fc, SR / 2 - 100) / (SR / 2), btype='low')
    return lfilter(b, a, x)


def hp(x, fc, o=2):
    b, a = butter(o, fc / (SR / 2), btype='high')
    return lfilter(b, a, x)


def shelf(x, fc, db, high=True):
    y = hp(x, fc) if high else lp(x, fc)
    return (x - y) + y * (10 ** (db / 20))


def comp(x, th=0.2, r=3.5, at=0.004, rel=0.1):
    env = np.abs(x)
    aa = np.exp(-1 / (at * SR)); rr = np.exp(-1 / (rel * SR))
    e = np.zeros_like(env); p = 0.0
    for i, v in enumerate(env):
        c = aa if v > p else rr
        p = c * p + (1 - c) * v
        e[i] = p
    over = e > th
    g = np.ones_like(x)
    g[over] = (th + (e[over] - th) / r) / e[over]
    return x * g


def rev(x, sec=0.5, mix=0.13):
    n = int(sec * SR)
    ir = rng.standard_normal(n) * np.exp(-6 * np.arange(n) / n)
    ir = lp(ir, 5000)
    w = np.convolve(x, ir, 'full')[:len(x)]
    w /= np.abs(w).max() + 1e-9
    return (1 - mix) * x + mix * w


def chain(x):
    x = hp(x, 80)
    x = shelf(x, 200, 1.8, False)
    x = shelf(x, 3000, 2.4, True)
    x = shelf(x, 6500, -2.5, True)
    x = comp(x)
    x = rev(x)
    return x / (np.abs(x).max() + 1e-9)


def rms_db(x):
    return 20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-12)


def soft_clip(x, ceiling=0.891, knee=0.62):
    a = np.abs(x); m = a > knee
    if not m.any():
        return x
    y = x.copy()
    ex = a[m]
    y[m] = np.sign(x[m]) * (knee + (ceiling - knee) * np.tanh((ex - knee) / (ceiling - knee)))
    return y


def normalize(x, rounds=6):
    ceil = 10 ** (PEAK_CEIL_DB / 20)
    it = 0
    for it in range(1, rounds + 1):
        d = TARGET_RMS_DB - rms_db(x)
        if d > 0.05:
            x = x * (10 ** (d / 20))
        x = soft_clip(x, ceiling=ceil)
        if abs(TARGET_RMS_DB - rms_db(x)) < 0.2:
            break
    return x, it


# ---------- TTS ----------
def tts_ts(s):
    """'00:00:04.160' / '00:04.160' → 秒"""
    p = s.replace(',', '.').split(':')
    p = [float(v) for v in p]
    while len(p) < 3:
        p.insert(0, 0.0)
    return p[0] * 3600 + p[1] * 60 + p[2]


def parse_cues(path):
    try:
        txt = open(path, encoding='utf-8').read()
    except FileNotFoundError:
        return []
    out = []
    for m in re.finditer(
            r'(\d+:\d+:\d+[.,]\d+|\d+:\d+[.,]\d+) *--> *(\d+:\d+:\d+[.,]\d+|\d+:\d+[.,]\d+)\s*\n(.*?)(?=\n\n|\Z)',
            txt, re.S):
        t0, t1, body = tts_ts(m.group(1)), tts_ts(m.group(2)), m.group(3).strip()
        if body:
            out.append((t0, t1, body))
    return out


def gen(key, text):
    mp3 = os.path.join(TMP, key + '.mp3')
    vtt = os.path.join(TMP, key + '.vtt')
    subprocess.run([EDGE, '--voice', VOICE, '--rate=' + RATE, '--pitch=' + PITCH,
                    '--text', text, '--write-media', mp3, '--write-subtitles', vtt],
                   check=True)
    wav = os.path.join(TMP, key + '.wav')
    if shutil.which('afconvert'):
        subprocess.run(['afconvert', '-f', 'WAVE', '-d', 'LEI16@48000', '-c', '1', mp3, wav],
                       check=True)
    elif shutil.which('ffmpeg'):
        subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', mp3,
                        '-ar', '48000', '-ac', '1', '-c:a', 'pcm_s16le', wav], check=True)
    else:
        raise SystemExit('mp3→wav 需要 afconvert（macOS）或 ffmpeg，二者都不在 PATH')
    return wav, vtt


def read(p):
    sr, x = wavfile.read(p)
    x = x.astype(np.float32) / 32768
    return x if x.ndim == 1 else x.mean(1)


# ---------- 主流程 ----------
scenes = load_scenes()
out_dir = os.path.join(HERE, 'work', 'voice')
os.makedirs(out_dir, exist_ok=True)

tl = {'fps': 60, 'scenes': []}
cursor = HEAD
print(f"{'镜':10s} {'音频':>6s} {'场景':>6s} {'字数':>4s}  语速    RMS   peak  轮")
total_chars = 0
for s in scenes:
    wav, vtt = gen(s['id'], s['text'])
    x = chain(read(wav))
    x, it = normalize(x)
    wavfile.write(os.path.join(out_dir, s['id'] + '.wav'), SR, (x * 32767).astype(np.int16))
    audio_dur = len(x) / SR
    chars = len([c for c in s['text'] if c not in '，。：、；？'])
    total_chars += chars

    # 句级 → 行级（cue 即行；词级按行内字数比例插值）
    cues = parse_cues(vtt)
    lines, words_meta = [], []
    if cues:
        for ci, (t0, t1, body) in enumerate(cues):
            body = re.sub(r'\s+', '', body)
            dur = max(0.2, t1 - t0)
            ws = [{'i': i, 'text': ch, 't': round(dur * i / max(1, len(body)), 3),
                   'd': round(dur / max(1, len(body)), 3)} for i, ch in enumerate(body)]
            lines.append({'text': body, 'start': round(s['lead'] + t0, 3), 'dur': round(dur, 3), 'words': ws})
        src_ok = 'srt'
    else:  # 兜底：按字数比例
        weights = [max(4, len(re.sub(r'[，。：、；？]', '', s['text'])))]
        d = audio_dur
        ws = [{'i': i, 'text': ch, 't': round(d * i / max(1, len(s['text'])), 3),
               'd': round(d / max(1, len(s['text'])), 3)} for i, ch in enumerate(s['text'])]
        lines.append({'text': s['text'], 'start': round(s['lead'], 3), 'dur': round(d, 3), 'words': ws})
        src_ok = 'est'

    dur_scene = s['lead'] + audio_dur + s['tail']
    tl['scenes'].append({'id': s['id'], 'step': s.get('step'), 'text': s['text'],
                         'lead': s['lead'], 'tail': s['tail'], 'audio_dur': round(audio_dur, 3),
                         'start': round(cursor, 3), 'dur': round(dur_scene, 3), 'lines': lines})
    cursor += dur_scene
    print(f"{s['id']:10s} {audio_dur:6.2f} {dur_scene:6.2f} {chars:4d}  "
          f"{chars / audio_dur:4.2f}  {rms_db(x):5.1f}  "
          f"{20 * np.log10(np.abs(x).max() + 1e-9):5.1f}  {it}   行来源 {src_ok}")

tl['total'] = round(cursor, 3)
out_json = os.path.join(HERE, 'work', 's6-timeline.json')
json.dump(tl, open(out_json, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(f"\n{total_chars} 字 / 纯说话 {sum(sc['audio_dur'] for sc in tl['scenes']):.1f}s"
      f" / 全片 {tl['total']}s（含 {HEAD}s 片头留白与各镜 lead/tail）")
print('timeline →', out_json)
