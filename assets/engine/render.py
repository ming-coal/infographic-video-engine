# -*- coding: utf-8 -*-
"""逐帧渲染。用法：
  python render.py still <秒> <out.png>
  python render.py chunk <起始帧> <结束帧> <out.mp4>
"""
import json, math, os, re, subprocess, sys
from functools import lru_cache
import numpy as np
import skia
from script import TOKEN_SPLIT_STAGGER, PREDICT_OFFSET, PREDICT_DURS, word_time, token_split_time

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1920, 1080
TL = json.load(open(os.path.join(HERE, 'work', 'timeline.json')))
FPS, TOTAL, SCENES = TL['fps'], TL['total'], TL['scenes']
OVERLAP = 0.6
SRC_LINES = open(os.path.abspath(__file__), encoding='utf-8').read().split('\n')


# ---------- 数学 ----------
def clamp(x, a=0.0, b=1.0): return a if x < a else b if x > b else x
def lerp(a, b, t): return a + (b - a) * t
def ease(t): t = clamp(t); return t * t * (3 - 2 * t)
def eout(t): t = clamp(t); return 1 - (1 - t) ** 3
def einout(t): t = clamp(t); return 4 * t ** 3 if t < .5 else 1 - (-2 * t + 2) ** 3 / 2
def seg(t, a, b): return clamp((t - a) / (b - a)) if b > a else float(t >= a)


# ---------- 颜色 ----------
BG, INK, INK2 = 0x141210, 0x27231F, 0x3A342E
CREAM, GREY, DIM = 0xF2EADF, 0x8F877D, 0x5A544D
ORANGE, BLUE, GREEN, LAV, GOLD, RED = 0xE07A4F, 0x7FA6D9, 0x8EC29A, 0xB4A2E0, 0xE6C26A, 0xD9776E
PASTELS = [BLUE, GREEN, LAV, GOLD, 0xE79C83, 0x7EC8C3]


def col(h, a=1.0): return (int(clamp(a) * 255) << 24) | h


def mix(h1, h2, t):
    t = clamp(t)
    return sum(int(lerp((h1 >> s) & 255, (h2 >> s) & 255, t)) << s for s in (16, 8, 0))


# ---------- 字体（逐字回退，避免缺字形） ----------
SANS = os.environ.get('INFOGRAPHIC_SANS', 'PingFang SC')
MONO = os.environ.get('INFOGRAPHIC_MONO', 'Menlo')
# 默认字体不变；后面几条只作缺字形回退，方便非 macOS 环境安装字体后使用。
FALLBACK = list(dict.fromkeys([
    SANS, MONO, 'Hiragino Sans GB', 'Heiti SC', 'Noto Sans CJK SC',
    'Microsoft YaHei', 'SimHei', 'WenQuanYi Micro Hei', 'Arial Unicode MS',
    'DejaVu Sans Mono', 'Consolas',
]))
_TF = {}


def typeface(fam, weight):
    k = (fam, weight)
    if k not in _TF:
        _TF[k] = skia.Typeface(fam, skia.FontStyle(weight, skia.FontStyle.kNormal_Width,
                                                   skia.FontStyle.kUpright_Slant))
    return _TF[k]


@lru_cache(maxsize=4096)
def font(fam, size, weight):
    f = skia.Font(typeface(fam, weight), size)
    f.setSubpixel(True)
    f.setEdging(skia.Font.Edging.kAntiAlias)
    return f


@lru_cache(maxsize=16384)
def runs(s, mono, weight):
    primary = MONO if mono else SANS
    chain = [primary] + [f for f in FALLBACK if f != primary]
    out = []
    for ch in s:
        fam = primary
        for f in chain:
            if typeface(f, weight).unicharToGlyph(ord(ch)):
                fam = f
                break
        if out and out[-1][0] == fam:
            out[-1][1] += ch
        else:
            out.append([fam, ch])
    return tuple((f, x) for f, x in out)


@lru_cache(maxsize=16384)
def tw(s, size, weight=400, mono=False):
    size = round(size * 2) / 2
    return sum(font(f, size, weight).measureText(x) for f, x in runs(s, mono, weight))


@lru_cache(maxsize=512)
def baseline_off(size, weight, mono):
    m = font(MONO if mono else SANS, size, weight).getMetrics()
    return -(m.fAscent + m.fDescent) / 2


def T(c, s, x, y, size=32, color=CREAM, alpha=1.0, weight=400, mono=False, align='l'):
    """以 (x, y) 为垂直中心画一行文字，返回宽度。"""
    if not s:
        return 0
    size = round(size * 2) / 2
    w = tw(s, size, weight, mono)
    if alpha <= 0.004:
        return w
    if align == 'c':
        x -= w / 2
    elif align == 'r':
        x -= w
    by = y + baseline_off(size, weight, mono)
    p = skia.Paint(AntiAlias=True, Color=col(color, alpha))
    for fam, part in runs(s, mono, weight):
        f = font(fam, size, weight)
        c.drawString(part, x, by, f, p)
        x += f.measureText(part)
    return w


# ---------- 图形工具 ----------
def P(color, alpha=1.0, stroke=None):
    p = skia.Paint(AntiAlias=True, Color=col(color, alpha))
    if stroke:
        p.setStyle(skia.Paint.kStroke_Style)
        p.setStrokeWidth(stroke)
        p.setStrokeCap(skia.Paint.kRound_Cap)
        p.setStrokeJoin(skia.Paint.kRound_Join)
    return p


def rrect(c, x, y, w, h, r, fill=None, falpha=1.0, stroke=None, salpha=1.0, sw=2.0):
    rr = skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), r, r)
    if fill is not None and falpha > 0.004:
        c.drawRRect(rr, P(fill, falpha))
    if stroke is not None and salpha > 0.004:
        c.drawRRect(rr, P(stroke, salpha, sw))


def line(c, x1, y1, x2, y2, color, alpha=1.0, w=2.0, dash=None):
    if alpha <= 0.004:
        return
    p = P(color, alpha, w)
    if dash:
        p.setPathEffect(skia.DashPathEffect.Make(dash, 0))
    c.drawLine(x1, y1, x2, y2, p)


def poly(c, pts, color, alpha=1.0, stroke=None, close=False):
    if alpha <= 0.004 or len(pts) < 2:
        return
    path = skia.Path()
    path.moveTo(*pts[0])
    for q in pts[1:]:
        path.lineTo(*q)
    if close:
        path.close()
    c.drawPath(path, P(color, alpha, stroke))


def head(c, x, y, ang, size, color, alpha):
    a1, a2 = ang + 2.6, ang - 2.6
    poly(c, [(x, y), (x + math.cos(a1) * size, y + math.sin(a1) * size),
             (x + math.cos(a2) * size, y + math.sin(a2) * size)], color, alpha, close=True)


def arrow(c, x1, y1, x2, y2, color, alpha=1.0, w=2.5, hs=12, dash=None):
    ang = math.atan2(y2 - y1, x2 - x1)
    line(c, x1, y1, x2 - math.cos(ang) * hs * .7, y2 - math.sin(ang) * hs * .7, color, alpha, w, dash)
    head(c, x2, y2, ang, hs, color, alpha)


def glow(c, x, y, r, color, alpha):
    if alpha <= 0.004:
        return
    sh = skia.GradientShader.MakeRadial(skia.Point(x, y), r, [col(color, alpha), col(color, 0)])
    c.drawCircle(x, y, r, skia.Paint(AntiAlias=True, Shader=sh))


def check(c, x, y, s, color, alpha, w=5):
    poly(c, [(x - s * .5, y), (x - s * .12, y + s * .38), (x + s * .5, y - s * .42)], color, alpha, w)


def cross(c, x, y, s, color, alpha, w=5):
    line(c, x - s * .4, y - s * .4, x + s * .4, y + s * .4, color, alpha, w)
    line(c, x + s * .4, y - s * .4, x - s * .4, y + s * .4, color, alpha, w)


def chip(c, s, cx, cy, size=26, color=CREAM, fill=INK, falpha=1.0, stroke=None, salpha=1.0,
         alpha=1.0, weight=500, mono=False, padx=None, h=None, w=None, r=None):
    padx = size * .6 if padx is None else padx
    h = size * 1.7 if h is None else h
    w = tw(s, size, weight, mono) + 2 * padx if w is None else w
    r = h / 2 if r is None else r
    rrect(c, cx - w / 2, cy - h / 2, w, h, r, fill, falpha * alpha, stroke, salpha * alpha)
    T(c, s, cx, cy, size, color, alpha, weight=weight, mono=mono, align='c')
    return w


def bezier(p0, p1, p2, p3, u):
    a = (1 - u) ** 3; b = 3 * (1 - u) ** 2 * u; cc = 3 * (1 - u) * u * u; d = u ** 3
    return (a * p0[0] + b * p1[0] + cc * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + cc * p2[1] + d * p3[1])


def bez_pts(p0, p1, p2, p3, frac, n=24):
    m = max(2, int(n * frac) + 1)
    return [bezier(p0, p1, p2, p3, frac * k / (m - 1)) for k in range(m)]


class layer:
    def __init__(self, c, a):
        self.c, self.a = c, a

    def __enter__(self):
        if self.a < 0.998:
            self.c.saveLayerAlpha(None, int(clamp(self.a) * 255))
        else:
            self.c.save()

    def __exit__(self, *e):
        self.c.restore()


def spark(c, x, y, r, t, alpha=1.0, color=ORANGE):
    if alpha <= 0.004:
        return
    glow(c, x, y, r * 2.6, color, .32 * alpha)
    p = P(color, alpha, max(2.2, r * .16))
    rot = t * .35
    for k in range(8):
        a = rot + k * math.pi / 4
        L = r * (1.0 if k % 2 == 0 else .62) * (1 + .06 * math.sin(t * 3 + k))
        c.drawLine(x + math.cos(a) * r * .2, y + math.sin(a) * r * .2,
                   x + math.cos(a) * L, y + math.sin(a) * L, p)
    c.drawCircle(x, y, r * .15, P(color, alpha))


# ---------- 背景 ----------
_GRID = []
_VIG = skia.GradientShader.MakeRadial(skia.Point(W / 2, H / 2), 1180,
                                      [col(0, 0), col(0, 0), col(0, .62)], [0.0, .45, 1.0])


