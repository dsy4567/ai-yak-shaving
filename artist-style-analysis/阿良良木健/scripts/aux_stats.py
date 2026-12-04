#!/usr/bin/env python3
"""辅助统计：署名角色、配对版本对照、时期分组、单曲 LRC 时间线"""
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
ac = {x["id"]: x for x in json.loads((DATA / "acoustic.json").read_text("utf8"))}
bpm = {x["id"]: x for x in json.loads((DATA / "bpm-timinganlyz.json").read_text("utf8"))["songs"]}

print("=== 1. LRC 署名角色统计 ===")
roles = Counter()
role_by_person = {}
for s in songs:
    for line in (s["lyricsRawLrc"] or "").split("\n"):
        m = re.match(r"^\[[^\]]*\]\s*([^:：]{1,8})\s*[:：]\s*(.+)$", line)
        if m:
            r, who = m.group(1).strip(), m.group(2).strip()
            roles[r] += 1
            role_by_person.setdefault(r, Counter())[who] += 1
for r, c in roles.most_common(14):
    top = role_by_person[r].most_common(3)
    print("  %-6s %3d 次 | %s" % (r, c, "、".join("%s×%d" % (w[:22], n) for w, n in top)))

print("\n=== 2. 配对版本对照 ===")
pairs = {}
for s in songs:
    if s.get("pairId"):
        pairs.setdefault(s["pairId"], []).append(s)
for pid, arr in pairs.items():
    print("  [%s]" % pid)
    for s in arr:
        a = ac[s["id"]]
        print("    %-14s %s %4.0fs | TA %6.1f → 拍级 %5.1f | RMS %5.1f 动态 %4.1f 质心 %4.0f ZCR %.4f 低 %.3f 谐 %.3f %s"
              % (s["album"][:14], s["name"][:16], s["durationMs"] / 1000,
                 bpm[s["id"]]["bpm"], a["tempo"], a["rmsDbMean"], a["dynamicRangeDb"],
                 a["centroidHz"], a["zcr"], a["lowRatio"], a["harmonicRatio"], a["key"]))

print("\n=== 3. 时期分组 ===")
eras = [("2013-2016 出道/恋爱理论", 2013, 2016), ("2017-2019 洛天依作品2号+奇爱人生", 2017, 2019),
        ("2020-2025 异托邦/最后DISCO", 2020, 2025), ("2026 新作", 2026, 2026)]
for label, y0, y1 in eras:
    sel = []
    for s in songs:
        y = s.get("publishYear") or 0
        if y0 <= y <= y1:
            sel.append((s, ac[s["id"]]))
    if not sel:
        continue
    import statistics as st
    print("  %-34s n=%2d | BPM中位 %5.1f | RMS %5.1f | 动态 %4.1f | 质心 %4.0f | ZCR %.4f | 低频 %.3f"
          % (label, len(sel), st.median([a["tempo"] for _, a in sel]),
             st.median([a["rmsDbMean"] for _, a in sel]), st.median([a["dynamicRangeDb"] for _, a in sel]),
             st.median([a["centroidHz"] for _, a in sel]), st.median([a["zcr"] for _, a in sel]),
             st.median([a["lowRatio"] for _, a in sel])))

print("\n=== 4. LRC 时间线 ===")
target = int(__import__("sys").argv[1]) if len(__import__("sys").argv) > 1 else 11
s = next(x for x in songs if x["index"] == target)
print("曲名：%s ｜ %s ｜ 时长 %.1fs" % (s["name"], s["album"], s["durationMs"] / 1000))
for line in s["lyricsRawLrc"].split("\n"):
    m = re.match(r"\[(\d+):(\d+)[.:](\d+)\](.*)", line)
    if not m:
        continue
    frac = int(m.group(3))
    sec = int(m.group(1)) * 60 + int(m.group(2)) + (frac / 1000 if len(m.group(3)) == 3 else frac / 100)
    txt = re.sub(r"^\[[^\]]*\]", "", m.group(4)).strip()
    if txt:
        print("  %7.2f  %s" % (sec, txt))
