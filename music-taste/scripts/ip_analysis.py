#!/usr/bin/env python3
"""按「IP」(作品系列) 分组分析听歌口味。

两个并列维度：
  A. 作品IP —— 原神 / 崩坏：星穹铁道 / 崩坏3 / 明日方舟 / 拜年纪 / 中V歌词企划等
  B. 歌手/声库IP —— 洛天依等虚拟歌手、人类歌手

判定依据：song_meta.json 的专辑+歌手（主口径），歌曲标题做兜底（含同人曲）。
时间线复用 songs.py 的时钟修复（runs_timed.jsonl segments），state==stale 的
播放只计次数、不计时间，与 songs.jsonl 同一口径。

输出 rpi-logs/ip_stats.json，供两篇 md 写作使用。
"""
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"
sys.path.insert(0, str(ROOT / "scripts"))
from songs import load_segments, real_time  # noqa: E402

# ---------------------------------------------------------------- 判定规则

# 作品IP，按优先级先后匹配（先具体后宽泛），命中即停
# 带 ※ 的标题规则来自歌单收录证据（probe_playlists.mjs），如误判可在 ip_labels.json 覆盖
WORK_IP_PATTERNS = [
    ("崩坏：星穹铁道", re.compile(r"星穹铁道|星铁|崩铁|仙舟|罗浮|藿藿|大黑塔|匹诺康尼|Penacony")),
    ("崩坏3", re.compile(r"崩坏3|TruE")),
    ("崩坏（其他）", re.compile(r"崩坏")),
    # pjsk：只算游戏组合/角色演唱版与官方 album，翻唱原曲（千本桜等）归声库维度不重复算
    # 歌单交集证据见 rpi-logs/playlist_labels_pjsk.json
    ("世界计划pjsk", re.compile(
        r"25時、?ナイトコードで|25時の情熱|Leo/?need|MORE MORE JUMP|Vivid BAD SQUAD"
        r"|ワンダーランズ×?ショウタイム|プロセカ|プロジェクトセカイ|世界計画|世界计划"
        r"|Project ?SEKAI|Project ?Sekai|Colorful Stage"
        r"|星乃一歌|天馬咲希|望月穂波|日野森雫|日野森志歩|桐谷遥|桃田愛|花里みのり"
        r"|宵崎奏|朝比奈まふゆ|東雲絵名|暁山瑞希|小豆沢こはね|白石杏|東雲彰人|青柳冬弥"
        r"|天馬司|鳳えむ|草薙寧々|神代類")),
    ("绝区零", re.compile(r"绝区零|三Z-STUDIO|别忘记查收关心")),  # ※别忘记查收关心：绝区零FES歌单收录
    ("原神", re.compile(r"原神|提瓦特|纳塔|Natlan|神女劈观|一梦千宵|下一个远方|Light in Abyss")),
    #  ※一梦千宵/下一个远方/Light in Abyss：原神生日会·新春会二创歌单收录
    ("明日方舟", re.compile(r"明日方舟|塞壬唱片|MSR|音律联觉|クリスタライズ")),
    #  ※クリスタライズ：水瀬いのり演唱的明日方舟印象曲（PRTS Wiki）
    ("哔哩哔哩拜年纪", re.compile(r"拜年纪|拜年祭|冠世一战")),  # ※冠世一战：2019拜年祭单品
    ("哔哩哔哩BML", re.compile(r"BILIBILI MACRO LINK")),
    ("第五人格", re.compile(r"第五人格")),
    ("英雄联盟", re.compile(r"英雄联盟")),
    ("阴阳师", re.compile(r"阴阳师")),
    ("Muse Dash", re.compile(r"Muse dash|Muse Dash", re.I)),
    ("Phigros", re.compile(r"Phigros")),
    ("太鼓の達人", re.compile(r"太鼓の達人|太鼓达人")),
    ("Fate/Grand Order", re.compile(r"Fate/Grand Order|FGO")),
    ("十日终焉", re.compile(r"十日终焉")),
    ("Shelter（动画MV）", re.compile(r"Shelter[\s\S]*Porter Robinson|Porter Robinson[\s\S]*Shelter")),
    ("打上花火（动画电影）", re.compile(r"打上花火")),
    ("中华少女Project", re.compile(r"中华少女")),
    ("妄想症Paranoia", re.compile(r"妄想症")),
    ("现实逃避Project", re.compile(r"现实逃避")),
    ("αrtist5", re.compile(r"rtist5")),
    ("超かぐや姫！", re.compile(r"かぐや姫")),
    ("灵魂潮汐", re.compile(r"灵魂潮汐")),
    ("异环", re.compile(r"异环")),
    ("流浪地球", re.compile(r"流浪地球")),
    ("罗小黑战记", re.compile(r"罗小黑")),
    ("非人哉", re.compile(r"非人哉")),
    ("东方Project", re.compile(r"東方アレンジ|東方Project|東方自作|東方歌唱|東方ボーカル|东方Project|东方同人")),
    # 以下来自歌单交集挖掘（playlist_ip_mine.mjs），噪声已人工过滤
    ("孤独摇滚", re.compile(r"ぼっち・ざ・ろっく|孤独摇滚|結束バンド")),
    ("鸣潮", re.compile(r"鸣潮|Wuthering Waves|先约电台")),
    ("蔚蓝档案", re.compile(r"蔚蓝档案|碧蓝档案|ブルーアーカイブ|Blue Archive|Unwelcome school")),
    ("重返未来：1999", re.compile(r"重返未来|Reverse:? ?1999|The 1999")),
    ("电锯人", re.compile(r"チェンソーマン|电锯人|链锯人|KICK BACK|IRIS OUT|JANE DOE")),
    ("进击的巨人", re.compile(r"進撃の巨人|进击的巨人")),
]

