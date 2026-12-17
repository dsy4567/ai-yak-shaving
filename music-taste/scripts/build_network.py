#!/usr/bin/env python3
"""构图：把 lyrics_credits 变成可任意查询的关系图，供 query_network.py 使用。

与 deep_network_v2.py 的分工：
  * v2 = 固定报告视图（角色榜/社区/介数/跨声库/扩散），每轮全量重算；
  * 本脚本 = 一次性构图，落盘 raw/network/graph.json，之后换问题只需查询。

图的口径：
  * 节点 = 有署名的人（唱见/声库「演唱」角色不计入，声库只作为属性 voices）；
  * 边 = 同一首歌里共同出现，权重为共同歌曲数，同时保留 plays / roles / sources / songs；
  * 括号里的团体不建节点，作为节点属性 orgs 保留（如 HOYO-MiX）；
  * 社区用 Louvain（weight=共同歌曲数，seed 固定），介数在最大连通分量上采样 k=300。

运行：~/pyvenv/bin/python scripts/build_network.py [--out raw/network/graph.json]
"""
import argparse
import collections
import datetime
import json
import pathlib
import re
import sqlite3
import sys

import networkx as nx

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import name_norm

ROOT = pathlib.Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "raw" / "meta.sqlite3"
OUT_PATH = ROOT / "raw" / "network" / "graph.json"
OVERRIDES = ROOT / "rpi-logs" / "names_alias_overrides.json"
PLAYS_PATH = ROOT / "rpi-logs" / "songs.jsonl"
VOICE = ["洛天依", "言和", "乐正绫", "乐正龙牙", "徵羽摩柯", "墨清弦", "星尘",
         "心华", "初音ミク", "镜音铃", "镜音连", "巡音ルカ", "赤羽", "苍穹", "诗岸",
         "海伊", "牧心", "SeeU", "IA", "重音テト"]
ORG_RE = re.compile(r"[（(]([^（）()]+)[）)]")
# 「演唱 / 和声 / 原唱」是声音而不是人，不进人物图
SKIP_ROLES = {"vocal", "harmony", "original_vocal"}


def load_song_credits(conn, overrides):
    """song_id -> {role_key: {展示名}}；同时收集每个人的团体标注。"""
    counter = collections.Counter()
    rows = []
    for song_id, role_key, names_json, source in conn.execute(
        "SELECT song_id, role_key, names_json, source FROM lyrics_credits"
    ):
        try:
            names = json.loads(names_json or "[]")
        except json.JSONDecodeError:
            continue
        names = [
            str(n).strip()
            for n in names
            if str(n).strip() and not name_norm.is_junk(str(n))
        ]
        if not names:
            continue
        rows.append((str(song_id), role_key, names, source))
        for name in names:
            counter[name] += 1
    canonical = name_norm.build_canonical(counter)
    song_roles = collections.defaultdict(lambda: collections.defaultdict(set))
    song_sources = collections.defaultdict(set)
    person_orgs = collections.defaultdict(set)
    merged = 0
    for song_id, role_key, names, source in rows:
        for raw in names:
            display = name_norm.canonical_name(raw, canonical, overrides)
            if not display:
                continue
            if display != raw:
                merged += 1
            for org in ORG_RE.findall(raw):
                org = org.strip()
                # 括号里常见声库名（如「Creuzer（言和）」），不是团体
                if org and org not in VOICE and not name_norm.is_junk(org):
                    person_orgs[display].add(org)
            song_roles[song_id][role_key].add(display)
        song_sources[song_id].add(source)
    return song_roles, song_sources, person_orgs, merged


def load_plays(path):
    plays = {}
    if not path.exists():
        return plays
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            song_id = record.get("song_id")
            if song_id:
                plays[str(song_id)] = record.get("plays") or 1
    return plays


