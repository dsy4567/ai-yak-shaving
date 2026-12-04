#!/usr/bin/env python3
"""逐首 BPM 双重校验：TimingAnlyz 值 vs 全频/低频自相关主峰
目的：识别 TimingAnlyz 把「细分（双倍/附点）」当成拍速的情况，给出感知拍速候选。
输出 data/bpm-crosscheck.json
"""
import json
import subprocess
import tempfile
from pathlib import Path

import librosa
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SR = 22050


def load(path):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav = tmp.name
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(path), "-ac", "1", "-ar", str(SR), wav], check=True)
    y, _ = librosa.load(wav, sr=SR, mono=True)
    Path(wav).unlink(missing_ok=True)
    return y


def acf_peaks(y, fmin, fmax, n=5):
    S = np.abs(librosa.stft(y, n_fft=1024, hop_length=256))
    freqs = librosa.fft_frequencies(sr=SR, n_fft=1024)
    band = S[(freqs >= fmin) & (freqs <= fmax)].sum(axis=0)
    env = librosa.util.normalize(band)
    ac = librosa.autocorrelate(env - env.mean())
    ac /= (ac[0] + 1e-9)
    lags = np.arange(len(ac)) * 256 / SR
    mask = (lags > 0.28) & (lags < 1.6)
    idx = np.argsort(ac[mask])[::-1][:n]
    return [{"lagSec": round(float(lags[mask][i]), 3),
             "bpm": round(60 / float(lags[mask][i]), 1),
             "corr": round(float(ac[mask][i]), 3)} for i in idx]


def main():
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    bpm_map = {x["id"]: x["bpm"] for x in json.loads((DATA / "bpm-timinganlyz.json").read_text("utf8"))["songs"]}
    out = []
    for s in songs:
        y = load(ROOT / s["audioFile"])
        full = acf_peaks(y, 60, 8000)
        kick = acf_peaks(y, 30, 150)
        ta = bpm_map[s["id"]]
        # 在 60–200 BPM 之间找全频最强峰作为感知拍速候选
        cand = [p for p in full if 55 <= p["bpm"] <= 205]
        tactus = cand[0]["bpm"] if cand else None
        ratio = round(ta / tactus, 2) if tactus else None
        out.append({"index": s["index"], "id": s["id"], "name": s["name"],
                    "bpmTimingAnlyz": ta, "tactusAcf": tactus, "ratio": ratio,
                    "fullPeaks": full, "kickPeaks": kick})
        print(f"[{s['index']:>2}] {s['name'][:14]:<16} TA {ta:>6} | ACF {str(tactus):>6} | ratio {ratio} "
              f"| full {[ (p['bpm'], p['corr']) for p in full[:3] ]} | kick {[ (p['bpm'], p['corr']) for p in kick[:2] ]}")
    (DATA / "bpm-crosscheck.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")
    print("完成：data/bpm-crosscheck.json")


if __name__ == "__main__":
    main()
