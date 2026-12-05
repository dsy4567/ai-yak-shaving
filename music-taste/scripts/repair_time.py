#!/usr/bin/env python3
"""Estimate the true wall-clock time of every rpi-tools run.

Background
----------
The Pi has no RTC.  At boot `fake-hwclock` restores the last saved time, which
can be days or months behind reality.  `systemd-timesyncd` corrects it when the
network comes up, and that correction shows up in the logs as a forward jump of
the `[<ms>]` field (which is `Date.now() - D` with `D` fixed at module load).

So for one run:
  real(event) = nominal_start + ms(event) + sum(jump sizes that happen after it)

* before the jump the clock is stale, and the jump size *is* the clock error;
* after the jump the clock is correct, so offset is 0;
* a run with no jump but with network evidence (login / history / download) must
  have been synced before it started -> offset 0;
* a run with no jump and no network evidence is left as a bracket
  [nominal_start, next known-correct time], never a fabricated date.

Outputs `rpi-logs/runs_timed.jsonl` and `rpi-logs/time_report.json`.
"""
import bisect
import gzip
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path
from statistics import median
from collections import Counter, defaultdict

sys.path.insert(0, str(Path(__file__).parent))
from parse_logs import parse_name  # noqa: E402

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"
LOG_DIRS = [Path("/home/dsy/rpi-tools/data/logs"), ROOT / "rpi-tools_dataBackup/logs"]

LINE_RE = re.compile(r"^([IWE]): \[(-?\d+)\](?: \[([^\]]+)\])? ?(.*)$")
API_RE = re.compile(r"^网易云音乐 API 已加载, 用时 (\d+) ms$")
CFG = "正在从 data/config.js"

GAP_JUMP_S = 1800          # a >30 min hole while mpg123 is playing is a clock jump
GAP_REAL_MAX_S = 300       # assume at most 5 min of a real event-loop stall
API_NORMAL_S = 3           # median API load is ~1-4 s
NET_MARKERS = ("登录成功", "已更新听歌历史", "开始下载", "下载完成", "签到成功")


def is_network(msg):
    return any(k in msg for k in NET_MARKERS)


def split_runs(path):
    runs, cur = [], None
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            m = LINE_RE.match(raw)
            if not m:
                continue
            _, ms, module, msg = m.groups()
            ms = int(ms)
            new_proc = (module or "") == "config" and msg.startswith("正在从 data/config.js")
            # a restart whose config line was lost still shows up as ms going backwards
            if cur and ms < cur[-1]["ms"] - 60000:
                new_proc = True
            if new_proc:
                cur = []
                runs.append(cur)
            elif cur is None:
                cur = []
                runs.append(cur)
            cur.append({"ms": ms, "module": module or "", "msg": msg})
    return runs


def choose_files():
    chosen = {}
    for d in LOG_DIRS:
        if not d.exists():
            continue
        for p in sorted(d.glob("*.log")):
            if parse_name(p.name) is None:
                continue
            prev = chosen.get(p.name)
            if prev is None or p.stat().st_size > prev.stat().st_size:
                chosen[p.name] = p
    return sorted((parse_name(n), n, p) for n, p in chosen.items())


def playing_before(evs, i):
    """Was mpg123 playing just before events[i]?"""
    for j in range(i - 1, max(-1, i - 40), -1):
        mod, msg = evs[j]["module"], evs[j]["msg"]
        if mod != "播放器":
            continue
        if msg == "暂停":
            return False
        if msg == "播放" or msg.startswith("正在播放: "):
            return True
    return False


def detect_jumps(evs, api_load_s):
    """Return list of {at_ms, size_s, evidence} clock jumps inside one run."""
    jumps = []
    ms = [e["ms"] for e in evs]
    for i in range(1, len(evs)):
        gap = (ms[i] - ms[i - 1]) / 1000
        if gap <= 0:
            continue
        mod, msg = evs[i]["module"], evs[i]["msg"]
        api_m = API_RE.match(msg) if mod == "网易云音乐" else None
        if api_m and api_load_s[i] is not None and api_load_s[i] > 60:
            jumps.append({"at_ms": ms[i], "size_s": round(api_load_s[i] - API_NORMAL_S),
                          "evidence": "api_load"})
        elif gap > 86400:
            # nobody leaves a paused player untouched for a day; this is a clock step
            jumps.append({"at_ms": ms[i], "size_s": round(gap - 3600),
                          "evidence": "day_gap"})
        elif gap > GAP_JUMP_S and playing_before(evs, i):
            jumps.append({"at_ms": ms[i], "size_s": round(gap - GAP_REAL_MAX_S),
                          "evidence": "playback_gap"})
    return jumps


