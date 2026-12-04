#!/usr/bin/env python3
"""妄想症Paranoia（专辑 3411281）声学特征提取（librosa）
- 正片：data/songs.json → data/acoustic.json
- 主线伴奏：data/songs-inst.json → data/acoustic-inst.json
BPM 优先读取 data/bpm-timinganlyz.json（TimingAnlyz 校准值），保留 tempoLibrosa 备查。

用法：python analyze.py [--only main|inst]
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import librosa

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SR = 22050
HOP = 512

MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
KEYS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def load_audio(path: Path):
    """ffmpeg 解码为单声道 22050Hz wav，避免 libsndfile 的 mp3 兼容问题。"""
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav = tmp.name
    try:
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(path),
                        "-ac", "1", "-ar", str(SR), wav], check=True)
        y, _ = librosa.load(wav, sr=SR, mono=True)
    finally:
        Path(wav).unlink(missing_ok=True)
    return y


def band_ratio(S, freqs, lo, hi):
    mask = (freqs >= lo) & (freqs < hi)
    total = S.sum()
    return float(S[mask].sum() / total) if total > 0 else 0.0


def estimate_key(chroma_mean):
    best = (-2, "?", "?")
    for i in range(12):
        for mode, tpl in (("major", MAJOR), ("minor", MINOR)):
            r = np.corrcoef(chroma_mean, np.roll(tpl, i))[0, 1]
            if r > best[0]:
                best = (r, KEYS[i], mode)
    return best[1], best[2], round(float(best[0]), 3)


def analyze(path: Path):
    y = load_audio(path)
    y, _ = librosa.effects.trim(y, top_db=30)
    dur = librosa.get_duration(y=y, sr=SR)

    onset_env = librosa.onset.onset_strength(y=y, sr=SR)
    tempo = float(librosa.feature.tempo(onset_envelope=onset_env, sr=SR)[0])
    onset_times = librosa.frames_to_time(
        librosa.onset.onset_detect(onset_envelope=onset_env, sr=SR), sr=SR)
    onset_rate = float(len(onset_times) / dur * 60) if dur > 0 else 0
    ioi_std = float(np.std(np.diff(onset_times))) if len(onset_times) > 2 else 0.0

    rms = librosa.feature.rms(y=y, hop_length=HOP)[0]
    rms_db = librosa.amplitude_to_db(rms, ref=np.max)
    dyn_range = float(np.percentile(rms_db, 95) - np.percentile(rms_db, 5))

    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=HOP))
    freqs = librosa.fft_frequencies(sr=SR, n_fft=2048)
    centroid = librosa.feature.spectral_centroid(S=S, sr=SR)[0]
    rolloff = librosa.feature.spectral_rolloff(S=S, sr=SR, roll_percent=0.85)[0]
    flatness = librosa.feature.spectral_flatness(S=S)[0]
    bandwidth = librosa.feature.spectral_bandwidth(S=S, sr=SR)[0]
    zcr = librosa.feature.zero_crossing_rate(y, hop_length=HOP)[0]

    y_h, y_p = librosa.effects.hpss(y)
    harm_ratio = float(np.sum(y_h ** 2) / (np.sum(y_h ** 2) + np.sum(y_p ** 2) + 1e-9))

    chroma = librosa.feature.chroma_cqt(y=y, sr=SR)
    key, mode, key_conf = estimate_key(chroma.mean(axis=1))

    return {
        "durationSec": round(dur, 1),
        "tempo": round(tempo, 1),
        "onsetRatePerMin": round(onset_rate, 1),
        "onsetIntervalStd": round(ioi_std, 3),
        "rmsDbMean": round(float(np.mean(rms_db)), 1),
        "dynamicRangeDb": round(dyn_range, 1),
        "loudFrameRatio": round(float(np.mean(rms_db > -12)), 3),
        "centroidHz": round(float(np.mean(centroid)), 0),
        "rolloffHz": round(float(np.mean(rolloff)), 0),
        "flatness": round(float(np.mean(flatness)), 4),
        "bandwidthHz": round(float(np.mean(bandwidth)), 0),
        "zcr": round(float(np.mean(zcr)), 4),
        "lowRatio": round(band_ratio(S, freqs, 20, 250), 3),
        "midRatio": round(band_ratio(S, freqs, 250, 4000), 3),
        "highRatio": round(band_ratio(S, freqs, 4000, SR / 2), 3),
        "vocalBandRatio": round(band_ratio(S, freqs, 300, 3400), 3),
        "harmonicRatio": round(harm_ratio, 3),
        "key": f"{key} {mode}",
        "keyCorr": key_conf,
    }


def run(set_name: str, songs_file: str, out_file: str, bpm_map):
    songs = json.loads((DATA / songs_file).read_text("utf8"))["songs"]
    out = []
    for s in songs:
        f = ROOT / s["audioFile"]
        if not f.exists():
            print(f"跳过（缺音频）：{s['name']}")
            continue
        feats = analyze(f)
        feats.update({"index": s["index"], "name": s["name"], "id": s["id"],
                      "artists": s["artists"], "albumTrackNo": s.get("albumTrackNo"),
                      "pairId": s.get("pairId"), "pairName": s.get("pairName")})
        if s["id"] in bpm_map:
            feats["tempoLibrosa"] = feats["tempo"]
            feats["tempo"] = round(bpm_map[s["id"]], 3)
        out.append(feats)
        print(f"[{s['index']:02d}] {s['name'][:12]:<12} BPM {feats['tempo']:>6} | "
              f"RMS {feats['rmsDbMean']:>5}dB | 动态 {feats['dynamicRangeDb']:>4}dB | "
              f"质心 {feats['centroidHz']:>5}Hz | 低频 {feats['lowRatio']:.3f} | {feats['key']}")
    (DATA / out_file).write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")
    print(f"完成：{out_file}（{len(out)} 首）")
    return out


def main():
    only = None
    if "--only" in sys.argv:
        only = sys.argv[sys.argv.index("--only") + 1]
    bpm_file = DATA / "bpm-timinganlyz.json"
    bpm_map = ({x["id"]: x["bpm"] for x in json.loads(bpm_file.read_text("utf8"))["songs"]}
               if bpm_file.exists() else {})
    print("BPM 校准表：", "已加载 " + str(len(bpm_map)) + " 首" if bpm_map else "未找到，使用 librosa")

    if only in (None, "main"):
        run("main", "songs.json", "acoustic.json", bpm_map)
    if only in (None, "inst"):
        if (DATA / "songs-inst.json").exists():
            run("inst", "songs-inst.json", "acoustic-inst.json", bpm_map)
        else:
            print("缺少 data/songs-inst.json，跳过伴奏")


if __name__ == "__main__":
    main()
