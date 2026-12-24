#!/usr/bin/env python3
"""导出官方逐条播放记录 → data/official_history_events.csv。

口径：
- 源：../music-taste/raw/device-play-record/history/events.jsonl（只读）。
- 按 (songId, playTime, deviceId) 去重，保留首次出现；输出不包含 deviceId/ipLocation。
- 时间窗：date <= 2026-12-20（Asia/Shanghai；playTime 为播放结束时间）。
- device 归一为 phone / web；event_id = sha1(去重键) 前 16 位；raw_ref 记录源行号。
- song_* 字段取自播放时刻的 songData 快照，不与 meta.sqlite3 混用。
"""
import csv
import datetime
import hashlib
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C

COLUMNS = [
    "source", "event_id", "play_time_unix", "ts", "date", "hour", "device",
    "effective", "short_play_lt30", "tags", "song_id", "song_name",
    "artists", "album", "duration_ms", "fee", "pop", "raw_ref",
]


def main():
    rows = []
    seen = set()
    dup = 0
    after_cutoff = 0
    for lineno, line in enumerate(open(C.HISTORY_EVENTS, encoding="utf-8"), 1):
        r = json.loads(line)
        key = (r.get("songId"), r.get("playTime"), r.get("deviceId"))
        if key in seen:
            dup += 1
            continue
        seen.add(key)

        play_time = r["playTime"]
        dt = datetime.datetime.fromtimestamp(play_time, C.TZ)
        date = dt.strftime("%Y-%m-%d")
        if date > C.CUTOFF_STR:
            after_cutoff += 1
            continue

        name = r.get("deviceName") or ""
        device = "web" if ("网页" in name or "web" in name.lower()) else "phone"
        eff = bool(r.get("effective"))
        tags = ";".join(t.get("tag") or "" for t in (r.get("tags") or []))
        sd = r.get("songData") or {}
        ar = " / ".join(a.get("name") or "" for a in (sd.get("ar") or []))
        al = (sd.get("al") or {}).get("name") or ""
        eid = hashlib.sha1("|".join(str(x) for x in key).encode()).hexdigest()[:16]
        rows.append({
            "source": "official_history",
            "event_id": eid,
            "play_time_unix": play_time,
            "ts": dt.strftime("%Y-%m-%d %H:%M:%S"),
            "date": date,
            "hour": dt.hour,
            "device": device,
            "effective": 1 if eff else 0,
            "short_play_lt30": 0 if eff else 1,
            "tags": tags,
            "song_id": r.get("songId"),
            "song_name": sd.get("name") or "",
            "artists": ar,
            "album": al,
            "duration_ms": "" if sd.get("dt") is None else sd.get("dt"),
            "fee": "" if sd.get("fee") is None else sd.get("fee"),
            "pop": "" if sd.get("pop") is None else sd.get("pop"),
            "raw_ref": f"{C.rel(C.HISTORY_EVENTS)}:L{lineno}",
        })
    rows.sort(key=lambda x: (x["play_time_unix"], x["event_id"]))

    out = C.DATA_DIR / "official_history_events.csv"
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    print(f"wrote {out}: {len(rows)} 行（date <= {C.CUTOFF_STR}）")
    print(f"  去重跳过: {dup} 条；截止线后剔除: {after_cutoff} 条")
    print(f"  日期范围: {rows[0]['date']}～{rows[-1]['date']}")


if __name__ == "__main__":
    main()
