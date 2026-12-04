#!/usr/bin/env python3
"""闹闹丶 top20 歌词与热评文本分析：词频、人称、主题关键词、热评摘录
输出 data/text-analysis.json
"""
import json
import re
from collections import Counter
from pathlib import Path

import jieba

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

STOP = set("""的 了 是 我 你 他 她 它 们 在 有 和 就 也 都 又 还 不 没 很 太 这 那 一 个 上 下 里 中
不要 一个 什么 怎么 这样 那样 自己 我们 你们 他们 时候 已经 可以 因为 所以 但是 如果 只是 就是
还是 就是 一样 一样 不会 不能 没有 知道 觉得 真的 那么 这么 多少 这里 那里 现在 一样 一起
会 要 想 说 看 听 走 来 去 过 着 得 地 么 吗 呢 吧 啊 呀 哦 嗯 哈 嘿 呜 啦 嘛 哇 哎 诶
一 二 三 四 五 六 七 八 九 十 千 万 百""".split())

CUSTOM = ["闹闹丶", "洛天依", "乐正绫", "兰音", "鬼面P", "薛钦", "世界梦游", "虚拟歌手", "bilibili"]

THEMES = {
    "夜晚/星空": ["夜", "星", "月", "灯", "黑", "暗", "梦", "银河", "流星", "霓虹", "黄昏", "凌晨", "失眠"],
    "时间/季节": ["年", "月", "春", "夏", "秋", "冬", "雪", "风", "时", "季节", "昨天", "明天", "永远", "旧", "曾经"],
    "告别/死亡": ["再见", "告别", "离开", "死", "消失", "尽头", "葬礼", "遗", "献诗", "最后", "失", "辞", "埋"],
    "自我/存在": ["我", "自己", "存在", "活着", "值得", "平凡", "孤独", "渺小", "人间", "世界", "灵魂", "身体"],
    "媒介/信号": ["电话", "热线", "信", "照片", "屏幕", "信号", "电台", "电台", "歌", "唱", "频道", "磁带"],
    "空间/场所": ["街", "城", "房间", "窗", "门", "道口", "老街", "桥", "海", "车站", "屋顶", "院子"],
    "节日/传统": ["元夕", "灯火", "灯", "旗", "鼓", "年", "庙", "烟花", "团圆", "红包", "春联"],
}


def main():
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    for w in CUSTOM:
        jieba.add_word(w)

    all_words, per_song = [], []
    pron = Counter()
    theme_hits = Counter()
    theme_songs = {k: set() for k in THEMES}

    for s in songs:
        text = s["lyrics"]
        words = [w for w in jieba.lcut(text) if len(w) > 1 and w not in STOP and not re.fullmatch(r"[\W_]+", w)]
        all_words += words
        per_song.append({"index": s["index"], "name": s["name"], "tokens": len(words),
                         "top": Counter(words).most_common(8)})
        for p in ["你", "我", "他", "她", "我们", "你们", "他们"]:
            pron[p] += text.count(p)
        for t, kws in THEMES.items():
            for kw in kws:
                c = text.count(kw)
                if c:
                    theme_hits[t] += c
                    theme_songs[t].add(s["name"])

    top = Counter(all_words).most_common(40)
    print("=== 词频 Top40 ===")
    print("、".join(f"{w}({c})" for w, c in top))
    print("\n=== 人称 ===", dict(pron))
    print("\n=== 主题命中 ===")
    for t, c in theme_hits.most_common():
        print(f"{t}: {c} 次 | 涉及 {len(theme_songs[t])} 首：{'、'.join(sorted(theme_songs[t]))[:120]}")

    print("\n=== 逐首高频词 ===")
    for p in per_song:
        print(f"[{p['index']:>2}] {p['name']}: " + "、".join(f"{w}({c})" for w, c in p["top"]))

    print("\n=== 热评摘录（点赞前 5 条/首）===")
    for s in songs:
        cs = [c for c in s["hotComments"] if c.get("content")]
        print(f"\n【{s['name']}】共 {s.get('totalComments')} 条")
        for c in cs[:5]:
            txt = c["content"].replace("\n", " / ")[:110]
            print(f"  ♥{c.get('liked')} {txt}")

    out = {
        "tokenTop40": top,
        "pronouns": dict(pron),
        "themes": {t: {"hits": c, "songs": sorted(theme_songs[t])} for t, c in theme_hits.items()},
        "perSong": per_song,
    }
    (DATA / "text-analysis.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")
    print("\n完成：data/text-analysis.json")


if __name__ == "__main__":
    main()
