#!/usr/bin/env python3
"""公共配置与解析工具。"""
import csv, json, os, re
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
OSU_MANIA = os.path.join(ROOT, 'extracted_mania',
                         'ChiliChillLuo Tianyi - Grey Parrot (TanKBeaR) [Hard].osu')
OSU_STD = os.path.join(ROOT, 'extracted_standard',
                       'ChiliChill feat. Luo Tianyi - Gray parrot (mintIceCream_) [9.8].osu')

# 段落划分：以逐字歌词入点 + 谱面密度断层为依据
SECTIONS = [
    ('S0 主歌一A：课堂的铃', 0.0, 14.56),
    ('S1 主歌一B：灰色的画笔', 14.56, 28.52),
    ('S2 预副歌一：Get brave', 28.52, 35.0),
    ('S3 副歌一：如果没有颜色', 35.0, 41.83),
    ('S4 快速段一：我飞过', 41.83, 51.47),
    ('S5 收束一：来不及', 51.47, 54.75),
    ('S6 间奏一：器乐高潮', 54.75, 72.87),
    ('S7 主歌二：买不起画笔', 72.87, 86.54),
    ('S8 副歌二A：灰色的鹦鹉', 86.54, 107.04),
    ('S9 副歌二B：你的颜色', 107.04, 113.82),
    ('S10 快速段二：我追过', 113.82, 123.51),
    ('S11 长音收束：来不及和你讲', 123.51, 142.31),
    ('S12 桥段：可要飞多远', 142.31, 152.0),
    ('S13 间奏二：器乐下沉', 152.0, 168.86),
    ('S14 尾声：彩色画笔', 168.86, 183.64),
    ('S15 尾奏', 183.64, 198.10),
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


def load_notes():
    rows = []
    for r in csv.DictReader(open(os.path.join(DATA, 'notes.csv'), encoding='utf-8')):
        rows.append({'t': int(r['time_ms']) / 1000, 'end': int(r['end_ms']) / 1000,
                     'lane': int(r['lane']), 'hold': r['is_hold'] == '1',
                     'dur': int(r['duration_ms'])})
    return rows


def section_of(t):
    for name, a, b in SECTIONS:
        if a <= t < b:
            return name
    return SECTIONS[-1][0]


def in_section(t, a, b):
    return a <= t < b


def chord_pct(sub):
    if not sub:
        return 0.0
    ts = Counter(round(n['t'], 3) for n in sub)
    return round(100 * sum(1 for n in sub if ts[round(n['t'], 3)] > 1) / len(sub), 1)
