#!/usr/bin/env python3
"""解析 osu!mania 谱面，输出音符表、BPM 时间轴与分段统计。"""
import csv, json, re, os
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OSU = os.path.join(ROOT, 'extracted',
                   'Jin Chengzhi feat. Rainbow Chamber Singers - WHERE DID YOU SLEEP LAST NIGHT ER (datoujia) [Insane].osu')
OUT = os.path.join(ROOT, 'data')

SECTIONS = [
    ('S0 序奏', 0, 37.75),
    ('S1 主歌一：没带钥匙', 37.75, 81.09),
    ('S2 主歌二：地毯与花园', 81.09, 142.22),
    ('S3 慢板：凛冽的风', 142.22, 217.89),
    ('S4 转场', 217.89, 220.31),
    ('S5 器乐间奏', 220.31, 246.75),
    ('S6 配一把', 246.75, 264.25),
    ('S7 英文副歌', 264.25, 322.89),
    ('S8 尾声', 322.89, 333.19),
]


def parse():
    raw = open(OSU, encoding='utf-8-sig').read()
    timing_txt = re.search(r'\[TimingPoints\](.*?)\[Colours\]', raw, re.S).group(1)
    timing = []
    for line in timing_txt.strip().splitlines():
        p = line.split(',')
        if len(p) >= 7 and p[6] == '1':
            t = int(p[0])
            beat = float(p[1])
            timing.append({'time': t, 'bpm': 60000 / beat, 'beatLength': beat})
    timing.sort(key=lambda x: x['time'])

    notes = []
    in_hit = False
    for line in raw.splitlines():
        if line.strip() == '[HitObjects]':
            in_hit = True
            continue
        if not in_hit or not line.strip():
            continue
        p = line.split(',')
        x, y, t, typ = int(p[0]), int(p[1]), int(p[2]), int(p[3])
        lane = min(3, max(0, x * 4 // 512))
        is_hold = bool(typ & 128)
        end = int(p[5].split(':')[0]) if is_hold else t
        notes.append({'time': t, 'end': end, 'lane': lane,
                      'hold': is_hold, 'duration': end - t})
    notes.sort(key=lambda n: n['time'])
    return timing, notes, raw


def bpm_at(t, timing):
    cur = timing[0]
    for tp in timing:
        if tp['time'] <= t:
            cur = tp
        else:
            break
    return cur['bpm']


def main():
    os.makedirs(OUT, exist_ok=True)
    timing, notes, raw = parse()

    # 音符表
    with open(os.path.join(OUT, 'notes.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['time_ms', 'end_ms', 'lane', 'is_hold', 'duration_ms'])
        for n in notes:
            w.writerow([n['time'], n['end'], n['lane'], int(n['hold']), n['duration']])

    # 同时刻多押（chord）
    ts = Counter(n['time'] for n in notes)
    chord_notes = sum(v for v in ts.values() if v > 1)

    # 分段统计
    rows = []
    for name, s, e in SECTIONS:
        s_ms, e_ms = s * 1000, e * 1000
        sub = [n for n in notes if s_ms <= n['time'] < e_ms]
        dur = e - s
        lanes = Counter(n['lane'] for n in sub)
        rows.append({
            'section': name, 'start': s, 'end': e, 'duration_s': round(dur, 2),
            'notes': len(sub), 'nps': round(len(sub) / dur, 2) if dur else 0,
            'holds': sum(1 for n in sub if n['hold']),
            'hold_pct': round(100 * sum(1 for n in sub if n['hold']) / len(sub), 1) if sub else 0,
            'lane0': lanes[0], 'lane1': lanes[1], 'lane2': lanes[2], 'lane3': lanes[3],
            'bpm': round(bpm_at(s_ms, timing), 1),
        })

    # 2 秒窗密度
    bins = []
    for s in range(0, 334, 2):
        sub = [n for n in notes if s * 1000 <= n['time'] < (s + 2) * 1000]
        bins.append({'t': s, 'notes': len(sub), 'nps': len(sub) / 2})

    summary = {
        'total_notes': len(notes),
        'holds': sum(1 for n in notes if n['hold']),
        'circles': sum(1 for n in notes if not n['hold']),
        'first_note': notes[0]['time'],
        'last_note': notes[-1]['time'],
        'chord_notes': chord_notes,
        'chord_groups': sum(1 for v in ts.values() if v > 1),
        'max_chord': max(ts.values()),
        'timing_points': timing,
        'sections': rows,
        'density_2s': bins,
    }
    json.dump(summary, open(os.path.join(OUT, 'beatmap_stats.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in summary.items() if k not in ('sections', 'density_2s', 'timing_points')},
                     ensure_ascii=False, indent=1))
    for r in rows:
        print(r)


if __name__ == '__main__':
    main()
