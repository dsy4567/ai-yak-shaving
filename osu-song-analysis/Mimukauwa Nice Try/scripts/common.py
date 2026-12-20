#!/usr/bin/env python3
"""公共配置与解析工具（《Mimukauwa Nice Try》）。"""
import csv, json, os, re
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
CHARTS = os.path.join(ROOT, 'charts')
EX_LUDE = os.path.join(ROOT, 'extracted', 'lude')
EX_NEK = os.path.join(ROOT, 'extracted', 'nekathe')
AUDIO_OSU = os.path.join(EX_LUDE, 'audio.ogg')
AUDIO_NE = os.path.join(ROOT, 'audio', 'original320.mp3')
VIDEO_MAIN = os.path.join(EX_LUDE, 'video.mp4')
VIDEO_ALT = os.path.join(EX_NEK, 'video.avi')

OSU_MAIN = os.path.join(EX_LUDE, 'Nunununununununununununununununu - Mimukauwa Nice Try (Lude) [Zako].osu')
OSU_LUDE_LI = os.path.join(EX_LUDE, 'Nunununununununununununununununu - Mimukauwa Nice Try (Lude) [Light Insane].osu')
OSU_KORI = os.path.join(EX_NEK, "Nunununununununununununununununu - Mimukauwa Nice Try (Nekathe) [KoriVRC's Nice Try].osu")
OSU_STD = [
    ('Normal', os.path.join(EX_NEK, 'Nunununununununununununununununu - Mimukauwa Nice Try (Nekathe) [Normal].osu')),
    ('Hard', os.path.join(EX_NEK, 'Nunununununununununununununununu - Mimukauwa Nice Try (Nekathe) [Hard].osu')),
    ("OnLoong's Uno!", os.path.join(EX_NEK, "Nunununununununununununununununu - Mimukauwa Nice Try (Nekathe) [OnLoong's Uno!].osu")),
    ("Rebo's +2 +2 +2 +2 +2 +2 +2 +2 +4 +4 +4 +4", os.path.join(EX_NEK, "Nunununununununununununununununu - Mimukauwa Nice Try (Nekathe) [Rebo's +2 +2 +2 +2 +2 +2 +2 +2 +4 +4 +4 +4].osu")),
    ("Toro Inoue's Dynamite Insane", os.path.join(EX_NEK, "Nunununununununununununununununu - Mimukauwa Nice Try (Nekathe) [Toro Inoue's Dynamite Insane].osu")),
    ("You're an idiot : )", os.path.join(EX_NEK, "Nunununununununununununununununu - Mimukauwa Nice Try (Nekathe) [You're an idiot  )].osu")),
]

# 网易云音频比 osu 谱面音频短约 6.511 s（同一母带，恒定偏移，实测 r≈0.997）
NETEASE_OFFSET = 6.511
BPM = 126.0
BEAT_MS = 60000.0 / BPM  # 476.190 ms

# 主谱（Lude Zako）的分段：按歌词结构 + 书签/KIAI 边界手工锚定（单位秒，osu 时间轴）
SECTIONS = [
    ('S0 引子：无谱面', 0.000, 11.467),
    ('S1 开局挑衅：おやぁ～見せて', 11.467, 34.326),
    ('S2 反嘲：い・く・じ・な・し～GAME SET', 34.326, 55.031),
    ('S3 副歌一：ナイストライ～33-4', 55.031, 69.801),
    ('S4 间奏一：33.5s 纯器乐', 69.801, 102.401),
    ('S5 第二段挑衅：手札出さねえの～はいぼくしゃ', 102.401, 132.801),
    ('S6 副歌二：ジャケェラ～ざぁーこ', 132.801, 161.261),
    ('S7 最终回合：たわいない最終回～33-4', 161.261, 168.781),
    ('S8 间奏二：10s 纯器乐', 168.781, 178.741),
    ('S9 败北宣言：負けちゃお～敗北宣言', 178.741, 187.026),
    ('S10 静默 break：无声段', 187.026, 196.099),
    ('S11 终曲：うわぁ～fade out', 196.099, 202.000),
]
END = 202.0
KIAI_SPANS = [(41.943, 57.181), (133.371, 148.609)]


