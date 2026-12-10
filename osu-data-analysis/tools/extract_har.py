#!/usr/bin/env python3
"""从浏览器 HAR（osu.ppy.sh 个人主页）提取 JSON 接口数据，只读输入。

用法: python3 tools/extract_har.py <xxx.har> [输出目录]
输出:
  data/raw/online/{most_played,favourite,best_mania,best_osu,historical_*,
                    beatmaps_*,top_ranks_*,recent_*,kudosu}.json
  data/raw/online/html/*.html（个人主页，供后续补 pp/排名）
  data/raw/online/index.json
"""
import base64
import json
import os
import re
import sys


def offset_of(url):
    m = re.search(r"offset=(\d+)", url)
    return int(m.group(1)) if m else 0


def body(entry):
    c = entry["response"]["content"]
    t = c.get("text", "")
    if c.get("encoding") == "base64":
        return base64.b64decode(t).decode("utf-8", "replace")
    return t


def groups(entries):
    by_url = {}
    for e in entries:
        by_url[e["request"]["url"]] = e

    def pick(pattern):
        return [(u, e) for u, e in by_url.items() if pattern in u]

    out = {}
    for name, pat in [
        ("most_played", "/beatmapsets/most_played?"),
        ("favourite", "/beatmapsets/favourite?"),
        ("best_mania", "/scores/best?mode=mania"),
        ("best_osu", "/scores/best?mode=osu"),
    ]:
        items, seen = [], set()
        for u, e in sorted(pick(pat), key=lambda x: offset_of(x[0])):
            try:
                data = json.loads(body(e))
            except ValueError:
                continue
            if not isinstance(data, list):
                continue
            for it in data:
                if name.startswith("best_"):
                    key = it.get("id")          # score id
                elif name == "most_played":
                    key = it.get("beatmapset", {}).get("id")
                else:
                    key = it.get("id")          # favourite: beatmapset id
                if key in seen:
                    continue
                seen.add(key)
                items.append(it)
        out[name] = items

    for name, pat in [
        ("historical_mania", "/extra-pages/historical?mode=mania"),
        ("historical_osu", "/extra-pages/historical?mode=osu"),
        ("beatmaps_mania", "/extra-pages/beatmaps?mode=mania"),
        ("beatmaps_osu", "/extra-pages/beatmaps?mode=osu"),
        ("top_ranks_mania", "/extra-pages/top_ranks?mode=mania"),
        ("top_ranks_osu", "/extra-pages/top_ranks?mode=osu"),
        ("recent_mania", "/extra-pages/recent_activity?mode=mania"),
        ("recent_osu", "/extra-pages/recent_activity?mode=osu"),
        ("kudosu", "/extra-pages/kudosu"),
    ]:
        hits = pick(pat)
        if hits:
            u, e = hits[0]
            try:
                out[name] = json.loads(body(e))
            except ValueError:
                pass

    html = {}
    for u, e in by_url.items():
        if "text/html" in e["response"]["content"].get("mimeType", ""):
            html[u] = body(e)

    # 首屏补全：个人页首屏走 extra-pages/*，scores/best 的 API 请求从 offset=5 起。
    # top_ranks 的 best 分组就是缺失的前 5 条最佳成绩；beatmaps 的 favourite 分组是缺失的前几个收藏。
    for mode in ("mania", "osu"):
        front = ((out.get(f"top_ranks_{mode}") or {}).get("best") or {}).get("items") or []
        items = out.get(f"best_{mode}") or []
        seen = {it.get("id") for it in items}
        merged = [it for it in front if it.get("id") not in seen] + items
        merged.sort(key=lambda x: -(x.get("pp") or 0))
        out[f"best_{mode}_full"] = merged

    front_fav = ((out.get("beatmaps_mania") or {}).get("favourite") or {}).get("items") or []
    fav = out.get("favourite") or []
    seen = {it.get("id") for it in fav}
    out["favourite_full"] = [it for it in front_fav if it.get("id") not in seen] + fav
    return out, html


def main():
    har = sys.argv[1]
    out_dir = sys.argv[2] if len(sys.argv) > 2 else "data/raw/online"
    os.makedirs(os.path.join(out_dir, "html"), exist_ok=True)
    entries = json.load(open(har))["log"]["entries"]
    data, html = groups(entries)

    for name, obj in data.items():
        with open(os.path.join(out_dir, name + ".json"), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)

    html_index = []
    for i, (u, text) in enumerate(html.items()):
        path = os.path.join(out_dir, "html", "page_%02d.html" % i)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        html_index.append({"url": u, "path": path, "bytes": len(text)})

    with open(os.path.join(out_dir, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"entries": len(entries), "json": {k: len(v) if isinstance(v, list) else "obj"
                                                     for k, v in data.items()},
                   "html": html_index}, f, ensure_ascii=False, indent=1)

    for name, obj in data.items():
        print(name, len(obj) if isinstance(obj, list) else "object")
    print("html pages:", len(html))


if __name__ == "__main__":
    main()
