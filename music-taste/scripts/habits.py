#!/usr/bin/env python3
"""Micro-habits: likes, pause/resume, volume.

Questions
  * 一首歌从第一次被听到、到被点喜欢，隔了多久？（喜欢是「一见钟情」还是「日久生情」）
  * 点喜欢前通常已经听过几遍？
  * 暂停之后有多大概率继续？暂停多久？
  * 音量在哪些时段被调、往哪个方向调？

Outputs rpi-logs/habits.json.
"""
import json
import statistics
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


def main():
    seg = load_segments()
    acts = []
    for line in open(OUT / "actions.jsonl", encoding="utf-8"):
        a = json.loads(line)
        a["t"] = real_time(seg, a["run"], a["t_ms"])
        acts.append(a)
    acts.sort(key=lambda a: a["t"])

    # ---- 喜欢：从第一次听到到点喜欢 ----
    first_play, like_time = {}, {}
    plays_before_like = {}
    seen = Counter()
    for a in acts:
        if a["action"] == "play_track" and a.get("song_id"):
            sid = str(a["song_id"])
            seen[sid] += 1
            first_play.setdefault(sid, a["t"])
            if sid not in like_time:
                plays_before_like[sid] = seen[sid]
        elif a["action"] in ("like_add",) and a.get("song_id"):
            sid = str(a["song_id"])
            like_time.setdefault(sid, a["t"])

    lat_h, lat_d, n_before = [], [], []
    for sid, lt in like_time.items():
        if sid in first_play:
            d = (lt - first_play[sid]).total_seconds()
            if d >= 0:
                lat_h.append(d / 3600)
                lat_d.append(d / 86400)
                n_before.append(plays_before_like.get(sid, 1))

    # ---- 暂停 / 继续 ----
    pause_dur, resumed = [], 0
    pauses = 0
    last_pause = None
    for a in acts:
        if a["action"] == "pause":
            pauses += 1
            last_pause = a["t"]
        elif a["action"] == "resume" and last_pause:
            paused = (a["t"] - last_pause).total_seconds()
            if 0 <= paused < 6 * 3600:
                pause_dur.append(paused)
                resumed += 1
            last_pause = None
        elif a["action"] == "play_track":
            last_pause = None

    # ---- 音量 ----
    vol_hour = Counter()
    vol_dir = Counter()
    vol_by_hour = defaultdict(list)
    for a in acts:
        if a["action"] != "volume":
            continue
        vol_hour[a["t"].hour] += 1
        d = a.get("delta")
        if d:
            vol_dir["+" if d > 0 else "-"] += 1
            vol_by_hour[a["t"].hour].append(d)

    res = {
        "likes_with_history": len(lat_d),
        "like_latency_days": {
            "median": round(statistics.median(lat_d), 2) if lat_d else None,
            "p25": round(statistics.quantiles(lat_d, n=4)[0], 2) if len(lat_d) > 3 else None,
            "p75": round(statistics.quantiles(lat_d, n=4)[2], 2) if len(lat_d) > 3 else None,
            "same_day": round(sum(1 for x in lat_d if x < 1) / len(lat_d), 3) if lat_d else None,
            "within_week": round(sum(1 for x in lat_d if x <= 7) / len(lat_d), 3) if lat_d else None,
        },
        "plays_before_like": {
            "median": statistics.median(n_before) if n_before else None,
            "hist": dict(Counter(min(n, 10) for n in n_before).most_common()),
        },
        "pause": {
            "pauses": pauses,
            "resumed": resumed,
            "resume_rate": round(resumed / pauses, 3) if pauses else None,
            "median_seconds_before_resume": round(statistics.median(pause_dur), 0) if pause_dur else None,
        },
        "volume": {
            "ops": sum(vol_dir.values()),
            "up_down": dict(vol_dir),
            "by_hour": dict(sorted(vol_hour.items())),
            "mean_delta_by_hour": {h: round(statistics.mean(v), 2)
                                   for h, v in sorted(vol_by_hour.items())},
        },
    }
    json.dump(res, open(OUT / "habits.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1)[:2200])


if __name__ == "__main__":
    main()
