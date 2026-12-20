#!/usr/bin/env python3
"""生成《Mimukauwa Nice Try》分析图表。"""
import csv, json, os, sys
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (DATA, CHARTS, SECTIONS, KIAI_SPANS, END, load_notes, load_lyrics)

CH = CHARTS
os.makedirs(CH, exist_ok=True)
FONT = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
if os.path.exists(FONT):
    fm.fontManager.addfont(FONT)
    plt.rcParams['font.family'] = 'Noto Sans CJK JP'
plt.rcParams['axes.unicode_minus'] = False

COLORS = ['#f2f2f2', '#eef4fa', '#ffffff', '#eef4fa', '#fff4e6', '#ffffff',
          '#eef4fa', '#ffffff', '#eaf6ee', '#ffffff', '#fff4e6', '#ffffff']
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
    vs = json.load(open(os.path.join(DATA, 'video_stats.json'), encoding='utf-8'))
    lyrics = load_lyrics()
    bins = bm['density_2s']
    xs = [b['t'] for b in bins]
    nps = [b['nps'] for b in bins]
    cuts = vs['scene_cuts_s']
    ps = {r['t']: r for r in ac['per_second']}

    fig, axes = plt.subplots(3, 1, figsize=(16, 11.5), sharex=True,
                             gridspec_kw={'height_ratios': [2.3, 2, 2]})
    ax = axes[0]
    shade(ax)
    ax.bar(xs, nps, width=1.9, color='#4c78a8', alpha=0.8, label='音符密度 (nps / 2s)')
    ymax = max(nps) * 1.12
    for c in cuts:
        ax.plot([c, c], [ymax * 0.93, ymax], color='#e45756', lw=0.9, alpha=0.7)
    ax.plot([], [], color='#e45756', lw=0.9, label='MV 场景切换')
    ax.set_ylim(0, ymax)
    ax.set_ylabel('nps')
    ax.set_title('《Mimukauwa Nice Try》谱面 × 音频 × 歌词 × MV：时间对齐（Lude Zako 4K）',
                 fontsize=15, pad=12)
    ax.legend(loc='upper left', fontsize=9)
    ax.grid(alpha=0.25, axis='y')

    ax = axes[1]
    shade(ax)
    ts = sorted(ps)
    rms = [ps[t]['rms_db'] for t in ts]
    voice = [ps[t]['voice_pct'] for t in ts]
    ax.plot(ts, rms, color='#e45756', lw=1.4, label='RMS (dB)')
    ax.set_ylabel('RMS dB', color='#e45756')
    ax.tick_params(axis='y', colors='#e45756')
    ax2 = ax.twinx()
    ax2.plot(ts, voice, color='#54a24b', lw=1.0, alpha=0.85, label='300–3400Hz 占比 (%)')
    ax2.set_ylabel('人声频段占比 %', color='#54a24b')
    ax2.tick_params(axis='y', colors='#54a24b')
    ax.set_ylim(-90, -3)
    ax.grid(alpha=0.25)
    ax.legend(loc='lower left', fontsize=9)
    ax2.legend(loc='upper left', fontsize=9)

    ax = axes[2]
    shade(ax)
    ax.plot(ts, [ps[t]['centroid'] for t in ts], color='#f58518', lw=1.2, label='频谱质心 (Hz)')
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
            ax.text((a + b) / 2, ax.get_ylim()[1], name.split('：')[0],
                    ha='center', va='top', fontsize=7, color='#555555')
        y0, y1 = ax.get_ylim()
        for ka, kb in KIAI_SPANS:
            ax.text((ka + kb) / 2, y1 - 0.08 * (y1 - y0), 'KIAI', ha='center', va='top',
                    fontsize=7, color='#9a6a00')
        ax.set_xlim(0, END)

    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'timeline.png'), dpi=150)
    plt.close(fig)


