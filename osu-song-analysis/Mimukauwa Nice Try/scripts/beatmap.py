#!/usr/bin/env python3
"""解析主谱（Lude Zako 4K mania）与其余 8 张参考谱，输出音符表、分段统计与跨模式横评。"""
import csv, json, os, sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (DATA, OSU_MAIN, OSU_LUDE_LI, OSU_KORI, OSU_STD, SECTIONS,
                    KIAI_SPANS, parse_mania, parse_std, parse_meta,
                    note_stats, bpm_at, BEAT_MS)

OUT = DATA
os.makedirs(OUT, exist_ok=True)


def ma_stats(notes, keys, timeline):
    rows = []
    for name, a, b in SECTIONS:
        sub = [n for n in notes if a * 1000 <= n['time'] < b * 1000]
        dur = b - a
        st = note_stats([{'t': n['time'] / 1000, 'lane': n['lane'], 'hold': n['hold']} for n in sub], dur, keys)
        kiai_s = sum(max(0, min(b, kb) - max(a, ka)) for ka, kb in KIAI_SPANS)
        rows.append({
            'section': name, 'start': a, 'end': b, 'duration_s': round(dur, 2),
            'notes': st['notes'], 'nps': st['nps'],
            'holds': sum(1 for n in sub if n['hold']),
            'hold_pct': st['hold_pct'], 'chord_pct': st['chord_pct'],
            'max_chord': st['max_chord'],
            'kiai_pct': round(100 * kiai_s / dur, 1) if dur else 0,
            'lanes': [Counter(n['lane'] for n in sub).get(i, 0) for i in range(keys)],
            'bpm': round(bpm_at(int(a * 1000) + 1, timeline) or 0, 1),
            'holdextra': None,
        })
        rows[-1].pop('holdextra')
    return rows


def ma_overall(notes, timing, keys, label, meta):
    ts = Counter(n['time'] for n in notes)
    dur = (notes[-1]['time'] - notes[0]['time']) / 1000
    svs = sorted({round(-100 / p['beatLength'], 3) for p in timing
                  if not p['uninherited'] and p['beatLength'] < 0})
    return {
        'label': label, 'mode': 'mania', 'keys': keys, 'objects': len(notes),
        'notes': len(notes),
        'holds': sum(1 for n in notes if n['hold']),
        'hold_ratio': round(100 * sum(1 for n in notes if n['hold']) / len(notes), 1),
        'first_s': round(notes[0]['time'] / 1000, 3),
        'last_s': round(notes[-1]['time'] / 1000, 3),
        'duration_s': round(dur, 2),
        'avg_nps': round(len(notes) / dur, 2),
        'chord_pct': round(100 * sum(1 for n in notes if ts[n['time']] > 1) / len(notes), 1),
        'max_chord': max(ts.values()) if ts else 0,
        'uninherited': [{'t': p['time'], 'bpm': round(60000 / p['beatLength'], 3)}
                        for p in timing if p['uninherited']],
        'inherited': sum(1 for p in timing if not p['uninherited']),
        'sv_multipliers': svs,
        'sv_min': min(svs) if svs else None,
        'sv_max': max(svs) if svs else None,
        'kiai_spans_s': meta['kiai_spans_s'],
        'bookmarks': len(meta['bookmarks_ms']),
        'breaks_s': [(round(a / 1000, 3), round(b / 1000, 3)) for a, b in meta['breaks_ms']],
        'lanes': [Counter(n['lane'] for n in notes).get(i, 0) for i in range(keys)],
    }


