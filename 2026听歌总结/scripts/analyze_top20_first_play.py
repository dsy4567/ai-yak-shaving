#!/usr/bin/env python3
"""Top 20 里哪些曲目是 2026 年才第一次播放。

口径：
- 「2026 前播放」= 树莓派 `actions.jsonl` 的 `play_track`，窗口 2024-09-22（日志起点）
  ～2025-12-31；同时给全部次数与 `listened_sec >= 30` 的次数（后者与主表有效播放同口径）。
  2026 年前只有这一台仪器，手机端播放不在库里，所以旧记录是**下界**：没有旧记录
  只能说「日志可证的首次播放落在 2026」，不能说绝对没在别处听过。
- 「2026 首次播放」= S1 主段（`rpi_play_events.csv`，2026-01-01~2026-06-05，≥30 s，
  同 run 内同曲 ≤1 s 去重）∪ S3（`official_history_events.csv`，`effective=1`，
  ≤ `CUTOFF_DATE`）中的最早事件。空档期（06-06~09-02）无逐条源：只有「2026 前完全
  没有播放」的曲目才用官方月报 `topSongBlock.songId` 的 `items[type=firstPlay]` 补——
  月报这一栏是「这首歌第一次听」的全时点，对老歌会给出 2023/2024 等年份，不适用。
- 「发行」= `meta.sqlite3` `songs.publish_time`，缺失时退回 `albums.publish_time`。
- 「首次点赞」= `data/annual/liked_2026.json` 的 `at_iso`（只含当前生效的点赞时间）。

输入（只读）：data/top-songs/top_songs_2026.csv、data/top-songs/merge_groups.json、
  data/rpi_play_events.csv、data/official_history_events.csv、data/official/month-2026-*.json、
  data/annual/liked_2026.json、../music-taste/rpi-logs/actions.jsonl、
  ../music-taste/raw/meta.sqlite3
输出：data/top-songs/top20_first_play.csv

用法：
  python3 scripts/analyze_top20_first_play.py
"""
import csv
import datetime
import json
import re
import sqlite3
import sys
import pathlib
from collections import defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402

TOP_CSV = C.DATA_DIR / "top-songs" / "top_songs_2026.csv"
MERGE_JSON = C.DATA_DIR / "top-songs" / "merge_groups.json"
S1_EVENTS = C.DATA_DIR / "rpi_play_events.csv"
S3_EVENTS = C.DATA_DIR / "official_history_events.csv"
LIKES_JSON = C.DATA_DIR / "annual" / "liked_2026.json"
OUT_CSV = C.DATA_DIR / "top-songs" / "top20_first_play.csv"

PRIOR_START, PRIOR_END = "2024-09-22", "2025-12-31"
MAIN_START, MAIN_END = "2026-01-01", "2026-06-06"
S3_START = "2026-09-03"
EFFECT_SEC_MIN = 30
DUP_WINDOW_SEC = 1.0
FIRST_PLAY_RE = re.compile(r"^(\d{4})\.(\d{2})\.(\d{2})$")


def load_top20():
    rows = list(csv.DictReader(open(TOP_CSV)))
    top = [r for r in rows if r["rank"] and int(r["rank"]) <= 20]
    top.sort(key=lambda r: int(r["rank"]))
    return top


def load_merge_map():
    """alias id → canonical id（含自重映射）。"""
    m = {}
    if MERGE_JSON.exists():
        for g in json.load(open(MERGE_JSON)).get("groups") or []:
            cid = str(g["canonical_id"])
            m[cid] = cid
            for x in g.get("members") or []:
                m[str(x["song_id"])] = cid
    return m


def load_prior(ids):
    """2026 前播放：song_id → [(ts, sec)]。

    不并入同作品合并条目（仅《光与影的对白》云盘版一组），以保证与 §6「旧曲回潮」
    的旧播放数（864 次）同口径。
    """
    prior = defaultdict(list)
    with open(C.RPI_ACTIONS) as f:
        for line in f:
            d = json.loads(line)
            if d.get("action") != "play_track":
                continue
            ts = d.get("ts") or ""
            if not (PRIOR_START <= ts[:10] <= PRIOR_END):
                continue
            sid = str(d.get("song_id") or "")
            if sid not in ids:
                continue
            prior[sid].append((ts, d.get("listened_sec") or 0))
    return prior


def load_events_2026(ids):
    """2026 逐条事件：canonical id → [{ts, date, sec, entry, source}]（已去同刻重复）。"""
    merge = load_merge_map()
    ev = defaultdict(list)
    rows = []
    with open(S1_EVENTS) as f:
        for r in csv.DictReader(f):
            if not (MAIN_START <= r["date"] < MAIN_END):
                continue
            if not r["song_id"] or not r["listened_sec"]:
                continue
            if int(r["listened_sec"]) < EFFECT_SEC_MIN:
                continue
            cid = merge.get(r["song_id"], r["song_id"])
            if cid not in ids:
                continue
            rows.append((cid, r))
    rows.sort(key=lambda x: (x[1]["run"], x[1]["ts"]))
    last = {}
    for cid, r in rows:
        ts = datetime.datetime.fromisoformat(r["ts"])
        key = (r["run"], cid)
        prev = last.get(key)
        if prev is not None and (ts - prev).total_seconds() <= DUP_WINDOW_SEC:
            continue
        last[key] = ts
        ev[cid].append({"ts": r["ts"], "date": r["date"], "sec": int(r["listened_sec"]),
                        "entry": f'{r["cause"]} / {r["playlist"] or "-"}', "source": "S1"})
    with open(S3_EVENTS) as f:
        for r in csv.DictReader(f):
            if r["effective"] != "1" or not (S3_START <= r["date"] <= C.CUTOFF_STR):
                continue
            cid = merge.get(r["song_id"], r["song_id"])
            if cid not in ids:
                continue
            ev[cid].append({"ts": r["ts"], "date": r["date"],
                            "sec": int(r.get("listened_sec") or 0),
                            "entry": f'{r.get("device") or "?"}', "source": "S3"})
    return ev


