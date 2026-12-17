#!/usr/bin/env python3
"""查询：在 build_network.py 产出的关系图上做任意人物关系查询。

前置：`~/pyvenv/bin/python scripts/build_network.py` 生成 `raw/network/graph.json`。

子命令（默认 JSON，加 `--format md` 出 Markdown）：
  node      --name 鬼面P                      人物卡片
  neighbors --name 鬼面P --top 20 [--depth 2] [--roles composer,tuner] [--min-songs 2]
  edge      --a Creuzer --b TENKO             两人的直接合作
  path      --a 鬼面P --b Soda纯白             最短合作链
  community --id 0 | --name 鬼面P              同社区成员
  bridge    [--top 15]                         介数最高的桥接者
  org       --name HOYO-MiX                    同属某团体的人
  search    --pattern 洛                       按名字片段找人
  report    --name Creuzer [--depth 2]          人读版 Markdown 片段

示例：
  ~/pyvenv/bin/python scripts/query_network.py neighbors --name 鬼面P --top 10 --format md
"""
import argparse
import collections
import json
import pathlib
import sqlite3
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import name_norm

ROOT = pathlib.Path(__file__).resolve().parent.parent
GRAPH = ROOT / "raw" / "network" / "graph.json"
DB = ROOT / "raw" / "meta.sqlite3"


class Graph:
    def __init__(self, path):
        if not path.exists():
            raise SystemExit(
                f"缺少 {path}，先运行 ~/pyvenv/bin/python scripts/build_network.py"
            )
        data = json.loads(path.read_text(encoding="utf-8"))
        self.meta = data.get("meta") or {}
        self.nodes = {node["name"]: node for node in data.get("nodes") or []}
        self.edges = data.get("edges") or []
        self.adj = collections.defaultdict(list)
        for edge in self.edges:
            self.adj[edge["a"]].append(edge)
            self.adj[edge["b"]].append(edge)
        self.by_norm = collections.defaultdict(list)
        for name in self.nodes:
            self.by_norm[name_norm.normalize_name(name)].append(name)

    def resolve(self, query):
        if not query:
            return []
        if query in self.nodes:
            return [query]
        hits = self.by_norm.get(name_norm.normalize_name(query)) or []
        if hits:
            return hits
        needle = query.casefold()
        return [name for name in self.nodes if needle in name.casefold()][:20]

    def edge_between(self, a, b):
        for edge in self.adj.get(a, []):
            if (edge["a"] == b) or (edge["b"] == b):
                return edge
        return None

    def partners(self, name):
        out = []
        for edge in self.adj.get(name, []):
            other = edge["b"] if edge["a"] == name else edge["a"]
            out.append((other, edge))
        return out


def song_names(ids):
    if not ids:
        return {}
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    try:
        marks = ",".join("?" for _ in ids)
        rows = conn.execute(f"SELECT id, name FROM songs WHERE id IN ({marks})", list(ids))
        return {str(song_id): name for song_id, name in rows}
    finally:
        conn.close()


def emit(payload, fmt, md_builder=None):
    if fmt == "md" and md_builder:
        print(md_builder(payload))
        return
    print(json.dumps(payload, ensure_ascii=False, indent=1))


def wrap(query, params, result, meta, extra_notes=None):
    caveats = list(meta.get("caveats") or [])
    if extra_notes:
        caveats = extra_notes + caveats
    return {
        "query": query,
        "params": params,
        "coverage": {
            "songs_with_credits": meta.get("songs_with_credits"),
            "people": meta.get("people"),
            "generated_at": meta.get("generated_at"),
        },
        "result": result,
        "caveats": caveats,
    }


def resolve_or_fail(graph, name):
    hits = graph.resolve(name)
    if not hits:
        raise SystemExit(f"找不到「{name}」，可以先用 search --pattern 片段 查")
    return hits


def cmd_node(graph, args):
    hits = resolve_or_fail(graph, args.name)
    if len(hits) > 1 and args.name not in graph.nodes:
        return wrap("node", {"name": args.name}, {"candidates": hits}, graph.meta,
                    [f"「{args.name}」命中多个节点，未做唯一匹配"])
    node = dict(graph.nodes[hits[0]])
    node["partner_count"] = len(graph.partners(hits[0]))
    return wrap("node", {"name": hits[0]}, node, graph.meta)


