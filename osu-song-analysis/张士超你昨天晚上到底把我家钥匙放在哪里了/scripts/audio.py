#!/usr/bin/env python3
"""两版音频的逐秒声学特征与分段色度/调性分析。"""
import json, os
import numpy as np
import librosa

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data')

SECTIONS = [
    ('S0 序奏', 0, 37.75),
    ('S1 主歌一', 37.75, 81.09),
    ('S2 主歌二', 81.09, 142.22),
    ('S3 慢板', 142.22, 217.89),
    ('S4 转场', 217.89, 220.31),
    ('S5 器乐间奏', 220.31, 246.75),
    ('S6 配一把', 246.75, 264.25),
    ('S7 英文副歌', 264.25, 322.89),
    ('S8 尾声', 322.89, 333.19),
]

MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']


def key_of(chroma_mean):
    scores = []
    for i in range(12):
        for mode, prof in (('大调', MAJOR), ('小调', MINOR)):
            scores.append((float(np.corrcoef(np.roll(prof, i), chroma_mean)[0, 1]), NAMES[i] + mode))
    scores.sort(reverse=True)
    return scores[0]


def analyze(path, tag):
    y, sr = librosa.load(path, sr=22050, mono=True)
    dur = len(y) / sr
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=512)[0]
    t = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=512)
    db = librosa.amplitude_to_db(rms, ref=1.0)
    cent = librosa.feature.spectral_centroid(y=y, sr=sr, hop_length=512)[0]
    roll = librosa.feature.spectral_rolloff(y=y, sr=sr, hop_length=512, roll_percent=0.85)[0]
    flat = librosa.feature.spectral_flatness(y=y, hop_length=512)[0]
    zcr = librosa.feature.zero_crossing_rate(y, hop_length=512)[0]
    onset_env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=512)
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)

    rows = []
    for s in range(int(np.ceil(dur))):
        m = (t >= s) & (t < s + 1)
        if not m.any():
            continue
        rows.append({
            't': s,
            'rms_db': round(float(db[m].mean()), 2),
            'centroid': round(float(cent[m].mean()), 1),
            'rolloff': round(float(roll[m].mean()), 1),
            'flatness': round(float(flat[m].mean()), 5),
            'zcr': round(float(zcr[m].mean()), 4),
            'onset': round(float(onset_env[m].mean()), 3),
        })

    # 分段色度与调性（只对交响版有意义，原版时间轴不同）
    sec_stats = []
    for name, a, b in SECTIONS:
        if a >= dur:
            continue
        m = (t >= a) & (t < min(b, dur))
        cm = chroma[:, (t >= a) & (t < min(b, dur))].mean(axis=1)
        corr, key = key_of(cm)
        sec_stats.append({
            'section': name, 'start': a, 'end': min(b, dur),
            'rms_db': round(float(db[m].mean()), 2),
            'centroid': round(float(cent[m].mean()), 1),
            'key': key, 'key_corr': round(corr, 3),
            'chroma': [round(float(x), 3) for x in cm],
        })

    p10, p95 = np.percentile(db, [10, 95])
    summary = {
        'tag': tag, 'duration_s': round(dur, 2), 'sr': sr,
        'peak_db': round(float(db.max()), 2),
        'rms_mean_db': round(float(db.mean()), 2),
        'dynamic_range_db': round(float(p95 - p10), 2),
        'sections': sec_stats,
        'per_second': rows,
    }
    json.dump(summary, open(os.path.join(OUT, f'acoustic_{tag}.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print(tag, 'dur', round(dur, 2), 'peak', summary['peak_db'],
          'mean', summary['rms_mean_db'], 'range', summary['dynamic_range_db'])
    for s in sec_stats:
        print(f"  {s['section']}: {s['rms_db']} dB, centroid {s['centroid']}, {s['key']} (r={s['key_corr']})")


if __name__ == '__main__':
    analyze(os.path.join(ROOT, 'audio', 'symphonic2021.mp3'), 'symphonic2021')
    analyze(os.path.join(ROOT, 'audio', 'original2016.mp3'), 'original2016')
