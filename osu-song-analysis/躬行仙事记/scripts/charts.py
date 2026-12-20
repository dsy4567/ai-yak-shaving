#!/usr/bin/env python3
"""生成《躬行仙事记》分析图表。"""
import csv, json, os, sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA, SECTIONS, KIAI_SPANS, parse_yrc, load_notes

CH = os.path.join(os.path.dirname(DATA), 'charts')
os.makedirs(CH, exist_ok=True)
FONT = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
fm.fontManager.addfont(FONT)
plt.rcParams['font.family'] = 'Noto Sans CJK JP'
plt.rcParams['axes.unicode_minus'] = False

COLORS = ['#eef4fa', '#ffffff', '#eef4fa', '#fff4e6', '#ffffff', '#eef4fa', '#ffffff',
          '#eaf6ee', '#ffffff', '#fff4e6', '#eef4fa', '#ffffff', '#f6ecf8', '#ffffff']
END = 217.2
KIAI_C = '#ffd75e'


def shade(ax, kiai=True):
    for (name, a, b), c in zip(SECTIONS, COLORS):
        ax.axvspan(a, min(b, END), color=c, zorder=0)
    if kiai:
        for ka, kb in KIAI_SPANS:
            ax.axvspan(ka, kb, color=KIAI_C, alpha=0.22, zorder=0)


def timeline():
    bm = json.load(open(os.path.join(DATA, 'beatmap_stats.json'), encoding='utf-8'))
    ac = json.load(open(os.path.join(DATA, 'acoustic.json'), encoding='utf-8'))
    lyrics = parse_yrc(os.path.join(DATA, 'gongxing.yrc'))

    bins = bm['density_2s']
    xs = [b['t'] for b in bins]
    nps = [b['nps'] for b in bins]
    ps = {r['t']: r for r in ac['per_second']}

    fig, axes = plt.subplots(3, 1, figsize=(15, 11), sharex=True,
                             gridspec_kw={'height_ratios': [2.2, 2, 2]})
    ax = axes[0]
    shade(ax)
    ax.bar(xs, nps, width=1.9, color='#4c78a8', alpha=0.8, label='音符密度 (nps / 2s)')
    ax.set_ylabel('nps')
    ax.set_title('《躬行仙事记》谱面 × 音频 × 歌词：时间对齐', fontsize=15, pad=12)
    ax.legend(loc='upper left', fontsize=9)
    ax.grid(alpha=0.25, axis='y')

    ax = axes[1]
    shade(ax)
    ts = sorted(ps)
    rms = [ps[t]['rms_db'] for t in ts]
    voc = [ps[t]['vocal_db'] for t in ts]
    ax.plot(ts, rms, color='#e45756', lw=1.4, label='RMS (dB)')
    ax.set_ylabel('RMS dB', color='#e45756')
    ax.tick_params(axis='y', colors='#e45756')
    ax2 = ax.twinx()
    ax2.plot(ts, [v if v is not None else np.nan for v in voc], color='#54a24b', lw=1.1,
             alpha=0.9, label='人声频段增益 (dB)')
    ax2.set_ylabel('原曲/伴奏 300–3400Hz (dB)', color='#54a24b')
    ax2.tick_params(axis='y', colors='#54a24b')
    ax.set_ylim(-50, -5)
    ax.grid(alpha=0.25)
    ax.legend(loc='lower left', fontsize=9)
    ax2.legend(loc='upper left', fontsize=9)

    ax = axes[2]
    shade(ax)
    ax.plot(ts, [ps[t]['centroid'] for t in ts], color='#f58518', lw=1.3, label='频谱质心 (Hz)')
    ax.plot(ts, [ps[t]['low_pct'] * 100 for t in ts], color='#4c78a8', lw=1.0, alpha=0.7,
            label='低频占比 ×100')
    ax.plot(ts, [ps[t]['high_pct'] * 100 for t in ts], color='#b279a2', lw=1.0, alpha=0.7,
            label='高频占比 ×100')
    ax.set_ylabel('Hz / 百分比')
    ax.set_xlabel('时间 (s)')
    ax.grid(alpha=0.25)
    ax.legend(loc='upper left', fontsize=9)

    for ax in axes:
        for ln in lyrics:
            ax.axvline(ln['start'], color='#999999', lw=0.4, alpha=0.35, zorder=1)
        for name, a, b in SECTIONS:
            ax.text((a + b) / 2, ax.get_ylim()[1], name.split('：')[0].split(' ')[0],
                    ha='center', va='top', fontsize=7, color='#666666')
        y0, y1 = ax.get_ylim()
        for ka, kb in KIAI_SPANS:
            ax.text((ka + kb) / 2, y1 - 0.07 * (y1 - y0), 'KIAI', ha='center', va='top',
                    fontsize=7, color='#9a6a00')
        ax.set_xlim(0, END)

    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'timeline.png'), dpi=150)
    plt.close(fig)


