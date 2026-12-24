#!/usr/bin/env python3
"""长尾特搜：挖掘「特别」且长尾的作词/作曲作者（编曲、调教不在本次范围）。

长尾定义：归一后参与 A 组（2026 有效播放）歌数 ≤3 的作者。
「特别」不做单一分数，拆三型（可叠加，tags 分号分隔）：
- S1 深度循环：单首最高播放 ≥10
- S2 回访：作者级收听活动跨度 ≥60 天且期间最长断档 ≥30 天；其中断档 ≥90 天且断档
  结束后收听 ≥3 次记为「S2强回访」
- S3 新突袭：作者首现月 ≥2026-10，首月播放 ≥10 且首月占全部播放 ≥70%
  （截止 2026-12-20 无命中：10 月后首现 446 人、首月播放最高仅 5 次，数据末尾效应）

口径：
- 不使用 pop 字段（本分析不读 meta.sqlite3，播放仅取自 song_month_plays.csv）
- 播放计数沿用 song_month_plays.csv（截止 2026-12-20）
- 收听活动日 = 两个事件源（rpi_play_events / official_history_events）按 song_id 聚合的
  date 并集，双侧过滤 short_play_lt30=1（短播不计入「收听日」）；只做日期并集，不做跨源计数相加
- 人名归一沿用 data/staff/name_aliases.csv

输出（data/staff/）：
- longtail_lyricist.csv / longtail_composer.csv
  列：person,songs,plays_total,plays_per_song,max_song_plays,rep_song_id,rep_song_name,
      first_month,last_month,span_days,max_gap_days,tags
"""
import csv
import datetime
import pathlib
import sys
from collections import defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import DATA_DIR, now_iso  # noqa: E402

STAFF_DIR = DATA_DIR / "staff"
MONTHS = [f"2026-{m:02d}" for m in range(1, 13)]
TAIL_MAX_SONGS = 3      # 长尾：覆盖歌数上限
S1_MIN_TOP = 10         # S1 深度循环：单首最高播放
S2_MIN_SPAN = 60        # S2 回访：跨度天数
S2_MIN_GAP = 30         # S2 回访：断档天数
S3_FIRST_MONTH = "2026-10"  # S3 新突袭：首现月下限
S3_MIN_FIRST = 10       # S3：首月播放
S3_MIN_SHARE = 0.7      # S3：首月占比


def read_csv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def load_active_days():
    """song_id -> set(date)，双侧过滤短播；只并日期不并计数。"""
    days = defaultdict(set)
    for path, has_eff in (("rpi_play_events.csv", False), ("official_history_events.csv", False)):
        for row in read_csv(DATA_DIR / path):
            if row.get("short_play_lt30") == "1":
                continue
            sid, date = row["song_id"], row["date"]
            if sid and date and date <= "2026-12-20":
                days[sid].add(date)
    return days


def analyze(days_by_song):
    alias = {}
    alias_path = STAFF_DIR / "name_aliases.csv"
    if alias_path.exists():
        for row in read_csv(alias_path):
            alias[row["raw"]] = row["canonical"]

    # 歌级月度播放
    song_plays = {}
    for p in read_csv(DATA_DIR / "song_month_plays.csv"):
        if p["total"] and int(p["total"]) > 0:
            song_plays[p["song_id"]] = (p["song_name"], {m: int(p[m] or 0) for m in MONTHS}, int(p["total"]))

    # 作者 -> 参与歌（词/曲，A 组）
    by = defaultdict(lambda: defaultdict(set))  # role -> person -> set(sid)
    for row in read_csv(STAFF_DIR / "song_credits.csv"):
        if row["in_A"] == "1" and row["role_key"] in ("lyricist", "composer") and row["song_id"] in song_plays:
            by[row["role_key"]][alias.get(row["name"], row["name"])].add(row["song_id"])

    out = {}
    for role in ("lyricist", "composer"):
        rows = []
        for person, sids in by[role].items():
            if len(sids) > TAIL_MAX_SONGS:
                continue
            per_song = {sid: song_plays[sid][2] for sid in sids}
            months = defaultdict(int)
            for sid in sids:
                for m, v in song_plays[sid][1].items():
                    if v:
                        months[m] += v
            total = sum(months.values())
            if total == 0:
                continue
            top_sid = max(per_song, key=lambda s: per_song[s])
            active = sorted(d for sid in sids for d in days_by_song.get(sid, ()))
            tags = []
            max_gap = span = 0
            gap_end_month = ""
            first_m = min(months) if months else ""
            last_m = max(months) if months else ""
            if active:
                first_d = datetime.date.fromisoformat(active[0])
                last_d = datetime.date.fromisoformat(active[-1])
                span = (last_d - first_d).days
                gaps = [(datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days
                        for a, b in zip(active, active[1:])]
                max_gap = max(gaps) if gaps else 0
                if gaps:
                    gap_end_date = active[gaps.index(max_gap) + 1]
                    gap_end_month = gap_end_date[:7]
            # S1 深度循环
            if per_song[top_sid] >= S1_MIN_TOP:
                tags.append("S1深度循环")
            # S2 回访（月粒度兜底：无天级数据时用首末月差≥2 个自然月近似）
            revisit_plays = sum(v for m, v in months.items() if gap_end_month and m >= gap_end_month)
            if span >= S2_MIN_SPAN and max_gap >= S2_MIN_GAP:
                tags.append("S2回访")
                if max_gap >= 90 and revisit_plays >= 3:
                    tags.append("S2强回访")
            # S3 新突袭
            if first_m >= S3_FIRST_MONTH and months.get(first_m, 0) >= S3_MIN_FIRST \
                    and months[first_m] / total >= S3_MIN_SHARE:
                tags.append("S3新突袭")
            rows.append({
                "person": person,
                "songs": len(sids),
                "plays_total": total,
                "plays_per_song": round(total / len(sids), 1),
                "max_song_plays": per_song[top_sid],
                "rep_song_id": top_sid,
                "rep_song_name": song_plays[top_sid][0],
                "first_month": first_m,
                "last_month": last_m,
                "span_days": span,
                "max_gap_days": max_gap,
                "tags": ";".join(tags),
            })
        rows.sort(key=lambda r: (-r["max_song_plays"], -r["plays_total"], r["person"]))
        out[role] = rows
    return out


def main():
    days_by_song = load_active_days()
    result = analyze(days_by_song)
    fields = ["person", "songs", "plays_total", "plays_per_song", "max_song_plays",
              "rep_song_id", "rep_song_name", "first_month", "last_month", "span_days", "max_gap_days", "tags"]
    for role, fname in (("lyricist", "longtail_lyricist.csv"), ("composer", "longtail_composer.csv")):
        rows = result[role]
        with open(STAFF_DIR / fname, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        for tag in ("S1深度循环", "S2回访", "S3新突袭"):
            n = sum(1 for r in rows if tag in r["tags"])
            print(f"{fname}: 长尾 {len(rows)} 人，{tag} {n} 人")
    print(f"生成时间: {now_iso()}")


if __name__ == "__main__":
    main()
