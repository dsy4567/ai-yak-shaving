#!/usr/bin/env python3
"""把 2026听歌总结 补抓的歌词回填进每日抓取体系（一次性，2026-12-22）。

来源：
- 2026听歌总结/data/lyrics/extra_lyrics.json（Node fetch_lyrics.js 产出，JSON 数组）
- 2026听歌总结/data/lyrics/pilot_lyrics.jsonl（JSONL，字段 song_id/lrc/err）

行为与 job_lyrics 对齐：
- 可用歌词 → raw/lyrics-cache/<id>.lrc + lyrics-credits.jsonl 追加记录
- nolyric/uncollected → lyrics-missing.jsonl（reason=no_lyric，365 天重试）
- 占位词/无时间轴/空正文/请求失败 → lyrics-missing.jsonl（按各自重试期）
- 已有缓存文件的跳过；回填成功的 song_id 从 lyrics-missing.jsonl 移除

元数据（name/artists）取自 meta.sqlite3，查不到则留空。
跑完后用 `daily_collect.py --jobs credits-ingest` 刷新 lyrics_credits 表。
"""
import json
import pathlib
import sqlite3
import sys

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import daily_collect as dc

DAY = "2026-12-22"
EXTRA = pathlib.Path(
    "/home/dsy/Projects/temp/2026听歌总结/data/lyrics/extra_lyrics.json"
)
PILOT = pathlib.Path(
    "/home/dsy/Projects/temp/2026听歌总结/data/lyrics/pilot_lyrics.jsonl"
)


def load_meta() -> dict:
    conn = sqlite3.connect(dc.meta_db.DB_PATH)
    try:
        rows = conn.execute(
            "SELECT s.id, s.name,"
            " (SELECT json_group_array(a.name) FROM song_artists sa"
            "  JOIN artists a ON a.id = sa.artist_id"
            "  WHERE sa.song_id = s.id ORDER BY sa.position)"
            " FROM songs s"
        ).fetchall()
    finally:
        conn.close()
    return {sid: (name or "", __import__("json").loads(arts or "[]")) for sid, name, arts in rows}


def main() -> None:
    meta = load_meta()
    items = []
    if EXTRA.exists():
        for it in json.loads(EXTRA.read_text()):
            it = dict(it)
            it["_src"] = "extra"
            items.append(it)
    if PILOT.exists():
        for line in PILOT.read_text().splitlines():
            if not line.strip():
                continue
            d = json.loads(line)
            items.append(
                {
                    "id": d.get("song_id"),
                    "ok": not d.get("err"),
                    "lrc": d.get("lrc") or "",
                    "nolyric": False,
                    "uncollected": False,
                    "error": d.get("err"),
                    "_src": "pilot",
                }
            )

    counts = {"cached_skip": 0, "written": 0, "no_lyric": 0, "placeholder": 0,
              "no_timeline": 0, "empty": 0, "error": 0}
    resolved = set()
    retry_days = {
        "no_lyric": dc.LYRICS_RETRY_NO_LYRIC,
        "placeholder": dc.LYRICS_RETRY_PLACEHOLDER,
        "no_timeline": dc.LYRICS_RETRY_PLACEHOLDER,
        "empty": dc.LYRICS_RETRY_EMPTY,
        "error": dc.LYRICS_RETRY_ERROR,
    }

    for it in items:
        try:
            song_id = int(it.get("id"))
        except (TypeError, ValueError):
            continue
        if (dc.LYRICS_CACHE / f"{song_id}.lrc").exists():
            counts["cached_skip"] += 1
            continue
        lrc = it.get("lrc") or ""
        name, artists = meta.get(song_id, ("", []))
        base = {
            "song_id": song_id,
            "name": name,
            "artists": artists,
            "sources": [],
            "date": DAY,
            "backfill_from": it["_src"],
        }
        reason = None
        if not it.get("ok"):
            reason = ("error", str(it.get("error") or "unknown"))
        elif it.get("nolyric") or it.get("uncollected"):
            reason = ("no_lyric", "nolyric" if it.get("nolyric") else "uncollected")
        else:
            issue = dc.lyrics_issue(lrc)
            if issue:
                reason = issue
        if reason:
            key, detail = reason
            counts[key] += 1
            dc.append_jsonl(
                dc.LYRICS_MISSING,
                {
                    **base,
                    "reason": key,
                    "detail": detail,
                    "lrc_chars": len(lrc),
                    "retry_after": dc.shift_date(DAY, retry_days[key]),
                },
            )
            continue
        dc.write_text_atomic(dc.LYRICS_CACHE / f"{song_id}.lrc", lrc)
        header, credits, unmatched = dc.parse_credits(lrc)
        dc.append_jsonl(
            dc.DAILY / "lyrics-credits.jsonl",
            {
                **base,
                "fetched_at": dc.datetime.datetime.now(dc.TZ).isoformat(timespec="seconds"),
                "has_lyric": True,
                "has_credit": bool(credits),
                "lrc_chars": len(lrc),
                "credits": credits,
                "unmatched_keys": unmatched,
                "raw_header": header,
            },
        )
        resolved.add(song_id)
        counts["written"] += 1

    if resolved:
        dc.drop_lyrics_missing(resolved)
    print(json.dumps(counts, ensure_ascii=False))


if __name__ == "__main__":
    main()
