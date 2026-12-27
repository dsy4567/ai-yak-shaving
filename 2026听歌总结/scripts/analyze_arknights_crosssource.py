#!/usr/bin/env python3
"""明日方舟跨源接触时间线：osu 谱面添加 / 首打 × 网易云听歌。

用途：复现报告 §3.2「窗口外溯源」与「2025-02-18 之后的网易云轨迹」。

口径：
- osu 谱面集：`../osu-data-analysis/data/raw/{pc,phone}/beatmaps.jsonl`。命中条件为
  Source 含「明日方舟」或 Artist 含「塞壬 / Monster Siren」或 Tags 命中 arknights 系关键词。
  Tags 会被 mapper 塞无关游戏词，人工排除 `A Dance in Fire`（原神）与
  `Da Dong Bei Wo De Jia Xiang`（大东北 Remix）两类假阳性。
- 谱面添加：两端 `client.realm` 的 `class_BeatmapSet.DateAdded`。realm 解析复用
  `../osu-data-analysis/tools/realm_rows.py`；该表 spec 名比实际列少一个，列序整体偏移一位，
  OnlineID 在 slot 2、DateAdded 在 slot 3（DateSubmitted / DateRanked 在 4 / 5）。
  手机 realm 起点 2025-01-23，PC realm 含 2019 旧库；文件缺失时跳过该端并提示。
  注意：文件系统 mtime 是 2025-06/08、2026-06 的批量重导时间，不能当添加时间。
- 首打 / 回放：`replays.jsonl` 的 `beatmap_hash` 关联 `beatmaps.jsonl` 的 `md5`。
- 在线播放：`online/most_played.json` 按谱面集标题汇总（账号级，含无回放的局）。
- 网易云：`../music-taste/raw/meta.sqlite3`（塞壬 / 方舟署名）+ 本目录 `data/ip/ip_songs.csv`
  （补入外部歌手演唱的印象曲）+ `data/official_history_events.csv`（S3）。
  有效口径：树莓派 `listened_sec >= 30`，官方逐条 `effective == 1`。

用法：
    python3 scripts/analyze_arknights_crosssource.py
    python3 scripts/analyze_arknights_crosssource.py --pc-realm /path/client.realm --no-phone-realm

输出：
- `data/ip/arknights_osu_crosssource.csv`：每首曲目的入库 / 首打 / 回放 / 在线 / 网易云首听
- `data/ip/arknights_monthly_netease.csv`：2024-12 起的网易云月度播放
"""
import argparse
import collections
import csv
import datetime
import json
import pathlib
import re
import sqlite3
import sys

from common import DATA_DIR, META_DB, PROJECT_ROOT, RPI_ACTIONS

OSU_DIR = PROJECT_ROOT / "osu-data-analysis"
DEFAULT_PHONE_REALM = pathlib.Path("/data/dsy/phone-osu-lazer/client.realm")
DEFAULT_PC_REALM = pathlib.Path("/data/dsy/dsy.local.share.osu/client.realm")

IP_DIR = DATA_DIR / "ip"
IP_SONGS = IP_DIR / "ip_songs.csv"
OFFICIAL_HISTORY = DATA_DIR / "official_history_events.csv"

LABEL = re.compile(r"arknights|アークナイツ|明日方舟|monster\s*siren|塞壬", re.I)
JUNK_TITLES = ("A Dance in Fire", "Da Dong Bei Wo De Jia Xiang")
# 曲名别名（osu 谱面集 → 网易云歌名），仅收已核实的官方 / 印象曲
ALIASES = {
    "...Has Come.": "......已至。",
    "Crystallize": "クリスタライズ",
    "Tie Hua Fei": "铁花飞",
    "Chong Po Qiong Ding": "冲破穹顶",
}


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def is_arknights(beatmap):
    title = str(beatmap.get("Title") or "")
    if any(j in title for j in JUNK_TITLES):
        return False
    text = " ".join(str(beatmap.get(k) or "") for k in ("Source", "Artist", "Tags"))
    return bool(LABEL.search(text))