# 发行公司 → IP（正则之前先查，最可靠）
COMPANY_IP_RULES = [
    ("东方Project", "東方同人"),
    ("明日方舟", "塞壬唱片"),
]

# 中V歌词企划（属作品IP，单独再打一个标记方便分组叙述）
CH_V_SERIES = {"中华少女Project", "妄想症Paranoia", "现实逃避Project", "αrtist5"}

# 虚拟歌手（歌手/声库IP）
VSINGERS = [
    "洛天依", "言和", "乐正绫", "乐正龙牙", "徵羽摩柯", "墨清弦",
    "心华", "星尘", "初音未来", "初音ミク", "鏡音", "镜音", "巡音",
    "巡音ルカ", "MEIKO", "KAITO", "flower", "歌爱雪", "歌愛ユイ",
    "重音Teto", "重音テト", "GUMI", "诗岸", "苍穹", "海伊", "赤羽", "牧心",
    # 2026-12-04 扩充：日 V 新声库（旧名单只覆盖到 2010 年代中期的声库）
    "可不", "足立レイ", "雨衣", "音街ウナ", "v flower", "歌愛ユキ",
    "弦巻マキ", "羽累", "結月ゆかり", "猫村いろは", "WhiteCUL",
    "京町セイカ", "四国めたん", "ずんだもん", "ナースロボ",
]
VSINGER_RE = re.compile("|".join(VSINGERS))


def classify_work_ip(album, name, artists, company="", subtitle=""):
    if company:
        for ip_name, pat in COMPANY_IP_RULES:
            if pat in company:
                return ip_name
    hay = f"{album}||{name}||{artists}||{subtitle}"
    for ip_name, pat in WORK_IP_PATTERNS:
        if pat.search(hay):
            return ip_name
    return None


def classify_singer_ip(artists, name):
    """主唱口径：meta歌手列表第一个；出现口径：任一歌手/标题命中。
    artists 是逗号拼接串。"""
    first_artist = (artists or "").split(",")[0].strip()
    primary = None
    for v in VSINGERS:
        if first_artist and v in first_artist:
            primary = v
            break
    if primary is None and first_artist:
        primary = first_artist  # 人类歌手
    appeared = []
    hay_artists = artists or ""
    if VSINGER_RE.search(hay_artists):
        appeared = [v for v in VSINGERS if v in hay_artists]
    elif VSINGER_RE.search(name or ""):
        # 标题兜底：记命中的声库本身（旧版一律记洛天依，会把初音ミク等标题的歌误算进洛天依渗透率）
        appeared = [v for v in VSINGERS if v in (name or "")]
    return primary, appeared


