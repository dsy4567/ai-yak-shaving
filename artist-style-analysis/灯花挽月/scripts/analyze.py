#!/usr/bin/env python3
"""《灯花挽月》声学分析：essentia + librosa 双引擎，含 BPM 倍频校准与结构分割。

用法: ~/pyvenv/bin/python scripts/analyze.py
输出: data/acoustic.json
"""
import json
import os
import re
import subprocess
import sys

import numpy as np
import librosa
import essentia.standard as es
from scipy.signal import find_peaks

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
SONG = json.load(open(os.path.join(DATA, "song.json")))
MP3 = os.path.join(ROOT, SONG["audioFile"])

WAV_FULL = "/tmp/lhw_full_44k_stereo.wav"
WAV_22K = "/tmp/lhw_22k_mono.wav"


def sh(cmd):
    return subprocess.run(cmd, capture_output=True, text=True).stderr


def decode():
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", MP3, "-ac", "2", "-ar", "44100",
                    "-c:a", "pcm_s16le", WAV_FULL], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", MP3, "-ac", "1", "-ar", "22050",
                    "-c:a", "pcm_s16le", WAV_22K], check=True)


def stats(x):
    x = np.asarray(x, dtype=float)
    if x.size == 0:
        return {}
    return {
        "mean": float(np.mean(x)), "std": float(np.std(x)),
        "median": float(np.median(x)), "min": float(np.min(x)),
        "max": float(np.max(x))
    }


def f32(x):
    return np.ascontiguousarray(np.asarray(x, dtype=np.float32))


