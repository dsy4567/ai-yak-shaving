#!/usr/bin/env python3
"""从 rpi-tools 下载日志中提取歌单成员快照，并与 JSON 备份合并成统一时间线。

原理（见 rpi-logs分析.md §8）：
  「更新歌单」= 服务器全量翻页拉取 + 对每首歌逐一留痕
  （文件已存在 / 下载成功 / 正在下载 / vip·付费·无版权）。
  一次完整下载会话 ≈ 该歌单当时成员集合的快照。

输入：
  rpi-logs/events.jsonl.gz            规范化事件
  rpi-logs/runs_timed.jsonl           时间校正（segments）
  rpi-tools_dataBackup/ncmPlaylist-backup-*.json   设备端备份（锚点）
  raw/playlist-<pid>.json             网站端快照（锚点，日期取文件抓取时间，updateTime 另存）

输出：
  rpi-logs/playlist_snapshots.jsonl   统一时间线（source=log/backup/site）
"""
import gzip
import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
EVENTS = BASE / "rpi-logs" / "events.jsonl.gz"
RUNS_TIMED = BASE / "rpi-logs" / "runs_timed.jsonl"
BACKUP_DIR = BASE / "rpi-tools_dataBackup"
SITE_DIR = BASE / "raw"
OUT = BASE / "rpi-logs" / "playlist_snapshots.jsonl"

ANCHOR_WINDOW_DAYS = 30      # 归属时允许的锚点距离
CLUSTER_JACCARD = 0.75       # 会话聚类阈值
SPECIAL_PID = {"全部": 0, "日推": -1, "喜欢": -2, "最喜欢": -3}
name2id_global = {}


def parse_pid_suffix(name):
    """『名字-123456』→ (名字, 123456)；特殊名直接映射。"""
    if name in SPECIAL_PID:
        return name, SPECIAL_PID[name]
    m = re.match(r"^(.*)-(\d{4,})$", name)
    if m:
        return m.group(1), int(m.group(2))
    return name, None


