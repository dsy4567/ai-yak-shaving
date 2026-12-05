#!/usr/bin/env python3
"""Who actually made the songs: P主 (producer) attribution.

The `artists` field on NetEase is the *voicebank* (洛天依 / 言和 / 初音ミク), not
the person who wrote the song, so "洛天依占 45%" only says "Chinese VOCALOID".
The producer lives in the credits, which the lyric cache keeps in its header:

    作词 : 袖蓝/阿良良木健
    作曲 : 阿良良木健
    编曲/调教 : PoKeR

So: parse 作曲 (fallback 调教 → 编曲), weight by play count, and build

  * P主 ranking (by plays)
  * 每个 P主 用了哪些虚拟歌手
  * 歌手 × P主 交叉表

Outputs rpi-logs/producers.json.
"""
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
LYR = ROOT / "lyrics_sample"
OUT = ROOT / "rpi-logs"

TIME_RE = re.compile(r"^\[\d{2}:\d{2}(?:[.:]\d{1,3})?\]")
# 作曲 / 编曲 / 调教 等，允许「作曲/编曲：X」这种合写
CREDIT_RE = re.compile(
    r"(作词|作曲|编曲|调教|调校|混音|母带|曲绘|PV|制作人|出品)\s*[:：]\s*(.+)$")
SPLIT_RE = re.compile(r"[/、&＆,，]")
JUNK_RE = re.compile(r"[（(].*?[)）]")

VOICE = ["洛天依", "言和", "乐正绫", "乐正龙牙", "徵羽摩柯", "墨清弦", "星尘",
         "心华", "初音ミク", "镜音铃", "镜音连", "巡音ルカ", "赤羽", "苍穹", "诗岸",
         "海伊", "牧心", "龙牙", "SeeU", "IA"]
# 常见别名/写法差异
ALIAS = {
    "soda纯白": "Soda纯白", "纯白": "Soda纯白", "纯白P": "Soda纯白",
    "ilem": "ilem", "Ilem": "ilem",
    "阿良良木健": "阿良良木健", "delicious": "DELICIOUS", "kide": "Kide",
}


def clean_name(s):
    s = JUNK_RE.sub("", s).strip()
    s = s.replace("純", "纯").replace("樂", "乐")
    s = re.sub(r"\s+", " ", s)
    return s.strip(" 　·-—")


def norm(p):
    p = clean_name(p)
    return ALIAS.get(p, ALIAS.get(p.lower(), p))


def credits(path):
    """Return {field: [names]} from the header of one .lrc."""
    out = defaultdict(list)
    for line in open(path, encoding="utf-8", errors="replace"):
        line = TIME_RE.sub("", line).strip()
        m = CREDIT_RE.search(line)
        if not m:
            continue
        field, names = m.group(1), m.group(2)
        for n in SPLIT_RE.split(names):
            n = norm(n)
            if n and n not in ("无", "未知", "—", "-"):
                out[field].append(n)
    return out


def main():
    songs = {str(s["song_id"]): s for s in
             (json.loads(l) for l in open(OUT / "songs.jsonl", encoding="utf-8"))
             if s.get("song_id")}
    meta = json.load(open(OUT / "song_meta.json", encoding="utf-8"))
    manifest = json.load(open(LYR / "manifest.json", encoding="utf-8"))

    prod_plays, prod_songs = Counter(), defaultdict(set)
    prod_voice = defaultdict(Counter)
    voice_plays = Counter()
    pair = Counter()
    no_credit = 0
    covered_plays = 0
    song_prod = {}

    for row in manifest:
        sid = row["song_id"]
        path = LYR / f"{sid}.lrc"
        if not path.exists():
            continue
        plays = songs.get(sid, {}).get("plays", 0) or 1
        cr = credits(path)
        authors = cr.get("作曲") or cr.get("调教") or cr.get("调校") or cr.get("编曲")
        # 唱歌的虚拟歌手：优先从 artists 里认
        artists = {a for a in (meta.get(sid) or {}).get("artists") or []}
        voices = {v for v in VOICE for a in artists if v in (a or "")}
        if not voices:
            for line in open(path, encoding="utf-8", errors="replace"):
                if "演唱" in line or "唱：" in line:
                    voices |= {v for v in VOICE if v in line}
                    break
        for v in voices:
            voice_plays[v] += plays
        if not authors:
            no_credit += 1
            continue
        covered_plays += plays
        song_prod[sid] = sorted(set(authors))
        for p in set(authors):
            prod_plays[p] += plays
            prod_songs[p].add(sid)
            for v in voices:
                prod_voice[p][v] += plays
                pair[(v, p)] += plays

    ranked = [{"producer": p, "plays": n, "songs": len(prod_songs[p]),
               "voices": dict(prod_voice[p].most_common(4))}
              for p, n in prod_plays.most_common(40)]

    res = {
        "covered_plays": covered_plays,
        "no_credit_songs": no_credit,
        "producers": ranked,
        "voice_plays": dict(voice_plays.most_common()),
        "voice_producer_pairs": [
            {"voice": v, "producer": p, "plays": n}
            for (v, p), n in pair.most_common(30)],
        "producer_gini": gini(list(prod_plays.values())),
    }
    json.dump(res, open(OUT / "producers.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    # 供时间轴分析复用：歌 -> P主
    json.dump(song_prod, open(OUT / "song_producers.json", "w", encoding="utf-8"),
              ensure_ascii=False)

    print(f"有作曲署名的播放 {covered_plays:,}（无署名歌曲 {no_credit}）")
    print(f"P主数 {len(prod_plays)}  Gini {res['producer_gini']:.3f}")
    print(f"{'P主':22}{'播放':>7}{'曲':>4}  主用歌手")
    for r in ranked[:20]:
        vs = " ".join(f"{k}({v})" for k, v in list(r["voices"].items())[:3])
        print(f"{r['producer'][:20]:22}{r['plays']:7}{r['songs']:4}  {vs}")
    print("\n歌手侧播放:", dict(voice_plays.most_common(8)))


def gini(vals):
    vals = sorted(vals)
    n = len(vals)
    s = sum(vals)
    if not n or not s:
        return 0
    cum = sum((i + 1) * v for i, v in enumerate(vals))
    return (2 * cum) / (n * s) - (n + 1) / n


if __name__ == "__main__":
    main()
