#!/usr/bin/env python3
"""校验各数据源并生成 data/source_inventory.json。

只读原始数据与 data/official/ 快照，输出盘点、条数、日期范围、去重与校验摘要。
全局截止线：date <= 2026-12-20（Asia/Shanghai）。
"""
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C

TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")


def file_meta(path: pathlib.Path) -> dict:
    if not path.exists():
        return {"path": C.rel(path), "exists": False}
    return {
        "path": C.rel(path),
        "exists": True,
        "size_bytes": path.stat().st_size,
        "mtime": C.datetime.datetime.fromtimestamp(path.stat().st_mtime, C.TZ)
        .replace(microsecond=0)
        .isoformat(),
        "sha256": C.sha256_file(path),
    }


def count_lines(path: pathlib.Path) -> int:
    n = 0
    with open(path, "rb") as f:
        for _ in f:
            n += 1
    return n


def inventory_s1() -> dict:
    acts = file_meta(C.RPI_ACTIONS)
    runs = file_meta(C.RPI_RUNS)
    gz = file_meta(C.RPI_EVENTS_GZ)
    meta = file_meta(C.RPI_SONG_META)

    total_lines = play_rows = play_2026 = play_2026_le_cutoff = 0
    dup_ids = 0
    seen = set()
    missing_sec_2026 = 0
    bad_ts = 0
    min_ts = max_ts = None
    ts_2026_min = ts_2026_max = None
    for line in open(C.RPI_ACTIONS, encoding="utf-8"):
        total_lines += 1
        r = json.loads(line)
        if r.get("action") != "play_track":
            continue
        play_rows += 1
        ts = r.get("ts") or ""
        eid = f"{r.get('run')}|{r.get('seq')}"
        if eid in seen:
            dup_ids += 1
        else:
            seen.add(eid)
        if not TS_RE.match(ts):
            bad_ts += 1
            continue
        min_ts = ts if min_ts is None or ts < min_ts else min_ts
        max_ts = ts if max_ts is None or ts > max_ts else max_ts
        date = ts[:10]
        if date >= C.YEAR_START_STR and date <= C.CUTOFF_STR:
            play_2026_le_cutoff += 1
            if r.get("listened_sec") is None:
                missing_sec_2026 += 1
        if date.startswith("2026"):
            play_2026 += 1
            ts_2026_min = ts if ts_2026_min is None or ts < ts_2026_min else ts_2026_min
            ts_2026_max = ts if ts_2026_max is None or ts > ts_2026_max else ts_2026_max

    acts.update({
        "lines": total_lines,
        "play_track_rows": play_rows,
        "play_track_rows_2026": play_2026,
        "play_track_rows_2026_le_cutoff": play_2026_le_cutoff,
        "play_track_rows_after_cutoff": play_2026 - play_2026_le_cutoff,
        "play_track_unique_event_ids": len(seen),
        "play_track_duplicate_event_ids": dup_ids,
        "play_track_bad_ts": bad_ts,
        "play_track_min_ts": min_ts,
        "play_track_max_ts": max_ts,
        "play_track_2026_min_ts": ts_2026_min,
        "play_track_2026_max_ts": ts_2026_max,
        "play_track_2026_le_cutoff_missing_listened_sec": missing_sec_2026,
    })

    run_rows = 0
    run_states = {}
    for line in open(C.RPI_RUNS, encoding="utf-8"):
        r = json.loads(line)
        run_rows += 1
        st = r.get("state")
        run_states[st] = run_states.get(st, 0) + 1
    runs.update({"lines": run_rows, "states": run_states})

    gz.update({"uncompressed_lines": count_lines(C.RPI_EVENTS_GZ)})

    meta_info = {"count": None}
    if C.RPI_SONG_META.exists():
        data = json.load(open(C.RPI_SONG_META, encoding="utf-8"))
        meta_info = {"count": len(data)}
    meta.update(meta_info)

    return {
        "description": "树莓派日志（S1）：actions.jsonl play_track 为主表口径",
        "files": [acts, runs, gz, meta],
    }


