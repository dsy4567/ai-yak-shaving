#!/usr/bin/env python3
"""IP 与企划盘点：把 2026 有效播放按游戏/IP/中 V 企划归属 → data/ip/ + 报告 md。

口径（详见报告 §1、§9）：
- 播放基数沿用 `data/top-songs/top_songs_2026.csv` 的 `total`
  （S1 树莓派主段 ≥30s 含挂机 + S3 官方逐条 effective + 2026-07/08 月报补充，3,537 首 / 13,879 播）。
- 游戏 IP 归属四路信号，优先级从高到低：
  1) 厂牌署名（铁痕电台-MSR=终末地、塞壬唱片-MSR=明日方舟、HOYO-MiX=米哈游、pjsk 角色组合）
  2) 专辑名正则（原神/星穹铁道/绝区零/崩坏3/明日方舟/终末地/プロジェクトセカイ/東方）
  3) UGC 歌单交集（`data/ip/playlists/`，由 fetch_ip_playlists.js 抓取）
  4) 曲名关键词（仅东方，低置信，标「待核」）
- 中 V 企划（2026-12-27 用户口径）：只计虚拟歌手 / 人声本家、不计同人作品。
  来源仅限品牌 artist id（忘川 27725536）、专题 UGC 歌单、专辑 id、人工补入；
  世末歌者系列按用户确认全量计入（含相似曲名，0 播版本不纳入）；
  妄想症按 DELA/雨狸/崩坏/DJ Soviet 搭档关系剔除同人与翻调；伴奏计入并单列。
- 终末地优先：先判终末地，方舟结果再扣除终末地（两家厂牌账号独立，歌单交集 0）。
- 翻唱：`originCoverType == 2` 或曲名含 Cover/翻唱/カバー/歌ってみた；pjsk 另加「全库存在
  更早发行的同名单曲且署名不含 pjsk 组合」判定（该 IP 平台基本不标 originCoverType；
  该判定只用于 sekai 翻唱版，委托创作的书下曲按企划原创保留）。
  中 V 已人工判定，不跟平台 originCoverType 排。
- 伴奏：曲名含 伴奏/inst./Instrumental/off vocal/カラオケ（中 V 另含 Backingtrack/无念白），
  **计入**总数并单列。「纯音乐」不算。
- 月度 / 首听用事件级（不含空档期月报补充），与 total 有差额，报告里注明。

输入（只读）：data/top-songs/top_songs_2026.csv、data/rpi_play_events.csv、
  data/official_history_events.csv、data/ip/playlists/*.json、../music-taste/raw/meta.sqlite3、
  ../music-taste/rpi-logs/song_meta.json
输出：data/ip/{ip_songs,ip_summary,ip_monthly,ip_unassigned}.csv、ip_playlists.json、
  zhongv_{songs,summary,monthly,excluded}.csv

用法：python3 scripts/analyze_ip.py
"""
import collections
import csv
import json
import pathlib
import re
import sqlite3
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402

TOP_SONGS = C.DATA_DIR / "top-songs" / "top_songs_2026.csv"
IP_DIR = C.DATA_DIR / "ip"
PL_DIR = IP_DIR / "playlists"
RPI_EVENTS = C.DATA_DIR / "rpi_play_events.csv"
S3_EVENTS = C.DATA_DIR / "official_history_events.csv"

IP_ORDER = ["endfield", "arknights", "hi3", "genshin", "starrail", "zzz", "pjsk", "touhou"]
IP_ALIAS = {
    "endfield": "明日方舟：终末地",
    "arknights": "明日方舟",
    "hi3": "崩坏3",
    "genshin": "原神",
    "starrail": "崩坏：星穹铁道",
    "zzz": "绝区零",
    "pjsk": "プロジェクトセカイ（pjsk）",
    "touhou": "东方 Project",
}
HOYO_UNSPLIT = "hoyo_unsplit"
HOYO_UNSPLIT_LABEL = "星布谷地"

# ---- 中 V 企划（2026-12-27 用户口径：只计虚拟歌手 / 人声本家，不计同人作品） ----
ZHONGV_ORDER = ["wangchuan", "shimo", "tianyi", "zhonghua", "xianshi",
                "shizhige", "wangxiang", "artist5", "congzhong"]
ZHONGV_LABEL = {
    "wangchuan": "忘川风华录",
    "shimo": "世末歌者系列",
    "tianyi": "天依游学记",
    "zhonghua": "中华少女&百妖少女",
    "xianshi": "现实逃避Project",
    "shizhige": "时之歌Project",
    "wangxiang": "妄想症系列",
    "artist5": "αrtist5-塔与少女",
    "congzhong": "从众效应",
}
# 企划 → UGC 歌单组（fetch_ip_playlists.js 的 ip 字段）
ZHONGV_PLAYLIST = {
    "shimo": "zhongv_shimo",
    "tianyi": "zhongv_tianyi",
    "zhonghua": "zhongv_zhonghua",
    "wangxiang": "zhongv_wangxiang",
}
# 企划 → 专辑 id（本地 meta 的 album_id）
ZHONGV_ALBUM = {
    "zhonghua": {245146141},      # 中华少女·改（用户 2026-12-27 追加）
    "xianshi": {137388714},       # 现实逃避Project
    "shizhige": {3431057},        # 时之歌Project
    "artist5": {74678656},        # αrtist5
    "congzhong": {35184113, 244799910},  # 从众效应 / perpetual
}
# 忘川风华录只认品牌 artist id
ZHONGV_ARTIST = {"wangchuan": 27725536}
# 人工补入（用户点名，歌单/专辑之外的版本）
ZHONGV_MANUAL_INCLUDE = {
    3409615113: ("zhonghua", "人工补入：百妖少女系列《云青青兮》（手动搜索「百妖少女」）"),
    2045247729: ("zhonghua", "人工补入：《中华少女·终》人声本家（卦者灵风 × 边靖婷，官方认证）"),
    2045247902: ("zhonghua", "人工补入：《中华少女·终》伴奏，随人声本家计入"),
    1947419233: ("artist5", "人工补入：《少女艾尔法》翻唱（网易云无原唱，按用户口径计入）"),
    1992338506: ("artist5", "人工补入：《少女艾尔法》翻唱（Reine 玲音版）"),
}
# 世末歌者系列：歌单内 11 首 + 用户 2026-12-27 确认计入的相似曲名 4 首（0 播版本不纳入）
SHIMO_EXTEND = {
    432430040: "相似曲名：世末歌者（洛天依 / URUUT），用户确认计入",
    2604528479: "相似曲名：世末积雨云 feat. 鬼否（洛天依），用户确认计入",
    495645135: "相似曲名：世末积雨云（UraniumW Remix），用户确认计入",
    1975565017: "相似曲名：COP- hello&bye,days（Atsuko Remix），用户确认计入",
}
SHIMO_ROLE = {
    432430040: "虚拟歌手翻唱",
    2604528479: "合作重编曲",
    495645135: "Remix",
    1975565017: "Remix",
}
# 命中歌单/同名但人工判为同人/翻唱，不计入（列入 zhongv_excluded.csv 备查）
ZHONGV_EXCLUDE = {
    430787181: "中华歌单内，但为真人翻唱（玄觞 Cover 洛天依/乐正绫），不计入",
    1951813227: "妄想症歌单内，但为 AI 翻调（文舞bin），不计入",
    1922678936: "妄想症同人（寒荔戴斗笠/闹闹丶/鬼面P），非 DELA&雨狸 搭档，不计入",
    3322904181: "妄想症同人（尽兴/羽兰），非官方搭档，不计入",
    1960298571: "《二重·变革》原版已下架，此版专辑说明为「翻自 DELA&雨狸」，按翻唱排除",
    1954181209: "αrtist5 翻调专辑内《守门人》，用户口径只计《少女艾尔法》翻唱，不计入",
}


def norm(name):
    s = (name or "").lower().replace(" ", "").replace("　", "")
    s = s.replace("・", "·").replace("＆", "&")
    return s


ENDFIELD_ARTISTS = tuple(norm(x) for x in ("铁痕电台-msr", "铁痕电台"))
ARK_ARTISTS = tuple(norm(x) for x in ("塞壬唱片-msr", "塞壬唱片"))
HOYO_ARTISTS = tuple(norm(x) for x in ("hoyo-mix", "三z-studio", "米哈游"))
PJSK_UNITS = tuple(norm(x) for x in (
    "25時、ナイトコードで。", "Leo/need", "Vivid BAD SQUAD", "Wonderlands×Showtime",
    "MORE MORE JUMP！", "VIRTUAL SINGER", "プロジェクトセカイ",
))


RX = {
    "endfield": re.compile(r"终末地|endfield", re.I),
    "arknights": re.compile(r"明日方舟|arknights|塞壬唱片", re.I),
    "hi3": re.compile(r"崩坏3|崩坏三|崩坏3rd|honkai impact", re.I),
    "genshin": re.compile(r"原神|genshin", re.I),
    "starrail": re.compile(r"星穹铁道|star\s?rail|崩坏[:：]\s*星穹", re.I),
    "zzz": re.compile(r"绝区零|zenless|(?<![a-z])zzz(?![a-z])", re.I),
    "pjsk": re.compile(r"プロジェクトセカイ|project\s?sekai|プロセカ|世界计划|缤纷舞台", re.I),
    "touhou": re.compile(r"東方|东方|touhou|上海アリス|幻想郷|幻想乡", re.I),
    "starbrook": re.compile(r"星布谷地", re.I),
}
RX_COVER_TITLE = re.compile(r"cover|翻唱|カバー|歌ってみた|翻自", re.I)
RX_INST = re.compile(r"伴奏|\binst\.?\b|instrumental|off\s?vocal|カラオケ", re.I)
# 中 V 用更宽的关键词（「无念白inst.」前接汉字，\b 不生效；Backingtrack 也按伴奏处理）
RX_INST_Z = re.compile(r"伴奏|inst|instrumental|off\s?vocal|カラオケ|backing\s?track|无念白", re.I)
PJ_MU = re.compile(r"feat\.|featuring|セカイver|セカイVer|Game\s?size", re.I)
# 东方误收：洛天依《乐鸣东方》、中V 歌手「东方栀子」都不是东方 Project
TOUHOU_FALSE = re.compile(r"乐鸣东方|东方栀子", re.I)

# 人工归属：HOYO-MiX 合辑专辑名未指向具体作品，靠别名/常识二筛（依据见注）
MANUAL_MAP = {
    1910911958: ("genshin", "专辑「飞彩镌流年」为原神 2022 新春 EP"),  # 神女劈观
    1426089657: ("hi3", "同曲原版已归崩坏3，伴奏同源"),  # Starfall (伴奏)
    1882642256: ("hi3", "崩坏3 动画短片印象曲系列（同 TruE/Moon Halo/Rubia）"),  # Oracle
    2026565329: ("hi3", "崩坏3 动画短片印象曲系列"),  # Da Capo
    1460939432: ("hi3", "崩坏3 动画短片印象曲系列（Hanser 演唱）"),  # Hidden Heart
}
# 3471808567《居谷地，见繁星》属米哈游《星布谷地》，按用户 2026-12-27 口径单列为「星布谷地」
# （原「米哈游（合辑未拆分）」改名；靠专辑名「星布谷地-…PV原声集」命中，见 RX["starbrook"]）

