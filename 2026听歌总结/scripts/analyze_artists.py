#!/usr/bin/env python3
"""2026 艺人（artist）维度播放排行——TOP 50 与全量榜单。

口径：
- 播放基数沿用 [报告-单曲播放Top20](报告-单曲播放Top20.md) 的 `data/top-songs/top_songs_2026.csv`
  的 `total`：S1 树莓派主段有效（>=30s，含挂机）+ S3 官方逐条 effective=1 +
  空档期 2026-07/08 官方月报 topSongBlock 补充；已做同作品合并（《光与影的对白》）。
- 艺人归属取 `meta.sqlite3` 的 `songs.raw_json`（双 schema：`ar` / `artist_ids`+`artists`），
  `song_meta.json`（2026-12-04 冻结）兜底。
- 元数据中 577 首的虚拟歌手 artist id 为 0/null，按 id 聚合会把同一人拆成「有 id / 无 id」
  两半；故本表按**艺人名**聚合（同名多 id 合并，保留 `artist_ids` 列备查）。
- 参与计：一首歌多位艺人时，每位艺人各记该曲全部 `total`，不按人头折算（与 staff 报告一致）；
  故各艺人 plays 之和大于总播放 13,879。
- 不做人工合并：`洛天依` 与 `洛天依Official` 是网易云两个独立艺人条目，本表分列
  （16 首 67 播同时带两个署名）；`星尘` 与 `星尘Infinity`、`Soda纯白` 与 `純白P/纯白`
  等疑似同一人/同一角色不同声库，同样分列。

输入（只读）：data/top-songs/top_songs_2026.csv、../music-taste/raw/meta.sqlite3、
  ../music-taste/rpi-logs/song_meta.json
输出（data/artists/）：
- artist_ranking_2026.csv     全量艺人榜（按 plays 降序）
- artist_song_map_2026.csv    歌 → 艺人明细（供后续 P 主专题复用）
- summary.json                口径、总量与未归属曲目

用法：python3 scripts/analyze_artists.py [--top 50]
"""
import argparse
import collections
import csv
import json
import sqlite3
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402

TOP_SONGS = C.DATA_DIR / "top-songs" / "top_songs_2026.csv"
OUT_DIR = C.DATA_DIR / "artists"


