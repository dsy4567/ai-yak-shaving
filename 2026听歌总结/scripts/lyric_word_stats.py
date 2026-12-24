#!/usr/bin/env python3
"""预实验：清洗语料 + jieba 分词，统计高频实词，用于设计关键词类别表。

清洗规则：
- 去时间轴 [..]
- 去署名/制作信息行（作词/作曲/编曲/混音...后跟冒号）
- 去占位行（纯音乐，请欣赏 / 暂无歌词 / (Instrumental) 等）
- 去空行、纯标点行

统计口径（两套都出）：
- 文档频 DF：多少首歌出现该词（避免副歌重复刷频）
- 播放加权频：Σ(歌的播放次数)，反映"听到"的比重
仅统计播放次数 >= 1 的目标歌曲。默认只看含中文的词，长度 >= 2。
"""
import csv
import json
import re
from collections import Counter
from pathlib import Path

import jieba

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / 'data'

META_KEYS = (
    '作词', '作詞', '作曲', '编曲', '編曲', '混音', '母带', '母帶', '和声', '和聲',
    '吉他', '贝斯', '貝斯', '鼓', '键盘', '键盤', '调音', '調音', '曲绘', '曲繪',
    '制作', '製作', '发行', '發行', '出品', '监制', '監制', '演唱', '歌手', '歌词',
    '歌詞', '翻译', '翻譯', '录音', '錄音', '策划', '策劃', '美工', '题字', '題字',
    '海报', '海報', '封面', '视频', '視頻', '动画', '動畫', '插画', '插畫', '调教',
    '調教', '混响', '混響', '缩混', '人声', '人聲', '伴奏', '鸣谢', '特別感謝',
    '特别感谢', 'lyrics', 'Lyrics', 'composed', 'Composed', 'arranged', 'Arranged',
    'mix', 'Mix', 'master', 'Master', 'vocal', 'Vocal', 'UST', 'VSQ', 'MIDI',
    '调校', '調校', '填词', '填詞', '原曲', '翻唱', 'cover', 'Cover', 'inst', 'Inst',
)
PLACEHOLDER = ('纯音乐，请欣赏', '纯音乐，请鉴赏', '暂无歌词', '此歌曲为没有填词的 music',
               '(Instrumental)', '（Instrumental）', '(inst)', '（inst）', 'Music')
TS = re.compile(r'\[[^\]]*\]')
META_LINE = re.compile(r'^[^:：]{1,12}[:：]')

plays = {}
for r in csv.DictReader(open(DATA / 'song_month_plays.csv')):
    plays[r['song_id']] = int(r['total'])


def clean(text: str) -> str:
    lines = []
    for line in text.splitlines():
        line = TS.sub('', line).strip()
        if not line:
            continue
        if any(k in line[:14] for k in META_KEYS) and META_LINE.match(line):
            continue
        if any(p in line for p in PLACEHOLDER):
            continue
        if not re.search(r'[\u4e00-\u9fffA-Za-z]', line):
            continue
        lines.append(line)
    return '\n'.join(lines)


STOP = set('''的 了 是 我 你 他 她 它 我们 你们 他们 你我 这 那 这个 那个 什么 怎么 如何 在 有 和 与 就 都 也 很 又 还 才 只 会 能 要 想 说 看 听 去 来 到 上 下 中 里 外 前 后 个 之 之 以 为 而 及 或者 但是 因为 所以 如果 虽然 已经 正在 一直 一定 所有 每个 一些 一点 不 没 没有 别 未 让 把 被 给 对 从 向 往 按 照 依 靠 越 更 最 太 挺 蛮 真 好 坏 多 少 大 小 高 低 长 短 新 老 早 晚 快 慢 啊 呀 哦 呢 吧 吧 嗯 唔 拉哆 来多 唱 歌 声 音乐曲歌 转眼 之间 突然 忽然 终于 其实 也许 或许 大概 应该 可能 仿佛 好像 犹如 宛如 就像 一样 似的 还有 以及 以及 one two every 朝着 沿着 关于 由于 通过 让我 让你 让他 使 使得 将 万 千 百 个些 一切 一切 全部 全都 大家 自己 别人 人家 谁谁 何时 何地 何处 为何 如何这般 这样 那样 这么 那么 如此 如是 第一 第二 第三 最后 最后 开始 结束 中间 之间
无法 不会 不要 不是 不是 就是 不过 只是 还是 是否 想要 需要 能够 可以 就算 即使 依然
总是 早已 直到 曾经 如今 不知 知道 多少 一次 一场 一天 一片 一切 一起 时候 今日 明日
的话 不到 不了 上来 下来 起来 出来 过去未来 身边 身旁 心中 而已 罢了 何必 无所谓
希望期待 变得 变成 成为 一种 一番 一样 自我 无人 属于 拥有 留下 留在 化作 化为
变成 变回 突然 忽然 终于 其实 也许 或许 大概 应该 可能 仿佛 好像 犹如 宛如 就像
已经 正在 一直 一定 所有 每个 一些 一点'''.split())

cn = re.compile(r'^[\u4e00-\u9fff]{2,6}$')

song_words = {}      # sid -> set(words)
n_clean = 0
for line in open(DATA / 'lyrics' / 'corpus.jsonl'):
    d = json.loads(line)
    sid = d['song_id']
    if sid not in plays or plays[sid] == 0:
        continue
    text = clean(d['text'])
    if not text:
        continue
    n_clean += 1
    words = set()
    for w in jieba.cut(text):
        w = w.strip()
        if cn.match(w) and w not in STOP and len(w) >= 2:
            words.add(w)
    song_words[sid] = words

df = Counter()
wf = Counter()
for sid, words in song_words.items():
    for w in words:
        df[w] += 1
        wf[w] += plays[sid]

print(f'有词歌曲 {n_clean} / 目标 {sum(1 for s in plays if s in song_words)}')
print('\n=== 文档频 Top 120（出现在多少首歌里） ===')
for w, c in df.most_common(120):
    print(f'{w}\t{c}')
print('\n=== 播放加权 Top 80 ===')
for w, c in wf.most_common(80):
    print(f'{w}\t{c}')
