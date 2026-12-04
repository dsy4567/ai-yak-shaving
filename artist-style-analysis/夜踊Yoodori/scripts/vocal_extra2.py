#!/usr/bin/env python3
"""补充二：网格常数延迟校正、旋律音程分布、高声区占比、低音区音准、极值音核验。
输出 data/vocal-extra2.json。"""
import json
from pathlib import Path

import librosa
import numpy as np

import vocal_analysis as va

ROOT = Path(__file__).resolve().parent.parent
SR = 44100


def grid_corrected(on, bpm):
    grid = 60 / bpm / 4
    dev = (on / grid - np.round(on / grid)) * grid
    off = np.median(dev)
    c = dev - off
    return {"offsetMs": round(float(off * 1000), 1),
            "madMs": round(float(np.median(np.abs(c)) * 1000), 1),
            "sdMs": round(float(np.std(c) * 1000), 1),
            "within10": round(float(np.mean(np.abs(c) <= 0.010)), 2),
            "within20": round(float(np.mean(np.abs(c) <= 0.020)), 2),
            "n": int(len(c))}


def interval_stats(times, midi, ved):
    ev = va.note_events(midi, ved, min_frames=12)
    iv = [ev[i + 1][2] - ev[i][2] for i in range(len(ev) - 1)
          if 0 < (ev[i + 1][0] - ev[i][1]) * 0.01 < 0.6]
    iv = np.array(iv)
    a = np.abs(iv)
    return {"n": int(len(iv)),
            "up": round(float(np.mean(iv > 0)), 2),
            "step_le2": round(float(np.mean(a <= 2)), 2),
            "leap_ge5": round(float(np.mean(a >= 5)), 2),
            "p90Abs": round(float(np.percentile(a, 90)), 1),
            "maxAbs": round(float(a.max()), 0) if len(a) else None}


def register_use(times, midi, ved):
    dur = ved.sum() * 0.01
    bands = {"<C4": (-1, 60), "C4-B4": (60, 72), "C5-B5": (72, 84), ">=C6": (84, 200)}
    out = {}
    for name, (lo, hi) in bands.items():
        m = ved & (midi >= lo) & (midi < hi)
        out[name] = round(float(m.sum() * 0.01 / max(dur, 1e-9)), 3)
    return out


def center_by_register(times, midi, ved):
    ev = va.note_events(midi, ved, min_frames=12)
    rows = []
    for a, b, p in ev:
        seg = midi[a:b + 1]
        seg = seg[np.isfinite(seg)]
        if len(seg) < 3:
            continue
        q1, q3 = np.percentile(seg, [25, 75])
        core = seg[(seg >= q1) & (seg <= q3)]
        rows.append((p, (np.median(core) - np.round(np.median(core))) * 100))
    rows = np.array(rows)
    out = {}
    for name, lo, hi in [("低区<C4", 0, 60), ("中区C4-B4", 60, 72), ("高区>=C5", 72, 200)]:
        m = (rows[:, 0] >= lo) & (rows[:, 0] < hi)
        if m.sum() >= 5:
            out[name] = {"n": int(m.sum()),
                         "medianAbs": round(float(np.median(np.abs(rows[m, 1]))), 1),
                         "p90Abs": round(float(np.percentile(np.abs(rows[m, 1]), 90)), 1)}
    return out


def extreme_check(sid, y, times, midi, ved, thr):
    cand = np.flatnonzero(ved & (midi >= thr))
    if len(cand) == 0:
        return []
    groups = [g for g in np.split(cand, np.flatnonzero(np.diff(cand) > 20) + 1) if len(g) >= 6]
    out = []
    for g in groups:
        i = int(g[len(g) // 2])
        f0 = librosa.midi_to_hz(midi[i])
        n = 8192
        k = int(times[i] * SR)
        seg = y[max(0, k - n // 2):max(0, k - n // 2) + n] * np.hanning(n)
        X = np.abs(np.fft.rfft(seg))
        f = np.fft.rfftfreq(n, 1 / SR)

        def peak(target):
            m = (f >= target * 0.97) & (f <= target * 1.03)
            return float(X[m].max()) if m.any() else 0.0

        out.append({"t": round(float(times[i]), 2), "dur": round(len(g) * 0.01, 2),
                    "note": librosa.midi_to_note(int(round(midi[i]))),
                    "f0Db": round(20 * np.log10(max(peak(f0), 1e-9)), 1),
                    "h2Db": round(20 * np.log10(max(peak(2 * f0), 1e-9)), 1),
                    "subDb": round(20 * np.log10(max(peak(f0 / 2), 1e-9)), 1)})
    return out


def main():
    songs = {str(s["id"]): s for s in json.load(open(ROOT / "data" / "songs.json"))["songs"]}
    out = []
    for sid in ("3316997112", "3376047489"):
        y = va.load_vocals(sid)
        lines = va.lrc_lines(songs[sid]["lyricsRawLrc"])
        times, midi, ved, s = va.pitch_track(y)
        ved = ved & va.active_mask(times, lines)
        oenv = librosa.onset.onset_strength(y=y, sr=SR, hop_length=512)
        on = librosa.onset.onset_detect(onset_envelope=oenv, sr=SR, hop_length=512, units="time")
        out.append({"id": sid, "name": songs[sid]["name"],
                    "grid16": grid_corrected(on, va.BPM[sid]),
                    "intervals": interval_stats(times, midi, ved),
                    "registerUse": register_use(times, midi, ved),
                    "pitchByRegister": center_by_register(times, midi, ved),
                    "highExtremes": extreme_check(sid, y, times, midi, ved, 73.5)})
    json.dump(out, open(ROOT / "data" / "vocal-extra2.json", "w"), ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