def load_runs_timed():
    runs = {}
    with open(RUNS_TIMED, encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            runs[r["run_id"]] = r
    return runs


def real_time(run, ms):
    """run 内 t_ms → 校正后真实时间；stale/无 segments 返回 None。"""
    if run is None or not run.get("segments"):
        return None
    off = 0.0
    for seg in run["segments"]:
        if seg["from_ms"] <= ms:
            off = seg["offset_s"]
        else:
            break
    return datetime.fromisoformat(run["nominal_start"]) + timedelta(
        milliseconds=ms, seconds=off
    )


# ---------------------------------------------------------------- 锚点

def load_device_backups():
    """设备端 ncmPlaylist 备份 → [{date, source, playlist_key, ids}]。
    同时收集 歌名→id 映射（用于 vip/付费 skip 行与『正在下载』歌名行）。"""
    anchors, name2id, collisions = [], {}, set()
    for f in sorted(BACKUP_DIR.glob("ncmPlaylist-backup-*.json")):
        m = re.search(
            r"backup-(\d{4})年-(\d{2})月-(\d{2})日-星期.-(\d{2})(\d{2})(\d{2})", f.name
        )
        if not m:
            continue  # 早期英文日期格式，量少，跳过
        try:
            j = json.load(open(f, encoding="utf-8"))
        except Exception as e:
            print(f"[warn] 备份损坏跳过 {f.name}: {e}", file=sys.stderr)
            continue
        date = datetime.strptime(
            f"{m.group(1)}-{m.group(2)}-{m.group(3)} {m.group(4)}:{m.group(5)}:{m.group(6)}",
            "%Y-%m-%d %H:%M:%S",
        )
        if "-UTC" in f.name:
            date += timedelta(hours=8)
        for pname, p in (j.get("playlists") or {}).items():
            ids = [int(s) for s in (p.get("songs") or [])]
            if ids:
                anchors.append(
                    dict(date=date, source="backup", playlist=pname,
                         pid=parse_pid_suffix(pname)[1],
                         variant=1 if pname.startswith("心动模式") else 0,
                         ids=ids)
                )
        for sid, s in (j.get("songs") or {}).items():
            if not isinstance(s, dict) or not s.get("name"):
                continue
            arts = "、".join(
                a["name"] for a in (s.get("artists") or [])
                if isinstance(a, dict) and a.get("name")
            )
            key = f"{arts}-{s['name']}"
            if key in name2id and name2id[key] != int(sid):
                collisions.add(key)
            name2id[key] = int(sid)
    if collisions:
        print(f"[warn] 歌名→id 映射存在 {len(collisions)} 个同名冲突，这些歌名无法反解 id", file=sys.stderr)
    return anchors, name2id


def load_site_snapshots():
    anchors = []
    for f in sorted(SITE_DIR.glob("playlist-*.json")):
        try:
            j = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        songs = j.get("songs") or []
        ids = [s["id"] for s in songs if isinstance(s, dict) and "id" in s]
        if not ids:
            continue
        ut = j.get("updateTime")
        # 内容抓取于文件写入时刻；updateTime 只是歌单最后修改时间，单独保留
        date = datetime.fromtimestamp(f.stat().st_mtime)
        anchors.append(
            dict(date=date, source="site", playlist=j.get("name") or f.stem,
                 pid=j.get("id"), variant=0,
                 update_time=datetime.fromtimestamp(ut / 1000) if ut else None,
                 ids=ids)
        )
    return anchors


# ---------------------------------------------------------------- 会话切分

def extract_sessions():
    """流式扫描 events，切出歌单级下载会话（fetch>0）。"""
    sessions = []
    cur, pending_fetch, prev_run = None, 0, None
    pending_item = None  # 最近一次「更新播放列表」chooser 确认项
    for line in gzip.open(EVENTS, "rt", encoding="utf-8"):
        e = json.loads(line)
        run, kind, ms = e["run"], e["kind"], e["ms"]
        if run != prev_run:  # 换 run：强制收尾
            if cur:
                sessions.append(dict(cur, close_reason="run_end"))
                cur = None
            pending_fetch, prev_run, pending_item = 0, run, None
        if kind == "chooser_echo" and e["msg"].startswith("更新播放列表 "):
            pending_item = e["msg"][len("更新播放列表 "):].strip()
        elif kind == "playlist_fetch":
            m = re.search(r"第 (\d+) 首", e["msg"])
            if m:
                pending_fetch = max(pending_fetch, int(m.group(1)))
        elif kind == "download_prepare":
            if cur:
                sessions.append(dict(cur, close_reason="no_done"))
            cur = dict(
                run=run, ms=ms, ts_nominal=e["ts"], fetch=pending_fetch,
                exists_ids=[], item_ids=[], song_names=[], n_skip=0,
                update_item=pending_item,
            )
            pending_fetch = 0
            pending_item = None
        elif cur is not None and cur["run"] == run:
            if kind in ("download_exists", "download_item"):
                m = re.search(r"musics/(\d+)-", e["msg"])
                if m:
                    (cur["exists_ids"] if kind == "download_exists" else cur["item_ids"]).append(
                        int(m.group(1))
                    )
            elif kind == "download_song":
                cur["song_names"].append(
                    e["msg"][5:].split(" 预计总用时")[0].strip()
                )
            elif kind == "download_skip":
                cur["n_skip"] += 1
            elif kind == "download_done":
                sessions.append(dict(cur, close_reason="done"))
                cur = None
    if cur:
        sessions.append(dict(cur, close_reason="run_end"))
    return sessions


# ---------------------------------------------------------------- 聚类 + 归属

def cluster_sessions(sessions, thr=0.75):
    """按成员相似度把会话聚成簇（union-find）。
    同一歌单的相邻会话成员高度重叠，即使跨月也能通过链式相似度连起来；
    不同歌单即使曲目有交集，Jaccard 通常远低于阈值。"""
    n = len(sessions)
    sets = [set(s["exists_ids"]) | set(s["item_ids"]) | {name2id_global.get(x) for x in s["song_names"] if name2id_global.get(x)} for s in sessions]
    parent = list(range(n))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        si = sets[i]
        if not si:
            continue
        for j in range(i + 1, n):
            sj = sets[j]
            if not sj:
                continue
            inter = len(si & sj)
            if not inter:
                continue
            if inter / len(si | sj) >= thr:
                union(i, j)
    clusters = defaultdict(list)
    for i in range(n):
        clusters[find(i)].append(i)
    return list(clusters.values())


def attribute(sessions, anchors):
    """先聚类再对锚点投票：簇内所有会话共享同一 pid 判定，
    避免单个残缺/截断会话被错误归属，也避免不同歌单被并成一个。"""
    anchors_all = sorted([a for a in anchors if a["date"]], key=lambda a: a["date"])
    clusters = cluster_sessions(sessions)
    stats = defaultdict(int)
    out = [None] * len(sessions)
    unknown_no = 0
    for members in clusters:
        # 簇内再按 fetch 数分组：fetch ≈ 歌单规模，规模不同的会话不可能是同一歌单
        groups = defaultdict(list)
        for idx in members:
            groups[sessions[idx]["fetch"]].append(idx)
        for fetch_val, group in groups.items():
            # 组内每个会话独立对 ±30 天锚点算 Jaccard，按组投票
            votes = defaultdict(float)
            per_session = {}
            for idx in group:
                s = sessions[idx]
                ids = set(s["exists_ids"]) | set(s["item_ids"]) | {
                    name2id_global[x] for x in s["song_names"] if x in name2id_global
                }
                st = datetime.strptime(s["ts_nominal"][:19], "%Y-%m-%d %H:%M:%S")
                best_j, best_a = 0.0, None
                for a in anchors_all:
                    if abs((a["date"] - st).total_seconds()) > ANCHOR_WINDOW_DAYS * 86400:
                        continue
                    inter = len(ids & set(a["ids"]))
                    union_ = len(ids | set(a["ids"]))
                    j = inter / union_ if union_ else 0.0
                    if j > best_j:
                        best_j, best_a = j, a
                per_session[idx] = (best_j, best_a)
                if best_a and best_j >= 0.5:
                    votes[best_a["pid"]] += best_j
            if votes:
                win_pid = max(votes, key=votes.get)
                win_name = next(a["playlist"] for a in anchors_all if a["pid"] == win_pid)
            else:
                win_pid = win_name = None
            if win_pid is None:
                unknown_no += 1
                win_name = f"未知歌单#{unknown_no}"
            for idx in group:
                j, a = per_session[idx]
                own_pid = a["pid"] if (a is not None and j >= 0.8) else None
                # 强锚点少数派不被组淹没：自身 Jaccard≥0.8 且与组赢家冲突时保留自判
                if own_pid is not None and win_pid is not None and own_pid != win_pid:
                    pid_use, name_use = own_pid, a["playlist"]
                    j_use, a_use = j, a
                    conf = "high"
                else:
                    pid_use, name_use = win_pid, win_name
                    j_use, a_use = j, a
                    same = a is not None and a["pid"] == win_pid
                    if win_pid is not None and same and j >= 0.9:
                        conf = "high"
                    elif win_pid is not None and same and j >= 0.5:
                        conf = "medium"
                    elif win_pid is not None:
                        conf = "low"   # 组归属可靠，但该会话与锚点距离远
                    else:
                        conf = "none"
                stats[conf] += 1
                out[idx] = dict(
                    sessions[idx],
                    playlist=name_use, pid=pid_use,
                    variant=a_use.get("variant", 0) if a_use else 0,
                    anchor_date=a_use["date"].isoformat() if a_use else None,
                    anchor_source=a_use["source"] if a_use else None,
                    jaccard=round(j_use, 4) if a_use else None,
                    confidence=conf,
                )
    return out, stats


# ---------------------------------------------------------------- 主流程

def main():
    runs = load_runs_timed()
    anchors_b, name2id = load_device_backups()
    anchors_s = load_site_snapshots()
    print(f"锚点：设备备份 {len(anchors_b)} 条 / 网站快照 {len(anchors_s)} 条；歌名映射 {len(name2id)} 条", file=sys.stderr)

    sessions, = (extract_sessions(),)
    # 「全部(混合)」会话：一次更新多个歌单，成员是并集，不能归属单一 pid
    pl = [s for s in sessions if s["fetch"] > 0]
    mixed = [s for s in pl if s.get("update_item") == "全部"]
    normal = [s for s in pl if s.get("update_item") != "全部"]
    print(f"下载会话 {len(sessions)} 个，其中歌单级 {len(pl)} 个"
          f"（混合下载 {len(mixed)}，待归属 {len(normal)}）", file=sys.stderr)

    global name2id_global
    name2id_global = name2id
    attributed, stats = attribute(normal, anchors_b + anchors_s)
    print(f"归属置信度分布: {dict(stats)}", file=sys.stderr)

    # 写统一时间线
    entries = []
    for s in attributed:
        run = runs.get(s["run"])
        t_real = real_time(run, s["ms"])
        ids = sorted(set(s["exists_ids"]) | set(s["item_ids"]))
        named_only = [n for n in s["song_names"] if name2id.get(n) and name2id[n] not in ids]
        # 命中映射的歌名补进成员（VIP/付费等 skip 歌）
        extra_ids = sorted({name2id[n] for n in named_only if name2id.get(n)})
        full_ids = sorted(set(ids) | set(extra_ids))
        # fetch_count 是「请求上限」（常见 300/600），不是歌单大小；
        # 覆盖率应以实际处理过的歌为分母，衡量 ID 记录是否完整。
        processed = len(s["exists_ids"]) + len(s["item_ids"]) + s["n_skip"]
        coverage = len(full_ids) / processed if processed else 1.0
        if processed and coverage < 0.9:
            quality = "suspicious"
        elif coverage < 0.95:
            quality = "partial"
        else:
            quality = "complete" if s["close_reason"] == "done" else "incomplete"
        entries.append({
            "source": "log_session",
            "run": s["run"],
            "t_nominal": s["ts_nominal"],
            "t_real": t_real.isoformat(sep=" ") if t_real else None,
            "time_state": run["state"] if run else None,
            "playlist": s["playlist"], "pid": s["pid"],
            "variant": s.get("variant", 0),
            "fetch_count": s["fetch"],
            "n_exists": len(s["exists_ids"]), "n_downloaded": len(s["item_ids"]),
            "n_skip": s["n_skip"],
            "n_ids": len(full_ids), "n_from_names": len(extra_ids),
            "coverage": round(coverage, 3),
            "quality": quality,
            "close_reason": s["close_reason"],
            "jaccard": s["jaccard"], "anchor_date": s["anchor_date"],
            "confidence": s["confidence"],
            "ids": full_ids,
        })
    for s in mixed:  # 混合会话：不归属 pid，但保留在时间线里供人工核对
        run = runs.get(s["run"])
        t_real = real_time(run, s["ms"])
        ids = sorted(set(s["exists_ids"]) | set(s["item_ids"]) |
                     {name2id[n] for n in s["song_names"] if n in name2id})
        entries.append({
            "source": "log_session", "run": s["run"],
            "t_nominal": s["ts_nominal"],
            "t_real": t_real.isoformat(sep=" ") if t_real else None,
            "time_state": run["state"] if run else None,
            "playlist": "全部(混合下载)", "pid": None,
            "fetch_count": s["fetch"], "update_item": s.get("update_item"),
            "n_exists": len(s["exists_ids"]), "n_downloaded": len(s["item_ids"]),
            "n_skip": s["n_skip"], "n_ids": len(ids),
            "quality": "mixed_multi_playlist",
            "close_reason": s["close_reason"], "confidence": "none",
            "ids": ids,
        })
    for a in anchors_b:
        entries.append({
            "source": "backup", "date": a["date"].isoformat(sep=" "),
            "playlist": a["playlist"], "pid": a["pid"],
            "variant": a.get("variant", 0), "n_ids": len(a["ids"]),
            "ids": sorted(set(a["ids"])),
        })
    for a in anchors_s:
        if a["date"]:
            entries.append({
                "source": "site", "date": a["date"].isoformat(sep=" "),
                "playlist": a["playlist"], "pid": a["pid"],
                "variant": 0, "n_ids": len(a["ids"]),
                "update_time": a["update_time"].isoformat(sep=" ") if a.get("update_time") else None,
                "ids": sorted(set(a["ids"])),
            })
    with open(OUT, "w", encoding="utf-8") as f:
        for e in entries:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
    print(f"写出 {len(entries)} 条时间线 → {OUT}", file=sys.stderr)

    # 摘要：按 (pid, 心动模式) 统计快照密度与相邻增删；只吃完整快照
    tl = [e for e in entries if e["pid"] and e.get("quality") in (None, "complete")]
    per = defaultdict(list)
    names = {}
    for e in tl:
        t = e.get("t_real") or e.get("date")
        if not t:
            continue
        key = (e["pid"], e.get("variant", 0))
        if key not in names or len(e["playlist"]) > len(names[key]):
            names[key] = e["playlist"]
        per[key].append((datetime.fromisoformat(t), e))
    print("\n== 按歌单的快照时间线（≥3 个点） ==", file=sys.stderr)
    for key, pts in sorted(per.items(), key=lambda x: -len(x[1])):
        if len(pts) < 3:
            continue
        pts.sort(key=lambda x: x[0])
        gaps = [(b[0] - a[0]).days for a, b in zip(pts, pts[1:])]
        adds = removes = 0
        for k in range(1, len(pts)):
            prev = set(pts[k - 1][1]["ids"])
            cur = set(pts[k][1]["ids"])
            adds += len(cur - prev)
            # 确认式删除：只在下一个快照中仍然缺席才算
            nxt = set(pts[k + 1][1]["ids"]) if k + 1 < len(pts) else set()
            removes += len((prev - cur) - nxt)
        med = sorted(gaps)[len(gaps) // 2] if gaps else 0
        pid, variant = key
        label = names[key][:26] + ("（心动模式）" if variant else "")
        print(f"  pid={pid:>12} {label:30s} 快照 {len(pts):>3} 个 | "
              f"间隔中位 {med:>3} 天 | 累计 +{adds} / -{removes} | "
              f"{pts[0][0].date()} → {pts[-1][0].date()}", file=sys.stderr)


if __name__ == "__main__":
    main()
