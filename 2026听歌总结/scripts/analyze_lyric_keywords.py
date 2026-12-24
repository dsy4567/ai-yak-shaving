#!/usr/bin/env python3
"""歌词关键词月度占比分析（15 类，播放加权，歌级二值命中）。

输入：
- data/song_month_plays.csv   歌曲 × 月度有效播放（空 song_id 已剔除）
- data/lyrics/corpus.jsonl    歌词语料（五源合并）

口径：
- 清洗：去时间轴、署名行、占位行、无文字行（与 lyric_word_stats.py 一致）
- 匹配：jieba 分词后取词集合，与类别词表精确匹配（一字段如 光/夜/爱 也按独立词匹配，
  不做子串匹配，避免 时光→光 这类误命中）；一首歌命中某类即计 1
- 占比：月度占比 = 命中该类的歌曲播放次数 ÷ 该月有歌词歌曲的总播放（多标签，可加总 >100%）
- 覆盖：另报 无歌词 / 有歌词未命中任何类 两档

输出：
- data/lyrics/song_categories.csv      歌级命中表（song_id, song_name, total, 月份列, cats）
- data/lyrics/monthly_keyword_shares.csv  月度 × 类别占比长表
"""
import csv
import json
import re
from collections import defaultdict
from pathlib import Path

import jieba

BASE = Path(__file__).resolve().parent.parent
DATA = BASE / 'data'

# 15 类词表（v0.1，用户已确认；精确词匹配）
CATEGORIES = {
    '时间与存在': ['世界', '时间', '未来', '永远', '永恒', '岁月', '时光', '明天', '存在', '尽头',
               '一生', '此刻', '现在', '过去', '宇宙', '天地', '人间', '瞬间', '千年', '世纪'],
    '记忆与遗忘': ['回忆', '记忆', '遗忘', '忘记', '记得', '过往', '再见', '忘却', '铭记', '想起', '追忆'],
    '思念与羁绊': ['思念', '等待', '相遇', '重逢', '约定', '陪伴', '想念', '故人', '羁绊', '牵挂',
               '怀念', '相伴', '缘分', '等候'],
    '孤独与沉默': ['孤独', '沉默', '独自', '无人', '寂寞', '影子', '孤单', '寂静', '无声', '独处'],
    '失去与告别': ['失去', '离开', '放弃', '消失', '告别', '结局', '眼泪', '悲伤', '离别', '泪',
               '遗失', '散场', '失落'],
    '爱与温柔': ['爱', '温柔', '拥抱', '温暖', '幸福', '喜欢', '微笑', '吻', '心跳', '爱情',
               '心动', '甜蜜', '亲吻', '心爱'],
    '梦想与希望': ['梦想', '希望', '期待', '愿望', '勇气', '相信', '理想', '憧憬', '期盼', '信念', '盼望'],
    '自由与远方': ['自由', '远方', '翅膀', '飞翔', '奔跑', '追逐', '奔赴', '驰骋', '翱翔', '逃亡'],
    '光与暗': ['光', '月光', '星光', '黑夜', '黑暗', '照亮', '黎明', '夕阳', '夜', '晨曦', '曙光',
            '光芒', '灯火', '微光', '暮色', '黄昏', '夜晚', '夜色', '阳光', '夜空', '月', '星空'],
    '梦境与幻想': ['梦', '梦境', '幻想', '童话', '魔法', '神明', '星辰', '幻境', '梦乡', '幻梦', '奇迹'],
    '自然与季节': ['雨', '花', '海', '雪', '云', '天空', '夏天', '春天', '秋天', '冬天', '季节',
               '夏日', '春日', '夏季', '春季', '秋季', '冬季', '森林', '海洋', '大海', '风', '雨滴'],
    '生死与命运': ['命运', '生命', '灵魂', '死', '死亡', '埋葬', '轮回', '祭', '葬', '重生', '复活',
               '永生', '牺牲', '消亡'],
    '古风意象': ['江湖', '剑', '刀', '酒', '红尘', '山河', '长安', '桃花', '三生', '天涯', '侠',
              '烟雨', '烽火', '红妆', '宫阙'],
    '歌唱与舞台': ['歌', '唱', '歌声', '旋律', '舞台', '琴', '歌唱', '乐章', '音符', '曲', '舞',
               '高歌', '合唱', '歌者', '琴声'],
    '少年与成长': ['少年', '孩子', '青春', '成长', '长大', '童年', '年少', '女孩', '少年们'],
}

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

