#!/usr/bin/env python3
"""把 .osr 回放与本地 .osu 元数据 join，输出游玩侧统计。"""
import json
import os
import sys
import collections
import datetime

RAW = sys.argv[1] if len(sys.argv) > 1 else "data/raw"
OUT = sys.argv[2] if len(sys.argv) > 2 else "data/stats"

MOD_BITS = [
    (1, "NF"), (2, "EZ"), (4, "TD"), (8, "HD"), (16, "HR"), (32, "SD"),
    (64, "DT"), (128, "RX"), (256, "HT"), (512, "NC"), (1024, "FL"),
    (2048, "AT"), (4096, "SO"), (8192, "AP"), (16384, "PF"), (32768, "4K"),
    (65536, "5K"), (131072, "6K"), (262144, "7K"), (524288, "8K"),
    (1048576, "FI"), (2097152, "RD"), (4194304, "CN"), (8388608, "TP"),
    (16777216, "9K"), (33554432, "CO"), (67108864, "1K"), (134217728, "3K"),
    (268435456, "2K"), (536870912, "V2"), (1073741824, "MR"),
]


def mods_list(m):
    return [name for bit, name in MOD_BITS if m & bit]


def norm_mode(v):
    if v is None or v == "":
        return "osu"
    return {"0": "osu", "1": "taiko", "2": "catch", "3": "mania"}.get(str(v).strip(), str(v))


def accuracy(r):
    if r["mode"] == 3:
        total = r["n300"] + r["geki"] + r["katu"] + r["n100"] + r["n50"] + r["miss"]
        if not total:
            return None
        return (300 * (r["n300"] + r["geki"]) + 200 * r["katu"] + 100 * r["n100"] + 50 * r["n50"]) / (300 * total) * 100
    total = r["n300"] + r["n100"] + r["n50"] + r["miss"]
    if not total:
        return None
    return (300 * r["n300"] + 100 * r["n100"] + 50 * r["n50"]) / (300 * total) * 100


def main():
    beatmaps = [json.loads(l) for l in open(os.path.join(RAW, "beatmaps.jsonl"), encoding="utf-8") if l.strip()]
    replays = [json.loads(l) for l in open(os.path.join(RAW, "replays.jsonl"), encoding="utf-8") if l.strip()]
    md5_map = {b["md5"]: b for b in beatmaps if b.get("md5")}

    artists = collections.Counter()
    sets = collections.Counter()
    creators = collections.Counter()
    months = collections.Counter()
    hours = collections.Counter()
    weekday = collections.Counter()
    mode_months = collections.defaultdict(collections.Counter)
    acc_by_mode = collections.defaultdict(list)
    played_sets = set()
    unmatched = 0

    for r in replays:
        b = md5_map.get(r["beatmap_hash"])
        dt = datetime.datetime.fromtimestamp(r["unix_ms"] / 1000)
        months[dt.strftime("%Y-%m")] += 1
        mode_months[norm_mode(r["mode"])][dt.strftime("%Y-%m")] += 1
        hours[dt.hour] += 1
        weekday[dt.strftime("%a")] += 1
        a = accuracy(r)
        if a is not None:
            acc_by_mode[norm_mode(r["mode"])].append(a)
        if b:
            artist = (b.get("ArtistUnicode") or b.get("Artist") or "?").strip()
            artists[artist] += 1
            key = (artist, (b.get("TitleUnicode") or b.get("Title") or "?").strip())
            sets[key] += 1
            played_sets.add(key)
            creators[(b.get("Creator") or "?").strip()] += 1
        else:
            unmatched += 1

    def stats(arr):
        arr = sorted(arr)
        if not arr:
            return None
        n = len(arr)
        return {
            "n": n,
            "min": round(arr[0], 2),
            "p25": round(arr[n // 4], 2),
            "median": round(arr[n // 2], 2),
            "p75": round(arr[3 * n // 4], 2),
            "max": round(arr[-1], 2),
            "mean": round(sum(arr) / n, 2),
        }

    out = {
        "plays": len(replays),
        "unmatched": unmatched,
        "distinct_sets_played": len(played_sets),
        "top_artists_by_plays": artists.most_common(30),
        "top_sets_by_plays": [[a, t, c] for (a, t), c in sets.most_common(25)],
        "top_mappers_by_plays": creators.most_common(20),
        "plays_by_month": dict(sorted(months.items())),
        "plays_by_mode_by_month": {m: dict(sorted(c.items())) for m, c in mode_months.items()},
        "plays_by_hour": dict(sorted(hours.items())),
        "plays_by_weekday": dict(weekday),
        "accuracy_by_mode": {m: stats(v) for m, v in acc_by_mode.items()},
        "mods_usage": dict(collections.Counter(
            ",".join(x for x in mods_list(r["mods"]) if x not in {"4K", "5K", "6K", "7K", "8K", "9K", "1K", "2K", "3K"}) or "-"
            for r in replays).most_common()),
    }
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "plays.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
