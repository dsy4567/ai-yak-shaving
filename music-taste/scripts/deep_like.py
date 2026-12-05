#!/usr/bin/env python3
"""Deep dive #4: the gaps between "liked", "played" and "shown".

  * liked x played set algebra: high-play-never-liked, liked-but-never-played
  * dating old likes with the local playlist backups (earliest snapshot that
    contains the song) -> is the "like graveyard" a 2023 pop leftover?
  * local/cloud like sync: API liked list vs backup snapshots vs like_add/remove
  * a composite "true affection" score (volume, completion, depth, active days,
    span, liked) with weight-sensitivity analysis

Reads rpi-logs/songs.jsonl, song_meta.json, actions.jsonl,
      raw/playlist-7968016922.json, pi_data/playlists/*.json
Writes rpi-logs/deep_like.json.
"""
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"
RAW = ROOT / "raw"
BK = ROOT / "pi_data" / "playlists"


def parse_backup_date(name):
    m = re.search(r"(\d{4})年-(\d{2})月-(\d{2})日", name)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return None


def percentile(vals):
    """average-rank percentile in [0,1]"""
    n = len(vals)
    order = sorted(range(n), key=lambda i: vals[i])
    out = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        rank = (i + j) / 2
        for k in range(i, j + 1):
            out[order[k]] = rank / (n - 1) if n > 1 else 0.5
        i = j + 1
    return out


def spearman(xs, ys):
    n = len(xs)
    rx, ry = percentile(xs), percentile(ys)
    mx, my = sum(rx) / n, sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return num / den if den else None


