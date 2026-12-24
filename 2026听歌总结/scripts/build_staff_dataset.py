#!/usr/bin/env python3
"""构建词曲编调署名数据集。

来源（只读）：
- music-taste/raw/meta.sqlite3 的 lyrics_credits 表（每日采集 lyrics + credits-ingest 汇总，
  role_key 已归一、names_json 已拆多作者）
- 本项目 data/song_month_plays.csv（A 组：2026 有效播放歌级月度播放，截止 2026-12-20）

输出：
- data/staff/song_credits.csv       song_id × role_key × name 明细（含 in_A / plays_total）
- data/staff/name_alias_candidates.csv  疑似同一人（马甲）候选清单，待人工确认
- data/staff/name_aliases.csv       归一映射模板（raw,canonical；确认后由人工填写）

口径：
- A 组 = song_month_plays.csv 中 total > 0 的歌；B1 = 署名库中 in_A=0 的歌
- 候选规则：rule=norm（NFKC+lower+去空格后同名，高置信）/ rule=prefix（互为前缀，仅提示）
- 候选范围：四主角色 lyricist/composer/arranger/tuner
"""
import json
import pathlib
import re
import sqlite3
import sys
import unicodedata
from collections import defaultdict

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from common import DATA_DIR, META_DB, ROOT, now_iso  # noqa: E402

OUT_DIR = DATA_DIR / "staff"
PLAYS_CSV = DATA_DIR / "song_month_plays.csv"

MAIN_ROLES = ("lyricist", "composer", "arranger", "tuner")

# android 逐字行 JSON 碎片：真名藏在 {"tx":"名字 里，其余碎片丢弃
# 数字名（如 P 主 164）保留，报告口径注明未逐一验证
TX_RE = re.compile(r'\{"tx":"(.+?)"?\s*$')
DIRTY_RE = re.compile(r'[{}"\]]|http|orpheus|artist|\.jpg|\.png|==$|home\?id=|p1\.music\.|^Inc\.?$|^Ltd\.?$')


def clean_name(name: str) -> str | None:
    """清洗单条署名值：抢救 JSON 碎片中的真名，剔除 URL/JSON 残渣。"""
    name = name.strip()
    if not name:
        return None
    m = TX_RE.search(name)
    if m:
        name = m.group(1).strip()
    if DIRTY_RE.search(name) or not name:
        return None
    return name


def norm_name(s: str) -> str:
    """高置信归一形态：NFKC + lower + 去空白。"""
    return unicodedata.normalize("NFKC", s).lower().replace(" ", "").replace("\u3000", "")


