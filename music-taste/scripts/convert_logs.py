#!/usr/bin/env python3
"""Convert rpi-tools session logs into a structured operation trace.

Outputs (rpi-logs/):
  runs.jsonl      one record per process run (a log file may hold several)
  events.jsonl.gz normalized log events
  actions.jsonl   reconstructed user/system actions
  loops.jsonl     pathological playback loops (zero-length / corrupt tracks)

Design notes
------------
* rpi-tools logs effects, never key presses. Each line says *what happened*;
  surrounding lines say *why*.
* `[<ms>]` is milliseconds since module load, not wall clock. The file name
  gives the wall clock at first log, so run start is nominal. fake-hwclock can
  make that stale (see README.md).
* One file may contain several runs (same filename reused); runs are split on
  the config bootstrap line.
* Song ids / listened seconds come from the `未更新听歌历史 <id> <pid> <sec>`
  line that trails each track change by ~500 ms.
"""
import gzip
import json
import re
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from parse_logs import parse_name  # noqa: E402

ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "rpi-logs"
LOG_DIRS = [Path("/home/dsy/rpi-tools/data/logs"), ROOT / "rpi-tools_dataBackup/logs"]

LINE_RE = re.compile(r"^([IWE]): \[(-?\d+)\](?: \[([^\]]+)\])? ?(.*)$")
TRACK_RE = re.compile(r"^正在播放: (.*)$")
HIST_RE = re.compile(r"^(已|未)更新听歌历史 (\d+) (-?\d+) (-?\d+)$")
SONG_INFO_RE = re.compile(r"^(.+?), 由 (.+) 演唱, id (\d+)$")
PATH_NUM_RE = re.compile(r"(\d+)-(.+?)-(.+?)\.mp3$")

STATE_NAMES = {"主页", "更多", "chooseItem", "input", "音量调节", "键盘锁定",
               "电源", "电源选项", "锁定音量"}
PROMPTS = [
    "选择自定义播放列表", "选择修复项目", "添加到其他歌单", "选择播放列表",
    "更新播放列表", "是否确认删除", "搜索类型", "快捷菜单", "自定义命令",
    "性能选项", "添加到", "下载", "更多选项", "上下一曲", "网易云音乐",
    "常用", "更多", "切换播放模式", "电源", "电源选项",
]
PROMPT_BY_LEN = sorted(PROMPTS, key=len, reverse=True)
ACTION_PROMPTS = {"选择播放列表", "更新播放列表", "添加到", "添加到其他歌单",
                  "搜索类型", "下载", "是否确认删除", "选择修复项目",
                  "自定义命令", "性能选项", "选择自定义播放列表",
                  "切换播放模式", "电源"}


