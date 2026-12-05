#!/usr/bin/env python3
"""Content-side statistics: artists, release years, popularity.

Joins songs.jsonl (behaviour) with song_meta.json / album_meta.json (fetched
from the local @neteasecloudmusicapienhanced server).
"""
import json
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime

ROOT = "/home/dsy/Projects/temp/music-taste/rpi-logs"
SONGS = [json.loads(l) for l in open(f"{ROOT}/songs.jsonl", encoding="utf-8")]
META = json.load(open(f"{ROOT}/song_meta.json", encoding="utf-8"))
ALBUM = json.load(open(f"{ROOT}/album_meta.json", encoding="utf-8"))

# 洛天依的多种写法要合并，否则单推程度会被低估（见 听歌口味变化分析.md §1.1.1）：
# 同名不同 id（906118 / 59655434 / 0）、带后缀（V4/AI/（萌）/（凝））、
# 以及「洛天依 / 言和」这种把多个艺人塞进一个字段的写法。
ALIAS = {
    "洛天依": "洛天依",
    "洛天依Official": "洛天依",
    "洛天依official": "洛天依",
    "洛天依_Luo Tianyi": "洛天依",
    "初音未来": "初音ミク",
}
SPLIT = re.compile(r"\s*[/、,，]\s*")


def norm(name):
    name = (name or "").strip()
    if "洛天依" in name:
        return "洛天依"
    if "星尘" in name:
        return "星尘"
    return ALIAS.get(name, name)


def artists_of(m):
    out = set()
    for a in m.get("artists") or []:
        for part in SPLIT.split(a or ""):
            if part.strip():
                out.add(norm(part))
    return out


def year_of(sid):
    m = META.get(str(sid))
    if not m or not m.get("album_id"):
        return None
    a = ALBUM.get(str(m["album_id"]))
    if not a or not a.get("publish"):
        return None
    try:
        return datetime.fromtimestamp(a["publish"] / 1000).year
    except (ValueError, OSError, OverflowError):
        return None


def main():
    known = [s for s in SONGS if s["song_id"] and str(s["song_id"]) in META]
    print(f"曲目 {len(SONGS)}，有元数据 {len(known)}，缺 {len(SONGS)-len(known)}")

    # ---- artists ------------------------------------------------------
    by_plays = Counter()
    by_songs = Counter()
    for s in known:
        m = META[str(s["song_id"])]
        for a in artists_of(m):
            by_plays[a] += s["plays"]
            by_songs[a] += 1
    tot = sum(s["plays"] for s in known)
    print(f"\n艺人（按播放，总播放 {tot}）")
    for a, n in by_plays.most_common(12):
        print(f"{a:<22}{n:>7} {n/tot*100:5.1f}%  {by_songs[a]:>4} 首")
    top5 = sum(n for _, n in by_plays.most_common(5))
    print(f"Top5 艺人占播放 {top5/tot*100:.1f}%")

    # ---- years --------------------------------------------------------
    y_plays = Counter()
    y_songs = Counter()
    unknown = 0
    for s in known:
        y = year_of(s["song_id"])
        if not y:
            unknown += 1
            continue
        y_plays[y] += s["plays"]
        y_songs[y] += 1
    ty = sum(y_plays.values())
    print(f"\n发行年代（{unknown} 首无年份；有年份的播放 {ty}）")
    for y in sorted(y_plays):
        if y_plays[y] / ty < 0.01:
            continue
        print(f"{y}  {y_plays[y]:>7} {y_plays[y]/ty*100:5.1f}%   {y_songs[y]:>4} 首")

    # ---- new-song release year over time -------------------------------
    rows = []
    for s in known:
        if not s["first"]:
            continue
        y = year_of(s["song_id"])
        if not y:
            continue
        rows.append((s["first"][:7], y, s["plays"]))
    print(f"\n每月首次听到的曲目：发行年份中位（样本 {len(rows)}）")
    per = defaultdict(list)
    for m, y, _ in rows:
        per[m].append(y)
    for m in sorted(per):
        if len(per[m]) < 5:
            continue
        print(f"{m}  n={len(per[m]):>4}  年份中位 {int(statistics.median(per[m]))}")

    # ---- popularity ---------------------------------------------------
    pops = [(META[str(s["song_id"])]["pop"], s["plays"]) for s in known
            if META[str(s["song_id"])]["pop"] is not None]
    pops.sort()
    half = len(pops) // 2
    print(f"\n热度 pop 中位 {pops[half][0]}；听的东西 pop 中位 {statistics.median(p for p, _ in pops)}")
    lo = [p for p, n in pops if p < 40]
    hi = [p for p, n in pops if p >= 80]
    print(f"pop<40 的曲目 {len(lo)}（{len(lo)/len(pops)*100:.1f}%），pop>=80 的 {len(hi)}")
    # 播放量高的是不是更主流
    top = sorted(known, key=lambda s: -s["plays"])[:200]
    tp = [META[str(s["song_id"])]["pop"] for s in top if META[str(s["song_id"])]["pop"] is not None]
    print(f"播放 Top200 的 pop 中位 {statistics.median(tp):.0f} vs 全体 {statistics.median(p for p, _ in pops)}")

    # ---- duration -----------------------------------------------------
    durs = [META[str(s["song_id"])]["duration_ms"] / 60000 for s in known
            if META[str(s["song_id"])]["duration_ms"]]
    durs.sort()
    print(f"\n单曲时长中位 {statistics.median(durs):.1f} 分钟，p10 {durs[len(durs)//10]:.1f}，"
          f"p90 {durs[int(len(durs)*0.9)]:.1f}，>8 分钟的 {sum(1 for d in durs if d > 8)} 首")


if __name__ == "__main__":
    main()
