#!/usr/bin/env python3
"""用 LRC 行间隔做 BPM 的条形自检：行间隔 / 小节时长 应接近整数或半整数。
用法：python lrc_grid.py
"""
import json
import re
import statistics
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
ac = {x["id"]: x for x in json.loads((DATA / "acoustic.json").read_text("utf8"))}

TS = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
VOICE_CREDIT = re.compile(r"^(作词|作曲|编曲|混音|调教|曲绘|PV|母带)")


def parse(lrc):
    out = []
    for line in lrc.splitlines():
        m = TS.match(line.strip())
        if not m:
            continue
        text = TS.sub("", line).strip()
        if not text:
            continue
        out.append((int(m.group(1)) * 60 + float(m.group(2)), text))
    return out


print("{:>2} {:<26}{:>6}BPM {:>8}行间隔中位数  间隔/小节  最近整/半小节".format("#", "曲名", "", ""))
for s in songs:
    ev = parse(s.get("lyricsRawLrc") or "")
    if len(ev) < 8:
        print(f"{s['index']:>2} {s['name'][:24]:<26} 行数不足")
        continue
    d = [b[0] - a[0] for a, b in zip(ev, ev[1:]) if b[0] - a[0] > 0.3]
    med = statistics.median(d)
    bpm = ac[s["id"]]["tempo"]
    bar = 240 / bpm  # 4/4 一小节秒数
    ratio = med / bar
    near = round(ratio * 2) / 2
    print(f"{s['index']:>2} {s['name'][:24]:<26}{bpm:>6.1f}{med:>10.2f}s {ratio:>8.2f} {near:>10.1f} 偏差 {abs(ratio-near):.2f}")
