#!/usr/bin/env python3
"""Deep dive #1: decompose the 68.5% "skip within 10 s" number.

Four questions:
  1. Is a fast skip "bored of a familiar song" or "don't know it"?
     -> bucket every play by the ordinal (1st time, 2nd, ...) of that song.
  2. Does a long intro predict a fast skip?  Free acoustic proxy:
     first real lyric timestamp in the .lrc ~= intro length.
  3. Chain terminator: after N rapid skips, which song finally makes you stop?
  4. Monthly trend of the skip rate (library saturation hypothesis).
  Plus a discrete hazard curve; a bump at 2 s is the "recognise intro -> skip" signature.

Reads actions.jsonl + runs_timed.jsonl + song_meta.json + lyrics_sample/*.lrc.
Writes rpi-logs/deep_skip.json.
"""
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"
LYR = ROOT / "lyrics_sample"

TIME_RE = re.compile(r"^\[(\d{2}):(\d{2})(?:[.:](\d{1,3}))?\]")
# a lyric header line is a credit if it looks like "role: name"
CREDIT_WORDS = (
    "作词 作曲 编曲 调教 调校 混音 母带 曲绘 制作人 出品 演唱 原唱 策划 和声 "
    "吉他 贝斯 钢琴 弦乐 封面 视频 字幕 后期 监制 版权 翻译 调音 混 词 曲 "
    "PV 制作 Producer Composer Lyricist Arranger Mixing Mastering Vocal Guitar"
).split()


def load_segments():
    seg = {}
    for line in open(OUT / "runs_timed.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if not r.get("nominal_start"):
            continue
        # repair_time: real = nominal_start + ms + segment offsets.
        # Do NOT use real_start here: it already contains the first offset.
        base = datetime.fromisoformat(r["nominal_start"])
        pts = [(s["from_ms"], s["offset_s"]) for s in (r.get("segments") or [])]
        seg[r["run_id"]] = (base, pts, r.get("state"), bool(r.get("real_start")))
    return seg


def real_time(seg, run, ms):
    item = seg.get(run)
    if not item:
        return None
    base, pts, _, _ = item
    off = 0
    for from_ms, offset_s in pts:
        if ms >= from_ms:
            off = offset_s
    return base + timedelta(milliseconds=ms, seconds=off)


def actions():
    """Yield play_track rows in chronological order with run-local sequencing."""
    rows = []
    for line in open(OUT / "actions.jsonl", encoding="utf-8"):
        rows.append(json.loads(line))
    # per run: ordered play_track events + track_finished timestamps
    plays_by_run = defaultdict(list)
    fins_by_run = defaultdict(list)
    for a in rows:
        if a["action"] == "play_track":
            plays_by_run[a["run"]].append(a)
        elif a["action"] == "track_finished":
            fins_by_run[a["run"]].append(a["t_ms"])
    for run, arr in plays_by_run.items():
        arr.sort(key=lambda x: x["t_ms"])
        fins = sorted(fins_by_run.get(run, []))
        for i, a in enumerate(arr):
            nxt = arr[i + 1]["t_ms"] if i + 1 < len(arr) else 10 ** 12
            a["_finished"] = any(a["t_ms"] < f < nxt for f in fins)
    out = [a for a in rows if a["action"] == "play_track"]
    for a in out:
        a["sec"] = a.get("listened_sec")
    return out


def build_timeline(seg, plays):
    keyed = []
    for i, a in enumerate(plays):
        t = real_time(seg, a["run"], a["t_ms"])
        item = seg.get(a["run"])
        base = item[0] if item else datetime(2024, 9, 1)
        keyed.append(((base, a["t_ms"], i), t, a))
    keyed.sort(key=lambda x: x[0])
    return keyed


# ---------------- intro proxy ----------------

def is_credit(body):
    # "词：X" / "作曲 : X" / "编曲/调教：X" / "Mixing Engineer: X"
    left = re.split(r"[:：]", body, maxsplit=1)[0]
    if len(left) <= 30 and any(w.lower() in left.lower() for w in CREDIT_WORDS):
        return True
    if re.search(r"纯音乐|请欣赏|instrumental", body, re.I):
        return True
    return False


def first_lyric_time(path):
    best = None
    try:
        fp = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in fp:
        line = line.strip()
        ms = TIME_RE.findall(line)
        if not ms:
            continue
        secs = [int(h) * 60 + int(m) for h, m, _ in ms]
        body = TIME_RE.sub("", line).strip()
        if not body or body in ("-", "—", "·"):
            continue
        if is_credit(body):
            continue
        t = min(secs)
        if best is None or t < best:
            best = t
    fp.close()
    return best


def build_intros():
    out = {}
    for f in LYR.glob("*.lrc"):
        if f.name.endswith(".t.lrc"):
            continue
        sid = f.stem
        t = first_lyric_time(f)
        if t is not None:
            out[sid] = t
    return out


# ---------------- stats helpers ----------------

def pct(x, n):
    return round(100.0 * x / n, 1) if n else None


def summarize(rows):
    """rows: list of dicts with sec, missing, finished."""
    n = len(rows)
    withsec = [r["sec"] for r in rows if r["sec"] is not None]
    short = sum(1 for r in rows if r["sec"] is None or r["sec"] < 10)
    med = statistics.median(withsec) if withsec else None
    fin = sum(1 for r in rows if r.get("finished") or r.get("_finished"))
    return {"n": n, "reported": len(withsec), "short10": short,
            "short10_pct": pct(short, n), "median_s": med,
            "finished": fin, "finish_pct": pct(fin, n)}


def spearman(xs, ys):
    if len(xs) < 3:
        return None
    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0] * len(v)
        for pos, i in enumerate(order):
            r[i] = pos
        return r
    rx, ry = rank(xs), rank(ys)
    n = len(xs)
    mx, my = sum(rx) / n, sum(ry) / n
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return num / den if den else None


