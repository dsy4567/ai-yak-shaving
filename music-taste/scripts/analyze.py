# 听歌口味分析：统计与交叉对比
import json, statistics, re, os
from collections import Counter, defaultdict

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(BASE, "raw")

def load(name):
    return json.load(open(os.path.join(RAW, name)))

liked = load("playlist-7968016922.json")
meta = load("playlists-meta.json")
rec_all = load("record-all.json")
rec_week = load("record-week.json")
history = load("ncm-history.json")
detail = load("user-detail.json")

# ---------- 歌手名归一 ----------
SYNTH = {
    "洛天依", "洛天依Official", "初音ミク", "乐正绫", "乐正绫Official", "言和", "言和Official",
    "星尘", "星尘Infinity", "心华", "心华Official", "徵羽摩柯", "墨清弦", "乐正龙牙",
    "赤羽", "海伊", "苍穹", "诗岸", "永夜Minus", "可夏", "重音テト", "GUMI", "IA",
    "flower", "镜音铃", "镜音连", "镜音リン", "镜音レン", "巡音ルカ", "KAITO", "MEIKO",
    "结月ゆかり", "可不", "琴音カノン", "足立レイ", "音楽的同位体 星界", "星界",
}
GAME_OST = {
    "HOYO-MiX", "塞壬唱片-MSR", "陈致逸", "米哈游", "上海鹰角网络", "滚动的天空",
    "Mili", "Radical Face", "C418",
}

def norm(name):
    return re.sub(r"Official$", "", name).strip()

def bucket(song):
    names = [norm(a["name"]) for a in song["artists"]]
    if any(n in {norm(x) for x in SYNTH} for n in names):
        return "虚拟歌手"
    if any(n in GAME_OST for n in names):
        return "游戏/影视 OST"
    return "真人歌手/唱见"

def pct(a, b):
    return f"{a/b*100:.1f}%"

def top_artists(songs, n=15):
    c = Counter()
    for s in songs:
        for a in s["artists"]:
            c[norm(a["name"])] += 1
    return c.most_common(n)

def year_of(s):
    pt = s.get("publishTime")
    if not pt:
        return None
    import datetime
    return datetime.datetime.utcfromtimestamp(pt / 1000).year

def ly(songs, label):
    print(f"\n## {label}  n={len(songs)}")
    c = Counter()
    for s in songs:
        for a in s["artists"]:
            c[norm(a["name"])] += 1
    print("unique artists:", len(c))
    tot = sum(1 for _ in songs)
    for n, k in c.most_common(12):
        print(f"  {k:4d} ({pct(k,tot)})  {n}")
    b = Counter(bucket(s) for s in songs)
    print("buckets:", {k: f"{v} ({pct(v,tot)})" for k, v in b.most_common()})
    yrs = [year_of(s) for s in songs if year_of(s)]
    yc = Counter(yrs)
    print("years:", " ".join(f"{y}:{yc[y]}" for y in sorted(yc)))
    print("median year:", statistics.median(yrs) if yrs else None,
          "| <2023 share:", pct(sum(1 for y in yrs if y < 2023), len(yrs)))
    durs = [s["duration"] / 1000 for s in songs if s.get("duration")]
    print("duration median s:", round(statistics.median(durs)) if durs else None,
          "| >6min:", pct(sum(1 for d in durs if d > 360), len(durs)))
    # 集中度
    hhi = sum((v / tot) ** 2 for v in c.values())
    top1 = c.most_common(1)[0][1] / tot
    top10 = sum(v for _, v in c.most_common(10)) / tot
    print(f"concentration: top1={top1:.1%} top10={top10:.1%} HHI={hhi:.4f}")

ly(liked["songs"], "喜欢歌单（全量）")

print("\n## 歌单时间线")
for p in sorted(meta, key=lambda x: x["createTime"] or 0):
    songs = load(f"playlist-{p['id']}.json")["songs"]
    b = Counter(bucket(s) for s in songs)
    top = Counter()
    for s in songs:
        for a in s["artists"]:
            top[norm(a["name"])] += 1
    print(f"  {p['name'][:16]:16s} {p['trackCount']:5d}  created {p['createTime'] and __import__('datetime').datetime.utcfromtimestamp(p['createTime']/1000).date()}  "
          f"top: {', '.join(f'{n}({k})' for n, k in top.most_common(5))}")

# ---------- ncm.json 快照 ----------
print("\n## ncm.json 快照阶段")
prev = None
for h in history:
    if h["count"] <= 0:
        continue
    songs = h["songs"]
    c = Counter()
    for s in songs:
        for a in s["artists"]:
            c[norm(a)] += 1
    added = []
    if prev:
        prev_ids = {s["id"] for s in prev}
        added = [s for s in songs if s["id"] not in prev_ids]
    if added or prev is None:
        print(f"  {h['date']} {h['commit']} n={len(songs)} +{len(added)} top: {', '.join(f'{n}' for n, _ in c.most_common(4))}")

# ---------- 听歌排行 ----------
print("\n## 累计播放 Top100")
allsongs = rec_all["allData"]
for x in allsongs[:20]:
    print(f"  {x['playCount']:4d}  {x['song']['name'][:40]}  / {', '.join(a['name'] for a in x['song']['ar'])}")

print("\n## 本周播放 Top20")
for x in rec_week["weekData"][:20]:
    print(f"  {x['playCount']:4d}  {x['song']['name'][:40]}  / {', '.join(a['name'] for a in x['song']['ar'])}")

# 排行 vs 喜欢
liked_ids = {s["id"] for s in liked["songs"]}
top_ids = {x["song"]["id"] for x in allsongs}
print("\ntop100 in liked:", f"{len(top_ids & liked_ids)}/100")
print("liked total:", len(liked_ids), "| listenSongs:", detail.get("listenSongs"))

# 排行歌手分布
c = Counter()
for x in allsongs:
    for a in x["song"]["ar"]:
        c[norm(a["name"])] += x["playCount"]
print("top100 plays by artist:", c.most_common(8))
print("sum plays top100:", sum(x["playCount"] for x in allsongs))

# 每周 vs 累计 重叠
w_ids = {x["song"]["id"] for x in rec_week["weekData"]}
print("week∩all:", len(w_ids & top_ids), "| week∩liked:", len(w_ids & liked_ids))

# ---------- 阶段交叉 ----------
print("\n## 喜欢歌单 vs 各阶段歌单 重叠（按喜欢歌单占比）")
for p in meta:
    ids = {s["id"] for s in load(f"playlist-{p['id']}.json")["songs"]}
    inter = ids & liked_ids
    print(f"  {p['name'][:18]:18s} {len(ids):5d} tracks, ∩liked={len(inter):5d} ({len(inter)/len(ids)*100:.0f}%)")
