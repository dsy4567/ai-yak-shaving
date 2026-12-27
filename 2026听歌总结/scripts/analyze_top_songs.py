#!/usr/bin/env python3
"""单曲累计有效播放 Top N（含空档期官方月报补充）。

口径（与 [报告-年度总量盘点](报告-年度总量盘点.md) 指标①逐源一致，不做跨仪器相加的
新假设，只是把两源次数按 song_id 归并排序）：
- S1 树莓派：`rpi_play_events.csv`，窗口 = 连续主段 2026-01-01~2026-06-05；
  计 `listened_sec >= 30`（含挂机 passive，挂机标记来自 `play_activity.jsonl` 的
  presence == "passive"）；无 song_id 的事件不参与。
  10-29~12-03 的 59 条零星事件按年度总量报告口径不计入（其中 16 条 >=30s，
  故 `data/song_month_plays.csv` 的 total 会比本表多这 16 次）。
- S3 官方逐条：`official_history_events.csv`，`effective == 1`，窗口 2026-09-03~2026-12-20。
- 空档期 06-06~09-02 无逐条记录，只能用官方月报补：

  * 补哪几个月：`2026-07`、`2026-08`——它们是**完整落在空档期内**的月报；
    2026-06 月报只有 06-02~06-04 且与 S1 主段重叠，2026-09 及以后与 S3 重叠，
    2026-01~05 与 S1 重叠，一律不补（避免重复计数）。
  * 补哪些曲：月报 `topSongBlock` 主曲（`playCount`）+ `sections` 里文本严格匹配
    `^(\\d+)次(收听)?$` 的条目（TOP2/3/4 之类）。像「2次单曲循环」「1%人红心过」
    「8个月连续收听达成」这类文本不是播放次数，正则不匹配即自动跳过。
  * 月报是官方服务端上报聚合（含第三方 scrobble），与 S3 同仪器，故可与 S3 相加；S1 是另一台
    仪器，本来就只做归并展示。
  * 周报只做交叉核对（周报与月报时段重叠），**不相加**。

两种模式（`--mode`）：
- `gap-monthly`（默认）：月报能揭示的空档期曲目全部补充（数据驱动，可复现）。
- `manual`：仅补用户点名的两首（风之子 3402764238、但我讨厌摇滚乐 2646266392），
  用于和不补 / 全补做对照。

输入（只读）：data/rpi_play_events.csv、data/official_history_events.csv、
  ../music-taste/rpi-logs/play_activity.jsonl、data/official/month-2026-*.json、
  data/official/week-2026-*.json、../music-taste/raw/meta.sqlite3、
  ../music-taste/rpi-logs/song_meta.json（兜底）
输出（data/top-songs/）：
- top_songs_2026.csv        全部曲目：s1/s3/空档期补充分列 + 合计 + 排名
- gap_supplement.json       补充出处（月报哪个月哪一栏、周报交叉值）

用法：
  python3 scripts/analyze_top_songs.py                # 默认 gap-monthly
  python3 scripts/analyze_top_songs.py --mode manual  # 仅补点名的两首
"""
import argparse
import csv
import datetime
import json
import re
import sqlite3
import sys
import pathlib
from collections import Counter, defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402

OUT_DIR = C.DATA_DIR / "top-songs"
RPI_EVENTS = C.DATA_DIR / "rpi_play_events.csv"
S3_EVENTS = C.DATA_DIR / "official_history_events.csv"

# S1 连续主段（右开界）；零星事件 10-29~12-03 不在内
MAIN_START, MAIN_END = "2026-01-01", "2026-06-06"
S3_START, S3_END = "2026-09-03", C.CUTOFF_STR

EFFECT_SEC_MIN = 30
# 完整落在空档期 06-06~09-02 内、可安全补充的月报
SUPPLEMENT_MONTHS = ("2026-07", "2026-08")
# 用户点名补充的两首（--mode manual 使用）
MANUAL_IDS = {3402764238: "风之子", 2646266392: "但我讨厌摇滚乐"}
# 同一作品的多 ID 合并：canonical id → [alias id]
MERGE_GROUPS = {1963053471: [2699191545]}
MERGE_NOTE = {2699191545: "pno-cs，云盘/数字藏品条目，元数据 name/artist 为 null"}

