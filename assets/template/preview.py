# -*- coding: utf-8 -*-
"""006 期 · Claude 拆解系列视觉引擎样张。

复用 video/film_claude_opus_5_5/render.py 的绘图原语、色板、字体与背景，
用 006 的 G1 文案做一版静帧样张。时间线为手工插值（本机无 edge-tts），
视觉语言与那期完全一致：BG/INK/CREAM/ORANGE、48px 网格、页眉进度线、
底部黑胶囊字幕、逐字词对齐高亮、spark 星芒、chip 与细线信息图。
"""
import os, sys, math, json
import skia
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
# 引擎目录：环境变量优先；默认取本工程自带的 engine/（scaffold 会把引擎复制进来）。
# 开源版不再写死作者本机路径；显式指定：export INFOGRAPHIC_ENGINE=/path/to/engine
ENGINE = os.environ.get('INFOGRAPHIC_ENGINE') or os.path.join(HERE, 'engine')
sys.path.insert(0, ENGINE)
import render as R

W, H = R.W, R.H
OUT = os.path.join(HERE, 'work', 'stills')
os.makedirs(OUT, exist_ok=True)

# ---------------------------------------------------------------- 时间线
# 文案来自 episodes/006-workbench/docs/s6-script.md §3 / §4
SCENES = [
    dict(id='cold', step=None, dur=10.0, lead=0.3, tail=0.5,
         text='每次改完镜头，你心里都没底。你用 AI 做视频，改一个镜头就重做一版。问题就藏在切点那两帧里。'),
    dict(id='frames', step='01  验收 · Check', dur=14.0, lead=0.7, tail=0.7,
         text='怎么抓。切点前后两帧导出来，并排放。上一帧基线在这儿，下一帧跑了两个像素。判据一条：基线要同线。找到就回那个参数改，再抽一次。'),
    dict(id='timeline', step='02  原因一 · Estimate', dur=13.0, lead=0.7, tail=0.7,
         text='为什么会跳？先查估的时长。估的数，音频一跑就对不上。先把旁白合成，拿到每句几秒、每个词落在哪一秒，画面跟着声音走。'),
    dict(id='align', step='03  原因二 · Align', dur=12.0, lead=0.7, tail=0.7,
         text='第二个原因，动画绑的是秒数。有了词边界，念到“第四个人”，状态才翻。用剪映同理：字幕卡语音起止，不卡秒数。'),
    dict(id='one', step='04  原因三 · One thing', dur=12.5, lead=0.7, tail=0.7,
         text='还有一个原因，一镜塞两件事。一屏超过六行，人就划走。下限：一镜四秒半，信息多给六秒。数来自五期返工，不是标准。'),
    dict(id='style', step='05  风格 · Style', dur=12.5, lead=0.7, tail=0.8,
         text='时间线、词对齐、切点，都要画出来才看得见。网格、对齐线、橙色，不是装饰。选风格前先问：这支片子靠什么被理解？'),
    dict(id='outro', step=None, dur=12.0, lead=0.5, tail=1.2,
         text='验收一句话：切点抽两帧。少返工三步：先出声再排画，动画绑词，一镜只放一件事。下一期，怎么让机器像你。'),
]


def split_lines(text):
    """按句末标点切字幕；过长的句子再按逗号切开。"""
    parts, buf = [], ''
    for ch in text:
        buf += ch
        if ch in '。！？':
            parts.append(buf)
            buf = ''
    if buf:
        parts.append(buf)
    out = []
    for p in parts:
        if len(p) <= 22:
            out.append(p)
            continue
        b = ''
        for ch in p:
            b += ch
            if ch in '，；：' and len(b) >= 8:
                out.append(b)
                b = ''
        if b:
            out.append(b)
    return out


GAP = 0.22
_TL = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'work', 's6-timeline.json')
if os.path.exists(_TL):
    tl = json.load(open(_TL))       # 声音定时间线：TTS 实测（make_voice.py 生成）