def parse_meta(path):
    """读取书签、KIAI 区间与 break（单位 ms / 秒）。"""
    raw = open(path, encoding='utf-8-sig').read()
    bm_line = re.search(r'^Bookmarks:(.*)$', raw, re.M)
    bms = []
    if bm_line and bm_line.group(1).strip():
        for x in bm_line.group(1).split(','):
            x = x.strip()
            if x and re.match(r'^\d+(?:\.\d+)?$', x):
                bms.append(round(float(x)))
    kiai, on = [], None
    tsec = raw.split('[TimingPoints]')[1]
    m = re.search(r'^\[[A-Za-z]+\]\s*$', tsec, re.M)
    if m:
        tsec = tsec[:m.start()]
    for line in tsec.strip().splitlines():
        p = line.split(',')
        if len(p) < 8:
            continue
        try:
            t, eff = round(float(p[0])), int(p[7])
        except ValueError:
            continue
        if eff & 1 and on is None:
            on = t
        elif not (eff & 1) and on is not None:
            kiai.append((on, t))
            on = None
    ev = raw.split('[Events]')[1]
    m = re.search(r'^\[[A-Za-z]+\]\s*$', ev, re.M)
    if m:
        ev = ev[:m.start()]
    breaks = []
    for line in ev.splitlines():
        mm = re.match(r'^2,(\d+),(\d+)', line.strip())
        if mm:
            breaks.append((int(mm.group(1)), int(mm.group(2))))
    return {'bookmarks_ms': bms,
            'kiai_spans_s': [(round(a / 1000, 3), round(b / 1000, 3)) for a, b in kiai],
            'breaks_ms': breaks}


def parse_lrc(path):
    """解析网易云 LRC（跳过制作信息行）。返回 [{start_net, text}]，时间为秒。"""
    out = []
    for line in open(path, encoding='utf-8'):
        m = re.match(r'\[(\d+):(\d+)(?:\.(\d+))?\](.*)', line.strip())
        if not m:
            continue
        frac = m.group(3) or '0'
        t = int(m.group(1)) * 60 + int(m.group(2)) + int(frac) / (10 ** len(frac))
        txt = m.group(4).strip()
        if not txt:
            continue
        if re.search(r'^(作词|作曲|编曲|制作人)\s*:', txt):
            continue
        out.append({'start_net': round(t, 3), 'text': txt})
    return out


def parse_tlrc(path):
    """解析翻译行：{时间(两位小数): 文本}。"""
    out = {}
    if not os.path.exists(path):
        return out
    for line in open(path, encoding='utf-8'):
        m = re.match(r'\[(\d+):(\d+)(?:\.(\d+))?\](.*)', line.strip())
        if not m:
            continue
        frac = m.group(3) or '0'
        t = int(m.group(1)) * 60 + int(m.group(2)) + int(frac) / (10 ** len(frac))
        out[round(t, 2)] = m.group(4).strip()
    return out


def load_lyrics(offset=NETEASE_OFFSET):
    """读取 LRC + 翻译并平移到 osu 时间轴。返回 [{start, end, text, trans}]。"""
    lines = parse_lrc(os.path.join(DATA, 'nice.lrc'))
    trans = parse_tlrc(os.path.join(DATA, 'nice.tlrc'))
    rows = []
    for ln in lines:
        t = ln['start_net'] + offset
        rows.append({'start_net': ln['start_net'], 'start': round(t, 3),
                     'text': ln['text'], 'trans': trans.get(round(ln['start_net'], 2), '')})
    for i, r in enumerate(rows):
        r['end'] = round(rows[i + 1]['start'], 3) if i + 1 < len(rows) else END
    return rows


