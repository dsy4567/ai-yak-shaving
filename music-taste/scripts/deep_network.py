#!/usr/bin/env python3
"""Deep dive #2: the producer network, not just the voicebank.

DEPRECATED 2026-12-17：已被 deep_network_v2.py 取代（读 meta.sqlite3 的 lyrics_credits，
覆盖 5,839 首且带名字归一）。本文件仅保留用于对照旧报告数字，不再维护。

  * full credit parsing: 作词 / 作曲 / 编曲 / 调教 / 混音 kept as separate roles
  * co-credit network + Louvain communities (who works with whom)
  * cross-community "bridge" people
  * first-appearance diffusion: who was playing in the same session when a
    producer first showed up
  * weekly artist/producer vectors around the 2025-11 similarity dip

Reads lyrics_sample/*.lrc + songs.jsonl + song_producers.json + actions.jsonl
      + runs_timed.jsonl + song_meta.json
Writes rpi-logs/deep_network.json.
"""
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

import networkx as nx

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"
LYR = ROOT / "lyrics_sample"

TIME_RE = re.compile(r"^\[\d{2}:\d{2}(?:[.:]\d{1,3})?\]")
ALLTIME_RE = re.compile(r"^(\[[\d:.]+\])+")
VOICE = ["洛天依", "言和", "乐正绫", "乐正龙牙", "徵羽摩柯", "墨清弦", "星尘",
         "心华", "初音ミク", "镜音铃", "镜音连", "巡音ルカ", "赤羽", "苍穹", "诗岸",
         "海伊", "牧心", "SeeU", "IA", "重音テト"]
SPLIT_NAMES = re.compile(r"[/、&＆,，]| feat\.? | ft\.? ", re.I)
ROLE_MAP = [
    ("作词", ["作词", "词作", "lyricist", "lyrics", "词"]),
    ("作曲", ["作曲", "曲作", "composer", "compose", "曲"]),
    ("编曲", ["编曲", "arranger", "arrange", "编"]),
    ("调教", ["调教", "调校", "调音", "tuning", "调"]),
    ("混音", ["混音", "mixing", "mix", "混"]),
    ("母带", ["母带", "mastering", "master"]),
    ("制作人", ["制作人", "producer", "监制"]),
    ("曲绘", ["曲绘", "illustration", "illust"]),
    ("PV", ["pv", "视频", "video"]),
    ("演唱", ["演唱", "vocal", "唱"]),
    ("和声", ["和声", "chorus", "backing"]),
]
CREATIVE = {"作词", "作曲", "编曲", "调教", "混音", "母带", "制作人"}
JUNK = {"", "无", "未知", "—", "-", "暂无", "n/a", "na", "none"}
CREDIT_RE = re.compile(
    r"作词|作曲|编曲|调教|调校|调音|混音|母带|制作人|曲绘|PV|视频|演唱|和声|"
    r"吉他|贝斯|钢琴|弦乐|封面|字幕|后期|监制|版权|翻译|Lyricist|Composer|"
    r"Arranger|Mixing|Mastering|Producer|Vocal|Illust", re.I)


def is_credit_line(line):
    left = re.split(r"[:：]", line, maxsplit=1)[0]
    return len(left) <= 30 and bool(CREDIT_RE.search(left))


def role_of(token):
    t = token.strip().lower().replace("：", "").replace(":", "")
    if not t:
        return None
    for role, keys in ROLE_MAP:
        if t == keys[0] or t in keys:
            return role
    # "词曲" / "编曲制作" etc: first matching keyword wins, prefer longer keys
    hits = [(role, k) for role, keys in ROLE_MAP for k in keys if k in t]
    if hits:
        hits.sort(key=lambda x: -len(x[1]))
        return hits[0][0]
    return None


def clean(name):
    name = re.sub(r"[（(].*?[)）]", "", name)
    name = name.strip(" 　·-—")
    name = re.sub(r"\s+", " ", name)
    if name.lower() in JUNK or len(name) > 40:
        return None
    return name


