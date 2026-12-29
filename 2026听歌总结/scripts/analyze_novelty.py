#!/usr/bin/env python3
"""行为维度（探索 vs 回味）与发行维度（追新 vs 考古）的交叉分析。

Q1 播放量分配（探索/回味）/ Q2 回味分层 / Q3 发行年分布 / 发行维度 2×2。
术语：探索=2026 首触（行为），回味=2026 前已接触；追新=2026 新发行，考古=≤2025 旧发行。
flag 值 探索/回味（对接年度盘点④「新发现」口径：探索=raw 新发现）。

口径（[方案-探索与回味](../方案-探索与回味.md)、[方案-追新与考古](../方案-追新与考古.md)）：
- 新/旧判定按 raw song_id 做、向 canonical 传播：canonical 为旧 ⟺ 任一成员 id
  在 2024-09-22~2025-12-31 树莓派 actions.jsonl 有 play_track（不限时长，与年度盘点④
  「2026/1/1 前全量日志」一致），或在 12-20 喜欢快照内且 at < 2026-01-01。
- 播放计量与 top_songs_2026.csv 完全同口径：S1 主段（01-01~06-05，≥30s 含挂机，
  同 run 同曲 ≤1s 去重）∪ S3（09-03~截止线，effective=1）∪ 07/08 月报 topSongBlock
  补充；逐首断言与 top_songs 一致。10-29~12-03 零星事件同年度盘点④不参与。
- 首次接触 first_contact（仅新歌）= min(S1 主段任一事件 ∪ S3 任一事件 ∪ 月报
  items[type=firstPlay])；三者皆缺时按最早月报补充月份记月粒度（src=月粒度）。
- 守旧分层：主力延续 prior_eff≥6；旧曲回潮 prior_eff 1~5 ∧ 今年≥15 ∧ ≥5×（与
  late_bloomers 同阈值）；零星旧歌 prior_eff 1~5 其余；点赞旧曲 prior_eff=0
  （靠 2026 前点赞判定，日志零有效播放）。

输入（只读）：data/rpi_play_events.csv、data/official_history_events.csv、
  ../music-taste/rpi-logs/actions.jsonl、data/official/month-2026-*.json（firstPlay）、
  data/top-songs/{top_songs_2026.csv,merge_groups.json,gap_supplement.json,
  late_bloomers_2026.csv}、data/annual/liked_playlist_tracks.json、
  ../music-taste/raw/meta.sqlite3
输出（data/novelty/）：
- song_flags.csv        canonical 全量表（探索/回味标记、分层、首次接触、首月播放、prior、发行年）
- monthly_novelty.csv   逐月播放分配（回味/探索首月/探索复听）与探索率
- novelty_summary.json  Q1~Q3 + 发行 2×2 汇总、raw↔canonical 差额、对账校验

用法：
  python3 scripts/analyze_novelty.py
"""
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

OUT_DIR = C.DATA_DIR / "novelty"
TOP_CSV = C.DATA_DIR / "top-songs" / "top_songs_2026.csv"
MERGE_JSON = C.DATA_DIR / "top-songs" / "merge_groups.json"
GAP_JSON = C.DATA_DIR / "top-songs" / "gap_supplement.json"
BLOOM_CSV = C.DATA_DIR / "top-songs" / "late_bloomers_2026.csv"
LIKED_TRACKS = C.DATA_DIR / "annual" / "liked_playlist_tracks.json"

S1_CSV = C.DATA_DIR / "rpi_play_events.csv"
S3_CSV = C.DATA_DIR / "official_history_events.csv"

PRIOR_START, PRIOR_END = "2024-09-22", "2025-12-31"
MAIN_START, MAIN_END = "2026-01-01", "2026-06-06"   # 右开界
S3_START = "2026-09-03"
EFFECT_SEC_MIN = 30
DUP_WINDOW_SEC = 1.0
FIRST_PLAY_RE = re.compile(r"^(\d{4})\.(\d{2})\.(\d{2})$")
MONTHS = [f"2026-{m:02d}" for m in range(1, 13)]
# 回潮阈值（与 analyze_late_bloomers 默认一致）
BLOOM_PRIOR_MAX, BLOOM_MIN_2026, BLOOM_MIN_RATIO = 5, 15, 5.0


