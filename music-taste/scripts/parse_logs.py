#!/usr/bin/env python3
"""Parse rpi-tools session logs into a unified event table.

Log line format (stable across the repo's history):
    I: [<ms since start>] [<module>] <message>
    W: ... / E: ...
Exit line has no module:
    I: [<ms>] 已退出, 代码: 0

Session start time comes from the file name:
    - Chinese: 2024年-11月-17日-星期日-165917-CST.log
    - English: Thu-28-Nov-191604-CST-2024.log
"""
import csv
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

LOG_DIRS = [
    Path("/home/dsy/rpi-tools/data/logs"),
    Path("/home/dsy/Projects/temp/music-taste/rpi-tools_dataBackup/logs"),
]
OUT_DIR = Path("/home/dsy/Projects/temp/music-taste/rpi-logs")

CN_MONTH = {f"{i}月": i for i in range(1, 13)}
EN_MONTH = {m: i + 1 for i, m in enumerate(
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}
CN_WEEK = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]

LINE_RE = re.compile(r"^([IWE]): \[(\d+)\](?: \[([^\]]+)\])? ?(.*)$")

def parse_name(name):
    stem = name[:-4] if name.endswith(".log") else name
    # Chinese: 2024年-11月-17日-星期日-165917-CST
    m = re.match(r"^(\d{4})年-(\d{1,2})月-(\d{1,2})日-(星期[一二三四五六日])-(\d{6})-CST$", stem)
    if m:
        y, mo, d, _w, hms = m.groups()
        return datetime(int(y), int(mo), int(d),
                        int(hms[0:2]), int(hms[2:4]), int(hms[4:6]))
    # English, day-first: Thu-28-Nov-191604-CST-2024 (day may be space padded)
    m = re.match(r"^[A-Za-z]{3}-[\s-]*(\d{1,2})-([A-Za-z]{3})-(\d{6})-CST-(\d{4})$", stem)
    if m:
        d, mon, hms, y = m.groups()
        return datetime(int(y), EN_MONTH[mon], int(d),
                        int(hms[0:2]), int(hms[2:4]), int(hms[4:6]))
    # English, month-first: Sat-Oct-26-202454-CST-2024
    m = re.match(r"^[A-Za-z]{3}-([A-Za-z]{3})-[\s-]*(\d{1,2})-(\d{6})-CST-(\d{4})$", stem)
    if m:
        mon, d, hms, y = m.groups()
        return datetime(int(y), EN_MONTH[mon], int(d),
                        int(hms[0:2]), int(hms[2:4]), int(hms[4:6]))
    return None

def sha1(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        while True:
            b = f.read(1 << 20)
            if not b:
                break
            h.update(b)
    return h.hexdigest()

def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    seen = {}
    files = []
    bad_names = []
    for d in LOG_DIRS:
        for p in sorted(d.glob("*.log")):
            st = parse_name(p.name)
            if st is None:
                bad_names.append(str(p))
                continue
            h = sha1(p)
            if h in seen:
                continue
            seen[h] = p
            files.append((p, st))
    files.sort(key=lambda x: x[1])

    events_path = OUT_DIR / "events.csv"
    sessions_path = OUT_DIR / "sessions.csv"
    n_events = 0
    with open(events_path, "w", newline="", encoding="utf-8") as fe, \
         open(sessions_path, "w", newline="", encoding="utf-8") as fs:
        we = csv.writer(fe)
        ws = csv.writer(fs)
        we.writerow(["session", "start", "abs_time", "ms", "level", "module", "message"])
        ws.writerow(["session", "start", "file", "last_ms", "duration_s", "lines",
                     "plays", "ends", "pauses", "resumes", "errors", "warns"])
        for i, (p, st) in enumerate(files):
            sid = i
            lines = plays = ends = pauses = resumes = errs = warns = 0
            last_ms = 0
            try:
                with open(p, "r", encoding="utf-8", errors="replace") as f:
                    for line in f:
                        m = LINE_RE.match(line.rstrip("\n"))
                        if not m:
                            continue
                        level, ms, mod, msg = m.groups()
                        ms = int(ms)
                        last_ms = max(last_ms, ms)
                        lines += 1
                        if level == "E":
                            errs += 1
                        elif level == "W":
                            warns += 1
                        if mod == "播放器":
                            if msg.startswith("正在播放"):
                                plays += 1
                            elif msg == "结束":
                                ends += 1
                            elif msg == "暂停":
                                pauses += 1
                            elif msg == "播放":
                                resumes += 1
                        abs_time = (st + timedelta(milliseconds=ms)).isoformat(sep=" ")
                        we.writerow([sid, st.isoformat(sep=" "), abs_time, ms, level,
                                     mod or "", msg])
                        n_events += 1
            except Exception as e:
                print(f"ERR {p}: {e}", file=sys.stderr)
            ws.writerow([sid, st.isoformat(sep=" "), p.name, last_ms,
                         round(last_ms / 1000), lines, plays, ends, pauses, resumes, errs, warns])

    print(f"files={len(files)} events={n_events} bad_names={len(bad_names)}")
    if bad_names:
        print("bad names:", bad_names[:10])
    if files:
        print("range:", files[0][1], "->", files[-1][1])

if __name__ == "__main__":
    main()
