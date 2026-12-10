#!/usr/bin/env python3
"""两版歌曲评论的统计与关键词。"""
import json, os, re
from collections import Counter
import jieba

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data')

STOP = set('的 了 是 我 你 他 她 它 们 这 那 就 都 也 和 在 有 不 一个 一首 什么 怎么 还是 真的 太 很 啊 吧 呢 吗 哦 呀 哈 哈哈 哈哈哈哈 没有 自己 现在 感觉 觉得 就是 这个 那个 不是 可以 因为 所以 但是 如果 已经 一下 时候 听到 听 歌 歌曲 首歌 评论 网易 云 音乐'.split())
THEMES = ['钥匙', '张士超', '华师大', '闵行', '五角场', '合唱', '现场', '交响', '卡祖笛',
          '青春', '回忆', '室友', '女朋友', '笑', '哭', '2016', '2021', '彩虹', '金承志', '神曲']


def load(key):
    d = json.load(open(os.path.join(OUT, f'{key}.json'), encoding='utf-8'))
    allc = d['hotComments'] + d['latestComments']
    if key == 'original2016':
        try:
            allc += json.load(open(os.path.join(OUT, 'original2016_stratified.json'), encoding='utf-8'))
        except FileNotFoundError:
            pass
    seen, rows = set(), []
    for c in allc:
        if c['commentId'] in seen:
            continue
        seen.add(c['commentId'])
        rows.append(c)
    return d, rows


def keywords(rows, top=40):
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
    report = {}
    for key in ['original2016', 'symphonic2021']:
        d, rows = load(key)
        years = Counter()
        for c in rows:
            if c.get('time'):
                years[str(__import__('datetime').datetime.fromtimestamp(c['time'] / 1000).year)] += 1
        themes = {t: sum(1 for c in rows if t in c['content']) for t in THEMES}
        top = sorted(rows, key=lambda c: c.get('likedCount', 0), reverse=True)[:20]
        report[key] = {
            'name': d['name'], 'id': d['id'], 'duration_s': d['durationMs'] / 1000,
            'comment_total': d['commentTotal'], 'sampled': len(rows),
            'years': dict(sorted(years.items())),
            'themes': themes,
            'keywords': keywords(rows),
            'top_comments': [{'likes': c.get('likedCount', 0), 'time': c.get('time'),
                              'content': c['content'][:300]} for c in top],
        }
        lines = [f"# {d['name']} 高赞评论", '']
        for c in top:
            lines.append(f"- [{c.get('likedCount', 0)} 赞] {c['content']}")
        open(os.path.join(OUT, f'comments_{key}.md'), 'w', encoding='utf-8').write('\n'.join(lines))
        print(key, 'sampled', len(rows), 'years', dict(sorted(years.items())))
        print('themes', themes)
        print('top keywords', [w for w, _ in report[key]['keywords'][:15]])
    json.dump(report, open(os.path.join(OUT, 'comment_stats.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)


if __name__ == '__main__':
    main()
