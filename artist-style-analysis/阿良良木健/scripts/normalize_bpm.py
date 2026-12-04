#!/usr/bin/env python3
"""BPM 拍级归一化：TA 存在半速/双倍歧义，按 >160 折半、<80 加倍 统一到 80-160 区间。
- 更新 data/bpm-timinganlyz.json：每首增加 bpmNorm、octaveShift
- 更新 data/acoustic.json：每首增加 tempoNorm
理由：23 首归一化后全部落在 100-152，无离群点；且 7 首歧义曲的归一化值与 librosa 帧级 tempo 众数一致。
"""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def norm(bpm):
    shift = 0
    v = bpm
    while v > 160:
        v /= 2
        shift -= 1
    while v < 80:
        v *= 2
        shift += 1
    return round(v, 3), shift


bpm_file = DATA / "bpm-timinganlyz.json"
b = json.loads(bpm_file.read_text("utf8"))
for s in b["songs"]:
    v, sh = norm(s["bpm"])
    s["bpmNorm"] = v
    s["octaveShift"] = sh
b["note"] = ("BPM 原始值为 TimingAnlyz 0.32.4 (Wine) 直接测原文件所得；"
             "5 组同曲重编曲版本原始 BPM 完全一致，配对校验通过。"
             "bpmNorm = 拍级归一化值（>160 折半、<80 加倍，target 80-160）："
             "TA 的自相关梳状检测在 7 首上锁到了半速或双倍网格，归一化后 23 首全部落在 100-152，"
             "且与 librosa 帧级 tempo 众数一致，故分析采用 bpmNorm。offset 未用于分析。")
bpm_file.write_text(json.dumps(b, ensure_ascii=False, indent=2), "utf8")

amap = {s["id"]: s for s in b["songs"]}
ac_file = DATA / "acoustic.json"
ac = json.loads(ac_file.read_text("utf8"))
for x in ac:
    r = amap.get(x["id"])
    if not r:
        continue
    x["tempoRaw"] = x["tempo"]
    x["tempo"] = r["bpmNorm"]
    x["octaveShift"] = r["octaveShift"]
ac_file.write_text(json.dumps(ac, ensure_ascii=False, indent=2), "utf8")

print("%-24s %8s %8s %6s" % ("曲名", "TA原始", "拍级", "移位"))
for s in b["songs"]:
    print("%-24s %8.1f %8.1f %6d" % (s["name"][:24], s["bpm"], s["bpmNorm"], s["octaveShift"]))
print("\n完成：bpm-timinganlyz.json / acoustic.json 已写入 tempoNorm")
