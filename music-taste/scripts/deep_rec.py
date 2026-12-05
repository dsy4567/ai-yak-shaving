#!/usr/bin/env python3
"""Deep dive #3: audit the daily-recommendation (日推) loop.

We only see the recommendations that were *played* (pid = -1); the full
recommendation list was never logged.  So this is an audit of "given that a
song was played from 日推 for the first time, what predicted that it would be
adopted into another list?", not a true hit-rate over all candidates.

  * logistic regression: pop / release year / artist seen before / producer
    overlap with the last 30 days / 洛天依 / duration
  * monthly filter-bubble index: effective number of artists in 日推 vs in
    non-日推 listening
  * lagged cross-correlation: does a producer's 日推 share rise after he starts
    showing up in normal listening?

Reads actions.jsonl + runs_timed.jsonl + song_meta.json + album_meta.json
      + song_producers.json + raw/playlist-7968016922.json
Writes rpi-logs/deep_rec.json.
"""
import json
import math
import statistics
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"
RAW = ROOT / "raw"


def load_segments():
    seg = {}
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


def shannon(counter):
    n = sum(counter.values())
    if not n:
        return 0.0
    return -sum((v / n) * math.log(v / n) for v in counter.values() if v)


def main():
    meta = json.load(open(OUT / "song_meta.json", encoding="utf-8"))
    albums = json.load(open(OUT / "album_meta.json", encoding="utf-8"))
    song_prod = json.load(open(OUT / "song_producers.json", encoding="utf-8"))
    liked = {str(s["id"]) for s in
             json.load(open(RAW / "playlist-7968016922.json", encoding="utf-8"))["songs"]}
    seg = load_segments()

    plays = []
    for line in open(OUT / "actions.jsonl", encoding="utf-8"):
        a = json.loads(line)
        if a["action"] != "play_track" or not a.get("song_id"):
            continue
        t = real_time(seg, a["run"], a["t_ms"])
        if t is None:
            continue
        a["_t"] = t
        a["_sid"] = str(a["song_id"])
        plays.append(a)
    plays.sort(key=lambda a: a["_t"])

    # ---------- feature table for first-time 日推 plays ----------
    seen_artists = set()
    seen_producers = set()
    seen_songs = set()
    recent = deque()                 # (t, set(producers))
    recent_prod = Counter()          # plays by producer in the last 30 days
    candidates = []
    later = defaultdict(list)
    first_play = {}

    for a in plays:
        sid = a["_sid"]
        while recent and (a["_t"] - recent[0][0]) > timedelta(days=30):
            _, ps = recent.popleft()
            for p in ps:
                recent_prod[p] -= 1
                if recent_prod[p] <= 0:
                    del recent_prod[p]
        if sid not in first_play:
            first_play[sid] = a
            if a.get("pid") == -1:
                m = meta.get(sid) or {}
                artists = {x for x in (m.get("artists") or []) if x}
                year = None
                alb = albums.get(str(m.get("album_id") or ""))
                if alb and alb.get("publish"):
                    year = datetime.fromtimestamp(alb["publish"] / 1000).year
                prods = song_prod.get(sid, [])
                candidates.append({
                    "sid": sid,
                    "name": m.get("name") or a.get("song"),
                    "t": a["_t"].isoformat(),
                    "month": a["_t"].strftime("%Y-%m"),
                    "pop": m.get("pop"),
                    "year": year,
                    "dur_min": round((m.get("duration_ms") or 0) / 60000, 2) or None,
                    "artist_seen": int(any(x in seen_artists for x in artists)),
                    "producer_seen": int(any(p in seen_producers for p in prods)),
                    "producer_30d": max((recent_prod.get(p, 0) for p in prods), default=0),
                    "lt": int(any("洛天依" in x for x in artists)),
                    "liked": int(sid in liked),
                })
        if a.get("pid") != -1:
            later[sid].append(a)

        # update state after using it
        seen_songs.add(sid)
        m = meta.get(sid) or {}
        seen_artists |= {x for x in (m.get("artists") or []) if x}
        ps = set(song_prod.get(sid, []))
        seen_producers |= ps
        recent.append((a["_t"], ps))
        for p in ps:
            recent_prod[p] += 1

    for c in candidates:
        nxt = later.get(c["sid"], [])
        first = datetime.fromisoformat(c["t"])
        c["adopted"] = int(bool(nxt))
        c["adopted_day"] = int(any(x["_t"] >= first + timedelta(days=1) for x in nxt))
        c["saved"] = int(any(x.get("pid") == -2 or (x.get("pid") or 0) > 0 for x in nxt))
        c["plays_after"] = len(nxt)
    # 喜欢 is an outcome, not a predictor, so keep those rows and simply do not
    # use `liked` as a feature.
    base = candidates

    # ---------- buckets ----------
    def bucket(rows, key, edges, labels):
        out = []
        for lo, hi, lab in zip(edges[:-1], edges[1:], labels):
            sub = [r for r in rows if r[key] is not None and lo <= r[key] < hi]
            if sub:
                out.append({"bucket": lab, "n": len(sub),
                            "adopt_pct": round(100 * sum(r["adopted"] for r in sub) / len(sub), 1),
                            "save_pct": round(100 * sum(r["saved"] for r in sub) / len(sub), 1)})
        return out

    buckets = {
        "pop": bucket(base, "pop", [0, 40, 60, 80, 101], ["<40", "40-59", "60-79", "80+"]),
        "year": bucket(base, "year", [0, 2019, 2021, 2023, 2025, 2027],
                       ["<=2018", "2019-20", "2021-22", "2023-24", "2025+"]),
        "artist_seen": bucket(base, "artist_seen", [0, 1, 2], ["new artist", "heard artist"]),
        "producer_seen": bucket(base, "producer_seen", [0, 1, 2], ["new producer", "heard producer"]),
        "producer_30d": bucket(base, "producer_30d", [0, 1, 5, 20, 10 ** 9],
                               ["0", "1-4", "5-19", "20+"]),
        "lt": bucket(base, "lt", [0, 1, 2], ["other", "洛天依"]),
    }

    # ---------- logistic regression ----------
    feats = ["pop", "year", "dur_min", "artist_seen", "producer_seen", "producer_30d", "lt"]
    X, y = [], []
    for r in base:
        X.append([r[f] if r[f] is not None else np.nan for f in feats])
        y.append(r["adopted"])
    X, y = np.array(X, dtype=float), np.array(y)
    pipe = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                         LogisticRegression(max_iter=2000))
    pipe.fit(X, y)
    coefs = sorted(zip(feats, pipe.named_steps["logisticregression"].coef_[0]),
                   key=lambda kv: -abs(kv[1]))
    proba = cross_val_predict(pipe, X, y, cv=5, method="predict_proba")[:, 1]
    auc = roc_auc_score(y, proba)
    logit = {
        "n": len(y), "adopted": int(y.sum()),
        "base_rate": round(100 * y.mean(), 1),
        "adopted_day_pct": round(100 * sum(r["adopted_day"] for r in base) / len(base), 1),
        "saved_pct": round(100 * sum(r["saved"] for r in base) / len(base), 1),
        "liked_in_sample": sum(r["liked"] for r in base),
        "auc_cv": round(auc, 3),
        "coef_per_sd": [{"feature": f, "coef": round(c, 3),
                         "odds_ratio": round(math.exp(c), 2)} for f, c in coefs],
    }

    # ---------- monthly filter bubble ----------
    monthly = defaultdict(lambda: {"rec": Counter(), "other": Counter(),
                                   "rec_plays": 0, "other_plays": 0})
    for a in plays:
        m = a["_t"].strftime("%Y-%m")
        d = monthly[m]
        is_rec = a.get("pid") == -1
        target = d["rec"] if is_rec else d["other"]
        target["__total__"] = target.get("__total__", 0) + 1
        for name in (meta.get(a["_sid"]) or {}).get("artists") or []:
            if "洛天依" in (name or ""):
                name = "洛天依"
            elif "星尘" in (name or ""):
                name = "星尘"
            if name:
                target[name] += 1
        d["rec_plays" if is_rec else "other_plays"] += 1
    bubble = []
    for m, d in sorted(monthly.items()):
        if d["rec_plays"] < 50:
            continue
        rec = Counter({k: v for k, v in d["rec"].items() if k != "__total__"})
        oth = Counter({k: v for k, v in d["other"].items() if k != "__total__"})
        bubble.append({
            "month": m, "rec_plays": d["rec_plays"], "other_plays": d["other_plays"],
            "rec_artists": len(rec), "other_artists": len(oth),
            "rec_eff": round(math.exp(shannon(rec)), 1),
            "other_eff": round(math.exp(shannon(oth)), 1),
            "rec_lt_share": round(rec.get("洛天依", 0) / max(1, sum(rec.values())), 3),
            "other_lt_share": round(oth.get("洛天依", 0) / max(1, sum(oth.values())), 3),
        })

    # ---------- lagged correlation, weekly producer shares ----------
    weeks = sorted({a["_t"].isocalendar()[:2] for a in plays})
    week_idx = {w: i for i, w in enumerate(weeks)}
    rec_week = defaultdict(Counter)
    oth_week = defaultdict(Counter)
    rec_total = Counter()
    oth_total = Counter()
    for a in plays:
        wi = week_idx[a["_t"].isocalendar()[:2]]
        is_rec = a.get("pid") == -1
        (rec_week if is_rec else oth_week)[wi].update(song_prod.get(a["_sid"], []))
        (rec_total if is_rec else oth_total)[wi] += 1

    top_prod = [p for p, _ in Counter(
        p for a in plays for p in song_prod.get(a["_sid"], [])).most_common(40)]
    lag_curve = {}
    for lag in range(-4, 9):
        vals = []
        for p in top_prod:
            xs, ys = [], []
            for wi in range(len(weeks)):
                j = wi + lag
                if j < 0 or j >= len(weeks):
                    continue
                if rec_total[wi] < 50 or oth_total[j] < 50:
                    continue
                xs.append(rec_week[wi].get(p, 0) / rec_total[wi])
                ys.append(oth_week[j].get(p, 0) / oth_total[j])
            if len(xs) >= 15 and statistics.pstdev(xs) > 0 and statistics.pstdev(ys) > 0:
                vals.append(np.corrcoef(xs, ys)[0, 1])
        lag_curve[lag] = {"n_producers": len(vals),
                          "mean_r": round(float(np.mean(vals)), 3) if vals else None,
                          "median_r": round(float(np.median(vals)), 3) if vals else None}

    # ---------- rec availability (amnesia check) ----------
    rec_month = Counter(a["_t"].strftime("%Y-%m") for a in plays if a.get("pid") == -1)
    all_month = Counter(a["_t"].strftime("%Y-%m") for a in plays)
    rec_share = [{"month": m, "rec": rec_month[m], "plays": all_month[m],
                  "share": round(rec_month[m] / all_month[m], 3)}
                 for m in sorted(all_month) if all_month[m] >= 100]

    res = {
        "dataset": {"candidates": len(candidates), "base_for_model": len(base)},
        "buckets": buckets,
        "logit": logit,
        "bubble": bubble,
        "lag": lag_curve,
        "rec_share": rec_share,
    }
    json.dump(res, open(OUT / "deep_rec.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    print("dataset", res["dataset"])
    print("base rate", logit["base_rate"], "AUC", logit["auc_cv"])
    for b in logit["coef_per_sd"]:
        print("  ", b)
    for k, v in buckets.items():
        print(k, [(x["bucket"], x["adopt_pct"], x["n"]) for x in v])
    print("bubble:", [(b["month"], b["rec_eff"], b["other_eff"], b["rec_lt_share"]) for b in bubble[-8:]])
    print("lag:", {k: v["mean_r"] for k, v in lag_curve.items()})
    print("rec share:", [(r["month"], r["share"]) for r in rec_share[-8:]])


if __name__ == "__main__":
    main()
