#!/usr/bin/env python3
"""主唱轨的音高类特征量化（yin 版）

对 audio/vocals-sub/*.wav：
  1. yin 提取 f0（hop 128 ≈ 5.8 ms，连续值不量化）
  2. 中值滤波（9 帧）后按半音分段成「音符」，滞回判定 + 最短 100 ms
     → 音符数/分钟、平均音符时长、每字音符数
  3. 长音稳定性：≥0.5 s 音符内去趋势后的音高标准差（cent）
  4. 滑音：相邻不同音高之间的过渡时长
  5. 全局音准：各音符中位音高相对 12-TET 的偏移（消除颤音干扰）
  6. 音色：HPSS 谐波占比、2.5–3.5 kHz 能量占比

不做「乐句/气口」统计：人声分离残差在《我的世界》里只比人声低 20 dB，任何基于
能量门限的句子切分都会失真（曾出现「84 秒长句」）。这部分改用 LRC 时间轴，
见 data/structure.json。

局限：指标描述的是成品形态，不能单独归因于「引擎」或「调教」；以真人演唱的
      《龙隐传说》（Nanako）作对照。

用法：python vocal_analysis.py
"""
import json
from pathlib import Path

import librosa
import numpy as np

ROOT = Path("/home/dsy/Projects/temp/artist-style-analysis/鸟爷ToriSama")
SR = 22050
HOP = 128
FRAME = 2048

SONGS = [
    ("yiban", "一半一半", "洛天依", 400),
    ("world", "我的世界", "洛天依 + 初音未来", 399),
    ("gaobie", "告别诗", "洛天依", 359),
    ("mowang", "魔女的舞宴", "洛天依", 494),
    ("longyin", "龙隐传说", "Nanako（真人）", 348),
]


def medfilt(x, k=9):
    pad = k // 2
    xp = np.pad(x, pad, mode="edge")
    return np.array([np.median(xp[i:i + k]) for i in range(len(x))])


def segment_notes(sm, voiced, dt):
    """滞回分段：与当前音相差 ≥0.6 半音且连续 3 帧成立才换音。"""
    notes = []
    cur, start = None, 0
    i, n = 0, len(sm)
    while i < n:
        if not voiced[i]:
            if cur is not None and (i - start) * dt >= 0.10:
                notes.append((start, i, cur))
            cur, start = None, i
            i += 1
            continue
        if cur is None:
            cur, start = int(round(sm[i])), i
            i += 1
            continue
        if abs(sm[i] - cur) >= 0.6 and i + 3 <= n and all(abs(sm[j] - cur) >= 0.5 for j in range(i, i + 3)):
            if (i - start) * dt >= 0.10:
                notes.append((start, i, cur))
            cur, start = int(round(sm[i])), i
        i += 1
    if cur is not None and (n - start) * dt >= 0.10:
        notes.append((start, n, cur))
    return notes