def background(c, t):
    if not _GRID:
        s = skia.Surface(W + 96, H + 96)
        g = s.getCanvas()
        g.clear(0)
        pts = [skia.Point(x, y) for x in range(0, W + 96, 48) for y in range(0, H + 96, 48)]
        g.drawPoints(skia.Canvas.kPoints_PointMode, pts, P(CREAM, .075, 2.6))
        _GRID.append(s.makeImageSnapshot())
    c.clear(col(BG))
    glow(c, 960 + 320 * math.sin(t * .07), 430 + 120 * math.cos(t * .05), 950, ORANGE, .075)
    glow(c, 480 + 260 * math.cos(t * .06), 820, 820, BLUE, .055)
    c.drawImage(_GRID[0], -((t * 8) % 48), -((t * 4) % 48))
    c.drawPaint(skia.Paint(Shader=_VIG))


# ---------- 字幕与 HUD ----------
SUB_Y, SUB_SIZE, SUB_MAX = 992, 34, 1360
SUBS = [(s['start'] + l['start'], s['start'] + l['start'] + l['dur'], l['text'])
        for s in SCENES for l in s['lines']]


@lru_cache(maxsize=256)
def wrap_sub(s):
    if tw(s, SUB_SIZE) <= SUB_MAX:
        return (s,)
    best, bi = 1e9, len(s) // 2
    for i, ch in enumerate(s[:-1]):
        if ch in '，；：、':
            d = abs(tw(s[:i + 1], SUB_SIZE) - tw(s[i + 1:], SUB_SIZE))
            if d < best:
                best, bi = d, i
    return (s[:bi + 1], s[bi + 1:])


def draw_subs(c, t):
    for a, b, txt in SUBS:
        if a - .12 <= t <= b + .15:
            al = min(seg(t, a - .12, a + .08), 1 - seg(t, b, b + .15))
            lines = wrap_sub(txt)
            lh = SUB_SIZE * 1.45
            wm = max(tw(x, SUB_SIZE) for x in lines)
            bh = lh * len(lines) + 26
            y0 = SUB_Y - bh / 2
            rrect(c, 960 - wm / 2 - 30, y0, wm + 60, bh, 18, 0x000000, .5 * al)
            for i, x in enumerate(lines):
                T(c, x, 960, y0 + 13 + lh * (i + .5), SUB_SIZE, CREAM, al, align='c')


def draw_hud(c, t):
    s_intro, s_outro = SCENES[0], SCENES[-1]
    ie = s_intro['start'] + s_intro['dur']
    a = seg(t, ie - 1.0, ie) * (1 - seg(t, s_outro['start'], s_outro['start'] + .8))
    if a <= 0:
        return
    T(c, 'Claude Opus 5.5 · 工作原理', 60, 58, 20, GREY, a, weight=500)
    for s in SCENES:
        if s['step'] and s['start'] <= t < s['start'] + s['dur']:
            sa = seg(t, s['start'], s['start'] + OVERLAP) * (1 - seg(t, s['start'] + s['dur'] - OVERLAP, s['start'] + s['dur']))
            T(c, s['step'], W - 60, 58, 20, CREAM, a * sa * .85, weight=500, align='r')
    x0, x1, y = 60, W - 60, 92
    line(c, x0, y, x1, y, CREAM, .12 * a, 2)
    line(c, x0, y, lerp(x0, x1, clamp(t / TOTAL)), y, ORANGE, .8 * a, 2)


class Cue:
    def __init__(self, sc):
        self.L, self.dur = sc['lines'], sc['dur']

    def at(self, i):
        return self.L[i]['start'] if i < len(self.L) else self.dur

    def end(self, i):
        return self.L[i]['start'] + self.L[i]['dur']

    def w(self, i, sub, nth=0):
        """第 i 句里 sub 被念到的时刻，用来把动画对齐到旁白。"""
        return word_time(self.L[i], sub, nth)


CUES = {s['id']: Cue(s) for s in SCENES}


# =================================================================
# 场景 0：开场
# =================================================================
INTRO_Q = '小猫跳上桌子，因为它饿了。它接下来会做什么？'
INTRO_A = '它可能会在桌上找吃的。'


def s_intro(c, t, sc, cu):
    c1, c2 = cu.at(1), cu.at(2)
    chat_a = (1 - .93 * ease(seg(t, c1 - .1, c1 + .4))) * (1 - ease(seg(t, c2 - .3, c2 + .2)))
    if chat_a > .004:
        with layer(c, chat_a):
            t_ans = cu.w(0, '给出回答')
            t_send = t_ans - 1.0
            t_rep = t_ans - .25
            cps = min(.055, (t_send - .5 - .4) / len(INTRO_Q))
            send = eout(seg(t, t_send, t_send + .6))
            n = int(clamp((t - .4) / cps, 0, len(INTRO_Q)))
            if send < 1:
                a = 1 - send
                bw, bh = 1000, 92
                y = 540 - send * 40
                rrect(c, 960 - bw / 2, y - bh / 2, bw, bh, 24, INK, a, INK2, a, 2)
                if n == 0:
                    T(c, '给 Claude 发消息…', 960 - bw / 2 + 36, y, 30, DIM, a)
                else:
                    w = T(c, INTRO_Q[:n], 960 - bw / 2 + 36, y, 30, CREAM, a)
                    if (t * 2) % 1 < .6:
                        line(c, 960 - bw / 2 + 40 + w, y - 18, 960 - bw / 2 + 40 + w, y + 18, ORANGE, a, 2.5)
                pulse = seg(t, t_send - .3, t_send)
                bx = 960 + bw / 2 - 48
                c.drawCircle(bx, y, 25, P(ORANGE, a * (.45 + .55 * pulse)))
                arrow(c, bx, y + 10, bx, y - 11, BG, a, 3.5, 10)
            if send > 0:
                qw = tw(INTRO_Q, 30) + 56
                x1, y = 1460, lerp(540, 330, send)
                rrect(c, x1 - qw, y - 38, qw, 76, 24, INK2, send)
                T(c, INTRO_Q, x1 - qw + 28, y, 30, CREAM, send)
            if t > t_send + .6:
                ra = eout(seg(t, t_send + .6, t_send + .95))
                spark(c, 492, 460, 16, t, ra)
                T(c, 'Claude', 522, 460, 24, GREY, ra, weight=500)
                m = int(clamp((t - t_rep) / .075, 0, len(INTRO_A)))
                if m == 0:
                    for k in range(3):
                        c.drawCircle(486 + k * 22, 540, 6, P(GREY, ra * (.35 + .65 * (.5 + .5 * math.sin(t * 8 - k)))))
                else:
                    w = T(c, INTRO_A[:m], 476, 540, 36, CREAM, ra)
                    if m < len(INTRO_A):
                        line(c, 482 + w, 520, 482 + w, 560, ORANGE, ra, 3)
    qa = ease(seg(t, c1, c1 + .5)) * (1 - ease(seg(t, c2 - .3, c2 + .2)))
    if qa > .004:
        glow(c, 960, 540, 280, ORANGE, .22 * qa)
        T(c, '?', 960, 532, 150, ORANGE, qa, weight=600, align='c')
        T(c, '你的输入', 560, 540, 30, CREAM, qa, align='c')
        T(c, 'Claude 的回答', 1360, 540, 30, CREAM, qa, align='c')
        arrow(c, 650, 540, 860, 540, GREY, qa, 2.5, 12, dash=[10, 8])
        arrow(c, 1060, 540, 1250, 540, GREY, qa, 2.5, 12, dash=[10, 8])
    ta = ease(seg(t, c2 + .1, c2 + .8))
    if ta > .004:
        spark(c, 960, 330, 46, t, ta)
        T(c, 'Claude Opus 5.5', 960, 485 + (1 - ta) * 24, 96, CREAM, ta, weight=600, align='c')
        T(c, '从读题到交付 · 工作原理', 960, 580, 40, ORANGE, ease(seg(t, c2 + .6, c2 + 1.3)), weight=500, align='c')
        T(c, '一部完全由代码计算出来的短片', 960, 646, 26, GREY, ease(seg(t, c2 + 1.2, c2 + 1.9)), align='c')


# =================================================================
# 场景 1：切分
# =================================================================
TOKENS = ['小猫', '跳', '上', '桌子', '，', '因为', '它', '饿', '了', '。', '它', '接下来', '会', '做', '什么', '？']
IDS = [48213, 902, 1177, 30561, 3, 8842, 271, 15530, 106, 5, 271, 61207, 433, 1789, 2604, 30]
PUNCT = set('，。？')
CHIP_SIZE, SENT_SIZE, SENT_Y = 34, 48, 300


def _tok_layout():
    widths = [tw(x, CHIP_SIZE, 500) + CHIP_SIZE * 1.2 for x in TOKENS]
    gap, rows = 20, [(0, 10, 440), (10, 16, 580)]
    chip = [None] * len(TOKENS)
    for a, b, y in rows:
        total = sum(widths[a:b]) + gap * (b - a - 1)
        x = 960 - total / 2
        for i in range(a, b):
            chip[i] = (x + widths[i] / 2, y)
            x += widths[i] + gap
    full = ''.join(TOKENS)
    x0 = 960 - tw(full, SENT_SIZE, 500) / 2
    sent = []
    for i, tok in enumerate(TOKENS):
        pre = tw(''.join(TOKENS[:i]), SENT_SIZE, 500)
        sent.append((x0 + pre + tw(tok, SENT_SIZE, 500) / 2, SENT_Y))
    return chip, sent


TOK_CHIP, TOK_SENT = _tok_layout()


def tok_hue(i): return GREY if TOKENS[i] in PUNCT else PASTELS[i % len(PASTELS)]


def tok_chip(c, i, x, y, size=CHIP_SIZE, bga=1.0, ta=1.0, ida=0.0, idcol=GREY, idsize=22, idtxt=None):
    tok = TOKENS[i]
    w, h = tw(tok, size, 500) + size * 1.2, size * 1.7
    hue = tok_hue(i)
    rrect(c, x - w / 2, y - h / 2, w, h, 14, mix(BG, hue, .2), bga, hue, bga * .75, 2)
    T(c, tok, x, y, size, CREAM, ta, weight=500, align='c')
    if ida > .004:
        T(c, idtxt or str(IDS[i]), x, y + h / 2 + 24, idsize, idcol, ida, mono=True, align='c')


def scramble(i, t, n):
    r = (int(t * 30) * 7919 + i * 104729) % 1000003
    out = ''
    for _ in range(n):
        r = (r * 1103515245 + 12345) & 0x7fffffff
        out += str(r % 10)
    return out


ARRAY_TXT = '[' + ', '.join(str(x) for x in IDS[:9]) + ', …]'


