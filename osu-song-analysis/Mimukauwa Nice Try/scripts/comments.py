#!/usr/bin/env python3
"""《Mimukauwa Nice Try》评论的统计、关键词与高赞摘录。"""
import json, os, re, sys
from collections import Counter
from datetime import datetime
import jieba

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA

STOP = set('的 了 是 我 你 他 她 它 们 这 那 就 都 也 和 在 有 不 一个 一首 什么 怎么 还是 真的 太 很 啊 吧 呢 吗 哦 呀 哈 哈哈 哈哈哈哈 没有 自己 现在 感觉 觉得 就是 这个 那个 不是 可以 因为 所以 但是 如果 已经 一下 时候 听到 听 歌 歌曲 首歌 评论 网易 云 音乐 这首歌 感觉 真的 这个 那个 不是 一个 没有 什么 怎么 为什么 可以 这样 这种 一样'.split())
THEMES = ['ぬ老师', 'ぬぬ', '初音', 'ミク', 'Miku', 'miku', 'UNO', 'uno', '杂鱼', 'ざこ', '雌小鬼',
          '香槟', '半场', '17张', '十七张', '反杀', '翻车', '音游', 'osu', '屁股肉', 'pjsk', '舞萌',
          'maimai', '洗脑', '上头', '好听', '笑死', '哈哈', '翻译', '日语', '日文', 'MV', '动画',
          '手书', '败北', '豆腐', '玻璃心', 'DLC', '忍者', '牌', '+4', '加四', '卡牌', '可爱',
          '欠揍', '嚣张', '节奏', '卡点', '电波', '抽象', '神曲', '鬼畜', '二创', '翻唱', 'AI',
          '表情', '血压', '攻击性', '嚣张', '雌小鬼', '豆包', '卡密', '本家']


def load():
    d = json.load(open(os.path.join(DATA, 'nice.json'), encoding='utf-8'))
    seen, rows = set(), []
    for c in d['hotComments'] + d['latestComments']:
        if c['commentId'] in seen:
            continue
        seen.add(c['commentId'])
        rows.append(c)
    return d, rows


def keywords(rows, top=50):
    cnt = Counter()
    for c in rows:
        for w in jieba.cut(c['content']):
            w = w.strip()
            if len(w) < 2 or w in STOP or re.fullmatch(r'[\W_]+', w):
                continue
            if w.isdigit():
                continue
            cnt[w] += 1
    return cnt.most_common(top)


def main():
    d, rows = load()
    top_level = [c for c in rows if not c.get('parentCommentId')]
    replies = [c for c in rows if c.get('parentCommentId')]
    years = Counter()
    months = Counter()
    for c in rows:
        if c.get('time'):
            dt = datetime.fromtimestamp(c['time'] / 1000)
            years[str(dt.year)] += 1
            months[f'{dt.year}-{dt.month:02d}'] += 1
    themes = {t: sum(1 for c in rows if t in c['content']) for t in THEMES}
    top = sorted(rows, key=lambda c: c.get('likedCount', 0), reverse=True)[:30]
    report = {
        'name': d['name'], 'id': d['id'], 'duration_s': d['durationMs'] / 1000,
        'comment_total': d['commentTotal'], 'sampled': len(rows),
        'top_level': len(top_level), 'replies': len(replies),
        'years': dict(sorted(years.items())),
        'months': dict(sorted(months.items())),
        'themes': themes,
        'keywords': keywords(rows),
        'top_comments': [{'likes': c.get('likedCount', 0), 'time': c.get('time'),
                          'reply': bool(c.get('parentCommentId')),
                          'ip': (c.get('ipLocation') or {}).get('location') if isinstance(c.get('ipLocation'), dict) else None,
                          'content': c['content'][:400]} for c in top],
    }
    json.dump(report, open(os.path.join(DATA, 'comment_stats.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    lines = [f"# {d['name']} 高赞评论", '']
    for c in top:
        lines.append(f"- [{c.get('likedCount', 0)} 赞] {c['content']}")
    open(os.path.join(DATA, 'comments_top.md'), 'w', encoding='utf-8').write('\n'.join(lines))
    print('sampled', len(rows), 'top_level', len(top_level), 'replies', len(replies),
          'total_reported', d['commentTotal'])
    print('years', dict(sorted(years.items())))
    print('months top', months.most_common(8))
    print('themes', themes)
    print('top keywords', [w for w, _ in report['keywords'][:25]])
    print('top likes', [c['likes'] for c in report['top_comments'][:10]])
    print('top1', report['top_comments'][0]['content'][:120])


if __name__ == '__main__':
    main()
