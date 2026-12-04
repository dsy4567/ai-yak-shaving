#!/usr/bin/env python3
"""阿良良木健（artist 964311）歌词 + 热评文本统计
输出 data/text-stats.json，并打印词频、主题词、人称、逐首、高赞评论。
"""
import json
import re
from collections import Counter
from pathlib import Path

import jieba

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

T2S = str.maketrans({
    "給": "给", "宮": "宫", "裡": "里", "裏": "里", "說": "说", "們": "们", "這": "这",
    "個": "个", "麼": "么", "還": "还", "沒": "没", "對": "对", "時": "时", "間": "间",
    "過": "过", "來": "来", "會": "会", "現": "现", "實": "实", "開": "开", "關": "关",
    "後": "后", "為": "为", "與": "与", "樣": "样", "愛": "爱", "讓": "让", "誰": "谁",
    "從": "从", "覺": "觉", "無": "无", "燈": "灯", "陽": "阳", "陰": "阴", "聲": "声",
    "淚": "泪", "夢": "梦", "願": "愿", "記": "记", "聽": "听", "點": "点", "頭": "头",
    "東": "东", "風": "风", "雲": "云", "葉": "叶", "華": "华", "螢": "萤", "舊": "旧",
    "終": "终", "內": "内", "處": "处", "線": "线", "號": "号", "張": "张", "邊": "边",
})

STOP = set("""
的 了 是 我 你 他 她 它 们 在 有 就 不 也 都 而 与 和 又 还 被 把 让 给 对 从 到 为 以
一 二 三 四 五 六 七 八 九 十 个 只 些 这 那 么 吗 呢 吧 啊 呀 哦 嗯 很 太 最 更 再 却
会 能 要 想 说 做 去 来 上 下 里 中 外 前 后 时 候 地 得 着 过 之 其 于 如 若 则 因 所
自己 一切 一样 一个 什么 怎么 因为 所以 如果 还是 就是 没有 不是 我们 你们 他们
更加 已经 这样 那样 知道 觉得 不要 可以 这个 那个 现在 可是 但是 只是 于是 然后
""".split())

# 围绕「恋爱理论 / 奇爱人生 / 异托邦」三套概念的关键词
THEMES = {
    "爱/恋爱": ["爱", "恋爱", "喜欢", "心动", "告白", "恋人", "亲吻", "吻", "拥抱", "牵手", "想你"],
    "病/创伤": ["病", "症", "痛", "疼", "伤口", "血", "撕裂", "碎", "崩坏", "腐烂", "毒", "疤"],
    "死亡/终结": ["死", "杀", "亡", "终结", "尽头", "最后", "告别", "葬礼", "遗", "消失", "埋葬", "末日"],
    "永生/循环": ["永远", "永恒", "永生", "不死", "轮回", "重来", "再生", "重复", "循环", "倒带", "昨天"],
    "世界/宇宙": ["世界", "宇宙", "星球", "地球", "银河", "天空", "星", "神", "神样", "人间"],
    "身体/器官": ["眼", "眼睛", "心", "脑", "左脑", "右脑", "手", "身体", "脐", "骨", "皮肤", "呼吸"],
    "光/暗": ["光", "暗", "黑", "白", "夜", "昼", "黎明", "黄昏", "日", "月", "影", "灯"],
    "数字/几何": ["一", "二", "三", "零", "百分", "分之", "等于", "约等", "半", "双", "三角", "倍"],
    "媒介/舞台": ["歌", "唱", "舞", "舞台", "唱片", "电影", "屏幕", "镜头", "录音", "演出", "观众"],
    "时间": ["时间", "秒", "分", "年", "岁", "青春", "少年", "昨天", "明天", "回忆", "曾经"],
}
PRONOUNS = ["我", "你", "他", "她", "我们", "你们", "自己"]


def main():
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    for w in ["阿良良木健", "洛天依", "乐正绫", "乐正龙牙", "徵羽摩柯", "墨清弦", "言和",
              "心华", "星尘", "异托邦", "恋爱理论", "奇爱人生", "绝体绝命", "Love Elegia"]:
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
            "index": s["index"], "name": s["name"], "sampleSet": s.get("sampleSet"),
            "album": s.get("album"),
            "lines": len(lines), "chars": len(re.sub(r"\s", "", text)),
            "topWords": [w for w, _ in Counter(words).most_common(8)],
        })
        for c in s.get("hotComments", []):
            comments.append({"song": s["name"], "liked": c.get("liked"), "text": c.get("content")})

    comments.sort(key=lambda x: -(x["liked"] or 0))
    out = {
        "songCount": len(songs),
        "topWords": all_words.most_common(60),
        "themes": theme_hits.most_common(),
        "pronouns": pron.most_common(),
        "perSong": per_song,
        "topComments": comments[:30],
    }
    (DATA / "text-stats.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")

    print("== 词频 top60 ==")
    print(" ".join("%s:%d" % (w, c) for w, c in out["topWords"]))
    print("\n== 主题词命中 ==")
    for t, c in out["themes"]:
        print("%s: %d" % (t, c))
    print("\n== 人称 ==")
    print(dict(out["pronouns"]))
    print("\n== 逐首 ==")
    for p in per_song:
        print("%2d %-24s 行%3d 字%4d | %s" % (p["index"], p["name"][:24], p["lines"],
                                             p["chars"], "/".join(p["topWords"])))
    print("\n== 高赞评论 top12 ==")
    for c in comments[:12]:
        print("[%s %s] %s" % (c["song"], c["liked"], (c["text"] or "")[:90].replace("\n", " ")))


if __name__ == "__main__":
    main()
