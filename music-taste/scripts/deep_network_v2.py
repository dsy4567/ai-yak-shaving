#!/usr/bin/env python3
"""合作网络 v2：直接读 meta.sqlite3 的 lyrics_credits，替代 deep_network.py 的歌词样本扫描。

与 v1 的差别：
  * 署名来自 `lyrics_credits`（5,839 首，daily/android/pi 三来源），不再扫 lyrics_sample；
  * 角色用 `role_key`（composer/lyricist/arranger/tuner/mixing/mastering/producer）；
  * 人名字母先按 name_norm 归一（去括号团体标注、空格、大小写），再合并人工别名；
  * 只保留 v1 的核心四块：角色排行、共现网络 + Louvain + 跨社区边 + 介数、
    跨声库作者、首次出现扩散。

输入：
  raw/meta.sqlite3                        lyrics_credits / song_artists / artists
  rpi-logs/songs.jsonl                    历史播放数（缺失按 1 次计）
  rpi-logs/actions.jsonl                  播放时间线（扩散分析）
  rpi-logs/runs_timed.jsonl               运行时段与时间校正
  rpi-logs/names_alias_overrides.json     人工别名裁定（可选）

产出：rpi-logs/deep_network_v2.json
运行：~/pyvenv/bin/python scripts/deep_network_v2.py
"""
import argparse
import collections
import datetime
import json
import pathlib
import sqlite3
import statistics
import sys

import networkx as nx

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import name_norm

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "rpi-logs"
DB_PATH = ROOT / "raw" / "meta.sqlite3"
OVERRIDES = OUT / "names_alias_overrides.json"
TARGET = OUT / "deep_network_v2.json"

# 与 v1 保持一致，便于和旧结论对照
VOICE = ["洛天依", "言和", "乐正绫", "乐正龙牙", "徵羽摩柯", "墨清弦", "星尘",
         "心华", "初音ミク", "镜音铃", "镜音连", "巡音ルカ", "赤羽", "苍穹", "诗岸",
         "海伊", "牧心", "SeeU", "IA", "重音テト"]
CREATIVE = {"composer", "lyricist", "arranger", "tuner", "mixing", "mastering", "producer"}
ROLE_LABELS = {
    "composer": "作曲", "lyricist": "作词", "arranger": "编曲", "tuner": "调教",
    "mixing": "混音", "mastering": "母带", "producer": "制作人", "vocal": "演唱",
}


def load_play_counts(path):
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


def load_credits(conn, overrides):
    """返回 song_id -> {role_key: [展示名]}，以及别名合并统计。"""
    counter = collections.Counter()
    raw_rows = []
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
        raw_rows.append((str(song_id), role_key, names, source))
        for name in names:
            counter[name] += 1
    canonical = name_norm.build_canonical(counter)
    merged = sum(1 for name in counter if name_norm.canonical_name(name, canonical, overrides) != name)
    song_roles = collections.defaultdict(lambda: collections.defaultdict(set))
    song_sources = collections.defaultdict(set)
    for song_id, role_key, names, source in raw_rows:
        for name in names:
            display = name_norm.canonical_name(name, canonical, overrides)
            if display:
                song_roles[song_id][role_key].add(display)
        song_sources[song_id].add(source)
    return song_roles, song_sources, merged


def load_segments():
    seg = {}
    path = OUT / "runs_timed.jsonl"
    if not path.exists():
        return seg
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not record.get("nominal_start"):
                continue
            base = datetime.datetime.fromisoformat(record["nominal_start"])
            points = [(s["from_ms"], s["offset_s"]) for s in (record.get("segments") or [])]
            seg[record.get("run_id")] = (base, points)
    return seg


def real_time(seg, run, ms):
    item = seg.get(run)
    if not item:
        return None
    base, points = item
    offset = 0
    for from_ms, offset_s in points:
        if ms >= from_ms:
            offset = offset_s
    return base + datetime.timedelta(milliseconds=ms, seconds=offset)


def build_network(song_roles, plays, artists, people_cap=None):
    person_plays = collections.Counter()
    person_songs = collections.Counter()
    person_voices = collections.defaultdict(set)
    pair_songs = collections.Counter()
    pair_plays = collections.Counter()
    for song_id, roles in song_roles.items():
        people = set()
        for role in CREATIVE:
            people |= roles.get(role) or set()
        if not people:
            continue
        song_plays = plays.get(song_id, 1) or 1
        voices = {v for v in VOICE for a in artists.get(song_id, []) if v in (a or "")}
        for person in people:
            person_plays[person] += song_plays
            person_songs[person] += 1
            person_voices[person] |= voices
        ordered = sorted(people)
        for i in range(len(ordered)):
            for j in range(i + 1, len(ordered)):
                pair_songs[(ordered[i], ordered[j])] += 1
                pair_plays[(ordered[i], ordered[j])] += song_plays

    keep = set()
    for person, total_plays in person_plays.items():
        if total_plays >= 60 or any(person in pair for pair in pair_songs):
            keep.add(person)
    graph = nx.Graph()
    for person in keep:
        graph.add_node(person, plays=person_plays[person], songs=person_songs[person])
    for (a, b), weight in pair_plays.items():
        if a in keep and b in keep:
            graph.add_edge(a, b, weight=weight, songs=pair_songs[(a, b)])
    return graph, person_plays, person_songs, person_voices, pair_songs


