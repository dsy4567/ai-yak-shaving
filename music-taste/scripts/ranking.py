#!/usr/bin/env python3
"""Listening ranking that removes sleep-time single-track loops.

A run can sit in 单曲循环 with nobody awake; that inflates one song by hundreds
of plays.  Rule: while the player is `passive` (see activity.py) a run of
consecutive plays of the same track counts as ONE listen.

Outputs rpi-logs/ranking.jsonl and prints the top list.
"""
import json
from collections import defaultdict

ROOT = "/home/dsy/Projects/temp/music-taste/rpi-logs"

SONG = {}
for line in open(f"{ROOT}/songs.jsonl", encoding="utf-8"):
    s = json.loads(line)
    SONG[s["key"]] = s

ACT = {(o["run"], o["seq"]): o for o in map(json.loads, open(f"{ROOT}/play_activity.jsonl", encoding="utf-8"))}

# 同一首歌的不同版本：pno-cs 是《光与影的对白》的数字藏品版本（歌词同、音频不同，
# 上传到网易云云盘后拿到 id），合并排名，否则会把「睡眠曲」的真实占比拆成两半。
NAME_ALIAS = {"pno-cs": "光与影的对白"}


def main():
    by_run = defaultdict(list)
    for line in open(f"{ROOT}/actions.jsonl", encoding="utf-8"):
        a = json.loads(line)
        by_run[a["run"]].append(a)

    rows = defaultdict(lambda: {"raw": 0, "eff": 0, "loop": 0, "fin": 0, "repeat_mode": 0})
    dropped = 0
    for rid, acts in by_run.items():
        mode = None
        prev_key, prev_passive = None, False
        for a in acts:
            if a["action"] == "set_play_mode":
                mode = a.get("mode")
                continue
            if a["action"] != "play_track":
                continue
            sid = a.get("song_id")
            key = f"id:{sid}" if sid else f"name:{a.get('song') or ''}"
            o = ACT.get((rid, a["seq"])) or {}
            passive = o.get("presence") == "passive"
            r = rows[key]
            r["raw"] += 1
            if mode == "单曲循环":
                r["repeat_mode"] += 1
            # sleep loop: same track, nobody awake
            if passive and key == prev_key:
                r["loop"] += 1
                dropped += 1
                prev_passive = passive
                continue
            r["eff"] += 1
            if a.get("cause") == "auto_advance" and not (passive and key == prev_key):
                r["fin"] += 1
            prev_key, prev_passive = key, passive

    out = []
    for key, r in rows.items():
        s = SONG.get(key, {})
        out.append({
            "key": key, "name": s.get("name") or key.split(":", 1)[1],
            "raw": r["raw"], "eff": r["eff"], "loop_dropped": r["loop"],
            "finished": r["fin"], "repeat_mode": r["repeat_mode"],
            "active_days": s.get("active_days"), "first": s.get("first"), "last": s.get("last"),
        })
    # 合并别名版本
    merged = {}
    canon_names = set(NAME_ALIAS.values())
    for o in out:
        if o["name"] in NAME_ALIAS or o["name"] in canon_names:
            gkey = ("name", NAME_ALIAS.get(o["name"], o["name"]))
            canon = gkey[1]
        else:
            gkey = ("key", o["key"])
            canon = o["name"]
        t = merged.get(gkey)
        if t is None:
            t = merged[gkey] = {"key": o["key"], "name": canon, "raw": 0, "eff": 0,
                                "loop_dropped": 0, "finished": 0, "repeat_mode": 0,
                                "active_days": 0, "first": o["first"], "last": o["last"],
                                "merged": []}
        if o["name"] != canon and o["name"] not in t["merged"]:
            t["merged"].append(o["name"])
        for k in ("raw", "eff", "loop_dropped", "finished", "repeat_mode"):
            t[k] += o[k]
        t["active_days"] = max(t["active_days"] or 0, o["active_days"] or 0)
        if o["first"] and (not t["first"] or o["first"] < t["first"]):
            t["first"] = o["first"]
        if o["last"] and (not t["last"] or o["last"] > t["last"]):
            t["last"] = o["last"]
    out = sorted(merged.values(), key=lambda x: -x["eff"])
    with open(f"{ROOT}/ranking.jsonl", "w", encoding="utf-8") as f:
        for o in out:
            f.write(json.dumps(o, ensure_ascii=False) + "\n")

    print(f"总播放 {sum(o['raw'] for o in out)}，剔除循环 {dropped}，有效 {sum(o['eff'] for o in out)}")
    print(f"\n{'有效':>5}{'原始':>6}{'剔除':>6}{'播完':>6}{'天数':>5}  {'歌名'}")
    for o in out[:25]:
        print(f"{o['eff']:>5}{o['raw']:>6}{o['loop_dropped']:>6}{o['finished']:>6}"
              f"{str(o['active_days']):>5}  {o['name'][:34]}")
    print("\n剔除量最大的：")
    for o in sorted(out, key=lambda x: -x["loop_dropped"])[:8]:
        if o["loop_dropped"]:
            print(f"  -{o['loop_dropped']:>4} {o['name'][:30]} (原始 {o['raw']})")


if __name__ == "__main__":
    main()
