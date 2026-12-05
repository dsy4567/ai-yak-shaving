#!/usr/bin/env python3
"""Tag every play with presence / listening mode.

presence
  "active"  : within `thr` minutes of a real human action
  "passive" : no human action for `thr` minutes on either side
  thr = 30 min, but 60 min when the local time is 22:00-01:00 (falling asleep)

mode
  "listen"  : part of a chain of >=3 consecutive auto_advance plays
  "browse"  : everything else (the user is flipping through a playlist)

Only `query_song_info` is excluded from human actions: its median gap is 1.4 s
and it fires right after track changes, i.e. it is an automatic announcement.

Output: rpi-logs/play_activity.jsonl  {"run","seq","presence","mode","chain"}
"""
import json
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste/rpi-logs")

HUMAN = {
    "pause", "resume", "volume", "menu_choose", "menu_item_echo", "like_intent",
    "like_add", "switch_playlist", "set_play_mode", "search", "download_menu",
    "download_start", "download_done", "run_custom_command", "power_action",
    "toggle_volume_lock", "set_power_mode", "confirm_delete", "add_to_other_playlist",
    "transport", "more_options", "fix_songs", "camera",
}
HUMAN_CAUSE = {"skip", "rapid_skip", "playlist_switch"}


def load_runs():
    out = {}
    for line in open(ROOT / "runs_timed.jsonl", encoding="utf-8"):
        r = json.loads(line)
        out[r["run_id"]] = r
    return out


def real_of(run, ms):
    segs = run.get("segments")
    if not segs:
        return None
    off = next(s["offset_s"] for s in reversed(segs) if s["from_ms"] <= ms)
    return datetime.fromisoformat(run["nominal_start"]) + timedelta(milliseconds=ms, seconds=off)


def threshold_min(t):
    if t is None:
        return 30
    return 60 if (t.hour >= 22 or t.hour < 1) else 30


def main():
    runs = load_runs()
    by_run = {}
    for line in open(ROOT / "actions.jsonl", encoding="utf-8"):
        a = json.loads(line)
        by_run.setdefault(a["run"], []).append(a)

    out = []
    for rid, acts in by_run.items():
        r = runs.get(rid, {})
        # real time per action; None when the run has no corrected timeline
        for a in acts:
            a["real"] = real_of(r, a["t_ms"])
        anchors = [a for a in acts
                   if a["action"] in HUMAN or (a["action"] == "play_track" and a.get("cause") in HUMAN_CAUSE)]
        anchor_t = [a["real"] for a in anchors if a["real"]]

        plays = [a for a in acts if a["action"] == "play_track"]
        # chain of consecutive auto_advance plays
        chain, chains = 0, {}
        for a in plays:
            if a.get("cause") == "auto_advance":
                chain += 1
            else:
                chain = 0
            chains[a["seq"]] = chain
        # run lengths, so that short chains do not count as "listen"
        run_len = {}
        i = 0
        while i < len(plays):
            j = i
            while j + 1 < len(plays) and plays[j + 1].get("cause") == "auto_advance":
                j += 1
            if chains[plays[j]["seq"]] >= 3:
                for k in range(i, j + 1):
                    run_len[plays[k]["seq"]] = chains[plays[j]["seq"]]
            i = j + 1

        for a in plays:
            presence = "unknown"
            if a["real"] and anchor_t:
                before = [t for t in anchor_t if t <= a["real"]]
                after = [t for t in anchor_t if t >= a["real"]]
                thr = timedelta(minutes=threshold_min(a["real"]))
                gap_b = (a["real"] - before[-1]) if before else timedelta(days=999)
                gap_a = (after[0] - a["real"]) if after else timedelta(days=999)
                presence = "active" if min(gap_b, gap_a) <= thr else "passive"
            out.append({
                "run": rid, "seq": a["seq"], "presence": presence,
                "mode": "listen" if a["seq"] in run_len else "browse",
                "chain": run_len.get(a["seq"], 0),
            })

    with open(ROOT / "play_activity.jsonl", "w", encoding="utf-8") as f:
        for o in out:
            f.write(json.dumps(o) + "\n")

    from collections import Counter
    c = Counter((o["presence"], o["mode"]) for o in out)
    print(f"plays {len(out)}")
    for k, v in sorted(c.items()):
        print(f"  {k[0]:<8}{k[1]:<8}{v:>7} {v/len(out)*100:5.1f}%")


if __name__ == "__main__":
    main()
