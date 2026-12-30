#!/usr/bin/env python3
"""新发现 artist 专题：id 差集（=年度盘点⑤988 / 有效⑧605）逐人收听画像。

口径（与 analyze_annual_totals.py 严格对齐，复用其纯加载函数）：
- 新发现 artist id（主口径）：今年歌曲关联 id（排 0） − 2026/1/1 前全量日志曲目所属 id
  − 2026/1/1 前已点赞曲目所属 id = a_new（应 988）。
- 有效底座：该 id 至少关联一首今年有效播放的歌（S1 主段 listened_sec>=30 含挂机
  ∪ S3 effective=1）= a_new_eff（应 605）。收听画像以 605 为底座。
- 明细事件源：data/rpi_play_events.csv（S1，date<2026-06-06 主段，剔除 10-29~12-03 零星）、
  data/official_history_events.csv（S3，date<=截止线）。参与计：合唱曲每位 artist 各记整曲有效次数。
- 收听量 = 有效播放次数（对齐 artist 盘点，非 new_artists_2026.csv 的含短播口径）。
- 疑似旧识 flag：该 id 的 artist name 是否出现在 2026 前（2024-09-22~2025-12-31）播放曲目的
  artist name 集合中（新 id ≠ 新人；仅诊断标注，不改主口径）。

输入（只读）：../music-taste/raw/meta.sqlite3、rpi-logs/actions.jsonl、play_activity.jsonl、
  raw/device-play-record/history/events.jsonl、raw/daily/likes/{CUTOFF}.json、
  data/annual/liked_playlist_tracks.json、data/rpi_play_events.csv、data/official_history_events.csv
输出（data/new-artists/）：new_artist_profile.csv、new_artist_retention.csv、new_artist_summary.json
"""
import csv
import datetime
import json
import pathlib
import sys
from collections import Counter, defaultdict

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from common import CUTOFF_STR, DATA_DIR, TZ  # noqa: E402
import analyze_annual_totals as A  # noqa: E402  复用 load_s1/load_s3/load_artist_map/valid_aids 及窗口常量

OUT_DIR = DATA_DIR / "new-artists"
MAIN_END_EX = "2026-06-06"  # 主段右开界（剔除 10-29~12-03 零星）
EFF_SEC_MIN = 30


def build_anchors():
    """复刻 analyze_annual_totals 的 ④⑤⑦⑧ 逻辑，得到 new_main / a_new / a_new_eff / prev_names。"""
    play, _like = A.load_s1()
    presence = A.load_presence()
    s3_rows, s3_ar = A.load_s3()
    snap = json.load(open(A.LIKES_SNAPSHOT))
    ids20 = snap["ids"]
    tracks = json.load(open(A.LIKED_TRACKS))
    at_by_id = {t["id"]: t["at"] for t in tracks["track_ids"] if t.get("at")}
    y_start = int(datetime.datetime(2026, 1, 1, tzinfo=TZ).timestamp() * 1000)
    artist_map, map_stats = A.load_artist_map(s3_ar)

    prev_ids = {d["song_id"] for d in play["p2025"] if d.get("song_id")} | \
               {d["song_id"] for d in play["p2024"] if d.get("song_id")}
    liked_before = {sid for sid in ids20 if sid in at_by_id and at_by_id[sid] < y_start}
    s1_ids = {d["song_id"] for d in play["main"] if d.get("song_id")}
    s3_ids = {d["songId"] for d in s3_rows}
    union = s1_ids | s3_ids
    new_main = union - prev_ids - liked_before

    def aids(sid):
        return {aid for aid, _ in (artist_map.get(sid) or []) if aid}

    a_now = set().union(*(aids(s) for s in union)) if union else set()
    a_prev = set().union(*(aids(s) for s in prev_ids)) if prev_ids else set()
    a_liked = set().union(*(aids(s) for s in liked_before)) if liked_before else set()
    a_new = a_now - a_prev - a_liked

    s1_eff_ids = {d["song_id"] for d in play["main"]
                  if d.get("song_id") and (d.get("listened_sec") or 0) >= EFF_SEC_MIN}
    s3_eff_ids = {d["songId"] for d in s3_rows if d.get("effective")}
    eff_ids = s1_eff_ids | s3_eff_ids
    a_eff = set().union(*(aids(s) for s in eff_ids)) if eff_ids else set()
    a_new_eff = a_new & a_eff

    # 疑似旧识：2026 前播放曲目的 artist name 集合（含 id=0 的名，用于按名交叉）
    prev_names = set()
    for sid in prev_ids:
        for _aid, name in (artist_map.get(sid) or []):
            if name:
                prev_names.add(name)

    return dict(artist_map=artist_map, a_new=a_new, a_new_eff=a_new_eff,
                a_now=a_now, a_prev=a_prev, prev_names=prev_names,
                new_main=new_main, union=union, map_stats=map_stats, s3_ar=s3_ar)


