#!/usr/bin/env python3
"""冷门发掘：把「我认可但没循环」的歌，变成一份可交给同好用的候选清单。

回答的问题：如果另一个人和我口味相似，他应该从哪里开始挖冷门？

把「冷门」拆成四个可以互相印证的信号，再用合作网络补上「人」的维度：

  1. 收藏沉默层   liked 但在这台播放器上 0 次播放（我认可过，只是没听）
  2. 圈内边缘人   12 个 P主 主社群里播放量低、但与核心成员合作紧密的创作者
  3. 低播高完播   播放 2–6 次、至少完整播完 1 次、中位收听 >= 60 秒
  4. 系列非主打   同一专辑/企划里被主打曲遮住、我只播过 1–2 次的歌

合作网络复刻 deep_network.py 的口径（同一份歌词缓存、creative 角色、Louvain seed 42、
最大连通分量上 k=300 的 betweenness），所以需要用带 networkx 的解释器跑：

    ~/pyvenv/bin/python scripts/obscure_discovery.py

输出
  rpi-logs/obscure_candidates.json  结构化结果（分池统计 + 候选清单 + 社区成员）
  rpi-logs/obscure_candidates.csv   扁平清单，按 score 降序，给人和表格用
"""
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import networkx as nx

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "rpi-logs"
LYR = ROOT / "lyrics_sample"
RAW = ROOT / "raw"

sys.path.insert(0, str(ROOT / "scripts"))
from deep_network import parse_credits  # noqa: E402

# deep_network.py 里把 6 个创作角色都算进合作网络；这里沿用，但在「边缘创作者」里
# 只认真正写歌的人，避免把混音棚/母带工程师当成 P主。
CREATIVE = {"作词", "作曲", "编曲", "调教", "混音", "母带", "制作人"}
SONGWRITERS = {"作词", "作曲", "编曲", "调教"}

VOICE_CN = {"洛天依", "言和", "乐正绫", "乐正龙牙", "徵羽摩柯", "墨清弦", "星尘",
            "心华", "赤羽", "苍穹", "诗岸", "海伊", "牧心", "龙牙"}
VOICE_JP = {"初音ミク", "镜音铃", "镜音连", "巡音ルカ", "SeeU", "IA", "重音テト"}
VOICE_ALL = VOICE_CN | VOICE_JP

STUDIO_RE = re.compile(r"@|Studio|studio|Music|Record|索尼|环球|华纳|音乐|工作室|传媒|乐团|合唱", )


def credit_map() -> dict[str, dict[str, list[str]]]:
    """sid -> {role: [names]}，与 deep_network.py 同一套解析。

    不做别名归并：deep_network.json 的社区就是按原始署名算的，归并会改变图的
    节点数（1860）和划分结果，导致两篇文档的圈子对不上。
    """
    manifest = json.load(open(LYR / "manifest.json", encoding="utf-8"))
    out = {}
    for row in manifest:
        sid = str(row["song_id"])
        path = LYR / f"{sid}.lrc"
        if not path.exists():
            continue
        cr = parse_credits(path)
        if not cr:
            continue
        out[sid] = {r: sorted(set(names)) for r, names in cr.items()}
    return out


def primary_producers(cr: dict[str, list[str]]) -> list[str]:
    """作曲优先，缺了退调教，再缺退编曲——和 producers.py 的归属规则一致。"""
    for role in ("作曲", "调教", "编曲"):
        if cr.get(role):
            return cr[role]
    return []


def voice_type(artists: list[str]) -> str:
    joined = " / ".join(artists)
    if any(v in joined for v in VOICE_CN):
        return "中V"
    if any(v in joined for v in VOICE_JP):
        return "日V"
    if not artists:
        return "未知"
    return "真人/其他"


def pop_bucket(p):
    if p is None:
        return "无数据"
    if p < 10:
        return "<10"
    if p < 20:
        return "10-19"
    if p < 40:
        return "20-39"
    if p < 60:
        return "40-59"
    if p < 80:
        return "60-79"
    return "80+"


