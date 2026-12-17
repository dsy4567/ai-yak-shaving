#!/usr/bin/env python3
"""公共配置与解析工具。"""
import csv, json, os, re
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
EXTRACTED = os.path.join(ROOT, 'extracted', 'set2385067')
OSU_MAIN = os.path.join(EXTRACTED, 'Hoshimegu Mio - Tian1 Ting2 _Yi1_ Ye4 You2 [167b7e2a].osu')
OSU_4K = os.path.join(EXTRACTED, 'Scker075 - 4K Mania Hard _ Wonderland [bbd9d9c9].osu')
OSU_7K = os.path.join(EXTRACTED, 'Scker075 - 7K Mania Hard _ Ascension [76759083].osu')
OSU_AI = os.path.join(EXTRACTED, 'Mapperatorinator - Mapperatorinator V32 [64ace573].osu')

# 段落划分：歌词叙事分组 + 响度/频谱断层
SECTIONS = [
    ('S0 序章：器乐开篇', 0.0, 34.34),
    ('S1 主歌一：箱箧与玉佩', 34.34, 48.17),
    ('S2 主歌二：神霄绛阙', 48.17, 70.20),
    ('S3 造物：长庚与农事', 70.20, 94.67),
    ('S4 判官：金榜与除灾', 94.67, 110.70),
    ('S5 夜巡：街衢与勾魂', 110.70, 126.29),
    ('S6 群像：春、财、缘、酒', 126.29, 140.59),
    ('S7 祀典：灶、社、九天', 140.59, 152.23),
    ('S8 武备：兵信与甘霖', 152.23, 167.03),
    ('S9 蟠桃园：四句与长音', 167.03, 171.63),
    ('S10 间奏：灵音之后', 171.63, 186.09),
    ('S11 尾声一：列仙与归家', 186.09, 208.99),
    ('S12 尾声二：掌中完璧', 208.99, 217.21),
]


def parse_yrc(path):
    """解析网易云逐字歌词。返回 [{start,dur,end,text,words:[{t,dur,tx}]}]，单位秒。"""
    out = []
    for line in open(path, encoding='utf-8'):
        line = line.strip()
        if not line:
            continue
        m = re.match(r'\[(\d+),(\d+)\](.*)', line)
        if not m:
            continue
        start = int(m.group(1)) / 1000
        dur = int(m.group(2)) / 1000
        body = m.group(3)
        words = []
        for wm in re.finditer(r'\((\d+),(\d+),\d+\)([^()]*)', body):
            tx = wm.group(3)
            if not tx:
                continue
            words.append({'t': int(wm.group(1)) / 1000,
                          'dur': int(wm.group(2)) / 1000,
                          'tx': tx})
        text = ''.join(w['tx'] for w in words).strip()
        if not text:
            continue
        out.append({'start': start, 'dur': dur, 'end': start + dur,
                    'text': text, 'words': words})
    return out


def parse_lrc(path):
    out = []
    for line in open(path, encoding='utf-8'):
        m = re.match(r'\[(\d+):(\d+)(?:\.(\d+))?\](.*)', line)
        if not m:
            continue
        t = int(m.group(1)) * 60 + int(m.group(2)) + (int(m.group(3) or 0) / 100)
        txt = m.group(4).strip()
        if not txt:
            continue
        if txt.startswith(('作词', '作曲', '编曲', '制作人')):
            continue
        out.append((t, txt))
    return out


def parse_mania(path):
    raw = open(path, encoding='utf-8-sig').read()
    timing = []
    for line in raw.split('[TimingPoints]')[1].split('[Colours]')[0].strip().splitlines():
        p = line.split(',')
        if len(p) >= 7:
            timing.append({'time': int(p[0]), 'beatLength': float(p[1]),
                           'uninherited': p[6] == '1'})
    cs = re.search(r'CircleSize:([\d.]+)', raw)
    mode = re.search(r'Mode:\s*(\d+)', raw)
    keys = int(float(cs.group(1))) if cs and mode and mode.group(1) == '3' else 4
    notes = []
    body = raw.split('[HitObjects]')[1].strip()
    for line in body.splitlines():
        if not line.strip():
            continue
        p = line.split(',')
        if len(p) < 5:
            continue
        x, t, typ = int(p[0]), int(p[2]), int(p[3])
        lane = min(keys - 1, max(0, x * keys // 512))
        is_hold = bool(typ & 128)
        end = int(p[5].split(':')[0]) if is_hold and len(p) > 5 else t
        notes.append({'time': t, 'end': end, 'lane': lane,
                      'hold': is_hold, 'duration': end - t})
    notes.sort(key=lambda n: (n['time'], n['lane']))
    return timing, notes, keys


def load_notes():
    rows = []
    for r in csv.DictReader(open(os.path.join(DATA, 'notes.csv'), encoding='utf-8')):
        rows.append({'t': int(r['time_ms']) / 1000, 'end': int(r['end_ms']) / 1000,
                     'lane': int(r['lane']), 'keys': int(r.get('keys', 7)),
                     'hold': r['is_hold'] == '1',
                     'dur': int(r['duration_ms'])})
    return rows


def section_of(t):
    for name, a, b in SECTIONS:
        if a <= t < b:
            return name
    return SECTIONS[-1][0]


def chord_pct(sub):
    if not sub:
        return 0.0
    ts = Counter(round(n['t'], 3) for n in sub)
    return round(100 * sum(1 for n in sub if ts[round(n['t'], 3)] > 1) / len(sub), 1)