def load_artists(conn):
    artists = collections.defaultdict(list)
    for song_id, name in conn.execute(
        "SELECT sa.song_id, a.name FROM song_artists sa JOIN artists a ON a.id = sa.artist_id"
    ):
        if name:
            artists[str(song_id)].append(name)
    return artists


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--out", default=str(OUT_PATH))
    ap.add_argument("--overrides", default=str(OVERRIDES))
    args = ap.parse_args()

    conn = sqlite3.connect(args.db)
    try:
        overrides = name_norm.load_overrides(args.overrides)
        song_roles, song_sources, person_orgs, merged = load_song_credits(conn, overrides)
        artists = load_artists(conn)
    finally:
        conn.close()
    plays = load_plays(PLAYS_PATH)

    node_songs = collections.Counter()
    node_plays = collections.Counter()
    node_roles = collections.defaultdict(collections.Counter)
    node_voices = collections.defaultdict(set)
    edge_songs = collections.defaultdict(set)
    edge_roles = collections.defaultdict(set)
    edge_sources = collections.defaultdict(set)

    for song_id, roles in song_roles.items():
        people = set()
        voices = {v for v in VOICE for a in artists.get(song_id, []) if v in (a or "")}
        for role_key, names in roles.items():
            if role_key in SKIP_ROLES:
                continue
            people |= names
            for person in names:
                node_roles[person][role_key] += 1
        if not people:
            continue
        song_plays = plays.get(song_id, 1) or 1
        for person in people:
            node_songs[person] += 1
            node_plays[person] += song_plays
            node_voices[person] |= voices
        ordered = sorted(people)
        for i in range(len(ordered)):
            for j in range(i + 1, len(ordered)):
                key = (ordered[i], ordered[j])
                edge_songs[key].add(song_id)
                edge_roles[key] |= {r for r in roles if r not in SKIP_ROLES}
                edge_sources[key] |= song_sources.get(song_id, set())

    graph = nx.Graph()
    for person in node_songs:
        graph.add_node(person)
    for (a, b), songs in edge_songs.items():
        graph.add_edge(a, b, weight=len(songs))

    communities = {}
    modularity = None
    component_of = {}
    if graph.number_of_edges():
        comms = nx.community.louvain_communities(graph, weight="weight", seed=42)
        comms = sorted(comms, key=lambda c: -sum(node_plays[p] for p in c))
        for index, community in enumerate(comms):
            for person in community:
                communities[person] = index
        modularity = round(nx.community.modularity(graph, comms, weight="weight"), 3)
        largest = max(nx.connected_components(graph), key=len)
        sub = graph.subgraph(largest)
        scores = nx.betweenness_centrality(sub, k=min(300, sub.number_of_nodes()),
                                          weight=None, seed=42)

    nodes = []
    for person, songs in node_songs.items():
        nodes.append(
            {
                "name": person,
                "songs": songs,
                "plays": node_plays[person],
                "roles": dict(node_roles[person]),
                "community": communities.get(person),
                "betweenness": round(scores.get(person, 0.0), 4) if graph.number_of_edges() else 0.0,
                "voices": sorted(node_voices[person]),
                "orgs": sorted(person_orgs.get(person, ())),
                "degree": graph.degree(person),
            }
        )
    nodes.sort(key=lambda item: -item["plays"])

    edges = []
    for (a, b), songs in edge_songs.items():
        edge_plays = sum(plays.get(sid, 1) or 1 for sid in songs)
        edges.append(
            {
                "a": a,
                "b": b,
                "songs": sorted(songs),
                "n": len(songs),
                "plays": edge_plays,
                "roles": sorted(edge_roles[(a, b)]),
                "sources": sorted(edge_sources[(a, b)]),
            }
        )
    edges.sort(key=lambda item: -item["n"])

    payload = {
        "meta": {
            "generated_at": datetime.datetime.now(
                datetime.timezone(datetime.timedelta(hours=8))
            ).isoformat(timespec="seconds"),
            "songs_with_credits": len(song_roles),
            "songs_with_plays": sum(1 for sid in song_roles if sid in plays),
            "people": len(node_songs),
            "alias_merged": merged,
            "modularity": modularity,
            "nodes": len(nodes),
            "edges": len(edges),
            "caveats": [
                "节点只含歌词署名里的人；演唱/和声/原唱不计入人物",
                "括号里的团体不建节点，记在节点属性 orgs",
                "边权重是共同歌曲数，plays 为这些歌的历史播放数之和",
                "介数为最大连通分量上 k=300 的采样值，不是精确值",
                "介数与社区用共同歌曲数作权重；deep_network_v2 用播放数权重，两边数值不可直接比较",
                "播放数来自 rpi-logs/songs.jsonl，覆盖 4,761/5,839 首，缺失按 1 次计",
            ],
        },
        "nodes": nodes,
        "edges": edges,
    }
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(payload["meta"], ensure_ascii=False))
    print("落盘：", out.relative_to(ROOT), f"{out.stat().st_size / 1024 / 1024:.1f} MB")


if __name__ == "__main__":
    main()
