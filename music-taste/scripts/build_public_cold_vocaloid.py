#!/usr/bin/env python3
# 从最近 1000 首喜欢中筛低热度虚拟歌手曲，与 core 冷门子集合并
# 仅生成新的公共歌单导入文本，不修改 master/core/side 原文件

import csv
import json
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path("/home/dsy/Projects/temp/music-taste")
sys.path.insert(0, str(ROOT / "scripts"))
from build_maybe_like import COVER_RE, voicebanks_of  # noqa: E402

UID = 8223493733
TAKE = 1000
API = "http://127.0.0.1:3000"
WRONG_IDS = {1318033811, 1318033816, 1318033815}


def get(path):
    out = subprocess.run(
        ["curl", "-s", "--max-time", "20", f"{API}/{path}"],
        capture_output=True, text=True,
    ).stdout
    return json.loads(out)


def fetch_liked_details():
    ids = get(f"likelist?uid={UID}").get("ids") or []
    recent = ids[:TAKE]
    songs = []
    for i in range(0, len(recent), 200):
        data = get("song/detail?ids=" + ",".join(map(str, recent[i:i + 200])))
        songs += data.get("songs") or []
        time.sleep(0.4)
    by_id = {int(s["id"]): s for s in songs}
    ordered = [by_id[i] for i in recent if i in by_id]
    raw_dir = ROOT / "raw/likes"
    raw_dir.mkdir(parents=True, exist_ok=True)
    json.dump(
        {"generated_at": "2026-12-07", "liked_total": len(ids), "take": TAKE, "songs": ordered},
        open(raw_dir / "liked_recent1000_details_2026-12-07.json", "w"),
        ensure_ascii=False,
    )
    return ordered


def main():
    liked = fetch_liked_details()

    # core 全量用于跨歌单去重；core 冷门子集仅用于统计
    core_all = list(csv.DictReader(open(ROOT / "rpi-logs/my_maybe_like_core.csv", encoding="utf-8-sig")))
    core_ids = {int(r["song_id"]) for r in core_all}
    core_cold = [
        r for r in core_all
        if r["cold30"] == "1" and r["likely_cover"] == "0" and r["wrong_match"] == "0"
    ]

    merged = {}

    excluded_core = 0
    excluded_core_songs = []
    excluded_cover = excluded_unavailable = excluded_wrong = 0
    excluded_cover_songs = []
    liked_cold = 0
    for s in liked:
        sid = int(s["id"])
        names = [str(a.get("name") or "") for a in (s.get("ar") or [])]
        artists = "/".join(x for x in names if x)
        name = s.get("name", "")
        pop = int(s.get("pop") or 0)
        vbs = voicebanks_of(names)
        if sid in WRONG_IDS:
            excluded_wrong += 1
            continue
        if not vbs or not (0 < pop <= 30):
            continue
        liked_cold += 1
        if sid in core_ids:
            excluded_core += 1
            excluded_core_songs.append({
                "song_id": sid, "name": name, "artists": artists, "pop": pop,
            })
            continue
        if COVER_RE.search(name + " " + artists):
            excluded_cover += 1
            excluded_cover_songs.append({
                "song_id": sid, "name": name, "artists": artists, "pop": pop,
            })
            continue
        st = s.get("st")
        if st is not None and int(st) < 0:
            excluded_unavailable += 1
            continue
        merged[sid] = {
            "song_id": sid,
            "song_name": name,
            "artists": artists,
            "album": (s.get("al") or {}).get("name", ""),
            "pop": pop,
            "voicebanks": "|".join(vbs),
            "primary_voicebank": vbs[0] if vbs else "",
            "cold15": 1 if pop <= 15 else 0,
            "source": "liked_recent1000",
            "in_core": 0,
            "st": st,
            "fee": s.get("fee", ""),
        }

    rows = sorted(merged.values(), key=lambda r: (r["pop"], r["song_name"], r["song_id"]))

    # 导入文本按“歌手 歌名”去重
    lines = []
    seen = set()
    for r in rows:
        line = f"{r['artists'].strip()} {r['song_name'].strip()}"
        if line in seen:
            continue
        seen.add(line)
        r["import_line"] = line
        lines.append(line)

    out = ROOT / "rpi-logs"
    fields = ["song_id", "song_name", "artists", "album", "pop", "voicebanks",
              "primary_voicebank", "cold15", "source", "in_core", "st", "fee", "import_line"]
    with open(out / "public_cold_vocaloid.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in fields})

    (out / "public_cold_vocaloid_import_artist_first.txt").write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    (out / "public_cold_vocaloid_ids.txt").write_text(
        "\n".join(str(r["song_id"]) for r in rows) + "\n", encoding="utf-8"
    )

    summary = {
        "generated_at": "2026-12-07",
        "liked_total": len(liked),
        "liked_voicebank": sum(1 for s in liked if voicebanks_of([str(a.get("name") or "") for a in (s.get("ar") or [])])),
        "liked_cold30_voicebank": liked_cold,
        "excluded_cover": excluded_cover,
        "excluded_cover_songs": excluded_cover_songs,
        "excluded_unavailable": excluded_unavailable,
        "excluded_wrong": excluded_wrong,
        "excluded_core": excluded_core,
        "excluded_core_songs": excluded_core_songs,
        "core_total": len(core_all),
        "core_cold": len(core_cold),
        "overlap_core": excluded_core,
        "public_total": len(rows),
        "import_lines": len(lines),
        "cold15": sum(1 for r in rows if r["cold15"]),
        "pop_bands": {
            "1-15": sum(1 for r in rows if 0 < r["pop"] <= 15),
            "16-30": sum(1 for r in rows if 15 < r["pop"] <= 30),
        },
        "voicebank_counts": dict(Counter(r["primary_voicebank"] for r in rows)),
        "source_counts": dict(Counter(r["source"] for r in rows)),
        "suggested_desc": "从个人喜欢的歌中筛出的低热度虚拟歌手曲（pop≤30），已排除 core 歌单已有曲目；不含纯伴奏/错配；翻唱/remix 粗略过滤；按热度从冷到热排序。欢迎同好补充。",
    }
    json.dump(summary, open(out / "public_cold_vocaloid_summary.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
