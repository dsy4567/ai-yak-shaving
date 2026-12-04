#!/usr/bin/env python3
"""补充四：发声音量动态（有声帧 RMS）、气声/明亮度指标、平直音 vs 带颤音时间占比。
输出 data/vocal-extra4.json。"""
import json
from pathlib import Path

import librosa
import numpy as np

import vocal_analysis as va

ROOT = Path(__file__).resolve().parent.parent
SR = 44100


def main():
    songs = {str(s["id"]): s for s in json.load(open(ROOT / "data" / "songs.json"))["songs"]}
    out = []
    for sid in ("3316997112", "3376047489"):
        y = va.load_vocals(sid)
        lines = va.lrc_lines(songs[sid]["lyricsRawLrc"])
        times, midi, ved, s = va.pitch_track(y)
        ved = ved & va.active_mask(times, lines)
        n = min(len(ved), len(times))
        ved = ved[:n]

        rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=441)[0][:n]
        db = 20 * np.log10(np.maximum(rms, 1e-9))
        vdb = db[ved]

        S = np.abs(librosa.stft(y, n_fft=2048, hop_length=441))
        fr = librosa.fft_frequencies(sr=SR, n_fft=2048)
        lo = (fr >= 1000) & (fr < 3000)
        hi = (fr >= 5000) & (fr < 10000)
        idx = np.flatnonzero(ved)
        idx = idx[idx < S.shape[1]]
        bri = 10 * np.log10(np.maximum(S[hi][:, idx].sum(0), 1e-9)) - \
              10 * np.log10(np.maximum(S[lo][:, idx].sum(0), 1e-9))

        grad = np.abs(np.gradient(np.where(np.isfinite(midi), midi, np.nan)))
        flat = ved & np.isfinite(grad) & (grad < 0.03)   # 平直音：<3 音分/10ms
        moving = ved & np.isfinite(grad) & (grad >= 0.12)

        out.append({"id": sid, "name": songs[sid]["name"],
                    "voicedRms": {"p10": round(float(np.percentile(vdb, 10)), 1),
                                  "p50": round(float(np.percentile(vdb, 50)), 1),
                                  "p90": round(float(np.percentile(vdb, 90)), 1),
                                  "spanP10P90": round(float(np.percentile(vdb, 90) - np.percentile(vdb, 10)), 1)},
                    "hfRatioDb": {"median": round(float(np.median(bri)), 1),
                                  "p10": round(float(np.percentile(bri, 10)), 1),
                                  "p90": round(float(np.percentile(bri, 90)), 1)},
                    "motion": {"flatShare": round(float(flat.sum() / max(1, ved.sum())), 2),
                               "movingShare": round(float(moving.sum() / max(1, ved.sum())), 2)}})
    json.dump(out, open(ROOT / "data" / "vocal-extra4.json", "w"), ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
