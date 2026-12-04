#!/usr/bin/env python3
"""Soda纯白 top20 歌词 + 热评文本统计
输出 data/text-stats.json，并在终端打印词频、主题词、人称、热评摘录。
"""
import json
import re
from collections import Counter
from pathlib import Path

import jieba

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# 少量繁→简映射（部分歌词为繁体）
T2S = str.maketrans({
    "給": "给", "宮": "宫", "裡": "里", "裏": "里", "說": "说", "們": "们", "這": "这",
    "個": "个", "麼": "么", "還": "还", "沒": "没", "對": "对", "時": "时", "間": "间",
    "過": "过", "來": "来", "會": "会", "現": "现", "實": "实", "開": "开", "關": "关",
    "後": "后", "為": "为", "與": "与", "樣": "样", "愛": "爱", "讓": "让", "誰": "谁",
    "從": "从", "覺": "觉", "無": "无", "燈": "灯", "陽": "阳", "陰": "阴", "聲": "声",
    "淚": "泪", "夢": "梦", "願": "愿", "記": "记", "聽": "听", "點": "点", "頭": "头",
    "東": "东", "風": "风", "雲": "云", "葉": "叶", "華": "华", "螢": "萤", "舊": "旧",
})

STOP = set("""
的 了 是 我 你 他 她 它 们 在 有 就 不 也 都 而 与 和 又 还 被 把 让 给 对 从 到 为 以
一 二 三 四 五 六 七 八 九 十 个 只 些 这 那 么 吗 呢 吧 啊 呀 哦 嗯 很 太 最 更 再 却
会 能 要 想 说 做 去 来 上 下 里 中 外 前 后 时 候 地 得 着 过 之 其 于 如 若 则 因 所
着 自己 一切 一样 一个 什么 怎么 因为 所以 如果 还是 就是 没有 不是 我们 你们 他们
""".split())

THEMES = {
    "夏天/季节": ["夏", "夏天", "盛夏", "蝉", "蝉鸣", "暑", "凉", "秋", "冬", "雪", "春", "季"],
    "水/海/雨": ["海", "雨", "水", "潮", "浪", "河", "溪", "江", "泪", "湿", "溺", "蓝色", "蔚蓝"],
    "夜晚/时间": ["夜", "夜晚", "黑", "星", "月", "晨", "黄昏", "时间", "永远", "昨天", "明天", "回忆"],
    "身体/痛感": ["身体", "眼", "手", "心", "血", "伤口", "疼", "痛", "呼吸", "体温", "拥抱"],
    "死亡/消失": ["死", "消失", "离开", "告别", "遗忘", "埋葬", "结束", "终点", "虚无", "消失"],
    "媒介/信号": ["照片", "电话", "信", "屏幕", "信号", "电影", "磁带", "收音机", "唱片", "电波"],
    "房间/空间": ["房间", "窗", "门", "街", "城市", "天台", "车站", "床", "墙", "角落"],
    "古风意象": ["长安", "红尘", "剑", "千山", "江南", "白衣", "酒", "故人", "人间", "浮生", "春秋", "明月"],
}
PRONOUNS = ["我", "你", "他", "她", "我们", "你们", "自己"]


def main():
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    jieba.load_userdict  # noqa
    for w in ["Soda纯白", "洛天依", "乐正绫", "心华", "星尘", "言和", "雅音宫羽", "中华少女"]:
        jieba.add_word(w)

    all_words = Counter()
    per_song = []
    theme_hits = Counter()
    pron = Counter()
    comments = []

    for s in songs:
        text = (s.get("lyrics") or "").translate(T2S)
        lines = [l for l in text.split("\n") if l.strip()]
        words = [w.strip() for w in jieba.lcut(text) if len(w.strip()) > 1 and w.strip() not in STOP]
        words = [w for w in words if re.search(r"[\u4e00-\u9fff]", w)]
        all_words.update(words)
        for t, kws in THEMES.items():
            for k in kws:
                c = text.count(k)
                if c:
                    theme_hits[t] += c
        for p in PRONOUNS:
            pron[p] += text.count(p)
        per_song.append({
            "index": s["index"], "name": s["name"], "artistIds": s["id"],
            "lines": len(lines), "chars": len(re.sub(r"\s", "", text)),
            "topWords": [w for w, _ in Counter(words).most_common(8)],
        })
        for c in s.get("hotComments", []):
            comments.append({"song": s["name"], "liked": c.get("liked"), "text": c.get("content")})

    comments.sort(key=lambda x: -(x["liked"] or 0))
    out = {
        "songCount": len(songs),
        "topWords": all_words.most_common(50),
        "themes": theme_hits.most_common(),
        "pronouns": pron.most_common(),
        "perSong": per_song,
        "topComments": comments[:25],
    }
    (DATA / "text-stats.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")

    print("== 词频 top50 ==")
    print(" ".join(f"{w}:{c}" for w, c in out["topWords"]))
    print("\n== 主题词命中 ==")
    for t, c in out["themes"]:
        print(f"{t}: {c}")
    print("\n== 人称 ==")
    print(dict(out["pronouns"]))
    print("\n== 逐首 ==")
    for p in per_song:
        print(f"{p['index']:>2} {p['name']} | 行 {p['lines']} 字 {p['chars']} | {'/'.join(p['topWords'])}")
    print("\n== 高赞评论 top10 ==")
    for c in comments[:10]:
        print(f"[{c['song']} {c['liked']}] {c['text'][:80]}")


if __name__ == "__main__":
    main()
