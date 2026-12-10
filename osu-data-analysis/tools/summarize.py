#!/usr/bin/env python3
"""对 scan_store.py 的输出做统计汇总。"""
import json
import os
import sys
import collections
import datetime

sys.path.insert(0, os.path.dirname(__file__))
from scan_store import parse_osr_header  # noqa: F401  (仅复用常量时可用)

RAW = sys.argv[1] if len(sys.argv) > 1 else "data/raw"
OUT = sys.argv[2] if len(sys.argv) > 2 else "data/stats"


def load_jsonl(name):
    with open(os.path.join(RAW, name), encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


MOD_BITS = [
    (1, "NF"), (2, "EZ"), (4, "TD"), (8, "HD"), (16, "HR"), (32, "SD"),
    (64, "DT"), (128, "RX"), (256, "HT"), (512, "NC"), (1024, "FL"),
    (2048, "AT"), (4096, "SO"), (8192, "AP"), (16384, "PF"), (32768, "4K"),
    (65536, "5K"), (131072, "6K"), (262144, "7K"), (524288, "8K"),
    (1048576, "FI"), (2097152, "RD"), (4194304, "CN"), (8388608, "TP"),
    (16777216, "9K"), (33554432, "CO"), (67108864, "1K"), (134217728, "3K"),
    (268435456, "2K"), (536870912, "V2"), (1073741824, "MR"),
]


def mods_to_str(m):
    return ",".join(name for bit, name in MOD_BITS if m & bit) or "-"


def norm_mode(v):
    if v is None or v == "":
        return "osu"
    return {"0": "osu", "1": "taiko", "2": "catch", "3": "mania"}.get(str(v).strip(), str(v))


def main():
    inv = json.load(open(os.path.join(RAW, "inventory.json"), encoding="utf-8"))
    beatmaps = load_jsonl("beatmaps.jsonl")
    replays = load_jsonl("replays.jsonl")

    # ---- 谱面库 ----
    modes = collections.Counter()
    difficulties_per_set = collections.Counter()
    set_modes = collections.defaultdict(set)
    artist_sets = collections.defaultdict(set)
    artist_diffs = collections.Counter()
    mapper_diffs = collections.Counter()
    tag_counter = collections.Counter()
    durations = []
    bpms = []
    no_setid = 0
    for b in beatmaps:
        mode = norm_mode(b.get("mode"))
        modes[mode] += 1
        artist = (b.get("ArtistUnicode") or b.get("Artist") or "").strip()
        title = (b.get("TitleUnicode") or b.get("Title") or "").strip()
        key = (artist.lower(), title.lower())
        difficulties_per_set[key] += 1
        set_modes[key].add(mode)
        artist_sets[artist].add(key)
        artist_diffs[artist] += 1
        mapper = (b.get("Creator") or "").strip()
        if mapper:
            mapper_diffs[mapper] += 1
        for t in (b.get("Tags") or "").split():
            tag_counter[t.lower()] += 1
        if b.get("duration_ms"):
            durations.append(b["duration_ms"])
        if b.get("bpm_first"):
            bpms.append(b["bpm_first"])
        if not b.get("BeatmapSetID"):
            no_setid += 1

    ruleset_by_set = collections.Counter()
    for key, ms in set_modes.items():
        for m in ms:
            ruleset_by_set[m] += 1

    durations.sort()
    bpms.sort()

    def pct(arr, p):
        if not arr:
            return None
        return arr[min(len(arr) - 1, int(len(arr) * p / 100))]

    # ---- 回放 ----
    players = collections.Counter(r["player"] for r in replays)
    replay_modes = collections.Counter(norm_mode(r["mode"]) for r in replays)
    replay_mods = collections.Counter(mods_to_str(r["mods"]) for r in replays)
    dates_all = sorted(r["unix_ms"] for r in replays)
    lo = int(datetime.datetime(2000, 1, 1).timestamp() * 1000)
    hi = int(datetime.datetime(2030, 1, 1).timestamp() * 1000)
    dates = [d for d in dates_all if lo <= d <= hi]
    invalid_dates = len(dates_all) - len(dates)
    by_hash = collections.defaultdict(list)
    md5_to_bm = {b["md5"]: b for b in beatmaps if b.get("md5")}
    matched = 0
    for r in replays:
        by_hash[r["beatmap_hash"]].append(r)
        if r["beatmap_hash"] in md5_to_bm:
            matched += 1

    def acc(r):
        mode = r["mode"]
        if mode == 3:
            total = r["n300"] + r["geki"] + r["katu"] + r["n100"] + r["n50"] + r["miss"]
            if not total:
                return None
            return (300 * (r["n300"] + r["geki"]) + 200 * r["katu"] + 100 * r["n100"] + 50 * r["n50"]) / (300 * total) * 100
        total = r["n300"] + r["n100"] + r["n50"] + r["miss"]
        if not total:
            return None
        return (300 * r["n300"] + 100 * r["n100"] + 50 * r["n50"]) / (300 * total) * 100

    accs = [a for a in (acc(r) for r in replays) if a is not None]

    def fmt_date(ms):
        return datetime.datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M")

    # 被玩次数最多的谱面
    top_played = []
    for h, rs in sorted(by_hash.items(), key=lambda kv: -len(kv[1]))[:15]:
        bm = md5_to_bm.get(h)
        top_played.append({
            "beatmap_hash": h,
            "count": len(rs),
            "artist": bm.get("Artist") if bm else None,
            "title": bm.get("Title") if bm else None,
            "version": bm.get("Version") if bm else None,
            "mode": norm_mode(bm.get("mode")) if bm else None,
            "best_score": max(r["score"] for r in rs),
        })

    summary = {
        "store": {
            "files": inv["files"],
            "bytes": inv["bytes"],
            "by_kind": inv["by_kind"],
        },
        "library": {
            "difficulties": len(beatmaps),
            "sets": len(difficulties_per_set),
            "modes_by_difficulty": dict(modes),
            "modes_by_set": dict(ruleset_by_set),
            "unique_artists": len(artist_sets),
            "unique_mappers": len(mapper_diffs),
            "difficulties_without_setid": no_setid,
            "top_artists_by_difficulties": artist_diffs.most_common(30),
            "top_mappers_by_difficulties": mapper_diffs.most_common(20),
            "top_tags": tag_counter.most_common(40),
            "duration_ms_p50_p90_max": [pct(durations, 50), pct(durations, 90), durations[-1] if durations else None],
            "bpm_p10_p50_p90": [pct(bpms, 10), pct(bpms, 50), pct(bpms, 90)],
            "diffs_per_set_distribution": dict(collections.Counter(difficulties_per_set.values())),
        },
        "replays": {
            "count": len(replays),
            "players": players.most_common(10),
            "modes": dict(replay_modes),
            "mods": replay_mods.most_common(20),
            "date_min": fmt_date(dates[0]) if dates else None,
            "date_max": fmt_date(dates[-1]) if dates else None,
            "invalid_timestamps": invalid_dates,
            "distinct_beatmaps_played": len(by_hash),
            "matched_to_local_library": matched,
            "accuracy_mean": round(sum(accs) / len(accs), 2) if accs else None,
            "top_played": top_played,
        },
    }

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=2)

    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
