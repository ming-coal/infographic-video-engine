# -*- coding: utf-8 -*-
"""并行渲染分段 → 拼接 → 混音 → 合成最终 MP4。"""
import json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, 'work')
PY = sys.executable
TL = json.load(open(os.path.join(WORK, 'timeline.json')))
frames = int(TL['total'] * TL['fps'])
workers = int(sys.argv[1]) if len(sys.argv) > 1 else 8
out = os.path.join(HERE, 'Claude_Opus_5.5_工作原理.mp4')

t0 = time.time()
step = (frames + workers - 1) // workers
procs, chunks = [], []
for k in range(workers):
    a, b = k * step, min(frames, (k + 1) * step)
    path = os.path.join(WORK, f'chunk_{k:02d}.mp4')
    chunks.append(path)
    procs.append(subprocess.Popen([PY, os.path.join(HERE, 'render.py'), 'chunk', str(a), str(b), path]))
audio = subprocess.Popen([PY, os.path.join(HERE, 'audio.py')])
if any(p.wait() != 0 for p in procs) or audio.wait() != 0:
    sys.exit('渲染或混音失败')
print(f'渲染完成 {frames} 帧，用时 {time.time() - t0:.0f}s')

lst = os.path.join(WORK, 'chunks.txt')
with open(lst, 'w') as f:
    f.writelines(f"file '{p}'\n" for p in chunks)
video = os.path.join(WORK, 'video.mp4')
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', lst, '-c', 'copy', video], check=True)
subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', video, '-i', os.path.join(WORK, 'mix.wav'),
                '-map', '0:v', '-map', '1:a', '-c:v', 'copy',
                '-af', 'loudnorm=I=-16:TP=-1.5:LRA=11', '-ar', '48000', '-c:a', 'aac', '-b:a', '192k',
                '-shortest', '-movflags', '+faststart', out], check=True)
print('输出', out, f'总用时 {time.time() - t0:.0f}s')