def _parse_report_file(path: pathlib.Path, report_type: str) -> dict:
    raw = json.load(open(path, encoding="utf-8"))
    data = raw.get("data") or {}
    meta = file_meta(path)
    lt = data.get("listenTimeBlock") or {}
    dist = data.get("listenTimeDistributionBlock") or {}
    wal = data.get("wallpaperBlock") or {}
    has_data = lt.get("playDuration") is not None
    periods = {x.get("period"): x.get("duration") for x in lt.get("circleTimePeriodDurations") or []}
    details = dist.get("durationDetails") or []
    daily_sum = sum((d.get("duration") or 0) for d in details)
    period_sum = sum((v or 0) for v in periods.values())
    play_min = lt.get("playDuration")
    active_days = sum(1 for d in details if (d.get("duration") or 0) > 0)
    entry = {
        **meta,
        "has_data": bool(has_data),
        "type": data.get("type"),
        "start_date": C.ms_to_date(data["startTime"]).isoformat() if data.get("startTime") else None,
        "play_minutes": play_min,
        "listen_days": dist.get("listenDays"),
        "song_count": wal.get("songCount"),
        "daily_rows": len(details),
        "active_days_from_daily": active_days,
        "checks": {
            "period_sum_equals_play_duration": period_sum == play_min if has_data else None,
            "daily_sum_equals_play_duration": daily_sum == play_min if has_data else None,
            "dist_play_duration_equals_play_duration": (
                dist.get("playDuration") == play_min if has_data else None
            ),
            "listen_days_equals_active_daily": (
                dist.get("listenDays") == active_days if has_data else None
            ),
        },
    }
    if data.get("startTime") and data.get("endTime"):
        # 月报与周报的 endTime 都是区间最后一天 00:00（日期闭区间）
        entry["end_date"] = C.ms_to_date(data["endTime"]).isoformat()
        if report_type == "week":
            entry["checks"]["filename_matches_range"] = (
                path.name == f"week-{entry['start_date']}_{entry['end_date']}.json"
            )
            entry["checks"]["range_is_7_days"] = (
                C.ms_to_date(data["endTime"]) - C.ms_to_date(data["startTime"])
            ).days == 6
        else:
            entry["checks"]["range_is_full_month"] = (
                C.ms_to_date(data["endTime"]).year,
                C.ms_to_date(data["endTime"]).month,
            ) == (C.ms_to_date(data["startTime"]).year, C.ms_to_date(data["startTime"]).month)
    return entry


def inventory_s2() -> dict:
    files = []
    for path in sorted(C.OFFICIAL_DIR.glob("month-*.json")):
        files.append(_parse_report_file(path, "month"))
    return {
        "description": "官方月度报告（S2）：月级聚合，单位分钟；空壳月份 has_data=false",
        "files": files,
    }


def inventory_s2b() -> dict:
    files = []
    for path in sorted(C.OFFICIAL_DIR.glob("week-*.json")):
        files.append(_parse_report_file(path, "week"))
    return {
        "description": "官方周报（S2b）：周级聚合（周日至周六），单位分钟",
        "files": files,
    }


