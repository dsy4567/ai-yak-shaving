#!/usr/bin/env python3
"""短时间凹分行为：识别同一谱面（同模式、同 Mods）在短时间内的连续重试。

用法: python3 tools/analyze_grind.py [pc_raw] [phone_raw] [输出目录]
输出: data/stats/grind.json
口径: 本人回放，剔除 Guest / 校准谱 / 退化谱；簇=相邻两局间隔 ≤10 分钟的同一谱面+模式+Mods。
"""
import collections
import datetime
import json
import os
import re
import sys

OWNER = "dsy4567"
CALIBRATION_RE = re.compile(r"offset\s*(test|wizard)|latency\s*test", re.I)
GAP_MIN = 10
SESSION_GAP_MIN = 20


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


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


def when(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.UTC).strftime("%Y-%m-%d %H:%M")


def month_of(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.UTC).strftime("%Y-%m")


def build_clusters(plays, gap_min):
    clusters, cur = [], []
    for r, b in plays:
        key = (r["beatmap_hash"], r["mode"], r["mods"])
        if cur and cur[-1][2] == key and (r["unix_ms"] - cur[-1][0]["unix_ms"]) / 60000.0 <= gap_min:
            cur.append((r, b, key))
        else:
            if len(cur) > 1:
                clusters.append(cur)
            cur = [(r, b, key)]
    if len(cur) > 1:
        clusters.append(cur)
    return clusters


