#!/usr/bin/env python3
"""VocaDB 曲目覆盖率实测：把网易云本地曲目元数据与 VocaDB 快照做分级匹配。

数据源：
  - VocaDB 快照（Kaggle: amiadesu/vocadbsongs，2025-09-20，vocadb.csv）
  - rpi-logs/song_meta.json（网易云曲目元数据，5,541 首）
  - rpi-logs/songs.jsonl（播放次数，用于加权）

用法：
  ~/pyvenv/bin/python scripts/vocadb_coverage.py --rebuild
  ~/pyvenv/bin/python scripts/vocadb_coverage.py            # 复用已建好的 sqlite

分级：
  A 标题精确 + 时长差 ≤3s + 艺人命中
  B 标题精确 + 时长差 ≤3s（无艺人）或 ≤10s + 艺人命中
  C 标题精确但只有单一候选 / 仅有标题+时长弱证据
  D 标题精确但多候选且无法消歧
  X 标题无候选
"""
import argparse
import csv
import json
import os
import re
import sqlite3
import sys
import unicodedata
from collections import Counter, defaultdict

import zhconv

BRACKET_RE = re.compile(r"[\(\（\[\【\{〈《「『].*?[\)\）\]\】\}〉》」』]")
KW_RE = re.compile(
    r"(?i)(feat\.?|ft\.?|cover|ver\.?|version|remix|remaster(ed)?|instrumental|inst\.?|"
    r"off\s?vocal|karaoke|acoustic|live|edit|demo)"
)
PUNCT_RE = re.compile(r"[\W_]+")

CN_VOICE = [
    "洛天依", "言和", "乐正绫", "乐正龙牙", "徵羽摩柯", "墨清弦", "心华", "星尘",
    "赤羽", "苍穹", "诗岸", "海伊", "牧心", "龙牙", "SeeU", "初音未来",
]
JP_VOICE = [
    "初音ミク", "鏡音リン", "鏡音レン", "巡音ルカ", "MEIKO", "KAITO", "GUMI",
    "IA", "可不", "重音テト", "歌愛ユキ", "v flower", "flower", "音街ウナ",
    "足立レイ", "結月ゆかり", "ずんだもん",
]

# 参与“艺人命中”的 VocaDB 艺人类型；画师/动画师/厂牌等不算
CREDIT_TYPES = {
    "Producer", "Vocaloid", "UTAU", "SynthesizerV", "CeVIO", "OtherVoiceSynthesizer",
    "NEUTRINO", "Voiceroid", "VoiSona", "VOICEVOX", "ACEVirtualSinger", "AIVOICE",
    "OtherVocalist", "CoverArtist", "OtherIndividual", "NewType", "Circle",
    "OtherGroup", "Instrumentalist",
}


def kata2hira(s: str) -> str:
    return "".join(
        chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s
    )


def norm_title(s) -> str:
    if not isinstance(s, str):
        return ""
    s = unicodedata.normalize("NFKC", s).lower()
    s = zhconv.convert(s, "zh-cn")
    s = kata2hira(s)
    s = BRACKET_RE.sub("", s)
    s = s.replace("~", "").replace("～", "")
    s = KW_RE.sub("", s)
    return PUNCT_RE.sub("", s)


def norm_artist(s) -> str:
    if not isinstance(s, str):
        return ""
    s = unicodedata.normalize("NFKC", s).lower()
    s = zhconv.convert(s, "zh-cn")
    s = kata2hira(s)
    s = BRACKET_RE.sub("", s)
    return PUNCT_RE.sub("", s)


def canon_artist(s) -> str:
    """去掉 official / AI / 版本号等后缀，避免 'IA' 命中 'official' 这类子串。"""
    a = norm_artist(s)
    a = re.sub(r"official$", "", a)
    a = re.sub(r"(v\d+x?|v[1-6])$", "", a)
    if len(a) > 2 and a.endswith("ai") and not a.isascii():
        a = a[:-2]
    return a


def is_cjk(s: str) -> bool:
    return any("\u3400" <= c <= "\u9fff" for c in s)