def lane_heatmap():
    notes = load_notes()
    nbin = int(END // 2) + 1
    mat = np.zeros((4, nbin))
    for n in notes:
        i = int(n['t'] // 2)
        if 0 <= i < nbin:
            mat[n['lane'], i] += 1
    fig, axes = plt.subplots(2, 1, figsize=(16, 7.5),
                             gridspec_kw={'height_ratios': [3, 1.4]})
    ax = axes[0]
    im = ax.imshow(mat, aspect='auto', cmap='YlOrRd', origin='lower',
                   extent=[0, nbin * 2, -0.5, 3.5], interpolation='nearest')
    ax.set_xlim(0, END)
    ax.set_yticks(range(4))
    ax.set_yticklabels([f'L{i+1}' for i in range(4)])
    ax.set_ylabel('键位')
    ax.set_title('键位分布随时间变化（每 2 秒音符数）', fontsize=14)
    fig.colorbar(im, ax=ax, pad=0.01, label='音符数')
    for name, a, b in SECTIONS:
        ax.axvline(b, color='#ffffff', lw=0.6, alpha=0.7)
    for ka, kb in KIAI_SPANS:
        ax.axvline(ka, color=KIAI_C, lw=1.2, ls='--')
        ax.axvline(kb, color=KIAI_C, lw=1.2, ls='--')

    ax = axes[1]
    counts = [sum(n['lane'] == l for n in notes) for l in range(4)]
    cols = ['#4c78a8', '#59a14f', '#f28e2b', '#e15759']
    ax.bar(range(4), counts, color=cols)
    ax.set_xticks(range(4))
    ax.set_xticklabels([f'L{i+1}' for i in range(4)])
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
    xs, ys, labels, ts = [], [], [], []
    for r in rows:
        if r['long_gap'] == '1':
            continue
        dur = float(r['dur'])
        chars = int(r['chars'])
        if dur <= 0 or chars == 0:
            continue
        xs.append(chars / dur)
        ys.append(float(r['nps']))
        labels.append(r['lyric'])
        ts.append(float(r['start']))
    xs, ys = np.array(xs), np.array(ys)
    r = float(np.corrcoef(xs, ys)[0, 1])
    fig, ax = plt.subplots(figsize=(11, 7))
    sc = ax.scatter(xs, ys, s=48, c=ts, cmap='viridis', alpha=0.8, edgecolors='white')
    fig.colorbar(sc, ax=ax, label='时间 (s)')
    ax.set_xlabel('字速（字数 / 秒，行窗口内）')
    ax.set_ylabel('同句谱面密度（nps）')
    ax.set_title(f'歌词字速与谱面密度：r ≈ {r:.2f}（{len(xs)} 句，已排除跨间奏长句）', fontsize=14)
    ax.grid(alpha=0.25)
    shown = 0
    for x, y, lab, t0 in zip(xs, ys, labels, ts):
        if shown >= 10:
            break
        if y > 13.0 or x > 5.5:
            ax.annotate(lab[:10], (x, y), fontsize=8, xytext=(4, 4),
                        textcoords='offset points', color='#333333')
            shown += 1
    ax.axhline(np.mean(ys), color='#999999', ls='--', lw=0.8)
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'lyric_scatter.png'), dpi=150)
    plt.close(fig)


