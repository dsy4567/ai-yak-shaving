# 单曲声学特征分析：初音ミクの消失（网易云 514765051，320k）
# 输出 data/acoustic.json；BPM 同时给出 librosa 与自相关候选，供拍级判断
import json
import os
import sys

import librosa
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
song = json.load(open(os.path.join(DATA, "song.json"), encoding="utf-8"))
path = os.path.join(ROOT, song["audio"]["file"])

y, sr = librosa.load(path, sr=22050, mono=True)
dur = librosa.get_duration(y=y, sr=sr)

hop = 512
S = np.abs(librosa.stft(y, n_fft=2048, hop_length=hop))
freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)

rms = librosa.feature.rms(y=y, hop_length=hop)[0]
db = librosa.amplitude_to_db(rms + 1e-9)
centroid = librosa.feature.spectral_centroid(S=S, sr=sr)[0]
bandwidth = librosa.feature.spectral_bandwidth(S=S, sr=sr)[0]
rolloff = librosa.feature.spectral_rolloff(S=S, sr=sr, roll_percent=0.85)[0]
flatness = librosa.feature.spectral_flatness(S=S)[0]
zcr = librosa.feature.zero_crossing_rate(y, hop_length=hop)[0]

band_energy = np.sum(S ** 2, axis=1)  # 每个频点的总能量
total = band_energy.sum() + 1e-9
low = band_energy[freqs < 250].sum() / total
mid = band_energy[(freqs >= 250) & (freqs < 4000)].sum() / total
high = band_energy[freqs >= 4000].sum() / total

harmonic, percussive = librosa.effects.hpss(y)
h_energy = np.sum(harmonic ** 2)
p_energy = np.sum(percussive ** 2)
harmonic_ratio = h_energy / (h_energy + p_energy + 1e-9)

onset_env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
onsets = librosa.onset.onset_detect(onset_envelope=onset_env, sr=sr, hop_length=hop, units="time")
ioi = np.diff(onsets)
onset_per_min = len(onsets) / dur * 60

tempo, beats = librosa.beat.beat_track(onset_envelope=onset_env, sr=sr, hop_length=hop, units="time")
tempo_val = float(np.atleast_1d(tempo)[0])

# 自相关找拍级候选：在 0.15–1.2 s 里取峰
ac = librosa.autocorrelate(onset_env, max_size=len(onset_env))
fps = sr / hop
lags = np.arange(len(ac)) / fps
mask = (lags >= 0.15) & (lags <= 1.2)
cand = []
idx = np.where(mask)[0]
for i in idx:
    if 0 < i < len(ac) - 1 and ac[i] > ac[i - 1] and ac[i] >= ac[i + 1]:
        cand.append((float(ac[i]), float(60.0 / lags[i]), float(lags[i])))
cand.sort(reverse=True)
tempo_candidates = [{"bpm": round(b, 2), "lagSec": round(l, 3), "strength": round(float(s), 2)} for s, b, l in cand[:8]]

# 调性：Krumhansl-Schmuckler
chroma = librosa.feature.chroma_cqt(y=y, sr=sr).mean(axis=1)
krum = {
    "major": np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]),
    "minor": np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]),
}
names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
key_scores = []
for mode, tmpl in krum.items():
    for i in range(12):
        key_scores.append((float(np.corrcoef(chroma, np.roll(tmpl, i))[0, 1]), names[i] + ("大调" if mode == "major" else "小调")))
key_scores.sort(reverse=True)
key = {"best": key_scores[0][1], "r": round(key_scores[0][0], 3), "top3": [{"key": k, "r": round(r, 3)} for r, k in key_scores[:3]]}

# 分段：1 秒粒度的响度/质心/过零率，供结构分析
frame_times = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=hop)
per_sec = []
for sec in range(int(np.ceil(dur))):
    m = (frame_times >= sec) & (frame_times < sec + 1)
    if not m.any():
        continue
    per_sec.append({
        "sec": sec,
        "rmsDb": round(float(db[m].mean()), 2),
        "centroidHz": round(float(centroid[m].mean()), 0),
        "zcr": round(float(zcr[m].mean()), 4),
        "flatness": round(float(flatness[m].mean()), 4),
    })

# 中/侧声道：整体混音宽度
mono, sr2 = librosa.load(path, sr=22050, mono=False)
if mono.ndim == 2 and mono.shape[0] == 2:
    m_ch = (mono[0] + mono[1]) / 2
    s_ch = (mono[0] - mono[1]) / 2
    side_ratio = float(np.sum(s_ch ** 2) / (np.sum(m_ch ** 2) + np.sum(s_ch ** 2) + 1e-9))
else:
    side_ratio = None

out = {
    "file": song["audio"]["file"],
    "durationSec": round(dur, 2),
    "sampleRate": sr,
    "tempoLibrosa": round(tempo_val, 2),
    "tempoCandidates": tempo_candidates,
    "beatCount": int(len(beats)),
    "onsetPerMin": round(float(onset_per_min), 1),
    "onsetIoiStdSec": round(float(np.std(ioi)), 4) if len(ioi) else None,
    "rmsDbMean": round(float(db.mean()), 2),
    "rmsDbP95": round(float(np.percentile(db, 95)), 2),
    "rmsDbP5": round(float(np.percentile(db, 5)), 2),
    "dynamicRangeDb": round(float(np.percentile(db, 95) - np.percentile(db, 5)), 2),
    "centroidHz": round(float(centroid.mean()), 0),
    "bandwidthHz": round(float(bandwidth.mean()), 0),
    "rolloff85Hz": round(float(rolloff.mean()), 0),
    "zcr": round(float(zcr.mean()), 4),
    "flatness": round(float(flatness.mean()), 4),
    "lowRatio": round(float(low), 3),
    "midRatio": round(float(mid), 3),
    "highRatio": round(float(high), 3),
    "harmonicRatio": round(float(harmonic_ratio), 3),
    "sideEnergyRatio": round(side_ratio, 3) if side_ratio is not None else None,
    "key": key,
    "perSecond": per_sec,
}
json.dump(out, open(os.path.join(DATA, "acoustic.json"), "w"), ensure_ascii=False, indent=2)
print(json.dumps({k: v for k, v in out.items() if k not in ("perSecond", "tempoCandidates")}, ensure_ascii=False, indent=2))
print("tempoCandidates:")
for c in tempo_candidates:
    print(" ", c)
