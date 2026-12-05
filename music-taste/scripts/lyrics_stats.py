#!/usr/bin/env python3
"""Lyric text statistics over the sampled lyric cache.

Inputs
  lyrics_sample/*.lrc      (sampled in copy_lyrics.py)
  lyrics_sample/manifest.json
  rpi-logs/songs.jsonl     (plays per song)
  rpi-logs/song_meta.json  (artists)

Outputs rpi-logs/lyrics_stats.json and prints the tables quoted in the write-up.

Everything is weighted by play count, so "高频词" means "我实际听到最多的词",
not "曲库里出现最多的词".
"""
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

import jieba

ROOT = Path("/home/dsy/Projects/temp/music-taste")
LYR = ROOT / "lyrics_sample"
OUT = ROOT / "rpi-logs"

TIME_RE = re.compile(r"^\[\d{2}:\d{2}(?:[.:]\d{1,3})?\]")
CREDIT_KW = re.compile(
    r"(作词|作曲|编曲|调教|混音|母带|曲绘|出品|监制|策划|和声|吉他|贝斯|录音|制作人|统筹|"
    r"发行|原唱|后期|封面|字幕|协力|演唱|制作|翻译|校对|视频|动画|设计|乐队|乐团|首席|指挥|"
    r"Mixing|Master|Composer|Lyric|Arrang|Producer|Engineer)", re.I)


def is_credit(line):
    """带冒号且含制作人员关键词的行——中英混排的署名行不会以关键词开头。"""
    return bool(CREDIT_KW.search(line)) and bool(re.search(r"[:：]", line))
CJK_RE = re.compile(r"[\u4e00-\u9fff]+")

STOP = set("""的 了 是 我 你 他 她 它 们 在 有 就 都 也 不 很 这 那 会 说 要 上 下 一 个 和 与 还
就 又 再 才 只 被 把 让 给 从 到 对 为 以 于 而 但 却 如果 因为 所以 可以 没有 什么 怎么 这样
那样 我们 你们 他们 自己 时候 一样 一个 已经 还是 就是 只是 可是 然后 现在 知道 觉得 想要 需要
着 过 吧 啊 吗 呢 呀 哦 嗯 之 其 该 每 些 更 最 太 好 像 又 快 慢 来 去 走 到 说 想 看""".split())

IMAGERY = {
    "自然": "月 星 风 雨 雪 云 天空 海 浪 山 河 花 叶 森林 世界 大地 阳光 光 夜 夜晚 星空 宇宙".split(),
    "身体": "手 眼 眼睛 心 心跳 脸 唇 肩 背后 眼泪 泪".split(),
    "时间": "春天 夏天 秋天 冬天 青春 少年 时光 岁月 永远 昨天 明天 回忆 未来 从前".split(),
    "情感": "孤独 寂寞 思念 想念 爱情 喜欢 悲伤 快乐 幸福 疼痛 痛苦 温柔 拥抱 告别 遗忘 记得".split(),
    "声音": "歌声 旋律 音乐 唱歌 旋律 琴 钢琴 吉他 节奏 音符".split(),
}


def norm(name):
    name = (name or "").strip()
    return "洛天依" if "洛天依" in name else ("星尘" if "星尘" in name else
                                             {"初音未来": "初音ミク"}.get(name, name))


def clean_lrc(path):
    out = []
    for line in open(path, encoding="utf-8", errors="replace"):
        line = TIME_RE.sub("", line).strip()
        if not line or is_credit(line):
            continue
        if line.startswith("[") and line.endswith("]"):     # [by:xxx] 之类
            continue
        out.append(line)
    return "\n".join(out)


def tokens(text):
    toks = []
    for seg in CJK_RE.findall(text):
        for w in jieba.cut(seg):
            w = w.strip()
            if len(w) >= 2 and w not in STOP:
                toks.append(w)
    return toks


def main():
    songs = {str(s["song_id"]): s for s in
             (json.loads(l) for l in open(OUT / "songs.jsonl", encoding="utf-8"))
             if s.get("song_id")}
    meta = json.load(open(OUT / "song_meta.json", encoding="utf-8"))
    manifest = json.load(open(LYR / "manifest.json", encoding="utf-8"))

    word_w, word_doc = Counter(), Counter()
    word_play = Counter()
    senti_w, senti_doc = Counter(), Counter()
    imagery = defaultdict(Counter)
    pronoun = Counter()
    per_song = {}
    n_ok = n_empty = 0
    plays_total = 0

    for row in manifest:
        sid = row["song_id"]
        src = LYR / f"{sid}.lrc"
        if not src.exists():
            continue
        text = clean_lrc(src)
        toks = tokens(text)
        if not toks:
            n_empty += 1
            continue
        n_ok += 1
        plays = songs.get(sid, {}).get("plays", 0) or 1
        plays_total += plays
        for w in set(toks):
            word_doc[w] += 1
        for w in toks:
            word_w[w] += plays
            word_play[w] += plays
        for cat, words in IMAGERY.items():
            for w in words:
                imagery[cat][w] += plays * text.count(w)      # 单字词只能用原文计数
        for p in ("我", "你", "他", "她"):
            pronoun[p] += plays * text.count(p)
        artists = {norm(a) for a in (meta.get(sid) or {}).get("artists") or []}
        for w in toks:                      # 洛天依 vs 其他 的用词差异（播放加权）
            key = "洛天依" if "洛天依" in artists else "其他"
            senti_w[key] += plays
            senti_doc[(key, w)] += plays
        per_song[sid] = {"plays": plays, "tokens": len(toks),
                         "chars": sum(len(t) for t in toks)}

    # ---- 用词对比：洛天依 vs 其他（log-odds with informative prior） ----
    def logodds(k, w, alpha=0.5):
        a = senti_doc[(k, w)]
        tot_a = senti_w[k]
        b = word_play[w] - a
        tot_b = max(1, senti_w["洛天依"] + senti_w["其他"] - tot_a)
        la = math.log((a + alpha) / (tot_a - a + alpha))
        lb = math.log((b + alpha) / (tot_b - b + alpha))
        return la - lb

    common = [w for w, c in word_doc.items() if c >= 40]
    tianyi = sorted(common, key=lambda w: -logodds("洛天依", w))[:25]
    others = sorted(common, key=lambda w: logodds("洛天依", w))[:25]

    res = {
        "songs_with_lyrics": n_ok,
        "empty_after_clean": n_empty,
        "plays_covered": plays_total,
        "top_words_by_plays": word_w.most_common(60),
        "top_words_by_docs": word_doc.most_common(40),
        "imagery": {k: v.most_common(12) for k, v in imagery.items()},
        "pronoun_by_plays": dict(pronoun),
        "tianyi_words": tianyi,
        "other_words": others,
    }
    json.dump(res, open(OUT / "lyrics_stats.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    print(f"歌词可用 {n_ok} 首（清洗后为空 {n_empty}），覆盖播放 {plays_total:,}")
    print("\n加权高频词 Top30:", " ".join(f"{w}({c})" for w, c in word_w.most_common(30)))
    print("\n出现最广的词 Top20:", " ".join(f"{w}({c})" for w, c in word_doc.most_common(20)))
    for cat, c in imagery.items():
        print(f"\n[{cat}]", " ".join(f"{w}({n})" for w, n in c.most_common(8)))
    print("\n人称（按播放加权）:", dict(pronoun))
    print("\n洛天依特有:", " ".join(tianyi[:15]))
    print("其他艺人特有:", " ".join(others[:15]))


if __name__ == "__main__":
    main()
