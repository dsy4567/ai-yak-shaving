#!/bin/bash
# 逐首调用 TimingAnlyz 并把 BPM/Offset 原始输出存到 data/bpm-raw.txt
# BPM 打在 stderr，需 2>&1；wineserver 需要可写 XDG_RUNTIME_DIR 与独立 WINEPREFIX。
set -u
TOOL=/home/dsy/Projects/temp/timing-analyzer-analysis
ROOT=/home/dsy/Projects/temp/artist-style-analysis/阿良良木健
export XDG_RUNTIME_DIR=/home/dsy/.cache/wine-xdg
export WINEPREFIX=/home/dsy/.cache/wine-allmj
mkdir -p "$XDG_RUNTIME_DIR" "$WINEPREFIX"
cd "$TOOL" || exit 1

LIST=$(node -e "const d=require('$ROOT/data/songs.json');console.log(d.songs.map(s=>s.audioFile).join(' '))")
: > "$ROOT/data/bpm-raw.txt"
for rel in $LIST; do
  echo "=== $(basename "$rel")" | tee -a "$ROOT/data/bpm-raw.txt"
  timeout 300 wine orig.exe "$ROOT/$rel" x 2>&1 \
    | grep -E "^BPM:|^Offset:" | tee -a "$ROOT/data/bpm-raw.txt"
done
echo "DONE"
