#!/usr/bin/env python3
"""主线正片/伴奏配对对比 + 八重回归伪/真版本对照
输出 data/pair-compare.json、data/bahun-compare.json
指标均为「绝对 dBFS + 频带比例」：两版母带不同，只能比形状与响度差，不能做波形相减。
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


def load(path):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav = tmp.name
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(path),
                    "-ac", "1", "-ar", str(SR), wav], check=True)
    y, _ = librosa.load(wav, sr=SR, mono=True)
    Path(wav).unlink(missing_ok=True)
    return y


def feats(y):
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=512))
    freqs = librosa.fft_frequencies(sr=SR, n_fft=2048)
    tot = S.sum() + 1e-9
    rms = librosa.feature.rms(y=y, hop_length=512)[0]
    return {
        "rmsDbfs": round(float(20 * np.log10(np.mean(rms) + 1e-9)), 1),
        "centroidHz": round(float(np.mean(librosa.feature.spectral_centroid(S=S, sr=SR)[0])), 0),
        "lowRatio": round(float(S[freqs < 250].sum() / tot), 3),
        "midRatio": round(float(S[(freqs >= 250) & (freqs < 4000)].sum() / tot), 3),
        "highRatio": round(float(S[freqs >= 4000].sum() / tot), 3),
        "vocalBand": round(float(S[(freqs >= 300) & (freqs < 3400)].sum() / tot), 3),
        "harmonicRatio": round(float(np.sum(librosa.effects.hpss(y)[0] ** 2) /
                                     (np.sum(y ** 2) + 1e-9)), 3),
    }


def env_corr(a, b):
    """包络互相关峰值（判断是否同一编曲/同一时间轴）。"""
    n = min(len(a), len(b))
    ea = librosa.feature.rms(y=a[:n], hop_length=512)[0]
    eb = librosa.feature.rms(y=b[:n], hop_length=512)[0]
    ea = (ea - ea.mean()) / (ea.std() + 1e-9)
    eb = (eb - eb.mean()) / (eb.std() + 1e-9)
    c = np.correlate(ea, eb, mode="full") / len(ea)
    lag = int(np.argmax(c) - (len(ea) - 1))
    return round(float(c.max()), 3), round(lag * 512 / SR, 2)


def main():
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    inst = json.loads((DATA / "songs-inst.json").read_text("utf8"))["songs"]
    by_id = {s["id"]: s for s in songs}

    pairs = []
    for it in inst:
        s = by_id.get(it["pairId"])
        if not s:
            continue
        y1 = load(ROOT / s["audioFile"])
        y2 = load(ROOT / it["audioFile"])
        f1, f2 = feats(y1), feats(y2)
        corr, lag = env_corr(y1, y2)
        pairs.append({
            "name": s["name"], "vocalId": s["id"], "instId": it["id"],
            "vocal": f1, "inst": f2,
            "delta": {
                "rmsDb": round(f1["rmsDbfs"] - f2["rmsDbfs"], 1),
                "centroidHz": round(f1["centroidHz"] - f2["centroidHz"]),
                "lowRatio": round(f1["lowRatio"] - f2["lowRatio"], 3),
                "midRatio": round(f1["midRatio"] - f2["midRatio"], 3),
                "highRatio": round(f1["highRatio"] - f2["highRatio"], 3),
                "vocalBand": round(f1["vocalBand"] - f2["vocalBand"], 3),
            },
            "envCorr": corr, "envLagSec": lag,
        })
        print(f"{s['name']:<8} ΔRMS {f1['rmsDbfs']-f2['rmsDbfs']:>5.1f}dB | "
              f"人声版质心 {f1['centroidHz']:>5.0f}/伴奏 {f2['centroidHz']:>5.0f} | "
              f"Δ中频 {f1['midRatio']-f2['midRatio']:>+.3f} | 包络相关 {corr}")

    (DATA / "pair-compare.json").write_text(json.dumps(pairs, ensure_ascii=False, indent=2), "utf8")

    # 八重回归（真/原）vs 伪：同曲异版
    a = next(s for s in songs if s["name"] == "八重回归")
    b = next(s for s in songs if s["name"] == "八重回归·伪")
    ya, yb = load(ROOT / a["audioFile"]), load(ROOT / b["audioFile"])
    fa, fb = feats(ya), feats(yb)
    corr, lag = env_corr(ya, yb)
    n = min(len(ya), len(yb))
    diff = ya[:n] - yb[:n]
    out = {
        "a": {"name": a["name"], "id": a["id"], **fa},
        "b": {"name": b["name"], "id": b["id"], **fb},
        "envCorr": corr, "envLagSec": lag,
        "diffRmsDbfs": round(float(20 * np.log10(np.sqrt(np.mean(diff ** 2)) + 1e-9)), 1),
        "sameLengthSec": round(n / SR, 1),
        "aDurSec": round(len(ya) / SR, 1),
        "bDurSec": round(len(yb) / SR, 1),
    }
    (DATA / "bahun-compare.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")
    print("八重回归/伪：", {k: out[k] for k in ("envCorr", "envLagSec", "diffRmsDbfs", "sameLengthSec")})
    print("完成：pair-compare.json、bahun-compare.json")


if __name__ == "__main__":
    main()