else:
    tl = {'fps': 60, 'scenes': []}  # 兜底：按字数比例估（样张期口径）
    cursor = 0.5
    for s in SCENES:
        texts = split_lines(s['text'])
        n = len(texts)
        avail = max(1.0, s['dur'] - s['lead'] - s['tail'] - GAP * (n - 1))
        weights = [max(4, len(x)) for x in texts]
        total_w = sum(weights)
        lines, local = [], s['lead']
        for txt, wt in zip(texts, weights):
            d = avail * wt / total_w
            words = []
            for i, ch in enumerate(txt):
                words.append({'i': i, 'text': ch,
                              't': round(d * i / max(1, len(txt)), 3),
                              'd': round(d / max(1, len(txt)), 3)})
            lines.append({'text': txt, 'start': round(local, 3),
                          'dur': round(d, 3), 'words': words})
            local += d + GAP
        tl['scenes'].append({'id': s['id'], 'step': s['step'], 'start': cursor,
                             'dur': s['dur'], 'lines': lines})
        cursor += s['dur']
    tl['total'] = round(cursor, 3)

R.SCENES = tl['scenes']
R.TOTAL = tl['total']
R.SUBS = [(sc['start'] + l['start'], sc['start'] + l['start'] + l['dur'], l['text'])
          for sc in tl['scenes'] for l in sc['lines']]
R.CUES = {s['id']: R.Cue(s) for s in tl['scenes']}

T, line, rrect, arrow, glow, chip, spark = R.T, R.line, R.rrect, R.arrow, R.glow, R.chip, R.spark
col, P, seg, lerp, clamp = R.col, R.P, R.seg, R.lerp, R.clamp
CREAM, GREY, DIM, INK, INK2 = R.CREAM, R.GREY, R.DIM, R.INK, R.INK2
ORANGE, RED, GREEN, GOLD, BLUE, LAV = R.ORANGE, R.RED, R.GREEN, R.GOLD, R.BLUE, R.LAV

AVATAR_PATH = os.environ.get('INFOGRAPHIC_AVATAR') or os.path.join(HERE, 'assets', 'avatar.jpg')
_AV = None


def avatar(c, x, y, r, t, alpha=1.0):
    """片尾落款 logo：黑猫头像，圆形裁剪 + 橙描边 + 柔光。
    源图 1280x1280，猫头(含耳)实测 bbox x 300-948 / y 274-947，
    以中心 (624,610) 取 700 见方区域。"""
    global _AV
    if alpha <= 0.004:
        return
    if _AV is None:
        if not os.path.exists(AVATAR_PATH):
            # 头像缺失时画占位圆环，不让片尾整段崩掉（换素材 / 精简仓库时常见）
            c.drawCircle(x, y, r, P(ORANGE, 0.5 * alpha, 3))
            c.drawLine(x - r * 0.45, y, x + r * 0.45, y, P(ORANGE, 0.5 * alpha, 3))
            return
        _AV = skia.Image.open(AVATAR_PATH)
    s = 0.9 + 0.1 * R.ease(seg(t, 0.2, 1.0))
    rr = r * s
    glow(c, x, y, rr * 2.0, ORANGE, 0.25 * alpha)
    clip = skia.Path()
    clip.addCircle(x, y, rr)
    src = skia.Rect.MakeXYWH(245, 198, 840, 840)
    dst = skia.Rect.MakeXYWH(x - rr, y - rr, rr * 2, rr * 2)
    c.save()
    c.clipPath(clip, skia.ClipOp.kIntersect, True)
    p = skia.Paint(AntiAlias=True)
    p.setAlphaf(alpha)
    c.drawImageRect(_AV, src, dst,
                    skia.SamplingOptions(skia.FilterMode.kLinear), p)
    c.restore()
    c.drawCircle(x, y, rr, P(ORANGE, 0.9 * alpha, 4))