# 人工剔除：专辑/曲名像某 IP，但实为别的作品（用户确认或明显误收）
MANUAL_EXCLUDE = {
    478344800: "专辑《东方百花录》但为洛天依中 V 原创，非东方 Project（用户确认）",  # 花吹雪
}


def norm_title(t):
    s = re.sub(r"[（(\[].*?[)）\]]", "", t or "")
    s = re.sub(r"\s*(feat\.|featuring).*$", "", s, flags=re.I)
    s = re.sub(r"[（(].*$", "", s)
    return s.strip().lower().replace(" ", "")


def load_meta(want):
    """song_id → {artists:[(id,name)], album:(id,name), company, publish_time}"""
    meta = {}
    con = sqlite3.connect(C.META_DB)
    for sid, cid, aj, rj in con.execute("select id, album_id, alias_json, raw_json from songs"):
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
        try:
            alias_list = json.loads(aj) if aj else []
        except ValueError:
            alias_list = []
        alias = " ".join([x for x in alias_list if x] + [x for x in (d.get("alia") or []) if x])
        meta[sid] = {"artists": xs, "album": album, "company": "", "alias": alias,
                     "publish_time": d.get("publishTime") or 0,
                     "oct": d.get("originCoverType")}
    comp = {aid: (c or "") for aid, c in con.execute("select id, company from albums")}
    comp_name = {aid: (n or "") for aid, n in con.execute("select id, name from albums")}
    con.close()

    try:
        frozen = json.load(open(C.RPI_SONG_META))
    except (OSError, ValueError):
        frozen = {}
    for k, e in frozen.items():
        sid = int(k)
        if sid not in want:
            continue
        m = meta.setdefault(sid, {"artists": [], "album": (0, ""), "company": "",
                                  "alias": "", "publish_time": 0, "oct": None})
        if not m["artists"]:
            ids, nms = e.get("artist_ids") or [], e.get("artists") or []
            m["artists"] = [(ids[i] if i < len(ids) and ids[i] else 0, n.strip())
                            for i, n in enumerate(nms) if n]
        if not m["album"][1]:
            m["album"] = ((e.get("album_id") or 0), (e.get("album") or "").strip())

    for sid, m in meta.items():
        alid, alname = m["album"]
        m["company"] = comp.get(alid, "")
        if not alname:
            m["album"] = (alid, comp_name.get(alid, ""))
        # 全库扫描时 meta 里可能缺 oct（song_meta.json 无该字段），留 None
    return meta


def load_song_facts(want):
    """song_id → (artist_id 集合, album_id)，直接读 meta 库，补 raw_json 缺 ar/al 的情况。"""
    art = collections.defaultdict(set)
    alb = {}
    con = sqlite3.connect(C.META_DB)
    for sid, aid in con.execute("select song_id, artist_id from song_artists"):
        if sid in want and aid:
            art[sid].add(aid)
    for sid, aid in con.execute("select id, album_id from songs"):
        if sid in want:
            alb[sid] = aid or 0
    con.close()
    return art, alb


