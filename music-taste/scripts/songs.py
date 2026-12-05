#!/usr/bin/env python3
"""Aggregate per-song listening behaviour from actions.jsonl.

Outputs
-------
rpi-logs/songs.jsonl   one record per song (id, or name when the id is unknown)
rpi-logs/taste_stats.json  summary statistics used by the write-up

Everything time-related uses the corrected timeline from runs_timed.jsonl, so
runs whose real time is unknown (state == "stale") contribute counts but not
timestamps.
"""
import json
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"

SRC = {
    -1: "日推", -2: "喜欢", -3: "最喜欢", 0: "全部/自定义",
}


def load_segments():
    seg = {}
    for line in open(OUT / "runs_timed.jsonl", encoding="utf-8"):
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


def load_activity():
    p = OUT / "play_activity.jsonl"
    if not p.exists():
        return {}
    return {(o["run"], o["seq"]): o for o in map(json.loads, open(p, encoding="utf-8"))}


def main():
    seg = load_segments()
    activity = load_activity()
    songs = {}
    cur = {}          # run -> last play index per song name
    order = []        # (song, run, t_ms) for finish attribution

    plays = 0
    no_id = 0
    timed = 0
    month_src = defaultdict(Counter)
    month_plays = Counter()

    with open(OUT / "actions.jsonl", encoding="utf-8") as f:
        for line in f:
            a = json.loads(line)
            act = a["action"]
            if act == "play_track":
                plays += 1
                sid = a.get("song_id")
                name = a.get("song") or ""
                key = f"id:{sid}" if sid else f"name:{name}"
                if not sid:
                    no_id += 1
                t = real_time(seg, a["run"], a["t_ms"])
                if t:
                    timed += 1
                rec = songs.setdefault(key, {
                    "song_id": sid, "name": name, "plays": 0, "finished": 0,
                    "secs": [], "sources": Counter(), "causes": Counter(),
                    "first": None, "last": None, "days": set(),
                    "plays_active": 0, "plays_listen": 0, "secs_active": [],
                })
                rec["plays"] += 1
                act = activity.get((a["run"], a["seq"]))
                if act and act["presence"] == "active":
                    rec["plays_active"] += 1
                    if a.get("listened_sec") is not None:
                        rec["secs_active"].append(a["listened_sec"])
                if act and act["mode"] == "listen":
                    rec["plays_listen"] += 1
                rec["sources"][src_of(a.get("pid"))] += 1
                rec["causes"][a.get("cause") or "unknown"] += 1
                if a.get("listened_sec") is not None:
                    rec["secs"].append(a["listened_sec"])
                if t:
                    if rec["first"] is None or t < rec["first"]:
                        rec["first"] = t
                    if rec["last"] is None or t > rec["last"]:
                        rec["last"] = t
                    rec["days"].add(t.date().isoformat())
                    m = t.strftime("%Y-%m")
                    month_src[m][src_of(a.get("pid"))] += 1
                    month_plays[m] += 1
                cur[(a["run"], name)] = key
                order.append((key, a["run"], name, a["t_ms"]))
            elif act == "track_finished":
                # the finish belongs to the most recent play of the same title
                key = cur.get((a["run"], a.get("song") or ""))
                if key:
                    songs[key]["finished"] += 1
            elif act == "like_add":
                sid = a.get("song_id")
                key = f"id:{sid}" if sid else f"name:{a.get('song') or ''}"
                if key in songs:
                    songs[key]["liked"] = True

    # ---- merge name-only records into their id, when the name is unambiguous
    # A play logged while the client is not logged in has no history line, so
    # it only carries a title.  Merge it into the id-bearing record when that
    # title maps to exactly one id.
    name2ids = defaultdict(set)
    for key, r in songs.items():
        if r["song_id"]:
            name2ids[r["name"]].add(key)
    for key in [k for k in songs if k.startswith("name:")]:
        r = songs[key]
        cand = name2ids.get(r["name"]) or set()
        if len(cand) != 1:
            continue
        dst = songs[next(iter(cand))]
        dst["plays"] += r["plays"]
        dst["finished"] += r["finished"]
        dst["plays_active"] += r["plays_active"]
        dst["plays_listen"] += r["plays_listen"]
        dst["secs"].extend(r["secs"])
        dst["secs_active"].extend(r["secs_active"])
        dst["sources"].update(r["sources"])
        dst["causes"].update(r["causes"])
        dst["days"].update(r["days"])
        dst["liked"] = dst.get("liked") or r.get("liked")
        for f in ("first", "last"):
            if r[f] and (dst[f] is None or (r[f] < dst[f] if f == "first" else r[f] > dst[f])):
                dst[f] = r[f]
        del songs[key]

    # ---- write per-song table -------------------------------------------
    with open(OUT / "songs.jsonl", "w", encoding="utf-8") as f:
        for key, r in songs.items():
            secs = r["secs"]
            rec = {
                "key": key, "song_id": r["song_id"], "name": r["name"],
                "plays": r["plays"], "finished": r["finished"],
                "plays_active": r["plays_active"], "plays_listen": r["plays_listen"],
                "listened_total_s": sum(secs) if secs else 0,
                "listened_median_s": statistics.median(secs) if secs else None,
                "skip_under_10s": sum(1 for s in secs if s < 10),
                "sources": dict(r["sources"]), "causes": dict(r["causes"]),
                "liked": bool(r.get("liked")),
                "first": r["first"].isoformat(sep=" ") if r["first"] else None,
                "last": r["last"].isoformat(sep=" ") if r["last"] else None,
                "active_days": len(r["days"]),
            }
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    # ---- summary --------------------------------------------------------
    cnt = sorted((r["plays"] for r in songs.values()), reverse=True)
    tot = sum(cnt)

    def share(n):
        return round(sum(cnt[:n]) / tot * 100, 1)

    # Gini on play counts
    n = len(cnt)
    cum = 0
    gini = 0.0
    for i, v in enumerate(sorted(cnt), 1):
        cum += v
        gini += (2 * i - n - 1) * v
    gini = round(gini / (n * tot), 4) if tot else 0

    all_secs = [s for r in songs.values() for s in r["secs"]]
    all_secs.sort()
    act_secs = sorted(s for r in songs.values() for s in r["secs_active"])

    def pct(s, q):
        return s[min(len(s) - 1, int(len(s) * q))]

    def desc(secs):
        if not secs:
            return {}
        return {
            "n": len(secs), "median": pct(secs, 0.5),
            "share_under_10s": round(sum(1 for s in secs if s < 10) / len(secs) * 100, 1),
            "share_over_120s": round(sum(1 for s in secs if s > 120) / len(secs) * 100, 1),
        }

    once = sum(1 for r in songs.values() if r["plays"] == 1)
    survivors = sum(1 for r in songs.values() if r["plays"] >= 10)

    stats = {
        "plays": plays, "songs": len(songs), "songs_with_id": sum(1 for r in songs.values() if r["song_id"]),
        "plays_with_id": plays - no_id, "no_id_plays": no_id,
        "plays_with_real_time": timed,
        "plays_active": sum(r["plays_active"] for r in songs.values()),
        "plays_listen": sum(r["plays_listen"] for r in songs.values()),
        "plays_total_per_song_top1": share(1), "top10": share(10),
        "top50": share(50), "top100": share(100), "gini": gini,
        "songs_played_once": once, "songs_played_10plus": survivors,
        "listened_sec": desc(all_secs),
        "listened_sec_active": desc(act_secs),
        "source_by_month": {m: dict(c) for m, c in sorted(month_src.items())},
        "plays_by_month": dict(sorted(month_plays.items())),
    }
    (OUT / "taste_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in stats.items() if not k.startswith(("source_by", "plays_by"))},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
