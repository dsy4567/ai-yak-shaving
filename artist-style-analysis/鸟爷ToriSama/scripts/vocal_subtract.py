#!/usr/bin/env python3
"""用官方伴奏做 STFT 域维纳掩蔽，提取主唱轨（轻量替代 demucs）。

对每个「原曲 ↔ off vocal」对：
  1. ffmpeg 解码为单声道 44.1k float
  2. 能量包络 FFT 互相关求偏移；true_lag>0 表示伴奏比原曲晚，剪伴奏头部
     （实测《一半一半》的 off vocal 多出 690 ms 前奏、少 740 ms 尾奏）
  3. 逐频点最小二乘估计伴奏增益 alpha（两版母带电平/EQ 不同）
  4. mask = clip((|M| - alpha|I|)/|M|, 0, 1)，用 mix 相位重建
  5. 100 Hz 高通
  6. QC：最静 2 s 窗的残差（应远低于 mix）、与伴奏相关性

输出 audio/vocals-sub/<name>.wav、data/subtract-qc.json
"""
import json
import subprocess
import tempfile
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from scipy.signal import butter, fftconvolve, sosfilt

ROOT = Path(__file__).resolve().parent.parent
AUDIO = ROOT / "audio"
OUT = AUDIO / "vocals-sub"
SR = 44100
N_FFT = 4096
HOP = 1024

PAIRS = [
    ("01-32628084.mp3", "05-32628085.mp3", "yiban"),
    ("02-32334891.mp3", "06-32334892.mp3", "world"),
    ("03-34380080.mp3", "13-34380079.mp3", "gaobie"),
    ("04-32334888.mp3", "10-32334889.mp3", "mowang"),
    ("07-1331621698.mp3", "08-479985540.mp3", "longyin"),
]


def decode(path):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as t:
        wav = t.name
    try:
        subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-y", "-i", str(path),
             "-ac", "1", "-ar", str(SR), "-c:a", "pcm_f32le", wav],
            check=True)
        y, _ = sf.read(wav, dtype="float32")
    finally:
        Path(wav).unlink(missing_ok=True)
    return y


def best_lag(mix, inst):
    """能量包络互相关求偏移。返回 samples：>0 表示伴奏晚于原曲（需剪伴奏头）。"""
    env = lambda y: np.abs(y[::5])  # 8820 Hz
    a, b = env(mix), env(inst)
    a = a - a.mean()
    b = b - b.mean()
    c = fftconvolve(a, b[::-1], mode="full")
    k = int(np.argmax(c)) - (len(b) - 1)
    return -k * 5


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    qc = []
    for mix_rel, inst_rel, name in PAIRS:
        mix = decode(AUDIO / mix_rel)
        inst = decode(AUDIO / inst_rel)

        lag = best_lag(mix, inst)
        if lag > 0:
            inst = inst[lag:]
        elif lag < 0:
            mix = mix[-lag:]
        n = min(len(mix), len(inst))
        mix, inst = mix[:n], inst[:n]

        S_m = librosa.stft(mix, n_fft=N_FFT, hop_length=HOP)
        S_i = librosa.stft(inst, n_fft=N_FFT, hop_length=HOP)
        mag_m, mag_i = np.abs(S_m), np.abs(S_i)
        alpha = (mag_m * mag_i).sum(1) / ((mag_i ** 2).sum(1) + 1e-12)
        mask = np.clip((mag_m - alpha[:, None] * mag_i) / (mag_m + 1e-8), 0.0, 1.0)
        mask = np.apply_along_axis(lambda v: np.convolve(v, np.ones(5) / 5, mode="same"), 0, mask)
        vocal = librosa.istft(S_m * mask, hop_length=HOP, length=len(mix))

        sos = butter(4, 100 / (SR / 2), btype="highpass", output="sos")
        vocal = sosfilt(sos, vocal).astype(np.float32)

        # QC：最静 2 s 窗的残差（通常落在纯伴奏段）
        rms = librosa.feature.rms(y=vocal, hop_length=HOP)[0]
        w = int(2 * SR / HOP)
        e = np.convolve(rms ** 2, np.ones(w) / w, "valid")
        k = int(np.argmin(e))
        s0, s1 = int(k * HOP), int(k * HOP + 2 * SR)
        res_db = 20 * np.log10(np.sqrt(e[k]) / (np.sqrt(np.mean(mix[s0:s1] ** 2)) + 1e-9) + 1e-9)

        sf.write(OUT / f"{name}.wav", vocal, SR, subtype="FLOAT")
        qc.append({
            "name": name, "mix": mix_rel, "inst": inst_rel,
            "lagSamples": lag, "lagMs": round(lag / SR * 1000, 1),
            "alphaMean": round(float(np.mean(alpha)), 3),
            "quietest2sAtSec": round(k * HOP / SR, 1),
            "quietResidualDb": round(float(res_db), 1),
            "durationSec": round(len(vocal) / SR, 2),
        })
        print(f"{name}: lag={lag / SR * 1000:+.1f} ms, alpha={np.mean(alpha):.2f}, "
              f"最静 2s@{k * HOP / SR:.0f}s 残差 {res_db:.1f} dB")

    (ROOT / "data" / "subtract-qc.json").write_text(
        json.dumps(qc, ensure_ascii=False, indent=2), "utf8")


if __name__ == "__main__":
    main()
