#!/usr/bin/env python3
"""对补全后的候选 P 主评分、分级，并算出「未听作品」试听清单。"""
import csv
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"
RAW = ROOT / "raw"

VOICE = ["洛天依", "言和", "乐正绫", "乐正龙牙", "徵羽摩柯", "墨清弦", "星尘",
         "心华", "初音ミク", "镜音铃", "镜音连", "巡音ルカ", "赤羽", "苍穹", "诗岸",
         "海伊", "牧心", "龙牙", "SeeU", "IA", "重音テト", "鏡音リン", "鏡音レン",
         "GUMI", "KAITO", "MEIKO", "結月ゆかり", "可不", "星尘infinity", "初音未来"]


def song_fit(w):
    """在没有音频特征的情况下，用元数据粗略判断「像我会点开的歌」。"""
    name = w.get("name") or ""
    album = (w.get("album") or {}).get("name") or ""
    artists = [a.get("name") or "" for a in (w.get("artists") or [])]
    pop = w.get("pop") or 0
    dur = (w.get("duration_ms") or 0) / 1000
    s = 0.0
    if any(v in a for a in artists for v in VOICE):
        s += 3
    if 15 <= pop <= 80:
        s += 2
    elif pop > 90:
        s -= 1
    if re.search(r"(cover|翻自|翻唱|Cover)", name):
        s -= 4
    if re.search(r"(伴奏|纯乐|inst|Instrumental)", name, re.I):
        s -= 3
    if any(k in album for k in ("热门华语", "精选", "合集", "DJ")):
        s -= 3
    if 120 <= dur <= 360:
        s += 1
    return s


def load_known_ids():
    ids = set()
    for line in open(OUT / "songs.jsonl", encoding="utf-8"):
        s = json.loads(line)
        if s.get("song_id"):
            ids.add(int(s["song_id"]))
    for p in RAW.glob("playlist-*.json"):
        try:
            data = json.load(open(p, encoding="utf-8"))
        except Exception:
            continue
        for s in data.get("songs", []):
            ids.add(int(s["id"]))
    return ids


def months_between(first, last):
    if not first or not last:
        return 0
    y1, m1 = int(first[:4]), int(first[5:7])
    y2, m2 = int(last[:4]), int(last[5:7])
    return max(1, (y2 - y1) * 12 + (m2 - m1) + 1)


