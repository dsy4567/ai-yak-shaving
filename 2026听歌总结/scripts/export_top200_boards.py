#!/usr/bin/env python3
"""播放榜 Top 200：单曲 / 歌手 / 专辑三张榜 → data/top200/ + 参考-播放榜单Top200.md。

口径：
- 播放数沿用 `data/top-songs/top_songs_2026.csv` 的 `total`，即
  S1 树莓派主段（2026-01-01~06-05，listened_sec ≥30，含挂机）
  + S3 官方逐条（2026-09-03~12-20，effective=1）
  + 空档期 2026-07/08 官方月报 topSongBlock 补充；
  已做同作品合并（《光与影的对白》）。本脚本不重算事件，只换维度聚合。
- 歌手署名取 `meta.sqlite3` 的 `songs.raw_json`（两套 schema：`ar` / `artist_ids`+`artists`），
  `../music-taste/rpi-logs/song_meta.json`（2026-12-04 冻结）兜底。
- 歌手榜**按 artist id 聚合**；id 为 0/null 的署名不并进同名有 id 的行，单列一行并标「无 id」
  （元数据里 577 首、780 条署名缺 id；若按名合并会把洛天依Official 等不同条目混在一起）。
- 歌手榜为「参与计」：合唱曲每位歌手各记全曲播放，故歌手 plays 之和大于总播放。
- 专辑榜按 `al.id` / `album_id` 聚合；无专辑信息的曲目归「未知专辑」。
- 三榜各取前 200；并列时断并列规则见各榜（确定性排序，可复现）。
- 链接指向网易云 web 版；无 id 的行不给链接。

输入（只读）：data/top-songs/top_songs_2026.csv、../music-taste/raw/meta.sqlite3、
  ../music-taste/rpi-logs/song_meta.json
输出：data/top200/{songs,artists,albums}.csv、参考-播放榜单Top200.md

用法：python3 scripts/export_top200_boards.py [--top 200]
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
OUT_DIR = C.DATA_DIR / "top200"
OUT_MD = C.ROOT / "参考-播放榜单Top200.md"
UNKNOWN_ALBUM = "未知专辑"

SONG_URL = "https://music.163.com/#/song?id={}"
ARTIST_URL = "https://music.163.com/#/artist?id={}"
ALBUM_URL = "https://music.163.com/#/album?id={}"


def load_meta(want):
    """song_id → {"artists": [(id|0, name)], "album": (id|0, name)}。"""
    meta = {}
    con = sqlite3.connect(C.META_DB)
    for sid, rj in con.execute("select id, raw_json from songs"):
        if sid not in want:
            continue
        d = json.loads(rj)
        if d.get("ar") is not None:
            xs = [(a.get("id") or 0, (a.get("name") or "").strip())
                  for a in (d.get("ar") or []) if a.get("name")]
        else:
            ids = d.get("artist_ids") or []
            nms = d.get("artists") or []
            xs = [(ids[i] if i < len(ids) and ids[i] else 0, n.strip())
                  for i, n in enumerate(nms) if n]
        al = d.get("al") or {}
        album = ((al.get("id") or 0), (al.get("name") or "").strip()) if al else (0, "")
        if not album[1]:
            album = ((d.get("album_id") or 0), (d.get("album") or "").strip())
        meta[sid] = {"artists": xs, "album": album}
    con.close()

    try:
        frozen = json.load(open(C.RPI_SONG_META))
    except (OSError, ValueError):
        frozen = {}
    for k, e in frozen.items():
        sid = int(k)
        if sid not in want:
            continue
        m = meta.setdefault(sid, {"artists": [], "album": (0, "")})
        if not m["artists"]:
            ids, nms = e.get("artist_ids") or [], e.get("artists") or []
            m["artists"] = [(ids[i] if i < len(ids) and ids[i] else 0, n.strip())
                            for i, n in enumerate(nms) if n]
        if not m["album"][1]:
            m["album"] = ((e.get("album_id") or 0), (e.get("album") or "").strip())
    return meta


def esc(text):
    return (text or "").replace("|", "\\|")


def artist_label(name, aid):
    """文档内的歌手写法：有 id 给链接，无 id 只留名字并标记。"""
    if aid:
        return f"[{esc(name)}]({ARTIST_URL.format(aid)})"
    return f"{esc(name)}（无 id）"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=200)
    args = ap.parse_args()
    topn = args.top

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    src = list(csv.DictReader(open(TOP_SONGS, encoding="utf-8")))
    songs = {int(r["song_id"]): r for r in src}
    total_plays = sum(int(r["total"]) for r in src)
    meta = load_meta(set(songs))

    # ---------- 单曲榜 ----------
    song_rows = sorted(
        src,
        key=lambda r: (-int(r["total"]), -int(r["s1_plays"]), -int(r["s3_plays"]),
                       int(r["song_id"])),
    )[:topn]
    song_out = []
    for i, r in enumerate(song_rows, 1):
        sid = int(r["song_id"])
        m = meta.get(sid) or {"artists": [], "album": (0, UNKNOWN_ALBUM)}
        artists = m["artists"] or [(0, a.strip())
                                  for a in (r["artists"] or "").split(" / ") if a.strip()]
        album_id, album_name = m["album"]
        song_out.append({
            "rank": i, "song_id": sid, "song_name": r["song_name"],
            "artists": " / ".join(n for _, n in artists),
            "album": album_name or UNKNOWN_ALBUM,
            "album_id": album_id or "",
            "total": int(r["total"]), "s1_plays": int(r["s1_plays"]),
            "s3_plays": int(r["s3_plays"]), "gap_supplement": int(r["gap_supplement"]),
            "song_url": SONG_URL.format(sid),
            "md_artists": " / ".join(artist_label(n, aid) for aid, n in artists),
            "md_album": (f"[{esc(album_name)}]({ALBUM_URL.format(album_id)})"
                         if album_id else esc(album_name or UNKNOWN_ALBUM)),
            "md_song": f"[{esc(r['song_name'])}]({SONG_URL.format(sid)})",
        })

    # ---------- 歌手榜 ----------
    agg = collections.defaultdict(lambda: {
        "plays": 0, "songs": 0, "s1": 0, "s3": 0, "gap": 0,
        "top_song": "", "top_song_plays": 0,
    })
    for sid, r in songs.items():
        tot = int(r["total"])
        m = meta.get(sid) or {"artists": []}
        for aid, name in m["artists"]:
            key = aid if aid else "name:" + name
            a = agg[key]
            a["plays"] += tot
            a["songs"] += 1
            a["s1"] += int(r["s1_plays"])
            a["s3"] += int(r["s3_plays"])
            a["gap"] += int(r["gap_supplement"])
            if tot > a["top_song_plays"]:
                a["top_song"], a["top_song_plays"] = r["song_name"], tot

    def artist_sort(kv):
        key, v = kv
        # 断并列：播放 ↓ → 曲数 ↓ → 有 id 的按 id、无 id 的排在后面按名
        name = key.split("name:", 1)[1] if isinstance(key, str) else ""
        return (-v["plays"], -v["songs"], 1 if isinstance(key, str) else 0,
                key if not isinstance(key, str) else 0, name)

    id2name = {}
    for m in meta.values():
        for aid, name in m["artists"]:
            if aid and aid not in id2name:
                id2name[aid] = name

    artist_rank = sorted(agg.items(), key=artist_sort)
    artist_out = []
    for i, (key, v) in enumerate(artist_rank[:topn], 1):
        aid = 0 if isinstance(key, str) else key
        name = (key.split("name:", 1)[1] if isinstance(key, str)
                else id2name.get(aid, str(aid)))
        artist_out.append({"rank": i, "key": key, "aid": aid, "name": name,
                           "plays": v["plays"], "songs": v["songs"], **v})

    # ---------- 专辑榜 ----------
    al_agg = collections.defaultdict(lambda: {
        "plays": 0, "songs": 0, "top_song": "", "top_song_plays": 0, "top_artists": "",
    })
    for sid, r in songs.items():
        tot = int(r["total"])
        m = meta.get(sid) or {"artists": [], "album": (0, UNKNOWN_ALBUM)}
        alid, alname = m["album"]
        key = alid if alid else "name:" + (alname or UNKNOWN_ALBUM)
        a = al_agg[key]
        a["plays"] += tot
        a["songs"] += 1
        if tot > a["top_song_plays"]:
            a["top_song"], a["top_song_plays"] = r["song_name"], tot
            a["top_artists"] = " / ".join(n for _, n in m["artists"])

    def album_sort(kv):
        key, v = kv
        return (-v["plays"], -v["songs"], 1 if isinstance(key, str) else 0,
                key if not isinstance(key, str) else 0,
                key if isinstance(key, str) else "")

    album_rank = sorted(al_agg.items(), key=album_sort)
    id2album = {}
    for m in meta.values():
        alid, alname = m["album"]
        if alid and alname and alid not in id2album:
            id2album[alid] = alname
    album_out = []
    for i, (key, v) in enumerate(album_rank[:topn], 1):
        alid = 0 if isinstance(key, str) else key
        name = (key.split("name:", 1)[1] if isinstance(key, str)
                else id2album.get(alid, str(alid)))
        album_out.append({"rank": i, "album_id": alid, "album": name, **v})

    # ---------- CSV ----------
    with open(OUT_DIR / "songs.csv", "w", newline="", encoding="utf-8") as f:
        cols = ["rank", "song_id", "song_name", "artists", "album", "album_id",
                "total", "s1_plays", "s3_plays", "gap_supplement", "song_url"]
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(song_out)

    with open(OUT_DIR / "artists.csv", "w", newline="", encoding="utf-8") as f:
        cols = ["rank", "artist_id", "artist", "plays", "share_pct", "songs",
                "s1_plays", "s3_plays", "gap_supplement", "top_song", "top_song_plays",
                "artist_url"]
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for r in artist_out:
            w.writerow({
                "rank": r["rank"],
                "artist_id": r["aid"] or "",
                "artist": r["name"],
                "plays": r["plays"],
                "share_pct": round(r["plays"] / total_plays * 100, 2),
                "songs": r["songs"],
                "s1_plays": r["s1"], "s3_plays": r["s3"], "gap_supplement": r["gap"],
                "top_song": r["top_song"], "top_song_plays": r["top_song_plays"],
                "artist_url": ARTIST_URL.format(r["aid"]) if r["aid"] else "",
            })

    with open(OUT_DIR / "albums.csv", "w", newline="", encoding="utf-8") as f:
        cols = ["rank", "album_id", "album", "primary_artist", "plays", "share_pct",
                "songs", "top_song", "top_song_plays", "album_url"]
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for r in album_out:
            w.writerow({
                "rank": r["rank"],
                "album_id": r["album_id"] or "",
                "album": r["album"],
                "primary_artist": r["top_artists"],
                "plays": r["plays"],
                "share_pct": round(r["plays"] / total_plays * 100, 2),
                "songs": r["songs"],
                "top_song": r["top_song"], "top_song_plays": r["top_song_plays"],
                "album_url": ALBUM_URL.format(r["album_id"]) if r["album_id"] else "",
            })

    # ---------- Markdown ----------
    n_artists_total = len(artist_rank)
    n_albums_total = len(album_rank)
    n_zero_id = sum(1 for k in agg if isinstance(k, str))
    n_zero_songs = sum(1 for sid, r in songs.items()
                       if any(not aid for aid, _ in (meta.get(sid) or {}).get("artists", [])))
    song_cut, artist_cut, album_cut = song_out[-1]["total"], artist_out[-1]["plays"], album_out[-1]["plays"]
    song_ties = sum(1 for r in src if int(r["total"]) == song_cut)
    artist_ties = sum(1 for _, v in artist_rank if v["plays"] == artist_cut)
    album_ties = sum(1 for _, v in album_rank if v["plays"] == album_cut)
    song_sum = sum(r["total"] for r in song_out)

    lines = []
    lines.append("# 参考：播放榜单 Top 200（单曲 / 歌手 / 专辑）\n")
    lines.append(f"> 生成：{C.now_iso()}；脚本 `scripts/export_top200_boards.py`；数据截止 `{C.CUTOFF_STR}`（Asia/Shanghai）")
    lines.append(f"> 数据源：`data/top-songs/top_songs_2026.csv`（3,537 首全量，只读）＋ `../music-taste/raw/meta.sqlite3` 的专辑/歌手署名（`song_meta.json` 兜底）")
    lines.append("> 配套数据：`data/top200/songs.csv`、`data/top200/artists.csv`、`data/top200/albums.csv`")
    lines.append("> 关联：[报告-单曲播放Top20](报告-单曲播放Top20.md)（Top 20 分源明细）、[报告-artist盘点](报告-artist盘点.md)（按名聚合 TOP 50 + P 主/非 P 主）、[报告-年度总量盘点](报告-年度总量盘点.md)（总量口径）\n")

    lines.append("## 口径速览\n")
    lines.append("- **有效播放** ＝ 沿用 `top_songs_2026.csv` 的 `total`：S1 树莓派主段（2026-01-01~06-05，`listened_sec ≥ 30`，含挂机）＋ S3 官方逐条（2026-09-03~12-20，`effective=1`）＋ 空档期 2026-07/08 官方月报 `topSongBlock` 补充；已做同作品合并（《光与影的对白》并入云盘条目）。全量 3,537 首 / 13,879 播。")
    lines.append("- **排序与断并列**：单曲 `播放↓ → S1↓ → S3↓ → song_id↑`；歌手 `播放↓ → 曲数↓ → 有 id 优先、id↑ / 无 id 按名`；专辑 `播放↓ → 曲数↓ → 有 id 优先、id↑`。")
    lines.append(f"- **歌手聚合按 artist id**：id 为 0/null 的署名（{n_zero_songs} 首歌曲）**不并进同名有 id 的行**，单列一行并在名字后标「无 id」，也不给链接——按名合并会把「洛天依」「洛天依Official」这类不同条目混在一起，反之按 id 一刀切又会把缺 id 的署名堆成一个巨大条目。")
    lines.append("- **歌手榜为参与计**：合唱曲每位歌手各记全曲播放，故各歌手 plays 之和大于总播放 13,879。")
    lines.append("- **专辑榜按 `al.id` / `album_id` 聚合**：无专辑信息的曲目归「未知专辑」；「歌手」列取该专辑播放最高曲目的署名。")
    lines.append("- 链接均为网易云 web 版（`music.163.com`）；无 id 的行不给链接。\n")

    lines.append(f"## 一、单曲 Top {topn}\n")
    lines.append(f"第 {topn} 名门槛 **{song_cut} 播**（全量 {len(src):,} 首，同分 {song_ties} 首，"
                 f"按断并列规则只取前 {topn}）；前 {topn} 首合计 {song_sum:,} 播，"
                 f"占全量 {song_sum / total_plays * 100:.2f}%。\n")
    lines.append("| # | 歌曲 | 歌手 | 专辑 | 播放量 |")
    lines.append("| ---: | --- | --- | --- | ---: |")
    for r in song_out:
        lines.append(f"| {r['rank']} | {r['md_song']} | {r['md_artists']} | "
                     f"{r['md_album']} | {r['total']} |")
    lines.append("")

    lines.append(f"## 二、歌手 Top {topn}\n")
    lines.append(f"第 {topn} 名门槛 **{artist_cut} 播**（全量 {n_artists_total:,} 个歌手键，同分 {artist_ties} 个；"
                 f"其中缺 id 单列 {n_zero_id} 个）。\n")
    lines.append("| # | 歌手 | 播放量 | 曲数 | 主打曲 |")
    lines.append("| ---: | --- | ---: | ---: | --- |")
    for r in artist_out:
        label = (f"[{esc(r['name'])}]({ARTIST_URL.format(r['aid'])})" if r["aid"]
                 else f"{esc(r['name'])}（无 id）")
        lines.append(f"| {r['rank']} | {label} | {r['plays']} | {r['songs']} | "
                     f"{esc(r['top_song'])}（{r['top_song_plays']}） |")
    lines.append("")

    lines.append(f"## 三、专辑 Top {topn}\n")
    lines.append(f"第 {topn} 名门槛 **{album_cut} 播**（全量 {n_albums_total:,} 个专辑键，同分 {album_ties} 个）。\n")
    lines.append("| # | 专辑 | 歌手 | 播放量 | 曲数 |")
    lines.append("| ---: | --- | --- | ---: | ---: |")
    for r in album_out:
        if r["album_id"]:
            label = f"[{esc(r['album'])}]({ALBUM_URL.format(r['album_id'])})"
        elif r["album"] == UNKNOWN_ALBUM:
            label = UNKNOWN_ALBUM
        else:
            label = f"{esc(r['album'])}（无 id）"
        lines.append(f"| {r['rank']} | {label} | {esc(r['top_artists'])} | {r['plays']} | {r['songs']} |")
    lines.append("")

    lines.append("## 与既有报告的差异\n")
    lines.append("- [报告-单曲播放Top20](报告-单曲播放Top20.md) 只列 20 首并给 S1/S3/月报分源与挂机拆分；本表单曲榜扩到 200 首、只留合计值（分源在 `data/top200/songs.csv`）。")
    lines.append("- [报告-artist盘点](报告-artist盘点.md) 按**艺人名**聚合、洛天依与洛天依Official 分列、缺 id 署名并入同名行；本表改按 **id** 聚合、缺 id 单列，因此同一名字可能出现「有 id」与「（无 id）」两行，名次与曲数也与该报告不同。")
    lines.append("- 本表不含人工归类（P 主/声库/厂牌）、不做别名合并，只做机械聚合。\n")

    lines.append("## 复现\n")
    lines.append("```bash\npython3 scripts/export_top200_boards.py          # 默认 Top 200\npython3 scripts/export_top200_boards.py --top 50 # 改门槛\n```")

    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"单曲 {len(song_out)} 行（门槛 {song_out[-1]['total']} 播，全量 {len(src)} 首）")
    print(f"歌手 {len(artist_out)} 行（门槛 {artist_out[-1]['plays']} 播，全量 {n_artists_total} 个键，"
          f"缺 id 单列 {n_zero_id} 个）")
    print(f"专辑 {len(album_out)} 行（门槛 {album_out[-1]['plays']} 播，全量 {n_albums_total} 个键）")
    print(f"写出 {C.rel(OUT_MD)}、{C.rel(OUT_DIR / 'songs.csv')}、"
          f"{C.rel(OUT_DIR / 'artists.csv')}、{C.rel(OUT_DIR / 'albums.csv')}")


if __name__ == "__main__":
    main()