def s_tokenize(c, t, sc, cu):
    T(c, '模型收到的文字', 960, 220, 24, GREY, ease(seg(t, .2, .7)) * (1 - ease(seg(t, cu.at(1), cu.at(1) + .6))), align='c')
    t_split = token_split_time(sc)
    c2, c3 = cu.w(2, '编号') - .3, cu.at(3)
    dim = ease(seg(t, c3 + .1, c3 + .7))
    for i in range(len(TOKENS)):
        e = einout(seg(t, t_split + i * TOKEN_SPLIT_STAGGER, t_split + i * TOKEN_SPLIT_STAGGER + .6))
        (x0, y0), (x1, y1) = TOK_SENT[i], TOK_CHIP[i]
        x, y = lerp(x0, x1, e), lerp(y0, y1, e) - math.sin(e * math.pi) * 30
        size = lerp(SENT_SIZE, CHIP_SIZE, e)
        appear = ease(seg(t, .1, .6))
        ts = c2 + i * .05
        ida = ease(seg(t, ts, ts + .25))
        settled = t > ts + .5
        idtxt = str(IDS[i]) if settled else scramble(i, t, len(str(IDS[i])))
        idcol = mix(GREY, ORANGE, dim)
        tok_chip(c, i, x, y, size, bga=e * appear, ta=appear * (1 - .65 * dim), ida=ida, idcol=idcol,
                 idsize=lerp(22, 24, dim), idtxt=idtxt)
    if t > c3:
        n = int(clamp((t - c3 - .5) / 1.6) * len(ARRAY_TXT))
        a = ease(seg(t, c3 + .3, c3 + .8))
        T(c, '真正送进模型的，是这串数字', 960, 720, 24, GREY, a, align='c')
        T(c, ARRAY_TXT[:n], 960, 776, 28, ORANGE, a, mono=True, align='c')
    T(c, '* 切分方式与编号为示意，并非真实词表', 60, 885, 18, DIM, ease(seg(t, c2, c2 + .6)))


# =================================================================
# 场景 2：嵌入
# =================================================================
_rng = np.random.default_rng(7)
BGPTS = np.clip(_rng.normal(0, 1, (520, 3)) * [1.6, .8, 1.4], -2.2, 2.2)
CLUSTERS = [
    ('动物', BLUE, (-1.5, .6, .2), ['小猫', '狗', '老虎', '它']),
    ('家具', GOLD, (1.45, .8, -.3), ['桌子', '椅子', '沙发', '床']),
    ('进食', GREEN, (.7, -.9, 1.1), ['饿', '吃', '面包', '鱼']),
    ('动作', LAV, (-.5, -.8, -1.2), ['跳', '上', '跑', '爬', '做']),
    ('虚词与标点', GREY, (.15, 1.15, 1.2), ['因为', '了', '会', '接下来', '什么', '，', '。', '？']),
]
WPOS, WCOL, WCL = {}, {}, {}
for _k, (_n, _c, _ctr, _ws) in enumerate(CLUSTERS):
    for _w in _ws:
        WPOS[_w] = np.array(_ctr) + _rng.normal(0, .26, 3)
        WCOL[_w], WCL[_w] = _c, _k
# 聚得太近的簇手动摆开，避免标签互相压住
for _w, _off in {'因为': (-.55, .25, 0), '了': (.0, .62, .1), '会': (-.35, -.3, .1), '接下来': (.5, -.15, 0),
                 '什么': (.55, .05, -.1), '，': (-.15, .05, .5), '。': (.2, .2, .5), '？': (.05, -.1, -.5),
                 '跳': (-.45, .25, 0), '上': (-.1, -.35, .1), '跑': (.4, .3, -.1), '爬': (.45, -.3, .1), '做': (0, .55, .15)}.items():
    WPOS[_w] = np.array(CLUSTERS[WCL[_w]][2]) + np.array(_off)
VEC = _rng.uniform(-1, 1, 9)
CX, CY, CS = 740, 540, 150


def proj(p, yaw, pitch=.3):
    p = np.asarray(p, float)
    x = p[..., 0] * math.cos(yaw) + p[..., 2] * math.sin(yaw)
    z = -p[..., 0] * math.sin(yaw) + p[..., 2] * math.cos(yaw)
    y = p[..., 1]
    y2 = y * math.cos(pitch) - z * math.sin(pitch)
    z2 = y * math.sin(pitch) + z * math.cos(pitch)
    s = 7.0 / (7.0 + z2)
    return CX + x * CS * s, CY - y2 * CS * s, s


def s_embed(c, t, sc, cu):
    yaw = .3 + t * .11
    c1, c2 = cu.at(1), cu.at(2)
    ca = ease(seg(t, .6, 1.6))
    if ca > .004:
        for (a, b) in [((-2.3, 0, 0), (2.3, 0, 0)), ((0, -1.6, 0), (0, 1.6, 0)), ((0, 0, -2.3), (0, 0, 2.3))]:
            xa, ya, _ = proj(a, yaw); xb, yb, _ = proj(b, yaw)
            line(c, xa, ya, xb, yb, CREAM, .08 * ca, 1.5)
        xs, ys, ss = proj(BGPTS, yaw)
        for x, y, s in zip(xs, ys, ss):
            c.drawCircle(float(x), float(y), 1.7 * s, P(CREAM, ca * .28 * s * s))
    ha = ease(seg(t, c2, c2 + .7))
    if ha > .004:
        for name, hue, ctr, words in CLUSTERS:
            x, y, s = proj(ctr, yaw)
            glow(c, x, y, 120 * s, hue, .18 * ha)
            T(c, name, x, y - 118 * s, 22, hue, ha, weight=600, align='c')
            for w in words:
                if w in TOKENS:
                    continue
                px, py, ps = proj(WPOS[w], yaw)
                c.drawCircle(px, py, 5 * ps, P(hue, ha * .8))
                T(c, w, px + 10, py - 14, 20, CREAM, ha * .75)
    t_fly = 1.0
    cat_xy = None
    drawn = set()
    for i, tok in enumerate(TOKENS):
        a0 = t_fly + i * .06
        e = einout(seg(t, a0, a0 + .9))
        tx, ty, ts_ = proj(WPOS[tok], yaw)
        if tok == '小猫':
            cat_xy = (tx, ty)
        if e <= 0:
            tok_chip(c, i, *TOK_CHIP[i], bga=1, ta=.35, ida=1, idcol=ORANGE, idsize=24)
        elif e < 1:
            sx, sy = TOK_CHIP[i]
            x = lerp(sx, tx, e); y = lerp(sy, ty, e) - math.sin(e * math.pi) * 60
            s = lerp(1, .45, e)
            tok_chip(c, i, x, y, CHIP_SIZE * s, bga=1 - e * .7, ta=lerp(.35, 1, e), ida=1 - e, idcol=ORANGE, idsize=24 * s)
        else:
            if tok in drawn:
                continue
            drawn.add(tok)
            hue = WCOL[tok]
            glow(c, tx, ty, 22 * ts_, hue, .35)
            c.drawCircle(tx, ty, 6.5 * ts_, P(hue))
            if tok not in PUNCT:
                T(c, tok, tx + 12, ty - 16, 24, CREAM, .95, weight=500)
    c1 = cu.w(1, '向量') - .9
    va = ease(seg(t, c1 + .5, c1 + 1.1))
    if va > .004 and cat_xy:
        px, py, pw, ph = 1370, 300, 430, 440
        line(c, cat_xy[0] + 8, cat_xy[1], px, py + ph / 2, BLUE, .6 * va, 2, [8, 7])
        rrect(c, px, py, pw, ph, 20, INK, .92 * va, INK2, va)
        T(c, '“小猫” 的向量', px + 32, py + 44, 26, CREAM, va, weight=600)
        for k, v in enumerate(VEC):
            st = c1 + .9 + k * .08
            txt = f'{v:+.3f}' if t > st + .45 else f'{((math.sin(t * 40 + k * 3) * .999)):+.3f}'
            T(c, txt, px + 40, py + 98 + k * 32, 24, BLUE if v > 0 else LAV, va * ease(seg(t, st, st + .2)), mono=True)
        T(c, '…', px + 40, py + 98 + 9 * 32 - 4, 24, GREY, va)
        T(c, '共几千维', px + 90, py + 98 + 9 * 32, 22, GREY, va * ease(seg(t, c1 + 2, c1 + 2.6)))
    T(c, '* 真实维度有几千维，这里压缩成三维来画（示意）', CX, 880, 20, DIM, ca, align='c')


# =================================================================
# 场景 3：注意力
# =================================================================
AT = ['小猫', '跳', '上', '桌子', '，', '因为', '它']
AT_W = [.58, .05, .03, .10, .02, .07]
AT_Q, AT_Y, AT_SIZE = 6, 640, 36


def _at_layout():
    ws = [tw(x, AT_SIZE, 500) + AT_SIZE * 1.2 for x in AT]
    total = sum(ws) + 34 * (len(ws) - 1)
    x, xs = 960 - total / 2, []
    for w in ws:
        xs.append(x + w / 2)
        x += w + 34
    return xs


AT_X = _at_layout()
MT = TOKENS[:10]
_r3 = np.random.default_rng(3)
ATT = np.zeros((10, 10))
for _i in range(10):
    _s = _r3.normal(0, 1, _i + 1); _s[_i] += 1.0; _s[0] += .5
    _e = np.exp(_s * 1.2); ATT[_i, :_i + 1] = _e / _e.sum()
ATT[6, :7] = AT_W + [.15]
ATT[7, :8] = [.30, .04, .02, .06, .02, .10, .34, .12]
MINI = [
    ('头 1：看前一个词', lambda r, k: 1.0 if (k == r - 1 or (r == 0 and k == 0)) else 0.0),
    ('头 2：看句子开头', lambda r, k: 1.0 if k == 0 else (.25 if k == r else 0.0)),
    ('头 3：看附近的词', lambda r, k: .75 if (abs(r - k) <= 1 and k <= r) else 0.0),
]


