#!/usr/bin/env python3
"""对照实验：2026 实际播放（A）vs 本地歌词库存（B1/B0）的词频画像。

分组：
- A  = data/song_month_plays.csv 全部有 ID 歌曲（2026 有效播放，3,538 首）
- B0 = data/lyrics/corpus.jsonl 全量（6,884 首，含 A）
- B1 = B0 − A（未播放库存，3,347 首）

口径：
- 主口径 = 歌级文档频 DF（组内出现该词的歌数 ÷ 组内参与统计歌数）
- 参与统计 = 语料有文件且清洗后正文非空；无歌词/纯音乐不计入分母
- A 另出一列播放加权出现次数（Σ包含该词的歌的播放数），仅作 A 内部参考
- 清洗/分词与 analyze_lyric_keywords.py 一致；自由词取 2-6 字中文词
- 特征词：dfA+dfB1 ≥ 40 且 |log2(rateA/rateB1)| ≥ 1（比率加 1 平滑防 0 除）

输出：
- data/lyrics/word_freq_compare.csv    词级对照
- data/lyrics/category_compare.csv     15 类 DF 占比对照
"""
import csv
import json
import math
import re
from collections import Counter
from pathlib import Path

import jieba

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / 'data'

# 与 analyze_lyric_keywords.py 相同的 15 类词表
from analyze_lyric_keywords import CATEGORIES, META_KEYS, PLACEHOLDER, TS

# 对照实验专用清洗：在共享 clean 之上加强署名剥离。
# 库存歌词署名格式更杂（"混音师 Mixing Engineer：黄巍" 等冒号前缀超长 / 英文行首），
# 月度分析保持原口径不受影响，本脚本单独使用以下规则。
META_KEYS2 = META_KEYS + (
    '录音棚', '录音室', '录音师', '录音助理', '混音师', '混音助理', '母带制作',
    '出品人', '推广', '宣发', '企划', '统筹', '版权', '工作室', '音乐工厂',
    '制作人', '执行制作', '音乐制作', '弦乐录音', '管弦', '交响', '爱乐乐团',
    '首席', '指挥', '调声', '词曲', '作编', '复刻', '改编', '原唱', '和声编写',
    '和音', '音频编辑', '音频剪辑', 'Program', 'Recorded', 'Mixing', 'Mastering', 'Engineer', 'Studio',
    'Producer', 'Arranger', 'Composer', 'Lyricist', 'Written', 'Violin', 'Cello',
    'Guitar', 'Piano', 'Bass', 'Drum', 'Percussion', 'Conductor', 'Orchestra',
)
META_LINE2 = re.compile(r'^[^:：]{1,24}[:：]')
CREDIT_EN_HEAD = re.compile(r'^(Mixed|Mastered|Recorded|Produced|Arranged|Composed|Written|Lyrics|Music)\b')


def clean2(text: str) -> str:
    lines = []
    for line in text.splitlines():
        line = TS.sub('', line).strip()
        if not line:
            continue
        if any(k in line[:14] for k in META_KEYS2) and META_LINE2.match(line):
            continue
        if CREDIT_EN_HEAD.match(line):
            continue
        if any(k in line for k in ('著作权', '翻录', '版权声明')):
            continue
        if len(line) < 70 and (':' in line or '：' in line) and any(
                k in line for k in ('录音棚', '录音室', '录音师', '混音师', '母带', '出品',
                                    '发行公司', '推广', '工作室', 'Studio', 'Engineer',
                                    'Mastering', 'Mixing', 'Recording', 'Producer',
                                    'Conductor', 'Orchestra')):
            continue
        if any(p in line for p in PLACEHOLDER):
            continue
        if not re.search(r'[\u4e00-\u9fffA-Za-z]', line):
            continue
        lines.append(line)
    return '\n'.join(lines)


