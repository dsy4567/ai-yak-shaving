#!/usr/bin/env python3
"""方向③：长期形态与回潮分析（只读 v1/v2 产物，不改它们）。

输入：data/replay/replay_segments.csv、replay_song_summary_v2.csv、
replay_effective_events.csv
输出（data/replay/）：
- seg_gaps.csv          相邻段间隔明细（任意类型段，含 gap_crosses_blind）
- song_returns.csv      歌级回潮指标（最大间隔、回来那天、入口、跨缺口标记）
- cohort_retention.csv  按队列年月与来源分层的留存率（30/90/180/365 天，含删失剔除）
- longterm_summary.json 汇总：间隔分布、v1 长线型缺陷量化、案例 top10

口径（方案第 6 节）：
- gap = next.start_date − prev.end_date − 1（自然日）
- gap_crosses_blind = 间隔与缺口 [2026-06-06, 2026-09-02] 有交集（跨缺口间隔被人为拉长）
- 留存：X 处留存 = last_listen_date − first_listen_date ≥ X；
  删失：obs_end_date − last_listen_date < X → 该歌在 X 处状态未知，从分母剔除并单列
- 队列按 first_listen_date 年月、分源（rpi / official）计算，不合并；
  official 队列最长 108 天，只算 30/90；队列 <10 首只列数字
- 不做 KM/COX，只做描述性比例；不做因果断言
"""
import collections
import csv
import datetime
import json
import pathlib
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C

REPLAY_DIR = C.DATA_DIR / "replay"
BLIND_START = datetime.date(2026, 6, 6)
BLIND_END = datetime.date(2026, 9, 2)
RPI_MAIN_END = "2026-06-05"
RETENTION_X = (30, 90, 180, 365)
OFFICIAL_X = (30, 90)


def dparse(s):
    return datetime.date.fromisoformat(s[:10])


def pct(a, p):
    a = sorted(a)
    return a[min(len(a) - 1, int(len(a) * p))]


def dist(a):
    if not a:
        return None
    return {"p25": pct(a, .25), "p50": pct(a, .5), "p75": pct(a, .75),
            "p90": pct(a, .9), "max": max(a), "n": len(a)}


def crosses_blind(a, b):
    """[a, b] 闭区间是否与缺口有交集。"""
    return a <= BLIND_END and b >= BLIND_START


