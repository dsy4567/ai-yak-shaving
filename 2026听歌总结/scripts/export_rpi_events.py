#!/usr/bin/env python3
"""导出树莓派逐条播放事件 → data/rpi_play_events.csv。

口径：
- 取 actions.jsonl 中 action == "play_track" 的行（主表口径，不用 events.jsonl.gz）。
- 时间窗：2026-01-01 <= date(ts) <= 2026-12-20（Asia/Shanghai，ts 为校正后时间）。
- event_id = run#seq；raw_ref 记录源文件行号。
- short_play_lt30 由 listened_sec < 30 得出；listened_sec 缺失时留空，不推断。
- device 固定为 rpi。
"""
import csv
import json
import re
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C

TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}):")

COLUMNS = [
    "source", "event_id", "run", "seq", "ts", "date", "hour", "device",
    "song_id", "song_name", "cause", "confidence", "pid", "playlist",
    "listened_sec", "short_play_lt30", "raw_ref",
]


def main():
    rows = []
    skipped_bad_ts = 0
    for lineno, line in enumerate(open(C.RPI_ACTIONS, encoding="utf-8"), 1):
        r = json.loads(line)
        if r.get("action") != "play_track":
            continue
        ts = r.get("ts") or ""
        m = TS_RE.match(ts)
        if not m:
            skipped_bad_ts += 1
            continue
        date, hour = m.group(1), int(m.group(2))
        if date < C.YEAR_START_STR or date > C.CUTOFF_STR:
            continue
        sec = r.get("listened_sec")
        if sec is None:
            short = ""
        else:
            short = 1 if sec < 30 else 0
        rows.append({
            "source": "rpi",
            "event_id": f"{r.get('run')}|{r.get('seq')}",
            "run": r.get("run"),
            "seq": r.get("seq"),
            "ts": ts,
            "date": date,
            "hour": hour,
            "device": "rpi",
            "song_id": "" if r.get("song_id") is None else r.get("song_id"),
            "song_name": r.get("song") or "",
            "cause": r.get("cause") or "",
            "confidence": r.get("confidence") or "",
            "pid": "" if r.get("pid") is None else r.get("pid"),
            "playlist": r.get("playlist") or "",
            "listened_sec": "" if sec is None else sec,
            "short_play_lt30": short,
            "raw_ref": f"{C.rel(C.RPI_ACTIONS)}:L{lineno}",
        })
    rows.sort(key=lambda x: (x["ts"], x["event_id"]))

    out = C.DATA_DIR / "rpi_play_events.csv"
    with open(out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)

    print(f"wrote {out}: {len(rows)} 行（窗口 2026-01-01～{C.CUTOFF_STR}）")
    if skipped_bad_ts:
        print(f"  跳过无法解析 ts 的 play_track: {skipped_bad_ts}")
    print(f"  listened_sec 缺失: {sum(1 for x in rows if x['listened_sec'] == '')} 条")
    print(f"  song_id 缺失: {sum(1 for x in rows if x['song_id'] == '')} 条")


if __name__ == "__main__":
    main()