def main():
    meta = json.load(open(OUT / "song_meta.json", encoding="utf-8"))
    songs = json.loads("[" + ",".join(
        l.strip() for l in open(OUT / "songs.jsonl", encoding="utf-8") if l.strip()) + "]")
    songs = [s for s in songs if s.get("song_id")]
    by_id = {str(s["song_id"]): s for s in songs}

    api = json.load(open(RAW / "playlist-7968016922.json", encoding="utf-8"))["songs"]
    api_ids_raw = [str(s["id"]) for s in api]
    api_by_id = {str(s["id"]): s for s in api}
    liked = set(api_ids_raw)
    dupes = len(api_ids_raw) - len(liked)

    # ---------- backups ----------
    snaps = []
    for f in sorted(BK.glob("ncmPlaylist-backup-*.json")):
        d = parse_backup_date(f.name)
        if not d:
            continue
        try:
            raw = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        pl = (raw.get("playlists") or {}).get("喜欢", {})
        ids = [str(x) for x in (pl.get("songs") or [])]
        if not ids:
            continue
        snaps.append({"date": d, "ids": ids, "unique": set(ids)})
    first_in_snap = {}
    last_in_snap = {}
    for s in snaps:
        for sid in s["unique"]:
            first_in_snap.setdefault(sid, s["date"])
            last_in_snap[sid] = s["date"]
    earliest = snaps[0]["date"] if snaps else None

    # ---------- likes x plays ----------
    played = set(by_id)
    liked_played = liked & played
    liked_only = liked - played
    played_only = played - liked

    # like_add / like_remove
    adds, removes = [], []
    for line in open(OUT / "actions.jsonl", encoding="utf-8"):
        a = json.loads(line)
        if a.get("action") == "like_add" and a.get("song_id"):
            adds.append((str(a["song_id"]), a.get("ts"), a.get("song")))
        elif a.get("action") == "like_remove" and a.get("song_id"):
            removes.append((str(a["song_id"]), a.get("ts"), a.get("song")))
    add_set = {x[0] for x in adds}
    rem_set = {x[0] for x in removes}
    add_not_api = add_set - liked
    api_not_add = liked - add_set
    # played but absent from the cloud like list, yet the Pi did fire like_add:
    # these are sync false negatives, not "disliked" songs.
    played_only_but_added = (played_only & add_set) - rem_set

    # dating the liked-only songs
    def enrich(sid):
        a = api_by_id.get(sid) or {}
        year = None
        if a.get("publishTime"):
            year = datetime.fromtimestamp(a["publishTime"] / 1000).year
        return {"song_id": sid,
                "name": a.get("name") or (meta.get(sid) or {}).get("name"),
                "artists": a.get("artists"),
                "pop": a.get("pop") if a.get("pop") is not None else (meta.get(sid) or {}).get("pop"),
                "year": year,
                "first_seen": first_in_snap.get(sid)}

    zero_old, zero_new, zero_unknown = [], [], []
    for sid in liked_only:
        rec = enrich(sid)
        if sid not in first_in_snap:
            zero_unknown.append(rec)
        elif first_in_snap[sid] == earliest:
            zero_old.append(rec)
        else:
            zero_new.append(rec)

    def year_bucket(y):
        if y is None:
            return "unknown"
        if y <= 2018:
            return "<=2018"
        if y <= 2020:
            return "2019-20"
        if y <= 2022:
            return "2021-22"
        if y <= 2024:
            return "2023-24"
        return "2025+"

    def profile(ids):
        pops, years = [], Counter()
        for sid in ids:
            e = enrich(sid)
            years[year_bucket(e["year"])] += 1
            if e["pop"] is not None:
                pops.append(e["pop"])
        return {"n": len(ids), "years": dict(years),
                "pop_median": statistics.median(pops) if pops else None,
                "pop_mean": round(statistics.mean(pops), 1) if pops else None}

    like_profile = {"liked_only": profile(liked_only),
                    "liked_played": profile(liked_played)}

    # high-play-never-liked
    high_no_like = sorted(
        [{"song_id": sid, "name": s.get("name"), "plays": s.get("plays"),
          "finished": s.get("finished"), "active_days": s.get("active_days"),
          "median_s": s.get("listened_median_s"),
          "local_like": sid in add_set,
          "instrumental": bool(re.search(
              r"伴奏|纯音乐|off ?vocal|instrumental|inst\.|カラオケ", s.get("name") or "", re.I))}
         for sid, s in by_id.items() if sid not in liked],
        key=lambda x: -x["plays"])[:40]

    # ---------- composite score ----------
    rows = []
    for sid, s in by_id.items():
        dur = ((meta.get(sid) or {}).get("duration_ms") or 0) / 1000.0 or 1
        plays = s.get("plays") or 1
        finish_rate = min(1.0, (s.get("finished") or 0) / plays)
        depth = min(1.5, (s.get("listened_total_s") or 0) / (plays * dur))
        span = 1
        if s.get("first") and s.get("last"):
            try:
                span = max(1, (datetime.fromisoformat(s["last"]) -
                               datetime.fromisoformat(s["first"])).days)
            except ValueError:
                span = 1
        rows.append({
            "song_id": sid, "name": s.get("name"), "plays": plays,
            "finished": s.get("finished") or 0,
            "finish_rate": finish_rate,
            "depth": depth,
            "active_days": s.get("active_days") or 1,
            "span_days": span,
            "liked": int(sid in liked),
            "median_s": s.get("listened_median_s"),
        })
    feats = ["plays", "finish_rate_s", "depth_s", "active_days", "span_days", "liked"]
    total_plays = sum(r["plays"] for r in rows)
    global_finish = sum(r["finished"] for r in rows) / total_plays
    global_depth = sum(r["depth"] * r["plays"] for r in rows) / total_plays
    for r in rows:
        # small-sample shrinkage: a 2-play song should not outrank a 300-play one
        r["finish_rate_s"] = (r["finished"] + 5 * global_finish) / (r["plays"] + 5)
        r["depth_s"] = (r["depth"] * r["plays"] + 5 * global_depth) / (r["plays"] + 5)
    for f in feats:
        vals = [r[f] for r in rows]
        for r, p in zip(rows, percentile([math.log1p(v) if f == "plays" else v for v in vals])):
            r["p_" + f] = p

    default_w = {"plays": 0.30, "finish_rate_s": 0.20, "depth_s": 0.20,
                 "active_days": 0.15, "span_days": 0.10, "liked": 0.05}
    for r in rows:
        r["score"] = sum(default_w[f] * r["p_" + f] for f in feats)
    rows.sort(key=lambda r: -r["score"])
    play_rank = {r["song_id"]: i for i, r in enumerate(sorted(rows, key=lambda r: -r["plays"]))}
    for i, r in enumerate(rows):
        r["rank"] = i + 1
        r["rank_gain"] = play_rank[r["song_id"]] - i
    established = [r for r in rows if r["plays"] >= 5]

    # weight sensitivity: Dirichlet samples
    rng = np.random.default_rng(42)
    base_top = {r["song_id"] for r in established[:50]}
    est_scores = np.array([r["score"] for r in established])
    est_p = {f: np.array([r["p_" + f] for r in established]) for f in feats}
    jacc, rhos = [], []
    for _ in range(500):
        w = rng.dirichlet([2] * len(feats))
        sc = np.zeros(len(established))
        for wi, f in zip(w, feats):
            sc += wi * est_p[f]
        top = {established[i]["song_id"] for i in np.argsort(-sc)[:50]}
        jacc.append(len(top & base_top) / 50)
        rhos.append(spearman(list(est_scores), list(sc)))
    examples = []
    for name in ("中华铄金娘", "Radiant"):
        hit = [r for r in rows if (r["name"] or "") == name]
        if hit:
            r = hit[0]
            examples.append({k: round(v, 3) if isinstance(v, float) else v
                             for k, v in r.items() if k in
                             ("name", "plays", "finished", "finish_rate", "depth",
                              "finish_rate_s", "depth_s", "active_days", "span_days",
                              "liked", "score", "rank", "rank_gain")})

    # ---------- snapshot sync ----------
    sync = []
    for s in snaps:
        inter = len(s["unique"] & liked)
        sync.append({"date": s["date"], "n": len(s["ids"]), "unique": len(s["unique"]),
                     "dup": len(s["ids"]) - len(s["unique"]),
                     "in_api": inter, "only_local": len(s["unique"] - liked),
                     "jaccard": round(inter / len(s["unique"] | liked), 3)})
    latest = snaps[-1] if snaps else None
    sync_detail = {}
    if latest:
        sync_detail = {
            "date": latest["date"],
            "local_only": sorted((latest["unique"] - liked))[:50],
            "api_only": sorted(liked - latest["unique"])[:50],
            "local_only_names": [(meta.get(x) or {}).get("name") for x in
                                 sorted(latest["unique"] - liked)[:30]],
        }

    res = {
        "sets": {"liked_api_rows": len(api_ids_raw), "liked_unique": len(liked),
                 "liked_dupes": dupes, "played_songs": len(played),
                 "liked_played": len(liked_played), "liked_only": len(liked_only),
                 "played_only": len(played_only),
                 "played_only_but_added": len(played_only_but_added),
                 "coverage_pct": round(100 * len(liked_played) / len(liked), 1)},
        "liked_only": {"old": len(zero_old), "new": len(zero_new),
                       "unknown": len(zero_unknown),
                       "old_examples": zero_old[:20], "new_examples": zero_new[:20],
                       "profile": like_profile},
        "high_play_no_like": high_no_like,
        "high_play_no_like_summary": {
            "local_like_false_negative": sum(1 for x in high_no_like if x["local_like"]),
            "instrumental": sum(1 for x in high_no_like if x["instrumental"]),
            "skip_magnet_median_lt5s": sum(1 for x in high_no_like
                                           if (x["median_s"] or 0) < 5),
            "long_form_finished_gt_100": sum(1 for x in high_no_like
                                             if (x["finished"] or 0) > 100),
        },
        "like_actions": {"adds": len(adds), "unique_adds": len(add_set),
                         "removes": len(removes), "unique_removes": len(rem_set),
                         "add_not_in_api": len(add_not_api),
                         "unsynced": len((add_set - rem_set) - liked),
                         "played_only_but_added": len(played_only_but_added),
                         "played_only_but_added_examples": [
                             {"song_id": x, "name": (meta.get(x) or {}).get("name")}
                             for x in sorted(played_only_but_added)[:20]],
                         "api_not_add": len(api_not_add),
                         "unsynced_examples": [
                             {"song_id": x, "name": (meta.get(x) or {}).get("name") or
                              (api_by_id.get(x) or {}).get("name")}
                             for x in sorted((add_set - rem_set) - liked)[:20]],
                         "add_not_api_examples": [
                             {"song_id": x, "name": (meta.get(x) or {}).get("name") or
                              (api_by_id.get(x) or {}).get("name")}
                             for x in sorted(add_not_api)[:20]]},
        "composite": {
            "weights": default_w,
            "top": [{k: (round(v, 3) if isinstance(v, float) else v)
                     for k, v in r.items() if k in
                     ("name", "plays", "finished", "finish_rate", "depth", "active_days",
                      "span_days", "liked", "score", "rank", "rank_gain")}
                    for r in established[:30]],
            "risers": [{"name": r["name"], "plays": r["plays"], "rank_gain": r["rank_gain"],
                        "score": round(r["score"], 3)} for r in
                       sorted([x for x in established if x["plays"] >= 20],
                              key=lambda r: -r["rank_gain"])[:15]],
            "fallers": [{"name": r["name"], "plays": r["plays"], "rank_gain": r["rank_gain"],
                         "score": round(r["score"], 3)} for r in
                        sorted([x for x in established if x["plays"] >= 20],
                               key=lambda r: r["rank_gain"])[:15]],
            "top_unliked": [{k: (round(v, 3) if isinstance(v, float) else v)
                             for k, v in r.items() if k in
                             ("name", "plays", "finished", "finish_rate", "depth",
                              "active_days", "span_days", "score", "rank")}
                            for r in [x for x in established if not x["liked"]][:20]],
            "sensitivity": {"jaccard_top50_mean": round(float(np.mean(jacc)), 3),
                            "jaccard_top50_min": round(float(np.min(jacc)), 3),
                            "spearman_mean": round(float(np.mean(rhos)), 3),
                            "spearman_min": round(float(np.min(rhos)), 3)},
            "examples": examples,
        },
        "sync": {"snapshots": sync, "latest": sync_detail},
    }
    json.dump(res, open(OUT / "deep_like.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    print("sets", res["sets"])
    print("liked-only old/new/unknown", res["liked_only"]["old"],
          res["liked_only"]["new"], res["liked_only"]["unknown"])
    print("profiles", like_profile)
    print("high no like:", [(x["name"], x["plays"], x["instrumental"], x["local_like"]) for x in high_no_like[:10]])
    print("like actions:", {k: v for k, v in res["like_actions"].items() if not k.endswith("examples")})
    print("composite top:", [(x["name"], x["plays"], x["score"]) for x in res["composite"]["top"][:12]])
    print("sensitivity:", res["composite"]["sensitivity"])
    print("examples:", examples)
    print("snapshots", [(s["date"], s["unique"], s["in_api"], s["only_local"], s["jaccard"]) for s in sync[-5:]])


if __name__ == "__main__":
    main()
