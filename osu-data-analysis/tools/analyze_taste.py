#!/usr/bin/env python3
"""音乐口味画像：基于合并后的回放、谱面元数据与两端收藏夹，只读输入。

用法: python3 tools/analyze_taste.py [pc_raw] [phone_raw] [输出目录]
输出: data/stats/taste.json
口径: 只统计本人（dsy4567）回放，剔除音频延迟校准谱面（与 merge_datasets.py 一致）。
"""
import collections
import datetime
import json
import os
import re
import sys

OWNER = "dsy4567"
CALIBRATION_RE = re.compile(r"offset\s*(test|wizard)|latency\s*test", re.I)
TOKEN_RE = re.compile(r"^[a-z][a-z0-9'\-]{1,20}$")

LANG_TAGS = {
    "日语": {"japanese", "jpop", "j-pop", "vocaloid", "utau", "hatsune", "miku",
             "sekai", "anime", "denpa", "utaite", "vocaloid"},
    "中文": {"chinese", "mandarin", "cantonese", "中文", "c-pop", "cpop",
             "luo", "tianyi", "洛天依"},
    "英语": {"english", "western", "eurobeat"},
    "纯音乐": {"instrumental", "no-vocals", "novocal", "karaoke"},
}
GENRE_TAGS = {
    "电子": {"electronic", "edm", "electro", "house", "techno", "trance", "dubstep",
             "hardcore", "speedcore", "breakcore", "drum", "dnb", "bass", "synth",
             "future", "chiptune", "artcore", "psytrance"},
    "流行": {"pop", "jpop", "j-pop", "c-pop", "cpop", "kpop", "k-pop", "idol"},
    "摇滚": {"rock", "metal", "punk", "alternative", "indie"},
    "民谣/民族": {"folk", "ethnic", "traditional", "chinese-folk", "minyo"},
    "古典/器乐": {"classical", "piano", "orchestral", "symphonic", "instrumental"},
    "动漫/游戏": {"anime", "game", "videogame", "soundtrack", "ost", "touhou",
                  "vocaloid"},
}


def load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def month_of(ms):
    return datetime.datetime.fromtimestamp(ms / 1000, datetime.UTC).strftime("%Y-%m")


def year_half(ms):
    dt = datetime.datetime.fromtimestamp(ms / 1000, datetime.UTC)
    return "%d-H%d" % (dt.year, 1 if dt.month <= 6 else 2)


def artist_of(b):
    return (b.get("ArtistUnicode") or b.get("Artist") or "?").strip()


def set_of(b):
    return (artist_of(b), (b.get("TitleUnicode") or b.get("Title") or "?").strip())


def tokens_of(b):
    return {t for t in re.split(r"[,\s]+", (b.get("Tags") or "").lower()) if TOKEN_RE.match(t)}


def tag_share(rows, table):
    """返回 {类别: (局数, 占比)}，同一局可命中多个类别。"""
    counts = collections.Counter()
    for r, b in rows:
        toks = tokens_of(b)
        for label, keys in table.items():
            if toks & keys:
                counts[label] += 1
    n = len(rows) or 1
    return {k: (v, round(100.0 * v / n, 1)) for k, v in counts.most_common()}


def source_stats(rows):
    c = collections.Counter()
    for r, b in rows:
        s = (b.get("Source") or "").strip()
        if s:
            c[s] += 1
    return c.most_common(15)


def tag_matrix(rows):
    """语言 × 曲风 的共现局数，便于看「听什么语言的什么歌」。"""
    matrix = {lang: collections.Counter() for lang in LANG_TAGS}
    for r, b in rows:
        toks = tokens_of(b)
        langs = [lang for lang, keys in LANG_TAGS.items() if toks & keys]
        genres = [g for g, keys in GENRE_TAGS.items() if toks & keys]
        for lang in langs:
            for g in genres:
                matrix[lang][g] += 1
    return {lang: dict(c.most_common()) for lang, c in matrix.items()}


def era_stats(rows):
    artists = collections.Counter(artist_of(b) for r, b in rows)
    modes = collections.Counter(str(r["mode"]) for r, b in rows)
    src = collections.Counter((b.get("Source") or "").strip() for r, b in rows
                              if (b.get("Source") or "").strip())
    return {
        "plays": len(rows),
        "modes": dict(modes),
        "artists": artists.most_common(12),
        "sources": src.most_common(8),
        "languages": tag_share(rows, LANG_TAGS),
        "genres": tag_share(rows, GENRE_TAGS),
    }