def section_profile():
    bm = json.load(open(os.path.join(DATA, 'beatmap_stats.json'), encoding='utf-8'))
    vs = json.load(open(os.path.join(DATA, 'video_stats.json'), encoding='utf-8'))
    secs = bm['sections']
    vmap = {s['section']: s for s in vs['sections']}
    names = [s['section'].split('：')[0] for s in secs]
    nps = [s['nps'] for s in secs]
    hold = [s['hold_pct'] for s in secs]
    chord = [s['chord_pct'] for s in secs]
    cpm = [vmap[s['section']]['cuts_per_min'] if s['section'] in vmap else 0 for s in secs]
    x = np.arange(len(secs))
    fig, ax = plt.subplots(figsize=(16, 6.5))
    for i, s in enumerate(secs):
        if s.get('kiai_pct', 0) > 0:
            ax.axvspan(i - 0.5, i + 0.5, color=KIAI_C, alpha=0.28, zorder=0)
    ax.bar(x - 0.2, hold, width=0.4, color='#f28e2b', label='长条 %')
    ax.bar(x + 0.2, chord, width=0.4, color='#e15759', label='和弦 %')
    ax.set_ylabel('百分比 (%)')
    ax.set_ylim(0, 100)
    ax2 = ax.twinx()
    ax2.plot(x, nps, color='#4c78a8', marker='o', lw=2, ms=5, label='nps')
    ax2.plot(x, cpm, color='#b279a2', marker='s', lw=1.6, ms=4, ls='--', label='MV 切换/分钟')
    ax2.set_ylabel('nps / 切换每分钟', color='#4c78a8')
    ax2.tick_params(axis='y', colors='#4c78a8')
    ax.set_xticks(x)
    ax.set_xticklabels(names, rotation=30, ha='right', fontsize=9)
    ax.set_title('分段谱面指纹 × MV 剪辑节奏（底色=分段，金黄=KIAI）', fontsize=14)
    ax.set_xlim(-0.6, len(secs) - 0.4)
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, fontsize=9, loc='upper left', ncol=2)
    ax.grid(alpha=0.25, axis='y')
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'section_profile.png'), dpi=150)
    plt.close(fig)


def density_corr():
    bm = json.load(open(os.path.join(DATA, 'beatmap_stats.json'), encoding='utf-8'))
    ac = json.load(open(os.path.join(DATA, 'acoustic.json'), encoding='utf-8'))
    vs = json.load(open(os.path.join(DATA, 'video_stats.json'), encoding='utf-8'))
    ps = ac['per_second']
    cuts = vs['scene_cuts_s']
    keys = ['rms_db', 'centroid', 'low_pct', 'high_pct', 'voice_pct', 'onset']
    rows, ts = [], []
    for b in bm['density_2s']:
        vals = [r for r in ps if b['t'] <= r['t'] < b['t'] + 2]
        if vals:
            ts.append(b['t'])
            c2 = sum(1 for c in cuts if b['t'] <= c < b['t'] + 2)
            rows.append([b['nps']] + [float(np.mean([r[k] for r in vals])) for k in keys] + [c2])
    arr = np.array(rows)
    names = ['nps'] + keys + ['cuts_2s']
    corr = np.corrcoef(arr.T)
    fig, ax = plt.subplots(figsize=(8.5, 7))
    im = ax.imshow(corr, cmap='RdBu_r', vmin=-1, vmax=1)
    ax.set_xticks(range(len(names)))
    ax.set_yticks(range(len(names)))
    ax.set_xticklabels(names, rotation=30, ha='right')
    ax.set_yticklabels(names)
    for i in range(len(names)):
        for j in range(len(names)):
            ax.text(j, i, f'{corr[i, j]:.2f}', ha='center', va='center', fontsize=8.5,
                    color='white' if abs(corr[i, j]) > 0.55 else '#333333')
    ax.set_title('2 秒窗：谱面密度与音频/MV 特征的相关系数', fontsize=13)
    fig.colorbar(im, ax=ax, pad=0.02)
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'density_corr.png'), dpi=150)
    plt.close(fig)


