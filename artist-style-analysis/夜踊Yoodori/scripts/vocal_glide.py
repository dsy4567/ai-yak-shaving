#!/usr/bin/env python3
"""重测滑音（portamento）：按音事件边界扫描原始音高，统计 15%→85% 的过渡时长。
同时输出剔除八度歧义后的音程分布。输出 data/vocal-glide.json。"""
import json
from pathlib import Path

import librosa
import numpy as np

import vocal_analysis as va

ROOT = Path(__file__).resolve().parent.parent


def transitions(times, midi, ved):
    ev = va.note_events(midi, ved, min_frames=8)
    rows = []
    for (a1, b1, p1), (a2, b2, p2) in zip(ev, ev[1:]):
        gap = (a2 - b1) * 0.01
        iv = p2 - p1
        if gap > 0.12 or iv == 0 or abs(abs(iv) - 12) < 0.8:
            continue
        lo, hi = min(p1, p2), max(p1, p2)
        span = hi - lo
        seg = midi[max(0, b1 - 4):min(len(midi), a2 + 10)]
        seg = seg[np.isfinite(seg)]
        if len(seg) < 4:
            continue
        frac = (seg - lo) / span
        on = np.flatnonzero((frac >= 0.15) & (frac <= 0.85))
        dur = (on[-1] - on[0] + 1) * 0.01 if len(on) else 0.0
        rows.append((abs(iv), dur))
    return np.array(rows) if rows else np.zeros((0, 2))


def main():
    songs = {str(s["id"]): s for s in json.load(open(ROOT / "data" / "songs.json"))["songs"]}
    out = []
    for sid in ("3316997112", "3376047489"):
        y = va.load_vocals(sid)
        lines = va.lrc_lines(songs[sid]["lyricsRawLrc"])
        times, midi, ved, s = va.pitch_track(y)
        ved = ved & va.active_mask(times, lines)
        tr = transitions(times, midi, ved)
        small = tr[tr[:, 0] <= 2, 1] if len(tr) else np.array([])
        big = tr[tr[:, 0] >= 5, 1] if len(tr) else np.array([])
        out.append({"id": sid, "name": songs[sid]["name"], "n": int(len(tr)),
                    "medianMs": round(float(np.median(tr[:, 1]) * 1000), 0) if len(tr) else None,
                    "p90Ms": round(float(np.percentile(tr[:, 1], 90) * 1000), 0) if len(tr) else None,
                    "smallStepMs": round(float(np.median(small) * 1000), 0) if len(small) else None,
                    "bigLeapMs": round(float(np.median(big) * 1000), 0) if len(big) else None,
                    "zeroShare": round(float(np.mean(tr[:, 1] == 0)), 2) if len(tr) else None,
                    "over100msShare": round(float(np.mean(tr[:, 1] > 0.1)), 2) if len(tr) else None})
    json.dump(out, open(ROOT / "data" / "vocal-glide.json", "w"), ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
