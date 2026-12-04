#!/usr/bin/env python3
"""《滚！》《Liar Game》声乐（调教）分析：音准、音域、颤音、滑音、节奏、咬字、动态。
人声轨来自官方伴奏的频谱掩蔽相减（audio/vocals-sub/*.wav）。
音高用 Praat（parselmouth）的自相关算法：残差里有压缩噪声，librosa.pyin 的 voiced_prob
会低到 0.02 而 Praat 的 strength 仍有 0.8，故以 Praat 为准。
输出：data/vocal-analysis.json
"""
import json
import re
from pathlib import Path

import librosa
import numpy as np
import parselmouth
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SR = 44100
SHORT = {"3316997112": "gun", "3376047489": "liar"}

SECTIONS = {
    "3316997112": [
        ("主歌1", 21.2, 47.4), ("预副歌", 47.4, 60.0), ("副歌1", 60.0, 86.9),
        ("主歌2", 113.6, 139.5), ("副歌2", 139.5, 164.0), ("桥段", 179.9, 205.5),
        ("终副歌", 205.9, 231.0), ("尾声", 228.6, 250.0),
    ],
    "3376047489": [
        ("开场MC", 3.9, 15.7), ("主歌", 29.7, 59.0), ("副歌", 59.0, 83.9),
        ("Rap", 99.0, 128.6), ("副歌2", 128.6, 153.3), ("桥段", 185.2, 194.6),
        ("终副歌", 198.2, 210.0), ("尾声", 210.0, 232.9),
    ],
}
BPM = {"3316997112": 148.0, "3376047489": 145.0}

CREDIT = re.compile(r"^(作词|作曲|编曲|制作|出品|监制|混音|母带)\s*[:：]")


def load_vocals(song_id):
    p = ROOT / "audio" / "vocals-sub" / f"{SHORT[str(song_id)]}.wav"
    y, _ = sf.read(p, dtype="float32")
    return y


def lrc_lines(raw):
    out = []
    for line in raw.split("\n"):
        m = re.match(r"\[(\d+):(\d+)\.(\d+)\](.*)", line)
        if not m:
            continue
        text = m.group(4).strip()
        if not text or CREDIT.match(text):
            continue
        t = int(m.group(1)) * 60 + int(m.group(2)) + int(m.group(3)) / 1000
        out.append((t, text))
    return out


def pitch_track(y):
    snd = parselmouth.Sound(y, SR)
    p = snd.to_pitch_ac(pitch_floor=130, pitch_ceiling=1100, time_step=0.01,
                        voicing_threshold=0.45, octave_jump_cost=0.9)
    f = p.selected_array["frequency"].copy()
    s = p.selected_array["strength"].copy()
    times = p.xs()
    midi = np.where(f > 0, librosa.hz_to_midi(np.maximum(f, 1e-9)), np.nan)

    # 低频残差会把 f0 拉到低八度：以下方八度错误为主，用 1 s 滑动中位修正
    import pandas as pd
    med = pd.Series(midi).rolling(101, center=True, min_periods=10).median().to_numpy()
    for i in np.flatnonzero(np.isfinite(midi)):
        d = midi[i] - med[i]
        if 7 < d < 17:
            midi[i] -= 12
        elif -17 < d < -7:
            midi[i] += 12

    voiced = np.isfinite(midi) & (s > 0.45)
    return times, midi, voiced, s


def active_mask(times, lines, tail=0.4, max_span=6.0):
    """只保留歌词行覆盖的时间段，避免间奏里把残留的合成器长音当成人声。
    行尾最远只延伸到 6 s，否则长间奏会被上一行「覆盖」。"""
    m = np.zeros(len(times), dtype=bool)
    for i, (t, _) in enumerate(lines):
        end = min(lines[i + 1][0] if i + 1 < len(lines) else t + max_span, t + max_span) + tail
        m |= (times >= t - 0.15) & (times <= end)
    return m


def runs(mask, min_len):
    idx = np.flatnonzero(mask)
    if len(idx) == 0:
        return []
    return [s for s in np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1) if len(s) >= min_len]


def vibrato(times, midi, voiced):
    dt = 0.01
    out = []
    for r in runs(voiced, 35):  # ≥0.35 s
        seg = midi[r]
        if np.isnan(seg).any():
            continue
        cents = (seg - np.median(seg)) * 100
        trend = np.convolve(cents, np.ones(15) / 15, mode="same")
        d = cents - trend
        if len(d) < 32:
            continue
        spec = np.abs(np.fft.rfft(d * np.hanning(len(d)), n=512))
        freqs = np.fft.rfftfreq(512, d=dt)
        band = (freqs >= 3.5) & (freqs <= 9.0)
        k = np.argmax(spec[band])
        rate = freqs[band][k]
        # 只统计 4–8 Hz 带内成分，宽带抖动不算颤音
        full = np.fft.rfft(d, n=512)
        mask = ((freqs >= 4.0) & (freqs <= 8.0)).astype(float)
        bp = np.fft.irfft(full * mask, n=512)[:len(d)]
        depth = 2 * np.sqrt(2) * np.std(bp)
        if 10 <= depth <= 100:
            out.append({"start": round(float(times[r[0]]), 2),
                        "dur": round(len(r) * dt, 2),
                        "rate": round(float(rate), 2), "depth": round(float(depth), 1)})
    return out