def is_creator_name(name: str) -> bool:
    return (bool(name) and name not in VOICE_ALL and len(name) <= 20
            and not STUDIO_RE.search(name))


def build_network(song_plays):
    """复刻 deep_network.py 的 co-credit 图：同曲合作的人两两连边，权重=播放。

    节点保留规则相同（播放 >= 60 或至少参与 2 次合作），Louvain seed 42；
    betweenness 只算最大连通分量并抽样 300 个源点，和 deep_network.json 口径一致。
    不同之处：这里保留全部社区和完整成员表，文档只引用前 12 个。
    """
    pair_songs = Counter()
    pair_plays = Counter()
    person_plays = Counter()
    pair_idx = defaultdict(set)

    for sid, cr in CREDITS.items():
        people = set()
        for role in CREATIVE:
            people |= set(cr.get(role, []))
        people = {p for p in people if p}
        if not people:
            continue
        plays = song_plays.get(sid, 0) or 1
        for p in people:
            person_plays[p] += plays
        pl = sorted(people)
        for i in range(len(pl)):
            for j in range(i + 1, len(pl)):
                pair_songs[(pl[i], pl[j])] += 1
                pair_plays[(pl[i], pl[j])] += plays
                pair_idx[pl[i]].add((pl[i], pl[j]))
                pair_idx[pl[j]].add((pl[i], pl[j]))

    keep = {p for p, n in person_plays.items() if n >= 60 or len(pair_idx[p]) >= 2}
    G = nx.Graph()
    for p in sorted(keep):          # 排序，避免 set 迭代顺序让 Louvain 每次划分不同
        G.add_node(p, plays=person_plays[p])
    for (a, b), w in pair_plays.items():
        if a in keep and b in keep:
            G.add_edge(a, b, weight=w, songs=pair_songs[(a, b)])
    if not G.number_of_edges():
        return G, [], {}, {}

    comms = nx.community.louvain_communities(G, weight="weight", seed=42)
    comms = sorted(comms, key=lambda c: -sum(person_plays[p] for p in c))
    membership = {p: ci for ci, c in enumerate(comms) for p in c}
    modularity = nx.community.modularity(G, comms, weight="weight")

    comp = max(nx.connected_components(G), key=len)
    H = G.subgraph(comp)
    k = min(300, H.number_of_nodes())
    btw = nx.betweenness_centrality(H, k=k, weight=None, seed=42)
    return G, comms, membership, {"modularity": modularity, "betweenness": btw,
                                  "person_plays": person_plays}


SONGS = {str(s["song_id"]): s for s in
         (json.loads(l) for l in open(OUT / "songs.jsonl", encoding="utf-8"))
         if s.get("song_id")}
META = {str(k): v for k, v in json.load(open(OUT / "song_meta.json", encoding="utf-8")).items()}
CREDITS = credit_map()
LIKED = json.load(open(RAW / "playlist-7968016922.json", encoding="utf-8"))["songs"]
LIKED_BY_ID = {str(s["id"]): s for s in LIKED}
LIKE_IDS = set(LIKED_BY_ID)


