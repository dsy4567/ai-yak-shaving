#!/usr/bin/env python3
"""Second pass: listening behaviour (not taste content).

Reads actions.jsonl + runs_timed.jsonl (for corrected time) and songs.jsonl,
prints the tables used in 听歌行为分析.md.
"""
import json
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta

ROOT = "/home/dsy/Projects/temp/music-taste/rpi-logs"
SONGS = [json.loads(l) for l in open(f"{ROOT}/songs.jsonl", encoding="utf-8")]
SONG = {s["key"]: s for s in SONGS}

SRC = {-1: "日推", -2: "喜欢", -3: "最喜欢", 0: "全部/自定义"}


def pct(x, n):
    return round(x / n * 100, 1) if n else 0


def load_segments():
    seg = {}
    for line in open(f"{ROOT}/runs_timed.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if r["segments"]:
            seg[r["run_id"]] = (datetime.fromisoformat(r["nominal_start"]), r["segments"])
    return seg


def real_time(seg, run, ms):
    s = seg.get(run)
    if not s:
        return None
    base, segs = s
    off = next(x["offset_s"] for x in reversed(segs) if x["from_ms"] <= ms)
    return base + timedelta(milliseconds=ms, seconds=off)


def src_of(pid):
    return SRC.get(pid, f"歌单:{pid}" if pid and pid > 0 else "未知")


def main():
    seg = load_segments()
    act = {(o["run"], o["seq"]): o for o in map(json.loads, open(f"{ROOT}/play_activity.jsonl", encoding="utf-8"))}
    src = defaultdict(lambda: {"n": 0, "secs": [], "fin": 0, "active": 0, "listen": 0})
    first_src = {}
    adopted = set()
    month_songs = defaultdict(set)
    month_new = Counter()
    per_month_src = defaultdict(Counter)

    for line in open(f"{ROOT}/actions.jsonl", encoding="utf-8"):
        a = json.loads(line)
        if a["action"] != "play_track":
            continue
        sid = a.get("song_id")
        key = f"id:{sid}" if sid else f"name:{a.get('song') or ''}"
        s = src_of(a.get("pid"))
        d = src[s]
        d["n"] += 1
        if a.get("listened_sec") is not None:
            d["secs"].append(a["listened_sec"])
        if a.get("cause") == "auto_advance":
            d["fin"] += 1
        o = act.get((a["run"], a["seq"]))
        if o:
            d["active"] += o["presence"] == "active"
            d["listen"] += o["mode"] == "listen"
        t = real_time(seg, a["run"], a["t_ms"])
        if not t:
            continue
        m = t.strftime("%Y-%m")
        per_month_src[m][s] += 1
        if key not in first_src:
            first_src[key] = s
        elif first_src[key] != s:
            adopted.add(key)
        month_songs[m].add(key)

    print(f"{'来源':<14}{'播放':>8}{'<10s%':>8}{'中位秒':>8}{'播完%':>7}{'在场%':>7}{'聆听%':>7}")
    for s, d in sorted(src.items(), key=lambda x: -x[1]["n"]):
        med = statistics.median(d["secs"]) if d["secs"] else 0
        short = sum(1 for x in d["secs"] if x < 10)
        print(f"{s:<14}{d['n']:>8}{pct(short, len(d['secs'])):>8}{med:>8}"
              f"{pct(d['fin'], d['n']):>7}{pct(d['active'], d['n']):>7}{pct(d['listen'], d['n']):>7}")

    dr = [k for k, v in first_src.items() if v == "日推"]
    print(f"\n首次从日推听到的 {len(dr)} 首，之后在别的来源又出现 {sum(1 for k in dr if k in adopted)}"
          f"（{pct(sum(1 for k in dr if k in adopted), len(dr))}%）")
    print(f"其中被点喜欢 {sum(1 for k in dr if SONG.get(k, {}).get('liked'))}")

    print(f"\n{'播放':>5}{'播完':>5}{'天数':>5}  {'歌名'}")
    for s in sorted(SONGS, key=lambda x: -x["plays"])[:15]:
        print(f"{s['plays']:>5}{s['finished']:>5}{s['active_days']:>5}  {s['name'][:36]}")

    rows = [s for s in SONGS if s["plays"] >= 5 and s["first"] and s["last"]]
    spans = [(datetime.fromisoformat(s["last"]) - datetime.fromisoformat(s["first"])).total_seconds() / 86400
             for s in rows]
    print(f"\n播放≥5 的 {len(rows)} 首：活跃天数中位 {statistics.median(s['active_days'] for s in rows)}，"
          f"跨度中位 {statistics.median(spans):.0f} 天，跨度>180 天 {sum(1 for d in spans if d > 180)} 首")

    print(f"\n{'月份':<9}{'曲目':>6}{'新面孔%':>9}  主要来源")
    for m in sorted(month_songs):
        keys = month_songs[m]
        new = sum(1 for k in keys if SONG.get(k, {}).get("first", "")[:7] == m)
        top3 = "、".join(f"{k}{v}" for k, v in per_month_src[m].most_common(3))
        print(f"{m:<9}{len(keys):>6}{pct(new, len(keys)):>9}  {top3}")


if __name__ == "__main__":
    main()