def classify(module, msg):
    if module == "播放器":
        m = TRACK_RE.match(msg)
        if m:
            return "track_start", {"song": m.group(1).strip()}
        if msg == "结束":
            return "track_end", {}
        if msg == "暂停":
            return "pause", {}
        if msg == "播放":
            return "resume", {}
        if msg.startswith("播放失败: "):
            return "play_error", {"song": msg[6:].strip()}
        if msg.startswith("文件不存在: "):
            return "missing_file", {"path": msg[6:].strip()}
        if msg.startswith("文件已损坏: "):
            return "corrupt_file", {"path": msg[6:].strip()}
        return "player_other", {}
    if module == "menus":
        if msg.startswith("menuState: "):
            return "menu_state", {"state": msg[11:].strip()}
        if msg.startswith("当前可用按键"):
            return "help_keys", {}
        if msg.startswith("sudo ") or re.match(r"^(espeak|nmcli|cpufreq-set|rpicam)", msg):
            return "custom_cmd", {"cmd": msg}
        if msg.startswith("操作成功"):
            return "custom_ok", {}
        if msg.startswith("操作失败"):
            return "custom_fail", {}
        return "menus_other", {}
    if module == "TTS":
        for label, d in (("音量加加", 5), ("音量加", 3), ("音量减减", -5), ("音量减", -3)):
            if msg == label:
                return "volume", {"delta": d, "label": label}
        if msg in ("已添加到喜欢", "已添加到最喜欢"):
            return "like_add", {"playlist": msg[4:]}
        if msg in ("已从喜欢移除", "已从最喜欢移除"):
            return "like_remove", {"playlist": msg[4:-2]}
        if msg == "已同步网易云账号内的喜欢":
            return "like_sync", {}
        if msg.startswith("网络质量: "):
            return "net_info", {"detail": msg[6:]}
        if msg in ("拍照中", "拍照成功", "拍照失败"):
            return "camera", {"detail": msg}
        if msg.startswith("下载成功, 第 "):
            return "download_item", {}
        if msg.startswith("下载完成, 共 "):
            return "download_done", {}
        if msg.startswith("下载失败"):
            return "download_fail_tts", {}
        if msg == "已取消全部下载任务":
            return "download_cancel", {}
        if msg in ("未登录", "需要登录"):
            return "login_required", {}
        if msg in ("单曲循环", "随机播放", "顺序播放", "默认", "倒序播放"):
            return "play_mode", {"mode": msg}
        if msg in STATE_NAMES:
            return "state_echo", {"state": msg}
        for p in PROMPT_BY_LEN:
            if msg.startswith(p + " ") or msg == p:
                item = msg[len(p) + 1:] if msg.startswith(p + " ") else ""
                return "chooser_echo", {"prompt": p, "item": item, "raw": msg}
        if msg == "返回":
            return "chooser_item", {"item": msg}
        if msg.startswith(("添加到喜欢 ", "添加到最喜欢 ", "从喜欢移除 ", "从最喜欢移除 ")):
            return "chooser_item", {"item": msg}
        m = SONG_INFO_RE.match(msg)
        if m:
            return "song_info", {"song": m.group(1), "artists": m.group(2), "song_id": int(m.group(3))}
        return "tts_other", {"text": msg}
    if module == "网易云音乐":
        m = HIST_RE.match(msg)
        if m:
            return "history", {"updated": m.group(1) == "已", "song_id": int(m.group(2)),
                               "pid": int(m.group(3)), "sec": int(m.group(4))}
        if msg == "开始加载网易云音乐 API":
            return "api_load_start", {}
        if msg.startswith("网易云音乐 API 已加载"):
            return "api_load_done", {}
        if msg.startswith("登录成功"):
            parts = msg.split()
            return "login_ok", {"nickname": parts[1] if len(parts) > 1 else "",
                                "uid": parts[2] if len(parts) > 2 else ""}
        if msg == "未登录":
            return "login_none", {}
        if msg.startswith("登录已失效"):
            return "login_invalid", {}
        if msg.startswith("签到成功"):
            return "checkin_ok", {}
        if msg.startswith("已添加到喜欢"):
            return "like_bulk", {}
        if msg.startswith("正在获取播放列表内歌曲"):
            m2 = re.search(r"(\d+)", msg)
            return "playlist_fetch", {"count": int(m2.group(1)) if m2 else None}
        if msg == "正在准备下载":
            return "download_prepare", {}
        if msg.startswith("正在下载: "):
            return "download_song", {"detail": msg[6:]}
        if msg.startswith("文件已存在 "):
            return "download_exists", {"detail": msg[6:]}
        if msg in ("vip 音乐", "付费专辑", "无版权", "无版权或其他原因, 无法下载"):
            return "download_skip", {"reason": msg}
        if msg.startswith("下载失败, "):
            return "download_retry", {"detail": msg}
        if msg.startswith("下载完成, 共 "):
            return "download_done", {"detail": msg}
        if msg.startswith("无法下载:"):
            return "download_failed_list", {"detail": msg}
        if msg.startswith("尝试下载 MV"):
            return "mv_convert", {}
        if msg.startswith("已取消全部下载任务"):
            return "download_cancel", {}
        if msg.startswith("无法获取歌词"):
            return "lyric_fail", {}
        if msg.startswith("ncmPlaylist.json 已损坏"):
            return "playlist_corrupt", {}
        if "连接断开" in msg:
            return "ws_disconnect", {}
        return "ncm_other", {}
    if module == "config":
        if msg.startswith("当前配置 "):
            return "config_snapshot", {"raw": msg[5:]}
        return "config_other", {}
    if module == "main":
        if msg == "rpi-tools 已启动":
            return "app_start", {}
        if msg.startswith("未捕获的异常"):
            return "uncaught", {"detail": msg[:300]}
        if msg.startswith("已退出"):
            m = re.search(r"代码: (-?\d+)", msg)
            return "app_exit", {"code": int(m.group(1)) if m else None}
        return "main_other", {}
    return "other", {}


