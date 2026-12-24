#!/usr/bin/env python3
"""方向④⑤：口味结构、案例集、作息（含 S1 校时筛除）与事件锚点。

输入（只读）：data/replay/ 下 v1/v2 产物、removal_song_level.csv、
../music-taste/rpi-logs/runs_timed.jsonl（S1 校时状态）、
data/official_monthly_daily.csv / official_weekly.csv（缺口期官方聚合参考）
输出（data/replay/）：
- artist_profile.csv        艺人口径（歌曲级 + 事件级）与指标
- segment_cases.csv         三个案例榜单 top10（max_burst / max_sustain / effective_total）
- hour_profile.csv          按来源/范围/校时档位的小时分布
- anchor_overlap.csv        事件锚点与有效事件/官方聚合对照
- taste_rhythm_summary.json 集中度、夜间占比、校时档位统计、版本说明

口径（方案第 7 节）：
- 艺人按 `artists` 以 `/` 拆分；歌曲级（每首歌对每个歌手各计 1）与事件级（按有效事件加权）两种口径
- 洛天依Official 与 洛天依 不合并；另给人工归并的 洛天依系 / 中V系 合计（名单见常量）
- 校时：run_id = event_id.split('|')[0] join runs_timed.jsonl；主口径=仅 synced；
  rpi 仅 synced 剩余 <30% 立即退出（方案 10.3）
- 夜间 = 23:00–05:59；考前=rpi 2026-01-01～06-05，考后=official 2026-09-03～12-20，两源分开
- 锚点只做并列对照，不写因果；缺口期锚点用官方聚合（口径不同，不可与事件级混算）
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
RPI_MAIN_START = "2024-09-22"
RPI_MAIN_END = "2026-06-05"
OFFICIAL_START = "2026-09-03"

# 人工归并名单（方案 7.1）：报告需列出
LTY_PREFIX = "洛天依"   # 洛天依系：署名以「洛天依」开头（含 洛天依Official、组合署名）
# 中V系（广义中文虚拟歌手，2026-12-22 扩）：VOCALOID 中文声库（乐正/言和/星尘/心华/徵羽摩柯/墨清弦）
# + SynthV 中文声库（苍穹/诗岸/海伊/牧心/赤羽，Quadimension 系）+ 署名自带「虚拟歌手」标注的小鱼豆腐
# + 引擎署名特例：VOCALOID（用户确认计入，2026-12-22）
# + 厂牌特例：平行四界Quadimension（用户确认该厂牌署名歌曲均视为虚拟歌手演唱，2026-12-22）。
# 真人不计入：山新/鹿乃为真人；洛灵、苍苍为 P 主（2026-12-22 核实）；
# 忘川风华录不含声库署名的歌不计入（用户确认，2026-12-22）。
ZHONGV_PREFIXES = ("乐正", "言和", "星尘", "心华", "徵羽摩柯", "墨清弦",
                   "苍穹", "诗岸", "海伊", "牧心", "赤羽", "小鱼豆腐",
                   "平行四界", "VOCALOID")
NIGHT_START, NIGHT_END = 23, 6          # 23:00–05:59
SYNC_MIN_SHARE = 0.30                    # 校时筛除后剩余 <30% 停止

ANCHORS = [
    ("春节假期（B 站听歌为主）", "2026-02-15", "2026-02-23",
     "全程 B 站听歌，网易云侧记录缺失不代表未听；除夕仅 13 分钟、初一～初五 0"),
    ("考前最后一次明显听歌", "2026-06-02", "2026-06-04",
     "正常听歌，含少量被动推荐的高考主题曲；官方月报 6/2–6/4 数据由联网树莓派上报"),
    ("洛天依生日会（城市B）", "2026-07-12", "2026-07-12",
     "期间全程 B 站挂后台正常听歌；大部分落在缺口，事件级无数据"),
    ("《风之子》作为睡眠曲（仅此一天）", "2026-07-28", "2026-07-28",
     "用户回忆+官方月报佐证；7 月 103 次大头在 7/28；落在缺口，用官方聚合参考"),
    ("成都-城市B行", "2026-07-29", "2026-08-08",
     "赶路听歌/一起听/演唱会/春熙路戒断循环；落在缺口，用官方聚合参考"),
    ("洛天依演唱会（成都）", "2026-08-01", "2026-08-01",
     "演出前同好播放《Boys&Friends》《三千烛华夜(乐正绫ver.)》听歌识曲入精选歌单"),
    ("春熙路戒断循环", "2026-08-03", "2026-08-03",
     "高强度单曲循环《风之子》《但我讨厌摇滚乐》，戒断反应最严重时期"),
    ("《窗》/《中华纯白娘》", "2026-12-04", "2026-12-06", "考后官方事件级可观测"),
]


def dparse(s):
    return datetime.date.fromisoformat(s[:10])


def load_csv(name):
    with (REPLAY_DIR / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def is_lty(artists):
    return any(a.strip().startswith(LTY_PREFIX) for a in artists.split("/") if a.strip())


def is_zhongv(artists):
    return any(a.strip().startswith(ZHONGV_PREFIXES) for a in artists.split("/") if a.strip())


def artist_split(artists):
    return [a.strip() for a in artists.split("/") if a.strip()]


def main():
    members = load_csv("playlist_ever_members.csv")
    events = load_csv("replay_effective_events.csv")
    segs_v2 = load_csv("replay_segments_v2.csv")
    songs_v2 = load_csv("replay_song_summary_v2.csv")
    removal = load_csv("removal_song_level.csv")

    songs_by_id = {int(r["song_id"]): r for r in songs_v2}
    ev_by_song = collections.defaultdict(list)
    for e in events:
        ev_by_song[int(e["song_id"])].append(e)
    seg_by_song = collections.defaultdict(list)
    for s in segs_v2:
        if s["is_reread_segment"] == "1":
            seg_by_song[int(s["song_id"])].append(s)
    removal_by_id = {int(r["song_id"]): r for r in removal}

    # ---------- 7.1 口味结构 ----------
    def metrics_for(filter_fn):
        song_ids = [int(m["song_id"]) for m in members if filter_fn(m["artists"])]
        sid_set = set(song_ids)
        evs = [e for e in events if int(e["song_id"]) in sid_set]
        segs = [s for sid in sid_set for s in seg_by_song.get(sid, [])]
        bs = [float(s["burst"]) for s in segs if s["burst"] != ""]
        sus = [float(s["sustain"]) for s in segs if s["sustain"] != ""]
        rem = [removal_by_id[sid] for sid in sid_set if sid in removal_by_id]
        still_n = sum(1 for r in rem if r["still_listening"] == "1")
        fdist = collections.Counter(songs_by_id[sid]["form_v2"] for sid in song_ids)
        return {
            "n_songs": len(song_ids),
            "n_events": len(evs),
            "n_reread_segments": len(segs),
            "mean_burst": round(statistics.mean(bs), 2) if bs else "",
            "mean_sustain": round(statistics.mean(sus), 2) if sus else "",
            "form_v2_dist": json.dumps(dict(fdist), ensure_ascii=False, sort_keys=True),
            "removed_n": len(rem),
            "removed_still_listening_n": still_n,
            "removed_still_listening_share": round(still_n / len(rem), 4) if rem else "",
        }

    artist_rows = []
    art_counter = collections.Counter()
    for m in members:
        for a in artist_split(m["artists"]):
            art_counter[a] += 1
    for a, _n in art_counter.most_common():
        row = {"artist": a, "is_manual_merge": 0,
               "luotianoyi_merged": 0, "zhongv_merged": 0}
        row.update(metrics_for(lambda art, _a=a: _a in artist_split(art)))
        artist_rows.append(row)
    for label, fn, lty, zv in (
            ("洛天依系（人工归并）", is_lty, 1, 0),
            ("中V系（人工归并）", is_zhongv, 0, 1)):
        row = {"artist": label, "is_manual_merge": 1,
               "luotianoyi_merged": lty, "zhongv_merged": zv}
        row.update(metrics_for(fn))
        artist_rows.append(row)

    acols = ["artist", "n_songs", "n_events", "n_reread_segments", "mean_burst",
             "mean_sustain", "form_v2_dist", "removed_n", "removed_still_listening_n",
             "removed_still_listening_share", "is_manual_merge", "luotianoyi_merged",
             "zhongv_merged"]
    with (REPLAY_DIR / "artist_profile.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=acols, lineterminator="\n")
        w.writeheader()
        w.writerows(artist_rows)

    # 集中度（事件级，个体艺人）
    tot_ev = sum(r["n_events"] for r in artist_rows if not r["is_manual_merge"])
    ranked = sorted([r for r in artist_rows if not r["is_manual_merge"]],
                    key=lambda r: r["n_events"], reverse=True)
    top_share = lambda k: round(sum(r["n_events"] for r in ranked[:k]) / tot_ev, 4)
    hhi = round(sum((r["n_events"] / tot_ev) ** 2 for r in ranked), 6)

    # ---------- 7.2 案例集 ----------
    def song_line(r):
        sid = int(r["song_id"])
        evs = sorted(ev_by_song.get(sid, []), key=lambda e: e["ts"])
        entries = collections.Counter(e["playlist_entry"] for e in evs)
        top3 = "；".join(f"{k}({v})" for k, v in entries.most_common(3))
        n_loop = sum(1 for e in evs if e["loop_suspect"] == "1")
        n_rpi = sum(1 for e in evs if e["source"] == "rpi")
        return {
            "song_id": sid,
            "song_name": r["song_name"],
            "artists": r["artists"],
            "form_v2": r["form_v2"],
            "first_listen_date": r["first_listen_date"],
            "last_listen_date": r["last_listen_date"],
            "effective_total": r["effective_total"],
            "total_active_days": r["total_active_days"],
            "n_reread_segments": r["n_reread_segments"],
            "top3_playlist_entry": top3,
            "loop_suspect_share": round(n_loop / n_rpi, 4) if n_rpi else "",
            "last_segment_censored": r["last_segment_censored"],
        }

    case_rows = []
    for metric in ("max_burst", "max_sustain", "effective_total"):
        cand = [r for r in songs_v2 if r[metric] != ""]
        for r in sorted(cand, key=lambda x: float(x[metric]), reverse=True)[:10]:
            row = {"list_by": metric}
            row.update(song_line(r))
            row[metric] = r[metric]
            case_rows.append(row)
    ccols = ["list_by", "song_id", "song_name", "artists", "form_v2",
             "first_listen_date", "last_listen_date", "effective_total",
             "total_active_days", "n_reread_segments", "top3_playlist_entry",
             "loop_suspect_share", "last_segment_censored",
             "max_burst", "max_sustain"]
    with (REPLAY_DIR / "segment_cases.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=ccols, lineterminator="\n")
        w.writeheader()
        w.writerows(case_rows)

    # 已知候选复现对照
    cand_check = {}
    for name, d1, d2, n in (("海浪SeaWaves", "2026-01-10", "2026-01-12", 15),
                            ("窗", "2026-12-05", "2026-12-06", 19),
                            ("pno-cs", "2025-06-16", "2025-06-17", 7),
                            ("初音ミクの消失", "2024-12-27", "2024-12-27", 3),
                            ("Shelter", "2025-08-28", "2025-08-28", 7)):
        hits = []
        for sid, evs in ev_by_song.items():
            if name not in (songs_by_id[sid]["song_name"] if sid in songs_by_id else ""):
                continue
            seg_ev = [e for e in evs if d1 <= e["date"] <= d2]
            if seg_ev:
                hits.append({"song_id": sid,
                             "song_name": songs_by_id[sid]["song_name"],
                             "n_events": len(seg_ev)})
        cand_check[f"{name} {d1}~{d2}"] = {"expected_n": n, "found": hits}

    # ---------- 7.3 作息（含校时筛除） ----------
    run_state, run_jumps = {}, {}
    for line in (C.RPI_LOGS / "runs_timed.jsonl").open(encoding="utf-8"):
        r = json.loads(line)
        run_state[r["run_id"]] = r.get("state", "")
        run_jumps[r["run_id"]] = r.get("jumps") or []

    def night(h):
        return h >= NIGHT_START or h < NIGHT_END

    scopes = [
        ("rpi", "全量(2024-09-22~2026-06-05)", RPI_MAIN_START, RPI_MAIN_END),
        ("rpi", "考前(2026-01-01~2026-06-05)", "2026-01-01", RPI_MAIN_END),
        ("official", "考后(2026-09-03~2026-12-20)", OFFICIAL_START, C.CUTOFF_STR),
    ]
    tiers = ["全量", "仅synced", "仅synced且无jumps"]

    hour_rows = []
    night_stats = {}
    tier_stats = {}
    for source, scope_label, d1, d2 in scopes:
        evs = [e for e in events if e["source"] == ("rpi" if source == "rpi" else "official_history")
               and d1 <= e["date"] <= d2]
        for tier in tiers:
            if source != "rpi" and tier != "全量":
                continue
            if source == "rpi":
                if tier == "全量":
                    sub = evs
                elif tier == "仅synced":
                    sub = [e for e in evs if run_state.get(e["event_id"].split("|")[0]) == "synced"]
                else:
                    sub = [e for e in evs if run_state.get(e["event_id"].split("|")[0]) == "synced"
                           and not run_jumps.get(e["event_id"].split("|")[0])]
            else:
                sub = evs
            tier_key = tier if source == "rpi" else "全量(官方无校时数据)"
            n = len(sub)
            n_night = sum(1 for e in sub if night(int(e["hour"])))
            if source == "rpi" and tier != "全量":
                share = n / len(evs) if evs else 0
                tier_stats[f"{scope_label}|{tier}"] = {"n": n, "share_of_scope": round(share, 4)}
            if n == 0:
                continue
            per_hour = collections.Counter(int(e["hour"]) for e in sub)
            for h in range(24):
                hour_rows.append({
                    "source": source, "scope": scope_label, "time_tier": tier_key,
                    "hour": h, "n_events": per_hour.get(h, 0),
                    "hour_share": round(per_hour.get(h, 0) / n, 4),
                })
            night_stats[f"{scope_label}|{tier_key}"] = {
                "n_events": n, "night_share": round(n_night / n, 4)}
        # rpi 剩余比例检查
        if source == "rpi":
            synced_n = tier_stats[f"{scope_label}|仅synced"]["n"]
            if synced_n < SYNC_MIN_SHARE * len(evs):
                print(f"STOP: 校时筛除后 rpi 事件剩余 {synced_n}/{len(evs)} <30%")
                sys.exit(1)

    with (REPLAY_DIR / "hour_profile.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["source", "scope", "time_tier", "hour",
                                          "n_events", "hour_share"], lineterminator="\n")
        w.writeheader()
        w.writerows(hour_rows)

    # ---------- 7.4 事件锚点 ----------
    official_daily = {}
    with (C.DATA_DIR / "official_monthly_daily.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            official_daily[r["date"]] = int(r["duration_min"])
    weekly = list(csv.DictReader((C.DATA_DIR / "official_weekly.csv").open(encoding="utf-8", newline="")))

    anchor_rows = []
    for name, d1, d2, note in ANCHORS:
        a, b = dparse(d1), dparse(d2)
        evs = [e for e in events if a.isoformat() <= e["date"] <= b.isoformat()]
        sid_count = collections.Counter(int(e["song_id"]) for e in evs)
        top_songs = "；".join(f"{songs_by_id[sid]['song_name']}({n})" for sid, n in sid_count.most_common(3))
        in_obs = (a <= dparse(RPI_MAIN_END) and b >= dparse(RPI_MAIN_START)) or \
                 (a <= dparse(C.CUTOFF_STR) and b >= dparse(OFFICIAL_START))
        ref_days = {}
        d = a
        while d <= b:
            if d.isoformat() in official_daily:
                ref_days[d.isoformat()] = official_daily[d.isoformat()]
            d += datetime.timedelta(days=1)
        ref_total = sum(ref_days.values())
        wl = [w for w in weekly if w["has_data"] == "1" and not (dparse(w["week_end"]) < a or dparse(w["week_start"]) > b)]
        week_txt = "；".join(f"{w['week_label']} {w['play_minutes']}min" for w in wl) if wl else ""
        anchor_rows.append({
            "anchor": name,
            "date_start": d1,
            "date_end": d2,
            "in_observable_calendar": 1 if in_obs else 0,
            "n_effective_events": len(evs),
            "n_songs": len(sid_count),
            "top_songs": top_songs,
            "official_daily_ref_minutes": ref_total if ref_total else "",
            "official_daily_ref_detail": json.dumps(ref_days, ensure_ascii=False) if ref_days else "",
            "official_weekly_ref": week_txt,
            "note": note,
        })
    with (REPLAY_DIR / "anchor_overlap.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(anchor_rows[0].keys()), lineterminator="\n")
        w.writeheader()
        w.writerows(anchor_rows)

    # ---------- 版本说明 ----------
    version_notes = []
    for sid in (1496783181, 1498595225, 2699191545):
        r = songs_by_id.get(sid)
        if r:
            version_notes.append({"song_id": sid, "song_name": r["song_name"],
                                  "artists": r["artists"], "effective_total": r["effective_total"],
                                  "form_v2": r["form_v2"]})
    for r in songs_v2:
        if "光与影的对白" in r["song_name"]:
            version_notes.append({"song_id": r["song_id"], "song_name": r["song_name"],
                                  "artists": r["artists"], "effective_total": r["effective_total"],
                                  "form_v2": r["form_v2"]})

    summary = {
        "generated_at": C.now_iso(),
        "concentration_event_level": {
            "top1": top_share(1), "top5": top_share(5), "top10": top_share(10), "hhi": hhi,
            "top5_artists": [r["artist"] for r in ranked[:5]],
            "note": "个体艺人口径；洛天依Official 与 洛天依 不合并",
        },
        "night_share": night_stats,
        "night_definition": "23:00–05:59（含 23 点与 0–5 点）",
        "sync_tier_stats": tier_stats,
        "sync_main_tier": "仅synced",
        "anchor_rows": anchor_rows,
        "candidate_case_check": cand_check,
        "version_notes": version_notes,
        "version_note_text": "两版《海浪SeaWaves》（1496783181/1498595225）、2699191545（pno-cs，云盘单曲）"
                             "与《光与影的对白》按独立 song_id 统计，不合并",
        "rows": {"artist_profile": len(artist_rows), "segment_cases": len(case_rows),
                 "hour_profile": len(hour_rows), "anchor_overlap": len(anchor_rows)},
    }
    (REPLAY_DIR / "taste_rhythm_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(json.dumps({k: summary[k] for k in ("concentration_event_level", "night_share",
                                              "sync_tier_stats")}, ensure_ascii=False, indent=2))
    print("--- 候选案例对照 ---")
    print(json.dumps(cand_check, ensure_ascii=False, indent=2)[:1200])
    print("--- 版本说明 ---")
    print(json.dumps(version_notes, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
