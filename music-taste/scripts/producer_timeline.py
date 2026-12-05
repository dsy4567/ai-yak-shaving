#!/usr/bin/env python3
"""P主 的时间轴：谁在哪个月入坑、哪个月成为主力、哪个月淡出。

Consumes rpi-logs/song_producers.json (written by producers.py) plus the
corrected play timeline.

Classes
  常驻     span >= 18 months, active >= 10 months, still played in the last 3 months
  淡出     peak in the first third of its span, last play >= 6 months before the end
  新入     first play within the last 6 months of data
  间断     everything else

Outputs rpi-logs/producers_timeline.json.
"""
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"


def load_segments():
    seg = {}
    for line in open(OUT / "runs_timed.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if not r.get("nominal_start"):
            continue
        seg[r["run_id"]] = (datetime.fromisoformat(r["nominal_start"]),
                            [(s["from_ms"], s["offset_s"]) for s in (r.get("segments") or [])])
    return seg


def real_time(seg, run, ms):
    base, pts = seg[run]
    off = 0
    for f, o in pts:
        if ms >= f:
            off = o
    return base + timedelta(milliseconds=ms, seconds=off)


def month_add(m, k):
    y, mo = int(m[:4]), int(m[5:7]) + k
    y += (mo - 1) // 12
    mo = (mo - 1) % 12 + 1
    return f"{y:04d}-{mo:02d}"


def main():
    song_prod = json.load(open(OUT / "song_producers.json", encoding="utf-8"))
    seg = load_segments()

    monthly = defaultdict(Counter)          # producer -> month -> plays
    for line in open(OUT / "actions.jsonl", encoding="utf-8"):
        a = json.loads(line)
        if a["action"] != "play_track":
            continue
        prods = song_prod.get(str(a.get("song_id") or ""))
        if not prods:
            continue
        m = real_time(seg, a["run"], a["t_ms"]).strftime("%Y-%m")
        for p in prods:
            monthly[p][m] += 1

    all_months = sorted({m for c in monthly.values() for m in c})
    first_m, last_m = all_months[0], all_months[-1]
    # 2026-07~09 无日志、10~11 只有零星几条：分类要用「有效结束月」
    tot_by_month = Counter()
    for c in monthly.values():
        tot_by_month.update(c)
    end_m = max(m for m in all_months if tot_by_month[m] >= 200)
    span_all = (int(end_m[:4]) - int(first_m[:4])) * 12 + int(end_m[5:7]) - int(first_m[5:7])
    breadth = Counter({m: 0 for m in all_months})
    for p, c in monthly.items():
        for m in c:
            breadth[m] += 1

    rows = []
    for p, c in monthly.items():
        tot = sum(c.values())
        if tot < 100:
            continue
        months = sorted(c)
        peak_m, peak_v = max(c.items(), key=lambda kv: kv[1])
        span = (int(months[-1][:4]) - int(months[0][:4])) * 12 + int(months[-1][5:7]) - int(months[0][5:7])
        active = len(months)
        cls = "间断"
        if months[0] >= month_add(end_m, -5):
            cls = "新入"
        elif span >= 18 and active >= 10 and months[-1] >= month_add(end_m, -2):
            cls = "常驻"
        elif months[-1] <= month_add(end_m, -6) and \
                int(peak_m[:4]) * 12 + int(peak_m[5:7]) <= \
                (int(months[0][:4]) * 12 + int(months[0][5:7]) + span // 3):
            cls = "淡出"
        # 峰值月占比：是不是靠一个月冲起来的
        recent = sum(v for m, v in c.items() if m >= "2026-01")
        rows.append({"producer": p, "plays": tot, "songs_months": active,
                     "recent_share": round(recent / tot, 3),
                     "first": months[0], "last": months[-1], "span_months": span,
                     "peak_month": peak_m, "peak_plays": peak_v,
                     "peak_share": round(peak_v / tot, 3), "class": cls,
                     "monthly": dict(sorted(c.items()))})
    rows.sort(key=lambda r: -r["plays"])

    res = {"months": all_months, "first": first_m, "last": last_m,
           "span_months": span_all, "effective_end": end_m, "breadth_by_month": dict(sorted(breadth.items())),
           "producers": rows}
    json.dump(res, open(OUT / "producers_timeline.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    print(f"数据跨度 {first_m} → {end_m}（{span_all+1} 个月，有效）  P主(>=100 播放) {len(rows)}")
    print(f"{'P主':18}{'播放':>6} {'首月':>8} {'峰月':>8} {'末月':>8} {'月数':>4} "
          f"{'峰占':>5}  类")
    for r in rows[:18]:
        print(f"{r['producer'][:16]:18}{r['plays']:6} {r['first']:>8} {r['peak_month']:>8} "
              f"{r['last']:>8} {r['songs_months']:4} {r['peak_share']:5.2f}  {r['class']}")
    print("\n每月活跃 P主 数:", {m: breadth[m] for m in all_months})
    print("分类统计:", Counter(r["class"] for r in rows))


if __name__ == "__main__":
    main()
