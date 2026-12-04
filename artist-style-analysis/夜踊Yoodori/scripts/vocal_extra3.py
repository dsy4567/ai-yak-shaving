#!/usr/bin/env python3
"""补充三：长音（气息）分布、气口/呼吸候选段、起音上升时间。
输出 data/vocal-extra3.json。"""
import json
from pathlib import Path

import librosa
import numpy as np

import vocal_analysis as va

ROOT = Path(__file__).resolve().parent.parent
SR = 44100


def sustained_notes(times, midi, ved):
    ev = va.note_events(midi, ved, min_frames=20)
    durs = np.array([(b - a + 1) * 0.01 for a, b, _ in ev])
    notes = [p for _, _, p in ev]
    longs = sorted([(round(float(times[a]), 2), librosa.midi_to_note(int(round(p))),
                     round(float((b - a + 1) * 0.01), 2)) for a, b, p in ev
                    if (b - a + 1) * 0.01 >= 0.5], key=lambda x: -x[2])[:10]
    return {"nNotes": int(len(ev)), "p50": round(float(np.median(durs)), 2),
            "p90": round(float(np.percentile(durs, 90)), 2),
            "p99": round(float(np.percentile(durs, 99)), 2),
            "max": round(float(durs.max()), 2),
            "over05": int((durs >= 0.5).sum()), "over10": int((durs >= 1.0).sum()),
            "longest": longs}


def breath_candidates(y, times, ved, lines):
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=441)[0]
    n = min(len(ved), len(rms), len(times))
    ved, rms, times = ved[:n], rms[:n], times[:n]
    db = 20 * np.log10(np.maximum(rms, 1e-9))
    linemask = np.zeros(n, dtype=bool)
    for i, (t, _) in enumerate(lines):
        nxt = lines[i + 1][0] if i + 1 < len(lines) else t + 6
        linemask |= (times >= t - 0.15) & (times <= min(nxt, t + 6) + 0.4)
    floor = np.percentile(db[linemask], 70)
    cand = linemask & ~ved & (db > floor - 18)
    idx = np.flatnonzero(cand)
    runs = [g for g in np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)]
    br = [g for g in runs if 15 <= len(g) <= 120]
    return {"candidates": len(br),
            "medianSec": round(float(np.median([len(g) * 0.01 for g in br])), 2) if br else None,
            "totalSec": round(float(sum(len(g) * 0.01 for g in br)), 1)}


def onset_risetime(y):
    oenv = librosa.onset.onset_strength(y=y, sr=SR, hop_length=256)
    on = librosa.onset.onset_detect(onset_envelope=oenv, sr=SR, hop_length=256)
    rt = []
    for i in on:
        seg = oenv[max(0, i - 8):i + 12]
        if seg.max() <= 0:
            continue
        seg = seg / seg.max()
        t10 = np.argmax(seg >= 0.1)
        t90 = np.argmax(seg >= 0.9)
        rt.append((t90 - t10) * 256 / SR)
    rt = np.array(rt)
    return {"n": int(len(rt)), "medianMs": round(float(np.median(rt) * 1000), 1),
            "p10Ms": round(float(np.percentile(rt, 10) * 1000), 1),
            "p90Ms": round(float(np.percentile(rt, 90) * 1000), 1)}


def main():
    songs = {str(s["id"]): s for s in json.load(open(ROOT / "data" / "songs.json"))["songs"]}
    out = []
    for sid in ("3316997112", "3376047489"):
        y = va.load_vocals(sid)
        lines = va.lrc_lines(songs[sid]["lyricsRawLrc"])
        times, midi, ved, s = va.pitch_track(y)
        ved = ved & va.active_mask(times, lines)
        out.append({"id": sid, "name": songs[sid]["name"],
                    "sustained": sustained_notes(times, midi, ved),
                    "breath": breath_candidates(y, times, ved, lines),
                    "onsetRise": onset_risetime(y)})
    json.dump(out, open(ROOT / "data" / "vocal-extra3.json", "w"), ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