def load_realm_date_added(path):
    """读取 class_BeatmapSet 的 (OnlineID, DateAdded)。"""
    if not path or not path.exists():
        print(f"[warn] realm 不存在，跳过：{path}")
        return {}
    sys.path.insert(0, str(OSU_DIR / "tools"))
    from realm_rows import Realm  # noqa: E402

    rf = Realm(str(path))
    table = rf.tables()["class_BeatmapSet"]
    out = {}
    for cluster_ref, rows in rf.cluster_refs(table["tree"]):
        cols, _ = rf.values(cluster_ref)
        online_ids, _ = rf.values(cols[1 + 2])   # OnlineID
        for i in range(rows):
            try:
                added = rf.timestamp(cols[1 + 3], i)  # DateAdded
            except Exception:
                added = None
            if not added or online_ids[i] in (4294967295, -1):
                continue
            out[int(online_ids[i])] = added
    # 抽检：DateAdded 应落在 2019 年之后，否则说明列序变了
    if out and min(out.values()) < 1546300800:  # 2019-01-01
        print(f"[warn] {path} 的 DateAdded 抽检异常，请复核 realm 列序")
    return out


def collect_osu_sets():
    """返回 {set_id: {title, maps, dev, added:set, first_play, replays}}。"""
    sets = {}
    for dev in ("pc", "phone"):
        base = OSU_DIR / "data/raw" / dev
        maps = load_jsonl(base / "beatmaps.jsonl")
        replays = load_jsonl(base / "replays.jsonl")
        arknights = {b.get("md5"): b for b in maps if is_arknights(b)}
        for b in maps:
            if not is_arknights(b):
                continue
            sid = int(b["BeatmapSetID"]) if b.get("BeatmapSetID") else 0
            item = sets.setdefault(
                sid, {"title": b.get("Title"), "md5": set(), "dev": set(), "added": set(), "replays": 0}
            )
            item["md5"].add(b.get("md5"))
            item["dev"].add(dev)
        for replay in replays:
            b = arknights.get(replay["beatmap_hash"])
            if not b:
                continue
            sid = int(b["BeatmapSetID"]) if b.get("BeatmapSetID") else 0
            item = sets.setdefault(
                sid, {"title": b.get("Title"), "md5": set(), "dev": set(), "added": set(), "replays": 0}
            )
            item["replays"] += 1
            if not item.get("first_play") or replay["unix_ms"] < item["first_play"]:
                item["first_play"] = replay["unix_ms"]
    return sets


def collect_online_plays():
    path = OSU_DIR / "data/raw/online/most_played.json"
    counts = collections.Counter()
    for item in json.load(path.open(encoding="utf-8")):
        beatmapset = item.get("beatmapset") or {}
        text = " ".join(str(beatmapset.get(k) or "") for k in ("source", "title", "artist"))
        if LABEL.search(text):
            counts[beatmapset.get("title")] += item.get("count", 0)
    return counts


def collect_music():
    """返回 (arknights song_id 集合, {歌名: 首次有效播放 ts})。"""
    ids = {}
    con = sqlite3.connect(str(META_DB))
    for sid, name, artist, album in con.execute(
        """select s.id, s.name, a.name, al.name from songs s
           left join song_artists sa on sa.song_id = s.id
           left join artists a on a.id = sa.artist_id
           left join albums al on al.id = s.album_id"""
    ):
        if sid and LABEL.search(f"{artist or ''} {album or ''}"):
            ids[int(sid)] = name
    with IP_SONGS.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["ip"] == "arknights":
                ids[int(row["song_id"])] = row["song_name"]

    first = {}
    monthly = collections.defaultdict(lambda: {"all": 0, "eff": 0, "songs": set(), "sec": []})
    with RPI_ACTIONS.open(encoding="utf-8") as f:
        for line in f:
            event = json.loads(line)
            if event.get("action") != "play_track" or event.get("song_id") not in ids:
                continue
            ts, sec = event["ts"], event.get("listened_sec") or 0
            bucket = monthly[ts[:7]]
            bucket["all"] += 1
            bucket["sec"].append(sec)
            if sec >= 30:
                bucket["eff"] += 1
                bucket["songs"].add(event["song_id"])
                name = event.get("song") or ids[event["song_id"]]
                first[name] = min(first.get(name, ts), ts)

    with OFFICIAL_HISTORY.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("effective") != "1" or row.get("song_id") not in {str(i) for i in ids}:
                continue
            month = row["date"][:7]
            bucket = monthly[month]
            bucket["eff"] += 1
            bucket["songs"].add(row["song_id"])
            first[row["song_name"]] = min(first.get(row["song_name"], row["ts"]), row["ts"])
    return ids, first, monthly