def inventory_s3() -> dict:
    ev = file_meta(C.HISTORY_EVENTS)
    total = le_cutoff = after_cutoff = dup = 0
    bad_key = 0
    date_mismatch = 0
    tag_mismatch = 0
    missing_song_data = 0
    seen = set()
    dates = []
    dates_in_window = []
    effective_all = 0
    effective_window = 0
    device_counts = {}
    device_counts_window = {}
    min_time = max_time = None
    for line in open(C.HISTORY_EVENTS, encoding="utf-8"):
        r = json.loads(line)
        total += 1
        song_id = r.get("songId")
        play_time = r.get("playTime")
        device_id = r.get("deviceId")
        if song_id is None or play_time is None or device_id is None:
            bad_key += 1
        key = (song_id, play_time, device_id)
        if key in seen:
            dup += 1
        else:
            seen.add(key)

        dt = C.datetime.datetime.fromtimestamp(play_time, C.TZ)
        local_date = dt.strftime("%Y-%m-%d")
        if local_date != r.get("date"):
            date_mismatch += 1
        dates.append(local_date)
        if min_time is None or dt < min_time:
            min_time = dt
        if max_time is None or dt > max_time:
            max_time = dt

        eff = bool(r.get("effective"))
        if eff:
            effective_all += 1
        tags = [t.get("tag") for t in (r.get("tags") or [])]
        if eff == ("播放不足30s" in tags):
            tag_mismatch += 1

        name = r.get("deviceName") or ""
        cat = "web" if ("网页" in name or "web" in name.lower()) else "phone"
        device_counts[cat] = device_counts.get(cat, 0) + 1

        if local_date <= C.CUTOFF_STR:
            le_cutoff += 1
            dates_in_window.append(local_date)
            if eff:
                effective_window += 1
            device_counts_window[cat] = device_counts_window.get(cat, 0) + 1
            if not r.get("songData"):
                missing_song_data += 1
        else:
            after_cutoff += 1

    ev.update({
        "total_rows": total,
        "rows_le_cutoff": le_cutoff,
        "rows_after_cutoff": after_cutoff,
        "duplicate_keys": dup,
        "missing_key_rows": bad_key,
        "date_vs_playtime_mismatch": date_mismatch,
        "tag_vs_effective_mismatch": tag_mismatch,
        "rows_le_cutoff_missing_songData": missing_song_data,
        "unique_keys": len(seen),
        "min_date": min(dates) if dates else None,
        "max_date": max(dates) if dates else None,
        "rows_le_cutoff_min_date": min(dates_in_window) if dates_in_window else None,
        "rows_le_cutoff_max_date": max(dates_in_window) if dates_in_window else None,
        "min_time": min_time.strftime("%Y-%m-%d %H:%M:%S") if min_time else None,
        "max_time": max_time.strftime("%Y-%m-%d %H:%M:%S") if max_time else None,
        "effective_all": effective_all,
        "effective_le_cutoff": effective_window,
        "device_counts_all": device_counts,
        "device_counts_le_cutoff": device_counts_window,
    })

    state = {}
    if C.COLLECTOR_STATE.exists():
        raw = json.load(open(C.COLLECTOR_STATE, encoding="utf-8"))
        state = {k: raw.get(k) for k in (
            "last_run", "total", "new", "pages", "min_time", "max_time",
            "min_date", "max_date", "stopped_reason",
        )}
    return {
        "description": "官方逐条播放记录（S3）：playTime 为播放结束时间；date <= 2026-12-20 截断",
        "files": [ev],
        "collector_state_summary": state,
    }


def inventory_aux() -> dict:
    items = []
    for path in [C.META_DB, C.OFFICIAL_ANNUAL_DIR]:
        if path.is_dir():
            for p in sorted(path.glob("annual-*.json")):
                items.append({**file_meta(p), "role": "A2 官方年度报告"})
        else:
            items.append({**file_meta(path), "role": "A1 当前状态歌曲元数据库"})
    return {"description": "辅助源：A1 元数据、A2 官方年度报告（只登记，不解析）", "files": items}


def main():
    data = {
        "generated_at": C.now_iso(),
        "generated_by": "scripts/inventory.py",
        "cutoff_date": C.CUTOFF_STR,
        "timezone": "Asia/Shanghai",
        "sources": {
            "S1": inventory_s1(),
            "S2": inventory_s2(),
            "S2b": inventory_s2b(),
            "S3": inventory_s3(),
            "A1_A2": inventory_aux(),
        },
    }
    out = C.DATA_DIR / "source_inventory.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}")

    s1 = data["sources"]["S1"]["files"][0]
    s3 = data["sources"]["S3"]["files"][0]
    print(f"S1 play_track: {s1['play_track_rows']} 条（2026 截至 {C.CUTOFF_STR}: {s1['play_track_rows_2026_le_cutoff']}）")
    print(f"S3 official_history: {s3['total_rows']} 条（<= 截止线 {s3['rows_le_cutoff']}，截断 {s3['rows_after_cutoff']}，重复 {s3['duplicate_keys']}）")
    for tag in ("S2", "S2b"):
        files = data["sources"][tag]["files"]
        valid = sum(1 for f in files if f["has_data"])
        print(f"{tag}: {len(files)} 个文件，有数据 {valid} 个")
        for f in files:
            bad = [k for k, v in f["checks"].items() if v is False]
            if bad:
                print(f"  ! {f['path']} 校验未过: {bad}")


if __name__ == "__main__":
    main()
