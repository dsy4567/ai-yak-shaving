#!/usr/bin/env python3
"""逐秒声学特征、分段音色/调性，以及三份音源的偏移/编码对照。

时间基准：Lude osz 的 audio.ogg（与谱面、视频同一时间轴）。
网易云 320k 实测比 osu 音频早 6.511 s（同一母带），做对齐检查。
本曲没有官方伴奏，无法做「原曲/伴奏人声频段差」；改用 300–3400 Hz 能量占比
作为「人声频段占比」的粗略代理（voice_pct），仅供趋势参考。
"""
import json, os, sys
import numpy as np
import librosa

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA, ROOT, SECTIONS, AUDIO_OSU, AUDIO_NE, EX_NEK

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


def fft_valid_correlate(a, seg):
    """返回 seg 在 a 中最佳匹配的起始样本下标（FFT 实现，等价于 np.correlate valid）。"""
    n = len(a) + len(seg) - 1
    nfft = 1 << int(np.ceil(np.log2(n)))
    c = np.fft.irfft(np.fft.rfft(a, nfft) * np.conj(np.fft.rfft(seg, nfft)), nfft)
    valid = c[:len(a) - len(seg) + 1]
    idx = int(np.argmax(np.abs(valid)))
    # 归一化相关系数
    chunk = a[idx:idx + len(seg)]
    r = float(np.dot(chunk, seg) / (np.linalg.norm(chunk) * np.linalg.norm(seg) + 1e-12))
    return idx, r


def align_check():
    """用网易云 30–40 s 的波形片段在 osu 音频中定位，求偏移。"""
    a, sr = librosa.load(AUDIO_OSU, sr=11025, mono=True)
    b, _ = librosa.load(AUDIO_NE, sr=11025, mono=True)
    a = (a - a.mean()) / (a.std() + 1e-9)
    b = (b - b.mean()) / (b.std() + 1e-9)
    s0 = 30
    seg = b[s0 * 11025:(s0 + 10) * 11025]
    idx, r = fft_valid_correlate(a, seg)
    osu_t = idx / 11025
    return {'offset_s': round(osu_t - s0, 3), 'corr': round(r, 4),
            'probe': f'netease {s0}-{s0+10}s -> osu {osu_t:.2f}s'}


def source_compare():
    """同一段（osu 60–140 s）三份音源的响度/质心对照。"""
    paths = {
        'lude_ogg_175k': AUDIO_OSU,
        'nekathe_mp3_192k': os.path.join(EX_NEK, 'audio.mp3'),
        'netease_320k': AUDIO_NE,
    }
    out = {}
    t0, t1 = 60.0, 140.0
    for label, path in paths.items():
        y, sr = librosa.load(path, sr=SR, mono=True)
        if label == 'netease_320k':
            # 网易云时间轴 = osu 时间轴 - 6.511 s
            y = y[int(6.511 * sr):]
        seg = y[int(t0 * sr):int(t1 * sr)]
        rms = librosa.feature.rms(y=seg, frame_length=N_FFT, hop_length=HOP)[0]
        db = librosa.amplitude_to_db(rms, ref=1.0)
        cent = librosa.feature.spectral_centroid(y=seg, sr=sr, hop_length=HOP)[0]
        y_full_dur = len(librosa.load(path, sr=SR, mono=True)[0]) / sr
        out[label] = {'duration_s': round(y_full_dur, 2),
                      'rms_60_140_db': round(float(db.mean()), 2),
                      'centroid_60_140_hz': round(float(cent.mean()), 1)}
    return out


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
    voice = S[band_mask(freqs, 300, 3400)].sum(axis=0) / total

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
            'onset': round(float(onset[m].mean()), 3),
            'low_pct': round(float(low[m].mean() * 100), 1),
            'mid_pct': round(float(mid[m].mean() * 100), 1),
            'high_pct': round(float(high[m].mean() * 100), 1),
            'voice_pct': round(float(voice[m].mean() * 100), 1),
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
        sec_stats.append({
            'section': name, 'start': a, 'end': bb,
            'rms_db': round(float(db[m].mean()), 2),
            'centroid': round(float(cent[m].mean()), 1),
            'low_pct': round(float(low[m].mean() * 100), 1),
            'mid_pct': round(float(mid[m].mean() * 100), 1),
            'high_pct': round(float(high[m].mean() * 100), 1),
            'voice_pct': round(float(voice[m].mean() * 100), 1),
            'onset': round(float(onset[m].mean()), 3),
            'key': key, 'key_corr': round(corr_k, 3),
            'chroma': [round(float(x), 3) for x in cm],
        })

    p10, p95 = np.percentile(db, [10, 95])
    summary = {
        'duration_s': round(dur, 2), 'sr': sr,
        'rms_mean_db': round(float(db.mean()), 2),
        'dynamic_range_db': round(float(p95 - p10), 2),
        'align_check': align_check(),
        'sources': source_compare(),
        'sections': sec_stats,
        'per_second': rows,
    }
    json.dump(summary, open(os.path.join(OUT, 'acoustic.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    print('duration', round(dur, 2), 'mean', summary['rms_mean_db'],
          'range', summary['dynamic_range_db'], 'align', summary['align_check'])
    print('sources:', json.dumps(summary['sources'], ensure_ascii=False))
    for s in sec_stats:
        print(f"{s['section']:<34} {s['rms_db']:>6.1f} dB  cent {s['centroid']:>5.0f}  "
              f"low {s['low_pct']:>4.1f}% high {s['high_pct']:>4.1f}%  "
              f"voice {s['voice_pct']:>4.1f}%  {s['key']} (r={s['key_corr']})")


if __name__ == '__main__':
    analyze()
