#!/usr/bin/env python3
"""把 data/bpm-raw.txt（TimingAnlyz 原始输出）合并成 data/bpm-timinganlyz.json。
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

raw = (DATA / "bpm-raw.txt").read_text("utf8")
by_file = {}
cur, bpm = None, None
for line in raw.splitlines():
    m = re.match(r"=== (\S+)", line)
    if m:
        cur, bpm = m.group(1), None
        continue
    m = re.match(r"BPM:\s+([\d.]+)", line)
    if m:
        bpm = float(m.group(1))
        continue
    m = re.match(r"Offset:\s+(-?\d+)", line)
    if m and cur and bpm is not None:
        by_file[cur] = (bpm, int(m.group(1)))

songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
rows = []
for s in songs:
    key = Path(s["audioFile"]).name
    if key not in by_file:
        print("缺测：", s["name"])
        continue
    b, o = by_file[key]
    rows.append({"index": s["index"], "id": s["id"], "name": s["name"],
                 "bpm": round(b, 3), "offsetMs": o})

out = {
    "source": "TimingAnlyz 0.32.4 (Wine)，直接测原文件 48kHz",
    "note": "BPM 可信；offset 可能差 1/x 拍，仅作参考，未用于分析。原曲与伴奏成对测量，可互校",
    "songs": rows,
}
(DATA / "bpm-timinganlyz.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")
print(f"完成：{len(rows)} 首")
