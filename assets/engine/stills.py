# -*- coding: utf-8 -*-
"""按场景内的相对时间出样张：python stills.py intro:4 tokenize:12 ..."""
import os, sys, time
import skia
import render as R

out = os.path.join(R.HERE, 'work', 'stills')
os.makedirs(out, exist_ok=True)
for arg in sys.argv[1:]:
    sid, lt = arg.split(':')
    sc = next(s for s in R.SCENES if s['id'] == sid)
    t = sc['start'] + float(lt)
    s = skia.Surface(R.W, R.H)
    t0 = time.time()
    R.render_frame(s.getCanvas(), t)
    dt = time.time() - t0
    path = os.path.join(out, f'{sid}_{lt}.png')
    s.makeImageSnapshot().save(path, skia.kPNG)
    print(f'{path}  {dt * 1000:.0f} ms')