def note_events(midi, voiced, min_frames=4):
    q = np.where(voiced, np.round(midi), np.nan)
    events, i, n = [], 0, len(q)
    while i < n:
        if np.isnan(q[i]):
            i += 1
            continue
        j = i
        while j + 1 < n and not np.isnan(q[j + 1]) and q[j + 1] == q[i]:
            j += 1
        if j - i + 1 >= min_frames:
            events.append((i, j, q[i]))
        i = j + 1
    return events


def glide_stats(midi, events):
    glides = []
    for (a1, b1, p1), (a2, b2, p2) in zip(events, events[1:]):
        gap = (a2 - b1) * 0.01
        if gap > 0.25 or p1 == p2:
            continue
        inter = midi[b1:a2 + 1]
        inter = inter[np.isfinite(inter)]
        if len(inter) < 2:
            continue
        lo, hi = min(p1, p2), max(p1, p2)
        span = hi - lo
        if span < 1:
            continue
        frac = (inter - lo) / span
        t25 = np.argmax(frac >= 0.25) if (frac >= 0.25).any() else 0
        t75 = np.argmax(frac >= 0.75) if (frac >= 0.75).any() else len(frac) - 1
        glides.append({"interval": span, "time": round((t75 - t25) * 0.01, 3)})
    return glides


def timing_stats(y, lines):
    oenv = librosa.onset.onset_strength(y=y, sr=SR, hop_length=512)
    on = librosa.onset.onset_detect(onset_envelope=oenv, sr=SR, hop_length=512, units="time")
    offs = []
    for t, _ in lines:
        if len(on) == 0:
            break
        near = on[np.argmin(np.abs(on - t))]
        if abs(near - t) <= 0.35:
            offs.append(near - t)
    offs = np.array(offs)
    if len(offs) == 0:
        return {}
    return {"n": int(len(offs)),
            "medianMs": round(float(np.median(offs) * 1000), 1),
            "madMs": round(float(np.median(np.abs(offs - np.median(offs))) * 1000), 1),
            "within60ms": round(float(np.mean(np.abs(offs) <= 0.06)), 2),
            "within100ms": round(float(np.mean(np.abs(offs) <= 0.10)), 2)}


def grid_deviation(on, bpm):
    """人声起音相对 16 分音符网格的偏差，衡量「量化」程度。"""
    grid = 60 / bpm / 4
    dev = []
    for t in on:
        d = t / grid - np.round(t / grid)
        dev.append(d * grid)
    dev = np.array(dev)
    return {"medianAbsMs": round(float(np.median(np.abs(dev)) * 1000), 1),
            "p90AbsMs": round(float(np.percentile(np.abs(dev), 90) * 1000), 1),
            "within20ms": round(float(np.mean(np.abs(dev) <= 0.02)), 2)}


def articulation(y, events):
    S = np.abs(librosa.stft(y, n_fft=1024, hop_length=512))
    freqs = librosa.fft_frequencies(sr=SR, n_fft=1024)
    hi = (freqs >= 3000) & (freqs < 8000)
    ratios = []
    for a, b, _ in events:
        pre = S[hi, max(0, a - 3):a + 1].sum()
        post = S[hi, b:b + 6].sum()
        if post > 0:
            ratios.append(pre / post)
    return round(float(np.median(ratios)), 3) if ratios else None


def section_stats(times, midi, voiced, s, y, a, b, events):
    m = (times >= a) & (times < b)
    v = m & voiced
    if v.sum() < 10:
        return {}
    seg = midi[v]
    oenv = librosa.onset.onset_strength(y=y, sr=SR, hop_length=512)
    on = librosa.onset.onset_detect(onset_envelope=oenv, sr=SR, hop_length=512, units="time")
    ev = [e for e in events if times[e[0]] >= a and times[e[1]] < b]
    dstep = np.abs(np.diff(seg))
    return {"voicedRatio": round(float(v.sum() / max(1, m.sum())), 2),
            "p5p95": round(float(np.percentile(seg, 95) - np.percentile(seg, 5)), 1),
            "medianMidi": round(float(np.median(seg)), 1),
            "meanStrength": round(float(np.mean(s[v])), 2),
            "onsetPerSec": round(float(((on >= a) & (on < b)).sum() / (b - a)), 2),
            "notes": len(ev),
            "medianNoteMs": round(float(np.median([(e[1] - e[0]) * 10 for e in ev])), 0) if ev else None,
            "medianStepSemitone": round(float(np.median(dstep)), 2) if len(dstep) else None}