# 挖掘/精选歌单 id 片段（S1 playlist 字段），用于来源归类
MINED_HINTS = ("8219428260", "12868634170")  # 精选主力 / 挖掘类具体歌单


def classify_source(playlist, cause):
    pl = playlist or ""
    if pl == "日推":
        return "日推/推荐"
    if any(h in pl for h in MINED_HINTS):
        return "挖掘/精选歌单"
    if pl in ("喜欢", "最喜欢"):
        return "喜欢/收藏"
    if pl in ("全部/自定义",) or pl == "":
        return "其它/未标注"
    return "自选歌单"


def aggregate_detail(ac):
    """按 a_new 逐 id 聚合有效播放明细：plays、songs、top_song、月份、来源、首见。"""
    artist_map = ac["artist_map"]
    a_new = ac["a_new"]
    name_by_id = {}
    for sid, pairs in artist_map.items():
        for aid, name in pairs:
            if aid and name and aid not in name_by_id:
                name_by_id[aid] = name

    plays = defaultdict(Counter)          # aid -> song_id -> eff plays
    songname = {}
    months = defaultdict(set)             # aid -> {YYYY-MM}
    first_date = {}                       # aid -> min eff date
    s1_src = defaultdict(Counter)         # aid -> source category -> eff plays (S1)
    s1_first = {}                         # aid -> (date, playlist, cause)
    s1_plays = Counter()
    s3_plays = Counter()

    def note_aid_date(aid, dstr):
        months[aid].add(dstr[:7])
        if aid not in first_date or dstr < first_date[aid]:
            first_date[aid] = dstr

    # S1 主段有效事件
    with open(DATA_DIR / "rpi_play_events.csv") as f:
        for r in csv.DictReader(f):
            d = r["date"]
            if not d or d >= MAIN_END_EX:
                continue  # 只取主段，剔除零星
            ls = int(float(r["listened_sec"] or 0))
            sid = int(r["song_id"]) if r.get("song_id") else None
            if ls < EFF_SEC_MIN or sid is None:
                continue
            songname.setdefault(sid, r["song_name"])
            for aid in {a for a, _ in (artist_map.get(sid) or []) if a}:
                if aid not in a_new:
                    continue
                plays[aid][sid] += 1
                note_aid_date(aid, d)
                s1_plays[aid] += 1
                src = classify_source(r["playlist"], r["cause"])
                s1_src[aid][src] += 1
                if aid not in s1_first or d < s1_first[aid][0]:
                    s1_first[aid] = (d, r["playlist"] or "", r["cause"] or "")

    # S3 有效事件
    with open(DATA_DIR / "official_history_events.csv") as f:
        for r in csv.DictReader(f):
            if r.get("effective") not in ("1", "True", "true"):
                continue
            sid = int(r["song_id"]) if r.get("song_id") else None
            if sid is None:
                continue
            songname.setdefault(sid, r["song_name"])
            d = r["date"]
            for aid in {a for a, _ in (artist_map.get(sid) or []) if a}:
                if aid not in a_new:
                    continue
                plays[aid][sid] += 1
                note_aid_date(aid, d)
                s3_plays[aid] += 1

    return dict(a_new=a_new, a_new_eff=ac["a_new_eff"], prev_names=ac["prev_names"],
                plays=plays, songname=songname, months=months, first_date=first_date,
                s1_src=s1_src, s1_first=s1_first, s1_plays=s1_plays, s3_plays=s3_plays,
                name_by_id=name_by_id)


