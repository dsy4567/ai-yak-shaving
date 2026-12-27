#!/usr/bin/env python3
"""构建「精选歌单复听」专题的处理后数据（写入 data/replay/）。

输入（只读）：
- data/replay/playlist_current.json   现役精选歌单 8219428260（fetch_replay_playlists.js 抓取）
- data/replay/playlist_removed.json   已移除歌单 18726345188（rm from ...）
- ../music-taste/rpi-logs/actions.jsonl        树莓派全量动作（play_track）
- ../music-taste/rpi-logs/play_activity.jsonl  树莓派 presence
- ../music-taste/rpi-logs/playlist_snapshots.jsonl  歌单历史快照（日志/备份/site）
- ../music-taste/raw/daily/playlist-8219428260/*.json 12-07 起逐日快照
- data/official_history_events.csv             官方逐条事件（截止 2026-12-20）

输出（data/replay/）：
- playlist_ever_members.csv
- playlist_snapshot_index.csv
- replay_effective_events.csv
- replay_segments.csv
- replay_song_summary.csv
- replay_build_summary.json

用法：
- 默认（全量口径）：`python scripts/build_replay_dataset.py`，起点 2024-09-22，输出到 data/replay/
- 单年切片：`python scripts/build_replay_dataset.py --start 2026-01-01`，
  输出到 data/replay/y2026/（不覆盖全量产物）

口径：
- 成员集合 = 现役 ∪ 移除 ∪ 历史快照见过但两张当前歌单都没有的条目（标记 unlisted）；
  另有用户确认仍在现役歌单的云盘单曲（如 pno-cs，匿名 API 不可见），按 active 计入。
  成员集合与歌单状态**不随 --start 变化**（歌单是"当前状态"，没有年份维度）
- 有效收听：树莓派 play_track 且 listened_sec >= 30 且 presence != passive，日期落在
  [start, 2026-06-05] 连续主段；官方逐条 effective == 1，日期落在 [start, 2026-12-20]。
  播放归属为全入口。--start 只截事件，不改段/打分算法
- loop_suspect 在截断前按 run 内全量动作序列判定，跨 --start 边界的第一条播放语义不变
- 播放段：同一首歌有效收听按时间排序，相邻有效收听自然日差 <= 3 天并入同段，否则开新段。
- 复听段：段内有效收听次数 P >= 2；单听段 P == 1。
- 段级得分（仅复听段）：S = 100 * (0.4*D + 0.3*H + 0.3*min(L,30)/30)
  D = 活跃天数 / 段覆盖自然日数(L)，H = 单日有效次数>=3 的天数 / 活跃天数。
- 歌级长期分类：按复听段数 R、首末有效收听总跨度 T 天分类（见 classify_song）。
"""
import argparse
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
RPI_LOGS = C.RPI_LOGS
RPI_ACTIONS = RPI_LOGS / "actions.jsonl"
RPI_PRESENCE = RPI_LOGS / "play_activity.jsonl"
RPI_SNAPSHOTS = RPI_LOGS / "playlist_snapshots.jsonl"
DAILY_DIR = C.OLD_ROOT / "raw" / "daily" / "playlist-8219428260"
OFFICIAL_EVENTS = C.DATA_DIR / "official_history_events.csv"
CURRENT_JSON = REPLAY_DIR / "playlist_current.json"
REMOVED_JSON = REPLAY_DIR / "playlist_removed.json"

PLAYLIST_PID = 8219428260
RPI_MAIN_START = "2024-09-22"
RPI_MAIN_END = "2026-06-05"
LISTEN_MIN_SEC = 30
SEGMENT_GAP_DAYS = 3
LENGTH_CAP_DAYS = 30
WEIGHTS = {"D": 0.4, "H": 0.3, "L": 0.3}
BANDS = [(70, "高强度"), (50, "中强"), (30, "低强"), (0, "零星")]
LONG_MIN_SPAN = 30
LONG_FULL_SPAN = 180
LONG_FULL_R = 3