def load_merge():
    """canonical → [成员 id]；alias → canonical。"""
    groups = json.load(open(MERGE_JSON)).get("groups") or []
    members, alias = {}, {}
    for g in groups:
        cid = int(g["canonical_id"])
        ids = [int(m["song_id"]) for m in g.get("members") or []]
        members[cid] = ids if cid in ids else [cid] + ids
        for x in ids:
            alias[x] = cid
    return members, alias


def load_s1_plays():
    """S1 主段有效播放（≥30s 含挂机，同 run 同曲 ≤1s 去重）：sid → Counter[月]；同时返回逐条明细。"""
    rows = []
    with open(S1_CSV) as f:
        for r in csv.DictReader(f):
            if not (MAIN_START <= r["date"] < MAIN_END) or not r["song_id"]:
                continue
            if not r["listened_sec"] or int(r["listened_sec"]) < EFFECT_SEC_MIN:
                continue
            rows.append(r)
    rows.sort(key=lambda x: (x["run"], x["ts"]))
    last, month_plays = {}, defaultdict(Counter)
    for r in rows:
        key = (r["run"], int(r["song_id"]))
        t = datetime.datetime.fromisoformat(r["ts"])
        prev = last.get(key)
        if prev is not None and (t - prev).total_seconds() <= DUP_WINDOW_SEC:
            continue
        last[key] = t
        month_plays[int(r["song_id"])][r["date"][:7]] += 1
    return month_plays


def load_s3_plays():
    """S3 effective=1：sid → Counter[月]。"""
    out = defaultdict(Counter)
    with open(S3_CSV) as f:
        for r in csv.DictReader(f):
            if r["effective"] != "1" or not (S3_START <= r["date"] <= C.CUTOFF_STR) or not r["song_id"]:
                continue
            out[int(r["song_id"])][r["date"][:7]] += 1
    return out


def load_prior():
    """2026 前接触：prev_ids（不限时长）/ prior_eff（≥30s）/ prior_any / 末次有效日期。"""
    prev, eff, anyc, last = set(), Counter(), Counter(), {}
    with open(C.RPI_ACTIONS) as f:
        for line in f:
            d = json.loads(line)
            if d.get("action") != "play_track":
                continue
            ts = d.get("ts") or ""
            if not (PRIOR_START <= ts[:10] <= PRIOR_END):
                continue
            sid = d.get("song_id")
            if not sid:
                continue
            prev.add(sid)
            anyc[sid] += 1
            if (d.get("listened_sec") or 0) >= EFFECT_SEC_MIN:
                eff[sid] += 1
                last[sid] = max(last.get(sid, ""), ts[:10])
    return prev, eff, anyc, last


def load_liked_before():
    """12-20 喜欢快照内 at < 2026-01-01 的曲目（2026 前已认识、日志可能零播放）。"""
    lo = int(datetime.datetime(2026, 1, 1, tzinfo=C.TZ).timestamp() * 1000)
    tracks = json.load(open(LIKED_TRACKS)).get("track_ids") or []
    return {t["id"] for t in tracks if t.get("at") and t["at"] < lo}


def load_contact():
    """2026 窗口内任一接触（含 <30s / effective=0）：sid → 最早日期。"""
    contact = {}
    with open(S1_CSV) as f:
        for r in csv.DictReader(f):
            if not (MAIN_START <= r["date"] < MAIN_END) or not r["song_id"]:
                continue
            sid = int(r["song_id"])
            if contact.get(sid, "9999") > r["date"]:
                contact[sid] = r["date"]
    with open(S3_CSV) as f:
        for r in csv.DictReader(f):
            if not (S3_START <= r["date"] <= C.CUTOFF_STR) or not r["song_id"]:
                continue
            sid = int(r["song_id"])
            if contact.get(sid, "9999") > r["date"]:
                contact[sid] = r["date"]
    return contact


