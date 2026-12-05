#!/usr/bin/env python3
"""抓取网易云「听歌足迹」月报，落盘到 raw/official/month-YYYY-MM.json。

依赖本机已登录的 NeteaseCloudMusicApi（默认 127.0.0.1:3000）。
用法：
    python3 fetch_official.py            # 抓 2026 全年
    python3 fetch_official.py 2025 2026
"""
import calendar
import datetime
import json
import pathlib
import sys
import urllib.request

API = "http://127.0.0.1:3000"
OUT = pathlib.Path(__file__).resolve().parent.parent / "raw" / "official"
TZ = datetime.timezone(datetime.timedelta(hours=8))


def month_end_ms(year: int, month: int) -> int:
    last = calendar.monthrange(year, month)[1]
    return int(datetime.datetime(year, month, last, tzinfo=TZ).timestamp() * 1000)


def fetch_month(year: int, month: int) -> dict:
    url = f"{API}/listen/data/report?type=month&endTime={month_end_ms(year, month)}"
    with urllib.request.urlopen(url, timeout=30) as resp:
        return json.load(resp)


def main() -> None:
    years = [int(x) for x in sys.argv[1:]] or [2026]
    OUT.mkdir(parents=True, exist_ok=True)
    for year in years:
        for month in range(1, 13):
            payload = fetch_month(year, month)
            data = payload.get("data") or {}
            if not data:
                print(f"{year}-{month:02d} 无数据")
                continue
            path = OUT / f"month-{year}-{month:02d}.json"
            path.write_text(json.dumps(payload, ensure_ascii=False, indent=1))
            lt = data.get("listenTimeBlock") or {}
            dist = data.get("listenTimeDistributionBlock") or {}
            wall = data.get("wallpaperBlock") or {}
            top = data.get("topSongBlock") or {}
            print(
                f"{year}-{month:02d} 分钟={lt.get('playDuration')} "
                f"天数={dist.get('listenDays')} 歌曲={wall.get('songCount')} "
                f"top={top.get('songName')} {top.get('playCount')}次"
            )


if __name__ == "__main__":
    main()