def hud(c, t):
    """和原版一致的页眉：左标题 / 右章节 / 橙色进度线。冷开场与片尾不显示。"""
    sc0, scN = tl['scenes'][0], tl['scenes'][-1]
    a = seg(t, sc0['start'] + sc0['dur'] - 1.0, sc0['start'] + sc0['dur']) * (
        1 - seg(t, scN['start'], scN['start'] + 0.8))
    if a <= 0:
        return
    T(c, '006 · 做视频内容', 60, 58, 20, GREY, a, weight=500)
    for sc in tl['scenes']:
        if sc['step'] and sc['start'] <= t < sc['start'] + sc['dur']:
            sa = seg(t, sc['start'], sc['start'] + 0.6) * (
                1 - seg(t, sc['start'] + sc['dur'] - 0.6, sc['start'] + sc['dur']))
            T(c, sc['step'], W - 60, 58, 20, CREAM, a * sa * 0.85, weight=500, align='r')
    x0, x1, y = 60, W - 60, 92
    line(c, x0, y, x1, y, CREAM, 0.12 * a, 2)
    line(c, x0, y, lerp(x0, x1, clamp(t / tl['total'])), y, ORANGE, 0.8 * a, 2)


def cw(cu, sub):
    """关键词落在哪一句就用哪一句的词边界，不假设固定行号。"""
    for i, l in enumerate(cu.L):
        if sub in l['text']:
            return cu.w(i, sub)
    return cu.dur


def h1(c, text, y, size=62, color=CREAM, alpha=1.0):
    T(c, text, 960, y, size, color, alpha, weight=600, align='c')


def foot(c, text, y=892, alpha=1.0):
    # 字幕出现时脚注让位：字幕胶囊顶边约 954，脚注留在其上
    sub_top = 954
    if any(a - 0.15 <= _now[0] <= b + 0.15 for a, b, _ in R.SUBS):
        alpha *= 0.35
    T(c, text, 960, min(y, sub_top - 34), 18, DIM, alpha * 0.9, align='c')


_now = [0.0]


def mini_card(c, x, y, w, h, alpha=1.0, stroke=GREY, sa=0.35, fill=INK, fa=0.9, rows=3):
    rrect(c, x, y, w, h, 10, fill, fa, stroke, sa, 2)
    line(c, x + 14, y + 26, x + w * 0.62, y + 26, CREAM, 0.42 * alpha, 5)
    for k in range(rows):
        yy = y + 48 + k * 22
        line(c, x + 14, yy, x + w - 20 - (k % 2) * 26, yy, GREY, 0.22 * alpha, 3)


# ================================================================ 0 冷开场
def s_cold(c, t, sc, cu):
    """首屏三段：谁（观众）+ 做什么 + 换来什么；物证是切点两帧 + 2px。"""
    k = seg(t, 0.10, 0.55)
    glow(c, 960, 520, 580, ORANGE, 0.08 * k)
    chip(c, '如果你也在用 AI 做视频', 960, 270, 24, color=CREAM,
         stroke=ORANGE, salpha=0.45 * k, alpha=k, padx=18, h=46)
    T(c, '每次改完镜头，你心里都没底', 960, 375, 72, CREAM, k, weight=600, align='c')
    T(c, '两帧并排，一眼看见差在哪', 960, 462, 72, ORANGE, k, weight=600, align='c')
    a = seg(t, 0.35, 1.05)
    for idx, (cx, label, cc, tag) in enumerate([
        (590, '上一帧', RED, '跑了 2px'), (1330, '下一帧', GREEN, '对齐')]):
        y = 570
        rrect(c, cx - 320, y, 640, 190, 14, 0x1B1815, 0.96 * a, cc, 0.45 * a, 2)
        T(c, label, cx - 270, y + 26, 20, CREAM, a, weight=500)
        base = y + 96 if idx == 0 else y + 92
        line(c, cx - 280, base, cx + 280, base, cc, (0.9 if idx == 0 else 0.7) * a, 3, [9, 7])
        T(c, '标题基线', cx - 275, base - 20, 16, cc, 0.85 * a)
        chip(c, tag, cx + 205, y + 152, 17, color=cc, stroke=cc,
             salpha=0.5 * a, alpha=a, padx=10, h=28)
    foot(c, '满屏看不出来，并排一眼看见', 866, a)


