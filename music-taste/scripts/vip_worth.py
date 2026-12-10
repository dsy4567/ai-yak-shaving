#!/usr/bin/env python3
"""VIP 值不值：把播放账本按网易云 fee 字段拆账。

fee 口径（2026-12 用匿名接口复核）：
  0  免费，非会员也能拿高音质
  1  会员曲库，非会员只有 30–45 秒试听（freeTrialInfo）
  4  付费专辑，需要单独购买，VIP 不解锁
  8  非会员可流播 320k（exhigh），但下载接口返回 -105，要 VIP

数据口径：
  - `rpi-logs/events.jsonl.gz` 里 kind=history 的事件，fields.song_id 是上一首，
    fields.sec 是这首歌本次实际播放的秒数增量；累加近似总聆听时长。
  - fee 来自 `raw/meta.sqlite3` 的当前快照，不是历史值；所以它回答的是
    “按现在的版权状态，我这些歌哪些要 VIP”，而不是“当年听的时候是不是 VIP”。

用法：
  python3 scripts/vip_worth.py
  python3 scripts/vip_worth.py --json
  python3 scripts/vip_worth.py --since 2025-07 --until 2026-06
  python3 scripts/vip_worth.py --events rpi-logs/events.jsonl --db raw/meta.sqlite3
"""
from __future__ import annotations

import argparse
import collections
import glob
import gzip
import json
import pathlib
import sqlite3
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
FEE_LABEL = {
    0: "免费",
    1: "会员曲库",
    4: "付费专辑",
    8: "低质免费/下载要VIP",
}
FEE_NOTE = {
    0: "非会员完整可听，可拿高音质",
    1: "非会员只有 30–45 秒试听",
    4: "要单独买数字专辑，VIP 不解锁",
    8: "非会员可流播 320k，下载需 VIP",
}


def open_text(path: pathlib.Path):
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8")
    return open(path, "r", encoding="utf-8")


def load_fee(db_path: pathlib.Path) -> dict[int, int]:
    conn = sqlite3.connect(db_path)
    try:
        return {int(r[0]): int(r[1]) for r in conn.execute("select id, fee from songs")}
    finally:
        conn.close()


def song_artists(db_path: pathlib.Path) -> dict[int, list[str]]:
    conn = sqlite3.connect(db_path)
    try:
        out: dict[int, list[str]] = collections.defaultdict(list)
        for sid, name in conn.execute(
            "select sa.song_id, a.name from song_artists sa join artists a on a.id = sa.artist_id"
        ):
            out[int(sid)].append(name)
        return out
    finally:
        conn.close()


def iter_history(events_path: pathlib.Path):
    with open_text(events_path) as f:
        for line in f:
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if e.get("kind") != "history":
                continue
            fields = e.get("fields") or {}
            sid = fields.get("song_id")
            if not sid:
                continue
            yield str(e.get("ts", ""))[:7], int(sid), int(fields.get("sec") or 0)


def fee_dist(counter: collections.Counter) -> dict[str, dict]:
    total = sum(counter.values())
    out = {}
    for fee, value in sorted(counter.items(), key=lambda kv: (kv[0] is None, kv[0])):
        key = "缺失" if fee is None else FEE_LABEL.get(fee, f"fee={fee}")
        out[key] = {
            "value": value,
            "pct": round(value / total * 100, 1) if total else 0.0,
        }
    return out


def fmt_dist(dist: dict[str, dict], unit: str = "") -> str:
    return "  ".join(
        f"{k} {v['value']}{unit} ({v['pct']}%)" for k, v in dist.items()
    )


def fmt_hours(counter: collections.Counter) -> str:
    hours = {k: round(v / 3600, 1) for k, v in counter.items()}
    return fmt_dist(fee_dist(hours), "h")


def latest_likes() -> pathlib.Path | None:
    files = sorted(glob.glob(str(ROOT / "raw/daily/likes/*.json")))
    return pathlib.Path(files[-1]) if files else None


