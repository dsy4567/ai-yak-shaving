#!/usr/bin/env python3
"""为 music-taste 文档中的歌名/专辑名/ID 添加网易云链接（纯本地数据，不联网）。

规则：
- 《歌名》：唯一命中 → song 链接；同名多 ID → 搜索链接；未命中 → 不动
- 专辑《x》：优先按专辑名解析
- ID xxx / `数字`：按 song/album/artist/playlist 四个命名空间消歧，唯一才加
"""
import collections
import glob
import json
import os
import re
import shutil
import urllib.parse

BASE = "/home/dsy/Projects/temp/music-taste"
BACKUP = "/tmp/netease-link-backup"
ID_LIMIT = 10**12  # 云盘/私有曲目 ID 超大，排除

song_by_name = collections.defaultdict(set)
album_by_name = collections.defaultdict(set)
playlist_by_name = collections.defaultdict(set)
artist_by_name = collections.defaultdict(set)
song_search_names = set()
album_prefer = {}  # 歌名 -> 强制指定的专辑 ID（同名歌曲/其他同名专辑让位）
artist_prefer = {}  # 艺人名 -> 强制指定的艺人 ID（分享链接/官方页等权威来源）
song_prefer = {}  # 歌名 -> 强制指定的歌曲 ID（同名多版本已消歧）
no_link_names = set()  # 明确不加链接的歌名（extra JSON 的 no_link 条目）
NS = {k: set() for k in ("song", "album", "artist", "playlist")}
NS_ZH = {"歌曲": "song", "专辑": "album", "歌单": "playlist", "艺人": "artist", "歌手": "artist"}


def norm(s):
    return s.replace("（", "(").replace("）", ")").replace("：", ":").strip().lower() if s else ""


def add_song(sid, name, al=None, ars=None):
    try:
        sid = int(sid)
    except (TypeError, ValueError):
        return
    if sid <= 0 or sid >= ID_LIMIT or not name:
        return
    NS["song"].add(sid)
    song_by_name[norm(name)].add(sid)
    if isinstance(al, dict) and al.get("id") and al.get("name"):
        try:
            aid = int(al["id"])
            if 0 < aid < ID_LIMIT:
                NS["album"].add(aid)
                album_by_name[norm(al["name"])].add(aid)
        except (TypeError, ValueError):
            pass
    for a in ars or []:
        if isinstance(a, dict) and a.get("id"):
            try:
                aid = int(a["id"])
                if 0 < aid < ID_LIMIT:
                    NS["artist"].add(aid)
                    if a.get("name"):
                        artist_by_name[norm(a["name"])].add(aid)
            except (TypeError, ValueError):
                pass


