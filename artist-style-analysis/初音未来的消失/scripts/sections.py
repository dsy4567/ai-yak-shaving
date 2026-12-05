# 按段落统计声学特征：响度、频谱、节奏活动、歌词密度、调性
# 段落边界依据 LRC 时间戳 + 结构标记（＜最高速の別れの歌＞ 等）
import json
import os
import re

import librosa
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
song = json.load(open(os.path.join(DATA, "song.json"), encoding="utf-8"))
path = os.path.join(ROOT, song["audio"]["file"])

y, sr = librosa.load(path, sr=22050, mono=True)
ym, _ = librosa.load(path, sr=22050, mono=False)
hop = 512
S = np.abs(librosa.stft(y, n_fft=2048, hop_length=hop))
freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)
rms = librosa.feature.rms(y=y, hop_length=hop)[0]
db = librosa.amplitude_to_db(rms + 1e-9)
cent = librosa.feature.spectral_centroid(S=S, sr=sr)[0]
flat = librosa.feature.spectral_flatness(S=S)[0]
zcr = librosa.feature.zero_crossing_rate(y, hop_length=hop)[0]
oe = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
onsets = librosa.onset.onset_detect(onset_envelope=oe, sr=sr, hop_length=hop, units="time", delta=0.02, wait=2)
chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
times = librosa.frames_to_time(np.arange(len(rms)), sr=sr, hop_length=hop)

krum = {
    "major": np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]),
    "minor": np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]),
}
names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

lyr = []
for line in song["lyric"]["rawLrc"].splitlines():
    m = re.match(r"\[(\d+):(\d+\.\d+)\](.*)", line)
    if m:
        lyr.append((int(m.group(1)) * 60 + float(m.group(2)), m.group(3).strip()))

SECTIONS = [
    ("前奏", 0, 25),
    ("主歌 1", 25, 40),
    ("器乐间奏", 40, 58),
    ("低语段", 58, 65),
    ("主歌 2", 65, 105),
    ("预副歌", 105, 117),
    ("最高速副歌", 117, 139),
    ("「歌いたい」间奏", 139, 168),
    ("崩坏独白", 168, 217),
    ("压缩过渡", 217, 225),
    ("终段再现", 225, 260),
    ("尾声致谢", 260, 274),
    ("错误画面 + 淡出", 274, 287),
]

out = []
for name, a, b in SECTIONS:
    m = (times >= a) & (times < b)
    seg = S[:, int(a * sr / hop):int(b * sr / hop)] ** 2
    be = seg.sum(axis=1)
    tot = be.sum() + 1e-9
    # 立体声
    ia, ib = int(a * sr), int(b * sr)
    if ym.ndim == 2:
        l, r = ym[0, ia:ib], ym[1, ia:ib]
        side = np.sum(((l - r) / 2) ** 2)
        mid = np.sum(((l + r) / 2) ** 2)
        side_ratio = float(side / (side + mid + 1e-9))
    else:
        side_ratio = None
    ch = chroma[:, int(a * sr / hop):int(b * sr / hop)].mean(axis=1)
    scores = []
    for mode in ("major", "minor"):
        for i in range(12):
            scores.append((float(np.corrcoef(ch, np.roll(krum[mode], i))[0, 1]), names[i] + ("大调" if mode == "major" else "小调")))
    scores.sort(reverse=True)
    chars = sum(len(re.sub(r"[^\w\u3040-\u30ff\u4e00-\u9fff]", "", t)) for tt, t in lyr if a <= tt < b)
    lines = sum(1 for tt, _ in lyr if a <= tt < b and _)
    out.append({
        "name": name,
        "start": a,
        "end": b,
        "durSec": b - a,
        "rmsDbMean": round(float(db[m].mean()), 2),
        "dynamicRangeDb": round(float(np.percentile(db[m], 95) - np.percentile(db[m], 5)), 2),
        "centroidHz": round(float(cent[m].mean()), 0),
        "zcr": round(float(zcr[m].mean()), 4),
        "flatness": round(float(flat[m].mean()), 4),
        "lowRatio": round(float(be[freqs < 250].sum() / tot), 3),
        "midRatio": round(float(be[(freqs >= 250) & (freqs < 4000)].sum() / tot), 3),
        "highRatio": round(float(be[freqs >= 4000].sum() / tot), 3),
        "sideEnergyRatio": round(side_ratio, 3) if side_ratio is not None else None,
        "onsetEnvMean": round(float(oe[m].mean()), 3),
        "onsetsPerMin": round(float(((onsets >= a) & (onsets < b)).sum() / (b - a) * 60), 1),
        "lyricCharsPerSec": round(chars / (b - a), 2),
        "lyricLines": lines,
        "key": scores[0][1],
        "keyR": round(scores[0][0], 3)
    })

json.dump({"sections": out}, open(os.path.join(DATA, "sections.json"), "w"), ensure_ascii=False, indent=2)
print(f"{'段落':<16}{'起止':>12}{'dB':>7}{'动态':>6}{'质心':>7}{'ZCR':>7}{'起音/分':>8}{'字/秒':>7}  {'调性':<8}{'r':>6}")
for s in out:
    print(f"{s['name']:<16}{s['start']:>4}-{s['end']:<6}{s['rmsDbMean']:>7.1f}{s['dynamicRangeDb']:>6.1f}{s['centroidHz']:>7.0f}{s['zcr']:>7.3f}{s['onsetsPerMin']:>8.0f}{s['lyricCharsPerSec']:>7.1f}  {s['key']:<8}{s['keyR']:>6.2f}")
