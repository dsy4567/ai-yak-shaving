#!/usr/bin/env python3
"""五重空洞「不换气长句」验证：句间是否存在气口
方法：取 1–4 kHz（人声主导频段）能量包络，找显著低谷并统计持续时长；
      谷 >120 ms 且降幅 >10 dB 视为一次可换气的气口。
输出 data/breath-spots.json
"""
import json
import subprocess
import tempfile
from pathlib import Path

import librosa
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SR = 22050
HOP = 256  # 11.6 ms


def load(name):
    s = next(x for x in json.loads((DATA / "songs.json").read_text("utf8"))["songs"] if x["name"] == name)
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav = tmp.name
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(ROOT / s["audioFile"]),
                    "-ac", "1", "-ar", str(SR), wav], check=True)
    y, _ = librosa.load(wav, sr=SR, mono=True)
    Path(wav).unlink(missing_ok=True)
    return y, s


def band_env(y, lo=1000, hi=4000):
    S = np.abs(librosa.stft(y, n_fft=1024, hop_length=HOP))
    f = librosa.fft_frequencies(sr=SR, n_fft=1024)
    e = S[(f >= lo) & (f < hi)].sum(axis=0)
    return librosa.amplitude_to_db(e + 1e-9), np.arange(len(e)) * HOP / SR


def gaps(db, times, t0, t1, drop=10.0, min_ms=120):
    m = (times >= t0) & (times <= t1)
    d, t = db[m], times[m]
    ref = np.percentile(d, 75)
    thr = ref - drop
    quiet = d < thr
    out, start = [], None
    for i, q in enumerate(quiet):
        if q and start is None:
            start = i
        elif not q and start is not None:
            out.append((t[start], t[i] - t[start]))
            start = None
    if start is not None:
        out.append((t[start], t[-1] - t[start]))
    return [(round(a, 2), round(b * 1000)) for a, b in out if b * 1000 >= min_ms], round(float(ref), 1)


def main():
    y, s = load("五重空洞")
    db, times = band_env(y)

    sections = {
        "主歌句组(1)": (52.0, 93.5),
        "副歌句组(2)": (158.0, 200.0),
        "副歌句组(3)": (201.0, 240.0),
    }
    result = {"song": s["name"], "method": "1–4 kHz 包络，谷降幅>10 dB 且持续≥120 ms 记为气口",
              "sections": {}}
    for name, (t0, t1) in sections.items():
        g, ref = gaps(db, times, t0, t1)
        span = t1 - t0
        print(f"\n{name}  {t0:.0f}–{t1:.0f}s（{span:.0f}s）参考电平 {ref} dB")
        print(f"  气口 {len(g)} 处，累计 {sum(x[1] for x in g)} ms，最长 {max([x[1] for x in g], default=0)} ms")
        print("  ", [(a, f"{b}ms") for a, b in g][:20])
        result["sections"][name] = {"t0": t0, "t1": t1, "refDb": ref,
                                    "gaps": [{"at": a, "ms": b} for a, b in g]}

    # 全曲气口统计（用于对比：伴奏版同样方法）
    g_all, ref_all = gaps(db, times, 0, len(y) / SR - 0.5)
    result["whole"] = {"refDb": ref_all, "gapCount": len(g_all),
                       "totalMs": sum(x[1] for x in g_all)}
    print(f"\n全曲：气口 {len(g_all)} 处，累计 {sum(x[1] for x in g_all)} ms / {len(y)/SR:.0f}s")

    (DATA / "breath-spots.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), "utf8")
    print("完成：data/breath-spots.json")


if __name__ == "__main__":
    main()