# ---------------------------------------------------------------- 主流程

def main():
    meta = json.load(open(OUT / "song_meta.json", encoding="utf-8"))
    songs = [json.loads(l) for l in open(OUT / "songs.jsonl", encoding="utf-8")]
    album_meta = json.load(open(OUT / "album_meta.json", encoding="utf-8"))
    company_map = {int(k): (v.get("company") or "") for k, v in album_meta.items()}
    # 人工标注覆盖（勾选页导出）：album名 -> IP名；空串=明确排除
    label_path = OUT / "ip_labels.json"
    ip_labels = json.load(open(label_path, encoding="utf-8")) if label_path.exists() else {}
    sub_path = OUT / "song_subtitle.json"
    subs = json.load(open(sub_path, encoding="utf-8")) if sub_path.exists() else {}
    # 歌曲级声库署名覆盖（网易云未署名、经歌单交集+同名版本+评论区核验）
    ov_path = OUT / "vsinger_song_overrides.json"
    vs_overrides = {}
    if ov_path.exists():
        vs_overrides = json.load(open(ov_path, encoding="utf-8")).get("overrides", {})
    override_applied = {}

    # ---- 每首歌定IP ------------------------------------------------------
    song_ip = {}          # song_id -> work ip
    song_fallback = {}    # 无meta时按标题兜底的结果（低置信）
    unmatched_songs = []  # 连标题都命中不了的
    for s in songs:
        m = meta.get(str(s["song_id"]))
        sub = " | ".join(subs.get(str(s["song_id"]), []))
        if m:
            artists = ",".join(a for a in (m.get("artists") or []) if a)
            ip = classify_work_ip(m.get("album") or "", m.get("name") or "", artists,
                                  company_map.get(m.get("album_id"), ""), sub)
            album = m.get("album") or ""
            if album in ip_labels:
                ip = ip_labels[album] or None
            song_ip[s["song_id"]] = ip
        else:
            ip = classify_work_ip("", s["name"], "", "", sub)
            if (s.get("album") or "") in ip_labels:
                ip = ip_labels[s["album"]] or None
            song_fallback[s["song_id"]] = ip
            if ip is None:
                unmatched_songs.append(s)

    def work_ip_of(s):
        return song_ip.get(s["song_id"], song_fallback.get(s["song_id"]))

    def meta_or_none(s):
        return meta.get(str(s["song_id"]))

    # ---- 维度A聚合 -------------------------------------------------------
    def blank():
        return {"songs": 0, "plays": 0, "finished": 0, "skip10": 0,
                "listen_s": 0, "liked_songs": 0, "liked_plays": 0,
                "first": None, "top": Counter(), "new_by_half": defaultdict(lambda: [0, 0]),
                "primary_singers": Counter(), "luotianyi_plays": 0,
                "monthly_first_songs": Counter()}

    dimA = defaultdict(blank)
    dimB_primary = defaultdict(blank)
    dimB_presence = Counter()
    dimB_presence_songs = Counter()
    lty_any_plays = Counter()   # 洛天依出现口径的播放，按作品IP分
    total = {"songs": 0, "plays": 0, "finished": 0, "skip10": 0, "listen_s": 0,
             "liked_songs": 0, "liked_plays": 0}
    overall = blank()
    unmatched = blank()

    for s in songs:
        m = meta_or_none(s)
        artists = ",".join(a for a in (m.get("artists") or []) if a) if m else ""
        ip = work_ip_of(s)
        bucket = dimA[ip] if ip else unmatched
        primary, appeared = classify_singer_ip(artists, s["name"])
        ov = vs_overrides.get(str(s["song_id"]))
        if ov:
            added = [v for v in ov["vocaloids"] if v not in appeared]
            if added:
                appeared = appeared + added
                override_applied[str(s["song_id"])] = {
                    "name": s["name"], "plays": s["plays"], "added": added,
                    "meta_artists": artists,
                }

        for b in (bucket, overall):
            b["songs"] += 1
            b["plays"] += s["plays"]
            b["finished"] += s["finished"]
            b["skip10"] += s["skip_under_10s"]
            b["listen_s"] += s["listened_total_s"]
            b["liked_songs"] += 1 if s["liked"] else 0
            b["liked_plays"] += s["plays"] if s["liked"] else 0
            if s["first"]:
                f = s["first"]
                if b["first"] is None or f < b["first"]:
                    b["first"] = f
                half = f[:4] + ("H1" if f[5:7] <= "06" else "H2")
                b["new_by_half"][half][0] += 1
                b["new_by_half"][half][1] += s["plays"]
                b["monthly_first_songs"][f[:7]] += 1
        if ip:
            bucket["top"][f"{s['name']}"] += s["plays"]
            bucket["primary_singers"][primary or "未知"] += s["plays"]
            if "洛天依" in appeared:
                bucket["luotianyi_plays"] += s["plays"]
                lty_any_plays[ip] += s["plays"]
        else:
            bucket["top"][s["name"]] += s["plays"]
            bucket["primary_singers"][primary or "未知"] += s["plays"]
            if "洛天依" in appeared:
                bucket["luotianyi_plays"] += s["plays"]

        # 维度B：主唱口径（人类歌手看这个）+ 出现口径（虚拟歌手看这个）
        if primary:
            b = dimB_primary[primary]
            b["songs"] += 1
            b["plays"] += s["plays"]
            b["finished"] += s["finished"]
            b["skip10"] += s["skip_under_10s"]
            b["listen_s"] += s["listened_total_s"]
            b["liked_songs"] += 1 if s["liked"] else 0
            b["liked_plays"] += s["plays"] if s["liked"] else 0
            if s["first"] and (b["first"] is None or s["first"] < b["first"]):
                b["first"] = s["first"]
        for v in appeared:
            dimB_presence[v] += s["plays"]
            dimB_presence_songs[v] += 1

    # ---- 播放量半年分布（带修复时间的播放明细）--------------------------
    seg = load_segments()
    plays_timed = 0
    plays_by_half_ip = defaultdict(Counter)   # ip -> half -> plays
    month_of_first_ip = defaultdict(Counter)  # 首播月份分布（时间线展示用）
    with open(OUT / "actions.jsonl", encoding="utf-8") as f:
        for line in f:
            a = json.loads(line)
            if a.get("action") != "play_track":
                continue
            t = real_time(seg, a["run"], a["t_ms"])
            if not t:
                continue
            plays_timed += 1
            sid = a.get("song_id")
            # 直接用 song_ip 映射；name-only 播放按标题兜底
            ip = song_ip.get(sid)
            if ip is None:
                name = a.get("song") or ""
                ip = classify_work_ip("", name, "")
            half = t.strftime("%Y") + ("H1" if t.month <= 6 else "H2")
            plays_by_half_ip[ip or "（无作品IP）"][half] += 1
            if ip:
                month_of_first_ip[ip][t.strftime("%Y-%m")] += 1

    # ---- 未匹配歌曲的头部专辑（透明度检查）------------------------------
    unmatched_plays = Counter()
    for s in unmatched_songs:
        m = meta_or_none(s)
        unmatched_plays[f"{s['name']}"] += s["plays"]

    # ---- 输出 ------------------------------------------------------------
    def dump_bucket(b):
        top = dict(b["top"].most_common(8))
        return {
            "songs": b["songs"], "plays": b["plays"],
            "finished_rate": round(b["finished"] / b["plays"] * 100, 1) if b["plays"] else None,
            "skip10_rate": round(b["skip10"] / b["plays"] * 100, 1) if b["plays"] else None,
            "avg_listen_s": round(b["listen_s"] / b["plays"], 1) if b["plays"] else None,
            "liked_song_rate": round(b["liked_songs"] / b["songs"] * 100, 1) if b["songs"] else None,
            "liked_plays_rate": round(b["liked_plays"] / b["plays"] * 100, 1) if b["plays"] else None,
            "first": b["first"],
            "plays_per_song": round(b["plays"] / b["songs"], 1) if b["songs"] else None,
            "top_songs": top,
            "primary_singers": dict(b["primary_singers"].most_common(5)),
            "luotianyi_plays": b["luotianyi_plays"],
            "new_by_half": {k: {"songs": v[0], "plays": v[1]}
                            for k, v in sorted(b["new_by_half"].items())},
        }

    result = {
        "total_plays": overall["plays"], "total_songs": overall["songs"],
        "overall": dump_bucket(overall),
        "dimA": {ip: dump_bucket(b) for ip, b in
                 sorted(dimA.items(), key=lambda kv: -kv[1]["plays"])},
        "dimB_primary": {n: dump_bucket(b) for n, b in
                         sorted(dimB_primary.items(), key=lambda kv: -kv[1]["plays"])},
        "dimB_presence": {v: {"plays": dimB_presence[v], "songs": dimB_presence_songs[v]}
                          for v in VSINGERS if dimB_presence[v]},
        "luotianyi_any_plays": dimB_presence["洛天依"],
        "luotianyi_any_pct": round(dimB_presence["洛天依"] / overall["plays"] * 100, 1),
        "vsinger_song_overrides": {
            "applied": override_applied,
            "applied_songs": len(override_applied),
            "applied_plays": sum(v["plays"] for v in override_applied.values()),
            "table_size": len(vs_overrides),
        },
        "lty_any_by_ip": dict(lty_any_plays),
        "plays_timed": plays_timed,
        "plays_by_half_ip": {ip: dict(c) for ip, c in
                             sorted(plays_by_half_ip.items(),
                                    key=lambda kv: -sum(kv[1].values()))},
        "unmatched_plays": sum(unmatched_plays.values()),
        "unmatched_top": dict(unmatched_plays.most_common(12)),
    }
    (OUT / "ip_stats.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    # 摘要打印
    print(f"总播放 {result['total_plays']}  有真实时间 {plays_timed}  "
          f"洛天依出现口径 {result['luotianyi_any_pct']}%")
    print("\n=== 维度A 作品IP ===")
    for ip, b in result["dimA"].items():
        print(f"{ip:14s} {b['plays']:6d} ({b['plays']/result['total_plays']*100:4.1f}%) "
              f"{b['songs']:4d}首  播完{b['finished_rate']}% 秒切{b['skip10_rate']}% "
              f"均长{b['avg_listen_s']}s 首次{b['first'][:10] if b['first'] else '-'}")
    print("未匹配", result["unmatched_plays"], "播放")
    print("\n=== 维度B 主唱口径 Top12 ===")
    for n, b in list(result["dimB_primary"].items())[:12]:
        print(f"{n:16s} {b['plays']:6d} ({b['plays']/result['total_plays']*100:4.1f}%)")
    print("\n=== 维度B 声库出现口径 ===")
    for v, d in result["dimB_presence"].items():
        print(f"{v:16s} {d['plays']:6d} ({d['plays']/result['total_plays']*100:4.1f}%) {d['songs']:4d}首")
    ov = result["vsinger_song_overrides"]
    print(f"\n=== 歌曲级署名覆盖：表 {ov['table_size']} 首，"
          f"实际新增 {ov['applied_songs']} 首 / {ov['applied_plays']} 次 ===")
    for sid, v in ov["applied"].items():
        print(f"  [{sid}] {v['name']} — 原署名 {v['meta_artists']} → 补 {','.join(v['added'])}（{v['plays']} 次）")
    print("\n=== 作品IP播放量半年分布 ===")
    for ip, c in result["plays_by_half_ip"].items():
        print(f"{ip:14s} {c}")


if __name__ == "__main__":
    main()
