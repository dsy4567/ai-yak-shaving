#!/usr/bin/env python3
"""《但我讨厌摇滚乐》单曲深度分析
- 逐帧能量 / 频谱 / 拍点强度时间线
- 结构分段（chroma 聚类 + 能量变化点）
- 时间线图（PNG）
- data/deep-single.json
"""
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import librosa
import librosa.display
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SR = 22050
HOP = 512

CJK = "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"
if Path(CJK).exists():
    font_manager.fontManager.addfont(CJK)
    plt.rcParams["font.family"] = "Noto Sans CJK JP"
plt.rcParams["axes.unicode_minus"] = False


def load(path):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav = tmp.name
    try:
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(path),
                        "-ac", "1", "-ar", str(SR), wav], check=True)
        y, _ = librosa.load(wav, sr=SR, mono=True)
    finally:
        Path(wav).unlink(missing_ok=True)
    return y


# 歌词时间轴（来自 LRC，含用户补充的 ×7 重复段）
SECTIONS = [
    (0.0, 13.41, "前奏"),
    (13.41, 57.36, "主歌 1"),
    (57.36, 77.35, "预副歌"),
    (77.35, 86.43, "副歌 1（35mm）"),
    (86.43, 130.90, "段落 C（唱白交替）"),
    (130.90, 148.65, "桥段（并不想被忘记）"),
    (148.65, 167.50, "i wanna live ×7"),
    (167.50, 170.04, "静默断裂"),
    (170.04, 194.16, "终段 A"),
    (194.16, 221.22, "终段 B"),
    (221.22, 237.53, "收尾（走吧 / 流落）"),
    (237.53, 284.45, "逃离人间：长音 + 和声"),
]


def analyze(y):
    dur = librosa.get_duration(y=y, sr=SR)
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=HOP)[0]
    rms_db = librosa.amplitude_to_db(rms, ref=np.max)
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=HOP))
    centroid = librosa.feature.spectral_centroid(S=S, sr=SR)[0]
    flatness = librosa.feature.spectral_flatness(S=S)[0]
    zcr = librosa.feature.zero_crossing_rate(y, frame_length=2048, hop_length=HOP)[0]
    onset_env = librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP)
    times = librosa.frames_to_time(np.arange(len(rms)), sr=SR, hop_length=HOP)
    tempo = float(librosa.feature.tempo(onset_envelope=onset_env, sr=SR)[0])

    # 调性（Krumhansl-Schmuckler）
    chroma = librosa.feature.chroma_cqt(y=y, sr=SR)
    chroma_mean = chroma.mean(axis=1)
    major = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
    minor = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
    best = (-2, "", "")
    names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    for i in range(12):
        for prof, tag in ((major, "大调"), (minor, "小调")):
            r = np.corrcoef(np.roll(prof, i), chroma_mean)[0, 1]
            if r > best[0]:
                best = (r, names[i], tag)

    # 结构分段：MFCC 凝聚聚类，边界取标签变化点
    mfcc = librosa.feature.mfcc(y=y, sr=SR, n_mfcc=13, hop_length=HOP)
    # 每 2 秒聚合一次，降低细碎抖动
    seg_len = int(2 * SR / HOP)
    n = mfcc.shape[1] // seg_len
    feats = np.stack([mfcc[:, i * seg_len:(i + 1) * seg_len].mean(axis=1) for i in range(n)], axis=1)
    k = min(8, n)
    # 注意：librosa 1.0 的 agglomerative 返回的是“分段边界索引”，不是逐帧标签
    idx = librosa.segment.agglomerative(feats, k, axis=1)
    boundaries = [round(int(i) * 2.0, 1) for i in idx]

    # 段落统计
    def seg_stats(t0, t1):
        m = (times >= t0) & (times < t1)
        if not m.any():
            return None
        return {
            "start": round(t0, 1),
            "end": round(t1, 1),
            "rmsDbMean": round(float(np.mean(rms_db[m])), 1),
            "rmsDbMax": round(float(np.max(rms_db[m])), 1),
            "centroidHz": round(float(np.mean(centroid[m])), 0),
            "flatness": round(float(np.mean(flatness[m])), 4),
            "zcr": round(float(np.mean(zcr[m])), 4),
            "onsetRate": round(float(np.mean(onset_env[m])), 4),
        }

    section_stats = []
    for t0, t1, name in SECTIONS:
        s = seg_stats(t0, t1)
        if s:
            s["name"] = name
            section_stats.append(s)

    # 全局对比：chant 段 vs 全曲最响段
    def rank_windows(win=5.0):
        step = 1.0
        rows = []
        t = 0.0
        while t + win <= dur:
            m = (times >= t) & (times < t + win)
            rows.append((round(float(np.mean(rms_db[m])), 1), round(t, 1), round(float(np.mean(centroid[m])), 0)))
            t += step
        return sorted(rows, reverse=True)[:10]

    return {
        "durationSec": round(dur, 1),
        "tempo": round(tempo, 1),
        "key": f"{best[1]} {best[2]} (r={best[0]:.2f})",
        "sections": section_stats,
        "detectedBoundaries": boundaries,
        "loudestWindows5s": rank_windows(5),
        "times": times, "rms_db": rms_db, "centroid": centroid,
        "onset_env": onset_env,
    }