STOP = set('''的 了 是 我 你 他 她 它 我们 你们 他们 你我 这 那 这个 那个 什么 怎么 如何 在 有 和 与 就 都 也 很 又 还 才 只 会 能 要 想 说 看 听 去 来 到 上 下 中 里 外 前 后 个 之 以 为 而 及 或者 但是 因为 所以 如果 虽然 已经 正在 一直 一定 所有 每个 一些 一点 不 没 没有 别 未 让 把 被 给 对 从 向 往 按 照 依 靠 越 更 最 太 挺 蛮 真 好 坏 多 少 大 小 高 低 长 短 新 老 早 晚 快 慢 啊 呀 哦 呢 吧 嗯 唔
无法 不会 不要 不是 就是 不过 只是 还是 是否 想要 需要 能够 可以 就算 即使 依然
总是 早已 直到 曾经 如今 不知 知道 多少 一次 一场 一天 一片 一切 一起 时候 今日 明日
的话 不到 不了 上来 下来 起来 出来 过去未来 身边 身旁 心中 而已 罢了 何必 无所谓
希望期待 变得 变成 成为 一种 一番 一样 自我 无人 属于 拥有 留下 留在 化作 化为
变成 变回 突然 忽然 终于 其实 也许 或许 大概 应该 可能 仿佛 好像 犹如 宛如 就像
已经 正在 一直 一定 所有 每个 一些 一点'''.split())

CN = re.compile(r'^[\u4e00-\u9fff]{2,6}$')


