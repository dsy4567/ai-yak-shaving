#!/usr/bin/env python3
"""用 LRC 时间轴统计曲式：人声进入、尾奏、间奏、句间距 → data/structure.json

比用能量门限切乐句可靠：人声分离残差在个别曲目中只比人声低 20 dB。
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CREDIT = re.compile(r"^(作词|作曲|编曲|演唱|调教|混音|PV|曲绘|吉他|贝斯|和声|母带|制作|出品|监制|录音|策划|映像|英译)")


def parse(lrc):
    out = []
    for line in lrc.splitlines():
        m = re.match(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)", line)
        if not m:
            continue
        t = int(m.group(1)) * 60 + float(m.group(2))
        txt = m.group(3).strip()
        if txt and not CREDIT.match(txt):
            out.append((t, txt))
    return out


def main():
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    rows = []
    for s in songs:
        if s["type"] != "original":
            continue
        lines = parse(s["lyricsRawLrc"])
        dur = s["durationMs"] / 1000
        if not lines:
            rows.append({"index": s["index"], "name": s["name"], "durationSec": round(dur, 1),
                         "note": "无 LRC 歌词行，未做曲式统计"})
            continue
        first, last = lines[0][0], lines[-1][0]
        gaps = [(round(lines[i + 1][0] - lines[i][0], 1), round(lines[i][0], 1))
                for i in range(len(lines) - 1)]
        breaks = [(g, t) for g, t in gaps if g >= 4.5]
        rows.append({
            "index": s["index"], "name": s["name"],
            "durationSec": round(dur, 1),
            "vocalInSec": round(first, 1),
            "lastLyricSec": round(last, 1),
            "outroSec": round(dur - last, 1),
            "lyricLines": len(lines),
            "longGapCount": len(breaks),
            "longGaps": breaks[:10],
        })
        print(f"{s['name']:<8} 时长 {dur:5.0f}s | 人声 {first:5.1f}s | 尾奏 {dur-last:5.1f}s | "
              f"行 {len(lines):>2} | ≥4.5s 空档 {len(breaks)}: {[b[0] for b in breaks]}")
    (DATA / "structure.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), "utf8")


if __name__ == "__main__":
    main()
