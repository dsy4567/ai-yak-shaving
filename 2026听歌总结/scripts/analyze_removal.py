#!/usr/bin/env python3
"""方向①：精选歌单移除机制分析（只读 v1/v2 产物，不改它们）。

输入：data/replay/playlist_ever_members.csv、replay_effective_events.csv、
replay_song_summary_v2.csv（form_v2 供批次画像）
输出（data/replay/）：
- removal_song_level.csv   每首移除曲一行（246 行）
- removal_batches.csv      按 (removal_window_start, removal_window_end) 分组
- removal_summary.json     still_listening 首数/事件数等复现对照

口径（方案第 5 节）：
- 可观测日历 observable(d) = d ∈ [2024-09-22, 2026-06-05] ∪ [2026-09-03, 2026-12-20]
- pre_window  = [removal_window_start − 90d, removal_window_start]
- post_window = [removal_window_end, removal_window_end + 90d]（与 CUTOFF_DATE 取交）
- pre_class：不可观测（pre_obs_days<30）/ 早已停听 / 近期停听；窗口为空 → 窗口未知
- still_listening = post_events_any ≥ 1（移除窗口结束后全部有效事件，不限 90 天）
- 移除是内生的：禁止把 active vs removed 对比当结论（summary 里只存对照数字并注明）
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
OBS_SPANS = [
    (datetime.date(2024, 9, 22), datetime.date(2026, 6, 5)),
    (datetime.date(2026, 9, 3), datetime.date(2026, 12, 20)),
]
PRE_DAYS = 90
POST_DAYS = 90
BATCH_MIN = 5
# 人工归并名单（方案 7.1）：以「洛天依」开头的署名（含 洛天依Official、组合署名）计为洛天依系
LTY_PREFIX = "洛天依"


def dparse(s):
    return datetime.date.fromisoformat(s[:10])


def obs_days_between(a, b):
    """[a, b] 闭区间内的可观测自然日数。"""
    if a > b:
        return 0
    n = 0
    d = a
    while d <= b:
        for s, e in OBS_SPANS:
            if s <= d <= e:
                n += 1
                break
        d += datetime.timedelta(days=1)
    return n


def is_lty(artists):
    return int(any(a.strip().startswith(LTY_PREFIX) for a in (artists or "").split("/") if a.strip()))


def load_csv(name):
    with (REPLAY_DIR / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main():
    members = load_csv("playlist_ever_members.csv")
    events = load_csv("replay_effective_events.csv")
    songs_v2 = {int(r["song_id"]): r for r in load_csv("replay_song_summary_v2.csv")}

    removed = [m for m in members if m["membership_group"] == "removed"]
    ev_by_song = collections.defaultdict(list)
    for e in events:
        ev_by_song[int(e["song_id"])].append(e)

    rows = []
    for m in removed:
        sid = int(m["song_id"])
        evs = sorted(ev_by_song.get(sid, []), key=lambda e: e["date"])
        ws = m["removal_window_start"]
        we = m["removal_window_end"]
        row = {
            "song_id": sid,
            "song_name": m["song_name"],
            "artists": m["artists"],
            "removal_window_start": ws,
            "removal_window_end": we,
            "luotianoyi": is_lty(m["artists"]),
            "form_v2": songs_v2[sid]["form_v2"],
            "effective_total": songs_v2[sid]["effective_total"],
        }
        if ws:
            w_start = dparse(ws)
            pre_a = w_start - datetime.timedelta(days=PRE_DAYS)
            row["pre_window_start"] = pre_a.isoformat()
            row["pre_obs_days"] = obs_days_between(pre_a, w_start)
            pre_evs = [e for e in evs if pre_a.isoformat() <= e["date"] <= ws]
            row["pre_events"] = len(pre_evs)
            row["pre_active_days"] = len({e["date"] for e in pre_evs})
            before = [e["date"] for e in evs if e["date"] <= ws]
            if before:
                row["days_last_listen_to_removal"] = (w_start - dparse(before[-1])).days
            else:
                row["days_last_listen_to_removal"] = ""
        else:
            for k in ("pre_window_start", "pre_obs_days", "pre_events", "pre_active_days",
                      "days_last_listen_to_removal"):
                row[k] = ""
        if we:
            w_end = dparse(we)
            post_b = w_end + datetime.timedelta(days=POST_DAYS)
            row["post_window_end"] = post_b.isoformat()
            row["post_obs_days"] = obs_days_between(w_end, post_b)
            post_evs = [e for e in evs if we <= e["date"] <= row["post_window_end"]]
            row["post_events"] = len(post_evs)
            row["post_active_days"] = len({e["date"] for e in post_evs})
            any_evs = [e for e in evs if e["date"] >= we]
            row["post_events_any"] = len(any_evs)
            row["post_last_listen"] = any_evs[-1]["date"] if any_evs else ""
        else:
            for k in ("post_window_end", "post_obs_days", "post_events",
                      "post_active_days", "post_events_any", "post_last_listen"):
                row[k] = ""

        # pre_class
        if not ws:
            row["pre_class"] = "窗口未知"
        elif row["pre_obs_days"] < 30:
            row["pre_class"] = "不可观测"
        elif row["pre_events"] == 0 or (row["days_last_listen_to_removal"] != "" and row["days_last_listen_to_removal"] > 90):
            row["pre_class"] = "早已停听"
        else:
            row["pre_class"] = "近期停听"
        row["still_listening"] = 1 if row["post_events_any"] not in ("", 0, "0") else 0
        rows.append(row)

    # ---------- 批次 ----------
    def batch_key(r):
        return (r["removal_window_start"], r["removal_window_end"])

    groups = collections.defaultdict(list)
    for r in rows:
        groups[batch_key(r)].append(r)
    batch_rows = []
    for key, rs in sorted(groups.items(), key=lambda kv: (kv[0][0] or "0000", kv[0][1] or "0000")):
        label = "窗口未知" if key == ("", "") else ("批量清理" if len(rs) >= BATCH_MIN else "零星移除")
        med = lambda k: round(statistics.median([x[k] for x in rs if x[k] != ""]), 1) if any(x[k] != "" for x in rs) else ""
        fdist = collections.Counter(x["form_v2"] for x in rs)
        batch_rows.append({
            "removal_window_start": key[0],
            "removal_window_end": key[1],
            "batch_label": label,
            "n_songs": len(rs),
            "pre_obs_days_median": med("pre_obs_days"),
            "post_obs_days_median": med("post_obs_days"),
            "pre_events_median": med("pre_events"),
            "still_listening_n": sum(x["still_listening"] for x in rs),
            "still_listening_share": round(sum(x["still_listening"] for x in rs) / len(rs), 4),
            "luotianoyi_share": round(sum(x["luotianoyi"] for x in rs) / len(rs), 4),
            "form_v2_dist": json.dumps(dict(fdist), ensure_ascii=False),
        })

    cols = ["song_id", "song_name", "artists", "removal_window_start", "removal_window_end",
            "pre_window_start", "pre_obs_days", "pre_events", "pre_active_days",
            "days_last_listen_to_removal", "pre_class",
            "post_window_end", "post_obs_days", "post_events", "post_active_days",
            "post_events_any", "post_last_listen", "still_listening",
            "luotianoyi", "form_v2", "effective_total"]
    with (REPLAY_DIR / "removal_song_level.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    bcols = list(batch_rows[0].keys())
    with (REPLAY_DIR / "removal_batches.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=bcols, lineterminator="\n")
        w.writeheader()
        w.writerows(batch_rows)

    # ---------- summary ----------
    with_win = [r for r in rows if r["removal_window_end"]]
    still = [r for r in with_win if r["still_listening"] == 1]
    still_ev = sum(r["post_events_any"] for r in still)
    pre_cls = collections.Counter(r["pre_class"] for r in rows)
    # 三个陷阱的量化
    trap = {}
    for key, name in ((("2024-08-28", "2025-03-04"), "batch_2024_08_28"),
                      (("2026-05-07", "2026-05-15"), "batch_2026_05_07"),
                      (("2026-12-13", "2026-12-14"), "batch_2026_12_13"),
                      (("2025-06-29", "2025-08-17"), "batch_2025_06_29")):
        rs = groups.get(key, [])
        if rs:
            trap[name] = {
                "n": len(rs),
                "pre_obs_days_median": statistics.median([r["pre_obs_days"] for r in rs]),
                "post_obs_days_median": statistics.median([r["post_obs_days"] for r in rs]),
                "still_listening_share": round(sum(r["still_listening"] for r in rs) / len(rs), 4),
            }
    # 现役对照（不可当结论，仅存对照）
    act = [m for m in members if m["membership_group"] == "active"]
    act_med = statistics.median([int(songs_v2[int(m["song_id"])]["effective_total"]) for m in act if int(m["song_id"]) in songs_v2])
    rem_med = statistics.median([int(r["effective_total"]) for r in rows if r["effective_total"] != ""])

    summary = {
        "generated_at": C.now_iso(),
        "note": "移除是内生的（见方案 2/5.5）；all_listening 对比不可当结论。权重/阈值暂定。",
        "removed_total": len(rows),
        "window_unknown": sum(1 for r in rows if r["pre_class"] == "窗口未知"),
        "pre_class_dist": dict(pre_cls),
        "still_listening": {"songs": len(still), "events": still_ev,
                            "definition": "date >= removal_window_end 的有效事件（窗口未知 11 首不计）",
                            "baseline_check": {"songs": 72, "events": 149}},
        "batches": batch_rows,
        "traps": trap,
        "comparability_note": "still_listening 只能在 post_obs_days 充足的批次间比较；"
                              "2024-08-28 批 pre_window 完全在观测起点前；2026-05-07 批 post_window 大部分落在缺口",
        "endogeneity_reference_do_not_conclude": {
            "active_effective_total_median": act_med,
            "removed_effective_total_median": rem_med,
        },
        "rows": {"removal_song_level": len(rows), "removal_batches": len(batch_rows)},
    }
    (REPLAY_DIR / "removal_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