def analyze(song):
    y = load_vocals(song["id"])
    lines = lrc_lines(song["lyricsRawLrc"])
    times, midi, voiced, s = pitch_track(y)
    active = active_mask(times, lines)
    voiced = voiced & active

    pm = midi[voiced]
    p1, p5, p95, p99 = [np.percentile(pm, p) for p in (1, 5, 95, 99)]
    grad = np.abs(np.gradient(np.where(np.isfinite(midi), midi, np.nan)))
    stable = voiced & np.isfinite(grad) & (grad < 0.08)
    dev = (midi[stable] - np.round(midi[stable])) * 100 if stable.sum() > 20 else np.array([])

    vib = vibrato(times, midi, voiced)
    events = note_events(midi, voiced)
    glides = glide_stats(midi, events)

    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=512))
    centroid = librosa.feature.spectral_centroid(S=S, sr=SR)[0]
    flatness = librosa.feature.spectral_flatness(S=S)[0]
    zcr = librosa.feature.zero_crossing_rate(y, hop_length=512)[0]
    oenv = librosa.onset.onset_strength(y=y, sr=SR, hop_length=512)
    on = librosa.onset.onset_detect(onset_envelope=oenv, sr=SR, hop_length=512, units="time")

    return {
        "id": song["id"], "name": song["name"],
        "vocalSeconds": round(float(voiced.sum() * 0.01), 1),
        "voicedCoverage": round(float(voiced.mean()), 3),
        "rangeSemitoneP5P95": round(float(p95 - p5), 2),
        "rangeSemitoneP1P99": round(float(p99 - p1), 2),
        "lowNoteP5": librosa.midi_to_note(round(p5)), "highNoteP95": librosa.midi_to_note(round(p95)),
        "lowestNote": librosa.midi_to_note(round(p1)), "highestNote": librosa.midi_to_note(round(p99)),
        "medianNote": librosa.midi_to_note(round(np.median(pm))),
        "pitchDeviationCents": {
            "n": int(stable.sum()),
            "medianAbs": round(float(np.median(np.abs(dev))), 1),
            "p90Abs": round(float(np.percentile(np.abs(dev), 90)), 1),
            "signedMean": round(float(np.mean(dev)), 1),
            "within15": round(float(np.mean(np.abs(dev) <= 15)), 2),
        } if len(dev) else None,
        "vibrato": {"count": len(vib),
                    "medianRateHz": round(float(np.median([v["rate"] for v in vib])), 2) if vib else None,
                    "medianDepthCents": round(float(np.median([v["depth"] for v in vib])), 1) if vib else None,
                    "examples": vib[:6]},
        "notes": {"count": len(events),
                  "medianMs": round(float(np.median([(e[1] - e[0]) * 10 for e in events])), 0),
                  "highSustained": [{"note": librosa.midi_to_note(e[2]),
                                     "at": round(float(times[e[0]]), 2),
                                     "dur": round(float((e[1] - e[0]) * 0.01), 2)}
                                    for e in sorted(events, key=lambda e: -e[2])
                                    if (e[1] - e[0]) * 0.01 >= 0.25][:8]},
        "glides": {"count": len(glides),
                   "medianTimeSec": round(float(np.median([g["time"] for g in glides])), 3) if glides else None,
                   "p90TimeSec": round(float(np.percentile([g["time"] for g in glides], 90)), 3) if glides else None,
                   "medianInterval": round(float(np.median([g["interval"] for g in glides])), 2) if glides else None,
                   "shareOver20ms": round(float(np.mean([g["time"] > 0.02 for g in glides])), 2) if glides else None},
        "timing": timing_stats(y, lines),
        "grid16": grid_deviation(on, BPM[str(song["id"])]),
        "articulationRatio": articulation(y, events),
        "timbre": {"centroidHz": round(float(np.median(centroid)), 0),
                   "flatness": round(float(np.median(flatness)), 4),
                   "zcr": round(float(np.median(zcr)), 4)},
        "dynamics": {"p10Db": round(float(np.percentile(
            librosa.amplitude_to_db(librosa.feature.rms(y=y, hop_length=1024)[0], ref=np.max), 10)), 1),
            "p90Db": round(float(np.percentile(
                librosa.amplitude_to_db(librosa.feature.rms(y=y, hop_length=1024)[0], ref=np.max), 90)), 1)},
        "sections": {name: section_stats(times, midi, voiced, s, y, a, b, events)
                     for name, a, b in SECTIONS[str(song["id"])]},
    }


def main():
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    out = []
    for s in [x for x in songs if str(x["id"]) in SECTIONS]:
        print(f"\n>>> {s['name']}")
        r = analyze(s)
        out.append(r)
        pd = r["pitchDeviationCents"]
        print(f"音域 {r['lowestNote']}–{r['highestNote']}（p5–p95 {r['rangeSemitoneP5P95']} 半音），"
              f"音准中位 {pd['medianAbs']} 音分，±15 内 {pd['within15']:.0%}")
        print(f"颤音 {r['vibrato']['count']} 处 / 滑音 {r['glides']['count']} 处，中位 {r['glides']['medianTimeSec']} s")
        print(f"节奏 {r['timing']}，16 分网格偏差 {r['grid16']}")
        for k, v in r["sections"].items():
            print(f"  {k}: {v}")
    (DATA / "vocal-analysis.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")
    print("\n完成：data/vocal-analysis.json")


if __name__ == "__main__":
    main()