# ================================================================ 0.5 风格
def s_style(c, t, sc, cu):
    h1(c, '风格不是包装', 215, 62)
    a = seg(t, 0.4, 1.2)
    rrect(c, 220, 330, 620, 330, 16, 0x141517, 0.96 * a, 0x7CFF4F, 0.45 * a, 2)
    T(c, 'A · 黑猫夜班', 530, 390, 34, 0x7CFF4F, a, weight=600, align='c')
    T(c, '讲故事', 530, 450, 26, CREAM, a, align='c')
    rrect(c, 350, 520, 360, 50, 8, 0x7CFF4F, 0.7 * a)
    rrect(c, 350, 586, 240, 36, 8, 0x7CFF4F, 0.25 * a)
    b = seg(t, 1.1, 1.9)
    rrect(c, 1080, 330, 620, 330, 16, 0x1B1815, 0.96 * b, ORANGE, 0.5 * b, 2)
    T(c, '结构信息图', 1390, 390, 34, ORANGE, b, weight=600, align='c')
    T(c, '讲关系', 1390, 450, 26, CREAM, b, align='c')
    for i in range(3):
        yy = 520 + i * 44
        line(c, 1150, yy, 1630, yy, GREY, 0.3 * b, 3)
        line(c, 1150, yy, 1150 + 330 * (i + 1) / 3, yy, ORANGE, 0.8 * b, 5)
    arrow(c, 860, 495, 1050, 495, ORANGE, 0.8 * seg(t, 1.6, 2.3), 3, 14)
    d = seg(t, 2.0, 2.8)
    chip(c, '风格不是包装，是让关系被看见', 960, 750, 25, color=CREAM, fill=INK,
         stroke=ORANGE, salpha=0.5 * d, alpha=d, padx=22, h=52)
    foot(c, '选风格前先问：一支片子靠什么被理解')


# ================================================================ 1 时间线
def s_timeline(c, t, sc, cu):
    h1(c, '时长是跑出来的，不是估的', 218, 62)
    T(c, '配音', 230, 390, 22, ORANGE, 0.9, align='r', weight=500)
    T(c, '镜头', 230, 535, 22, GREY, 0.9, align='r', weight=500)
    T(c, '字幕', 230, 680, 22, GREY, 0.9, align='r', weight=500)
    # 四句示意，三行对齐
    segs = [(0.00, 0.20), (0.20, 0.47), (0.47, 0.79), (0.79, 1.00)]
    x0, total = 290, 1300
    rows = [(390, ORANGE, '每句实测时长'), (535, GREY, '镜头时长'), (680, GREY, '字幕起止')]
    for a, b in segs:
        xx = x0 + total * a
        ww = total * (b - a) - 12
        line(c, xx, 360, xx, 710, GREY, 0.18, 2, [8, 8])
        for yy, cc, lab in rows:
            rrect(c, xx, yy - 25, ww, 50, 12, INK, 0.92, cc, 0.5 if cc == ORANGE else 0.28, 2)
        T(c, lab, xx + ww / 2, 390, 20, ORANGE, 0.9, align='c')
        T(c, '跟着上一行', xx + ww / 2, 535, 19, GREY, 0.75, align='c')
        T(c, '跟着上一行', xx + ww / 2, 680, 19, GREY, 0.75, align='c')
    line(c, x0 + total, 360, x0 + total, 710, GREY, 0.18, 2, [8, 8])
    a = seg(t, 1.0, 2.0)
    chip(c, '这期：估 86s → 实跑 92s', 960, 820, 24, color=CREAM, fill=INK,
         stroke=ORANGE, salpha=0.5 * a, alpha=a, padx=20, h=50)
    foot(c, '画面跟着声音走，不跟着感觉走')