def strip_sep(s: str) -> str:
    """去常见装饰符，用于 prefix 提示。"""
    return norm_name(s).replace("*", "").replace("＊", "").replace("·", "").replace("丶", "").replace("_", "")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1) A 组播放（song_id -> (song_name, total)）
    import csv

    plays = {}
    with open(PLAYS_CSV, encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        next(reader)
        for p in reader:
            if len(p) < 3 or not p[0]:
                continue
            total = int(p[2]) if p[2] else 0
            if total > 0:
                plays[p[0]] = (p[1], total)
    print(f"A 组播放歌数: {len(plays)}")

    # 2) 读署名库
    con = sqlite3.connect(f"file:{META_DB}?mode=ro", uri=True)
    cur = con.cursor()
    song_names = dict(cur.execute("SELECT id, name FROM songs"))
    rows = cur.execute(
        "SELECT song_id, role_key, role, names_json, source FROM lyrics_credits"
    ).fetchall()
    con.close()

    credits = []
    per_name_songs = defaultdict(set)  # norm_name -> set(song_id)，主角色
    for song_id, role_key, role, names_json, source in rows:
        try:
            names = json.loads(names_json) if names_json else []
        except (TypeError, json.JSONDecodeError):
            names = []
        sid = str(song_id)
        in_a = 1 if sid in plays else 0
        song_name = plays.get(sid, (song_names.get(song_id, ""),))[0]
        for name in names:
            name = clean_name(name)
            if not name:
                continue
            credits.append(
                {
                    "song_id": sid,
                    "song_name": song_name,
                    "role_key": role_key,
                    "role": role or "",
                    "name": name,
                    "source": source or "",
                    "in_A": in_a,
                    "plays_total": plays[sid][1] if in_a else 0,
                }
            )
            if role_key in MAIN_ROLES:
                per_name_songs[norm_name(name)].add(sid)

    # 3) song_credits.csv
    out_csv = OUT_DIR / "song_credits.csv"
    with open(out_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["song_id", "song_name", "role_key", "role", "name", "source", "in_A", "plays_total"])
        for c in credits:
            w.writerow([c["song_id"], c["song_name"], c["role_key"], c["role"], c["name"], c["source"], c["in_A"], c["plays_total"]])
    n_songs = len({c["song_id"] for c in credits})
    print(f"song_credits.csv: {len(credits)} 条署名 / {n_songs} 首")

    # 4) 疑似同一人候选（主角色范围）
    norm_groups = defaultdict(set)  # norm -> 原始名集合
    for name in {c["name"] for c in credits if c["role_key"] in MAIN_ROLES}:
        norm_groups[norm_name(name)].add(name)

    cands = []  # (canonical_guess, alias, rule, reason)
    for norm, names in sorted(norm_groups.items()):
        if len(names) > 1:
            # 组内按 A 组歌数定 canonical_guess：播放多者为主名
            def a_songs(nm):
                return len({c["song_id"] for c in credits if c["name"] == nm and c["in_A"] == 1})

            ordered = sorted(names, key=lambda n: (-a_songs(n), n))
            for alias in ordered[1:]:
                cands.append((ordered[0], alias, "norm", f"NFKC+lower+去空格后同名: {norm}"))
    # prefix 提示（低置信，仅参考）
    stripped = defaultdict(set)
    for name in {c["name"] for c in credits if c["role_key"] in MAIN_ROLES}:
        s = strip_sep(name)
        if len(s) >= 2:
            stripped[s].add(name)
    for s, names in sorted(stripped.items()):
        if len(names) > 1:
            ordered = sorted(names)
            for i, alias in enumerate(ordered):
                for base in ordered[:i] + ordered[i + 1:]:
                    if base.startswith(alias) or alias.startswith(base):
                        if (base, alias) not in {(b, a) for b, a, _, _ in cands}:
                            cands.append((base, alias, "prefix", f"去装饰符后互为前缀: {s}"))

    # overlap 提示：A 组内参与歌曲集高度重叠（可能是同一人马甲，也可能是固定搭档，待人工判断）
    by_name = defaultdict(set)  # 原始名 -> A 组歌集（主角色）
    for c in credits:
        if c["in_A"] == 1 and c["role_key"] in MAIN_ROLES:
            by_name[c["name"]].add(c["song_id"])
    cand_names = [n for n in by_name if len(by_name[n]) >= 3]
    for i, a in enumerate(cand_names):
        for b in cand_names[i + 1:]:
            if norm_name(a) == norm_name(b):
                continue  # norm 组已覆盖
            inter = by_name[a] & by_name[b]
            union = by_name[a] | by_name[b]
            if inter and len(inter) / len(union) >= 0.6:
                cands.append((a if len(by_name[a]) >= len(by_name[b]) else b,
                              b if len(by_name[a]) >= len(by_name[b]) else a,
                              "overlap", f"A组歌曲集重叠 {len(inter)}/{len(union)}（马甲或固定搭档待判断）"))

    seen = set()
    cand_csv = OUT_DIR / "name_alias_candidates.csv"
    # 重写候选文件时继承人工已填的 status（按 canonical_guess+alias 匹配）
    old_status = {}
    if cand_csv.exists():
        import csv as _csv0

        with open(cand_csv, encoding="utf-8", newline="") as f:
            for row in _csv0.DictReader(f):
                old_status[(row["canonical_guess"], row["alias"])] = row.get("status", "")
    with open(cand_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["canonical_guess", "alias", "rule", "reason", "a_songs", "alias_songs", "status"])

        def songs_of(nm):
            return len(per_name_songs.get(norm_name(nm), set()))

        for base, alias, rule, reason in cands:
            key = (base, alias)
            if key in seen:
                continue
            seen.add(key)
            w.writerow([base, alias, rule, reason, songs_of(base), songs_of(alias),
                        old_status.get(key, "")])
    from collections import Counter
    rule_cnt = Counter(rule for _, _, rule, _ in cands)
    print(f"name_alias_candidates.csv: {len(seen)} 组（norm 高置信 {rule_cnt.get('norm',0)} / prefix 提示 {rule_cnt.get('prefix',0)} / overlap 待判断 {rule_cnt.get('overlap',0)}）")

    # 5) 归一映射：norm 高置信组 + 候选表中 status=confirmed 的人工确认组
    alias_csv = OUT_DIR / "name_aliases.csv"
    with open(alias_csv, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["raw", "canonical"])
        filled = set()
        n_norm_rows = 0
        for base, alias, rule, _ in cands:
            if rule == "norm" and alias not in filled:
                w.writerow([alias, base])
                filled.add(alias)
                n_norm_rows += 1
    cand_path = OUT_DIR / "name_alias_candidates.csv"
    if cand_path.exists():
        import csv as _csv

        cand_map = {}  # 无序名对 -> {名字: A组歌数}，同一对只产出一条方向的映射
        with open(cand_path, encoding="utf-8", newline="") as f:
            for row in _csv.DictReader(f):
                if row.get("status") != "confirmed":
                    continue
                pair = frozenset([row["canonical_guess"], row["alias"]])
                info = cand_map.setdefault(pair, {})
                info[row["canonical_guess"]] = int(row["a_songs"] or 0)
                info[row["alias"]] = int(row["alias_songs"] or 0)
        confirmed = []
        for pair, songs in cand_map.items():
            base = max(songs, key=lambda k: (songs[k], len(k)))
            for other in songs:
                if other != base:
                    confirmed.append((other, base))
        with open(alias_csv, "a", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            for alias, base in confirmed:  # confirmed 元组 = (别名, 主名)
                if alias != base and alias not in filled:
                    w.writerow([alias, base])
                    filled.add(alias)
    print(f"name_aliases.csv: norm 预填 {n_norm_rows} 行 + 人工确认共 {len(filled)} 行")

    print(f"生成时间: {now_iso()}")


if __name__ == "__main__":
    main()