def main() -> None:
    plays = {}
    for r in csv.DictReader(open(DATA / 'song_month_plays.csv')):
        if r['song_id']:
            plays[r['song_id']] = {'total': int(r['total']), 'name': r['song_name']}

    A = set(plays)
    corpus = {}
    for line in open(DATA / 'lyrics' / 'corpus.jsonl'):
        d = json.loads(line)
        corpus[d['song_id']] = d['text']
    B0 = set(corpus)
    B1 = B0 - A

    # 分词与类别命中（一次性，组间共享）
    word_songs = {}      # sid -> set(words)
    cat_songs = {}       # sid -> set(cats)
    usable = set()
    for sid, text in corpus.items():
        body = clean2(text)
        if not body:
            continue
        usable.add(sid)
        words = {w.strip() for w in jieba.cut(body)}
        words = {w for w in words if CN.match(w) and w not in STOP}
        word_songs[sid] = words
        cat_songs[sid] = {name for name, wl in CATEGORIES.items() if not words.isdisjoint(wl)}

    nA = len(usable & A)
    nB1 = len(usable & B1)
    nB0 = len(usable & B0)
    print(f'参与统计：A {nA} / B1 {nB1} / B0 {nB0}（语料有正文）')

    dfA = Counter(); dfB1 = Counter(); dfB0 = Counter(); pwA = Counter()
    catA = Counter(); catB1 = Counter(); catB0 = Counter()
    for sid in usable:
        ws = word_songs[sid]
        cs = cat_songs[sid]
        inA = sid in A
        inB1 = sid in B1
        for w in ws:
            dfB0[w] += 1
            if inA:
                dfA[w] += 1
                pwA[w] += plays[sid]['total']
            if inB1:
                dfB1[w] += 1
        for c in cs:
            catB0[c] += 1
            if inA:
                catA[c] += 1
            if inB1:
                catB1[c] += 1

    # ---- 语言分层（§3.1 验证）：含假名行占比 ≥15% 记为日语歌 ----
    kana = re.compile(r'[\u3040-\u30ff]')
    lang = {}
    for sid in usable:
        lines = [l for l in clean2(corpus[sid]).splitlines() if l.strip()]
        ja = sum(1 for l in lines if kana.search(l))
        lang[sid] = 'ja' if ja / len(lines) >= 0.15 else 'zh'

    nA_zh = sum(1 for s in usable & A if lang[s] == 'zh')
    nA_ja = sum(1 for s in usable & A if lang[s] == 'ja')
    nB1_zh = sum(1 for s in usable & B1 if lang[s] == 'zh')
    nB1_ja = sum(1 for s in usable & B1 if lang[s] == 'ja')
    print(f'语言分层：A 中文 {nA_zh} / 日语 {nA_ja}；B1 中文 {nB1_zh} / 日语 {nB1_ja}'
          f'（日语占 B1 {100 * nB1_ja / (nB1_zh + nB1_ja):.1f}%）')

    catAz = Counter(); catBz = Counter(); catBj = Counter()
    for sid in usable:
        if sid in A and lang[sid] == 'zh':
            catAz.update(cat_songs[sid])
        elif sid in B1:
            (catBj if lang[sid] == 'ja' else catBz).update(cat_songs[sid])

    strat_rows = []
    for c in CATEGORIES:
        rAz = catAz[c] / nA_zh
        rBz = catBz[c] / nB1_zh
        rBj = catBj[c] / nB1_ja
        strat_rows.append({
            'category': c,
            'rateA_zh': round(100 * rAz, 1), 'rateB1_zh': round(100 * rBz, 1),
            'rateB1_ja': round(100 * rBj, 1),
            'diff_A_B1zh': round(100 * (rAz - rBz), 1),
        })
    strat_rows.sort(key=lambda x: -abs(x['diff_A_B1zh']))
    with open(DATA / 'lyrics' / 'category_compare_stratified.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(strat_rows[0].keys()))
        w.writeheader()
        w.writerows(strat_rows)

    # ---- 词级对照表 ----
    all_words = set(dfA) | set(dfB1) | set(dfB0)
    rows = []
    for w in all_words:
        rA, rB1 = dfA[w] / nA, dfB1[w] / nB1
        log2r = math.log2((rA + 1e-6) / (rB1 + 1e-6))
        tag = ''
        if dfA[w] + dfB1[w] >= 40 and abs(log2r) >= 1:
            tag = 'A特征' if log2r > 0 else 'B1特征'
        rows.append({
            'word': w,
            'dfA': dfA[w], 'rateA': round(rA, 4), 'playsA': pwA[w],
            'dfB1': dfB1[w], 'rateB1': round(rB1, 4),
            'dfB0': dfB0[w], 'rateB0': round(dfB0[w] / nB0, 4),
            'log2ratio': round(log2r, 2), 'tag': tag,
        })
    rows.sort(key=lambda x: -(x['dfA'] + x['dfB1']))
    with open(DATA / 'lyrics' / 'word_freq_compare.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    # ---- 类别对照表 ----
    cat_rows = []
    for c in CATEGORIES:
        rA, rB1, rB0 = catA[c] / nA, catB1[c] / nB1, catB0[c] / nB0
        cat_rows.append({
            'category': c,
            'rateA': round(100 * rA, 1), 'rateB1': round(100 * rB1, 1),
            'rateB0': round(100 * rB0, 1), 'diff_A_B1': round(100 * (rA - rB1), 1),
        })
    cat_rows.sort(key=lambda x: -abs(x['diff_A_B1']))
    with open(DATA / 'lyrics' / 'category_compare.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(cat_rows[0].keys()))
        w.writeheader()
        w.writerows(cat_rows)

    # ---- 控制台摘要 ----
    print('\n=== 15 类 DF 占比（%，按 A−B1 差值降序） ===')
    print('类别\tA\tB1\tB0\t差值')
    for r in cat_rows:
        print(f"{r['category']}\t{r['rateA']}\t{r['rateB1']}\t{r['rateB0']}\t{r['diff_A_B1']:+.1f}")

    featA = [r for r in rows if r['tag'] == 'A特征']
    featB = [r for r in rows if r['tag'] == 'B1特征']
    featA.sort(key=lambda x: -x['log2ratio'])
    featB.sort(key=lambda x: x['log2ratio'])
    print(f'\n=== A 特征词 top 30（实际听的歌特有，{len(featA)} 个达标） ===')
    for r in featA[:30]:
        print(f"{r['word']}\tdfA={r['dfA']} dfB1={r['dfB1']} log2r={r['log2ratio']}")
    print(f'\n=== B1 特征词 top 30（库存特有，{len(featB)} 个达标） ===')
    for r in featB[:30]:
        print(f"{r['word']}\tdfA={r['dfA']} dfB1={r['dfB1']} log2r={r['log2ratio']}")


if __name__ == '__main__':
    main()
