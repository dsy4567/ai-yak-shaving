#!/usr/bin/env python3
"""旧曲回潮：2026 年前只有零星播放、2026 年播放量暴增的曲目。

口径：
- 「旧播放」= 树莓派 `actions.jsonl` 中 `play_track` 且 `listened_sec >= 30`（与主表
  有效播放口径一致），时间窗 2024-09-22（日志起点）～2025-12-31。
  2026 年之前没有官方逐条/月报数据，所以旧播放只有这一台仪器；手机端 2025 年的
  播放不在日志里，故「旧播放」是**下界**（真实可能更多，「少量」可能被高估稀有度）。
- 「今年播放」= `data/top-songs/top_songs_2026.csv` 的 `total`（S1 主段含挂机
   ∪ S3 effective ∪ 空档期月报补充，已做同刻去重与同作品合并）。
- 入选：`--prior-max` ≥ 旧播放 ≥ 1（默认 1~5，即「少量」）、今年 ≥ `--min-2026`
  （默认 15）、倍数 = 今年 / 旧 ≥ `--min-ratio`（默认 5）。

输出（data/top-songs/）：
- late_bloomers_2026.csv  入选曲目：旧播放/首末旧播放/今年次数/倍数/今年构成/今年排名

用法：
  python3 scripts/analyze_late_bloomers.py
  python3 scripts/analyze_late_bloomers.py --prior-max 10 --min-2026 10 --min-ratio 3
"""
import argparse
import csv
import json
import sys
import pathlib
from collections import Counter, defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402

TOP_CSV = C.DATA_DIR / "top-songs" / "top_songs_2026.csv"
OUT_DIR = C.DATA_DIR / "top-songs"
PRIOR_START, PRIOR_END = "2024-09-22", "2025-12-31"   # 日志起点 → 2026 前
EFFECT_SEC_MIN = 30


def load_prior():
    """2026 前的有效播放：song_id → [ts...]。"""
    prior = defaultdict(list)
    with open(C.RPI_ACTIONS) as f:
        for line in f:
            d = json.loads(line)
            if d.get("action") != "play_track":
                continue
            ts = d.get("ts") or ""
            if not (PRIOR_START <= ts[:10] <= PRIOR_END):
                continue
            sid = d.get("song_id")
            if not sid or (d.get("listened_sec") or 0) < EFFECT_SEC_MIN:
                continue
            prior[sid].append(ts)
    return prior


def load_plays_2026():
    """2026 逐条事件 → song_id: [{date,time,hour,sec,passive}]。

    S1 主段（≥30 s，含挂机；同 run 内 ≤1 s 同曲去重）∪ S3 effective=1。
    """
    import datetime as _dt
    ev = defaultdict(list)

    pres = {}
    with open(C.RPI_LOGS / "play_activity.jsonl") as f:
        for line in f:
            r = json.loads(line)
            pres[(str(r.get("run")), int(r.get("seq")))] = r.get("presence")

    rows = []
    with open(C.DATA_DIR / "rpi_play_events.csv") as f:
        for r in csv.DictReader(f):
            if not ("2026-01-01" <= r["date"] <= "2026-06-05"):
                continue
            if not r["listened_sec"] or int(r["listened_sec"]) < EFFECT_SEC_MIN or not r["song_id"]:
                continue
            rows.append(r)
    rows.sort(key=lambda x: (x["run"], x["ts"]))
    last = {}
    for r in rows:
        key = (r["run"], int(r["song_id"]))
        t = _dt.datetime.fromisoformat(r["ts"])
        if key in last and (t - last[key]).total_seconds() <= 1:
            continue
        last[key] = t
        ev[int(r["song_id"])].append({
            "date": r["date"], "time": r["ts"][11:19], "hour": int(r["hour"]),
            "sec": int(r["listened_sec"]), "src": "S1",
            "playlist": r.get("playlist") or "",
            "passive": pres.get((r["run"], int(r["seq"]))) == "passive",
        })

    with open(C.DATA_DIR / "official_history_events.csv") as f:
        for r in csv.DictReader(f):
            if r["effective"] != "1" or not ("2026-09-03" <= r["date"] <= C.CUTOFF_STR):
                continue
            ev[int(r["song_id"])].append({
                "date": r["date"], "time": r["ts"][11:19], "hour": int(r["hour"]),
                "sec": None, "src": "S3", "passive": None,
            })
    return ev