def top100_dist(path: pathlib.Path, key: str) -> tuple[dict, dict] | None:
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    rows = data.get(key) or []
    by_play = collections.Counter()
    by_song = collections.Counter()
    for row in rows:
        song = row.get("song") or {}
        fee = song.get("fee")
        by_play[fee] += int(row.get("playCount") or 0)
        by_song[fee] += 1
    return by_play, by_song


def main() -> int:
    ap = argparse.ArgumentParser(description="按 fee 字段拆解播放账本，估算 VIP 的实际价值")
    ap.add_argument("--db", default=str(ROOT / "raw/meta.sqlite3"))
    ap.add_argument("--events", default=str(ROOT / "rpi-logs/events.jsonl.gz"))
    ap.add_argument("--likes", default=None, help="喜欢歌单快照，默认取 raw/daily/likes 最新一份")
    ap.add_argument("--since", default=None, help="统计窗口起始月，如 2025-07")
    ap.add_argument("--until", default=None, help="统计窗口结束月，如 2026-06")
    ap.add_argument("--json", action="store_true", help="额外输出一份 JSON（stdout）")
    args = ap.parse_args()

    db_path = pathlib.Path(args.db)
    events_path = pathlib.Path(args.events)
    fee_of = load_fee(db_path)

    month_events = collections.Counter()
    month_sec = collections.Counter()
    month_fee_sec: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    month_fee_plays: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    song_sec = collections.Counter()
    song_max_sec = collections.Counter()
    song_fee: dict[int, int | None] = {}

    for month, sid, sec in iter_history(events_path):
        fee = fee_of.get(sid)
        song_fee[sid] = fee
        month_events[month] += 1
        month_sec[month] += sec
        month_fee_sec[month][fee] += sec
        month_fee_plays[month][fee] += 1
        song_sec[sid] += sec
        song_max_sec[sid] = max(song_max_sec[sid], sec)

    if not month_events:
        print("没有读到 history 事件", file=sys.stderr)
        return 1

    # 统计窗口：默认取最近 12 个“事件数 >= 100”的月份
    if args.since or args.until:
        months = [m for m in sorted(month_events) if m]
    else:
        active = [m for m in sorted(month_events) if month_events[m] >= 100]
        months = active[-12:] if active else sorted(month_events)[-12:]
    if args.since:
        months = [m for m in months if m >= args.since]
    if args.until:
        months = [m for m in months if m <= args.until]

    def merge(counter_by_month: dict[str, collections.Counter], months: list[str]):
        total = collections.Counter()
        for m in months:
            total.update(counter_by_month[m])
        return total

    window_plays = merge(month_fee_plays, months)
    window_sec = merge(month_fee_sec, months)
    all_plays = merge(month_fee_plays, list(month_events))
    all_sec = merge(month_fee_sec, list(month_events))

    print("=" * 72)
    print("一、fee 分布（库内全部歌曲）")
    print("=" * 72)
    all_songs = collections.Counter(fee_of.values())
    for label, d in fee_dist(all_songs).items():
        print(f"  {label:<20} {d['value']:>6} 首 ({d['pct']}%)")

    print()
    print("=" * 72)
    print("二、播放账本（history 事件的 sec 累加）")
    print("=" * 72)
    print(f"  全期：{sum(all_plays.values())} 次事件，{sum(all_sec.values()) / 3600:.1f} 小时")
    print(f"  按播放次数：{fmt_dist(fee_dist(all_plays))}")
    print(f"  按聆听时长：{fmt_hours(all_sec)}")
    print(f"  窗口 {months[0]} ~ {months[-1]}：{sum(window_plays.values())} 次事件，"
          f"{sum(window_sec.values()) / 3600:.1f} 小时")
    print(f"  按播放次数：{fmt_dist(fee_dist(window_plays))}")
    print(f"  按聆听时长：{fmt_hours(window_sec)}")

    print()
    print("=" * 72)
    print("三、当前收藏与官方 Top100")
    print("=" * 72)
    likes_path = pathlib.Path(args.likes) if args.likes else latest_likes()
    if likes_path and likes_path.exists():
        ids = json.loads(likes_path.read_text(encoding="utf-8")).get("ids") or []
        liked = collections.Counter(fee_of.get(int(i)) for i in ids)
        print(f"  喜欢歌单 {likes_path.name}：{len(ids)} 首")
        for label, d in fee_dist(liked).items():
            print(f"    {label:<20} {d['value']:>6} 首 ({d['pct']}%)")
    else:
        print("  没找到喜欢歌单快照")

    for path, key, name in [
        (ROOT / "raw/record-all.json", "allData", "全期听歌排行 Top100"),
        (ROOT / "raw/record-week.json", "weekData", "本周听歌排行 Top100"),
    ]:
        got = top100_dist(path, key)
        if not got:
            continue
        by_play, by_song = got
        print(f"  {name}：")
        print(f"    按播放次数：{fmt_dist(fee_dist(by_play))}")
        print(f"    按歌曲数：  {fmt_dist(fee_dist(by_song))}")

    print()
    print("=" * 72)
    print("四、VIP 专属曲库（fee=1）到底听了多深")
    print("=" * 72)
    vip_songs = [sid for sid, fee in song_fee.items() if fee == 1]
    vip_sec = sum(song_sec[sid] for sid in vip_songs)
    beyond = [sid for sid in vip_songs if song_max_sec.get(sid, 0) > 45]
    print(f"  fee=1 曲目 {len(vip_songs)} 首，累计 {vip_sec / 3600:.1f} 小时")
    print(f"  其中曾完整听过（单次 >45 秒）{len(beyond)} 首，占 {len(beyond) / max(len(vip_songs), 1) * 100:.0f}%")
    for th in (300, 600, 1800):
        chosen = [sid for sid in vip_songs if song_sec[sid] >= th]
        print(f"  累计 >= {th // 60:>2} 分钟：{len(chosen):>3} 首，"
              f"{sum(song_sec[sid] for sid in chosen) / 3600:.1f} 小时")

    artists = song_artists(db_path)
    artist_sec = collections.Counter()
    for sid in vip_songs:
        for name in artists.get(sid, ["未知"]):
            artist_sec[name] += song_sec[sid]
    print("  fee=1 时长最高的作者：")
    for name, sec in artist_sec.most_common(8):
        print(f"    {name:<20} {sec / 3600:.1f}h")

    print("  fee=1 时长最高的单曲：")
    conn = sqlite3.connect(db_path)
    names = {int(r[0]): r[1] for r in conn.execute("select id, name from songs")}
    conn.close()
    for sid, sec in sorted(((s, song_sec[s]) for s in vip_songs), key=lambda x: -x[1])[:8]:
        print(f"    {names.get(sid, sid):<40} {sec / 3600:.1f}h")

    print()
    print("=" * 72)
    print("五、口径提醒")
    print("=" * 72)
    for fee, note in FEE_NOTE.items():
        print(f"  fee={fee}：{note}")
    print("  · fee=4 的时长不计入“VIP 能救回来”的部分，它要买专辑。")
    print("  · 30–45 秒试听是匿名接口的实测结果，登录非会员可能略有差异。")
    print("  · 想复核具体歌曲，跑 scripts/vip_privilege_probe.js <song_id...>。")

    if args.json:
        print()
        print(json.dumps({
            "window": {"months": months, "hours": round(sum(window_sec.values()) / 3600, 2)},
            "all": {
                "plays": fee_dist(all_plays),
                "hours": fee_dist(all_sec),
            },
            "window_dist": {
                "plays": fee_dist(window_plays),
                "hours": fee_dist(window_sec),
            },
            "vip_only": {
                "songs": len(vip_songs),
                "hours": round(vip_sec / 3600, 2),
                "full_played_songs": len(beyond),
                "songs_ge_5min": sum(1 for s in vip_songs if song_sec[s] >= 300),
                "songs_ge_30min": sum(1 for s in vip_songs if song_sec[s] >= 1800),
            },
        }, ensure_ascii=False, indent=2))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