def load_playlists():
    """ip → {playlist_id, name, creator, count, songs:set}"""
    out = collections.defaultdict(list)
    for p in sorted(PL_DIR.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        out[d["ip"]].append({
            "playlist_id": d["playlist_id"], "playlist_name": d["playlist_name"],
            "creator": d.get("creator"), "track_count": d["track_count"],
            "songs": {s["id"] for s in d["songs"]},
            "song_meta": {s["id"]: s for s in d["songs"]},
        })
    return out


ZH_DEEP_ALBUMS = {
    "artist5": [74678656],
    "shizhige": [3431057],
    "congzhong": [35184113, 244799910],
    "zhonghua": [245146141],
}


def load_zh_prior(zh_rows, songs, pls=None):
    """2026 前（2024-09-22～2025-12-31）企划播放，口径同 2026（listened_sec ≥ 30）。"""
    con = sqlite3.connect(C.META_DB)
    cand = {}
    names = {str(r[0]): r[1] for r in con.execute("select id, name from songs")}
    for key, aids in ZH_DEEP_ALBUMS.items():
        ids = set()
        for aid in aids:
            ids |= {str(r[0]) for r in con.execute("select id from songs where album_id=?", (aid,))}
        cand[key] = ids
    con.close()
    for r in zh_rows:
        if r["project"] in cand:
            cand[r["project"]].add(str(r["song_id"]))
    if pls:
        for it in pls.get(ZHONGV_PLAYLIST.get("zhonghua", "zhonghua"), []):
            cand["zhonghua"] |= {str(s) for s in it["songs"]}
    prior = collections.defaultdict(lambda: collections.defaultdict(list))
    with open(C.RPI_ACTIONS) as f:
        for line in f:
            d = json.loads(line)
            if d.get("action") != "play_track":
                continue
            ts = d.get("ts") or ""
            if not ("2024-09-22" <= ts[:10] <= "2025-12-31"):
                continue
            sid = str(d.get("song_id") or "")
            for key, ids in cand.items():
                if sid in ids:
                    prior[key][sid].append((ts, int(d.get("listened_sec") or 0)))
    out = {}
    for key in ZH_DEEP_ALBUMS:
        p = prior.get(key, {})
        eff = {s: v for s, v in p.items() if any(x[1] >= 30 for x in v)}
        months = collections.Counter()
        for v in eff.values():
            for x in v:
                if x[1] >= 30:
                    months[x[0][:7]] += 1
        tops = sorted(((sum(1 for x in v if x[1] >= 30), s) for s, v in eff.items()), reverse=True)
        zs = {str(r["song_id"]) for r in zh_rows if r["project"] == key and int(r["total"]) > 0}
        out[key] = {
            "songs": len(eff),
            "plays": sum(1 for v in eff.values() for x in v if x[1] >= 30),
            "all": sum(len(v) for v in p.values()),
            "first": min((x[0] for v in eff.values() for x in v if x[1] >= 30), default=""),
            "last": max((x[0] for v in eff.values() for x in v if x[1] >= 30), default=""),
            "months": sorted(months.items()),
            "top": [(n, names.get(s, s)) for n, s in tops[:3]],
            "overlap": len(set(eff) & zs),
            "new": len(zs - set(eff)),
            "new_names": [names.get(s, s) for s in sorted(zs - set(eff))],
            "prior_only": [names.get(s, s) for s in sorted(set(eff) - zs)],
            "first_log": min(((ts, names.get(s, s), sec) for s, v in p.items()
                              for ts, sec in v if sec >= 30), default=("", "", 0)),
        }
    return out


def load_events(ip_of):
    """song_id → 首听/末听日期；ip → 月度 / 逐日播放（事件级，口径同 total 但无月报补充）。"""
    first, last = {}, {}
    monthly = collections.Counter()
    daily = collections.Counter()
    with open(RPI_EVENTS) as f:
        for r in csv.DictReader(f):
            if not (r["date"] < "2026-06-06") or r["short_play_lt30"] != "0" or not r["song_id"]:
                continue
            sid = int(r["song_id"])
            if sid not in ip_of:
                continue
            d = r["date"]
            first[sid] = min(first.get(sid, d), d)
            last[sid] = max(last.get(sid, d), d)
            monthly[(ip_of[sid], d[:7])] += 1
            daily[(ip_of[sid], d)] += 1
    with open(S3_EVENTS) as f:
        for r in csv.DictReader(f):
            if r["effective"] != "1":
                continue
            sid = int(r["song_id"])
            if sid not in ip_of:
                continue
            d = r["date"]
            first[sid] = min(first.get(sid, d), d)
            last[sid] = max(last.get(sid, d), d)
            monthly[(ip_of[sid], d[:7])] += 1
            daily[(ip_of[sid], d)] += 1
    return first, last, monthly, daily


def md_link(name, url):
    return f"[{name}]({url})"


def build_report(summary, rows_out, un_rows, pl_index, monthly, songs, total_all,
                 zh_summary=None, zh_rows=None, zh_excluded=None, zh_album=None, zh_daily=None,
                 zh_prior=None):
    """生成 报告-ip与企划盘点.md（表格与统计全自动，解读文字为模板）。"""
    zh_summary = zh_summary or {}
    zh_rows = zh_rows or []
    zh_excluded = zh_excluded or []
    zh_album = zh_album or {}
    zh_daily = zh_daily or {}
    zh_prior = zh_prior or {}
    by_ip = collections.defaultdict(list)
    for r in rows_out:
        if not int(r["is_cover"]):
            by_ip[r["ip"]].append(r)
    for ip in by_ip:
        by_ip[ip].sort(key=lambda r: (-int(r["total"]), int(r["song_id"])))

    by_zh = collections.defaultdict(list)
    for r in zh_rows:
        by_zh[r["project"]].append(r)
    for key in by_zh:
        by_zh[key].sort(key=lambda r: (-int(r["total"]), int(r["song_id"])))

    def top_table(ip, n=10):
        lines = ["| # | 歌曲 | 歌手 | 专辑 | 播放 |", "| ---: | --- | --- | --- | ---: |"]
        for i, r in enumerate(by_ip[ip][:n], 1):
            lines.append(f"| {i} | {md_link(r['song_name'], r['song_url'])} | {r['artists']} | "
                         f"{r['album']} | {r['total']} |")
        return lines

    def peak_month(ip):
        rows = [(mo, n) for (i, mo), n in monthly.items() if i == ip]
        if not rows:
            return ("—", 0)
        return max(rows, key=lambda x: x[1])

    def albums(ip, n=3):
        c = collections.Counter()
        p = collections.Counter()
        for r in by_ip[ip]:
            if r["album"]:
                c[r["album"]] += 1
                p[r["album"]] += int(r["total"])
        return [(a, p[a], c[a]) for a, _ in p.most_common(n)]

    def zh_table(key, n=10):
        lines = ["| # | 歌曲 | 歌手 | 专辑 | 播放 | 类型 |", "| ---: | --- | --- | --- | ---: | --- |"]
        for i, r in enumerate(by_zh[key][:n], 1):
            lines.append(f"| {i} | {md_link(r['song_name'], r['song_url'])} | {r['artists']} | "
                         f"{r['album']} | {r['total']} | {r['role']} |")
        return lines

    def zh_peak(key):
        rows = [(mo, n) for (i, mo), n in monthly.items() if i == key]
        if not rows:
            return ("—", 0)
        return max(rows, key=lambda x: x[1])

    def zh_albums(key, n=3):
        c = collections.Counter()
        p = collections.Counter()
        for r in by_zh[key]:
            if r["album"]:
                c[r["album"]] += 1
                p[r["album"]] += int(r["total"])
        return [(a, p[a], c[a]) for a, _ in p.most_common(n)]

    L = []
    L.append("# 报告：IP 与企划盘点（2026）\n")
    L.append(f"> 生成：{C.now_iso()}；脚本 `scripts/analyze_ip.py`；数据截止 `{C.CUTOFF_STR}`（Asia/Shanghai）")
    L.append("> 数据源：`data/top-songs/top_songs_2026.csv`（3,537 首 / 13,879 播，只读）＋ "
             "`../music-taste/raw/meta.sqlite3`（署名/专辑/别名/歌词署名）＋ `data/ip/playlists/`（59 个 UGC 歌单，"
             "由 `scripts/fetch_ip_playlists.js` 匿名抓取）")
    L.append("> 配套数据：`data/ip/ip_songs.csv`（游戏 IP 歌级明细）、`ip_summary.csv`（IP 级汇总）、"
             "`ip_monthly.csv`（逐月）、`ip_unassigned.csv`（疑似未归属）、`ip_playlists.json`（歌单出处）、"
             "`zhongv_songs.csv` / `zhongv_summary.csv` / `zhongv_monthly.csv` / `zhongv_excluded.csv`（中 V 企划）")
    L.append("> 关联：[报告-artist盘点](报告-artist盘点.md)（艺人维度，其 IP/企划篇本次补全）、"
             "[参考-播放榜单Top200](参考-播放榜单Top200.md)（同一播放底座）\n")

    L.append("## 1. 口径与方法\n")
    L.append("**播放基数**：沿用 `top_songs_2026.csv` 的 `total`——S1 树莓派主段（2026-01-01～06-05，"
             "`listened_sec ≥ 30`，含挂机）＋ S3 官方逐条（2026-09-03～12-20，`effective=1`）＋ "
             "空档期 2026-07/08 官方月报补充；全量 3,537 首 / 13,879 播，与 Top200 完全同底。\n")
    L.append("**归属四路信号**（优先级从高到低，同一首歌取最高一级，全部命中路径写进 `ip_songs.csv` 的 `sources`）：\n")
    L.append("1. **厂牌 / 角色组合署名**：`铁痕电台-MSR` → 明日方舟：终末地；`塞壬唱片-MSR` → 明日方舟；"
             "`HOYO-MiX` → 米哈游系（靠专辑名再拆到具体作品）；pjsk 的角色组合（25時、Leo/need、Vivid BAD SQUAD、"
             "MORE MORE JUMP！、Wonderlands×Showtime、VIRTUAL SINGER）。")
    L.append("2. **专辑名 / 别名（alia）**：平台别名常直接写明，如「游戏《明日方舟》五周年纪念曲」"
             "「崩坏3《薪炎永燃》动画短片印象曲」「《绝区零》妄想天使EP」，比曲名可靠。")
    L.append("3. **UGC 歌单交集**：8 个有歌单的游戏 IP 共 55 个歌单（官方原声集优先，玩家精选补召）；"
             "中 V 4 个企划另有 4 个专题歌单（见 §9）。")
    L.append("4. **曲名关键词**：仅用于「崩坏：星穹铁道」「原神」等不歧义的 IP 名，置信度中。\n")
    L.append("**终末地优先**：先判终末地，方舟结果再扣除终末地。两家各有独立厂牌账号（铁痕电台-MSR / 塞壬唱片-MSR），"
             "实测歌单交集为 0，但方舟歌单会把终末地曲目一起收进去，所以必须先去重。\n")
    L.append("**翻唱排除**：`originCoverType == 2`，或曲名含 Cover / 翻唱 / カバー / 歌ってみた。"
             "pjsk 例外——平台几乎不标该 IP 的翻唱（sekai ver. 大量标为 0/未知），故另加判定："
             "「全库存在更早发行的同名单曲、且署名不含 pjsk 组合」即视为翻唱。"
             "该判定只用于 sekai 翻唱版；委托创作的书下曲属于企划原创，不按翻唱剔除。\n")
    L.append("**伴奏计入**：曲名含 伴奏 / inst. / Instrumental / off vocal / カラオケ 的版本计入总量，并在总览单列；"
             "「纯音乐」不算伴奏（原神/绝区零 OST 本身多为纯音乐）。\n")
    L.append("**同人作品**：命中的 UGC 歌单混收官方与同人，命中即计入（用户口径：巨头 / 以同人生态为主的 IP 计入同人作品）。"
             "东方按同人生态为主全计；米哈游、鹰角、pjsk 同样收同人二创，靠置信度与来源列区分。\n")
    L.append("**中 V 企划（§9）**：只计虚拟歌手 / 人声本家，**不计同人作品**。归属只用用户点名的来源："
             "品牌 artist id（忘川风华录 27725536）、专题 UGC 歌单、专辑 id、人工补入。"
             "世末歌者系列按用户确认全量计入，相似曲名的翻唱/翻调/重混 4 首也计入（0 播版本不纳入）；"
             "妄想症系列按 DELA / 雨狸 / 崩坏 / DJ Soviet 的搭档关系剔除同人与翻调；"
             "伴奏照常计入并单列，不按平台 `originCoverType` 误排人声本家与无原唱翻唱。\n")

    L.append("## 2. 总览\n")
    L.append("| 系 | IP / 企划 | 曲数 | 播放 | 占全量 | 首听 | 末听 | 最高单曲 | 高/中/人工 |")
    L.append("| --- | --- | ---: | ---: | ---: | --- | --- | --- | --- |")
    series_of = {ip: "米哈游系" for ip in ("genshin", "starrail", "zzz", "hi3", HOYO_UNSPLIT)}
    series_of.update({ip: "鹰角系" for ip in ("arknights", "endfield")})
    series_of.update({ip: "其它" for ip in ("pjsk", "touhou")})
    order_idx = {ip: i for i, ip in enumerate(IP_ORDER + [HOYO_UNSPLIT])}
    rows_sorted = sorted(order_idx, key=lambda ip: (-summary[ip]["plays"], order_idx[ip]))
    tot_s = tot_p = 0
    for ip in rows_sorted:
        v = summary[ip]
        tot_s += v["songs"]
        tot_p += v["plays"]
        L.append(f"| {series_of[ip]} | {v['label']} | {v['songs']} | {v['plays']} | {v['share_pct']:.2f}% | "
                 f"{v['first_play'] or '—'} | {v['last_play'] or '—'} | "
                 f"{v['top_song']}（{v['top_song_plays']}） | "
                 f"{v['conf_high']}/{v['conf_medium']}/{v['conf_manual']} |")

    def series_agg(ips):
        s = sum(summary[i]["songs"] for i in ips)
        p = sum(summary[i]["plays"] for i in ips)
        firsts = [summary[i]["first_play"] for i in ips if summary[i]["first_play"]]
        lasts = [summary[i]["last_play"] for i in ips if summary[i]["last_play"]]
        cand = [by_ip[i][0] for i in ips if by_ip[i]]
        top = max(cand, key=lambda r: int(r["total"])) if cand else None
        conf = [sum(summary[i][k] for i in ips) for k in ("conf_high", "conf_medium", "conf_manual")]
        return s, p, min(firsts, default=""), max(lasts, default=""), top, conf

    series_rows = {}
    for name, ips in (("米哈游系", ["genshin", "starrail", "zzz", "hi3", HOYO_UNSPLIT]),
                      ("鹰角系", ["arknights", "endfield"])):
        s, p, first, last, top, (ch, cm, cman) = series_agg(ips)
        series_rows[name] = (s, p)
        L.append(f"| **{name}** | 小计 | **{s}** | **{p}** | **{p / total_all * 100:.2f}%** | "
                 f"{first or '—'} | {last or '—'} | "
                 f"{top['song_name'] if top else '—'}（{top['total'] if top else 0}） | "
                 f"{ch}/{cm}/{cman} |")
    L.append(f"| | **合计** | **{tot_s}** | **{tot_p}** | **{tot_p / total_all * 100:.2f}%** | | | | |")
    L.append("")
    zh_tot_s = sum(v["songs"] for v in zh_summary.values())
    zh_tot_p = sum(v["plays"] for v in zh_summary.values())
    L.append(f"九个游戏 IP（含星布谷地 1 首）合计 **{tot_s} 首 / {tot_p} 播，占全量 {tot_p / total_all * 100:.2f}%**，"
             f"曲目数占全量 {tot_s / len(songs) * 100:.2f}%；其中米哈游系 "
             f"**{series_rows['米哈游系'][0]} 首 / {series_rows['米哈游系'][1]} 播**、鹰角系 "
             f"**{series_rows['鹰角系'][0]} 首 / {series_rows['鹰角系'][1]} 播**；中 V 九类另见 §9，"
             f"合计 **{zh_tot_s} 首 / {zh_tot_p} 播（{zh_tot_p / total_all * 100:.2f}%）**；"
             f"其余 {total_all - tot_p - zh_tot_p} 播来自未归入本报告的虚拟歌手原创、同人社团与其它流行乐。")
    L.append(f"曲均 {tot_p / max(tot_s, 1):.2f} 播，与全量的 {total_all / len(songs):.2f} 接近，但内部结构分成两派："
             "方舟 / pjsk 曲均 6～8 播（单曲绑定强，少数曲反复听），原神 / 星铁曲均 2.5 左右（广撒网，"
             "OST 与同人二创都只碰几首），东方曲均 3 播但仅 8 首（长尾没被召回）。\n")

    L.append("## 3. 逐 IP\n")
    sections = [
        ("endfield", "3.1 明日方舟：终末地",
         "全部靠 `铁痕电台-MSR` 厂牌署名命中——活动 OST 的专辑名（丹青渡OST、承霆、宜、烬留、向渊行OST…）"
         "不含「终末地」三字，纯关键词一个都抓不到；官方原声集歌单（279 首）只补出 16 首，与厂牌署名高度重合。"),
        ("arknights", "3.2 明日方舟",
         "`塞壬唱片-MSR` 署名 + 别名（「游戏《明日方舟》五周年纪念曲」）+ 原声带歌单三路合围；"
         "《クリスタライズ》《Runaway》这类外部歌手演唱的印象曲/纪念曲，全靠别名救回。"),
        ("hi3", "3.3 崩坏3",
         "崩坏3 的 OST 专辑命名不统一，专辑名命中只有一部分；`TruE`《Moon Halo》《Rubia》《Starfall》《Oracle》"
         "《Da Capo》这些「动画短片印象曲」专辑名就是曲名，靠别名与人工二筛补入。"),
        ("genshin", "3.4 原神",
         "官方原声（HOYO-MiX + 专辑名含「原神-…」）占大头，另有相当比例是**同人二创**"
         "（《让风告诉你》《提瓦特民谣》《我不曾忘记》等，演唱多为原神中文 CV），全部靠歌单命中、标中置信。"),
        ("starrail", "3.5 崩坏：星穹铁道",
         "官方音乐全收录（707 首歌单）+ 专辑名双路；同人二创与角色曲（Hanser、茶理理等唱见）靠曲名与歌单补入，"
         "是本批置信度结构最分散的一个。"),
        ("zzz", "3.6 绝区零",
         "几乎全是官方 EP（专辑/别名直接写「《绝区零》…EP」），召回干净、置信度全高。"),
        ("pjsk", "3.7 プロジェクトセカイ（pjsk）",
         "角色组合署名是唯一可靠锚点：保留的是书下曲 / commissioned 原创（《そこに在る、光。》《限りなく灰色へ》"
         "《Beyond the way》《Henceforth》），sekai 翻唱版按口径剔除；歌单里大量 VOCALOID 原曲（初音ミク / DECO*27 署名）"
         "**不属于 pjsk 企划**，归入未归属附录。"),
        ("touhou", "3.8 东方 Project",
         "你听的是同人改编而非 ZUN 原曲：1,398 首「东方Project-原曲」歌单只命中 1 首，主要靠专辑名（SOUND VOLTEX、"
         "BEMANI×東方Project）与同人歌单命中。同人全计，但歌单覆盖不足，本节是**下限**。"),
    ]
    for ip, title, note in sections:
        v = summary[ip]
        mo, mn = peak_month(ip)
        al = albums(ip)
        L.append(f"### {title}\n")
        L.append(f"**{v['songs']} 首 / {v['plays']} 播（{v['share_pct']:.2f}%）**，"
                 f"首听 {v['first_play'] or '—'}、末听 {v['last_play'] or '—'}，峰值月 {mo}（{mn} 播）；"
                 f"来源 S1 {v['s1_plays']} / S3 {v['s3_plays']} / 月报补 {v['gap_plays']}。{note}\n")
        if al:
            L.append("专辑构成：" + "；".join(f"《{a}》{p} 播 / {c} 首" for a, p, c in al) + "。\n")
        L.extend(top_table(ip))
        L.append("")

    L.append("## 4. 米哈游四作对比\n")
    L.append("| 作品 | 曲数 | 播放 | 占全量 | 首均 | 最高单曲 | 高/中/人工 |")
    L.append("| --- | ---: | ---: | ---: | ---: | --- | --- |")
    for ip in ("genshin", "starrail", "zzz", "hi3"):
        v = summary[ip]
        L.append(f"| {v['label']} | {v['songs']} | {v['plays']} | {v['share_pct']:.2f}% | "
                 f"{v['plays'] / max(v['songs'], 1):.2f} | {v['top_song']}（{v['top_song_plays']}） | "
                 f"{v['conf_high']}/{v['conf_medium']}/{v['conf_manual']} |")
    L.append("")
    L.append("四作合计 "
             f"**{sum(summary[i]['songs'] for i in ('genshin','starrail','zzz','hi3'))} 首 / "
             f"{sum(summary[i]['plays'] for i in ('genshin','starrail','zzz','hi3'))} 播**。")
    L.append("结构差异很清楚：**原神 / 崩铁曲数最多（61 / 75 首）但曲均只有 2.5～2.8 播**，属于「广撒网」——"
             "OST 与同人二创都只碰几首；**绝区零（3.6）与崩坏3（4.2）曲数少、曲均高**，是「少而集中」。"
             "原神的同人二创贡献 58 播（约 34%），演唱者多为原神中文 CV，是四作里唯一靠同人撑起三分之一播放的；"
             "崩坏3 则几乎全压在《薪炎永燃》那批动画短片印象曲上（TruE 17、Oracle 5、Da Capo 3、"
             "Hidden Heart 3、Starfall 2）。\n")

    L.append("## 5. 鹰角双作对比\n")
    a, e = summary["arknights"], summary["endfield"]
    L.append(f"明日方舟 **{a['songs']} 首 / {a['plays']} 播**，终末地 **{e['songs']} 首 / {e['plays']} 播**，"
             f"方舟是终末地的 {a['plays'] / max(e['plays'], 1):.1f} 倍。两家共用同一套「活动 OST 单曲 + 厂牌署名」发行方式，"
             "所以拆分只能靠厂牌账号（塞壬唱片-MSR / 铁痕电台-MSR）；歌单层面两家零交集，说明两套社区歌单各自独立维护。")
    L.append(f"终末地的播放集中在少数活动曲（《何处山海万象生》{by_ip['endfield'][0]['total']} 播为最高），"
             "更像「听到好听的单曲就点开」而不是 OST 循环；方舟则有一批高播单曲（《Radiant》45、《クリスタライズ》42、"
             "《铁花飞》28），是两者形态的主要差别。\n")

    L.append("## 6. 东方与同人生态\n")
    t = summary["touhou"]
    L.append(f"东方合计 {t['songs']} 首 / {t['plays']} 播（{t['share_pct']:.2f}%），全部为中低置信："
             "ZUN 原曲只命中 1 首（《上海紅茶館》），其余是 SOUND VOLTEX / BEMANI 联动改编、幽闭星光（Senya）、"
             "めらみぽっぷ等社团的同人作品。同人**全计**，但 4 个同人歌单只补出 4 首、其余靠专辑名与曲名兜住，"
             "**这是本报告覆盖最薄的一节，数字只能当下限**。")
    L.append("另需注意误收：《乐鸣东方》《唱山》已按 §9 归入天依游学记；"
             "洛天依《花吹雪》（专辑《东方百花录》实为中 V 原创，用户确认）与"
             "中 V 歌手「东方栀子」的作品（署名含「东方」，实为真人/虚拟歌手）仍列在未归属附录，供复核。\n")

    L.append("## 7. 翻唱与伴奏\n")
    pj_cov = [r for r in rows_out if r["ip"] == "pjsk" and int(r["is_cover"])]
    L.append(f"pjsk 按口径剔除翻唱 **{len(pj_cov)} 首 / {sum(int(r['total']) for r in pj_cov)} 播**，"
             "Top：" + "、".join(f"{r['song_name']}（{r['total']}）"
                               for r in sorted(pj_cov, key=lambda x: -int(x['total']))[:5]) + "。"
             "剔除依据是「全库存在更早发行的同名曲 + 署名不含角色组合」，`originCoverType` 在该 IP 上几乎无效。")
    inst = [r for r in rows_out if int(r["is_inst"]) and not int(r["is_cover"])]
    L.append(f"伴奏 **{len(inst)} 首 / {sum(int(r['total']) for r in inst)} 播**（已计入总表）："
             + "、".join(f"{r['song_name']}（{r['total']}）" for r in inst) + "。\n")

    L.append("## 8. 疑似归属但未计入（附录）\n")
    un_pj = [r for r in un_rows if "pjsk 歌单" in r["guess"]]
    un_kw = [r for r in un_rows if "关键词" in r["guess"]]
    L.append(f"`data/ip/ip_unassigned.csv` 共 {len(un_rows)} 首 / {sum(int(r['total']) for r in un_rows)} 播，分三类：\n")
    L.append(f"**A. 命中 pjsk 歌单但实为 VOCALOID 原曲（{len(un_pj)} 首 / "
             f"{sum(int(r['total']) for r in un_pj)} 播）**——这些是 pjsk 收录曲的「原曲版本」，署名是 DECO*27 / "
             "ナユタン星人 / livetune 等原作者 + 初音ミク，按 IP 定义不属于 pjsk 企划（属于虚拟歌手原创）。Top："
             + "、".join(f"{r['song_name']}（{r['total']}）"
                       for r in sorted(un_pj, key=lambda x: -int(x['total']))[:8]) + "。\n")
    L.append(f"**B. 关键词疑似但未达归属条件（{len(un_kw)} 首 / "
             f"{sum(int(r['total']) for r in un_kw)} 播）**——主要是中 V 歌手「东方栀子」系列"
             "（署名含「东方」，实为真人/虚拟歌手，非东方同人）与其它专辑/曲名含「东方」的中 V 原创，留档备查。")
    for r in sorted(un_kw, key=lambda x: -int(x["total"])):
        L.append(f"- {r['song_name']}（{r['total']} 播，{r['artists']}）— {r['guess']}")
    un_mx = [r for r in un_rows if "人工剔除" in r["guess"]]
    if un_mx:
        L.append("")
        L.append(f"**C. 人工剔除（{len(un_mx)} 首 / {sum(int(r['total']) for r in un_mx)} 播）**——"
                 + "；".join(f"{r['song_name']}（{r['total']} 播）— {r['guess']}" for r in un_mx) + "。")
    L.append("")

    L.append("## 9. 中 V 企划\n")
    L.append(f"按 2026-12-27 口径，只计虚拟歌手 / 人声本家、不计同人作品；九类合计 "
             f"**{zh_tot_s} 首 / {zh_tot_p} 播（{zh_tot_p / total_all * 100:.2f}%）**，"
             f"曲目数占全量 {zh_tot_s / len(songs) * 100:.2f}%，曲均 {zh_tot_p / max(zh_tot_s, 1):.2f} 播。"
             "归属全部用你点名的来源（品牌 artist id / 专题歌单 / 专辑 id / 人工补入），"
             "除世末歌者系列按你确认做相似曲名扩展外，没有用曲名关键词扩张，因此置信度以高为主，少数为人工补入与用户确认。\n")
    L.append("| 企划 | 曲数 | 播放 | 占全量 | 首听 | 末听 | 最高单曲 | 高/中/人工 |")
    L.append("| --- | ---: | ---: | ---: | --- | --- | --- | --- |")
    for key in sorted(ZHONGV_ORDER, key=lambda k: -zh_summary[k]["plays"]):
        v = zh_summary[key]
        L.append(f"| {v['label']} | {v['songs']} | {v['plays']} | {v['share_pct']:.2f}% | "
                 f"{v['first_play'] or '—'} | {v['last_play'] or '—'} | "
                 f"{v['top_song']}（{v['top_song_plays']}） | "
                 f"{v['conf_high']}/{v['conf_medium']}/{v['conf_manual']} |")
    L.append(f"| **合计** | **{zh_tot_s}** | **{zh_tot_p}** | "
             f"**{zh_tot_p / total_all * 100:.2f}%** | | | | |")
    L.append("")

    zh_notes = {
        "wangchuan": "全部靠品牌账号 `artist id 27725536` 命中；忘川是企划品牌条目，演唱者为洛天依 / 海伊 / 诗岸 / 星尘等，未混入同人。",
        "shimo": "歌单 16 首命中 11 首、66 播，全部由 COP 承担作词 / 作曲 / 编曲。相似曲名的翻唱 / 翻调 / 重混 4 首 24 播也已按你确认全部计入"
                 "（《世末歌者》《世末积雨云》《hello&bye,days》各版本；歌单里 0 播的日语版、伴奏与《世末四月雨》不纳入）。",
        "tianyi": "歌单 17 首命中 12 首；《乐鸣东方》两个 id（3344327687 / 3386985261）都认，后者本地无播放；"
                  "《唱山》从东方误收名单归位。",
        "zhonghua": "以歌单 25 首为底（剔除真人翻唱《白石溪（玄觞 Cover）》1 首），按你的补充加入"
                    "《中华少女·改》4 首、百妖少女《云青青兮》1 首、《中华少女·终》人声本家及伴奏 2 首；"
                    "`人造情感（星尘Cover）` 属虚拟歌手版本，保留。",
        "xianshi": "只认 album 137388714；16 首中本地听到 8 首，含 2 首伴奏，均为 Soda纯白 / 言和 / 心华 / 洛天依 的企划本家。",
        "shizhige": "只认 album 3431057；21 首中本地 19 首，人声本家与 VOCALOID Ver. 双版本都计（你的口径），"
                    "最高《悬空 VOCALOID Ver.》9 播。",
        "wangxiang": "以歌单 55 首为底、命中 42 首；按 DELA / 雨狸 / 崩坏 / DJ Soviet 的搭档关系剔除同人与翻调 4 首："
                     "AI 翻调《一重加害(AI)》、同人《失重怀想》《亲爱的》、翻调《二重·变革》"
                     "（原版已下架，该版专辑注明「翻自 DELA&雨狸」）。保留你点名的《第一首歌》《多重妄想(V5)》两个例外；"
                     "《三重爱恋》《泠重乞愿》被平台标 cover 但实为官方本家，照常计入；5 首官方伴奏单列。",
        "artist5": "album 74678656 的 7 首全部计入；《少女艾尔法》因网易云无原唱，按你的口径把两版翻唱"
                   "（花汐玖.Alive 21 播、Reine玲音 1 播）都计入；同翻调专辑里的《守门人》不计。",
        "congzhong": "只认两个专辑 35184113 / 244799910，15 首全计，"
                     "含《笨鸟先飞 (Backingtrack)》等伴奏 / 伴唱版本。",
    }
    for i, key in enumerate(ZHONGV_ORDER, 1):
        v = zh_summary[key]
        mo, mn = zh_peak(key)
        al = zh_albums(key)
        L.append(f"### 9.{i} {v['label']}\n")
        L.append(f"**{v['songs']} 首 / {v['plays']} 播（{v['share_pct']:.2f}%）**，"
                 f"首听 {v['first_play'] or '—'}、末听 {v['last_play'] or '—'}，峰值月 {mo}（{mn} 播）；"
                 f"来源 S1 {v['s1_plays']} / S3 {v['s3_plays']} / 月报补 {v['gap_plays']}；"
                 f"伴奏 {v['inst_songs']} 首 {v['inst_plays']} 播。{zh_notes[key]}\n")
        if al:
            L.append("专辑构成：" + "；".join(f"《{a}》{p} 播 / {c} 首" for a, p, c in al) + "。\n")
        L.extend(zh_table(key))
        L.append("")

    L.append("### 9.10 剔除与世末歌者补充\n")
    L.append(f"按「不计同人 / 翻唱」剔除 **{len(zh_excluded)} 首 / "
             f"{sum(int(r['total']) for r in zh_excluded)} 播**（`data/ip/zhongv_excluded.csv`）：\n")
    for r in zh_excluded:
        L.append(f"- {r['song_name']}（{r['total']} 播，{r['artists']}）— {r['reason']}")
    L.append("")
    shimo_extra = [r for r in zh_rows if int(r["song_id"]) in SHIMO_EXTEND]
    if shimo_extra:
        L.append("世末歌者系列的相似曲名 4 首已按你确认计入（`sources` 列标注来源）："
                 + "、".join(f"{r['song_name']}（{r['total']}，{r['role']}）" for r in shimo_extra)
                 + "；歌单里 0 播的日语版、伴奏与《世末四月雨》不纳入。\n")

    L.append("### 9.11 塔与少女 / 时之歌 / 从众效应 收听情况\n")
    deep_keys = ["artist5", "shizhige", "congzhong"]
    dstat = {}
    for key in deep_keys:
        rs = by_zh[key]
        p = sum(int(r["total"]) for r in rs)
        tops = sorted(rs, key=lambda r: -int(r["total"]))
        months = sorted((mo, n) for (i, mo), n in monthly.items() if i == key)
        dstat[key] = {
            "songs": len(rs), "plays": p, "avg": p / max(len(rs), 1),
            "tops": tops, "months": months, "m": dict(months),
            "one": sum(1 for r in rs if int(r["total"]) == 1),
            "top1p": int(tops[0]["total"]) / p * 100 if p else 0,
            "top2p": sum(int(r["total"]) for r in tops[:2]) / p * 100 if p else 0,
            "top3p": sum(int(r["total"]) for r in tops[:3]) / p * 100 if p else 0,
        }
    L.append("| 企划 | 曲数 | 播放 | 曲均 | 最高单曲占比 | Top3 占比 | 专辑覆盖 | 首听 | 末听 | 活跃月 | 最高单日 | 1 播曲 |")
    L.append("| --- | ---: | ---: | ---: | ---: | ---: | --- | --- | --- | ---: | --- | ---: |")
    for key in deep_keys:
        v, s = dstat[key], zh_summary[key]
        alb = zh_album.get(key)
        alb_txt = f"{alb[0]}/{alb[1]}" if alb else "—"
        day, dn = zh_daily.get(key, ("", 0))
        day_txt = f"{day[5:]}（{dn}）" if day else "—"
        L.append(f"| {s['label']} | {v['songs']} | {v['plays']} | {v['avg']:.2f} | {v['top1p']:.1f}% | "
                 f"{v['top3p']:.1f}% | {alb_txt} | {s['first_play'] or '—'} | {s['last_play'] or '—'} | "
                 f"{len(v['months'])} | {day_txt} | {v['one']} |")
    L.append("")
    L.append("月度分布（事件级，不含月报补充）：\n")
    for key in deep_keys:
        v = dstat[key]
        L.append(f"- {zh_summary[key]['label']}：" +
                 "、".join(f"{mo[5:]} 月 {n}" for mo, n in v["months"]) + "。")
    L.append("")

    a, b, c = dstat["artist5"], dstat["shizhige"], dstat["congzhong"]
    sa, sb, sc = zh_summary["artist5"], zh_summary["shizhige"], zh_summary["congzhong"]
    ad, an = zh_daily.get("artist5", ("", 0))
    bd, bn = zh_daily.get("shizhige", ("", 0))
    cd, cn = zh_daily.get("congzhong", ("", 0))
    a1, a2 = a["tops"][0], a["tops"][1]
    ab = zh_album.get("artist5", (0, 0))
    L.append(f"**塔与少女：双峰回访、头部集中。** 1 月 {a['m'].get('2026-01', 0)} 播、"
             f"10 月 {a['m'].get('2026-10', 0)} 播，两轮高峰（单日峰值 {ad[5:]} 的 {an} 播）；"
             f"《{a1['song_name']}》{a1['total']} 播（{a['top1p']:.1f}%）与《{a2['song_name']}》{a2['total']} 播"
             f"合计占 {a['top2p']:.1f}%，Top3 占 {a['top3p']:.1f}%；S1 {sa['s1_plays']} / S3 {sa['s3_plays']}，"
             f"全年都在回访，专辑 {ab[0]}/{ab[1]} 首覆盖。")
    b1, b2 = b["tops"][0], b["tops"][1]
    bb = zh_album.get("shizhige", (0, 0))
    sep = b["m"].get("2026-09", 0)
    L.append(f"**时之歌：9 月一次性扫专辑、极长尾。** 专辑 {bb[0]}/{bb[1]} 首覆盖，但 {b['one']} 首只播 1 次；"
             f"S1 仅 {sb['s1_plays']} 播、S3 {sb['s3_plays']} 播，9 月单月 {sep} 播"
             f"（占 {sep / b['plays'] * 100:.1f}%），其中 {bd[5:]} 一天 {bn} 播"
             f"（占 {bn / b['plays'] * 100:.1f}%）；头部只有《{b1['song_name']}》{b1['total']}、"
             f"《{b2['song_name']}》{b2['total']}，Top3 占 {b['top3p']:.1f}%，没有形成循环。")
    c1, c2 = c["tops"][0], c["tops"][1]
    cc = zh_album.get("congzhong", (0, 0))
    nov = c["m"].get("2026-11", 0)
    L.append(f"**从众效应：11 月集中回补、单曲带动。** 11 月 {nov} 播（占 {nov / c['plays'] * 100:.1f}%），"
             f"其中 {cd[5:]} 一天 {cn} 播；S3 {sc['s3_plays']} / S1 {sc['s1_plays']}；"
             f"《{c1['song_name']}》{c1['total']} 播（{c['top1p']:.1f}%）＋《{c2['song_name']}》{c2['total']} 播，"
             f"Top3 占 {c['top3p']:.1f}%；专辑 {cc[0]}/{cc[1]} 全覆盖，但 {c['one']} 首只播 1 次，"
             "像把整张专辑过了一遍。")
    L.append(f"三者曲均 {a['avg']:.2f} / {b['avg']:.2f} / {c['avg']:.2f}，对照中 V 整体 "
             f"{zh_tot_p / max(zh_tot_s, 1):.2f} 与全量 {total_all / len(songs):.2f}："
             "塔与少女靠两首反复回访，时之歌和从众效应更像整专辑扫描。\n")

    L.append("### 9.12 2026 年之前的收听\n")
    L.append("口径：2024-09-22～2025-12-31 树莓派 `actions.jsonl`（本机可回溯的最早逐条记录），"
             "`listened_sec ≥ 30`，与 2026 同阈值。\n")
    L.append("| 企划 | 2026 前曲数 | 2026 前播放（有效/全部） | 2026 曲数 | 两期重叠 | 2026 新听 | 2026 前首听 | 2026 前末听 |")
    L.append("| --- | ---: | --- | ---: | ---: | ---: | --- | --- |")
    for key in deep_keys:
        q = zh_prior.get(key)
        if not q:
            continue
        L.append(f"| {zh_summary[key]['label']} | {q['songs']} | {q['plays']}/{q['all']} | {dstat[key]['songs']} | "
                 f"{q['overlap']} | {q['new']} | {q['first'][:10] or '—'} | {q['last'][:10] or '—'} |")
    L.append("")
    L.append("2026 前月度分布（有效播放）：\n")
    for key in deep_keys:
        q = zh_prior.get(key)
        if q:
            txt = "、".join(f"{mo}（{n}）" for mo, n in q["months"]) or "无"
            L.append(f"- {zh_summary[key]['label']}：{txt}。")
    L.append("")

    qa, qb, qc = zh_prior.get("artist5"), zh_prior.get("shizhige"), zh_prior.get("congzhong")
    if qa:
        first_y = sum(n for mo, n in qa["months"] if mo.startswith("2024"))
        next_y = sum(n for mo, n in qa["months"] if mo.startswith("2025"))
        ta = "、".join(f"《{n}》{c} 播" for c, n in qa["top"])
        if qa["prior_only"]:
            only_txt = "只有《" + "》《".join(qa["prior_only"]) + "》没在 2026 出现；"
        else:
            only_txt = "全部在 2026 出现；"
        L.append(f"**塔与少女：2024 年就已深度听，2026 是持续回访。** 2026 前已有 {qa['songs']} 首 / "
                 f"{qa['plays']} 播，2024 年 11～12 月两个月就占 {first_y} 播，2025 年全年 {next_y} 播；"
                 f"2026 年又出现 1 月、10 月两次高峰。2026 前头部为{ta}；两年重叠 {qa['overlap']} 首，"
                 f"2026 前听过的曲目里{only_txt}2026 年新增 {qa['new']} 首"
                 f"（{'、'.join(qa['new_names'])}）。")
    if qb:
        top_txt = f"《{qb['top'][0][1]}》{qb['top'][0][0]} 播" if qb["top"] else "无有效播放"
        L.append(f"**时之歌：2026 年才真正展开。** 2026 前只有{top_txt}，全部记录 {qb['all']} 次里"
                 f"只有 {qb['plays']} 次听完；2026 年 19 首里 {qb['new']} 首是新听，"
                 "9 月 9 日一天 17 播，属于「以前点开过、今年才系统听」。")
    if qc:
        qcm = dict(qc["months"])
        top_txt = f"《{qc['top'][0][1]}》{qc['top'][0][0]} 播" if qc["top"] else "无有效播放"
        L.append(f"**从众效应：先单曲循环，2026 才补全专辑。** 2026 前只有{top_txt}，集中在 "
                 f"2025-06（{qcm.get('2025-06', 0)}）、07（{qcm.get('2025-07', 0)}）、"
                 f"09（{qcm.get('2025-09', 0)}）、12（{qcm.get('2025-12', 0)}）；2026 年扩到 15 首，"
                 f"{qc['new']} 首是新听，11 月 20 日一天 17 播，是「单曲先行、专辑后补」的路径。")
    L.append("三种路径对照：塔与少女是 2024 年延续下来的持续回访，时之歌是 2026 年的新发现，"
             "从众效应是单曲先行、2026 年补全专辑。\n")

    L.append("### 9.13 中华少女&百妖少女收听情况\n")
    zrs = by_zh["zhonghua"]
    zp = sum(int(r["total"]) for r in zrs)
    ztops = sorted(zrs, key=lambda r: -int(r["total"]))
    z1 = int(ztops[0]["total"]) / zp * 100
    z3 = sum(int(r["total"]) for r in ztops[:3]) / zp * 100
    z5 = sum(int(r["total"]) for r in ztops[:5]) / zp * 100
    zrole_cnt, zrole_p = collections.Counter(), collections.Counter()
    zalb_cnt, zalb_p = collections.Counter(), collections.Counter()
    for r in zrs:
        zrole_cnt[r["role"]] += 1
        zrole_p[r["role"]] += int(r["total"])
        zalb_cnt[r["album"]] += 1
        zalb_p[r["album"]] += int(r["total"])
    ztop_alb, ztop_alb_p = zalb_p.most_common(1)[0]
    zday, zdn = zh_daily.get("zhonghua", ("", 0))
    zmonths = sorted((mo, n) for (i, mo), n in monthly.items() if i == "zhonghua")
    zmin = min(int(r["total"]) for r in zrs)
    zg = sum(int(r["gap_supplement"]) for r in zrs)
    bai = [r for r in zrs if r["song_name"] in {"云青青兮", "苏生之羽"}
           or "百妖" in r["song_name"] or "百妖" in r["album"]]
    bai_p = sum(int(r["total"]) for r in bai)
    bai_map = {r["song_name"]: r["total"] for r in bai}
    L.append("| 指标 | 数值 |")
    L.append("| --- | --- |")
    L.append(f"| 曲数 / 播放 | {len(zrs)} / {zp}（占全量 {zp / total_all * 100:.2f}%） |")
    L.append(f"| 曲均 | {zp / len(zrs):.2f}（中 V 九类最高） |")
    zq0 = zh_prior.get("zhonghua")
    if zq0 and zq0.get("first_log", ("", "", 0))[0]:
        d0, n0, s0 = zq0["first_log"]
        L.append(f"| 系列首播（有效播放） | {d0[:10]}（首条《{n0}》，{s0} 秒；日志起点） |")
    L.append(f"| 来源 | S1 {zh_summary['zhonghua']['s1_plays']} / S3 "
             f"{zh_summary['zhonghua']['s3_plays']} / 月报补 {zg} |")
    L.append(f"| 最高单曲 / Top3 / Top5 占比 | {z1:.1f}% / {z3:.1f}% / {z5:.1f}% |")
    L.append(f"| 最低单曲播放 | {zmin}（无 1 播曲） |")
    L.append(f"| 活跃月 / 最高单日 | {len(zmonths)} / {zday[5:]}（{zdn}） |")
    L.append(f"| 主力专辑 | {ztop_alb} {zalb_cnt[ztop_alb]} 首 / {ztop_alb_p} 播"
             f"（{ztop_alb_p / zp * 100:.1f}%） |")
    L.append(f"| 子系列 | 百妖 {len(bai)} 首 / {bai_p} 播；其余 {len(zrs) - len(bai)} 首 / {zp - bai_p} 播 |")
    L.append("")
    L.append("| # | 歌曲 | 歌手 | 专辑 | 播放 | 类型 |")
    L.append("| ---: | --- | --- | --- | ---: | --- |")
    for i, r in enumerate(ztops[:5], 1):
        L.append(f"| {i} | {md_link(r['song_name'], r['song_url'])} | {r['artists']} | "
                 f"{r['album'] or '—'} | {r['total']} | {r['role']} |")
    L.append("")
    L.append("月度分布（事件级，不含月报补充）：" +
             "、".join(f"{mo[5:]} 月 {n}" for mo, n in zmonths) + "。\n")
    zq = zh_prior.get("zhonghua")
    zqm = dict(zq["months"]) if zq else {}
    zq_top_txt = "、".join(f"《{n}》{c}" for c, n in zq["top"]) if zq else ""
    if zq:
        L.append(f"**不是 2026 年才发现，是跨两年的主力企划。** 2026 前已有 {zq['songs']} 首 / "
                 f"{zq['plays']} 播（有效/全部 {zq['plays']}/{zq['all']}），"
                 f"2024-09（{zqm.get('2024-09', 0)}）、2024-11（{zqm.get('2024-11', 0)}）、"
                 f"2024-12（{zqm.get('2024-12', 0)}）、2025-01（{zqm.get('2025-01', 0)}）连续高位；"
                 f"2026 前头部为{zq_top_txt}；2026 年 {len(zrs)} 首 / {zp} 播，两年重叠 {zq['overlap']} 首，"
                 f"2026 年唯一新听是《{'、'.join(zq['new_names'])}》；按窗口折算约 "
                 f"{zq['plays'] / 15.3:.0f} 播/月 vs {zp / 12:.0f} 播/月，强度基本持平。")
    ztop_txt = "、".join(f"《{r['song_name']}》{r['total']}" for r in ztops[:5])
    L.append(f"**广而深，没有长尾。** {len(zrs)} 首全部 ≥{zmin} 播、0 首 1 播；"
             f"最高单曲只占 {z1:.1f}%、Top5 占 {z5:.1f}%，与靠单曲或整专辑扫描的企划不同。"
             f"头部为：{ztop_txt}。")
    L.append(f"**年初双峰、年中断档、年末回访。** 1 月 {dict(zmonths).get('2026-01', 0)}、"
             f"2 月 {dict(zmonths).get('2026-02', 0)}，单日峰值 {zday[5:]} 的 {zdn} 播；"
             f"6 月只有 {dict(zmonths).get('2026-06', 0)} 播，9 月恢复，11 月反弹到 "
             f"{dict(zmonths).get('2026-11', 0)} 播；S1 {zh_summary['zhonghua']['s1_plays']} / "
             f"S3 {zh_summary['zhonghua']['s3_plays']}，"
             f"{zh_summary['zhonghua']['s1_plays'] / zp * 100:.1f}% 集中在上半年。")
    L.append(f"**百妖由两首撑起。** 百妖系列共 {len(bai)} 首 / {bai_p} 播"
             f"（《苏生之羽》{bai_map.get('苏生之羽', '—')} + 《云青青兮》{bai_map.get('云青青兮', '—')}），"
             f"其余 {len(zrs) - len(bai)} 首 / {zp - bai_p} 播是中华少女及同作者系列曲；"
             f"专辑层面 {ztop_alb} {zalb_cnt[ztop_alb]} 首 / {ztop_alb_p} 播占 "
             f"{ztop_alb_p / zp * 100:.1f}%；角色结构为虚拟歌手本家 "
             f"{zrole_cnt['虚拟歌手本家']} 首 / {zrole_p['虚拟歌手本家']} 播、人声本家 "
             f"{zrole_cnt['人声本家']} 首 / {zrole_p['人声本家']} 播、伴奏 "
             f"{zrole_cnt['伴奏']} 首 / {zrole_p['伴奏']} 播。\n")

    L.append("## 10. 复现\n")
    L.append("```bash")
    L.append("node scripts/fetch_ip_playlists.js        # 抓 59 个 UGC 歌单（匿名，可重复跑，已存在则跳过）")
    L.append("python3 scripts/analyze_ip.py             # 归属 + 统计 + 生成本报告")
    L.append("```")
    L.append("")
    L.append("歌单出处逐条见 `data/ip/ip_playlists.json`（歌单 id / 名称 / 作者 / 总首数 / 命中本地首数）；"
             "中 V 歌级明细与剔除清单见 `data/ip/zhongv_songs.csv` / `zhongv_excluded.csv`。")

    out = C.ROOT / "报告-ip与企划盘点.md"
    out.write_text("\n".join(L) + "\n", encoding="utf-8")
    return out


def main():
    IP_DIR.mkdir(parents=True, exist_ok=True)
    rows = list(csv.DictReader(open(TOP_SONGS, encoding="utf-8")))
    songs = {int(r["song_id"]): r for r in rows}
    total_all = sum(int(r["total"]) for r in rows)
    meta = load_meta(set(songs))
    # 元数据两源都没有的曲目（极少），用播放表里的署名兜底，专辑留空
    for sid, r in songs.items():
        if sid not in meta:
            arts = [a.strip() for a in (r["artists"] or "").split(" / ") if a.strip()]
            meta[sid] = {"artists": [(0, a) for a in arts], "album": (0, ""),
                         "company": "", "alias": "", "publish_time": 0, "oct": None}
    pls = load_playlists()
    art_ids, alb_ids = load_song_facts(set(songs))
    album_sizes = {}
    con = sqlite3.connect(C.META_DB)
    for aids in ZHONGV_ALBUM.values():
        for aid in aids:
            album_sizes[aid] = list(con.execute("select count(*) from songs where album_id=?", (aid,)))[0][0]
    con.close()

    # 歌单归属索引
    pl_hit = collections.defaultdict(set)  # song_id → {ip}
    for ip, items in pls.items():
        for it in items:
            for sid in it["songs"]:
                if sid in songs:
                    pl_hit[sid].add(ip)

    # pjsk 翻唱判定所需的同名索引：全库同名 → 更早发行且非 pjsk 署名
    def is_pjsk_artist(names):
        return any(norm(n) in PJSK_UNITS for n in names)

    # 只对 pjsk 候选做全库同名扫描
    pj_candidates = {sid for sid in songs
                     if is_pjsk_artist([n for _, n in meta[sid]["artists"]]) or
                     RX["pjsk"].search(meta[sid]["album"][1] or "") or "pjsk" in pl_hit.get(sid, ())}
    title_idx = collections.defaultdict(list)
    if pj_candidates:
        con = sqlite3.connect(C.META_DB)
        for sid, rj in con.execute("select id, raw_json from songs"):
            d = json.loads(rj)
            if d.get("ar") is not None:
                xs = [a.get("name") for a in (d.get("ar") or []) if a.get("name")]
            else:
                xs = [x for x in (d.get("artists") or []) if x]
            title_idx[norm_title(d.get("name") or "")].append(
                {"id": sid, "artists": xs, "publish": d.get("publishTime") or 0})
        con.close()

    def pjsk_is_cover(sid):
        me = meta[sid]
        my_pub = me["publish_time"] or 0
        key = norm_title(songs[sid]["song_name"])
        for o in title_idx.get(key, []):
            if o["id"] == sid or is_pjsk_artist(o["artists"]):
                continue
            if not my_pub or (o["publish"] and o["publish"] < my_pub):
                return True
        return False

    def decide(sid):
        """返回 (ip, confidence, sources[])"""
        m = meta[sid]
        names = [n for _, n in m["artists"]]
        nset = [norm(n) for n in names]
        album = m["album"][1] or ""
        alias = m.get("alias") or ""
        title = songs[sid]["song_name"]
        hits = []

        def add(ip, conf, src):
            hits.append((ip, conf, src))

        if sid in MANUAL_EXCLUDE:
            return None, None, []

        if sid in MANUAL_MAP:
            add(MANUAL_MAP[sid][0], "manual", "人工判定：" + MANUAL_MAP[sid][1])
            return MANUAL_MAP[sid][0], "manual", [f"{MANUAL_MAP[sid][0]}:人工判定 {MANUAL_MAP[sid][1]}"]

        for ip in ("genshin", "starrail", "zzz", "endfield", "arknights", "pjsk"):
            if RX[ip].search(title):
                add(ip, "medium", "曲名")
        if any(n in ENDFIELD_ARTISTS for n in nset):
            add("endfield", "high", "厂牌署名 铁痕电台-MSR")
        if RX["endfield"].search(album) or RX["endfield"].search(alias):
            add("endfield", "high", "专辑名/别名")
        if any(n in ARK_ARTISTS for n in nset):
            add("arknights", "high", "厂牌署名 塞壬唱片-MSR")
        if RX["arknights"].search(album) or RX["arknights"].search(alias):
            add("arknights", "high", "专辑名/别名")
        if any(n in HOYO_ARTISTS for n in nset):
            for ip in ("genshin", "starrail", "zzz", "hi3"):
                if RX[ip].search(album) or RX[ip].search(alias):
                    add(ip, "high", "厂牌署名 HOYO-MiX + 专辑名/别名")
            if not any(ip for ip, _, _ in hits) and not (
                    RX["starbrook"].search(album) or RX["starbrook"].search(alias)):
                add(HOYO_UNSPLIT, "medium", "厂牌署名 HOYO-MiX（专辑未指向单一作品）")
        if RX["starbrook"].search(album) or RX["starbrook"].search(alias):
            add(HOYO_UNSPLIT, "high", "专辑名/别名（星布谷地）")
        for ip in ("genshin", "starrail", "zzz", "hi3", "arknights", "endfield"):
            if (RX[ip].search(album) or RX[ip].search(alias)) and not any(ip == h[0] for h in hits):
                add(ip, "high", "专辑名/别名")
        if is_pjsk_artist(names):
            add("pjsk", "high", "角色组合署名")
        if RX["pjsk"].search(album) or RX["pjsk"].search(alias):
            add("pjsk", "high", "专辑名/别名")
        touhou_ok = not TOUHOU_FALSE.search(title) and not TOUHOU_FALSE.search(album) \
            and not any(TOUHOU_FALSE.search(n) for n in names)
        if touhou_ok and (RX["touhou"].search(album) or RX["touhou"].search(alias)
                          or (RX["touhou"].search(title) and "touhou" in pl_hit.get(sid, ()))):
            add("touhou", "medium", "专辑名/别名/曲名")
        elif touhou_ok and any(n in ("上海アリス幻樂団", "zun") for n in nset):
            add("touhou", "high", "官方社团署名")

        if not hits:
            for ip in IP_ORDER:
                if ip in pl_hit.get(sid, ()):
                    hits.append((ip, "medium", "UGC 歌单命中"))

        # 同级别去重，按 IP_ORDER 取第一个；终末地优先扣除方舟
        if not hits:
            return None, None, []
        order = {ip: i for i, ip in enumerate(IP_ORDER + [HOYO_UNSPLIT])}
        rank = {"manual": -1, "high": 0, "medium": 1, "? ": 2, None: 3}
        hits.sort(key=lambda h: (rank.get(h[1], 3), order.get(h[0], 99)))
        chosen = hits[0][0]
        if chosen == "arknights" and any(h[0] == "endfield" for h in hits):
            chosen = "endfield"
        # pjsk 歌单回退必须伴随 pjsk 署名/专辑，避免收进原曲
        if chosen == "pjsk" and hits[0][1] == "medium" and not (
                is_pjsk_artist(names) or RX["pjsk"].search(album)):
            hits = [h for h in hits if h[0] != "pjsk"]
            if not hits:
                return None, None, []
            chosen = hits[0][0]
        return chosen, hits[0][1], [f"{h[0]}:{h[2]}" for h in hits]

    def decide_zhongv(sid):
        """中 V 企划：歌单 → 专辑 → artist → 人工补入；同人/翻唱按人工表剔除。"""
        if sid in ZHONGV_EXCLUDE:
            return None, None, ""
        if sid in ZHONGV_MANUAL_INCLUDE:
            key, note = ZHONGV_MANUAL_INCLUDE[sid]
            return key, "manual", note
        pset = pl_hit.get(sid, ())
        for key, pkey in ZHONGV_PLAYLIST.items():
            if pkey in pset:
                return key, "high", f"UGC 歌单命中（{pkey}）"
        aid = alb_ids.get(sid, 0)
        for key, aids in ZHONGV_ALBUM.items():
            if aid in aids:
                return key, "high", f"专辑 id 命中（{aid}）"
        for key, artist_id in ZHONGV_ARTIST.items():
            if artist_id in art_ids.get(sid, ()):
                return key, "high", f"artist id 命中（{artist_id}）"
        if sid in SHIMO_EXTEND:
            return "shimo", "manual", SHIMO_EXTEND[sid]
        return None, None, ""

    assigned = {}
    detail = {}
    unassigned = []
    for sid in songs:
        if sid in ZHONGV_EXCLUDE:
            continue
        ip, conf, srcs = decide(sid)
        if not ip:
            ip, conf, srcs = decide_zhongv(sid)
        if ip:
            assigned[sid] = ip
            detail[sid] = {"confidence": conf, "sources": srcs}
        else:
            m = meta[sid]
            blob = " ".join([n for _, n in m["artists"]] + [m["album"][1] or "", songs[sid]["song_name"]])
            pl_ips = sorted(pl_hit.get(sid, ()))
            if sid in MANUAL_EXCLUDE:
                unassigned.append((sid, "人工剔除：" + MANUAL_EXCLUDE[sid]))
            elif any(RX[ip].search(blob) for ip in IP_ORDER) or (m["company"] and (
                    "miHoYo" in m["company"] or "鹰角" in m["company"]
                    or "HOYO" in m["company"].upper())):
                unassigned.append((sid, "关键词/公司疑似，未达归属条件"))
            elif pl_ips:
                unassigned.append((sid, "命中 " + "/".join(pl_ips) + " 歌单，但署名/专辑不属该 IP（多为原曲）"))

    # 翻唱 / 伴奏
    flag = {}
    for sid in assigned:
        m = meta[sid]
        title = songs[sid]["song_name"]
        octv = m["oct"]
        pl_oct = None
        for ip in pl_hit.get(sid, ()):
            for it in pls[ip]:
                s = it["song_meta"].get(sid)
                if s and s.get("originCoverType") is not None:
                    pl_oct = s["originCoverType"]
                    break
            if pl_oct is not None:
                break
        eff_oct = octv if octv not in (None, 0) else pl_oct
        cover = eff_oct == 2 or bool(RX_COVER_TITLE.search(title))
        if assigned[sid] == "pjsk" and not cover and pjsk_is_cover(sid):
            cover = True
        is_inst = bool(RX_INST.search(title))
        if assigned[sid] in ZHONGV_LABEL:
            # 中 V 已按用户口径人工判定（人声本家 / 无原唱的翻唱也计入），不跟平台 originCoverType 排
            cover = False
            is_inst = bool(RX_INST_Z.search(title))
        flag[sid] = {
            "is_cover": cover,
            "is_inst": is_inst,
            "oct": eff_oct,
        }

    # 中 V 专辑覆盖率（听到的专辑内曲目 / 专辑总曲目）
    zh_album = {}
    for key in ZHONGV_ORDER:
        aids = ZHONGV_ALBUM.get(key, set())
        if not aids:
            continue
        heard = sum(1 for s, v in assigned.items() if v == key and alb_ids.get(s) in aids)
        zh_album[key] = (heard, sum(album_sizes.get(a, 0) for a in aids))

    # 统计
    first, last, monthly, daily = load_events(assigned)
    zh_daily = {}
    for key in ZHONGV_ORDER:
        cnt = collections.Counter()
        for (ip, d), n in daily.items():
            if ip == key:
                cnt[d] += n
        if cnt:
            d, n = cnt.most_common(1)[0]
            zh_daily[key] = (d, n)
    summary = {}
    for ip, label in list(IP_ALIAS.items()) + [(HOYO_UNSPLIT, HOYO_UNSPLIT_LABEL)]:
        sids = [s for s, v in assigned.items() if v == ip]
        kept = [s for s in sids if not flag[s]["is_cover"]]
        plays = sum(int(songs[s]["total"]) for s in kept)
        inst = [s for s in kept if flag[s]["is_inst"]]
        top = max(kept, key=lambda s: int(songs[s]["total"])) if kept else None
        summary[ip] = {
            "label": label, "songs": len(kept), "plays": plays,
            "share_pct": round(plays / total_all * 100, 2),
            "cover_excluded": len(sids) - len(kept),
            "cover_plays_excluded": sum(int(songs[s]["total"]) for s in sids if flag[s]["is_cover"]),
            "inst_songs": len(inst),
            "inst_plays": sum(int(songs[s]["total"]) for s in inst),
            "first_play": min((first[s] for s in kept if s in first), default=""),
            "last_play": max((last[s] for s in kept if s in last), default=""),
            "top_song": songs[top]["song_name"] if top else "",
            "top_song_id": top or "",
            "top_song_plays": int(songs[top]["total"]) if top else 0,
            "s1_plays": sum(int(songs[s]["s1_plays"]) for s in kept),
            "s3_plays": sum(int(songs[s]["s3_plays"]) for s in kept),
            "gap_plays": sum(int(songs[s]["gap_supplement"]) for s in kept),
            "conf_high": sum(1 for s in kept if detail[s]["confidence"] == "high"),
            "conf_medium": sum(1 for s in kept if detail[s]["confidence"] == "medium"),
            "conf_manual": sum(1 for s in kept if detail[s]["confidence"] == "manual"),
            "conf_low": sum(1 for s in kept if detail[s]["confidence"] in ("? ", "低")),
        }

    # 输出歌级表（游戏 IP 与非中 V 未拆分）
    rows_out = []
    for sid, ip in assigned.items():
        if ip in ZHONGV_LABEL:
            continue
        m = meta[sid]
        rows_out.append({
            "ip": ip, "song_id": sid, "song_name": songs[sid]["song_name"],
            "artists": " / ".join(n for _, n in m["artists"]),
            "album": m["album"][1], "total": int(songs[sid]["total"]),
            "s1_plays": int(songs[sid]["s1_plays"]),
            "s3_plays": int(songs[sid]["s3_plays"]),
            "gap_supplement": int(songs[sid]["gap_supplement"]),
            "is_cover": int(flag[sid]["is_cover"]),
            "is_inst": int(flag[sid]["is_inst"]),
            "origin_cover_type": "" if flag[sid]["oct"] is None else flag[sid]["oct"],
            "confidence": detail[sid]["confidence"].strip(),
            "sources": " | ".join(detail[sid]["sources"]),
            "first_play": first.get(sid, ""),
            "song_url": f"https://music.163.com/#/song?id={sid}",
        })
    rows_out.sort(key=lambda r: (IP_ORDER.index(r["ip"]) if r["ip"] in IP_ORDER else 99,
                                 -r["total"], r["song_id"]))
    cols = ["ip", "song_id", "song_name", "artists", "album", "total", "s1_plays",
            "s3_plays", "gap_supplement", "is_cover", "is_inst", "origin_cover_type",
            "confidence", "sources", "first_play", "song_url"]
    with open(IP_DIR / "ip_songs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows_out)

    # ---- 中 V 企划：汇总 / 歌级表 ----
    ZH_SINGERS = {"洛天依", "洛天依Official", "乐正绫", "言和", "心华", "星尘",
                  "星尘infinity", "星尘Infinity", "海伊", "诗岸", "赤羽", "苍穹",
                  "墨清弦", "乐正龙牙", "初音ミク", "徵羽摩柯", "牧心", "重音テト", "幻晓伊"}

    def zh_role(sid):
        if assigned.get(sid) == "wangchuan":
            return "虚拟歌手（企划署名）"
        if sid in (1947419233, 1992338506):
            return "翻唱（无原唱）"
        if flag[sid]["is_inst"]:
            return "伴奏"
        if sid in SHIMO_ROLE:
            return SHIMO_ROLE[sid]
        ars = {a.strip() for a in (songs[sid]["artists"] or "").split(" / ")}
        return "虚拟歌手本家" if ars & ZH_SINGERS else "人声本家"

    zh_summary = {}
    for key in ZHONGV_ORDER:
        sids = [s for s, v in assigned.items() if v == key]
        plays = sum(int(songs[s]["total"]) for s in sids)
        inst = [s for s in sids if flag[s]["is_inst"]]
        top = max(sids, key=lambda s: int(songs[s]["total"])) if sids else None
        zh_summary[key] = {
            "label": ZHONGV_LABEL[key], "songs": len(sids), "plays": plays,
            "share_pct": round(plays / total_all * 100, 2),
            "inst_songs": len(inst),
            "inst_plays": sum(int(songs[s]["total"]) for s in inst),
            "first_play": min((first[s] for s in sids if s in first), default=""),
            "last_play": max((last[s] for s in sids if s in last), default=""),
            "top_song": songs[top]["song_name"] if top else "",
            "top_song_id": top or "",
            "top_song_plays": int(songs[top]["total"]) if top else 0,
            "s1_plays": sum(int(songs[s]["s1_plays"]) for s in sids),
            "s3_plays": sum(int(songs[s]["s3_plays"]) for s in sids),
            "gap_plays": sum(int(songs[s]["gap_supplement"]) for s in sids),
            "conf_high": sum(1 for s in sids if detail[s]["confidence"] == "high"),
            "conf_medium": sum(1 for s in sids if detail[s]["confidence"] == "medium"),
            "conf_manual": sum(1 for s in sids if detail[s]["confidence"] == "manual"),
        }

    zh_rows = []
    for key in ZHONGV_ORDER:
        for sid in sorted((s for s, v in assigned.items() if v == key),
                          key=lambda s: (-int(songs[s]["total"]), s)):
            zh_rows.append({
                "project": key, "project_label": ZHONGV_LABEL[key], "song_id": sid,
                "song_name": songs[sid]["song_name"],
                "artists": songs[sid]["artists"],
                "album": meta[sid]["album"][1] or "", "total": int(songs[sid]["total"]),
                "s1_plays": int(songs[sid]["s1_plays"]),
                "s3_plays": int(songs[sid]["s3_plays"]),
                "gap_supplement": int(songs[sid]["gap_supplement"]),
                "is_inst": int(flag[sid]["is_inst"]), "role": zh_role(sid),
                "confidence": detail[sid]["confidence"],
                "sources": detail[sid]["sources"],
                "first_play": first.get(sid, ""),
                "song_url": f"https://music.163.com/#/song?id={sid}",
            })
    zcols = ["project", "project_label", "song_id", "song_name", "artists", "album",
             "total", "s1_plays", "s3_plays", "gap_supplement", "is_inst", "role",
             "confidence", "sources", "first_play", "song_url"]
    with open(IP_DIR / "zhongv_songs.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=zcols, lineterminator="\n")
        w.writeheader()
        w.writerows(zh_rows)

    zscols = ["project", "label", "songs", "plays", "share_pct", "inst_songs", "inst_plays",
              "first_play", "last_play", "top_song", "top_song_plays", "s1_plays", "s3_plays",
              "gap_plays", "conf_high", "conf_medium", "conf_manual"]
    with open(IP_DIR / "zhongv_summary.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=zscols, lineterminator="\n")
        w.writeheader()
        for key, v in zh_summary.items():
            w.writerow({k: v.get(k, "") for k in zscols if k != "project"} | {"project": key})

    zh_excluded = []
    for sid, why in ZHONGV_EXCLUDE.items():
        if sid not in songs:
            continue
        zh_excluded.append({
            "song_id": sid, "song_name": songs[sid]["song_name"],
            "artists": songs[sid]["artists"], "album": meta[sid]["album"][1] or "",
            "total": int(songs[sid]["total"]), "reason": why,
            "song_url": f"https://music.163.com/#/song?id={sid}",
        })
    zh_excluded.sort(key=lambda r: -r["total"])
    with open(IP_DIR / "zhongv_excluded.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["song_id", "song_name", "artists", "album",
                                          "total", "reason", "song_url"], lineterminator="\n")
        w.writeheader()
        w.writerows(zh_excluded)

    with open(IP_DIR / "zhongv_monthly.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["project", "month", "plays"])
        for (ip, mo), n in sorted(monthly.items(), key=lambda kv: (kv[0][0], kv[0][1])):
            if ip in ZHONGV_LABEL:
                w.writerow([ip, mo, n])

    scols = ["ip", "label", "songs", "plays", "share_pct", "cover_excluded",
             "cover_plays_excluded", "inst_songs", "inst_plays", "first_play",
             "top_song", "top_song_plays", "s1_plays", "s3_plays", "gap_plays",
             "conf_high", "conf_medium", "conf_manual", "conf_low"]
    with open(IP_DIR / "ip_summary.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=scols, lineterminator="\n")
        w.writeheader()
        for ip, v in summary.items():
            w.writerow({k: v.get(k, "") for k in scols if k != "ip"} | {"ip": ip})

    with open(IP_DIR / "ip_monthly.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["ip", "month", "plays"])
        for (ip, mo), n in sorted(monthly.items(), key=lambda kv: (kv[0][0], kv[0][1])):
            if ip in ZHONGV_LABEL:
                continue
            w.writerow([ip, mo, n])

    un_rows = []
    for sid, guess in unassigned:
        m = meta[sid]
        un_rows.append({
            "song_id": sid, "song_name": songs[sid]["song_name"],
            "artists": " / ".join(n for _, n in m["artists"]),
            "album": m["album"][1], "company": m["company"],
            "total": int(songs[sid]["total"]),
            "guess": guess,
            "song_url": f"https://music.163.com/#/song?id={sid}",
        })
    un_rows.sort(key=lambda r: -r["total"])
    with open(IP_DIR / "ip_unassigned.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["song_id", "song_name", "artists", "album",
                                          "company", "total", "guess", "song_url"],
                           lineterminator="\n")
        w.writeheader()
        w.writerows(un_rows)

    pl_index = {
        "generated_at": C.now_iso(), "cutoff": C.CUTOFF_STR,
        "playlists": [{
            "ip": ip, "playlist_id": it["playlist_id"], "playlist_name": it["playlist_name"],
            "creator": it["creator"], "track_count": it["track_count"],
            "hit_songs": sum(1 for s in it["songs"] if s in songs),
        } for ip in IP_ORDER + list(ZHONGV_PLAYLIST.values()) for it in pls.get(ip, [])],
    }
    (IP_DIR / "ip_playlists.json").write_text(
        json.dumps(pl_index, ensure_ascii=False, indent=1), encoding="utf-8")

    # 控制台摘要
    print(f"总播放 {total_all} / {len(songs)} 首；归属 {len(assigned)} 首 "
          f"{sum(int(songs[s]['total']) for s in assigned)} 播")
    for ip in IP_ORDER + [HOYO_UNSPLIT]:
        v = summary[ip]
        print(f"  {v['label']:16} {v['songs']:4}首 {v['plays']:5}播 {v['share_pct']:5.2f}% "
              f"| 排翻唱 {v['cover_excluded']:3}首 {v['cover_plays_excluded']:4}播 "
              f"| 伴奏 {v['inst_songs']:2}首 {v['inst_plays']:3}播 "
              f"| 置信 高{v['conf_high']}/中{v['conf_medium']}/低{v['conf_low']}")
    print(f"未归属但疑似 {len(un_rows)} 首；写出 data/ip/ 四表 + ip_playlists.json")
    zh_tot_s = sum(v["songs"] for v in zh_summary.values())
    zh_tot_p = sum(v["plays"] for v in zh_summary.values())
    for key in ZHONGV_ORDER:
        v = zh_summary[key]
        print(f"  [中V] {v['label']:14} {v['songs']:3}首 {v['plays']:4}播 "
              f"| 伴奏 {v['inst_songs']:2}首 | 置信 高{v['conf_high']}/中{v['conf_medium']}/人工{v['conf_manual']}")
    print(f"  中V 合计 {zh_tot_s} 首 / {zh_tot_p} 播（{zh_tot_p / total_all * 100:.2f}%）；"
          f"剔除同人/翻唱 {len(zh_excluded)} 首")
    zh_prior = load_zh_prior(zh_rows, songs, pls)
    out = build_report(summary, rows_out, un_rows, pl_index, monthly, songs, total_all,
                       zh_summary, zh_rows, zh_excluded, zh_album, zh_daily, zh_prior)
    print(f"写出 {C.rel(out)}")


if __name__ == "__main__":
    main()
