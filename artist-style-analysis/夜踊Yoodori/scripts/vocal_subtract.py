#!/usr/bin/env python3
"""用官方伴奏做「频谱维纳掩蔽」提取人声轨（轻量替代 demucs）。
mix - inst 的时域相减在母带略有差异时会留下宽带残差；改成 STFT 域按频点估计
掩蔽 mask = (|M| - α|I|)/|M|，用 mix 相位重建，再 100 Hz 高通。
输出 audio/vocals-sub/<name>.wav 与 data/subtract-qc.json。
"""
import json
import subprocess
import tempfile
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
AUDIO = ROOT / "audio"
OUT = AUDIO / "vocals-sub"
SR = 44100
N_FFT = 4096
HOP = 1024

PAIRS = [
    ("01-3316997112.mp3", "inst/gun-inst.mp3", (2.0, 19.0), "gun"),
    ("02-3376047489.mp3", "inst/liar-inst.mp3", (17.0, 28.5), "liar"),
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


def align(mix, inst, lo=5, hi=60):
    a = np.abs(mix[lo * SR:hi * SR])
    b = np.abs(inst[lo * SR:hi * SR])
    step = 64
    a, b = a[::step], b[::step]
    n = min(len(a), len(b))
    a, b = a[:n] - a[:n].mean(), b[:n] - b[:n].mean()
    corr = np.correlate(a, b, mode="full")
    return int((np.argmax(corr) - (n - 1)) * step)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    qc = []
    for mix_rel, inst_rel, quiet, name in PAIRS:
        mix = decode(AUDIO / mix_rel)
        inst = decode(AUDIO / inst_rel)
        n = min(len(mix), len(inst))
        mix, inst = mix[:n], inst[:n]

        lag = align(mix, inst)
        if lag > 0:
            inst = np.concatenate([np.zeros(lag, dtype=np.float32), inst[:-lag]])
        elif lag < 0:
            mix = np.concatenate([np.zeros(-lag, dtype=np.float32), mix[:lag]])
            n = min(len(mix), len(inst))
            mix, inst = mix[:n], inst[:n]

        a, b = int(quiet[0] * SR), int(quiet[1] * SR)
        S_m = librosa.stft(mix, n_fft=N_FFT, hop_length=HOP)
        S_i = librosa.stft(inst, n_fft=N_FFT, hop_length=HOP)
        mag_m, mag_i = np.abs(S_m), np.abs(S_i)
        alpha = float(np.sum(mag_m[:, a // HOP:b // HOP] * mag_i[:, a // HOP:b // HOP]) /
                      np.sum(mag_i[:, a // HOP:b // HOP] ** 2))
        mask = np.clip((mag_m - alpha * mag_i) / (mag_m + 1e-8), 0.08, 1.0)
        # 频率方向轻度平滑，抑制音乐噪声
        mask = np.apply_along_axis(lambda v: np.convolve(v, np.ones(5) / 5, mode="same"), 0, mask)
        vocal = librosa.istft(S_m * mask, hop_length=HOP, length=len(mix))

        # 100 Hz 高通，去掉低频残留
        from scipy.signal import butter, sosfilt
        sos = butter(4, 100 / (SR / 2), btype="highpass", output="sos")
        vocal = sosfilt(sos, vocal).astype(np.float32)

        # QC
        resid_q = vocal[a:b]
        mix_q = mix[a:b]
        quiet_db = 20 * np.log10(np.sqrt(np.mean(resid_q ** 2)) / np.sqrt(np.mean(mix_q ** 2)) + 1e-9)
        corr = float(np.corrcoef(vocal[60 * SR:86 * SR], inst[60 * SR:86 * SR])[0, 1]) if name == "gun" else \
               float(np.corrcoef(vocal[59 * SR:83 * SR], inst[59 * SR:83 * SR])[0, 1])

        sf.write(OUT / f"{name}.wav", vocal, SR, subtype="FLOAT")
        qc.append({
            "name": name, "lagSamples": lag, "gainAlpha": round(alpha, 4),
            "quietResidualDb": round(float(quiet_db), 1),
            "residualInstCorr": round(corr, 3),
            "durationSec": round(len(vocal) / SR, 2),
        })
        print(f"{name}: lag={lag}, alpha={alpha:.3f}, 静音段残差 {quiet_db:.1f} dB, "
              f"与伴奏相关 {corr:.3f}")

    (ROOT / "data" / "subtract-qc.json").write_text(json.dumps(qc, ensure_ascii=False, indent=2), "utf8")


if __name__ == "__main__":
    main()