COUNT_RE = re.compile(r"^(\d+)次(?:收听)?$")
TOPN = 20
# 同 run 内同一歌曲、时间差 ≤1 s 的多行视为同一次切换的重复落行（见 load_plays 说明）
DUP_WINDOW_SEC = 1.0


def load_presence():
    """(run, seq) → presence；用于识别挂机（passive）。"""
    pres = {}
    with open(C.RPI_LOGS / "play_activity.jsonl") as f:
        for line in f:
            r = json.loads(line)
            pres[(str(r.get("run")), int(r.get("seq")))] = r.get("presence")
    return pres


def load_plays(pres):
    """逐条源计数：返回 plays/s1/s3/passive（均按 song_id）。

    S1 去重：同一 run 内同一 song_id、时间差 ≤1 s 的多行只算一次——树莓派按屏幕
    「正在播放: X」文本落行，快速切歌时会为同一次切换写出两行（一行的曲名来自滞后的
    文本、一行来自 id 绑定），实测全库仅 1 对（2026-04-08 19:14:09 铁花飞/无病呻吟）。
    """
    plays = Counter()
    s1 = Counter()
    s3 = Counter()
    passive = Counter()
    names = defaultdict(list)
    s3_artists = defaultdict(list)
    n_s1 = n_s1_passive = n_s3 = 0
    n_s1_raw = n_dup = 0
    last_kept = {}  # (run, song_id) → 上一条被保留事件的 ts

    s1_rows = []
    with open(RPI_EVENTS) as f:
        for r in csv.DictReader(f):
            if not (MAIN_START <= r["date"] < MAIN_END):
                continue
            sec = r["listened_sec"]
            if not sec or int(sec) < EFFECT_SEC_MIN or not r["song_id"]:
                continue
            s1_rows.append(r)
    n_s1_raw = len(s1_rows)
    for r in sorted(s1_rows, key=lambda x: (x["run"], x["ts"])):
        key = (r["run"], int(r["song_id"]))
        ts = datetime.datetime.fromisoformat(r["ts"])
        prev = last_kept.get(key)
        if prev is not None and (ts - prev).total_seconds() <= DUP_WINDOW_SEC:
            n_dup += 1
            continue
        last_kept[key] = ts
        sid = int(r["song_id"])
        plays[sid] += 1
        s1[sid] += 1
        n_s1 += 1
        if r["song_name"] and r["song_name"] not in names[sid]:
            names[sid].append(r["song_name"])
        if pres.get((r["run"], int(r["seq"]))) == "passive":
            passive[sid] += 1
            n_s1_passive += 1

    with open(S3_EVENTS) as f:
        for r in csv.DictReader(f):
            if r["effective"] != "1" or not (S3_START <= r["date"] <= S3_END):
                continue
            sid = int(r["song_id"])
            plays[sid] += 1
            s3[sid] += 1
            n_s3 += 1
            if r["song_name"] and r["song_name"] not in names[sid]:
                names[sid].append(r["song_name"])
            for a in (r["artists"] or "").split("/"):
                a = a.strip()
                if a and a not in s3_artists[sid]:
                    s3_artists[sid].append(a)

    return {
        "plays": plays, "s1": s1, "s3": s3, "passive": passive,
        "names": names, "s3_artists": s3_artists,
        "n_s1": n_s1, "n_s1_passive": n_s1_passive, "n_s3": n_s3,
        "n_s1_raw": n_s1_raw, "n_dup": n_dup,
    }


def load_meta(want):
    """song_id → (曲名, [艺人])；meta.sqlite3 为主，song_meta.json 兜底。"""
    name, artists = {}, {}
    con = sqlite3.connect(C.META_DB)
    for sid, nm, rj in con.execute("select id, name, raw_json from songs"):
        if sid not in want:
            continue
        if nm:
            name[sid] = nm
        d = json.loads(rj)
        if "ar" in d:
            xs = [a.get("name") for a in d.get("ar") or [] if a.get("name")]
        else:
            xs = [x for x in (d.get("artists") or []) if x]
        if xs:
            artists[sid] = xs
    con.close()
    try:
        frozen = json.load(open(C.RPI_LOGS / "song_meta.json"))
    except (OSError, ValueError):
        frozen = {}
    for k, e in frozen.items():
        sid = int(k)
        if sid not in want:
            continue
        if not name.get(sid) and e.get("song"):
            name[sid] = e["song"]
        if not artists.get(sid):
            xs = [x for x in (e.get("artists") or []) if x]
            if xs:
                artists[sid] = xs
    return name, artists


