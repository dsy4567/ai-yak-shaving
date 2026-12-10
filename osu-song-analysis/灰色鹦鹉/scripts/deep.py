#!/usr/bin/env python3
"""逐词/逐句对齐、长条与和弦分布、重复句的键位模式对比、节奏量化。"""
import csv, json, os, sys
from collections import Counter
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA, SECTIONS, parse_yrc, load_notes, in_section

BEAT_MS = 60000 / 141.0


def stats(sub, dur):
    if not sub or dur <= 0:
        return {'notes': 0, 'nps': 0.0, 'hold_pct': 0.0, 'chord_pct': 0.0,
                'lanes': {0: 0, 1: 0, 2: 0, 3: 0}}
    ts = Counter(round(n['t'], 3) for n in sub)
    lanes = Counter(n['lane'] for n in sub)
    return {
        'notes': len(sub),
        'nps': round(len(sub) / dur, 2),
        'hold_pct': round(100 * sum(1 for n in sub if n['hold']) / len(sub), 1),
        'chord_pct': round(100 * sum(1 for n in sub if ts[round(n['t'], 3)] > 1) / len(sub), 1),
        'lanes': {k: lanes.get(k, 0) for k in range(4)},
    }


def seq(nodes):
    if not nodes:
        return []
    t0 = nodes[0]['t']
    return [(round(n['t'] - t0, 2), n['lane']) for n in nodes]


def lcs_ratio(a, b):
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    for i in range(len(a)):
        cur = [0] * (len(b) + 1)
        for j in range(len(b)):
            cur[j + 1] = prev[j] + 1 if a[i] == b[j] else max(prev[j + 1], cur[j])
        prev = cur
    return prev[-1] / max(len(a), len(b))


def nearest_bpm(t):
    # 141 BPM 恒定，给出该时刻所处拍位与 1/4 音符网格偏差
    return (t * 1000) % BEAT_MS


def main():
    notes = load_notes()
    lyrics = parse_yrc(os.path.join(DATA, 'grey_parrot.yrc'))
    ac = json.load(open(os.path.join(DATA, 'acoustic.json'), encoding='utf-8'))
    per_sec = {r['t']: r for r in ac['per_second']}

    def vocal_mean(a, b):
        vals = [per_sec[t]['vocal_db'] for t in range(int(a), int(np.ceil(b)))
                if t in per_sec and per_sec[t]['vocal_db'] is not None]
        return round(float(np.mean(vals)), 2) if vals else None

    # 逐句
    line_rows = []
    for i, ln in enumerate(lyrics):
        a, b = ln['start'], ln['end']
        sub = [n for n in notes if a <= n['t'] < b]
        st = stats(sub, b - a)
        line_rows.append({
            'start': round(a, 2), 'end': round(b, 2), 'lyric': ln['text'],
            'chars': len(ln['text'].replace(' ', '')),
            'vocal_db': vocal_mean(a, b),
            **st,
        })
    with open(os.path.join(DATA, 'lyric_alignment.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(line_rows[0].keys()))
        w.writeheader()
        w.writerows(line_rows)

    # 逐词：用「当前词起点 → 下一个词起点」作为窗口，最后一个词用行尾
    word_rows = []
    for ln in lyrics:
        ws = ln['words']
        for j, wd in enumerate(ws):
            a = wd['t']
            b = ws[j + 1]['t'] if j + 1 < len(ws) else ln['end']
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

    # 长条时长分布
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

    # 和弦规模
    ts = Counter(n['t'] for n in notes)
    chord_sizes = Counter(ts.values())

    # 节奏量化：相邻音符间隔（只取 < 1 拍，排除段落空隙）
    times = sorted(set(n['t'] for n in notes))
    iois = np.array([(b - a) * 1000 for a, b in zip(times, times[1:]) if 0 < (b - a) * 1000 < BEAT_MS * 1.05])
    grid = Counter()
    for x in iois:
        frac = x / BEAT_MS
        for name, v in [('1/4', 1), ('1/8', 0.5), ('1/12', 1 / 3), ('1/16', 0.25), ('1/24', 1 / 6)]:
            if abs(frac - v) < 0.06 * v + 0.02:
                grid[name] += 1
                break
        else:
            grid['其他'] += 1

    # 重复句的键位模式相似度：按歌词文本定位每一次出现，窗口取该句自身时长
    by_text = {}
    for ln in lyrics:
        by_text.setdefault(ln['text'], []).append(ln)
    groups = {
        'Get brave（4 次）': by_text.get('Get brave', []),
        '来不及（2 次）': by_text.get('来不及', []),
        '有太多故事（2 次）': by_text.get('有太多故事', []),
        '就用力飞翔 / 用力去飞翔（2 次）': by_text.get('就用力飞翔', []) + by_text.get('用力去飞翔', []),
        '有太多故事→来不及和你讲（2 次）': [x for x in lyrics if x['text'].startswith('来不及和你讲')],
    }
    sim = {}
    for name, lns in groups.items():
        if len(lns) < 2:
            continue
        seqs = [seq([n for n in notes if ln['start'] <= n['t'] < ln['end']]) for ln in lns]
        pairs = [round(lcs_ratio(seqs[i], seqs[j]), 3)
                 for i in range(len(seqs)) for j in range(i + 1, len(seqs))]
        sim[name] = {
            'starts': [round(ln['start'], 2) for ln in lns],
            'note_counts': [len(x) for x in seqs],
            'durations_s': [round(ln['end'] - ln['start'], 2) for ln in lns],
            'pair_similarity': pairs,
            'mean_similarity': round(float(np.mean(pairs)), 3) if pairs else None,
        }

    # 全曲最密 2 秒窗
    bins = []
    for s in range(0, 198, 2):
        sub = [n for n in notes if s <= n['t'] < s + 2]
        bins.append({'t': s, 'notes': len(sub)})
    top_bins = sorted(bins, key=lambda x: -x['notes'])[:12]

    # 逐词密度最高的词（按每个字摊到的音符数）
    top_words = sorted([w for w in word_rows if len(w['word']) >= 1 and w['notes'] >= 3],
                       key=lambda x: -x['notes_per_char'])[:20]

    out = {
        'hold_stats': hold_stats,
        'chord_size_counts': dict(sorted(chord_sizes.items())),
        'ioi_quantization': dict(grid.most_common()),
        'ioi_median_ms': int(np.median(iois)),
        'repetition_similarity': sim,
        'top_2s_windows': top_bins,
        'top_density_words': [{'word': w['word'], 'start': w['start'], 'notes': w['notes'],
                               'notes_per_char': w['notes_per_char'], 'local_nps': w['local_nps'],
                               'hold_pct': w['hold_pct'], 'chord_pct': w['chord_pct'],
                               'line': w['line']} for w in top_words],
    }
    json.dump(out, open(os.path.join(DATA, 'pattern_stats.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print(json.dumps({k: v for k, v in out.items() if k != 'top_density_words'},
                     ensure_ascii=False, indent=1))
    print('\nTOP words by notes/char:')
    for w in top_words[:12]:
        print(f"  {w['start']:>6.2f} notes={w['notes']:>2} ({w['notes_per_char']:.1f}/字) "
              f"local={w['local_nps']:>5.1f} nps chord={w['chord_pct']:>4.1f}%  "
              f"{w['word']}   | {w['line']}")


if __name__ == '__main__':
    main()
