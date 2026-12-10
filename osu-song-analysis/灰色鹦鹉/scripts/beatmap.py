#!/usr/bin/env python3
"""解析 osu!mania 谱面，输出音符表、BPM 时间轴与分段统计；并交叉验证 standard 图速度。"""
import csv, json, os, re, sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA, OSU_MANIA, OSU_STD, SECTIONS

OUT = DATA
os.makedirs(OUT, exist_ok=True)


def parse_mania(path):
    raw = open(path, encoding='utf-8-sig').read()
    timing = []
    for line in raw.split('[TimingPoints]')[1].split('[Colours]')[0].strip().splitlines():
        p = line.split(',')
        if len(p) >= 7:
            timing.append({'time': int(p[0]), 'beatLength': float(p[1]),
                           'uninherited': p[6] == '1', 'sv': float(p[1])})
    notes = []
    body = raw.split('[HitObjects]')[1].strip()
    for line in body.splitlines():
        if not line.strip():
            continue
        p = line.split(',')
        x, t, typ = int(p[0]), int(p[2]), int(p[3])
        lane = min(3, max(0, x * 4 // 512))
        is_hold = bool(typ & 128)
        end = int(p[5].split(':')[0]) if is_hold else t
        notes.append({'time': t, 'end': end, 'lane': lane,
                      'hold': is_hold, 'duration': end - t})
    notes.sort(key=lambda n: (n['time'], n['lane']))
    return timing, notes


def bpm_at(t_ms, timing):
    bpm = None
    for tp in timing:
        if tp['uninherited'] and tp['time'] <= t_ms:
            bpm = 60000 / tp['beatLength']
    return bpm


def parse_standard_timing(path):
    raw = open(path, encoding='utf-8-sig').read()
    pts = []
    for line in raw.split('[TimingPoints]')[1].split('[Colours]')[0].strip().splitlines():
        p = line.split(',')
        if len(p) >= 7 and p[6] == '1':
            pts.append({'time': int(p[0]), 'bpm': round(60000 / float(p[1]), 2)})
    return pts


def main():
    timing, notes = parse_mania(OSU_MANIA)

    with open(os.path.join(OUT, 'notes.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['time_ms', 'end_ms', 'lane', 'is_hold', 'duration_ms'])
        for n in notes:
            w.writerow([n['time'], n['end'], n['lane'], int(n['hold']), n['duration']])

    rows = []
    for name, a, b in SECTIONS:
        sub = [n for n in notes if a * 1000 <= n['time'] < b * 1000]
        dur = b - a
        lanes = Counter(n['lane'] for n in sub)
        ts = Counter(n['time'] for n in sub)
        rows.append({
            'section': name, 'start': a, 'end': b, 'duration_s': round(dur, 2),
            'notes': len(sub), 'nps': round(len(sub) / dur, 2) if dur else 0,
            'holds': sum(1 for n in sub if n['hold']),
            'hold_pct': round(100 * sum(1 for n in sub if n['hold']) / len(sub), 1) if sub else 0,
            'chord_pct': round(100 * sum(1 for n in sub if ts[n['time']] > 1) / len(sub), 1) if sub else 0,
            'max_chord': max(ts.values()) if ts else 0,
            'lane0': lanes[0], 'lane1': lanes[1], 'lane2': lanes[2], 'lane3': lanes[3],
            'bpm': round(bpm_at(int(a * 1000) + 1, timing) or 0, 1),
        })

    bins = []
    for s in range(0, 199, 2):
        sub = [n for n in notes if s * 1000 <= n['time'] < (s + 2) * 1000]
        bins.append({'t': s, 'notes': len(sub), 'nps': round(len(sub) / 2, 2)})

    std_timing = parse_standard_timing(OSU_STD)
    std_bpms = Counter(round(p['bpm'], 1) for p in std_timing)

    summary = {
        'total_notes': len(notes),
        'holds': sum(1 for n in notes if n['hold']),
        'taps': sum(1 for n in notes if not n['hold']),
        'hold_ratio': round(100 * sum(1 for n in notes if n['hold']) / len(notes), 1),
        'first_note_ms': notes[0]['time'],
        'last_note_ms': notes[-1]['time'],
        'uninherited_points': [{'time': p['time'], 'bpm': round(60000 / p['beatLength'], 3)}
                               for p in timing if p['uninherited']],
        'inherited_points': len([p for p in timing if not p['uninherited']]),
        'timing_points': timing,
        'sections': rows,
        'density_2s': bins,
        'standard_crosscheck': {
            'uninherited_points': len(std_timing),
            'bpm_counts': dict(std_bpms.most_common(8)),
            'first_time': std_timing[0]['time'] if std_timing else None,
        },
    }
    json.dump(summary, open(os.path.join(OUT, 'beatmap_stats.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)

    print('notes', len(notes), 'holds', summary['holds'], f"({summary['hold_ratio']}%)",
          'first', notes[0]['time'], 'last', notes[-1]['time'])
    print('uninherited', summary['uninherited_points'], 'inherited', summary['inherited_points'])
    print('standard timing:', summary['standard_crosscheck'])
    for r in rows:
        print(f"{r['section']:<22} {r['start']:>6.1f}-{r['end']:<6.1f} "
              f"nps={r['nps']:>4.1f} hold={r['hold_pct']:>4.1f}% chord={r['chord_pct']:>4.1f}% "
              f"notes={r['notes']}")


if __name__ == '__main__':
    main()
