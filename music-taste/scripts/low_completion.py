#!/usr/bin/env python3
"""低完播率成因核验：入口、翻歌单、后台、随机算法。

只读 actions.jsonl（有编号的 85,695 次播放），输出：
  A. 各入口的秒切/播完/连切链占比
  B. 去掉连切链后的播完率（同一入口内的"真听"）
  C. 连切链的长度/耗时/占比
  D. 全部模式按"曲库熟悉度/是否在当前歌单里"拆分
  E. 播完一首后，下一首多快被切

连切链定义：同一 run 内连续 >=5 首 listened_sec < 10，且后面跟一首"非秒切"的歌
（>=30 秒或已播完；与听歌行为深挖 §1.6 的 2,667 条同口径）。
播完定义：该次播放与下一次播放之间出现 track_finished（一次播放最多算一次）。
"""
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"


def load():
    plays, fins = [], defaultdict(list)
    for line in open(OUT / "actions.jsonl", encoding="utf-8"):
        a = json.loads(line)
        if a["action"] == "play_track":
            plays.append(a)
        elif a["action"] == "track_finished":
            fins[a["run"]].append(a["t_ms"])
    by_run = defaultdict(list)
    for a in plays:
        by_run[a["run"]].append(a)
    for run, arr in by_run.items():
        arr.sort(key=lambda x: x["t_ms"])
        fs = sorted(fins.get(run, []))
        for i, a in enumerate(arr):
            nxt = arr[i + 1]["t_ms"] if i + 1 < len(arr) else 10**12
            a["_fin"] = any(a["t_ms"] < f < nxt for f in fs)
    return plays, by_run


def short(a):
    return a.get("listened_sec") is None or a["listened_sec"] < 10


def terminator(a):
    return (a.get("listened_sec") is None or a["listened_sec"] >= 30
            or bool(a.get("_fin")))


def mode(a):
    pid = a.get("pid")
    return {0: "全部/自定义", -1: "日推", -2: "喜欢", -3: "最喜欢"}.get(
        pid, "歌单" if pid and pid > 0 else "其他")


def pct(x, n):
    return round(100.0 * x / n, 1) if n else None