def load_csv(name):
    with (REPLAY_DIR / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main():
    segs = load_csv("replay_segments.csv")
    songs = load_csv("replay_song_summary_v2.csv")
    events = load_csv("replay_effective_events.csv")

    ev_by_song = collections.defaultdict(list)
    for e in events:
        ev_by_song[int(e["song_id"])].append(e)
    # (song_id, ts) → 入口，用于取段首事件入口
    entry_by_ts = {}
    for e in events:
        entry_by_ts[(int(e["song_id"]), e["ts"])] = e["playlist_entry"]

    # ---------- 6.1 段间隔 ----------
    segs_by_song = collections.defaultdict(list)
    for s in segs:
        segs_by_song[int(s["song_id"])].append(s)
    for sid in segs_by_song:
        segs_by_song[sid].sort(key=lambda x: int(x["seg_index"]))

    gap_rows = []
    for sid, ss in segs_by_song.items():
        for a, b in zip(ss, ss[1:]):
            gap = (dparse(b["start_date"]) - dparse(a["end_date"])).days - 1
            gap_rows.append({
                "song_id": sid,
                "song_name": a["song_name"],
                "prev_seg_index": a["seg_index"],
                "next_seg_index": b["seg_index"],
                "prev_end_date": a["end_date"],
                "next_start_date": b["start_date"],
                "gap_days": gap,
                "gap_crosses_blind": 1 if crosses_blind(dparse(a["end_date"]), dparse(b["start_date"])) else 0,
                "prev_is_reread": a["is_reread_segment"],
                "next_is_reread": b["is_reread_segment"],
                "return_entry": entry_by_ts.get((sid, b["start_ts"]), ""),
            })
    with (REPLAY_DIR / "seg_gaps.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(gap_rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(gap_rows)

    # ---------- 歌级回潮 ----------
    gap_by_song = collections.defaultdict(list)
    for g in gap_rows:
        gap_by_song[int(g["song_id"])].append(g)
    ret_rows = []
    for r in songs:
        sid = int(r["song_id"])
        gs = gap_by_song.get(sid, [])
        if gs:
            mg = max(gs, key=lambda g: g["gap_days"])
            max_gap, ret_date, ret_entry = mg["gap_days"], mg["next_start_date"], mg["return_entry"]
            cross = mg["gap_crosses_blind"]
        else:
            max_gap, ret_date, ret_entry, cross = "", "", "", ""
        ret_rows.append({
            "song_id": sid,
            "song_name": r["song_name"],
            "artists": r["artists"],
            "form_v2": r["form_v2"],
            "span_days": r["span_days"],
            "n_segments": r["n_segments"],
            "n_reread_segments": r["n_reread_segments"],
            "seg_gap_max_days": max_gap,
            "max_gap_return_date": ret_date,
            "max_gap_return_entry": ret_entry,
            "max_gap_crosses_blind": cross,
            "n_returns_30": r["n_returns_30"],
            "n_returns_90": r["n_returns_90"],
            "n_returns_180": r["n_returns_180"],
        })
    with (REPLAY_DIR / "song_returns.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(ret_rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(ret_rows)

    # ---------- 6.2 留存 ----------
    cohort_rows = []
    cohorts = collections.defaultdict(list)
    for r in songs:
        fl = r["first_listen_date"]
        if not fl:
            continue
        src = "rpi" if int(r["effective_rpi"]) > 0 and fl <= RPI_MAIN_END else "official"
        # 首听日期决定队列来源（rpi 主段内首听 → rpi 队列；否则 official）
        src = "rpi" if fl <= RPI_MAIN_END else "official"
        cohorts[(src, fl[:7])].append(r)
    for (src, month), rs in sorted(cohorts.items()):
        row = {"cohort": month, "source": src, "n_songs": len(rs)}
        xs = RETENTION_X if src == "rpi" else OFFICIAL_X
        for X in RETENTION_X:
            if X not in xs:
                row[f"retained_{X}"] = ""
                row[f"censored_{X}"] = ""
                row[f"known_{X}"] = ""
                row[f"retention_{X}"] = ""
                continue
            retained = censored = 0
            for r in rs:
                fl = dparse(r["first_listen_date"])
                ll = dparse(r["last_listen_date"])
                obs_end = dparse(r["obs_end_date"])
                if (ll - fl).days >= X:
                    retained += 1
                elif (obs_end - ll).days < X:
                    censored += 1
            known = len(rs) - censored
            row[f"retained_{X}"] = retained
            row[f"censored_{X}"] = censored
            row[f"known_{X}"] = known
            row[f"retention_{X}"] = round(retained / known, 4) if known else ""
        cohort_rows.append(row)
    with (REPLAY_DIR / "cohort_retention.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(cohort_rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(cohort_rows)

    # ---------- 6.3 v1 缺陷量化与案例 ----------
    long_v1 = [r for r in songs if r["song_type"] == "长线型"]
    sss = [float(r["single_seg_share"]) for r in long_v1 if r["single_seg_share"] != ""]
    n_sub_scatter = sum(1 for r in long_v1 if r["form_v2_sub"] == "长线零散")

    def top10(key, reverse=True):
        cand = [r for r in ret_rows if r[key] != ""]
        return sorted(cand, key=lambda r: int(r[key]), reverse=reverse)[:10]

    def case_pack(key):
        out = []
        for r in top10(key):
            out.append({
                "song_id": r["song_id"], "song_name": r["song_name"],
                "artists": r["artists"], "form_v2": r["form_v2"],
                key: r[key],
                "return_date": r["max_gap_return_date"],
                "return_entry": r["max_gap_return_entry"],
                "first_listen_date": next(x["first_listen_date"] for x in songs if int(x["song_id"]) == r["song_id"]),
                "last_listen_date": next(x["last_listen_date"] for x in songs if int(x["song_id"]) == r["song_id"]),
            })
        return out

    all_gaps = [g["gap_days"] for g in gap_rows]
    clean_gaps = [g["gap_days"] for g in gap_rows if g["gap_crosses_blind"] == 0]
    by_form = collections.defaultdict(list)
    for g in gap_rows:
        if g["gap_crosses_blind"] == 1:
            continue
        form = next(r["form_v2"] for r in ret_rows if r["song_id"] == g["song_id"])
        by_form[form].append(g["gap_days"])
    blind_gaps = [g["gap_days"] for g in gap_rows if g["gap_crosses_blind"] == 1]

    summary = {
        "generated_at": C.now_iso(),
        "seg_gaps": {
            "n_total": len(gap_rows),
            "pooled_all": dist(all_gaps),
            "pooled_excl_blind": dist(clean_gaps),
            "n_crosses_blind": len(blind_gaps),
            "crosses_blind_dist": dist(blind_gaps),
            "by_form_v2_excl_blind": {k: dist(v) for k, v in sorted(by_form.items())},
        },
        "v1_longtype_defect": {
            "v1_长线型": len(long_v1),
            "single_seg_share": {"median": round(statistics.median(sss), 4) if sss else None,
                                  "p75": round(pct(sss, .75), 4) if sss else None},
            "single_seg_share_ge_0.8": sum(1 for v in sss if v >= 0.8),
            "note": "single_seg_share≥0.8 即 v2 的长线零散口径；此处仅统计 v1 长线型 357 首中的首数，"
                    "v2 全部长线陪伴（517，含来自 v1 一次性复听/回潮型的部分）中长线零散共见 replay_score_calibration.json",
        },
        "cases_top10": {
            "by_seg_gap_max_days": case_pack("seg_gap_max_days"),
            "by_span_days": case_pack("span_days"),
            "by_n_returns_90": case_pack("n_returns_90"),
        },
        "cohort_retention_note": "队列<10首只列数字不给结论；删失在 X 处剔除出分母并单列；official 队列只算 30/90",
        "rows": {"seg_gaps": len(gap_rows), "song_returns": len(ret_rows),
                 "cohort_retention": len(cohort_rows)},
    }
    (REPLAY_DIR / "longterm_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "cases_top10"},
                     ensure_ascii=False, indent=2))
    print("--- cases top10 (每榜前3) ---")
    for k, v in summary["cases_top10"].items():
        metric = k[3:]
        for c in v[:3]:
            print(k, c["song_name"], c[metric], "return:", c["return_date"], "entry:", c["return_entry"][:30])


if __name__ == "__main__":
    main()