def analyse_communities(graph, person_plays, person_voices):
    communities = []
    cross_edges = []
    betweenness = []
    modularity = None
    if not graph.number_of_edges():
        return modularity, communities, cross_edges, betweenness
    comms = nx.community.louvain_communities(graph, weight="weight", seed=42)
    comms = sorted(comms, key=lambda c: -sum(person_plays[p] for p in c))
    membership = {}
    for index, community in enumerate(comms):
        for person in community:
            membership[person] = index
    modularity = round(nx.community.modularity(graph, comms, weight="weight"), 3)
    for index, community in enumerate(comms[:12]):
        members = sorted(community, key=lambda p: -person_plays[p])
        communities.append(
            {
                "id": index,
                "size": len(community),
                "plays": sum(person_plays[p] for p in community),
                "top": [{"name": p, "plays": person_plays[p]} for p in members[:8]],
                "voicebanks": collections.Counter(
                    v for p in community for v in person_voices[p]
                ).most_common(4),
            }
        )
    cross = []
    for a, b, data in graph.edges(data=True):
        if membership[a] != membership[b]:
            cross.append((data["weight"], a, b, membership[a], membership[b]))
    cross.sort(reverse=True)
    cross_edges = [
        {"a": a, "b": b, "plays": w, "ca": ca, "cb": cb} for w, a, b, ca, cb in cross[:20]
    ]
    component = max(nx.connected_components(graph), key=len)
    sub = graph.subgraph(component)
    k = min(300, sub.number_of_nodes())
    scores = nx.betweenness_centrality(sub, k=k, weight=None, seed=42)
    for person, score in sorted(scores.items(), key=lambda kv: -kv[1])[:15]:
        betweenness.append(
            {
                "name": person,
                "betweenness": round(score, 4),
                "plays": person_plays[person],
                "community": membership.get(person),
            }
        )
    return modularity, communities, cross_edges, betweenness


