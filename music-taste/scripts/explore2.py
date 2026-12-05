#!/usr/bin/env python3
"""Exploratory v2: dedupe logs, measure per-run clock error signals."""
import hashlib
import re
import sys
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime, timedelta

sys.path.insert(0, str(Path(__file__).parent))
from parse_logs import parse_name  # noqa

ROOT = Path("/home/dsy/Projects/temp/music-taste")
DIRS = [Path("/home/dsy/rpi-tools/data/logs"), ROOT / "rpi-tools_dataBackup/logs"]
LINE_RE = re.compile(r"^([IWE]): \[(-?\d+)\](?: \[([^\]]+)\])? ?(.*)$")
API_RE = re.compile(r"^网易云音乐 API 已加载, 用时 (\d+) ms$")
CFG = "正在从 data/config.js"

files = {}
for d in DIRS:
    for f in sorted(d.glob("*.log")):
        h = hashlib.sha1(f.read_bytes()).hexdigest()
        rec = files.setdefault(h, {"path": f, "name": f.name, "mtime": f.stat().st_mtime,
                                   "mtimes": [], "dirs": []})
        rec["mtimes"].append(f.stat().st_mtime)
        rec["dirs"].append(str(d))
print("unique files", len(files))

runs = []
for h, rec in files.items():
    ft = parse_name(rec["name"])
    if ft is None:
        print("bad name", rec["name"]); continue
    cur = None
    for raw in rec["path"].read_text(errors="replace").splitlines():
        m = LINE_RE.match(raw)
        if not m:
            continue
        ms = int(m.group(2)); mod = m.group(3) or ""; msg = m.group(4)
        if CFG in msg:
            cur = {"hash": h, "name": rec["name"], "mtimes": rec["mtimes"],
                   "ft": ft, "run": (cur["run"] + 1) if cur else 1,
                   "ms": [ms], "api": None, "net": 0, "first_ms": ms, "last_ms": ms}
            runs.append(cur)
            continue
        if cur is None:
            continue
        cur["ms"].append(ms)
        cur["last_ms"] = ms
        if mod == "网易云音乐":
            mm = API_RE.match(msg)
            if mm:
                cur["api"] = int(mm.group(1))
        if ("已更新听歌历史" in msg or "登录成功" in msg or "已登录" in msg
                or msg.startswith("开始下载") or "下载完成" in msg):
            cur["net"] += 1

print("runs", len(runs))
api = [r["api"] for r in runs if r["api"] is not None]
print("api", len(api), Counter(">1d" if v > 86400000 else ">1h" if v > 3600000 else ">60s" if v > 60000 else "ok" for v in api))

def maxgap(r):
    ms = r["ms"]
    return max((b - a for a, b in zip(ms, ms[1:])), default=0)

for r in runs:
    r["maxgap"] = maxgap(r)
    r["dur"] = r["last_ms"] - r["first_ms"]

print("run with api>60s:", sum(1 for r in runs if (r["api"] or 0) > 60000))
print("run with api>1h:", sum(1 for r in runs if (r["api"] or 0) > 3600000))
print("net runs:", sum(1 for r in runs if r["net"]))
print("net & no jump:", sum(1 for r in runs if r["net"] and (r["api"] or 0) <= 60000))
print("no net & no jump:", sum(1 for r in runs if not r["net"] and (r["api"] or 0) <= 60000))

# mtime delta for last run of each file
mt = []
for r in runs:
    if r["run"] != max(x["run"] for x in runs if x["hash"] == r["hash"]):
        continue
    ft = r["ft"]
    nominal_end = ft + timedelta(milliseconds=r["last_ms"])
    for m in r["mtimes"]:
        d = (m - nominal_end.timestamp())
        mt.append((d, r["name"], r["run"], r["net"], r["api"]))
print("last-run mtime deltas:", len(mt))
for lo, hi, lbl in [(-3600, 3600, "<1h"), (3600, 86400, "1h-1d"), (86400, 7*86400, "1-7d"),
                    (7*86400, 60*86400, "1-60d"), (60*86400, 400*86400, "60-400d"),
                    (400*86400, 10**12, ">400d")]:
    print(" ", lbl, sum(1 for d, *_ in mt if lo <= d < hi))
print("negative:", sum(1 for d, *_ in mt if d < -3600))

# check correlation: for runs with api>60s, mtime delta vs api
print("\nsample jump runs (api>1h):")
for r in sorted([x for x in runs if (x["api"] or 0) > 3600000], key=lambda x: -(x["api"]))[:8]:
    ft = r["ft"]
    nominal_end = ft + timedelta(milliseconds=r["last_ms"])
    ds = [round((m - nominal_end.timestamp()) / 86400, 2) for m in r["mtimes"]]
    print(f"  {r['name']}#{r['run']} api_d={r['api']/86400000:.2f} run_d={r['dur']/86400000:.2f} "
          f"mtime_delta_d={ds} net={r['net']}")
