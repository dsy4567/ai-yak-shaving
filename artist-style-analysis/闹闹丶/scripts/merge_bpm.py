#!/usr/bin/env python3
"""把 TimingAnlyz 的测量结果与 songs.json 合并，写 data/bpm-timinganlyz.json"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# 由 audio/<序号>-<id>.mp3 的名称与 TimingAnlyz 输出对应
RAW = {
    "01-2616731014.mp3": (172.998, 322),
    "02-1927952506.mp3": (175.000, 321),
    "03-3329338257.mp3": (184.000, 65),
    "04-1299289240.mp3": (179.998, 316),
    "05-3442253505.mp3": (179.998, 145),
    "06-2136494887.mp3": (110.001, 252),
    "07-2623805191.mp3": (161.000, 352),
    "08-2726658009.mp3": (132.000, 430),
    "09-537076556.mp3": (107.000, 541),
    "10-1368969487.mp3": (195.999, 282),
    "11-1966026977.mp3": (161.999, 345),
    "12-1324552922.mp3": (72.499, 803),
    "13-2732165294.mp3": (155.999, 363),
    "14-3353204724.mp3": (179.999, 311),
    "15-2063879192.mp3": (185.998, 299),
    "16-3455227630.mp3": (174.001, 322),
    "17-1865377022.mp3": (174.001, 323),
    "18-510673184.mp3": (120.000, 483),
    "19-1944773529.mp3": (135.000, 423),
    "20-2143092413.mp3": (176.001, 317),
}


def main():
    songs = json.loads((DATA / "songs.json").read_text("utf8"))["songs"]
    rows = []
    for s in songs:
        key = Path(s["audioFile"]).name if s.get("audioFile") else None
        if not key or key not in RAW:
            print("缺测：", s["name"])
            continue
        bpm, off = RAW[key]
        rows.append({"index": s["index"], "id": s["id"], "name": s["name"], "bpm": round(bpm, 3), "offsetMs": off})
    out = {
        "source": "TimingAnlyz 0.32.4 (Wine)，直接测原文件 48kHz",
        "note": "BPM 可信；offset 可能差 1/x 拍，仅作参考，未用于分析",
        "songs": rows,
    }
    (DATA / "bpm-timinganlyz.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), "utf8")
    print(f"完成：data/bpm-timinganlyz.json（{len(rows)} 首）")


if __name__ == "__main__":
    main()
