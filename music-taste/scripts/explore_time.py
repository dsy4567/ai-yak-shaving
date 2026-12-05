#!/usr/bin/env python3
"""Exploratory: detect clock jumps / stale clocks in rpi-tools runs."""
import re, sys
from pathlib import Path
from datetime import datetime
from collections import Counter, defaultdict

sys.path.insert(0, str(Path(__file__).parent))
from parse_logs import parse_name  # noqa

ROOT = Path("/home/dsy/Projects/temp/music-taste")
DIRS = [Path("/home/dsy/rpi-tools/data/logs"), ROOT / "rpi-tools_dataBackup/logs"]
LINE_RE = re.compile(r"^([IWE]): \[(-?\d+)\](?: \[([^\]]+)\])? ?(.*)$")
API_RE = re.compile(r"^网易云音乐 API 已加载, 用时 (\d+) ms$")
CFG = "正在从 data/config.js"

runs = []
for d in DIRS:
    if not d.exists():
        continue
    for f in sorted(d.glob("*.log")):
        ft = parse_name(f.name)
        if ft is None:
            continue
        cur = None
        for ln, raw in enumerate(f.read_text(errors="replace").splitlines(), 1):
            m = LINE_RE.match(raw)
            if not m:
                continue
            ms = int(m.group(2)); mod = m.group(3) or ""; msg = m.group(4)
            if CFG in raw:
                cur = {"file": str(f), "dir": str(d), "name": f.name, "ft": ft,
                       "run": (cur["run"] + 1) if cur else 1,
                       "ms": [], "api": None, "net": [], "first_ms": ms,
                       "last_ms": ms, "mt": f.stat().st_mtime}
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
            if ("已登录" in msg or "登录成功" in msg or "已更新听歌历史" in msg
                    or "download_start" in msg or msg.startswith("开始下载")):
                cur["net"].append(ms)

print("runs", len(runs))
# API load time distribution
vals = [r["api"] for r in runs if r["api"] is not None]
print("api present", len(vals))
big = [v for v in vals if v > 60000]
print("api>60s", len(big), "max", max(vals) if vals else None)
print("api buckets", Counter(">1d" if v > 86400000 else ">1h" if v > 3600000
                            else ">1min" if v > 60000 else "<=1min" for v in vals))

# unexplained gaps while "playing"
def gaps(r, thresh=900000):
    out = []
    ms = r["ms"]
    for a, b in zip(ms, ms[1:]):
        d = b - a
        if d > thresh:
            out.append(d)
    return out

big_gap_runs = [r for r in runs if gaps(r, 1800000)]
print("runs with >30min gap", len(big_gap_runs))

# correlate api huge with gap
for r in sorted(runs, key=lambda x: -(x["api"] or 0))[:10]:
    print(r["name"], "#%d" % r["run"], "api=", r["api"], "maxgap=",
          max(gaps(r, 0) or [0]), "last=", r["last_ms"], "net=", len(r["net"]))
