# -*- coding: utf-8 -*-
"""逐句合成旁白（微软 Yunxi），记录词边界，按实际配音时长生成时间线 work/timeline.json。"""
import asyncio, json, os, subprocess
import edge_tts
from script import SCENES

HERE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(HERE, 'work')
VOICE, RATE = 'zh-CN-YunxiNeural', '+6%'
LEAD, GAP, TAIL, OVERLAP = 0.8, 0.32, 1.1, 0.6
FPS = 60

os.makedirs(os.path.join(WORK, 'tts'), exist_ok=True)


def duration(path):
    out = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                   '-of', 'csv=p=0', path])
    return float(out)


async def synth(text, mp3):
    comm = edge_tts.Communicate(text, VOICE, rate=RATE, boundary='WordBoundary')
    words = []
    with open(mp3, 'wb') as f:
        async for ch in comm.stream():
            if ch['type'] == 'audio':
                f.write(ch['data'])
            elif ch['type'] == 'WordBoundary':
                words.append((ch['offset'] / 1e7, ch['duration'] / 1e7, ch['text']))
    # 把词边界对回原文的字符位置；TTS 规范化过的词找不到就跳过
    out, pos = [], 0
    for t, d, w in words:
        i = text.find(w, pos)
        if i < 0:
            continue
        out.append({'i': i, 'text': w, 't': round(t, 3), 'd': round(d, 3)})
        pos = i + len(w)
    return out


async def main():
    timeline = {'fps': FPS, 'voice': VOICE, 'scenes': []}
    cursor, clip = 0.5, 0
    for s in SCENES:
        local = s.get('lead', LEAD)
        lines = []
        for text in s['lines']:
            mp3 = os.path.join(WORK, 'tts', f'{clip:02d}.mp3')
            wav = os.path.join(WORK, 'tts', f'{clip:02d}.wav')
            for attempt in range(3):
                try:
                    words = await synth(text, mp3)
                    break
                except Exception as e:
                    if attempt == 2:
                        raise
                    print('retry', clip, e)
            subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', mp3, '-ar', '48000', '-ac', '1', wav], check=True)
            d = duration(wav)
            lines.append({'text': text, 'wav': wav, 'start': round(local, 3), 'dur': round(d, 3), 'words': words})
            local += d + GAP
            clip += 1
        dur = (local - GAP + s.get('tail', TAIL)) if lines else s['hold']
        timeline['scenes'].append({'id': s['id'], 'step': s['step'], 'start': round(cursor, 3),
                                   'dur': round(dur, 3), 'lines': lines})
        cursor += dur - OVERLAP
    last = timeline['scenes'][-1]
    timeline['total'] = round(last['start'] + last['dur'], 3)
    with open(os.path.join(WORK, 'timeline.json'), 'w') as f:
        json.dump(timeline, f, ensure_ascii=False, indent=1)
    for s in timeline['scenes']:
        print(f"{s['id']:10s} start={s['start']:7.2f} dur={s['dur']:6.2f}")
    print('total', timeline['total'])


asyncio.run(main())