def load_artist_map(want):
    """song_id → [(artist_id|None, name)]；meta.sqlite3 为主，song_meta.json 兜底。"""
    amap = {}
    con = sqlite3.connect(C.META_DB)
    for sid, rj in con.execute("select id, raw_json from songs"):
        if sid not in want:
            continue
        d = json.loads(rj)
        if "ar" in d:
            xs = [(a.get("id") or None, a.get("name"))
                  for a in (d.get("ar") or []) if a.get("name")]
        else:
            ids = d.get("artist_ids") or []
            nms = d.get("artists") or []
            xs = [(ids[i] if i < len(ids) and ids[i] else None, n)
                  for i, n in enumerate(nms) if n]
        if xs:
            amap[sid] = xs
    con.close()
    try:
        frozen = json.load(open(C.RPI_SONG_META))
    except (OSError, ValueError):
        frozen = {}
    for k, e in frozen.items():
        sid = int(k)
        if sid not in want or sid in amap:
            continue
        ids, nms = e.get("artist_ids") or [], e.get("artists") or []
        xs = [(ids[i] if i < len(ids) and ids[i] else None, n)
              for i, n in enumerate(nms) if n]
        if xs:
            amap[sid] = xs
    return amap


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=50)
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(open(TOP_SONGS, encoding="utf-8")))
    songs = {int(r["song_id"]): r for r in rows}
    total_plays = sum(int(r["total"]) for r in rows)

    amap = load_artist_map(set(songs))
    unattributed = [sid for sid in songs if sid not in amap]

    agg = collections.defaultdict(lambda: {
        "plays": 0, "songs": 0, "s1": 0, "s3": 0, "gap": 0,
        "ids": set(), "top_song": "", "top_song_plays": 0,
    })
    map_rows = []
    for sid, r in songs.items():
        tot = int(r["total"])
        for aid, nm in amap.get(sid, []):
            name = nm.strip()
            a = agg[name]
            a["plays"] += tot
            a["songs"] += 1
            a["s1"] += int(r["s1_plays"])
            a["s3"] += int(r["s3_plays"])
            a["gap"] += int(r["gap_supplement"])
            if aid:
                a["ids"].add(aid)
            if tot > a["top_song_plays"]:
                a["top_song"], a["top_song_plays"] = r["song_name"], tot
            map_rows.append({
                "song_id": sid, "song_name": r["song_name"], "artist": name,
                "artist_id": aid or "", "plays": tot,
                "s1_plays": r["s1_plays"], "s3_plays": r["s3_plays"],
                "gap_supplement": r["gap_supplement"],
            })

    rank = sorted(agg.items(), key=lambda kv: (-kv[1]["plays"], -kv[1]["songs"], kv[0]))
    rank_rows = []
    for i, (name, v) in enumerate(rank, 1):
        rank_rows.append({
            "rank": i, "artist": name, "plays": v["plays"],
            "share_pct": round(v["plays"] / total_plays * 100, 2),
            "songs": v["songs"],
            "avg_plays_per_song": round(v["plays"] / v["songs"], 2),
            "s1_plays": v["s1"], "s3_plays": v["s3"], "gap_supplement": v["gap"],
            "top_song": v["top_song"], "top_song_plays": v["top_song_plays"],
            "artist_ids": ";".join(map(str, sorted(v["ids"]))),
        })

    cols = ["rank", "artist", "plays", "share_pct", "songs", "avg_plays_per_song",
            "s1_plays", "s3_plays", "gap_supplement", "top_song", "top_song_plays",
            "artist_ids"]
    with open(OUT_DIR / "artist_ranking_2026.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rank_rows)

    mcols = ["song_id", "song_name", "artist", "artist_id", "plays",
             "s1_plays", "s3_plays", "gap_supplement"]
    map_rows.sort(key=lambda r: (-r["plays"], r["song_id"], r["artist"]))
    with open(OUT_DIR / "artist_song_map_2026.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=mcols, lineterminator="\n")
        w.writeheader()
        w.writerows(map_rows)

    (OUT_DIR / "summary.json").write_text(json.dumps({
        "generated_at": C.now_iso(), "cutoff": C.CUTOFF_STR,
        "base": "data/top-songs/top_songs_2026.csv (total = S1有效含挂机 + S3 effective + 2026-07/08月报补充)",
        "total_plays": total_plays, "songs": len(songs),
        "artists": len(rank_rows),
        "unattributed_songs": [{"song_id": s, "song_name": songs[s]["song_name"],
                                "plays": int(songs[s]["total"])} for s in unattributed],
        "notes": [
            "按艺人名聚合：元数据中 577 首 artist id 为 0/null，按 id 会把同一人拆开；同名多 id 已按名合并",
            "参与计：多人合唱每位各记全曲 plays，各艺人 plays 之和大于总播放",
            "洛天依 / 洛天依Official 为两个独立艺人条目，未合并（16 首 67 播同时带两署名）",
            "不做别名人工合并（如 Soda纯白/純白P、星尘/星尘Infinity）",
        ],
    }, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"总播放 {total_plays} / {len(songs)} 首 / {len(rank_rows)} 位艺人；"
          f"未归属 {len(unattributed)} 首 {sum(int(songs[s]['total']) for s in unattributed)} 播")
    print(f"Top {args.top}：")
    for r in rank_rows[:args.top]:
        print(f"  {r['rank']:>2}. {r['plays']:>5} ({r['share_pct']:>5.2f}%)  "
              f"{r['songs']:>3}首 均{r['avg_plays_per_song']:>5.2f}  {r['artist']}"
              f"  — {r['top_song']}({r['top_song_plays']})")
    print(f"写出 {C.rel(OUT_DIR / 'artist_ranking_2026.csv')}、"
          f"{C.rel(OUT_DIR / 'artist_song_map_2026.csv')}、{C.rel(OUT_DIR / 'summary.json')}")


if __name__ == "__main__":
    main()
