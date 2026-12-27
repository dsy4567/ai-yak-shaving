#!/usr/bin/env python3
"""官方 2026 年度听歌报告 vs 已有调查的对比数据生成。

输入（只读）：
- data/official/annual-2026.json     官方 2026 年报快照（2026-12-26 抓取）
- data/official_monthly.csv          官方月报备注表
- data/annual/summary.json           年度总量盘点（更新后的时长口径）
- data/top-songs/top_songs_2026.csv  单曲累计榜（S1/S3/空档期补充）
- data/artists/artist_ranking_2026.csv 艺人参与计排行
- ../music-taste/raw/official/annual-2024.json（仅用于核对十年关键词）

输出（data/annual/）：
- official_annual_2026_summary.json
- official_annual_2026_monthly.csv
- official_annual_2026_top_songs.csv
- official_annual_2026_top_artists.csv
"""
import csv
import datetime
import json
import pathlib
import sys
from collections import Counter

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402

OUT_DIR = C.DATA_DIR / "annual"
ANNUAL_JSON = C.OFFICIAL_DIR / "annual-2026.json"
MONTHLY_CSV = C.DATA_DIR / "official_monthly.csv"
SUMMARY_JSON = OUT_DIR / "summary.json"
TOP_SONGS = C.DATA_DIR / "top-songs" / "top_songs_2026.csv"
ARTISTS = C.DATA_DIR / "artists" / "artist_ranking_2026.csv"
OLD_ANNUAL_2024 = C.OFFICIAL_ANNUAL_DIR / "annual-2024.json"


def load_annual():
    raw = json.loads(ANNUAL_JSON.read_text(encoding="utf-8"))
    return raw.get("data", {})


def active_days_from_bitmap(d):
    detail = (d.get("continuousDTO") or {}).get("playDayDetail", [])
    days_by_month = {m["monthID"]: sum(1 for c in m.get("bitmapStr", "") if c == "1")
                     for m in detail}
    bits = "".join(m.get("bitmapStr", "") for m in detail)
    best = cur = 0
    best_start = cur_start = 0
    for i, c in enumerate(bits):
        if c == "1":
            if cur == 0:
                cur_start = i
            cur += 1
            if cur > best:
                best, best_start = cur, cur_start
        else:
            cur = 0
    start = datetime.date(2026, 1, 1) + datetime.timedelta(days=best_start) if best else None
    end = start + datetime.timedelta(days=best - 1) if start else None
    return {
        "total_days": sum(days_by_month.values()),
        "days_by_month": days_by_month,
        "longest_streak_days": best,
        "longest_streak_start": start.isoformat() if start else None,
        "longest_streak_end": end.isoformat() if end else None,
    }