def load_prior_detail():
    """2026 前有效播放明细：song_id: [{date,time,sec,cause,playlist}]。"""
    det = defaultdict(list)
    with open(C.RPI_ACTIONS) as f:
        for line in f:
            d = json.loads(line)
            if d.get("action") != "play_track":
                continue
            ts = d.get("ts") or ""
            if not (PRIOR_START <= ts[:10] <= PRIOR_END):
                continue
            sid = d.get("song_id")
            if not sid or (d.get("listened_sec") or 0) < EFFECT_SEC_MIN:
                continue
            det[sid].append({"date": ts[:10], "time": ts[11:19],
                             "sec": d.get("listened_sec"), "cause": d.get("cause"),
                             "playlist": d.get("playlist")})
    for v in det.values():
        v.sort(key=lambda x: x["date"] + x["time"])
    return det


def behavior(prior_rows, events, p):
    """把逐条事件压成行为指标：沉默期、峰值日、最长连续段、夜间占比、挂机。"""
    import datetime as _dt
    by_day = defaultdict(list)
    for e in events:
        by_day[e["date"]].append(e)
    dates = sorted(by_day)
    first_2026 = dates[0] if dates else ""
    dormancy = ""
    if prior_rows and first_2026:
        d0 = _dt.date.fromisoformat(prior_rows[-1]["date"])
        d1 = _dt.date.fromisoformat(first_2026)
        dormancy = (d1 - d0).days
    peak_day, peak_n = "", 0
    for d in dates:
        if len(by_day[d]) > peak_n:
            peak_day, peak_n = d, len(by_day[d])
    max_loop, max_loop_date = 0, ""
    for d in dates:
        es = sorted(by_day[d], key=lambda x: x["time"])
        cur, prev = 1, es[0]
        for e in es[1:]:
            gap = (_dt.datetime.fromisoformat(f"{d} {e['time']}")
                   - _dt.datetime.fromisoformat(f"{d} {prev['time']}")).total_seconds()
            cur = cur + 1 if gap <= 360 else 1   # 6 分钟内接续视为同一段连续播放
            if cur > max_loop:
                max_loop, max_loop_date = cur, d
            prev = e
        if max_loop == 0:
            max_loop, max_loop_date = 1, d
    night = sum(1 for e in events if e["hour"] >= 22 or e["hour"] < 6)
    n = len(events)
    det = "；".join(f"{r['date'][5:]} {r['sec']}s/{r['cause']}" + (f"/{r['playlist']}" if r.get("playlist") else "")
                   for r in prior_rows)
    months = ",".join(f"{m}:{c}" for m, c in sorted(
        Counter(e["date"][:7] for e in events).items()))
    return {
        "song_id": p["song_id"], "song_name": p["song_name"],
        "prior_n": len(prior_rows), "prior_detail": det,
        "prior_last": prior_rows[-1]["date"] if prior_rows else "",
        "first_2026": first_2026, "dormancy_days": dormancy,
        "plays_2026": p["plays_2026"], "active_days": len(dates),
        "peak_day": peak_day, "peak_day_n": peak_n,
        "max_loop": max_loop, "max_loop_date": max_loop_date,
        "night_share": f"{night}/{n}" if n else "0/0",
        "passive_2026": sum(1 for e in events if e.get("passive")),
        "months_2026": months,
    }


def load_membership():
    """精选歌单 8219428260 历史成员与快照时间轴（来自 data/replay/，只读）。"""
    path = C.DATA_DIR / "replay" / "playlist_ever_members.csv"
    members = {r["song_id"]: r for r in csv.DictReader(open(path, encoding="utf-8"))}
    snaps = [r["snapshot_date"] for r in
             csv.DictReader(open(C.DATA_DIR / "replay" / "playlist_snapshot_index.csv", encoding="utf-8"))]
    return members, sorted(snaps)