def main():
    ap = argparse.ArgumentParser(description="明日方舟跨源接触时间线")
    ap.add_argument("--phone-realm", default=str(DEFAULT_PHONE_REALM))
    ap.add_argument("--pc-realm", default=str(DEFAULT_PC_REALM))
    ap.add_argument("--no-phone-realm", action="store_true")
    args = ap.parse_args()

    phone = {} if args.no_phone_realm else load_realm_date_added(pathlib.Path(args.phone_realm))
    pc = load_realm_date_added(pathlib.Path(args.pc_realm))
    sets = collect_osu_sets()
    for sid, item in sets.items():
        for dates in (phone, pc):
            if sid in dates:
                item["added"].add(dates[sid])
    online = collect_online_plays()
    _, music_first, monthly = collect_music()

    rows = []
    by_song = collections.defaultdict(
        lambda: {"sets": 0, "maps": 0, "added": None, "first_play": None, "replays": 0}
    )
    for item in sets.values():
        song = by_song[item["title"]]
        song["sets"] += 1
        song["maps"] += len(item["md5"])
        song["replays"] += item["replays"]
        if item["added"]:
            added = min(item["added"])
            song["added"] = added if song["added"] is None else min(song["added"], added)
        if item.get("first_play"):
            played = item["first_play"]
            song["first_play"] = played if song["first_play"] is None else min(song["first_play"], played)

    for title, item in by_song.items():
        netease = music_first.get(title) or music_first.get(ALIASES.get(title, ""), "")
        rows.append(
            {
                "song": title,
                "sets": item["sets"],
                "maps": item["maps"],
                "added": datetime.datetime.fromtimestamp(item["added"]).strftime("%Y-%m-%d %H:%M:%S")
                if item["added"] else "",
                "first_play": datetime.datetime.fromtimestamp(item["first_play"] / 1000).strftime("%Y-%m-%d %H:%M:%S")
                if item["first_play"] else "",
                "replays": item["replays"],
                "online_plays": online.get(title, 0),
                "netease_first_effective": netease[:19],
            }
        )
    rows.sort(key=lambda r: r["added"] or "9999")

    IP_DIR.mkdir(parents=True, exist_ok=True)
    with (IP_DIR / "arknights_osu_crosssource.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    with (IP_DIR / "arknights_monthly_netease.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["month", "all_events", "effective", "songs", "avg_sec"])
        for month in sorted(monthly):
            item = monthly[month]
            avg = round(sum(item["sec"]) / len(item["sec"]), 1) if item["sec"] else ""
            writer.writerow([month, item["all"], item["eff"], len(item["songs"]), avg])

    print(f"曲目 {len(rows)}；有回放 {sum(1 for r in rows if r['first_play'])}；"
          f"有添加时间 {sum(1 for r in rows if r['added'])}")
    print("最早添加：", next((f"{r['added']} {r['song']}" for r in rows if r["added"]), "无"))
    print("写出：", IP_DIR / "arknights_osu_crosssource.csv")
    print("写出：", IP_DIR / "arknights_monthly_netease.csv")


if __name__ == "__main__":
    main()
