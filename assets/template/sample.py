# -*- coding: utf-8 -*-
"""动态样片：连续 12 秒，覆盖时间线与词对齐高亮。
无配音（本机无 edge-tts），只用来看画面与动效节奏。
"""
import os, shutil, subprocess
import skia
import preview as P

FPS = 60
SECONDS = 12
frames_dir = os.path.join(P.HERE, 'work', '_frames')
if os.path.exists(frames_dir):
    shutil.rmtree(frames_dir)
os.makedirs(frames_dir, exist_ok=True)

timeline = next(s for s in P.tl['scenes'] if s['id'] == 'timeline')
t0 = timeline['start'] + 3.0
surf = skia.Surface(P.W, P.H)
for i in range(FPS * SECONDS):
    P.render_frame(surf.getCanvas(), t0 + i / FPS)
    surf.makeImageSnapshot().save(os.path.join(frames_dir, f'{i:05d}.png'), skia.kPNG)
    if i % 120 == 0:
        print('frame', i, '/', FPS * SECONDS, flush=True)

out = os.path.join(P.HERE, 'work', 's6-motion-sample.mp4')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-framerate', str(FPS),
                '-i', os.path.join(frames_dir, '%05d.png'),
                '-c:v', 'libx264', '-crf', '16', '-pix_fmt', 'yuv420p', out], check=True)
fs = os.listdir(frames_dir)
for i in range(0, len(fs), 40):
    for f in fs[i:i + 40]:
        os.remove(os.path.join(frames_dir, f))
os.rmdir(frames_dir)
print('saved', out, os.path.getsize(out) // 1024, 'KB')
