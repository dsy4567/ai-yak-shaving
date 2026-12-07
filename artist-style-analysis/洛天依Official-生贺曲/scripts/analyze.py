#!/usr/bin/env python3
"""洛天依官方生贺曲 2021–2026 声学特征

产物：data/acoustic.json
- 全曲：BPM（TimingAnlyz 校准值优先）、时长/静音、响度/动态、频谱、HPSS、调性、立体声
- 分段：有 LRC 的按“歌词起点间隔 > 6 s”切分出器乐段；无 LRC 的（珍珠）用 chroma 聚类切 6 段
- 乐句表：有 LRC 的逐句给 时长/字数/字每秒；2024 中文版无 LRC，只给“借用日文版时间轴的段落锚点 + 中文总字速估算”
- 文本：CJK 字数、行数、不重复字、高频词（jieba 若可用）

用法：~/pyvenv/bin/python analyze.py
"""
import json
import re
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import librosa
from scipy.ndimage import uniform_filter1d

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
AUDIO = ROOT / "audio"
SR = 22050
HOP = 512

MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
KEYS = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

CREDIT = re.compile(
    r"(作词|作曲|编曲|制作人|出品|发行|监制|混音|母带|录音|吉他|贝斯|Bass|和声|键盘|鼓|弦乐|钢琴|"
    r"弦乐编写|OP|SP|录音室|统筹|企划|封面|文案|策划|调教|调声|PV|视频|音乐监制|视频监制|版权|翻译|"
    r"Lyricist|Composer|Arrange|Mixing|Mastering|Production|Supervisor|Producer|Publisher|Publishing|Translator)",
    re.I,
)

STOP = set("的 了 是 我 你 在 都 就 也 又 还 而 不 有 和 与 这 那 谁 为 把 被 让 从 到 会 能 要 说 着 过 吧 啊 呀 吗 呢 一个 一次 多少 什么 怎么 这样 那样 我们 你们 他们 自己 因为 所以 如果 已经 还是 只是 可以 没有 就是 不是 一样 时候 现在 未来 过去 心中 心里 世界".split())


def run(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def load_mono(path: Path):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav = tmp.name
    try:
        run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(path), "-map", "0:a:0",
             "-ac", "1", "-ar", str(SR), wav])
        return librosa.load(wav, sr=SR, mono=True)[0]
    finally:
        Path(wav).unlink(missing_ok=True)


def load_stereo(path: Path, sr=44100):
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav = tmp.name
    try:
        run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(path), "-map", "0:a:0",
             "-ac", "2", "-ar", str(sr), wav])
        return librosa.load(wav, sr=sr, mono=False)
    finally:
        Path(wav).unlink(missing_ok=True)


