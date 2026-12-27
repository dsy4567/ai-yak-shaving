#!/usr/bin/env python3
"""年度总量盘点：六项指标（口径 2026-12-23 拍板、2026-12-24 用户二次修订）。

指标与口径：
1. 总有效播放次数（大约）= S1 主段（2026-01-01~06-05，play_track 且 listened_sec>=30，
   计入挂机 passive、不计入播放时长过短）+ 空档期（06-06~09-02）月报时长估算次数
   （时长 ÷ 官方隐含平均每次时长；隐含值由 09-03~11-30 月报与 S3 重叠段校准）+ S3 effective=1。
2. 总有效收听时长 = S1（listened_sec>=30，计入挂机）+ 空档期月报时长 + S3 段官方聚合时长
   （S3 逐条无精确秒数：用 09-03~11-30 月报逐日时长 + 2026 年报 12 月时长补齐；
   与 S3 effective×214s 交叉校验）。
3. 播放过的单曲总数（下限）= S1 主段去重 song_id ∪ S3 去重 songId（S1 无 song_id 事件
   不参与去重；零星事件 10-29~12-03 不含）+ 空档期点赞且两源均无播放记录的曲目数
   （点赞≈听过、此后未复听；由 12-20 快照 at ∈ [06-06, 09-03) 判别）。
4. 新发现曲目 = 相比 2026/1/1 前（2024-09-22~2025-12-31 全量树莓派日志）新出现曲目
   （S1 主段 ∪ S3），排除 2026/1/1 前已点赞曲目（12-20 快照 at < 2026-01-01 判别）。
5. 新发现 artist id = 同④口径作用于 artist id（排除 id=0），排除 2026/1/1 前已点赞
   曲目所属 artist id。纯 id 差集，不做人工归并。
6. 今年喜欢歌曲数 = 「我喜欢的音乐」歌单 trackIds 每元素自带 at（addTime = 最后一次生效
   点赞的毫秒时间戳，已用 12-08~12-23 逐日 likes-diff 窗口与树莓派 like_add 双重验证），
   对 12-20 喜欢快照集合过滤 at ∈ 2026 即得；不依赖列表顺序（顺序中部实证乱序）。
   「点过又取消」的不可见（取消后不在快照），单独披露。

输入（只读）：
- ../music-taste/rpi-logs/actions.jsonl（play_track / like_add）
- ../music-taste/rpi-logs/play_activity.jsonl（presence，key=run|seq）
- ../music-taste/raw/device-play-record/history/events.jsonl（S3 + songData.ar）
- ../music-taste/raw/meta.sqlite3 songs.raw_json（song_id → artist，双 schema 兼容）
- ../music-taste/rpi-logs/song_meta.json（artist 映射兜底，2026-12-04 冻结）
- ../music-taste/raw/daily/likes/{CUTOFF}.json（喜欢快照，截止线当日）
- ../music-taste/raw/daily/likes-diff/2026-12-*.json（逐日差分，at 验证）
- data/annual/liked_playlist_tracks.json（前置：node scripts/fetch_liked_playlist.js，
  trackIds+at 匿名抓取）
- 本项目 data/official_monthly.csv（月报备注行）

输出（data/annual/）：
- summary.json           六指标汇总、口径、验证与校验
- monthly_reference.csv  官方月报 2026-01~12 备注行（聚合口径，不与逐条相加）
- new_songs_2026.csv     主口径（较 2025）新增单曲清单
- new_artists_2026.csv   主口径（较 2025）新增 artist id 清单
- liked_2026.json        今年点赞集合（锚点切片）与验证统计
"""
import csv
import datetime
import json
import pathlib
import sqlite3
import sys
from collections import Counter, defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import (  # noqa: E402
    CUTOFF_STR,
    DATA_DIR,
    HISTORY_EVENTS,
    META_DB,
    OLD_ROOT,
    RPI_ACTIONS,
    RPI_LOGS,
    TZ,
    now_iso,
    rel,
)

OUT_DIR = DATA_DIR / "annual"
LIKES_SNAPSHOT = OLD_ROOT / "raw" / "daily" / "likes" / f"{CUTOFF_STR}.json"
LIKED_TRACKS = DATA_DIR / "annual" / "liked_playlist_tracks.json"
LIKES_DIFF_DIR = OLD_ROOT / "raw" / "daily" / "likes-diff"
MONTHLY_CSV = DATA_DIR / "official_monthly.csv"
MONTHLY_DAILY_CSV = DATA_DIR / "official_monthly_daily.csv"
ANNUAL_JSON = DATA_DIR / "official" / "annual-2026.json"