def fmt_dt(d):
    return d.isoformat(sep=" ")


def split_runs(path, file_time):
    runs, cur = [], None
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.rstrip("\n")
            m = LINE_RE.match(line)
            if not m:
                if cur and cur[1]:
                    cur[1][-1]["detail"] += "\n" + line[:2000]
                continue
            level, ms, module, msg = m.groups()
            if module == "config" and msg.startswith("正在从 data/config.js"):
                cur = (len(runs) + 1, [])
                runs.append(cur)
            elif cur is None:
                cur = (1, [])
                runs.append(cur)
            cur[1].append({"idx": len(cur[1]), "ms": int(ms), "level": level,
                           "module": module or "", "msg": msg, "detail": ""})
    return runs


def load_song_index():
    by_name, by_id = {}, {}
    p = Path("/home/dsy/rpi-tools/data/ncmPlaylist.json")
    if not p.exists():
        return by_name, by_id
    d = json.loads(p.read_text(encoding="utf-8"))
    for sid, s in d.get("songs", {}).items():
        name = s.get("name") or ""
        artists = [a.get("name", "") for a in s.get("artists", []) if a.get("name")]
        if name:
            by_name.setdefault(name, (int(sid), artists))
        by_id[int(sid)] = {"name": name, "artists": artists}
    return by_name, by_id


def load_pid_names():
    p = Path("/home/dsy/rpi-tools/data/ncmPlaylist.json")
    names = {0: "全部/自定义", -1: "日推", -2: "喜欢", -3: "最喜欢"}
    if p.exists():
        d = json.loads(p.read_text(encoding="utf-8"))
        for name, pl in d.get("playlists", {}).items():
            names.setdefault(pl.get("pid"), name)
    return names


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    by_name, by_id = load_song_index()
    pid_names = load_pid_names()

    chosen = {}
    for d in LOG_DIRS:
        for p in sorted(d.glob("*.log")):
            if parse_name(p.name) is None:
                continue
            prev = chosen.get(p.name)
            if prev is None or p.stat().st_size > prev.stat().st_size:
                chosen[p.name] = p

    files = sorted((parse_name(n), n, p) for n, p in chosen.items())
    counters = Counter()
    total_actions = 0

    with open(OUT / "runs.jsonl", "w", encoding="utf-8") as runs_out, \
            open(OUT / "actions.jsonl", "w", encoding="utf-8") as acts_out, \
            open(OUT / "loops.jsonl", "w", encoding="utf-8") as loops_out, \
            gzip.open(OUT / "events.jsonl.gz", "wt", encoding="utf-8") as ev_out:

        for file_time, name, path in files:
            runs = split_runs(path, file_time)
            for run_no, evs in runs:
                run_id = f"{name}#{run_no}"
                for e in evs:
                    e["run"] = run_id
                    e["file"] = name
                    e["start"] = fmt_dt(file_time)
                    e["kind"], e["fields"] = classify(e["module"], e["msg"])
                    e["ts"] = fmt_dt(file_time + timedelta(milliseconds=e["ms"]))
                    ev_out.write(json.dumps(e, ensure_ascii=False) + "\n")
                    counters["events"] += 1

                actions, loops = build_actions(run_id, evs, by_name, by_id, counters, pid_names)
                actions.sort(key=lambda a: a["t_ms"])
                for seq, a in enumerate(actions):
                    a["seq"] = seq
                    acts_out.write(json.dumps(a, ensure_ascii=False) + "\n")
                    total_actions += 1
                for loop in loops:
                    loops_out.write(json.dumps(loop, ensure_ascii=False) + "\n")

                ms_values = [e["ms"] for e in evs]
                last_ms = ms_values[-1] if ms_values else 0
                negative = any(b < a for a, b in zip(ms_values, ms_values[1:]))
                runs_out.write(json.dumps({
                    "run_id": run_id,
                    "file": name,
                    "run_no": run_no,
                    "runs_in_file": len(runs),
                    "nominal_start": fmt_dt(file_time),
                    "time_confidence": "high" if run_no == 1 and not negative else "low",
                    "last_ms": last_ms,
                    "duration_s": round(max(0, last_ms) / 1000),
                    "n_events": len(evs),
                    "n_track_starts": sum(1 for e in evs if e["kind"] == "track_start"),
                    "n_actions": len(actions),
                    "first_song": next((e["fields"].get("song") for e in evs
                                        if e["kind"] == "track_start"), None),
                    "clock_jump": negative,
                }, ensure_ascii=False) + "\n")
                counters["runs"] += 1
                counters["clock_jump_runs"] += negative

    print(json.dumps({"files": len(files), "actions": total_actions, **counters},
                     ensure_ascii=False, indent=2))


