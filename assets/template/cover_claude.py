# -*- coding: utf-8 -*-
"""006 封面 · 套用 claude_opus_5_5 的【生成机制】，图形换成 006 自己的物证。

沿用：Skia 逐帧 + cover_bg（点阵/光晕/暗角）+ spark + chip 步进 + 页脚 +
配色/尺寸（3:4 = 1440×1920 / 4:3 = 1920×1440）。
不照抄：原方案的 token 注意力弧 / 层叠卡片是讲 Claude 工作原理的专属图形，
006 讲「改完镜头怎么验收」，换成「切点前后两帧 + 基线同线」物证与「时间线三轨对齐」。
"""
import math, os, sys
import skia

HERE = os.path.dirname(os.path.abspath(__file__))
# 引擎目录：环境变量优先；默认取本工程自带的 engine/。
ENGINE = os.environ.get('INFOGRAPHIC_ENGINE') or os.path.join(HERE, 'engine')
sys.path.insert(0, ENGINE)
import render as R
from render import T, chip, glow, poly, line, rrect, spark, mix, tw, P, col
from render import BG, INK, INK2, CREAM, GREY, DIM, ORANGE, BLUE, RED, GREEN

OUT = os.path.join(HERE, '..', 'out')

# ---- 006 内容（v3.1）----
STEPS = ['切点抽两帧', '基线同线', '先出声', '动画绑词', '一镜一事', '下一期：像你']
KICKER = '做视频内容  ·  006 · 92s'
TITLE1 = '改一个镜头'
TITLE2 = '怎么知道好了？'
SUB = '一句验收，三步少返工'
FOOT = '切点抽两帧  ·  基线同线  ·  动画绑词  ·  一镜一事  ·  实测 91.8s'


def cover_bg(c, w, h):
    c.clear(col(BG))
    glow(c, w * .55, h * .42, max(w, h) * .62, ORANGE, .12)
    glow(c, w * .2, h * .85, max(w, h) * .5, BLUE, .07)
    pts = [skia.Point(x, y) for x in range(24, w, 48) for y in range(24, h, 48)]
    c.drawPoints(skia.Canvas.kPoints_PointMode, pts, P(CREAM, .07, 2.6))
    vig = skia.GradientShader.MakeRadial(skia.Point(w / 2, h / 2), max(w, h) * .72,
                                         [col(0, 0), col(0, 0), col(0, .6)], [0.0, .5, 1.0])
    c.drawPaint(skia.Paint(Shader=vig))


def cut_frames(c, cx, y, s=1.0):
    """006 核心物证：切点前后两帧并排 + 同一条基线，左帧跑 2px / 右帧对齐。"""
    fw, fh, gap = 300 * s, 190 * s, 46 * s
    left, right = cx - fw - gap / 2, cx + gap / 2
    for x, label in ((left, '上一帧'), (right, '下一帧')):
        rrect(c, x, y - fh / 2, fw, fh, 12 * s, fill=mix(BG, INK2, .7), falpha=.95,
              stroke=CREAM, salpha=.32, sw=2 * s)
        T(c, label, x + fw / 2, y - fh / 2 + 34 * s, 20 * s, GREY, 1, align='c')
    # 基线：两帧共用同一条水平虚线（判据的载体）
    line(c, left + 18 * s, y + 16 * s, right + fw - 18 * s, y + 16 * s,
         GREY, .7, 2 * s, dash=[9 * s, 7 * s])
    # 左帧条：跑到基线下方 2px
    lx = left + fw * .22
    line(c, lx, y + 44 * s, lx + fw * .56, y + 44 * s, RED, 1, 8 * s)
    T(c, '跑了 2px', lx + fw * .28, y + 78 * s, 24 * s, RED, 1, weight=600, align='c')
    # 右帧条：压在基线上
    rx = right + fw * .22
    line(c, rx, y + 16 * s, rx + fw * .56, y + 16 * s, ORANGE, 1, 8 * s)
    T(c, '对齐', rx + fw * .28, y + 52 * s, 24 * s, ORANGE, 1, weight=600, align='c')
    glow(c, left + fw / 2, y + 30 * s, 130 * s, RED, .16)
    glow(c, right + fw / 2, y + 16 * s, 150 * s, ORANGE, .24)
    T(c, '判据：基线在同一条线上', cx, y + fh / 2 + 54 * s, 26 * s, CREAM, .92, align='c')


