#!/usr/bin/env python3
"""解析 7K 主谱与参考谱，输出音符表、分段统计与多谱面横评。"""
import csv, json, os, sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (DATA, OSU_MAIN, OSU_4K, OSU_7K, OSU_AI, SECTIONS,
                    KIAI_SPANS, parse_mania, parse_meta)

OUT = DATA
os.makedirs(OUT, exist_ok=True)


def bpm_at(t_ms, timing):
    bpm = None
    for tp in timing:
        if tp['uninherited'] and tp['time'] <= t_ms:
            bpm = 60000 / tp['beatLength']
    return bpm


def sec_stats(notes, keys, timeline):
    rows = []
    for name, a, b in SECTIONS:
        sub = [n for n in notes if a * 1000 <= n['time'] < b * 1000]
        dur = b - a
        lanes = Counter(n['lane'] for n in sub)
        ts = Counter(n['time'] for n in sub)
        kiai_s = sum(max(0, min(b, kb) - max(a, ka)) for ka, kb in KIAI_SPANS)
        rows.append({
            'section': name, 'start': a, 'end': b, 'duration_s': round(dur, 2),
            'notes': len(sub), 'nps': round(len(sub) / dur, 2) if dur else 0,
            'holds': sum(1 for n in sub if n['hold']),
            'hold_pct': round(100 * sum(1 for n in sub if n['hold']) / len(sub), 1) if sub else 0,
            'chord_pct': round(100 * sum(1 for n in sub if ts[n['time']] > 1) / len(sub), 1) if sub else 0,
            'max_chord': max(ts.values()) if ts else 0,
            'kiai_pct': round(100 * kiai_s / dur, 1) if dur else 0,
            'lanes': [lanes.get(i, 0) for i in range(keys)],
            'bpm': round(bpm_at(int(a * 1000) + 1, timeline) or 0, 1),
        })
    return rows


def overall(notes, timing, keys, label):
    ts = Counter(n['time'] for n in notes)
    dur = (notes[-1]['time'] - notes[0]['time']) / 1000
    return {
        'label': label, 'keys': keys, 'notes': len(notes),
        'holds': sum(1 for n in notes if n['hold']),
        'hold_ratio': round(100 * sum(1 for n in notes if n['hold']) / len(notes), 1),
        'first_s': round(notes[0]['time'] / 1000, 3),
        'last_s': round(notes[-1]['time'] / 1000, 3),
        'avg_nps': round(len(notes) / dur, 2),
        'chord_pct': round(100 * sum(1 for n in notes if ts[n['time']] > 1) / len(notes), 1),
        'max_chord': max(ts.values()) if ts else 0,
        'uninherited': [{'t': p['time'], 'bpm': round(60000 / p['beatLength'], 3)}
                        for p in timing if p['uninherited']],
        'inherited': sum(1 for p in timing if not p['uninherited']),
        'lanes': [Counter(n['lane'] for n in notes).get(i, 0) for i in range(keys)],
    }


def main():
    timing, notes, keys = parse_mania(OSU_MAIN)

    with open(os.path.join(OUT, 'notes.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['time_ms', 'end_ms', 'lane', 'keys', 'is_hold', 'duration_ms'])
        for n in notes:
            w.writerow([n['time'], n['end'], n['lane'], keys, int(n['hold']), n['duration']])

    rows = sec_stats(notes, keys, timing)

    bins = []
    for s in range(0, 220, 2):
        sub = [n for n in notes if s * 1000 <= n['time'] < (s + 2) * 1000]
        bins.append({'t': s, 'notes': len(sub), 'nps': round(len(sub) / 2, 2)})

    meta = parse_meta(OSU_MAIN)
    summary = {
        'main': overall(notes, timing, keys, 'Hoshimegu Mio 7K'),
        'timing_points': timing,
        'bookmarks_ms': meta['bookmarks_ms'],
        'bookmarks_s': [round(x / 1000, 3) for x in meta['bookmarks_ms']],
        'kiai_spans_s': meta['kiai_spans_s'],
        'sections': rows,
        'density_2s': bins,
        'reference_charts': [],
    }
    for path, label in [(OSU_4K, 'Scker075 4K Hard'), (OSU_7K, 'Scker075 7K Hard'),
                        (OSU_AI, 'Mapperatorinator 4K (AI)')]:
        t2, n2, k2 = parse_mania(path)
        summary['reference_charts'].append(overall(n2, t2, k2, label))

    json.dump(summary, open(os.path.join(OUT, 'beatmap_stats.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)

    m = summary['main']
    print('notes', m['notes'], 'holds', m['holds'], f"({m['hold_ratio']}%)",
          'first', m['first_s'], 'last', m['last_s'], 'avg nps', m['avg_nps'])
    print('uninherited', m['uninherited'], 'inherited', m['inherited'])
    print('bookmarks', meta['bookmarks_ms'])
    print('kiai', meta['kiai_spans_s'])
    for r in rows:
        print(f"{r['section']:<30} {r['start']:>6.1f}-{r['end']:<6.1f} "
              f"nps={r['nps']:>5.1f} hold={r['hold_pct']:>4.1f}% chord={r['chord_pct']:>4.1f}% "
              f"maxchord={r['max_chord']} kiai={r['kiai_pct']:>4.0f}% notes={r['notes']}")
    for r in summary['reference_charts']:
        print(f"REF {r['label']:<26} {r['keys']}K {r['notes']:>5} notes  hold {r['hold_ratio']:>4.1f}%  "
              f"avg {r['avg_nps']:>4.1f} nps  chord {r['chord_pct']:>4.1f}%  last {r['last_s']}")


if __name__ == '__main__':
    main()
