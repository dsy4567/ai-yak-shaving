#!/usr/bin/env python3
"""Find taste change points: months where the artist mix jumps.

For every month we build an artist->plays vector (a play gives each credited
artist one unit).  Then we measure how much the mix moved:

  cosine  : similarity to the previous month's mix
  jaccard : overlap of the artist *sets*
  new     : share of plays by artists never heard before that month
  hhi     : concentration of the mix (1 = one artist only)

A month is flagged as a change point when cosine drops below `CO_DROP` or the
month-over-month drop is a strong outlier (z < -1).

Reads actions.jsonl + runs_timed.jsonl + song_meta.json.
Outputs rpi-logs/changepoints.json and prints a table.
"""
import json
import math
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"
CO_DROP = 0.55
TOP_ARTIST_CAP = 400          # ignore ultra-long-tail names when comparing mixes

ALIAS = {"初音未来": "初音ミク"}


def norm(name):
    name = (name or "").strip()
    if "洛天依" in name:
        return "洛天依"
    if "星尘" in name:
        return "星尘"
    return ALIAS.get(name, name)


def load_segments():
    seg = defaultdict(list)
    for line in open(OUT / "runs_timed.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if not r.get("nominal_start"):
            continue
        base = datetime.fromisoformat(r["nominal_start"])
        pts = [(s["from_ms"], s["offset_s"]) for s in (r.get("segments") or [])]
        seg[r["run_id"]] = (base, pts)
    return seg


def real_time(seg, run, ms):
    item = seg.get(run)
    if not item:
        return None
    base, pts = item
    off = 0
    for from_ms, offset_s in pts:
        if ms >= from_ms:
            off = offset_s
    return base + timedelta(milliseconds=ms, seconds=off)


def main():
    meta = json.load(open(OUT / "song_meta.json", encoding="utf-8"))
    seg = load_segments()

    monthly = defaultdict(Counter)
    unknown_time = 0
    for line in open(OUT / "actions.jsonl", encoding="utf-8"):
        a = json.loads(line)
        if a["action"] != "play_track":
            continue
        m = meta.get(str(a.get("song_id") or ""))
        if not m:
            continue
        t = real_time(seg, a["run"], a["t_ms"])
        if t is None:
            unknown_time += 1
            continue
        key = t.strftime("%Y-%m")
        for name in {norm(x) for x in (m.get("artists") or [])}:
            if name:
                monthly[key][name] += 1

    months = sorted(monthly)
    rows, seen = [], set()
    total_plays = sum(sum(monthly[m].values()) for m in months)
    for m in months:
        vec = monthly[m]
        n = sum(vec.values())
        if n < 100:                       # too few plays to say anything
            continue
        top = vec.most_common(TOP_ARTIST_CAP)
        cur = dict(top)
        new = sum(v for k, v in cur.items() if k not in seen)
        hhi = sum((v / n) ** 2 for v in cur.values())
        row = {"month": m, "plays": n, "artists": len(vec),
               "top1": top[0][0], "top1_share": round(top[0][1] / n, 3),
               "new_share": round(new / n, 3), "hhi": round(hhi, 3)}
        if rows:
            prev = rows[-1]["_vec"]
            keys = set(prev) | set(cur)
            dot = sum(prev.get(k, 0) * cur.get(k, 0) for k in keys)
            na = math.sqrt(sum(v * v for v in prev.values()))
            nb = math.sqrt(sum(v * v for v in cur.values()))
            row["cosine"] = round(dot / (na * nb), 3) if na and nb else None
            row["jaccard"] = round(len(set(prev) & set(cur)) / len(keys), 3)
        row["_vec"] = cur
        seen.update(cur)
        rows.append(row)

    cosines = [r["cosine"] for r in rows if r.get("cosine") is not None]
    mu, sd = statistics.mean(cosines), statistics.pstdev(cosines)
    for r in rows:
        c = r.get("cosine")
        if c is None:
            r["changepoint"] = False
            continue
        z = (c - mu) / sd if sd else 0
        r["z"] = round(z, 2)
        r["changepoint"] = bool(c < CO_DROP or z < -1)

    out = [{k: v for k, v in r.items() if k != "_vec"} for r in rows]
    json.dump({"months": out, "cosine_mean": round(mu, 3), "cosine_sd": round(sd, 3),
               "total_plays": total_plays, "unknown_time": unknown_time},
              open(OUT / "changepoints.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    print(f"months={len(out)} cosine mean={mu:.3f} sd={sd:.3f} unknown_time={unknown_time}")
    print(f"{'month':8} {'plays':>6} {'artists':>7} {'cos':>5} {'jac':>5} {'new':>5} "
          f"{'hhi':>5} {'top1':>22}  flag")
    for r in out:
        flag = "  <<<" if r["changepoint"] else ""
        print(f"{r['month']:8} {r['plays']:6} {r['artists']:7} {str(r.get('cosine')):>5} "
              f"{str(r.get('jaccard')):>5} {r['new_share']:5.2f} {r['hhi']:5.3f} "
              f"{r['top1'][:20]:>22}  {r['top1_share']:.2f}{flag}")


if __name__ == "__main__":
    main()