def build_profile(det, annual_plays):
    rows = []
    for aid in det["a_new"]:
        ps = det["plays"].get(aid, {})
        eff = sum(ps.values())
        has_eff = 1 if eff > 0 else 0
        songs = len(ps)
        top_sid, top_plays = (max(ps.items(), key=lambda kv: (kv[1], -kv[0])) if ps else (None, 0))
        total = eff or 0
        top_share = round(top_plays / total * 100, 1) if total else 0.0
        mlist = sorted(det["months"].get(aid, []))
        first = det["first_date"].get(aid, "")
        nm = det["name_by_id"].get(aid, "")
        seen_pre = 1 if nm and nm in det["prev_names"] else 0
        src = ""
        if aid in det["s1_first"]:
            _d, pl, _c = det["s1_first"][aid]
            src = classify_source(pl, _c)
        rows.append({
            "artist_id": aid, "artist_name": nm,
            "has_effective": has_eff, "eff_plays": eff, "songs_eff": songs,
            "avg_per_song": round(eff / songs, 2) if songs else 0.0,
            "top_song": det["songname"].get(top_sid, "") if top_sid else "",
            "top_song_plays": top_plays, "top_share_pct": top_share,
            "first_contact": first, "first_month": first[:7] if first else "",
            "active_months": len(mlist), "month_list": "|".join(mlist),
            "s1_plays": det["s1_plays"].get(aid, 0), "s3_plays": det["s3_plays"].get(aid, 0),
            "s1_source": src,
            "s1_first_playlist": det["s1_first"].get(aid, ("", "", ""))[1],
            "name_seen_pre2026": seen_pre,
            "all_plays_annual": annual_plays.get(aid, 0),  # new_artists_2026.csv 含短播口径，供对账
        })
    rows.sort(key=lambda r: (-r["eff_plays"], r["artist_id"]))
    return rows