def lane_heatmap():
    notes = load_notes()
    bins = np.arange(0, 220, 2)
    mat = np.zeros((7, len(bins) - 1))
    for n in notes:
        i = int(n['t'] // 2)
        if 0 <= i < mat.shape[1]:
            mat[n['lane'], i] += 1
    fig, axes = plt.subplots(2, 1, figsize=(15, 8),
                             gridspec_kw={'height_ratios': [3, 1.4]})
    ax = axes[0]
    im = ax.imshow(mat, aspect='auto', cmap='YlOrRd', origin='lower',
                   extent=[0, 220, -0.5, 6.5], interpolation='nearest')
    ax.set_xlim(0, END)
    ax.set_yticks(range(7))
    ax.set_yticklabels([f'L{i+1}' for i in range(7)])
    ax.set_ylabel('键位')
    ax.set_title('键位分布随时间变化（每 2 秒音符数）', fontsize=14)
    fig.colorbar(im, ax=ax, pad=0.01, label='音符数')
    for name, a, b in SECTIONS:
        ax.axvline(b, color='#ffffff', lw=0.6, alpha=0.7)
    for ka, kb in KIAI_SPANS:
        ax.axvline(ka, color=KIAI_C, lw=1.2, ls='--')
        ax.axvline(kb, color=KIAI_C, lw=1.2, ls='--')

    ax = axes[1]
    counts = [sum(n['lane'] == l for n in notes) for l in range(7)]
    ax.bar(range(7), counts, color=['#4c78a8', '#59a14f', '#f28e2b', '#e15759',
                                    '#76b7b2', '#edc948', '#b07aa1'])
    ax.set_xticks(range(7))
    ax.set_xticklabels([f'L{i+1}' for i in range(7)])
    ax.set_ylabel('全曲音符数')
    ax.set_ylim(0, max(counts) * 1.18)
    for i, c in enumerate(counts):
        ax.text(i, c + 6, str(c), ha='center', va='bottom', fontsize=10)
    ax.set_title('全曲键位平衡', fontsize=12)
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'lane_heatmap.png'), dpi=150)
    plt.close(fig)


def lyric_scatter():
    rows = list(csv.DictReader(open(os.path.join(DATA, 'lyric_alignment.csv'), encoding='utf-8')))
    xs, ys, labels = [], [], []
    for r in rows:
        dur = float(r['sung_end']) - float(r['start'])
        chars = int(r['chars'])
        if dur <= 0 or chars == 0:
            continue
        xs.append(chars / dur)
        ys.append(float(r['nps']))
        labels.append(r['lyric'])
    xs, ys = np.array(xs), np.array(ys)
    r = float(np.corrcoef(xs, ys)[0, 1])

    fig, ax = plt.subplots(figsize=(11, 7))
    ax.scatter(xs, ys, s=48, c='#4c78a8', alpha=0.75, edgecolors='white')
    ax.set_xlabel('字速（有效字数 / 秒）')
    ax.set_ylabel('同句谱面密度（nps）')
    ax.set_title(f'歌词字速与谱面密度：r ≈ {r:.2f}（{len(xs)} 句）', fontsize=14)
    ax.grid(alpha=0.25)
    shown = 0
    for x, y, lab in zip(xs, ys, labels):
        if shown >= 9:
            break
        if y > 25.0 or x > 14:
            ax.annotate(lab[:9], (x, y), fontsize=8, xytext=(4, 4),
                        textcoords='offset points', color='#333333')
            shown += 1
    ax.axhline(np.mean(ys), color='#999999', ls='--', lw=0.8)
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'lyric_scatter.png'), dpi=150)
    plt.close(fig)


def word_scatter():
    rows = list(csv.DictReader(open(os.path.join(DATA, 'word_alignment.csv'), encoding='utf-8')))
    xs = np.array([float(r['char_dur_ms']) for r in rows])
    ys = np.array([int(r['notes']) for r in rows])
    fig, ax = plt.subplots(figsize=(11, 7))
    ax.scatter(xs, ys, s=26, c='#59a14f', alpha=0.6, edgecolors='white')
    ax.set_xscale('log')
    ax.set_yscale('log')
    ax.set_xlabel('单个词/字的演唱时长（ms，对数轴）')
    ax.set_ylabel('该词时间窗内的谱面音符数（对数轴）')
    ax.set_title('「唱得越长，谱面越密？」——单字时长 vs 音符数（双对数）', fontsize=14)
    ax.grid(alpha=0.25, which='both')
    for r in rows:
        d = float(r['char_dur_ms'])
        n = int(r['notes'])
        if d > 1400 and n > 18:
            ax.annotate(f"{r['word']} ({d/1000:.1f}s)", (d, n), fontsize=8,
                        xytext=(5, 3), textcoords='offset points', color='#333333')
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'word_scatter.png'), dpi=150)
    plt.close(fig)