def load_data():
    meta = json.load(open(f"{BASE}/rpi-logs/song_meta.json"))
    for sid, m in meta.items():
        al = {"id": m.get("album_id"), "name": m.get("album")} if m.get("album") else None
        names = m.get("artists") or []
        ids = m.get("artist_ids") or []
        for n, i in zip(names, ids):
            try:
                aid = int(i)
                if 0 < aid < ID_LIMIT:
                    NS["artist"].add(aid)
                    artist_by_name[norm(n)].add(aid)
            except (TypeError, ValueError):
                pass
        add_song(m.get("id") or sid, m.get("name"), al, [{"id": i} for i in ids])

    for f in ("raw/record-all.json", "raw/record-week.json"):
        d = json.load(open(f"{BASE}/{f}"))
        for e in d.get("allData") or d.get("weekData") or []:
            s = e.get("song") or {}
            add_song(s.get("id"), s.get("name"), s.get("al"), s.get("ar"))

    def walk(x):
        if isinstance(x, dict):
            if x.get("songId") and x.get("songName"):
                add_song(x["songId"], x["songName"])
            if x.get("artistId") and x.get("artistName"):
                try:
                    aid = int(x["artistId"])
                    if 0 < aid < ID_LIMIT:
                        NS["artist"].add(aid)
                        artist_by_name[norm(x["artistName"])].add(aid)
                except (TypeError, ValueError):
                    pass
            if isinstance(x.get("id"), int) and isinstance(x.get("name"), str) and ("ar" in x or "artists" in x):
                add_song(x["id"], x["name"], x.get("al"), x.get("ar") or x.get("artists"))
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    for f in glob.glob(f"{BASE}/raw/official/month-*.json") + glob.glob(f"{BASE}/pi_data/playlists/*.json") + [
        f"{BASE}/rpi-logs/local_playlists.json"
    ]:
        try:
            walk(json.load(open(f)))
        except Exception as e:
            print(f"[warn] {f}: {e}")

    for f in glob.glob(f"{BASE}/raw/playlist-*.json"):
        m = re.search(r"playlist-(\d+)", f)
        if m:
            NS["playlist"].add(int(m.group(1)))
        try:
            d = json.load(open(f))
        except Exception:
            continue
        p = d.get("playlist") if isinstance(d, dict) else d
        if isinstance(p, dict):
            if p.get("id"):
                NS["playlist"].add(int(p["id"]))
            if p.get("id") and p.get("name"):
                playlist_by_name[norm(p["name"])].add(int(p["id"]))
            for t in p.get("tracks") or []:
                add_song(t.get("id"), t.get("name"), t.get("al"), t.get("ar"))
            for t in p.get("trackIds") or []:
                if isinstance(t, dict) and t.get("id"):
                    try:
                        sid = int(t["id"])
                        if 0 < sid < ID_LIMIT:
                            NS["song"].add(sid)
                    except (TypeError, ValueError):
                        pass

    for p in json.load(open(f"{BASE}/raw/playlists-meta.json")):
        if p.get("id"):
            NS["playlist"].add(int(p["id"]))
            if p.get("name"):
                playlist_by_name[norm(p["name"])].add(int(p["id"]))

    extra = f"{BASE}/scripts/netease_extra_ids.json"
    if os.path.exists(extra):
        for e in json.load(open(extra)):
            if e.get("search"):
                song_search_names.add(norm(e["name"]))
            elif e.get("no_link"):
                no_link_names.add(norm(e["name"]))
                song_search_names.discard(norm(e["name"]))
            elif e.get("artist_id"):
                try:
                    aid = int(e["artist_id"])
                    if 0 < aid < ID_LIMIT:
                        NS["artist"].add(aid)
                        artist_by_name[norm(e["name"])].add(aid)
                except (TypeError, ValueError):
                    pass
                if e.get("prefer"):
                    artist_prefer[norm(e["name"])] = int(e["artist_id"])
            elif e.get("album_id"):
                try:
                    aid = int(e["album_id"])
                    if 0 < aid < ID_LIMIT:
                        NS["album"].add(aid)
                        album_by_name[norm(e["name"])].add(aid)
                except (TypeError, ValueError):
                    pass
                if e.get("prefer"):
                    album_prefer[norm(e["name"])] = aid
            else:
                add_song(e.get("id"), e.get("name"))
                if e.get("prefer"):
                    try:
                        song_prefer[norm(e["name"])] = int(e["id"])
                    except (TypeError, ValueError):
                        pass


def url(kind, oid):
    return f"https://music.163.com/#/{kind}?id={oid}"


def search_url(name, typ):
    return f"https://music.163.com/#/search/m/?s={urllib.parse.quote(name, safe='')}&type={typ}"


def resolve_name(name, prefer_album=False):
    """-> (kind, url) 或 None"""
    if norm(name) in no_link_names:
        return None
    sid = song_prefer.get(norm(name))
    if sid is not None:
        return ("song", url("song", sid))
    pid = album_prefer.get(norm(name))
    if pid is not None:
        return ("album", url("album", pid))
    prefer = prefer_album
    order = ("album", "song") if prefer else ("song", "album")
    by = {"song": song_by_name, "album": album_by_name, "playlist": playlist_by_name}
    for kind in order:
        ids = by[kind].get(norm(name))
        if ids:
            if len(ids) == 1:
                return (kind, url(kind, next(iter(ids))))
            return ("multi", search_url(name, 10 if kind == "album" else 1))
    ids = by["playlist"].get(norm(name))
    if ids:
        if len(ids) == 1:
            return ("playlist", url("playlist", next(iter(ids))))
        return ("multi", search_url(name, 1000))
    if norm(name) in song_search_names:
        return ("multi", search_url(name, 1))
    return None


