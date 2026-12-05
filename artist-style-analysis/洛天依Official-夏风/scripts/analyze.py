#!/usr/bin/env python3
"""《夏风》（洛天依 / COP，网易云 id 27908605）单曲声学特征提取

产物：data/acoustic.json
- 全曲特征（BPM 优先用 TimingAnlyz 校准值，librosa tempo 留档）
- 分段响度/频段/立体声宽度（段落响度统一用全曲最大帧做 ref）
- 逐句乐句表（原始 LRC 时间戳 + 字数 + 字/秒）

用法：~/pyvenv/bin/python analyze.py
"""
import json
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import librosa

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
AUDIO = ROOT / "audio" / "01-27908605.mp3"
SR = 22050
HOP = 512

MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
KEYS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

# 段落锚点（秒）——由 LRC 人声进入点与长乐句结束推定，报告里注明是人工划定
SECTIONS = [
    ("引子（清唱钩子+器乐前奏）", 0.0, 31.564),
    ("主歌1", 31.564, 62.874),
    ("副歌1", 62.874, 92.3),
    ("间奏1", 92.3, 107.346),
    ("主歌2", 107.346, 138.603),
    ("副歌2", 138.603, 170.514),
    ("副歌3", 170.514, 208.333),
    ("桥段/收束", 208.333, 246.991),
    ("尾奏", 246.991, 291.318),
]


def load_mono(path: Path):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav = tmp.name
    try:
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(path),
                        "-ac", "1", "-ar", str(SR), wav], check=True)
        return librosa.load(wav, sr=SR, mono=True)[0]
    finally:
        Path(wav).unlink(missing_ok=True)


def load_stereo(path: Path):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav = tmp.name
    try:
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(path),
                        "-ac", "2", "-ar", "44100", wav], check=True)
        return librosa.load(wav, sr=44100, mono=False)
    finally:
        Path(wav).unlink(missing_ok=True)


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


def parse_lrc(lrc: str):
    rows = []
    for line in lrc.splitlines():
        m = re.match(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)", line)
        if not m:
            continue
        t = int(m.group(1)) * 60 + float(m.group(2))
        text = m.group(3).strip()
        if not text or re.match(r"^(作词|作曲|编曲|混音|母带|调教|绘|PV)\s*[:：]", text):
            continue
        rows.append((t, text))
    return rows


