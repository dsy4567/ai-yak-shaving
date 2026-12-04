#!/usr/bin/env python3
"""把 data/bpm-raw.txt 解析成 data/bpm-timinganlyz.json（按音频文件序号对齐 songs.json）"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
by_file = {Path(s["audioFile"]).name: s for s in songs}

raw = (DATA / "bpm-raw.txt").read_text("utf8").splitlines()
cur = None
merged = {}
for line in raw:
    line = line.strip()
    m = re.match(r"^=== (.+\.mp3)$", line)
    if m:
        cur = by_file.get(m.group(1))
        if cur and cur["id"] not in merged:
            merged[cur["id"]] = {"index": cur["index"], "id": cur["id"], "name": cur["name"]}
        continue
    if not cur or cur["id"] not in merged:
        continue
    mb = re.match(r"^BPM:\s*([\d.]+)", line)
    mo = re.match(r"^Offset:\s*(-?[\d.]+)", line)
    if mb:
        merged[cur["id"]]["bpm"] = round(float(mb.group(1)), 3)
    elif mo:
        merged[cur["id"]]["offsetMs"] = round(float(mo.group(1)), 1)

result = sorted(merged.values(), key=lambda x: x["index"])

missing = [s["name"] for s in songs if s["id"] not in {r["id"] for r in result}]
out = {
    "source": "TimingAnlyz 0.32.4 (Wine)，直接测原文件 320k mp3",
    "note": "BPM 可信；offset 可能差 1/x 拍，仅用于节拍网格参考",
    "missing": missing,
    "songs": result,
}
(DATA / "bpm-timinganlyz.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")
print(f"写入 {len(result)} 首；缺失 {missing}")
