#!/usr/bin/env python3
"""《躬行仙事记》评论的统计、关键词与高赞摘录。"""
import json, os, re, sys
from collections import Counter
from datetime import datetime
import jieba

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA

STOP = set('的 了 是 我 你 他 她 它 们 这 那 就 都 也 和 在 有 不 一个 一首 什么 怎么 还是 真的 太 很 啊 吧 呢 吗 哦 呀 哈 哈哈 哈哈哈哈 没有 自己 现在 感觉 觉得 就是 这个 那个 不是 可以 因为 所以 但是 如果 已经 一下 时候 听到 听 歌 歌曲 首歌 评论 网易 云 音乐 天依 洛天依 这首歌 感觉 真的'.split())
THEMES = ['躬行', '仙事', '洛天依', '天依', 'iKz', '归羌', '编曲', '调教', '歌词', '古风', '国风',
          '玉佩', '神仙', '蟠桃', '箱箧', '掌中', '完璧', '好听', '神仙曲', '副歌', '燃', '炸',
          '琵琶', '笛', '民乐', '戏腔', '循环', '中毒', '封神', '神曲', '牛', '爱了', '感动',
          '泪', '哭', '故事', '画面', '词', 'OST', '周年']


def load():
    d = json.load(open(os.path.join(DATA, 'gongxing.json'), encoding='utf-8'))
    seen, rows = set(), []
    for c in d['hotComments'] + d['latestComments']:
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
    d, rows = load()
    years = Counter()
    for c in rows:
        if c.get('time'):
            years[str(datetime.fromtimestamp(c['time'] / 1000).year)] += 1
    themes = {t: sum(1 for c in rows if t in c['content']) for t in THEMES}
    top = sorted(rows, key=lambda c: c.get('likedCount', 0), reverse=True)[:25]
    report = {
        'name': d['name'], 'id': d['id'], 'duration_s': d['durationMs'] / 1000,
        'comment_total': d['commentTotal'], 'sampled': len(rows),
        'years': dict(sorted(years.items())),
        'themes': themes,
        'keywords': keywords(rows),
        'top_comments': [{'likes': c.get('likedCount', 0), 'time': c.get('time'),
                          'content': c['content'][:400]} for c in top],
    }
    json.dump(report, open(os.path.join(DATA, 'comment_stats.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=2)
    lines = [f"# {d['name']} 高赞评论", '']
    for c in top:
        lines.append(f"- [{c.get('likedCount', 0)} 赞] {c['content']}")
    open(os.path.join(DATA, 'comments_top.md'), 'w', encoding='utf-8').write('\n'.join(lines))
    print('sampled', len(rows), 'total', d['commentTotal'], 'years', dict(sorted(years.items())))
    print('themes', themes)
    print('top keywords', [w for w, _ in report['keywords'][:20]])
    print('top likes', [c['likes'] for c in report['top_comments'][:10]])


if __name__ == '__main__':
    main()
