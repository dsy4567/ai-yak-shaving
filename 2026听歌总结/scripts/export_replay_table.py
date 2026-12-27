#!/usr/bin/env python3
"""歌级原始复听数据表导出：按 form_v2 分组、组内按 max_burst/max_sustain 排序 → 报告 md。

用法：
- 全量：`python scripts/export_replay_table.py` → 报告-原始复听数据表.md
- 切片：`python scripts/export_replay_table.py --dir data/replay/y2026/ --out 报告-原始复听数据表-2026.md`

输入（只读，--dir 下）：replay_song_summary_v2.csv（全量 991 行）

口径：
- 分组 = 歌级 form_v2（v2 长期形态）；长线陪伴再按 form_v2_sub 拆为 长线密集 / 长线零散
- 复听组（长线陪伴/间歇回潮/一次性上头/密集上头）+ 表外三类（零星散听/单次触达/无有效收听）
  共 7 组；出现其他 form_v2 值立即报错退出（不塞别的类）
- 组内排序：max_burst 降序 → max_sustain 降序 → effective_total 降序 → song_id 升序（确定性）；
  表外三类无复听段、burst/sustain 留空，实际退化为 effective_total → song_id
- 两源不相加：有效次数分列 rpi/official 展示；burst/sustain 权重与阈值均为暂定
- 表内数值保持 CSV 原值不改写（原始数据表，便于对照）
不改任何 v1/v2 产物与 ../music-taste/。
"""
import argparse
import csv
import pathlib
import statistics
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C

REPLAY_DIR = C.DATA_DIR / "replay"
OUT_MD = C.ROOT / "报告-原始复听数据表.md"

# 分组固定顺序：复听组按报告 §1 摘要 #6 的顺序，表外三类附后（强度递减）
GROUP_ORDER = [
    ("长线陪伴", "长线密集"),
    ("长线陪伴", "长线零散"),
    ("间歇回潮", ""),
    ("一次性上头", ""),
    ("密集上头", ""),
    ("零星散听", ""),
    ("单次触达", ""),
    ("无有效收听", ""),
]

HEADER = """# 附录：原始复听数据表（v2 口径，歌级）

> 生成：{today}；脚本 `scripts/export_replay_table.py`；数据截止 `CUTOFF_DATE = {cutoff}`；事件窗口 {win_start} 起，终点 rpi {rpi_end} / official {cutoff}
> 数据源：`{src}`（{n_songs} 行，只读），本表收**全部 {n_songs} 首成员**：复听 {n_reread} 首 + 表外三类 {n_other} 首
> 关联：[报告-精选歌单复听](报告-精选歌单复听.md)（结论）、[方案-精选歌单复听分析](方案-精选歌单复听分析.md)（口径）、[参考-精选歌单复听口径与数据](参考-精选歌单复听/参考-精选歌单复听口径与数据.md)
> 性质：**数据附录**，只呈现原始字段，不写结论；数值保持 CSV 原值。

## 口径速览

- **两源不相加**：rpi（{win_start}～{rpi_end}）与 official（{off_start}～{cutoff}）是两套仪器；有效次数分列 `rpi/official`，不做求和解读。
- **分组** = 歌级 `form_v2`（v2 长期形态，自上而下判定）；长线陪伴按 `form_v2_sub` 拆为 长线密集 / 长线零散。表外三类：零星散听（听过 ≥2 次但无复听段）、单次触达（仅 1 次）、无有效收听（0 次）；三者的 burst/sustain、段型计数等复听字段**天然为空**，不是数据缺失。
- **成员集合不随年份变化**：{n_songs} 首是歌单历史成员全集，切片窗口内 0 次收听的歌归入「无有效收听」，因此本表行数恒为 {n_songs}。
- **组内排序**：`max_burst` 降序 → `max_sustain` 降序 → `effective_total` 降序 → `song_id` 升序（确定性排序）；表外三类实际按 `effective_total` → `song_id`（无有效收听组全部为 0，即按 song_id）。
- `max_burst` / `max_sustain` = 该歌全部复听段中 burst/sustain 的最大值；burst（单日爆发强度）、sustain（持续陪伴长度）权重 0.4/0.3/0.3、0.6/0.4 与分位切点均为**暂定**（见 `replay_score_calibration.json`；分位在**本窗口内**全部复听段上重算，换窗口切点会漂移）。
- **段型计数**列 = 复听段中 双高/爆发型/陪伴型/零星型 的个数（`n_seg_*`）。
- **右删失**列 = `right_censored_90`：末次收听距该源观测终点 ≤90 天（rpi 终点 {rpi_end}、official 终点 {cutoff}），**可能仍在听**；无有效收听组无收听日期，该列留空。
- **回潮≥90d** 列 = `n_returns_90`：相邻段间隔 >90 天的次数（含跨缺口间隔，未经剔除打标）。
- 跨度 = `span_days`（首末有效收听日差）；跨度与活跃天数不可互相替代。
- **缺口**：rpi 主段止于 {rpi_end}，official 逐条起于 {off_start}；窗口内 {rpi_end} 次日～{off_start} 前一日 无可观测逐条记录。
"""


def esc(s: str) -> str:
    return s.replace("|", "\\|")


def fnum(v: str) -> float:
    try:
        return float(v)
    except ValueError:
        return 0.0


def load_rows(d):
    with (d / "replay_song_summary_v2.csv").open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def group_label(form, sub):
    return f"{form} · {sub}" if form == "长线陪伴" else form


