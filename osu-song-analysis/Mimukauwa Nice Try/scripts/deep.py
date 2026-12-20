#!/usr/bin/env python3
"""逐句对齐、长条/和弦/节奏网格、段织体与 KIAI 对照。"""
import csv, json, os, sys
from collections import Counter
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (DATA, SECTIONS, KIAI_SPANS, END, BPM, BEAT_MS,
                    load_notes, load_lyrics, note_stats)


def main():
    notes = load_notes()
    lyrics = load_lyrics()
    ac = json.load(open(os.path.join(DATA, 'acoustic.json'), encoding='utf-8'))
    ps = ac['per_second']
    vs = json.load(open(os.path.join(DATA, 'video_stats.json'), encoding='utf-8'))
    cuts = vs['scene_cuts_s']

    def ac_mean(a, b, key):
        vals = [r[key] for r in ps if a <= r['t'] + 0.5 < b and r.get(key) is not None]
        return round(float(np.mean(vals)), 2) if vals else None

    # 逐句：LRC 行起点 → 下一行起点（最后一行到 END）。
    # 本曲没有逐字 YRC；若下一行隔了间奏（>5 s），按 4 s 截断窗口，
    # 避免把 33.5 s 间奏整段算进「33-4!」这一句（最后一行除外）。
    line_rows = []
    for i, ln in enumerate(lyrics):
        a = max(0.0, ln['start'])
        full_end = min(max(ln['end'], a + 0.1), END)
        gap = full_end - a
        long_gap = gap > 5.0 and i != len(lyrics) - 1
        b = min(full_end, a + 4.0) if long_gap else full_end
        sub = [n for n in notes if a <= n['t'] < b]
        st = note_stats(sub, b - a)
        line_rows.append({
            'start': round(a, 2), 'end': round(b, 2), 'dur': round(b - a, 2),
            'full_gap': round(gap, 2), 'long_gap': int(long_gap),
            'lyric': ln['text'], 'trans': ln['trans'],
            'chars': len(ln['text'].replace(' ', '')),
            'notes': st['notes'], 'nps': st['nps'],
            'hold_pct': st['hold_pct'], 'chord_pct': st['chord_pct'],
            'max_chord': st['max_chord'],
            'rms_db': ac_mean(a, b, 'rms_db'),
            'centroid': ac_mean(a, b, 'centroid'),
            'voice_pct': ac_mean(a, b, 'voice_pct'),
            'scene_cuts': sum(1 for c in cuts if a <= c < b),
        })
    with open(os.path.join(DATA, 'lyric_alignment.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(line_rows[0].keys()))
        w.writeheader()
        w.writerows(line_rows)

    # 长条时长分布
    durs = np.array([n['dur'] for n in notes if n['hold']])
    hold_stats = {
        'count': int(len(durs)),
        'ratio_pct': round(100 * len(durs) / len(notes), 1),
        'quantiles_ms': {q: int(np.percentile(durs, q)) for q in [5, 10, 25, 50, 75, 90, 95, 99]},
        'under_250ms': int((durs < 250).sum()),
        'under_500ms': int((durs < 500).sum()),
        'between_500_1000ms': int(((durs >= 500) & (durs <= 1000)).sum()),
        'over_1000ms': int((durs > 1000).sum()),
        'max_ms': int(durs.max()),
    }

    ts = Counter(n['t'] for n in notes)
    chord_sizes = Counter(ts.values())

    # 节奏网格：相邻音符起始点 IOI 相对 126 BPM 拍长
    times = sorted(set(n['t'] for n in notes))
    iois = np.array([(b - a) * 1000 for a, b in zip(times, times[1:]) if 0 < (b - a) * 1000 < BEAT_MS * 1.05])
    GRID = [('1/1', 1.0), ('1/2', 0.5), ('1/3', 1 / 3), ('1/4', 0.25), ('1/6', 1 / 6), ('1/8', 0.125)]
    grid = Counter()
    for x in iois:
        frac = x / BEAT_MS
        for name, v in GRID:
            if abs(frac - v) < 0.08 * v + 0.02:
                grid[name] += 1
                break
        else:
            grid['其他'] += 1

    def grid_of(sub_times):
        c = Counter()
        xs = sorted(set(sub_times))
        for p, q in zip(xs, xs[1:]):
            x = (q - p) * 1000
            if not (0 < x < BEAT_MS * 1.05):
                continue
            frac = x / BEAT_MS
            for name, v in GRID:
                if abs(frac - v) < 0.08 * v + 0.02:
                    c[name] += 1
                    break
            else:
                c['其他'] += 1
        return dict(c)

    grid_by_section = []
    for name, a, b in SECTIONS:
        sub_t = [n['t'] for n in notes if a <= n['t'] < b]
        grid_by_section.append({'section': name, 'start': a, 'end': b,
                                'ioi': grid_of(sub_t)})

    # 最密 2 秒窗
    bins = []
    for s in range(0, 204, 2):
        sub = [n for n in notes if s <= n['t'] < s + 2]
        bins.append({'t': s, 'notes': len(sub), 'nps': round(len(sub) / 2, 2)})
    top_bins = sorted(bins, key=lambda x: -x['notes'])[:12]

    # 段落织体
    sec_texture = []
    for name, a, b in SECTIONS:
        sub = [n for n in notes if a <= n['t'] < b]
        if not sub and name.startswith('S0'):
            sec_texture.append({'section': name, 'start': a, 'end': b, 'notes': 0, 'nps': 0.0,
                                'hold_pct': 0.0, 'chord_pct': 0.0, 'max_chord': 0})
            continue
        st = note_stats(sub, b - a)
        sec_texture.append({'section': name, 'start': a, 'end': b, **st})

    # KIAI vs 非 KIAI
    def in_kiai(t):
        return any(a <= t < b for a, b in KIAI_SPANS)

    def block_profile(cond_notes, cond_t, dur):
        sub = [n for n in notes if cond_notes(n['t'])]
        rows = [r for r in ps if cond_t(r['t'] + 0.5)]
        cc = [c for c in cuts if cond_t(c)]
        st = note_stats(sub, dur)
        return {
            'duration_s': round(dur, 2), 'notes': len(sub), 'nps': st['nps'],
            'hold_pct': st['hold_pct'], 'chord_pct': st['chord_pct'], 'max_chord': st['max_chord'],
            'rms_db': round(float(np.mean([r['rms_db'] for r in rows])), 2) if rows else None,
            'centroid': round(float(np.mean([r['centroid'] for r in rows])), 1) if rows else None,
            'voice_pct': round(float(np.mean([r['voice_pct'] for r in rows])), 1) if rows else None,
            'scene_cuts': len(cc),
            'cuts_per_min': round(len(cc) / dur * 60, 1) if dur else 0,
        }

    kiai_dur = sum(b - a for a, b in KIAI_SPANS)
    total_span = 202.0
    kiai_compare = {
        'kiai': block_profile(in_kiai, in_kiai, kiai_dur),
        'non_kiai': block_profile(lambda t: 0 <= t < total_span and not in_kiai(t),
                                  lambda t: 0 <= t < total_span and not in_kiai(t),
                                  total_span - kiai_dur),
    }

    # 逐句排行（排除跨间奏长句）
    top_lines = sorted([r for r in line_rows if r['dur'] >= 0.6 and r['notes'] > 0 and not r['long_gap']],
                       key=lambda r: -r['nps'])[:15]
    top_notes_per_char = sorted([r for r in line_rows if r['chars'] >= 2 and r['notes'] > 0 and not r['long_gap']],
                                key=lambda r: -(r['notes'] / r['chars']))[:15]
    long_gap_lines = [{k: r[k] for k in ('start', 'end', 'full_gap', 'notes', 'nps', 'lyric')}
                      for r in line_rows if r['long_gap']]

    # 句内相关：句密度 vs 字速 / RMS；逐秒谱面密度 vs 音频
    valid = [r for r in line_rows if r['dur'] >= 0.5 and not r['long_gap']]
    xs = np.array([r['chars'] / r['dur'] for r in valid])
    ys = np.array([r['nps'] for r in valid])
    line_corr = round(float(np.corrcoef(xs, ys)[0, 1]), 3) if len(valid) > 2 else None

    dens = {}
    for b in bins:
        dens[b['t']] = b['nps']
    pairs = [(dens[t], ps_by['rms_db']) for t in dens
             for ps_by in ps if ps_by['t'] == t]
    # 2 秒窗密度与逐秒 RMS 平均
    corr_2s = {}
    for key in ['rms_db', 'centroid', 'voice_pct', 'onset']:
        xa, ya = [], []
        for b in bins:
            vals = [r[key] for r in ps if b['t'] <= r['t'] < b['t'] + 2]
            if vals:
                xa.append(b['nps'])
                ya.append(float(np.mean(vals)))
        corr_2s[key] = round(float(np.corrcoef(xa, ya)[0, 1]), 3) if len(xa) > 2 else None

    out = {
        'bpm': BPM,
        'hold_stats': hold_stats,
        'chord_size_counts': {str(k): v for k, v in sorted(chord_sizes.items())},
        'ioi_quantization': dict(grid.most_common()),
        'ioi_median_ms': int(np.median(iois)),
        'ioi_by_section': grid_by_section,
        'top_2s_windows': top_bins,
        'top_lines_by_nps': [{k: r[k] for k in ('start', 'end', 'nps', 'notes', 'hold_pct',
                                                'chord_pct', 'lyric', 'trans')} for r in top_lines],
        'top_lines_by_notes_per_char': [
            {'start': r['start'], 'notes': r['notes'], 'chars': r['chars'],
             'notes_per_char': round(r['notes'] / r['chars'], 2),
             'nps': r['nps'], 'lyric': r['lyric']} for r in top_notes_per_char],
        'long_gap_lines': long_gap_lines,
        'line_corr_charspeed_vs_nps': line_corr,
        'corr_2s': corr_2s,
        'section_texture': sec_texture,
        'kiai_compare': kiai_compare,
    }
    json.dump(out, open(os.path.join(DATA, 'pattern_stats.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)

    print('lines', len(line_rows), 'line corr charspeed vs nps', line_corr)
    print('hold', hold_stats)
    print('chords', dict(sorted(chord_sizes.items())))
    print('IOI', dict(grid.most_common()), 'median', out['ioi_median_ms'])
    print('corr_2s', corr_2s)
    print('KIAI vs non:', json.dumps(kiai_compare, ensure_ascii=False))
    print('top lines by nps:')
    for r in top_lines[:8]:
        print(f"  {r['start']:>6.2f} nps={r['nps']:>5.2f} notes={r['notes']:>3} hold={r['hold_pct']:>4.1f}% {r['lyric'][:28]}")
    print('top lines notes/char:')
    for r in top_notes_per_char[:6]:
        print(f"  {r['start']:>6.2f} {r['notes']}/{r['chars']}={r['notes']/r['chars']:.2f} {r['lyric'][:28]}")
    print('lines with 0 notes:', [(r['start'], r['lyric'][:20]) for r in line_rows if r['notes'] == 0])
    print('lowest nps lines:', [(r['start'], r['nps'], r['lyric'][:20]) for r in sorted(valid, key=lambda r: r['nps'])[:6]])


if __name__ == '__main__':
    main()