def build_actions(run_id, evs, by_name, by_id, counters, pid_names):
    actions, loops, last_context = [], [], []
    if not evs:
        return actions, loops

    base_dt = datetime.fromisoformat(evs[0]["start"])

    def ts_of(ms):
        return fmt_dt(base_dt + timedelta(milliseconds=ms))

    def emit(ms, atype, **kw):
        a = {"run": run_id, "ts": ts_of(ms), "t_ms": ms,
             "action": atype, "context": last_context[-2:]}
        a.update(kw)
        actions.append(a)
        last_context.append({"t_ms": ms, "action": atype})
        return a

    state = {
        "song": None, "song_id": None, "pid": None,
        "last_track_ms": None, "last_track_event": None,
        "last_error_ms": None,
        "pending_cause": None, "pending_since": None,
        "menu_stack": ["主页"], "chooser": None,
        "volume_burst": None, "last_volume_ms": None,
        "download_start": None, "download_songs": 0,
    }

    # ---- pass 1: track segments, ids from trailing history lines
    track_starts = [i for i, e in enumerate(evs) if e["kind"] == "track_start"]
    tracks = []
    for n, i in enumerate(track_starts):
        e = evs[i]
        nxt = track_starts[n + 1] if n + 1 < len(track_starts) else None
        seg_end = nxt if nxt is not None else len(evs)
        rec = {"start_idx": i, "start_ms": e["ms"], "song": e["fields"]["song"],
               "end_ms": evs[seg_end]["ms"] if nxt is not None else None,
               "ended": any(x["kind"] == "track_end" for x in evs[i:seg_end]),
               "song_id": None, "pid": None, "listened_sec": None}
        if nxt is not None:
            for j in range(nxt, min(nxt + 12, len(evs))):
                if evs[j]["kind"] == "history":
                    f = evs[j]["fields"]
                    rec.update(song_id=f["song_id"], pid=f["pid"], listened_sec=f["sec"])
                    break
        tracks.append(rec)

    # ---- pathological loop detection (e.g. zero-length files alternating)
    loop_ranges = []
    k = 0
    while k < len(tracks):
        j = k
        while (j + 1 < len(tracks)
               and tracks[j + 1]["start_ms"] - tracks[j]["start_ms"] < 1200
               and j + 1 - k < 50000):
            j += 1
        span = tracks[j]["start_ms"] - tracks[k]["start_ms"]
        avg = span / max(1, j - k)
        if (j - k >= 19 and avg < 100
                and len({t["song"] for t in tracks[k:j + 1]}) <= 5
                and all((t["listened_sec"] or 0) == 0 for t in tracks[k:j + 1])):
            songs = [t["song"] for t in tracks[k:j + 1]]
            if max(songs.count(s) for s in set(songs)) >= 3:
                loop_ranges.append((k, j))
        k = j + 1

    loop_first_idx, loop_skip_idx = {}, set()
    for a, b in loop_ranges:
        seg = tracks[a:b + 1]
        loop = {
            "run": run_id,
            "start_ts": ts_of(seg[0]["start_ms"]),
            "start_ms": seg[0]["start_ms"],
            "end_ts": ts_of(seg[-1]["start_ms"]),
            "n_cycles": len(seg),
            "songs": list(dict.fromkeys(t["song"] for t in seg))[:5],
            "span_ms": seg[-1]["start_ms"] - seg[0]["start_ms"],
        }
        loops.append(loop)
        counters["loops"] += 1
        loop_first_idx[seg[0]["start_idx"]] = loop
        for t in seg[1:]:
            loop_skip_idx.add(t["start_idx"])

    # ---- pass 2: walk events
    cur_track = tracks[0] if tracks else None
    ti = 0

    def flush_volume():
        b = state["volume_burst"]
        if b:
            emit(b["start_ms"], "volume", delta=b["delta"], repeats=b["count"],
                 label=b["label"], confidence="high",
                 **({"note": "key-repeat burst"} if b["count"] > 1 else {}))
            state["volume_burst"] = None

    for i, e in enumerate(evs):
        kind, f, ms = e["kind"], e["fields"], e["ms"]

        if kind == "menu_state":
            st = f["state"]
            stack = state["menu_stack"]
            if st == "chooseItem":  # chooseItem is always pushed, never a pop target
                stack.append(st)
                state["chooser"] = None
                continue
            if st in stack[:-1]:  # pop
                target = stack.index(st)
                while len(stack) > target + 1:
                    stack.pop()
                ch = state["chooser"]
                if ch:
                    ch["closed_ms"] = ms
                    if ch["last_echo_ms"] is not None and ms - ch["last_echo_ms"] > 14000:
                        outcome = "timeout"
                    elif not ch["items"] or ch["selected"] == "返回":
                        outcome = "cancel"
                    else:
                        outcome = "select"
                    emit(ms, "menu_choose", prompt=ch["prompt"],
                         items=ch["items"], selected=ch["selected"],
                         outcome=outcome, open_ms=ch["open_ms"],
                         dwell_ms=max(0, ms - ch["open_ms"]),
                         evidence=[{"t_ms": ch["open_ms"], "text": "menuState: chooseItem"},
                                   {"t_ms": ms, "text": f"menuState: {st}"}])
                    state["chooser"] = None
                    if outcome == "select":
                        on_select(ch["prompt"], ch["selected"], ms, state, counters, emit)
            elif st != stack[-1]:
                stack.append(st)
            continue

        if kind == "state_echo":
            continue

        if kind == "chooser_echo":
            ch = state["chooser"]
            if ch is None:
                ch = {"prompt": f["prompt"], "items": [], "selected": None,
                      "open_ms": ms, "last_echo_ms": ms}
                state["chooser"] = ch
            elif f["prompt"] != ch["prompt"]:
                # quick-menu submenu: prompt changed without an intervening pop
                ch.update(prompt=f["prompt"], items=[], selected=None, open_ms=ms)
            ch["last_echo_ms"] = ms
            item = f.get("item") or ""
            if item:
                if item not in ch["items"]:
                    ch["items"].append(item)
                ch["selected"] = item
                if f["prompt"] in ACTION_PROMPTS:
                    emit(ms, "menu_item_echo", prompt=f["prompt"], item=item)
            continue

        if kind == "chooser_item":
            ch = state["chooser"]
            if ch is not None:
                ch["last_echo_ms"] = ms
                item = f["item"]
                if item not in ch["items"]:
                    ch["items"].append(item)
                ch["selected"] = item
            continue

        # While a chooser is open every uncategorised TTS line is the echo of
        # the currently highlighted item (playlist name, song title, 返回, ...).
        if kind == "tts_other" and state["chooser"] is not None:
            ch = state["chooser"]
            ch["last_echo_ms"] = ms
            item = f["text"]
            if item and item not in ch["items"]:
                ch["items"].append(item)
            if item:
                ch["selected"] = item
            continue

        if kind == "volume":
            if state["volume_burst"] and ms - state["last_volume_ms"] <= 80:
                b = state["volume_burst"]
                b["count"] += 1
                b["delta"] += f["delta"]
                b["end_ms"] = ms
            else:
                flush_volume()
                state["volume_burst"] = {"start_ms": ms, "end_ms": ms, "count": 1,
                                         "delta": f["delta"], "label": f["label"]}
            state["last_volume_ms"] = ms
            continue
        flush_volume()

        if kind == "track_start":
            if i in loop_skip_idx:
                state["last_track_event"] = "track_start"
                continue
            if i in loop_first_idx:
                L = loop_first_idx[i]
                emit(ms, "playback_loop", songs=L["songs"], n_cycles=L["n_cycles"],
                     span_ms=L["span_ms"], confidence="high")
                state["last_track_event"] = "track_start"
                state["last_track_ms"] = ms
                continue
            cause, confidence = "unknown", "low"
            if state["last_track_ms"] is None and ms < 10000:
                cause, confidence = "startup_autoplay", "high"
            elif state["pending_cause"] and ms - state["pending_since"] < 8000:
                cause, confidence = state["pending_cause"], "medium"
            elif state["last_error_ms"] is not None and ms - state["last_error_ms"] < 5000:
                cause, confidence = "error_recovery", "medium"
            elif state["last_track_event"] == "track_end":
                cause, confidence = "auto_advance", "high"
            elif state["last_track_event"] == "play_error":
                cause, confidence = "error_recovery", "medium"
            elif state["last_track_ms"] is not None:
                gap = ms - state["last_track_ms"]
                cause, confidence = ("rapid_skip" if 0 <= gap < 500 else "skip"), "medium"
            elif state["last_track_event"] in ("pause", "resume"):
                cause, confidence = "user_change", "low"
            state["pending_cause"] = None
            t = cur_track if (cur_track and cur_track["start_idx"] == i) else None
            emit(ms, "play_track", song=f["song"], cause=cause, confidence=confidence,
                 song_id=t["song_id"] if t else None,
                 pid=t["pid"] if t else None,
                 playlist=pid_names.get(t["pid"]) if t else None,
                 listened_sec=t["listened_sec"] if t else None,
                 evidence=[{"t_ms": ms, "text": e["msg"]}])
            state["song"] = f["song"]
            state["song_id"] = t["song_id"] if t else None
            state["pid"] = t["pid"] if t else None
            state["last_track_ms"] = ms
            state["last_track_event"] = "track_start"
            if cur_track and cur_track["start_idx"] == i:
                ti += 1
                cur_track = tracks[ti] if ti < len(tracks) else None
            continue

        if kind == "track_end":
            emit(ms, "track_finished", song=state["song"])
            state["last_track_event"] = "track_end"
            continue
        if kind == "pause":
            emit(ms, "pause", song=state["song"])
            state["last_track_event"] = "pause"
            continue
        if kind == "resume":
            if state["last_track_event"] == "pause":
                emit(ms, "resume", song=state["song"])
            continue
        if kind == "play_error":
            emit(ms, "play_error", song=f["song"], confidence="high")
            state["last_track_event"] = "play_error"
            state["last_error_ms"] = ms
            continue
        if kind in ("missing_file", "corrupt_file"):
            counters[kind] += 1
            continue

        if kind == "song_info":
            emit(ms, "query_song_info", song=f["song"], artists=f["artists"],
                 song_id=f["song_id"], confidence="high")
            continue
        if kind == "like_add":
            emit(ms, "like_add", playlist=f["playlist"], song=state["song"],
                 song_id=state["song_id"], confidence="high")
            continue
        if kind == "like_remove":
            emit(ms, "like_remove", playlist=f["playlist"], song=state["song"],
                 song_id=state["song_id"], confidence="high")
            continue
        if kind == "like_sync":
            emit(ms, "like_sync_done")
            continue
        if kind == "play_mode":
            emit(ms, "set_play_mode", mode=f["mode"])
            continue
        if kind == "net_info":
            emit(ms, "query_network", detail=f["detail"])
            continue
        if kind == "camera":
            emit(ms, "camera", detail=f["detail"])
            continue
        if kind == "custom_cmd":
            emit(ms, "custom_command", cmd=f["cmd"])
            continue
        if kind == "custom_ok":
            emit(ms, "custom_command_ok")
            continue
        if kind == "custom_fail":
            emit(ms, "custom_command_fail")
            continue
        if kind == "uncaught":
            emit(ms, "app_error", detail=f["detail"])
            continue
        if kind == "app_start":
            emit(ms, "app_start")
            continue
        if kind == "app_exit":
            emit(ms, "app_exit", code=f.get("code"))
            continue
        if kind == "config_snapshot":
            counters["configs"] += 1
            continue
        if kind == "api_load_start":
            emit(ms, "api_load")
            continue
        if kind == "login_ok":
            emit(ms, "login_ok", nickname=f["nickname"], uid=f["uid"])
            continue
        if kind == "login_required":
            emit(ms, "login_required")
            continue
        if kind == "download_prepare":
            state["download_start"] = ms
            state["download_songs"] = 0
            emit(ms, "download_start")
            continue
        if kind == "download_song":
            state["download_songs"] += 1
            continue
        if kind == "download_item":
            counters["download_items"] += 1
            continue
        if kind == "download_done":
            emit(ms, "download_done", songs=state["download_songs"],
                 duration_ms=ms - (state["download_start"] or ms))
            state["download_start"] = None
            continue
        if kind == "download_cancel":
            emit(ms, "download_cancel")
            continue
        if kind == "download_retry":
            counters["download_retry"] += 1
            continue
        if kind == "download_skip":
            counters["download_skip"] += 1
            continue
        if kind == "like_bulk":
            emit(ms, "like_bulk_sync")
            continue
        if kind == "playlist_corrupt":
            emit(ms, "playlist_corrupt")
            continue
        if kind == "playlist_fetch":
            counters["playlist_fetch"] += 1
            continue
        if kind == "lyric_fail":
            counters["lyric_fail"] += 1
            continue
        if kind == "help_keys":
            counters["help_keys"] += 1
            continue

    flush_volume()
    return actions, loops