# ================================================================ 2 词对齐
def s_align(c, t, sc, cu):
    h1(c, '动画对准一个字', 218, 62)
    words = ['先说钱', '一个人做', '不用付费', '团队到', '第四个人', '按人头算']
    widths = [R.tw(w, 30, 500) + 34 for w in words]
    x = 960 - sum(widths) / 2
    hot = t >= cw(cu, '第四个人')
    centers = []
    for i, (w, ww) in enumerate(zip(words, widths)):
        cx = x + ww / 2
        centers.append(cx)
        on = (w == '第四个人' and hot)
        if on:
            glow(c, cx, 390, 130, ORANGE, 0.16)
        rrect(c, x, 360, ww - 8, 60, 12, INK2 if on else INK, 0.95,
              ORANGE if on else GREY, (0.85 if on else 0.28), 2)
        T(c, w, cx - 4, 390, 30, ORANGE if on else CREAM, 1.0,
          weight=600 if on else 500, align='c')
        x += ww
    a = seg(t, 1.4, 2.3)
    arrow(c, centers[4], 430, 1330, 600, ORANGE, 0.75 * a, 3, 14)
    chip(c, '不用付费', 800, 640, 28, color=GREY, fill=INK,
         stroke=GREY, salpha=0.3 * a, alpha=a, padx=22, h=58)
    arrow(c, 1000, 640, 1130, 640, GREY, 0.5 * a, 3, 13)
    chip(c, '按人头', 1330, 640, 32, color=ORANGE if hot else GREY, fill=INK,
         stroke=ORANGE if hot else GREY, salpha=(0.85 if hot else 0.3) * a,
         alpha=a, padx=22, h=62, weight=600)
    foot(c, '取词被念到的时刻，不试秒数')


# ================================================================ 2 抽帧
def s_frames(c, t, sc, cu):
    h1(c, '切点两帧，并排放', 222, 62)
    # 时间轴与切点
    line(c, 360, 340, 1560, 340, GREY, 0.28, 3)
    for i in range(9):
        x = 360 + i * 150
        line(c, x, 332, x, 348, GREY, 0.32, 2)
    cx = 960
    line(c, cx, 320, cx, 366, ORANGE, 0.9, 4)
    T(c, '切点', cx, 300, 20, ORANGE, 0.9, align='c', weight=500)
    # 两条弧线连到两帧
    for x2 in (630, 1290):
        pts = R.bez_pts((cx, 366), (cx, 480), (x2, 460), (x2, 540),
                        seg(t, 0.6, 1.7))
        R.poly(c, pts, ORANGE, 0.4, 2.5)
    # 两帧卡
    a = seg(t, 0.9, 1.8)
    for idx, (x, label, hot_color, tag) in enumerate([
        (630, '上一帧', RED, '跑了 2px'), (1290, '下一帧', GREEN, '对齐')]):
        y = 540
        rrect(c, x - 250, y, 500, 250, 14, 0x1B1815, 0.96 * a,
              hot_color, 0.45 * a, 2)
        T(c, label, x, y + 28, 22, CREAM, a, weight=500, align='c')
        # 标题基线：念到「标题跳没跳」时左帧亮红
        hot_title = t >= cw(cu, '基线在这儿')
        line(c, x - 210, y + 92, x + 210, y + 92, hot_color, (0.85 if hot_title else 0.25) * a, 3, [9, 7])
        T(c, '标题基线', x - 205, y + 76, 17, hot_color, (0.9 if hot_title else 0.4) * a)
        line(c, x - 210, y + 182, x + 210, y + 182, GREY, 0.24 * a, 2, [7, 7])
        T(c, '字幕基线', x - 205, y + 166, 17, GREY, 0.45 * a)
        T(c, '示例标题', x, y + 120, 34, CREAM, a, align='c', weight=500)
        chip(c, tag, x + 150, y + 218, 18, color=hot_color,
             stroke=hot_color, salpha=0.5 * a, alpha=a, padx=10, h=30)
    foot(c, '判据：两帧的基线在同一条线上')


