#!/usr/bin/env python3
"""Atsuko（枫音）全量歌词 + 评论区文本统计
输出 data/text-stats.json，并在终端打印词频、主题词、人称、逐首摘要。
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
此刻 全都 已经 那些 这些 是否 如何 为何 不如 不过 正在 直到 曾经 终于 却是
""".split())

# 主题词表按 Atsuko 语料手工拟定
THEMES = {
    "海/潮汐": ["海", "浪", "潮", "汐", "洋", "岛", "岸", "沙滩", "深蓝", "涟漪", "涛", "水面", "海面", "海水"],
    "船/远航": ["船", "帆", "桅", "舟", "港", "远航", "航行", "桨", "甲板", "灯塔", "白塔", "驳船", "船舱"],
    "风": ["风"],
    "夏/花/烟火": ["夏", "花", "烟火", "蝉", "盛开", "盛夏", "枝", "花瓣", "初夏"],
    "光/星/夜": ["光", "星", "月", "夜", "灯", "黎明", "晚霞", "彩虹", "阳光", "北极星", "萤火"],
    "梦/童话/愿望": ["梦", "童话", "愿望", "心愿", "幻想", "奇迹", "绘本"],
    "成长/青春/远方": ["成长", "年少", "青春", "未来", "远方", "旅途", "终点", "起点", "考场", "汗", "笔", "毕业", "破茧", "热血", "梦想"],
    "城市/街/房间": ["城市", "街", "路灯", "车站", "角落", "房间", "窗", "高楼", "人群", "十字路口", "汽笛"],
    "告别/思念/回忆": ["告别", "离别", "想念", "思念", "回忆", "再见", "停留", "挽留", "回眸", "挥手", "重逢"],
    "爱/告白": ["爱", "喜欢", "告白", "心跳", "拥抱", "温柔", "相扣", "手心", "眼眸", "眼睛"],
    "身体/创伤/黑暗": ["血", "心脏", "骨", "魂", "伤", "痛", "尸体", "眼球", "指甲", "胃", "皮肤", "死亡", "黑暗", "深渊", "坟", "骸", "器官", "颅"],
    "神/宗教": ["神", "教堂", "信徒", "十字", "钟声", "烛", "弥撒", "教皇", "罪", "祈祷", "圣", "赎", "恶魔", "亵渎"],
    "机械/电子": ["机械", "光纤", "程序", "信号", "频率", "荧", "数据", "电路", "神经", "波形"],
}
PRONOUNS = ["我", "你", "他", "她", "我们", "你们", "自己"]

WORDS = ["Atsuko", "枫音", "洛天依", "言和", "乐正绫", "心华", "诗岸", "林墨白", "citrum",
         "海边城", "风来屿", "云底船", "夏日烟火倒影", "满分糖奶茶", "中之人海选会",
         "破茧成蝶", "满身泥泞", "十字路口", "潮起潮落", "妄自菲薄", "海底"]


def main():
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    for w in WORDS:
        jieba.add_word(w)

    all_words = Counter()
    per_song = []
    theme_hits = Counter()
    theme_songs = {t: [] for t in THEMES}
    pron = Counter()
    comments = []

    for s in songs:
        text = s.get("lyrics") or ""
        lines = [l for l in text.split("\n") if l.strip()]
        words = [w.strip() for w in jieba.lcut(text) if len(w.strip()) > 1 and w.strip() not in STOP]
        words = [w for w in words if re.search(r"[\u4e00-\u9fff]", w)]
        all_words.update(words)
        for t, kws in THEMES.items():
            c = sum(text.count(k) for k in kws)
            if c:
                theme_hits[t] += c
                theme_songs[t].append(s["name"])
        for p in PRONOUNS:
            pron[p] += text.count(p)
        per_song.append({
            "index": s["index"], "id": s["id"], "name": s["name"],
            "album": s.get("album", ""), "artists": s.get("artists", []),
            "lines": len(lines), "chars": len(re.sub(r"\s", "", text)),
            "totalComments": s.get("totalComments", 0),
            "topWords": [w for w, _ in Counter(words).most_common(8)],
        })
        for c in s.get("hotComments", []):
            comments.append({"song": s["name"], "liked": c.get("liked") or 0, "text": c.get("content")})
        for c in s.get("latestComments", []):
            comments.append({"song": s["name"], "liked": c.get("liked") or 0, "text": c.get("content")})

    comments.sort(key=lambda x: -x["liked"])
    out = {
        "songCount": len(songs),
        "topWords": all_words.most_common(60),
        "themes": theme_hits.most_common(),
        "themeSongs": theme_songs,
        "pronouns": pron.most_common(),
        "perSong": per_song,
        "topComments": comments[:50],
        "commentCount": len(comments),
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
        print(f"{p['index']:>2} {p['name'][:18]:<20} 行 {p['lines']:>3} 字 {p['chars']:>4} 评 {p['totalComments']:>5} | {'/'.join(p['topWords'])}")
    print("\n== 最高赞评论 top15 ==")
    for c in comments[:15]:
        print(f"[{c['liked']:>5}] {c['song']}: {c['text'][:100]}")


if __name__ == "__main__":
    main()
