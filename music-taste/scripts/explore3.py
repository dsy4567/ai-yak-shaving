#!/usr/bin/env python3
"""Exploratory v3: validate mtime as real end-time anchor (backup copy)."""
import hashlib
import re
import sys
from pathlib import Path
from collections import Counter
from datetime import datetime, timedelta

sys.path.insert(0, str(Path(__file__).parent))
from parse_logs import parse_name  # noqa

ROOT = Path("/home/dsy/Projects/temp/music-taste")
LIVE = Path("/home/dsy/rpi-tools/data/logs")
BACK = ROOT / "rpi-tools_dataBackup/logs"
LINE_RE = re.compile(r"^([IWE]): \[(-?\d+)\](?: \[([^\]]+)\])? ?(.*)$")
API_RE = re.compile(r"^网易云音乐 API 已加载, 用时 (\d+) ms$")
CFG = "正在从 data/config.js"

recs = {}
for tag, d in (("backup", BACK), ("live", LIVE)):
    if not d.exists():
        continue
    for f in d.glob("*.log"):
        h = hashlib.sha1(f.read_bytes()).hexdigest()
        r = recs.setdefault(h, {"name": f.name, "paths": {}, "mtimes": {}})
        r["paths"][tag] = f
        r["mtimes"][tag] = f.stat().st_mtime

rows = []
for h, r in recs.items():
    ft = parse_name(r["name"])
    if ft is None:
        continue
    f = r["paths"].get("backup") or r["paths"].get("live")
    runs = []
    cur = None
    for raw in f.read_text(errors="replace").splitlines():
        m = LINE_RE.match(raw)
        if not m:
            continue
        ms = int(m.group(2)); msg = m.group(4); mod = m.group(3) or ""
        if CFG in msg:
            cur = {"ms": [ms], "last": ms, "api": None, "net": 0}
            runs.append(cur)
            continue
        if cur is None:
            continue
        cur["ms"].append(ms); cur["last"] = ms
        if mod == "网易云音乐":
            mm = API_RE.match(msg)
            if mm:
                cur["api"] = int(mm.group(1))
        if ("已更新听歌历史" in msg or "登录成功" in msg or "已登录" in msg
                or msg.startswith("开始下载") or "下载完成" in msg):
            cur["net"] += 1
    if not runs:
        continue
    last = runs[-1]
    nominal_end = ft + timedelta(milliseconds=last["last"])
    row = {"name": r["name"], "n_runs": len(runs), "ft": ft,
           "nominal_end": nominal_end, "last_api": last["api"],
           "last_net": last["net"], "mtimes": r["mtimes"],
           "api_max": max((x["api"] or 0) for x in runs)}
    for tag, mt in r["mtimes"].items():
        row["d_" + tag] = (mt - nominal_end.timestamp()) / 86400
    rows.append(row)

for tag in ("backup", "live"):
    ds = [r["d_" + tag] for r in rows if "d_" + tag in r]
    print(tag, "n=", len(ds),
          "<-1d:", sum(1 for d in ds if d < -1),
          "0-1h:", sum(1 for d in ds if -1 <= d < 1/24),
          "1h-1d:", sum(1 for d in ds if 1/24 <= d < 1),
          "1-30d:", sum(1 for d in ds if 1 <= d < 30),
          "30-400d:", sum(1 for d in ds if 30 <= d < 400),
          ">400d:", sum(1 for d in ds if d >= 400))

# Cross-check: for files with an api jump, is d_backup close to that jump?
print("\nfiles with api jump > 1h, compare d_backup (days):")
n = 0
for r in sorted([x for x in rows if x["api_max"] > 3600000],
                key=lambda x: -x["api_max"]):
    if "d_backup" not in r:
        continue
    print(f"  {r['name']} runs={r['n_runs']} api_d={r['api_max']/86400000:.2f} "
          f"d_backup={r['d_backup']:.2f} d_live={r.get('d_live', float('nan')):.2f}")
    n += 1
    if n >= 12:
        break

# Distribution of d_backup by year of nominal start
print("\nd_backup median-ish by nominal year:")
for y in (2024, 2025, 2026):
    ds = sorted(r["d_backup"] for r in rows if r["ft"].year == y and "d_backup" in r)
    if ds:
        print(" ", y, "n=", len(ds), "p10=%.2f p50=%.2f p90=%.2f" % (
            ds[len(ds)//10], ds[len(ds)//2], ds[len(ds)*9//10]))