def build_db(csv_path: str, db_path: str) -> None:
    if os.path.exists(db_path):
        os.remove(db_path)
    con = sqlite3.connect(db_path)
    con.executescript(
        """
        PRAGMA journal_mode=OFF;
        PRAGMA synchronous=OFF;
        CREATE TABLE songs(
            id INTEGER PRIMARY KEY, name TEXT, len INTEGER, stype TEXT,
            orig INTEGER, astr TEXT, artist_json TEXT
        );
        CREATE TABLE names(norm TEXT, id INTEGER);
        """
    )
    names_rows, songs_rows = [], []
    with open(csv_path, encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        idx = {k: i for i, k in enumerate(header)}
        need = ["id", "name", "defaultName", "defaultNameLanguage", "artistString",
                "lengthSeconds", "songType", "originalVersionId", "additionalNames",
                "artists"]
        for r in reader:
            try:
                sid = int(r[idx["id"]])
            except (ValueError, IndexError):
                continue
            name = r[idx["name"]]
            default_name = r[idx["defaultName"]]
            astr = r[idx["artistString"]]
            try:
                length = int(float(r[idx["lengthSeconds"]] or 0))
            except ValueError:
                length = 0
            stype = r[idx["songType"]]
            try:
                orig = int(float(r[idx["originalVersionId"]]))
            except (ValueError, TypeError):
                orig = None
            add = r[idx["additionalNames"]] or ""
            songs_rows.append((sid, name, length, stype, orig, astr, r[idx["artists"]]))
            variants = {norm_title(name), norm_title(default_name)}
            for part in add.split(","):
                if part.strip():
                    variants.add(norm_title(part))
            variants.discard("")
            for v in variants:
                names_rows.append((v, sid))
            if len(songs_rows) >= 5000:
                _flush(con, songs_rows, names_rows)
                songs_rows, names_rows = [], []
    _flush(con, songs_rows, names_rows)
    con.execute("CREATE INDEX ix_names ON names(norm)")
    con.commit()
    print(f"VocaDB songs: {con.execute('SELECT COUNT(*) FROM songs').fetchone()[0]}, "
          f"name rows: {con.execute('SELECT COUNT(*) FROM names').fetchone()[0]}")
    con.close()


def _flush(con, songs_rows, names_rows):
    if songs_rows:
        con.executemany(
            "INSERT OR REPLACE INTO songs VALUES (?,?,?,?,?,?,?)", songs_rows
        )
    if names_rows:
        con.executemany("INSERT INTO names VALUES (?,?)", names_rows)
    con.commit()


def parse_artists(raw: str):
    """返回 [(name, type, [aliases])]，容错解析。"""
    if not raw:
        return []
    out = []
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return out
    for a in data:
        nested = a.get("artist") or {}
        name = nested.get("name") or a.get("name") or ""
        atype = nested.get("artistType") or ""
        aliases = [x.strip() for x in (nested.get("additionalNames") or "").split(",") if x.strip()]
        out.append((name, atype, aliases))
    return out


def segment(artists):
    s = " ".join(a for a in artists if a)
    cn = any(x in s for x in CN_VOICE)
    jp = any(x in s for x in JP_VOICE)
    if cn and jp:
        return "both"
    if cn:
        return "cn"
    if jp:
        return "jp"
    return "other"


def load_netease(meta_path, plays_path):
    meta = json.load(open(meta_path, encoding="utf-8"))
    plays = {}
    for line in open(plays_path, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        if d.get("song_id") is not None:
            plays[int(d["song_id"])] = d.get("plays", 0)
    out = []
    for k, v in meta.items():
        try:
            sid = int(k)
        except (TypeError, ValueError):
            continue
        out.append({
            "id": sid,
            "name": v.get("name") or "",
            "artists": [a for a in (v.get("artists") or []) if a],
            "duration_ms": v.get("duration_ms") or 0,
            "plays": plays.get(sid, 0),
            "segment": segment(v.get("artists") or []),
        })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--vocadb", default="raw/vocadb/kaggle-2025-09/vocadb.csv")
    ap.add_argument("--db", default="raw/vocadb/vocadb.sqlite")
    ap.add_argument("--meta", default="rpi-logs/song_meta.json")
    ap.add_argument("--plays", default="rpi-logs/songs.jsonl")
    ap.add_argument("--out", default="raw/vocadb/coverage-2026-12-05.jsonl")
    ap.add_argument("--rebuild", action="store_true")
    args = ap.parse_args()

    if args.rebuild or not os.path.exists(args.db):
        build_db(args.vocadb, args.db)
    con = sqlite3.connect(args.db)
    ncm = load_netease(args.meta, args.plays)

    rows = []
    for song in ncm:
        key = norm_title(song["name"])
        cands = []
        if key:
            cands = con.execute(
                "SELECT s.id,s.name,s.len,s.stype,s.orig,s.astr,s.artist_json "
                "FROM names n JOIN songs s ON s.id=n.id WHERE n.norm=?",
                (key,),
            ).fetchall()
        # 去重（同一 id 可能因多个别名重复命中）
        seen, uniq = set(), []
        for c in cands:
            if c[0] not in seen:
                seen.add(c[0])
                uniq.append(c)
        cands = uniq

        ncm_art = {canon_artist(a) for a in song["artists"] if canon_artist(a)}
        best = None
        details = []
        for cid, cname, clen, ctype, corig, castr, cjson in cands:
            diff = None
            if clen > 0 and song["duration_ms"] > 0:
                diff = abs(clen - song["duration_ms"] / 1000.0)
            artist_hit = False
            artists = parse_artists(cjson)
            for name, atype, aliases in artists:
                if atype not in CREDIT_TYPES:
                    continue
                for p in [name] + aliases:
                    np_ = canon_artist(p)
                    if not np_ or len(np_) < 2:
                        continue
                    for a in ncm_art:
                        if len(a) < 2:
                            continue
                        if np_ == a:
                            artist_hit = True
                        else:
                            short, long_ = sorted((np_, a), key=len)
                            if is_cjk(short) and len(short) >= 2 and short in long_:
                                artist_hit = True
                            elif len(short) >= 4 and short in long_:
                                artist_hit = True
                        if artist_hit:
                            break
                    if artist_hit:
                        break
                if artist_hit:
                    break
            details.append({
                "id": cid, "name": cname, "len": clen, "type": ctype,
                "orig": corig, "astr": castr, "diff": diff,
                "artist_hit": artist_hit,
            })

        # 排序：艺人命中优先；时长差 1.5s 内视为同一档，优先 Original，
        # 避免「同名翻唱/Remix 时长恰好更接近」把正主挤掉
        type_rank = {"Original": 0, "Cover": 1, "Remaster": 2, "Remix": 3,
                     "Instrumental": 4, "Unspecified": 5}
        def sort_key(d):
            diff = d["diff"] if d["diff"] is not None else 999
            bucket = 0 if diff <= 1.5 else 1 if diff <= 3 else 2 if diff <= 10 else 3
            return (0 if d["artist_hit"] else 1, bucket,
                    type_rank.get(d["type"], 9), diff)
        details.sort(key=sort_key)
        best = details[0] if details else None

        tier = "X"
        if best:
            diff = best["diff"]
            hit = best["artist_hit"]
            is_orig = best["type"] == "Original"
            n_diff3 = sum(1 for d in details if d["diff"] is not None and d["diff"] <= 3)
            n_diff10 = sum(1 for d in details if d["diff"] is not None and d["diff"] <= 10)
            if diff is not None and diff <= 3 and hit:
                tier = "A"
            elif diff is not None and diff <= 3 and is_orig and n_diff3 == 1:
                tier = "B"
            elif diff is not None and diff <= 10 and hit:
                tier = "B"
            elif diff is not None and diff <= 10 and is_orig and n_diff10 == 1:
                tier = "C"
            elif diff is None and hit:
                tier = "C"
            else:
                tier = "D"

        rows.append({
            "ncm_id": song["id"], "ncm_name": song["name"], "ncm_artists": song["artists"],
            "ncm_duration_s": round(song["duration_ms"] / 1000, 1) if song["duration_ms"] else None,
            "plays": song["plays"], "segment": song["segment"], "tier": tier,
            "vdb_id": best["id"] if best else None,
            "vdb_name": best["name"] if best else None,
            "vdb_artists": best["astr"] if best else None,
            "vdb_type": best["type"] if best else None,
            "vdb_orig_id": best["orig"] if best else None,
            "vdb_duration_s": best["len"] if best else None,
            "duration_diff_s": round(best["diff"], 1) if best and best["diff"] is not None else None,
            "artist_hit": best["artist_hit"] if best else None,
            "n_candidates": len(details),
        })

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    total = len(rows)
    total_plays = sum(r["plays"] for r in rows)
    print(f"\n总计 {total} 首 / {total_plays} 次播放")
    tiers = Counter(r["tier"] for r in rows)
    for t in "ABCDX":
        c = tiers.get(t, 0)
        p = sum(r["plays"] for r in rows if r["tier"] == t)
        print(f"  {t}: {c:5d} 首 ({c/total:6.1%})  {p:6d} 次 ({p/total_plays:6.1%})")
    strict = sum(1 for r in rows if r["tier"] in "AB")
    loose = sum(1 for r in rows if r["tier"] in "ABC")
    print(f"严格覆盖(A+B): {strict} ({strict/total:.1%})  宽松覆盖(A+B+C): {loose} ({loose/total:.1%})")

    print("\n分群（首数 / 播放加权）：")
    for seg in ["cn", "jp", "both", "other"]:
        sub = [r for r in rows if r["segment"] == seg]
        if not sub:
            continue
        p = sum(r["plays"] for r in sub)
        ab = sum(1 for r in sub if r["tier"] in "AB")
        abc = sum(1 for r in sub if r["tier"] in "ABC")
        abp = sum(r["plays"] for r in sub if r["tier"] in "AB")
        abcp = sum(r["plays"] for r in sub if r["tier"] in "ABC")
        print(f"  {seg:5s}: {len(sub):4d} 首  A+B {ab/len(sub):6.1%}  A+B+C {abc/len(sub):6.1%}"
              f"  | 播放 A+B {abp/p:6.1%}  A+B+C {abcp/p:6.1%}")

    # 结合 VocaDB 侧艺人重新分群：任一侧出现声库名即算 V 系
    def seg2(r):
        s = " ".join(r["ncm_artists"]) + " " + (r["vdb_artists"] or "")
        cn = any(x in s for x in CN_VOICE)
        jp = any(x in s for x in JP_VOICE)
        if cn and jp:
            return "both"
        if cn:
            return "cn"
        if jp:
            return "jp"
        return "other"

    print("\n修正分群（网易云 + VocaDB 任一侧含声库）：")
    for seg in ["cn", "jp", "both", "other"]:
        sub = [r for r in rows if seg2(r) == seg]
        if not sub:
            continue
        p = sum(r["plays"] for r in sub)
        ab = sum(1 for r in sub if r["tier"] in "AB")
        abp = sum(r["plays"] for r in sub if r["tier"] in "AB")
        print(f"  {seg:5s}: {len(sub):4d} 首  A+B {ab/len(sub):6.1%}  | 播放 A+B {abp/p:6.1%}")

    print("\n按播放排名累计覆盖（A+B）：")
    ranked = sorted(rows, key=lambda r: -r["plays"])
    for n in (100, 300, 500, 1000, 2000, 3000):
        sub = ranked[:n]
        ab = sum(1 for r in sub if r["tier"] in "AB")
        print(f"  Top {n:4d}: {ab/len(sub):6.1%}")

    types = Counter(r["vdb_type"] for r in rows if r["tier"] in "AB")
    nonorig = [r for r in rows if r["tier"] in "AB" and r["vdb_type"] != "Original"]
    print(f"\nA+B 条目类型: {dict(types)}")
    print(f"A+B 中非 Original: {len(nonorig)}，可回溯到原曲: "
          f"{sum(1 for r in nonorig if r['vdb_orig_id'])}")

    print("\n抽样：")
    for t in "ABCDX":
        sub = sorted([r for r in rows if r["tier"] == t], key=lambda r: -r["plays"])[:8]
        print(f"\n-- {t} --")
        for r in sub:
            print(f"  {r['plays']:4d} | {r['ncm_name']} | {'/'.join(r['ncm_artists'])}"
                  f" | {r['ncm_duration_s']}s -> {r['vdb_name']} | {r['vdb_artists']}"
                  f" | {r['vdb_duration_s']}s | {r['duration_diff_s']} | {r['vdb_type']}")
    con.close()


if __name__ == "__main__":
    main()