def load_first_play_official():
    """月报 topSongBlock items[type=firstPlay]：song_id → 日期（官方服务端历史首次播放）。"""
    out = {}
    for p in sorted(C.OFFICIAL_DIR.glob("month-2026-*.json")):
        blk = (json.load(open(p)).get("data") or {}).get("topSongBlock") or {}
        sid = blk.get("songId")
        if not sid:
            continue
        for it in blk.get("items") or []:
            if it.get("type") != "firstPlay":
                continue
            m = FIRST_PLAY_RE.match((it.get("mainText") or "").strip())
            if not m:
                continue
            ds = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
            if sid not in out or out[sid] > ds:
                out[sid] = ds
    return out


def load_gap():
    """月报补充：sid → {month: count}。"""
    g = json.load(open(GAP_JSON))
    out = defaultdict(Counter)
    for e in g.get("entries") or []:
        out[int(e["song_id"])][e["month"]] += int(e["count"])
    return out


def load_publish(ids):
    """canonical id → (发行日, 来源)；songs.publish_time 缺失退 albums.publish_time。"""
    def to_date(v):
        s = str(v)
        if s.isdigit():
            n = int(s)
            n = n / 1000 if n > 10 ** 11 else n
            return datetime.datetime.fromtimestamp(n, C.TZ).date().isoformat()
        return s[:10]

    out = {}
    con = sqlite3.connect(C.META_DB)
    for sid in ids:
        r = con.execute("select publish_time, album_id from songs where id=?", (sid,)).fetchone()
        if not r:
            continue
        pt, aid = r
        src = "songs"
        if not pt and aid:
            a = con.execute("select publish_time from albums where id=?", (aid,)).fetchone()
            if a and a[0]:
                pt, src = a[0], "albums"
        if pt:
            out[sid] = (to_date(pt), src)
    con.close()
    return out


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    checks = []

    members, _alias = load_merge()
    prev, prior_eff, prior_any, prior_last = load_prior()
    liked_before = load_liked_before()
    s1_month = load_s1_plays()
    s3_month = load_s3_plays()
    contact = load_contact()
    fp_official = load_first_play_official()
    gap = load_gap()

    known_before = prev | liked_before          # raw id 级「2026 前已认识」
    raw_all = set(contact)                       # 2026 窗口内任一接触的 raw id（同④窗口）
    raw_new = raw_all - known_before
    checks.append(f"raw 新发现（窗口内接触 − 2026 前已认识）= {len(raw_new)}（年度盘点④应 2,516）")
    eff_ids = set(s1_month) | set(s3_month)      # 有 ≥1 次有效播放的 raw id
    checks.append(f"raw 新发现且有有效播放 = {len(raw_new & eff_ids)}（年度盘点⑦应 1,730）")

    # ---- canonical 全集（以 top_songs_2026.csv 为准）----
    top = list(csv.DictReader(open(TOP_CSV, encoding="utf-8")))
    canon_ids = [int(r["song_id"]) for r in top]
    top_by_id = {int(r["song_id"]): r for r in top}
    checks.append(f"top_songs 行数 {len(canon_ids)}；total=s1+s3+gap 全部一致 = "
                  f"{all(int(r['total']) == int(r['s1_plays']) + int(r['s3_plays']) + int(r['gap_supplement']) for r in top)}")

    # 逐首对账：canonical 聚合（成员求和）须与 top_songs 三列一致
    gap_month = lambda sid, mo: gap.get(sid, Counter()).get(mo, 0)
    bad = []
    for cid in canon_ids:
        mem = members.get(cid, [cid])
        s1c = sum(sum(s1_month.get(m, Counter()).values()) for m in mem)
        s3c = sum(sum(s3_month.get(m, Counter()).values()) for m in mem)
        gapc = sum(sum(gap.get(m, Counter()).values()) for m in mem)
        r0 = top_by_id[cid]
        if (s1c, s3c, gapc) != (int(r0["s1_plays"]), int(r0["s3_plays"]), int(r0["gap_supplement"])):
            bad.append((cid, s1c, s3c, gapc, r0["s1_plays"], r0["s3_plays"], r0["gap_supplement"]))
    checks.append(f"canonical 三列逐首对账（S1/S3/gap）不一致数 = {len(bad)}（应 0）")
    for b in bad[:5]:
        checks.append(f"  不一致示例：{b}")
    total_plays = sum(int(r["total"]) for r in top)
    checks.append(f"全库可归属有效播放 {total_plays}（S1 9,192 + S3 4,425 + gap 262 应一致）")

    def plays_in(cid, mo):
        """canonical 在某月的有效播放（gap 补充只落在 07/08）。"""
        mem = members.get(cid, [cid])
        n = sum(s1_month.get(m, Counter()).get(mo, 0) + s3_month.get(m, Counter()).get(mo, 0) for m in mem)
        if mo in ("2026-07", "2026-08"):
            n += sum(gap_month(m, mo) for m in mem)
        return n

    # ---- 逐 canonical 建行 ----
    publish = load_publish(canon_ids)
    weird_pub = [(cid, publish[cid][0]) for cid in canon_ids
                 if cid in publish and publish[cid][0][:4].isdigit() and int(publish[cid][0][:4]) > 2026]
    checks.append(f"发行年异常（>2026，年代分布按未知计）：{weird_pub or '无'}")
    rows_out = []
    for cid in canon_ids:
        mem = members.get(cid, [cid])
        r0 = top_by_id[cid]
        old = any(m in known_before for m in mem)
        p_eff = sum(prior_eff.get(m, 0) for m in mem)
        p_any = sum(prior_any.get(m, 0) for m in mem)
        gapm = {mo: sum(gap_month(m, mo) for m in mem) for mo in ("2026-07", "2026-08")}
        months_active = len({mo for mo in MONTHS if plays_in(cid, mo)})

        fc, fc_src = "", ""
        if not old:
            cands = [(contact[m], "S1/S3") for m in mem if m in contact]
            for m in mem:
                if m in fp_official and fp_official[m] >= "2026-01-01":
                    cands.append((fp_official[m], "月报firstPlay"))
            gmos = [mo for mo, c in gapm.items() if c]
            if cands:
                fc, fc_src = min(cands)
                # 空档期月报补充早于逐条首触：真实首触必在补充月或更早，退月粒度
                if gmos and min(gmos) < fc[:7]:
                    fc, fc_src = min(gmos), "月粒度(月报补充早于逐条首触)"
            elif gmos:
                fc, fc_src = min(gmos), "月粒度(仅月报补充)"
        rows_out.append({
            "song_id": cid, "song_name": r0["song_name"], "artists": r0["artists"],
            "flag": "回味" if old else "探索",
            "layer": "",  # 下方填
            "plays_2026": int(r0["total"]), "s1_plays": int(r0["s1_plays"]),
            "s3_plays": int(r0["s3_plays"]), "gap_plays": int(r0["gap_supplement"]),
            "months_active": months_active,
            "first_contact": fc if not old else "",
            "first_contact_src": fc_src if not old else "",
            "first_month_plays": 0,  # 新歌填：首触当月有效播放
            "prior_effective": p_eff, "prior_any": p_any,
            "prior_last": max((prior_last.get(m, "") for m in mem), default=""),
            "publish_date": publish.get(cid, ("", ""))[0],
            "publish_year": publish.get(cid, ("", ""))[0][:4],
            "rank_2026": int(r0["rank"]),
        })
    for r in rows_out:
        if r["flag"] == "探索" and r["first_contact"]:
            r["first_month_plays"] = plays_in(r["song_id"], r["first_contact"][:7])

    # ---- 分层（回味侧四层；探索侧统一标签「探索」）----
    for r in rows_out:
        if r["flag"] == "探索":
            r["layer"] = "探索"
        elif r["prior_effective"] == 0:
            r["layer"] = "点赞旧曲"
        elif r["prior_effective"] >= 6:
            r["layer"] = "主力延续"
        elif (1 <= r["prior_effective"] <= BLOOM_PRIOR_MAX
              and r["plays_2026"] >= BLOOM_MIN_2026
              and r["plays_2026"] / r["prior_effective"] >= BLOOM_MIN_RATIO):
            r["layer"] = "旧曲回潮"
        else:
            r["layer"] = "零星旧歌"

    # ---- 月度表 ----
    first_month = {r["song_id"]: r["first_contact"][:7]
                   for r in rows_out if r["flag"] == "探索" and r["first_contact"]}
    monthly = []
    for mo in MONTHS:
        tot = firstm = replay = 0
        for r in rows_out:
            pm = plays_in(r["song_id"], mo)
            if not pm:
                continue
            tot += pm
            fm = first_month.get(r["song_id"])
            if fm == mo:
                firstm += pm
            elif fm and fm < mo:
                replay += pm
        monthly.append({"month": mo, "plays_total": tot, "plays_revisit": tot - firstm - replay,
                        "plays_explore_first": firstm, "plays_explore_replay": replay,
                        "explore_rate": round(firstm / tot, 4) if tot else "",
                        "discovered_songs": sum(1 for v in first_month.values() if v == mo)})

    # ---- 汇总 ----
    new_rows = [r for r in rows_out if r["flag"] == "探索"]
    old_rows = [r for r in rows_out if r["flag"] == "回味"]
    layer_stat = {}
    for layer in ("探索", "主力延续", "旧曲回潮", "零星旧歌", "点赞旧曲"):
        xs = [r for r in rows_out if r["layer"] == layer]
        layer_stat[layer] = {"songs": len(xs), "plays": sum(r["plays_2026"] for r in xs),
                             "share_of_plays": round(sum(r["plays_2026"] for r in xs) / total_plays, 4)}

    def age_stat(rows):
        def bucket(y):
            if not y:
                return "未知"
            if y.isdigit() and int(y) <= 2023:
                return "≤2023"
            if y.isdigit() and int(y) > 2026:
                return "未知"   # 元数据异常（如 4129），不参与年代分布
            return y
        b_s, b_p = Counter(), Counter()
        for r in rows:
            y = bucket(r["publish_year"])
            b_s[y] += 1
            b_p[y] += r["plays_2026"]
        return {k: {"songs": b_s.get(k, 0), "plays": b_p.get(k, 0)}
                for k in ("2026", "2025", "2024", "≤2023", "未知")}

    # raw↔canonical 差额：混合组（既有 2026 前已认识成员、又有 raw 新发现成员）
    mixed = [{"canonical_id": cid, "members": mem}
             for cid, mem in members.items()
             if cid in top_by_id
             and any(m in known_before for m in mem) and any(m in raw_new for m in mem)]

    # 回潮对账
    bloom_ids = {int(r["song_id"]) for r in csv.DictReader(open(BLOOM_CSV, encoding="utf-8"))}
    mine = {r["song_id"] for r in rows_out if r["layer"] == "旧曲回潮"}
    checks.append(f"回潮层与 late_bloomers_2026.csv 对账：本文 {len(mine)} 首 / 既有 {len(bloom_ids)} 首，"
                  f"差集 {sorted(mine ^ bloom_ids) or '无'}")

    first_month_plays_total = sum(m["plays_explore_first"] for m in monthly)

    # ---- 发行维度 2×2（行为 × 发行年；歌级与播放级）----
    def pub_bucket(r):
        y = r["publish_year"]
        if y == "2026":
            return "追新(2026发行)"
        if y.isdigit() and 1900 < int(y) <= 2025:
            return "考古(≤2025发行)"
        return "未知发行年"

    song_2x2, play_2x2 = {}, {}
    for r in rows_out:
        rel = pub_bucket(r)
        beh = "探索" if r["flag"] == "探索" else "回味"
        song_2x2[(beh, rel)] = song_2x2.get((beh, rel), 0) + 1
        play_2x2[(beh, rel)] = play_2x2.get((beh, rel), 0) + r["plays_2026"]
    release_2x2 = {
        "cells": ["探索×追新(2026发行)", "探索×考古(≤2025发行)", "探索×未知发行年",
                  "回味×追新(2026发行)", "回味×考古(≤2025发行)", "回味×未知发行年"],
        "songs": {f"{b}×{rel}": n for (b, rel), n in sorted(song_2x2.items())},
        "plays": {f"{b}×{rel}": n for (b, rel), n in sorted(play_2x2.items())},
        "note": "播放级=该曲全部有效播放归入其(行为,发行年)格；探索=2026 首触，回味=2026 前已接触",
    }

    summary = {
        "generated_at": C.now_iso(), "cutoff": C.CUTOFF_STR,
        "plan": "方案-探索与回味.md + 方案-追新与考古.md",
        "universe": {"songs": len(canon_ids), "attributed_plays": total_plays,
                     "s1_plays": sum(int(r["s1_plays"]) for r in top),
                     "s3_plays": sum(int(r["s3_plays"]) for r in top),
                     "gap_plays": sum(int(r["gap_supplement"]) for r in top),
                     "gap_est_unattributed": 2297 - sum(int(r["gap_supplement"]) for r in top),
                     "coverage_note": "空档期 06-06~09-02 估算 2,297 次中仅月报 topSongBlock 262 次可归属到歌"},
        "q1": {"revisit_songs": len(old_rows), "explore_songs": len(new_rows),
               "revisit_plays": sum(r["plays_2026"] for r in old_rows),
               "explore_plays": sum(r["plays_2026"] for r in new_rows),
               "explore_first_month_plays": first_month_plays_total,
               "revisit_share": round(sum(r["plays_2026"] for r in old_rows) / total_plays, 4),
               "explore_share": round(sum(r["plays_2026"] for r in new_rows) / total_plays, 4)},
        "q2": layer_stat,
        "q3": {"explore_side": age_stat(new_rows), "revisit_side": age_stat(old_rows)},
        "release_2x2": release_2x2,
        "monthly": monthly,
        "reconciliation": {"raw_new": len(raw_new), "raw_new_with_effective": len(raw_new & eff_ids),
                           "canonical_explore": len(new_rows), "canonical_revisit": len(old_rows),
                           "mixed_groups": mixed,
                           "known_before_raw": len(known_before)},
        "checks": checks,
    }
    (OUT_DIR / "novelty_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")

    cols = ["song_id", "song_name", "artists", "flag", "layer", "plays_2026", "s1_plays",
            "s3_plays", "gap_plays", "months_active", "first_contact", "first_contact_src",
            "first_month_plays", "prior_effective", "prior_any", "prior_last", "publish_date",
            "publish_year", "rank_2026"]
    with open(OUT_DIR / "song_flags.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows_out)
    mcols = ["month", "plays_total", "plays_revisit", "plays_explore_first",
             "plays_explore_replay", "explore_rate", "discovered_songs"]
    with open(OUT_DIR / "monthly_novelty.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=mcols, lineterminator="\n")
        w.writeheader()
        w.writerows(monthly)

    # ---- 终端摘要 ----
    print("== 校验 ==")
    for c in checks:
        print(" ", c)
    print("\n== Q1 播放量分配（行为维度）==")
    print(f"  回味 {len(old_rows)} 首 / {summary['q1']['revisit_plays']} 次（{summary['q1']['revisit_share']:.1%}）")
    print(f"  探索 {len(new_rows)} 首 / {summary['q1']['explore_plays']} 次（{summary['q1']['explore_share']:.1%}）")
    print(f"  探索首月播放合计 {first_month_plays_total} 次")
    print("\n== Q2 回味分层 ==")
    for k, v in layer_stat.items():
        print(f"  {k}: {v['songs']} 首 / {v['plays']} 次（{v['share_of_plays']:.1%}）")
    print("\n== Q3 发行年分布 ==")
    print("  探索侧:", summary["q3"]["explore_side"])
    print("  回味侧:", summary["q3"]["revisit_side"])
    print("\n== 发行维度 2×2 ==")
    print("  歌级:", summary["release_2x2"]["songs"])
    print("  播放级:", summary["release_2x2"]["plays"])
    print("\n== 月度探索率 ==")
    for m in monthly:
        rate = f"{m['explore_rate']:.1%}" if m["explore_rate"] != "" else "-"
        print(f"  {m['month']}: 总 {m['plays_total']:>5}｜回味 {m['plays_revisit']:>5}｜首触 {m['plays_explore_first']:>4}"
              f"｜新歌复听 {m['plays_explore_replay']:>4}｜探索率 {rate:>6}｜当月新发现 {m['discovered_songs']} 首")
    print(f"\n写出 {C.rel(OUT_DIR / 'song_flags.csv')}、{C.rel(OUT_DIR / 'monthly_novelty.csv')}、"
          f"{C.rel(OUT_DIR / 'novelty_summary.json')}")


if __name__ == "__main__":
    main()
