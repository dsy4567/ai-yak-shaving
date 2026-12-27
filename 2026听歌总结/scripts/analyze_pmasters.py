#!/usr/bin/env python3
"""TOP 20 P 主专题：从用户确认的 32 位 P 主中按播放量取前 20，输出结构与月度分布。

口径：
- 播放基数同 `data/top-songs/top_songs_2026.csv` 的 `total`（S1 主段有效含挂机 +
  S3 effective + 2026-07/08 月报补充，同刻去重与同作品合并）；艺人归属同
  `data/artists/artist_song_map_2026.csv`（按艺人名、参与计）。
- P 主名单 = [报告-artist盘点](报告-artist盘点.md) §4 用户 2026-12-26 确认的 32 位
  （含 2 位 VTuber 与 ChiliChill乐团）；按播放降序取前 20。
- 2026-12-26 用户改口径：`兰音Reine`、`泠鸢yousa`（VTuber 兼创作者）只计与已知虚拟歌手
  共现的歌曲（`兰音Reine` 显示为 `兰音Reine&虚拟歌手`）；共现后兰音Reine 42 播（3 首）、
  泠鸢yousa 14 播（2 首），双双退出前 20，由 清风疾行_ 93 与 FFF君 91 补入。
- 月度分布：逐条事件按原口径重算（S1 主段 ≥30s 同 run 同曲 ≤1s 去重 + S3 effective=1），
  2026-07/08 用 `gap_supplement.json` 的月报条目按月份补；7/8 月只有 topSongBlock 可揭示的
  曲目，不是完整月度。同作品合并把 pno-cs 并入《光与影的对白》。
- 2026 前旧播放：树莓派 actions.jsonl 2024-09-22~2025-12-31、`listened_sec>=30`，
  只统计该 P 主 2026 曲目集合里的歌（下界，手机端 2025 播放不在日志）。

输入（只读）：data/top-songs/top_songs_2026.csv、data/artists/artist_song_map_2026.csv、
  data/rpi_play_events.csv、data/official_history_events.csv、
  data/top-songs/gap_supplement.json、data/top-songs/merge_groups.json、
  ../music-taste/rpi-logs/actions.jsonl
输出（data/artists/）：
- pmaster_top20_2026.csv           TOP 20 P 主排行与结构指标
- pmaster_top20_monthly_2026.csv   TOP 20 P 主 2026 逐月播放

用法：python3 scripts/analyze_pmasters.py
"""
import collections
import csv
import datetime
import json
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402
from analyze_late_bloomers import load_prior  # noqa: E402

TOP_CSV = C.DATA_DIR / "top-songs" / "top_songs_2026.csv"
MAP_CSV = C.DATA_DIR / "artists" / "artist_song_map_2026.csv"
GAP_JSON = C.DATA_DIR / "top-songs" / "gap_supplement.json"
MERGE_JSON = C.DATA_DIR / "top-songs" / "merge_groups.json"
OUT_DIR = C.DATA_DIR / "artists"

# 用户 2026-12-26 确认的 32 位 P 主（报告-artist盘点 §4）
P_MASTERS = [
    "Soda纯白", "闹闹丶", "DECO*27", "COP", "鬼面P", "iKz", "夜踊Yoodori",
    "Atsuko", "阿良良木健", "litterzy", "兰音Reine", "著小生zoki", "半只金蓝",
    "DELA", "雨狸", "Magens", "PoKeR", "泠鸢yousa", "停電前夜", "旅行の蜗牛",
    "清风疾行_", "FFF君", "卦者灵风", "ChiliChill乐团", "苏逸_Suyi", "周小蚕",
    "珞一不高兴", "FNS", "林墨白citrum", "贰零Levent", "被遗忘者的哀伤", "WOVOP",
]
TOPN = 20
MONTHS = [f"2026-{m:02d}" for m in range(1, 13)]