def main():
    y = load_mono(AUDIO)
    file_dur = float(librosa.get_duration(path=str(AUDIO)))
    yt, idx = librosa.effects.trim(y, top_db=30)
    dur = float(librosa.get_duration(y=yt, sr=SR))
    lead_silence = float(idx[0] / SR)
    tail_silence = float(file_dur - idx[1] / SR)

    onset_env = librosa.onset.onset_strength(y=yt, sr=SR)
    tempo_lib = float(librosa.feature.tempo(onset_envelope=onset_env, sr=SR)[0])
    onset_times = librosa.frames_to_time(
        librosa.onset.onset_detect(onset_envelope=onset_env, sr=SR), sr=SR)
    onset_rate = float(len(onset_times) / dur * 60) if dur > 0 else 0.0
    ioi_std = float(np.std(np.diff(onset_times))) if len(onset_times) > 2 else 0.0

    rms = librosa.feature.rms(y=yt, hop_length=HOP)[0]
    rms_db = librosa.amplitude_to_db(rms, ref=np.max)
    global_ref = float(np.max(rms))
    dyn_range = float(np.percentile(rms_db, 95) - np.percentile(rms_db, 5))

    S = np.abs(librosa.stft(yt, n_fft=2048, hop_length=HOP))
    freqs = librosa.fft_frequencies(sr=SR, n_fft=2048)
    centroid = librosa.feature.spectral_centroid(S=S, sr=SR)[0]
    rolloff = librosa.feature.spectral_rolloff(S=S, sr=SR, roll_percent=0.85)[0]
    flatness = librosa.feature.spectral_flatness(S=S)[0]
    bandwidth = librosa.feature.spectral_bandwidth(S=S, sr=SR)[0]
    zcr = librosa.feature.zero_crossing_rate(yt, hop_length=HOP)[0]

    y_h, y_p = librosa.effects.hpss(yt)
    harm_ratio = float(np.sum(y_h ** 2) / (np.sum(y_h ** 2) + np.sum(y_p ** 2) + 1e-9))

    chroma = librosa.feature.chroma_cqt(y=yt, sr=SR)
    key, mode, key_conf = estimate_key(chroma.mean(axis=1))

    # ---- 分段（统一 ref 的响度；频段占比；立体声宽度）----
    ys, sr_s = load_stereo(AUDIO)
    mid = (ys[0] + ys[1]) / 2
    side = (ys[0] - ys[1]) / 2
    sec_rows = []
    for name, t0, t1 in SECTIONS:
        i0, i1 = int(t0 * SR / HOP), int(t1 * SR / HOP)
        seg = rms[i0:i1]
        seg_db = librosa.amplitude_to_db(seg + 1e-9, ref=global_ref)
        seg_S = S[:, i0:i1]
        m0, m1 = int(t0 * sr_s), int(t1 * sr_s)
        mid_e = float(np.sum(mid[m0:m1] ** 2))
        side_e = float(np.sum(side[m0:m1] ** 2))
        sec_rows.append({
            "name": name, "start": round(t0, 2), "end": round(t1, 2),
            "rmsDbMean": round(float(seg_db.mean()), 1),
            "centroidHz": round(float(centroid[i0:i1].mean()), 0),
            "lowRatio": round(band_ratio(seg_S, freqs, 20, 250), 3),
            "midRatio": round(band_ratio(seg_S, freqs, 250, 4000), 3),
            "highRatio": round(band_ratio(seg_S, freqs, 4000, SR / 2), 3),
            "sideToMidDb": round(float(10 * np.log10((side_e + 1e-9) / (mid_e + 1e-9))), 1),
        })

    # ---- 乐句表：原始 LRC ----
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    lrc = songs[0]["lyricsRawLrc"]
    phrases = parse_lrc(lrc)
    phrase_rows = []
    for i, (t, text) in enumerate(phrases):
        if i + 1 < len(phrases):
            end = phrases[i + 1][0]
            note = ""
        else:
            end = file_dur
            note = "末句，按文件尾计"
        chars = len(re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", text))
        gap = end - t
        phrase_rows.append({
            "start": round(t, 2), "end": round(end, 2), "durSec": round(gap, 2),
            "chars": chars, "charsPerSec": round(chars / gap, 2) if gap > 0 else 0,
            "text": text, "note": note,
        })

    bpm_file = DATA / "bpm-timinganlyz.json"
    bpm = None
    if bpm_file.exists():
        vals = json.loads(bpm_file.read_text("utf8"))["songs"]
        bpm = vals[0]["bpm"] if vals else None

    out = {
        "song": {"id": songs[0]["id"], "name": songs[0]["name"],
                 "artists": songs[0]["artists"], "album": songs[0]["album"],
                 "publishTime": songs[0]["publishTime"],
                 "fileDurationSec": round(file_dur, 2)},
        "tempo": {"bpmTimingAnlyz": bpm, "bpmLibrosa": round(tempo_lib, 1),
                  "bpmNorm": round(bpm / 2, 2) if bpm and bpm > 160 else bpm},
        "duration": {"trimmedSec": round(dur, 1), "leadSilenceSec": round(lead_silence, 3),
                     "tailSilenceSec": round(tail_silence, 3)},
        "rhythm": {"onsetRatePerMin": round(onset_rate, 1),
                   "onsetIntervalStd": round(ioi_std, 3),
                   "barSecAtBpm": round(4 * 60 / bpm, 2) if bpm else None},
        "loudness": {"rmsDbMean": round(float(np.mean(rms_db)), 1),
                     "dynamicRangeDb": round(dyn_range, 1),
                     "loudFrameRatio": round(float(np.mean(rms_db > -12)), 3)},
        "spectrum": {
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
            "stereoSideToMidDb": round(float(10 * np.log10(
                (np.sum(side ** 2) + 1e-9) / (np.sum(mid ** 2) + 1e-9))), 1),
        },
        "key": {"key": f"{key} {mode}", "corr": key_conf},
        "sections": sec_rows,
        "phrases": phrase_rows,
    }
    (DATA / "acoustic.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")
    print(json.dumps({k: v for k, v in out.items() if k != "phrases"}, ensure_ascii=False, indent=2))
    print(f"乐句 {len(phrase_rows)} 句，最长 {max(p['durSec'] for p in phrase_rows)}s")


if __name__ == "__main__":
    main()
