#!/usr/bin/env python3
"""真人可唱性：把音事件按 <0.25 s 间隔合并成乐句，统计句长、句内字数、音高与换气空间。
输出 data/vocal-phrases.json。"""
import json
from pathlib import Path

import librosa
import numpy as np

import vocal_analysis as va

ROOT = Path(__file__).resolve().parent.parent


def phrases(times, midi, ved, join=0.25, min_frames=3):
    ev = va.note_events(midi, ved, min_frames=min_frames)
    out = []
    cur = [ev[0]] if ev else []
    for e in ev[1:]:
        if (e[0] - cur[-1][1]) * 0.01 <= join:
            cur.append(e)
        else:
            out.append(cur)
            cur = [e]
    if cur:
        out.append(cur)
    rows = []
    for p in out:
        a, b = p[0][0], p[-1][1]
        dur = (b - a + 1) * 0.01
        pitches = np.array([x[2] for x in p])
        rows.append({"start": round(float(times[a]), 2), "dur": round(dur, 2),
                     "syllables": len(p), "maxNote": librosa.midi_to_note(int(pitches.max())),
                     "highShare": round(float(np.mean(pitches >= 72)), 2)})
    return rows


def main():
    songs = {str(s["id"]): s for s in json.load(open(ROOT / "data" / "songs.json"))["songs"]}
    res = []
    for sid in ("3316997112", "3376047489"):
        y = va.load_vocals(sid)
        lines = va.lrc_lines(songs[sid]["lyricsRawLrc"])
        times, midi, ved, s = va.pitch_track(y)
        ved = ved & va.active_mask(times, lines)
        ph = phrases(times, midi, ved)
        durs = np.array([p["dur"] for p in ph])
        syll = np.array([p["syllables"] for p in ph])
        long_ph = sorted(ph, key=lambda x: -x["dur"])[:6]
        res.append({"id": sid, "name": songs[sid]["name"], "n": len(ph),
                    "durP50": round(float(np.median(durs)), 2),
                    "durP90": round(float(np.percentile(durs, 90)), 2),
                    "durMax": round(float(durs.max()), 2),
                    "over6s": int((durs >= 6).sum()), "over10s": int((durs >= 10).sum()),
                    "syllP50": int(np.median(syll)), "syllMax": int(syll.max()),
                    "syllPerSec": round(float(syll.sum() / durs.sum()), 2),
                    "longest": long_ph})
    json.dump(res, open(ROOT / "data" / "vocal-phrases.json", "w"), ensure_ascii=False, indent=2)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
