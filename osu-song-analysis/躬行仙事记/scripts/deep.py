#!/usr/bin/env python3
"""逐句/逐字对齐、长条与和弦分布、节奏量化、最密窗口。"""
import csv, json, os, sys
from collections import Counter
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA, SECTIONS, KIAI_SPANS, parse_yrc, load_notes

BPM = 126.0
BEAT_MS = 60000 / BPM


def stats(sub, dur, keys=7):
    if not sub or dur <= 0:
        return {'notes': 0, 'nps': 0.0, 'hold_pct': 0.0, 'chord_pct': 0.0,
                'lanes': {k: 0 for k in range(keys)}}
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


def sung_end(ln):
    if ln['words']:
        return max(w['t'] + w['dur'] for w in ln['words'])
    return ln['end']


def main():
    notes = load_notes()
    lyrics = parse_yrc(os.path.join(DATA, 'gongxing.yrc'))
    ac = json.load(open(os.path.join(DATA, 'acoustic.json'), encoding='utf-8'))
    per_sec = {r['t']: r for r in ac['per_second']}

    def vocal_mean(a, b):
        vals = [per_sec[t]['vocal_db'] for t in range(int(a), int(np.ceil(b)))
                if t in per_sec and per_sec[t]['vocal_db'] is not None]
        return round(float(np.mean(vals)), 2) if vals else None

    # 逐句：用「实际演唱区间」（首字起点 → 末字结束），避免把间奏算进歌词
    line_rows = []
    for ln in lyrics:
        a, b = ln['start'], min(sung_end(ln), 217.2)
        if b - a < 0.1:
            b = a + 0.1
        sub = [n for n in notes if a <= n['t'] < b]
        st = stats(sub, b - a)
        line_rows.append({
            'start': round(a, 2), 'sung_end': round(b, 2),
            'line_dur': round(ln['end'] - ln['start'], 2),
            'lyric': ln['text'],
            'chars': len(ln['text'].replace(' ', '')),
            'vocal_db': vocal_mean(a, b),
            **st,
        })
    with open(os.path.join(DATA, 'lyric_alignment.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(line_rows[0].keys()))
        w.writeheader()
        w.writerows(line_rows)

    # 逐字：当前字起点 → 下一个字起点；最后一个字用实际演唱结束
    word_rows = []
    for ln in lyrics:
        ws = ln['words']
        lend = min(sung_end(ln), 217.2)
        for j, wd in enumerate(ws):
            a = wd['t']
            b = ws[j + 1]['t'] if j + 1 < len(ws) else lend
            if b - a < 0.05:
                b = a + 0.05
            sub = [n for n in notes if a <= n['t'] < b]
            local = [n for n in notes if a - 0.25 <= n['t'] < b + 0.25]
            st = stats(sub, b - a)
            word_rows.append({
                'start': round(a, 3), 'end': round(b, 3), 'word': wd['tx'].strip(),
                'char_dur_ms': int(round(wd['dur'] * 1000)), 'line': ln['text'],
                'notes': st['notes'],
                'notes_per_char': round(st['notes'] / max(1, len(wd['tx'].strip())), 2),
                'local_nps': round(len(local) / (b - a + 0.5), 2),
                'hold_pct': st['hold_pct'], 'chord_pct': st['chord_pct'],
            })
    with open(os.path.join(DATA, 'word_alignment.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(word_rows[0].keys()))
        w.writeheader()
        w.writerows(word_rows)

    durs = np.array([n['dur'] for n in notes if n['hold']])
    hold_stats = {
        'count': int(len(durs)),
        'ratio_pct': round(100 * len(durs) / len(notes), 1),
        'quantiles_ms': {q: int(np.percentile(durs, q)) for q in [5, 10, 25, 50, 75, 90, 95, 99]},
        'under_250ms': int((durs < 250).sum()),
        'under_500ms': int((durs < 500).sum()),
        'over_1000ms': int((durs > 1000).sum()),
        'max_ms': int(durs.max()),
    }

    ts = Counter(n['t'] for n in notes)
    chord_sizes = Counter(ts.values())

    times = sorted(set(n['t'] for n in notes))
    iois = np.array([(b - a) * 1000 for a, b in zip(times, times[1:])
                     if 0 < (b - a) * 1000 < BEAT_MS * 1.05])
    grid = Counter()
    for x in iois:
        frac = x / BEAT_MS
        for name, v in [('1/4', 1), ('1/8', 0.5), ('1/12', 1 / 3), ('1/16', 0.25), ('1/24', 1 / 6)]:
            if abs(frac - v) < 0.06 * v + 0.02:
                grid[name] += 1
                break
        else:
            grid['其他'] += 1

    bins = []
    for s in range(0, 218, 2):
        sub = [n for n in notes if s <= n['t'] < s + 2]
        bins.append({'t': s, 'notes': len(sub)})
    top_bins = sorted(bins, key=lambda x: -x['notes'])[:12]

    top_words = sorted([w for w in word_rows if len(w['word']) >= 1 and w['notes'] >= 3],
                       key=lambda x: -x['notes_per_char'])[:20]
    longest_words = sorted(word_rows, key=lambda x: -x['char_dur_ms'])[:10]

    # 段落间谱面织体变化
    sec_texture = []
    for name, a, b in SECTIONS:
        sub = [n for n in notes if a <= n['t'] < b]
        if not sub:
            continue
        st = stats(sub, b - a)
        sec_texture.append({'section': name, 'start': a, 'end': b, **st})

    # KIAI 区 / 非 KIAI 区：谱面 + 声学对比
    def in_kiai(t):
        return any(a <= t < b for a, b in KIAI_SPANS)

    def block_profile(cond, dur):
        sub = [n for n in notes if cond(n['t'])]
        rows = [per_sec[t] for t in per_sec if cond(t + 0.5)]
        vv = [r['vocal_db'] for r in rows if r['vocal_db'] is not None]
        st = stats(sub, dur)
        return {
            'duration_s': round(dur, 2), 'notes': len(sub), 'nps': st['nps'],
            'hold_pct': st['hold_pct'], 'chord_pct': st['chord_pct'], 'max_chord': st['max_chord'],
            'rms_db': round(float(np.mean([r['rms_db'] for r in rows])), 2),
            'centroid': round(float(np.mean([r['centroid'] for r in rows])), 1),
            'low_pct': round(float(np.mean([r['low_pct'] for r in rows])), 1),
            'high_pct': round(float(np.mean([r['high_pct'] for r in rows])), 1),
            'vocal_db': round(float(np.mean(vv)), 2) if vv else None,
        }

    total_span = 217.206
    kiai_dur = sum(b - a for a, b in KIAI_SPANS)
    kiai_compare = {
        'kiai': block_profile(in_kiai, kiai_dur),
        'non_kiai': block_profile(lambda t: 0 <= t < total_span and not in_kiai(t), total_span - kiai_dur),
    }

    # 各段节奏网格分布
    grid_by_section = []
    for name, a, b in SECTIONS:
        c = Counter()
        for t0, x in zip(times, [0] + [ (q - p) * 1000 for p, q in zip(times, times[1:]) ]):
            if not (a <= t0 < b) or not (0 < x < BEAT_MS * 1.05):
                continue
            frac = x / BEAT_MS
            for gname, v in [('1/4', 1), ('1/8', 0.5), ('1/12', 1 / 3),
                             ('1/16', 0.25), ('1/24', 1 / 6)]:
                if abs(frac - v) < 0.06 * v + 0.02:
                    c[gname] += 1
                    break
            else:
                c['其他'] += 1
        grid_by_section.append({'section': name, 'start': a, 'end': b, **dict(c)})

    out = {
        'bpm': BPM,
        'hold_stats': hold_stats,
        'chord_size_counts': dict(sorted(chord_sizes.items())),
        'ioi_quantization': dict(grid.most_common()),
        'ioi_median_ms': int(np.median(iois)),
        'ioi_by_section': grid_by_section,
        'top_2s_windows': top_bins,
        'top_density_words': [{'word': w['word'], 'start': w['start'], 'notes': w['notes'],
                               'notes_per_char': w['notes_per_char'], 'local_nps': w['local_nps'],
                               'hold_pct': w['hold_pct'], 'chord_pct': w['chord_pct'],
                               'line': w['line']} for w in top_words],
        'longest_words': [{'word': w['word'], 'start': w['start'], 'dur_ms': w['char_dur_ms'],
                           'notes': w['notes'], 'line': w['line']} for w in longest_words],
        'section_texture': sec_texture,
        'kiai_compare': kiai_compare,
    }
    json.dump(out, open(os.path.join(DATA, 'pattern_stats.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in out.items()
                      if k not in ('top_density_words', 'longest_words', 'section_texture',
                                   'ioi_by_section')},
                     ensure_ascii=False, indent=1))
    print('\nKIAI vs 非 KIAI:', json.dumps(kiai_compare, ensure_ascii=False))
    print('\nTOP words by notes/char:')
    for w in top_words[:12]:
        print(f"  {w['start']:>6.2f} notes={w['notes']:>2} ({w['notes_per_char']:.1f}/字) "
              f"local={w['local_nps']:>5.1f} nps chord={w['chord_pct']:>4.1f}%  "
              f"{w['word']}   | {w['line']}")
    print('\nLongest words:')
    for w in longest_words[:6]:
        print(f"  {w['start']:>6.2f} {w['char_dur_ms']:>5} ms notes={w['notes']:>2} {w['word']} | {w['line']}")


if __name__ == '__main__':
    main()