# S1 连续主段 2026 部分：01-01 起，止于 06-05 17:47（右开界，零星事件 10-29~12-03 不在内）
MAIN_START = "2026-01-01"
MAIN_END = "2026-06-06"
Y2025_START, Y2025_END = "2025-01-01", "2026-01-01"
Y2024Q4_END = "2025-01-01"  # actions.jsonl 自 2024-09-22 起，无更早数据

EFFECT_SEC_MIN = 30  # 复听口径：listened_sec>=30


def load_s1():
    """S1 play_track 与 like_add 按窗口分桶。"""
    play = {"main": [], "p2025": [], "p2024": []}
    like = {"y2026": [], "y2025": [], "y2024": []}
    with open(RPI_ACTIONS) as f:
        for line in f:
            d = json.loads(line)
            a, ts = d.get("action"), d.get("ts", "")
            if a == "play_track":
                if MAIN_START <= ts < MAIN_END:
                    play["main"].append(d)
                elif Y2025_START <= ts < Y2025_END:
                    play["p2025"].append(d)
                elif ts < Y2024Q4_END:
                    play["p2024"].append(d)
            elif a == "like_add":
                if ts >= "2026-01-01":
                    like["y2026"].append(d)
                elif Y2025_START <= ts < Y2025_END:
                    like["y2025"].append(d)
                elif ts < Y2024Q4_END:
                    like["y2024"].append(d)
    return play, like


def load_presence():
    pres = {}
    with open(RPI_LOGS / "play_activity.jsonl") as f:
        for line in f:
            r = json.loads(line)
            pres[(r.get("run"), r.get("seq"))] = r.get("presence")
    return pres


def load_s3():
    """S3 事件（date<=截止线）：列表 + 事件级 ar。"""
    rows, ar_by_song = [], defaultdict(list)
    with open(HISTORY_EVENTS) as f:
        for line in f:
            d = json.loads(line)
            if d.get("date", "") > CUTOFF_STR:
                continue
            rows.append(d)
            for a in (d.get("songData") or {}).get("ar") or []:
                aid, name = a.get("id"), a.get("name")
                if aid:  # id=0 排除
                    ar_by_song[d["songId"]].append((aid, name))
    return rows, ar_by_song


def load_artist_map(s3_ar):
    """song_id → [(artist_id, name)]。meta.sqlite3 为主（双 schema），song_meta.json 兜底。"""
    m = {}
    con = sqlite3.connect(META_DB)
    n_schema_a = n_schema_b = 0
    for sid, rj in con.execute("select id, raw_json from songs"):
        d = json.loads(rj)
        if "ar" in d:
            n_schema_a += 1
            pairs = [(a.get("id"), a.get("name")) for a in d.get("ar") or []]
        else:
            n_schema_b += 1
            ids, names = d.get("artist_ids") or [], d.get("artists") or []
            pairs = [(i, names[k] if k < len(names) else None) for k, i in enumerate(ids)]
        m[sid] = pairs
    con.close()
    frozen = json.load(open(RPI_LOGS / "song_meta.json"))
    n_fallback = 0
    for sid_s, e in frozen.items():
        sid = int(sid_s)
        if sid in m:
            continue
        n_fallback += 1
        ids, names = e.get("artist_ids") or [], e.get("artists") or []
        m[sid] = [(i, names[k] if k < len(names) else None) for k, i in enumerate(ids)]
    for sid, pairs in s3_ar.items():  # S3 播放时刻 songData 快照最准，覆盖 sqlite 缺失/为空
        if sid not in m or not m[sid]:
            m[sid] = pairs
    return m, {"meta_schema_ar": n_schema_a, "meta_schema_artist_ids": n_schema_b,
               "song_meta_fallback": n_fallback}


