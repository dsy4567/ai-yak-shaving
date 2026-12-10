#!/usr/bin/env python3
# 构建「我可能喜欢」候选主表、core/side/drop 分流与导入文本
# 输入：当前 200 首试听队列 + 3 张高价值歌单 + 本地播放史/曲库
# 输出：rpi-logs/my_maybe_like_*.csv / *.txt / summary.json

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"
RAW = ROOT / "raw"

# 声库名按优先级排列；子串匹配，覆盖 Official / infinity / Minus 等变体
VOICEBANKS = [
    "洛天依", "言和", "乐正绫", "乐正龙牙", "徵羽摩柯", "墨清弦",
    "星尘", "心华", "初音ミク", "镜音铃", "镜音连", "巡音ルカ",
    "赤羽", "苍穹", "诗岸", "海伊", "牧心", "SeeU", "IA",
    "重音テト", "GUMI", "KAITO", "MEIKO", "結月ゆかり", "可不",
    "鏡音リン", "鏡音レン", "鏡音鈴",
]

VB_ALIASES = {
    "鏡音リン": "镜音铃",
    "鏡音レン": "镜音连",
    "鏡音鈴": "镜音铃",
}

SOURCE_NAMES = {
    "queue": "补关注试听 200 · 2026-12-07",
    "467973219": "洛天依歌手列表没有的歌",
    "7420860591": "【洛天依AI】是全新的ACE小洛！",
    "12840165881": "洛天依歌曲整合",
}

COVER_RE = re.compile(
    r"翻唱|cover|COVER|Cover|伴奏|纯音乐|instrumental|Instrumental|"
    r"remix|Remix|REMIX|bootleg|Bootleg|剧情版|语音版|钢琴|"
    r"DJ|Mashup|メドレー|串烧|打上花火|非自然死亡",
)

ALIASES = {
    "OQQ_": "OQQ",
    "TSAR": "崔瀚普TSAR",
    "林一凡": "林一凡Fan",
}


