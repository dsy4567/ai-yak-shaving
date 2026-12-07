#!/usr/bin/env python3
"""生成报告用图：mel 频谱 + 结构边界 + 短时响度。"""
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import librosa
import librosa.display
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
d = json.load(open(os.path.join(ROOT, "data", "acoustic.json")))
y, sr = librosa.load("/tmp/lhw_22k_mono.wav", sr=22050, mono=True)
S = librosa.feature.melspectrogram(y=y, sr=sr, n_mels=128, fmax=11025)
Sdb = librosa.power_to_db(S, ref=np.max)
segs = d["structure"]["segments"]
t = d["loudnessTimeline"]["timeSec"]
db = d["loudnessTimeline"]["dbfs"]

fig, ax = plt.subplots(2, 1, figsize=(13, 7), sharex=True,
                       gridspec_kw={"height_ratios": [3, 1]})
librosa.display.specshow(Sdb, sr=sr, x_axis="time", y_axis="mel", ax=ax[0], cmap="magma")
for s in segs:
    ax[0].axvline(s["startSec"], color="cyan", lw=0.6, alpha=0.7)
    ax[0].text((s["startSec"] + s["endSec"]) / 2, 10600, s["groupLabel"],
               color="cyan", ha="center", va="bottom", fontsize=8)
ax[0].set_ylim(0, 11025)
ax[0].set_title("Mel spectrogram with Foote-segment boundaries (group letters)")
ax[0].set_ylabel("Hz")

ax[1].plot(t, db, lw=0.7, color="tab:blue")
ax[1].axhline(np.median(db), color="gray", ls="--", lw=0.6)
ax[1].set_ylabel("short-term dBFS")
ax[1].set_xlabel("time (s)")
ax[1].set_title("Short-term loudness (0.5 s)")
ax[1].grid(alpha=0.2)
fig.tight_layout()
out = os.path.join(ROOT, "data", "overview.png")
fig.savefig(out, dpi=130)
print(out)