def valid_aids(pairs):
    return {aid for aid, _ in (pairs or []) if aid}  # None/0 排除


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    checks = []

    play, like = load_s1()
    presence = load_presence()
    s3_rows, s3_ar = load_s3()

    # 喜欢快照与歌单 at（③④⑤⑥共用）
    snap = json.load(open(LIKES_SNAPSHOT))
    ids20 = snap["ids"]
    snap_set = set(ids20)
    tracks = json.load(open(LIKED_TRACKS))
    at_by_id = {t["id"]: t["at"] for t in tracks["track_ids"] if t.get("at")}
    y_start = int(datetime.datetime(2026, 1, 1, tzinfo=TZ).timestamp() * 1000)
    y_end = int(datetime.datetime(2027, 1, 1, tzinfo=TZ).timestamp() * 1000)
    cut_end = int(datetime.datetime(2026, 12, 21, tzinfo=TZ).timestamp() * 1000)
    gap_start = int(datetime.datetime(2026, 6, 6, tzinfo=TZ).timestamp() * 1000)
    s3_start = int(datetime.datetime(2026, 9, 3, tzinfo=TZ).timestamp() * 1000)

    # 空档期（06-06~09-02）月报时长；校准段（09-03~11-30）月报时长
    gap_min = cal_min = 0
    gap_dates = set()
    with open(MONTHLY_DAILY_CSV) as f:
        for row in csv.DictReader(f):
            d, dm = row.get("date"), row.get("duration_min")
            if not d or not dm:
                continue
            if "2026-06-06" <= d <= "2026-09-02":
                if int(dm) > 0:
                    gap_min += int(dm)
                    gap_dates.add(d)
            elif "2026-09-03" <= d <= "2026-11-30":
                cal_min += int(dm)

    # ---- ① 总有效播放次数（计入挂机 passive、排除播放时长过短） ----
    s1_ge30 = s1_ge30_sec = s1_passive = s1_passive_sec = s1_all = s1_noid = 0
    s1_eff_ids = set()
    for d in play["main"]:
        s1_all += 1
        if d.get("song_id") is None:
            s1_noid += 1
        ls = d.get("listened_sec")
        if ls is None or ls < EFFECT_SEC_MIN:
            continue
        s1_ge30 += 1
        s1_ge30_sec += ls
        if d.get("song_id"):
            s1_eff_ids.add(d["song_id"])
        if presence.get((d.get("run"), d.get("seq"))) == "passive":
            s1_passive += 1
            s1_passive_sec += ls
    s3_all = len(s3_rows)
    s3_eff = sum(1 for d in s3_rows if d.get("effective"))
    s3_eff_ids = {d["songId"] for d in s3_rows if d.get("effective")}
    n3_all = sum(1 for d in s3_rows if "2026-09-03" <= d["date"] <= "2026-11-30")
    n3_eff = sum(1 for d in s3_rows if "2026-09-03" <= d["date"] <= "2026-11-30" and d.get("effective"))
    impl_all = cal_min * 60 / n3_all   # 官方隐含平均每次时长：全部口径
    impl_eff = cal_min * 60 / n3_eff   # 有效口径
    gap_est_all = gap_min * 60 / impl_all
    gap_est_eff = gap_min * 60 / impl_eff
    m1 = {"s1_ge30_incl_passive": s1_ge30, "s3_effective": s3_eff,
          "gap_estimated_round": round(gap_est_all),
          "gap_est_range": [round(gap_est_eff), round(gap_est_all)],
          "total_round": round(s1_ge30 + s3_eff + gap_est_all),
          "s1_passive_ge30": s1_passive, "s1_all_plays": s1_all,
          "s1_without_song_id": s1_noid, "s3_all_plays": s3_all,
          "gap_minutes": gap_min, "impl_sec_per_play_all": round(impl_all),
          "impl_sec_per_play_eff": round(impl_eff)}
    checks.append(f"S3 effective 应为 4,425（跨源对账基线），实测 {s3_eff}")
    checks.append(f"空档期估算校准：月报 {cal_min}min ÷ S3 09-03~11-30 全部 {n3_all} 次 = {impl_all:.0f}s/次；有效 {n3_eff} 次 = {impl_eff:.0f}s/次")

    # ---- ② 总有效收听时长（S1 含挂机 + 空档期月报 + S3 段官方聚合） ----
    # S3 逐条无精确秒数：S3 段 09-03~11-30 用月报逐日时长（cal_min），12 月用 2026 年报
    annual_dur_sec = annual_dec_sec = 0
    annual_dec_days = None
    if ANNUAL_JSON.exists():
        ad = json.loads(ANNUAL_JSON.read_text(encoding="utf-8")).get("data", {})
        annual_dur_sec = int((ad.get("meetTimeOverview") or {}).get("playDuration") or 0)
        for m in (ad.get("commonMonthListen") or {}).get("monthListenItemList", []):
            if m.get("monthID") == 12:
                annual_dec_sec = int(m.get("playDuration") or 0)
        for m in (ad.get("continuousDTO") or {}).get("playDayDetail", []):
            if m.get("monthID") == 12:
                annual_dec_days = sum(1 for c in m.get("bitmapStr", "") if c == "1")
    s3_period_sec = cal_min * 60 + annual_dec_sec
    stitched_sec = s1_ge30_sec + gap_min * 60 + s3_period_sec
    s3_crosscheck_sec = s3_eff * impl_eff
    m2 = {"s1_ge30_sec": s1_ge30_sec, "s1_ge30_hours": round(s1_ge30_sec / 3600, 1),
          "gap_monthly_minutes": gap_min, "gap_monthly_hours": round(gap_min / 60, 1),
          "s3_official_period_minutes": round(s3_period_sec / 60, 1),
          "s3_official_period_hours": round(s3_period_sec / 3600, 1),
          "s3_official_sep_nov_minutes": cal_min,
          "s3_official_dec_sec": annual_dec_sec,
          "s3_effective_crosscheck_hours": round(s3_crosscheck_sec / 3600, 1),
          "total_hours": round(stitched_sec / 3600, 1),
          "annual_official_hours": round(annual_dur_sec / 3600, 1),
          "stitched_minus_annual_hours": round((stitched_sec - annual_dur_sec) / 3600, 1),
          "s1_passive_sec": s1_passive_sec,
          "s1_passive_hours": round(s1_passive_sec / 3600, 1)}
    checks.append(f"S3 段官方聚合时长：09-03~11-30 月报逐日 {cal_min}min + 年报 12 月 {annual_dec_sec}s = {s3_period_sec/3600:.1f}h；S3 effective×{impl_eff:.0f}s 交叉校验 {s3_crosscheck_sec/3600:.1f}h")
    checks.append(f"官方年报 2026 全年 {annual_dur_sec/3600:.1f}h；拼接总时长 {stitched_sec/3600:.1f}h，高 {m2['stitched_minus_annual_hours']:.1f}h（主要为考前树莓派完整度高于官方记录）")

    # ---- ③ 播放过的单曲总数（下限） ----
    s1_ids = {d["song_id"] for d in play["main"] if d.get("song_id")}
    s3_ids = {d["songId"] for d in s3_rows}
    union = s1_ids | s3_ids
    gap_liked = {sid for sid in ids20 if sid in at_by_id and gap_start <= at_by_id[sid] < s3_start}
    gap_liked_extra = gap_liked - union
    m3 = {"s1_unique": len(s1_ids), "s3_unique": len(s3_ids),
          "union": len(union), "overlap": len(s1_ids & s3_ids),
          "s1_events_without_song_id": s1_noid,
          "gap_liked_in_snapshot": len(gap_liked),
          "gap_liked_outside_union": len(gap_liked_extra),
          "total_lower": len(union) + len(gap_liked_extra)}

    # ---- ④ 新发现曲目（较 2026/1/1 前全量日志，排除早期已点赞） ----
    p2025_ids = {d["song_id"] for d in play["p2025"] if d.get("song_id")}
    p2024_ids = {d["song_id"] for d in play["p2024"] if d.get("song_id")}
    prev_ids = p2025_ids | p2024_ids
    liked_before = {sid for sid in ids20 if sid in at_by_id and at_by_id[sid] < y_start}
    new_main = union - prev_ids - liked_before
    excluded_liked = (union & liked_before) - prev_ids
    m4 = {"prev_all_unique": len(prev_ids), "liked_before_in_snapshot": len(liked_before),
          "new_songs": len(new_main), "excluded_liked_songs": len(excluded_liked)}

    # ---- ⑤ 新发现 artist id（同④口径，排除早期已点赞曲目所属 id） ----
    artist_map, map_stats = load_artist_map(s3_ar)
    missing_now = [s for s in union if not valid_aids(artist_map.get(s)) and s not in s3_ar]
    missing_prev = [s for s in prev_ids if not valid_aids(artist_map.get(s))]
    a_now = set().union(*(valid_aids(artist_map.get(s, [])) for s in union)) if union else set()
    a_prev = set().union(*(valid_aids(artist_map.get(s, [])) for s in prev_ids)) if prev_ids else set()
    a_liked = set().union(*(valid_aids(artist_map.get(s, [])) for s in liked_before)) if liked_before else set()
    a_new = a_now - a_prev - a_liked
    excluded_artists = (a_now & a_liked) - a_prev
    m5 = {"artist_now_unique": len(a_now), "artist_prev_all_unique": len(a_prev),
          "liked_before_artist_unique": len(a_liked),
          "new_artists": len(a_new), "excluded_artists": len(excluded_artists),
          "songs_missing_artist_now": len(missing_now),
          "songs_missing_artist_prev": len(missing_prev), **map_stats}

    # ---- ⑦⑧ 新发现且至少一次有效播放 ----
    # 有效播放口径与①一致：S1 listened_sec>=30（含挂机）∪ S3 effective=1
    eff_ids = s1_eff_ids | s3_eff_ids
    new_songs_eff = new_main & eff_ids
    a_eff = set().union(*(valid_aids(artist_map.get(s, [])) for s in eff_ids)) if eff_ids else set()
    a_new_eff = a_new & a_eff
    m7 = {"new_songs": len(new_main), "with_effective_play": len(new_songs_eff)}
    m8 = {"new_artists": len(a_new), "with_effective_play": len(a_new_eff)}

    # ---- ⑨ 有效播放过的单曲总数 ----
    # S1 ≥30s（含挂机）∪ S3 effective=1；空档期点赞且两源无播放记录的曲目视为有效播放（用户口径）
    m9 = {"s1_effective_unique": len(s1_eff_ids), "s3_effective_unique": len(s3_eff_ids),
          "overlap": len(s1_eff_ids & s3_eff_ids),
          "gap_liked_counted": len(gap_liked_extra),
          "total": len(s1_eff_ids | s3_eff_ids) + len(gap_liked_extra)}

    # ---- ⑪ 总有效 artist id（有效播放事件关联歌曲的 artist id 去重，排 0） ----
    a_eff_all = set().union(*(valid_aids(artist_map.get(s, [])) for s in eff_ids)) if eff_ids else set()
    m11 = {"total_effective_artists": len(a_eff_all)}

    # ---- ⑩ 活跃天数（含任意播放事件的天数） ----
    s1_dates = {d["ts"][:10] for d in play["main"]}
    s3_dates = {d["date"] for d in s3_rows}
    all_dates = sorted(s1_dates | gap_dates | s3_dates)
    best_len, best_start, best_end, cur_start, prev = 0, None, None, None, None
    for ds in all_dates:
        cur = datetime.date.fromisoformat(ds)
        if prev is None or (cur - prev).days != 1:
            cur_start = ds
        length = (cur - datetime.date.fromisoformat(cur_start)).days + 1
        if length > best_len:
            best_len, best_start, best_end = length, cur_start, ds
        prev = cur
    m10 = {"s1_days": len(s1_dates), "gap_days": len(gap_dates),
           "s3_days": len(s3_dates),
           "total_days": len(all_dates),
           "longest_streak_days": best_len,
           "longest_streak_start": best_start,
           "longest_streak_end": best_end}

    # ---- ⑥ 今年喜欢歌曲数（trackIds at 过滤法，不依赖顺序；快照/at 已在上方加载） ----
    def at_iso(ms):
        return datetime.datetime.fromtimestamp(ms / 1000, TZ).strftime("%Y-%m-%d %H:%M:%S")

    liked26 = [(sid, at_by_id[sid]) for sid in ids20
               if sid in at_by_id and y_start <= at_by_id[sid] < y_end]
    no_at = [sid for sid in ids20 if sid not in at_by_id]
    late_in_snap = [sid for sid in ids20 if sid in at_by_id and at_by_id[sid] >= cut_end]

    # 交叉验证 1：树莓派 2026 like_add 与 at 的一致性（at 早于 like_add = 无效重复点赞）
    l26 = [(d["ts"], d["song_id"]) for d in like["y2026"] if d.get("song_id")]
    x_eff = sum(1 for _, s in l26 if s in at_by_id and y_start <= at_by_id[s] < y_end)
    x_stale = sum(1 for _, s in l26 if s in at_by_id and at_by_id[s] < y_start)
    x_notpl = sum(1 for _, s in l26 if s not in at_by_id)              # 当前歌单无（已取消等）
    x_late = sum(1 for _, s in l26 if s in at_by_id and s not in snap_set)  # 12-20 后才进快照口径

    # 交叉验证 2：12-08~12-20 逐日 likes-diff 的 added 的 at 应全部落在相邻两次采集之间
    diff_days = ["2026-12-07"] + [f"2026-12-{d:02d}" for d in range(8, 21)]
    fetched = {}
    for d0 in diff_days:
        p = LIKES_DIFF_DIR / f"{d0}.json"
        fetched[d0] = json.load(open(p))["fetched_at"] if p.exists() else None
    diff_bad = 0
    diff_total = 0
    for d0 in diff_days[1:]:
        pd0 = (datetime.date.fromisoformat(d0) - datetime.timedelta(days=1)).isoformat()
        prev_s, cur_s = fetched.get(pd0), fetched.get(d0)
        if not prev_s or not cur_s:
            continue
        lo = datetime.datetime.fromisoformat(prev_s).timestamp() * 1000
        hi = datetime.datetime.fromisoformat(cur_s).timestamp() * 1000
        dd = json.load(open(LIKES_DIFF_DIR / f"{d0}.json"))
        for s in dd.get("added", []):
            diff_total += 1
            at = at_by_id.get(s)
            if at is None or not (lo < at <= hi):
                diff_bad += 1
    m6 = {
        "method": "12-20 喜欢快照集合 × trackIds at（最后生效点赞时间）过滤 2026；不依赖顺序",
        "snapshot_date": snap["date"], "snapshot_count": snap["count"],
        "snapshot_ids": len(ids20), "playlist_fetched_at": tracks["fetched_at"],
        "playlist_track_count": tracks["track_count"],
        "liked_2026_count": len(liked26),
        "snapshot_without_at": len(no_at),
        "snapshot_with_at_after_cutoff": len(late_in_snap),
        "note": "「点过又取消」的取消时间无记录、取消后不在快照，无法统计",
    }
    m6["crosscheck_rpi_like2026"] = {"with_song_id": len(l26), "effective_2026": x_eff,
        "stale_repeat_before_2026": x_stale, "not_in_current_playlist": x_notpl,
        "in_playlist_not_in_snapshot": x_late}
    m6["crosscheck_daily_diff"] = {"checked_added": diff_total, "out_of_window": diff_bad}
    checks.append(f"⑥ at 法：12-20 快照 {len(ids20)} 首 × at∈2026 → {len(liked26)}；无 at {len(no_at)}；快照内 at≥12-21 {len(late_in_snap)}（应为 0）")
    checks.append(f"⑥ 树莓派 2026 like_add {len(l26)} 条：at∈2026（生效）{x_eff}，at<2026（无效重复）{x_stale}，当前歌单无 {x_notpl}")
    checks.append(f"⑥ 逐日 diff added {diff_total} 首中 at 落窗外 {diff_bad}（应为 0）")

    # ---- 落盘 ----
    (OUT_DIR / "summary.json").write_text(json.dumps({
        "generated_at": now_iso(), "cutoff": CUTOFF_STR,
        "sources": {k: rel(v) for k, v in {
            "s1_actions": RPI_ACTIONS, "s1_presence": RPI_LOGS / "play_activity.jsonl",
            "s3_events": HISTORY_EVENTS, "meta_db": META_DB,
            "song_meta_fallback": RPI_LOGS / "song_meta.json",
            "likes_snapshot": LIKES_SNAPSHOT, "monthly_csv": MONTHLY_CSV,
            "annual_2026_json": ANNUAL_JSON}.items()},
        "metrics": {"total_effective_plays": m1, "total_effective_duration": m2,
                    "unique_songs": m3, "new_songs": m4,
                    "new_artists": m5, "liked_songs_2026": m6,
                    "new_songs_with_effective": m7, "new_artists_with_effective": m8,
                    "effective_unique_songs": m9, "active_days": m10,
                    "effective_artists": m11},
        "checks": checks}, ensure_ascii=False, indent=1), encoding="utf-8")

    # 月报备注行
    notes = {"2026-06": "6/2~6/4 为联网树莓派上报", "2026-07": "空档期，低可信度",
             "2026-08": "空档期，低可信度"}
    with open(OUT_DIR / "monthly_reference.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["month", "has_data", "play_minutes", "play_hours", "listen_days", "note"])
        with open(MONTHLY_CSV) as src:
            for row in csv.DictReader(src):
                mo = row["month"]
                if not mo.startswith("2026"):
                    continue
                note = notes.get(mo, "")
                if not row["has_data"] in ("1", "true", "True"):
                    if mo == "2026-12" and annual_dec_sec:
                        note = f"月报空壳；年报补 {annual_dec_sec/3600:.2f}h / {annual_dec_days}天"
                    else:
                        note = note or "月报空壳，无数据"
                elif mo <= "2026-05":
                    note = "与 S1 主段重叠，仅备注"
                elif mo >= "2026-09":
                    note = "与 S3 重叠，已计入 S3 段时长"
                w.writerow([mo, row["has_data"], row["play_minutes"], row["play_hours"],
                            row["listen_days"], note])

    # 新增单曲清单（主口径：较 2025）
    def song_name(sid):
        for d in s3_rows:
            if d["songId"] == sid:
                return (d.get("songData") or {}).get("name")
        return None

    first_seen, plays_now, src_of = {}, Counter(), defaultdict(set)
    for d in play["main"]:
        sid = d.get("song_id")
        if sid and sid in new_main:
            ds = d["ts"][:10]
            first_seen.setdefault(sid, ds)
            plays_now[sid] += 1
            src_of[sid] |= {"rpi"}
    for d in s3_rows:
        sid = d["songId"]
        if sid in new_main:
            first_seen.setdefault(sid, d["date"])
            plays_now[sid] += 1
            src_of[sid] |= {"official"}
    plays_25 = Counter(d["song_id"] for d in play["p2025"] if d.get("song_id") and d["song_id"] in new_main)
    with open(OUT_DIR / "new_songs_2026.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["song_id", "song_name", "artist_names", "first_seen", "sources",
                    "plays_2026_rpi_plus_official", "plays_2025"])
        for sid in sorted(new_main, key=lambda s: (first_seen.get(s, "9999"), -plays_now[s], s)):
            names = [n for _, n in artist_map.get(sid, []) if n]
            w.writerow([sid, song_name(sid) or (names[0] if names else ""),
                        " / ".join(dict.fromkeys(names)), first_seen.get(sid, ""),
                        "+".join(sorted(src_of[sid])), plays_now[sid], plays_25.get(sid, 0)])

    # 新增 artist 清单（主口径：较 2025）
    a_first, a_plays, a_songs, a_names = {}, Counter(), Counter(), {}
    for sid in union:
        for aid, name in artist_map.get(sid, []):
            if not aid:
                continue
            a_plays[aid] += plays_now.get(sid, 0)
            a_songs[aid] += 1
            a_first.setdefault(aid, first_seen.get(sid, "9999"))
            if name:
                a_names.setdefault(aid, name)
    with open(OUT_DIR / "new_artists_2026.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["artist_id", "artist_name", "songs_2026", "plays_2026_rpi_plus_official",
                    "first_seen"])
        for aid in sorted(a_new, key=lambda s: (-a_plays[s], s)):
            w.writerow([aid, a_names.get(aid, ""), a_songs[aid], a_plays[aid],
                        a_first.get(aid, "")])

    # 今年点赞集合
    (OUT_DIR / "liked_2026.json").write_text(json.dumps({
        "generated_at": now_iso(), "cutoff": CUTOFF_STR, "method": m6["method"],
        "snapshot_date": snap["date"], "snapshot_count": snap["count"],
        "playlist_fetched_at": tracks["fetched_at"],
        "playlist_track_count": tracks["track_count"],
        "liked_2026": [{"id": s, "at": ms, "at_iso": at_iso(ms)} for s, ms in liked26],
        "snapshot_without_at_ids": no_at,
        "validation": {k: v for k, v in m6.items()
                       if k in ("crosscheck_rpi_like2026", "crosscheck_daily_diff",
                                "snapshot_with_at_after_cutoff", "note")}},
        ensure_ascii=False, indent=1), encoding="utf-8")

    print(json.dumps({"metrics": {"1_effective_plays": m1, "2_duration": m2,
        "3_unique_songs": m3, "4_new_songs": m4, "5_new_artists": m5,
        "6_liked_2026": m6, "7_new_songs_with_effective": m7,
        "8_new_artists_with_effective": m8, "9_effective_unique_songs": m9,
        "10_active_days": m10, "11_effective_artists": m11},
        "checks": checks}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
