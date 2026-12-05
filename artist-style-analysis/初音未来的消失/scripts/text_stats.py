#!/usr/bin/env python3
"""《初音ミクの消失》文本统计。

为「艺术表现手法分析」提供可核对证据：人称、括号注音、片假名行、
重复句、结构标记、标点与错字。输入 data/song.json，输出 data/text-stats.json。
"""
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

song = json.load(open(ROOT / "data/song.json", encoding="utf-8"))
raw_lines = [ln.strip() for ln in song["lyric"]["plain"].splitlines() if ln.strip()]

# 去掉制作名单
lines = [ln for ln in raw_lines if not re.match(r"^(作词|作曲|编曲)\s*[:：]", ln)]

# 结构标记（舞台指示 / 系统提示）
struct = [ln for ln in lines if ln.startswith("---") or (ln.startswith("＜") and ln.endswith("＞"))]
body = [ln for ln in lines if ln not in struct]

# 去掉标点与空白后的正文
PUNCT = re.compile(r"[（）()「」『』＜＞…・！？、。\s\-—]")
body_text = "".join(PUNCT.sub("", ln) for ln in body)

# 人称与自我指认
PERSON_WORDS = ["ボク", "アナタ", "ヒト", "人間", "オリジナル", "マスター"]
persons = {w: body_text.count(w) for w in PERSON_WORDS}

# 括号注音：表记（读音/替换义）；表记取括号前最后一个空格分隔的词
glosses = []
for ln in body:
    for m in re.finditer(r"([^（]+)（([^）]+)）", ln):
        prefix = m.group(1).split()[-1] if m.group(1).split() else m.group(1)
        tail = re.search(r"([\u4e00-\u9fff々]+)$", prefix)
        term = tail.group(1) if tail else prefix
        glosses.append({"表记": term, "括号内": m.group(2), "原文前缀": prefix})

# 片假名行：片假名占比 > 0.5 的歌词行
KATA = re.compile(r"[\u30a0-\u30ff]")
HIRA = re.compile(r"[\u3040-\u309f]")
KANJI = re.compile(r"[\u4e00-\u9fff]")


def kana_ratio(s):
    k, h, j = len(KATA.findall(s)), len(HIRA.findall(s)), len(KANJI.findall(s))
    total = k + h + j
    return (k / total) if total else 0.0


katakana_lines = [
    {"line": ln, "katakanaRatio": round(kana_ratio(ln), 3)}
    for ln in body
    if kana_ratio(ln) > 0.5
]
katakana_strong = [x for x in katakana_lines if x["katakanaRatio"] >= 0.7]

# 重复句：清洗后长度 >= 6 的行
def norm(s):
    return PUNCT.sub("", s)


sentence_counts = Counter(norm(ln) for ln in body)
repeated = [
    {"sentence": s, "count": c}
    for s, c in sentence_counts.most_common()
    if c >= 2 and len(s) >= 6
]

# 标点与错字
punct_stats = {
    "间隔点・": sum(ln.count("・") for ln in body),
    "省略号…": sum(ln.count("…") for ln in body),
    "半角三点...": sum(ln.count("...") for ln in body),
    "感叹号！": sum(ln.count("！") for ln in body),
    "问号？": sum(ln.count("？") for ln in body),
    "引号对「」": sum(ln.count("「") for ln in body),
    "括号对（）": sum(ln.count("（") for ln in body),
}
typos = {
    "最期ｎ": sum(ln.count("最期ｎ") for ln in body),
    "最期": sum(ln.count("最期") for ln in body),
}

# 结构标记计数
struct_counts = Counter(struct)

out = {
    "source": "data/song.json → lyric.plain",
    "lineCount": len(body),
    "charCount": len(body_text),
    "persons": persons,
    "glosses": glosses,
    "katakanaLineCount": len(katakana_lines),
    "katakanaStrongCount": len(katakana_strong),
    "katakanaStrongLines": katakana_strong,
    "katakanaLines": katakana_lines,
    "repeatedSentences": repeated[:20],
    "punct": punct_stats,
    "typos": typos,
    "structMarkers": dict(struct_counts),
    "vocalsSelfReference": {
        "「VOCALOID」带引号": body_text.count("VOCALOID"),
        "含标题": sum(ln.count("VOCALOID") for ln in body),
    },
}

(ROOT / "data/text-stats.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8"
)
print(json.dumps(out, ensure_ascii=False, indent=2))
