#!/usr/bin/env python3
"""唱功分析的可信度校验：残差在 f0 处的能量是否压过伴奏（判断低音/高音极值是不是分离泄漏）。
对每个 voiced 帧计算 purity = 20log10(|V(f0)| / |I(f0)|)，purity>0 表示人声在该音高上确实占优。
输出 data/vocal-purity.json（含原始/过滤后的音域与音准统计）。
"""
import json
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

import vocal_analysis as va

ROOT = Path(__file__).resolve().parent.parent
SR = 44100
NFFT = 4096
HOP = 441  # 10 ms，与 Praat time_step 对齐


def band_peak(X, freqs, f0):
    lo = max(f0 * 0.98, 20.0)
    hi = f0 * 1.02
    m = (freqs >= lo) & (freqs <= hi)
    if not m.any():
        return 0.0
    return float(X[m].max())


def main():
    songs = {str(s["id"]): s for s in json.load(open(ROOT / "data" / "songs.json"))["songs"]}
    out = []
    for sid in ("3316997112", "3376047489"):
        song = songs[sid]
        y = va.load_vocals(sid)
        inst, _ = librosa.load(ROOT / "audio" / "inst" / f"{va.SHORT[sid]}-inst.mp3", sr=SR, mono=True)
        n = min(len(y), len(inst))
        y, inst = y[:n], inst[:n]

        V = np.abs(librosa.stft(y, n_fft=NFFT, hop_length=HOP))
        I = np.abs(librosa.stft(inst, n_fft=NFFT, hop_length=HOP))
        freqs = librosa.fft_frequencies(sr=SR, n_fft=NFFT)

        times, midi, voiced, s = va.pitch_track(y)
        lines = va.lrc_lines(song["lyricsRawLrc"])
        voiced = voiced & va.active_mask(times, lines)

        purity = np.full(len(times), np.nan)
        for i in np.flatnonzero(voiced):
            fi = int(round(times[i] * SR / HOP))
            if fi >= V.shape[1]:
                continue
            f0 = librosa.midi_to_hz(midi[i])
            v = band_peak(V[:, fi], freqs, f0)
            a = band_peak(I[:, fi], freqs, f0)
            purity[i] = 20 * np.log10(max(v, 1e-9) / max(a, 1e-9))

        ok = voiced & np.isfinite(purity)
        rel = ok & (purity > 0)

        def stats(mask, tag):
            pm = midi[mask]
            p1, p5, p95, p99 = [np.percentile(pm, p) for p in (1, 5, 95, 99)]
            grad = np.abs(np.gradient(np.where(np.isfinite(midi), midi, np.nan)))
            stable = mask & np.isfinite(grad) & (grad < 0.08)
            dev = (midi[stable] - np.round(midi[stable])) * 100
            return {
                "tag": tag,
                "frames": int(mask.sum()),
                "seconds": round(float(mask.sum() * 0.01), 1),
                "p1": librosa.midi_to_note(int(round(p1))),
                "p5": librosa.midi_to_note(int(round(p5))),
                "p95": librosa.midi_to_note(int(round(p95))),
                "p99": librosa.midi_to_note(int(round(p99))),
                "rangeP5P95": round(float(p95 - p5), 2),
                "rangeP1P99": round(float(p99 - p1), 2),
                "medianAbsCents": round(float(np.median(np.abs(dev))), 1),
                "within15": round(float(np.mean(np.abs(dev) <= 15)), 2),
            }

        out.append({
            "id": sid, "name": song["name"],
            "purityMedianDb": round(float(np.nanmedian(purity[ok])), 1),
            "purityP10Db": round(float(np.nanpercentile(purity[ok], 10)), 1),
            "sharePurityPos": round(float(np.mean(purity[ok] > 0)), 2),
            "sharePurityNeg6": round(float(np.mean(purity[ok] < -6)), 2),
            "all": stats(ok, "全部"),
            "reliable": stats(rel, "purity>0"),
            "strict": stats(ok & (purity > 6), "purity>6dB"),
            # 被剔除的极值：按音高分桶，看哪一段最不可靠
            "purityByRegister": [
                {"register": f"{lo}-{hi}", "n": int(((midi >= lo) & (midi < hi) & ok).sum()),
                 "medianPurityDb": round(float(np.nanmedian(purity[(midi >= lo) & (midi < hi) & ok])), 1)}
                for lo, hi in [(40, 48), (48, 55), (55, 60), (60, 67), (67, 74), (74, 84)]
            ],
        })
    json.dump(out, open(ROOT / "data" / "vocal-purity.json", "w"), ensure_ascii=False, indent=2)
    for o in out:
        print("=" * 60)
        for k in ("name", "purityMedianDb", "purityP10Db", "sharePurityPos", "sharePurityNeg6"):
            print(f"  {k}: {o[k]}")
        for tag in ("all", "reliable", "strict"):
            print("  " + str(o[tag]))
        for r in o["purityByRegister"]:
            print("  ", r)


if __name__ == "__main__":
    main()