def parse_top_song_block(path):
    """解析月报/周报的 topSongBlock → [(song_id, 曲名, 次数, 栏位)]，只收可解析为整数次数的。"""
    d = json.load(open(path)).get("data") or {}
    ts = d.get("topSongBlock") or {}
    out = []
    if ts.get("songId") and isinstance(ts.get("playCount"), int):
        out.append((ts["songId"], ts.get("songName"), ts["playCount"], "主曲"))
    for s in ts.get("sections") or []:
        m = COUNT_RE.match((s.get("text") or "").strip())
        if not m or not s.get("songId"):
            continue
        out.append((s["songId"], s.get("songName"), int(m.group(1)), s.get("field") or "?"))
    return out


def load_gap_supplement(mode):
    """空档期补充：返回 (Counter, 明细列表, 周报交叉列表)。"""
    supp = Counter()
    entries = []
    for mo in SUPPLEMENT_MONTHS:
        p = C.OFFICIAL_DIR / f"month-{mo}.json"
        if not p.exists():
            continue
        for sid, nm, cnt, slot in parse_top_song_block(p):
            if mode == "manual" and sid not in MANUAL_IDS:
                continue
            supp[sid] += cnt
            entries.append({"song_id": sid, "song_name": nm, "month": mo, "count": cnt,
                            "slot": slot, "source_file": C.rel(p)})
    weeks = []
    for p in sorted(C.OFFICIAL_DIR.glob("week-*.json")):
        for sid, nm, cnt, slot in parse_top_song_block(p):
            weeks.append({"song_id": sid, "song_name": nm,
                          "week": p.stem.replace("week-", ""), "count": cnt,
                          "slot": slot, "source_file": C.rel(p)})
    return supp, entries, weeks


