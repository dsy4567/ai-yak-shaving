#!/usr/bin/env python3
"""段级/歌级复听打分 v2（爆发度 / 持续度 + 分位校准），不改任何 v1 产物。

用法：
- 全量：`python scripts/rescore_replay.py`（读写 data/replay/）
- 切片：`python scripts/rescore_replay.py --dir data/replay/y2026/`（原地读写该目录）

输入（只读，均在 --dir 下）：replay_segments.csv、replay_song_summary.csv、
replay_effective_events.csv、playlist_ever_members.csv
输出（data/replay/）：
- replay_segments_v2.csv          v1 全部列 + v2 新列
- replay_song_summary_v2.csv      v1 全部列 + v2 新列
- replay_score_calibration.json   分位切点、分档计数、v1/v2 交叉表、loop 剔除影响、相关系数

口径（方案 v2）：
- 只对复听段（is_reread_segment=1，P>=2）打分；单听段 burst/sustain 留空，seg_form_v2=单听段
- burst  = 100 × (0.4·min(max_plays_day,10)/10 + 0.3·H + 0.3·min(ppd,5)/5)，H=days_ge3/active_days
- sustain= 100 × (0.6·min(active_days,20)/20 + 0.4·min(L_days,30)/30)
- 分档用全部复听段的 P50/P75 分位：高（≥P75）/ 中（P50–P75）/ 低（<P50）
- seg_form_v2：双高 / 爆发型 / 陪伴型 / 零星型（2×2）
- loop 稳健性：loop_suspect_share=段内 loop_suspect=1 事件占比（n_rpi>0 才适用）；
  burst_ex_loop=剔除 loop 事件后重算的 burst（P、max_plays_day、days_ge3、active_days 同步重算）
- form_v2 自上而下判定；出现「未分类」立即退出（不塞别的类）
权重 0.4/0.3/0.3、0.6/0.4 与全部阈值均为暂定（见方案第 12 节）。
"""
import argparse
import collections
import csv
import datetime
import json
import math
import pathlib
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C

REPLAY_DIR = C.DATA_DIR / "replay"
W_BURST = {"peak": 0.4, "H": 0.3, "ppd": 0.3}
W_SUSTAIN = {"A": 0.6, "L": 0.4}
CAP_PEAK = 10
CAP_PPD = 5
CAP_A = 20
CAP_L = 30
RPI_MAIN_END = "2026-06-05"


def dparse(s):
    return datetime.date.fromisoformat(s[:10])


def pct(a, p):
    a = sorted(a)
    return a[min(len(a) - 1, int(len(a) * p))]


