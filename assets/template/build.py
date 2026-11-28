# -*- coding: utf-8 -*-
"""006 全片构建：8 路并行分片渲染 → concat → 混音 mux（Claude build.py 同款管线）。
用法：python3 build.py   →  work/s6-1080p60.mp4
"""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, 'work')
PY = sys.executable
TL = json.load(open(os.path.join(WORK, 's6-timeline.json')))
FPS = TL['fps']
frames = int(TL['total'] * FPS)
NP = 8
step = (frames + NP - 1) // NP

procs, chunks = [], []
for k in range(NP):
    a, b = k * step, min(frames, (k + 1) * step)
    if a >= b:
        break
    path = os.path.join(WORK, f'chunk_{k:02d}.mp4')
    chunks.append(path)
    procs.append(subprocess.Popen([PY, os.path.join(HERE, 'render_chunk.py'), str(a), str(b), path]))
    print(f'chunk {k:02d}: frames {a}–{b}', flush=True)
fail = 0
for k, pr in enumerate(procs):
    if pr.wait() != 0:
        print(f'chunk {k:02d} FAILED', file=sys.stderr)
        fail += 1
if fail:
    sys.exit(f'{fail} 个分片失败')

video = os.path.join(WORK, 'video-silent.mp4')
lst = os.path.join(WORK, 'chunks.txt')
with open(lst, 'w') as f:
    f.writelines(f"file '{p}'\n" for p in chunks)
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst,
                '-c', 'copy', video], check=True)

out = os.path.join(WORK, 's6-1080p60.mp4')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', video,
                '-i', os.path.join(WORK, 'mix.wav'),
                '-map', '0:v', '-map', '1:a', '-c:v', 'copy',
                '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', out], check=True)
mb = os.path.getsize(out) / 1e6
print(f'wrote {out}  {mb:.1f}MB  {frames / FPS:.1f}s')
