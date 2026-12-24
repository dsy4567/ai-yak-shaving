#!/usr/bin/env python3
"""合并四批本地歌词来源，产出统一语料 data/lyrics/corpus.jsonl。

来源与格式：
1. music-taste/raw/lyrics-cache/<id>.lrc        Node 每日抓取，普通 LRC
2. music-taste/raw/pi-lyrics/<id>.lrc           树莓派镜像，普通 LRC（<id>.t.lrc 为翻译，不用）
3. android-lyric-cache/LrcCache/<id>            手机缓存，逐字行 JSON 与普通 LRC 混排
4. 2026听歌总结/data/lyrics/extra_lyrics.json   本次在线补抓（JSON 数组）
5. 2026听歌总结/data/lyrics/pilot_lyrics.jsonl  预实验补抓（JSONL）

输出行: {"song_id": ..., "text": "原始lrc文本", "source": "daily|pi|android|extra|pilot"}
优先级：extra > pilot > daily > pi > android（抓得新的优先，重复歌取其一）
"""
import json
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
MT = Path('/home/dsy/Projects/temp/music-taste')

SOURCES = [
    ('daily', MT / 'raw' / 'lyrics-cache', '*.lrc'),
    ('pi', MT / 'raw' / 'pi-lyrics', '*.lrc'),
]

android_raw = {}
adir = MT / 'android-lyric-cache' / 'LrcCache'
if adir.is_dir():
    for fn in os.listdir(adir):
        android_raw[fn.split('.')[0]] = (adir / fn).read_text(encoding='utf-8', errors='replace')

extra = {}
extra_path = BASE / 'data' / 'lyrics' / 'extra_lyrics.json'
if extra_path.exists():
    for d in json.loads(extra_path.read_text()):
        if d.get('ok') and (d.get('lrc') or '').strip():
            extra[str(d['id'])] = d['lrc']

pilot = {}
pilot_path = BASE / 'data' / 'lyrics' / 'pilot_lyrics.jsonl'
if pilot_path.exists():
    for line in pilot_path.read_text().splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        if (d.get('lrc') or '').strip():
            pilot[d['song_id']] = d['lrc']


def android_lrc_text(raw: str) -> str:
    """逐字行 {"t":..,"c":[{"tx":..}..]} 拼回普通文本，普通行原样保留。"""
    out = []
    for line in raw.splitlines():
        s = line.strip()
        if not s.startswith('{"t"'):
            out.append(line)
            continue
        try:
            obj = json.loads(s)
        except json.JSONDecodeError:
            continue
        text = ''.join(seg.get('tx') or '' for seg in obj.get('c') or [])
        text = text.replace('\u3000', ' ').strip()
        if text:
            out.append(text)
    return '\n'.join(out)


corpus = {}
for name, dirp, pattern in SOURCES:
    if not dirp.is_dir():
        continue
    for p in dirp.glob(pattern):
        if p.name.endswith('.t.lrc'):
            continue
        sid = p.stem
        corpus.setdefault(sid, {'song_id': sid, 'text': p.read_text(encoding='utf-8', errors='replace'), 'source': name})

for sid, raw in android_raw.items():
    if sid not in corpus:
        corpus[sid] = {'song_id': sid, 'text': android_lrc_text(raw), 'source': 'android'}

for sid, text in pilot.items():
    corpus.setdefault(sid, {'song_id': sid, 'text': text, 'source': 'pilot'})

for sid, text in extra.items():
    corpus.setdefault(sid, {'song_id': sid, 'text': text, 'source': 'extra'})

out = BASE / 'data' / 'lyrics' / 'corpus.jsonl'
with open(out, 'w', encoding='utf-8') as f:
    for d in corpus.values():
        f.write(json.dumps(d, ensure_ascii=False) + '\n')

from collections import Counter
print(f'语料 {len(corpus)} 首；来源分布: {Counter(d["source"] for d in corpus.values())}')
