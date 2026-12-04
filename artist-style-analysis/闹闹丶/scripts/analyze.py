#!/usr/bin/env python3
"""闹闹丶 top20 音频声学特征提取（librosa）
BPM 优先读取 data/bpm-timinganlyz.json（TimingAnlyz 校准），其余特征由 librosa 计算。
输出 data/acoustic.json，并在终端打印汇总表。
"""
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import librosa

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SR = 22050


def load_audio(path: Path):
    """用 ffmpeg 解码为单声道 22050Hz wav，避免 libsndfile 的 mp3 兼容问题。"""
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav = tmp.name
    try:
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-y", "-i", str(path),
             "-ac", "1", "-ar", str(SR), wav],
            check=True,
        )
        y, _ = librosa.load(wav, sr=SR, mono=True)
    finally:
        Path(wav).unlink(missing_ok=True)
    return y


def band_ratio(S, freqs, lo, hi):
    mask = (freqs >= lo) & (freqs < hi)
    total = S.sum()
    return float(S[mask].sum() / total) if total > 0 else 0.0


def analyze(path: Path):
    y = load_audio(path)
    y, _ = librosa.effects.trim(y, top_db=30)
    dur = librosa.get_duration(y=y, sr=SR)

    # 节奏
    onset_env = librosa.onset.onset_strength(y=y, sr=SR)
    tempo = float(librosa.feature.tempo(onset_envelope=onset_env, sr=SR)[0])
    onset_frames = librosa.onset.onset_detect(onset_envelope=onset_env, sr=SR)
    onset_times = librosa.frames_to_time(onset_frames, sr=SR)
    onset_rate = float(len(onset_times) / dur * 60) if dur > 0 else 0
    ioi_std = float(np.std(np.diff(onset_times))) if len(onset_times) > 2 else 0.0

    # 能量 / 动态
    rms = librosa.feature.rms(y=y)[0]
    rms_db = librosa.amplitude_to_db(rms, ref=np.max)
    rms_mean = float(np.mean(rms))
    rms_db_mean = float(np.mean(rms_db))
    dyn_range = float(np.percentile(rms_db, 95) - np.percentile(rms_db, 5))
    loud_ratio = float(np.mean(rms_db > -12))

    # 频谱
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=512))
    freqs = librosa.fft_frequencies(sr=SR, n_fft=2048)
    centroid = librosa.feature.spectral_centroid(S=S, sr=SR)[0]
    rolloff = librosa.feature.spectral_rolloff(S=S, sr=SR, roll_percent=0.85)[0]
    flatness = librosa.feature.spectral_flatness(S=S)[0]
    bandwidth = librosa.feature.spectral_bandwidth(S=S, sr=SR)[0]
    zcr = librosa.feature.zero_crossing_rate(y)[0]

    low = band_ratio(S, freqs, 20, 200)
    mid = band_ratio(S, freqs, 200, 2000)
    high = band_ratio(S, freqs, 4000, SR / 2)

    # 谐波 / 打击分离
    y_h, y_p = librosa.effects.hpss(y)
    harm_ratio = float(np.sum(y_h ** 2) / (np.sum(y_h ** 2) + np.sum(y_p ** 2) + 1e-9))

    # 调性（Krumhansl-Schmuckler 模板匹配，取最相关的大/小调）
    chroma = librosa.feature.chroma_cqt(y=y, sr=SR)
    profile = chroma.mean(axis=1)
    profile = profile / (profile.sum() + 1e-9)
    keys = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    major = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
    minor = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
    best = (-2, "", "")
    for i in range(12):
        for name, tpl in (("major", major), ("minor", minor)):
            r = float(np.corrcoef(profile, np.roll(tpl, i))[0, 1])
            if r > best[0]:
                best = (r, keys[i], name)

    return {
        "durationSec": round(dur, 1),
        "tempo": round(tempo, 1),
        "onsetRatePerMin": round(onset_rate, 1),
        "onsetIntervalStd": round(ioi_std, 3),
        "rmsMean": round(rms_mean, 4),
        "rmsDbMean": round(rms_db_mean, 1),
        "dynamicRangeDb": round(dyn_range, 1),
        "loudFrameRatio": round(loud_ratio, 3),
        "centroidHz": round(float(np.mean(centroid)), 0),
        "rolloffHz": round(float(np.mean(rolloff)), 0),
        "flatness": round(float(np.mean(flatness)), 4),
        "bandwidthHz": round(float(np.mean(bandwidth)), 0),
        "zcr": round(float(np.mean(zcr)), 4),
        "lowRatio": round(low, 3),
        "midRatio": round(mid, 3),
        "highRatio": round(high, 3),
        "harmonicRatio": round(harm_ratio, 3),
        "key": f"{best[1]} {best[2]}",
        "keyCorr": round(best[0], 3),
    }


def main():
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    bpm_file = DATA / "bpm-timinganlyz.json"
    bpm_map = ({x["id"]: x["bpm"] for x in json.loads(bpm_file.read_text("utf8"))["songs"]}
               if bpm_file.exists() else {})
    out = []
    for s in songs:
        if not s.get("audioFile"):
            continue
        f = ROOT / s["audioFile"]
        if not f.exists():
            print(f"跳过（缺音频）：{s['name']}")
            continue
        feats = analyze(f)
        feats.update({"index": s["index"], "name": s["name"], "id": s["id"],
                      "album": s["album"], "artists": s["artists"],
                      "totalComments": s.get("totalComments", 0)})
        if s["id"] in bpm_map:
            feats["tempoLibrosa"] = feats["tempo"]
            feats["tempo"] = round(bpm_map[s["id"]], 3)
        out.append(feats)
        print(f"[{s['index']:>2}] {s['name']}: BPM {feats['tempo']} (lib {feats.get('tempoLibrosa')}) | "
              f"能量 {feats['rmsDbMean']}dB | 动态 {feats['dynamicRangeDb']}dB | "
              f"质心 {feats['centroidHz']}Hz | ZCR {feats['zcr']} | 低频 {feats['lowRatio']} | {feats['key']}")

    (DATA / "acoustic.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")
    print(f"\n完成：data/acoustic.json（{len(out)} 首）")

    if out:
        def avg(k):
            return round(float(np.mean([x[k] for x in out])), 3)
        print("\n均值：", {k: avg(k) for k in ["tempo", "rmsDbMean", "dynamicRangeDb",
                                          "centroidHz", "zcr", "lowRatio", "highRatio",
                                          "harmonicRatio", "onsetRatePerMin"]})
        tempos = sorted(x["tempo"] for x in out)
        print("BPM 列表：", [round(t) for t in tempos])
        print("BPM 中位数：", round(float(np.median(tempos)), 1))


if __name__ == "__main__":
    main()
