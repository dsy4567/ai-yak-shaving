#!/usr/bin/env python3
"""单曲段落分析：按 LRC 段落起点切分，逐段算响度/质心/起音密度/谐波
用法：python section_stats.py <songs.json 中的 index> label=start,end ...
默认跑《绝体绝命》index=11 的预设段落。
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

DEFAULT = {
    11: [
        ("前奏", 0.0, 24.39),
        ("主歌 A1", 24.39, 43.51),
        ("主歌 A2", 43.51, 56.65),
        ("预副歌 B", 56.65, 69.61),
        ("副歌 C1", 69.61, 93.41),
        ("间奏", 93.41, 106.84),
        ("主歌 A3", 106.84, 132.43),
        ("副歌 C2", 132.43, 156.68),
        ("终副歌 C3", 156.68, 182.30),
        ("结尾器乐", 182.30, 208.50),
        ("静音尾", 208.50, None),
    ]
}


def load(path):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as t:
        wav = t.name
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(path),
                    "-ac", "1", "-ar", str(SR), wav], check=True)
    y, _ = librosa.load(wav, sr=SR, mono=True)
    Path(wav).unlink(missing_ok=True)
    return y


def stats(y, t0, t1, ref):
    a, b = int(t0 * SR), int((t1 if t1 else len(y) / SR) * SR)
    seg = y[a:b]
    if len(seg) < SR:
        return None
    rms = librosa.feature.rms(y=seg, hop_length=512)[0]
    # 用全曲最大帧 RMS 作统一参考，保证段落之间可横向比较
    db = librosa.amplitude_to_db(rms, ref=ref)
    S = np.abs(librosa.stft(seg, n_fft=2048, hop_length=512))
    cen = librosa.feature.spectral_centroid(S=S, sr=SR)[0]
    zcr = librosa.feature.zero_crossing_rate(seg, hop_length=512)[0]
    oe = librosa.onset.onset_strength(y=seg, sr=SR)
    dur = len(seg) / SR
    return {
        "dur": dur,
        "rmsDb": float(np.mean(db)),
        "rmsDbP95": float(np.percentile(db, 95)),
        "centroid": float(np.mean(cen)),
        "zcr": float(np.mean(zcr)),
        "onsetPerMin": float(len(librosa.onset.onset_detect(onset_envelope=oe, sr=SR)) / dur * 60),
    }


def main():
    idx = int(sys.argv[1]) if len(sys.argv) > 1 else 11
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    s = next(x for x in songs if x["index"] == idx)
    y = load(ROOT / s["audioFile"])
    ref = float(np.max(librosa.feature.rms(y=y, hop_length=512)[0]))
    print("%s ｜ %s ｜ 全长 %.1fs" % (s["name"], s["album"], len(y) / SR))
    print("%-12s %7s %8s %8s %7s %7s %6s" % ("段落", "起-止", "时长", "RMS dB", "P95", "质心", "起音/m"))
    prev = None
    for name, t0, t1 in DEFAULT[idx]:
        st = stats(y, t0, t1, ref)
        if not st:
            continue
        print("%-12s %5.1f-%-6s %6.1fs %8.1f %8.1f %7.0f %6.0f"
              % (name, t0, ("%.1f" % t1) if t1 else "end", st["dur"],
                 st["rmsDb"], st["rmsDbP95"], st["centroid"], st["onsetPerMin"]))
        if prev:
            print("             ΔRMS %+5.1f dB ｜ Δ质心 %+5.0f Hz" % (st["rmsDb"] - prev["rmsDb"], st["centroid"] - prev["centroid"]))
        prev = st


if __name__ == "__main__":
    main()
