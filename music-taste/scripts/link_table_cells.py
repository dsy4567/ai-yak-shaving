#!/usr/bin/env python3
"""表格单元格内的裸歌名/艺人名加网易云链接（复用 add_netease_links.py 的映射）。

- 只处理 markdown 表格行；按「完整片段」匹配（两侧不能紧贴 CJK/字母/数字）
- 唯一 song → song 链接；唯一 artist → artist 链接；同名多版本 → 搜索链接；song/artist 撞名 → 跳过
- 所有候选名合并为一条按长度降序的正则，每格只扫一遍
- 默认 dry-run，--apply 才写入
"""
import glob
import json
import os
import re
import shutil
import sys

BASE = "/home/dsy/Projects/temp/music-taste"
BACKUP = "/tmp/netease-table-backup"
sys.path.insert(0, f"{BASE}/scripts")
import add_netease_links as base  # noqa: E402

# 手工排除的误匹配词（dry-run 审核后填入，写原名）
EXCLUDE = {"星穹铁道", "true", "孤独"}

BOUND = (
    r"(?<![0-9A-Za-z\u4e00-\u9fff\u3040-\u30ff\u3005\u3007\u30fb\u30fc\uff10-\uff19\uff21-\uff5a·.%,‰])"
    r"(?:"
)
TAIL = (
    r")"
    r"(?![0-9A-Za-z\u4e00-\u9fff\u3040-\u30ff\u3005\u3007\u30fb\u30fc\uff10-\uff19\uff21-\uff5a·.%,‰])"
)


def build_candidates():
    cand = {}
    for name, ids in base.song_by_name.items():
        if len(name) >= 2 and len(ids) == 1 and not name.isdigit():
            cand[name] = ("song", base.url("song", next(iter(ids))))
    for name, ids in base.artist_by_name.items():
        if len(name) < 2 or len(ids) != 1 or name.isdigit():
            continue
        if name in cand:  # song/artist 撞名，宁可不加
            del cand[name]
        else:
            cand[name] = ("artist", base.url("artist", next(iter(ids))))
    for name, sid in base.song_prefer.items():  # 强制指定的歌曲 ID（已消歧版本）
        cand[name] = ("song", base.url("song", sid))
    for name, aid in base.artist_prefer.items():  # 强制指定的艺人页（权威来源）
        cand[name] = ("artist", base.url("artist", aid))
    for name in base.song_search_names:
        if len(name) >= 2 and name not in cand:
            cand[name] = ("song_search", base.search_url(name, 1))
    for n in EXCLUDE:
        cand.pop(base.norm(n), None)
    names = sorted(cand, key=lambda x: -len(x))
    pat = re.compile(BOUND + "|".join(re.escape(n) for n in names) + TAIL, re.IGNORECASE)
    return pat, cand


def load_exclusions():
    path = f"{BASE}/scripts/link_exclusions.json"
    if not os.path.exists(path):
        return []
    return json.load(open(path))


def excluded_for(rel_file, lineno, excl):
    out = set()
    for e in excl:
        if e["file"] == rel_file and e["start"] <= lineno <= e["end"]:
            out.update(base.norm(n) for n in e["names"])
    return out


def link_cell(cell, pat, cand, excl=frozenset()):
    if "《" in cell or "](http" in cell:
        return cell, []
    hits, last = [], 0
    res = ""
    for m in pat.finditer(cell):
        key = base.norm(m.group(0))
        info = cand.get(key)
        if not info or key in excl:
            continue
        a, b = m.span()
        if a < last:  # 与上一个已选中片段重叠
            continue
        kind, url_ = info
        res += cell[last:a] + f"[{cell[a:b]}]({url_})"
        last = b
        hits.append((key, kind, url_, a, b))
    if not hits:
        return cell, []
    return res + cell[last:], hits


def main():
    base.load_data()
    pat, cand = build_candidates()
    excl = load_exclusions()
    print(f"candidates: {len(cand)}  exclusion zones: {len(excl)}")
    apply = "--apply" in sys.argv
    files = sorted(glob.glob(f"{BASE}/report/*.md") + glob.glob(f"{BASE}/appendix/*.md")) + [
        f"{BASE}/README.md",
        f"{BASE}/校勘-重构版对照.md",
        f"{BASE}/新版报告对比审校-2026-12-04.md",
    ]
    total = 0
    for f in files:
        rel = os.path.relpath(f, BASE)
        text = open(f, encoding="utf-8").read()
        lines = text.split("\n")
        changed = False
        for i, line in enumerate(lines):
            if not line.lstrip().startswith("|") or re.match(r"^\s*\|[\s:|-]+\|\s*$", line):
                continue
            ex = excluded_for(rel, i + 1, excl)
            cells = line.split("|")
            new_cells, file_hits = [], []
            for j, c in enumerate(cells):
                nc, hits = link_cell(c, pat, cand, ex)
                new_cells.append(nc)
                file_hits += [(j, *h) for h in hits]
            if file_hits:
                lines[i] = "|".join(new_cells)
                changed = True
                for j, name, kind, url_, a, b in file_hits:
                    total += 1
                    print(f"{rel}:{i+1} col{j} {kind} [{name}] {url_}")
        if changed and apply:
            os.makedirs(os.path.join(BACKUP, os.path.dirname(rel)), exist_ok=True)
            shutil.copy2(f, os.path.join(BACKUP, rel))
            open(f, "w", encoding="utf-8").write("\n".join(lines))
    print(f"\ntotal matches: {total}  {'APPLIED' if apply else '(dry-run)'}")


if __name__ == "__main__":
    main()
