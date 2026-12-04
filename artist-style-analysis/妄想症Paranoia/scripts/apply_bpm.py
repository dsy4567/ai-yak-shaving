#!/usr/bin/env python3
"""BPM 人工裁定 + 回写 acoustic.json
裁定依据：TimingAnlyz 原值 + 全频自相关（bpm-crosscheck.json）+ 歌词行间隔拍数自检。
只改有半速/双倍/非整数歧义的曲目，其余保留 TA 原值。
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# id -> (bpm, tactus, note)
FIX = {
    41656158: (130.0, 130.0, "TA 报 65（半速），ACF 129.2、行间隔 3.6s≈7.8 拍，取 130"),
    2729367954: (105.0, 105.0, "TA 报 210（双倍），kick 自相关 105.5 最强，取 105"),
    2159791759: (200.0, 100.0, "TA 200；kick 99.4 强于 200，感知拍速可能为 100"),
    411356060: (181.1, 181.1, "非整数值；行间隔 2.7s≈8.15 拍，疑与 90.5 存在半速歧义"),
    411988633: (126.0, 63.0, "器乐序曲，ACF 63 为半速，保留 126"),
    2729373908: (200.0, 100.0, "TA 200，ACF 198.8 一致；行间隔 2.72s，慢速感知疑为 100"),
    2729375153: (200.0, 100.0, "TA 200；重拍自相关 50.2（4 倍细分），感知拍速疑为 100"),
}

bpm = json.loads((DATA / "bpm-timinganlyz.json").read_text("utf8"))
for s in bpm["songs"]:
    if s["id"] in FIX:
        b, tactus, note = FIX[s["id"]]
        s["bpmTimingAnlyz"] = s["bpm"]
        s["bpm"] = b
        s["tactus"] = tactus
        s["note"] = note
bpm["note"] = ("BPM 优先取 TimingAnlyz；对半速/双倍/非整数歧义逐首人工裁定（见各曲 note）。"
               "tactus 为自相关感知拍速参考值，未替换 bpm。")
(DATA / "bpm-timinganlyz.json").write_text(json.dumps(bpm, ensure_ascii=False, indent=2), "utf8")

bpm_map = {x["id"]: x["bpm"] for x in bpm["songs"]}
for f in ("acoustic.json", "acoustic-inst.json"):
    p = DATA / f
    if not p.exists():
        continue
    rows = json.loads(p.read_text("utf8"))
    changed = 0
    for r in rows:
        if r["id"] in bpm_map:
            if "tempoLibrosa" not in r and abs(r["tempo"] - bpm_map[r["id"]]) > 0.01:
                r["tempoLibrosa"] = r["tempo"]
            r["tempo"] = round(bpm_map[r["id"]], 2)
            changed += 1
    p.write_text(json.dumps(rows, ensure_ascii=False, indent=2), "utf8")
    print(f"{f}: 覆盖 {changed} 首 tempo")
print("完成")