def main():
    enriched = json.load(open(OUT / "follow_enriched.json", encoding="utf-8"))["items"]
    raw = {c["name"]: c for c in json.load(open(OUT / "follow_candidates_raw.json", encoding="utf-8"))["candidates"]}
    known = load_known_ids()

    scored = []
    for it in enriched:
        if it.get("already_followed") or it.get("duplicate_of") or not it.get("match"):
            continue
        c = raw.get(it["name"], it)
        works = it.get("works") or []
        new = [w for w in works if w["id"] not in known]
        voices = c.get("voices") or {}
        virtual = sum(voices.values()) > 0
        plays = c["plays"]
        songs = c["songs"]
        if not plays:
            continue
        completion = min(1.0, c["finished"] / plays)
        skip_rate = min(1.0, c["skips"] / plays)
        liked_ratio = c["liked_songs"] / max(1, songs)
        span = months_between(c.get("first"), c.get("last"))
        roles = c.get("roles") or []

        score = (
            min(30.0, plays / 50.0)
            + min(15.0, float(songs))
            + 20.0 * min(1.0, completion / 0.35)
            + 15.0 * min(1.0, liked_ratio / 0.25)
            + 10.0 * min(1.0, span / 18.0)
            + 10.0 * max(0.0, 1.0 - skip_rate / 0.6)
        )
        if "作曲" in roles:
            score += 5
        if "编曲" in roles:
            score += 2
        if songs == 1:
            score -= 15
        elif songs == 2:
            score -= 7
        # 有更多未听作品，才有「补听」价值
        score += min(5.0, len(new) / 20.0)
        score = max(0.0, min(100.0, score))

        if score >= 65 and songs >= 3 and len(new) >= 3:
            grade = "S"
        elif score >= 45 and len(new) >= 1:
            grade = "A"
        elif score >= 25:
            grade = "B"
        else:
            grade = "C"

        new_top = sorted(new, key=lambda w: (-song_fit(w), -(w.get("pop") or 0)))[:10]
        scored.append({
            "name": it["name"],
            "artist_id": it["match"]["id"],
            "artist_name": it["match"]["name"],
            "match_confidence": it["match"].get("confidence"),
            "virtual": virtual,
            "voices": voices,
            "roles": [r for r in roles if r != "核心创作"],
            "plays": plays,
            "songs": songs,
            "finished": c["finished"],
            "skips": c["skips"],
            "liked_songs": c["liked_songs"],
            "completion_rate": round(completion, 3),
            "skip_rate": round(skip_rate, 3),
            "liked_ratio": round(liked_ratio, 3),
            "span_months": span,
            "first": c.get("first"),
            "last": c.get("last"),
            "works_total": len(works),
            "new_songs": len(new),
            "album_size": (it.get("detail") or {}).get("albumSize"),
            "music_size": (it.get("detail") or {}).get("musicSize"),
            "brief": ((it.get("detail") or {}).get("briefDesc") or "").replace("\n", " ")[:200],
            "score": round(score, 1),
            "grade": grade,
            "new_top": new_top,
            "top_songs": c.get("top_songs", [])[:5],
        })

    scored.sort(key=lambda x: (-x["score"], -x["plays"]))
    for i, x in enumerate(scored, 1):
        x["rank"] = i
    json.dump(scored, open(OUT / "follow_candidates_scored.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    # 候选人 CSV
    with open(OUT / "follow_candidates.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["排名", "分级", "分数", "署名", "艺人名", "艺人ID", "虚拟歌手相关",
                    "播放", "曲目", "完播率", "跳过率", "收藏曲", "跨度(月)", "未听作品",
                    "主要声库", "角色", "代表作", "链接"])
        for x in scored:
            w.writerow([
                x["rank"], x["grade"], x["score"], x["name"], x["artist_name"], x["artist_id"],
                "是" if x["virtual"] else "否", x["plays"], x["songs"],
                f"{x['completion_rate']*100:.0f}%", f"{x['skip_rate']*100:.0f}%",
                x["liked_songs"], x["span_months"], x["new_songs"],
                "/".join(list(x["voices"])[:3]),
                "/".join(x["roles"]),
                (x["top_songs"][0]["name"] if x["top_songs"] else ""),
                f"https://music.163.com/#/artist?id={x['artist_id']}",
            ])

    # 试听队列：S 取 6 首、A 取 3 首、B 取 1 首；按候选分数排序，去重
    per_grade = {"S": 6, "A": 3, "B": 1}
    seen = set()
    rows = []
    for x in scored:
        if x["grade"] not in per_grade:
            continue
        for w in x["new_top"][:per_grade[x["grade"]]]:
            if len(rows) >= 200:
                break
            if w["id"] in seen:
                continue
            seen.add(w["id"])
            rows.append({
                "candidate": x["name"],
                "artist_id": x["artist_id"],
                "virtual": "是" if x["virtual"] else "否",
                "grade": x["grade"],
                "score": x["score"],
                "song_id": w["id"],
                "song_name": w["name"],
                "artists": "/".join(a["name"] for a in w.get("artists", [])),
                "album": (w.get("album") or {}).get("name", ""),
                "pop": w.get("pop"),
                "duration_s": round((w.get("duration_ms") or 0) / 1000),
                "url": f"https://music.163.com/#/song?id={w['id']}",
            })
    with open(OUT / "maybe_like_songs.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    with open(OUT / "maybe_like_songs.txt", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(f"{r['song_id']}\t{r['song_name']}\t{r['artists']}\n")
    with open(OUT / "maybe_like_songs_ids.txt", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(f"{r['song_id']}\n")

    print(f"参与评分 {len(scored)}，S {sum(1 for x in scored if x['grade']=='S')}，"
          f"A {sum(1 for x in scored if x['grade']=='A')}，"
          f"B {sum(1 for x in scored if x['grade']=='B')}，"
          f"C {sum(1 for x in scored if x['grade']=='C')}；"
          f"其中虚拟歌手相关 {sum(1 for x in scored if x['virtual'])}，真人/其他 {sum(1 for x in scored if not x['virtual'])}")
    print(f"试听队列 {len(rows)} 首")
    for x in scored[:25]:
        print(f"{x['grade']} {x['score']:5.1f} {x['name'][:18]:20} 播{x['plays']:5} "
              f"曲{x['songs']:3} 完{x['completion_rate']*100:3.0f}% "
              f"藏{x['liked_songs']:2} 未听{x['new_songs']:3} "
              f"{'虚拟' if x['virtual'] else '真人'} {'/'.join(x['roles'])}")


if __name__ == "__main__":
    main()