def main():
    d = load_annual()
    now = datetime.datetime.now(C.TZ).replace(microsecond=0).isoformat()

    # ---- 年报总览 ----
    mt = d.get("meetTimeOverview") or {}
    nd = d.get("newDiscoveryDTO") or {}
    kw = (d.get("keyWord") or {}).get("keyWord") or {}
    days = active_days_from_bitmap(d)
    annual_overview = {
        "playNum_note": "页面标签为「听歌总数」单位「首」，是去重曲目数，不是播放次数",
        "playNum_songs": mt.get("playNum"),
        "playDuration_sec": mt.get("playDuration"),
        "playDuration_hours": round((mt.get("playDuration") or 0) / 3600, 2),
        "active_days": days["total_days"],
        "days_by_month": days["days_by_month"],
        "longest_streak_days": days["longest_streak_days"],
        "longest_streak_start": days["longest_streak_start"],
        "longest_streak_end": days["longest_streak_end"],
        "exceedPercentage": mt.get("exceedPercentage"),
        "exceedPercentageWord": mt.get("exceedPercentageWord"),
        "newSongRatio": mt.get("newSongRatio"),
        "totalArtistCount": nd.get("totalArtistCount"),
        "newArtistCount": nd.get("newArtistCount"),
        "totalGenreCount": nd.get("totalGenreCount"),
        "newGenreCount": nd.get("newGenreCount"),
        "newGenreName": nd.get("newGenreName"),
        "higherGenreName": nd.get("higherGenreName"),
        "compareSinger": nd.get("compareSinger"),
        "top3NewSingers": nd.get("top3SingerDetails"),
        "keyword": {
            "keyword": kw.get("keyword"),
            "hitNum": kw.get("hitNum"),
            "lyricList": kw.get("lyricList"),
        },
        "topAlbums": [
            {
                "rank": a.get("rank"),
                "albumName": (a.get("favoriteAlbum") or {}).get("albumName"),
                "artistName": (a.get("favoriteAlbum") or {}).get("artistName"),
                "playCount": (a.get("favoriteAlbum") or {}).get("playCount"),
                "playDays": (a.get("favoriteAlbum") or {}).get("playDays"),
            }
            for a in d.get("annualPlaylistAlbumList", [])
        ],
    }

    # ---- 已有调查 summary ----
    ours = json.loads(SUMMARY_JSON.read_text(encoding="utf-8"))["metrics"]
    our_overview = {
        "effective_plays_total": ours["total_effective_plays"]["total_round"],
        "duration": ours["total_effective_duration"],
        "unique_songs_lower": ours["unique_songs"]["total_lower"],
        "effective_unique_songs": ours["effective_unique_songs"]["total"],
        "new_songs": ours["new_songs"]["new_songs"],
        "new_artists": ours["new_artists"]["new_artists"],
        "new_songs_with_effective": ours["new_songs_with_effective"]["with_effective_play"],
        "new_artists_with_effective": ours["new_artists_with_effective"]["with_effective_play"],
        "active_days": ours["active_days"]["total_days"],
        "effective_artists": ours["effective_artists"]["total_effective_artists"],
        "liked_2026": ours["liked_songs_2026"]["liked_2026_count"],
    }

    # ---- 月度对比 ----
    monthly_rows = []
    annual_months = {m["monthID"]: m for m in (d.get("commonMonthListen") or {}).get("monthListenItemList", [])}
    monthly_csv = {int(r["month"][-2:]): r for r in csv.DictReader(open(MONTHLY_CSV, encoding="utf-8"))}
    for mo in range(1, 13):
        am = annual_months.get(mo)
        r = monthly_csv.get(mo)
        ann_min = round(am["playDuration"] / 60, 2) if am else None
        ann_h = round(am["playDuration"] / 3600, 2) if am else None
        mon_min = float(r["play_minutes"]) if r and r.get("has_data") in ("1", "true", "True") else None
        mon_h = round(mon_min / 60, 2) if mon_min is not None else None
        diff = round(ann_min - mon_min, 1) if ann_min is not None and mon_min is not None else None
        monthly_rows.append({
            "month": f"2026-{mo:02d}",
            "annual_hours": ann_h,
            "annual_minutes": ann_min,
            "annual_active_days": days["days_by_month"].get(mo),
            "monthly_report_hours": mon_h,
            "monthly_report_minutes": mon_min,
            "monthly_report_listen_days": int(r["listen_days"]) if r and r.get("has_data") in ("1", "true", "True") else None,
            "diff_annual_minus_monthly_minutes": diff,
        })
    with open(OUT_DIR / "official_annual_2026_monthly.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(monthly_rows[0].keys()))
        w.writeheader()
        w.writerows(monthly_rows)

    # ---- 单曲 Top10 对比 ----
    our_songs = list(csv.DictReader(open(TOP_SONGS, encoding="utf-8")))
    our_song_by_id = {r["song_id"]: r for r in our_songs}
    top_songs = []
    for s in d.get("annualSongList", []):
        sid = str(s.get("songId"))
        r = our_song_by_id.get(sid)
        top_songs.append({
            "annual_rank": s.get("rank"),
            "song_id": sid,
            "song_name": s.get("songName"),
            "annual_play_cnt": s.get("playCnt"),
            "annual_play_days": s.get("playDays"),
            "our_rank": int(r["rank"]) if r else None,
            "our_total": int(r["total"]) if r else None,
            "our_s1_plays": int(r["s1_plays"]) if r else None,
            "our_s3_plays": int(r["s3_plays"]) if r else None,
            "our_gap_supplement": int(r["gap_supplement"]) if r else None,
            "our_song_name": r["song_name"] if r else None,
        })
    with open(OUT_DIR / "official_annual_2026_top_songs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(top_songs[0].keys()))
        w.writeheader()
        w.writerows(top_songs)

    # ---- 歌手 Top10 对比 ----
    our_artists = list(csv.DictReader(open(ARTISTS, encoding="utf-8")))
    our_artist_by_name = {r["artist"]: r for r in our_artists}
    top_artists = []
    for a in (d.get("annualSingerList") or [])[:10]:
        name = a.get("singerName")
        r = our_artist_by_name.get(name)
        top_artists.append({
            "annual_rank": a.get("rank"),
            "artist": name,
            "annual_play_cnt": a.get("playCnt"),
            "annual_play_days": a.get("playDays"),
            "our_rank": int(r["rank"]) if r else None,
            "our_plays": int(r["plays"]) if r else None,
            "our_s1_plays": int(r["s1_plays"]) if r else None,
            "our_s3_plays": int(r["s3_plays"]) if r else None,
            "our_gap_supplement": int(r["gap_supplement"]) if r else None,
            "diff_our_minus_annual": (int(r["plays"]) - int(a.get("playCnt") or 0)) if r else None,
        })
    with open(OUT_DIR / "official_annual_2026_top_artists.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(top_artists[0].keys()))
        w.writeheader()
        w.writerows(top_artists)

    # ---- 新维度 ----
    color = ((d.get("musicColor") or {}).get("thisYear") or {}).get("color") or {}
    color_counts = Counter(x.get("colorName") for x in color.get("albumDtoList", []))
    color_counts_35 = Counter(x.get("colorName") for x in color.get("albumTop35List", []))
    periods = []
    pl = d.get("listenTimePeriod") or {}
    total_period = sum(x.get("playDuration", 0) for x in pl.get("periodList", [])) or 1
    for x in pl.get("periodList", []):
        periods.append({
            "periodName": x.get("periodName"),
            "hours": round(x.get("playDuration", 0) / 3600, 1),
            "share_pct": round(x.get("playDuration", 0) / total_period * 100, 1),
            "songName": x.get("songName"),
        })
    seasons = []
    for key, label in [("spring", "春"), ("summer", "夏"), ("autumn", "秋"), ("winter", "冬")]:
        x = (d.get("seasonsListen") or {}).get(key) or {}
        seasons.append({
            "season": label,
            "ratio": x.get("ratio"),
            "songName": x.get("songName"),
            "singerName": x.get("singerName"),
        })
    city = d.get("cityDto") or {}
    lyric_music = d.get("lyricsAndMusicDTO") or {}
    ls = lyric_music.get("lyricsItem") or {}
    ms = lyric_music.get("musicItem") or {}
    mp = d.get("musicPersonality") or {}
    tw = d.get("musicTwins") or {}
    new_dimensions = {
        "annual_lyric": {
            "candidate_count": len((d.get("annualLyric") or {}).get("candidateList", [])),
            "candidates": [
                {
                    "rank": (c.get("song") or {}).get("rank"),
                    "songName": (c.get("song") or {}).get("songName"),
                    "singerName": (c.get("song") or {}).get("singerName"),
                    "lines": [l.get("text") for l in c.get("lines", [])],
                }
                for c in (d.get("annualLyric") or {}).get("candidateList", [])
            ],
            "lyrics_song": {k: ls.get(k) for k in ("songName", "singerName", "playCount", "playCount25")},
            "music_song": {k: ms.get(k) for k in ("songName", "singerName", "playCount", "playCount25")},
        },
        "music_weather": d.get("musicWeather"),
        "music_color": {
            "top1Color": color.get("top1Color"),
            "album_dto_color_counts": dict(color_counts),
            "top35_color_counts": dict(color_counts_35),
        },
        "seasons": seasons,
        "cities": {
            "count": city.get("cityCount"),
            "totalCountryNum": city.get("totalCountryNum"),
            "items": [
                {"city": x.get("cityName"), "songName": x.get("songName"), "rank": x.get("rank")}
                for x in city.get("citySongDetails", [])
            ],
        },
        "late_play": d.get("latePlayDTO"),
        "loop_song": d.get("loopSongDTO"),
        "listen_time_period": periods,
        "record_wall": d.get("recordWall"),
        "genre_evolution": d.get("genreEvolution"),
        "decade_keyword": d.get("decadeKeyword"),
        "decade_companions": d.get("decadeCompanions"),
        "music_personality": {k: mp.get(k) for k in ("typeCode", "mainQuadrant", "eiPercent")},
        "music_twins": {
            "age": tw.get("age"), "constellation": tw.get("constellation"),
            "mbti": {k: (tw.get("mbti") or {}).get(k) for k in ("typeCode", "mainQuadrant", "eiPercent")},
            "city": tw.get("city"), "periodName": tw.get("periodName"),
            "durationInfo": tw.get("durationInfo"), "keywordInfo": tw.get("keywordInfo"),
            "genreInfo": tw.get("genreInfo"), "seasonInfo": tw.get("seasonInfo"),
            "albumInfo": tw.get("albumInfo"),
        },
        "encounter": d.get("encounter"),
        "vip": d.get("vip"),
        "free_listen": d.get("freeListen"),
        "listen_together": d.get("listenTogether"),
        "note": d.get("noteDTO"),
        "memory": d.get("memoryDTO"),
        "music_mentor": d.get("musicMentorDTO"),
        "singer_compare": d.get("annualSingerComparePage"),
    }

    # ---- 官方内部/跨年核对 ----
    checks = []
    june_ann = days["days_by_month"].get(6)
    june_mon = monthly_csv.get(6, {}).get("listen_days")
    if june_ann != int(june_mon):
        checks.append(f"6 月活跃天数：年报 bitmap {june_ann} 天 vs 月报 listen_days {june_mon} 天（月报摘要写 4；S1 6/5 有事件）")
    july_row = next((r for r in monthly_rows if r["month"] == "2026-07"), None)
    if july_row and july_row["diff_annual_minus_monthly_minutes"]:
        checks.append(f"7 月时长：年报 {july_row['annual_hours']}h vs 月报 {july_row['monthly_report_hours']}h，差 {july_row['diff_annual_minus_monthly_minutes']} 分钟 ≈《风之子》7 月累计播放 335 分（疑年报剔除睡眠/挂机循环）")
    for mo in (7, 8):
        mp = C.OFFICIAL_DIR / f"month-2026-{mo:02d}.json"
        if not mp.exists():
            continue
        md = json.loads(mp.read_text(encoding="utf-8")).get("data", {})
        tb = md.get("topSongBlock") or {}
        if "风之子" in (tb.get("songName") or ""):
            checks.append(f"2026-{mo:02d} 月报 topSongBlock：风之子 {tb.get('playCount')} 次；年报全年 85 次")
    if OLD_ANNUAL_2024.exists():
        old24 = json.loads(OLD_ANNUAL_2024.read_text(encoding="utf-8")).get("data", {})
        k24 = old24.get("keyWord") or {}
        first24 = (k24.get("firstKeyWord") or {}).get("keyword")
        second24 = (k24.get("secondKeyWord") or {}).get("keyword")
        decade = d.get("decadeKeyword") or {}
        for item in decade.get("keywordInfo", []):
            if 2024 in (item.get("years") or []) and first24 and item.get("keyword") != first24:
                checks.append(
                    f"2024 关键词口径差异：2024 年报 firstKeyWord=「{first24}」、secondKeyWord=「{second24}」，"
                    f"2026 十年关键词把 2024 归到「{item.get('keyword')}」"
                )
    rw = (d.get("recordWall") or {}).get("yearRecordList", [])
    rw2026 = next((y for y in rw if y.get("year") == 2026), None)
    if rw2026:
        rw_names = {x.get("albumName") for x in rw2026.get("songList", [])}
        alb_names = {a.get("albumName") for a in annual_overview["topAlbums"]}
        missing = rw_names - alb_names
        if missing:
            checks.append(f"专辑榜不一致：recordWall 2026 有但 annualPlaylistAlbumList 前 10 没有：{sorted(missing)}")

    summary = {
        "generated_at": now,
        "cutoff": C.CUTOFF_STR,
        "source": C.rel(ANNUAL_JSON),
        "annual_overview": annual_overview,
        "our_overview": our_overview,
        "duration_comparison": {
            "our_stitched_total_hours": ours["total_effective_duration"]["total_hours"],
            "s1_hours": ours["total_effective_duration"]["s1_ge30_hours"],
            "gap_monthly_hours": ours["total_effective_duration"]["gap_monthly_hours"],
            "s3_official_period_hours": ours["total_effective_duration"].get("s3_official_period_hours"),
            "s3_effective_crosscheck_hours": ours["total_effective_duration"].get("s3_effective_crosscheck_hours"),
            "annual_official_hours": annual_overview["playDuration_hours"],
            "stitched_minus_annual_hours": round(ours["total_effective_duration"]["total_hours"] - annual_overview["playDuration_hours"], 1),
        },
        "monthly": monthly_rows,
        "top_songs": top_songs,
        "top_artists": top_artists,
        "new_dimensions": new_dimensions,
        "checks": checks,
    }
    (OUT_DIR / "official_annual_2026_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({
        "annual_overview": annual_overview,
        "duration_comparison": summary["duration_comparison"],
        "top_songs": top_songs,
        "top_artists": top_artists,
        "checks": checks,
    }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
