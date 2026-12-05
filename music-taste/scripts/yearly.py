#!/usr/bin/env python3
"""按年统计 rpi-tools 播放日志，输出 rpi-logs/yearly_stats.json。

口径：
- 2024 段：2024-09-22 起（左删失），仅作对照
- 2025：完整自然年
- 2026H1：2026-01-01 ~ 2026-06-05（高考前最后一天有播放）
- 2026late：2026-06-06 之后，仅零星开机，单独列出
"""
import json
import pathlib
from collections import Counter, defaultdict
from datetime import datetime

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOGS = ROOT / "rpi-logs"

meta = {int(k): v for k, v in json.load(open(LOGS / "song_meta.json")).items()}


def period(ts: str) -> str | None:
    if ts < "2025-01-01":
        return "2024"
    if ts < "2026-01-01":
        return "2025"
    if ts < "2026-06-06":
        return "2026H1"
    return "2026late"


buckets = defaultdict(lambda: {
    "plays": 0, "songs": Counter(), "artists": Counter(), "days": set(),
    "hours": Counter(), "months": Counter(), "playlists": Counter(),
    "causes": Counter(), "listened": 0, "skips10": 0, "skips30": 0,
    "completed": 0, "first_seen": {}, "artist_songs": defaultdict(set),
    "no_meta": 0, "previews": 0, "unknown": 0,
})
names = {}

for line in open(LOGS / "actions.jsonl"):
    a = json.loads(line)
    if a.get("action") != "play_track":
        continue
    ts = a["ts"]
    p = period(ts)
    if p is None:
        continue
    b = buckets[p]
    sid = a.get("song_id")
    if sid and a.get("song") and sid not in names:
        names[sid] = a["song"]
    sec = a.get("listened_sec") or 0
    b["plays"] += 1
    b["days"].add(ts[:10])
    b["hours"][int(ts[11:13])] += 1
    b["months"][ts[:7]] += 1
    b["playlists"][a.get("playlist") or "?"] += 1
    b["causes"][a.get("cause") or "?"] += 1
    b["listened"] += sec
    b["skips10"] += sec < 10
    b["skips30"] += sec < 30
    if sid is None:
        b["unknown"] += 1
        continue
    b["songs"][sid] += 1
    m = meta.get(sid)
    if m:
        dur = (m.get("duration_ms") or 0) / 1000
        if dur and sec >= 0.9 * dur:
            b["completed"] += 1
        for ar in m.get("artists") or []:
            b["artists"][ar] += 1
            b["artist_songs"][ar].add(sid)
    else:
        b["no_meta"] += 1
        if str(names.get(sid) or "").isdigit():
            b["previews"] += 1
    if sid not in b["first_seen"]:
        b["first_seen"][sid] = ts

# 全局首次出现（跨年判断"新面孔"）
global_first = {}
for p in ("2024", "2025", "2026H1", "2026late"):
    b = buckets[p]
    for sid, ts in b["first_seen"].items():
        global_first.setdefault(sid, ts)


def summarize(p):
    b = buckets[p]
    plays = b["plays"]
    active_days = len(b["days"])
    top_songs = []
    for sid, n in b["songs"].most_common(30):
        m = meta.get(sid) or {}
        top_songs.append({
            "song": m.get("name") or names.get(sid) or str(sid), "id": sid,
            "artists": m.get("artists") or [], "plays": n,
            "preview": not m,
        })
    top_artists = [{"artist": a, "plays": n, "songs": len(b["artist_songs"][a])}
                   for a, n in b["artists"].most_common(25)]
    new_songs = sum(1 for sid in b["songs"] if global_first.get(sid, "") >= {
        "2024": "2024-01-01", "2025": "2025-01-01",
        "2026H1": "2026-01-01", "2026late": "2026-06-06"}[p])
    months = sorted(b["months"].items())
    return {
        "plays": plays,
        "distinct_songs": len(b["songs"]),
        "distinct_artists": len(b["artists"]),
        "active_days": active_days,
        "plays_per_active_day": round(plays / active_days, 2) if active_days else 0,
        "listened_hours": round(b["listened"] / 3600, 1),
        "avg_listened_sec": round(b["listened"] / plays, 1) if plays else 0,
        "skip_under_10s": round(b["skips10"] / plays, 3) if plays else 0,
        "skip_under_30s": round(b["skips30"] / plays, 3) if plays else 0,
        "completion_rate": round(b["completed"] / plays, 3) if plays else 0,
        "late_night_share": round(sum(v for h, v in b["hours"].items() if h >= 23 or h <= 5) / plays, 3) if plays else 0,
        "hours": dict(sorted(b["hours"].items())),
        "months": dict(months),
        "playlists": dict(b["playlists"].most_common(12)),
        "causes": dict(b["causes"].most_common(10)),
        "new_songs": new_songs,
        "no_meta_plays": b["no_meta"],
        "preview_plays": b["previews"],
        "unknown_plays": b["unknown"],
        "top_songs": top_songs,
        "top_artists": top_artists,
    }


out = {p: summarize(p) for p in ("2024", "2025", "2026H1", "2026late")}
(LOGS / "yearly_stats.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))

for p, s in out.items():
    print(f"\n== {p}: {s['plays']} 次 / {s['distinct_songs']} 首 / {s['distinct_artists']} 位作者 / "
          f"{s['active_days']} 天 / {s['listened_hours']} 小时 / 平均 {s['avg_listened_sec']}s")
    print("  秒切<10s", s["skip_under_10s"], "完播率", s["completion_rate"], "深夜", s["late_night_share"])
    print("  月度", s["months"])
    print("  Top5", [(x["song"], x["plays"]) for x in s["top_songs"][:5]])
    print("  作者Top5", [(x["artist"], x["plays"]) for x in s["top_artists"][:5]])
