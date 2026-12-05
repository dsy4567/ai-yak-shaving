#!/usr/bin/env python3
"""临时挖掘脚本：用用户提供的关键词在 元数据+副标题 里找命中歌曲，决定规则归属。"""
import json
from pathlib import Path

OUT = Path("/home/dsy/Projects/temp/music-taste/rpi-logs")
meta = json.load(open(OUT / "song_meta.json", encoding="utf-8"))
songs = [json.loads(l) for l in open(OUT / "songs.jsonl", encoding="utf-8")]
subs = json.load(open(OUT / "song_subtitle.json", encoding="utf-8"))

plays = {}
for s in songs:
    plays[s["song_id"]] = s["plays"]

KEYWORDS = ["周深", "黄龄", "水瀬いのり", "米津玄師", "苏逸_Suyi", "异环", "流浪地球",
            "周年庆主题歌", "纳塔", "罗小黑", "藿藿", "非官方", "打上花火", "唱见",
            "配音", "神女劈观", "星铁", "崩铁", "osu world cup", "一梦千宵",
            "大黑塔", "非人哉", "かぐや姫", "冠世一战"]

for kw in KEYWORDS:
    hits = []
    for sid, m in meta.items():
        artists = ",".join(a for a in (m.get("artists") or []) if a)
        sub = " | ".join(subs.get(str(sid), []))
        hay = f"{m.get('album') or ''}|{m.get('name') or ''}|{artists}|{sub}"
        if kw.lower() in hay.lower():
            hits.append((plays.get(int(sid), 0), m.get("album"), m.get("name"), artists, sub))
    hits.sort(reverse=True)
    total = sum(h[0] for h in hits)
    print(f"\n### 「{kw}」 命中 {len(hits)} 首 / {total} 次播放")
    for p, alb, name, art, sub in hits[:12]:
        print(f"  {p:5d}次  [{alb}] {name} — {art}" + (f"  (副标题:{sub})" if sub else ""))
    if len(hits) > 12:
        print(f"  ...还有 {len(hits)-12} 首")
