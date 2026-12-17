#!/usr/bin/env python3
"""生成署名人名对账表：把 meta.sqlite3 里 9,253 个名字按归一规则分组，
列出全部疑似同一人的变体，供人工在 names_alias_overrides.json 里裁定。

产出：
  rpi-logs/names_alias.csv            逐变体清单（Excel 可开）
  名字归一-对账表.md                   人读版：概览 + 疑似组 + 高频名单
  rpi-logs/names_alias_overrides.json 人工裁定表（不存在时生成空模板）

运行：~/pyvenv/bin/python scripts/build_name_aliases.py
"""
import argparse
import collections
import csv
import json
import pathlib
import sqlite3
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import name_norm

ROOT = pathlib.Path(__file__).resolve().parent.parent
DB = ROOT / "raw" / "meta.sqlite3"
OUT_DIR = ROOT / "rpi-logs"
CSV_PATH = OUT_DIR / "names_alias.csv"
MD_PATH = ROOT / "名字归一-对账表.md"
OVERRIDES = OUT_DIR / "names_alias_overrides.json"

OVERRIDE_TEMPLATE = {
    "_说明": "键为需要并入的写法，值为目标规范名；键值会先做归一（去括号/空白/大小写）。",
    "_示例": {"文驰 Vinchi": "文驰Vinchi"},
    "aliases": {},
}


def load_credits(db_path):
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        "SELECT song_id, role_key, names_json, source FROM lyrics_credits"
    ).fetchall()
    conn.close()
    return rows


def collect(rows):
    counter = collections.Counter()
    roles = collections.defaultdict(set)
    sources = collections.defaultdict(set)
    songs = collections.defaultdict(set)
    multi = 0
    for song_id, role_key, names_json, source in rows:
        try:
            names = json.loads(names_json or "[]")
        except json.JSONDecodeError:
            continue
        names = [
            str(n).strip()
            for n in names
            if str(n).strip() and not name_norm.is_junk(str(n))
        ]
        if len(names) > 1:
            multi += 1
        for name in names:
            counter[name] += 1
            roles[name].add(role_key)
            sources[name].add(source)
            songs[name].add(song_id)
    return counter, roles, sources, songs, multi


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("--csv", default=str(CSV_PATH))
    ap.add_argument("--md", default=str(MD_PATH))
    ap.add_argument("--overrides", default=str(OVERRIDES))
    args = ap.parse_args()

    rows = load_credits(args.db)
    counter, roles, sources, songs, multi = collect(rows)
    canonical = name_norm.build_canonical(counter)

    groups = collections.defaultdict(list)
    for name, count in counter.items():
        key = name_norm.normalize_name(name)
        if not key:
            continue
        groups[key].append((name, count))
    suspicious = {k: v for k, v in groups.items() if len(v) > 1}
    suspicious = dict(
        sorted(suspicious.items(), key=lambda kv: -sum(c for _, c in kv[1]))
    )
    merged_names = sum(len(v) for v in suspicious.values())

    out_csv = pathlib.Path(args.csv)
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            ["归一键", "规范名", "变体", "次数", "角色", "来源", "歌曲数", "建议"]
        )
        for key, variants in suspicious.items():
            best = canonical.get(key, variants[0][0])
            for name, count in sorted(variants, key=lambda kv: -kv[1]):
                suggestion = "保留" if name == best else f"并入「{best}」"
                writer.writerow(
                    [
                        key,
                        best,
                        name,
                        count,
                        "/".join(sorted(roles[name])),
                        "/".join(sorted(sources[name])),
                        len(songs[name]),
                        suggestion,
                    ]
                )

    overrides_path = pathlib.Path(args.overrides)
    if not overrides_path.exists():
        overrides_path.parent.mkdir(parents=True, exist_ok=True)
        overrides_path.write_text(
            json.dumps(OVERRIDE_TEMPLATE, ensure_ascii=False, indent=1) + "\n",
            encoding="utf-8",
        )

    frequent = [
        (n, c) for n, c in counter.most_common() if c >= 2 and len(groups[name_norm.normalize_name(n)]) == 1
    ]

    lines = []
    lines.append("# 名字归一-对账表\n")
    lines.append(
        "由 [build_name_aliases.py](scripts/build_name_aliases.py) 生成，"
        f"数据源 `raw/meta.sqlite3` 的 `lyrics_credits`。\n"
    )
    lines.append("## 概览\n")
    lines.append("| 指标 | 数值 |\n| --- | --- |")
    lines.append(f"| 署名行 | {len(rows):,} |")
    lines.append(f"| 唯一人名（原始写法） | {len(counter):,} |")
    lines.append(f"| 出现 ≥2 次的名字 | {sum(1 for c in counter.values() if c >= 2):,} |")
    lines.append(f"| 归一后疑似同人组 | {len(suspicious):,} |")
    lines.append(f"| 涉及变体写法 | {merged_names:,} |")
    lines.append(f"| 归一后人数 | {len(groups):,} |")
    lines.append(f"| 多值署名行（`A、B`） | {multi:,} |")
    lines.append("")
    lines.append("归一规则：NFKC（全角转半角）→ 去括号标注（含错配括号）→ 去空白 → 去 `・·-—/` → 去首尾标点 → 小写折叠。")
    lines.append("括号内容按约定当噪声剥离，`文驰Vinchi (HOYO-MiX)` 与 `文驰Vinchi` 视为同一人，团体归属不进图。")
    lines.append("")
    lines.append("## 怎么用\n")
    lines.append(f"1. 打开 `rpi-logs/names_alias.csv`，看「疑似组」的 {len(suspicious)} 组变体；")
    lines.append(f"2. 在 `rpi-logs/names_alias_overrides.json` 的 `aliases` 里写 `{{\"要并入的写法\": \"目标名\"}}`，键值都会先归一；")
    lines.append("3. 重跑 `~/pyvenv/bin/python scripts/deep_network_v2.py`，图会按裁定结果合并节点。")
    lines.append("")
    lines.append("## 疑似组明细\n")
    lines.append("| 归一键 | 规范名 | 变体（次数） | 角色 |")
    lines.append("| --- | --- | --- | --- |")
    for key, variants in suspicious.items():
        best = canonical.get(key, variants[0][0])
        detail = "、".join(f"{n}（{c}）" for n, c in sorted(variants, key=lambda kv: -kv[1]))
        role_set = sorted({r for n, _ in variants for r in roles[n]})
        lines.append(f"| `{key}` | {best} | {detail} | {'/'.join(role_set)} |")
    lines.append("")
    lines.append("## 高频且无变体（出现 ≥2 次，Top 50）\n")
    lines.append("| 名字 | 次数 | 角色 |")
    lines.append("| --- | --- | --- |")
    for name, count in frequent[:50]:
        lines.append(f"| {name} | {count} | {'/'.join(sorted(roles[name]))} |")
    lines.append("")

    out_md = pathlib.Path(args.md)
    out_md.write_text("\n".join(lines), encoding="utf-8")

    print(
        json.dumps(
            {
                "credits": len(rows),
                "names": len(counter),
                "groups": len(groups),
                "suspicious_groups": len(suspicious),
                "variants": merged_names,
                "csv": str(out_csv.relative_to(ROOT)),
                "md": str(out_md.relative_to(ROOT)),
                "overrides": str(overrides_path.relative_to(ROOT)),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
