# -*- coding: utf-8 -*-
"""封面：python cover.py  →  cover_3x4.png（1440×1920）、cover_4x3.png（1920×1440）"""
import math, os
import skia
import render as R
from render import T, chip, glow, poly, head, line, rrect, spark, bez_pts, mix, tw, P, col
from render import BG, INK, INK2, CREAM, GREY, DIM, ORANGE, BLUE, PASTELS

OUT = R.HERE
TOK = ['小猫', '跳', '上', '桌子', '，', '因为', '它']
WTS = [.58, .05, .03, .10, .02, .07]
STEPS = ['切分', '嵌入', '注意力', '逐个生成', '自适应思考', '智能体循环']


def cover_bg(c, w, h):
    c.clear(col(BG))
    glow(c, w * .55, h * .42, max(w, h) * .62, ORANGE, .12)
    glow(c, w * .2, h * .85, max(w, h) * .5, BLUE, .07)
    pts = [skia.Point(x, y) for x in range(24, w, 48) for y in range(24, h, 48)]
    c.drawPoints(skia.Canvas.kPoints_PointMode, pts, P(CREAM, .07, 2.6))
    vig = skia.GradientShader.MakeRadial(skia.Point(w / 2, h / 2), max(w, h) * .72,
                                         [col(0, 0), col(0, 0), col(0, .6)], [0.0, .5, 1.0])
    c.drawPaint(skia.Paint(Shader=vig))


def stack(c, cx, by, s, n=20, hot=13):
    sw, dx, dy, gap = 500 * s, 110 * s, -56 * s, 24 * s
    for k in range(n):
        y = by - k * gap
        b = math.exp(-((k - hot) / 1.3) ** 2)
        pts = [(cx - sw / 2, y), (cx + sw / 2, y), (cx + sw / 2 + dx, y + dy), (cx - sw / 2 + dx, y + dy)]
        poly(c, pts, mix(mix(INK, BLUE, .25 + .35 * k / n), ORANGE, b), .92, close=True)
        poly(c, pts, mix(CREAM, ORANGE, b), .3 + .6 * b, 1.6 * s + .4, close=True)
    glow(c, cx + dx / 2, by - hot * gap + dy / 2, 300 * s, ORANGE, .3)


def arcs(c, cx, y, size, hk=.38):
    ws = [tw(x, size, 500) + size * 1.2 for x in TOK]
    gap = size * .9
    x = cx - (sum(ws) + gap * (len(ws) - 1)) / 2
    xs = []
    for w in ws:
        xs.append(x + w / 2)
        x += w + gap
    qx, y0 = xs[-1], y - size * .95
    for k in range(5, -1, -1):
        wv = WTS[k]
        hgt = size * 2.2 + hk * abs(qx - xs[k])
        pts = bez_pts((qx, y0), (qx, y0 - hgt), (xs[k], y0 - hgt), (xs[k], y0), 1, 40)
        poly(c, pts, ORANGE, .25 + .75 * math.sqrt(wv / .58), size * .06 + size * .4 * wv)
        head(c, xs[k], y0 - 2, math.pi / 2, size * .3 + size * .25 * wv, ORANGE, .9)
    glow(c, xs[0], y, size * 3.2, ORANGE, .4)
    glow(c, qx, y, size * 2.6, ORANGE, .3)
    for i, tok in enumerate(TOK):
        hue = ORANGE if i in (0, 6) else GREY if tok == '，' else PASTELS[i % 6]
        w = ws[i]
        rrect(c, xs[i] - w / 2, y - size * .85, w, size * 1.7, size * .4, mix(BG, hue, .25), 1, hue, .9, 2.5 if i in (0, 6) else 2)
        T(c, tok, xs[i], y, size, CREAM, 1, weight=500, align='c')
    T(c, '58%', xs[0], y + size * 1.55, size * .75, ORANGE, 1, weight=600, mono=True, align='c')


def steps_row(c, items, cx, y, size, x0=None):
    ws = [tw(s, size, 500) + size * 1.5 for s in items]
    gap = size * .55
    x = (cx - (sum(ws) + gap * (len(ws) - 1)) / 2) if x0 is None else x0
    for k, (s, w) in enumerate(zip(items, ws)):
        chip(c, f'{s}', x + w / 2, y, size, CREAM, INK, .95, ORANGE if k in (2, 4) else INK2, 1, 1, weight=500, w=w)
        x += w + gap


def footer(c, x, y, size, align='c'):
    T(c, '每一帧都由 Opus 5.5 编写的代码渲染  ·  0 张素材图  ·  0 次视频模型调用', x, y, size, GREY, 1, align=align)


def cover_3x4():
    w, h = 1440, 1920
    s = skia.Surface(w, h)
    c = s.getCanvas()
    cover_bg(c, w, h)
    spark(c, 720, 180, 40, 1.2)
    chip(c, 'Vibe 知识大赏  ·  3 分钟看懂', 720, 300, 34, ORANGE, INK, .9, ORANGE, .7, 1, weight=600, padx=36)
    T(c, 'Claude Opus 5.5', 720, 430, 96, ORANGE, 1, weight=600, align='c')
    T(c, '到底是怎么', 720, 580, 150, CREAM, 1, weight=600, align='c')
    T(c, '“想”问题的？', 720, 750, 150, CREAM, 1, weight=600, align='c')
    T(c, '从一个 token，到一个能干活的智能体', 720, 880, 44, GREY, 1, align='c')
    arcs(c, 720, 1180, 36, hk=.2)
    stack(c, 665, 1655, 1.0, n=16, hot=11)
    steps_row(c, STEPS[:3], 720, 1745, 34)
    steps_row(c, STEPS[3:], 720, 1820, 34)
    footer(c, 720, 1890, 24)
    return s


def cover_4x3():
    w, h = 1920, 1440
    s = skia.Surface(w, h)
    c = s.getCanvas()
    cover_bg(c, w, h)
    x0 = 130
    chip(c, 'Vibe 知识大赏  ·  3 分钟看懂', x0 + tw('Vibe 知识大赏  ·  3 分钟看懂', 32, 600) / 2 + 34, 230, 32, ORANGE, INK, .9, ORANGE, .7, 1, weight=600, padx=34)
    T(c, 'Claude Opus 5.5', x0, 370, 92, ORANGE, 1, weight=600)
    T(c, '到底是怎么', x0, 520, 140, CREAM, 1, weight=600)
    T(c, '“想”问题的？', x0, 680, 140, CREAM, 1, weight=600)
    T(c, '从一个 token，到一个能干活的智能体', x0, 810, 42, GREY, 1)
    steps_row(c, STEPS[:3], 0, 950, 32, x0=x0)
    steps_row(c, STEPS[3:], 0, 1030, 32, x0=x0)
    T(c, '100 万 token 上下文  ·  5 档 effort  ·  自适应思考始终开启', x0, 1160, 30, CREAM, .8)
    footer(c, x0, 1330, 24, align='l')
    spark(c, 1780, 200, 30, 1.2)
    arcs(c, 1480, 520, 28, hk=.3)
    stack(c, 1430, 1190, .95, n=20, hot=13)
    T(c, '一层层算出来的“理解”', 1480, 1300, 26, GREY, 1, align='c')
    return s


if __name__ == '__main__':
    for name, fn in (('cover_3x4', cover_3x4), ('cover_4x3', cover_4x3)):
        surf = fn()
        img = surf.makeImageSnapshot()
        png = os.path.join(OUT, f'{name}.png')
        img.save(png, skia.kPNG)
        print(png, img.width(), img.height())
