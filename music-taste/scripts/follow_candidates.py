#!/usr/bin/env python3
"""从播放日志 + 歌词署名 + 关注列表，生成「听过但未关注」的 P 主候选池。

输出 rpi-logs/follow_candidates_raw.json，供 follow_enrich.mjs 匿名补全。
"""
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
LYR = ROOT / "lyrics_sample"
OUT = ROOT / "rpi-logs"
RAW = ROOT / "raw"

TIME_RE = re.compile(r"^\[\d{2}:\d{2}(?:[.:]\d{1,3})?\]")
CREDIT_RE = re.compile(
    r"(作词|作曲|编曲|调教|调校|混音|母带|曲绘|PV|制作人|出品|演唱)\s*[:：]\s*(.+)$")
SPLIT_RE = re.compile(r"[/、&＆,，]")
JUNK_RE = re.compile(r"[（(].*?[)）]")

VOICE = ["洛天依", "言和", "乐正绫", "乐正龙牙", "徵羽摩柯", "墨清弦", "星尘",
         "心华", "初音ミク", "镜音铃", "镜音连", "巡音ルカ", "赤羽", "苍穹", "诗岸",
         "海伊", "牧心", "龙牙", "SeeU", "IA", "重音テト", "鏡音リン", "鏡音レン",
         "GUMI", "KAITO", "MEIKO", "結月ゆかり", "可不", "星尘infinity"]

CORE_ROLES = ("作曲", "编曲", "调教", "调校", "制作人")

# 已知别名：署名写法 -> 关注列表里的规范名
ALIAS = {
    "纯白": "Soda纯白", "纯白p": "Soda纯白", "soda纯白": "Soda纯白",
    "chilichill": "ChiliChill", "chilichill乐团": "ChiliChill",
    "旅行的蜗牛": "旅行の蜗牛", "旅行の蜗牛": "旅行の蜗牛",
    "动点": "动点P", "动点p": "动点P",
    "闹闹": "闹闹丶", "闹闹丶": "闹闹丶",
    "著小生": "著小生zoki", "著小生zoki": "著小生zoki",
    "鬼面": "鬼面P", "鬼面p": "鬼面P",
    "哈士奇": "哈士奇P", "哈士奇p": "哈士奇P",
    "苏逸": "苏逸_Suyi", "苏逸_suyi": "苏逸_Suyi",
    "星葵": "星葵77", "星葵77": "星葵77",
    "鸟爷": "鸟爷ToriSama", "鸟爷torisama": "鸟爷ToriSama",
    "ilem": "ilem", "lks": "LKs",
    "空气凝": "空气凝", "空气凝p": "空气凝",
    "popppovo": "PoppoOVO", "poppoovo": "PoppoOVO",
    "fk": "FNS", "fns": "FNS",
    "qgray": "QGRay", "grid格子": "Grid格子", "grid": "Grid格子",
    "清风疾行": "清风疾行_", "清风疾行_": "清风疾行_",
    "被遗忘者的哀伤": "被遗忘者的哀伤",
    "henry_28": "Henry_28", "magens": "Magens",
    "鸽稀拉": "鸽稀拉", "停电前夜": "停電前夜", "停電前夜": "停電前夜",
    "珞一不高兴": "珞一不高兴", "阿萨aza": "阿萨Aza",
    "喵酱": "喵☆酱", "喵☆酱": "喵☆酱",
    "a kie秋绘": "Akie秋绘", "akie秋绘": "Akie秋绘",
    "封茗囧菌": "封茗囧菌",
}


def clean(s):
    s = unicodedata.normalize("NFKC", s)
    s = JUNK_RE.sub("", s).strip()
    s = s.replace("純", "纯").replace("樂", "乐").replace("鏡", "镜")
    s = re.sub(r"\s+", " ", s)
    return s.strip(" 　·-—")


def norm(p):
    p = clean(p)
    return ALIAS.get(p, ALIAS.get(p.lower(), p))


def is_voice(name):
    n = name.replace(" ", "")
    return any(v in n for v in VOICE)


def parse_credits(path):
    out = defaultdict(set)
    for line in open(path, encoding="utf-8", errors="replace"):
        line = TIME_RE.sub("", line).strip()
        m = CREDIT_RE.search(line)
        if not m:
            continue
        field, names = m.group(1), m.group(2)
        for n in SPLIT_RE.split(names):
            n = norm(n)
            if n and n not in ("无", "未知", "—", "-", "/"):
                out[field].add(n)
    return out


