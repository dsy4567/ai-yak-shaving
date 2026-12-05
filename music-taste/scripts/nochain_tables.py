#!/usr/bin/env python3
"""为四张含「播完率」的汇总表补「去链后」列。

复用 deep_skip.py 的时间轴、排序和概括函数，保证原始列与现有文档一致；
连切链定义也与 deep_skip §1.6 完全一致（连续 >=5 首 <10 秒，后接 >=30 秒或播完）。
"""
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import deep_skip as ds


def main():
    meta = ds.json.load(open(ds.OUT / "song_meta.json", encoding="utf-8"))
    seg = ds.load_segments()
    plays = ds.actions()
    timeline = ds.build_timeline(seg, plays)
    intros = ds.build_intros()

    seen = Counter()
    for _, t, a in timeline:
        sid = str(a.get("song_id") or "")
        if not sid:
            continue
        seen[sid] += 1
        a["_ord"] = seen[sid]
        a["_t"] = t
        a["_sid"] = sid

    # ---- chain membership (same rule as deep_skip) ----
    byrun = defaultdict(list)
    for _, _, a in timeline:
        if a.get("_sid"):
            byrun[a["run"]].append(a)
    chains = 0
    chain_plays = 0
    for run, arr in byrun.items():
        i = 0
        while i < len(arr):
            j = i
            while j < len(arr) and (arr[j]["sec"] is None or arr[j]["sec"] < 10):
                j += 1
            n = j - i
            if n >= 5 and j < len(arr):
                term = arr[j]
                if term.get("sec") is None or term["sec"] >= 30 or term.get("_finished"):
                    chains += 1
                    chain_plays += n
                    for k in range(i, j):
                        arr[k]["_chain"] = True
            i = max(j, i + 1)
    print(f"chains={chains} chain_plays={chain_plays}")

    def row(rows):
        raw = ds.summarize(rows)
        rest = [r for r in rows if not r.get("_chain")]
        no = ds.summarize(rest)
        return (raw["n"], raw["finish_pct"], no["n"], no["finish_pct"],
                raw["median_s"], no["median_s"],
                ds.pct(sum(1 for r in rows if r.get("_chain")), len(rows)))

    print("\n== ordinal ==")
    buckets = [("1", 1, 1), ("2", 2, 2), ("3-5", 3, 5), ("6-10", 6, 10),
               ("11-20", 11, 20), ("21-50", 21, 50), ("51+", 51, 10 ** 9)]
    for label, lo, hi in buckets:
        rows = [a for _, _, a in timeline if a.get("_sid") and lo <= a.get("_ord", 0) <= hi]
        print(label, row(rows))

    print("\n== intro ==")
    for _, _, a in timeline:
        sid = a.get("_sid")
        if sid and sid in intros:
            a["_intro"] = intros[sid]
    for label, lo, hi in [("0-4", 0, 4), ("5-9", 5, 9), ("10-14", 10, 14),
                          ("15-24", 15, 24), ("25-39", 25, 39), ("40+", 40, 10 ** 9)]:
        rows = [a for _, _, a in timeline if a.get("_intro") is not None and lo <= a["_intro"] <= hi]
        print(label, row(rows))

    print("\n== month ==")
    monthly = defaultdict(list)
    for _, t, a in timeline:
        if t is None or a.get("_sid") is None:
            continue
        monthly[t.strftime("%Y-%m")].append(a)
    for m in sorted(monthly):
        if len(monthly[m]) < 100:
            continue
        if m in ("2025-01", "2025-02", "2025-03", "2025-04", "2025-08",
                 "2025-10", "2025-11", "2025-12", "2026-02", "2026-05"):
            print(m, row(monthly[m]))

    print("\n== playlist (画像表) ==")
    groups = defaultdict(list)
    for _, _, a in timeline:
        if a.get("_sid") is None:
            continue
        groups[a.get("playlist") or "未知"].append(a)
    for name, rows in sorted(groups.items(), key=lambda kv: -len(kv[1]))[:10]:
        print(name, row(rows))

    print("\n== mode ==")
    for mode, pid in (("日推", -1), ("喜欢", -2), ("全部", 0), ("最喜欢", -3)):
        rows = [a for _, _, a in timeline if a.get("_sid") and a.get("pid") == pid]
        print(mode, row(rows))
    rows = [a for _, _, a in timeline if a.get("_sid") and a.get("pid") and a["pid"] > 0]
    print("歌单", row(rows))


if __name__ == "__main__":
    main()
