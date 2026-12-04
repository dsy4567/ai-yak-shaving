#!/usr/bin/env python3
"""JUSF周存 top20 歌词 + 评论区文本统计
输出 data/text-stats.json，并在终端打印词频、主题词、人称、高赞评论。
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

# 主题词表按本批语料手工拟：JUSF周存的歌词高度依赖"神权—献祭—背叛—审判"这套词库
THEMES = {
    "神/献祭/宗教": ["神", "神祇", "献", "献给她", "祭", "祈祷", "信徒", "圣人", "恩赐", "圣", "殿", "刑架", "火刑", "异端"],
    "权力/王权": ["王", "君王", "王座", "王权", "冠冕", "桂冠", "君", "臣", "子民", "权", "统治", "王国", "家族", "门阀"],
    "暴力/血/枪": ["血", "枪", "枪口", "刀", "剑", "杀", "诛", "屠", "伤口", "骸", "墓", "死", "尸体", "铠甲", "盔甲"],
    "背叛/罪": ["叛", "背叛", "叛徒", "罪", "罪孽", "原罪", "出卖", "卧底", "谎言", "欺骗", "亵渎"],
    "命运/轮回": ["命运", "宿命", "轮回", "剧本", "设定", "预言", "注定", "终点", "起点", "循环", "闭环"],
    "自我/镜像": ["我", "自己", "镜", "背影", "躯壳", "概念", "另一个", "身份", "觉醒"],
    "爱/救赎": ["爱", "救", "拯救", "拥抱", "相拥", "温柔", "守护", "救赎", "永生的爱"],
    "牢笼/禁锢": ["笼", "牢", "囚", "枷锁", "锁链", "禁锢", "桎梏", "束缚", "门", "塔"],
    "光/太阳": ["光", "太阳", "黎明", "晨曦", "星空", "星光", "月色", "月色", "黑暗", "夜"],
    "欲望/狂欢": ["欲", "欲望", "贪婪", "狂欢", "舞池", "旋转", "舞", "窥探", "垂涎", "腐朽"],
}
PRONOUNS = ["我", "你", "他", "她", "我们", "你们", "自己"]


def main():
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    for w in ["JUSF周存", "洛天依", "言和", "徵羽摩柯", "重音テト", "诗岸", "萨腾努斯", "威诺希",
              "大小姐", "大少爷", "话事人", "概念神", "无底神", "无眷神", "恺撒",
              "抛诸脑后", "留在此处", "刻骨铭心", "不值一提", "心跳同步", "勇者", "恶龙", "花环"]:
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
                c = text.count(k)
                if c:
                    theme_hits[t] += c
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
            comments.append({"song": s["name"], "liked": c.get("liked"), "text": c.get("content")})
        for c in s.get("latestComments", []):
            comments.append({"song": s["name"], "liked": c.get("liked") or 0, "text": c.get("content")})

    comments.sort(key=lambda x: -(x["liked"] or 0))
    out = {
        "songCount": len(songs),
        "topWords": all_words.most_common(60),
        "themes": theme_hits.most_common(),
        "pronouns": pron.most_common(),
        "perSong": per_song,
        "topComments": comments[:40],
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
        print(f"{p['index']:>2} {p['name']} | 行 {p['lines']} 字 {p['chars']} 评 {p['totalComments']} | {'/'.join(p['topWords'])}")


if __name__ == "__main__":
    main()