def cmd_neighbors(graph, args):
    hits = resolve_or_fail(graph, args.name)
    if len(hits) > 1 and args.name not in graph.nodes:
        return wrap("neighbors", {"name": args.name}, {"candidates": hits}, graph.meta,
                    ["名字命中多个节点，先确定是哪一个"])
    center = hits[0]
    roles = set(filter(None, (args.roles or "").split(",")))
    rows = []
    for other, edge in graph.partners(center):
        if edge["n"] < args.min_songs:
            continue
        if roles and not (roles & set(edge["roles"])):
            continue
        rows.append(
            {
                "name": other,
                "shared_songs": edge["n"],
                "plays": edge["plays"],
                "roles": edge["roles"],
                "community": graph.nodes[other]["community"],
            }
        )
    rows.sort(key=lambda item: (-item["shared_songs"], -item["plays"]))
    if args.depth >= 2:
        hop = {center: 0}
        frontier = [center]
        for depth in range(1, args.depth + 1):
            nxt = []
            for node in frontier:
                for other, _ in graph.partners(node):
                    if other not in hop:
                        hop[other] = depth
                        nxt.append(other)
            frontier = nxt
        # 一跳已由 rows 展示；直接合作者无论是否被 roles/min_songs 过滤掉，都不再重复进 second_hop
        seen = {other for other, _ in graph.partners(center)}
        extra = [
            {"name": name, "hops": dist, "community": graph.nodes[name]["community"],
             "plays": graph.nodes[name]["plays"]}
            for name, dist in hop.items() if dist > 1 and name not in seen
        ]
        extra.sort(key=lambda item: (item["hops"], -item["plays"]))
        return wrap(
            "neighbors",
            {"name": center, "depth": args.depth, "top": args.top, "roles": sorted(roles)},
            {"direct": rows[: args.top], "second_hop": extra[: args.top]},
            graph.meta,
        )
    return wrap(
        "neighbors",
        {"name": center, "top": args.top, "roles": sorted(roles), "min_songs": args.min_songs},
        rows[: args.top],
        graph.meta,
    )


def cmd_edge(graph, args):
    a_hits = resolve_or_fail(graph, args.a)
    b_hits = resolve_or_fail(graph, args.b)
    if len(a_hits) > 1 or len(b_hits) > 1:
        return wrap("edge", {"a": args.a, "b": args.b},
                    {"candidates": {"a": a_hits, "b": b_hits}}, graph.meta,
                    ["名字命中多个节点，先确定双方"])
    edge = graph.edge_between(a_hits[0], b_hits[0])
    if not edge:
        common = sorted({o for o, _ in graph.partners(a_hits[0])} &
                        {o for o, _ in graph.partners(b_hits[0])})
        return wrap("edge", {"a": a_hits[0], "b": b_hits[0]},
                    {"linked": False, "common_neighbors": common[:20]}, graph.meta,
                    ["两人没有直接合作，可看 common_neighbors 或走 path"])
    names = song_names(edge["songs"])
    detail = dict(edge)
    detail["song_names"] = [names.get(sid, sid) for sid in edge["songs"]]
    return wrap("edge", {"a": a_hits[0], "b": b_hits[0]}, detail, graph.meta)


def cmd_path(graph, args):
    a_hits = resolve_or_fail(graph, args.a)
    b_hits = resolve_or_fail(graph, args.b)
    if len(a_hits) > 1 or len(b_hits) > 1:
        return wrap("path", {"a": args.a, "b": args.b},
                    {"candidates": {"a": a_hits, "b": b_hits}}, graph.meta,
                    ["名字命中多个节点，先确定双方"])
    start, goal = a_hits[0], b_hits[0]
    previous = {start: None}
    queue = collections.deque([start])
    while queue:
        current = queue.popleft()
        if current == goal or len(previous) > 200000:
            break
        for other, _ in graph.partners(current):
            if other not in previous:
                previous[other] = current
                queue.append(other)
    if goal not in previous:
        return wrap("path", {"a": start, "b": goal}, {"linked": False}, graph.meta)
    chain = [goal]
    while previous[chain[-1]]:
        chain.append(previous[chain[-1]])
    chain.reverse()
    steps = []
    for left, right in zip(chain, chain[1:]):
        edge = graph.edge_between(left, right)
        steps.append({"from": left, "to": right, "shared_songs": edge["n"],
                      "roles": edge["roles"]})
    return wrap("path", {"a": start, "b": goal},
                {"hops": len(chain) - 1, "chain": chain, "steps": steps}, graph.meta)


def cmd_community(graph, args):
    if args.name:
        hits = resolve_or_fail(graph, args.name)
        if len(hits) > 1:
            return wrap("community", {"name": args.name}, {"candidates": hits}, graph.meta)
        community = graph.nodes[hits[0]]["community"]
    else:
        community = args.id
    members = [node for node in graph.nodes.values() if node["community"] == community]
    members.sort(key=lambda item: -item["plays"])
    return wrap(
        "community",
        {"id": community, "top": args.top},
        [{"name": node["name"], "plays": node["plays"], "songs": node["songs"],
          "roles": node["roles"], "orgs": node["orgs"]} for node in members[: args.top]],
        graph.meta,
        [f"该社区共 {len(members)} 人，这里只返回前 {args.top}"],
    )


