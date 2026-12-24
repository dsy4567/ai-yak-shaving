#!/usr/bin/env python3
"""词曲编调人员五视角聚合分析（量级/长线/爆发/班底/独占+B1 对照）。

输入（只读）：
- data/staff/song_credits.csv            build_staff_dataset.py 产物
- data/song_month_plays.csv              A 组歌级月度播放（截止 2026-12-20）
- data/staff/name_aliases.csv            人名归一映射（raw → canonical；norm 高置信组已预填）

口径：
- staff 播放 = 该人参与的 A 组歌曲的播放次数总和；一人参与多角色分别计入，不按人头折算
- 同一歌同角色多人（如词=A/B）各记一遍（按参与计）
- B1 = 署名库中 in_A=0 的歌（约 3,029 首）

输出（data/staff/）：
- staff_month_plays.csv   人员×角色×月播放
- staff_summary.csv       人员汇总（A/B1 歌数、总播放、活跃月数、月分布）
- v1_top.csv              量级榜（各角色 Top 20 + 跨角色合计）
- v2_longterm.csv         长线型（活跃月数 ≥ 10）
- v3_burst.csv            爆发型（单月占该角色当月参与播放 ≥30% 或单月 ≥50 次）
- v4_groups.csv           班底组合（词曲编调四元组按歌聚合，歌数 ≥3）
- v5_exclusive.csv        独占型（A 组 ≥5 且 B1 =0）与只收藏不听（B1 ≥5 且 A =0）
"""
import csv
import pathlib
import sys
from collections import defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import DATA_DIR, now_iso  # noqa: E402

STAFF_DIR = DATA_DIR / "staff"
MAIN_ROLES = ("lyricist", "composer", "arranger", "tuner")
ROLE_LABEL = {"lyricist": "词", "composer": "曲", "arranger": "编", "tuner": "调"}
MONTHS = [f"2026-{m:02d}" for m in range(1, 13)]


