#!/usr/bin/env python3
"""合并多套 osu!lazer 数据目录的离线扫描结果（只读）。

用法: python3 tools/merge_datasets.py <raw_dir> [<raw_dir> ...] [--out DIR]
输入目录需包含 beatmaps.jsonl / replays.jsonl（scan_store.py 的产物）。
去重键：文件内容哈希（谱面 sha256、回放 replay_hash）；另按
(player, beatmap_hash, unix_ms, score) 做二次去重，防止同局数据导出差异。
"""
import collections
import datetime
import json
import os
import re
import sys

OWNER = "dsy4567"
# 音频延迟校准类谱面：低信息量，默认不计入个人统计
CALIBRATION_RE = re.compile(r"offset\s*(test|wizard)|latency\s*test", re.I)


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def accuracy(mode, r):
    if mode == 3:  # mania: 300/geki 同权重, katu=200
        total = 300 * (r["n300"] + r["geki"] + r["katu"] + r["n100"] + r["n50"] + r["miss"])
        got = 300 * r["n300"] + 300 * r["geki"] + 200 * r["katu"] + 100 * r["n100"] + 50 * r["n50"]
    else:  # std / taiko / catch 近似
        total = 300 * (r["n300"] + r["n100"] + r["n50"] + r["miss"])
        got = 300 * r["n300"] + 100 * r["n100"] + 50 * r["n50"]
    return round(100.0 * got / total, 2) if total else 0.0


def percentile(values, p):
    if not values:
        return None
    values = sorted(values)
    k = (len(values) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return round(values[lo] + (values[hi] - values[lo]) * (k - lo), 2)


def month_of(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.UTC).strftime("%Y-%m")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out_dir = "data/stats/merged"
    if "--out" in sys.argv:
        out_dir = sys.argv[sys.argv.index("--out") + 1]
    if not args:
        args = ["data/raw/pc", "data/raw/phone"]

    beatmaps, replays = {}, {}
    per_source = {}
    for d in args:
        bs = load_jsonl(os.path.join(d, "beatmaps.jsonl"))
        rs = load_jsonl(os.path.join(d, "replays.jsonl"))
        for b in bs:
            beatmaps.setdefault(b["sha256"], b)
        for r in rs:
            replays.setdefault(r["replay_hash"], r)
        per_source[d] = {"beatmaps": len(bs), "replays": len(rs)}

    by_md5 = {}
    for b in beatmaps.values():
        by_md5.setdefault(b["md5"], b)

    # 二次去重：同一局可能因导出方式不同而文件哈希不同
    dedup = {}
    for r in replays.values():
        key = (r["player"], r["beatmap_hash"], r["unix_ms"], r["score"])
        dedup.setdefault(key, r)
    plays = list(dedup.values())

    own_all = [r for r in plays if r["player"] == OWNER]
    guest = [r for r in plays if r["player"] == "Guest"]
    foreign = [r for r in plays if r["player"] not in (OWNER, "Guest")]

    def is_calibration(r):
        b = by_md5.get(r["beatmap_hash"])
        return bool(b and CALIBRATION_RE.search(b["Title"] or ""))

    calibration = [r for r in own_all if is_calibration(r)]
    own = [r for r in own_all if not is_calibration(r)]
    own.sort(key=lambda r: r["unix_ms"])

    def when(ms):
        return datetime.datetime.fromtimestamp(ms / 1000, datetime.UTC).strftime("%Y-%m-%d %H:%M")

    def name_of(r):
        b = by_md5.get(r["beatmap_hash"])
        return (b["Artist"], b["Title"]) if b else (None, None)

    by_month = collections.Counter(month_of(r["unix_ms"]) for r in own)
    by_mode = collections.Counter(r["mode"] for r in own)
    by_mode_month = collections.defaultdict(collections.Counter)
    for r in own:
        by_mode_month[r["mode"]][month_of(r["unix_ms"])] += 1

    acc = collections.defaultdict(list)
    mods = collections.Counter(r["mods"] for r in own)
    artists = collections.Counter()
    sets = collections.Counter()
    mappers = collections.Counter()
    for r in own:
        acc[r["mode"]].append(accuracy(r["mode"], r))
        a, t = name_of(r)
        if a:
            artists[a] += 1
            sets[(a, t)] += 1
            b = by_md5.get(r["beatmap_hash"])
            if b and b.get("Creator"):
                mappers[b["Creator"]] += 1

    sets_lib = {(b["Artist"], b["Title"]) for b in beatmaps.values()}
    lib_modes = collections.Counter(b["mode"] for b in beatmaps.values())

    out = {
        "sources": per_source,
        "library": {
            "files": len(beatmaps),
            "sets": len(sets_lib),
            "artists": len({b["Artist"] for b in beatmaps.values() if b.get("Artist")}),
            "mappers": len({b["Creator"] for b in beatmaps.values() if b.get("Creator")}),
            "modes_by_difficulty": dict(lib_modes),
        },
        "replays": {
            "files": len(replays),
            "after_dedup": len(plays),
            "own": len(own),
            "own_including_calibration": len(own_all),
            "calibration_excluded": len(calibration),
            "guest": len(guest),
            "foreign": [
                {"player": r["player"], "when": when(r["unix_ms"]), "mode": r["mode"]}
                for r in foreign
            ],
            "dedup_removed": len(replays) - len(plays),
        },
        "own": {
            "date_range": [when(own[0]["unix_ms"]), when(own[-1]["unix_ms"])] if own else None,
            "modes": dict(by_mode),
            "plays_by_month": dict(sorted(by_month.items())),
            "plays_by_mode_by_month": {
                str(m): dict(sorted(v.items())) for m, v in by_mode_month.items()
            },
            "distinct_sets_played": len(sets),
            "accuracy_by_mode": {
                str(m): {
                    "n": len(v),
                    "median": percentile(v, 0.5),
                    "p25": percentile(v, 0.25),
                    "p75": percentile(v, 0.75),
                    "mean": round(sum(v) / len(v), 2),
                }
                for m, v in acc.items()
            },
            "mods_usage": {str(k): v for k, v in mods.most_common()},
            "top_artists": artists.most_common(20),
            "top_sets": [[list(k), v] for k, v in sets.most_common(20)],
            "top_mappers": mappers.most_common(15),
        },
    }

    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "merged.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    print("sources:", per_source)
    print("library files/sets:", len(beatmaps), len(sets_lib))
    print("replays:", len(replays), "->", len(plays), "(own", len(own), "guest", len(guest),
          "foreign", len(foreign), ")")
    print("date range:", out["own"]["date_range"])
    print("modes:", out["own"]["modes"])
    print("monthly:", out["own"]["plays_by_month"])


if __name__ == "__main__":
    main()