def km_hazard(rows, max_t=60):
    """Discrete 1-s hazard. rows: (duration, event_bool)."""
    events = Counter()
    risk = Counter()
    for dur, ev in rows:
        d = min(dur, max_t)
        for t in range(int(d) + 1):
            risk[t] += 1
        if ev and dur < max_t:
            events[int(dur)] += 1
    curve = []
    for t in range(max_t):
        r = risk[t]
        curve.append({"t": t, "at_risk": r,
                      "events": events[t],
                      "hazard": round(events[t] / r, 4) if r else None})
    return curve


def main():
    meta = json.load(open(OUT / "song_meta.json", encoding="utf-8"))
    seg = load_segments()
    plays = actions()
    timeline = build_timeline(seg, plays)
    intros = build_intros()

    # ---- ordinal within song ----
    seen = Counter()
    for _, t, a in timeline:
        sid = str(a.get("song_id") or "")
        if not sid:
            continue
        seen[sid] += 1
        a["_ord"] = seen[sid]
        a["_t"] = t
        a["_sid"] = sid

    buckets = [("1", 1, 1), ("2", 2, 2), ("3-5", 3, 5), ("6-10", 6, 10),
               ("11-20", 11, 20), ("21-50", 21, 50), ("51+", 51, 10 ** 9)]
    ordinal = []
    for label, lo, hi in buckets:
        rows = [a for _, _, a in timeline if a.get("_sid") and lo <= a.get("_ord", 0) <= hi]
        s = summarize(rows)
        s["bucket"] = label
        ordinal.append(s)

    # within-song: first half vs second half, only songs with >= 8 plays
    bysong = defaultdict(list)
    for _, _, a in timeline:
        if a.get("_sid"):
            bysong[a["_sid"]].append(a)
    paired = []
    corrs = []
    for sid, arr in bysong.items():
        arr.sort(key=lambda x: x["_ord"])
        if len(arr) < 8:
            continue
        half = len(arr) // 2
        first, second = arr[:half], arr[half:]
        sf, ss = summarize(first), summarize(second)
        paired.append({"song_id": sid,
                       "name": (meta.get(sid) or {}).get("name") or arr[0].get("song"),
                       "n": len(arr),
                       "first_short_pct": sf["short10_pct"],
                       "second_short_pct": ss["short10_pct"],
                       "first_median": sf["median_s"], "second_median": ss["median_s"]})
        xs = [a["_ord"] for a in arr if a["sec"] is not None]
        ys = [a["sec"] for a in arr if a["sec"] is not None]
        c = spearman(xs, ys)
        if c is not None:
            corrs.append(c)
    paired_delta = [p["second_short_pct"] - p["first_short_pct"] for p in paired
                    if p["first_short_pct"] is not None and p["second_short_pct"] is not None]

    # ---- source x familiarity ----
    def source(a):
        return a.get("playlist") or "未知"

    src_fam = defaultdict(lambda: defaultdict(list))
    for _, _, a in timeline:
        if not a.get("_sid"):
            continue
        fam = "new" if a["_ord"] <= 1 else ("mid" if a["_ord"] <= 10 else "familiar")
        src_fam[source(a)][fam].append(a)
    source_table = []
    for src, d in sorted(src_fam.items(), key=lambda kv: -sum(len(v) for v in kv[1].values()))[:12]:
        row = {"source": src}
        for fam in ("new", "mid", "familiar"):
            row[fam] = summarize(d[fam])
        source_table.append(row)

    # ---- intro vs skip ----
    intro_rows = []
    for _, _, a in timeline:
        sid = a.get("_sid")
        if not sid or sid not in intros:
            continue
        a["_intro"] = intros[sid]
    intro_buckets = [("0-4", 0, 4), ("5-9", 5, 9), ("10-14", 10, 14),
                     ("15-24", 15, 24), ("25-39", 25, 39), ("40+", 40, 10 ** 9)]
    intro_table = []
    for label, lo, hi in intro_buckets:
        rows = [a for _, _, a in timeline if a.get("_intro") is not None and lo <= a["_intro"] <= hi]
        s = summarize(rows)
        s["bucket"] = label
        s["cut2_pct"] = pct(sum(1 for r in rows if r["sec"] is None or r["sec"] <= 2), len(rows))
        s["cut_before_intro_pct"] = pct(
            sum(1 for r in rows if r["sec"] is None or r["sec"] < r["_intro"]), len(rows))
        intro_table.append(s)

    # intro vs skip, split by familiarity
    intro_fam = []
    for label, lo, hi in intro_buckets:
        rows = [a for _, _, a in timeline if a.get("_intro") is not None and lo <= a["_intro"] <= hi]
        for fam, cond in (("first", lambda a: a["_ord"] == 1),
                          ("repeat", lambda a: a["_ord"] > 1)):
            s = summarize([a for a in rows if cond(a)])
            s["intro"] = label
            s["fam"] = fam
            intro_fam.append(s)

    # ---- chain terminators ----
    byrun = defaultdict(list)
    for _, _, a in timeline:
        if a.get("song_id"):
            byrun[a["run"]].append(a)
    chains = []
    for run, arr in byrun.items():
        arr = [a for a in arr if a.get("_sid")]
        i = 0
        while i < len(arr):
            j = i
            while j < len(arr) and (arr[j]["sec"] is None or arr[j]["sec"] < 10):
                j += 1
            n = j - i
            if n >= 5 and j < len(arr):
                term = arr[j]
                if term.get("sec") is None or term["sec"] >= 30 or term.get("_finished"):
                    chains.append({"run": run, "length": n,
                                   "terminator": term.get("song"),
                                   "song_id": term.get("_sid"),
                                   "term_sec": term.get("sec"),
                                   "term_playlist": term.get("playlist"),
                                   "term_producers": None,
                                   "term_intro": intros.get(term.get("_sid", "")),
                                   "start_t": arr[i].get("_t").isoformat() if arr[i].get("_t") else None,
                                   "end_t": term.get("_t").isoformat() if term.get("_t") else None})
            i = max(j, i + 1)
    term_counter = Counter(c["terminator"] for c in chains)
    long_chains = [c for c in chains if c["length"] >= 10]
    term_long = Counter(c["terminator"] for c in long_chains)
    songprod = json.load(open(OUT / "song_producers.json", encoding="utf-8"))
    for c in chains:
        c["term_producers"] = songprod.get(c.get("song_id") or "", [])
    chain_buckets = {f">={k}": sum(1 for c in chains if c["length"] >= k)
                     for k in (5, 10, 20, 30, 50, 100)}

    # ---- monthly trend ----
    monthly = defaultdict(list)
    for _, t, a in timeline:
        if t is None or a.get("_sid") is None:
            continue
        monthly[t.strftime("%Y-%m")].append(a)
    months = []
    for m, rows in sorted(monthly.items()):
        if len(rows) < 100:
            continue
        s = summarize(rows)
        s["month"] = m
        months.append(s)

    # monthly trend holding the playback mode fixed (playlist vs daily-rec vs all)
    monthly_mode = defaultdict(list)
    for _, t, a in timeline:
        if t is None or a.get("_sid") is None:
            continue
        pid = a.get("pid")
        mode = "日推" if pid == -1 else ("喜欢" if pid == -2 else
               ("全部" if pid == 0 else ("歌单" if pid and pid > 0 else "其他")))
        monthly_mode[(t.strftime("%Y-%m"), mode)].append(a)
    mode_months = []
    for (m, mode), rows in sorted(monthly_mode.items()):
        if len(rows) < 100:
            continue
        s = summarize(rows)
        s["month"], s["mode"] = m, mode
        mode_months.append(s)

    # aggregate by playback mode, all months
    mode_rows = []
    mode_groups = defaultdict(list)
    for _, _, a in timeline:
        if a.get("_sid") is None:
            continue
        pid = a.get("pid")
        mode = "日推" if pid == -1 else ("喜欢" if pid == -2 else
               ("全部" if pid == 0 else ("歌单" if pid and pid > 0 else "其他")))
        mode_groups[mode].append(a)
    for mode, rows in sorted(mode_groups.items(), key=lambda kv: -len(kv[1])):
        s = summarize(rows)
        s["mode"] = mode
        mode_rows.append(s)

    # ---- hazard curves ----
    def hazard_rows(subset):
        out = []
        for a in subset:
            sid = a.get("_sid")
            dur = ((meta.get(sid) or {}).get("duration_ms") or 0) / 1000.0
            if not dur:
                continue
            sec = a.get("sec")
            if sec is None:
                out.append((0.5, True))
                continue
            finished = bool(a.get("_finished")) or sec >= dur - 5
            out.append((sec, not finished))
        return out

    allplays = [a for _, _, a in timeline if a.get("_sid")]
    hazard_all = km_hazard(hazard_rows(allplays), 45)
    hazard_short_intro = km_hazard(hazard_rows(
        [a for a in allplays if a.get("_intro") is not None and a["_intro"] <= 5]), 45)
    hazard_long_intro = km_hazard(hazard_rows(
        [a for a in allplays if a.get("_intro") is not None and a["_intro"] >= 15]), 45)

    # ---- output ----
    res = {
        "totals": {"plays": len(plays),
                   "plays_with_id": sum(1 for a in plays if a.get("song_id")),
                   "plays_with_sec": sum(1 for a in plays if a.get("listened_sec") is not None),
                   "songs_with_intro": len(intros)},
        "ordinal": ordinal,
        "within_song": {
            "songs": len(paired),
            "first_half_short_mean": round(statistics.mean(
                [p["first_short_pct"] for p in paired if p["first_short_pct"] is not None]), 1),
            "second_half_short_mean": round(statistics.mean(
                [p["second_short_pct"] for p in paired if p["second_short_pct"] is not None]), 1),
            "second_more_short_pct": pct(sum(1 for d in paired_delta if d > 0), len(paired_delta)),
            "spearman_mean": round(statistics.mean(corrs), 3) if corrs else None,
            "spearman_median": round(statistics.median(corrs), 3) if corrs else None,
            "examples": sorted(paired, key=lambda p: (p["second_short_pct"] or 0) - (p["first_short_pct"] or 0))[:8],
        },
        "source_familiarity": source_table,
        "intro": {"buckets": intro_table, "by_familiarity": intro_fam},
        "chains": {
            "total": len(chains), "long10": len(long_chains),
            "length_median": statistics.median([c["length"] for c in chains]) if chains else None,
            "length_max": max([c["length"] for c in chains], default=None),
            "buckets": chain_buckets,
            "top_terminators": [{"song": k, "chains": v} for k, v in term_counter.most_common(20)],
            "top_terminators_long": [{"song": k, "chains": v} for k, v in term_long.most_common(20)],
            "terminator_producers": Counter(
                p for c in chains for p in (c.get("term_producers") or [])).most_common(15),
            "long_examples": sorted(long_chains, key=lambda c: -c["length"])[:15],
        },
        "months": months,
        "modes": mode_rows,
        "mode_months": mode_months,
        "hazard": {"all": hazard_all, "intro_le5": hazard_short_intro,
                   "intro_ge15": hazard_long_intro},
    }
    json.dump(res, open(OUT / "deep_skip.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    print(f"plays={len(plays)} intro_songs={len(intros)}")
    print("ordinal:", [(o['bucket'], o['n'], o['short10_pct'], o['median_s'], o['finish_pct']) for o in ordinal])
    print("within-song:", res["within_song"]["first_half_short_mean"],
          "->", res["within_song"]["second_half_short_mean"],
          "spearman", res["within_song"]["spearman_mean"])
    print("intro:", [(i['bucket'], i['n'], i['short10_pct'], i['cut2_pct']) for i in intro_table])
    print("chains:", res["chains"]["total"], "long10:", len(long_chains),
          "max", res["chains"]["length_max"])
    print("terminators:", term_counter.most_common(10))
    print("months:", [(m['month'], m['short10_pct'], m['median_s']) for m in months])
    print("modes:", [(m['mode'], m['n'], m['short10_pct'], m['median_s'], m['finish_pct']) for m in mode_rows])
    print("hazard peak:", max([h for h in hazard_all if h['hazard'] is not None],
                              key=lambda h: h['hazard']))


if __name__ == "__main__":
    main()