def load_csv(d, name):
    with (d / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def rank(x):
    s = sorted(range(len(x)), key=lambda i: x[i])
    r = [0.0] * len(x)
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and x[s[j + 1]] == x[s[i]]:
            j += 1
        for k in range(i, j + 1):
            r[s[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(a, b):
    ra, rb = rank(a), rank(b)
    n = len(a)
    ma, mb = sum(ra) / n, sum(rb) / n
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = sum((x - ma) ** 2 for x in ra)
    vb = sum((y - mb) ** 2 for y in rb)
    return cov / math.sqrt(va * vb)


def burst_of(peak, days_ge3, active, plays):
    ppd = plays / active
    H = days_ge3 / active
    return 100 * (W_BURST["peak"] * min(peak, CAP_PEAK) / CAP_PEAK
                  + W_BURST["H"] * H
                  + W_BURST["ppd"] * min(ppd, CAP_PPD) / CAP_PPD)


def sustain_of(active, L):
    return 100 * (W_SUSTAIN["A"] * min(active, CAP_A) / CAP_A
                  + W_SUSTAIN["L"] * min(L, CAP_L) / CAP_L)


def band_of(v, p50, p75):
    if v >= p75:
        return "高"
    if v >= p50:
        return "中"
    return "低"


def main(argv=None):
    ap = argparse.ArgumentParser(description="复听打分 v2（爆发度/持续度），支持单年切片")
    ap.add_argument("--dir", default=str(REPLAY_DIR),
                    help="v1 产物所在目录（默认 data/replay/；切片用 data/replay/y2026/）")
    args = ap.parse_args(argv)
    d = pathlib.Path(args.dir)
    segs = load_csv(d, "replay_segments.csv")
    songs = load_csv(d, "replay_song_summary.csv")
    events = load_csv(d, "replay_effective_events.csv")
    members = load_csv(d, "playlist_ever_members.csv")

    # ---------- 段级 v2 ----------
    ev_by_song = collections.defaultdict(list)
    for e in events:
        ev_by_song[int(e["song_id"])].append(e)

    seg_v2_cols = ["ppd", "burst", "sustain", "burst_band", "sustain_band",
                   "seg_form_v2", "loop_check_applicable", "loop_suspect_share",
                   "burst_ex_loop"]

    # 先算原始值再定分位
    calc = []
    for s in segs:
        if s["is_reread_segment"] != "1":
            calc.append(None)
            continue
        P = int(s["effective_plays"])
        A = int(s["active_days"])
        L = int(s["L_days"])
        M = int(s["days_ge3"])
        peak = int(s["max_plays_day"])
        b = burst_of(peak, M, A, P)
        su = sustain_of(A, L)
        # loop 稳健性
        n_rpi = int(s["n_rpi"])
        applicable = 1 if n_rpi > 0 else 0
        share = ""
        b_ex = b
        if applicable:
            seg_evs = [e for e in ev_by_song[int(s["song_id"])]
                       if s["start_date"] <= e["date"] <= s["end_date"]]
            n_loop = sum(1 for e in seg_evs if e["loop_suspect"] == "1")
            share = round(n_loop / len(seg_evs), 4) if seg_evs else ""
            if n_loop:
                keep = [e["date"] for e in seg_evs if e["loop_suspect"] != "1"]
                P2 = len(keep)
                if P2:
                    per_day = collections.Counter(keep)
                    A2 = len(per_day)
                    M2 = sum(1 for v in per_day.values() if v >= 3)
                    peak2 = max(per_day.values())
                    b_ex = burst_of(peak2, M2, A2, P2)
                else:
                    b_ex = 0.0
        calc.append({"ppd": P / A, "burst": b, "sustain": su,
                     "applicable": applicable, "share": share, "b_ex": b_ex})

    rr = [c for c in calc if c]
    bursts = [c["burst"] for c in rr]
    sustains = [c["sustain"] for c in rr]
    b_p50, b_p75 = pct(bursts, 0.5), pct(bursts, 0.75)
    s_p50, s_p75 = pct(sustains, 0.5), pct(sustains, 0.75)

    form_change = 0
    seg_rows = []
    for s, c in zip(segs, calc):
        row = dict(s)
        if c is None:
            row["ppd"] = ""
            row["burst"] = row["sustain"] = ""
            row["burst_band"] = row["sustain_band"] = ""
            row["seg_form_v2"] = "单听段"
            row["loop_check_applicable"] = 1 if int(s["n_rpi"]) > 0 else 0
            row["loop_suspect_share"] = ""
            row["burst_ex_loop"] = ""
        else:
            row["ppd"] = round(c["ppd"], 4)
            row["burst"] = round(c["burst"], 2)
            row["sustain"] = round(c["sustain"], 2)
            row["burst_band"] = band_of(c["burst"], b_p50, b_p75)
            row["sustain_band"] = band_of(c["sustain"], s_p50, s_p75)
            bb = c["burst"] >= b_p75
            sb = c["sustain"] >= s_p75
            form = "双高" if (bb and sb) else "爆发型" if bb else "陪伴型" if sb else "零星型"
            row["seg_form_v2"] = form
            row["loop_check_applicable"] = c["applicable"]
            row["loop_suspect_share"] = c["share"]
            row["burst_ex_loop"] = round(c["b_ex"], 2)
            if c["applicable"]:
                be = c["b_ex"]
                bb2 = be >= b_p75
                sb2 = c["sustain"] >= s_p75
                form2 = "双高" if (bb2 and sb2) else "爆发型" if bb2 else "陪伴型" if sb2 else "零星型"
                if form2 != form:
                    form_change += 1
        seg_rows.append(row)

    # ---------- 歌级 v2 ----------
    segs_by_song = collections.defaultdict(list)
    for s in seg_rows:
        segs_by_song[int(s["song_id"])].append(s)
    for sid in segs_by_song:
        segs_by_song[sid].sort(key=lambda x: (int(x["seg_index"])))

    last_source = {}
    for e in events:
        last_source[int(e["song_id"])] = e["source"]  # events 已按 ts 排序

    form_counts = collections.Counter()
    cross = collections.Counter()
    sub_counts = collections.Counter()
    song_v2_cols = ["max_burst", "sum_burst", "max_sustain", "sum_sustain",
                    "n_seg_双高", "n_seg_爆发型", "n_seg_陪伴型", "n_seg_零星型",
                    "single_seg_share", "seg_gap_max_days",
                    "n_returns_30", "n_returns_90", "n_returns_180",
                    "obs_end_date", "days_since_last",
                    "right_censored_30", "right_censored_90", "right_censored_180",
                    "span_density", "form_v2", "form_v2_sub"]
    song_rows = []
    for r in songs:
        row = dict(r)
        sid = int(r["song_id"])
        segs_s = segs_by_song.get(sid, [])
        rr_s = [s for s in segs_s if s["is_reread_segment"] == "1"]
        bs = [float(s["burst"]) for s in rr_s]
        sus = [float(s["sustain"]) for s in rr_s]
        row["max_burst"] = round(max(bs), 2) if bs else ""
        row["sum_burst"] = round(sum(bs), 2) if bs else ""
        row["max_sustain"] = round(max(sus), 2) if sus else ""
        row["sum_sustain"] = round(sum(sus), 2) if sus else ""
        fc = collections.Counter(s["seg_form_v2"] for s in rr_s)
        for k in ("双高", "爆发型", "陪伴型", "零星型"):
            row[f"n_seg_{k}"] = fc.get(k, 0)
        n_seg = int(r["n_segments"])
        row["single_seg_share"] = round(int(r["n_single_segments"]) / n_seg, 4) if n_seg else ""
        gaps = []
        for a, b in zip(segs_s, segs_s[1:]):
            gaps.append((dparse(b["start_date"]) - dparse(a["end_date"])).days - 1)
        row["seg_gap_max_days"] = max(gaps) if gaps else ""
        for th, key in ((30, "n_returns_30"), (90, "n_returns_90"), (180, "n_returns_180")):
            row[key] = sum(1 for g in gaps if g > th)
        if r["effective_total"] and sid in last_source:
            row["obs_end_date"] = RPI_MAIN_END if last_source[sid] == "rpi" else C.CUTOFF_STR
            dsl = (dparse(row["obs_end_date"]) - dparse(r["last_listen_date"])).days
            row["days_since_last"] = dsl
            for th, key in ((30, "right_censored_30"), (90, "right_censored_90"), (180, "right_censored_180")):
                row[key] = 1 if dsl <= th else 0
        else:
            row["obs_end_date"] = row["days_since_last"] = ""
            row["right_censored_30"] = row["right_censored_90"] = row["right_censored_180"] = ""
        span = int(r["span_days"]) if r["span_days"] != "" else 0
        row["span_density"] = round(int(r["total_active_days"]) / span, 4) if span else ""

        et = int(r["effective_total"])
        R = int(r["n_reread_segments"])
        A_tot = int(r["total_active_days"])
        if et == 0:
            form = "无有效收听"
        elif et == 1:
            form = "单次触达"
        elif R == 0:
            form = "零星散听"
        elif span >= 180 and (A_tot >= 10 or R >= 3):
            form = "长线陪伴"
        elif span >= 30 and n_seg >= 2 and R >= 1:
            form = "间歇回潮"
        elif R >= 2 and span < 30:
            form = "密集上头"
        elif R == 1 and span < 30:
            form = "一次性上头"
        else:
            form = "未分类"
        row["form_v2"] = form
        sub = ""
        if form == "长线陪伴":
            sss = row["single_seg_share"]
            sub = "长线零散" if (sss != "" and sss >= 0.8) else "长线密集"
        row["form_v2_sub"] = sub
        form_counts[form] += 1
        if sub:
            sub_counts[sub] += 1
        cross[(r["song_type"], form)] += 1
        song_rows.append(row)

    if form_counts.get("未分类", 0):
        print("STOP: form_v2 出现 未分类 行数 =", form_counts["未分类"])
        sys.exit(1)

    # ---------- 校验与写出 ----------
    if not seg_rows or not song_rows:
        sys.exit("STOP: 输入为空")
    for row in seg_rows:
        if row["is_reread_segment"] != "1":
            assert row["burst"] == "" and row["sustain"] == "", row["song_id"]
        v1_keys = [k for k in segs[0].keys()]
        assert all(str(row[k]) == str(segs[0].get(k, "")) or k not in seg_v2_cols for k in [])  # noop

    # v1 列逐字节校验：重读原文件逐行比对
    with (d / "replay_segments.csv").open(encoding="utf-8", newline="") as f:
        v1_seg_lines = f.read().splitlines()
    with (d / "replay_song_summary.csv").open(encoding="utf-8", newline="") as f:
        v1_song_lines = f.read().splitlines()

    def write_csv(path, rows, v1_cols, new_cols, v1_lines):
        import io
        cols = v1_cols + new_cols
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        # 校验 v1 部分逐字节一致（含逗号字段用 csv 解析，不按逗号切）
        with path.open(encoding="utf-8", newline="") as f:
            lines = f.read().splitlines()
        for i, (old, new) in enumerate(zip(v1_lines, lines)):
            orow = next(csv.reader(io.StringIO(old)))
            nrow = next(csv.reader(io.StringIO(new)))
            assert nrow[:len(orow)] == orow, f"line {i} v1 列被改动"
        return len(lines) - 1

    seg_v1_cols = list(segs[0].keys())
    song_v1_cols = list(songs[0].keys())
    n_seg_out = write_csv(d / "replay_segments_v2.csv", seg_rows,
                          seg_v1_cols, seg_v2_cols, v1_seg_lines)
    n_song_out = write_csv(d / "replay_song_summary_v2.csv", song_rows,
                           song_v1_cols, song_v2_cols, v1_song_lines)

    # 相关系数（复听段）
    v1_scores = [float(s["score_seg"]) for s in segs if s["is_reread_segment"] == "1"]
    peaks = [float(s["max_plays_day"]) for s in segs if s["is_reread_segment"] == "1"]
    corr_score = spearman(bursts, v1_scores)
    corr_peak = spearman(bursts, peaks)
    corr_bs = spearman(bursts, sustains)
    corr_sus_score = spearman(sustains, v1_scores)

    band_counts = collections.Counter(
        (s["burst_band"], s["sustain_band"]) for s in seg_rows if s["is_reread_segment"] == "1")
    seg_form_counts = collections.Counter(s["seg_form_v2"] for s in seg_rows)
    reread_n = len(rr)
    form_change_share = round(form_change / reread_n, 4)

    cross_table = [
        {"v1_song_type": k[0], "form_v2": k[1], "n": v}
        for k, v in sorted(cross.items(), key=lambda kv: (kv[0][0], kv[0][1]))
    ]

    calib = {
        "generated_at": C.now_iso(),
        "note": "权重与分位阈值均为暂定（方案第 12 节）；分位在全部复听段 (n=%d) 上计算" % reread_n,
        "weights": {"burst": W_BURST, "sustain": W_SUSTAIN,
                    "caps": {"peak": CAP_PEAK, "ppd": CAP_PPD, "A": CAP_A, "L": CAP_L}},
        "quantiles": {
            "burst": {"p50": round(b_p50, 2), "p75": round(b_p75, 2)},
            "sustain": {"p50": round(s_p50, 2), "p75": round(s_p75, 2)},
        },
        "band_counts": {
            "burst": dict(collections.Counter(s["burst_band"] for s in seg_rows if s["is_reread_segment"] == "1")),
            "sustain": dict(collections.Counter(s["sustain_band"] for s in seg_rows if s["is_reread_segment"] == "1")),
        },
        "seg_form_v2_counts": dict(seg_form_counts),
        "band_pair_counts": {f"{k[0]}|{k[1]}": v for k, v in sorted(band_counts.items())},
        "loop_exclusion": {
            "applicable_segments": sum(1 for s in seg_rows if s["loop_check_applicable"] == 1),
            "form_changed_segments": form_change,
            "form_changed_share": form_change_share,
            "threshold_note": "变化比例 >20% 需在报告写明" ,
        },
        "spearman": {
            "burst_vs_v1_score_seg": round(corr_score, 4),
            "burst_vs_max_plays_day": round(corr_peak, 4),
            "burst_vs_sustain": round(corr_bs, 4),
            "sustain_vs_v1_score_seg": round(corr_sus_score, 4),
            "check": "burst 与 v1 score_seg 的相关应明显低于 burst 与 max_plays_day 的相关",
        },
        "form_v2_counts": dict(form_counts),
        "form_v2_sub_counts": dict(sub_counts),
        "v1_song_type_x_form_v2": cross_table,
        "rows": {"segments_v2": n_seg_out, "song_summary_v2": n_song_out},
        "input_dir": C.rel(d),
    }
    (d / "replay_score_calibration.json").write_text(
        json.dumps(calib, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps(calib, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