def plot(res, out):
    times = res["times"]
    fig, axes = plt.subplots(3, 1, figsize=(16, 9), sharex=True,
                             gridspec_kw={"height_ratios": [1.4, 1, 1]})
    ax = axes[0]
    ax.plot(times, res["rms_db"], color="#c0392b", lw=0.9)
    ax.fill_between(times, -60, res["rms_db"], color="#c0392b", alpha=0.18)
    ax.set_ylabel("响度 (dB, 相对峰值)")
    ax.set_ylim(-60, 2)
    ax.set_title("《但我讨厌摇滚乐》结构时间线", fontsize=15)

    axes[1].plot(times, res["centroid"], color="#2c7fb8", lw=0.8)
    axes[1].set_ylabel("频谱质心 (Hz)")
    axes[1].set_ylim(0, 5000)

    axes[2].plot(times, res["onset_env"], color="#555", lw=0.7)
    axes[2].set_ylabel("拍点强度")
    axes[2].set_xlabel("时间 (秒)")

    for a in axes:
        for t0, t1, name in SECTIONS:
            a.axvline(t0, color="#999", lw=0.5, ls="--", alpha=0.5)

    # 高亮 chant 段
    for a in axes:
        a.axvspan(148.6, 167.5, color="#f1c40f", alpha=0.22)
    axes[0].annotate("i wanna live ×7", xy=(158, -6), xytext=(158, -22),
                     ha="center", fontsize=11, color="#8a6d00")

    # 段名标注（两行交错，避免拥挤）
    for i, (t0, t1, name) in enumerate(SECTIONS):
        axes[0].text((t0 + t1) / 2, -56 if i % 2 == 0 else -46, name,
                     ha="center", va="bottom", fontsize=6.8, color="#333")

    plt.tight_layout()
    fig.savefig(out, dpi=130)
    plt.close(fig)


def main():
    path = ROOT / "audio" / "01-2646266392.mp3"
    y = load(path)
    res = analyze(y)
    res_out = {k: v for k, v in res.items() if k not in ("times", "rms_db", "centroid", "onset_env")}
    (DATA / "deep-single.json").write_text(json.dumps(res_out, ensure_ascii=False, indent=2), "utf8")
    out_png = ROOT / "但我讨厌摇滚乐-结构图.png"
    plot(res, out_png)
    print("时长", res["durationSec"], "s | BPM", res["tempo"], "| 调性", res["key"])
    print("\n段落统计：")
    for s in res["sections"]:
        print(f"  {s['start']:>6}-{s['end']:>6} {s['name']:<28} 响度{s['rmsDbMean']:>6} 质心{s['centroidHz']:>6} "
              f"平坦度{s['flatness']:.3f} ZCR{s['zcr']:.3f} 拍点{s['onsetRate']:.3f}")
    print("\n最响的 5 秒窗口：")
    for r, t, c in res["loudestWindows5s"]:
        print(f"  {t:>6}s  {r} dB  质心 {c} Hz")
    print("\n检测到的结构边界（能量/音色聚类）：", res["detectedBoundaries"])
    print("图：", out_png)


if __name__ == "__main__":
    main()