def main():
    rows = []
    for key, title, singer, chars in SONGS:
        y, _ = librosa.load(ROOT / "audio" / "vocals-sub" / f"{key}.wav", sr=SR, mono=True)
        dur = len(y) / SR
        f0 = librosa.yin(y, fmin=120, fmax=800, sr=SR, frame_length=FRAME, hop_length=HOP)
        midi = 69 + 12 * np.log2(f0 / 440.0)
        rms = librosa.feature.rms(y=y, frame_length=FRAME, hop_length=HOP)[0]
        n = min(len(midi), len(rms))
        midi = midi[:n]
        db = librosa.amplitude_to_db(rms[:n] + 1e-9)
        # 取能量前 65% 帧作为「有声」：只用于音符分段与音高统计。
        # 该分位数切片本身带有「65% 有声」的先验，故不输出 voicedRatio，
        # 乐句/气口另用 LRC 统计（见 structure.json）。
        voiced = db > np.percentile(db, 35)
        dt = HOP / SR

        sm = medfilt(midi, 9)
        notes = segment_notes(sm, voiced, dt)
        note_durs = [(b - a) * dt for a, b, _ in notes]

        long_std, long_cnt = [], 0
        for a, b, q in notes:
            if (b - a) * dt < 0.5:
                continue
            seg = sm[a:b]
            seg = seg - np.polyval(np.polyfit(np.arange(len(seg)), seg, 1), np.arange(len(seg)))
            long_std.append(float(np.std(seg)) * 100)
            long_cnt += 1

        trans = []
        for (a1, b1, q1), (a2, b2, q2) in zip(notes, notes[1:]):
            if q1 == q2 or (a2 - b1) * dt > 0.4:
                continue
            if len(sm[b1:a2 + 4]) >= 2:
                trans.append((a2 - b1) * dt * 1000)

        devs = [(np.median(sm[a:b]) - q) * 100 for a, b, q in notes if (b - a) * dt >= 0.12]

        # 颤音：≥0.45 s 音符内去趋势后做 3–9 Hz 谱峰检测，峰/带内均值 >3 才算
        vib_rate, vib_depth = [], []
        for a, b, q in notes:
            if (b - a) * dt < 0.45:
                continue
            seg = midi[a:b]
            x = seg - np.convolve(seg, np.ones(31) / 31, mode="same")
            x = x[20:-20]
            if len(x) < 40:
                continue
            sd = float(np.std(x)) * 100
            if not (8 <= sd <= 150):
                continue
            spec = np.abs(np.fft.rfft(x * np.hanning(len(x))))
            fr = np.fft.rfftfreq(len(x), d=dt)
            band = (fr >= 3) & (fr <= 9)
            if band.any():
                k = int(np.argmax(spec[band]))
                if spec[band][k] / (np.mean(spec[band]) + 1e-9) > 3:
                    vib_rate.append(float(fr[band][k]))
                    vib_depth.append(sd)

        S = np.abs(librosa.stft(y, n_fft=2048, hop_length=HOP))
        freqs = librosa.fft_frequencies(sr=SR, n_fft=2048)
        spec = S.sum(1)
        band = lambda lo, hi: float(spec[(freqs >= lo) & (freqs < hi)].sum() / (spec.sum() + 1e-9))
        yh, yp = librosa.effects.hpss(y)
        hnr = 10 * np.log10((np.sum(yh ** 2) + 1e-12) / (np.sum(yp ** 2) + 1e-12))

        m = midi[voiced]
        r = {
            "key": key, "song": title, "singer": singer,
            "durationSec": round(dur, 1),
            "midiP5": round(float(np.percentile(m, 5)), 1),
            "midiP50": round(float(np.percentile(m, 50)), 1),
            "midiP95": round(float(np.percentile(m, 95)), 1),
            "rangeSemitones": round(float(np.percentile(m, 95) - np.percentile(m, 5)), 1),
            "noteCount": len(notes),
            "notesPerMin": round(len(notes) / dur * 60, 1),
            "noteDurMedianSec": round(float(np.median(note_durs)), 2),
            "noteDurMeanSec": round(float(np.mean(note_durs)), 2),
            "lyricChars": chars,
            "notesPerChar": round(len(notes) / chars, 2),
            "glideCount": len(trans),
            "glideMedianMs": round(float(np.median(trans)), 0) if trans else None,
            "glideP90Ms": round(float(np.percentile(trans, 90)), 0) if trans else None,
            "longNoteCount": long_cnt,
            "longNotePitchStdMedianCents": round(float(np.median(long_std)), 1) if long_std else None,
            "longNotePitchStdMaxCents": round(float(np.max(long_std)), 1) if long_std else None,
            "vibratoSegmentCount": len(vib_rate),
            "vibratoRateHz": round(float(np.mean(vib_rate)), 2) if vib_rate else None,
            "vibratoDepthCents": round(float(np.mean(vib_depth)), 1) if vib_depth else None,
            "tuningOffsetCents": round(float(np.median(devs)), 1) if devs else None,
            "tuningNoteStdCents": round(float(np.std(devs)), 1) if devs else None,
            "hnrDb": round(float(hnr), 1),
            "presence2p5to3p5": round(band(2500, 3500), 4),
            "midband500to1k": round(band(500, 1000), 4),
        }
        rows.append(r)
        print(f"{title:<8} {singer:<16} | 音域 {r['rangeSemitones']:>4.1f} 半音 "
              f"P5/P50/P95 {r['midiP5']:.0f}/{r['midiP50']:.0f}/{r['midiP95']:.0f} | "
              f"音符 {r['noteCount']:>3} ({r['notesPerMin']:.0f}/min, 每字 {r['notesPerChar']:.2f}) | "
              f"长音漂移 {r['longNotePitchStdMedianCents']}c | 滑音 {r['glideMedianMs']}ms/P90 {r['glideP90Ms']}ms | "
              f"偏音 {r['tuningOffsetCents']:+.1f}c (σ{r['tuningNoteStdCents']}c) | 颤音 {r['vibratoSegmentCount']} 段 | HNR {r['hnrDb']}dB")

    (ROOT / "data" / "vocal-analysis.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), "utf8")


if __name__ == "__main__":
    main()