# 云盘上传、没有公开对应条目的单曲：用户 2026-12-21 确认仍在现役精选歌单，
# 但匿名 API（playlist_track_all）不返回这类私有云盘曲目。按现役成员计入，
# 不参与匿名歌单的排序位置；元数据用 RPi 日志里的歌名兜底。
CLOUD_ONLY_ACTIVE_IDS = {2699191545}  # pno-cs（旧项目别名：光与影的对白数字藏品版）


def q(a, p):
    if not a:
        return None
    a = sorted(a)
    return a[min(len(a) - 1, int(len(a) * p))]


def dparse(s):
    return datetime.date.fromisoformat(s[:10])


def band_of(score):
    for th, name in BANDS:
        if score >= th:
            return name
    return "零星"


def load_playlist(path):
    d = json.loads(path.read_text(encoding="utf-8"))
    songs = {}
    order = {}
    for i, s in enumerate(d["songs"], 1):
        songs[s["id"]] = {
            "song_id": s["id"],
            "song_name": s.get("name") or "",
            "artists": "/".join(s.get("artists") or []),
            "album": s.get("album") or "",
            "duration_ms": s.get("duration_ms") if s.get("duration_ms") is not None else "",
        }
        order[s["id"]] = i
    return d, songs, order


def load_snapshot_history():
    """返回 (states, snapshot_index_rows)。

    states: 每个快照状态 {date, source, ids(set)}；同日多状态都保留（fresh 最后）。
    """
    states = []
    for line in RPI_SNAPSHOTS.open(encoding="utf-8"):
        r = json.loads(line)
        if r.get("pid") != PLAYLIST_PID or not r.get("ids"):
            continue
        date = (r.get("date") or r.get("t_real") or r.get("t_nominal") or "")[:10]
        if not date:
            continue
        states.append({"date": date, "source": r.get("source") or "", "ids": set(r["ids"])})
    if DAILY_DIR.exists():
        for f in sorted(DAILY_DIR.glob("*.json")):
            d = json.loads(f.read_text(encoding="utf-8"))
            states.append({"date": d["date"], "source": "daily", "ids": set(d["track_ids"])})
    states.sort(key=lambda s: (s["date"], 0 if s["source"] != "fresh_api" else 1))
    idx = []
    for s in states:
        idx.append({"snapshot_date": s["date"], "source": s["source"], "n_ids": len(s["ids"])})
    return states, idx


