#!/usr/bin/env python3
"""跨源覆盖与对账 → data/source_coverage.csv、data/reconciliation.json。

只做口径对照（条数、活跃日、时长、Top 项等）与差异记录，不把不同仪器数值相加。
依赖：先运行 inventory / export / parse 脚本。
截止线：2026-12-20（Asia/Shanghai）。
"""
import csv
import datetime
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C


def read_csv(name):
    with open(C.DATA_DIR / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def to_int(v):
    if v is None or v == "":
        return None
    try:
        return int(float(v))
    except ValueError:
        return None


def to_float(v):
    if v is None or v == "":
        return None
    return float(v)


def load_weeks_daily():
    """从周报 JSON 取逐日时长：date -> {week_label, duration_min}。"""
    out = {}
    for path in sorted(C.OFFICIAL_DIR.glob("week-*.json")):
        raw = json.load(open(path, encoding="utf-8"))
        data = raw.get("data") or {}
        dist = data.get("listenTimeDistributionBlock") or {}
        lt = data.get("listenTimeBlock") or {}
        for d in dist.get("durationDetails") or []:
            date = d.get("period")
            if not date or date > C.CUTOFF_STR:
                continue
            out[date] = {
                "week_file": C.rel(path),
                "week_play_minutes": lt.get("playDuration"),
                "duration_min": d.get("duration") or 0,
            }
    return out


def main():
    rpi_rows = read_csv("rpi_play_events.csv")
    history_rows = read_csv("official_history_events.csv")
    monthly = read_csv("official_monthly.csv")
    daily = read_csv("official_monthly_daily.csv")
    weekly = read_csv("official_weekly.csv")
    weeks_daily = load_weeks_daily()
    inventory = json.load(open(C.DATA_DIR / "source_inventory.json", encoding="utf-8"))

    monthly_by_month = {r["month"]: r for r in monthly}
    monthly_daily_by_date = {r["date"]: r for r in daily}

    # ---- 基础统计 ----
    rpi_by_month = {}
    rpi_by_date = {}
    for r in rpi_rows:
        m = r["date"][:7]
        d = rpi_by_month.setdefault(m, {
            "events": 0, "days": set(), "song_ids": set(),
            "missing_song_id": 0, "listened_sec": 0, "missing_sec": 0,
        })
        d["events"] += 1
        d["days"].add(r["date"])
        if r["song_id"]:
            d["song_ids"].add(r["song_id"])
        else:
            d["missing_song_id"] += 1
        sec = to_int(r["listened_sec"])
        if sec is None:
            d["missing_sec"] += 1
        else:
            d["listened_sec"] += sec
        rpi_by_date[r["date"]] = rpi_by_date.get(r["date"], 0) + 1

    hist_by_month = {}
    hist_by_date = {}
    hist_by_date_eff = {}
    for r in history_rows:
        m = r["date"][:7]
        d = hist_by_month.setdefault(m, {
            "events": 0, "effective": 0, "days": set(), "days_effective": set(),
            "song_ids": set(), "song_ids_effective": set(),
            "devices": {}, "first_date": r["date"], "last_date": r["date"],
        })
        eff = r["effective"] == "1"
        d["events"] += 1
        if eff:
            d["effective"] += 1
            d["days_effective"].add(r["date"])
            d["song_ids_effective"].add(r["song_id"])
        d["days"].add(r["date"])
        d["song_ids"].add(r["song_id"])
        d["devices"][r["device"]] = d["devices"].get(r["device"], 0) + 1
        d["first_date"] = min(d["first_date"], r["date"])
        d["last_date"] = max(d["last_date"], r["date"])
        hist_by_date[r["date"]] = hist_by_date.get(r["date"], 0) + 1
        if eff:
            hist_by_date_eff[r["date"]] = hist_by_date_eff.get(r["date"], 0) + 1

    month_daily_by_month = {}
    for r in daily:
        m = r["month"]
        month_daily_by_month.setdefault(m, []).append(r)

    # ---- 覆盖表（按日） ----
    coverage_rows = []
    day = C.YEAR_START
    while day <= C.CUTOFF_DATE:
        ds = day.isoformat()
        m = ds[:7]
        mon = monthly_by_month.get(m)
        m_has = mon is not None and mon["has_data"] == "1"
        md = monthly_daily_by_date.get(ds)
        wk = weeks_daily.get(ds)
        coverage_rows.append({
            "date": ds,
            "rpi_play_events": rpi_by_date.get(ds, 0),
            "official_month_report": 1 if m_has else 0,
            "official_month_daily_min": md["duration_min"] if md else "",
            "official_week_report": 1 if wk else 0,
            "official_week_daily_min": wk["duration_min"] if wk else "",
            "official_history_events": hist_by_date.get(ds, 0),
            "official_history_effective": hist_by_date_eff.get(ds, 0),
        })
        day += datetime.timedelta(days=1)

    out_cov = C.DATA_DIR / "source_coverage.csv"
    with open(out_cov, "w", encoding="utf-8", newline="") as f:
        cols = list(coverage_rows[0].keys())
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(coverage_rows)

    # ---- 完整性摘要 ----
    s1_info = inventory["sources"]["S1"]["files"][0]
    s3_info = inventory["sources"]["S3"]["files"][0]
    s2_files = inventory["sources"]["S2"]["files"]
    s2b_files = inventory["sources"]["S2b"]["files"]
    valid_months = [f["start_date"][:7] for f in s2_files if f["has_data"]]
    empty_months = [f["start_date"][:7] for f in s2_files if not f["has_data"]]
    anomalies = []

    for f in s2_files:
        if not f["has_data"]:
            continue
        bad = {k: v for k, v in f["checks"].items() if v is False}
        if bad:
            anomalies.append({
                "type": "monthly_block_inconsistency",
                "month": f["start_date"][:7],
                "detail": "; ".join(f"{k}=false" for k in bad),
            })

    # 月报内部：listenTimeDistributionBlock.playDuration vs listenTimeBlock
    for path in sorted(C.OFFICIAL_DIR.glob("month-*.json")):
        data = json.load(open(path, encoding="utf-8")).get("data") or {}
        lt = data.get("listenTimeBlock") or {}
        dist = data.get("listenTimeDistributionBlock") or {}
        if lt.get("playDuration") is None:
            continue
        if lt.get("playDuration") != dist.get("playDuration"):
            month = C.ms_to_date(data["startTime"]).isoformat()[:7]
            anomalies.append({
                "type": "monthly_distribution_duration_mismatch",
                "month": month,
                "detail": (
                    f"listenTimeBlock.playDuration={lt.get('playDuration')} 分钟，"
                    f"listenTimeDistributionBlock.playDuration={dist.get('playDuration')} 分钟，"
                    f"逐日明细合计={sum((d.get('duration') or 0) for d in (dist.get('durationDetails') or []))} 分钟"
                ),
            })

    for f in s2b_files:
        if not f["checks"].get("filename_matches_range", True):
            anomalies.append({
                "type": "weekly_filename_mismatch",
                "detail": f"{f['path']} 与 start/end 不一致",
            })
        if f["checks"].get("dist_play_duration_equals_play_duration") is False:
            anomalies.append({
                "type": "weekly_distribution_duration_mismatch",
                "week": f["path"].split("/")[-1],
                "detail": (
                    f"listenTimeBlock.playDuration={f['play_minutes']} 分钟，"
                    f"listenTimeDistributionBlock.playDuration 与逐日合计不一致"
                ),
            })

    if s3_info["rows_after_cutoff"]:
        anomalies.append({
            "type": "s3_rows_after_cutoff",
            "detail": (
                f"S3 原始 events.jsonl 共 {s3_info['total_rows']} 条，其中 {s3_info['rows_after_cutoff']} 条"
                f"日期为 {s3_info['max_date']}（晚于截止线 {C.CUTOFF_STR}），处理表已剔除"
            ),
        })
    if empty_months:
        anomalies.append({
            "type": "missing_monthly_reports",
            "detail": f"官方月报空壳月份：{', '.join(empty_months)}；对应区间仅用 S3（逐条）覆盖",
        })

    completeness = {
        "cutoff_date": C.CUTOFF_STR,
        "window": [C.YEAR_START_STR, C.CUTOFF_STR],
        "S1": {
            "play_events_window": len(rpi_rows),
            "active_days_window": len(rpi_by_date),
            "first_date": rpi_rows[0]["date"] if rpi_rows else None,
            "last_date": rpi_rows[-1]["date"] if rpi_rows else None,
            "missing_listened_sec": sum(1 for r in rpi_rows if r["listened_sec"] == ""),
            "missing_song_id": sum(1 for r in rpi_rows if r["song_id"] == ""),
            "rows_after_cutoff": s1_info["play_track_rows_after_cutoff"],
        },
        "S2": {
            "files": len(s2_files),
            "valid_months": valid_months,
            "empty_months": empty_months,
        },
        "S2b": {
            "files": len(s2b_files),
            "weeks": [
                {
                    "week": f["path"].split("/")[-1],
                    "start_date": f["start_date"],
                    "end_date": f["end_date"],
                    "play_minutes": f["play_minutes"],
                    "listen_days": f["listen_days"],
                    "song_count": f["song_count"],
                }
                for f in s2b_files
            ],
        },
        "S3": {
            "raw_rows": s3_info["total_rows"],
            "rows_window": len(history_rows),
            "rows_after_cutoff": s3_info["rows_after_cutoff"],
            "duplicates": s3_info["duplicate_keys"],
            "first_date": history_rows[0]["date"] if history_rows else None,
            "last_date": history_rows[-1]["date"] if history_rows else None,
            "active_days_window": len(hist_by_date),
            "effective_window": sum(1 for r in history_rows if r["effective"] == "1"),
            "short_play_window": sum(1 for r in history_rows if r["effective"] == "0"),
            "effective_by_device": {
                dev: sum(1 for r in history_rows if r["device"] == dev and r["effective"] == "1")
                for dev in sorted({r["device"] for r in history_rows})
            },
            "events_by_device": {
                dev: sum(1 for r in history_rows if r["device"] == dev)
                for dev in sorted({r["device"] for r in history_rows})
            },
        },
    }

    # ---- S1 vs 月报（2026-01～06） ----
    rpi_vs_monthly = []
    for m in sorted(rpi_by_month):
        if m > "2026-06":
            continue
        rb = rpi_by_month[m]
        mon = monthly_by_month.get(m)
        official_days = {
            r["date"] for r in month_daily_by_month.get(m, []) if to_int(r["duration_min"]) not in (None, 0)
        }
        rpi_days = rb["days"]
        rpi_vs_monthly.append({
            "month": m,
            "rpi": {
                "events": rb["events"],
                "active_days": sorted(rpi_days),
                "active_day_count": len(rpi_days),
                "first_date": min(rpi_days),
                "last_date": max(rpi_days),
                "unique_song_ids": len(rb["song_ids"]),
                "missing_song_id_events": rb["missing_song_id"],
                "listened_hours": round(rb["listened_sec"] / 3600, 2),
                "missing_listened_sec_events": rb["missing_sec"],
            },
            "official": {
                "has_data": mon["has_data"] == "1" if mon else False,
                "play_minutes": to_int(mon["play_minutes"]) if mon else None,
                "play_hours": to_float(mon["play_hours"]) if mon else None,
                "listen_days_field": to_int(mon["listen_days"]) if mon else None,
                "daily_active_days": len(official_days),
                "song_count": to_int(mon["song_count"]) if mon else None,
                "top_song_name": mon["top_song_name"] if mon else "",
                "top_song_play_count": to_int(mon["top_song_play_count"]) if mon else None,
                "top_artist_name": mon["top_artist_name"] if mon else "",
            },
            "active_days_compare": {
                "overlap": sorted(rpi_days & official_days),
                "rpi_only": sorted(rpi_days - official_days),
                "official_only": sorted(official_days - rpi_days),
            },
        })

    # ---- S3 vs 月报（2026-09～12） ----
    history_vs_monthly = []
    for m in ["2026-09", "2026-10", "2026-11", "2026-12"]:
        hb = hist_by_month.get(m)
        mon = monthly_by_month.get(m)
        official_days = {
            r["date"] for r in month_daily_by_month.get(m, []) if to_int(r["duration_min"]) not in (None, 0)
        }
        h_days = hb["days"] if hb else set()
        entry = {
            "month": m,
            "history": {
                "events": hb["events"] if hb else 0,
                "effective": hb["effective"] if hb else 0,
                "short_play": (hb["events"] - hb["effective"]) if hb else 0,
                "effective_rate": round(hb["effective"] / hb["events"], 4) if hb and hb["events"] else None,
                "active_day_count": len(h_days),
                "active_day_count_effective": len(hb["days_effective"]) if hb else 0,
                "unique_songs": len(hb["song_ids"]) if hb else 0,
                "unique_songs_effective": len(hb["song_ids_effective"]) if hb else 0,
                "devices": hb["devices"] if hb else {},
                "first_date": hb["first_date"] if hb else None,
                "last_date": hb["last_date"] if hb else None,
            },
            "official": {
                "has_data": mon["has_data"] == "1" if mon else False,
                "play_minutes": to_int(mon["play_minutes"]) if mon and mon["has_data"] == "1" else None,
                "play_hours": to_float(mon["play_hours"]) if mon and mon["has_data"] == "1" else None,
                "listen_days_field": to_int(mon["listen_days"]) if mon and mon["has_data"] == "1" else None,
                "daily_active_days": len(official_days),
                "song_count": to_int(mon["song_count"]) if mon and mon["has_data"] == "1" else None,
                "top_song_name": mon["top_song_name"] if mon else "",
                "top_song_play_count": to_int(mon["top_song_play_count"]) if mon else None,
                "top_artist_name": mon["top_artist_name"] if mon else "",
            },
            "active_days_compare": {
                "overlap": sorted(h_days & official_days),
                "history_only": sorted(h_days - official_days),
                "official_only": sorted(official_days - h_days),
            } if (mon and mon["has_data"] == "1") else None,
        }
        if m == "2026-09":
            entry["note"] = "S3 起点为 2026-09-03；官方月报覆盖 9 月全月"
        if m == "2026-12":
            entry["note"] = "month-2026-12.json 为空壳；12 月仅由 S3 覆盖至 2026-12-20"
        history_vs_monthly.append(entry)

    # ---- 周报 vs 月报 ----
    weekly_vs_monthly = []
    for path in sorted(C.OFFICIAL_DIR.glob("week-*.json")):
        raw = json.load(open(path, encoding="utf-8"))
        data = raw.get("data") or {}
        lt = data.get("listenTimeBlock") or {}
        dist = data.get("listenTimeDistributionBlock") or {}
        details = dist.get("durationDetails") or []
        compared = []
        mismatches = []
        for d in details:
            date = d.get("period")
            if not date or date > C.CUTOFF_STR:
                continue
            md = monthly_daily_by_date.get(date)
            if md is None:
                continue
            wv = d.get("duration") or 0
            mv = to_int(md["duration_min"])
            compared.append((date, wv, mv))
            if wv != mv:
                mismatches.append({"date": date, "week_min": wv, "month_min": mv, "diff": wv - mv})
        weekly_vs_monthly.append({
            "week_file": C.rel(path),
            "week_start": min((d.get("period") for d in details if d.get("period")), default=None),
            "week_end": max((d.get("period") for d in details if d.get("period")), default=None),
            "week_total_minutes_field": lt.get("playDuration"),
            "week_daily_sum_minutes": sum((d.get("duration") or 0) for d in details),
            "compared_days": len(compared),
            "equal_days": len(compared) - len(mismatches),
            "mismatch_days": len(mismatches),
            "week_sum_minutes_compared": sum(c[1] for c in compared),
            "month_sum_minutes_compared": sum(c[2] for c in compared),
            "mismatches": mismatches,
        })

    month_clipped = []
    for m in ["2026-07", "2026-08", "2026-09"]:
        covered = sorted(
            r["date"] for r in month_daily_by_month.get(m, [])
            if r["date"] in weeks_daily
        )
        if not covered:
            continue
        week_sum = sum(weeks_daily[date]["duration_min"] for date in covered)
        month_sum = sum(to_int(monthly_daily_by_date[date]["duration_min"]) for date in covered)
        mon = monthly_by_month.get(m)
        month_clipped.append({
            "month": m,
            "covered_days": len(covered),
            "covered_first": covered[0],
            "covered_last": covered[-1],
            "weeks_daily_sum_minutes": week_sum,
            "month_daily_sum_same_days": month_sum,
            "month_full_daily_sum_minutes": sum(
                to_int(r["duration_min"]) for r in month_daily_by_month.get(m, [])
            ),
            "month_report_play_minutes": to_int(mon["play_minutes"]) if mon else None,
            "diff_minutes": week_sum - month_sum,
        })

    anomalies.extend([
        {
            "type": "coverage_gap",
            "detail": (
                "S1 连续主段止于 2026-06-05；2026-06-06～09-02 无原始逐条记录，"
                "仅 S2/S2b 的回忆补充聚合值（低可信度）；S3 起于 2026-09-03"
            ),
        },
        {
            "type": "partial_month_s1",
            "detail": "2026-06 S1 仅覆盖 06-01～06-05；官方 6 月月报 listenDays=3（据记录为 06-02～06-04 树莓派联网上报）",
        },
    ])

    reconciliation = {
        "generated_at": C.now_iso(),
        "generated_by": "scripts/reconcile.py",
        "cutoff_date": C.CUTOFF_STR,
        "completeness": completeness,
        "overlaps": {
            "rpi_vs_monthly": rpi_vs_monthly,
            "history_vs_monthly": history_vs_monthly,
            "weekly_vs_monthly": {
                "weeks": weekly_vs_monthly,
                "month_clipped_totals": month_clipped,
            },
        },
        "anomalies": anomalies,
    }
    out_rec = C.DATA_DIR / "reconciliation.json"
    out_rec.write_text(json.dumps(reconciliation, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"wrote {out_cov}: {len(coverage_rows)} 行")
    print(f"wrote {out_rec}")
    print(f"S1 window: {len(rpi_rows)} 条 / {len(rpi_by_date)} 活跃日")
    print(f"S3 window: {len(history_rows)} 条 / {len(hist_by_date)} 活跃日")
    for w in weekly_vs_monthly:
        print(
            f"week {w['week_start']}～{w['week_end']}: compared {w['compared_days']} days, "
            f"mismatch {w['mismatch_days']}, week_sum={w['week_sum_minutes_compared']} "
            f"month_sum={w['month_sum_minutes_compared']}"
        )
    for c in month_clipped:
        print(f"month {c['month']}: covered {c['covered_days']}d, "
              f"weekly_sum={c['weeks_daily_sum_minutes']} vs monthly_same_days={c['month_daily_sum_same_days']} "
              f"(month_total={c['month_full_daily_sum_minutes']})")
    print(f"anomalies: {len(anomalies)}")
    for a in anomalies:
        print(f"  - [{a['type']}] {a['detail']}")


if __name__ == "__main__":
    main()