# ================================================================ 3 一镜一事
def s_one(c, t, sc, cu):
    h1(c, '一个镜头，一件事', 220, 62)
    # 左：一张卡被劈成两张
    x, y, w, h = 190, 400, 640, 300
    mini_card(c, x, y, w, h, 1.0, GREY, 0.32, INK, 0.95, rows=4)
    split = seg(t, 0.8, 1.8)
    line(c, x + w / 2, y + 18, x + w / 2, y + h - 18, ORANGE, 0.85 * split, 4, [10, 8])
    # 剪刀线
    R.cross(c, x + w / 2, y + h / 2, 46, ORANGE, split, 4)
    T(c, '说了两件事', x + w / 2, y + 128, 30, CREAM, 1.0, align='c', weight=500)
    T(c, '拆', x + w / 2, y + h / 2 + 128, 22, ORANGE, 0.9 * split, align='c', weight=500)
    # 右：三条下限
    rows = [('普通镜头 4.5s 起', GREEN, 0.9), ('数字多的 6s 起', GOLD, 1.6),
            ('一屏 ≤ 6 行', BLUE, 2.3)]
    for i, (txt, cc, tt) in enumerate(rows):
        a = seg(t, tt, tt + 0.8)
        yy = 420 + i * 96
        line(c, 940, yy, 970, yy, cc, 0.8 * a, 3)
        rrect(c, 980, yy - 30, 700, 60, 12, INK, 0.85 * a, cc, 0.45 * a, 2)
        T(c, txt, 1010, yy, 30, CREAM, a, weight=500)
    foot(c, '数来自返工记录，不是标准')


# ================================================================ 4 零件
def s_parts(c, t, sc, cu):
    h1(c, '不用从零写一镜', 215, 62)
    # 卡片墙 4×3
    a = seg(t, 0.5, 1.5)
    for r in range(3):
        for k in range(4):
            x, y = 170 + k * 205, 330 + r * 148
            mini_card(c, x, y, 180, 118, a * 0.72, GREY, 0.24, INK, 0.7, rows=2)
    # 抽出一张到前景
    b = seg(t, 1.3, 2.2)
    glow(c, 780, 600, 300, ORANGE, 0.10 * b)
    mini_card(c, 660, 470, 420, 250, b, ORANGE, 0.85, INK2, 0.98, rows=4)
    T(c, '先核实，再拿来用', 870, 510, 23, ORANGE, b, align='c', weight=500)
    # 右侧参数面板
    d = seg(t, 2.0, 2.9)
    rrect(c, 1210, 400, 560, 340, 16, 0x1B1815, 0.96 * d, GREY, 0.32 * d, 2)
    T(c, '单卡参数', 1246, 442, 24, CREAM, d, weight=600)
    for i, (name, val, frac) in enumerate([('字号', '88', 0.72), ('时长', '4.5s', 0.55), ('入场', '0.4s', 0.32)]):
        yy = 510 + i * 76
        T(c, name, 1246, yy, 22, GREY, d)
        line(c, 1340, yy, 1640, yy, INK2, 0.9 * d, 6)
        line(c, 1340, yy, 1340 + 300 * frac, yy, ORANGE, 0.8 * d, 6)
        c.drawCircle(1340 + 300 * frac, yy, 8, P(ORANGE, d))
        T(c, val, 1700, yy, 22, CREAM, d, align='r', mono=True)
    foot(c, '示例：video-shotcraft · 124 张卡 · README 不能全信')


# ================================================================ 5 边界
def s_edge(c, t, sc, cu):
    h1(c, '三条边界', 215, 62)
    # 条一：念到「第四个人」时翻面
    a = seg(t, 0.9, 1.7)
    line(c, 270, 370, 1650, 370, GREY, 0.2, 2)
    chip(c, '1–3 人 · 不用付费', 590, 370, 30, color=GREEN, fill=INK,
         stroke=GREEN, salpha=0.55 * a, alpha=a, padx=22, h=62)
    arrow(c, 810, 370, 1030, 370, GREY, 0.5 * a, 3, 13)
    flip = t >= cw(cu, '第四个人')
    chip(c, '第 4 人起 · 按人头', 1330, 370, 30,
         color=ORANGE if flip else GREY, fill=INK,
         stroke=ORANGE if flip else GREY, salpha=(0.8 if flip else 0.3) * a,
         alpha=a, padx=22, h=62)
    if flip:
        glow(c, 1330, 370, 260, ORANGE, 0.10)
    # 条二 / 条三
    b = seg(t, 2.2, 3.0)
    chip(c, '一套模板用超过三期', 480, 560, 27, color=GREY, fill=INK,
         stroke=GREY, salpha=0.3 * b, alpha=b, padx=20, h=58)
    arrow(c, 750, 560, 940, 560, GREY, 0.45 * b, 3, 13)
    chip(c, '就该改了', 1180, 560, 30, color=GOLD, fill=INK,
         stroke=GOLD, salpha=0.5 * b, alpha=b, padx=20, h=58)
    d = seg(t, 3.5, 4.3)
    chip(c, '这镜要不要留', 480, 750, 28, color=CREAM, fill=INK,
         stroke=GREY, salpha=0.3 * d, alpha=d, padx=22, h=62)
    arrow(c, 720, 750, 940, 750, GREY, 0.45 * d, 3, 13)
    chip(c, '机器给不了', 1180, 750, 32, color=RED, fill=INK,
         stroke=RED, salpha=0.65 * d, alpha=d, padx=26, h=70, weight=600)
    foot(c, 'Remotion License · github.com/remotion-dev/remotion · 2026-11 口径')


