#!/usr/bin/env python3
"""把 raw/official/month-YYYY-MM.json 压成便于写总结的摘要，输出 rpi-logs/official_h2.json。"""
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "rpi-logs" / "official_h2.json"


def block(data, key):
    return data.get(key) or {}


def pct_list(block_, key="sections"):
    out = []
    for s in block_.get(key) or []:
        if s.get("percent") is not None:
            out.append((s.get("genreName") or s.get("language") or s.get("name"), s.get("percent")))
        elif s.get("age"):
            out.append((s.get("age"), s.get("playSongNum")))
    return out


def summarize(path):
    data = json.load(open(path))["data"]
    lt = block(data, "listenTimeBlock")
    dist = block(data, "listenTimeDistributionBlock")
    top = block(data, "topSongBlock")
    artist = block(data, "topArtistBlock")
    return {
        "minutes": lt.get("playDuration"),
        "days": dist.get("listenDays"),
        "songs": block(data, "wallpaperBlock").get("songCount"),
        "periods": {x["period"]: x["duration"] for x in lt.get("circleTimePeriodDurations") or []},
        "top_song": top.get("songName"),
        "top_song_count": top.get("playCount"),
        "top_song_extra": [(x.get("songName"), x.get("text")) for x in top.get("sections") or []],
        "top_artist": artist.get("artistName"),
        "top_artist_plays": artist.get("playCount"),
        "top_artist_items": [(x.get("field"), x.get("mainText"), x.get("subText")) for x in artist.get("items") or []],
        "genre": pct_list(block(data, "topStyleBlock")),
        "genre_main": block(data, "topStyleBlock").get("genreName"),
        "genre_sub": block(data, "topStyleBlock").get("secondGenreName"),
        "language": pct_list(block(data, "topLanguageBlock")),
        "age": pct_list(block(data, "topAgeBlock")),
        "daily": [(x["period"], x["duration"]) for x in dist.get("durationDetails") or []],
        "sections": [(x.get("field"), x.get("valueA"), x.get("textB")) for x in lt.get("sections") or []],
    }


out = {}
for p in sorted((ROOT / "raw" / "official").glob("month-2026-*.json")):
    key = p.stem.replace("month-", "")
    data = json.load(open(p)).get("data") or {}
    if not data:
        continue
    out[key] = summarize(p)

OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))

for k, v in out.items():
    print(f"\n== {k}: {v['minutes']}分 / {v['days']}天 / {v['songs']}首 / top《{v['top_song']}》{v['top_song_count']}次")
    print("  时段", v["periods"])
    print("  作者", v["top_artist"], v["top_artist_plays"], v["top_artist_items"][:2])
    print("  曲风", v["genre"], "| 语种", v["language"], "| 年代", v["age"])
    print("  Top", v["top_song_extra"])
