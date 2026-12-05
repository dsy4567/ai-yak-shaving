"""阶段1-A：两曲节奏 / 结构 / 咬字密度 / 分段混音对比

输入：
  积雪   ../Soda纯白/audio/07-1821065178.mp3
  老街北 ../闹闹丶/audio/04-1299289240.mp3
  BPM / offset 取自两边已有的 data/bpm-timinganlyz.json（TimingAnlyz）
输出：data/rhythm_structure.json

约定：
  * TA 给出 180 BPM，但两首都属「半速感」律动，主口径按 90 BPM（1 拍 0.667s，1 小节 2.667s），
    16 分音符网格 = 0.1667s；拍位直方图以「1 小节 16 格」统计。
  * 段落边界来自原始 LRC 的人声进出点（人工整理），再由能量/起音密度旁证。
  * 段落响度统一用全曲最大帧 RMS 作 ref（见通用流程坑 #13）；曲末数字静音先切掉（坑 #14）。
"""
import json
import re
from pathlib import Path

import librosa
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
PROJ = ROOT.parent

SONGS = {
    "jixue": {
        "name": "积雪",
        "audio": PROJ / "Soda纯白/audio/07-1821065178.mp3",
        "songs_json": PROJ / "Soda纯白/data/songs.json",
        "bpm_json": PROJ / "Soda纯白/data/bpm-timinganlyz.json",
        "key": "G",
        # 段落：名字, 起, 止（秒），来自 LRC 人声进出点
        "sections": [
            ("前奏", 0.0, 21.486),
            ("主歌1", 21.486, 43.690),
            ("主歌2", 43.690, 64.902),
            ("密集段(预副歌)", 64.902, 85.747),
            ("主歌3(再现)", 85.747, 107.690),
            ("副歌", 107.690, 145.307),
            ("间奏", 145.307, 171.011),
            ("桥段", 171.011, 192.431),
            ("尾段", 192.431, 216.4),
        ],
    },
    "laojiebei": {
        "name": "老街北",
        "audio": PROJ / "闹闹丶/audio/04-1299289240.mp3",
        "songs_json": PROJ / "闹闹丶/data/songs.json",
        "bpm_json": PROJ / "闹闹丶/data/bpm-timinganlyz.json",
        "key": "C major",
        "sections": [
            ("前奏", 0.0, 28.63),
            ("主歌1", 28.63, 50.79),
            ("说唱段1", 50.79, 91.94),
            ("主歌2(再现)", 91.94, 115.02),
            ("说唱段2", 115.02, 152.27),
            ("副歌", 152.27, 178.0),
            ("再现+说唱收束", 178.0, 203.5),
            ("尾奏", 203.5, 221.5),
        ],
    },
}

CREDIT = re.compile(r"^(作词|作曲|编曲|制作人|混音|母带|调教|调校|曲绘|视频|PV|文案|歌姬|编曲/伴奏混音)")
LRC_TIME = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
CJK = re.compile(r"[\u4e00-\u9fff]")


def load_meta(path, name):
    obj = json.loads(Path(path).read_text(encoding="utf-8"))
    arr = obj if isinstance(obj, list) else obj.get("songs", [])
    return next(s for s in arr if s.get("name") == name)


def load_bpm(path, name):
    obj = json.loads(Path(path).read_text(encoding="utf-8"))
    arr = obj if isinstance(obj, list) else obj.get("songs", [])
    return next(s for s in arr if s.get("name") == name)


def parse_lrc(raw):
    """返回 [(时间秒, 文本)]，同一时间戳的多行合并为一条（积雪括号旁注同时间戳）"""
    rows = []
    for line in (raw or "").splitlines():
        m = LRC_TIME.search(line)
        if not m:
            continue
        t = int(m.group(1)) * 60 + float(m.group(2))
        text = LRC_TIME.sub("", line).strip()
        if not text or CREDIT.match(text):
            continue
        rows.append((t, text))
    rows.sort(key=lambda x: x[0])
    merged = []
    for t, text in rows:
        if merged and abs(merged[-1][0] - t) < 0.02:
            merged[-1][1] += " / " + text
        else:
            merged.append([t, text])
    return merged


def band_energy(S, freqs, lo, hi):
    e = np.sum(S[(freqs >= lo) & (freqs < hi)] ** 2)
    return float(e)