def apply_merge(pl, supp):
    """同一作品的多 ID 合并（canonical ← aliases）。返回 (pl', supp', 合并明细)。

    `2699191545`（`pno-cs`，网易云侧 name/artist 均为 null 的云盘/数字藏品条目，245.1 s）
    与 `1963053471`（《光与影的对白》，StreetVoice/禾念，248.3 s）是同一作品的两个条目，
    沿用 [参考-单曲分析/光与影的对白](参考-单曲分析/光与影的对白.md) 的按作品合并口径。
    """
    alias2canon = {a: c for c, al in MERGE_GROUPS.items() for a in al}
    details = {}
    for cid, al in MERGE_GROUPS.items():
        members = []
        for sid in [cid] + al:
            members.append({"song_id": sid, "s1_plays": pl["s1"][sid],
                            "s1_passive": pl["passive"][sid], "s3_plays": pl["s3"][sid],
                            "gap_supplement": supp[sid]})
        details[cid] = members

    for key in ("plays", "s1", "s3", "passive"):
        src = pl[key]
        out = Counter()
        for sid, v in src.items():
            out[alias2canon.get(sid, sid)] += v
        pl[key] = out
    out_supp = Counter()
    for sid, v in supp.items():
        out_supp[alias2canon.get(sid, sid)] += v
    for key in ("names", "s3_artists"):
        out = defaultdict(list)
        for sid, xs in pl[key].items():
            dst = out[alias2canon.get(sid, sid)]
            for x in xs:
                if x not in dst:
                    dst.append(x)
        pl[key] = out
    return pl, out_supp, details


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("gap-monthly", "manual"), default="gap-monthly",
                    help="gap-monthly=月报能揭示的空档期曲目全补；manual=仅点名两首")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pres = load_presence()
    pl = load_plays(pres)
    supp, entries, weeks = load_gap_supplement(args.mode)

    want = set(pl["plays"]) | set(supp)
    meta_name, meta_artists = load_meta(want)

    pl, supp, merge_details = apply_merge(pl, supp)
    want = set(pl["plays"]) | set(supp)

    rows = []
    for sid in want:
        total = pl["plays"][sid] + supp[sid]
        members = merge_details.get(sid) or []
        rows.append({
            "song_id": sid,
            "song_name": meta_name.get(sid) or (pl["names"].get(sid) or [""])[0],
            "artists": " / ".join(pl["s3_artists"].get(sid) or meta_artists.get(sid) or []),
            "s1_plays": pl["s1"][sid],
            "s1_passive": pl["passive"][sid],
            "s3_plays": pl["s3"][sid],
            "gap_supplement": supp[sid],
            "gap_months": "+".join(sorted({e["month"] for e in entries if e["song_id"] == sid})),
            "merged_from": " + ".join(
                f"{m['song_id']}×{m['s1_plays'] + m['s3_plays'] + m['gap_supplement']}"
                for m in members if m["song_id"] != sid),
            "total": total,
        })
    rows.sort(key=lambda r: (-r["total"], -r["s1_plays"], -r["s3_plays"], r["song_id"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i

    cols = ["rank", "song_id", "song_name", "artists", "total", "s1_plays", "s1_passive",
            "s3_plays", "gap_supplement", "gap_months", "merged_from"]
    with open(OUT_DIR / "top_songs_2026.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: r[k] for k in cols})

    (OUT_DIR / "gap_supplement.json").write_text(json.dumps({
        "generated_at": C.now_iso(), "cutoff": C.CUTOFF_STR, "mode": args.mode,
        "supplement_months": list(SUPPLEMENT_MONTHS),
        "rule": ("只补完整落在空档期 06-06~09-02 内的 2026-07/08 月报 topSongBlock；"
                 "次数取主曲 playCount 或 sections 严格匹配 '^(\\d+)次(收听)?$' 的条目；"
                 "周报仅交叉核对不相加；2026-06 与 S1 重叠、2026-09 起与 S3 重叠，均不补"),
        "entries": entries, "weekly_crosscheck": weeks,
    }, ensure_ascii=False, indent=1), encoding="utf-8")

    (OUT_DIR / "merge_groups.json").write_text(json.dumps({
        "generated_at": C.now_iso(), "cutoff": C.CUTOFF_STR,
        "rule": ("同一作品多条目合并：canonical = 正规发行条目，alias = 云盘/数字藏品等副本；"
                 "合并只做归并、不改各成员原始次数（成员次数见下）"),
        "groups": [{"canonical_id": cid, "canonical_name": meta_name.get(cid, ""),
                    "members": [{**m, "note": MERGE_NOTE.get(m["song_id"], "")}
                                for m in merge_details[cid]]}
                   for cid in MERGE_GROUPS],
    }, ensure_ascii=False, indent=1), encoding="utf-8")

    # 校验：两源合计应与年度总量报告指标①一致
    n_merged = sum(len(v) - 1 for v in merge_details.values())
    checks = [
        f"S1 主段有效 {pl['n_s1']}（应为 9,192 = 年度总量报告 9,193 减同刻重复 1 条；"
        f"去重前 {pl['n_s1_raw']}，剔除 {pl['n_dup']}；含挂机 {pl['n_s1_passive']}）",
        f"S3 有效 {pl['n_s3']}（应为 4,425）",
        f"两源合计 {pl['n_s1'] + pl['n_s3']}（年度总量报告 13,618 未去重）",
        f"空档期补充 {sum(supp.values())} 次 / {len(supp)} 首（模式 {args.mode}）",
        f"同作品合并 {len(merge_details)} 组 / 并入 {n_merged} 个条目（曲目池 {len(rows)} 首）",
    ]
    print("\n".join("  • " + c for c in checks))
    print(f"\nTop {TOPN}（共 {len(rows)} 首）：")
    for r in rows[:TOPN]:
        sup = f" +月报{r['gap_supplement']}" if r["gap_supplement"] else ""
        mg = f"（含 {r['merged_from']}）" if r["merged_from"] else ""
        print(f"  {r['rank']:>2}. {r['total']:>4} = S1 {r['s1_plays']:>3}(挂{r['s1_passive']:>2})"
              f" + S3 {r['s3_plays']:>2}{sup}  {r['song_id']}  "
              f"{r['artists'] or '未知'} - {r['song_name']}{mg}")
    print(f"\n写出 {C.rel(OUT_DIR / 'top_songs_2026.csv')}、"
          f"{C.rel(OUT_DIR / 'gap_supplement.json')} 与 "
          f"{C.rel(OUT_DIR / 'merge_groups.json')}")


if __name__ == "__main__":
    main()