WINDOWS = [(11 + 50 / 60, 14.0), (19.0, 19 + 40 / 60), (19 + 40 / 60, 22 + 20 / 60),
           (22 + 20 / 60, 26.0), (14.0, 19.0), (26.0, 28.0), (6.0, 11 + 50 / 60)]


def snap_to_window(lo, hi, duration_s=0, horizon_days=3):
    """Earliest time >= lo that lands in one of the user's listening windows
    and still fits before `hi`."""
    limit = lo + timedelta(days=horizon_days)
    if hi and hi < limit:
        limit = hi
    dur = timedelta(seconds=duration_s)
    best = None
    for day in range(horizon_days + 2):
        base = (lo + timedelta(days=day)).replace(hour=0, minute=0, second=0, microsecond=0)
        for start, end in WINDOWS:
            cand = base + timedelta(hours=start)
            if cand < lo or cand > limit:
                continue
            if hi and cand + dur > hi:
                continue
            if best is None or cand < best:
                best = cand
        if best:
            return best
    return lo


def main():
    files = choose_files()
    runs = []
    api_loads = []

    for file_time, name, path in files:
        raw_runs = split_runs(path)
        n_runs = len(raw_runs)
        for run_no, evs in enumerate(raw_runs, 1):
            api_sec = [None] * len(evs)
            for i, e in enumerate(evs):
                if e["module"] == "网易云音乐":
                    m = API_RE.match(e["msg"])
                    if m:
                        api_sec[i] = int(m.group(1)) / 1000
                        api_loads.append(api_sec[i])
            net = sum(1 for e in evs if e["module"] != "config" and is_network(e["msg"]))
            jumps = detect_jumps(evs, api_sec)
            runs.append({
                "file": name, "run_no": run_no, "runs_in_file": n_runs,
                "file_time": file_time, "evs": evs, "api_sec": api_sec,
                "jumps": jumps, "network_events": net,
                "first_ms": evs[0]["ms"] if evs else 0,
                "last_ms": evs[-1]["ms"] if evs else 0,
            })

    normal = median([x for x in api_loads if x < 60]) if api_loads else API_NORMAL_S
    print(f"files={len(files)} runs={len(runs)} median_api_load={normal:.1f}s")

    # ---- initial classification -----------------------------------------
    for r in runs:
        for j in r["jumps"]:
            if j["evidence"] == "api_load":
                j["size_s"] = max(0, j["size_s"])
        r["jump_total_s"] = sum(j["size_s"] for j in r["jumps"])

        def offset_for(m, jumps=r["jumps"]):
            return sum(j["size_s"] for j in jumps if j["at_ms"] > m)

        r["offset_fn"] = offset_for
        r["state"] = "jumped" if r["jump_total_s"] > 60 else "no_jump"
        r["real_duration_s"] = max(0, round(
            (r["last_ms"] - r["first_ms"]) / 1000 - r["jump_total_s"]))

    def set_real(r):
        r["real_start"] = r["file_time"] + timedelta(
            milliseconds=r["first_ms"], seconds=r["offset_fn"](r["first_ms"]))
        # `last_ms` already contains every jump, so the final event has offset 0
        r["real_end"] = r["file_time"] + timedelta(
            milliseconds=r["last_ms"], seconds=r["offset_fn"](r["last_ms"]))

    for r in runs:
        if r["state"] == "jumped":
            set_real(r)
        elif r["network_events"]:
            # A successful API call needs a roughly correct clock (TLS), but it
            # is not proof of an NTP sync -- a month-old clock still passes.
            # The ordering check below throws out the ones that cannot be true.
            r["state"] = "synced"
            set_real(r)
        else:
            r["state"] = "stale"

    by_file = defaultdict(list)
    for r in runs:
        by_file[r["file"]].append(r)

    def demote(r, why):
        r["state"] = "stale"
        r["demoted"] = why
        r["real_start"] = r["real_end"] = None

    # a file is append-only, so run N+1 cannot start before run N ended
    for rs in by_file.values():
        rs.sort(key=lambda r: r["run_no"])
        last_end = None
        for r in rs:
            if r.get("real_start") and last_end and r["real_start"] < last_end - timedelta(minutes=2):
                demote(r, "file_order")
                r["bracket_hint"] = last_end
            if r.get("real_end"):
                last_end = r["real_end"]

    # only one rpi-tools process can run at a time -> no global overlap either
    for _ in range(600):
        known = sorted([r for r in runs if r.get("real_start")], key=lambda r: r["real_start"])
        victim = None
        for a, b in zip(known, known[1:]):
            if b["real_start"] >= a["real_end"]:
                continue
            victim = a if a.get("state") != "jumped" else b
            if a.get("state") == "jumped" and b.get("state") == "jumped":
                victim = a if a["real_duration_s"] < b["real_duration_s"] else b
            break
        if victim is None:
            break
        demote(victim, "global_overlap")

    # ---- bracket every stale run against the anchored timeline ------------
    # The clock is always behind reality, so `real >= nominal`, and only one
    # rpi-tools process may exist at a time.  Therefore the true start is the
    # first instant >= nominal that no anchored run is occupying; the next
    # anchored start is the upper bound.
    anchored = sorted([r for r in runs if r.get("real_start")], key=lambda r: r["real_start"])
    starts = [r["real_start"] for r in anchored]

    for r in runs:
        if r["state"] != "stale":
            continue
        lo = r["file_time"] + timedelta(milliseconds=r["first_ms"])
        if r.get("bracket_hint") and r["bracket_hint"] > lo:
            lo = r["bracket_hint"]
        for _ in range(len(anchored) + 1):
            i = bisect.bisect_right(starts, lo)
            host = next((a for a in reversed(anchored[:i])
                         if a["real_end"] and a["real_end"] > lo), None)
            if host is None:
                break
            lo = host["real_end"]
        hi = starts[bisect.bisect_right(starts, lo)] if bisect.bisect_right(starts, lo) < len(starts) else None
        r["bracket"] = [lo, hi]
        r["bracket_days"] = round((hi - lo).total_seconds() / 86400, 2) if hi else None
        # a run cannot outlast the gap it has to fit in; if it seems to, an
        # undetected clock jump happened inside it, so cap the duration
        r["duration_out"] = r["real_duration_s"]
        if hi and (hi - lo).total_seconds() < r["real_duration_s"]:
            r["duration_out"] = round((hi - lo).total_seconds())
            r["duration_clamped"] = True
        r["estimated_start"] = snap_to_window(lo, hi, r["duration_out"])
        r["estimated_end"] = r["estimated_start"] + timedelta(seconds=r["duration_out"])

    # ---- write ----------------------------------------------------------
    OUT.mkdir(exist_ok=True)
    with open(OUT / "runs_timed.jsonl", "w", encoding="utf-8") as f:
        for r in runs:
            rec = {
                "run_id": f"{r['file']}#{r['run_no']}",
                "file": r["file"], "run_no": r["run_no"],
                "nominal_start": r["file_time"].isoformat(sep=" "),
                "first_ms": r["first_ms"], "last_ms": r["last_ms"],
                "duration_s": r.get("duration_out", r["real_duration_s"]),
                "duration_clamped": r.get("duration_clamped", False),
                "state": r["state"], "network_events": r["network_events"],
                "jumps": r["jumps"], "jump_total_s": r["jump_total_s"],
                "real_start": r.get("real_start").isoformat(sep=" ") if r.get("real_start") else None,
                "real_end": r.get("real_end").isoformat(sep=" ") if r.get("real_end") else None,
                "bracket": [b.isoformat(sep=" ") if b else None for b in r["bracket"]]
                if r.get("bracket") else None,
                "bracket_days": r.get("bracket_days"),
                "estimated_start": r["estimated_start"].isoformat(sep=" ") if r.get("estimated_start") else None,
                "estimated_end": r["estimated_end"].isoformat(sep=" ") if r.get("estimated_end") else None,
                "segments": [
                    {"from_ms": 0, "offset_s": r["offset_fn"](0)},
                    *[{"from_ms": j["at_ms"], "offset_s": r["offset_fn"](j["at_ms"])}
                      for j in r["jumps"]],
                ] if r["state"] != "stale" else None,
            }
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    states = Counter(r["state"] for r in runs)
    hours = defaultdict(float)
    for r in runs:
        hours[r["state"]] += r.get("duration_out", r["real_duration_s"]) / 3600
    total_h = sum(hours.values()) or 1
    report = {
        "files": len(files), "runs": len(runs),
        "median_api_load_s": round(normal, 2),
        "states": states,
        "state_hours": {k: round(v) for k, v in hours.items()},
        "state_hours_pct": {k: round(v / total_h * 100, 1) for k, v in hours.items()},
        "network_runs": sum(1 for r in runs if r["network_events"]),
        "jump_runs": sum(1 for r in runs if r["jumps"]),
        "jump_sizes_days": sorted(
            round(r["jump_total_s"] / 86400, 1) for r in runs if r["jump_total_s"] > 60),
        "stale_bracket_days": Counter(
            "unbounded" if r.get("bracket_days") is None
            else "<1h" if r["bracket_days"] < 1 / 24
            else "1h-1d" if r["bracket_days"] < 1
            else "1-7d" if r["bracket_days"] < 7
            else "7-30d" if r["bracket_days"] < 30
            else ">30d"
            for r in runs if r["state"] == "stale"),
    }
    (OUT / "time_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "jump_sizes_days"},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