def std_overall(path, label):
    timing, objs = parse_std(path)
    meta = parse_meta(path)
    ts = Counter(o['time'] for o in objs)
    kinds = Counter(o['kind'] for o in objs)
    dur = (objs[-1]['time'] - objs[0]['time']) / 1000 if len(objs) > 1 else 0
    svs = sorted({round(-100 / p['beatLength'], 3) for p in timing
                  if not p['uninherited'] and p['beatLength'] < 0})
    secs = []
    for name, a, b in SECTIONS:
        sub = [o for o in objs if a * 1000 <= o['time'] < b * 1000]
        secs.append({
            'section': name, 'start': a, 'end': b, 'duration_s': round(b - a, 2),
            'objects': len(sub), 'nps': round(len(sub) / (b - a), 2) if b > a else 0,
            'slider_pct': round(100 * sum(1 for o in sub if o['kind'] == 'slider') / len(sub), 1) if sub else 0,
        })
    return {
        'label': label, 'mode': 'std', 'keys': 0, 'objects': len(objs),
        'circles': kinds.get('circle', 0), 'sliders': kinds.get('slider', 0),
        'spinners': kinds.get('spinner', 0),
        'slider_ratio': round(100 * kinds.get('slider', 0) / len(objs), 1) if objs else 0,
        'first_s': round(objs[0]['time'] / 1000, 3) if objs else None,
        'last_s': round(objs[-1]['time'] / 1000, 3) if objs else None,
        'duration_s': round(dur, 2),
        'avg_nps': round(len(objs) / dur, 2) if dur else 0,
        'chord_pct': round(100 * sum(1 for o in objs if ts[o['time']] > 1) / len(objs), 1) if objs else 0,
        'max_chord': max(ts.values()) if ts else 0,
        'uninherited': [{'t': p['time'], 'bpm': round(60000 / p['beatLength'], 3)}
                        for p in timing if p['uninherited']],
        'inherited': sum(1 for p in timing if not p['uninherited']),
        'sv_multipliers': svs,
        'sv_min': min(svs) if svs else None,
        'sv_max': max(svs) if svs else None,
        'kiai_spans_s': meta['kiai_spans_s'],
        'bookmarks': len(meta['bookmarks_ms']),
        'breaks_s': [(round(a / 1000, 3), round(b / 1000, 3)) for a, b in meta['breaks_ms']],
        'sections': secs,
    }


def main():
    timing, notes, keys = parse_mania(OSU_MAIN)
    meta = parse_meta(OSU_MAIN)

    with open(os.path.join(OUT, 'notes.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['time_ms', 'end_ms', 'lane', 'keys', 'is_hold', 'duration_ms'])
        for n in notes:
            w.writerow([n['time'], n['end'], n['lane'], keys, int(n['hold']), n['duration']])

    rows = ma_stats(notes, keys, timing)

    bins = []
    for s in range(0, 204, 2):
        sub = [n for n in notes if s * 1000 <= n['time'] < (s + 2) * 1000]
        bins.append({'t': s, 'notes': len(sub), 'nps': round(len(sub) / 2, 2)})

    main_info = ma_overall(notes, timing, keys, 'Lude Zako 4K', meta)

    refs = []
    t_li, n_li, k_li = parse_mania(OSU_LUDE_LI)
    refs.append(ma_overall(n_li, t_li, k_li, 'Lude Light Insane 4K', parse_meta(OSU_LUDE_LI)))
    t_k, n_k, k_k = parse_mania(OSU_KORI)
    refs.append(ma_overall(n_k, t_k, k_k, "KoriVRC's Nice Try 4K", parse_meta(OSU_KORI)))
    for label, path in OSU_STD:
        refs.append(std_overall(path, label))

    summary = {
        'main': main_info,
        'timing_points': timing,
        'bookmarks_ms': meta['bookmarks_ms'],
        'bookmarks_s': [round(x / 1000, 3) for x in meta['bookmarks_ms']],
        'kiai_spans_s': meta['kiai_spans_s'],
        'sections': rows,
        'density_2s': bins,
        'reference_charts': refs,
    }
    json.dump(summary, open(os.path.join(OUT, 'beatmap_stats.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)

    m = main_info
    print('MAIN', m['label'], m['notes'], 'holds', m['holds'], f"({m['hold_ratio']}%)",
          'first', m['first_s'], 'last', m['last_s'], 'avg nps', m['avg_nps'], 'chord', m['chord_pct'], '%')
    print('uninherited', m['uninherited'], 'inherited', m['inherited'], 'SV', m['sv_multipliers'])
    print('bookmarks', len(meta['bookmarks_ms']), [round(x / 1000, 3) for x in meta['bookmarks_ms']][:8], '...')
    print('kiai', meta['kiai_spans_s'], 'breaks', m['breaks_s'])
    for r in rows:
        print(f"{r['section']:<34} {r['start']:>6.1f}-{r['end']:<6.1f} "
              f"nps={r['nps']:>5.2f} hold={r['hold_pct']:>4.1f}% chord={r['chord_pct']:>4.1f}% "
              f"maxch={r['max_chord']} kiai={r['kiai_pct']:>4.0f}% n={r['notes']}")
    print('\nREFS:')
    for r in refs:
        extra = (f"sliders={r.get('sliders', 0)} ({r.get('slider_ratio', 0)}%)"
                 if r['mode'] == 'std' else f"LN={r['holds']} ({r['hold_ratio']}%)")
        print(f"  {r['label']:<42} {r['mode']:<5} objs={r['objects']:>4} {extra:<22} "
              f"avg={r['avg_nps']:>4.2f}nps inh={r['inherited']:>3} "
              f"SV={r.get('sv_min')}~{r.get('sv_max')} kiai={r['kiai_spans_s']}")


if __name__ == '__main__':
    main()