def load_monthly_first_play(ids):
    """官方月报的 firstPlay：song_id → (date, 月份, 副标题)。"""
    out = {}
    for p in sorted(C.OFFICIAL_DIR.glob("month-2026-*.json")):
        d = json.load(open(p)).get("data") or {}
        blk = d.get("topSongBlock") or {}
        sid = str(blk.get("songId") or "")
        if sid not in ids:
            continue
        for it in blk.get("items") or []:
            if it.get("type") != "firstPlay":
                continue
            m = FIRST_PLAY_RE.match((it.get("mainText") or "").strip())
            if not m:
                continue
            ds = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
            if sid in out and out[sid][0] <= ds:
                continue
            out[sid] = (ds, p.stem.replace("month-", ""), it.get("subText") or "")
    return out


def load_release(ids):
    """song_id → (发行日, 来源说明)。"""
    out = {}
    con = sqlite3.connect(C.META_DB)
    for sid in ids:
        r = con.execute("select publish_time, album_id from songs where id=?", (int(sid),)).fetchone()
        if not r:
            continue
        pt, aid = r
        src = "songs.publish_time"
        if not pt and aid:
            a = con.execute("select publish_time from albums where id=?", (aid,)).fetchone()
            if a and a[0]:
                pt, src = a[0], "albums.publish_time"
        if pt:
            out[sid] = (ms_or_str_to_date(pt), src)
    con.close()
    return out


def ms_or_str_to_date(v):
    s = str(v)
    if s.isdigit():
        n = int(s)
        n = n / 1000 if n > 10 ** 11 else n
        return datetime.datetime.fromtimestamp(n, C.TZ).date().isoformat()
    return s[:10]


def load_likes(ids):
    if not LIKES_JSON.exists():
        return {}
    d = json.load(open(LIKES_JSON))
    return {str(x["id"]): x.get("at_iso") for x in d.get("liked_2026") or []
            if str(x["id"]) in ids}


def main():
    top = load_top20()
    ids = {r["song_id"] for r in top}
    merge = load_merge_map()
    for sid in list(ids):
        ids |= {k for k, v in merge.items() if v == sid}
    prior = load_prior(ids)
    events = load_events_2026(ids)
    monthly = load_monthly_first_play(ids)
    release = load_release(ids)
    likes = load_likes(ids)

    out = []
    for r in top:
        sid = r["song_id"]
        p = prior.get(sid, [])
        p30 = [x for x in p if x[1] >= EFFECT_SEC_MIN]
        ev = sorted(events.get(sid, []), key=lambda x: x["ts"])
        first_ev = ev[0] if ev else None
        first_date, first_src, first_entry = "", "", ""
        if first_ev:
            first_date = first_ev["ts"][:10]
            first_src = "S1/S3 逐条"
            first_entry = f'{first_ev["source"]} {first_ev["entry"]}'
        # 只有「2026 前无播放」的曲目才用月报 firstPlay 补空档期：月报的 firstPlay 是
        # 「这首歌第一次听」的全时点，对老歌会给出 2023/2024 这类年份，不适用。
        m = monthly.get(sid)
        if not p and m and m[0] >= f"{C.YEAR_START.year}-01-01" and (not first_date or m[0] < first_date):
            first_date = m[0]
            first_src = f"官方月报 {m[1]} firstPlay（{m[2]}）"
            first_entry = "空档期，逐条不可见"
        rel = release.get(sid, ("", ""))
        out.append({
            "rank": r["rank"], "song_id": sid, "song_name": r["song_name"],
            "artists": r["artists"], "total_2026": r["total"],
            "prior_plays_all": len(p), "prior_plays_ge30": len(p30),
            "prior_first": min(p)[0][:10] if p else "",
            "prior_last": max(p)[0][:10] if p else "",
            "first_2026": first_date, "first_2026_source": first_src,
            "first_2026_entry": first_entry,
            "release_date": rel[0], "release_source": rel[1],
            "liked_at": likes.get(sid, ""),
            "verdict": "2026 首次播放" if not p else "2026 前已听过",
            "new_release_2026": "是" if rel[0] >= "2026-01-01" else ("否" if rel[0] else ""),
        })

    with open(OUT_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)

    new = [r for r in out if r["verdict"] == "2026 首次播放"]
    print(f"Top 20 中 2026 年首次播放：{len(new)} 首")
    for r in new:
        print(f'  #{r["rank"]:>2} {r["song_name"]}（{r["total_2026"]} 次）'
              f' 首次 {r["first_2026"]} · {r["first_2026_source"]}'
              f' · 发行 {r["release_date"] or "?"} · 点赞 {r["liked_at"] or "无"}')
    miss = [r["song_id"] for r in new if r["prior_plays_all"] or r["prior_plays_ge30"]]
    assert not miss, f"判定矛盾：{miss}"
    print(f"其余 {len(out) - len(new)} 首均有 2026 前播放记录（下界口径，仅树莓派一台仪器）")
    print(f"输出：{C.rel(OUT_CSV)}")


if __name__ == "__main__":
    main()