def build_diffusion(song_roles, plays, person_plays):
    seg = load_segments()
    song_people = {}
    for song_id, roles in song_roles.items():
        people = set()
        for role in CREATIVE:
            people |= roles.get(role) or set()
        if people:
            song_people[song_id] = people
    timeline = []
    actions_path = OUT / "actions.jsonl"
    if not actions_path.exists():
        return {"top_pairs": [], "newcomers_after_2025": 0, "with_context_pct": 0,
                "context_median": None, "examples": []}
    with actions_path.open(encoding="utf-8") as f:
        for line in f:
            try:
                action = json.loads(line)
            except json.JSONDecodeError:
                continue
            if action.get("action") != "play_track" or not action.get("song_id"):
                continue
            moment = real_time(seg, action.get("run"), action.get("t_ms"))
            if moment is None:
                continue
            action["_t"] = moment
            action["_sid"] = str(action["song_id"])
            timeline.append(action)
    timeline.sort(key=lambda a: a["_t"])

    first_seen = {}
    for action in timeline:
        for person in song_people.get(action["_sid"], ()):
            first_seen.setdefault(person, action["_t"])

    diff_pairs = collections.Counter()
    examples = []
    stats = {"after_2025": 0, "with_context": 0, "context_sizes": []}
    newcomer_plays = collections.Counter(p for a in timeline for p in song_people.get(a["_sid"], ()))
    for action in timeline:
        for person in song_people.get(action["_sid"], ()):
            if first_seen.get(person) != action["_t"]:
                continue
            if action["_t"] < datetime.datetime(2024, 10, 1):
                continue
            recent = [
                other for other in timeline
                if other["run"] == action["run"] and other["_sid"] != action["_sid"]
                and 0 < (action["_t"] - other["_t"]).total_seconds() <= 1800
            ]
            previous = {
                q for other in recent for q in song_people.get(other["_sid"], ()) if q != person
            }
            for q in previous:
                diff_pairs[(q, person)] += 1
            if action["_t"] >= datetime.datetime(2025, 1, 1):
                stats["after_2025"] += 1
                stats["context_sizes"].append(len(previous))
                if previous:
                    stats["with_context"] += 1
            if previous and action["_t"] >= datetime.datetime(2025, 1, 1) and newcomer_plays[person] >= 100:
                examples.append(
                    {
                        "newcomer": person,
                        "plays": newcomer_plays[person],
                        "t": action["_t"].isoformat(),
                        "song": action.get("song"),
                        "context": sorted(previous)[:8],
                    }
                )
    top_pairs = [
        {"introducer": a, "newcomer": b, "times": n} for (a, b), n in diff_pairs.most_common(25)
    ]
    return {
        "top_pairs": top_pairs,
        "newcomers_after_2025": stats["after_2025"],
        "with_context_pct": round(
            100 * stats["with_context"] / max(1, stats["after_2025"]), 1
        ),
        "context_median": statistics.median(stats["context_sizes"])
        if stats["context_sizes"] else None,
        "examples": sorted(examples, key=lambda x: -x["plays"])[:30],
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--out", default=str(TARGET))
    ap.add_argument("--overrides", default=str(OVERRIDES))
    args = ap.parse_args()

    out_path = pathlib.Path(args.out)
    conn = sqlite3.connect(args.db)
    try:
        overrides = name_norm.load_overrides(args.overrides)
        song_roles, song_sources, merged_aliases = load_credits(conn, overrides)
        artists = load_artists(conn)
    finally:
        conn.close()

    plays = load_play_counts(OUT / "songs.jsonl")
    covered_plays = sum(plays.get(sid, 1) for sid in song_roles)
    people_graph, person_plays, person_songs, person_voices, pair_songs = build_network(
        song_roles, plays, artists
    )

    role_tables = {}
    for role in ("composer", "lyricist", "arranger", "tuner", "mixing", "producer"):
        totals = collections.Counter()
        songs = collections.defaultdict(int)
        for song_id, roles in song_roles.items():
            for person in roles.get(role) or ():
                totals[person] += plays.get(song_id, 1) or 1
                songs[person] += 1
        role_tables[role] = [
            {"name": name, "plays": total, "songs": songs[name]}
            for name, total in totals.most_common(12)
        ]

    modularity, communities, cross_edges, betweenness = analyse_communities(
        people_graph, person_plays, person_voices
    )

    cross_voice = [
        {
            "producer": person,
            "plays": person_plays[person],
            "voicebanks": sorted(voices)[:10],
            "n_voicebanks": len(voices),
        }
        for person, voices in person_voices.items()
        if len(voices) >= 3 and person_plays[person] >= 300
    ]
    cross_voice.sort(key=lambda item: -item["plays"])

    diffusion = build_diffusion(song_roles, plays, person_plays)

    source_counts = collections.Counter()
    for sources in song_sources.values():
        for source in sources:
            source_counts[source] += 1

    payload = {
        "generated_at": datetime.datetime.now(
            datetime.timezone(datetime.timedelta(hours=8))
        ).isoformat(timespec="seconds"),
        "coverage": {
            "songs_with_credits": len(song_roles),
            "songs_with_plays": sum(1 for sid in song_roles if sid in plays),
            "covered_plays": covered_plays,
            "people": len(person_plays),
            "alias_merged_names": merged_aliases,
            "network_nodes": people_graph.number_of_nodes(),
            "network_edges": people_graph.number_of_edges(),
        },
        "source_stats": dict(source_counts),
        "roles": role_tables,
        "network": {
            "modularity": modularity,
            "communities": communities,
            "cross_edges": cross_edges,
            "betweenness": betweenness,
        },
        "diffusion": diffusion,
        "cross_voice": cross_voice[:15],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )

    print("coverage:", json.dumps(payload["coverage"], ensure_ascii=False))
    print("sources:", payload["source_stats"])
    for role in ("composer", "lyricist", "arranger", "tuner", "mixing"):
        top = role_tables[role][:5]
        print(ROLE_LABELS.get(role, role), [(x["name"], x["plays"], x["songs"]) for x in top])
    print("modularity", modularity, "communities", len(communities))
    for community in communities[:3]:
        print(" ", community["id"], community["size"], community["plays"],
              [m["name"] for m in community["top"][:4]])
    print("betweenness:", [(b["name"], b["betweenness"]) for b in betweenness[:6]])
    print("cross_voice:", [(c["producer"], c["n_voicebanks"]) for c in cross_voice[:6]])
    print("diffusion pairs:", [(d["introducer"], d["newcomer"], d["times"])
                               for d in diffusion["top_pairs"][:5]])
    print("落盘：", out_path.relative_to(ROOT))


if __name__ == "__main__":
    main()
