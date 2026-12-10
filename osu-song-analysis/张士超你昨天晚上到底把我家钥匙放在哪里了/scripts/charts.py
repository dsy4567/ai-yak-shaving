#!/usr/bin/env python3
"""生成分析图表。"""
import json, os, re
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
CH = os.path.join(ROOT, 'charts')
os.makedirs(CH, exist_ok=True)

FONT = '/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc'
fm.fontManager.addfont(FONT)
plt.rcParams['font.family'] = 'Noto Sans CJK JP'
plt.rcParams['axes.unicode_minus'] = False

SECTIONS = [
    ('S0 序奏', 0, 37.75), ('S1 主歌一', 37.75, 81.09), ('S2 主歌二', 81.09, 142.22),
    ('S3 慢板', 142.22, 217.89), ('S4 转场', 217.89, 220.31), ('S5 间奏', 220.31, 246.75),
    ('S6 配一把', 246.75, 264.25), ('S7 英文副歌', 264.25, 322.89), ('S8 尾声', 322.89, 333.19),
]
COLORS = ['#e8f1f8', '#ffffff', '#e8f1f8', '#fff3e0', '#ffffff', '#e8f1f8', '#ffffff', '#fde8e8', '#f5f5f5']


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


def shade(ax):
    for (name, a, b), c in zip(SECTIONS, COLORS):
        ax.axvspan(a, b, color=c, zorder=0)


def timeline():
    bm = json.load(open(os.path.join(DATA, 'beatmap_stats.json'), encoding='utf-8'))
    ac = json.load(open(os.path.join(DATA, 'acoustic_symphonic2021.json'), encoding='utf-8'))
    tps = bm['timing_points']

    fig, axes = plt.subplots(3, 1, figsize=(15, 10), sharex=True,
                             gridspec_kw={'height_ratios': [2.2, 2, 2]})

    # BPM
    ax = axes[0]
    shade(ax)
    xs, ys = [], []
    for i, tp in enumerate(tps):
        start = tp['time'] / 1000
        end = tps[i + 1]['time'] / 1000 if i + 1 < len(tps) else 333.19
        xs += [start, end]
        ys += [tp['bpm'], tp['bpm']]
    ax.plot(xs, ys, color='#c0392b', lw=2)
    ax.set_ylabel('BPM（谱面测速）')
    ax.set_ylim(30, 130)
    ax.set_title('《张士超》交响合唱版：谱面 BPM、音符密度与响度的时间对齐', fontsize=15)
    for (name, a, b), y in zip(SECTIONS, [122] * 9):
        ax.text((a + b) / 2, y, name.split(' ')[0], ha='center', fontsize=9, color='#555')

    # density
    ax = axes[1]
    shade(ax)
    bins = [b for b in bm['density_2s'] if b['t'] < 334]
    ax.bar([b['t'] for b in bins], [b['nps'] for b in bins], width=1.8,
           color='#2c7fb8', alpha=.75)
    ax2 = ax.twinx()
    sec = bm['sections']
    ax2.plot([(r['start'] + r['end']) / 2 for r in sec], [r['hold_pct'] for r in sec],
             'o-', color='#e67e22', lw=1.5, ms=4)
    ax2.set_ylabel('长条占比 %', color='#e67e22')
    ax2.set_ylim(0, 105)
    ax.set_ylabel('音符密度（个/秒，2s 窗）')

    # loudness / centroid
    ax = axes[2]
    shade(ax)
    ps = ac['per_second']
    ax.plot([p['t'] for p in ps], [p['rms_db'] for p in ps], color='#27ae60', lw=1.4)
    ax.set_ylabel('RMS（dBFS）', color='#27ae60')
    ax.set_xlabel('时间（秒）')
    ax3 = ax.twinx()
    ax3.plot([p['t'] for p in ps], [p['centroid'] for p in ps], color='#8e44ad', lw=0.9, alpha=.7)
    ax3.set_ylabel('频谱质心（Hz）', color='#8e44ad')

    # lyric markers on top panel
    for t, txt in parse_lrc(os.path.join(DATA, 'symphonic2021.lrc')):
        axes[0].axvline(t, color='#999', lw=0.5, ls=':', alpha=.6)
    axes[0].set_xlim(0, 333.2)
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'timeline.png'), dpi=140)
    plt.close(fig)
    print('timeline.png')