def classify(r, drift_ids):
    if r["artist_id"] in drift_ids:
        return "元数据漂移(冻结计入,明细不可复原)"
    if r["has_effective"] == 0:
        return "纯短播接触"
    ep, am, sh, sg = r["eff_plays"], r["active_months"], r["top_share_pct"], r["songs_eff"]
    if ep <= 2:
        return "昙花一现"
    if am >= 3 and ep >= 15:
        return "深度沉淀"
    if sh >= 70 and ep >= 10:
        return "单曲爆款"
    if sg >= 3:
        return "多曲探索"
    return "轻尝辄止"


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    checks = []

    # 权威全集：冻结的年度盘点⑤清单 new_artists_2026.csv（988 id，与各处报告一致）
    universe = {}  # aid -> {name, all_plays, songs_annual, first_seen}
    annual_plays = {}
    with open(DATA_DIR / "annual" / "new_artists_2026.csv") as f:
        for r in csv.DictReader(f):
            aid = int(r["artist_id"])
            universe[aid] = {"name": r["artist_name"],
                             "all_plays": int(r["plays_2026_rpi_plus_official"]),
                             "songs_annual": int(r["songs_2026"]),
                             "first_seen": r["first_seen"]}
            annual_plays[aid] = int(r["plays_2026_rpi_plus_official"])
    checks.append(f"权威全集（冻结 csv）= {len(universe)} id（应 988）")

    ac = build_anchors()
    a_new_recompute = len(ac["a_new"])          # 当前 meta 独立重算（可能因 meta 漂移与 csv 差 1）
    recompute_diff = set(universe) - ac["a_new"]  # csv 有、重算无（元数据漂移 id）
    drift_ids = recompute_diff                    # 冻结时计入、当前 meta 已无歌曲映射该 id
    ac["a_new"] = set(universe)                   # 画像以 csv 全集为准，重算仅用于对账披露
    checks.append(f"当前 meta 独立重算 a_new = {a_new_recompute}；漂移 id(仅 csv 有,明细不可复原)={sorted(drift_ids)}")
    checks.append("年度盘点⑧已发布 有效=605；本专题按 2026-12-29 meta 事件复原逐人明细，见下 effective_rows")
    checks.append(f"a_now=今年歌曲关联 id {len(ac['a_now'])}；a_prev=2026 前 {len(ac['a_prev'])}；"
                  f"prev_names 数 {len(ac['prev_names'])}")

    det = aggregate_detail(ac)
    rows = build_profile(det, annual_plays)

    # 有效底座数（按明细事件重算）交叉核对
    eff_from_events = sum(1 for r in rows if r["has_effective"])
    checks.append(f"明细事件复原有效 artist（可逐人分析）= {eff_from_events}；"
                  f"漂移 id 有效不可复原 = {len(drift_ids)}；已发布锚点 605")

    # 落盘 profile
    cols = list(rows[0].keys()) + ["category"]
    with open(OUT_DIR / "new_artist_profile.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in rows:
            out = dict(r)
            out["category"] = classify(r, drift_ids)
            w.writerow(out)

    # 留存 cohort（按首见有效月）
    cohort = defaultdict(lambda: {"n": 0, "recur_ge2": 0, "recur_ge3": 0, "sum_months": 0})
    for r in rows:
        if not r["first_month"]:
            continue
        c = cohort[r["first_month"]]
        c["n"] += 1
        c["sum_months"] += r["active_months"]
        c["recur_ge2"] += 1 if r["active_months"] >= 2 else 0
        c["recur_ge3"] += 1 if r["active_months"] >= 3 else 0
    with open(OUT_DIR / "new_artist_retention.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["first_month", "new_artists", "recur_ge2_months", "recur_ge3_months",
                    "recur_ge2_pct", "avg_active_months"])
        for mo in sorted(cohort):
            c = cohort[mo]
            w.writerow([mo, c["n"], c["recur_ge2"], c["recur_ge3"],
                        round(c["recur_ge2"] / c["n"] * 100, 1),
                        round(c["sum_months"] / c["n"], 2)])

    # 汇总
    eff_rows = [r for r in rows if r["has_effective"]]
    by_cat = Counter(classify(r, drift_ids) for r in rows)
    by_src = Counter(r["s1_source"] for r in eff_rows if r["s1_source"])
    no_src = sum(1 for r in eff_rows if not r["s1_source"])  # 首触在 S3 窗，无入口字段
    overlap_old = sum(1 for r in eff_rows if r["name_seen_pre2026"])
    sum_eff_plays = sum(r["eff_plays"] for r in eff_rows)
    sum_annual = sum(r["all_plays_annual"] for r in rows)
    top_head = [dict(r, category=classify(r, drift_ids)) for r in eff_rows[:40]]

    summary = {
        "generated_at": datetime.datetime.now(TZ).replace(microsecond=0).isoformat(),
        "cutoff": CUTOFF_STR,
        "anchors": {"new_artists_published": len(universe), "new_artists_recompute": a_new_recompute,
                    "new_artists_effective_published": 605,
                    "new_artists_effective_recovered": eff_from_events,
                    "drift_ids": sorted(drift_ids),
                    "now_ids": len(ac["a_now"]), "prev_ids": len(ac["a_prev"])},
        "totals": {"profile_rows": len(rows), "effective_rows": len(eff_rows),
                   "sum_eff_plays_participate": sum_eff_plays,
                   "sum_annual_all_plays": sum_annual,
                   "name_seen_pre2026_among_effective": overlap_old},
        "distribution": {
            "eff_plays": {"max": max((r["eff_plays"] for r in eff_rows), default=0),
                          "ge15": sum(1 for r in eff_rows if r["eff_plays"] >= 15),
                          "ge10": sum(1 for r in eff_rows if r["eff_plays"] >= 10),
                          "le2": sum(1 for r in eff_rows if r["eff_plays"] <= 2)},
            "songs_eff": {"single": sum(1 for r in eff_rows if r["songs_eff"] == 1),
                          "ge3": sum(1 for r in eff_rows if r["songs_eff"] >= 3)},
            "by_category": dict(by_cat),
            "by_s1_source": dict(by_src),
            "effective_no_s1_source": no_src,
        },
        "top_effective": top_head,
        "checks": checks,
    }
    (OUT_DIR / "new_artist_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")

    print(json.dumps({"anchors": summary["anchors"], "totals": summary["totals"],
                      "distribution": summary["distribution"], "checks": checks,
                      "top15": [(r["artist_name"], r["eff_plays"], r["songs_eff"],
                                 r["active_months"], classify(r, drift_ids)) for r in eff_rows[:15]]},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