def s_attention(c, t, sc, cu):
    c1, c2, c3 = cu.at(1), cu.at(2), cu.at(3)
    aA = 1 - ease(seg(t, c3 - .3, c3 + .3))
    if aA > .004:
        with layer(c, aA):
            focus = ease(seg(t, c2, c2 + .5))
            qx = AT_X[AT_Q]
            y0 = AT_Y - 34
            c1 = cu.w(1, '回头看') - .5
            focus = ease(seg(t, cu.w(2, '小猫') - .3, cu.w(2, '小猫') + .2))
            for n, k in enumerate(range(5, -1, -1)):
                g = eout(seg(t, c1 + .5 + n * .16, c1 + 1.3 + n * .16))
                if g <= 0:
                    continue
                wv = AT_W[k]
                tx = AT_X[k]
                hgt = 80 + .38 * abs(qx - tx)
                p0, p1, p2, p3 = (qx, y0), (qx, y0 - hgt), (tx, y0 - hgt), (tx, y0)
                al = (.25 + .75 * math.sqrt(wv / .58)) * (1 - .7 * focus * (k != 0))
                pts = bez_pts(p0, p1, p2, p3, g, 32)
                poly(c, pts, ORANGE, al, 2 + 13 * wv)
                if g >= 1:
                    head(c, tx, y0 - 2, math.pi / 2, 10 + 8 * wv, ORANGE, al)
                T(c, f'{int(round(wv * 100))}%', tx, AT_Y + 56, 30 if (k == 0 and focus > 0) else 22,
                  ORANGE if k == 0 and focus > 0 else CREAM,
                  ease(seg(t, c1 + 1.3 + n * .16, c1 + 1.6 + n * .16)) * (1 - .6 * focus * (k != 0)),
                  weight=600 if k == 0 else 400, mono=True, align='c')
            for i, tok in enumerate(AT):
                hue = ORANGE if i == AT_Q else PASTELS[i % 6] if tok not in PUNCT else GREY
                q = i == AT_Q
                qa = ease(seg(t, c1, c1 + .4)) if q else 0
                if i == 0:
                    glow(c, AT_X[0], AT_Y, 110, ORANGE, .4 * focus)
                if q:
                    glow(c, AT_X[i], AT_Y, 90, ORANGE, .3 * qa)
                w = tw(tok, AT_SIZE, 500) + AT_SIZE * 1.2
                fill = mix(BG, mix(hue, ORANGE, qa if q else (focus if i == 0 else 0)), .22)
                rrect(c, AT_X[i] - w / 2, AT_Y - 31, w, 62, 14, fill, ease(seg(t, .2, .8)), hue if not (i == 0 and focus) else ORANGE, .8, 2.5 if (q or (i == 0 and focus)) else 2)
                T(c, tok, AT_X[i], AT_Y, AT_SIZE, CREAM, ease(seg(t, .2, .8)) * (1 - .55 * focus * (i not in (0, AT_Q))), weight=500, align='c')
            T(c, '← 当前读到的词', AT_X[AT_Q] + 50, AT_Y, 22, ORANGE, ease(seg(t, c1 + .2, c1 + .7)))
            T(c, '最受关注', AT_X[0], AT_Y + 98, 22, ORANGE, focus, weight=600, align='c')
    aB = ease(seg(t, c3, c3 + .6))
    if aB > .004:
        with layer(c, aB):
            x0, y0, cs, pitch = 470, 290, 44, 48
            T(c, '注意力矩阵：每一行 = 一个词在看谁', x0, 214, 24, CREAM, 1, weight=600)
            for j, tok in enumerate(MT):
                T(c, tok, x0 + j * pitch + cs / 2, y0 - 24, 18, GREY, 1, align='c')
                T(c, tok, x0 - 14, y0 + j * pitch + cs / 2, 18, CREAM if j == 6 else GREY, 1, align='r')
            t_par = cu.w(3, '并行')
            flash = max(math.exp(-((t - t_par) / .18) ** 2), math.exp(-((t - t_par - .7) / .18) ** 2))
            for i in range(10):
                for j in range(10):
                    x, y = x0 + j * pitch, y0 + i * pitch
                    if j > i:
                        rrect(c, x, y, cs, cs, 6, None, 0, CREAM, .06, 1)
                        continue
                    ap = ease(seg(t, c3 + .3 + (i + j) * .05, c3 + .6 + (i + j) * .05))
                    v = math.sqrt(ATT[i, j])
                    rrect(c, x, y, cs, cs, 6, mix(mix(INK, ORANGE, v), CREAM, flash * .5), ap * (.35 + .65 * v + .3 * flash))
            hl = ease(seg(t, c3 + 1.4, c3 + 1.9))
            rrect(c, x0 - 6, y0 + 6 * pitch - 6, 7 * pitch + 8, cs + 12, 10, None, 0, ORANGE, hl, 3)
            T(c, '← 就是刚才“它”的那一行', x0 + 7 * pitch + 18, y0 + 6 * pitch + cs / 2, 20, ORANGE, hl)
            T(c, '右上角是空的：每个词只能看到它前面的词', x0, y0 + 10 * pitch + 28, 20, GREY, ease(seg(t, c3 + 1.2, c3 + 1.8)))
            T(c, '所有位置，同时计算', x0, y0 + 10 * pitch + 64, 24, ORANGE, ease(seg(t, t_par - .1, t_par + .3)), weight=600)
            mx, mc, mp = 1250, 13, 15
            ma = ease(seg(t, c3 + 2.0, c3 + 2.6))
            T(c, '多头注意力：不同的头，关注不同关系', mx, 258, 22, GREY, ma)
            for h, (label, fn) in enumerate(MINI):
                hy = 300 + h * 180
                ha = ease(seg(t, c3 + 2.1 + h * .25, c3 + 2.6 + h * .25))
                for i in range(10):
                    for j in range(i + 1):
                        v = fn(i, j)
                        rrect(c, mx + j * mp, hy + i * mp, mc, mc, 3, mix(INK, PASTELS[h], v), ha * (.4 + .6 * v))
                T(c, label, mx + 10 * mp + 26, hy + 75, 22, CREAM, ha)


# =================================================================
# 场景 4：层层堆叠
# =================================================================
NL, SX, SY, SW, SDX, SDY, SGAP = 26, 960, 830, 500, 110, -56, 24
LEVELS = [(2, '字词', '这个词是什么'), (9, '语法', '谁在做什么'), (16, '语义', '“它”指的是小猫'), (23, '意图', '对方想问什么')]


def slab(c, x, y, fill, falpha, stroke, salpha):
    pts = [(x - SW / 2, y), (x + SW / 2, y), (x + SW / 2 + SDX, y + SDY), (x - SW / 2 + SDX, y + SDY)]
    poly(c, pts, fill, falpha, close=True)
    poly(c, pts, stroke, salpha, 1.6, close=True)


def s_layers(c, t, sc, cu):
    c1, c2, c3 = cu.w(1, '堆叠') - .5, cu.at(2), cu.w(3, '没有公开') - .4
    pulse_on = ease(seg(t, c1 + 2.0, c1 + 2.6))
    pp = ((t - (c1 + 2.0)) / 2.8) % 1 * (NL + 4) - 2
    for k in range(NL):
        ap = ease(seg(t, .4, 1.0)) if k == 0 else ease(seg(t, c1 + .1 + k * .06, c1 + .4 + k * .06))
        if ap <= .004:
            continue
        y = SY - k * SGAP - (1 - ap) * 30
        b = math.exp(-((k - pp) / 1.6) ** 2) * pulse_on
        slab(c, SX, y, mix(mix(INK, BLUE, .25 + .35 * k / NL), ORANGE, b), .9 * ap, mix(CREAM, ORANGE, b), (.3 + .6 * b) * ap)
    if pulse_on > 0 and -1 < pp < NL:
        gy = SY - clamp(pp, 0, NL - 1) * SGAP + SDY / 2
        glow(c, SX + SDX / 2, gy, 260, ORANGE, .25 * pulse_on)
    top = SY - (NL - 1) * SGAP
    T(c, '× 几十至上百层', SX + SDX / 2, top - 92, 26, ORANGE, ease(seg(t, c1 + 1.6, c1 + 2.1)), weight=600, align='c')
    T(c, '输入', SX - SW / 2 - 28, SY - 6, 22, GREY, ease(seg(t, .6, 1.2)), align='r')
    T(c, '输出', SX - SW / 2 - 28, top - 6, 22, GREY, ease(seg(t, c1 + 1.6, c1 + 2.1)), align='r')
    starts = [cu.w(2, name) - .25 for _, name, _ in LEVELS]
    for (k, name, gloss), st in zip(LEVELS, starts):
        a = ease(seg(t, st, st + .5))
        y = SY - k * SGAP + SDY / 2
        arrow(c, 1360, y, SX + SW / 2 + SDX / 2 + 16, y, CREAM, .5 * a, 2, 10)
        T(c, name, 1380, y, 28, CREAM, a, weight=600)
        T(c, gloss, 1450, y, 20, GREY, a)
    ia = ease(seg(t, .5, 1.2))
    if ia > .004:
        with layer(c, ia):
            draw_block(c)
            line(c, 470, 620, SX - SW / 2 + 6, SY - 4, ORANGE, .5, 2, [7, 7])
    ba = ease(seg(t, c3 + .2, c3 + .8))
    chip(c, '层数 · 参数量：未公开', 270, 800, 24, CREAM, INK, .9, GREY, .9, ba, weight=500)
    T(c, '这里画的是 Transformer 通用结构（示意）', 110, 852, 20, GREY, ba)


def draw_block(c):
    x, y, w, h = 110, 330, 360, 390
    rrect(c, x, y, w, h, 20, INK, .95, INK2, 1)
    T(c, '放大其中一层', x + w / 2, y - 28, 22, GREY, 1, align='c')
    cx = x + w / 2
    arrow(c, cx, 700, cx, 620, CREAM, .7, 2.5, 11)
    rrect(c, cx - 115, 556, 230, 62, 14, mix(BG, BLUE, .3), 1, BLUE, 1, 2)
    T(c, 'Attention 注意力', cx, 587, 22, CREAM, 1, weight=500, align='c')
    arrow(c, cx, 556, cx, 520, CREAM, .7, 2.5, 11)
    c.drawCircle(cx, 506, 14, P(CREAM, .8, 2)); T(c, '+', cx, 504, 22, CREAM, 1, mono=True, align='c')
    poly(c, [(cx, 640), (x + 36, 640), (x + 36, 506), (cx - 18, 506)], GREY, .8, 2)
    head(c, cx - 15, 506, 0, 9, GREY, .8)
    arrow(c, cx, 492, cx, 470, CREAM, .7, 2.5, 11)
    rrect(c, cx - 115, 408, 230, 62, 14, mix(BG, GREEN, .3), 1, GREEN, 1, 2)
    T(c, 'FFN 前馈网络', cx, 439, 22, CREAM, 1, weight=500, align='c')
    arrow(c, cx, 408, cx, 386, CREAM, .7, 2.5, 11)
    c.drawCircle(cx, 372, 14, P(CREAM, .8, 2)); T(c, '+', cx, 370, 22, CREAM, 1, mono=True, align='c')
    poly(c, [(cx, 485), (x + w - 36, 485), (x + w - 36, 372), (cx + 18, 372)], GREY, .8, 2)
    head(c, cx + 15, 372, math.pi, 9, GREY, .8)
    arrow(c, cx, 358, cx, 340, CREAM, .7, 2.5, 10)
    T(c, '残差连接', x + w - 30, 690, 18, GREY, 1, align='r')


