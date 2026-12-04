#!/usr/bin/env python3
"""分组统计 + 聚类 + 同曲多版本对比 + 往期项目横向对比
输出 data/groups.json
"""
import json
from pathlib import Path

import numpy as np
from sklearn.cluster import KMeans

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

KEYS = ["tempo", "rmsDbMean", "dynamicRangeDb", "centroidHz", "zcr",
        "lowRatio", "midRatio", "highRatio", "harmonicRatio", "onsetRatePerMin"]

# 按文本/发行线索手工分组（聚类只作旁证）
GROUPS = {
    "夏日/海/青春": ["海边城（Feat.洛天依）", "风来屿（Feat.洛天依）", "云底船（Feat.洛天依）",
                 "夏日烟火倒影（Feat.洛天依/乐正绫）", "夏花", "你的心愿", "到你身边",
                 "一日夏（Feat.洛天依）", "独自热闹（Feat.洛天依）", "梦折纸", "海蓝梦境",
                 "满分糖奶茶", "中之人海选会", "向光", "恒星风（Feat.乐正绫）"],
    "版本/混音": ["海边城（Piano ver.）", "到你身边 (VIP Remix)", "轻点，心会痛（electric ver.）"],
    "暗黑/宗教/病态": ["神孽（Feat.心华）", "未满足渴求 feat.洛天依", "人造心脏", "盗火（Feat.言和）"],
    "英文/EDM/翻唱": ["Running Out Of Time", "Stay Up", "Silence (feat. Geo Vocal)",
                  "COP- hello&bye,days"],
}
PAIRS = [("海边城（Feat.洛天依）", "海边城（Piano ver.）"), ("到你身边", "到你身边 (VIP Remix)")]


def stat(rs):
    return {k: round(float(np.mean([r[k] for r in rs])), 3) for k in KEYS}


def main():
    rows = json.loads((DATA / "acoustic.json").read_text("utf8"))
    by = {r["name"]: r for r in rows}

    print("== 手工分组均值 ==")
    print(f"{'组':<16}{'n':>3}{'BPM':>7}{'RMS':>7}{'动态':>6}{'质心':>7}{'ZCR':>7}{'低频':>6}{'高频':>6}{'谐波':>6}{'起音':>7}")
    out = {"groups": {}}
    for g, names in GROUPS.items():
        rs = [by[n] for n in names if n in by]
        m = stat(rs)
        out["groups"][g] = {"n": len(rs), **m, "songs": [r["name"] for r in rs]}
        print(f"{g:<16}{len(rs):>3}{m['tempo']:>7.1f}{m['rmsDbMean']:>7.1f}{m['dynamicRangeDb']:>6.1f}"
              f"{m['centroidHz']:>7.0f}{m['zcr']:>7.3f}{m['lowRatio']:>6.2f}{m['highRatio']:>6.2f}"
              f"{m['harmonicRatio']:>6.2f}{m['onsetRatePerMin']:>7.1f}")

    # 全量聚类（仅作旁证）
    feats = ["tempo", "rmsDbMean", "dynamicRangeDb", "centroidHz", "zcr", "lowRatio",
             "highRatio", "harmonicRatio", "onsetRatePerMin"]
    X = np.array([[r[k] for k in feats] for r in rows], dtype=float)
    Z = (X - X.mean(0)) / (X.std(0) + 1e-9)
    km = KMeans(n_clusters=3, n_init=20, random_state=0).fit(Z)
    print("\n== KMeans(k=3) 声学聚类 ==")
    out["clusters"] = []
    for c in range(3):
        members = [rows[i]["name"] for i in range(len(rows)) if km.labels_[i] == c]
        m = stat([rows[i] for i in range(len(rows)) if km.labels_[i] == c])
        out["clusters"].append({"cluster": c, "n": len(members), **m, "songs": members})
        print(f"C{c} n={len(members):>2} BPM {m['tempo']:.0f} RMS {m['rmsDbMean']:.1f} 质心 {m['centroidHz']:.0f} "
              f"低频 {m['lowRatio']:.2f} 高频 {m['highRatio']:.2f} | {', '.join(members)}")

    print("\n== 同曲多版本对比 ==")
    out["pairs"] = []
    for a, b in PAIRS:
        print(f"{a} vs {b}")
        for k in ["tempo", "rmsDbMean", "dynamicRangeDb", "centroidHz", "zcr",
                  "lowRatio", "midRatio", "highRatio", "harmonicRatio", "onsetRatePerMin"]:
            print(f"  {k:<18}{by[a][k]:>9}{by[b][k]:>9}")
        out["pairs"].append({"a": by[a], "b": by[b]})

    print("\n== 横向对比（各项目均值）==")
    peers = {
        "Atsuko枫音(26首)": DATA / "acoustic.json",
        "停電前夜": ROOT.parent / "停電前夜/data/acoustic.json",
        "夜踊Yoodori": ROOT.parent / "夜踊Yoodori/data/acoustic.json",
        "Soda纯白": ROOT.parent / "Soda纯白/data/acoustic.json",
        "闹闹丶": ROOT.parent / "闹闹丶/data/acoustic.json",
        "妄想症(专辑20首)": ROOT.parent / "妄想症Paranoia/data/acoustic.json",
    }
    out["peers"] = {}
    print(f"{'项目':<20}{'n':>3}{'BPM':>7}{'RMS':>7}{'动态':>6}{'质心':>7}{'ZCR':>7}{'低频':>6}{'谐波':>6}")
    for label, p in peers.items():
        if not p.exists():
            continue
        rs = json.loads(p.read_text("utf8"))
        m = stat(rs)
        out["peers"][label] = {"n": len(rs), **m}
        print(f"{label:<20}{len(rs):>3}{m['tempo']:>7.1f}{m['rmsDbMean']:>7.1f}{m['dynamicRangeDb']:>6.1f}"
              f"{m['centroidHz']:>7.0f}{m['zcr']:>7.3f}{m['lowRatio']:>6.2f}{m['harmonicRatio']:>6.2f}")

    (DATA / "groups.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")
    print("\n完成：data/groups.json")


if __name__ == "__main__":
    main()
