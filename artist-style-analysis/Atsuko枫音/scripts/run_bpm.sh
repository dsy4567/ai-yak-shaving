#!/bin/bash
# 逐首调用 TimingAnlyz 分析 BPM/Offset，输出追加到 data/bpm-raw.txt
# 用法：./run_bpm.sh [起始索引] [结束索引]（1-based，含端点）
set -u
TOOL=/home/dsy/Projects/temp/timing-analyzer-analysis
ROOT=/home/dsy/Projects/temp/artist-style-analysis/Atsuko枫音
export XDG_RUNTIME_DIR=/home/dsy/.cache/wine-xdg
export WINEPREFIX=/home/dsy/.cache/wine-atsuko
mkdir -p "$XDG_RUNTIME_DIR" "$WINEPREFIX"
cd "$TOOL" || exit 1

START=${1:-1}
END=${2:-999}
LIST=$(node -e "const d=require('$ROOT/data/songs.json');console.log(d.songs.filter(s=>s.index>=$START&&s.index<=$END).map(s=>s.audioFile).join(' '))")
[ "$START" = "1" ] && : > "$ROOT/data/bpm-raw.txt"
for rel in $LIST; do
  echo "=== $(basename "$rel")" | tee -a "$ROOT/data/bpm-raw.txt"
  timeout 240 wine orig.exe "$ROOT/$rel" x 2>&1 \
    | grep -E "^BPM:|^Offset:" | tee -a "$ROOT/data/bpm-raw.txt"
done