def main():
    songs = {}
    for line in open(OUT / "songs.jsonl", encoding="utf-8"):
        s = json.loads(line)
        if s.get("song_id"):
            songs[str(s["song_id"])] = s
    meta = json.load(open(OUT / "song_meta.json", encoding="utf-8"))
    manifest = json.load(open(LYR / "manifest.json", encoding="utf-8"))
    sub = json.load(open(RAW / "artist-sublist-2026-12-07.json", encoding="utf-8"))["data"]
    followed_ids = {a["id"] for a in sub}
    followed_names = {norm(a["name"]) for a in sub} | {clean(a["name"]) for a in sub}

    agg = defaultdict(lambda: {
        "roles": set(), "songs": set(), "core_songs": set(),
        "plays": 0, "finished": 0, "active": 0, "skips": 0,
        "listened_total": 0, "liked_songs": 0,
        "first": None, "last": None, "voices": Counter(), "co": Counter(),
    })

    for row in manifest:
        sid = row["song_id"]
        path = LYR / f"{sid}.lrc"
        if not path.exists() or sid not in songs:
            continue
        s = songs[sid]
        plays = s.get("plays", 0) or 1
        cr = parse_credits(path)
        m = meta.get(sid) or {}
        artists = m.get("artists") or []
        voices = {v for v in VOICE for a in artists if v in (a or "")}
        core_names = set()
        for role in ("作曲", "编曲", "调教", "调校", "制作人"):
            core_names |= cr.get(role, set())
        for name in core_names:
            a = agg[name]
            a["roles"].add("核心创作")
            for role in ("作曲", "编曲", "调教", "调校", "制作人"):
                if name in cr.get(role, set()):
                    a["roles"].add(role)
            a["songs"].add(sid)
            a["core_songs"].add(sid)
            a["plays"] += plays
            a["finished"] += s.get("finished", 0)
            a["active"] += s.get("plays_active", 0)
            a["skips"] += s.get("skip_under_10s", 0)
            a["listened_total"] += s.get("listened_total_s", 0)
            a["liked_songs"] += 1 if s.get("liked") else 0
            for v in voices:
                a["voices"][v] += plays
            f, l = s.get("first"), s.get("last")
            if f and (a["first"] is None or f < a["first"]):
                a["first"] = f
            if l and (a["last"] is None or l > a["last"]):
                a["last"] = l
        for role in ("作词", "混音", "母带", "曲绘", "PV", "出品"):
            for name in cr.get(role, set()):
                agg[name]["roles"].add(role)
                agg[name]["songs"].add(sid)
        all_core = {n for r in ("作曲", "编曲", "调教", "调校", "制作人")
                    for n in cr.get(r, set())}
        for n in all_core:
            for o in all_core:
                if o != n:
                    agg[n]["co"][o] += plays

    # 排除已关注、声库、纯作词/幕后（没有核心角色）
    cands = []
    skipped_follow = skipped_voice = skipped_nocore = 0
    for name, a in agg.items():
        if not a["core_songs"]:
            skipped_nocore += 1
            continue
        if is_voice(name):
            skipped_voice += 1
            continue
        if name in followed_names or norm(name) in followed_names or clean(name) in followed_names:
            skipped_follow += 1
            continue
        plays = a["plays"]
        if plays < 20:
            continue
        core_songs = sorted(a["core_songs"])
        top = sorted(
            ({"id": sid, "name": songs[sid]["name"], "plays": songs[sid]["plays"],
              "pop": (meta.get(sid) or {}).get("pop")}
             for sid in core_songs),
            key=lambda x: -x["plays"])[:8]
        cands.append({
            "name": name,
            "roles": sorted(a["roles"]),
            "plays": plays,
            "songs": len(core_songs),
            "finished": a["finished"],
            "active_plays": a["active"],
            "skips": a["skips"],
            "listened_total_s": a["listened_total"],
            "liked_songs": a["liked_songs"],
            "first": a["first"], "last": a["last"],
            "voices": dict(a["voices"].most_common(4)),
            "co": [x for x, _ in a["co"].most_common(8)],
            "top_songs": top,
        })
    cands.sort(key=lambda x: -x["plays"])

    res = {
        "generated_at": "2026-12-07",
        "followed_count": len(followed_ids),
        "followed_names": sorted(followed_names),
        "skipped": {"followed": skipped_follow, "voice": skipped_voice, "no_core": skipped_nocore},
        "candidates": cands,
    }
    json.dump(res, open(OUT / "follow_candidates_raw.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("候选", len(cands), "| 跳过 已关注", skipped_follow, "声库", skipped_voice,
          "无核心角色", skipped_nocore)
    print(f"{'候选':24}{'播放':>7}{'曲':>4}  {'完播':>6} {'跳过':>5} 角色")
    for c in cands[:40]:
        print(f"{c['name'][:22]:24}{c['plays']:7}{c['songs']:4}  "
              f"{c['finished']:6} {c['skips']:5} {'/'.join(c['roles'])}")


if __name__ == "__main__":
    main()