def on_select(prompt, item, ms, state, counters, emit):
    if not item or item == "返回":
        return
    if prompt == "选择播放列表":
        state["pending_cause"] = "playlist_switch"
        state["pending_since"] = ms
        emit(ms, "switch_playlist", target=item)
    elif prompt == "更新播放列表":
        emit(ms, "update_playlist", target=item)
    elif prompt == "添加到":
        if item.startswith(("添加到喜欢", "添加到最喜欢", "从喜欢移除", "从最喜欢移除")):
            emit(ms, "like_intent", item=item)
    elif prompt == "添加到其他歌单":
        emit(ms, "add_to_other_playlist", target=item)
    elif prompt == "选择自定义播放列表":
        emit(ms, "switch_custom_playlist", target=item)
    elif prompt == "搜索类型":
        emit(ms, "search", type=item)
    elif prompt == "下载":
        emit(ms, "download_menu", choice=item)
    elif prompt == "自定义命令":
        emit(ms, "run_custom_command", name=item)
    elif prompt == "性能选项":
        emit(ms, "set_power_mode", mode=item)
    elif prompt == "是否确认删除":
        emit(ms, "confirm_delete", choice=item)
    elif prompt == "选择修复项目":
        emit(ms, "fix_songs", scope=item)
    elif prompt == "切换播放模式":
        pass  # the immediate TTS (顺序播放/随机播放/...) is emitted as set_play_mode
    elif prompt == "电源":
        emit(ms, "power_action", operation=item)
    elif prompt == "上下一曲":
        emit(ms, "transport", command=item)
    elif prompt == "网易云音乐":
        emit(ms, "ncm_menu", item=item)
    elif prompt == "更多选项":
        emit(ms, "more_options", item=item)
        if item == "锁定音量":
            emit(ms, "toggle_volume_lock")
    counters[prompt] += 1


if __name__ == "__main__":
    main()