# =================================================================
# 场景 5：逐个生成
# =================================================================
STEPS = [
    ('它', [('它', .46), ('小猫', .21), ('可能', .12), ('会', .08), ('先', .05)]),
    ('可能', [('可能', .38), ('会', .27), ('大概', .12), ('应该', .09), ('要', .05)]),
    ('会', [('会', .71), ('在', .08), ('去', .07), ('先', .05), ('想', .03)]),
    ('在', [('在', .44), ('去', .19), ('找', .14), ('吃', .09), ('跳', .04)]),
    ('桌上', [('桌上', .52), ('桌子', .18), ('周围', .10), ('厨房', .07), ('附近', .04)]),
    ('找', [('找', .57), ('寻找', .16), ('闻', .09), ('等', .06), ('吃', .05)]),
    ('吃的', [('吃的', .66), ('食物', .17), ('东西', .08), ('鱼', .04), ('猫粮', .02)]),
    ('。', [('。', .81), ('，', .09), ('！', .04), ('呢', .02), ('吧', .01)]),
]
PSTART = np.concatenate([[0], np.cumsum(PREDICT_DURS)])
AX0 = 200 + tw('Claude：', 40, 600) + 16
ANS_X = []
_x = AX0
for _tok, _ in STEPS:
    _w = tw(_tok, 40, 500)
    ANS_X.append((_x, _w))
    _x += _w + 22
AY, BAR_Y0, BAR_P, BAR_X = 290, 440, 70, 390
LOOP = ['算出概率分布', '选出一个 token', '接到句子末尾', '再走一遍所有层']
LX = 1500


def s_predict(c, t, sc, cu):
    c1, c2, c3 = cu.at(1), cu.at(2), cu.at(3)
    t0 = cu.at(0) + PREDICT_OFFSET
    T(c, '用户：' + INTRO_Q, 200, 200, 28, GREY, ease(seg(t, .1, .6)))
    T(c, 'Claude：', 200, AY, 40, ORANGE, ease(seg(t, .1, .6)), weight=600)
    k_now, u = None, 0.0
    if t0 <= t < t0 + PSTART[-1]:
        k_now = int(np.searchsorted(PSTART, t - t0, side='right') - 1)
        u = (t - t0 - PSTART[k_now]) / PREDICT_DURS[k_now]
    n_done = sum(1 for k in range(len(STEPS)) if t >= t0 + PSTART[k] + PREDICT_DURS[k] * .85)
    for k in range(n_done):
        x, w = ANS_X[k]
        T(c, STEPS[k][0], x, AY, 40, CREAM, 1, weight=500)
        ca = ease(seg(t, c2 + .1 + k * .12, c2 + .4 + k * .12))
        rrect(c, x - 6, AY - 30, w + 12, 60, 10, None, 0, PASTELS[k % 6], ca * .9, 2)
    T(c, f'{len(STEPS)} 个 token = {len(STEPS)} 轮循环', AX0, AY + 58, 22, GREY, ease(seg(t, c2 + 1.2, c2 + 1.7)))
    if k_now is not None:
        tok, cands = STEPS[k_now]
        ga = ease(seg(u, 0, .3)) * (1 - ease(seg(u, .85, 1.0)))
        T(c, '下一个 token 的概率', 200, BAR_Y0 - 70, 22, GREY, ease(seg(t, t0 - .3, t0 + .2)) * (1 - seg(t, t0 + PSTART[-1] - .3, t0 + PSTART[-1])))
        for r, (ct, p) in enumerate(cands):
            y = BAR_Y0 + r * BAR_P
            g = eout(seg(u, r * .03, .3 + r * .03))
            win = r == 0 and u > .35
            hue = ORANGE if win else mix(BLUE, GREY, r / 5)
            T(c, ct, 360, y, 32, CREAM if r == 0 else GREY, ga * (0 if (r == 0 and u > .55) else 1), weight=500, align='r')
            rrect(c, BAR_X, y - 17, max(4, 620 * p * g), 34, 8, hue, ga * (.95 if win else .6))
            T(c, f'{int(round(p * 100))}%', BAR_X + 620 * p * g + 14, y, 22, CREAM, ga * g, mono=True)
        if .55 <= u < .85:
            e = einout(seg(u, .55, .85))
            fw = tw(tok, 32, 500)
            x = lerp(360 - fw, ANS_X[k_now][0], e)
            y = lerp(BAR_Y0, AY, e) - math.sin(e * math.pi) * 50
            glow(c, x + fw / 2, y, 50, ORANGE, .3)
            T(c, tok, x, y, lerp(32, 40, e), ORANGE, 1, weight=500)
    la = ease(seg(t, c1 - .6, c1))
    if la > .004:
        if k_now is not None:
            act = 0 if u < .35 else 1 if u < .55 else 2 if u < .85 else 3
        elif t >= c3:
            act = int(((t - c3) / .22) % 4)
        else:
            act = -1
        for i, name in enumerate(LOOP):
            y = 400 + i * 110
            on = i == act
            rrect(c, LX - 150, y - 28, 300, 56, 28, mix(INK, ORANGE, .35 if on else 0), la, ORANGE if on else INK2, la, 2)
            T(c, name, LX, y, 24, CREAM, la, weight=500 if on else 400, align='c')
            if i < 3:
                arrow(c, LX, y + 30, LX, y + 78, GREY, la * .7, 2, 9)
        poly(c, [(LX + 152, 730), (LX + 200, 730), (LX + 200, 400), (LX + 160, 400)], GREY, la * .7, 2)
        head(c, LX + 154, 400, math.pi, 10, GREY, la * .7)
    sa = ease(seg(t, c3 + .1, c3 + .6))
    if sa > .004:
        T(c, '流式输出 = 这个循环在实时运行', 200, 420, 22, GREY, sa)
        rrect(c, 200, 460, 820, 150, 22, INK, .95 * sa, INK2, sa)
        spark(c, 244, 506, 13, t, sa)
        T(c, 'Claude', 268, 506, 22, GREY, sa, weight=500)
        n = int(((t - c3) % 3.0) / .2)
        txt = ''.join(s[0] for s in STEPS[:min(n, len(STEPS))])
        w = T(c, txt, 232, 562, 34, CREAM, sa)
        if (t * 2) % 1 < .6:
            line(c, 238 + w, 543, 238 + w, 581, ORANGE, sa, 3)


# =================================================================
# 场景 6：训练
# =================================================================
CORPUS = ['床前明月光，疑是地上霜。', 'The cat sat on the mat.', 'def fib(n): return n if n < 2 else fib(n-1) + fib(n-2)',
          '光在真空中的速度约为每秒 30 万公里', 'E = mc^2', '人工智能是计算机科学的一个分支',
          'SELECT name FROM users WHERE age > 18;', 'To be, or not to be, that is the question.',
          '水在一个标准大气压下 100 度沸腾', 'for i in range(10): print(i)', '天下大事，必作于细。',
          'Photosynthesis converts light into chemical energy.', '<div class="note">Hello</div>',
          '三角形内角和为 180 度', 'git commit -m "fix: typo"', '学而时习之，不亦说乎？']
_r6 = np.random.default_rng(11)
GNOISE = _r6.uniform(0, 1, (14, 14))
GPAT = np.array([[.5 + .5 * math.sin(i * .62) * math.cos(j * .48) for j in range(14)] for i in range(14)])
FLOW = _r6.uniform(0, 1, (40, 3))


