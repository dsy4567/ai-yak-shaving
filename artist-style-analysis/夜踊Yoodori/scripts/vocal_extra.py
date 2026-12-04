#!/usr/bin/env python3
"""补充指标：目标音准（音事件中心偏差）、持续音音域、颤音分布、呼吸/噪声段、分段响度、
以及 16 分网格偏差随时间漂移（检验 BPM 是否偏）。输出 data/vocal-extra.json。"""
import json
from pathlib import Path

import librosa
import numpy as np

import vocal_analysis as va

ROOT = Path(__file__).resolve().parent.parent
SR = 44100


def note_center_stats(times, midi, ved, min_dur=0.12):
    ev = va.note_events(midi, ved, min_frames=int(min_dur * 100))
    cents, durs, notes = [], [], []
    for a, b, p in ev:
        seg = midi[a:b + 1]
        seg = seg[np.isfinite(seg)]
        if len(seg) < 3:
            continue
        q1, q3 = np.percentile(seg, [25, 75])
        core = seg[(seg >= q1) & (seg <= q3)]
        c = (np.median(core) - np.round(np.median(core))) * 100
        cents.append(c)
        durs.append((b - a + 1) * 0.01)
        notes.append(p)
    cents = np.array(cents)
    durs = np.array(durs)
    return {
        "nNotes": int(len(cents)),
        "medianAbsCents": round(float(np.median(np.abs(cents))), 1),
        "p90AbsCents": round(float(np.percentile(np.abs(cents), 90)), 1),
        "within10": round(float(np.mean(np.abs(cents) <= 10)), 2),
        "within25": round(float(np.mean(np.abs(cents) <= 25)), 2),
        "signedMeanCents": round(float(np.mean(cents)), 1),
        "sustainedSec": round(float(durs.sum()), 1),
        "durations": {"p50": round(float(np.median(durs)), 2), "p90": round(float(np.percentile(durs, 90)), 2)},
        "tessituraMedian": librosa.midi_to_note(int(round(np.median(notes)))),
        "p5": librosa.midi_to_note(int(round(np.percentile(notes, 5)))),
        "p95": librosa.midi_to_note(int(round(np.percentile(notes, 95)))),
        "p99": librosa.midi_to_note(int(round(np.percentile(notes, 99)))),
        "p1": librosa.midi_to_note(int(round(np.percentile(notes, 1)))),
    }


def vibrato_sections(times, midi, ved, sections):
    vib = va.vibrato(times, midi, ved)
    out = {}
    for name, a, b in sections:
        vs = [v for v in vib if a <= v["start"] < b]
        dur = sum(v["dur"] for v in vs)
        out[name] = {"count": len(vs),
                     "totalSec": round(dur, 2),
                     "medianRate": round(float(np.median([v["rate"] for v in vs])), 2) if vs else None,
                     "medianDepth": round(float(np.median([v["depth"] for v in vs])), 1) if vs else None}
    allrate = [v["rate"] for v in vib]
    alldepth = [v["depth"] for v in vib]
    return {"sections": out, "count": len(vib),
            "rateP10P90": [round(float(np.percentile(allrate, 10)), 2), round(float(np.percentile(allrate, 90)), 2)],
            "depthP10P90": [round(float(np.percentile(alldepth, 10)), 1), round(float(np.percentile(alldepth, 90)), 1)],
            "vibratoSecPerVoicedSec": round(sum(v["dur"] for v in vib) / max(1e-9, float(ved.sum() * 0.01)), 3)}


def breath_stats(y, times, ved, lines, sections):
    """歌词行内、有能量但无稳定音高的帧 → 气口/呼吸/辅音噪声。"""
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=441)[0]
    hop_t = librosa.frames_to_time(np.arange(len(rms)), sr=SR, hop_length=441)
    n = min(len(ved), len(rms), len(times))
    ved, rms, times = ved[:n], rms[:n], times[:n]
    linemask = np.zeros(n, dtype=bool)
    for i, (t, _) in enumerate(lines):
        nxt = lines[i + 1][0] if i + 1 < len(lines) else t + 6
        end = min(nxt, t + 6) + 0.4
        linemask |= (times >= t - 0.15) & (times <= end)
    db = 20 * np.log10(np.maximum(rms, 1e-9))
    loud = db > (np.percentile(db[linemask], 60) - 25)
    unvoiced = linemask & loud & ~ved
    per = {}
    for name, a, b in sections:
        m = unvoiced & (times >= a) & (times < b)
        per[name] = round(float(m.sum() * 0.01), 2)
    return {"unvoicedLoudSec": round(float(unvoiced.sum() * 0.01), 1),
            "shareOfLyricSpan": round(float(unvoiced.sum() / max(1, linemask.sum())), 3),
            "perSection": per}


def section_rms(y, sections):
    db = librosa.amplitude_to_db(np.abs(y), ref=np.max)
    out = {}
    for name, a, b in sections:
        seg = y[int(a * SR):int(b * SR)]
        if len(seg) < 100:
            continue
        r = np.sqrt(np.mean(seg ** 2))
        out[name] = round(float(20 * np.log10(max(r, 1e-9))), 1)
    return out


def grid_drift(on_times, bpm):
    grid = 60 / bpm / 4
    k = np.round(on_times / grid)
    dev = (on_times / grid - k) * grid
    if len(on_times) < 20:
        return {}
    slope = np.polyfit(on_times, dev, 1)[0]  # s/s
    # 若整体 BPM 偏了 x%，偏差斜率约 -x/100
    return {"slopeMsPerSec": round(float(slope * 1000), 3),
            "impliedBpmErrorPct": round(float(-slope * 100), 3),
            "medianMs": round(float(np.median(dev) * 1000), 1),
            "madMs": round(float(np.median(np.abs(dev - np.median(dev))) * 1000), 1)}


def main():
    songs = {str(s["id"]): s for s in json.load(open(ROOT / "data" / "songs.json"))["songs"]}
    out = []
    for sid in ("3316997112", "3376047489"):
        song = songs[sid]
        y = va.load_vocals(sid)
        lines = va.lrc_lines(song["lyricsRawLrc"])
        times, midi, ved, s = va.pitch_track(y)
        ved = ved & va.active_mask(times, lines)
        secs = va.SECTIONS[sid]
        oenv = librosa.onset.onset_strength(y=y, sr=SR, hop_length=512)
        on = librosa.onset.onset_detect(onset_envelope=oenv, sr=SR, hop_length=512, units="time")
        out.append({
            "id": sid, "name": song["name"],
            "noteCenter": note_center_stats(times, midi, ved),
            "vibrato": vibrato_sections(times, midi, ved, secs),
            "breath": breath_stats(y, times, ved, lines, secs),
            "sectionRmsDb": section_rms(y, secs),
            "gridDrift": grid_drift(on, va.BPM[sid]),
        })
    json.dump(out, open(ROOT / "data" / "vocal-extra.json", "w"), ensure_ascii=False, indent=2)
    for o in out:
        print("=" * 60, o["name"])
        print(json.dumps(o, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