def read_csv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main():
    # 1) 歌级月度播放
    song_plays = {}
    for p in read_csv(DATA_DIR / "song_month_plays.csv"):
        if p["total"] and int(p["total"]) > 0:
            song_plays[p["song_id"]] = (p["song_name"], {m: int(p[m] or 0) for m in MONTHS}, int(p["total"]))

    # 2) 归一映射
    alias = {}
    alias_path = STAFF_DIR / "name_aliases.csv"
    if alias_path.exists():
        for row in read_csv(alias_path):
            alias[row["raw"]] = row["canonical"]

    def canon(name):
        return alias.get(name, name)

    # 3) 读署名，聚合
    pm = defaultdict(int)     # (person, role, month) -> plays
    ps = defaultdict(set)     # (person, role) -> A 组歌集
    ps_b1 = defaultdict(set)  # (person, role) -> B1 歌集
    song_role_persons = defaultdict(lambda: defaultdict(set))  # song -> role -> persons（A 组）
    for row in read_csv(STAFF_DIR / "song_credits.csv"):
        role = row["role_key"]
        if role not in MAIN_ROLES:
            continue
        person = canon(row["name"])
        sid = row["song_id"]
        if row["in_A"] == "1" and sid in song_plays:
            _, months, _ = song_plays[sid]
            for m in MONTHS:
                if months[m]:
                    pm[(person, role, m)] += months[m]
            ps[(person, role)].add(sid)
            song_role_persons[sid][role].add(person)
        else:
            ps_b1[(person, role)].add(sid)

    # staff_month_plays.csv
    with open(STAFF_DIR / "staff_month_plays.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["person", "role", "month", "plays", "songs"])
        for (person, role, m), v in sorted(pm.items(), key=lambda x: (x[0][0], x[0][1], x[0][2])):
            songs = sum(1 for sid in ps[(person, role)] if song_plays[sid][1][m])
            w.writerow([person, role, m, v, songs])

    # 4) 人员汇总
    summary = []
    persons = sorted({p for p, _ in ps} | {p for p, _ in ps_b1})
    for person in persons:
        for role in MAIN_ROLES:
            a_set, b1_set = ps.get((person, role), set()), ps_b1.get((person, role), set())
            total_plays = sum(pm.get((person, role, m), 0) for m in MONTHS)
            months_active = sum(1 for m in MONTHS if pm.get((person, role, m), 0) > 0)
            if a_set or b1_set:
                summary.append(
                    {
                        "person": person,
                        "role": role,
                        "a_songs": len(a_set),
                        "b1_songs": len(b1_set),
                        "plays": total_plays,
                        "months": months_active,
                        "month_dist": ";".join(f"{m}:{pm.get((person, role, m), 0)}" for m in MONTHS if pm.get((person, role, m), 0)),
                    }
                )
    with open(STAFF_DIR / "staff_summary.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["person", "role", "a_songs", "b1_songs", "plays", "months", "month_dist"])
        w.writeheader()
        w.writerows(summary)

    by_role = defaultdict(list)
    for s in summary:
        by_role[s["role"]].append(s)

    # v1 量级榜：各角色 Top 20（按 plays），加跨角色合计
    with open(STAFF_DIR / "v1_top.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["role", "person", "plays", "a_songs", "months"])
        for role in MAIN_ROLES:
            top = sorted(by_role[role], key=lambda s: (-s["plays"], -s["a_songs"]))[:20]
            for s in top:
                w.writerow([ROLE_LABEL[role], s["person"], s["plays"], s["a_songs"], s["months"]])
        # 跨角色合计
        cross = defaultdict(lambda: {"plays": 0, "a_songs": 0, "months": 0, "roles": set()})
        for s in summary:
            c = cross[s["person"]]
            c["plays"] += s["plays"]
            c["a_songs"] += s["a_songs"]
            c["months"] += s["months"]
            c["roles"].add(s["role"])
        top = sorted(cross.items(), key=lambda x: -x[1]["plays"])[:20]
        for person, c in top:
            w.writerow(["合计", person, c["plays"], c["a_songs"], c["months"]])

    # v2 长线：活跃月数 ≥ 10
    with open(STAFF_DIR / "v2_longterm.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["person", "role", "months", "plays", "a_songs", "month_dist"])
        w.writeheader()
        for s in sorted([s for s in summary if s["months"] >= 10], key=lambda s: (-s["months"], -s["plays"])):
            w.writerow({k: s[k] for k in ["person", "role", "months", "plays", "a_songs", "month_dist"]})

    # v3 爆发：单月绝对 ≥50，或个人突刺（占该人该角色全年播放 ≥35% 且当月 ≥15）
    month_total = {m: sum(mp[m] for _, mp, _ in song_plays.values()) for m in MONTHS}  # A 组歌级月度总播放
    with open(STAFF_DIR / "v3_burst.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["person", "role", "month", "plays", "share_of_month%", "share_of_self%", "months_active", "type"])
        year_plays = defaultdict(int)
        for (p, r, m), v in pm.items():
            year_plays[(p, r)] += v
        for (person, role, m), v in sorted(pm.items(), key=lambda x: (-x[1])):
            months_active = sum(1 for mm in MONTHS if pm.get((person, role, mm), 0) > 0)
            som = v / month_total[m] * 100 if month_total[m] else 0
            sos = v / year_plays[(person, role)] * 100 if year_plays[(person, role)] else 0
            if v >= 50:
                w.writerow([person, ROLE_LABEL[role], m, v, f"{som:.1f}", f"{sos:.1f}", months_active, "高量"])
            elif sos >= 35 and v >= 15:
                w.writerow([person, ROLE_LABEL[role], m, v, f"{som:.1f}", f"{sos:.1f}", months_active, "突刺"])

    # v4 班底：A 组歌的 (词,曲,编,调) 四元组，歌数 ≥3
    groups = defaultdict(list)
    for sid, roles in song_role_persons.items():
        key = tuple("|".join(sorted(roles.get(r, set()))) or "-" for r in MAIN_ROLES)
        groups[key].append(sid)
    with open(STAFF_DIR / "v4_groups.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["lyricist", "composer", "arranger", "tuner", "songs", "plays"])
        for key, sids in sorted(groups.items(), key=lambda x: -len(x[1])):
            if len(sids) >= 3:
                w.writerow([*key, len(sids), sum(song_plays[s][2] for s in sids)])

    # v5 独占 / 只收藏不听
    with open(STAFF_DIR / "v5_exclusive.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["type", "person", "role", "a_songs", "b1_songs", "plays", "note"])
        for s in summary:
            if s["a_songs"] >= 5 and s["b1_songs"] == 0:
                w.writerow(["只听他(A≥5,B1=0)", s["person"], ROLE_LABEL[s["role"]], s["a_songs"], s["b1_songs"], s["plays"], ""])
        for s in sorted([s for s in summary if s["b1_songs"] >= 5 and s["a_songs"] == 0], key=lambda s: -s["b1_songs"])[:40]:
            w.writerow(["只收藏不听(A=0,B1≥5)", s["person"], ROLE_LABEL[s["role"]], s["a_songs"], s["b1_songs"], 0, ""])

    print(f"人员汇总 {len(summary)} 条；长线 {sum(1 for s in summary if s['months']>=10)} 条；"
          f"班底组合(≥3首) {sum(1 for k, v in groups.items() if len(v)>=3)} 组")
    print(f"生成时间: {now_iso()}")


if __name__ == "__main__":
    main()
