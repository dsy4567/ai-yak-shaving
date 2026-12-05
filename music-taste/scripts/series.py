#!/usr/bin/env python3
"""Series / album listening behaviour.

"系列曲" here = tracks released as one work (an album, or a named project that
spans several releases).  Series are keyed by album name from song_meta, with a
merge table for projects that are split across releases.

Metrics per series
  songs / plays / finishes        size and volume
  finish_rate                     finishes / plays
  avg_listened                    played seconds from the history line
  binge_chains                    runs of >=3 consecutive plays from the series
  chain_plays                     share of the series' plays that sit in a chain
  stickiness                      P(next track is same series | current is)
  span_days                       first -> last real play

Outputs rpi-logs/series.jsonl, prints the table.
"""
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"
GAP = 1800           # 30 min: a longer hole starts a new listening session
MIN_SONGS = 4

# 同一系列被拆成多张专辑/单曲的情况
MERGE = [
    (r"^中华少女", "中华少女Project"),
    (r"^妄想症", "妄想症系列"),
    (r"^现实逃避", "现实逃避Project"),
]


def series_of(album):
    if not album:
        return None
    for pat, name in MERGE:
        if album.startswith(pat) or pat.strip("^").lstrip("^") in album[:6]:
            return name
    return album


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
    meta = json.load(open(OUT / "song_meta.json", encoding="utf-8"))
    seg = load_segments()

    plays = []                  # (time, run, series|None, song_id)
    for line in open(OUT / "actions.jsonl", encoding="utf-8"):
        a = json.loads(line)
        if a["action"] != "play_track":
            continue
        sid = str(a.get("song_id") or "")
        m = meta.get(sid) or {}
        t = real_time(seg, a["run"], a["t_ms"])
        plays.append({"t": t, "run": a["run"], "sid": sid,
                      "series": series_of((m.get("album") or "").strip()),
                      "fin": 0, "sec": 0})
    plays.sort(key=lambda p: p["t"])

    # 把「结束」和「听了多少秒」贴回播放记录（同一 run 内向后找）
    by_run = defaultdict(list)
    for i, p in enumerate(plays):
        by_run[p["run"]].append(i)
    last_sec = None
    for line in open(OUT / "actions.jsonl", encoding="utf-8"):
        a = json.loads(line)
        if a["action"] == "track_finished":
            idx = by_run.get(a["run"])
            if idx:
                cand = [i for i in idx if plays[i]["t"] >= real_time(seg, a["run"], a["t_ms"])
                        - timedelta(seconds=1)]
                if cand:
                    plays[cand[0]]["fin"] = 1
        elif a["action"] == "play_track":
            sec = a.get("listened_sec")
            if sec is not None:
                last_sec = sec

    agg = defaultdict(lambda: {"songs": set(), "plays": 0, "fin": 0, "sec": 0,
                               "first": None, "last": None})
    for p in plays:
        if not p["series"]:
            continue
        g = agg[p["series"]]
        g["songs"].add(p["sid"])
        g["plays"] += 1
        g["fin"] += p["fin"]
        if g["first"] is None:
            g["first"] = p["t"]
        g["last"] = p["t"]

    # 连播链：同一 series 连续出现（允许中间无其他 series）且相邻间隔 < 30 min
    chains = defaultdict(list)
    cur, cur_key, prev_t = 0, None, None
    for p in plays:
        if p["series"] and p["series"] == cur_key and prev_t and \
                (p["t"] - prev_t).total_seconds() <= GAP:
            cur += 1
        else:
            if cur >= 3:
                chains[cur_key].append(cur)
            cur = 1 if p["series"] else 0
            cur_key = p["series"]
        prev_t = p["t"]
    if cur >= 3:
        chains[cur_key].append(cur)

    # 粘性：当前是同系列时，下一首仍是同系列的概率
    nxt = defaultdict(lambda: [0, 0])
    for a, b in zip(plays, plays[1:]):
        if not a["series"]:
            continue
        nxt[a["series"]][1] += 1
        if a["series"] == b["series"] and (b["t"] - a["t"]).total_seconds() <= GAP:
            nxt[a["series"]][0] += 1
    base_stick = sum(1 for a, b in zip(plays, plays[1:])
                     if a["series"] and a["series"] == b["series"]) / max(1, len(plays) - 1)

    rows = []
    for name, g in agg.items():
        if len(g["songs"]) < MIN_SONGS and g["plays"] < 150:
            continue
        ch = chains.get(name, [])
        rows.append({
            "series": name, "songs": len(g["songs"]), "plays": g["plays"],
            "finishes": g["fin"], "finish_rate": round(g["fin"] / g["plays"], 3),
            "binge_chains": len(ch), "chain_plays": sum(ch),
            "longest_chain": max(ch) if ch else 0,
            "stickiness": round(nxt[name][0] / nxt[name][1], 3) if nxt[name][1] else None,
            "span_days": (g["last"] - g["first"]).days if g["first"] else None,
        })
    rows.sort(key=lambda r: -r["plays"])
    json.dump({"series": rows, "baseline_stickiness": round(base_stick, 3),
               "total_plays": len(plays)}, open(OUT / "series.jsonl", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    print(f"总播放 {len(plays):,}  基准粘性 {base_stick:.3f}")
    print(f"{'系列':26} {'曲':>3} {'播放':>5} {'播完率':>5} {'链数':>4} {'最长':>3} "
          f"{'粘性':>5} {'跨度':>5}")
    for r in rows[:16]:
        print(f"{r['series'][:24]:26} {r['songs']:3} {r['plays']:5} "
              f"{r['finish_rate']:5.2f} {r['binge_chains']:4} {r['longest_chain']:3} "
              f"{str(r['stickiness']):>5} {str(r['span_days']):>5}")


if __name__ == "__main__":
    main()