def main():
    plays, by_run = load()
    base = [a for a in plays if a.get("song_id")]
    print("可统计播放（有编号）:", len(base), " 全部播放:", len(plays))

    # chains
    in_chain = set()
    for run, arr in by_run.items():
        arr = [a for a in arr if a.get("song_id")]
        i = 0
        while i < len(arr):
            j = i
            while j < len(arr) and short(arr[j]):
                j += 1
            if j - i >= 5 and j < len(arr) and terminator(arr[j]):
                for k in range(i, j):
                    in_chain.add(id(arr[k]))
            i = max(j, i + 1)

    # A/B: by mode
    g = defaultdict(list)
    for a in base:
        g[mode(a)].append(a)
    print("\n入口 | 播放 | 秒切% | 播完% | 链内占比% | 去链后播完% | 去链后中位秒")
    for m, rows in sorted(g.items(), key=lambda kv: -len(kv[1])):
        rest = [a for a in rows if id(a) not in in_chain]
        secs = [a["listened_sec"] for a in rest if a.get("listened_sec") is not None]
        print(m, len(rows),
              pct(sum(1 for a in rows if short(a)), len(rows)),
              pct(sum(1 for a in rows if a["_fin"]), len(rows)),
              pct(sum(1 for a in rows if id(a) in in_chain), len(rows)),
              pct(sum(1 for a in rest if a["_fin"]), len(rest)),
              statistics.median(secs) if secs else None)

    fin = sum(1 for a in base if a["_fin"])
    rest = [a for a in base if id(a) not in in_chain]
    print("\n全库: 播完 %d/%d = %s%%; 链内 %d (%s%%); 去链后 %d/%d = %s%%" % (
        fin, len(base), pct(fin, len(base)), len(in_chain),
        pct(len(in_chain), len(base)), sum(1 for a in rest if a["_fin"]),
        len(rest), pct(sum(1 for a in rest if a["_fin"]), len(rest))))

    # C: chain stats
    chains = []
    for run, arr in by_run.items():
        arr = [a for a in arr if a.get("song_id")]
        i = 0
        while i < len(arr):
            j = i
            while j < len(arr) and short(arr[j]):
                j += 1
            if j - i >= 5 and j < len(arr) and terminator(arr[j]):
                dur = (arr[j]["t_ms"] - arr[i]["t_ms"]) / 1000.0
                if 0 < dur < 3600:
                    chains.append((j - i, dur))
            i = max(j, i + 1)
    print("\n连切链: 条数", len(chains),
          "中位长度", statistics.median([c[0] for c in chains]),
          "中位耗时", round(statistics.median([c[1] for c in chains]), 1), "秒",
          "总耗时", round(sum(c[1] for c in chains) / 3600, 1), "小时")
    for k in (10, 20, 50):
        sub = [c for c in chains if c[0] >= k]
        print("  >=%d 首: %d 条, 中位耗时 %s 秒" % (
            k, len(sub), round(statistics.median([c[1] for c in sub]), 1) if sub else None))

    # D: 全部 mode composition
    meta = json.load(open(OUT / "song_meta.json", encoding="utf-8"))
    curated = set()
    for fn in ("playlist-7968016922", "playlist-8219428260", "playlist-12868634170"):
        d = json.load(open(ROOT / "raw" / (fn + ".json"), encoding="utf-8"))
        curated.update(str(s["id"]) for s in d["songs"])
    rows = g["全部/自定义"]
    print("\n全部模式 n=%d；当前歌单/喜欢内 %d 首" % (len(rows), len(curated)))
    for label, cond in (("在当前列表", lambda a: str(a["song_id"]) in curated),
                        ("不在", lambda a: str(a["song_id"]) not in curated)):
        sub = [a for a in rows if cond(a)]
        secs = [a["listened_sec"] for a in sub if a.get("listened_sec") is not None]
        print(" ", label, "播放", len(sub), pct(len(sub), len(rows)),
              "秒切", pct(sum(1 for a in sub if short(a)), len(sub)),
              "播完", pct(sum(1 for a in sub if a["_fin"]), len(sub)),
              "中位秒", statistics.median(secs) if secs else None)
    life = Counter(str(a["song_id"]) for a in base)
    for label, lo, hi in (("1", 1, 1), ("2-5", 2, 5), ("6-20", 6, 20),
                          ("21-50", 21, 50), ("51+", 51, 10**9)):
        sub = [a for a in rows if lo <= life[str(a["song_id"])] <= hi]
        secs = [a["listened_sec"] for a in sub if a.get("listened_sec") is not None]
        print("  听过的第", label, "次: 播放", len(sub),
              "秒切", pct(sum(1 for a in sub if short(a)), len(sub)),
              "播完", pct(sum(1 for a in sub if a["_fin"]), len(sub)),
              "中位秒", statistics.median(secs) if secs else None)

    # E: P(next short | prev finished), and gap distribution
    print("\n播完一首后，下一首 10 秒内被切的比例：")
    for m in ("歌单", "喜欢", "日推", "全部/自定义"):
        br = defaultdict(list)
        for a in g[m]:
            br[a["run"]].append(a)
        n = k = 0
        for run, arr in br.items():
            arr.sort(key=lambda x: x["t_ms"])
            for i in range(len(arr) - 1):
                if arr[i]["_fin"]:
                    n += 1
                    k += short(arr[i + 1])
        print(" ", m, "%d/%d = %s%%" % (k, n, pct(k, n)))

    # 间隔按「这次播放 -> 同 run 的下一次播放」算，不管下一次是哪个入口
    print("\n相邻两次播放的间隔：")
    gaps_by_mode = defaultdict(list)
    for run, arr in by_run.items():
        for i in range(len(arr) - 1):
            gg = (arr[i + 1]["t_ms"] - arr[i]["t_ms"]) / 1000.0
            if 0 <= gg < 60:
                gaps_by_mode[mode(arr[i])].append(gg)
    for m in ("歌单", "喜欢", "日推", "全部/自定义"):
        gaps = sorted(gaps_by_mode[m])
        print(" ", m, "中位 %.2fs" % statistics.median(gaps),
              "<0.5s %s%%" % pct(sum(1 for x in gaps if x < 0.5), len(gaps)),
              "<2s %s%%" % pct(sum(1 for x in gaps if x < 2), len(gaps)))

    # search vs skips
    causes = Counter(a.get("cause") for a in plays)
    search = sum(1 for line in open(OUT / "actions.jsonl", encoding="utf-8")
                 if json.loads(line)["action"] == "search")
    manual = causes["skip"] + causes["rapid_skip"]
    print("\n搜索 %d 次；手动切歌 %d 次（skip %d + rapid %d）" % (
        search, manual, causes["skip"], causes["rapid_skip"]))


if __name__ == "__main__":
    main()