def overview_table(groups):
    lines = [
        "| 组 | 首数 | 有效次数合计 | 有效次数中位 | max_burst 中位 | max_sustain 中位 |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for label, rows in groups:
        eff = [int(r["effective_total"]) for r in rows]
        lines.append(
            f"| {label} | {len(rows)} | {sum(eff)} | {statistics.median(eff):g} "
            f"| {statistics.median([fnum(r['max_burst']) for r in rows]):.1f} "
            f"| {statistics.median([fnum(r['max_sustain']) for r in rows]):.1f} |"
        )
    return lines


def song_table(rows):
    lines = [
        "| # | 歌曲 | 艺人 | 有效次数(rpi/official) | 首听 | 末听 | 活跃天 | 复听段 | 跨度天 "
        "| max_burst | max_sustain | 段型计数(双高/爆发/陪伴/零星) | 回潮≥90d | 右删失 |",
        "| ---: | --- | --- | ---: | --- | --- | ---: | ---: | ---: "
        "| ---: | ---: | ---: | ---: | :-: |",
    ]
    for i, r in enumerate(rows, 1):
        eff = f"{r['effective_total']} ({r['effective_rpi']}/{r['effective_official']})"
        seg_forms = "/".join(r[k] for k in ("n_seg_双高", "n_seg_爆发型", "n_seg_陪伴型", "n_seg_零星型"))
        cens = "是" if r["right_censored_90"] == "1" else ""
        lines.append(
            f"| {i} | {esc(r['song_name'])} | {esc(r['artists'])} | {eff} "
            f"| {r['first_listen_date']} | {r['last_listen_date']} | {r['total_active_days']} "
            f"| {r['n_reread_segments']} | {r['span_days']} | {r['max_burst']} | {r['max_sustain']} "
            f"| {seg_forms} | {r['n_returns_90']} | {cens} |"
        )
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description="原始复听数据表导出（歌级，按 form_v2 分组）")
    ap.add_argument("--dir", default=str(REPLAY_DIR),
                    help="v2 产物目录（默认 data/replay/；切片用 data/replay/y2026/）")
    ap.add_argument("--out", default=None, help="输出 md 路径（默认 报告-原始复听数据表.md）")
    ap.add_argument("--start", default="2024-09-22", help="事件起点，仅用于表头说明")
    args = ap.parse_args(argv)
    d = pathlib.Path(args.dir)
    out_md = pathlib.Path(args.out) if args.out else OUT_MD
    rows = load_rows(d)
    reread_n = sum(1 for r in rows if int(r["n_reread_segments"]) >= 1)

    allowed = {"长线陪伴", "间歇回潮", "一次性上头", "密集上头",
               "零星散听", "单次触达", "无有效收听"}
    bad = [r for r in rows if r["form_v2"] not in allowed]
    if bad:
        sys.exit(f"出现未知 form_v2（{len(bad)} 行）："
                 + ", ".join(sorted({r['form_v2'] for r in bad})) + "；停止，不自行填补")

    buckets = {}
    for r in rows:
        key = (r["form_v2"], r["form_v2_sub"] if r["form_v2"] == "长线陪伴" else "")
        if key not in GROUP_ORDER:
            sys.exit(f"未知分组 {key}；停止，不自行填补")
        buckets.setdefault(key, []).append(r)

    for key, rows_g in buckets.items():
        rows_g.sort(key=lambda r: (-fnum(r["max_burst"]), -fnum(r["max_sustain"]),
                                   -int(r["effective_total"] or 0), int(r["song_id"])))

    groups = [(group_label(*k), buckets[k]) for k in GROUP_ORDER if k in buckets]
    assert sum(len(g[1]) for g in groups) == len(rows), "分组行数与成员总数不符"

    rpi_end = "2026-06-05"
    off_start = "2026-09-03"
    out = [HEADER.format(today=C.now_iso()[:10], cutoff=C.CUTOFF_STR,
                         win_start=args.start,
                         src=C.rel(d / "replay_song_summary_v2.csv"),
                         rpi_end=rpi_end, off_start=off_start,
                         n_songs=len(rows), n_reread=reread_n, n_other=len(rows) - reread_n),
           "## 分组总览", "", *overview_table(groups), ""]
    for label, rows_g in groups:
        out += [f"## {label}（{len(rows_g)} 首）", "", *song_table(rows_g), ""]

    cmd = "~/pyvenv/bin/python scripts/export_replay_table.py"
    if args.start != "2024-09-22" or args.out:
        cmd += f" --dir {C.rel(d)} --start {args.start}"
        if args.out:
            cmd += f" --out {C.rel(out_md)}"
    out += ["## 复现", "",
            "```bash",
            cmd,
            "```", "",
            "| 项 | 值 |", "| --- | --- |",
            f"| 输入 | `{C.rel(d / 'replay_song_summary_v2.csv')}`（{len(rows)} 行，只读） |",
            f"| 事件窗口 | {args.start}～{rpi_end}（rpi）/ {off_start}～{C.CUTOFF_STR}（official） |",
            f"| 本表收歌 | {len(rows)} 首全量（复听 {reread_n} + 表外三类 {len(rows) - reread_n}） |",
            "| 分组 | form_v2（长线陪伴按 form_v2_sub 拆分），组数见分组总览 |",
            "| 排序 | max_burst ↓ → max_sustain ↓ → effective_total ↓ → song_id ↑ |",
            f"| 输出 | `{C.rel(out_md)}` |",
            "| 说明 | 只读导出，不改任何 v1/v2 产物；burst/sustain 权重与阈值暂定 |"]

    out_md.write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"OK {C.rel(out_md)}：{len(rows)} 首全量（复听 {reread_n}），"
          + "、".join(f"{label} {len(rs)}" for label, rs in groups))


if __name__ == "__main__":
    main()
