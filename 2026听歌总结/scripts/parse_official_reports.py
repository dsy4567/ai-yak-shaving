#!/usr/bin/env python3
"""解析官方月报/周报快照 → data/official_monthly.csv、official_monthly_daily.csv、official_weekly.csv。

口径：
- 来源：data/official/month-2026-*.json 与 week-*.json（只读）。
- 时长字段均为分钟，同时输出小时列；缺失值留空，不用 0 冒充。
- 空壳月份保留一行（has_data=0），不生成逐日行。
- 周报保留 sections 中的 Top 歌/艺人（顶层无 songName/artistName 的周）。
- 所有文件日期都早于截止线 2026-12-20；12 月月报为空壳，由 S3 覆盖。
"""
import csv
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C

COUNT_RE = re.compile(r"(\d+)")

MONTH_COLUMNS = [
    "month", "period_start", "period_end", "has_data",
    "play_minutes", "play_hours", "listen_days", "song_count",
    "early_morning_min", "morning_min", "noon_min", "afternoon_min",
    "night_min", "deep_night_min", "deep_night_share",
    "top_song_name", "top_song_play_count",
    "top_artist_name", "top_artist_play_count",
    "top_genre_name", "top_genres", "top_age", "top_languages",
    "source_file",
]
DAILY_COLUMNS = [
    "date", "month", "duration_min", "podcast_min", "audiobook_min",
    "reach_limit", "source_file",
]
WEEK_COLUMNS = [
    "week_label", "week_start", "week_end", "has_data", "play_minutes", "play_hours",
    "listen_days", "song_count",
    "early_morning_min", "morning_min", "noon_min", "afternoon_min",
    "night_min", "deep_night_min", "deep_night_share",
    "top_song_name", "top_song_play_count",
    "top_artist_name", "top_artist_play_count",
    "top_genre_name", "top_genres", "top_age", "top_languages",
    "source_file",
]
PERIODS = ["early_morning", "morning", "noon", "afternoon", "night", "deep_night"]


def _num(v):
    return "" if v is None else v


def _parse_count(text):
    m = COUNT_RE.search(text or "")
    return int(m.group(1)) if m else ""


def _top_song(data):
    b = data.get("topSongBlock") or {}
    name = b.get("songName")
    cnt = b.get("playCount")
    if name is not None:
        return name, _num(cnt)
    for s in b.get("sections") or []:
        if s.get("type") == "favoriteSong" or s.get("field") == "最多收听":
            return s.get("songName") or "", _parse_count(s.get("text"))
    return "", ""


def _top_artist(data):
    b = data.get("topArtistBlock") or {}
    name = b.get("artistName")
    cnt = b.get("playCount")
    if name is not None:
        return name, _num(cnt)
    for s in b.get("sections") or []:
        if s.get("type") in ("mostPlay", "topN"):
            return s.get("artistName") or "", _parse_count(s.get("text"))
    return "", ""


def _common_blocks(data):
    lt = data.get("listenTimeBlock") or {}
    dist = data.get("listenTimeDistributionBlock") or {}
    wal = data.get("wallpaperBlock") or {}
    style = data.get("topStyleBlock") or {}
    age = data.get("topAgeBlock") or {}
    lang = data.get("topLanguageBlock") or {}

    periods = {p["period"]: p.get("duration") for p in (lt.get("circleTimePeriodDurations") or [])}
    play_min = lt.get("playDuration")
    top_song, top_song_cnt = _top_song(data)
    top_artist, top_artist_cnt = _top_artist(data)
    genres = ";".join(
        f"{s.get('genreName')}:{s.get('percent')}" for s in (style.get("sections") or [])
    )
    ages = ";".join(
        f"{s.get('age')}:{s.get('playSongNum')}" for s in (age.get("sections") or [])
    )
    languages = ";".join(
        f"{s.get('language')}:{s.get('percent')}" for s in (lang.get("sections") or [])
    )
    deep = periods.get("deep_night")
    share = round(deep / play_min, 4) if isinstance(play_min, (int, float)) and play_min else ""
    return {
        "has_data": 1 if play_min is not None else 0,
        "play_minutes": _num(play_min),
        "play_hours": round(play_min / 60, 3) if play_min is not None else "",
        "listen_days": _num(dist.get("listenDays")),
        "song_count": _num(wal.get("songCount")),
        "early_morning_min": _num(periods.get("early_morning")),
        "morning_min": _num(periods.get("morning")),
        "noon_min": _num(periods.get("noon")),
        "afternoon_min": _num(periods.get("afternoon")),
        "night_min": _num(periods.get("night")),
        "deep_night_min": _num(deep),
        "deep_night_share": share,
        "top_song_name": top_song,
        "top_song_play_count": top_song_cnt,
        "top_artist_name": top_artist,
        "top_artist_play_count": top_artist_cnt,
        "top_genre_name": style.get("genreName") or "",
        "top_genres": genres,
        "top_age": ages,
        "top_languages": languages,
    }


def main():
    monthly_rows = []
    daily_rows = []
    weekly_rows = []

    for path in sorted(C.OFFICIAL_DIR.glob("month-*.json")):
        raw = json.load(open(path, encoding="utf-8"))
        data = raw.get("data") or {}
        start = C.ms_to_date(data["startTime"]).isoformat() if data.get("startTime") else ""
        end = C.ms_to_date(data["endTime"]).isoformat() if data.get("endTime") else ""
        month = start[:7] if start else path.stem.split("-")[-2] + "-" + path.stem.split("-")[-1]
        blocks = _common_blocks(data)
        monthly_rows.append({
            "month": month,
            "period_start": start,
            "period_end": end,
            **blocks,
            "source_file": C.rel(path),
        })
        if blocks["has_data"]:
            dist = data.get("listenTimeDistributionBlock") or {}
            for d in dist.get("durationDetails") or []:
                daily_rows.append({
                    "date": d.get("period"),
                    "month": month,
                    "duration_min": _num(d.get("duration")),
                    "podcast_min": _num(d.get("podcastDuration")),
                    "audiobook_min": _num(d.get("audiobookDuration")),
                    "reach_limit": 1 if d.get("reachLimit") else 0,
                    "source_file": C.rel(path),
                })

    for path in sorted(C.OFFICIAL_DIR.glob("week-*.json")):
        raw = json.load(open(path, encoding="utf-8"))
        data = raw.get("data") or {}
        start_dt = C.ms_to_date(data["startTime"])
        # 周报 endTime 即周六（最后一天）00:00，日期闭区间
        end_dt = C.ms_to_date(data["endTime"])
        blocks = _common_blocks(data)
        weekly_rows.append({
            "week_label": f"{start_dt.isoformat()}～{end_dt.isoformat()}",
            "week_start": start_dt.isoformat(),
            "week_end": end_dt.isoformat(),
            **blocks,
            "source_file": C.rel(path),
        })

    monthly_rows.sort(key=lambda x: x["month"])
    daily_rows.sort(key=lambda x: x["date"])
    weekly_rows.sort(key=lambda x: x["week_start"])

    outputs = [
        ("official_monthly.csv", MONTH_COLUMNS, monthly_rows),
        ("official_monthly_daily.csv", DAILY_COLUMNS, daily_rows),
        ("official_weekly.csv", WEEK_COLUMNS, weekly_rows),
    ]
    for name, cols, rows in outputs:
        out = C.DATA_DIR / name
        with open(out, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        print(f"wrote {out}: {len(rows)} 行")


if __name__ == "__main__":
    main()