# ================================================================ 6 片尾
def s_outro(c, t, sc, cu):
    a = seg(t, 0.2, 1.0)
    avatar(c, 960, 300, 64, t, a)
    T(c, '改一个镜头，怎么知道好了', 960, 445, 72, CREAM, a, weight=600, align='c')
    T(c, '一句验收，三步少返工', 960, 522, 32, GREY, a, align='c')
    b = seg(t, 0.9, 1.7)
    for x, txt in zip((470, 790, 1110, 1430), ['切点抽两帧', '先出声再排画', '动画绑词', '一镜一事']):
        chip(c, txt, x, 620, 22, color=CREAM, fill=INK,
             stroke=ORANGE, salpha=0.42 * b, alpha=b, padx=18, h=44)
    T(c, '@Ming&Coal · 006 · 2026-11-27', 960, 860, 19, DIM, b * 0.8, align='c')


FUNCS = {'cold': s_cold, 'timeline': s_timeline, 'align': s_align,
         'one': s_one, 'frames': s_frames, 'style': s_style, 'outro': s_outro}


def render_frame(c, t):
    _now[0] = t
    R.background(c, t)
    sc = tl['scenes'][0]
    for s in tl['scenes']:
        if s['start'] <= t < s['start'] + s['dur']:
            sc = s
    FUNCS[sc['id']](c, t - sc['start'], sc, R.CUES[sc['id']])
    R.draw_subs(c, t)
    hud(c, t)


# ---------------------------------------------------------------- 出样张
SHOTS = ['cold:5.0', 'frames:7.0', 'timeline:6.5', 'align:6.0',
         'one:6.5', 'style:6.5', 'outro:4.5']
if __name__ == '__main__':
    made = []
    for arg in SHOTS:
        sid, lt = arg.split(':')
        sc = next(s for s in tl['scenes'] if s['id'] == sid)
        t = sc['start'] + float(lt)
        surf = skia.Surface(W, H)
        render_frame(surf.getCanvas(), t)
        path = os.path.join(OUT, f's6-{sid}.png')
        surf.makeImageSnapshot().save(path, skia.kPNG)
        made.append(path)
        print('saved', path)
    # 拼一张 2 列接触表，便于一眼看完整季风格
    tw, th, cols = 560, 315, 3
    rows = (len(made) + cols - 1) // cols
    sheet = Image.new('RGB', (tw * cols + 16 * (cols + 1),
                              th * rows + 16 * (rows + 1)), (20, 18, 16))
    dr = ImageDraw.Draw(sheet)
    for i, p in enumerate(made):
        im = Image.open(p).convert('RGB').resize((tw, th), Image.LANCZOS)
        x = 16 + (i % cols) * (tw + 16)
        y = 16 + (i // cols) * (th + 16)
        sheet.paste(im, (x, y))
        dr.text((x + 10, y + 8), f'{i}', fill=(224, 122, 79))
    sp = os.path.join(OUT, 's6-sheet.png')
    sheet.save(sp)
    print('saved', sp)