def parse_mania(path):
    raw = open(path, encoding='utf-8-sig').read()
    timing = []
    tsec = raw.split('[TimingPoints]')[1]
    m = re.search(r'^\[[A-Za-z]+\]\s*$', tsec, re.M)
    if m:
        tsec = tsec[:m.start()]
    for line in tsec.strip().splitlines():
        p = line.split(',')
        if len(p) >= 7:
            try:
                timing.append({'time': round(float(p[0])), 'beatLength': float(p[1]),
                               'uninherited': p[6] == '1',
                               'effects': int(p[7]) if len(p) >= 8 else 0})
            except ValueError:
                continue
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
        x, t, typ = int(float(p[0])), round(float(p[2])), int(p[3])
        lane = min(keys - 1, max(0, x * keys // 512))
        is_hold = bool(typ & 128)
        end = round(float(p[5].split(':')[0])) if is_hold and len(p) > 5 else t
        notes.append({'time': t, 'end': end, 'lane': lane,
                      'hold': is_hold, 'duration': end - t})
    notes.sort(key=lambda n: (n['time'], n['lane']))
    return timing, notes, keys


def parse_std(path):
    """解析 osu!standard 谱面：物件（圆圈/滑条/转盘）、Timing、SV 与书签。"""
    raw = open(path, encoding='utf-8-sig').read()
    timing = []
    tsec = raw.split('[TimingPoints]')[1]
    m = re.search(r'^\[[A-Za-z]+\]\s*$', tsec, re.M)
    if m:
        tsec = tsec[:m.start()]
    for line in tsec.strip().splitlines():
        p = line.split(',')
        if len(p) >= 7:
            try:
                timing.append({'time': round(float(p[0])), 'beatLength': float(p[1]),
                               'uninherited': p[6] == '1',
                               'effects': int(p[7]) if len(p) >= 8 else 0})
            except ValueError:
                continue
    objs = []
    body = raw.split('[HitObjects]')[1].strip()
    for line in body.splitlines():
        if not line.strip():
            continue
        p = line.split(',')
        if len(p) < 4:
            continue
        t, typ = round(float(p[2])), int(p[3])
        if typ & 2:
            kind = 'slider'
        elif typ & 8:
            kind = 'spinner'
        else:
            kind = 'circle'
        objs.append({'time': t, 'kind': kind})
    objs.sort(key=lambda o: o['time'])
    return timing, objs


def load_notes():
    rows = []
    for r in csv.DictReader(open(os.path.join(DATA, 'notes.csv'), encoding='utf-8')):
        rows.append({'t': int(r['time_ms']) / 1000, 'end': int(r['end_ms']) / 1000,
                     'lane': int(r['lane']), 'keys': int(r.get('keys', 4)),
                     'hold': r['is_hold'] == '1',
                     'dur': int(r['duration_ms'])})
    return rows


def section_of(t):
    for name, a, b in SECTIONS:
        if a <= t < b:
            return name
    return SECTIONS[-1][0]


def note_stats(sub, dur, keys=4):
    if not sub or dur <= 0:
        return {'notes': 0, 'nps': 0.0, 'hold_pct': 0.0, 'chord_pct': 0.0,
                'max_chord': 0, 'lanes': {k: 0 for k in range(keys)}}
    ts = Counter(round(n['t'], 3) for n in sub)
    lanes = Counter(n['lane'] for n in sub)
    return {
        'notes': len(sub),
        'nps': round(len(sub) / dur, 2),
        'hold_pct': round(100 * sum(1 for n in sub if n['hold']) / len(sub), 1),
        'chord_pct': round(100 * sum(1 for n in sub if ts[round(n['t'], 3)] > 1) / len(sub), 1),
        'max_chord': max(ts.values()) if ts else 0,
        'lanes': {k: lanes.get(k, 0) for k in range(keys)},
    }


def bpm_at(t_ms, timing):
    bpm = None
    for tp in timing:
        if tp['uninherited'] and tp['time'] <= t_ms:
            bpm = 60000 / tp['beatLength']
    return bpm