def membership_verdict(m, snaps, events):
    """按「入单时点 vs 回归时点」判定：歌单红利 / 同日入单 / 窗口内 / 偶遇起手。"""
    if not events:
        return {}
    first = events[0]["date"]
    if not m:
        return {"in_ever": "否", "group": "", "add_window": "", "before": 0, "inside": 0,
                "after": 0, "verdict": "从未入单", "first_entry": events[0].get("playlist") or ""}
    prev = [d for d in snaps if d < m["snapshot_first_seen"]]
    lo = prev[-1] if prev else ""
    hi = m["snapshot_first_seen"]
    before = sum(1 for e in events if lo and e["date"] <= lo)
    after = sum(1 for e in events if e["date"] >= hi)
    inside = len(events) - before - after
    if first > hi:
        verdict = "歌单红利（先入单后回归）"
    elif before > 0:
        verdict = "偶遇起手（回归早于入单）"
    elif first == hi:
        verdict = "同日入单"
    else:
        verdict = "窗口内（先后不可分辨）"
    return {"in_ever": "是", "group": m["membership_group"],
            "add_window": f"{lo}～{hi}" if lo else hi,
            "before": before, "inside": inside, "after": after,
            "verdict": verdict, "first_entry": events[0].get("playlist") or ""}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--prior-max", type=int, default=5, help="旧播放上限（少量）")
    ap.add_argument("--min-2026", type=int, default=15, help="今年播放下限")
    ap.add_argument("--min-ratio", type=float, default=5.0, help="今年/旧 倍数下限")
    args = ap.parse_args()

    prior = load_prior()
    rows = list(csv.DictReader(open(TOP_CSV, encoding="utf-8")))

    picked = []
    for r in rows:
        sid = int(r["song_id"])
        n_prior = len(prior.get(sid, []))
        n_2026 = int(r["total"])
        if not (1 <= n_prior <= args.prior_max):
            continue
        if n_2026 < args.min_2026:
            continue
        ratio = n_2026 / n_prior
        if ratio < args.min_ratio:
            continue
        ts = sorted(prior[sid])
        picked.append({
            "song_id": sid, "song_name": r["song_name"], "artists": r["artists"],
            "prior_effective": n_prior, "prior_first": ts[0][:10], "prior_last": ts[-1][:10],
            "plays_2026": n_2026, "ratio": round(ratio, 1),
            "s1_plays": r["s1_plays"], "s1_passive": r["s1_passive"],
            "s3_plays": r["s3_plays"], "gap_supplement": r["gap_supplement"],
            "rank_2026": r["rank"],
        })
    picked.sort(key=lambda x: (-x["plays_2026"], -x["ratio"], x["song_id"]))

    cols = ["song_id", "song_name", "artists", "prior_effective", "prior_first", "prior_last",
            "plays_2026", "ratio", "s1_plays", "s1_passive", "s3_plays", "gap_supplement",
            "rank_2026"]
    out = OUT_DIR / "late_bloomers_2026.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(picked)

    # ---- 逐首行为明细 ----
    prior_detail = load_prior_detail()
    ev = load_plays_2026()
    beh_rows = []
    for p in picked:
        sid = p["song_id"]
        beh = behavior(prior_detail.get(sid, []), ev.get(sid, []), p)
        beh_rows.append(beh)

    # ---- 精选歌单成员身份 vs 回归时点 ----
    members, snaps = load_membership()
    mem_rows = []
    for p in picked:
        evs = sorted(ev.get(p["song_id"], []), key=lambda e: (e["date"], e["time"]))
        mv = membership_verdict(members.get(str(p["song_id"])), snaps, evs)
        if not mv:
            continue
        mv.update({"song_id": p["song_id"], "song_name": p["song_name"]})
        mem_rows.append(mv)
    mem_cols = ["song_id", "song_name", "in_ever", "group", "add_window",
                "before", "inside", "after", "verdict", "first_entry"]
    mem_out = OUT_DIR / "late_bloomers_membership.csv"
    with open(mem_out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=mem_cols, lineterminator="\n")
        w.writeheader()
        w.writerows([{k: r.get(k, "") for k in mem_cols} for r in mem_rows])

    verdicts = Counter(r["verdict"] for r in mem_rows)
    print("成员身份判定：", dict(verdicts))
    for r in mem_rows:
        print(f"  {r['verdict']:<20}{r['in_ever']:<2}{r['add_window']:<26}"
              f"首播前/窗口内/入单后 {r['before']}/{r['inside']}/{r['after']}  {r['song_name']}")
    print(f"写出 {C.rel(mem_out)}")
    beh_cols = ["song_id", "song_name", "prior_n", "prior_detail", "prior_last",
                "first_2026", "dormancy_days", "plays_2026", "active_days",
                "peak_day", "peak_day_n", "max_loop", "max_loop_date",
                "night_share", "passive_2026", "months_2026"]
    beh_out = OUT_DIR / "late_bloomers_behavior.csv"
    with open(beh_out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=beh_cols, lineterminator="\n")
        w.writeheader()
        w.writerows(beh_rows)

    print(f"阈值：旧 {1}~{args.prior_max} 次 / 今年 ≥{args.min_2026} / 倍数 ≥{args.min_ratio:g}×")
    print(f"入选 {len(picked)} 首（旧播放曲目池 {len(prior)} 首）：")
    for b in beh_rows:
        print(f"  {b['plays_2026']:>3} ← 旧 {b['prior_n']}｜沉默 {b['dormancy_days']:>3} 天"
              f"｜首爆 {b['first_2026']}｜峰值 {b['peak_day']}({b['peak_day_n']})"
              f"｜最长连播 {b['max_loop']}（{b['max_loop_date']}）"
              f"｜夜间 {b['night_share']}｜挂机 {b['passive_2026']}  {b['song_name']}")
        print(f"      旧播放：{b['prior_detail']}")
    print(f"\n写出 {C.rel(out)} 与 {C.rel(beh_out)}")


if __name__ == "__main__":
    main()
