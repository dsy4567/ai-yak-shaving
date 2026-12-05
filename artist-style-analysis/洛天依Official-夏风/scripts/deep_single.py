#!/usr/bin/env python3
"""《夏风》单曲深入：人声基频轨迹 / 乐句真实起止 / 无换气长句 / 颤音

思路（保守近似）：中置声道 + HPSS 谐波 + 180–2000 Hz 带通 → pyin 基频
产物：data/deep.json
用法：~/pyvenv/bin/python deep_single.py
"""
import json
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import librosa
from scipy.signal import butter, sosfilt

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
AUDIO = ROOT / "audio" / "01-27908605.mp3"
SR = 22050
HOP = 256


def load_mid():
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav = tmp.name
    try:
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(AUDIO),
                        "-ac", "2", "-ar", "44100", wav], check=True)
        y, _ = librosa.load(wav, sr=44100, mono=False)
    finally:
        Path(wav).unlink(missing_ok=True)
    mid = (y[0] + y[1]) / 2
    mid = librosa.resample(mid, orig_sr=44100, target_sr=SR)
    harm = librosa.effects.hpss(mid)[0]
    sos = butter(4, [180, 2000], btype="bandpass", fs=SR, output="sos")
    return sosfilt(sos, harm).astype(np.float32)


def parse_lrc(lrc):
    rows = []
    for line in lrc.splitlines():
        m = re.match(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)", line)
        if not m:
            continue
        t = int(m.group(1)) * 60 + float(m.group(2))
        text = m.group(3).strip()
        if not text or re.match(r"^(作词|作曲|编曲|混音|母带|调教|绘|PV)\s*[:：]", text):
            continue
        if re.match(r"^(洛天依|丿空)", text):  # 上传者插入的标题/署名行，非歌词
            continue
        rows.append((t, text))
    return rows


def runs_from_mask(mask, hop=HOP, sr=SR, max_gap=0.18):
    """把 voiced 帧合并成段，允许 <= max_gap 秒的短断点（辅音/换字）。"""
    idx = np.flatnonzero(mask)
    if len(idx) == 0:
        return []
    out = []
    start = prev = idx[0]
    max_gap_frames = int(max_gap * sr / hop)
    for i in idx[1:]:
        if i - prev <= max_gap_frames:
            prev = i
        else:
            out.append((start * hop / sr, prev * hop / sr))
            start = prev = i
    out.append((start * hop / sr, prev * hop / sr))
    return out


def vibrato_stats(f0_seg, sr, hop=HOP):
    """对一段 f0（Hz）做颤音估计：去趋势后 3–9 Hz 调制峰（帧率 = sr/hop）。"""
    cents = 1200 * np.log2(f0_seg / np.median(f0_seg))
    if len(cents) < 40:
        return None
    x = cents - np.linspace(cents[0], cents[-1], len(cents))
    spec = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    freqs = np.fft.rfftfreq(len(x), d=hop / sr)
    band = (freqs >= 3) & (freqs <= 9)
    if not band.any():
        return None
    k = np.argmax(spec[band])
    peak_hz = float(freqs[band][k])
    depth_cents = float(np.percentile(x, 95) - np.percentile(x, 5))
    energy_ratio = float(spec[band][k] / (spec.sum() + 1e-12))
    return {"rateHz": round(peak_hz, 2), "depthCents": round(depth_cents, 1),
            "peakEnergyRatio": round(energy_ratio, 3)}


def main():
    audio = load_mid()
    f0, voiced, prob = librosa.pyin(audio, fmin=110, fmax=1000, sr=SR,
                                    frame_length=2048, hop_length=HOP,
                                    fill_na=np.nan, center=True)
    times = librosa.times_like(f0, sr=SR, hop_length=HOP)
    mask = (~np.isnan(f0)) & voiced & (prob > 0.5)

    med = float(np.nanmedian(f0))
    p5, p95 = float(np.nanpercentile(f0, 5)), float(np.nanpercentile(f0, 95))
    semis = 12 * np.log2(p95 / p5)

    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    lyrics = parse_lrc(songs[0]["lyricsRawLrc"])
    phrase_rows = []
    for i, (t, text) in enumerate(lyrics):
        end_limit = lyrics[i + 1][0] if i + 1 < len(lyrics) else float(times[-1])
        sel = (times >= t - 0.3) & (times < end_limit)
        rs = runs_from_mask(mask & sel)
        rs = [r for r in rs if r[1] - r[0] >= 0.25]
        if rs:
            v_start, v_end = rs[0][0], rs[-1][1]
        else:
            v_start = v_end = None
        line_f0 = f0[sel & mask]
        line_f0 = line_f0[~np.isnan(line_f0)]
        gap = round(end_limit - t, 2)
        phrase_rows.append({
            "start": round(t, 2),
            "text": text,
            "gapToNextSec": gap,
            "vocalStart": round(v_start, 2) if v_start else None,
            "vocalEnd": round(v_end, 2) if v_end else None,
            "vocalDurSec": round(v_end - v_start, 2) if v_start else 0,
            "voicedRunSec": round(max([r[1] - r[0] for r in rs]), 2) if rs else 0,
            "medianF0": round(float(np.median(line_f0)), 1) if len(line_f0) else None,
            "note": "间隔>10s，含器乐段，pyin 不可信" if gap > 10 else "",
        })

    # 全曲最长的连续发声段（含跨句，用于“无换气”判断）
    all_runs = sorted(runs_from_mask(mask), key=lambda r: r[1] - r[0], reverse=True)
    top_runs = [{"start": round(a, 2), "end": round(b, 2), "durSec": round(b - a, 2)}
                for a, b in all_runs[:8]]

    # 颤音：取 >=0.6s 的稳定段
    vibs = []
    for a, b in all_runs:
        if b - a < 0.6:
            continue
        sel = (times >= a) & (times <= b) & mask
        seg = f0[sel]
        seg = seg[~np.isnan(seg)]
        if len(seg) < 60:
            continue
        v = vibrato_stats(seg, SR)
        if v:
            vibs.append(v)
    vib_rate = round(float(np.median([v["rateHz"] for v in vibs])), 2) if vibs else None
    vib_depth = round(float(np.median([v["depthCents"] for v in vibs])), 1) if vibs else None

    out = {
        "method": "中置声道 + HPSS 谐波 + 180–2000Hz 带通 → librosa.pyin(110–1000Hz)，voiced_prob>0.5",
        "f0": {"medianHz": round(med, 1), "p5Hz": round(p5, 1), "p95Hz": round(p95, 1),
               "rangeSemitones": round(float(semis), 2),
               "voicedFrameRatio": round(float(np.mean(mask)), 3)},
        "longestVoicedRuns": top_runs,
        "vibrato": {"medianRateHz": vib_rate, "medianDepthCents": vib_depth,
                    "segmentsMeasured": len(vibs)},
        "phrases": phrase_rows,
    }
    (DATA / "deep.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")
    print(json.dumps({k: v for k, v in out.items() if k != "phrases"}, ensure_ascii=False, indent=2))
    print("\n逐句（真实人声起止）：")
    for p in phrase_rows:
        print(f"{p['start']:>7.2f} 唱 {p['vocalStart']}–{p['vocalEnd']} "
              f"({p['vocalDurSec']:>5.2f}s, 连续 {p['voicedRunSec']:>5.2f}s) "
              f"F0 {p['medianF0']}Hz  {p['text'][:28]}")


if __name__ == "__main__":
    main()
