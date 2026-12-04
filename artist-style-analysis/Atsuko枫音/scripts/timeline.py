#!/usr/bin/env python3
"""从原始 LRC 提取逐首结构指标：人声进入、结束、行数、行间隔、尾声长度
输出 data/timeline.json
"""
import json
import re
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
TS = re.compile(r"\[(\d+):(\d+(?:\.\d+)?)\]")
CREDIT = re.compile(r"^\s*(作词|作曲|作编曲|编曲|制作人|出品|发行|监制|混音|母带|录音|吉他|贝斯|和声|键盘|鼓|弦乐|OP|SP|词|曲|录音室|统筹|企划|封面|文案|策划|调教|调校|曲绘|绘图|绘|映像|视|PV|演唱|协力|英译|音乐|画师)\s*[:：/·]")


def parse(lrc):
    rows = []
    for line in lrc.splitlines():
        stamps = TS.findall(line)
        text = TS.sub("", line).strip()
        if not stamps or not text or CREDIT.match(text):
            continue
        t = int(stamps[0][0]) * 60 + float(stamps[0][1])
        rows.append((t, text))
    rows.sort()
    return rows


def main():
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    out = []
    for s in songs:
        rows = parse(s.get("lyricsRawLrc") or "")
        dur = (s.get("durationMs") or 0) / 1000
        if not rows:
            out.append({"index": s["index"], "name": s["name"], "lines": 0, "durationSec": dur})
            print(f"[{s['index']:>2}] {s['name'][:16]:<18} 无 LRC")
            continue
        times = [t for t, _ in rows]
        gaps = np.diff(times)
        span = times[-1] - times[0]
        rec = {
            "index": s["index"], "name": s["name"], "durationSec": round(dur, 1),
            "firstVocalSec": round(times[0], 2), "lastVocalSec": round(times[-1], 2),
            "introSec": round(times[0], 2), "outroSec": round(dur - times[-1], 1),
            "vocalSpanSec": round(span, 1),
            "vocalSpanRatio": round(span / dur, 3) if dur else None,
            "lines": len(rows),
            "medianGapSec": round(float(np.median(gaps)), 2) if len(gaps) else None,
            "maxGapSec": round(float(gaps.max()), 1) if len(gaps) else None,
            "lineDensityPerMin": round(len(rows) / dur * 60, 1) if dur else None,
        }
        out.append(rec)
        print(f"[{s['index']:>2}] {s['name'][:16]:<18} 时长 {dur:>5.0f}s 首句 {rec['firstVocalSec']:>6.1f}s "
              f"末句 {rec['lastVocalSec']:>6.1f}s 尾声 {rec['outroSec']:>5.1f}s 行 {rec['lines']:>3} "
              f"行距 {rec['medianGapSec']} 覆盖 {rec['vocalSpanRatio']}")
    (DATA / "timeline.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")
    print("完成：data/timeline.json")


if __name__ == "__main__":
    main()
