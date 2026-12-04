#!/usr/bin/env python3
"""打印 acoustic.json 的表格视图（终端复盘用）"""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
a = json.loads((DATA / "acoustic.json").read_text("utf8"))
hdr = ("#", "曲名", "BPM", "libBPM", "起音/m", "RMS", "动态", "质心", "ZCR",
       "低频", "中频", "高频", "谐波", "起音std", "调性")
print("{:>2} {:<26}{:>7}{:>7}{:>7}{:>7}{:>6}{:>7}{:>7}{:>6}{:>6}{:>6}{:>6}{:>7}  {}".format(*hdr))
for x in a:
    print("{:>2} {:<26}{:>7.1f}{:>7.1f}{:>7.1f}{:>7.1f}{:>6.1f}{:>7.0f}{:>7.3f}"
          "{:>6.2f}{:>6.2f}{:>6.2f}{:>6.2f}{:>7.2f}  {} ({:.2f})".format(
              x["index"], x["name"][:24], x["tempo"], x.get("tempoLibrosa", 0),
              x["onsetRatePerMin"], x["rmsDbMean"], x["dynamicRangeDb"], x["centroidHz"],
              x["zcr"], x["lowRatio"], x["midRatio"], x["highRatio"],
              x["harmonicRatio"], x["onsetIntervalStd"], x["key"], x["keyCorr"]))
print()
print("平均：BPM {:.1f} | RMS {:.1f}dB | 动态 {:.1f}dB | 质心 {:.0f}Hz | ZCR {:.3f} | 低频 {:.2f}".format(
    sum(x["tempo"] for x in a) / len(a), sum(x["rmsDbMean"] for x in a) / len(a),
    sum(x["dynamicRangeDb"] for x in a) / len(a), sum(x["centroidHz"] for x in a) / len(a),
    sum(x["zcr"] for x in a) / len(a), sum(x["lowRatio"] for x in a) / len(a)))
slow = [x for x in a if x["tempo"] < 150]
fast = [x for x in a if x["tempo"] >= 150]
print("慢歌(<150) {} 首，BPM {}".format(len(slow), sorted(round(x["tempo"]) for x in slow)))
print("快歌(>=150) {} 首，BPM {}".format(len(fast), sorted(round(x["tempo"]) for x in fast)))
