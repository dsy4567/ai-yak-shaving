#!/usr/bin/env python3
"""构建 2026 年有效播放的唯一歌曲清单（跨源去重，含月度播放次数）。

口径：
- rpi: date 以 2026 开头 且 short_play_lt30 != '1'
- official: effective == '1'
输出: data/song_month_plays.csv  列: song_id,song_name,total,2026-01,...,2026-12
"""
import csv
from collections import defaultdict
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / 'data'

# {song_id: {'name': str, months: Counter}}
songs = defaultdict(lambda: {'name': '', 'months': defaultdict(int)})

with open(DATA / 'rpi_play_events.csv') as f:
    for r in csv.DictReader(f):
        if not r['date'].startswith('2026') or r['short_play_lt30'] == '1':
            continue
        if not r['song_id']:
            # 空 song_id = 解析失败（burst 预览/run 收尾），无法归属歌词，剔除
            # 见 参考-恋色旋律播放异常调查.md
            continue
        sid = r['song_id']
        songs[sid]['name'] = r['song_name']
        songs[sid]['months'][r['date'][:7]] += 1

with open(DATA / 'official_history_events.csv') as f:
    for r in csv.DictReader(f):
        if r['effective'] != '1':
            continue
        sid = r['song_id']
        songs[sid]['name'] = r['song_name']
        songs[sid]['months'][r['date'][:7]] += 1

months = [f'2026-{m:02d}' for m in range(1, 13)]
with open(DATA / 'song_month_plays.csv', 'w', newline='') as f:
    w = csv.writer(f)
    w.writerow(['song_id', 'song_name', 'total'] + months)
    for sid, d in sorted(songs.items(), key=lambda kv: -sum(kv[1]['months'].values())):
        w.writerow([sid, d['name'], sum(d['months'].values())] + [d['months'][m] for m in months])

print(f'唯一歌曲 {len(songs)} 首，总有效播放 {sum(sum(d["months"].values()) for d in songs.values())}')