def ffprobe_duration(path: Path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return float(librosa.get_duration(path=str(path)))


def band_ratio(S, freqs, lo, hi):
    mask = (freqs >= lo) & (freqs < hi)
    total = S.sum()
    return float(S[mask].sum() / total) if total > 0 else 0.0


def estimate_key(chroma_mean):
    best = (-2, "?", "?")
    for i in range(12):
        for mode, tpl in (("major", MAJOR), ("minor", MINOR)):
            r = np.corrcoef(chroma_mean, np.roll(tpl, i))[0, 1]
            if r > best[0]:
                best = (r, KEYS[i], mode)
    return best[1], best[2], round(float(best[0]), 3)


def is_credit(text):
    if CREDIT.search(text) or "版权声明" in text:
        return True
    # 形如「笛萧 : 某某」的短署名行
    return bool(re.match(r"^[^，。！？；\s]{1,14}\s*[:：]", text))


def parse_lrc(lrc):
    rows = []
    for line in (lrc or "").splitlines():
        m = re.match(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)", line)
        if not m:
            continue
        t = int(m.group(1)) * 60 + float(m.group(2))
        text = m.group(3).strip()
        if not text or is_credit(text):
            continue
        rows.append((t, text))
    rows.sort()
    return rows


def cjk_count(text):
    return len(re.findall(r"[\u4e00-\u9fff]", text))


def phrase_rows(rows, total_dur):
    out = []
    for i, (t, text) in enumerate(rows):
        if i + 1 < len(rows):
            end = rows[i + 1][0]
            note = ""
        else:
            end = min(total_dur, t + 8.0)
            note = "末句，结束时间按 +8s 估"
        gap = end - t
        chars = cjk_count(text) + len(re.findall(r"[A-Za-z]+", text))
        cps = None
        if gap > 0.2:
            if gap > 8.0:
                note = (note + "；" if note else "") + "后接器乐段，字速不可比"
            else:
                cps = round(chars / gap, 2)
        out.append({
            "start": round(t, 2), "end": round(end, 2), "durSec": round(gap, 2),
            "chars": chars, "charsPerSec": cps,
            "text": text, "note": note,
        })
    return out


def lrc_sections(rows, total_dur, gap_threshold=6.0, min_len=12.0):
    """按歌词起点间隔切段；间隔中点作为器乐段边界。"""
    if not rows:
        return []
    starts = [t for t, _ in rows]
    bounds = [0.0]
    for a, b in zip(starts, starts[1:]):
        if b - a > gap_threshold:
            bounds.append((a + b) / 2)
    bounds.append(total_dur)
    # 合并过短段
    merged = [bounds[0]]
    for x in bounds[1:]:
        if x - merged[-1] < min_len and x != bounds[-1]:
            continue
        merged.append(x)
    if len(merged) < 2:
        merged = [0.0, total_dur]
    return [(merged[i], merged[i + 1]) for i in range(len(merged) - 1)]


def energy_sections(y, total_dur, k=6):
    """无 LRC 时：chroma 聚类切段。"""
    chroma = librosa.feature.chroma_cqt(y=y, sr=SR)
    try:
        bounds = librosa.segment.agglomerative(chroma, k=k)
        times = librosa.frames_to_time(bounds, sr=SR)
        times = sorted(set([0.0] + [float(t) for t in times if 0 < t < total_dur] + [total_dur]))
        segs = [(times[i], times[i + 1]) for i in range(len(times) - 1)]
        segs = [(a, b) for a, b in segs if b - a > 8]
        return segs or [(0.0, total_dur)]
    except Exception:
        return [(0.0, total_dur)]


def section_stats(name, t0, t1, rms, global_ref, S, freqs, centroid, mid, side, sr_s):
    i0, i1 = int(t0 * SR / HOP), int(t1 * SR / HOP)
    i0, i1 = max(0, i0), min(len(rms), i1)
    if i1 <= i0:
        return None
    seg_db = librosa.amplitude_to_db(rms[i0:i1] + 1e-9, ref=global_ref)
    seg_S = S[:, i0:i1]
    m0, m1 = int(t0 * sr_s), min(len(mid), int(t1 * sr_s))
    mid_e = float(np.sum(mid[m0:m1] ** 2))
    side_e = float(np.sum(side[m0:m1] ** 2))
    return {
        "name": name, "start": round(t0, 2), "end": round(t1, 2),
        "durSec": round(t1 - t0, 1),
        "rmsDbMean": round(float(seg_db.mean()), 1),
        "rmsDbP95": round(float(np.percentile(seg_db, 95)), 1),
        "centroidHz": round(float(centroid[i0:i1].mean()), 0),
        "lowRatio": round(band_ratio(seg_S, freqs, 20, 250), 3),
        "midRatio": round(band_ratio(seg_S, freqs, 250, 4000), 3),
        "highRatio": round(band_ratio(seg_S, freqs, 4000, SR / 2), 3),
        "sideToMidDb": round(float(10 * np.log10((side_e + 1e-9) / (mid_e + 1e-9))), 1),
    }


def text_stats(lyrics):
    lines = [l.strip() for l in (lyrics or "").splitlines() if l.strip()]
    body = "\n".join(lines)
    chars = cjk_count(body)
    words = []
    try:
        import jieba
        for w in jieba.cut(body):
            w = w.strip()
            if len(w) >= 2 and re.fullmatch(r"[\u4e00-\u9fff]+", w) and w not in STOP:
                words.append(w)
    except Exception:
        for i in range(len(body) - 1):
            bg = body[i:i + 2]
            if re.fullmatch(r"[\u4e00-\u9fff]{2}", bg) and bg not in STOP:
                words.append(bg)
    freq = {}
    for w in words:
        freq[w] = freq.get(w, 0) + 1
    top = sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))[:25]
    return {
        "lines": len(lines),
        "cjkChars": chars,
        "uniqueCjk": len(set(re.findall(r"[\u4e00-\u9fff]", body))),
        "avgCharsPerLine": round(chars / len(lines), 1) if lines else 0,
        "topWords": [{"w": w, "n": n} for w, n in top],
    }