MONTHS = [f'2026-{m:02d}' for m in range(1, 13)]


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


def main() -> None:
    plays = {}
    for r in csv.DictReader(open(DATA / 'song_month_plays.csv')):
        if r['song_id']:
            plays[r['song_id']] = {m: int(r[m]) for m in MONTHS} | {'total': int(r['total']), 'name': r['song_name']}

    corpus = {}
    for line in open(DATA / 'lyrics' / 'corpus.jsonl'):
        d = json.loads(line)
        corpus[d['song_id']] = d['text']

    # 歌级命中（has_lyric=1 表示清洗后有正文；0 = 无歌词/纯音乐）
    song_cats = {}
    has_lyric = set()
    word_cache = {}
    for sid, text in corpus.items():
        if sid not in plays:
            continue
        body = clean(text)
        if not body:
            continue
        has_lyric.add(sid)
        words = {w.strip() for w in jieba.cut(body)}
        word_cache[sid] = words
        cats = [name for name, wl in CATEGORIES.items() if not words.isdisjoint(wl)]
        song_cats[sid] = cats

    # 歌级表落盘
    with open(DATA / 'lyrics' / 'song_categories.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['song_id', 'song_name', 'total', 'has_lyric', 'cats'] + MONTHS)
        for sid, p in sorted(plays.items(), key=lambda kv: -kv[1]['total']):
            w.writerow([sid, p['name'], p['total'], 1 if sid in has_lyric else 0,
                        ';'.join(song_cats.get(sid, []))] + [p[m] for m in MONTHS])

    # 月度占比（分母 = 有歌词歌曲的播放）
    cat_plays = defaultdict(lambda: defaultdict(int))   # month -> cat -> plays
    month_total = defaultdict(int)                      # month -> 有歌词播放
    month_nolyric = defaultdict(int)                    # month -> 无歌词播放
    month_nohit = defaultdict(int)                      # month -> 有歌词未命中
    for sid, p in plays.items():
        if sid in song_cats:
            for m in MONTHS:
                n = p[m]
                if n:
                    month_total[m] += n
                    for c in song_cats[sid]:
                        cat_plays[m][c] += n
                    if not song_cats[sid]:
                        month_nohit[m] += n
        else:
            for m in MONTHS:
                month_nolyric[m] += p[m]

    with open(DATA / 'lyrics' / 'monthly_keyword_shares.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['month', 'category', 'plays', 'share'])
        for m in MONTHS:
            for c in CATEGORIES:
                n = cat_plays[m].get(c, 0)
                w.writerow([m, c, n, round(n / month_total[m], 4) if month_total[m] else ''])

    print('=== 月度分母与覆盖 ===')
    for m in MONTHS:
        tot_all = month_total[m] + month_nolyric[m]
        hit = month_total[m] - month_nohit[m]
        print(f'{m}: 有效播放 {tot_all:5} | 有歌词 {month_total[m]:5} ({100*month_total[m]/tot_all if tot_all else 0:.1f}%) '
              f'| 命中≥1类 {hit} ({100*hit/month_total[m] if month_total[m] else 0:.1f}%) | 无歌词 {month_nolyric[m]}')

    print('\n=== 月度 × 类别占比（播放加权%） ===')
    cats = list(CATEGORIES)
    print('月份\t' + '\t'.join(cats))
    for m in MONTHS:
        if not month_total[m]:
            print(f'{m}\t' + '\t'.join(['—'] * len(cats)))
            continue
        cells = []
        for c in cats:
            n = cat_plays[m].get(c, 0)
            cells.append(f'{100*n/month_total[m]:.1f}')
        print(f'{m}\t' + '\t'.join(cells))


if __name__ == '__main__':
    main()
