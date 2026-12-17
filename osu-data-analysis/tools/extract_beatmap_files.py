#!/usr/bin/env python3
"""从本机 osu!lazer 文件仓库（内容寻址）提取指定谱面集/歌曲的文件。

用法:
  python3 extract_beatmap_files.py --title 躬行仙事记 --out <dir>
  python3 extract_beatmap_files.py --md5 167b7e2ad76fed83ad8ee22cc7777abb --out <dir>
  python3 extract_beatmap_files.py --title 躬行仙事记 --osz <set>.osz --out <dir>

背景:
  lazer 的 files/ 用 SHA-256 命名，没有「谱面集 → 文件」的直接索引。本脚本用
  data/raw/*/beatmaps.jsonl（由 scan_store.py 生成，含每个 .osu 的 md5/sha256）
  精确定位 .osu；音频/背景等非 .osu 文件通过 --osz 提供的文件名→内容哈希清单
  到仓库里取同一份字节（这样既保证与谱面同源，又不需要联网或解析 Realm 链接层）。

选项:
  --store     lazer 数据目录（含 files/），默认 /data/dsy/dsy.local.share.osu
  --beatmaps  beatmaps.jsonl 路径，可多次指定；默认读 osu-data-analysis 的 pc/phone
  --title     按 TitleUnicode / Title 精确匹配
  --md5       按谱面 md5 精确匹配（可重复或逗号分隔）
  --set-id    按 BeatmapSetID 匹配
  --osz       可选，谱面包路径；用于把非 .osu 文件也一并从仓库取出
  --out       输出目录（默认 ./extracted）
只读：不会修改 store 内任何文件。
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import zipfile

DEFAULT_STORE = "/data/dsy/dsy.local.share.osu"
DEFAULT_BEATMAPS = [
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "raw", "pc", "beatmaps.jsonl"),
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "raw", "phone", "beatmaps.jsonl"),
]


def sanitize(name):
    return re.sub(r'[\\/:*?"<>|]+', "_", name).strip() or "untitled"


def store_path(store, sha256):
    return os.path.join(store, "files", sha256[0], sha256[:2], sha256)


def load_rows(paths):
    rows = []
    for p in paths:
        if not os.path.exists(p):
            print("warn: beatmaps 索引不存在:", p, file=sys.stderr)
            continue
        for line in open(p, encoding="utf-8"):
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def match_rows(rows, args):
    out, seen = [], set()
    for r in rows:
        hit = False
        if args.md5:
            hit = r.get("md5") in args.md5
        elif args.set_id:
            hit = str(r.get("BeatmapSetID") or "") == str(args.set_id)
        elif args.title:
            hit = args.title in (r.get("TitleUnicode"), r.get("Title"))
        if hit and r.get("sha256") not in seen:
            seen.add(r.get("sha256"))
            out.append(r)
    return out


def extract_osz_members(store, osz_path, out_dir):
    """把 osz 内每个文件按内容哈希从本机仓库取出；返回 (命中, 缺失)。"""
    hits, miss = [], []
    with zipfile.ZipFile(osz_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            h = hashlib.sha256()
            with zf.open(info) as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            sha = h.hexdigest()
            src = store_path(store, sha)
            if os.path.exists(src):
                dest = os.path.join(out_dir, sanitize(os.path.basename(info.filename)))
                shutil.copyfile(src, dest)
                hits.append((info.filename, sha, os.path.getsize(dest)))
            else:
                miss.append((info.filename, sha))
    return hits, miss


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--store", default=DEFAULT_STORE)
    ap.add_argument("--beatmaps", nargs="*", default=DEFAULT_BEATMAPS)
    ap.add_argument("--title")
    ap.add_argument("--md5")
    ap.add_argument("--set-id")
    ap.add_argument("--osz")
    ap.add_argument("--out", default="extracted")
    args = ap.parse_args()

    if args.md5:
        args.md5 = set(x.strip() for x in args.md5.split(",") if x.strip())
    if not (args.title or args.md5 or args.set_id):
        ap.error("至少给一个 --title / --md5 / --set-id")

    os.makedirs(args.out, exist_ok=True)
    rows = load_rows(args.beatmaps)
    picked = match_rows(rows, args)
    if not picked:
        print("没有匹配到谱面", file=sys.stderr)
        sys.exit(1)

    print(f"{'mode':>4} {'keys':>4} {'objects':>7}  creator / version")
    for r in picked:
        src = store_path(args.store, r["sha256"])
        if not os.path.exists(src):
            print("missing in store:", r["sha256"], file=sys.stderr)
            continue
        fname = f"{sanitize(r.get('Creator','?'))} - {sanitize(r.get('Version','?'))} [{r['md5'][:8]}].osu"
        shutil.copyfile(src, os.path.join(args.out, fname))
        keys = ""
        try:
            with open(src, encoding="utf-8-sig", errors="replace") as f:
                for line in f:
                    if line.startswith("CircleSize:"):
                        keys = line.split(":", 1)[1].strip()
                        break
        except Exception:
            pass
        print(f"{r.get('mode'):>4} {keys:>4} {r.get('objects'):>7}  {r.get('Creator')} / {r.get('Version')}")

    if args.osz:
        hits, miss = extract_osz_members(args.store, args.osz, args.out)
        print(f"\nosz 内文件从本机仓库取出: {len(hits)} 命中 / {len(miss)} 缺失")
        for name, sha, size in hits:
            print(f"  {size:>9}  {name}  {sha[:16]}")
        for name, sha in miss:
            print(f"  MISSING  {name}  {sha}", file=sys.stderr)


if __name__ == "__main__":
    main()