def s_train(c, t, sc, cu):
    c1, c2, c3, c4 = cu.at(1), cu.at(2), cu.at(3), cu.at(4)
    pre_a = 1 - ease(seg(t, c3 - .3, c3 + .2))
    if pre_a > .004:
        with layer(c, pre_a):
            chip(c, '预训练 · Pretraining', 960, 165, 26, CREAM, INK, 1, ORANGE, .8, ease(seg(t, c1, c1 + .5)), weight=600)
            prog = einout(seg(t, c2 + .3, c3 - .5))
            pa = ease(seg(t, c2, c2 + .6))
            if pa > .004:
                rrect(c, 150, 280, 460, 400, 18, INK, .9 * pa, INK2, pa)
                c.save()
                c.clipRect(skia.Rect.MakeXYWH(150, 282, 460, 396))
                off = (t * 26) % 30
                base = int(t * 26 // 30)
                for r in range(-1, 15):
                    s = CORPUS[(base + r) % len(CORPUS)]
                    T(c, s, 172, 300 + r * 30 - off + 14, 18, CREAM if r % 3 else GREY, pa * .8, mono=bool(re.match(r'[A-Za-z<]', s)))
                c.restore()
                for px, py, ph in FLOW:
                    u = (t * .55 + ph) % 1
                    x = lerp(612, 776, u); y = lerp(300 + py * 360, 310 + px * 340, u)
                    c.drawCircle(x, y, 3, P(PASTELS[int(ph * 6) % 6], pa * prog ** .3 * math.sin(u * math.pi) * .9))
            ga = ease(seg(t, .3, 1.0))
            gx, gy = 778, 300
            for i in range(14):
                for j in range(14):
                    v = lerp(GNOISE[i, j] * (.6 + .4 * math.sin(t * 3 + i * 7 + j * 3)), GPAT[i, j], prog)
                    rrect(c, gx + j * 26, gy + i * 26, 22, 22, 4, mix(mix(INK2, BLUE, v), ORANGE, max(0, v - .6) * 1.5), ga * (.5 + .5 * v))
            T(c, '参数（示意）', 960, 715, 22, GREY, ga, align='c')
            if pa > .004:
                T(c, '海量文本', 380, 715, 22, GREY, pa, align='c')
                x0, y0, x1, y1 = 1300, 300, 1760, 660
                line(c, x0, y1, x1, y1, CREAM, .3 * pa, 2); line(c, x0, y0, x0, y1, CREAM, .3 * pa, 2)
                T(c, '误差', x0 + 12, y0 + 14, 20, GREY, pa)
                T(c, '训练步数 →', x1, y1 + 26, 18, GREY, pa, align='r')
                pts = []
                for k in range(int(prog * 120) + 1):
                    s = k / 120
                    L = .1 + .85 * math.exp(-4.2 * s) + .045 * (1 - s) * math.sin(k * 1.7) * math.sin(k * .37)
                    pts.append((lerp(x0 + 6, x1 - 6, s), y1 - L * (y1 - y0 - 20)))
                poly(c, pts, ORANGE, pa, 3)
                if pts:
                    c.drawCircle(*pts[-1], 6, P(ORANGE, pa))
                T(c, '误差逐步下降', 1530, 715, 22, GREY, pa, align='c')
    pb = ease(seg(t, c3 - .1, c3 + .5))
    if pb > .004:
        with layer(c, pb):
            chip(c, '后训练 · Post-training', 960, 165, 26, CREAM, INK, 1, ORANGE, .8, 1, weight=600)
            rrect(c, 300, 270, 760, 70, 16, INK2, .9)
            T(c, '用户：帮我总结这份报告，并注明数据来源', 330, 305, 24, CREAM)
            for k, (lab, txt, ok, st) in enumerate([('A', '结论清楚，每条引用都能在原文里找到', True, c3 + .6),
                                                     ('B', '数字很漂亮，但有一个来源是编出来的', False, c3 + 1.1)]):
                a = ease(seg(t, st, st + .5))
                y = 380 + k * 125
                rrect(c, 300, y, 760, 100, 16, INK, .95 * a, INK2, a)
                T(c, lab, 340, y + 50, 30, GOLD, a, weight=600, mono=True)
                T(c, txt, 390, y + 50, 24, CREAM, a)
                m = ease(seg(t, c3 + 2.2 + k * .4, c3 + 2.6 + k * .4))
                if ok:
                    c.drawCircle(1010, y + 50, 26, P(GREEN, .25 * m)); check(c, 1010, y + 50, 26, GREEN, m)
                else:
                    c.drawCircle(1010, y + 50, 26, P(RED, .2 * m)); cross(c, 1010, y + 50, 24, RED, m)
            fa = ease(seg(t, cu.w(3, '人类反馈') - .2, cu.w(3, '人类反馈') + .3))
            T(c, '偏好反馈：更像 A，少像 B  →  调整参数', 300, 660, 22, ORANGE, fa, weight=500)
            ka = ease(seg(t, cu.w(3, '宪法') - .4, cu.w(3, '宪法') + .2))
            rrect(c, 1180, 270, 470, 430, 20, INK, .95 * ka, INK2, ka)
            T(c, '行为原则', 1215, 320, 30, CREAM, ka, weight=600)
            T(c, '人类反馈 + Claude 的宪法', 1215, 358, 20, GREY, ka)
            for k, (name, desc, hue) in enumerate([('有帮助', '真正解决对方的问题', BLUE), ('诚实', '不编造，不确定时说明', GREEN),
                                                    ('避免伤害', '不协助危险的请求', LAV)]):
                st = cu.w(3, ['有帮助', '诚实', '避免'][k]) - .15
                on = ease(seg(t, st, st + .35))
                y = 440 + k * 88
                glow(c, 1236, y, 40, hue, .4 * on)
                c.drawCircle(1236, y, 9, P(mix(GREY, hue, on), ka))
                T(c, name, 1262, y - 2, 26, mix(GREY, CREAM, on), ka, weight=600)
                T(c, desc, 1262, y + 32, 20, GREY, ka * (.4 + .6 * on))
            da = ease(seg(t, c4, c4 + .5))
            if da > .004:
                rrect(c, 776, 762, 32, 30, 5, None, 0, GOLD, da, 2.5)
                line(c, 776, 772, 808, 772, GOLD, da, 2.5)
                T(c, '知识截止 · 2026 年 6 月', 824, 777, 28, GOLD, da, weight=600)


# =================================================================
# 场景 7：自适应思考
# =================================================================
TREE_X = [240, 505, 770, 1035, 1300]
NODES = [{'d': 0, 'p': -1}]
_front = [0]
for _d, _b in enumerate([3, 2, 2, 1], 1):
    _new = []
    for _p in _front:
        for _ in range(_b):
            NODES.append({'d': _d, 'p': _p}); _new.append(len(NODES) - 1)
    _front = _new
for _i, _y in zip(_front, np.linspace(280, 800, len(_front))):
    NODES[_i]['y'] = float(_y)
for _d in range(3, -1, -1):
    for _i, _n in enumerate(NODES):
        if _n['d'] == _d:
            _ch = [m['y'] for m in NODES if m['p'] == _i]
            _n['y'] = sum(_ch) / len(_ch)
for _n in NODES:
    _n['x'] = TREE_X[_n['d']]
NODE_LABELS = {1: ['已知条件', '目标', '约束'], 2: ['思路 A', '思路 B', '思路 C', '反例', '思路 D', '边界情况']}
COL_HEAD = ['', '拆解问题', '尝试思路', '检查结果', '再检查']
EFFORTS = ['low', 'medium', 'high', 'xhigh', 'max']
EFFORT_D = [.35, 3.0, 3.35, 3.7, 4.0]
ROOT_Y = NODES[0]['y']
ANS_XY = (1530, ROOT_Y)
SLX = 1730


def level_to_D(l):
    i = int(clamp(math.floor(l), 0, 3))
    return lerp(EFFORT_D[i], EFFORT_D[i + 1], l - i)


def s_think(c, t, sc, cu):
    c2 = cu.w(2, 'effort') - .5
    e_eff, e_low, e_max, e_def = cu.w(2, 'effort'), cu.w(2, 'low'), cu.w(2, 'max'), cu.w(2, '默认')
    e_simple, e_hard, e_high, e_deep = cu.w(3, '简单'), cu.w(3, '越难'), cu.w(3, '越高'), cu.w(3, '越深')
    keys = [(e_eff + .3, 1), (e_low - .4, 1), (e_low + .1, 0), (max(e_low + .35, e_max - .25), 0), (e_max + .45, 4),
            (e_def - .4, 4), (e_def + .3, 1), (e_simple - .2, 1), (e_simple + .5, 0), (e_hard - .5, 0),
            (e_hard + .2, 2), (e_high + .2, 3), (e_deep - .1, 4)]
    lv = keys[-1][1] if t > keys[-1][0] else keys[0][1]
    for (ta, la), (tb, lb) in zip(keys, keys[1:]):
        if ta <= t <= tb:
            lv = lerp(la, lb, einout((t - ta) / (tb - ta)))
            break
    if t < e_eff + .3:
        anchors = [(cu.w(1, '拆解') - .5, 0), (cu.w(1, '尝试') - .3, 1), (cu.w(1, '检查') - .3, 2), (cu.w(1, '检查') + .8, 3)]
        D = 0.0
        for (ta, da), (tb, db) in zip(anchors, anchors[1:]):
            if t >= ta:
                D = lerp(da, db, eout(seg(t, ta, tb)))
        D = lerp(D, level_to_D(1), seg(t, e_eff - .3, e_eff + .3))
    else:
        D = level_to_D(lv)
    ha = ease(seg(t, .6, 1.2))
    chip(c, '自适应思考 · 始终开启', 960, 160, 26, CREAM, INK, 1, GREEN, .8, ha, weight=600, padx=40)
    c.drawCircle(960 - tw('自适应思考 · 始终开启', 26, 600) / 2 - 18, 160, 6, P(GREEN, ha * (.6 + .4 * math.sin(t * 4))))
    for d in range(1, 5):
        T(c, COL_HEAD[d], TREE_X[d], 232, 22, GREY, ha * ease(clamp(D - (d - 1)) * 2), align='c')
    tips = {}
    for i, n in enumerate(NODES):
        if n['d'] == 0:
            tips[i] = (n['x'], n['y'], 1.0)
            continue
        frac = clamp(D - (n['d'] - 1))
        if frac <= 0:
            continue
        p = NODES[n['p']]
        dx = n['x'] - p['x']
        p0, p1, p2, p3 = (p['x'], p['y']), (p['x'] + dx * .5, p['y']), (n['x'] - dx * .5, n['y']), (n['x'], n['y'])
        pts = bez_pts(p0, p1, p2, p3, frac, 18)
        poly(c, pts, LAV, .55, 2)
        tips[i] = (pts[-1][0], pts[-1][1], frac)
    for i, (x, y, frac) in tips.items():
        d = NODES[i]['d']
        wgt = (1 - clamp(D)) if d == 0 else clamp(D - (d - 1)) * (1 - clamp(D - d))
        if wgt > .01 and t > 1.0:
            dx = ANS_XY[0] - x
            pts = bez_pts((x, y), (x + dx * .5, y), (ANS_XY[0] - dx * .5, ANS_XY[1]), ANS_XY, 1, 20)
            poly(c, pts, ORANGE, .5 * wgt * (1.6 if d == 0 else 1), 2 if d else 3)
    for i, (x, y, frac) in tips.items():
        d = NODES[i]['d']
        if d == 0 or frac < 1:
            continue
        labs = NODE_LABELS.get(d)
        if labs:
            k = [j for j, m in enumerate(NODES) if m['d'] == d].index(i)
            chip(c, labs[k], x, y, 18, CREAM, mix(BG, LAV, .28), 1, LAV, .7, 1, weight=500)
        else:
            c.drawCircle(x, y, 6, P(LAV, .9))
    chip(c, '问题', NODES[0]['x'], ROOT_Y, 24, CREAM, INK2, 1, CREAM, .5, ease(seg(t, .3, .8)), weight=600)
    chip(c, '回答', ANS_XY[0], ANS_XY[1], 26, BG, ORANGE, 1, None, 0, ease(seg(t, .8, 1.3)), weight=600)
    amount = int(round(300 * 3 ** D, -1))
    T(c, f'思考量 ≈ {amount:,} token（示意）', 240, 872, 22, GREY, ease(seg(t, c2, c2 + .6)), mono=True)
    T(c, '简单问题：直接回答', ANS_XY[0], ANS_XY[1] + 64, 22, GREY, clamp((1.1 - D) * 2), align='c')
    T(c, '难题：想得更久、更深', ANS_XY[0], ANS_XY[1] + 64, 22, ORANGE, clamp((D - 3.6) * 3), weight=500, align='c')
    sa = ease(seg(t, c2, c2 + .6))
    if sa > .004:
        y_of = lambda l: 760 - l * 110
        T(c, 'effort', SLX, 290, 22, GREY, sa, mono=True, align='c')
        line(c, SLX, y_of(0), SLX, y_of(4), CREAM, .25 * sa, 4)
        line(c, SLX, y_of(0), SLX, y_of(lv), ORANGE, .8 * sa, 4)
        for k, name in enumerate(EFFORTS):
            near = clamp(1 - abs(lv - k))
            c.drawCircle(SLX, y_of(k), 6, P(CREAM, .4 * sa))
            T(c, name, SLX + 28, y_of(k), 22, mix(GREY, ORANGE, near), sa * ease(seg(t, c2 + .2 + k * .12, c2 + .5 + k * .12)),
              weight=600 if near > .5 else 400, mono=True)
        T(c, '默认', SLX - 24, y_of(1), 18, GREY, sa, align='r')
        ky = y_of(lv)
        glow(c, SLX, ky, 40, ORANGE, .4 * sa)
        c.drawCircle(SLX, ky, 13, P(ORANGE, sa))
        c.drawCircle(SLX, ky, 5, P(BG, sa))


# =================================================================
# 场景 8：上下文
# =================================================================
GC, GR, GPI = 160, 30, 8
GX0, GY0 = 320, 420
_r8 = np.random.default_rng(5)
GALPHA = _r8.uniform(.7, 1.0, (GC, GR))


def s_context(c, t, sc, cu):
    c1 = cu.at(1)
    ca = ease(seg(t, .3, .8))
    T(c, '一次可读入的上下文', 960, 250, 24, GREY, ca, align='c')
    e_m, e_nov, e_code = cu.w(0, '一百万'), cu.w(0, '长篇小说'), cu.w(0, '代码库')
    n = int(1_000_000 * eout(seg(t, e_m - .9, e_m + .9)))
    T(c, f'{n:,} token', 960, 330, 76, CREAM, ca, weight=600, align='c')
    rrect(c, GX0 - 10, GY0 - 10, GC * GPI + 18, GR * GPI + 18, 10, None, 0, CREAM, .3 * ca, 2)
    nov = int(clamp(seg(t, e_nov - 1.6, e_nov + .5)) * GC * .35)
    code = int(eout(seg(t, e_code - .9, e_code + .6)) * GC * .45)
    for i in range(GC):
        if i < code:
            hue, a = BLUE, .85
        elif i < nov:
            hue, a = CREAM, .75
        else:
            hue, a = CREAM, .07
        for j in range(GR):
            c.drawRect(skia.Rect.MakeXYWH(GX0 + i * GPI, GY0 + j * GPI, 6, 6), P(hue, ca * a * GALPHA[i, j]))
    nla = ease(seg(t, e_nov - .3, e_nov + .2)) * (1 - ease(seg(t, e_code - 1.0, e_code - .6)))
    T(c, '一整本长篇小说', GX0 + GC * GPI * .175, GY0 + GR * GPI + 40, 24, CREAM, nla, weight=500, align='c')
    T(c, '或者：一个中型代码库', GX0 + GC * GPI * .225, GY0 + GR * GPI + 40, 24, BLUE, ease(seg(t, e_code - .8, e_code - .3)), weight=500, align='c')
    oa = ease(seg(t, c1, c1 + .4))
    if oa > .004:
        y = 770
        T(c, '单次输出', GX0, y - 38, 22, GREY, oa)
        rrect(c, GX0, y, GC * GPI, 24, 6, None, 0, CREAM, .25 * oa, 2)
        fw = GC * GPI * .128 * eout(seg(t, c1 + .3, c1 + 1.3))
        rrect(c, GX0, y, max(1, fw), 24, 6, ORANGE, oa)
        T(c, '≤ 128K token', GX0 + fw + 20, y + 12, 26, ORANGE, oa * ease(seg(t, c1 + 1.0, c1 + 1.4)), weight=600)
        T(c, '约为上下文的 1/8', GX0 + GC * GPI, y + 12, 20, GREY, oa * ease(seg(t, c1 + 1.4, c1 + 1.9)), align='r')


# =================================================================
# 场景 9：智能体循环
# =================================================================
AGC, AGR = (640, 560), 230
AG_NODES = [('思考', -90, LAV), ('调用工具', 30, BLUE), ('观察结果', 150, GREEN)]
LOG = [('思考', '先看看现在的渲染结果', LAV), ('工具', 'read_file  render.py', BLUE),
       ('观察', f'{len(SRC_LINES):,} 行，{len(SCENES)} 个场景', GREEN), ('工具', 'run  render.py still 98', BLUE),
       ('观察', '已输出 frame_98.png', GREEN), ('思考', '字幕和图表重叠了', LAV),
       ('工具', 'edit  render.py  图表上移 40px', BLUE), ('工具', 'run  render.py still 98', BLUE),
       ('观察', '不再重叠', GREEN), ('工具', 'web_search  Opus 5.5 effort', BLUE),
       ('观察', 'low · medium · high · xhigh · max', GREEN), ('思考', '事实核对完毕，开始完整渲染', LAV),
       ('工具', 'run  build.py', BLUE), ('观察', '渲染完成 ✓', GREEN)]
TOOLS = [('文件', -7), ('终端', 15), ('搜索', 37), ('网页', 59)]


def tool_icon(c, kind, x, y, a):
    rrect(c, x - 30, y - 30, 60, 60, 14, INK, .95 * a, BLUE, a, 2)
    if kind == '文件':
        poly(c, [(x - 12, y - 16), (x + 6, y - 16), (x + 13, y - 9), (x + 13, y + 16), (x - 12, y + 16)], CREAM, a, 2, close=True)
        line(c, x - 6, y - 2, x + 7, y - 2, CREAM, a, 2); line(c, x - 6, y + 6, x + 7, y + 6, CREAM, a, 2)
    elif kind == '终端':
        poly(c, [(x - 12, y - 8), (x - 4, y), (x - 12, y + 8)], CREAM, a, 2.5)
        line(c, x, y + 9, x + 12, y + 9, CREAM, a, 2.5)
    elif kind == '搜索':
        c.drawCircle(x - 3, y - 3, 10, P(CREAM, a, 2.5)); line(c, x + 5, y + 5, x + 13, y + 13, CREAM, a, 3)
    else:
        c.drawCircle(x, y, 13, P(CREAM, a, 2))
        c.drawOval(skia.Rect.MakeXYWH(x - 6, y - 13, 12, 26), P(CREAM, a, 1.6))
        line(c, x - 13, y, x + 13, y, CREAM, a, 1.6)
    T(c, kind, x, y + 46, 18, GREY, a, align='c')


def s_agent(c, t, sc, cu):
    c2 = cu.at(2)
    na = ease(seg(t, .3, .9))
    cx, cy = AGC
    period = 3.3
    # 彗星经过节点的时刻，对齐旁白里“思考 / 调用工具 / 观察结果 / 再思考”
    kf = [(cu.w(1, '思考') - 2.6, -90 - 360), (cu.w(1, '思考'), -90), (cu.w(1, '调用工具'), 30),
          (cu.w(1, '观察结果'), 150), (cu.w(1, '再思考', ), 270)]
    start = kf[0][0]
    if t <= kf[-1][0]:
        deg = kf[0][1]
        for (ta, da), (tb, db) in zip(kf, kf[1:]):
            if t >= ta:
                deg = lerp(da, db, clamp((t - ta) / (tb - ta)))
    else:
        deg = 270 + (t - kf[-1][0]) / period * 360
    ang = math.radians(deg)
    for k, (name, deg, hue) in enumerate(AG_NODES):
        a0 = math.radians(deg) + .32
        a1 = math.radians(AG_NODES[(k + 1) % 3][1] + (360 if k == 2 else 0)) - .32
        pts = [(cx + AGR * math.cos(lerp(a0, a1, u / 30)), cy + AGR * math.sin(lerp(a0, a1, u / 30))) for u in range(31)]
        poly(c, pts, CREAM, .3 * na, 2.5)
        head(c, *pts[-1], a1 + math.pi / 2, 12, CREAM, .3 * na)
    if t > start:
        for k in range(14):
            aa = ang - k * .045
            c.drawCircle(cx + AGR * math.cos(aa), cy + AGR * math.sin(aa), 8 - k * .45, P(ORANGE, na * (1 - k / 14)))
        glow(c, cx + AGR * math.cos(ang), cy + AGR * math.sin(ang), 60, ORANGE, .4 * na)
    for name, deg, hue in AG_NODES:
        r = math.radians(deg)
        x, y = cx + AGR * math.cos(r), cy + AGR * math.sin(r)
        d = abs((ang - r + math.pi) % (2 * math.pi) - math.pi) if t > start else 9
        lit = clamp(1 - d / .7)
        glow(c, x, y, 110, hue, .35 * lit * na)
        w = tw(name, 28, 600) + 52
        rrect(c, x - w / 2, y - 32, w, 64, 32, mix(INK, hue, .2 + .35 * lit), na, hue, na, 2.5)
        T(c, name, x, y, 28, CREAM, na, weight=600, align='c')
    T(c, '循环', cx, cy, 30, GREY, na * .8, align='c')
    for k, (kind, deg) in enumerate(TOOLS):
        r = math.radians(deg)
        st = cu.w(2, ['读文件', '跑命令', '查网页', '查网页'][k]) - .2 + (.25 if k == 3 else 0)
        a = ease(seg(t, st, st + .4))
        tool_icon(c, kind, cx + 370 * math.cos(r), cy + 370 * math.sin(r) - 20, a)
    pa = ease(seg(t, .8, 1.3))
    px, py, pw, ph = 1130, 300, 650, 430
    rrect(c, px, py, pw, ph, 18, 0x0D0C0B, .95 * pa, INK2, pa)
    for k, hh in enumerate([RED, GOLD, GREEN]):
        c.drawCircle(px + 26 + k * 22, py + 26, 6, P(hh, .8 * pa))
    T(c, 'agent.log', px + pw / 2, py + 26, 18, GREY, pa, mono=True, align='c')
    iv = min(1.0, (sc['dur'] - 3.0) / len(LOG))
    n = int(clamp((t - 1.4) / iv + 1, 0, len(LOG)))
    rows = 12
    first = max(0, n - rows)
    for r, k in enumerate(range(first, n)):
        tag, txt, hue = LOG[k]
        y = py + 74 + r * 29
        a = pa * ease(seg(t, 1.4 + (k - 1) * iv, 1.4 + (k - 1) * iv + .2)) if k == n - 1 else pa
        T(c, tag, px + 26, y, 20, hue, a, weight=600)
        T(c, txt, px + 90, y, 19, CREAM if tag != '思考' else LAV, a, mono=True)
    T(c, '* 按本片实际制作流程整理的示意日志', px, py + ph + 26, 16, DIM, pa)


# =================================================================
# 场景 10：这部短片
# =================================================================
HL = re.compile(r"(?P<com>#.*$)|(?P<str>'[^']*'|\"[^\"]*\")|(?P<num>\b\d+(?:\.\d+)?\b)"
                r"|(?P<kw>\b(?:def|for|in|if|else|elif|return|with|not|and|or|import|from|while|None|True|False|lambda|class)\b)"
                r"|(?P<fn>\b[A-Za-z_]\w*(?=\())")
HL_COL = {'com': GREY, 'str': GREEN, 'num': GOLD, 'kw': ORANGE, 'fn': BLUE}


@lru_cache(maxsize=512)
def hl(s):
    out, pos = [], 0
    for m in HL.finditer(s):
        if m.start() > pos:
            out.append((s[pos:m.start()], CREAM))
        out.append((m.group(), HL_COL[m.lastgroup]))
        pos = m.end()
    if pos < len(s):
        out.append((s[pos:], CREAM))
    return tuple(out)


_CODE_START = next(i for i, s in enumerate(SRC_LINES) if s.startswith('def render_frame'))
CODE = SRC_LINES[_CODE_START:_CODE_START + 46]
THUMBS = [('tokenize', 9.5, '01 切分'), ('embed', 11.0, '02 嵌入'), ('attention', 9.6, '03 注意力'),
          ('layers', 13.5, '04 层层堆叠'), ('predict', 13.5, '05 逐个生成'), ('think', 24.6, '07 自适应思考')]
_THUMB = {}


def scene_thumb(sid, lt):
    if sid not in _THUMB:
        s = skia.Surface(W, H)
        tc = s.getCanvas()
        sc = next(x for x in SCENES if x['id'] == sid)
        background(tc, sc['start'] + lt)
        SCENE_FUNCS[sid](tc, lt, sc, CUES[sid])
        _THUMB[sid] = s.makeImageSnapshot()
    return _THUMB[sid]


PIPE = ['写代码', '渲染', '截图检查', '修改', '再渲染']


def s_meta(c, t, sc, cu):
    c1, c2, c3 = cu.at(1), cu.at(2), cu.at(3)
    dimr = 1 - .65 * ease(seg(t, c3, c3 + .5))
    with layer(c, dimr):
        pa = ease(seg(t, .2, .7))
        px, py, pw, ph = 110, 150, 820, 610
        rrect(c, px, py, pw, ph, 18, 0x0D0C0B, .96 * pa, INK2, pa)
        for k, hh in enumerate([RED, GOLD, GREEN]):
            c.drawCircle(px + 26 + k * 22, py + 26, 6, P(hh, .8 * pa))
        T(c, 'render.py  ·  本片的渲染代码（实时截取）', px + pw / 2, py + 26, 18, GREY, pa, mono=True, align='c')
        c.save()
        c.clipRect(skia.Rect.MakeXYWH(px + 2, py + 52, pw - 4, ph - 56))
        scroll = max(0, t - 3.4) * 16
        reveal = clamp((t - .6) / 2.4) * 20
        for i, s in enumerate(CODE):
            y = py + 78 + i * 27 - scroll
            if y < py + 40 or y > py + ph + 20 or i > reveal + (scroll / 27):
                continue
            T(c, f'{_CODE_START + i + 1:>4}', px + 18, y, 16, DIM, pa, mono=True)
            x = px + 74
            for part, hue in hl(s):
                x += T(c, part, x, y, 17, hue, pa, mono=True)
        c.restore()
        for k, (sid, lt, label) in enumerate(THUMBS):
            a = ease(seg(t, .8 + k * .22, 1.3 + k * .22))
            if a > .004 and t > cu.w(1, '每一帧') - .2:
                glow(c, 990 + (k % 3) * 294 + 135, 170 + (k // 3) * 176 + 76, 170, ORANGE,
                     .22 * math.exp(-((t - cu.w(1, '每一帧') - k * .12) / .25) ** 2))
            if a <= .004:
                continue
            col_, row = k % 3, k // 3
            x, y, w, h = 990 + col_ * 294, 170 + row * 176, 270, 152
            z = 1 + .04 * (t - .8 - k * .22) / sc['dur']
            img = scene_thumb(sid, lt)
            c.save()
            c.clipRRect(skia.RRect.MakeRectXY(skia.Rect.MakeXYWH(x, y, w, h), 10, 10), skia.ClipOp.kIntersect, True)
            with layer(c, a):
                c.drawImageRect(img, skia.Rect.MakeXYWH(x - w * (z - 1) / 2, y - h * (z - 1) / 2, w * z, h * z),
                                skia.SamplingOptions(skia.FilterMode.kLinear, skia.MipmapMode.kNone))
                rrect(c, x + 8, y + h - 32, tw(label, 14, 500) + 16, 24, 6, 0x000000, .6)
                T(c, label, x + 16, y + h - 20, 14, CREAM, 1, weight=500)
            c.restore()
            rrect(c, x, y, w, h, 10, None, 0, ORANGE, .6 * a, 1.5)
        T(c, '0 张素材图  ·  0 次视频模型调用', 990, 604, 22, ORANGE, ease(seg(t, cu.w(1, '素材图') - .3, cu.w(1, '素材图') + .2)), weight=500)
        T(c, '每一帧都由代码计算', 990, 562, 26, CREAM, ease(seg(t, cu.w(1, '每一帧') - .3, cu.w(1, '每一帧') + .2)), weight=600)
        T(c, '配乐：NumPy 合成    旁白：微软 Yunxi 语音合成', 990, 642, 18, GREY, ease(seg(t, cu.w(1, '配乐') - .3, cu.w(1, '配乐') + .2)))
    pa = ease(seg(t, c2, c2 + .4))
    if pa > .004:
        ws = [tw(s, 24, 600) + 48 for s in PIPE]
        gap = 70
        x = 960 - (sum(ws) + gap * (len(ws) - 1)) / 2
        y = 832
        centers = []
        glow_all = ease(seg(t, c3, c3 + .5))
        sts = [cu.w(2, '写代码'), cu.w(2, '渲染'), cu.w(2, '截图检查'), cu.w(2, '修改'), cu.w(2, '渲染', nth=1) - .15]
        act = max([k for k, s_ in enumerate(sts) if t >= s_ - .15] or [-1])
        for k, (s, w) in enumerate(zip(PIPE, ws)):
            st = sts[k] - .15
            on = ease(seg(t, st, st + .3))
            cxk = x + w / 2
            centers.append(cxk)
            if glow_all > 0:
                glow(c, cxk, y, 90, ORANGE, .3 * glow_all)
            rrect(c, x, y - 28, w, 56, 28, mix(INK, ORANGE, .4 * max(on * (1 if k == act else .4), glow_all)), pa, ORANGE if on > .5 else INK2, pa, 2)
            T(c, s, cxk, y, 24, CREAM, pa * (.5 + .5 * on), weight=600, align='c')
            if k < len(PIPE) - 1:
                arrow(c, x + w + 12, y, x + w + gap - 12, y, GREY, pa * .8, 2, 10)
            x += w + gap
        la = ease(seg(t, sts[4] + .4, sts[4] + .9))
        if la > .004:
            x1, x2 = centers[4], centers[2]
            pts = bez_pts((x1, y + 30), (x1, y + 75), (x2, y + 75), (x2, y + 30), la, 30)
            poly(c, pts, ORANGE, .8, 2.5)
            if la >= 1:
                head(c, x2, y + 31, -math.pi / 2, 11, ORANGE, .8)
            T(c, '反复迭代', (x1 + x2) / 2, y + 86, 18, ORANGE, la, align='c')


# =================================================================
# 场景 11：片尾
# =================================================================
OUTRO_CHIPS = ['2026.09.22 发布', '1M token 上下文', '128K 输出上限', '自适应思考 · 5 档 effort']


def s_outro(c, t, sc, cu):
    spark(c, 960, 320, 48, t, ease(seg(t, .3, 1.0)))
    a = ease(seg(t, .6, 1.3))
    T(c, 'Claude Opus 5.5', 960, 455 + (1 - a) * 20, 88, CREAM, a, weight=600, align='c')
    T(c, '这部短片的每一帧，都由 Opus 5.5 编写的代码渲染', 960, 540, 28, CREAM, ease(seg(t, 1.2, 1.8)), align='c')
    ws = [tw(s, 22, 500) + 36 for s in OUTRO_CHIPS]
    x = 960 - (sum(ws) + 20 * (len(ws) - 1)) / 2
    for k, (s, w) in enumerate(zip(OUTRO_CHIPS, ws)):
        chip(c, s, x + w / 2, 628, 22, CREAM, INK, .95, ORANGE, .6, ease(seg(t, 1.8 + k * .15, 2.3 + k * .15)), weight=500, w=w)
        x += w + 20
    sa = ease(seg(t, 2.6, 3.2))
    T(c, '资料来源：Anthropic《Introducing Claude Opus 5.5》、Claude 平台文档（模型概览、effort）、Opus 5.5 System Card', 960, 740, 18, GREY, sa, align='c')
    T(c, '片中 Transformer 结构、切分编号与概率数值均为通用原理示意；Opus 5.5 的层数与参数量未公开', 960, 772, 18, DIM, sa, align='c')


SCENE_FUNCS = {'intro': s_intro, 'tokenize': s_tokenize, 'embed': s_embed, 'attention': s_attention,
               'layers': s_layers, 'predict': s_predict, 'train': s_train, 'think': s_think,
               'context': s_context, 'agent': s_agent, 'meta': s_meta, 'outro': s_outro}


def render_frame(c, t):
    background(c, t)
    last = len(SCENES) - 1
    for i, sc in enumerate(SCENES):
        tt = t - sc['start']
        if not (0 <= tt < sc['dur']):
            continue
        a = 1.0
        if i > 0:
            a *= ease(seg(tt, 0, OVERLAP))
        if i < last:
            a *= 1 - ease(seg(tt, sc['dur'] - OVERLAP, sc['dur']))
        if a <= .004:
            continue
        with layer(c, a):
            SCENE_FUNCS[sc['id']](c, tt, sc, CUES[sc['id']])
    draw_hud(c, t)
    draw_subs(c, t)
    fade = seg(t, 0, .8) * (1 - seg(t, TOTAL - 1.5, TOTAL))
    if fade < 1:
        c.drawRect(skia.Rect.MakeWH(W, H), P(0x000000, 1 - fade))


def main():
    mode = sys.argv[1]
    if mode == 'still':
        s = skia.Surface(W, H)
        render_frame(s.getCanvas(), float(sys.argv[2]))
        s.makeImageSnapshot().save(sys.argv[3], skia.kPNG)
        return
    f0, f1, out = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
    buf = np.zeros((H, W, 4), np.uint8)
    surf = skia.Surface(buf)
    canvas = surf.getCanvas()
    cmd = ['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgba', '-s', f'{W}x{H}', '-r', str(FPS),
           '-i', '-', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p',
           '-c:v', 'libx264', '-preset', 'medium', '-crf', '18', '-threads', '2', '-g', str(FPS * 2),
           '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', out]
    enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in range(f0, f1):
        render_frame(canvas, f / FPS)
        enc.stdin.write(buf.tobytes())
        if (f - f0) % 300 == 0:
            print(f'[{os.path.basename(out)}] {f - f0}/{f1 - f0}', file=sys.stderr, flush=True)
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit('ffmpeg 编码失败')


if __name__ == '__main__':
    main()