def main(argv=None):
    ap = argparse.ArgumentParser(description="精选歌单复听数据集构建（支持单年切片）")
    ap.add_argument("--start", default=RPI_MAIN_START,
                    help=f"事件起始日（默认 {RPI_MAIN_START}，即全量口径）")
    ap.add_argument("--out-dir", default=None,
                    help="输出目录（默认全量写 data/replay/，切片写 data/replay/y<年>/）")
    ap.add_argument("--members-from", default=None,
                    help="冻结成员集合：只保留该目录 playlist_ever_members.csv 里的 song_id。"
                         "歌单成员是每日滚动快照，切片复算若要与全量报告同底，需指向 data/replay/")
    args = ap.parse_args(argv)
    start = args.start
    out_dir = pathlib.Path(args.out_dir) if args.out_dir else (
        REPLAY_DIR if start == RPI_MAIN_START else REPLAY_DIR / f"y{start[:4]}")
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"[window] start={start} → 输出 {C.rel(out_dir)}")

    cur_meta, cur_songs, cur_order = load_playlist(CURRENT_JSON)
    rm_meta, rm_songs, _rm_order = load_playlist(REMOVED_JSON)
    anon_cur_ids = set(cur_songs)
    cur_ids = anon_cur_ids | set(CLOUD_ONLY_ACTIVE_IDS)
    rm_ids = set(rm_songs)

    states, snapshot_idx = load_snapshot_history()
    # 历史快照（不含 fresh）里出现过的全部 ID
    seen_hist = set()
    for s in states:
        seen_hist |= s["ids"]
    unlisted_ids = seen_hist - cur_ids - rm_ids

    # fresh 匿名抓取作为一个最新状态追加（只含匿名 API 实际返回的曲目）
    states.append({"date": cur_meta["fetched_at"][:10], "source": "fresh_api", "ids": anon_cur_ids})
    snapshot_idx.append({
        "snapshot_date": cur_meta["fetched_at"][:10],
        "source": "fresh_api",
        "n_ids": len(anon_cur_ids),
    })
    # 去掉历史状态里同一天完全重复的 daily/log 重复点？保留索引，成员时间用日期集合即可

    ever_ids = sorted(cur_ids | rm_ids | unlisted_ids)
    if args.members_from:
        freeze_dir = pathlib.Path(args.members_from)
        with (freeze_dir / "playlist_ever_members.csv").open(encoding="utf-8", newline="") as f:
            frozen = {int(r["song_id"]) for r in csv.DictReader(f)}
        dropped = [i for i in ever_ids if i not in frozen]
        ever_ids = [i for i in ever_ids if i in frozen]
        print(f"[members] 冻结成员集合 {C.rel(freeze_dir)}：保留 {len(ever_ids)} 首，"
              f"剔除 {len(dropped)} 首（歌单快照晚于冻结日新增）")
    ever_ids_set = set(ever_ids)

    # ---------- 读取树莓派动作：存在感 + 有效事件 + 名称兜底 + 循环标记 ----------
    presence = {}
    for line in RPI_PRESENCE.open(encoding="utf-8"):
        r = json.loads(line)
        presence[(r.get("run"), r.get("seq"))] = r.get("presence")

    name_fallback = collections.defaultdict(collections.Counter)
    events = []
    prev_play = {}  # run -> (song_id, seq)

    with RPI_ACTIONS.open(encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            r = json.loads(line)
            if r.get("action") != "play_track":
                continue
            run = r.get("run")
            seq = r.get("seq")
            sid = r.get("song_id")
            prev = prev_play.get(run)
            same_prev_auto = (
                prev is not None
                and sid is not None
                and prev[0] == sid
                and r.get("cause") == "auto_advance"
            )
            prev_play[run] = (sid, seq)
            if sid not in ever_ids_set:
                continue
            if r.get("song"):
                name_fallback[sid][r["song"]] += 1
            ts = r.get("ts") or ""
            date = ts[:10]
            if not (start <= date <= RPI_MAIN_END):
                continue
            sec = r.get("listened_sec")
            if sec is None or sec < LISTEN_MIN_SEC:
                continue
            pres = presence.get((run, seq))
            if pres == "passive":
                continue
            events.append({
                "source": "rpi",
                "event_id": f"{run}|{seq}",
                "song_id": sid,
                "song_name": r.get("song") or "",
                "ts": ts,
                "date": date,
                "hour": int(ts[11:13]) if len(ts) >= 13 else "",
                "device": "rpi",
                "playlist_entry": r.get("playlist") or "",
                "listened_sec": sec,
                "cause": r.get("cause") or "",
                "presence": pres or "",
                "loop_suspect": 1 if same_prev_auto else 0,
                "raw_ref": f"{C.rel(RPI_ACTIONS)}:L{lineno}",
            })

    with OFFICIAL_EVENTS.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if row.get("effective") != "1":
                continue
            try:
                sid = int(row["song_id"])
            except (TypeError, ValueError):
                continue
            if sid not in ever_ids_set:
                continue
            if row.get("song_name"):
                name_fallback[sid][row["song_name"]] += 1
            if row["date"] > C.CUTOFF_STR or row["date"] < start:
                continue
            events.append({
                "source": "official_history",
                "event_id": row["event_id"],
                "song_id": sid,
                "song_name": row["song_name"],
                "ts": row["ts"],
                "date": row["date"],
                "hour": row["hour"],
                "device": row["device"],
                "playlist_entry": "official",
                "listened_sec": "",
                "cause": "",
                "presence": "",
                "loop_suspect": "",
                "raw_ref": row["raw_ref"],
            })

    events.sort(key=lambda e: (e["ts"], e["source"], e["event_id"]))
    # 校验唯一键
    dup_keys = len(events) - len({(e["source"], e["event_id"]) for e in events})

    # ---------- 歌单成员表 ----------
    hist_dates = sorted({s["date"] for s in states if s["source"] != "fresh_api"})
    fresh_date = cur_meta["fetched_at"][:10]

    # 按日期聚合 presence（同日多状态：只要任一无此歌即视为当日不在？保留简单日期集合取并集）
    presence_by_date = collections.defaultdict(set)
    for s in states:
        presence_by_date[s["date"]] |= s["ids"]

    members = []
    for sid in ever_ids:
        meta = cur_songs.get(sid) or rm_songs.get(sid)
        if meta is None:
            # 元数据兜底：树莓派歌名 / 官方名
            name = name_fallback[sid].most_common(1)[0][0] if name_fallback.get(sid) else ""
            meta = {"song_id": sid, "song_name": name, "artists": "", "album": "", "duration_ms": ""}
        in_cur = sid in cur_ids
        in_rm = sid in rm_ids
        if in_cur and in_rm:
            group = "overlap"
        elif in_cur:
            group = "active"
        elif in_rm:
            group = "removed"
        else:
            group = "unlisted"

        present_dates = sorted(d for d, ids in presence_by_date.items() if sid in ids)
        first_seen = present_dates[0] if present_dates else ""
        last_seen = present_dates[-1] if present_dates else ""

        win_start = win_end = ""
        note = ""
        if sid in CLOUD_ONLY_ACTIVE_IDS:
            note = "云盘上传单曲：用户确认在现役歌单，匿名 API 不返回（无公开对应条目）；旧项目别名：光与影的对白数字藏品版"
        if group == "active":
            pass
        else:
            if last_seen:
                win_start = last_seen
                later_absent = [d for d in (hist_dates + [fresh_date]) if d > last_seen and sid not in presence_by_date.get(d, set())]
                if not later_absent and (not in_cur or sid not in presence_by_date.get(fresh_date, set())):
                    # fresh 里也不在（同日手动清理）或后续无快照：给 fresh 日期
                    if fresh_date >= last_seen and sid not in cur_ids:
                        later_absent = [fresh_date]
                win_end = later_absent[0] if later_absent else ""
            else:
                note = "从未出现在历史快照（添加/删除时间未知）"
            if group == "unlisted":
                note = "历史快照见过，但当前现役与移除歌单都没有（待核，疑似漏列/特殊条目）"
            if group == "overlap":
                note = "同时出现在现役与移除歌单"
        members.append({
            "song_id": sid,
            "song_name": meta["song_name"],
            "artists": meta["artists"],
            "album": meta["album"],
            "duration_ms": meta["duration_ms"],
            "membership_group": group,
            "in_current": 1 if in_cur else 0,
            "in_removed_playlist": 1 if in_rm else 0,
            "order_in_current": cur_order.get(sid, ""),
            "visible_in_anonymous_fetch": 1 if (sid in anon_cur_ids or sid in rm_ids) else 0,
            "snapshot_first_seen": first_seen,
            "snapshot_last_seen": last_seen,
            "snapshot_dates_present": len(present_dates),
            "removal_window_start": win_start,
            "removal_window_end": win_end,
            "note": note,
        })
    members_by_id = {m["song_id"]: m for m in members}

    # ---------- 播放段 ----------
    ev_by_song = collections.defaultdict(list)
    for e in events:
        ev_by_song[e["song_id"]].append(e)
    for sid in ev_by_song:
        ev_by_song[sid].sort(key=lambda e: (e["ts"], e["source"], e["event_id"]))

    segments = []
    segs_by_song = collections.defaultdict(list)
    for m in members:
        sid = m["song_id"]
        evs = ev_by_song.get(sid, [])
        if not evs:
            continue
        raw_segs = []
        cur = []
        for e in evs:
            if not cur:
                cur = [e]
                continue
            if (dparse(e["date"]) - dparse(cur[-1]["date"])).days <= SEGMENT_GAP_DAYS:
                cur.append(e)
            else:
                raw_segs.append(cur)
                cur = [e]
        if cur:
            raw_segs.append(cur)
        for idx, seg_evs in enumerate(raw_segs, 1):
            dates = sorted({e["date"] for e in seg_evs})
            per_day = collections.Counter(e["date"] for e in seg_evs)
            L = (dparse(dates[-1]) - dparse(dates[0])).days + 1
            A = len(dates)
            P = len(seg_evs)
            D = A / L
            days_ge3 = sum(1 for v in per_day.values() if v >= 3)
            H = days_ge3 / A if A else 0.0
            n_rpi = sum(1 for e in seg_evs if e["source"] == "rpi")
            n_off = sum(1 for e in seg_evs if e["source"] == "official_history")
            sources = "both" if (n_rpi and n_off) else ("rpi" if n_rpi else "official_history")
            cutoff = RPI_MAIN_END if sources == "rpi" else (C.CUTOFF_STR if sources == "official_history" else C.CUTOFF_STR)
            censored = 1 if (dparse(cutoff) - dparse(dates[-1])).days <= SEGMENT_GAP_DAYS else 0
            is_reread = 1 if P >= 2 else 0
            if is_reread:
                score = 100 * (WEIGHTS["D"] * D + WEIGHTS["H"] * H + WEIGHTS["L"] * min(L, LENGTH_CAP_DAYS) / LENGTH_CAP_DAYS)
                score = round(score, 2)
                band = band_of(score)
            else:
                score = ""
                band = "单听段"
            rec = {
                "song_id": sid,
                "song_name": m["song_name"],
                "seg_index": idx,
                "start_date": dates[0],
                "end_date": dates[-1],
                "start_ts": seg_evs[0]["ts"],
                "end_ts": seg_evs[-1]["ts"],
                "L_days": L,
                "active_days": A,
                "effective_plays": P,
                "density": round(D, 4),
                "days_ge3": days_ge3,
                "share_ge3": round(H, 4),
                "max_plays_day": max(per_day.values()),
                "n_rpi": n_rpi,
                "n_official": n_off,
                "sources": sources,
                "is_reread_segment": is_reread,
                "score_seg": score,
                "band": band,
                "censored": censored,
            }
            segments.append(rec)
            segs_by_song[sid].append(rec)

    # ---------- 歌曲汇总 ----------
    song_rows = []
    for m in members:
        sid = m["song_id"]
        evs = ev_by_song.get(sid, [])
        segs = segs_by_song.get(sid, [])
        reread = [s for s in segs if s["is_reread_segment"] == 1]
        dates = sorted({e["date"] for e in evs})
        first_d = dates[0] if dates else ""
        last_d = dates[-1] if dates else ""
        T = (dparse(last_d) - dparse(first_d)).days + 1 if dates else ""
        R = len(reread)
        if not evs:
            song_type = "无有效收听"
        elif R == 0:
            song_type = "未复听"
        elif R == 1:
            song_type = "一次性复听"
        elif T >= LONG_FULL_SPAN and R >= LONG_FULL_R:
            song_type = "长线型"
        elif T >= LONG_MIN_SPAN:
            song_type = "回潮型"
        else:
            song_type = "短期多段"
        gaps = []
        for a, b in zip(reread, reread[1:]):
            gaps.append((dparse(b["start_date"]) - dparse(a["end_date"])).days)
        scores = [s["score_seg"] for s in reread if s["score_seg"] != ""]
        song_rows.append({
            "song_id": sid,
            "song_name": m["song_name"],
            "artists": m["artists"],
            "membership_group": m["membership_group"],
            "snapshot_last_seen": m["snapshot_last_seen"],
            "removal_window_start": m["removal_window_start"],
            "removal_window_end": m["removal_window_end"],
            "effective_total": len(evs),
            "effective_rpi": sum(1 for e in evs if e["source"] == "rpi"),
            "effective_official": sum(1 for e in evs if e["source"] == "official_history"),
            "first_listen_date": first_d,
            "last_listen_date": last_d,
            "total_active_days": len(dates),
            "n_segments": len(segs),
            "n_single_segments": sum(1 for s in segs if s["is_reread_segment"] == 0),
            "n_reread_segments": R,
            "span_days": T,
            "first_reread_date": reread[0]["start_date"] if reread else "",
            "last_reread_date": reread[-1]["end_date"] if reread else "",
            "reread_gap_max_days": max(gaps) if gaps else "",
            "reread_gap_median_days": statistics.median(gaps) if gaps else "",
            "max_seg_score": max(scores) if scores else "",
            "sum_reread_score": round(sum(scores), 2) if scores else "",
            "days_ge3_total": sum(s["days_ge3"] for s in segs),
            "max_plays_day": max((s["max_plays_day"] for s in segs), default=""),
            "last_segment_censored": segs[-1]["censored"] if segs else "",
            "song_type": song_type,
        })
    song_rows.sort(key=lambda r: r["song_id"])

    # ---------- 写出 CSV ----------
    def write_csv(path, rows, cols):
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)

    member_cols = [
        "song_id", "song_name", "artists", "album", "duration_ms", "membership_group",
        "in_current", "in_removed_playlist", "order_in_current", "visible_in_anonymous_fetch", "snapshot_first_seen",
        "snapshot_last_seen", "snapshot_dates_present", "removal_window_start",
        "removal_window_end", "note",
    ]
    write_csv(out_dir / "playlist_ever_members.csv", members, member_cols)
    write_csv(out_dir / "playlist_snapshot_index.csv", snapshot_idx,
              ["snapshot_date", "source", "n_ids"])
    event_cols = [
        "source", "event_id", "song_id", "song_name", "ts", "date", "hour", "device",
        "playlist_entry", "listened_sec", "cause", "presence", "loop_suspect", "raw_ref",
    ]
    write_csv(out_dir / "replay_effective_events.csv", events, event_cols)
    seg_cols = [
        "song_id", "song_name", "seg_index", "start_date", "end_date", "start_ts", "end_ts",
        "L_days", "active_days", "effective_plays", "density", "days_ge3", "share_ge3",
        "max_plays_day", "n_rpi", "n_official", "sources", "is_reread_segment",
        "score_seg", "band", "censored",
    ]
    write_csv(out_dir / "replay_segments.csv", segments, seg_cols)
    song_cols = list(song_rows[0].keys()) if song_rows else []
    write_csv(out_dir / "replay_song_summary.csv", song_rows, song_cols)

    # ---------- 汇总 JSON ----------
    reread_segs = [s for s in segments if s["is_reread_segment"] == 1]
    single_segs = [s for s in segments if s["is_reread_segment"] == 0]
    score_bands = collections.Counter(s["band"] for s in reread_segs)
    song_types = collections.Counter(r["song_type"] for r in song_rows)
    Ls = [s["L_days"] for s in reread_segs]
    Ds = [s["density"] for s in reread_segs]
    scores = [s["score_seg"] for s in reread_segs]
    gap_reread = [r["reread_gap_max_days"] for r in song_rows if r["reread_gap_max_days"] != ""]
    missing_both = sorted(seen_hist - cur_ids - rm_ids)
    summary = {
        "generated_at": C.now_iso(),
        "inputs": {
            "playlist_current": {"file": C.rel(CURRENT_JSON), "fetched_at": cur_meta.get("fetched_at"),
                                 "name": cur_meta.get("name"), "track_count": len(cur_songs)},
            "playlist_removed": {"file": C.rel(REMOVED_JSON), "fetched_at": rm_meta.get("fetched_at"),
                                 "name": rm_meta.get("name"), "track_count": len(rm_songs)},
            "rpi_actions": C.rel(RPI_ACTIONS),
            "official_events": C.rel(OFFICIAL_EVENTS),
        },
        "definitions": {
            "rpi_main_window": [start, RPI_MAIN_END],
            "official_window": [max(start, "2026-09-03"), C.CUTOFF_STR],
            "effective_listen": {"rpi": f"play_track & listened_sec>={LISTEN_MIN_SEC} & presence!=passive",
                                 "official": "effective==1"},
            "segment_gap_days": SEGMENT_GAP_DAYS,
            "length_cap_days": LENGTH_CAP_DAYS,
            "score_weights": WEIGHTS,
            "score_bands": [{"min": 70, "name": "高强度"}, {"min": 50, "name": "中强"},
                            {"min": 30, "name": "低强"}, {"min": 0, "name": "零星"}],
            "long_term": {"short_span_days": LONG_MIN_SPAN, "full_span_days": LONG_FULL_SPAN,
                          "full_reread_segments": LONG_FULL_R},
            "playlist_scope": "全入口（所有入口播放均计）",
        },
        "membership": {
            "current_count_anonymous_api": len(anon_cur_ids),
            "current_cloud_only_ids": sorted(CLOUD_ONLY_ACTIVE_IDS & cur_ids),
            "current_count": len(cur_ids),
            "removed_playlist_count": len(rm_songs),
            "overlap_current_and_removed": sorted(cur_ids & rm_ids),
            "unlisted_count": len(unlisted_ids & ever_ids_set),
            "unlisted_songs": [{"song_id": i, "song_name": members_by_id[i]["song_name"]}
                               for i in sorted(unlisted_ids & ever_ids_set)],
            "union_ever_members": len(ever_ids),
            "snapshot_known_removed": len(seen_hist - cur_ids),
            "snapshot_known_removed_covered_by_rm": len((seen_hist - cur_ids) & rm_ids),
            "snapshot_known_removed_missing_from_rm": missing_both,
            "removed_never_in_snapshots": sum(1 for m in members if m["membership_group"] == "removed" and not m["snapshot_first_seen"]),
            "snapshot_dates": len({s["date"] for s in states}),
        },
        "counts": {
            "effective_events_total": len(events),
            "effective_events_rpi": sum(1 for e in events if e["source"] == "rpi"),
            "effective_events_official": sum(1 for e in events if e["source"] == "official_history"),
            "duplicate_event_keys": dup_keys,
            "loop_suspect_rpi_events": sum(1 for e in events if e.get("loop_suspect") == 1),
            "songs_with_effective_events": len([m for m in members if ev_by_song.get(m["song_id"])]),
            "songs_without_effective_events": len([m for m in members if not ev_by_song.get(m["song_id"])]),
            "segments_total": len(segments),
            "single_listen_segments": len(single_segs),
            "reread_segments": len(reread_segs),
            "songs_with_reread_segment": len([r for r in song_rows if r["n_reread_segments"] >= 1]),
            "songs_with_multiple_reread_segments": len([r for r in song_rows if r["n_reread_segments"] >= 2]),
            "segments_with_ge3_day": sum(1 for s in segments if s["days_ge3"] > 0),
        },
        "distributions": {
            "score_bands": dict(score_bands),
            "song_types": dict(song_types),
            "reread_seg_L_days": {"median": q(Ls, .5), "p25": q(Ls, .25), "p75": q(Ls, .75),
                                   "max": max(Ls) if Ls else None},
            "reread_seg_density": {"median": round(statistics.median(Ds), 4) if Ds else None,
                                    "p25": round(q(Ds, .25), 4) if Ds else None,
                                    "p75": round(q(Ds, .75), 4) if Ds else None},
            "reread_seg_score": {"median": round(statistics.median(scores), 2) if scores else None,
                                  "p25": round(q(scores, .25), 2) if scores else None,
                                  "p75": round(q(scores, .75), 2) if scores else None},
            "reread_gap_max_days": {"median": statistics.median(gap_reread) if gap_reread else None,
                                     "max": max(gap_reread) if gap_reread else None},
            "segment_sources": dict(collections.Counter(s["sources"] for s in segments)),
            "censored_segments": sum(1 for s in segments if s["censored"] == 1),
        },
    }
    (out_dir / "replay_build_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