def compare_modes():
    bm = json.load(open(os.path.join(DATA, 'beatmap_stats.json'), encoding='utf-8'))
    refs = [bm['main']] + bm['reference_charts']
    short = []
    for r in refs:
        lab = r['label'].replace("Rebo's +2 +2 +2 +2 +2 +2 +2 +2 +4 +4 +4 +4", "Rebo's +2/+4")
        short.append(lab)
    fig, axes = plt.subplots(1, 2, figsize=(16, 6.5),
                             gridspec_kw={'width_ratios': [1.25, 1]})
    ax = axes[0]
    for r, lab in zip(refs, short):
        c = '#4c78a8' if r['mode'] == 'mania' else '#f28e2b'
        m = 'o' if r['mode'] == 'mania' else 's'
        ax.scatter(r['objects'], r['avg_nps'], s=90, color=c, marker=m, alpha=0.85,
                   edgecolors='white', zorder=3)
        ax.annotate(lab, (r['objects'], r['avg_nps']), fontsize=8,
                    xytext=(5, 4), textcoords='offset points')
    ax.set_xlabel('物件数（mania 音符 / std 圈+滑条+转盘）')
    ax.set_ylabel('平均 nps')
    ax.set_title('9 张谱面：物件数 vs 平均密度（蓝=mania，橙=std）', fontsize=13)
    ax.grid(alpha=0.25)

    ax = axes[1]
    std = [r for r in refs if r['mode'] == 'std']
    labels = [r['label'].replace("Rebo's +2 +2 +2 +2 +2 +2 +2 +2 +4 +4 +4 +4", "Rebo's +2/+4") for r in std]
    sv_counts = [r['inherited'] for r in std]
    slider = [r['slider_ratio'] for r in std]
    y = np.arange(len(std))
    ax.barh(y - 0.2, sv_counts, height=0.4, color='#b279a2', label='inherited(SV) 点数')
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=8)
    ax.set_xlabel('inherited 点数')
    ax.set_title('std 六张：SV 点数 vs 滑条占比', fontsize=13)
    ax.legend(loc='lower right', fontsize=8)
    ax.grid(alpha=0.25, axis='x')
    ax2 = ax.twiny()
    ax2.plot(slider, y + 0.2, 'o', color='#59a14f')
    ax2.set_xlabel('滑条占比 (%)', color='#59a14f')
    ax2.tick_params(axis='x', colors='#59a14f')
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'compare_modes.png'), dpi=150)
    plt.close(fig)


def video_rhythm():
    bm = json.load(open(os.path.join(DATA, 'beatmap_stats.json'), encoding='utf-8'))
    vs = json.load(open(os.path.join(DATA, 'video_stats.json'), encoding='utf-8'))
    bins = vs['bins_2s']
    x = [b['nps'] for b in bins]
    y = [b['cuts'] for b in bins]
    r = float(np.corrcoef(x, y)[0, 1])
    fig, axes = plt.subplots(2, 1, figsize=(14, 8))
    ax = axes[0]
    ax.scatter(x, y, s=34, c=[b['t'] for b in bins], cmap='viridis', alpha=0.8)
    ax.set_xlabel('谱面密度（nps / 2s）')
    ax.set_ylabel('MV 场景切换数（每 2s）')
    ax.set_title(f'MV 剪辑节奏 vs 谱面密度：r ≈ {r:.2f}', fontsize=13)
    ax.grid(alpha=0.25)

    ax = axes[1]
    secs = vs['sections']
    names = [s['section'].split('：')[0] for s in secs]
    cpm = [s['cuts_per_min'] for s in secs]
    nps = [s['rms_db'] for s in secs]
    xi = np.arange(len(secs))
    ax.bar(xi, cpm, color='#b279a2', alpha=0.8, label='场景切换/分钟')
    ax.set_ylabel('切换 / 分钟', color='#b279a2')
    ax.set_xticks(xi)
    ax.set_xticklabels(names, rotation=25, ha='right', fontsize=9)
    ax2 = ax.twinx()
    ax2.plot(xi, nps, color='#e45756', marker='o', lw=1.8, label='RMS dB')
    ax2.set_ylabel('RMS dB', color='#e45756')
    ax.set_title('分段 MV 剪辑密度与响度', fontsize=13)
    ax.grid(alpha=0.25, axis='y')
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'video_rhythm.png'), dpi=150)
    plt.close(fig)


if __name__ == '__main__':
    timeline()
    lane_heatmap()
    lyric_scatter()
    section_profile()
    density_corr()
    compare_modes()
    video_rhythm()
    print('charts written to', CH)
