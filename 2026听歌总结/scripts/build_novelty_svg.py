#!/usr/bin/env python3
"""生成「月度探索率 + 探索/回味分配与留存」双面板 SVG，供博客引用。

数据源：data/novelty/monthly_novelty.csv 与 data/novelty/novelty_summary.json
"""
import csv
import json
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path("/home/dsy/Projects/temp/2026听歌总结")
OUT_SVG = Path("/home/dsy/dsy4567.github.io/blog/2026-listening-report/img/novelty-explore-monthly.svg")
FONT = "'PingFang SC','Noto Sans CJK SC','Microsoft YaHei','Source Han Sans SC',sans-serif"


def load_data():
    monthly = {}
    with (ROOT / "data/novelty/monthly_novelty.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            m = int(r["month"].split("-")[1])
            monthly[m] = {
                "total": int(r["plays_total"]),
                "explore_first": int(r["plays_explore_first"]),
                "rate": float(r["explore_rate"]) * 100,
                "discovered": int(r["discovered_songs"]),
            }
    summary = json.loads((ROOT / "data/novelty/novelty_summary.json").read_text(encoding="utf-8"))
    return monthly, summary


def polyline(pts, color, width):
    s = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    return f'<polyline points="{s}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linejoin="round" stroke-linecap="round"/>'


def main():
    monthly, summary = load_data()
    q1, q3 = summary["q1"], summary["q3"]["explore_side"]
    total_plays = summary["universe"]["attributed_plays"]

    W, H = 1080, 600
    p = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="{FONT}">',
        f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="14" fill="#ffffff" stroke="#e5e7eb"/>',
        '<text x="32" y="40" font-size="22" font-weight="700" fill="#111827">探索、考古与回味：三组关键对比</text>',
        f'<text x="32" y="65" font-size="12" fill="#6b7280">底座：可归属到具体作品的 {total_plays:,} 次有效播放 / {summary["universe"]["songs"]:,} 首（占全年估算 87.2%） · 探索 = 2026 年首次接触，与发行年份无关</text>',
        '<line x1="32" y1="80" x2="1048" y2="80" stroke="#f3f4f6"/>',
        '<line x1="580" y1="98" x2="580" y2="512" stroke="#e5e7eb"/>',
    ]

    # ---------- 左：月度探索率 ----------
    y_top, y_bot = 152, 424
    vmax = 50.0

    def mx(m):
        return 104 + (m - 1) * (524 - 104) / 11

    def my(v):
        return y_bot - (v / vmax) * (y_bot - y_top)

    p.append('<text x="32" y="106" font-size="15.5" font-weight="700" fill="#111827">① 月度探索率：考前保守，考后翻倍</text>')
    p.append('<text x="32" y="127" font-size="11.5" fill="#6b7280">考前 1–6 月均值 13.1% → 考后 9–12 月均值 27.4%（可信月份）</text>')

    step = (524 - 104) / 11
    bx0, bx1 = mx(7) - step / 2, mx(8) + step / 2
    p.append(f'<rect x="{bx0:.1f}" y="{y_top}" width="{bx1 - bx0:.1f}" height="{y_bot - y_top}" fill="#f3f4f6"/>')
    bcx = (bx0 + bx1) / 2
    p.append(f'<text x="{bcx:.1f}" y="{y_top + 24}" text-anchor="middle" font-size="11.5" font-weight="600" fill="#6b7280">空档期</text>')
    p.append(f'<text x="{bcx:.1f}" y="{y_top + 40}" text-anchor="middle" font-size="10.5" fill="#9ca3af">7～8月数据不可信</text>')

    # 12 月人工事件高亮带
    zx0 = mx(12) - step / 2
    p.append(f'<rect x="{zx0:.1f}" y="{y_top}" width="{552 - zx0:.1f}" height="{y_bot - y_top}" fill="#fef2f2"/>')
    p.append(f'<text x="{(zx0 + 552) / 2:.1f}" y="{y_bot - 10}" text-anchor="middle" font-size="10.5" font-weight="600" fill="#dc2626">人工挖掘</text>')

    for v in (0, 10, 20, 30, 40, 50):
        yy = my(v)
        dash = ' stroke-dasharray="4 4"' if v > 0 else ""
        p.append(f'<line x1="84" y1="{yy:.1f}" x2="552" y2="{yy:.1f}" stroke="#e5e7eb"{dash}/>')
        p.append(f'<text x="74" y="{yy + 4:.1f}" text-anchor="end" font-size="11" fill="#6b7280">{v}%</text>')
    for m in range(1, 13):
        p.append(f'<text x="{mx(m):.1f}" y="{y_bot + 22}" text-anchor="middle" font-size="11.5" fill="#4b5563">{m}月</text>')

    seg1 = [(mx(m), my(monthly[m]["rate"])) for m in range(1, 7)]
    seg2 = [(mx(m), my(monthly[m]["rate"])) for m in (9, 10, 11, 12)]
    p.append(polyline(seg1, "#2563eb", 2.6))
    p.append(polyline(seg2, "#2563eb", 2.6))

    for m in (1, 2, 3, 4, 5, 6, 9, 10, 11):
        v = monthly[m]["rate"]
        fill = "#ffffff" if m == 6 else "#2563eb"
        p.append(f'<circle cx="{mx(m):.1f}" cy="{my(v):.1f}" r="3.2" fill="{fill}" stroke="#2563eb" stroke-width="2"/>')

    # 关键点数值标注
    labels = [
        (2, 19, "below"), (6, -11, "above"), (9, 20, "below"), (10, -11, "above"), (11, 20, "below"),
    ]
    for m, dy, _ in labels:
        v = monthly[m]["rate"]
        extra = '<tspan font-size="10" font-weight="400" fill="#6b7280">（仅前5天）</tspan>' if m == 6 else ""
        # 6月「仅前5天」较长，改为仅数值、脚注说明，避免碰 5/7 月标签
        txt = f'{v:.1f}%'
        p.append(f'<text x="{mx(m):.1f}" y="{my(v) + dy:.1f}" text-anchor="middle" font-size="11" font-weight="600" fill="#2563eb">{txt}</text>')

    # 12 月重点标注
    x12, y12 = mx(12), my(monthly[12]["rate"])
    p.append(f'<circle cx="{x12:.1f}" cy="{y12:.1f}" r="5" fill="#dc2626" stroke="#ffffff" stroke-width="1.8"/>')
    p.append(f'<text x="{x12:.1f}" y="{y12 - 14:.1f}" text-anchor="middle" font-size="13" font-weight="700" fill="#dc2626">39.8%</text>')
    p.append(f'<text x="{zx0 - 8:.1f}" y="{y12 - 14:.1f}" text-anchor="end" font-size="11" font-weight="600" fill="#dc2626">导入试听歌单 →</text>')
    # 12月导歌单标注背景说明位置微调：上面两行在粉色带内左上空白处，10月33.4%距其较远

    # ---------- 右：播放分配与留存 ----------
    rx = 604
    rw = 444
    p.append('<text x="604" y="106" font-size="15.5" font-weight="700" fill="#111827">② 播放归谁、新曲留下谁</text>')
    p.append('<text x="604" y="127" font-size="11.5" fill="#6b7280">近半数曲目是今年第一次听，但近七成时间花在旧歌上</text>')

    # A. 播放分配堆叠条
    p.append(f'<text x="{rx}" y="154" font-size="12.5" font-weight="600" fill="#374151">播放时间分配（共 {total_plays:,} 次）</text>')
    w_rev = rw * (q1["revisit_share"])
    p.append(f'<rect x="{rx}" y="164" width="{w_rev:.1f}" height="32" fill="#334155" rx="3"/>')
    p.append(f'<rect x="{rx + w_rev:.1f}" y="164" width="{rw - w_rev:.1f}" height="32" fill="#38bdf8" rx="3"/>')
    p.append(f'<text x="{rx + 10}" y="185" font-size="12.5" font-weight="700" fill="#ffffff">旧歌回味 {q1["revisit_share"] * 100:.1f}%</text>')
    p.append(f'<text x="{rx + w_rev + 8:.1f}" y="185" font-size="12" font-weight="700" fill="#ffffff">探索 {q1["explore_share"] * 100:.1f}%</text>')
    p.append(f'<text x="{rx}" y="214" font-size="11.5" fill="#4b5563">旧歌 {q1["revisit_songs"]:,} 首 / 9,447 次 · 曲均 5.2</text>')
    p.append(f'<text x="{rx + rw}" y="214" text-anchor="end" font-size="11.5" fill="#0369a1">探索 {q1["explore_songs"]:,} 首 / 4,432 次 · 曲均 2.6</text>')

    # B. 探索侧发行年份结构
    p.append(f'<text x="{rx}" y="254" font-size="12.5" font-weight="600" fill="#374151">今年首触的 {q1["explore_songs"]:,} 首，按发行年份拆</text>')
    tot_s = sum(v["songs"] for v in q3.values())
    # 用统一精确值计算比例（考古数来自方案对账 795 首，q3 按自然年分列）
    s_new, s_old, s_unk = q3["2026"]["songs"], sum(q3[k]["songs"] for k in ("2025", "2024", "≤2023")), q3["未知"]["songs"]
    pcts = [s_new / tot_s, s_old / tot_s, s_unk / tot_s]
    colors = ["#f59e0b", "#7c3aed", "#94a3b8"]
    inner_labels = [f"追新 {pcts[0] * 100:.1f}%", f"考古 {pcts[1] * 100:.1f}%", f"未知 {pcts[2] * 100:.1f}%"]
    cur = rx
    for frac, col, lab in zip(pcts, colors, inner_labels):
        w = rw * frac
        p.append(f'<rect x="{cur:.1f}" y="264" width="{w:.1f}" height="28" fill="{col}"/>')
        p.append(f'<text x="{cur + 7:.1f}" y="282" font-size="11" font-weight="600" fill="#ffffff">{lab}</text>')
        cur += w

    leg = [
        ("#f59e0b", f"追新（2026 发行）：{s_new} 首 / {q3['2026']['plays']:,} 播"),
        ("#7c3aed", f"考古（≤2025 发行，今年第一次听）：{s_old} 首 / {sum(q3[k]['plays'] for k in ('2025', '2024', '≤2023')):,} 播"),
        ("#94a3b8", f"发行年未知（云盘、自传曲常见）：{s_unk} 首 / {q3['未知']['plays']:,} 播"),
    ]
    for i, (col, txt) in enumerate(leg):
        yy = 316 + i * 23
        p.append(f'<circle cx="{rx + 5}" cy="{yy - 4}" r="4.5" fill="{col}"/>')
        p.append(f'<text x="{rx + 16}" y="{yy}" font-size="11.5" fill="#374151">{escape(txt)}</text>')

    # C. 隔月复听对比
    p.append(f'<text x="{rx}" y="408" font-size="12.5" font-weight="600" fill="#374151">隔月还愿意再听的比例（跨月复听占比）</text>')
    for i, (name, val, col) in enumerate((("当年新发", 47.9, "#f59e0b"), ("往年旧歌", 46.9, "#7c3aed"))):
        yy = 424 + i * 34
        p.append(f'<text x="{rx}" y="{yy + 14}" font-size="12" fill="#374151">{name}</text>')
        p.append(f'<rect x="{rx + 68}" y="{yy}" width="280" height="20" rx="3" fill="#f1f5f9"/>')
        p.append(f'<rect x="{rx + 68}" y="{yy}" width="{280 * val / 100:.1f}" height="20" rx="3" fill="{col}"/>')
        p.append(f'<text x="{rx + 358}" y="{yy + 15}" font-size="13" font-weight="700" fill="{col}">{val:.1f}%</text>')
    p.append(f'<text x="{rx}" y="502" font-size="11.5" fill="#6b7280">差值仅 1.0 个百分点：是不是今年新发，几乎不影响回头率。</text>')

    # 底部注释
    p.append('<line x1="32" y1="526" x2="1048" y2="526" stroke="#f3f4f6"/>')
    p.append('<text x="32" y="550" font-size="11.5" fill="#6b7280">注：6 月只含 06-01～06-05 共 251 次播放（空心点），样本小、参考有限；7～8 月仅月报聚合几首代表曲，探索率不具代表性，故不画点也不连线。</text>')
    p.append('<text x="32" y="572" font-size="11.5" fill="#6b7280">12 月探索率 39.8% 受 12-07 导入试听歌单事件影响（该歌单直接贡献当月新发现 19.6%），不宜读作自然探索状态。跨月复听：首触当月之后的月份再次播放。</text>')
    p.append("</svg>\n")

    OUT_SVG.parent.mkdir(parents=True, exist_ok=True)
    OUT_SVG.write_text("\n".join(p), encoding="utf-8")
    ET.parse(OUT_SVG)
    print(f"已写入 {OUT_SVG}（{OUT_SVG.stat().st_size} bytes，XML 校验通过）")


if __name__ == "__main__":
    main()