def info_of(sid: str) -> dict:
    """统一 song_meta 与收藏快照两种元数据来源，缺的字段互相补。"""
    m = META.get(sid) or {}
    lk = LIKED_BY_ID.get(sid) or {}
    artists = list(m.get("artists") or []) or [a.get("name") for a in lk.get("artists") or []]
    pop = m.get("pop") if m.get("pop") is not None else lk.get("pop")
    pt = m.get("publishTime") or lk.get("publishTime")
    year = int(pt / 1000 // 86400 // 365.25 + 1970) if pt else None
    dur = (m.get("duration_ms") or lk.get("duration") or 0) / 1000
    return {
        "song_id": sid, "name": m.get("name") or lk.get("name"),
        "artists": [a for a in artists if a], "pop": pop, "year": year,
        "duration_s": dur, "voice_type": voice_type([a for a in artists if a]),
        "album": m.get("album") or (lk.get("album") or {}).get("name"),
        "producers": primary_producers(CREDITS.get(sid, {})),
    }


def main():
    song_plays = {sid: s["plays"] for sid, s in SONGS.items()}
    G, comms, membership, net = build_network(song_plays)
    person_plays = net["person_plays"]
    top_comms = comms[:12]
    top_members = {p: ci for ci, c in enumerate(top_comms) for p in c}

    # 每位创作者真正参与创作的歌（用来判断「边缘人」是否值得介绍）
    writer_songs = defaultdict(set)
    composer_songs = defaultdict(set)
    for sid, cr in CREDITS.items():
        for role in SONGWRITERS:
            for n in cr.get(role, []):
                writer_songs[n].add(sid)
        for n in cr.get("作曲", []):
            composer_songs[n].add(sid)

    # ---------- 池 1：收藏沉默层 ----------
    played = set(SONGS)
    silent = [sid for sid in LIKE_IDS if sid not in played]
    silent_info = [info_of(sid) for sid in silent]
    silent_stats = {
        "liked_total": len(LIKE_IDS),
        "played_liked": len(LIKE_IDS & played),
        "silent_total": len(silent),
        "by_voice": Counter(x["voice_type"] for x in silent_info).most_common(),
        "by_pop": Counter(pop_bucket(x["pop"]) for x in silent_info).most_common(),
        "by_year": sorted(Counter(x["year"] for x in silent_info if x["year"]).items()),
        "top_artists": Counter(a for x in silent_info for a in x["artists"]).most_common(15),
        "cold_subset": sum(1 for x in silent_info
                           if x["voice_type"] == "中V" and (x["pop"] or 100) < 60),
        "cold_lowpop_count": sum(1 for x in silent_info
                                 if x["voice_type"] == "中V" and (x["pop"] or 100) < 20),
        "cold_subset_lowpop": [
            {"song_id": x["song_id"], "name": x["name"], "artists": x["artists"],
             "pop": x["pop"], "year": x["year"]}
            for x in sorted(silent_info, key=lambda y: (y["pop"] if y["pop"] is not None else 100))
            if x["voice_type"] == "中V" and (x["pop"] or 100) < 40
        ][:40],
    }

    # ---------- 池 2：圈内边缘创作者 ----------
    community_rows = []
    edge_people = {}
    for ci, c in enumerate(top_comms):
        members = sorted(c, key=lambda p: -person_plays[p])
        core = members[:10]
        core_set = set(core)
        edge = []
        for p in members:
            if p in core_set or person_plays[p] >= 250:
                continue
            if (not is_creator_name(p) or len(writer_songs.get(p, ())) < 2
                    or not composer_songs.get(p)):
                continue
            weight = 0
            links = []
            for nb in G.neighbors(p):
                if nb in core_set:
                    weight += G[p][nb].get("weight", 0)
                    links.append(nb)
            if links:
                edge.append({"name": p, "plays": person_plays[p],
                             "songs": len(writer_songs[p]),
                             "core_links": sorted(links), "weight": weight})
        edge.sort(key=lambda x: -x["weight"])
        for e in edge[:6]:
            edge_people[e["name"]] = ci
        community_rows.append({
            "id": ci, "size": len(c), "plays": sum(person_plays[p] for p in c),
            "core": [{"name": p, "plays": person_plays[p],
                      "songs": len(writer_songs.get(p, ()))} for p in core[:5]],
            "edge": edge[:6],
        })

    # 每个边缘人「我播得最少」的歌，作为进入他作品的入口
    edge_entries = []
    for name, ci in sorted(edge_people.items(), key=lambda kv: -person_plays[kv[0]]):
        owned = sorted(((sid, song_plays.get(sid, 0)) for sid in writer_songs[name]),
                       key=lambda x: x[1])
        picks = []
        for sid, pl in owned:
            m = info_of(sid)
            if not m["name"]:
                continue
            picks.append({"song_id": sid, "name": m["name"], "plays": pl,
                          "pop": m["pop"], "artists": m["artists"]})
            if len(picks) >= 3:
                break
        edge_entries.append({"producer": name, "community": ci,
                             "plays": person_plays[name],
                             "songs": len(owned), "composer_songs": len(composer_songs[name]),
                             "picks": picks})

    # ---------- 桥接者：跨圈最短路径 ----------
    bridge_rows = []
    for p, b in sorted(net["betweenness"].items(), key=lambda kv: -kv[1]):
        if person_plays.get(p, 0) < 150 or not is_creator_name(p) or p not in writer_songs:
            continue
        owned = sorted(((sid, song_plays.get(sid, 0)) for sid in writer_songs[p]),
                       key=lambda x: x[1])
        picks = []
        seen = set()
        for limit in (2, 5):
            for sid, pl in owned:
                if sid in seen:
                    continue
                m = info_of(sid)
                if not m["name"] or pl > limit:
                    continue
                picks.append({"song_id": sid, "name": m["name"], "plays": pl,
                              "pop": m["pop"]})
                seen.add(sid)
                if len(picks) >= 4:
                    break
            if len(picks) >= 2:
                break
        bridge_rows.append({"name": p, "betweenness": round(b, 4),
                            "community": top_members.get(p),
                            "plays": person_plays[p], "picks": picks})
        if len(bridge_rows) >= 8:
            break

    # ---------- 池 3：低播高完播 ----------
    low_high = []
    for sid, s in SONGS.items():
        pl, fin = s["plays"], s["finished"]
        if not (2 <= pl <= 6 and fin >= 1):
            continue
        info = info_of(sid)
        if info["duration_s"] and info["duration_s"] < 120:
            continue
        med = s.get("listened_median_s") or 0
        if med < 60:
            continue
        if s.get("skip_under_10s", 0) / pl > 0.5:
            continue
        low_high.append({"song_id": sid, "name": s.get("name"),
                         "plays": pl, "finished": fin,
                         "finish_rate": round(fin / pl, 2),
                         "median_s": med, "active_days": s.get("active_days"),
                         "pop": info["pop"], "artists": info["artists"],
                         "producers": info["producers"]})
    low_high.sort(key=lambda x: (-x["finish_rate"], -x["median_s"]))

    # ---------- 池 4：系列非主打 ----------
    series_rows = json.load(open(OUT / "series.jsonl", encoding="utf-8"))["series"]
    merge = [("中华少女", "中华少女Project"), ("妄想症", "妄想症系列"),
             ("现实逃避", "现实逃避Project")]

    def series_of(album):
        if not album:
            return None
        for pat, name in merge:
            if album.startswith(pat):
                return name
        return album

    by_album = defaultdict(list)
    for sid, info in ((sid, info_of(sid)) for sid in META):
        name = series_of(info["album"])
        if name:
            by_album[name].append(sid)
    series_gaps = []
    for row in series_rows:
        members = by_album.get(row["series"]) or []
        if len(members) < 4 or row["plays"] < 40:
            continue
        ranked = sorted(members, key=lambda sid: -song_plays.get(sid, 0))
        head, rest = ranked[0], ranked[1:]
        rest_plays = sum(song_plays.get(sid, 0) for sid in rest)
        if not rest_plays:
            continue
        head_share = song_plays.get(head, 0) / (song_plays.get(head, 0) + rest_plays)
        thin = [sid for sid in rest if 0 < song_plays.get(sid, 0) <= 2]
        if len(thin) >= 2 and head_share >= 0.35:
            series_gaps.append({
                "series": row["series"], "songs": len(members), "plays": row["plays"],
                "head": {"name": META.get(head, {}).get("name"), "song_id": head,
                         "plays": song_plays.get(head, 0)},
                "head_share": round(head_share, 2),
                "thin_count": len(thin),
                "thin_songs": [{"song_id": sid, "name": META.get(sid, {}).get("name"),
                                "plays": song_plays.get(sid, 0),
                                "pop": META.get(sid, {}).get("pop")} for sid in thin[:6]],
            })
    series_gaps.sort(key=lambda x: -x["head_share"])

    # ---------- 常听 P 主 的库里存货 ----------
    producer_gaps = []
    for row in json.load(open(OUT / "producers.json", encoding="utf-8"))["producers"][:20]:
        p = row["producer"]
        owned = sorted(((sid, song_plays.get(sid, 0)) for sid in writer_songs.get(p, ())),
                       key=lambda x: x[1])
        thin = [(sid, pl) for sid, pl in owned if pl <= 2]
        if not thin:
            continue
        producer_gaps.append({
            "producer": p, "plays": row["plays"], "songs": len(owned),
            "thin": len(thin),
            "examples": [{"song_id": sid, "name": info_of(sid)["name"], "plays": pl,
                          "pop": info_of(sid)["pop"]} for sid, pl in thin[:4]],
        })

    # ---------- 合并候选清单 ----------
    top_producers = {r["producer"] for r in
                     json.load(open(OUT / "producers.json", encoding="utf-8"))["producers"][:60]}
    cand = {}

    def add(sid, tag, bonus, note):
        info = info_of(sid)
        if not info["name"]:
            return
        s = SONGS.get(sid, {})
        pl, fin = s.get("plays", 0), s.get("finished", 0)
        pop = info["pop"]
        if pop is not None and pop >= 60:
            # 平台热度 60+ 不算冷门；这类「我播得少的热门」另写，不混进清单
            return
        if info["duration_s"] and info["duration_s"] < 60:
            return
        # 证据：我真的听过它
        evidence = 0.0
        if fin:
            evidence += 3
        if pl and fin / pl >= 0.5:
            evidence += 1
        if (s.get("listened_median_s") or 0) >= 60:
            evidence += 1
        if s.get("active_days", 0) >= 2:
            evidence += 0.5
        if sid in LIKE_IDS:
            evidence += 0.5
        # 冷门：平台热度低 / 我播得少
        obscurity = (2 if (pop is not None and pop < 20) else
                     1 if (pop is not None and pop < 40) else 0) + (1 if pl <= 2 else 0)
        # 亲和：作者是我常听的
        affinity = max([person_plays.get(p, 0) for p in info["producers"]] or [0])
        aff = 2 if affinity >= 500 else 1 if affinity >= 100 else 0
        # 口味匹配：中 V + 常听 P 主 + 主社群
        taste = (1.5 if info["voice_type"] == "中V" else 0)
        if set(info["producers"]) & top_producers:
            taste += 1
        if any(p in top_members for p in info["producers"]):
            taste += 0.5
        score = round(evidence + obscurity + aff + taste + bonus, 2)

        row = cand.get(sid)
        if row is None:
            cand[sid] = {"song_id": sid, "name": info["name"], "artists": info["artists"],
                         "producers": info["producers"], "pop": pop, "year": info["year"],
                         "plays": pl, "finished": fin, "liked": sid in LIKE_IDS,
                         "score": score, "tags": [tag], "notes": [note]}
        else:
            if tag not in row["tags"]:
                row["tags"].append(tag)
            row["score"] = max(row["score"], score)
            if note not in row["notes"]:
                row["notes"].append(note)

    for x in silent_info:
        if x["voice_type"] == "中V" and (x["pop"] or 100) < 60:
            add(x["song_id"], "收藏未播", 0.5, "收藏里 0 播（日志期内）")
    for e in edge_entries:
        for p in e["picks"]:
            add(p["song_id"], "圈内边缘", 1.0, f"{e['producer']} 是第 {e['community']} 圈的边缘作者")
    for b in bridge_rows:
        for p in b["picks"]:
            add(p["song_id"], "桥接曲", 0.5, f"{b['name']} 介数 {b['betweenness']}")
    for x in low_high[:200]:
        add(x["song_id"], "低播高完播", 1.5, "播得少但完整听完过，中位收听 > 60 秒")
    for g in series_gaps:
        for p in g["thin_songs"]:
            add(p["song_id"], "系列非主打", 0.5, f"《{g['series']}》非主打")

    ranked = sorted(cand.values(), key=lambda x: (-x["score"], -(x["pop"] or 100)))
    top = ranked[:120]

    # ---------- 平台热度这张筛子有多不准 ----------
    pop_songs = Counter()
    pop_plays = Counter()
    for sid, s in SONGS.items():
        b = pop_bucket(info_of(sid)["pop"])
        pop_songs[b] += 1
        pop_plays[b] += s["plays"]

    result = {
        "meta": {
            "songs_total": len(SONGS),
            "songs_with_meta": sum(1 for sid in SONGS if sid in META),
            "songs_with_credits": len(CREDITS),
            "liked_total": len(LIKE_IDS),
            "network_nodes": G.number_of_nodes(),
            "network_edges": G.number_of_edges(),
            "modularity": round(net["modularity"], 3),
            "communities_total": len(comms),
            "communities_top12_sizes": [len(c) for c in top_comms],
            "plays_le1": sum(1 for s in SONGS.values() if s["plays"] <= 1),
            "plays_le2": sum(1 for s in SONGS.values() if s["plays"] <= 2),
            "pop_dist_songs": pop_songs.most_common(),
            "pop_dist_plays": pop_plays.most_common(),
        },
        "silent_liked": silent_stats,
        "communities": community_rows,
        "bridges": bridge_rows,
        "edge_producers": edge_entries,
        "producer_gaps": producer_gaps,
        "low_play_high_finish": {
            "count": len(low_high),
            "by_voice": Counter(info_of(x["song_id"])["voice_type"] for x in low_high).most_common(),
            "by_pop": Counter(pop_bucket(x["pop"]) for x in low_high).most_common(),
            "samples": low_high[:30],
        },
        "series_gaps": series_gaps[:15],
        "candidates": top,
        "tags": Counter(t for x in ranked for t in x["tags"]).most_common(),
    }
    json.dump(result, open(OUT / "obscure_candidates.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    with open(OUT / "obscure_candidates.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["rank", "song_id", "name", "artists", "producers", "pop", "year",
                    "my_plays", "finished", "liked", "score", "tags", "notes"])
        for i, x in enumerate(top, 1):
            w.writerow([i, x["song_id"], x["name"], " / ".join(x["artists"] or []),
                        " / ".join(x["producers"]), x["pop"], x["year"], x["plays"],
                        x["finished"], int(x["liked"]), x["score"], "+".join(x["tags"]),
                        "；".join(x["notes"])])

    print("songs", len(SONGS), "credits", len(CREDITS), "communities", len(comms),
          "modularity", round(net["modularity"], 3))
    print("silent liked", silent_stats["silent_total"], "/", silent_stats["liked_total"],
          "| 中V且pop<60:", silent_stats["cold_subset"])
    print("low-play high-finish", len(low_high), "| series gaps", len(series_gaps),
          "| edge producers", len(edge_entries), "| bridges", len(bridge_rows))
    print("candidates", len(ranked), "tag mix", result["tags"])
    print("--- top 15 ---")
    for x in top[:15]:
        print(f'{x["score"]:>5} {x["name"]} | {" / ".join(x["artists"] or [])} | '
              f'{" / ".join(x["producers"]) or "-"} | pop={x["pop"]} plays={x["plays"]} '
              f'fin={x["finished"]} {x["tags"]}')


if __name__ == "__main__":
    main()
