#!/usr/bin/env python3
"""从博客正文《歌词关键词占比》表格生成双面板折线 SVG 图表。

输出到博客 img/lyric-keywords-monthly.svg，供 index.md 引用。
"""
import re
from pathlib import Path
from xml.sax.saxutils import escape

BLOG_MD = Path("/home/dsy/dsy4567.github.io/blog/2026-listening-report/index.md")
OUT_SVG = Path("/home/dsy/dsy4567.github.io/blog/2026-listening-report/img/lyric-keywords-monthly.svg")

FONT = "'PingFang SC','Noto Sans CJK SC','Microsoft YaHei','Source Han Sans SC',sans-serif"


def load_table():
    text = BLOG_MD.read_text(encoding="utf-8")
    sec = text.split("## 🪶 歌词关键词占比", 1)[1].split("</details>", 1)[0]
    rows = {}
    header = None
    for line in sec.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip().replace("*", "") for c in line.strip("|").split("|")]
        if cells[0] == "月份":
            header = cells
        elif re.fullmatch(r"\d{2}", cells[0]):
            vals = {}
            for name, val in zip(header[1:], cells[1:]):
                vals[name] = None if val == "—" else float(val)
            rows[int(cells[0])] = vals
    assert len(rows) == 12, f"期望 12 个月数据，实际 {len(rows)}"
    return rows


def spread_labels(items, min_gap=21):
    """对称微调过近的标签间距（保持整体中心不漂移），返回 {key: label_y}。"""
    items = sorted(items, key=lambda kv: kv[1])
    ys = [y for _, y in items]
    for _ in range(30):
        moved = False
        for i in range(1, len(ys)):
            diff = ys[i] - ys[i - 1]
            if diff < min_gap:
                push = (min_gap - diff) / 2
                ys[i - 1] -= push
                ys[i] += push
                moved = True
        if not moved:
            break
    return {items[i][0]: ys[i] for i in range(len(items))}


def polyline(points, color, width):
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    return f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="{width}" stroke-linejoin="round" stroke-linecap="round"/>'


def render_panel(parts, cfg, data, y_top, y_bot, title, subtitle):
    x0, x1 = 84.0, 800.0
    step = (x1 - x0) / 11
    plot_left, plot_right = 64.0, 814.0
    vmax = 90.0

    def mx(m):
        return x0 + (m - 1) * step

    def my(v):
        return y_bot - (v / vmax) * (y_bot - y_top)

    # 面板标题与说明
    parts.append(f'<text x="32" y="{y_top - 32}" font-size="16" font-weight="700" fill="#111827">{escape(title)}</text>')
    parts.append(f'<text x="32" y="{y_top - 11}" font-size="12" fill="#6b7280">{escape(subtitle)}</text>')
    parts.append(f'<text x="{plot_right + 12}" y="{y_top - 11}" font-size="11.5" fill="#6b7280">右端为 12 月值</text>')

    # 7～8 月空档期底纹
    bx0 = mx(7) - step / 2
    bx1 = mx(8) + step / 2
    parts.append(f'<rect x="{bx0:.1f}" y="{y_top}" width="{bx1 - bx0:.1f}" height="{y_bot - y_top}" fill="#f3f4f6"/>')
    bcx = (bx0 + bx1) / 2
    parts.append(f'<text x="{bcx:.1f}" y="{y_top + 24}" text-anchor="middle" font-size="12" font-weight="600" fill="#6b7280">空档期</text>')
    parts.append(f'<text x="{bcx:.1f}" y="{y_top + 40}" text-anchor="middle" font-size="11" fill="#9ca3af">7～8月无逐条数据</text>')

    # 横向网格线与 y 轴刻度
    for v in (0, 20, 40, 60, 80):
        yy = my(v)
        dash = ' stroke-dasharray="4 4"' if v > 0 else ""
        parts.append(f'<line x1="{plot_left}" y1="{yy:.1f}" x2="{plot_right}" y2="{yy:.1f}" stroke="#e5e7eb" stroke-width="1"{dash}/>')
        parts.append(f'<text x="{plot_left - 10}" y="{yy + 4:.1f}" text-anchor="end" font-size="11.5" fill="#6b7280">{v}%</text>')
    parts.append(f'<line x1="{plot_left}" y1="{y_top}" x2="{plot_left}" y2="{y_bot}" stroke="#d1d5db" stroke-width="1"/>')

    # x 轴月份刻度
    for m in range(1, 13):
        parts.append(f'<text x="{mx(m):.1f}" y="{y_bot + 22}" text-anchor="middle" font-size="12" fill="#4b5563">{m}月</text>')

    # 折线：1–6 月、9–12 月分别成段，跨空档期不连线
    end_labels = []
    for key, color in cfg:
        vals = {m: data[m].get(key) for m in range(1, 13)}
        segs = [[(mx(m), my(vals[m])) for m in range(1, 7)], [(mx(m), my(vals[m])) for m in range(9, 13)]]
        for seg in segs:
            parts.append(polyline(seg, color, 3.0 if key == "记忆与遗忘" else 2.4))
        for m in (6, 9):
            parts.append(f'<circle cx="{mx(m):.1f}" cy="{my(vals[m]):.1f}" r="3.2" fill="{color}"/>')
        # 普通月份小圆点
        for m in (1, 2, 3, 4, 5, 10, 11, 12):
            parts.append(f'<circle cx="{mx(m):.1f}" cy="{my(vals[m]):.1f}" r="2.6" fill="#ffffff" stroke="{color}" stroke-width="1.8"/>')
        end_labels.append((key, color, my(vals[12]), vals[12]))

    # 右端直接标签（防重叠 + 引导短线）
    label_map = {k: (c, y, v) for k, c, y, v in end_labels}
    spread = spread_labels([(k, y) for k, _, y, _ in end_labels])
    label_x = x1 + 22
    for key, color in cfg:
        _, y_anchor, val = label_map[key]
        ly = spread[key]
        if abs(ly - y_anchor) > 3:
            parts.append(f'<line x1="{x1 + 4:.1f}" y1="{y_anchor:.1f}" x2="{label_x - 6}" y2="{ly - 4:.1f}" stroke="{color}" stroke-width="1.2" opacity="0.55"/>')
        parts.append(
            f'<text x="{label_x}" y="{ly:.1f}" font-size="13" font-weight="600" fill="{color}">'
            f'{escape(key)}<tspan fill="#4b5563" font-weight="400" font-size="12"> {val:.1f}%</tspan></text>'
        )

    return mx, my


