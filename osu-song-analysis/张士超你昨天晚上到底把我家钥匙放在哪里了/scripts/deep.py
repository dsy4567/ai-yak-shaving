#!/usr/bin/env python3
"""逐句歌词对齐、长条时长分布、重复句的键位模式对比。"""
import csv, json, os, re
from collections import Counter
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')


def parse_lrc(path):
    out = []
    for line in open(path, encoding='utf-8'):
        m = re.match(r'\[(\d+):(\d+)(?:\.(\d+))?\](.*)', line)
        if not m:
            continue
        t = int(m.group(1)) * 60 + int(m.group(2)) + (int(m.group(3) or 0) / 100)
        txt = m.group(4).strip()
        if txt and not txt.startswith('作词') and not txt.startswith('作曲'):
            out.append((t, txt))
    return out


def load_notes():
    rows = []
    for r in csv.DictReader(open(os.path.join(DATA, 'notes.csv'), encoding='utf-8')):
        rows.append({'t': int(r['time_ms']) / 1000, 'end': int(r['end_ms']) / 1000,
                     'lane': int(r['lane']), 'hold': r['is_hold'] == '1',
                     'dur': int(r['duration_ms'])})
    return rows


def seq(nodes):
    """把音符压成 (相对时间, 键位) 序列，用于比较节奏型。"""
    if not nodes:
        return []
    t0 = nodes[0]['t']
    return [(round(n['t'] - t0, 2), n['lane']) for n in nodes]


def lcs_ratio(a, b):
    if not a or not b:
        return 0
    dp = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]
    for i in range(len(a)):
        for j in range(len(b)):
            dp[i + 1][j + 1] = dp[i][j] + 1 if a[i] == b[j] else max(dp[i][j + 1], dp[i + 1][j])
    return dp[-1][-1] / max(len(a), len(b))


def main():
    notes = load_notes()
    lyrics = parse_lrc(os.path.join(DATA, 'symphonic2021.lrc'))
    lyric_times = [t for t, _ in lyrics]

    # 长条时长分布
    durs = np.array([n['dur'] for n in notes if n['hold']])
    hold_stats = {
        'count': len(durs),
        'quantiles_ms': {q: int(np.percentile(durs, q)) for q in [5, 10, 25, 50, 75, 90, 95, 99]},
        'under_250ms': int((durs < 250).sum()),
        'under_500ms': int((durs < 500).sum()),
        'over_1000ms': int((durs > 1000).sum()),
        'max_ms': int(durs.max()),
    }

    # 逐句对齐（窗口截到 8 秒，避免把长间奏算进最后一句）
    rows = []
    for i, (t, txt) in enumerate(lyrics):
        nxt = lyric_times[i + 1] if i + 1 < len(lyrics) else 333.19
        end = min(nxt, t + 8)
        if end - t < 0.5:
            continue
        sub = [n for n in notes if t <= n['t'] < end]
        chord_ts = Counter(n['t'] for n in sub)
        rows.append({
            'start': round(t, 2), 'end': round(end, 2), 'lyric': txt,
            'truncated': int(nxt - t > 8),
            'notes': len(sub), 'nps': round(len(sub) / (end - t), 2),
            'holds': sum(1 for n in sub if n['hold']),
            'hold_pct': round(100 * sum(1 for n in sub if n['hold']) / len(sub), 1) if sub else 0,
            'chord_pct': round(100 * sum(1 for n in sub if chord_ts[n['t']] > 1) / len(sub), 1) if sub else 0,
            'lanes': dict(Counter(n['lane'] for n in sub)),
        })
    with open(os.path.join(DATA, 'lyric_alignment.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # 重复句的键位模式相似度
    groups = {
        '你到底把我家钥匙放哪里了（3连）': [72.04, 74.41, 76.41],
        '华师大的姑娘真的那么可爱吗（3连）': [117.83, 119.33, 121.58],
        '大不了我自己再去重新配一把（3连）': [246.04, 247.95, 250.12],
        'You don’t love me（首轮4句）': [264.25, 266.12, 268.41, 270.66],
        'You you don’t love me（第二轮）': [282.04, 284.25, 286.45, 288.54],
    }
    sim = {}
    for name, starts in groups.items():
        seqs = []
        for i, s in enumerate(starts):
            e = starts[i + 1] if i + 1 < len(starts) else s + 2.2
            seqs.append(seq([n for n in notes if s <= n['t'] < e]))
        pairs = [round(lcs_ratio(seqs[i], seqs[j]), 3)
                 for i in range(len(seqs)) for j in range(i + 1, len(seqs))]
        sim[name] = {'note_counts': [len(x) for x in seqs], 'pair_similarity': pairs,
                     'mean_similarity': round(float(np.mean(pairs)), 3)}

    out = {'hold_stats': hold_stats, 'repetition_similarity': sim}
    json.dump(out, open(os.path.join(DATA, 'pattern_stats.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
