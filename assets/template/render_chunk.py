# -*- coding: utf-8 -*-
"""006 渲染 worker：帧区间 [f0, f1) → mp4 分片（Claude build.py 同款管线）。
用法：python3 render_chunk.py <f0> <f1> <out.mp4>
编码：libx264 crf 14（R-063 交付口径）· bt709 · g=fps*2 · 60fps
"""
import os, subprocess, sys
import numpy as np
import skia

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import preview as P

f0, f1, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
W, H, FPS = P.W, P.H, P.tl['fps']
buf = np.zeros((H, W, 4), np.uint8)
surf = skia.Surface(buf)
canvas = surf.getCanvas()
cmd = ['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo', '-pix_fmt', 'rgba',
       '-s', f'{W}x{H}', '-r', str(FPS), '-i', '-',
       '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p',
       '-c:v', 'libx264', '-preset', 'medium', '-crf', '14', '-threads', '2',
       '-g', str(FPS * 2), '-color_primaries', 'bt709', '-color_trc', 'bt709',
       '-colorspace', 'bt709', out]
enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
for f in range(f0, f1):
    P.render_frame(canvas, f / FPS)
    enc.stdin.write(buf.tobytes())
    if (f - f0) % 400 == 0:
        print(f'[{os.path.basename(out)}] {f - f0}/{f1 - f0}', file=sys.stderr, flush=True)
enc.stdin.close()
if enc.wait() != 0:
    sys.exit('ffmpeg 编码失败')
