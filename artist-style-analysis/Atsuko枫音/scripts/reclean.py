#!/usr/bin/env python3
"""从 lyricsRawLrc 重新清洗歌词（剔除制作名单行），回写 data/songs.json
用法：python reclean.py
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
CREDIT_KEYS = "作词|作曲|作编曲|编曲|制作人|出品|发行|监制|混音|母带|录音|吉他|贝斯|和声|键盘|鼓|弦乐|OP|SP|词|曲|录音室|统筹|企划|封面|文案|策划|调教|调校|曲绘|绘图|绘|映像|视|PV|演唱|协力|英译|音乐|画师"
CREDIT = re.compile(rf"^\s*({CREDIT_KEYS})\s*[:：/·]")
TS = re.compile(r"^(\[[^\]]*\])+")


def clean(raw: str) -> str:
    out = []
    for line in raw.splitlines():
        text = TS.sub("", line).strip()
        if not text:
            continue
        if CREDIT.match(text):
            continue
        if re.fullmatch(r"纯音乐[，,]?\s*请欣赏", text):
            continue
        out.append(text)
    return "\n".join(out)


def main():
    p = DATA / "songs.json"
    d = json.loads(p.read_text("utf8"))
    for s in d["songs"]:
        s["lyrics"] = clean(s.get("lyricsRawLrc") or "")
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2), "utf8")
    print("recleaned", len(d["songs"]))


if __name__ == "__main__":
    main()