def timeline(c, cx, y, s=1.0):
    """006 第二物证：配音 / 镜头 / 字幕三轨对齐，竖线绑同一句。"""
    labels = ['配音', '镜头', '字幕']
    cols = [ORANGE, GREY, GREY]
    rowh, gap = 62 * s, 34 * s
    x0, w = cx - 420 * s, 840 * s
    top = y - (rowh * 3 + gap * 2) / 2
    for k, (lab, cc) in enumerate(zip(labels, cols)):
        ry = top + k * (rowh + gap)
        T(c, lab, x0, ry + rowh / 2, 26 * s, cc, 1, weight=500)
        rrect(c, x0 + 120 * s, ry, w - 120 * s, rowh, 10 * s,
              fill=INK2, falpha=.75, stroke=cc, salpha=.4, sw=1.5 * s)
        for j in range(3):
            bx = x0 + 150 * s + j * 220 * s
            bw = tw('先出声，再排画', 21 * s, 500) + 18 * s
            rrect(c, bx, ry + 10 * s, bw, rowh - 20 * s, 6 * s,
                  fill=mix(BG, cc, .2), falpha=1, stroke=cc, salpha=.35, sw=1 * s)
            T(c, '先出声，再排画', bx + bw / 2, ry + rowh / 2, 21 * s, CREAM, .9, align='c')
    # 竖线：同一句话在三行里对齐（动画绑词不绑秒）
    vx = x0 + 150 * s + 220 * s - 8 * s
    line(c, vx, top - 26 * s, vx, top + rowh * 3 + gap * 2 + 20 * s,
         ORANGE, .8, 2 * s, dash=[8 * s, 6 * s])
    T(c, '竖线 = 同一句 · 动画绑词不绑秒', cx, top + rowh * 3 + gap * 2 + 62 * s,
      24 * s, GREY, .9, align='c')


def steps_row(c, items, cx, y, size, x0=None):
    ws = [tw(s, size, 500) + size * 1.5 for s in items]
    gap = size * .55
    x = (cx - (sum(ws) + gap * (len(ws) - 1)) / 2) if x0 is None else x0
    for k, (s, w) in enumerate(zip(items, ws)):
        chip(c, f'{s}', x + w / 2, y, size, CREAM, INK, .95, ORANGE if k in (2, 4) else INK2, 1, 1, weight=500, w=w)
        x += w + gap


def footer(c, x, y, size, align='c'):
    T(c, FOOT, x, y, size, GREY, 1, align=align)


def cover_3x4():
    w, h = 1440, 1920
    s = skia.Surface(w, h)
    c = s.getCanvas()
    cover_bg(c, w, h)
    spark(c, 720, 180, 40, 1.2)
    chip(c, KICKER, 720, 300, 34, ORANGE, INK, .9, ORANGE, .7, 1, weight=600, padx=36)
    T(c, 'AI 做视频 · 改完验收', 720, 430, 72, ORANGE, 1, weight=600, align='c')
    T(c, TITLE1, 720, 580, 150, CREAM, 1, weight=600, align='c')
    T(c, TITLE2, 720, 750, 150, CREAM, 1, weight=600, align='c')
    T(c, SUB, 720, 880, 44, GREY, 1, align='c')
    cut_frames(c, 720, 1120, 1.0)
    timeline(c, 720, 1430, .92)
    steps_row(c, STEPS[:3], 720, 1680, 34)
    steps_row(c, STEPS[3:], 720, 1750, 34)
    footer(c, 720, 1810, 24)
    return s


def cover_4x3():
    w, h = 1920, 1440
    s = skia.Surface(w, h)
    c = s.getCanvas()
    cover_bg(c, w, h)
    x0 = 130
    chip(c, KICKER, x0 + tw(KICKER, 32, 600) / 2 + 34, 230, 32, ORANGE, INK, .9, ORANGE, .7, 1, weight=600, padx=34)
    T(c, 'AI 做视频 · 改完验收', x0, 370, 72, ORANGE, 1, weight=600)
    T(c, TITLE1, x0, 520, 140, CREAM, 1, weight=600)
    T(c, TITLE2, x0, 680, 140, CREAM, 1, weight=600)
    T(c, SUB, x0, 810, 42, GREY, 1)
    steps_row(c, STEPS[:3], 0, 950, 32, x0=x0)
    steps_row(c, STEPS[3:], 0, 1030, 32, x0=x0)
    T(c, '4.5s 起 · 信息多给 6s · 一屏 ≤ 6 行 · 数来自五期返工', x0, 1160, 30, CREAM, .8)
    footer(c, x0, 1330, 24, align='l')
    spark(c, 1780, 200, 30, 1.2)
    cut_frames(c, 1470, 450, .92)
    timeline(c, 1470, 1000, .74)
    return s


if __name__ == '__main__':
    for name, fn, size in (('cover-3x4', cover_3x4, (1080, 1440)),
                           ('cover-4x3', cover_4x3, (1440, 1080))):
        surf = fn()
        img = surf.makeImageSnapshot()
        # 原方案 1440×1920 / 1920×1440 直出；R-037 交付尺寸 1080×1440 / 1440×1080 降采样
        native = os.path.join(OUT, f'{name}-native.png')
        img.save(native, skia.kPNG)
        from PIL import Image
        pil = Image.open(native).convert('RGB').resize(size, Image.LANCZOS)
        path = os.path.join(OUT, f'{name}.png')
        pil.save(path)
        print(path, pil.size, '<-', native, img.width(), img.height())