def main():
    series = json.loads((DATA / "series.json").read_text("utf8"))["songs"]
    bpm_map = {x["year"]: x for x in json.loads((DATA / "bpm-timinganlyz.json").read_text("utf8"))["songs"]}

    out = []
    for rec in series:
        year = rec["year"]
        path = ROOT / rec["audioFile"]
        print(f"\n>>> {year} {rec['name']}  ({rec.get('audioFormat')})", flush=True)

        file_dur = ffprobe_duration(path)
        y = load_mono(path)
        yt, idx = librosa.effects.trim(y, top_db=30)
        dur = float(librosa.get_duration(y=yt, sr=SR))
        lead_silence = float(idx[0] / SR)
        tail_silence = float(max(0.0, file_dur - idx[1] / SR))

        onset_env = librosa.onset.onset_strength(y=yt, sr=SR)
        tempo_lib = float(librosa.feature.tempo(onset_envelope=onset_env, sr=SR)[0])
        onset_times = librosa.frames_to_time(
            librosa.onset.onset_detect(onset_envelope=onset_env, sr=SR), sr=SR)
        onset_rate = float(len(onset_times) / dur * 60) if dur > 0 else 0.0
        ioi_std = float(np.std(np.diff(onset_times))) if len(onset_times) > 2 else 0.0

        rms = librosa.feature.rms(y=yt, hop_length=HOP)[0]
        rms_db = librosa.amplitude_to_db(rms, ref=np.max)
        global_ref = float(np.max(rms))
        dyn_range = float(np.percentile(rms_db, 95) - np.percentile(rms_db, 5))

        S = np.abs(librosa.stft(yt, n_fft=2048, hop_length=HOP))
        freqs = librosa.fft_frequencies(sr=SR, n_fft=2048)
        centroid = librosa.feature.spectral_centroid(S=S, sr=SR)[0]
        rolloff = librosa.feature.spectral_rolloff(S=S, sr=SR, roll_percent=0.85)[0]
        flatness = librosa.feature.spectral_flatness(S=S)[0]
        bandwidth = librosa.feature.spectral_bandwidth(S=S, sr=SR)[0]
        zcr = librosa.feature.zero_crossing_rate(yt, hop_length=HOP)[0]

        y_h, y_p = librosa.effects.hpss(yt)
        harm_ratio = float(np.sum(y_h ** 2) / (np.sum(y_h ** 2) + np.sum(y_p ** 2) + 1e-9))

        chroma = librosa.feature.chroma_cqt(y=yt, sr=SR)
        key, mode, key_conf = estimate_key(chroma.mean(axis=1))

        ys, sr_s = load_stereo(path)
        mid = (ys[0] + ys[1]) / 2
        side = (ys[0] - ys[1]) / 2
        stereo_db = float(10 * np.log10((np.sum(side ** 2) + 1e-9) / (np.sum(mid ** 2) + 1e-9)))

        # ---- 段落 ----
        lrc_rows = parse_lrc(rec.get("lyricsRawLrc"))
        is_estimated = False
        if year == 2024:
            lrc_rows = parse_lrc(rec.get("lyricsAnchorRawLrc"))
            is_estimated = True
        if lrc_rows:
            segs = lrc_sections(lrc_rows, file_dur)
            seg_note = "按歌词起点间隔 >6s 切分器乐段" + ("（借用日文版时间轴，中文版同编曲）" if is_estimated else "")
        else:
            segs = energy_sections(yt, file_dur)
            seg_note = "无 LRC，chroma 聚类切 6 段（仅作能量对比，非曲式划分）"
        sec_rows = []
        for i, (a, b) in enumerate(segs):
            st = section_stats(f"段{i + 1}", a, b, rms, global_ref, S, freqs, centroid, mid, side, sr_s)
            if st:
                sec_rows.append(st)

        # ---- 乐句 ----
        phrases = phrase_rows(lrc_rows, file_dur) if (lrc_rows and year != 2024) else []
        vocal_span = None
        chars_per_sec_est = None
        if year == 2024:
            if lrc_rows:
                vocal_span = round(lrc_rows[-1][0] + 5.0 - lrc_rows[0][0], 1)
                chars = cjk_count(rec["lyrics"]) + len(re.findall(r"[A-Za-z]+", rec["lyrics"]))
                chars_per_sec_est = round(chars / vocal_span, 2) if vocal_span else None

        bpm_info = bpm_map.get(year, {})
        bpm = bpm_info.get("bpm")

        row = {
            "year": year,
            "name": rec["name"],
            "album": rec["album"],
            "audioFormat": rec.get("audioFormat"),
            "fileDurationSec": round(file_dur, 2),
            "duration": {
                "trimmedSec": round(dur, 1),
                "leadSilenceSec": round(lead_silence, 3),
                "tailSilenceSec": round(tail_silence, 3),
            },
            "tempo": {
                "bpm": bpm,
                "bpmLibrosa": round(tempo_lib, 1),
                "offsetMs": bpm_info.get("offsetMs"),
                "barSecAtBpm": round(4 * 60 / bpm, 2) if bpm else None,
            },
            "rhythm": {
                "onsetRatePerMin": round(onset_rate, 1),
                "onsetIntervalStd": round(ioi_std, 3),
            },
            "loudness": {
                "rmsDbMean": round(float(np.mean(rms_db)), 1),
                "dynamicRangeDb": round(dyn_range, 1),
                "loudFrameRatio": round(float(np.mean(rms_db > -12)), 3),
            },
            "spectrum": {
                "centroidHz": round(float(np.mean(centroid)), 0),
                "rolloffHz": round(float(np.mean(rolloff)), 0),
                "flatness": round(float(np.mean(flatness)), 4),
                "bandwidthHz": round(float(np.mean(bandwidth)), 0),
                "zcr": round(float(np.mean(zcr)), 4),
                "lowRatio": round(band_ratio(S, freqs, 20, 250), 3),
                "midRatio": round(band_ratio(S, freqs, 250, 4000), 3),
                "highRatio": round(band_ratio(S, freqs, 4000, SR / 2), 3),
                "vocalBandRatio": round(band_ratio(S, freqs, 300, 3400), 3),
                "harmonicRatio": round(harm_ratio, 3),
            },
            "stereo": {"sideToMidDb": round(stereo_db, 1)},
            "key": {"key": f"{key} {mode}", "corr": key_conf},
            "chromaMean": [round(float(x), 4) for x in chroma.mean(axis=1)],
            "sectionsNote": seg_note,
            "sections": sec_rows,
            "phrases": phrases,
            "vocalSpanSec": vocal_span,
            "charsPerSecEstimated": chars_per_sec_est,
            "text": text_stats(rec.get("lyrics")),
        }
        out.append(row)
        print(f"    BPM {bpm} | 时长 {file_dur:.1f}s | 段落 {len(sec_rows)} | 乐句 {len(phrases)} | "
              f"字速 {chars_per_sec_est or (round(np.mean([p['charsPerSec'] for p in phrases if p['charsPerSec']]), 2) if phrases else 'n/a')}",
              flush=True)

    # 调性轮廓余弦相似度（12 维 chroma 均值）
    names = [f"{s['year']} {s['name']}" for s in out]
    vecs = [np.array(s["chromaMean"]) for s in out]
    sim = []
    for i in range(len(out)):
        for j in range(i + 1, len(out)):
            c = float(np.dot(vecs[i], vecs[j]) / (np.linalg.norm(vecs[i]) * np.linalg.norm(vecs[j])))
            sim.append({"a": names[i], "b": names[j], "cosine": round(c, 3)})

    (DATA / "acoustic.json").write_text(
        json.dumps({"generatedAt": "2026-12-07", "songs": out, "chromaSimilarity": sim},
                   ensure_ascii=False, indent=2), "utf8")
    print("\n写出 data/acoustic.json")


if __name__ == "__main__":
    main()
