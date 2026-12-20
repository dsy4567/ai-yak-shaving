#!/usr/bin/env python3
"""抓取网易云官方周报并落盘到 data/official/。

接口：GET /listen/data/report?type=week&endTime=<周六 00:00 的时间戳>
说明：endTime 按接口文档为「每周周六 0 点」，返回的 data.startTime/endTime
      标注该周起止日期；无数据的周只有 type/startTime/endTime，默认跳过不落盘。

用法：
    python3 scripts/fetch_official_weekly.py
    python3 scripts/fetch_official_weekly.py --start 2026-06-07 --end 2026-09-03
"""
import argparse
import datetime
import json
import pathlib
import urllib.request

API = "http://127.0.0.1:3000"
TZ = datetime.timezone(datetime.timedelta(hours=8))
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "official"


def saturday_ms(day: datetime.date) -> int:
    dt = datetime.datetime(day.year, day.month, day.day, tzinfo=TZ)
    return int(dt.timestamp() * 1000)


def saturdays(start: datetime.date, end: datetime.date):
    """返回覆盖 [start, end] 的周报周六 endTime 日期序列。"""
    d = start + datetime.timedelta(days=(5 - start.weekday()) % 7)
    while d - datetime.timedelta(days=6) <= end:
        yield d
        d += datetime.timedelta(days=7)


def fetch_week(saturday: datetime.date, api: str) -> dict:
    url = f"{api}/listen/data/report?type=week&endTime={saturday_ms(saturday)}"
    with urllib.request.urlopen(url, timeout=20) as resp:
        return json.load(resp)


def is_empty(data: dict) -> bool:
    return not any(v is not None for k, v in data.items() if k not in ("type", "startTime", "endTime"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", default="2026-06-07", help="起始日期 YYYY-MM-DD")
    parser.add_argument("--end", default="2026-09-03", help="结束日期 YYYY-MM-DD")
    parser.add_argument("--api", default=API, help="本地 NeteaseCloudMusicApi 地址")
    args = parser.parse_args()

    start = datetime.date.fromisoformat(args.start)
    end = datetime.date.fromisoformat(args.end)
    OUT.mkdir(parents=True, exist_ok=True)

    for sat in saturdays(start, end):
        payload = fetch_week(sat, args.api)
        data = payload.get("data") or {}
        if payload.get("code") != 200 or not data:
            print(f"{sat} 失败 code={payload.get('code')} msg={payload.get('message')}")
            continue
        if is_empty(data):
            print(f"{sat} 无数据（空壳）")
            continue
        start_dt = datetime.datetime.fromtimestamp(data["startTime"] / 1000, TZ).date()
        end_dt = datetime.datetime.fromtimestamp(data["endTime"] / 1000, TZ).date()
        path = OUT / f"week-{start_dt}_{end_dt}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n")
        lt = data.get("listenTimeBlock") or {}
        dist = data.get("listenTimeDistributionBlock") or {}
        wall = data.get("wallpaperBlock") or {}
        print(
            f"{start_dt}~{end_dt} 保存 {path.name} "
            f"分钟={lt.get('playDuration')} 天数={dist.get('listenDays')} 歌曲={wall.get('songCount')}"
        )


if __name__ == "__main__":
    main()
