#!/usr/bin/env python3
"""鸟爷ToriSama 歌词 + 热评文本统计 → data/text-stats.json"""
import json
import re
from collections import Counter
from pathlib import Path

import jieba

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

STOP = set("""
的 了 是 我 你 他 她 它 们 在 有 就 不 也 都 而 与 和 又 还 被 把 让 给 对 从 到 为 以
一 二 三 四 五 六 七 八 九 十 个 只 些 这 那 么 吗 呢 吧 啊 呀 哦 嗯 很 太 最 更 再 却
会 能 要 想 说 做 去 来 上 下 里 中 外 前 后 时 候 地 得 着 过 之 其 于 如 若 则 因 所
自己 一切 一样 一个 什么 怎么 因为 所以 如果 还是 就是 没有 不是 我们 你们 他们
""".split())

THEMES = {
    "时间/重来": ["时间", "从前", "过去的", "倒退", "回到", "再来一遍", "重来", "曾经", "回忆",
                "从前", "片断", "片段", "时间线", "季节", "永远"],
    "亲情/亏欠": ["生命", "爱", "白发", "苍老", "小孩", "港湾", "感谢", "一半", "辛酸", "遗憾"],
    "身体/傀儡": ["身体", "傀儡", "灵魂", "血", "心脏", "躯壳", "枷锁", "温度", "痛", "脸"],
    "欲望/诱惑": ["欲望", "血", "肉", "契约", "驯养", "骄傲", "本能", "天堂", "甜", "诱惑"],
    "幻想/东方": ["传说", "龙王", "月", "幻想乡", "星宿", "美酒", "举杯", "千载", "魑魅魍魉"],
    "夜/光": ["夜", "月", "光", "灯", "黑暗", "深渊", "梦", "星空", "闪烁"],
    "爱/别离": ["爱", "拥抱", "告别", "眼泪", "寂寞", "思念", "恋人", "亲吻", "微笑"],
}
PRONOUNS = ["我", "你", "他", "她", "我们", "你们", "自己"]


def main():
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    for w in ["洛天依", "鸟爷", "ToriSama", "魔女", "龙隐", "龙皇社", "Nanako", "幻想乡",
              "平行世界", "时间线", "告别诗"]:
        jieba.add_word(w)

    all_words = Counter()
    per_song, theme_hits, pron = [], Counter(), Counter()
    comments = []

    for s in songs:
        if s["type"] != "original":
            continue
        text = s.get("lyrics") or ""
        lines = [l for l in text.split("\n") if l.strip()]
        words = [w.strip() for w in jieba.lcut(text)
                 if len(w.strip()) > 1 and w.strip() not in STOP
                 and re.search(r"[\u4e00-\u9fff]", w)]
        all_words.update(words)
        for t, kws in THEMES.items():
            for k in kws:
                theme_hits[t] += text.count(k)
        for p in PRONOUNS:
            pron[p] += text.count(p)
        kana = len(re.findall(r"[\u3040-\u30ff]", text))
        per_song.append({
            "index": s["index"], "name": s["name"], "id": s["id"],
            "lines": len(lines), "chars": len(re.sub(r"\s", "", text)),
            "kanaChars": kana,
            "kanaRatio": round(kana / max(1, len(re.sub(r"\s", "", text))), 3),
            "topWords": [w for w, _ in Counter(words).most_common(10)],
        })
        for c in s.get("hotComments", []):
            comments.append({"song": s["name"], "liked": c.get("liked"), "text": c.get("content")})

    comments.sort(key=lambda x: -(x["liked"] or 0))
    out = {
        "songCount": len(per_song),
        "topWords": all_words.most_common(60),
        "themes": theme_hits.most_common(),
        "pronouns": pron.most_common(),
        "perSong": per_song,
        "topComments": comments[:30],
    }
    (DATA / "text-stats.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")

    print("== 词频 top60 ==")
    print(" ".join(f"{w}:{c}" for w, c in out["topWords"]))
    print("\n== 主题词命中 ==")
    for t, c in out["themes"]:
        print(f"{t}: {c}")
    print("\n== 人称 ==", dict(out["pronouns"]))
    print("\n== 逐首 ==")
    for p in per_song:
        print(f"{p['index']:>2} {p['name']} | 行 {p['lines']} 字 {p['chars']} 假名 {p['kanaRatio']} | {'/'.join(p['topWords'])}")
    print("\n== 高赞评论 top15 ==")
    for c in comments[:15]:
        print(f"[{c['song']} {c['liked']}] {(c['text'] or '')[:80]}")


if __name__ == "__main__":
    main()