def read_jsonl(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def voicebanks_of(names):
    text = " / ".join(names)
    hits = []
    for v in VOICEBANKS:
        if v in text:
            canon = VB_ALIASES.get(v, v)
            if canon not in hits:
                hits.append(canon)
    return hits


def norm_title(title):
    t = title.lower()
    t = re.sub(r"\(.*?\)|（.*?）|\[.*?\]|【.*?】", "", t)
    t = re.sub(r"[\s\-_·.,，。!！?？'\"“”‘’]+", "", t)
    return t


def main():
    OUT.mkdir(parents=True, exist_ok=True)

    # 本地关联
    history = set()
    for r in read_jsonl(RAW / "device-play-record/history/events.jsonl"):
        try:
            history.add(int(r["songId"]))
        except Exception:
            pass
    library = set()
    for r in read_jsonl(OUT / "songs.jsonl"):
        try:
            library.add(int(r["song_id"]))
        except Exception:
            pass

    # 候选评分
    scored = json.load(open(OUT / "follow_candidates_scored.json", encoding="utf-8"))
    grade_by_candidate = {e["name"]: e.get("grade", "") for e in scored}
    candidate_names = set(grade_by_candidate)

    master = {}

    def upsert(song_id, data):
        row = master.setdefault(song_id, {
            "song_id": song_id,
            "song_name": "",
            "artists": "",
            "album": "",
            "pop": 0,
            "duration_s": 0,
            "publish_time": 0,
            "sources": set(),
            "candidate": "",
            "candidate_grade": "",
        })
        for k, v in data.items():
            if k == "sources":
                row["sources"].update(v)
            elif v not in ("", None, 0) or not row.get(k):
                row[k] = v

    # 1) 当前 200 首试听队列
    with open(OUT / "maybe_like_songs.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            sid = int(r["song_id"])
            upsert(sid, {
                "song_name": r["song_name"],
                "artists": r["artists"],
                "album": r.get("album", ""),
                "pop": int(r.get("pop") or 0),
                "duration_s": int(float(r.get("duration_s") or 0)),
                "sources": {"queue"},
                "candidate": r["candidate"],
                "candidate_grade": r.get("grade", ""),
            })

    # 2) 三张高价值歌单
    for pid in ("467973219", "7420860591", "12840165881"):
        tracks = json.load(open(RAW / "playlists" / f"{pid}_tracks.json", encoding="utf-8"))
        for s in tracks:
            names = [a.get("name", "") for a in (s.get("ar") or [])]
            upsert(int(s["id"]), {
                "song_name": s.get("name", ""),
                "artists": "/".join(names),
                "album": (s.get("al") or {}).get("name", ""),
                "pop": int(s.get("pop") or 0),
                "duration_s": int((s.get("dt") or 0) / 1000),
                "publish_time": int(s.get("publishTime") or 0),
                "sources": {pid},
            })

    # 3) 补候选：按艺人名精确/别名匹配
    for row in master.values():
        if row["candidate"]:
            continue
        names = [x.strip() for x in row["artists"].split("/") if x.strip()]
        for n in names:
            cand = ALIASES.get(n, n)
            if cand in candidate_names:
                row["candidate"] = cand
                row["candidate_grade"] = grade_by_candidate.get(cand, "")
                break

    # 4) 计算标签
    title_counts = Counter(norm_title(r["song_name"]) for r in master.values() if r["song_name"])
    rows = []
    for row in master.values():
        names = [x.strip() for x in row["artists"].split("/") if x.strip()]
        vbs = voicebanks_of(names)
        pop = int(row["pop"] or 0)
        cold30 = 1 if 0 < pop <= 30 else 0
        cold15 = 1 if 0 < pop <= 15 else 0
        in_history = 1 if row["song_id"] in history else 0
        in_queue = 1 if "queue" in row["sources"] else 0
        in_library = 1 if row["song_id"] in library else 0
        wrong = 1 if row["song_id"] in {1318033811, 1318033816, 1318033815} else 0
        cover = 1 if COVER_RE.search(row["song_name"] + " " + row["artists"]) else 0
        dup_title = 1 if title_counts[norm_title(row["song_name"])] > 1 else 0

        score = 0
        if vbs:
            score += 5
        if cold30:
            score += 3
        if cold15:
            score += 2
        if not in_history:
            score += 2
        score += {"S": 3, "A": 2, "B": 1}.get(row["candidate_grade"], 0)
        if len(row["sources"]) >= 2:
            score += 1
        if cover:
            score -= 3
        if dup_title:
            score -= 1
        if in_library:
            score -= 1
        if wrong:
            score = -99

        if wrong:
            decision = "drop"
        elif not vbs and in_queue:
            decision = "side"
        elif vbs and cold30 and not in_history and not cover:
            decision = "core"
        else:
            decision = "archive"

        rows.append({
            "song_id": row["song_id"],
            "song_name": row["song_name"],
            "artists": row["artists"],
            "album": row["album"],
            "pop": pop,
            "duration_s": row["duration_s"],
            "publish_time": row["publish_time"],
            "voicebanks": "|".join(vbs),
            "primary_voicebank": vbs[0] if vbs else "",
            "is_voicebank": 1 if vbs else 0,
            "cold30": cold30,
            "cold15": cold15,
            "in_history": in_history,
            "in_queue": in_queue,
            "in_library": in_library,
            "wrong_match": wrong,
            "likely_cover": cover,
            "duplicate_title": dup_title,
            "sources": "|".join(sorted(row["sources"])),
            "source_names": "|".join(SOURCE_NAMES.get(x, x) for x in sorted(row["sources"])),
            "candidate": row["candidate"],
            "candidate_grade": row["candidate_grade"],
            "score": score,
            "decision": decision,
            "core_rank": 0,
            "tier": "",
        })

    # 5) 选 core：A 层 300 首冷门高置信，B 层 200 首探索；洛天依总量不超过 300
    pool_a = [
        r for r in rows
        if r["is_voicebank"] and r["cold30"] and not r["in_history"]
        and not r["likely_cover"] and not r["wrong_match"] and r["decision"] != "side"
    ]
    pool_b = [
        r for r in rows
        if r["is_voicebank"] and not r["in_history"]
        and not r["likely_cover"] and not r["wrong_match"] and r["decision"] != "side"
    ]
    pool_a.sort(key=lambda r: (-r["score"], r["pop"], r["song_id"]))
    pool_b.sort(key=lambda r: (
        1 if r["primary_voicebank"] == "洛天依" else 0,
        -r["score"], r["pop"], r["song_id"],
    ))

    selected = []
    selected_ids = set()
    used = Counter()

    def pick(pool, limit, caps):
        for r in pool:
            if len(selected) >= limit:
                break
            if r["song_id"] in selected_ids:
                continue
            vb = r["primary_voicebank"]
            if used[vb] >= caps.get(vb, caps.get("*", 100)):
                continue
            selected.append(r)
            selected_ids.add(r["song_id"])
            used[vb] += 1

    pick(pool_a, 300, {"洛天依": 180, "*": 60})
    pick(pool_b, 500, {"洛天依": 120, "*": 100})
    if len(selected) < 500:
        pick(pool_b, 500, {"洛天依": 300, "*": 300})

    for r in rows:
        if r["decision"] == "core" and r["song_id"] not in selected_ids:
            r["decision"] = "archive"

    for i, r in enumerate(selected, 1):
        r["decision"] = "core"
        r["core_rank"] = i
        r["tier"] = "A" if i <= 300 else "B"

    # 6) 输出
    fieldnames = list(rows[0].keys())
    with open(OUT / "my_maybe_like_master.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: (r["decision"], r["core_rank"] or 99999, -r["score"])))

    core = sorted(selected, key=lambda r: r["core_rank"])
    side = sorted([r for r in rows if r["decision"] == "side"], key=lambda r: (-r["score"], r["song_id"]))
    drop = sorted([r for r in rows if r["decision"] == "drop"], key=lambda r: r["song_id"])

    def write_csv(name, data):
        with open(OUT / name, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fieldnames)
            w.writeheader()
            w.writerows(data)

    write_csv("my_maybe_like_core.csv", core)
    write_csv("my_maybe_like_side.csv", side)
    write_csv("my_maybe_like_drop.csv", drop)

    def import_lines(data):
        out = []
        for r in data:
            artists = r["artists"].replace("/", "/")
            out.append(f"{r['song_name']} {artists}")
        return "\n".join(out) + "\n"

    (OUT / "my_maybe_like_core_import.txt").write_text(import_lines(core), encoding="utf-8")
    (OUT / "my_maybe_like_side_import.txt").write_text(import_lines(side), encoding="utf-8")

    summary = {
        "generated_at": "2026-12-07",
        "master_total": len(rows),
        "master_unique": len({r["song_id"] for r in rows}),
        "is_voicebank": sum(r["is_voicebank"] for r in rows),
        "cold30": sum(r["cold30"] for r in rows),
        "cold_voicebank": sum(1 for r in rows if r["cold30"] and r["is_voicebank"]),
        "core": len(core),
        "core_tier_A": sum(1 for r in core if r["tier"] == "A"),
        "core_tier_B": sum(1 for r in core if r["tier"] == "B"),
        "side": len(side),
        "drop": len(drop),
        "archive": sum(1 for r in rows if r["decision"] == "archive"),
        "core_voicebank_counts": dict(Counter(r["primary_voicebank"] for r in core)),
        "side_by_candidate": dict(Counter(r["candidate"] for r in side)),
        "sources": dict(Counter(s for r in rows for s in r["sources"].split("|") if s)),
        "overlap_history": sum(1 for r in rows if r["in_history"]),
        "overlap_queue": sum(1 for r in rows if r["in_queue"]),
    }
    json.dump(summary, open(OUT / "my_maybe_like_summary.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
