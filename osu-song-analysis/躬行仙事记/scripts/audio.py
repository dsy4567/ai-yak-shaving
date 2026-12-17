#!/usr/bin/env python3
"""逐秒声学特征、分段音色/调性，以及「人声存在感」（原曲 vs 伴奏）。

时间基准：谱面包内的 audio.mp3（与谱面严格同源）。
人声存在感：网易云原曲 / 官方伴奏（两者同一母带，与谱面音频实测偏移 ~0.07 s，
脚本内用互相关估计后对齐）。
"""
import json, os, sys
import numpy as np
import librosa

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA, ROOT, SECTIONS

AUDIO_OSU = os.path.join(ROOT, 'extracted', 'set2385067', 'audio.mp3')
AUDIO_ORIG = os.path.join(ROOT, 'audio', 'original320.mp3')
AUDIO_INST = os.path.join(ROOT, 'audio', 'instrumental.mp3')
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


def estimate_lag(y_ref, y_other):
    """估计 y_other 相对 y_ref 的延迟（秒）。正数表示 other 更早。"""
    e1 = librosa.onset.onset_strength(y=y_ref, sr=SR, hop_length=HOP)
    e2 = librosa.onset.onset_strength(y=y_other, sr=SR, hop_length=HOP)
    e1 = (e1 - e1.mean()) / (e1.std() + 1e-9)
    e2 = (e2 - e2.mean()) / (e2.std() + 1e-9)
    c = np.correlate(e1, e2, mode='full') / max(len(e1), len(e2))
    lag = int(np.argmax(c)) - len(e2) + 1
    return lag * HOP / SR, float(c.max())


def analyze():
    y, sr = librosa.load(AUDIO_OSU, sr=SR, mono=True)
    dur = len(y) / sr

    rms = librosa.feature.rms(y=y, frame_length=N_FFT, hop_length=HOP)[0]
    t = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=HOP)
    db = librosa.amplitude_to_db(rms, ref=1.0)
    cent = librosa.feature.spectral_centroid(y=y, sr=sr, hop_length=HOP)[0]
    roll = librosa.feature.spectral_rolloff(y=y, sr=sr, hop_length=HOP, roll_percent=0.85)[0]
    flat = librosa.feature.spectral_flatness(y=y, hop_length=HOP)[0]
    zcr = librosa.feature.zero_crossing_rate(y, hop_length=HOP)[0]
    onset = librosa.onset.onset_strength(y=y, sr=sr, hop_length=HOP)

    S = np.abs(librosa.stft(y, n_fft=N_FFT, hop_length=HOP)) ** 2
    freqs = librosa.fft_frequencies(sr=sr, n_fft=N_FFT)
    total = S.sum(axis=0) + 1e-12
    low = S[band_mask(freqs, 20, 250)].sum(axis=0) / total
    mid = S[band_mask(freqs, 250, 2000)].sum(axis=0) / total
    high = S[band_mask(freqs, 2000, 8000)].sum(axis=0) / total

    # 人声频段差：用网易云原曲/伴奏（同一母带），对齐到谱面音频时间轴
    yo, _ = librosa.load(AUDIO_ORIG, sr=SR, mono=True)
    yi, _ = librosa.load(AUDIO_INST, sr=SR, mono=True)
    lag, corr = estimate_lag(y, yo)
    n = min(len(yo), len(yi))
    yo, yi = yo[:n], yi[:n]
    So = np.abs(librosa.stft(yo, n_fft=N_FFT, hop_length=HOP)) ** 2
    Si = np.abs(librosa.stft(yi, n_fft=N_FFT, hop_length=HOP)) ** 2
    bm = band_mask(freqs, 300, 3400)
    eo = So[bm].sum(axis=0) + 1e-12
    ei = Si[bm].sum(axis=0) + 1e-12
    vocal_db = 10 * np.log10(eo / ei)
    rms_i = librosa.feature.rms(y=yi, frame_length=N_FFT, hop_length=HOP)[0]
    g = (librosa.amplitude_to_db(rms_i, ref=1.0) > -45)
    vocal_db = np.where(g, vocal_db, np.nan)
    t_v = librosa.frames_to_time(np.arange(len(vocal_db)), sr=sr, hop_length=HOP) + lag

    rows = []
    for s in range(int(np.ceil(dur))):
        m = (t >= s) & (t < s + 1)
        if not m.any():
            continue
        vm = vocal_db[(t_v >= s) & (t_v < s + 1)]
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
        bb = min(b, dur)
        m = (t >= a) & (t < bb)
        cm = chroma[:, m].mean(axis=1)
        corr_k, key = key_of(cm)
        vm = vocal_db[(t_v >= a) & (t_v < bb)]
        valid = np.isfinite(vm)
        sec_stats.append({
            'section': name, 'start': a, 'end': bb,
            'rms_db': round(float(db[m].mean()), 2),
            'centroid': round(float(cent[m].mean()), 1),
            'low_pct': round(float(low[m].mean() * 100), 1),
            'mid_pct': round(float(mid[m].mean() * 100), 1),
            'high_pct': round(float(high[m].mean() * 100), 1),
            'vocal_db': (round(float(np.nanmean(vm)), 2) if valid.mean() >= 0.5 else None),
            'onset': round(float(onset[m].mean()), 3),
            'key': key, 'key_corr': round(corr_k, 3),
            'chroma': [round(float(x), 3) for x in cm],
        })

    p10, p95 = np.percentile(db, [10, 95])
    summary = {
        'duration_s': round(dur, 2), 'sr': sr,
        'rms_mean_db': round(float(db.mean()), 2),
        'dynamic_range_db': round(float(p95 - p10), 2),
        'vocal_align': {'lag_s': round(lag, 3), 'corr': round(corr, 3)},
        'sections': sec_stats,
        'per_second': rows,
    }
    json.dump(summary, open(os.path.join(OUT, 'acoustic.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('duration', round(dur, 2), 'mean', summary['rms_mean_db'],
          'range', summary['dynamic_range_db'], 'vocal lag', round(lag, 3), 'corr', round(corr, 3))
    for s in sec_stats:
        v = '  n/a' if s['vocal_db'] is None else f"{s['vocal_db']:>5.1f}"
        print(f"{s['section']:<26} {s['rms_db']:>6.1f} dB  cent {s['centroid']:>5.0f}  "
              f"low {s['low_pct']:>4.1f}% high {s['high_pct']:>4.1f}%  "
              f"vocal {v} dB  {s['key']} (r={s['key_corr']})")


if __name__ == '__main__':
    analyze()
