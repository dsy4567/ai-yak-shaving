#!/usr/bin/env python3
"""从保存的 osu! 网页中提取内嵌 JSON（data-initial-data / json-* script）。

用法: python3 tools/extract_html.py data/raw/online/html data/raw/online/html_embedded.json

网页里除 API 响应外还有两类服务端下发数据：
- 个人页 <div class="js-react" data-initial-data="...">：用户统计、rank_history、变体 pp；
- 成绩页 <script id="json-raw"> / <script id="json-show">：单局完整成绩（含 pp、星级）。
本脚本只读解析，汇总为一个 JSON，供 07 文档引用。
"""
import html
import json
import re
import sys
from pathlib import Path

INITIAL_RE = re.compile(r'data-initial-data="([^"]*)"')
SCRIPT_RE = re.compile(r'<script[^>]*id="(json-[a-z-]+)"[^>]*>(.*?)</script>', re.S)


def load_json_attr(raw):
    return json.loads(html.unescape(raw))


def profile_of(user):
    st = user.get("statistics") or {}
    return {
        "username": user.get("username"),
        "user_id": user.get("id"),
        "join_date": user.get("join_date"),
        "country": (user.get("country") or {}).get("name"),
        "playmode": user.get("playmode"),
        "playstyle": user.get("playstyle"),
        "kudosu": user.get("kudosu"),
        "follower_count": user.get("follower_count"),
        "rank_highest": user.get("rank_highest"),
        "statistics": {
            k: st.get(k)
            for k in (
                "pp", "global_rank", "global_rank_percent", "country_rank", "level",
                "play_count", "play_time", "hit_accuracy", "ranked_score", "total_score",
                "total_hits", "maximum_combo", "count_300", "count_100", "count_50",
                "count_miss", "grade_counts", "variants",
            )
        },
        "rank_history": (user.get("rank_history") or {}).get("data"),
    }


def score_of(show, raw):
    b = show.get("beatmap") or {}
    bs = show.get("beatmapset") or {}
    return {
        "id": show.get("id"),
        "ruleset_id": show.get("ruleset_id"),
        "mode": b.get("mode"),
        "beatmap_id": show.get("beatmap_id"),
        "beatmapset_id": b.get("beatmapset_id"),
        "artist": bs.get("artist"),
        "title": bs.get("title"),
        "creator": bs.get("creator"),
        "version": b.get("version"),
        "star_rating": b.get("difficulty_rating"),
        "bpm": b.get("bpm"),
        "total_length": b.get("total_length"),
        "pp": show.get("pp"),
        "accuracy": show.get("accuracy"),
        "rank": show.get("rank"),
        "rank_global": show.get("rank_global"),
        "mods": [m.get("acronym") for m in show.get("mods") or []],
        "statistics": show.get("statistics"),
        "max_combo": show.get("max_combo"),
        "total_score": show.get("total_score"),
        "started_at": show.get("started_at"),
        "ended_at": show.get("ended_at"),
        "has_replay": show.get("has_replay"),
        "replay_views": show.get("replay_views"),
        "raw": {k: raw.get(k) for k in ("pp", "legacy_total_score", "unix_updated_at", "build_id")},
    }


def main():
    src = Path(sys.argv[1] if len(sys.argv) > 1 else "data/raw/online/html")
    out = Path(sys.argv[2] if len(sys.argv) > 2 else "data/raw/online/html_embedded.json")

    profiles, scores, pages = {}, [], []
    for path in sorted(src.glob("*.html")):
        text = path.read_text(encoding="utf-8", errors="replace")
        title = re.search(r"<title>(.*?)</title>", text, re.S)
        entry = {"file": path.name, "title": html.unescape(title.group(1)).strip() if title else None}

        m = INITIAL_RE.search(text)
        if m:
            data = load_json_attr(m.group(1))
            user = data.get("user") or {}
            mode = data.get("current_mode")
            if user:
                profiles[mode] = profile_of(user)
                entry["profile_mode"] = mode
        scripts = {sid: body for sid, body in SCRIPT_RE.findall(text)}
        if "json-show" in scripts and "json-raw" in scripts:
            score = score_of(json.loads(scripts["json-show"]), json.loads(scripts["json-raw"]))
            scores.append(score)
            entry["score_id"] = score["id"]
        pages.append(entry)

    result = {"profiles": profiles, "scores": scores, "pages": pages}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print("pages:", len(pages), "profiles:", list(profiles), "scores:", [s["id"] for s in scores])
    for mode, p in profiles.items():
        st = p["statistics"]
        print(f"  {mode}: pp={st['pp']} rank={st['global_rank']} level={st['level']} "
              f"playcount={st['play_count']} rank_history={len(p['rank_history'] or [])}")


if __name__ == "__main__":
    main()