# 已知虚拟歌手（报告-artist盘点 §4 的 10 位 + 常见中文声库，用于「共现」判定）
VIRTUAL_SINGERS = {
    "洛天依Official", "洛天依", "初音ミク", "乐正绫", "星尘", "言和", "心华",
    "重音テト", "诗岸", "鏡音リン", "星尘Infinity", "乐正龙牙", "海伊",
    "徵羽摩柯", "墨清弦", "苍穹", "赤羽", "牧心",
}
# 2026-12-26 用户改口径：VTuber 类 P 主只在与已知虚拟歌手共现时计入 P 主榜
CO_OCCUR_ONLY = {"兰音Reine", "泠鸢yousa"}
ALIAS = {"兰音Reine": "兰音Reine&虚拟歌手"}


def load_monthly():
    """song_id → {month: count}，口径与 top_songs total 一致。"""
    monthly = collections.defaultdict(lambda: collections.Counter())
    pres_ignore = None  # S1 口径含挂机，不区分 presence

    rows = []
    with open(C.DATA_DIR / "rpi_play_events.csv") as f:
        for r in csv.DictReader(f):
            if not ("2026-01-01" <= r["date"] <= "2026-06-05"):
                continue
            if not r["listened_sec"] or int(r["listened_sec"]) < 30 or not r["song_id"]:
                continue
            rows.append(r)
    rows.sort(key=lambda x: (x["run"], x["ts"]))
    last = {}
    for r in rows:
        key = (r["run"], int(r["song_id"]))
        t = datetime.datetime.fromisoformat(r["ts"])
        if key in last and (t - last[key]).total_seconds() <= 1:
            continue
        last[key] = t
        monthly[int(r["song_id"])][r["date"][:7]] += 1

    with open(C.DATA_DIR / "official_history_events.csv") as f:
        for r in csv.DictReader(f):
            if r["effective"] != "1" or not ("2026-09-03" <= r["date"] <= C.CUTOFF_STR):
                continue
            monthly[int(r["song_id"])][r["date"][:7]] += 1

    gap = json.load(open(GAP_JSON, encoding="utf-8"))
    for e in gap.get("entries", []):
        monthly[int(e["song_id"])][e["month"]] += int(e["count"])

    # 同作品合并：alias → canonical
    mg = json.load(open(MERGE_JSON, encoding="utf-8"))
    alias2canon = {}
    for g in mg.get("groups", []):
        for m in g.get("members", []):
            if m["song_id"] != g["canonical_id"]:
                alias2canon[m["song_id"]] = g["canonical_id"]
    merged = collections.defaultdict(collections.Counter)
    for sid, mc in monthly.items():
        merged[alias2canon.get(sid, sid)].update(mc)
    return merged


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(open(TOP_CSV, encoding="utf-8")))
    songs = {int(r["song_id"]): r for r in rows}
    total_plays = sum(int(r["total"]) for r in rows)

    map_rows = list(csv.DictReader(open(MAP_CSV, encoding="utf-8")))
    artist_songs = collections.defaultdict(list)   # artist → [sid]
    song_artists = collections.defaultdict(list)   # sid → [artist]
    for r in map_rows:
        sid = int(r["song_id"])
        artist_songs[r["artist"]].append(sid)
        song_artists[sid].append(r["artist"])

    # 排行：32 位 P 主按 plays 降序取前 20
    # 兰音Reine / 泠鸢yousa 为 VTuber 兼创作者，只计与已知虚拟歌手共现的歌曲
    pm_rank = []
    for name in P_MASTERS:
        sids = sorted(set(artist_songs[name]))
        if name in CO_OCCUR_ONLY:
            sids = [s for s in sids
                    if (song_artists[s] and set(song_artists[s]) - {name} & VIRTUAL_SINGERS)]
        plays = sum(int(songs[s]["total"]) for s in sids)
        pm_rank.append((plays, len(sids), name, sids))
    pm_rank.sort(key=lambda x: (-x[0], -x[1], x[2]))
    top20 = pm_rank[:TOPN]

    monthly = load_monthly()
    prior = load_prior()  # song_id → [ts...]
    prior_counts = collections.Counter()
    for sid, v in prior.items():
        prior_counts[int(sid)] += len(v)

    # 校验：逐月合计应等于 top_songs total
    bad = [sid for sid, r in songs.items()
           if sum(monthly[sid].get(m, 0) for m in MONTHS) != int(r["total"])]
    assert not bad, f"月度合计与 total 不一致：{bad[:5]}"

    out_rows = []
    monthly_rows = []
    for i, (plays, nsongs, name, sids) in enumerate(top20, 1):
        song_plays = sorted(((int(songs[s]["total"]), songs[s]["song_name"], s) for s in sids),
                            reverse=True)
        top1 = song_plays[0][0]
        top3 = sum(p for p, _, _ in song_plays[:3])
        s1 = sum(int(songs[s]["s1_plays"]) for s in sids)
        s3 = sum(int(songs[s]["s3_plays"]) for s in sids)
        gap = sum(int(songs[s]["gap_supplement"]) for s in sids)
        mc = collections.Counter()
        for s in sids:
            mc.update(monthly[s])
        active = [m for m in MONTHS if mc.get(m, 0) > 0]
        peak_m = max(MONTHS, key=lambda m: (mc.get(m, 0), m))
        prior_n = sum(prior_counts.get(s, 0) for s in sids)
        out_rows.append({
            "rank": i, "pmaster": ALIAS.get(name, name), "plays": plays,
            "share_total_pct": round(plays / total_plays * 100, 2),
            "songs": nsongs,
            "avg_plays_per_song": round(plays / nsongs, 2),
            "top_song": song_plays[0][1], "top_song_id": song_plays[0][2],
            "top_song_plays": top1,
            "top1_share_pct": round(top1 / plays * 100, 1),
            "top3_share_pct": round(top3 / plays * 100, 1),
            "s1_plays": s1, "s3_plays": s3, "gap_supplement": gap,
            "active_months": len(active),
            "peak_month": peak_m, "peak_month_plays": mc.get(peak_m, 0),
            "prior_plays_2026songs": prior_n,
        })
        mrow = {"rank": i, "pmaster": ALIAS.get(name, name)}
        for m in MONTHS:
            mrow[m] = mc.get(m, 0)
        monthly_rows.append(mrow)

    cols = ["rank", "pmaster", "plays", "share_total_pct", "songs",
            "avg_plays_per_song", "top_song", "top_song_id", "top_song_plays",
            "top1_share_pct",
            "top3_share_pct", "s1_plays", "s3_plays", "gap_supplement",
            "active_months", "peak_month", "peak_month_plays",
            "prior_plays_2026songs"]
    with open(OUT_DIR / "pmaster_top20_2026.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(out_rows)

    mcols = ["rank", "pmaster"] + MONTHS
    with open(OUT_DIR / "pmaster_top20_monthly_2026.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=mcols, lineterminator="\n")
        w.writeheader()
        w.writerows(monthly_rows)

    sum_top20 = sum(r["plays"] for r in out_rows)
    print(f"32 位 P 主中取前 {TOPN}；第 20 名 {out_rows[-1]['pmaster']} {out_rows[-1]['plays']} 播，"
          f"第 21 名 {pm_rank[TOPN][2]} {pm_rank[TOPN][0]} 播")
    print(f"TOP20 合计 {sum_top20} 播（占总播放 {sum_top20 / total_plays * 100:.2f}%）；"
          f"月度校验通过（{len(songs)} 首）")
    for r in out_rows:
        print(f"  {r['rank']:>2}. {r['plays']:>4} ({r['share_total_pct']:>4.2f}%) "
              f"{r['songs']:>2}首 均{r['avg_plays_per_song']:>5.2f} "
              f"top1 {r['top1_share_pct']:>5.1f}% top3 {r['top3_share_pct']:>5.1f}% "
              f"月活{r['active_months']:>2} 峰{r['peak_month']}({r['peak_month_plays']:>3}) "
              f"旧{r['prior_plays_2026songs']:>3}  {r['pmaster']} — {r['top_song']}({r['top_song_plays']})")
    print(f"写出 {C.rel(OUT_DIR / 'pmaster_top20_2026.csv')}、"
          f"{C.rel(OUT_DIR / 'pmaster_top20_monthly_2026.csv')}")


if __name__ == "__main__":
    main()
