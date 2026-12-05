"""阶段1-B：旋律（basic-pitch）+ 和弦（beat-synchronous chroma 模板匹配）对比

输入：两首 320k mp3；BPM/相位取自 data/rhythm_structure.json（主口径 90 BPM）
输出：data/melody_chords.json

方法与已知局限：
  * 人声分离：未装 demucs/torch（重量级），改用「中置声道 + 180–5000Hz 带通」近似突出人声，
    再用 basic-pitch（ONNX 模型）提取音符；旋律线取每帧音域内最高音，会混入少量伴奏高音。
  * 和弦：beat-synchronous chroma + 24 个三和弦模板，按小节取平均后匹配；
    无人声/贝斯分离，低音根音判断可能偏移，只用于「进行套路」层面的比较。
  * 跨曲比较一律换算到各自调内的级数（积雪 G、老街北 C），否则无法比较进行。
"""
import json
from pathlib import Path

import basic_pitch
import librosa
import numpy as np
import soundfile as sf
from basic_pitch.inference import Model, predict
from scipy.signal import butter, sosfiltfilt

ROOT = Path(__file__).resolve().parent.parent
PROJ = ROOT.parent
RS = json.loads((ROOT / "data/rhythm_structure.json").read_text(encoding="utf-8"))

CFG = {
    "jixue": {"name": "积雪", "audio": PROJ / "Soda纯白/audio/07-1821065178.mp3", "key": 7, "mode": "major"},   # G
    "laojiebei": {"name": "老街北", "audio": PROJ / "闹闹丶/audio/04-1299289240.mp3", "key": 0, "mode": "major"},  # C
}
VOCAL_LO, VOCAL_HI = 57, 88  # A3–E6
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
DEGREE = {0: "I", 1: "bII", 2: "II", 3: "bIII", 4: "III", 5: "IV", 6: "#IV", 7: "V", 8: "bVI", 9: "VI", 10: "bVII", 11: "VII"}


def prep_audio(path):
    """中置 + 带通，输出临时 wav"""
    y, sr = librosa.load(path, sr=22050, mono=False)
    if y.ndim == 1:
        y = np.stack([y, y])
    mid = (y[0] + y[1]) / 2
    sos = butter(4, [180, 5000], btype="band", fs=sr, output="sos")
    out = sosfiltfilt(sos, mid)
    tmp = ROOT / "data/_tmp_vocal.wav"
    sf.write(tmp, out, sr)
    return tmp


def extract_notes(path):
    mp = Path(basic_pitch.__file__).parent / "saved_models/icassp_2022/nmp.onnx"
    model = Model(str(mp))
    _, _, notes = predict(str(path), model, minimum_note_length=100, minimum_frequency=150,
                          maximum_frequency=2500, melodia_trick=True)
    # notes: (start, end, midi, amplitude)
    # basic-pitch 0.4 的 note event 可能是 5 元组（含 pitch_bend），只取前 4 项
    return [(float(n[0]), float(n[1]), int(n[2]), float(n[3])) for n in notes]