def parse_credits(path):
    """{role: set(names)} from the lrc header."""
    out = defaultdict(set)
    try:
        lines = open(path, encoding="utf-8", errors="replace").readlines()
    except OSError:
        return out
    for line in lines:
        line = ALLTIME_RE.sub("", line.strip()).strip()
        if ":" not in line and "：" not in line:
            continue
        left, right = re.split(r"[:：]", line, maxsplit=1)
        if len(left) > 40:
            continue
        roles = []
        for tok in re.split(r"[/、&＆,，\s]+", left):
            r = role_of(tok)
            if r:
                roles.append(r)
        if not roles:
            # lines like "Mixing Engineer: X"
            r = role_of(left)
            if r:
                roles = [r]
        if not roles:
            continue
        names = {clean(n) for n in re.split(r"[/、&＆,，]| feat\.? | ft\.? ", right, flags=re.I)}
        names = {n for n in names if n}
        for r in set(roles):
            out[r] |= names
    return out


def load_segments():
    seg = {}
    for line in open(OUT / "runs_timed.jsonl", encoding="utf-8"):
        r = json.loads(line)
        if not r.get("nominal_start"):
            continue
        # real = nominal_start + ms + segment offsets (see repair_time.py)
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
    songs = {str(s["song_id"]): s for s in
             (json.loads(l) for l in open(OUT / "songs.jsonl", encoding="utf-8"))
             if s.get("song_id")}
    meta = json.load(open(OUT / "song_meta.json", encoding="utf-8"))
    manifest = json.load(open(LYR / "manifest.json", encoding="utf-8"))
    seg = load_segments()

    role_plays = defaultdict(Counter)
    role_songs = defaultdict(lambda: defaultdict(set))
    song_credits = {}
    no_credit = 0
    for row in manifest:
        sid = row["song_id"]
        path = LYR / f"{sid}.lrc"
        if not path.exists():
            continue
        plays = songs.get(sid, {}).get("plays", 0) or 1
        cr = parse_credits(path)
        if not cr:
            no_credit += 1
            continue
        song_credits[sid] = {r: sorted(v) for r, v in cr.items()}
        for role, names in cr.items():
            for n in names:
                role_plays[role][n] += plays
                role_songs[role][n].add(sid)

    # ---- role rankings ----
    role_tables = {}
    for role in ("作词", "作曲", "编曲", "调教", "混音", "制作人"):
        role_tables[role] = [
            {"name": n, "plays": p, "songs": len(role_songs[role][n])}
            for n, p in role_plays[role].most_common(12)]

    # ---- lyricist fingerprint: the "time / memory / future" cluster ----
    WORDS = ["时间", "回忆", "未来", "永远", "世界", "梦", "眼泪", "夏天"]
    word_counts = defaultdict(Counter)
    lyric_lines = Counter()
    lyric_songs = Counter()
    for sid, cr in song_credits.items():
        writers = cr.get("作词") or []
        if not writers:
            continue
        path = LYR / f"{sid}.lrc"
        if not path.exists():
            continue
        lines = []
        for line in open(path, encoding="utf-8", errors="replace"):
            line = ALLTIME_RE.sub("", line.strip()).strip()
            if not line or is_credit_line(line):
                continue
            lines.append(line)
        if len(lines) < 10:
            continue
        text = "\n".join(lines)
        for w in writers:
            lyric_songs[w] += 1
            lyric_lines[w] += len(lines)
            for word in WORDS:
                word_counts[w][word] += text.count(word)
    word_leaders = {}
    for word in WORDS:
        cand = [(w, word_counts[w][word] / lyric_lines[w] * 1000, lyric_songs[w])
                for w in word_counts
                if lyric_songs[w] >= 5 and lyric_lines[w] >= 100]
        cand.sort(key=lambda x: -x[1])
        word_leaders[word] = [{"name": w, "per_1000_lines": round(r, 1),
                               "songs": n} for w, r, n in cand[:6]]
    top_lyricists = [{"name": n, "songs": lyric_songs[n],
                      "per_1000_lines": {w: round(word_counts[n][w] / lyric_lines[n] * 1000, 1)
                                         for w in WORDS}}
                     for n, _ in Counter(lyric_songs).most_common(15)
                     if lyric_lines[n] >= 100]

    # ---- co-credit network (creative roles only) ----
    pair_songs = Counter()
    pair_plays = Counter()
    person_plays = Counter()
    person_voices = defaultdict(set)
    for sid, cr in song_credits.items():
        people = set()
        for role in CREATIVE:
            people |= set(cr.get(role, []))
        if not people:
            continue
        plays = songs.get(sid, {}).get("plays", 0) or 1
        artists = {a for a in (meta.get(sid) or {}).get("artists") or []}
        voices = {v for v in VOICE for a in artists if v in (a or "")}
        for p in people:
            person_plays[p] += plays
            person_voices[p] |= voices
        pl = sorted(people)
        for i in range(len(pl)):
            for j in range(i + 1, len(pl)):
                pair_songs[(pl[i], pl[j])] += 1
                pair_plays[(pl[i], pl[j])] += plays

    # keep people with >= 2 songs or >= 60 plays to cut one-off noise
    keep = {p for p, n in person_plays.items()
            if n >= 60 or sum(1 for (a, b) in pair_songs if a == p or b == p) >= 2}
    G = nx.Graph()
    for p in keep:
        G.add_node(p, plays=person_plays[p])
    for (a, b), w in pair_plays.items():
        if a in keep and b in keep:
            G.add_edge(a, b, weight=w, songs=pair_songs[(a, b)])

    communities = []
    modularity = None
    bridges = []
    if G.number_of_edges():
        comms = nx.community.louvain_communities(G, weight="weight", seed=42)
        comms = sorted(comms, key=lambda c: -sum(person_plays[p] for p in c))
        membership = {}
        for ci, c in enumerate(comms):
            for p in c:
                membership[p] = ci
        modularity = round(nx.community.modularity(G, comms, weight="weight"), 3)
        for ci, c in enumerate(comms[:12]):
            members = sorted(c, key=lambda p: -person_plays[p])
            communities.append({
                "id": ci, "size": len(c),
                "plays": sum(person_plays[p] for p in c),
                "top": [{"name": p, "plays": person_plays[p]} for p in members[:8]],
                "voicebanks": Counter(
                    v for p in c for v in person_voices[p]).most_common(4),
            })
        # cross-community edges, weighted
        cross = []
        for a, b, d in G.edges(data=True):
            if membership[a] != membership[b]:
                cross.append((d["weight"], a, b, membership[a], membership[b]))
        cross.sort(reverse=True)
        bridges = [{"a": a, "b": b, "plays": w, "ca": ca, "cb": cb}
                   for w, a, b, ca, cb in cross[:20]]
        # betweenness on the largest component (sampled for speed if big)
        comp = max(nx.connected_components(G), key=len)
        H = G.subgraph(comp)
        k = min(300, H.number_of_nodes())
        btw = nx.betweenness_centrality(H, k=k, weight=None, seed=42)
        top_btw = sorted(btw.items(), key=lambda kv: -kv[1])[:15]
        bridges_betweenness = [{"name": p, "betweenness": round(v, 4),
                                "plays": person_plays[p],
                                "community": membership.get(p)}
                               for p, v in top_btw]
    else:
        bridges_betweenness = []

    # ---- first appearance diffusion ----
    # composer set per song, timeline of plays
    song_prod = json.load(open(OUT / "song_producers.json", encoding="utf-8"))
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

    first_seen = {}
    for a in plays:
        for p in song_prod.get(a["_sid"], []):
            first_seen.setdefault(p, a["_t"])
    # session = same run, preceded within 30 min
    diff_pairs = Counter()
    diff_examples = []
    newcomer_stats = {"after_2025": 0, "with_context": 0, "context_sizes": []}
    newcomer_plays = Counter(p for a in plays for p in song_prod.get(a["_sid"], []))
    for a in plays:
        for p in song_prod.get(a["_sid"], []):
            if first_seen.get(p) != a["_t"]:
                continue
            if a["_t"] < datetime(2024, 10, 1):
                continue                      # no prior history to explain it
            recent = [b for b in plays
                      if b["run"] == a["run"] and b["_sid"] != a["_sid"]
                      and 0 < (a["_t"] - b["_t"]).total_seconds() <= 1800]
            prev = {q for b in recent for q in song_prod.get(b["_sid"], []) if q != p}
            for q in prev:
                diff_pairs[(q, p)] += 1
            if a["_t"] >= datetime(2025, 1, 1):
                newcomer_stats["after_2025"] += 1
                newcomer_stats["context_sizes"].append(len(prev))
                if prev:
                    newcomer_stats["with_context"] += 1
            if prev and a["_t"] >= datetime(2025, 1, 1) and newcomer_plays[p] >= 100:
                diff_examples.append({
                    "newcomer": p, "plays": newcomer_plays[p],
                    "t": a["_t"].isoformat(),
                    "song": a.get("song"), "context": sorted(prev)[:8]})
    top_diff = [{"introducer": a, "newcomer": b, "times": n}
                for (a, b), n in diff_pairs.most_common(25)]

    # ---- monthly artist vectors + 2025-11 dip ----
    monthly_artist = defaultdict(Counter)
    monthly_prod = defaultdict(Counter)
    for a in plays:
        m = a["_t"].strftime("%Y-%m")
        for name in (meta.get(a["_sid"]) or {}).get("artists") or []:
            name = name or ""
            if "洛天依" in name:
                name = "洛天依"
            elif "星尘" in name:
                name = "星尘"
            if name:
                monthly_artist[m][name] += 1
        for p in song_prod.get(a["_sid"], []):
            monthly_prod[m][p] += 1

    def cosine(a, b):
        keys = set(a) | set(b)
        dot = sum(a.get(k, 0) * b.get(k, 0) for k in keys)
        na = math.sqrt(sum(v * v for v in a.values()))
        nb = math.sqrt(sum(v * v for v in b.values()))
        return dot / (na * nb) if na and nb else None

    months = sorted(monthly_artist)
    month_rows = []
    for m in months:
        n = sum(monthly_artist[m].values())
        if n < 100:
            continue
        row = {"month": m, "plays": n, "artists": len(monthly_artist[m]),
               "producers": len(monthly_prod[m]),
               "lt_share": round(monthly_artist[m].get("洛天依", 0) / n, 3)}
        if month_rows:
            prevm = month_rows[-1]["month"]
            row["cos_artist"] = round(cosine(monthly_artist[prevm],
                                             monthly_artist[m]), 3)
            no_lt = lambda c: Counter({k: v for k, v in c.items() if k != "洛天依"})
            row["cos_artist_ex_lt"] = round(cosine(no_lt(monthly_artist[prevm]),
                                                   no_lt(monthly_artist[m])), 3)
            row["cos_producer"] = round(cosine(monthly_prod[prevm],
                                               monthly_prod[m]), 3)
        month_rows.append(row)

    def diff_counter(a, b, topn=12):
        na, nb = sum(a.values()), sum(b.values())
        keys = set(a) | set(b)
        rows = []
        for k in keys:
            d = (b.get(k, 0) / nb if nb else 0) - (a.get(k, 0) / na if na else 0)
            rows.append((d, k, a.get(k, 0), b.get(k, 0)))
        rows.sort()
        return {"drops": [{"name": k, "share_delta": round(d, 3), "a": x, "b": y}
                          for d, k, x, y in rows[:topn]],
                "gains": [{"name": k, "share_delta": round(d, 3), "a": x, "b": y}
                          for d, k, x, y in rows[::-1][:topn]]}

    def diff_months(m1, m2, topn=12):
        out = {"from": m1, "to": m2}
        out["artists"] = diff_counter(monthly_artist[m1], monthly_artist[m2], topn)
        out["producers"] = diff_counter(monthly_prod[m1], monthly_prod[m2], topn)
        return out

    # artist first/last month
    first_last = {}
    for a in plays:
        for name in (meta.get(a["_sid"]) or {}).get("artists") or []:
            name = name or ""
            if "洛天依" in name:
                name = "洛天依"
            elif "星尘" in name:
                name = "星尘"
            if not name:
                continue
            rec = first_last.setdefault(name, [a["_t"], a["_t"], 0])
            rec[0] = min(rec[0], a["_t"])
            rec[1] = max(rec[1], a["_t"])
            rec[2] += 1
    faded = sorted([{"artist": k, "first": v[0].strftime("%Y-%m"),
                     "last": v[1].strftime("%Y-%m"), "plays": v[2]}
                    for k, v in first_last.items()
                    if v[2] >= 20 and "2025-09" <= v[1].strftime("%Y-%m") <= "2025-12"],
                   key=lambda x: -x["plays"])
    newborn = sorted([{"artist": k, "first": v[0].strftime("%Y-%m"),
                       "last": v[1].strftime("%Y-%m"), "plays": v[2]}
                      for k, v in first_last.items()
                      if v[2] >= 20 and "2025-10" <= v[0].strftime("%Y-%m") <= "2026-01"],
                     key=lambda x: x["first"])

    # ---- weekly artist vectors (finer than monthly) ----
    weekly_artist = defaultdict(Counter)
    for a in plays:
        iso = a["_t"].isocalendar()
        wk = f"{iso[0]}-W{iso[1]:02d}"
        for name in (meta.get(a["_sid"]) or {}).get("artists") or []:
            name = name or ""
            if "洛天依" in name:
                name = "洛天依"
            elif "星尘" in name:
                name = "星尘"
            if name:
                weekly_artist[wk][name] += 1
    week_rows = []
    for wk in sorted(weekly_artist):
        n = sum(weekly_artist[wk].values())
        if n < 80:
            continue
        row = {"week": wk, "plays": n, "artists": len(weekly_artist[wk]),
               "lt_share": round(weekly_artist[wk].get("洛天依", 0) / n, 3),
               "top": [{"name": k, "plays": v}
                       for k, v in weekly_artist[wk].most_common(5)]}
        if week_rows:
            prev = week_rows[-1]["week"]
            row["cos_artist"] = round(cosine(weekly_artist[prev],
                                             weekly_artist[wk]), 3)
            no_lt = lambda c: Counter({k: v for k, v in c.items() if k != "洛天依"})
            row["cos_artist_ex_lt"] = round(cosine(no_lt(weekly_artist[prev]),
                                                   no_lt(weekly_artist[wk])), 3)
        week_rows.append(row)

    # artist-level first / last week
    first_week, last_week, week_plays = {}, {}, Counter()
    for a in plays:
        iso = a["_t"].isocalendar()
        wk = f"{iso[0]}-W{iso[1]:02d}"
        for name in (meta.get(a["_sid"]) or {}).get("artists") or []:
            name = name or ""
            if "洛天依" in name:
                name = "洛天依"
            elif "星尘" in name:
                name = "星尘"
            if not name:
                continue
            first_week[name] = min(first_week.get(name, wk), wk)
            last_week[name] = max(last_week.get(name, wk), wk)
            week_plays[name] += 1
    faded_weekly = sorted(
        [{"artist": k, "first": first_week[k], "last": last_week[k], "plays": v}
         for k, v in week_plays.items()
         if v >= 20 and "2025-W36" <= last_week[k] <= "2025-W52"],
        key=lambda x: -x["plays"])
    newborn_weekly = sorted(
        [{"artist": k, "first": first_week[k], "last": last_week[k], "plays": v}
         for k, v in week_plays.items()
         if v >= 20 and "2025-W40" <= first_week[k] <= "2026-W05"],
        key=lambda x: x["first"])

    # ---- cross-voicebank producers ----
    cross_voice = []
    for p, voices in person_voices.items():
        if len(voices) >= 3 and person_plays[p] >= 300:
            cross_voice.append({"producer": p, "plays": person_plays[p],
                                "voicebanks": sorted(voices)[:10],
                                "n_voicebanks": len(voices)})
    cross_voice.sort(key=lambda x: -x["plays"])

    res = {
        "coverage": {"songs_with_credits": len(song_credits),
                     "songs_no_credits": no_credit,
                     "covered_plays": sum(songs.get(sid, {}).get("plays", 0) or 1
                                          for sid in song_credits),
                     "people": len(person_plays),
                     "network_nodes": G.number_of_nodes(),
                     "network_edges": G.number_of_edges()},
        "roles": role_tables,
        "lyric_words": {"leaders": word_leaders, "top_lyricists": top_lyricists},
        "network": {"modularity": modularity, "communities": communities,
                    "cross_edges": bridges,
                    "betweenness": bridges_betweenness},
        "diffusion": {"top_pairs": top_diff,
                      "newcomers_after_2025": newcomer_stats["after_2025"],
                      "with_context_pct": round(100 * newcomer_stats["with_context"] /
                                                max(1, newcomer_stats["after_2025"]), 1),
                      "context_median": statistics.median(newcomer_stats["context_sizes"])
                      if newcomer_stats["context_sizes"] else None,
                      "examples": sorted(diff_examples, key=lambda x: -x["plays"])[:30]},
        "months": month_rows,
        "weeks": week_rows,
        "faded_weekly": faded_weekly[:20],
        "newborn_weekly": newborn_weekly[:20],
        "dip": {"2025-10_to_11": diff_months("2025-10", "2025-11"),
                "2025-11_to_12": diff_months("2025-11", "2025-12"),
                "2025-10_to_12": diff_months("2025-10", "2025-12")},
        "faded": faded[:20],
        "newborn": newborn[:20],
        "cross_voice": cross_voice[:15],
    }
    json.dump(res, open(OUT / "deep_network.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    print("coverage:", res["coverage"])
    for role in ("作词", "作曲", "编曲", "调教", "混音"):
        print(role, [(x["name"], x["plays"], x["songs"]) for x in role_tables[role][:5]])
    print("word 时间:", [(x["name"], x["per_1000_lines"]) for x in word_leaders["时间"][:5]])
    print("word 回忆:", [(x["name"], x["per_1000_lines"]) for x in word_leaders["回忆"][:5]])
    print("word 未来:", [(x["name"], x["per_1000_lines"]) for x in word_leaders["未来"][:5]])
    print("modularity", modularity, "communities", len(communities))
    for c in communities[:5]:
        print("  C%d n=%d plays=%d" % (c["id"], c["size"], c["plays"]),
              [x["name"] for x in c["top"][:5]], c["voicebanks"])
    print("bridges:", [(b["a"], b["b"], b["plays"], b["ca"], b["cb"]) for b in bridges[:8]])
    print("betweenness:", [(b["name"], b["betweenness"]) for b in bridges_betweenness[:8]])
    print("diffusion:", [(x["introducer"], x["newcomer"], x["times"]) for x in top_diff[:5]])
    print("newcomers after 2025:", res["diffusion"]["newcomers_after_2025"],
          "with context", res["diffusion"]["with_context_pct"], "%")
    print("month cos:", [(r["month"], r.get("cos_artist"), r.get("cos_producer")) for r in month_rows[-8:]])
    lows = sorted([w for w in week_rows if w.get("cos_artist_ex_lt") is not None],
                  key=lambda w: w["cos_artist_ex_lt"])[:8]
    print("weekly lows:", [(w["week"], w["cos_artist"], w["cos_artist_ex_lt"], w["lt_share"]) for w in lows])
    print("faded weekly:", [(x["artist"], x["last"], x["plays"]) for x in faded_weekly[:8]])
    print("dip artist drops:", [(x["name"], x["share_delta"]) for x in res["dip"]["2025-10_to_11"]["artists"]["drops"][:6]])
    print("dip artist gains:", [(x["name"], x["share_delta"]) for x in res["dip"]["2025-10_to_11"]["artists"]["gains"][:6]])
    print("dip producer drops:", [(x["name"], x["share_delta"]) for x in res["dip"]["2025-10_to_11"]["producers"]["drops"][:8]])
    print("cross voice:", [(x["producer"], x["plays"], x["voicebanks"]) for x in cross_voice[:8]])


if __name__ == "__main__":
    main()
