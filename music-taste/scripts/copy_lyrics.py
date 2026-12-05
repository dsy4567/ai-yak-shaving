#!/usr/bin/env python3
"""Copy a subset of the Pi's lyric cache into the project.

The full cache is 10,532 files / 27 MB (one .lrc per song id, plus a .t.lrc
translation).  Copying all of it is unnecessary for text analysis and the
lyrics are third-party copyrighted material, so this only takes:

  * the top 1,500 songs by play count (frequency-weighted)
  * 500 songs sampled at random from the rest (unbiased background)

Output: lyrics_sample/<id>.lrc (+ .t.lrc), lyrics_sample/manifest.json
"""
import json
import random
import shutil
from pathlib import Path

SRC = Path("/home/dsy/sshfs_rpi/rpi-tools/data/lyrics")
ROOT = Path("/home/dsy/Projects/temp/music-taste")
OUT = ROOT / "lyrics_sample"
TOP_N, RAND_N, SEED = 1500, 500, 42


def main():
    songs = [json.loads(l) for l in open(ROOT / "rpi-logs/songs.jsonl", encoding="utf-8")]
    songs = [s for s in songs if s.get("song_id") and s["plays"] > 0]
    songs.sort(key=lambda s: -s["plays"])
    top, rest = songs[:TOP_N], songs[TOP_N:]
    random.seed(SEED)
    picked = top + random.sample(rest, min(RAND_N, len(rest)))

    OUT.mkdir(exist_ok=True)
    manifest, n_files, n_bytes, missing = [], 0, 0, 0
    for s in picked:
        sid = str(s["song_id"])
        got = []
        for src in SRC.glob(f"{sid}*.lrc"):
            dst = OUT / src.name
            shutil.copyfile(src, dst)
            got.append(src.name)
            n_files += 1
            n_bytes += dst.stat().st_size
        if not got:
            missing += 1
        manifest.append({"song_id": sid, "name": s.get("name"), "plays": s["plays"],
                         "files": got})

    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"songs picked={len(picked)} top={len(top)} random={len(rest) and min(RAND_N, len(rest))}")
    print(f"files copied={n_files} size={n_bytes/1e6:.1f} MB missing={missing}")
    print(f"play coverage={sum(s['plays'] for s in picked)/sum(s['plays'] for s in songs)*100:.1f}%")


if __name__ == "__main__":
    main()
