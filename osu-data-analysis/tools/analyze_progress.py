#!/usr/bin/env python3
"""练习曲线：按月份/模式统计游玩量、准确率、谱面密度与 Mods 使用。

用法: python3 tools/analyze_progress.py [pc_raw] [phone_raw] [输出目录]
输出: data/stats/progress.json
口径: 只统计本人（dsy4567）回放，剔除音频延迟校准谱面；密度=物件数/时长(秒)，仅作难度代理。
"""
import collections
import datetime
import json
import os
import re
import sys

OWNER = "dsy4567"
CALIBRATION_RE = re.compile(r"offset\s*(test|wizard)|latency\s*test", re.I)
MOD_BITS = [
    (1, "NF"), (2, "EZ"), (4, "TD"), (8, "HD"), (16, "HR"), (32, "SD"),
    (64, "DT"), (128, "RX"), (256, "HT"), (512, "NC"), (1024, "FL"),
    (2048, "AT"), (4096, "SO"), (8192, "AP"), (16384, "PF"), (32768, "4K"),
    (65536, "5K"), (131072, "6K"), (262144, "7K"), (524288, "8K"),
]


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def mods_of(m):
    return {name for bit, name in MOD_BITS if m & bit}


def accuracy(r):
    if r["mode"] == 3:
        total = r["n300"] + r["geki"] + r["katu"] + r["n100"] + r["n50"] + r["miss"]
        got = 300 * (r["n300"] + r["geki"]) + 200 * r["katu"] + 100 * r["n100"] + 50 * r["n50"]
    else:
        total = r["n300"] + r["n100"] + r["n50"] + r["miss"]
        got = 300 * r["n300"] + 100 * r["n100"] + 50 * r["n50"]
    return round(100.0 * got / (300 * total), 2) if total else None