def analyze(key, cfg):
    meta = load_meta(cfg["songs_json"], cfg["name"])
    bpmrec = load_bpm(cfg["bpm_json"], cfg["name"])
    bpm_ta = float(bpmrec["bpm"])
    bpm = bpm_ta / 2 if bpm_ta > 160 else bpm_ta  # 半速口径
    beat = 60.0 / bpm
    bar = beat * 4
    sixteenth = beat / 4

    y_st, sr = librosa.load(cfg["audio"], sr=22050, mono=False)
    if y_st.ndim == 1:
        y_st = np.stack([y_st, y_st])
    L, R = y_st[0], y_st[1]
    y = (L + R) / 2
    side = (L - R) / 2

    hop = 512
    S = np.abs(librosa.stft(y, n_fft=2048, hop_length=hop))
    freqs = librosa.fft_frequencies(sr=sr, n_fft=2048)
    times = librosa.frames_to_time(np.arange(S.shape[1]), sr=sr, hop_length=hop)

    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    db = librosa.amplitude_to_db(rms + 1e-9, ref=np.max)
    # 曲末数字静音：最后一个 db > -50 的帧
    voiced = np.where(db > -50)[0]
    last_voiced_t = float(times[voiced[-1]]) if len(voiced) else float(times[-1])

    onset_env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop)
    onsets = librosa.onset.onset_detect(onset_envelope=onset_env, sr=sr, hop_length=hop, units="time", backtrack=False)

    # 低频 / 中高频起音（鼓组代理）
    S_low = S[freqs < 150]
    S_mid = S[(freqs >= 150) & (freqs < 2500)]
    env_low = librosa.onset.onset_strength(S=librosa.amplitude_to_db(S_low, ref=np.max), sr=sr, hop_length=hop)
    env_mid = librosa.onset.onset_strength(S=librosa.amplitude_to_db(S_mid, ref=np.max), sr=sr, hop_length=hop)
    on_low = librosa.onset.onset_detect(onset_envelope=env_low, sr=sr, hop_length=hop, units="time")
    on_mid = librosa.onset.onset_detect(onset_envelope=env_mid, sr=sr, hop_length=hop, units="time")

    # 网格相位：在 [0, sixteenth) 内搜索，使 onset 落在格点上的强度和最大
    best_phase, best_score = 0.0, -1
    for ph in np.arange(0, sixteenth, 0.005):
        pos = (onsets - ph) / sixteenth
        frac = np.abs(pos - np.round(pos))
        score = float(np.sum(1 - frac / 0.5))
        if score > best_score:
            best_score, best_phase = score, float(ph)

    # 拍位直方图（1 小节 16 格）
    def slot_hist(ts):
        h = np.zeros(16)
        for t in ts:
            if t < 0 or t > last_voiced_t:
                continue
            s = int(np.floor(((t - best_phase) / sixteenth) % 16))
            h[s] += 1
        return h

    hist_all = slot_hist(onsets)
    hist_low = slot_hist(on_low)
    hist_mid = slot_hist(on_mid)

    # 侧声道 / 中置能量比（宽度）
    side_rms = librosa.feature.rms(y=side, hop_length=hop)[0]
    mid_rms = librosa.feature.rms(y=y, hop_length=hop)[0]

    def section_stats(a, b):
        m = (times >= a) & (times < b)
        if not m.any():
            return None
        seg_db = db[m]
        e = np.sum(S[:, m] ** 2, axis=0)
        tot = float(e.sum()) + 1e-9
        n_on = int(np.sum((onsets >= a) & (onsets < b)))
        n_low = int(np.sum((on_low >= a) & (on_low < b)))
        n_mid = int(np.sum((on_mid >= a) & (on_mid < b)))
        dur = b - a
        return {
            "start": round(a, 2),
            "end": round(b, 2),
            "durSec": round(dur, 2),
            "bars": round(dur / bar, 2),
            "rmsDb": round(float(np.mean(seg_db)), 2),
            "peakDb": round(float(np.max(seg_db)), 2),
            "centroidHz": round(float(np.mean(librosa.feature.spectral_centroid(S=S[:, m], sr=sr)[0])), 0),
            "lowRatio": round(band_energy(S[:, m], freqs, 0, 250) / tot, 3),
            "midRatio": round(band_energy(S[:, m], freqs, 250, 4000) / tot, 3),
            "highRatio": round(band_energy(S[:, m], freqs, 4000, 22050) / tot, 3),
            "onsetPerBar": round(n_on / (dur / bar), 2),
            "lowOnsetPerBar": round(n_low / (dur / bar), 2),
            "midOnsetPerBar": round(n_mid / (dur / bar), 2),
            "sideToMid": round(float(np.mean(side_rms[m]) / (np.mean(mid_rms[m]) + 1e-9)), 3),
            "onsetSlotHist": [int(x) for x in slot_hist(onsets[(onsets >= a) & (onsets < b)])],
        }

    sections = []
    for name, a, b in cfg["sections"]:
        st = section_stats(a, b)
        if st:
            st["name"] = name
            sections.append(st)

    # 咬字密度
    lrc = parse_lrc(meta.get("lyricsRawLrc", ""))
    lines = []
    for i, (t, text) in enumerate(lrc):
        nxt = lrc[i + 1][0] if i + 1 < len(lrc) else last_voiced_t
        dur = max(nxt - t, 0.2)
        n = len(CJK.findall(text))
        lines.append({"t": round(t, 2), "dur": round(dur, 2), "chars": n, "charsPerSec": round(n / dur, 2), "text": text})

    density_by_section = []
    for name, a, b in cfg["sections"]:
        seg = [l for l in lines if a <= l["t"] < b]
        if not seg:
            density_by_section.append({"name": name, "lines": 0})
            continue
        density_by_section.append({
            "name": name,
            "lines": len(seg),
            "chars": sum(l["chars"] for l in seg),
            "avgCharsPerLine": round(sum(l["chars"] for l in seg) / len(seg), 1),
            "avgCharsPerSec": round(sum(l["chars"] for l in seg) / sum(l["dur"] for l in seg), 2),
            "avgLineDurSec": round(sum(l["dur"] for l in seg) / len(seg), 2),
            "avgLineBars": round(sum(l["dur"] for l in seg) / len(seg) / bar, 2),
        })

    return {
        "name": cfg["name"],
        "key": cfg["key"],
        "durationSec": round(float(len(y) / sr), 2),
        "lastVoicedSec": round(last_voiced_t, 2),
        "bpmTA": bpm_ta,
        "bpmUsed": bpm,
        "offsetMsTA": bpmrec.get("offsetMs"),
        "gridPhaseSec": round(best_phase, 3),
        "beatSec": round(beat, 4),
        "barSec": round(bar, 4),
        "onsetSlotHistAll": [int(x) for x in hist_all],
        "onsetSlotHistLow": [int(x) for x in hist_low],
        "onsetSlotHistMid": [int(x) for x in hist_mid],
        "onsetIntervalStd": round(float(np.std(np.diff(onsets))), 3),
        "onsetPerMin": round(len(onsets) / (len(y) / sr) * 60, 1),
        "sections": sections,
        "lyricLines": lines,
        "densityBySection": density_by_section,
    }


