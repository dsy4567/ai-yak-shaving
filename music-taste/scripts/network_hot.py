#!/usr/bin/env python3
"""Build the non-ACG internet-hit corpus and quantify it by estimated half-year.

Two steps, one file so the report is reproducible:
  1) candidates: every liked song, flagged non-ACG (candidates JSON)
  2) stats: narrow/wide corpus by liked-playlist position bin

Corpora:
  narrow = 2023-04-01 ncm.json seed (222) minus anime/game/VOCALOID entries
  wide   = narrow + manual additions of clearly non-ACG hits

Position bins are estimated from the position -> first-play-date curve
(见 report/10-网络热歌.md 与 appendix/网络热歌-前置核验.md)，不是精确时间戳。
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"
REPO = Path("/home/dsy/dsy4567.github.io")
SEED_COMMIT = "463deee0655996d4dd687e66900f444f586079e5"  # 2023-04-01 dict version

sys.path.insert(0, str(ROOT / "scripts"))
from ip_analysis import classify_work_ip, VSINGER_RE  # noqa: E402

# position ranges, newest first (position 0 = newest liked)
BINS = [
    ("2026H2", 0, 500),
    ("2026H1", 500, 900),
    ("2025H2", 900, 1300),
    ("2025H1", 1300, 1800),
    ("2024H2", 1800, 2400),
    ("2024H1", 2400, 3000),
    ("2023H2", 3000, 3600),
    ("2023H1", 3600, 4100),
    ("2022H2", 4100, 4132),
]

ACG_EXTRA = re.compile(
    r"YOASOBI|Ado|ヨルシカ|米津玄師|ずっと真夜中|あいみょん|LiSA|Aimer|EGOIST|"
    r"極楽浄土|打上花火|千本桜|残酷な天使|only my railgun|sister's noise|"
    r"アイドル|群青|たぶん|夜に駆ける|廻廻奇譚|紅蓮華|炎|竈門|鬼滅|呪術|"
    r"初音|ミク|ボカロ|VOCALOID|プロセカ|アニメ|ゲーム|東方|同人|"
    r"花譜|理芽|春猿火|幸祜|ヰ世界情緒|神椿|V\.W\.P|"
    r"hololive|ホロライブ|にじさんじ|彩虹社|VTuber|Vtuber|"
    r"崩坏|原神|星穹|明日方舟|碧蓝|蔚蓝|少女前线|战双|鸣潮|绝区零|"
    r"Fate|刀剑神域|进击的巨人|东京喰种|罪恶王冠|埃罗芒阿|"
    r"洛天依|言和|乐正绫|星尘|心华|乐正龙牙|徵羽摩柯|墨清弦"
)

ACG_ARTIST = re.compile(
    r"洛天依|言和|乐正绫|星尘|心华|乐正龙牙|徵羽摩柯|墨清弦|"
    r"初音|ミク|镜音|鏡音|巡音|MEIKO|KAITO|flower|GUMI|IA|可不|重音|テト|Teto|"
    r"歌愛|歌爱|足立レイ|雨衣|音街ウナ|弦巻マキ|結月ゆかり|猫村いろは|ずんだ|四国めたん|"
    r"泠鸢|兰音Reine|三无Marblue|祖娅纳惜|ChiliChill|ilem|Soda纯白|封茗囧菌|"
    r"花玲|宴宁|喵☆酱|爆裂菊是也|多多poi|苏逸|江偌绮|哦漏|茶理理|Hanser|"
    r"鹿乃|Reol|Mili|DECO\*?27|ピノキオピー|柊マグネタイト|カンザキイオリ|"
    r"こはならむ|ヒバナ|Chinozo|東京真中|トゲナシトゲアリ|Aiobahn|P丸様|ななひら|"
    r"Kobo Kanaeru|Empty old City|SAWTOWNE|Xomu|Kirara Magic|Senya|ReoNa|Lezel|"
    r"Albemuth|Ave Mujica|HOYO-MiX|卡拉彼丘|忘川风华录|肥皂菌|漆柚|椒椒JMJ|王朝1982|"
    r"北极星Polaris|雨良 Amala|御莉姫|Night Trigger|绯雾Fitwar|九渊|卦者灵风|乌托邦P|YOASOBI|Ado|"
    r"ヨルシカ|米津玄師|ずっと真夜中|Aimer|LiSA|EGOIST|花譜|理芽|春猿火|"
    r"幸祜|ヰ世界情緒|神椿|V\.W\.P|hololive|ホロライブ|にじさんじ|彩虹社|VTuber|Vtuber"
)

MAINSTREAM_HINT = re.compile(
    r"周杰伦|林俊杰|陈奕迅|邓紫棋|G\.E\.M|薛之谦|李荣浩|毛不易|汪苏泷|许嵩|"
    r"张杰|凤凰传奇|五月天|苏打绿|逃跑计划|朴树|许巍|赵雷|李健|那英|王菲|"
    r"张学友|刘德华|张国荣|Beyond|周传雄|张信哲|林志炫|杨宗纬|萧敬腾|林宥嘉|"
    r"田馥甄|孙燕姿|梁静茹|莫文蔚|蔡依林|张韶涵|王心凌|杨丞琳|S\.H\.E|"
    r"陶喆|王力宏|方大同|曹格|品冠|光良|任贤齐|庾澄庆|伍佰|张震岳|"
    r"告五人|任然|单依纯|周深|黄霄雲|队长|颜人中|王贰浪|阿肆|陈粒|房东的猫|"
    r"隔壁老樊|枯木逢春|沈以诚|徐秉龙|太一|华晨宇|张碧晨|郁可唯|尚雯婕|"
    r"徐佳莹|齐秦|张宇|游鸿明|动力火车|信乐团|飞儿乐团|F\.I\.R|"
    r"Taylor Swift|Ed Sheeran|Coldplay|Imagine Dragons|Alan Walker|"
    r"Avicii|Martin Garrix|Marshmello|The Weeknd|Justin Bieber|Adele|"
    r"Billie Eilish|OneRepublic|Maroon 5|Linkin Park|Eminem|Rihanna|"
    r"Katy Perry|Bruno Mars|Post Malone|Dua Lipa|Camila Cabello|"
    r"Charlie Puth|Shawn Mendes|Selena Gomez|Ariana Grande"
)

# manual additions: (name, artist substring) — clear non-ACG hits missed by the seed
MANUAL = [
    ("California Gurls", "Katy Perry"), ("最初的梦想", "范玮琪"), ("童话镇", "暗杠"),
    ("凑热闹", "By2"), ("Try", "Colbie Caillat"), ("偏爱", "张芸京"),
    ("跳楼机", "LBI利比"), ("多远都要在一起", "邓紫棋"), ("李白", "李荣浩"),
    ("不将就", "李荣浩"), ("鸿门宴", "李荣浩"), ("一百", "李荣浩"),
    ("名字", "李荣浩"), ("年少有为", "李荣浩"), ("戒烟", "李荣浩"),
    ("麻雀", "李荣浩"), ("黑马", "李荣浩"), ("紫荆花盛开", "李荣浩"),
    ("乌梅子酱", "李荣浩"), ("春雪", "周深"), ("淘汰", "陈奕迅"),
    ("最佳损友", "陈奕迅"), ("富士山下", "陈奕迅"), ("离别开出花", "就是南方凯"),
    ("跑过少年的谁", "就是南方凯"), ("耿", "汪苏泷"), ("我想念", "汪苏泷"),
    ("错位时空", "艾辰"), ("我的美丽", "海洋Bo"), ("下个路口见", "刘大拿"),
    ("骂醒我", "刘大拿"), ("Letting Go", "刘大拿"), ("笑纳", "Zhou小喵"),
    ("YOUTH", "Troye Sivan"), ("月牙湾", "F.I.R."), ("Teeth", "5 Seconds of Summer"),
    ("用尽我的一切奔向你", "周笔畅"), ("Counting Stars", "OneRepublic"),
    ("淋雨一直走", "张韶涵"), ("千千万万", "深海鱼子酱"), ("侧脸", "于果"),
    ("哪里都是你", "队长"), ("再见我的女孩", "烟(许佳豪)"), ("下坠Falling", "Corki"),
    ("精卫", "30年前"), ("BINGBIAN病变", "Cubi"), ("Walk Thru Fire", "Vicetone"),
    ("Love Is Gone", "SLANDER"), ("Run Free", "Deep Chills"), ("夏天的风", "火羊瞌睡了"),
    ("盗墓笔记·十年人间", "李常超"), ("All Falls Down", "Alan Walker"),
    ("起风了", "买辣椒也用券"), ("把回忆拼好给你", "王贰浪"), ("夜宴风波", "音阙诗听"),
    ("马步谣", "双笙"), ("牵丝戏", "银临"), ("盗将行", "花粥"), ("藏", "徐梦圆"),
    ("咏春", "七朵组合"), ("人间不值得", "黄诗扶"), ("The Wellerman", "Caleb Hyles"),
    ("I can't stop loving you", "高瀬統也"), ("はいよろこんで", "こっちのけんと"),
    ("悬溺", "葛东琪"),
]


def split_artists(s):
    return {a.strip() for a in re.split(r"[,/&、]", s or "") if a.strip()}


def build_candidates():
    liked = json.load(open(ROOT / "raw/playlist-7968016922.json", encoding="utf-8"))["songs"]
    meta = json.load(open(OUT / "song_meta.json", encoding="utf-8"))
    rows = []
    for pos, s in enumerate(liked):
        m = meta.get(str(s["id"])) or {}
        artists = ",".join(a for a in (m.get("artists") or []) if a) or \
                  ",".join(a.get("name", "") for a in s.get("artists", []))
        name = m.get("name") or s.get("name") or ""
        album = m.get("album") or (s.get("album") or {}).get("name", "")
        pub = s.get("publishTime") or 0
        year = 1970
        if pub:
            from datetime import datetime
            try:
                year = datetime.utcfromtimestamp(pub / 1000).year
            except Exception:
                pass
        work_ip = classify_work_ip(album, name, artists) if (album or name or artists) else None
        is_vs = bool(VSINGER_RE.search(artists) or VSINGER_RE.search(name))
        hay = f"{name}||{artists}||{album}"
        acg = bool(work_ip) or is_vs or bool(ACG_EXTRA.search(hay)) or bool(ACG_ARTIST.search(artists))
        rows.append({
            "position": pos, "id": s["id"], "name": name, "artists": artists,
            "album": album, "year": year, "pop": m.get("pop"),
            "is_vsinger": is_vs, "work_ip": work_ip,
            "mainstream_hint": bool(MAINSTREAM_HINT.search(hay)),
            "is_non_acg": not acg,
        })
    json.dump(rows, open(OUT / "network_hot_candidates.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return rows


def seed_ids():
    raw = subprocess.check_output(["git", "-C", str(REPO), "show", f"{SEED_COMMIT}:json/ncm.json"])
    d = json.loads(raw)
    ids = [int(v) for v in d.values() if str(v).isdigit()]
    json.dump(ids, open(OUT / "network_hot_seed_ids.json", "w", encoding="utf-8"))
    return set(ids)


def main():
    cand = build_candidates()
    seeds = seed_ids()
    by_id = {r["id"]: r for r in cand}
    narrow = {i for i in seeds if by_id.get(i, {}).get("is_non_acg")}
    wide = set(narrow)
    for name, artist in MANUAL:
        for r in cand:
            if r["is_non_acg"] and r["name"].strip().lower() == name.strip().lower() \
                    and artist in r["artists"]:
                wide.add(r["id"])
                break

    plays = {}
    for line in open(OUT / "songs.jsonl", encoding="utf-8"):
        s = json.loads(line)
        if s.get("song_id") is not None:
            plays[s["song_id"]] = s.get("plays", 0)

    rows = []
    for label, lo, hi in BINS:
        ids = [s["id"] for s in json.load(open(ROOT / "raw/playlist-7968016922.json",
                                                encoding="utf-8"))["songs"][lo:hi]]
        total = len(ids)
        n_narrow = sum(1 for i in ids if i in narrow)
        n_wide = sum(1 for i in ids if i in wide)
        p_total = sum(plays.get(i, 0) for i in ids)
        p_wide = sum(plays.get(i, 0) for i in ids if i in wide)
        rows.append({"bin": label, "lo": lo, "hi": hi, "songs": total,
                     "narrow": n_narrow, "wide": n_wide,
                     "wide_pct": round(n_wide / total * 100, 1) if total else 0,
                     "plays": p_total, "wide_plays": p_wide,
                     "wide_play_pct": round(p_wide / p_total * 100, 1) if p_total else None})
    json.dump({"narrow_total": len(narrow), "wide_total": len(wide), "rows": rows},
              open(OUT / "network_hot_stats.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("narrow", len(narrow), "wide", len(wide))
    print("| 半年 | 位置区间 | 收藏数 | 窄口径 | 宽口径 | 宽占比 | 播放数 | 宽口径播放占比 |")
    print("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for r in reversed(rows):
        pp = "-" if r["wide_play_pct"] is None else f'{r["wide_play_pct"]}%'
        print(f'| {r["bin"]} | {r["lo"]}–{r["hi"]-1} | {r["songs"]} | {r["narrow"]} | '
              f'{r["wide"]} | {r["wide_pct"]}% | {r["plays"]} | {pp} |')


if __name__ == "__main__":
    main()
