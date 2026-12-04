#!/usr/bin/env python3
"""夜踊Yoodori 12 首样本歌词 + 热评文本统计
输出 data/text-stats.json。
"""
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
    "自我/情绪": ["自己", "情绪", "眼泪", "难过", "孤独", "孤单", "委屈", "在意", "原谅", "期待",
                 "自卑", "敏感", "脆弱", "疲惫", "焦虑", "崩溃", "心动", "热情"],
    "社会/规训": ["世界", "大人", "评分", "剧本", "规则", "审判", "标签", "表演", "面具", "眼神",
                 "成功", "身份", "代价", "真相", "谎言", "欲望", "正义", "虚伪", "伪善", "人群"],
    "游戏/生存": ["游戏", "猎杀", "筹码", "演员", "轮盘", "子弹", "凶手", "输赢", "结局", "玩家",
                 "身份", "猎物", "狩猎", "博弈", "骗局"],
    "夜晚/媒介": ["夜", "电台", "电波", "信号", "广播", "收音机", "屏幕", "耳机", "音乐", "节拍",
                 "音符", "旋律", "镜头", "直播"],
    "宇宙/幻想": ["地球", "宇宙", "星空", "星星", "陨石", "飞船", "次元", "黑洞", "光年", "星座",
                 "烟火", "魔法", "咒语", "梦境"],
    "爱/关系": ["爱", "拥抱", "告白", "玫瑰", "依偎", "温柔", "陪伴", "喜欢", "恋人", "亲吻",
               "思念", "回忆"],
    "身体/痛感": ["伤疤", "血", "疼痛", "痛", "哭", "呼吸", "体温", "伤口", "躯壳", "心脏"],
}
PRONOUNS = ["我", "你", "他", "她", "我们", "你们", "自己"]


def main():
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    for w in ["夜踊Yoodori", "洛天依", "电波", "次元", "电台", "谜题", "真理", "知更鸟",
              "丑橘", "世末", "Liar", "Game", "remember", "forget"]:
        jieba.add_word(w)

    all_words = Counter()
    per_song = []
    theme_hits = Counter()
    pron = Counter()
    comments = []

    for s in songs:
        text = s.get("lyrics") or ""
        lines = [l for l in text.split("\n") if l.strip()]
        words = [w.strip() for w in jieba.lcut(text) if len(w.strip()) > 1 and w.strip() not in STOP]
        words = [w for w in words if re.search(r"[\u4e00-\u9fff]", w)]
        all_words.update(words)
        for t, kws in THEMES.items():
            for k in kws:
                theme_hits[t] += text.count(k)
        for p in PRONOUNS:
            pron[p] += text.count(p)
        per_song.append({
            "index": s["index"], "name": s["name"], "id": s["id"],
            "lines": len(lines), "chars": len(re.sub(r"\s", "", text)),
            "topWords": [w for w, _ in Counter(words).most_common(10)],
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
    print(" ".join(f"{w}:{c}" for w, c in out["topWords"]))
    print("\n== 主题词命中 ==")
    for t, c in out["themes"]:
        print(f"{t}: {c}")
    print("\n== 人称 ==")
    print(dict(out["pronouns"]))
    print("\n== 逐首 ==")
    for p in per_song:
        print(f"{p['index']:>2} {p['name']} | 行 {p['lines']} 字 {p['chars']} | {'/'.join(p['topWords'])}")
    print("\n== 高赞评论 top15 ==")
    for c in comments[:15]:
        print(f"[{c['song']} {c['liked']}] {(c['text'] or '')[:90]}")


if __name__ == "__main__":
    main()
