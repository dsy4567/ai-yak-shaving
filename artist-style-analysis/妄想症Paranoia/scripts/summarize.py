#!/usr/bin/env python3
"""分组统计：主线时序 / 板块均值 / 与其他歌手项目横向对比
输出控制台表格 + data/summary.json
"""
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# 剧情顺序（专辑内可用的主线曲目）
MAINLINE = ["零重祈愿", "泠重乞愿", "一重加害", "三重爱恋", "四重罪孽", "五重空洞",
            "六重不忠", "七重痼病", "八重回归", "八重回归·伪", "九重现实", "十重告别"]
GROUPS = {
    "主线": MAINLINE,
    "番外/变奏": ["三重恋爱", "自攻自受"],
    "总集/串烧": ["妄想PARANOIA", "妄想Reality"],
    "游戏曲(真人)": ["微观戏剧", "世界沉睡童话", "绝世丑角"],
    "器乐序曲": ["NOVA"],
}
KEYS = ["tempo", "rmsDbMean", "dynamicRangeDb", "centroidHz", "zcr",
        "lowRatio", "midRatio", "highRatio", "harmonicRatio", "onsetRatePerMin"]


def main():
    rows = json.loads((DATA / "acoustic.json").read_text("utf8"))
    by = {r["name"]: r for r in rows}

    print("== 主线时序（剧情顺序）==")
    print(f"{'曲名':<10}{'BPM':>7}{'RMS':>7}{'动态':>6}{'质心':>7}{'ZCR':>7}{'低频':>6}{'谐波':>6}{'调'}")
    for n in MAINLINE:
        r = by[n]
        print(f"{n:<10}{r['tempo']:>7.1f}{r['rmsDbMean']:>7.1f}{r['dynamicRangeDb']:>6.1f}"
              f"{r['centroidHz']:>7.0f}{r['zcr']:>7.3f}{r['lowRatio']:>6.2f}"
              f"{r['harmonicRatio']:>6.2f}  {r['key']}")

    summary = {"groups": {}, "mainline": [by[n] for n in MAINLINE]}
    print("\n== 板块均值 ==")
    print(f"{'板块':<12}{'n':>3}{'BPM':>7}{'RMS':>7}{'动态':>6}{'质心':>7}{'ZCR':>7}{'低频':>6}{'谐波':>6}")
    for g, names in GROUPS.items():
        rs = [by[n] for n in names if n in by]
        if not rs:
            continue
        m = {k: round(float(np.mean([r[k] for r in rs])), 3) for k in KEYS}
        summary["groups"][g] = {"n": len(rs), **m}
        print(f"{g:<12}{len(rs):>3}{m['tempo']:>7.1f}{m['rmsDbMean']:>7.1f}{m['dynamicRangeDb']:>6.1f}"
              f"{m['centroidHz']:>7.0f}{m['zcr']:>7.3f}{m['lowRatio']:>6.2f}{m['harmonicRatio']:>6.2f}")

    # 横向：其他歌手项目
    print("\n== 横向对比（各项目 acoustic.json 均值）==")
    peers = {
        "妄想症(本专辑20首)": DATA / "acoustic.json",
        "停電前夜": ROOT.parent / "停電前夜/data/acoustic.json",
        "夜踊Yoodori": ROOT.parent / "夜踊Yoodori/data/acoustic.json",
        "Soda纯白": ROOT.parent / "Soda纯白/data/acoustic.json",
        "闹闹丶": ROOT.parent / "闹闹丶/data/acoustic.json",
    }
    peer_out = {}
    print(f"{'项目':<22}{'n':>3}{'BPM':>7}{'RMS':>7}{'动态':>6}{'质心':>7}{'ZCR':>7}{'低频':>6}{'谐波':>6}")
    for label, p in peers.items():
        if not p.exists():
            continue
        rs = json.loads(p.read_text("utf8"))
        if not rs:
            continue
        m = {k: round(float(np.mean([r[k] for r in rs if k in r])), 3) for k in KEYS}
        peer_out[label] = {"n": len(rs), **m}
        print(f"{label:<22}{len(rs):>3}{m['tempo']:>7.1f}{m['rmsDbMean']:>7.1f}{m['dynamicRangeDb']:>6.1f}"
              f"{m['centroidHz']:>7.0f}{m['zcr']:>7.3f}{m['lowRatio']:>6.2f}{m['harmonicRatio']:>6.2f}")
    summary["peers"] = peer_out
    (DATA / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), "utf8")
    print("\n完成：data/summary.json")


if __name__ == "__main__":
    main()
