#!/usr/bin/env python3
"""生贺曲系列评论区统计

输入：data/comments.json
输出：data/comment-stats.json
- 网易云：总量、抓取覆盖、时间分布（按年/月/周年窗口）、相对发布时间的衰减、点赞/长度、关键词类目、高频词、热评
- B 站：播放/互动数据、评论播放比、匿名可见热评

用法：~/pyvenv/bin/python comment_analysis.py
"""
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
TZ = timezone(timedelta(hours=8))
REL_MD = (7, 12)  # 生日 7/12

CATEGORIES = {
    "生日/周年": ["生日", "生日快乐", "周年", "庆生", "生贺", "快乐", "birthday", "誕生日"],
    "陪伴/长情": ["陪伴", "陪你", "一直", "每年", "每一年", "又一年", "明年", "回来", "还在", "等你", "十年", "一辈子", "永远"],
    "歌声/作品": ["好听", "声音", "歌声", "歌词", "循环", "单曲循环", "编曲", "作曲", "旋律", "唱得", "唱腔", "调教", "pv", "PV"],
    "感动/情绪": ["哭", "泪", "感动", "温柔", "治愈", "破防", "鸡皮疙瘩", "起鸡皮", "泪目", "崩不住", "绷不住"],
    "天依称呼": ["天依", "洛天依", "小洛", "依酱", "老婆", "女儿"],
    "系列互文": ["夏虫", "光与影", "月华", "再声", "珍珠", "风之子", "生贺曲", "生贺"],
    "未来/约定": ["未来", "约定", "再见", "下一个", "下一年", "十年后", "一起走", "陪你到"],
}

STOP = set("的 了 是 我 你 在 都 就 也 又 还 而 不 有 和 与 这 那 谁 为 把 被 让 从 到 会 能 要 说 着 过 吧 啊 呀 吗 呢 一个 一次 什么 怎么 这样 那样 我们 你们 他们 自己 因为 所以 如果 已经 还是 只是 可以 没有 就是 不是 一样 时候 现在 未来 过去 真的 感觉 觉得 这个 那个 一首 这首 有点 非常 特别 已经 还是 真的 好听 天依 洛天依 生日 快乐 喜欢 谢谢 希望 一起 声音 歌曲 歌词 但是 然后 而且 虽然 不过 的话 时候 知道 看到 听到 出来 起来 下来 上来 心里 心中".split())


def md(ts_ms):
    return datetime.fromtimestamp(ts_ms / 1000, TZ)


def day_key(ts_ms):
    return md(ts_ms).strftime("%Y-%m-%d")


def year_key(ts_ms):
    return str(md(ts_ms).year)


def anniversary_rows(comments):
    """每年 7/11–7/13（含）的评论数。"""
    out = {}
    for c in comments:
        d = md(c["time"])
        if d.month == 7 and d.day in (11, 12, 13):
            out[str(d.year)] = out.get(str(d.year), 0) + 1
    return out


def rel_bins(comments):
    if not comments:
        return {}
    t0 = min(c["time"] for c in comments)
    bins = {"0-7天": 0, "8-30天": 0, "31-90天": 0, "91-365天": 0, "1-2年": 0, "2年以上": 0}
    for c in comments:
        days = (c["time"] - t0) / 86400000
        if days <= 7:
            bins["0-7天"] += 1
        elif days <= 30:
            bins["8-30天"] += 1
        elif days <= 90:
            bins["31-90天"] += 1
        elif days <= 365:
            bins["91-365天"] += 1
        elif days <= 730:
            bins["1-2年"] += 1
        else:
            bins["2年以上"] += 1
    return bins


def category_stats(comments):
    n = len(comments) or 1
    rows = []
    for name, kws in CATEGORIES.items():
        hit = sum(1 for c in comments if any(k.lower() in c["content"].lower() for k in kws))
        rows.append({"name": name, "count": hit, "share": round(hit / n, 3)})
    return rows