def lane_heatmap():
    import csv
    notes = list(csv.DictReader(open(os.path.join(DATA, 'notes.csv'), encoding='utf-8')))
    bins = np.arange(0, 336, 5)
    mat = np.zeros((4, len(bins) - 1))
    for n in notes:
        t = int(n['time_ms']) / 1000
        i = min(len(bins) - 2, int(t // 5))
        mat[int(n['lane'])][i] += 1
    fig, ax = plt.subplots(figsize=(15, 3.6))
    im = ax.imshow(mat, aspect='auto', origin='lower', cmap='YlGnBu',
                   extent=[0, 335, -0.5, 3.5])
    ax.set_yticks(range(4))
    ax.set_yticklabels(['键1', '键2', '键3', '键4'])
    ax.set_xlabel('时间（秒）')
    ax.set_title('4K 键位使用热力图（5 秒窗，颜色越深音符越多）', fontsize=13)
    fig.colorbar(im, ax=ax, pad=0.01, label='音符数')
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'lane_heatmap.png'), dpi=140)
    plt.close(fig)
    print('lane_heatmap.png')


def version_compare():
    a = json.load(open(os.path.join(DATA, 'acoustic_symphonic2021.json'), encoding='utf-8'))
    b = json.load(open(os.path.join(DATA, 'acoustic_original2016.json'), encoding='utf-8'))
    fig, axes = plt.subplots(2, 1, figsize=(14, 6.5))
    for ax, d, color, title in [
        (axes[0], a, '#c0392b', '2021 交响合唱版（5:33）'),
        (axes[1], b, '#2c7fb8', '2016 原版（7:44）'),
    ]:
        ps = d['per_second']
        ax.plot([p['t'] for p in ps], [p['rms_db'] for p in ps], color=color, lw=1)
        ax.set_ylim(-60, -5)
        ax.set_ylabel('RMS（dBFS）')
        ax.set_title(title, fontsize=12, loc='left')
        ax.grid(alpha=.25)
    axes[1].set_xlabel('时间（秒）')
    fig.suptitle('两版响度包络对比：交响版更短、更平、更响', fontsize=14)
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'version_compare.png'), dpi=140)
    plt.close(fig)
    print('version_compare.png')


def comments_chart():
    st = json.load(open(os.path.join(DATA, 'comment_stats.json'), encoding='utf-8'))
    o, s = st['original2016'], st['symphonic2021']
    themes = [t for t in o['themes'] if o['themes'][t] + s['themes'][t] >= 10]
    x = np.arange(len(themes))
    fig, ax = plt.subplots(figsize=(12, 4.5))
    ax.bar(x - 0.2, [o['themes'][t] / o['sampled'] * 100 for t in themes], 0.4,
           label=f"2016 原版（样本 {o['sampled']}）", color='#2c7fb8')
    ax.bar(x + 0.2, [s['themes'][t] / s['sampled'] * 100 for t in themes], 0.4,
           label=f"2021 交响版（样本 {s['sampled']}）", color='#c0392b')
    ax.set_xticks(x)
    ax.set_xticklabels(themes, rotation=30, ha='right')
    ax.set_ylabel('提及率（%）')
    ax.set_title('两版评论的主题提及率', fontsize=13)
    ax.legend()
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'comments.png'), dpi=140)
    plt.close(fig)
    print('comments.png')


def lyric_scatter():
    import csv
    rows = list(csv.DictReader(open(os.path.join(DATA, 'lyric_alignment.csv'), encoding='utf-8')))
    xs, ys, labels = [], [], []
    for r in rows:
        txt = re.sub(r'[（）()？！，。、\s…]', '', r['lyric'])
        dur = float(r['end']) - float(r['start'])
        if not txt or dur <= 0:
            continue
        xs.append(len(txt) / dur)
        ys.append(float(r['nps']))
        labels.append(r['lyric'])
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.scatter(xs, ys, s=28, color='#2c7fb8', alpha=.7)
    k, b = np.polyfit(xs, ys, 1)
    xx = np.linspace(min(xs), max(xs), 10)
    ax.plot(xx, k * xx + b, color='#c0392b', lw=1.5,
            label=f'拟合线（r = {np.corrcoef(xs, ys)[0,1]:.2f}）')
    KEY_LABELS = ['大不了我自己再去重新配一把', '你没有接', '华师大的姑娘真的那么可爱吗？',
                  '凛冽的风 冰冷的雨', 'But I need my key', '昨天晚上 我走在回家路上']
    for x, y, lab in zip(xs, ys, labels):
        if lab in KEY_LABELS:
            ax.annotate(lab[:12], (x, y), fontsize=8, xytext=(3, 3), textcoords='offset points')
    ax.set_xlabel('歌词字速（字/秒）')
    ax.set_ylabel('音符密度（个/秒）')
    ax.set_title('歌词字速与谱面音符密度：中等正相关', fontsize=13)
    ax.legend()
    fig.tight_layout()
    fig.savefig(os.path.join(CH, 'lyric_scatter.png'), dpi=140)
    plt.close(fig)
    print('lyric_scatter.png')


if __name__ == '__main__':
    timeline()
    lane_heatmap()
    version_compare()
    comments_chart()
    lyric_scatter()