def main():
    pc_raw = sys.argv[1] if len(sys.argv) > 1 else "data/raw/pc"
    ph_raw = sys.argv[2] if len(sys.argv) > 2 else "data/raw/phone"
    out_dir = sys.argv[3] if len(sys.argv) > 3 else "data/stats"
    raws = [pc_raw, ph_raw]

    beatmaps = {}
    for d in raws:
        for b in load_jsonl(os.path.join(d, "beatmaps.jsonl")):
            beatmaps.setdefault(b["sha256"], b)
    by_md5 = {}
    for b in beatmaps.values():
        by_md5.setdefault(b["md5"], b)

    replays = {}
    for d in raws:
        for r in load_jsonl(os.path.join(d, "replays.jsonl")):
            replays.setdefault(r["replay_hash"], r)

    own_all = [r for r in replays.values() if r["player"] == OWNER]
    own, calibration, unmatched, degenerate = [], 0, 0, 0
    for r in own_all:
        b = by_md5.get(r["beatmap_hash"])
        if not b:
            unmatched += 1
        elif CALIBRATION_RE.search(b.get("Title") or ""):
            calibration += 1
        elif b.get("objects", 0) < 10 or b.get("duration_ms", 0) < 10000:
            degenerate += 1
        else:
            own.append((r, b))
    own.sort(key=lambda x: x[0]["unix_ms"])

    artists = collections.Counter(artist_of(b) for r, b in own)
    sets = collections.Counter(set_of(b) for r, b in own)
    n_art = len(artists)
    tiers = {
        "core>=20": [[a, c] for a, c in artists.items() if c >= 20],
        "mid 5-19": sum(1 for c in artists.values() if 5 <= c < 20),
        "one-off(1)": sum(1 for c in artists.values() if c == 1),
        "two-four(2-4)": sum(1 for c in artists.values() if 2 <= c <= 4),
    }
    tiers["core>=20"] = sorted(tiers["core>=20"], key=lambda x: -x[1])
    top20 = sum(c for _, c in artists.most_common(20))
    top50 = sum(c for _, c in artists.most_common(50))

    # 收藏夹
    collections_out = {}
    for name, d in (("pc", pc_raw), ("phone", ph_raw)):
        path = os.path.join(d, "collections.json")
        if not os.path.exists(path):
            continue
        data = json.load(open(path, encoding="utf-8"))
        items = []
        for c in data.get("collections", []):
            md5s = c.get("md5") or []
            matched = [by_md5[m] for m in md5s if m in by_md5]
            set_keys = {set_of(b) for b in matched}
            art = collections.Counter(artist_of(b) for b in matched)
            items.append({
                "name": c["name"],
                "count": len(md5s),
                "matched": len(matched),
                "sets": len(set_keys),
                "last_modified": datetime.datetime.fromtimestamp(
                    c["last_modified"], datetime.UTC).strftime("%Y-%m-%d"),
                "top_artists": art.most_common(5),
                "sources": source_stats([(None, b) for b in matched])[:5],
            })
        collections_out[name] = items

    # 两端收藏夹并集去重
    union_md5 = set()
    for name, d in (("pc", pc_raw), ("phone", ph_raw)):
        path = os.path.join(d, "collections.json")
        if os.path.exists(path):
            for c in json.load(open(path, encoding="utf-8")).get("collections", []):
                union_md5.update(c.get("md5") or [])
    union_bs = [by_md5[m] for m in union_md5 if m in by_md5]
    union_sets = {set_of(b) for b in union_bs}
    union_art = collections.Counter(artist_of(b) for b in union_bs)
    union_src = source_stats([(None, b) for b in union_bs])

    # 阶段：2025 H1（std 为主）vs 2025 H2（mania 为主）
    halves = collections.defaultdict(list)
    for r, b in own:
        halves[year_half(r["unix_ms"])].append((r, b))

    out = {
        "coverage": {
            "own_plays": len(own),
            "own_including_calibration": len(own_all),
            "calibration_excluded": calibration,
            "degenerate_excluded": degenerate,
            "unmatched": unmatched,
            "distinct_artists": n_art,
            "distinct_sets": len(sets),
            "top20_share": round(100.0 * top20 / len(own), 1),
            "top50_share": round(100.0 * top50 / len(own), 1),
        },
        "artists": {
            "top30": artists.most_common(30),
            "tiers": tiers,
        },
        "sources": {
            "top": source_stats(own),
            "empty": sum(1 for r, b in own if not (b.get("Source") or "").strip()),
        },
        "tags": {
            "languages": tag_share(own, LANG_TAGS),
            "genres": tag_share(own, GENRE_TAGS),
            "matrix": tag_matrix(own),
            "vocaloid": tag_share(own, {"虚拟歌手": {"vocaloid", "utau", "synthv",
                                                  "synthesizer", "vocaloid"}}).get("虚拟歌手", (0, 0.0)),
        },
        "sets": {"top20": [[list(k), v] for k, v in sets.most_common(20)]},
        "eras": {k: era_stats(v) for k, v in sorted(halves.items())},
        "collections": collections_out,
        "collections_union": {
            "md5": len(union_md5),
            "matched": len(union_bs),
            "sets": len(union_sets),
            "top_artists": union_art.most_common(15),
            "sources": union_src,
            "languages": tag_share([(None, b) for b in union_bs], LANG_TAGS),
        },
    }

    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, "taste.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    print(json.dumps({k: out[k] for k in ("coverage", "sources", "tags")},
                     ensure_ascii=False, indent=1))
    print("eras:", {k: v["plays"] for k, v in out["eras"].items()})
    print("collections:", {k: len(v) for k, v in collections_out.items()})


if __name__ == "__main__":
    main()