def main():
    out = {"convention": "BPM 主口径 90（TA 180 的半速）；拍位直方图 = 1 小节 16 格；段落响度 ref = 全曲最大帧 RMS",
           "songs": {}}
    for k, cfg in SONGS.items():
        out["songs"][k] = analyze(k, cfg)
        s = out["songs"][k]
        print(f"=== {s['name']} | TA {s['bpmTA']} → 用 {s['bpmUsed']} | 时长 {s['durationSec']}s | 末有声 {s['lastVoicedSec']}s | 相位 {s['gridPhaseSec']}s")
        print("  拍位直方图(16格):", s["onsetSlotHistAll"])
        print("  低频起音       :", s["onsetSlotHistLow"])
        for sec in s["sections"]:
            print(f"  {sec['name']:<12} {sec['start']:>7.2f}-{sec['end']:>7.2f} {sec['bars']:>5.2f}小节 "
                  f"{sec['rmsDb']:>6.1f}dB 质心{sec['centroidHz']:>5.0f} 低{sec['lowRatio']:.3f} "
                  f"起音/小节{sec['onsetPerBar']:>5.2f} 侧/中{sec['sideToMid']:.3f}")
        for d in s["densityBySection"]:
            if d.get("lines"):
                print(f"  咬字 {d['name']:<12} {d['lines']:>2}行 均{d['avgCharsPerLine']:>4.1f}字 {d['avgCharsPerSec']:>4.2f}字/秒 句长{d['avgLineDurSec']:.2f}s={d['avgLineBars']:.2f}小节")
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data/rhythm_structure.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("写入 data/rhythm_structure.json")


if __name__ == "__main__":
    main()