def section_profile():
    bm = json.load(open(os.path.join(DATA, 'beatmap_stats.json'), encoding='utf-8'))
    secs = bm['sections']
    names = [s['section'].split('：')[0] for s in secs]
    nps = [s['nps'] for s in secs]
    hold = [s['hold_pct'] for s in secs]
    chord = [s['chord_pct'] for s in secs]
    x = np.arange(len(secs))
    fig, ax = plt.subplots(figsize=(15, 6))
    for i, s in enumerate(secs):
        if s.get('kiai_pct', 0) > 0:
            ax.axvspan(i - 0.5, i + 0.5, color=KIAI_C, alpha=0.28, zorder=0)
    ax.bar(x - 0.2, hold, width=0.4, color='#f28e2b', label='长条 %')
    ax.bar(x + 0.2, chord, width=0.4, color='#e15759', label='和弦 %')
    ax.set_ylabel('百分比 (%)')
    ax.set_ylim(0, 100)
    ax2 = ax.twinx()
    ax2.plot(x, nps, color='#4c78a8', marker='o', lw=2, ms=5, label='nps')
    ax2.set_ylabel('nps', color='#4c78a8')
    ax2.tick_params(axis='y', colors='#4c78a8')
    ax.set_xticks(x)
    ax.set_xticklabels(names, rotation=35, ha='right', fontsize=9)
    ax.set_title('分段谱面指纹：密度、长条率、和弦率（底色=书签分段，金黄=KIAI）', fontsize=14)
    ax.set_xlim(-0.6, len(secs) - 0.4)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=9, loc='upper left')
    ax.grid(alpha=0.25, axis='y')
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'section_profile.png'), dpi=150)
    plt.close(fig)


def vocal_vs_density():
    bm = json.load(open(os.path.join(DATA, 'beatmap_stats.json'), encoding='utf-8'))
    ac = json.load(open(os.path.join(DATA, 'acoustic.json'), encoding='utf-8'))
    ps = {r['t']: r for r in ac['per_second']}
    dens = {b['t']: b['nps'] for b in bm['density_2s']}
    xs, ys, ts = [], [], []
    for t, v in dens.items():
        if t in ps and ps[t]['vocal_db'] is not None:
            xs.append(ps[t]['vocal_db'])
            ys.append(v)
            ts.append(t)
    xs, ys = np.array(xs), np.array(ys)
    r = float(np.corrcoef(xs, ys)[0, 1])
    fig, ax = plt.subplots(figsize=(10, 7))
    sc = ax.scatter(xs, ys, c=ts, cmap='viridis', s=40, alpha=0.8)
    fig.colorbar(sc, ax=ax, label='时间 (s)')
    ax.set_xlabel('人声频段增益（原曲/伴奏，dB）')
    ax.set_ylabel('谱面密度（nps / 2s）')
    ax.set_title(f'谱面密度与人声存在感：r ≈ {r:.2f}', fontsize=14)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'vocal_vs_density.png'), dpi=150)
    plt.close(fig)
    print('vocal vs density r =', round(r, 3), 'n =', len(xs))


def density_vs_energy():
    """谱面密度 vs 响度/质心/字速 的相关矩阵。"""
    bm = json.load(open(os.path.join(DATA, 'beatmap_stats.json'), encoding='utf-8'))
    ac = json.load(open(os.path.join(DATA, 'acoustic.json'), encoding='utf-8'))
    ps = {r['t']: r for r in ac['per_second']}
    dens = {b['t']: b['nps'] for b in bm['density_2s']}
    keys = ['rms_db', 'centroid', 'low_pct', 'high_pct', 'onset']
    ts, rows = [], []
    for t, v in dens.items():
        if t in ps:
            ts.append(t)
            rows.append([v] + [ps[t][k] for k in keys])
    arr = np.array(rows)
    names = ['nps'] + keys
    corr = np.corrcoef(arr.T)
    fig, ax = plt.subplots(figsize=(7.5, 6))
    im = ax.imshow(corr, cmap='RdBu_r', vmin=-1, vmax=1)
    ax.set_xticks(range(len(names)))
    ax.set_yticks(range(len(names)))
    ax.set_xticklabels(names, rotation=30, ha='right')
    ax.set_yticklabels(names)
    for i in range(len(names)):
        for j in range(len(names)):
            ax.text(j, i, f'{corr[i,j]:.2f}', ha='center', va='center', fontsize=9,
                    color='white' if abs(corr[i, j]) > 0.55 else '#333333')
    ax.set_title('谱面密度与音频特征的相关系数', fontsize=13)
    fig.colorbar(im, ax=ax, pad=0.02)
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'density_corr.png'), dpi=150)
    plt.close(fig)


if __name__ == '__main__':
    timeline()
    lane_heatmap()
    lyric_scatter()
    word_scatter()
    section_profile()
    vocal_vs_density()
    density_vs_energy()
    print('charts written to', CH)