def ns_of(num, zh=None):
    hits = [k for k, s in NS.items() if int(num) in s]
    if zh and zh in NS_ZH and NS_ZH[zh] in hits:
        return [NS_ZH[zh]]
    return hits


def process(path):
    text = open(path, encoding="utf-8").read()
    lines = text.split("\n")
    stats = collections.Counter()
    unmatched = set()
    multi_ids = []
    in_code = False

    for i, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue

        # 1) 专辑《x》
        def repl_album(m):
            name = m.group(1)
            r = resolve_name(name, prefer_album=True)
            if r:
                stats["album" if r[0] in ("album", "multi") else "album_song"] += 1
                return f"专辑[{m.group(0)[2:]}]({r[1]})"
            unmatched.add(name)
            return m.group(0)

        # 先做临时标记避免专辑结果被下一轮重复处理：直接替换并靠 [前缀保护
        lines[i] = re.sub(r"专辑《([^》\n]{1,60})》", repl_album, lines[i])

        # 2) 《歌名》
        def repl_song(m):
            if m.start() > 0 and lines[i][m.start() - 1] == "[":
                return m.group(0)
            name = m.group(1)
            r = resolve_name(name)
            if r:
                stats[r[0] if r[0] in ("song", "album", "playlist") else "song_search"] += 1
                return f"[{m.group(0)}]({r[1]})"
            unmatched.add(name)
            return m.group(0)

        lines[i] = re.sub(r"(?<!\[)《([^》\n]{1,60})》", repl_song, lines[i])

        # 3) ID xxx（含 **加粗**）
        def repl_id(m):
            zh, prefix, bold, num, bold2 = m.groups()
            hits = ns_of(num, zh)
            if len(hits) != 1:
                if len(hits) > 1:
                    multi_ids.append(num)
                return m.group(0)
            kind = hits[0]
            stats["id_" + kind] += 1
            return f"{zh or ''}{prefix or ''}ID {bold or ''}[{num}]({url(kind, num)}){bold2 or ''}"

        lines[i] = re.sub(
            r"(歌曲|专辑|歌单|艺人|歌手)?(\s*)ID\s+(\*\*)?(\d{4,12})(\*\*)?", repl_id, lines[i]
        )

        # 4) `数字`（反引号内 ID）——已链接形式 [`num`](url) 以 [ 打头，负向断言跳过
        def repl_bt(m):
            num = m.group(1)
            hits = ns_of(num)
            if len(hits) == 1:
                stats["id_" + hits[0]] += 1
                return f"[`{num}`]({url(hits[0], num)})"
            if len(hits) > 1:
                multi_ids.append(num)
            return m.group(0)

        lines[i] = re.sub(r"(?<!\[)`(\d{4,12})`", repl_bt, lines[i])

    new_text = "\n".join(lines)
    if new_text != text:
        dst = os.path.join(BACKUP, os.path.basename(path))
        if not os.path.exists(dst):  # 只在首次备份，避免覆盖为已链接状态
            os.makedirs(BACKUP, exist_ok=True)
            shutil.copy2(path, dst)
        open(path, "w", encoding="utf-8").write(new_text)
    return stats, unmatched, multi_ids


def main():
    load_data()
    print(
        f"songs={len(NS['song'])} albums={len(NS['album'])} artists={len(NS['artist'])} "
        f"playlists={len(NS['playlist'])} name->song={len(song_by_name)}"
    )
    files = sorted(glob.glob(f"{BASE}/report/*.md") + glob.glob(f"{BASE}/appendix/*.md")) + [
        f"{BASE}/README.md",
        f"{BASE}/校勘-重构版对照.md",
        f"{BASE}/新版报告对比审校-2026-12-04.md",
    ]
    total = collections.Counter()
    all_unmatched = collections.Counter()
    all_multi = collections.Counter()
    for f in files:
        stats, unmatched, multi = process(f)
        if sum(stats.values()) or unmatched:
            rel = os.path.relpath(f, BASE)
            print(f"\n== {rel}: {dict(stats)}")
            for u in sorted(unmatched):
                all_unmatched[u] += 1
            for x in multi:
                all_multi[x] += 1
        total.update(stats)
    print("\n== total:", dict(total))
    print("\nunmatched 《》:", sorted(all_unmatched))
    print("ambiguous IDs:", sorted(all_multi))


if __name__ == "__main__":
    main()