def pct(values, p):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    k = (len(values) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return round(values[lo] + (values[hi] - values[lo]) * (k - lo), 2)


def month_of(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.UTC).strftime("%Y-%m")


def when(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.UTC).strftime("%Y-%m-%d %H:%M")


def main():
    raws = sys.argv[1:3] if len(sys.argv) > 2 else ["data/raw/pc", "data/raw/phone"]
    out_dir = sys.argv[3] if len(sys.argv) > 3 else "data/stats"

    beatmaps = {}
    for d in raws:
        for b in load_jsonl(os.path.join(d, "beatmaps.jsonl")):
            beatmaps.setdefault(b["sha256"], b)
    by_md5 = {}
    for b in beatmaps.values():
        by_md5.setdefault(b["md5"], b)
    replays = {}
    for d in raws:
        for r in load_jsonl(os.path.join(d, "replays.jsonl")):
            replays.setdefault(r["replay_hash"], r)

    own, calibration, unmatched, degenerate = [], 0, 0, 0
    for r in replays.values():
        if r["player"] != OWNER:
            continue
        b = by_md5.get(r["beatmap_hash"])
        if not b:
            unmatched += 1
            continue
        if CALIBRATION_RE.search(b.get("Title") or ""):
            calibration += 1
            continue
        # 退化谱面：物件数/时长异常（如 1 物件 2 秒的损坏谱），会让密度与准确率失真
        if b.get("objects", 0) < 10 or b.get("duration_ms", 0) < 10000:
            degenerate += 1
            continue
        r = dict(r)
        r["acc"] = accuracy(r)
        r["nps"] = round(b["objects"] / (b["duration_ms"] / 1000.0), 2)
        r["native"] = str(b.get("mode")) == str(r["mode"])
        own.append((r, b))
    own.sort(key=lambda x: x[0]["unix_ms"])

    months = collections.defaultdict(list)
    for r, b in own:
        months[month_of(r["unix_ms"])].append((r, b))

    monthly = {}
    for m in sorted(months):
        rows = months[m]
        by_mode = collections.Counter(str(r["mode"]) for r, b in rows)
        acc = {str(mode): pct([r["acc"] for r, b in rows if str(r["mode"]) == str(mode)], 0.5)
               for mode in (0, 1, 2, 3)}
        nps = {str(mode): pct([r["nps"] for r, b in rows if str(r["mode"]) == str(mode)], 0.5)
               for mode in (0, 3)}
        mods = collections.Counter()
        for r, b in rows:
            for x in mods_of(r["mods"]):
                if x in {"TD", "4K", "7K", "HR", "DT", "NC", "HD", "EZ", "NF", "FL"}:
                    mods["DT" if x == "NC" else x] += 1
        monthly[m] = {
            "plays": len(rows),
            "minutes": round(sum(b["duration_ms"] for r, b in rows) / 60000.0, 1),
            "modes": dict(by_mode),
            "acc_median": acc,
            "nps_median": nps,
            "mods": dict(mods),
            "mania_native": sum(1 for r, b in rows if r["mode"] == 3 and r["native"]),
            "mania_convert": sum(1 for r, b in rows if r["mode"] == 3 and not r["native"]),
        }

    total_minutes = sum(b["duration_ms"] for r, b in own) / 60000.0
    mania = [(r, b) for r, b in own if r["mode"] == 3]
    std = [(r, b) for r, b in own if r["mode"] == 0]

    def first(rows, pred):
        for r, b in rows:
            if pred(r, b):
                return {"when": when(r["unix_ms"]), "artist": b.get("Artist"),
                        "title": b.get("Title"), "version": b.get("Version")}
        return None

    # 难度代理：只取时长 >=30s、物件 >=100 的谱面，避免短谱/低密度样本干扰
    solid = [(r, b) for r, b in own if b.get("duration_ms", 0) >= 30000 and b.get("objects", 0) >= 100]
    top_nps = sorted(solid, key=lambda x: -x[0]["nps"])[:5]
    top_acc_mania = sorted([x for x in mania if x[0]["acc"] is not None and x[1].get("objects", 0) >= 200],
                           key=lambda x: -x[0]["acc"])[:5]

    # 4K 准确率随月份变化（mania）
    mania_4k = [(r, b) for r, b in mania if r["mods"] & 32768]
    monthly_4k = {}
    for m in sorted({month_of(r["unix_ms"]) for r, b in mania_4k}):
        rows = [(r, b) for r, b in mania_4k if month_of(r["unix_ms"]) == m]
        monthly_4k[m] = {"plays": len(rows), "acc_median": pct([r["acc"] for r, b in rows], 0.5)}

    out = {
        "own_plays": len(own),
        "excluded": {"calibration": calibration, "degenerate": degenerate, "unmatched": unmatched},
        "date_range": [when(own[0][0]["unix_ms"]), when(own[-1][0]["unix_ms"])],
        "total_minutes": round(total_minutes, 1),
        "total_hours": round(total_minutes / 60.0, 1),
        "monthly": monthly,
        "mania_4k_monthly": monthly_4k,
        "summary": {
            "std": {"plays": len(std), "acc_median": pct([r["acc"] for r, b in std], 0.5),
                    "nps_median": pct([r["nps"] for r, b in std], 0.5),
                    "nps_p90": pct([r["nps"] for r, b in std], 0.9)},
            "mania": {"plays": len(mania), "acc_median": pct([r["acc"] for r, b in mania], 0.5),
                      "nps_median": pct([r["nps"] for r, b in mania], 0.5),
                      "nps_p90": pct([r["nps"] for r, b in mania], 0.9),
                      "4k": len(mania_4k),
                      "native": sum(1 for r, b in mania if r["native"]),
                      "convert": sum(1 for r, b in mania if not r["native"])},
        },
        "milestones": {
            "first_play": first(own, lambda r, b: True),
            "first_mania": first(own, lambda r, b: r["mode"] == 3),
            "first_mania_4k": first(own, lambda r, b: r["mode"] == 3 and r["mods"] & 32768),
            "first_mania_native": first(own, lambda r, b: r["mode"] == 3 and r["native"]),
        },
        "top_density": [
            {"when": when(r["unix_ms"]), "nps": r["nps"], "mode": r["mode"],
             "artist": b.get("Artist"), "title": b.get("Title"), "version": b.get("Version")}
            for r, b in top_nps
        ],
        "top_acc_mania": [
            {"when": when(r["unix_ms"]), "acc": r["acc"], "mods": sorted(mods_of(r["mods"])),
             "artist": b.get("Artist"), "title": b.get("Title"), "version": b.get("Version")}
            for r, b in top_acc_mania
        ],
    }

    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "progress.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    print("plays", len(own), "hours", out["total_hours"], "range", out["date_range"])
    print("std", out["summary"]["std"])
    print("mania", out["summary"]["mania"])
    for m, v in monthly.items():
        print(m, v["plays"], v["modes"], "acc0", v["acc_median"]["0"], "acc3", v["acc_median"]["3"],
              "nps0", v["nps_median"]["0"], "nps3", v["nps_median"]["3"])
    print("milestones", json.dumps(out["milestones"], ensure_ascii=False))


if __name__ == "__main__":
    main()