def melody_line(notes, bpm, phase, sixteenth):
    """每帧取音域内最高音 → 量化到 16 分网格 → 去重成音符序列"""
    cands = [n for n in notes if VOCAL_LO <= n[2] <= VOCAL_HI and n[3] >= 0.30]
    if not cands:
        return []
    # 逐 16 分格取该格内起始、音高最高的音符
    slots = {}
    for st, en, midi, amp in cands:
        k = int(round((st - phase) / sixteenth))
        if k not in slots or midi > slots[k][2]:
            slots[k] = (st, en, midi, amp)
    seq = []
    for k in sorted(slots):
        st, en, midi, amp = slots[k]
        seq.append({"slot": k, "t": round(st, 3), "dur": round(en - st, 3), "midi": midi,
                    "name": NOTE_NAMES[midi % 12] + str(midi // 12 - 1), "amp": round(amp, 3)})
    # 合并相邻同音高（16 分网格会把长音切成多个同音格，interval=0 无意义）
    merged = []
    for n in seq:
        if merged and merged[-1]["midi"] == n["midi"]:
            merged[-1]["dur"] = round(merged[-1]["dur"] + (n["t"] - merged[-1]["t"]), 3)
            merged[-1]["slots"] = n["slot"] - merged[-1]["slot"] + 1
        else:
            merged.append({**n, "slots": 1})
    return merged


def interval_stats(seq):
    if len(seq) < 2:
        return {}
    iv = [seq[i + 1]["midi"] - seq[i]["midi"] for i in range(len(seq) - 1)]
    h = {}
    for v in iv:
        h[v] = h.get(v, 0) + 1
    top = sorted(h.items(), key=lambda x: -x[1])[:10]
    return {
        "n": len(seq),
        "range": [min(n["midi"] for n in seq), max(n["midi"] for n in seq)],
        "medianMidi": float(np.median([n["midi"] for n in seq])),
        "intervals": iv,
        "topIntervals": [(int(k), int(v)) for k, v in top],
        "stepwiseRatio": round(sum(1 for v in iv if abs(v) <= 2) / len(iv), 3),
        "leapRatio": round(sum(1 for v in iv if abs(v) >= 5) / len(iv), 3),
    }


def ngram_set(seq_list, n=3):
    return set(tuple(seq_list[i:i + n]) for i in range(len(seq_list) - n + 1))


def longest_common_iv(a, b, minlen=5):
    """最长公共区间子串（连续）"""
    best = (0, None, None)
    ia = {tuple(a[i:i + minlen]): i for i in range(len(a) - minlen + 1)}
    for j in range(len(b) - minlen + 1):
        key = tuple(b[j:j + minlen])
        if key in ia:
            i = ia[key]
            L = minlen
            while i + L < len(a) and j + L < len(b) and a[i + L] == b[j + L]:
                L += 1
            if L > best[0]:
                best = (L, i, j)
    return best


def chords(path, bpm, phase):
    y, sr = librosa.load(path, sr=22050, mono=True)
    hop = 512
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr, hop_length=hop)
    beat = 60.0 / bpm
    bar = beat * 4
    t = librosa.frames_to_time(np.arange(chroma.shape[1]), sr=sr, hop_length=hop)
    nbars = int((t[-1] - phase) // bar)
    tmpl = []
    for r in range(12):
        maj = np.zeros(12); maj[[r, (r + 4) % 12, (r + 7) % 12]] = 1
        mnr = np.zeros(12); mnr[[r, (r + 3) % 12, (r + 7) % 12]] = 1
        tmpl.append((r, "maj", maj / np.linalg.norm(maj)))
        tmpl.append((r, "min", mnr / np.linalg.norm(mnr)))
    seq = []
    for b in range(nbars):
        a = phase + b * bar
        m = (t >= a) & (t < a + bar)
        if not m.any():
            continue
        v = chroma[:, m].mean(axis=1)
        v = v / (np.linalg.norm(v) + 1e-9)
        scores = [float(np.dot(v, tp[2])) for tp in tmpl]
        k = int(np.argmax(scores))
        seq.append({"bar": b, "t": round(a, 2), "root": tmpl[k][0], "quality": tmpl[k][1],
                    "score": round(scores[k], 3)})
    return seq, chroma.mean(axis=1)


def relabel(seq, key):
    out = []
    for c in seq:
        d = (c["root"] - key) % 12
        out.append(DEGREE.get(d, f"b{d}") + ("" if c["quality"] == "maj" else "m"))
    return out


def top_loops(labels, n=4, topk=6):
    cnt = {}
    for i in range(len(labels) - n + 1):
        g = tuple(labels[i:i + n])
        cnt[g] = cnt.get(g, 0) + 1
    return sorted(((v, "-".join(g)) for g, v in cnt.items()), reverse=True)[:topk]


def main():
    out = {"convention": "BPM 主口径 90；旋律取音域内最高音；和弦为小节级三和弦模板匹配；级数相对各自调",
           "songs": {}}
    data = {}
    for k, cfg in CFG.items():
        rs = RS["songs"][k]
        bpm, phase = rs["bpmUsed"], rs["gridPhaseSec"]
        sixteenth = rs["beatSec"] / 4
        tmp = prep_audio(cfg["audio"])
        notes_raw = extract_notes(tmp)
        seq = melody_line(notes_raw, bpm, phase, sixteenth)
        ist = interval_stats(seq)
        ch, chroma_mean = chords(cfg["audio"], bpm, phase)
        labels = relabel(ch, cfg["key"])
        data[k] = {"seq": seq, "iv": ist.get("intervals", []), "labels": labels, "chords": ch}
        per_section = []
        for sec in rs["sections"]:
            a, b = sec["start"], sec["end"]
            labs = [lab for c, lab in zip(ch, labels) if a <= c["t"] < b]
            notes = [n for n in seq if a <= n["t"] < b]
            st = interval_stats(notes) if len(notes) > 2 else {}
            per_section.append({
                "name": sec["name"],
                "chords": labs,
                "melodyNotes": len(notes),
                "medianMidi": st.get("medianMidi"),
                "stepwiseRatio": st.get("stepwiseRatio"),
                "leapRatio": st.get("leapRatio"),
                "topIntervals": st.get("topIntervals"),
            })
        out["songs"][k] = {
            "name": cfg["name"],
            "basicPitchNotes": len(notes_raw),
            "melodyNotes": len(seq),
            "melodyStats": {kk: vv for kk, vv in ist.items() if kk != "intervals"},
            "chordCount": len(ch),
            "chordLabels": labels,
            "chordTopLoops4": top_loops(labels, 4),
            "chordTopLoops2": top_loops(labels, 2),
            "chromaMean": [round(float(x), 4) for x in chroma_mean / chroma_mean.sum()],
            "perSection": per_section,
            "melodySeq": seq,
        }
        print(f"=== {cfg['name']}: basic-pitch {len(notes_raw)} 音 → 旋律线 {len(seq)} 音 | 音域 {ist.get('range')} | "
              f"级进 {ist.get('stepwiseRatio')} 跳进 {ist.get('leapRatio')}")
        print("   常见音程:", ist.get("topIntervals"))
        print("   和弦级数(前32小节):", " ".join(labels[:32]))
        print("   4小节循环 top:", out["songs"][k]["chordTopLoops4"])
        for ps in per_section:
            if ps["chords"]:
                print(f"   [{ps['name']}] 和弦: {' '.join(ps['chords'])}")
                print(f"        旋律 {ps['melodyNotes']} 音 中位 {ps['medianMidi']} 级进 {ps['stepwiseRatio']} 跳进 {ps['leapRatio']}")

    a, b = data["jixue"], data["laojiebei"]
    for n in (3, 4, 5):
        sa, sb = ngram_set(a["iv"], n), ngram_set(b["iv"], n)
        inter = len(sa & sb)
        out[f"interval{n}gram"] = {
            "jixue": len(sa), "laojiebei": len(sb), "shared": inter,
            "jaccard": round(inter / max(len(sa | sb), 1), 3),
            "containment_jixue_in_laojiebei": round(inter / max(len(sa), 1), 3),
        }
    L, i, j = longest_common_iv(a["iv"], b["iv"], 5)
    out["longestCommonIntervalRun"] = {"length": L, "jixueIdx": i, "laojiebeiIdx": j,
                                       "intervals": a["iv"][i:i + L] if L else []}
    ca = np.array(out["songs"]["jixue"]["chromaMean"]); cb = np.array(out["songs"]["laojiebei"]["chromaMean"])
    out["chromaCorrRaw"] = round(float(np.corrcoef(ca, cb)[0, 1]), 3)
    # 换算到各自调内再比
    ka, kb = CFG["jixue"]["key"], CFG["laojiebei"]["key"]
    out["chromaCorrKeyAligned"] = round(float(np.corrcoef(np.roll(ca, -ka), np.roll(cb, -kb))[0, 1]), 3)
    la, lb = set(a["labels"]), set(b["labels"])
    out["chordDegreeOverlap"] = {"shared": sorted(la & lb), "jixueOnly": sorted(la - lb), "laojiebeiOnly": sorted(lb - la)}

    print("\n--- 跨曲相似度")
    for n in (3, 4, 5):
        print(f"  音程{n}-gram:", out[f"interval{n}gram"])
    print("  最长公共音程串:", out["longestCommonIntervalRun"])
    print("  chroma 相关(原始/调内对齐):", out["chromaCorrRaw"], out["chromaCorrKeyAligned"])
    print("  和弦级数集合:", out["chordDegreeOverlap"])

    (ROOT / "data/melody_chords.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("写入 data/melody_chords.json")


if __name__ == "__main__":
    main()
