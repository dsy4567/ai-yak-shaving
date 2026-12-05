#!/usr/bin/env python3
"""Validate time repair against the user's stated listening windows."""
import gzip
import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"

timed = {}
for line in (OUT / "runs_timed.jsonl").read_text(encoding="utf-8").splitlines():
    r = json.loads(line)
    timed[r["run_id"]] = r

def correct(run, ms):
    base = datetime.fromisoformat(run["nominal_start"])
    off = 0
    for j in run["jumps"]:
        if j["at_ms"] > ms:
            off += j["size_s"]
    return base + timedelta(milliseconds=ms, seconds=off)

# hour buckets
def bucket(dt):
    h = dt.hour + dt.minute / 60
    if 11 + 50/60 <= h < 14: return "11:50-14:00 中午"
    if 19 <= h < 19 + 40/60: return "19:00-19:40 晚自习前"
    if 19 + 40/60 <= h < 22 + 20/60: return "19:40-22:20 晚自习"
    if h >= 22 + 20/60: return "22:20-02:00 宿舍"
    if h < 2: return "22:20-02:00 宿舍"
    if h < 6: return "02:00-06:00 深夜"
    if h < 11 + 50/60: return "06:00-11:50 上午"
    return "14:00-19:00 下午"

WINDOWS = ["11:50-14:00 中午", "19:00-19:40 晚自习前", "19:40-22:20 晚自习",
           "22:20-02:00 宿舍", "02:00-06:00 深夜", "06:00-11:50 上午",
           "14:00-19:00 下午"]

raw, cor, weekdays = Counter(), Counter(), Counter()
n_events = 0
per_state = Counter()
for line in gzip.open(OUT / "events.jsonl.gz", "rt", encoding="utf-8"):
    e = json.loads(line)
    if e["kind"] != "track_start":
        continue
    r = timed.get(e["run"])
    if not r:
        continue
    per_state[r["state"]] += 1
    if r["state"] == "stale":
        continue
    n_events += 1
    base = datetime.fromisoformat(r["nominal_start"])
    raw_dt = base + timedelta(milliseconds=e["ms"])
    cor_dt = correct(r, e["ms"])
    raw[bucket(raw_dt)] += 1
    cor[bucket(cor_dt)] += 1

print("track_start events in high/medium runs:", n_events)
print("by run state:", dict(per_state))
print("\nwindow".ljust(24), "raw%".rjust(7), "corrected%".rjust(11))
for w in WINDOWS:
    print(w.ljust(24), f"{raw[w]/n_events*100:6.1f}", f"{cor[w]/n_events*100:10.1f}")

# year/month distribution after correction
ym = Counter()
for line in gzip.open(OUT / "events.jsonl.gz", "rt", encoding="utf-8"):
    e = json.loads(line)
    if e["kind"] != "track_start":
        continue
    r = timed.get(e["run"])
    if not r or r["state"] == "stale":
        continue
    d = correct(r, e["ms"])
    ym[d.strftime("%Y-%m")] += 1
print("\ncorrected plays per month (high/medium only):")
for k in sorted(ym):
    print(" ", k, ym[k])