def top_words(comments, topn=20):
    texts = "\n".join(c["content"] for c in comments)
    words = []
    try:
        import jieba
        for w in jieba.cut(texts):
            w = w.strip()
            if len(w) >= 2 and re.fullmatch(r"[\u4e00-\u9fff]+", w) and w not in STOP:
                words.append(w)
    except Exception:
        for seg in re.findall(r"[\u4e00-\u9fff]{2,}", texts):
            for i in range(len(seg) - 1):
                bg = seg[i:i + 2]
                if bg not in STOP:
                    words.append(bg)
    cnt = Counter(words)
    return [{"w": w, "n": n} for w, n in cnt.most_common(topn)]


def length_stats(comments):
    if not comments:
        return {}
    lens = sorted(len(c["content"]) for c in comments)
    likes = sorted(c["liked"] for c in comments)
    q = lambda a, p: a[min(len(a) - 1, int(len(a) * p))]
    emoji = sum(1 for c in comments if re.search(r"\[[^\]]{1,6}\]", c["content"]))
    longc = sum(1 for c in comments if len(c["content"]) >= 100)
    return {
        "lenMedian": lens[len(lens) // 2], "lenMean": round(sum(lens) / len(lens), 1),
        "longShare": round(longc / len(lens), 3),
        "emojiShare": round(emoji / len(lens), 3),
        "likeSum": sum(likes), "likeMedian": likes[len(likes) // 2],
        "likeP90": q(likes, 0.9), "likeMax": likes[-1],
    }


def main():
    raw = json.loads((DATA / "comments.json").read_text("utf8"))
    out = []
    for s in raw["songs"]:
        ne = s["netease"]
        cs = ne["comments"]
        # 去重（按 commentId）
        uniq = {c["id"]: c for c in cs}.values()
        cs = list(uniq)
        years = Counter(year_key(c["time"]) for c in cs)
        months = Counter(md(c["time"]).strftime("%m") for c in cs)
        days = Counter(day_key(c["time"]) for c in cs)
        first = min((c["time"] for c in cs), default=None)
        last = max((c["time"] for c in cs), default=None)
        bili = s.get("bilibili") or {}
        stat = bili.get("stat") or {}
        ne_row = {
            "id": ne["id"], "title": ne["title"], "artists": ne["artists"],
            "album": ne["album"], "total": ne["totalComments"],
            "fetched": len(cs), "coverage": round(len(cs) / ne["totalComments"], 3) if ne["totalComments"] else None,
            "first": md(first).strftime("%Y-%m-%d") if first else None,
            "last": md(last).strftime("%Y-%m-%d") if last else None,
            "byYear": dict(sorted(years.items())),
            "byMonth": {k: months.get(k, 0) for k in [f"{i:02d}" for i in range(1, 13)]},
            "anniversary": anniversary_rows(cs),
            "relative": rel_bins(cs),
            "categories": category_stats(cs),
            "topWords": top_words(cs),
            "likes": length_stats(cs),
            "topLiked": [
                {"liked": c["liked"], "date": md(c["time"]).strftime("%Y-%m-%d"),
                 "content": c["content"][:120]}
                for c in sorted(cs, key=lambda x: -x["liked"])[:10]
            ],
        }
        bili_row = None
        if bili:
            bili_row = {
                "bvid": bili["bvid"], "title": bili["title"], "owner": bili["owner"],
                "pubdate": datetime.fromtimestamp(bili["pubdate"], TZ).strftime("%Y-%m-%d"),
                "stat": stat,
                "commentPerKPlay": round(stat.get("reply", 0) / stat.get("view", 1) * 1000, 2),
                "likePerKPlay": round(stat.get("like", 0) / stat.get("view", 1) * 1000, 2),
                "coinPerKPlay": round(stat.get("coin", 0) / stat.get("view", 1) * 1000, 2),
                "hotComments": bili.get("hotComments", []),
            }
        out.append({"year": s["year"], "name": s["name"], "note": s.get("note"),
                    "netease": ne_row, "bilibili": bili_row})
        print(f">>> {s['year']} {s['name']} | 网易云 {len(cs)}/{ne['totalComments']} | "
              f"{ne_row['first']}~{ne_row['last']} | 周年窗口 "
              f"{sum(ne_row['anniversary'].values())} 条")

    (DATA / "comment-stats.json").write_text(
        json.dumps({"generatedAt": "2026-12-07", "songs": out}, ensure_ascii=False, indent=2), "utf8")
    print("\n写出 data/comment-stats.json")


if __name__ == "__main__":
    main()