def main():
    data = load_table()
    W, H = 1080, 790
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="{FONT}">',
        f'<rect x="1" y="1" width="{W - 2}" height="{H - 2}" rx="14" fill="#ffffff" stroke="#e5e7eb"/>',
        '<text x="32" y="42" font-size="23" font-weight="700" fill="#111827">2026 年歌词关键词月度占比</text>',
        '<text x="32" y="68" font-size="12.5" fill="#6b7280">歌级二值命中 · 播放量加权 · 多标签占比加总可 &gt;100% · 上下两图同一纵轴刻度（0%–90%）</text>',
        '<line x1="32" y1="82" x2="1048" y2="82" stroke="#f3f4f6" stroke-width="1"/>',
    ]

    cfg1 = [
        ("时间与存在", "#2563eb"),
        ("光与暗", "#d97706"),
        ("自然与季节", "#059669"),
    ]
    mx1, my1 = render_panel(
        parts, cfg1, data, 144, 344,
        "① 曲库底色：「时间 + 光暗 + 自然」全年基本走平",
        "三类底色各月波动很小，画像主要由中 V 曲库本身结构决定，而非月度心情变化",
    )
    # 面板①：12月光与暗与12月峰值小注（放在图内空白处）
    parts.append(
        f'<text x="{mx1(3.5):.1f}" y="{my1(66):.1f}" font-size="11.5" fill="#2563eb" opacity="0.85">时间与存在稳定在 75%–82%</text>'
    )

    cfg2 = [
        ("记忆与遗忘", "#dc2626"),
        ("失去与告别", "#7c3aed"),
        ("思念与羁绊", "#0891b2"),
        ("梦境与幻想", "#2563eb"),
        ("少年与成长", "#ca8a04"),
    ]
    mx2, my2 = render_panel(
        parts, cfg2, data, 444, 664,
        "② 情感浓度：考后 9～10 月「记忆、失去、思念、梦境、成长」五类共振走高",
        "11 月整体回落；12 月少年与成长再次抬升，光与暗（图①）创全年最高 55.6%",
    )
    # 10 月峰值标注：记忆与遗忘 49.1%（上方无其它线，安全）
    px, py = mx2(10), my2(data[10]["记忆与遗忘"])
    parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.5" fill="#dc2626" stroke="#ffffff" stroke-width="1.5"/>')
    parts.append(f'<line x1="{px:.1f}" y1="{py - 5:.1f}" x2="{px:.1f}" y2="{py - 12:.1f}" stroke="#dc2626" stroke-width="1.4"/>')
    parts.append(f'<text x="{px:.1f}" y="{py - 17:.1f}" text-anchor="middle" font-size="12" font-weight="700" fill="#dc2626">10月峰值 49.1%</text>')
    # 10 月少年与成长 21.6%（下方空白区）
    px2, py2 = mx2(10), my2(data[10]["少年与成长"])
    parts.append(f'<circle cx="{px2:.1f}" cy="{py2:.1f}" r="4" fill="#ca8a04" stroke="#ffffff" stroke-width="1.5"/>')
    parts.append(f'<text x="{px2:.1f}" y="{py2 + 19:.1f}" text-anchor="middle" font-size="11.5" font-weight="600" fill="#ca8a04">10月 21.6%</text>')

    parts.append(
        '<text x="32" y="734" font-size="11.5" fill="#6b7280">注：6 月有效播放仅 251 次，样本小、波动被放大（如爱与温柔升至 45.1%、古风意象降至 11.8%）；6 月与 9 月之间断线不做插值连接。</text>'
    )
    parts.append(
        '<text x="32" y="756" font-size="11.5" fill="#6b7280">图中仅画正文重点讨论的 8 个类别（15 类中其余类别及无歌词/未命中未画出），完整月度数值见上方折叠表格。</text>'
    )
    parts.append("</svg>\n")

    OUT_SVG.parent.mkdir(parents=True, exist_ok=True)
    OUT_SVG.write_text("\n".join(parts), encoding="utf-8")
    import xml.etree.ElementTree as ET
    ET.parse(OUT_SVG)
    print(f"已写入 {OUT_SVG}（{OUT_SVG.stat().st_size} bytes，XML 校验通过）")


if __name__ == "__main__":
    main()
