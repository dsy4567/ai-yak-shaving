#!/usr/bin/env python3
"""BPM 半速/双倍歧义复核：对可疑曲目打印 onset 自相关在 40–220 BPM 区间的候选峰，
并统计低频（鼓）与中高频（和弦/人声）的起音分布。
用法：python bpm_check.py <audio相对路径> [更多...]
"""
import subprocess
import sys
import tempfile
from pathlib import Path

import librosa
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
SR = 22050
HOP = 256


def load(path):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as t:
        wav = t.name
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(path), "-ac", "1", "-ar", str(SR), wav], check=True)
    y, _ = librosa.load(wav, sr=SR, mono=True)
    Path(wav).unlink(missing_ok=True)
    return y


def check(path):
    y = load(path)
    print(f"\n== {Path(path).name}")
    for label, sig in (("全频带", y),
                       ("低频<150Hz", librosa.effects.preemphasis(y, coef=0)[:0] if False else None)):
        if sig is None:
            # 用低通近似鼓组
            import scipy.signal as ss
            b, a = ss.butter(4, 150 / (SR / 2), btype="low")
            sig = ss.filtfilt(b, a, y)
        env = librosa.onset.onset_strength(y=sig, sr=SR, hop_length=HOP)
        env = env - env.mean()
        ac = np.correlate(env, env, mode="full")[len(env) - 1:]
        ac = ac / (ac[0] + 1e-9)
        fps = SR / HOP
        cands = []
        for bpm in np.arange(40, 230, 0.5):
            lag = int(round(fps * 60 / bpm))
            if lag >= len(ac) - 1 or lag < 1:
                continue
            # 取局部极大
            if ac[lag] > ac[lag - 1] and ac[lag] >= ac[lag + 1]:
                cands.append((ac[lag], bpm))
        cands.sort(reverse=True)
        top = []
        for v, bpm in cands:
            if all(abs(bpm - t[1]) > 6 for t in top):
                top.append((v, bpm))
            if len(top) == 5:
                break
        print(f"  {label}: " + " | ".join(f"{b:.0f}BPM:{v:.2f}" for v, b in top))


for rel in sys.argv[1:]:
    check(ROOT / rel)
