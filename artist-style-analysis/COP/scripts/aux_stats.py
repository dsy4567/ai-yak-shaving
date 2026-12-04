#!/usr/bin/env python3
"""COP 报告的辅助统计：时间线、分组均值、重复曲目对比、拍数自检"""
import json
from pathlib import Path
import datetime as dt

DATA = Path(__file__).resolve().parent.parent / "data"
songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
ac = {x["id"]: x for x in json.loads((DATA / "acoustic.json").read_text("utf8"))}

print("== 时间线（按发行时间）==")
rows = []
for s in songs:
    ts = s.get("publishTime") or 0
    year = dt.datetime.utcfromtimestamp(ts / 1000).year if ts else "?"
    x = ac[s["id"]]
    rows.append((year, ts, s["index"], s["name"], x["tempo"], x["durationSec"], x["rmsDbMean"], x["centroidHz"], x["key"]))
for r in sorted(rows, key=lambda r: (str(r[0]), r[1])):
    print("{:<5} {:>2} {:<28}{:>6.0f}BPM {:>5.0f}s RMS{:>6.1f} 质心{:>5.0f} {}".format(
        r[0], r[2], r[3][:26], r[4], r[5], r[6], r[7], r[8]))

print("\n== 年度分组 ==")
by = {}
for r in rows:
    by.setdefault(r[0], []).append(r)
for y in sorted(by, key=str):
    g = by[y]
    print("{:<5} n={} BPM均值 {:>5.1f} | 时长均值 {:>5.0f}s | RMS均值 {:>5.1f} | 质心均值 {:>4.0f}Hz".format(
        y, len(g), sum(x[4] for x in g) / len(g), sum(x[5] for x in g) / len(g),
        sum(x[6] for x in g) / len(g), sum(x[7] for x in g) / len(g)))

print("\n== 快/慢两组对比 ==")
for label, sel in (("慢 (<150)", [r for r in rows if r[4] < 150]), ("快 (>=150)", [r for r in rows if r[4] >= 150])):
    ids = [s["id"] for s in songs if (ac[s["id"]]["tempo"] < 150) == (label.startswith("慢"))]
    g = [ac[i] for i in ids]
    print("{} n={} | 质心 {:.0f}Hz | ZCR {:.3f} | 低频 {:.2f} | 动态 {:.1f}dB | RMS {:.1f}dB | 起音/m {:.0f} | 谐波 {:.2f}".format(
        label, len(g), sum(x["centroidHz"] for x in g) / len(g), sum(x["zcr"] for x in g) / len(g),
        sum(x["lowRatio"] for x in g) / len(g), sum(x["dynamicRangeDb"] for x in g) / len(g),
        sum(x["rmsDbMean"] for x in g) / len(g), sum(x["onsetRatePerMin"] for x in g) / len(g),
        sum(x["harmonicRatio"] for x in g) / len(g)))

print("\n== 世末歌者三版对比 ==")
for s in songs:
    if "世末歌者" in s["name"]:
        x = ac[s["id"]]
        print("{:>2} {:<22} {:>5.0f}BPM {:>4.0f}s RMS {:>5.1f} 动态{:>5.1f} 质心{:>5.0f} ZCR {:.3f} 低频{:.2f} 高频{:.2f} {}".format(
            s["index"], s["name"], x["tempo"], x["durationSec"], x["rmsDbMean"], x["dynamicRangeDb"],
            x["centroidHz"], x["zcr"], x["lowRatio"], x["highRatio"], x["key"]))

print("\n== 拍数自检（时长×BPM/60 应接近整数拍/整小节）==")
for s in songs:
    x = ac[s["id"]]
    beats = x["durationSec"] * x["tempo"] / 60
    print("{:>2} {:<28}{:>6.0f}s {:>6.1f}拍 /4 = {:>6.2f} 小节".format(
        s["index"], s["name"][:26], x["durationSec"], beats, beats / 4))