def main():
    decode()
    y_st, sr = librosa.load(WAV_FULL, sr=44100, mono=False)
    if y_st.ndim == 1:
        y_st = np.vstack([y_st, y_st])
    y44 = librosa.to_mono(y_st)
    y22, _ = librosa.load(WAV_22K, sr=22050, mono=True)
    y44_f = f32(y44)
    out = {"file": SONG["audioFile"], "durationSec": float(len(y22) / 22050),
           "sampleRateFull": 44100, "channels": int(y_st.shape[0])}

    # ---------- 1. 响度 (EBU R128) ----------
    try:
        m, s, integ, lra = es.LoudnessEBUR128(sampleRate=44100)(f32(y_st.T))
        out["loudness_ebur128"] = {
            "integratedLUFS": float(integ), "loudnessRangeLU": float(lra),
            "shortTermMax": float(np.max(s)), "shortTermMedian": float(np.median(s))
        }
    except Exception as e:
        out["loudness_ebur128"] = {"error": str(e)}
    # ffmpeg 交叉验证（含 true peak），只解析 Summary 段
    log = sh(["ffmpeg", "-nostats", "-i", MP3, "-filter_complex", "ebur128=peak=true", "-f", "null", "-"])
    summary = log[log.rfind("Summary:"):] if "Summary:" in log else ""
    out["loudness_ffmpeg_summary"] = [l.strip() for l in summary.splitlines() if ":" in l][:8]
    m_tp = re.search(r"Peak:\s*(-?[\d.]+)\s*dBFS", summary)
    m_i = re.search(r"\bI:\s*(-?[\d.]+)\s*LUFS", summary)
    m_lra = re.search(r"LRA:\s*(-?[\d.]+)\s*LU", summary)
    out["loudness_ffmpeg"] = {
        "truePeakDBFS": float(m_tp.group(1)) if m_tp else None,
        "integratedLUFS": float(m_i.group(1)) if m_i else None,
        "lraLU": float(m_lra.group(1)) if m_lra else None
    }

    # ---------- 2. 调性 ----------
    keys = {}
    for prof in ["edma", "bgate", "krumhansl"]:
        try:
            k, sc, st = es.KeyExtractor(profileType=prof)(y44_f)
            keys["essentia_" + prof] = {"key": k, "scale": sc, "strength": float(st)}
        except Exception as e:
            keys["essentia_" + prof] = {"error": str(e)}
    try:
        tf = float(librosa.estimate_tuning(y=y44, sr=44100))
        keys["tuningSemitoneOffset"] = tf
        keys["tuningCents"] = float(tf * 100)
    except Exception as e:
        keys["tuningSemitoneOffset"] = None
        keys["tuningCents"] = None

    chroma = librosa.feature.chroma_cqt(y=y22, sr=22050)
    chroma_mean = chroma.mean(axis=1)
    MAJ = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
    MIN = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
    names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    best = None
    for i in range(12):
        for tpl, sc in [(MAJ, "major"), (MIN, "minor")]:
            r = float(np.corrcoef(chroma_mean, np.roll(tpl, i))[0, 1])
            if best is None or r > best[0]:
                best = (r, names[i], sc)
    keys["librosa_krumhansl"] = {"key": best[1], "scale": best[2], "corr": best[0]}
    keys["chromaMean"] = {names[i]: float(chroma_mean[i]) for i in np.argsort(-chroma_mean)}
    out["key"] = keys

    # ---------- 3. BPM 多估计器 + 倍频消歧 ----------
    hop = 512
    onset_env = librosa.onset.onset_strength(y=y22, sr=22050, hop_length=hop, aggregate=np.median)
    t_env = librosa.frames_to_time(np.arange(len(onset_env)), sr=22050, hop_length=hop)
    est = {}
    try:
        b, beats_mf, conf, bpm_ints, intervals = es.RhythmExtractor2013(method="multifeature")(y44_f)
        est["essentia_multifeature"] = {"bpm": float(b), "confidence": float(conf),
                                        "beats": int(len(beats_mf)),
                                        "ibiMedian": float(np.median(np.diff(beats_mf)))}
    except Exception as e:
        est["essentia_multifeature"] = {"error": str(e)}
    try:
        b, beats_deg, conf, _, _ = es.RhythmExtractor2013(method="degara")(y44_f)
        est["essentia_degara"] = {"bpm": float(b), "confidence": float(conf), "beats": int(len(beats_deg))}
    except Exception as e:
        est["essentia_degara"] = {"error": str(e)}
    try:
        est["essentia_percival"] = {"bpm": float(es.PercivalBpmEstimator()(y44_f))}
    except Exception as e:
        est["essentia_percival"] = {"error": str(e)}
    try:
        t_arr = librosa.feature.tempo(onset_envelope=onset_env, sr=22050, hop_length=hop, aggregate=None)
        est["librosa_tempo"] = {"bpm": float(np.median(t_arr))}
        bpm_bt, beats_bt = librosa.beat.beat_track(onset_envelope=onset_env, sr=22050,
                                                   hop_length=hop, units="time", trim=False)
        est["librosa_beattrack"] = {"bpm": float(np.atleast_1d(bpm_bt)[0]),
                                    "ibiMedian": float(np.median(np.diff(beats_bt)))}
        beats_time = beats_bt
    except Exception as e:
        est["librosa_beattrack"] = {"error": str(e)}
        beats_time = np.array([])

    # 网格拟合：候选 BPM 若有相位对齐的起音能量则得分高
    def grid_fit(bpm):
        period = 60.0 / bpm
        best_score, best_phase = -1, 0
        for phase in np.arange(0, period, period / 32):
            ts = np.arange(phase, t_env[-1], period)
            idx = np.searchsorted(t_env, ts)
            idx = idx[idx < len(onset_env)]
            if len(idx) < 8:
                continue
            v = onset_env[idx].mean()
            if v > best_score:
                best_score, best_phase = v, phase
        return float(best_score / (onset_env.mean() + 1e-9)), float(best_phase)

    base = [v["bpm"] for v in est.values() if isinstance(v.get("bpm"), (int, float))]
    vote = _octave_vote(base)
    cands = set()
    for b in base:
        for m in [1.0, 0.5, 2.0, 2/3, 1.5]:
            x = b * m
            if 45 <= x <= 230:
                cands.add(round(x, 1))
    scored = []
    for c in sorted(cands):
        gf, ph = grid_fit(c)
        scored.append({"bpm": c, "gridFit": gf, "phaseSec": ph})
    scored.sort(key=lambda x: -x["gridFit"])
    # 只在众数倍频族 {0.5,1,2} 内用网格拟合选倍频，避免 2/3 之类的记谱伪影
    mode = vote.get("mode")
    family = [s for s in scored if mode and any(abs(s["bpm"] - mode * m) / (mode * m) < 0.03
                                                for m in (0.5, 1, 2))]
    chosen = family[0] if family else (scored[0] if scored else None)
    out["tempo"] = {"estimators": est, "candidates": scored[:10],
                    "chosenBPM": chosen["bpm"] if chosen else None,
                    "octaveConsistency": vote}

    # ---------- 4. 频谱 / 音色 / 立体声 ----------
    cent22 = librosa.feature.spectral_centroid(y=y22, sr=22050)[0]
    cent44 = librosa.feature.spectral_centroid(y=y44, sr=44100)[0]
    S44 = np.abs(librosa.stft(y44, n_fft=4096, hop_length=1024))
    freqs = librosa.fft_frequencies(sr=44100, n_fft=4096)
    spec_mean = S44.mean(axis=1) ** 2
    total = spec_mean.sum()
    bands = [(0, 250), (250, 500), (500, 1000), (1000, 2000), (2000, 4000),
             (4000, 8000), (8000, 16000), (16000, 22050)]
    out["spectrum"] = {
        "bandEnergyShare": {f"{a}-{b}Hz": float(spec_mean[(freqs >= a) & (freqs < b)].sum() / total)
                            for a, b in bands},
        "centroid22k": stats(cent22), "centroid44k": stats(cent44),
        "centroidDeltaPercent": float((np.mean(cent22) - np.mean(cent44)) / np.mean(cent44) * 100)
    }
    # 谱截止点（-60dB）判定是否 320k 编码
    db = 10 * np.log10(spec_mean / spec_mean.max() + 1e-12)
    cutoff = None
    for i in range(len(freqs) - 1, 0, -1):
        if db[i] > -60:
            cutoff = float(freqs[i])
            break
    out["spectrum"]["cutoffHzMinus60dB"] = cutoff

    mfcc = librosa.feature.mfcc(y=y22, sr=22050, n_mfcc=13)
    contrast = librosa.feature.spectral_contrast(y=y22, sr=22050)
    rms22 = librosa.feature.rms(y=y22)[0]
    zcr = librosa.feature.zero_crossing_rate(y22)[0]
    harm, perc = librosa.effects.hpss(y22)
    out["timbre"] = {
        "mfccMean": [float(x) for x in mfcc.mean(axis=1)],
        "spectralContrastMean": [float(x) for x in contrast.mean(axis=1)],
        "flatnessMean": float(librosa.feature.spectral_flatness(y=y22).mean()),
        "rolloffMean": float(librosa.feature.spectral_rolloff(y=y22, sr=22050).mean()),
        "zcrMean": float(zcr.mean()),
        "rmsDBFS": stats(librosa.amplitude_to_db(rms22 + 1e-9)),
        "crestFactorDB": float(20 * np.log10(np.max(np.abs(y22)) / (np.sqrt(np.mean(y22 ** 2)) + 1e-9))),
        "harmonicEnergyRatio": float(np.sum(harm ** 2) / (np.sum(y22 ** 2) + 1e-9)),
        "percussiveEnergyRatio": float(np.sum(perc ** 2) / (np.sum(y22 ** 2) + 1e-9))
    }
    # 0.5s 时间线上的 dBFS（用于段落动态）
    rms_t = librosa.feature.rms(y=y22, frame_length=11025, hop_length=11025)[0]
    dbfs_t = librosa.amplitude_to_db(rms_t + 1e-9)
    out["loudnessTimeline"] = {"timeSec": [round(float(x), 2) for x in
                                           librosa.frames_to_time(np.arange(len(dbfs_t)), sr=22050, hop_length=11025)],
                               "dbfs": [round(float(x), 1) for x in dbfs_t]}

    # 立体声
    L, R = y_st[0], y_st[1]
    mid, side = (L + R) / 2, (L - R) / 2
    out["stereo"] = {
        "widthRatioSideOverMid": float(np.sqrt(np.mean(side ** 2)) / (np.sqrt(np.mean(mid ** 2)) + 1e-12)),
        "correlation": float(np.corrcoef(L, R)[0, 1])
    }
    out["stereo"]["bandWidth"] = {}
    for a, b in [(0, 500), (500, 2000), (2000, 6000), (6000, 16000)]:
        Lb = librosa.effects.preemphasis if False else None
        def band_rms(x, a=a, b=b):
            S = np.abs(librosa.stft(x, n_fft=4096, hop_length=1024))
            m = (freqs >= a) & (freqs < b)
            return float(np.sqrt(np.mean(S[m] ** 2)))
        out["stereo"]["bandWidth"][f"{a}-{b}Hz"] = float(band_rms(side) / (band_rms(mid) + 1e-12))

    # ---------- 5. 结构分割（Foote novelty） ----------
    beat_frames = librosa.time_to_frames(beats_time, sr=22050, hop_length=hop) if len(beats_time) else \
        librosa.onset.onset_detect(onset_envelope=onset_env, sr=22050, hop_length=hop)
    feat = np.vstack([librosa.util.normalize(chroma, norm=2, axis=0),
                      librosa.util.normalize(mfcc, norm=2, axis=0)])
    feat_b = librosa.util.sync(feat, beat_frames, aggregate=np.median)
    Rm = librosa.segment.recurrence_matrix(feat_b, mode="affinity", sym=True, metric="cosine")
    K = 16
    nov = np.zeros(Rm.shape[0])
    ker = np.ones((2 * K, 2 * K))
    ker[:K, :K] = -1
    ker[K:, K:] = -1
    for i in range(K, len(nov) - K):
        nov[i] = float(np.sum(Rm[i - K:i + K, i - K:i + K] * ker))
    peaks, _ = find_peaks(nov, distance=16, height=np.mean(nov) + 0.7 * np.std(nov))
    bt = librosa.frames_to_time(beat_frames, sr=22050, hop_length=hop)
    n_sync = feat_b.shape[1]
    bounds_idx = [0] + [int(p) for p in peaks] + [n_sync - 1]
    bounds_time = [float(bt[min(i, len(bt) - 1)]) for i in bounds_idx]
    bounds_time[-1] = out["durationSec"]

    def seg_feat(t0, t1):
        m = (t_env >= t0) & (t_env < t1)
        i0 = int(librosa.time_to_frames(t0, sr=22050, hop_length=hop))
        i1 = int(librosa.time_to_frames(t1, sr=22050, hop_length=hop))
        ch = chroma[:, i0:i1].mean(axis=1) if i1 > i0 else chroma.mean(axis=1)
        return {
            "startSec": round(t0, 1), "endSec": round(t1, 1), "durSec": round(t1 - t0, 1),
            "rmsDBFS": float(librosa.amplitude_to_db(np.sqrt(np.mean(rms22[i0:i1] ** 2) + 1e-12))),
            "onsetDensity": float(onset_env[m].mean()) if m.any() else 0.0,
            "centroidHz": float(cent22[i0:i1].mean()) if i1 > i0 else float(cent22.mean()),
            "dominantPC": names[int(np.argmax(ch))],
            "chroma": [float(x) for x in ch]
        }
    segs = [seg_feat(bounds_time[i], bounds_time[i + 1]) for i in range(len(bounds_time) - 1)]
    # 按 chroma 相似度给重复段分组（副歌识别辅助）
    group = []
    for i, s in enumerate(segs):
        g = i
        for j in range(i):
            if np.corrcoef(s["chroma"], segs[j]["chroma"])[0, 1] > 0.93:
                g = segs[j]["group"]
                break
        s["group"] = g
        group.append(g)
    # 组别字母 + 副歌/段落判定
    gmap = {}
    for s in segs:
        if s["group"] not in gmap:
            gmap[s["group"]] = chr(ord("A") + len(gmap))
    rms_med = np.median([s["rmsDBFS"] for s in segs])
    gcount = {g: group.count(g) for g in set(group)}
    for s in segs:
        s["groupLabel"] = gmap[s["group"]]
        tags = []
        if gcount[s["group"]] >= 2 and s["rmsDBFS"] > rms_med:
            tags.append("副歌候选")
        if s["rmsDBFS"] < rms_med - 6:
            tags.append("弱奏段")
        s["tags"] = tags
    out["structure"] = {"noveltyPeaks": [round(float(x), 2) for x in bounds_time[1:-1]],
                        "segments": segs,
                        "form": " ".join(s["groupLabel"] for s in segs)}

    # ---------- 6. 歌词时间线对齐 ----------
    def parse_lrc(raw):
        lines = []
        for line in raw.splitlines():
            stamps = re.findall(r"\[(\d+):(\d+)\.(\d+)\]", line)
            text = re.sub(r"(\[[^\]]*\])+", "", line).strip()
            if not stamps or not text:
                continue
            if re.match(r"^(作词|作曲|编曲|制作|混音|母带|调校|曲绘|映像|吉他|贝斯|和声|录音|出品|发行|策划|文案|PV|音乐|演唱|监制|协力|词|曲)", text):
                continue
            t = int(stamps[0][0]) * 60 + int(stamps[0][1]) + int(stamps[0][2]) / (10 ** len(stamps[0][2]))
            lines.append({"time": round(t, 2), "text": text})
        lines.sort(key=lambda x: x["time"])
        return lines
    lrc = parse_lrc(SONG.get("lyricsRawLrc", ""))
    norm = lambda s: re.sub(r"[^\u4e00-\u9fffA-Za-z0-9]", "", s)
    counts = {}
    for l in lrc:
        counts[norm(l["text"])] = counts.get(norm(l["text"]), 0) + 1
    for l in lrc:
        l["repeat"] = counts[norm(l["text"])]
    for s in out["structure"]["segments"]:
        s["lyricLines"] = [l["text"] for l in lrc if s["startSec"] <= l["time"] < s["endSec"]]
    out["lyrics"] = {"lineCount": len(lrc), "lines": lrc,
                     "repeatedLines": sorted({k: v for k, v in counts.items() if v >= 2 and k}.items(),
                                             key=lambda x: -x[1])[:15]}

    # ---------- 7. 旋律（basic-pitch） ----------
    try:
        if os.environ.get("SKIP_MELODY"):
            raise RuntimeError("skipped by SKIP_MELODY")
        from basic_pitch.inference import predict
        _, _, note_events = predict(MP3)
        notes = [{"start": float(n[0]), "end": float(n[1]), "midi": int(n[2]), "conf": float(n[3])}
                 for n in note_events]
        if notes:
            mids = np.array([n["midi"] for n in notes])
            ivs = np.diff([n["midi"] for n in sorted(notes, key=lambda x: x["start"])])
            voice = mids[(mids >= 48) & (mids <= 84)]
            out["melody"] = {
                "noteCount": len(notes), "notesPerSec": len(notes) / out["durationSec"],
                "midiMedian": float(np.median(mids)), "midiMin": int(mids.min()), "midiMax": int(mids.max()),
                "rangeSemitones": int(mids.max() - mids.min()),
                "voiceRangeP10P90": [int(np.percentile(voice, 10)), int(np.percentile(voice, 90))] if len(voice) else None,
                "voiceMedianMidi": float(np.median(voice)) if len(voice) else None,
                "pitchClassHist": {names[i]: int((mids % 12 == i).sum()) for i in range(12)},
                "intervalAbsMedian": float(np.median(np.abs(ivs))) if len(ivs) else None,
                "notes": notes[:200]
            }
    except Exception as e:
        out["melody"] = {"error": str(e)}

    json.dump(out, open(os.path.join(DATA, "acoustic.json"), "w"), ensure_ascii=False, indent=1)
    print(json.dumps({k: out[k] for k in ["durationSec", "loudness_ebur128", "loudness_ffmpeg", "key", "tempo", "structure", "melody"] if k in out},
                     ensure_ascii=False, indent=1)[:6000])


def _octave_vote(bpms):
    """把各估计器 bpm 归一到 60-180 区间，看是否指向同一倍频族。"""
    fam = []
    for b in bpms:
        while b < 60:
            b *= 2
        while b > 180:
            b /= 2
        fam.append(round(b, 1))
    if not fam:
        return {}
    vals, counts = np.unique(np.round(fam), return_counts=True)
    return {"normalized": fam, "mode": float(vals[np.argmax(counts)]),
            "agreement": float(counts.max() / len(fam))}


if __name__ == "__main__":
    main()