def summarize(clusters):
    sizes = collections.Counter(len(c) for c in clusters)
    return {
        "clusters": len(clusters),
        "plays": sum(len(c) for c in clusters),
        "size_dist": dict(sorted(sizes.items())),
        "groups>=3": sum(1 for c in clusters if len(c) >= 3),
        "groups>=5": sum(1 for c in clusters if len(c) >= 5),
        "max_attempts": max((len(c) for c in clusters), default=0),
    }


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

    own = []
    for r in replays.values():
        if r["player"] != OWNER:
            continue
        b = by_md5.get(r["beatmap_hash"])
        if not b or CALIBRATION_RE.search(b.get("Title") or ""):
            continue
        if b.get("objects", 0) < 10 or b.get("duration_ms", 0) < 10000:
            continue
        own.append((r, b))
    own.sort(key=lambda x: x[0]["unix_ms"])

    clusters = build_clusters(own, GAP_MIN)

    # 敏感度：不同间隔阈值下有多少重试
    sensitivity = {}
    for gap in (5, 10, 15, 30):
        cs = build_clusters(own, gap)
        sensitivity["%dmin" % gap] = summarize(cs)

    # 簇内指标
    records = []
    for c in clusters:
        r0, b0, _ = c[0]
        scores = [x[0]["score"] for x in c]
        accs = [accuracy(x[0]) for x in c]
        best_score = max(scores)
        best_idx = scores.index(best_score)
        first_score = scores[0]
        span_min = round((c[-1][0]["unix_ms"] - r0["unix_ms"]) / 60000.0, 1)
        gaps = [round((c[i][0]["unix_ms"] - c[i - 1][0]["unix_ms"]) / 60000.0, 1)
                for i in range(1, len(c))]
        records.append({
            "when": when(r0["unix_ms"]),
            "month": month_of(r0["unix_ms"]),
            "mode": r0["mode"],
            "mods": r0["mods"],
            "attempts": len(c),
            "span_min": span_min,
            "gap_median": pct(gaps, 0.5),
            "artist": b0.get("Artist"),
            "title": b0.get("Title"),
            "version": b0.get("Version"),
            "first_score": first_score,
            "best_score": best_score,
            "last_score": scores[-1],
            "gain_pct": round(100.0 * (best_score - first_score) / first_score, 2) if first_score else None,
            "first_acc": accs[0],
            "best_acc": max(a for a in accs if a is not None) if any(a is not None for a in accs) else None,
            "last_acc": accs[-1],
            "acc_gain": round(max(a for a in accs if a is not None) - accs[0], 2)
                        if accs[0] is not None and any(a is not None for a in accs) else None,
            "best_index": best_idx,
            "best_is_final": best_idx == len(c) - 1,
        })

    gains = [x["gain_pct"] for x in records if x["gain_pct"] is not None]
    acc_gains = [x["acc_gain"] for x in records if x["acc_gain"] is not None]
    best_pos = [x["best_index"] / (x["attempts"] - 1) for x in records]
    best_final = sum(1 for x in records if x["best_is_final"])

    # 递减收益：3 局以上簇里，第 1→2 局与第 2→最佳各贡献多少
    first_step, later_step = [], []
    for c in clusters:
        if len(c) < 3:
            continue
        scores = [x[0]["score"] for x in c]
        best = max(scores)
        if not scores[0] or not scores[1]:
            continue
        first_step.append(100.0 * (scores[1] - scores[0]) / scores[0])
        later_step.append(100.0 * (best - scores[1]) / scores[1])

    def group_stats(rows):
        g = [x["gain_pct"] for x in rows if x["gain_pct"] is not None]
        return {
            "clusters": len(rows),
            "plays": sum(x["attempts"] for x in rows),
            "median_gain_pct": pct(g, 0.5),
            "positive_gain": sum(1 for v in g if v > 0),
            "best_is_final": sum(1 for x in rows if x["best_is_final"]),
            "median_attempts": pct([x["attempts"] for x in rows], 0.5),
            "median_span_min": pct([x["span_min"] for x in rows], 0.5),
        }

    by_mode = {}
    for mode in (0, 3):
        by_mode[str(mode)] = group_stats([x for x in records if x["mode"] == mode])
    by_mode["mania_4k"] = group_stats([x for x in records if x["mode"] == 3 and x["mods"] & 32768])

    mode_plays = collections.Counter(str(r["mode"]) for r, b in own)
    four_k_plays = sum(1 for r, b in own if r["mode"] == 3 and r["mods"] & 32768)

    def in_group(x, key):
        if key == "mania_4k":
            return x["mode"] == 3 and bool(x["mods"] & 32768)
        return str(x["mode"]) == key

    for key, total in (("0", mode_plays["0"]), ("3", mode_plays["3"]), ("mania_4k", four_k_plays)):
        stats = by_mode[key]
        stats["mode_plays"] = total
        stats["play_share"] = round(100.0 * stats["plays"] / total, 1)
        grind_plays = sum(x["attempts"] for x in records if x["attempts"] >= 3 and in_group(x, key))
        stats["grind_play_share"] = round(100.0 * grind_plays / total, 1)

    # 月度：簇内游玩占比与"3 局以上"占比
    month_total = collections.Counter(month_of(r["unix_ms"]) for r, b in own)
    month_cluster = collections.Counter()
    month_grind = collections.Counter()
    for c in clusters:
        m = month_of(c[0][0]["unix_ms"])
        month_cluster[m] += len(c)
        if len(c) >= 3:
            month_grind[m] += len(c)
    monthly = {}
    for m in sorted(month_total):
        monthly[m] = {
            "plays": month_total[m],
            "cluster_plays": month_cluster.get(m, 0),
            "cluster_share": round(100.0 * month_cluster.get(m, 0) / month_total[m], 1),
            "grind_plays": month_grind.get(m, 0),
            "grind_share": round(100.0 * month_grind.get(m, 0) / month_total[m], 1),
        }

    # 被凹得最多的谱面
    maps = collections.defaultdict(lambda: {"clusters": 0, "plays": 0, "max_attempts": 0})
    for x in records:
        k = (x["artist"], x["title"], x["version"], x["mode"], x["mods"])
        maps[k]["clusters"] += 1
        maps[k]["plays"] += x["attempts"]
        maps[k]["max_attempts"] = max(maps[k]["max_attempts"], x["attempts"])
    top_maps = [
        {"artist": k[0], "title": k[1], "version": k[2], "mode": k[3], "mods": k[4], **v}
        for k, v in sorted(maps.items(), key=lambda kv: (-kv[1]["plays"], -kv[1]["max_attempts"]))[:15]
    ]

    # 单次最长凹分（按局数，再按时长）
    top_clusters = sorted(records, key=lambda x: (-x["attempts"], -x["span_min"]))[:12]

    # 会话：任意两局间隔 ≤20 分钟
    sessions, cur = [], []
    for r, b in own:
        if cur and (r["unix_ms"] - cur[-1][0]["unix_ms"]) / 60000.0 <= SESSION_GAP_MIN:
            cur.append((r, b))
        else:
            if len(cur) > 1:
                sessions.append(cur)
            cur = [(r, b)]
    if len(cur) > 1:
        sessions.append(cur)
    session_minutes = [round((s[-1][0]["unix_ms"] - s[0][0]["unix_ms"]) / 60000.0, 1) for s in sessions]

    out = {
        "definition": {
            "cluster_gap_min": GAP_MIN,
            "cluster_key": "beatmap_hash + mode + mods",
            "min_attempts": 2,
            "grind_attempts": 3,
            "session_gap_min": SESSION_GAP_MIN,
        },
        "coverage": {
            "own_plays": len(own),
            "clustered_plays": sum(len(c) for c in clusters),
            "clustered_share": round(100.0 * sum(len(c) for c in clusters) / len(own), 1),
            "clusters": len(records),
            "retry_clusters": sum(1 for x in records if x["attempts"] == 2),
            "grind_clusters": sum(1 for x in records if x["attempts"] >= 3),
        },
        "sensitivity": sensitivity,
        "size_dist": dict(sorted(collections.Counter(x["attempts"] for x in records).items())),
        "improvement": {
            "clusters_with_gain": sum(1 for v in gains if v > 0),
            "no_gain": sum(1 for v in gains if v <= 0),
            "best_is_first": sum(1 for x in records if x["best_index"] == 0),
            "final_below_first": sum(1 for x in records if x["last_score"] < x["first_score"]),
            "median_gain_pct": pct(gains, 0.5),
            "p25_gain_pct": pct(gains, 0.25),
            "p75_gain_pct": pct(gains, 0.75),
            "median_acc_gain": pct(acc_gains, 0.5),
            "best_is_final": best_final,
            "best_is_final_pct": round(100.0 * best_final / len(records), 1),
            "median_best_position": round(pct(best_pos, 0.5) * 100, 1),
            "continued_after_best": len(records) - best_final,
            "first_step_gain_median": pct(first_step, 0.5),
            "later_step_gain_median": pct(later_step, 0.5),
        },
        "by_mode": by_mode,
        "timing": {
            "median_span_min": pct([x["span_min"] for x in records], 0.5),
            "p75_span_min": pct([x["span_min"] for x in records], 0.75),
            "median_gap_min": pct([x["gap_median"] for x in records], 0.5),
            "max_attempts": max(x["attempts"] for x in records),
        },
        "sessions": {
            "count": len(sessions),
            "median_plays": pct([len(s) for s in sessions], 0.5),
            "p90_plays": pct([len(s) for s in sessions], 0.9),
            "max_plays": max((len(s) for s in sessions), default=0),
            "median_minutes": pct(session_minutes, 0.5),
            "max_minutes": max(session_minutes, default=0),
        },
        "monthly": monthly,
        "top_maps": top_maps,
        "top_clusters": top_clusters,
    }

    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "grind.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    print(json.dumps(out["coverage"], ensure_ascii=False, indent=1))
    print("size_dist", out["size_dist"])
    print("improvement", json.dumps(out["improvement"], ensure_ascii=False))
    print("timing", out["timing"])
    print("by_mode", json.dumps(out["by_mode"], ensure_ascii=False, indent=1))
    print("sessions", out["sessions"])
    print("sensitivity", json.dumps(out["sensitivity"], ensure_ascii=False))


if __name__ == "__main__":
    main()
