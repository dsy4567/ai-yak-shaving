#!/usr/bin/env python3
"""采集网易云「全部播放记录」逐条历史，追加到本地 JSONL。

只依赖本机已登录的 NeteaseCloudMusicApi（默认 127.0.0.1:3000）和已应用的
realtime_song_play_record_history_list.js 补丁。

用法：
    python3 collect_history.py                 # 全量回溯，去重追加
    python3 collect_history.py --max-pages 2   # 只抓两页，试跑
    python3 collect_history.py --since 2026-09-01
"""
import argparse
import datetime
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "http://127.0.0.1:3000"
HERE = pathlib.Path(__file__).resolve().parent
DEFAULT_OUT = HERE.parent / "raw" / "device-play-record" / "history" / "events.jsonl"
TZ = datetime.timezone(datetime.timedelta(hours=8))


def parse_since(value: str) -> int:
    """把 YYYY-MM-DD 或 epoch 秒转成 epoch 秒。"""
    try:
        return int(value)
    except ValueError:
        day = datetime.date.fromisoformat(value)
        return int(datetime.datetime(day.year, day.month, day.day, tzinfo=TZ).timestamp())


def get_json(url: str, retries: int = 3) -> dict:
    last = None
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(url, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise SystemExit(
                    "HTTP 404：路由不存在。请确认 API 已应用 "
                    "realtime_song_play_record_history_list.js 补丁并重启。"
                ) from e
            last = e
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            last = e
        if attempt < retries:
            wait = 2 ** (attempt - 1)
            print(f"  请求失败（{last}），{wait}s 后重试 {attempt}/{retries}")
            time.sleep(wait)
    raise SystemExit(f"请求失败：{url}\n{last}")


def check_login(api: str) -> None:
    payload = get_json(f"{api}/login/status")
    data = payload.get("data") or payload
    profile = data.get("profile") or {}
    if data.get("code") != 200 or not profile.get("userId"):
        raise SystemExit("未登录：请先让本地 API 获得登录态，再运行采集。")
    print(f"登录态：{profile.get('nickname')} (uid {profile.get('userId')})")


def record_key(rec: dict) -> str:
    device = rec.get("deviceId") or rec.get("deviceName") or ""
    return f"{rec.get('songId')}\t{rec.get('playTime')}\t{device}"


def load_seen(path: pathlib.Path):
    """读已有记录，同时算出累计时间范围。"""
    seen = set()
    min_ts = max_ts = None
    min_date = max_date = None
    if not path.exists():
        return seen, min_ts, max_ts, min_date, max_date
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
                seen.add(record_key(rec))
            except (json.JSONDecodeError, TypeError):
                continue
            ts = int(rec.get("playTime") or 0)
            if ts:
                min_ts = ts if min_ts is None else min(min_ts, ts)
                max_ts = ts if max_ts is None else max(max_ts, ts)
            d = rec.get("date") or ""
            if d:
                min_date = d if min_date is None else min(min_date, d)
                max_date = d if max_date is None else max(max_date, d)
    return seen, min_ts, max_ts, min_date, max_date


def fetch_page(api: str, size: int, cursor: str) -> dict:
    params = {
        "size": size,
        "songId": 0,
        "artistId": 0,
        "filterStartTime": "",
    }
    if cursor:
        params["cursor"] = cursor
    url = f"{api}/realtime/song/play/record/history/list?" + urllib.parse.urlencode(params)
    payload = get_json(url)
    if payload.get("code") != 200:
        raise SystemExit(f"接口返回异常：{json.dumps(payload, ensure_ascii=False)[:300]}")
    data = payload.get("data") or {}
    return data


def fmt_time(ts: int) -> str:
    return datetime.datetime.fromtimestamp(ts, tz=TZ).strftime("%Y-%m-%d %H:%M:%S")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default=API, help="本地 API 根地址")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="输出 JSONL")
    ap.add_argument("--size", type=int, default=100, help="每页条数，默认 100")
    ap.add_argument("--max-pages", type=int, default=0, help="最多抓几页，0 表示不限")
    ap.add_argument("--sleep", type=float, default=0.8, help="翻页间隔秒数")
    ap.add_argument("--since", default="", help="只抓到该日期（YYYY-MM-DD）为止")
    args = ap.parse_args()

    since = parse_since(args.since) if args.since else 0
    check_login(args.api)

    out = pathlib.Path(args.out).expanduser().resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    seen, min_ts, max_ts, min_date, max_date = load_seen(out)
    before = len(seen)
    print(f"输出：{out}")
    print(f"已有记录：{before}")

    cursor = ""
    pages = fetched = new = 0
    reason = "unknown"

    while True:
        if args.max_pages and pages >= args.max_pages:
            reason = "max-pages"
            break

        data = fetch_page(args.api, args.size, cursor)
        records = data.get("records") or []
        page = data.get("page") or {}
        pages += 1
        fetched += len(records)

        fresh = []
        for rec in records:
            key = record_key(rec)
            if key in seen:
                continue
            seen.add(key)
            fresh.append(rec)
            ts = int(rec.get("playTime") or 0)
            if ts:
                min_ts = ts if min_ts is None else min(min_ts, ts)
                max_ts = ts if max_ts is None else max(max_ts, ts)
            d = rec.get("date") or ""
            if d:
                min_date = d if min_date is None else min(min_date, d)
                max_date = d if max_date is None else max(max_date, d)

        if fresh:
            with out.open("a", encoding="utf-8") as f:
                for rec in fresh:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
                f.flush()
                os.fsync(f.fileno())
            new += len(fresh)

        oldest = min((int(r.get("playTime") or 0) for r in records), default=0)
        print(
            f"页 {pages}: 抓取 {len(records)}，新增 {len(fresh)}，"
            f"最早 {fmt_time(oldest) if oldest else '-'}，more={page.get('more')}"
        )

        next_cursor = str(page.get("cursor") or "")
        if not page.get("more"):
            reason = "more=false"
            break
        if not records:
            reason = "empty-page"
            break
        if not next_cursor or next_cursor == cursor:
            reason = "cursor-not-advancing"
            break
        if cursor and next_cursor >= cursor:
            reason = "cursor-not-decreasing"
            break
        if since and oldest and oldest < since:
            reason = "since"
            break

        cursor = next_cursor
        time.sleep(args.sleep)

    state = {
        "last_run": datetime.datetime.now(tz=TZ).isoformat(timespec="seconds"),
        "api": args.api,
        "size": args.size,
        "pages": pages,
        "fetched": fetched,
        "new": new,
        "total": len(seen),
        "before": before,
        "min_play_time": min_ts,
        "max_play_time": max_ts,
        "min_time": fmt_time(min_ts) if min_ts else None,
        "max_time": fmt_time(max_ts) if max_ts else None,
        "min_date": min_date,
        "max_date": max_date,
        "stopped_reason": reason,
    }
    state_path = out.with_name("collector-state.json")
    tmp = state_path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, state_path)

    print(
        f"完成：{pages} 页，抓取 {fetched} 条，新增 {new} 条，"
        f"累计 {len(seen)} 条（{reason}）"
    )
    print(f"状态：{state_path}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
