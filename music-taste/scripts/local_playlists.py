#!/usr/bin/env python3
"""Reconstruct the local custom playlists from the logs.

A custom playlist is a folder under data/customPlaylists/.  Selecting one logs
`menu_choose` with prompt "选择自定义播放列表"; every track played until the
next playlist switch comes from that folder.  The folder contents themselves
are not in the logs, so the track list is a union of what was actually played.

Output: rpi-logs/local_playlists.json
"""
import json
import re
from collections import Counter, defaultdict

ROOT = "/home/dsy/Projects/temp/music-taste/rpi-logs"
EDU = re.compile(r"单词|微课|课|听力|教材|音频")


def main():
    by_run = defaultdict(list)
    for line in open(f"{ROOT}/actions.jsonl", encoding="utf-8"):
        a = json.loads(line)
        by_run[a["run"]].append(a)

    pls = {}
    for rid, acts in by_run.items():
        cur = None
        for a in acts:
            if a["action"] == "menu_choose" and "自定义播放列表" in (a.get("prompt") or ""):
                if a.get("outcome") == "select" and a.get("selected") not in (None, "返回"):
                    cur = a["selected"]
                    p = pls.setdefault(cur, {"name": cur, "items_seen": set(), "songs": Counter(),
                                             "first": None, "last": None, "picks": 0})
                    p["picks"] += 1
                    p["items_seen"] |= set(a.get("items") or []) - {"返回"}
                elif a.get("outcome") == "cancel":
                    cur = None
                continue
            if a["action"] == "menu_choose" and (a.get("prompt") or "") == "选择播放列表" \
                    and a.get("outcome") == "select":
                # 切到网易云歌单 / 全部，本地歌单上下文结束
                cur = None
                continue
            if a["action"] == "play_track":
                # 本地文件没有网易云 id，因此不会有「未更新听歌历史」→ pid 为 null
                local = a.get("pid") is None
                key = cur if (local and cur) else ("未归属" if local else None)
                if key:
                    p = pls.setdefault(key, {"name": key, "items_seen": set(), "songs": Counter(),
                                             "first": None, "last": None, "picks": 0})
                    p["songs"][a.get("song") or "?"] += 1
                    if not p["first"]:
                        p["first"] = a["ts"]

    for p in pls.values():
        plays = sum(p["songs"].values())
        names = list(p["songs"])
        p["n_played_songs"] = len(names)
        p["plays"] = plays
        p["edu_like"] = sum(1 for n in names if EDU.search(n))
        p["numbered"] = sum(1 for n in names if re.match(r"^\d+-", n))
        p["top"] = p["songs"].most_common(5)
        p["items_seen"] = sorted(p["items_seen"])
        del p["songs"]

    with open(f"{ROOT}/local_playlists.json", "w", encoding="utf-8") as f:
        json.dump(sorted(pls.values(), key=lambda x: -x["plays"]), f, ensure_ascii=False, indent=1)

    print(f"{'播放':>6}{'曲目':>5}{'次选':>5}{'教育向':>6}  名称")
    for p in sorted(pls.values(), key=lambda x: -x["plays"]):
        print(f"{p['plays']:>6}{p['n_played_songs']:>5}{p['picks']:>5}{p['edu_like']:>6}  {p['name'][:40]}")
    print("\n总计播放", sum(p["plays"] for p in pls.values()),
          "曲目", sum(p["n_played_songs"] for p in pls.values()))


if __name__ == "__main__":
    main()
