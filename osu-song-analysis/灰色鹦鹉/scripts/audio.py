#!/usr/bin/env python3
"""逐秒声学特征、分段音色/调性，以及「人声存在感」（原曲 vs 伴奏）。"""
import json, os, sys
import numpy as np
import librosa

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA, ROOT, SECTIONS

AUDIO_DIR = os.path.join(ROOT, 'audio')
OUT = DATA
SR = 22050
HOP = 512
N_FFT = 2048

MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']


def key_of(chroma_mean):
    scores = []
    for i in range(12):
        for mode, prof in (('大调', MAJOR), ('小调', MINOR)):
            scores.append((float(np.corrcoef(np.roll(prof, i), chroma_mean)[0, 1]),
                           NAMES[i] + mode))
    scores.sort(reverse=True)
    return scores[0]


def band_mask(freqs, lo, hi):
    return (freqs >= lo) & (freqs < hi)


def frame_energy(y):
    S = np.abs(librosa.stft(y, n_fft=N_FFT, hop_length=HOP)) ** 2
    freqs = librosa.fft_frequencies(sr=SR, n_fft=N_FFT)
    return S, freqs


def analyze():
    y, sr = librosa.load(os.path.join(AUDIO_DIR, 'original320.mp3'), sr=SR, mono=True)
    yi, _ = librosa.load(os.path.join(AUDIO_DIR, 'instrumental.mp3'), sr=SR, mono=True)
    n = min(len(y), len(yi))
    y, yi = y[:n], yi[:n]
    dur = n / sr

    rms = librosa.feature.rms(y=y, frame_length=N_FFT, hop_length=HOP)[0]
    t = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=HOP)
    db = librosa.amplitude_to_db(rms, ref=1.0)
    cent = librosa.feature.spectral_centroid(y=y, sr=sr, hop_length=HOP)[0]
    roll = librosa.feature.spectral_rolloff(y=y, sr=sr, hop_length=HOP, roll_percent=0.85)[0]
    flat = librosa.feature.spectral_flatness(y=y, hop_length=HOP)[0]
    zcr = librosa.feature.zero_crossing_rate(y, hop_length=HOP)[0]
    onset = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP)

    S, freqs = frame_energy(y)
    Si, _ = frame_energy(yi)
    total = S.sum(axis=0) + 1e-12
    low = S[band_mask(freqs, 20, 250)].sum(axis=0) / total
    mid = S[band_mask(freqs, 250, 2000)].sum(axis=0) / total
    high = S[band_mask(freqs, 2000, 8000)].sum(axis=0) / total

    # 人声频段（300–3400 Hz）能量差：原曲 / 伴奏。
    # 伴奏版前 13 秒近乎静音（官方伴奏上传缺陷），此区间置为缺失值。
    bm = band_mask(freqs, 300, 3400)
    eo = S[bm].sum(axis=0) + 1e-12
    ei = Si[bm].sum(axis=0) + 1e-12
    vocal_db = 10 * np.log10(eo / ei)
    rms_i = librosa.feature.rms(y=yi, frame_length=N_FFT, hop_length=HOP)[0]
    gate = librosa.amplitude_to_db(rms_i, ref=1.0) > -45
    vocal_db = np.where(gate, vocal_db, np.nan)

    rows = []
    for s in range(int(np.ceil(dur))):
        m = (t >= s) & (t < s + 1)
        if not m.any():
            continue
        vm = vocal_db[m]
        rows.append({
            't': s,
            'rms_db': round(float(db[m].mean()), 2),
            'centroid': round(float(cent[m].mean()), 1),
            'rolloff': round(float(roll[m].mean()), 1),
            'flatness': round(float(flat[m].mean()), 5),
            'zcr': round(float(zcr[m].mean()), 4),
            'onset': round(float(onset[m].mean()), 3),
            'low_pct': round(float(low[m].mean() * 100), 1),
            'mid_pct': round(float(mid[m].mean() * 100), 1),
            'high_pct': round(float(high[m].mean() * 100), 1),
            'vocal_db': (round(float(np.nanmean(vm)), 2) if np.isfinite(vm).any() else None),
        })

    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    sec_stats = []
    for name, a, b in SECTIONS:
        if a >= dur:
            continue
        b = min(b, dur)
        m = (t >= a) & (t < b)
        cm = chroma[:, (t >= a) & (t < b)].mean(axis=1)
        corr, key = key_of(cm)
        vm = vocal_db[m]
        valid = np.isfinite(vm)
        sec_stats.append({
            'section': name, 'start': a, 'end': b,
            'rms_db': round(float(db[m].mean()), 2),
            'centroid': round(float(cent[m].mean()), 1),
            'low_pct': round(float(low[m].mean() * 100), 1),
            'mid_pct': round(float(mid[m].mean() * 100), 1),
            'high_pct': round(float(high[m].mean() * 100), 1),
            'vocal_db': (round(float(np.nanmean(vm)), 2) if valid.mean() >= 0.5 else None),
            'onset': round(float(onset[m].mean()), 3),
            'key': key, 'key_corr': round(corr, 3),
            'chroma': [round(float(x), 3) for x in cm],
        })

    p10, p95 = np.percentile(db, [10, 95])
    summary = {
        'duration_s': round(dur, 2), 'sr': sr,
        'rms_mean_db': round(float(db.mean()), 2),
        'dynamic_range_db': round(float(p95 - p10), 2),
        'sections': sec_stats,
        'per_second': rows,
    }
    json.dump(summary, open(os.path.join(OUT, 'acoustic.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('duration', round(dur, 2), 'mean', summary['rms_mean_db'],
          'range', summary['dynamic_range_db'])
    for s in sec_stats:
        v = '  n/a' if s['vocal_db'] is None else f"{s['vocal_db']:>5.1f}"
        print(f"{s['section']:<22} {s['rms_db']:>6.1f} dB  centroid {s['centroid']:>6.0f}  "
              f"low {s['low_pct']:>4.1f}% high {s['high_pct']:>4.1f}%  "
              f"vocal {v} dB  {s['key']} (r={s['key_corr']})")


if __name__ == '__main__':
    analyze()