def cmd_bridge(graph, args):
    rows = [
        {"name": node["name"], "betweenness": node["betweenness"], "plays": node["plays"],
         "community": node["community"], "songs": node["songs"]}
        for node in graph.nodes.values() if node["betweenness"] > 0
    ]
    rows.sort(key=lambda item: -item["betweenness"])
    return wrap("bridge", {"top": args.top}, rows[: args.top], graph.meta)


def cmd_org(graph, args):
    needle = args.name.casefold()
    rows = [
        {"name": node["name"], "plays": node["plays"], "orgs": node["orgs"],
         "community": node["community"]}
        for node in graph.nodes.values()
        if any(needle in org.casefold() for org in node["orgs"])
    ]
    rows.sort(key=lambda item: -item["plays"])
    return wrap("org", {"name": args.name}, rows[: args.top], graph.meta,
                ["团体信息来自署名括号，已被归一剥离，这里只做反查"])


def cmd_search(graph, args):
    needle = args.pattern.casefold()
    rows = [
        {"name": node["name"], "plays": node["plays"], "songs": node["songs"],
         "community": node["community"], "orgs": node["orgs"]}
        for name, node in graph.nodes.items() if needle in name.casefold()
    ]
    rows.sort(key=lambda item: -item["plays"])
    return wrap("search", {"pattern": args.pattern}, rows[: args.top], graph.meta)


def md_report(payload):
    node = payload["result"]
    if "candidates" in node:
        return "命中多个候选：\n" + "\n".join(f"- {c}" for c in node["candidates"])
    lines = [f"### {node['name']}", ""]
    roles = "、".join(f"{role}×{count}" for role, count in
                      sorted(node["roles"].items(), key=lambda kv: -kv[1]))
    lines.append(f"- 共同署名歌曲：{node['songs']} 首，累计播放：{node['plays']}")
    lines.append(f"- 角色：{roles or '—'}")
    lines.append(f"- 社区：社区 {node['community']}；介数：{node['betweenness']}；合作人数：{node['partner_count']}")
    if node.get("orgs"):
        lines.append(f"- 团体标注：{'、'.join(node['orgs'])}")
    if node.get("voices"):
        lines.append(f"- 涉及声库：{'、'.join(node['voices'])}")
    lines.append("")
    lines.append("> 口径：" + "；".join(payload["caveats"][:3]))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="任意人物关系查询")
    ap.add_argument("--graph", default=str(GRAPH))
    ap.add_argument("--format", choices=["json", "md"], default="json")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("node")
    p.add_argument("--name", required=True)
    p.set_defaults(func=cmd_node, md=md_report)

    p = sub.add_parser("neighbors")
    p.add_argument("--name", required=True)
    p.add_argument("--top", type=int, default=20)
    p.add_argument("--depth", type=int, default=1, choices=[1, 2])
    p.add_argument("--roles", default="", help="逗号分隔，如 composer,tuner")
    p.add_argument("--min-songs", type=int, default=1, dest="min_songs")
    p.set_defaults(func=cmd_neighbors)

    p = sub.add_parser("edge")
    p.add_argument("--a", required=True)
    p.add_argument("--b", required=True)
    p.set_defaults(func=cmd_edge)

    p = sub.add_parser("path")
    p.add_argument("--a", required=True)
    p.add_argument("--b", required=True)
    p.set_defaults(func=cmd_path)

    p = sub.add_parser("community")
    p.add_argument("--id", type=int)
    p.add_argument("--name")
    p.add_argument("--top", type=int, default=30)
    p.set_defaults(func=cmd_community)

    p = sub.add_parser("bridge")
    p.add_argument("--top", type=int, default=15)
    p.set_defaults(func=cmd_bridge)

    p = sub.add_parser("org")
    p.add_argument("--name", required=True)
    p.add_argument("--top", type=int, default=30)
    p.set_defaults(func=cmd_org)

    p = sub.add_parser("search")
    p.add_argument("--pattern", required=True)
    p.add_argument("--top", type=int, default=30)
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("report")
    p.add_argument("--name", required=True)
    p.set_defaults(func=cmd_node, md=md_report)

    for parser in sub.choices.values():
        parser.add_argument(
            "--format", choices=["json", "md"], default=None, dest="sub_format",
            help="子命令内也可指定输出格式",
        )

    args = ap.parse_args()
    if args.command == "community" and args.id is None and not args.name:
        raise SystemExit("community 需要 --id 或 --name")
    graph = Graph(pathlib.Path(args.graph))
    payload = args.func(graph, args)
    fmt = args.sub_format or args.format
    emit(payload, fmt, getattr(args, "md", None))


if __name__ == "__main__":
    main()
