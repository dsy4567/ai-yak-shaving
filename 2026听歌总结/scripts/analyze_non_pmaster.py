#!/usr/bin/env python3
"""非 P 主、声库 TOP 40（初版）：从艺人排行里剔除声库与 P 主，剩下的按播放降序取前 40。

口径：
- 播放基数与艺人归属沿用 `data/artists/artist_ranking_2026.csv`（= `top_songs_2026.csv`
  的 total，同刻去重与同作品合并后的 13,879 次 / 3,537 首；按艺人名聚合、参与计）。
- 剔除两类条目：
  - 声库 / 虚拟歌手：洛天依（含 Official）、初音ミク、乐正绫、星尘（含 infinity/Official/
    Minus）、言和、心华、重音テト、诗岸、鏡音リン/レン、KAITO、MEIKO、巡音ルカ、GUMI、
    音街ウナ、海伊、赤羽、徵羽摩柯、乐正龙牙、墨清弦、牧心、小鱼豆腐 等；引擎署名 `VOCALOID`
    与多声库合并条目（`洛天依 / 言和`、`初音ミク / 洛天依`）同列。
  - P 主：`analyze_pmasters.py` 里用户 2026-12-26 确认的 32 位，外加初版人工补判的
    `PM_EXTRA`（≥24 播的其余创作者，如 ilem、ピノキオピー、40mP、JUSF周存、雨巷独酌）。
- VTuber 兼创作者（兰音Reine、泠鸢yousa）按 2026-12-27 用户口径**移入本榜并全量计播**
  （142 / 100，而不是 P 主榜的共现子集 42 / 14）。
- 每条的类别与判定依据写在 `CATEGORY`，`待确认` 标记的是身份尚需人工核实的条目。

输入（只读）：data/artists/artist_ranking_2026.csv、data/artists/artist_song_map_2026.csv、
  data/artists/summary.json
输出（data/artists/）：non_pmaster_top40_2026.csv

用法：python3 scripts/analyze_non_pmaster.py [--top 40]
"""
import argparse
import collections
import csv
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import common as C  # noqa: E402
from analyze_pmasters import P_MASTERS  # noqa: E402

OUT_DIR = C.DATA_DIR / "artists"
RANK_CSV = OUT_DIR / "artist_ranking_2026.csv"
MAP_CSV = OUT_DIR / "artist_song_map_2026.csv"
SUM_JSON = OUT_DIR / "summary.json"

# 声库 / 虚拟歌手（含引擎署名与多声库合并条目）
VIRTUAL_SINGERS = {
    "洛天依Official", "洛天依", "初音ミク", "乐正绫", "星尘", "星尘infinity", "星尘Infinity",
    "星尘Official", "星尘Minus", "言和", "心华", "重音テト", "诗岸", "鏡音リン", "鏡音レン",
    "KAITO", "MEIKO", "巡音ルカ", "GUMI", "音街ウナ", "海伊", "赤羽", "徵羽摩柯", "乐正龙牙",
    "墨清弦", "牧心", "苍穹", "小鱼豆腐（虚拟歌手）", "VOCALOID",
    "洛天依 / 言和", "初音ミク / 洛天依",
}

# VTuber 兼创作者：2026-12-27 用户口径从 P 主榜移入本榜，且播放量全量计入
VTUBER_CREATORS = {"兰音Reine", "泠鸢yousa"}

# 初版人工补判的 P 主（≥24 播、非 32 位确认名单），后续由用户逐条修正
PM_EXTRA = [
    "星葵77", "小熠IVAC", "Grid格子", "BoyuanP", "ピノキオピー", "PoppoOVO", "北山薇",
    "livetune", "直到凌晨也无法安眠。", "JUSF周存", "ilem", "1-Zero", "雨巷独酌", "乌托邦P",
    "爆音常安", "鸽稀拉", "Evalia", "MOCKER44.", "砖厂浪人", "40mP", "溱绫西陌", "豆腐P",
    "哈士奇P", "QGRay", "汤汤", "Kevinz", "桑葚上的猴子", "文舞bin", "娅娅酱", "花间有鹿来",
    "提糯Tino", "海鲜面", "花水r", "doriko", "空气凝", "乱心", "URUUT", "亚小琨", "依溪禾",
    "三省", "文安笙", "Chevy", "爆裂菊是也", "赛亚sya", "张卡斯", "桐叶_tongye", "墨老板",
    "Daily天利", "神兔小P", "这是V启", "JuiceP", "动点", "双狐座", "Imy", "Dizzy.TC3",
    "cosMo@暴走P", "纪粹希", "凌尘_P", "伊野奏", "ナユタン星人", "Calia-林焰", "鸾音鹤信",
    "Days", "Creuzer", "ZT无极",
    "MIMI", "香椎モイミ", "乌龟Sui", "末离", "梨沙子P", "Kira雨辰", "ジミーサムP",
    "绛舞乱丸", "青天纤云·纳兰清婧", "星语落枫", "色匠", "落骞", "翼雪兰心", "花汐玖.Alive",
    # 2026-12-27 用户逐条改判：以下 7 位由「真人歌手/唱见」「海外制作人」改归 P 主
    "凤梨酥", "欧Ωhm", "恩雅NYA", "暗猫", "Giga", "Mara", "Ci茜",
]

# 类别与判定依据（初版，标「待确认」的等人工核实）
CATEGORY = {
    "HOYO-MiX": ("厂牌", "米哈游音乐团队，原神/星穹铁道 OST 署名条目"),
    "塞壬唱片-MSR": ("厂牌", "明日方舟音乐厂牌 Monster Siren Records"),
    "兰音Reine": ("VTuber", "B 站虚拟 UP 主，兼为虚拟歌手写歌；按 2026-12-27 口径全量计播"),
    "平行四界Quadimension": ("社团/厂牌", "虚拟歌手社团条目，曲目均标注虚拟歌手演唱（争议同 §4）"),
    "25時、ナイトコードで。": ("游戏企划组合", "《世界计划》组合，角色演唱，非个人创作者"),
    "泠鸢yousa": ("VTuber", "虚拟 UP 主/唱见，兼创作虚拟歌手曲；全量计播"),
    "Hanser": ("真人唱见", "B 站 UP 主/唱见，真人演唱"),
    "三Z-STUDIO": ("厂牌", "米哈游《崩坏：星穹铁道》音乐团队"),
    "Metablue赛博蓝": ("真人唱见（待确认）", "仅《中华少女·终》+伴奏 2 首，身份未落实"),
    "肥皂菌丨珉珉的猫咪丨": ("真人唱见", "《中华铄金娘》人声本家演唱版"),
    "忘川风华录": ("国风企划", "大型国风音乐企划，真人歌手演唱"),
    "三无Marblue": ("真人唱见", "B 站唱见"),
    "P*Light": ("海外制作人", "日本 HARDCORE/EDM 制作人，非中V 系 P 主"),
    "Forts": ("海外制作人", "《Radiant》等塞壬唱片合作曲作者"),
    "水瀬いのり": ("真人歌手", "日本声优歌手"),
    "哔哩哔哩拜年纪": ("平台企划", "B 站拜年纪官方账号，多人合作曲"),
    "YOASOBI": ("真人组合", "日本双人组合"),
    "阿萨Aza": ("VTuber", "B 站虚拟 UP 主，真人演唱"),
    "花玲": ("真人唱见/声优", "真人演唱署名"),
    "Akie秋绘": ("真人唱见", "13 首，含《人类求生记录》《elm》等"),
    "喵☆酱": ("真人唱见/声优", "真人演唱署名"),
    "知更鸟": ("游戏角色", "《崩坏：星穹铁道》角色歌手（真人代唱、角色署名）"),
    "PIKASONIC": ("海外制作人", "日本 EDM 制作人"),
    "棗いつき": ("海外唱见", "日本唱见，多首 feat. 署名"),
    "Mili": ("海外乐队", "日本独立乐队"),
    "亞細亞曠世奇才": ("待确认", "2 首（《反乌托邦Pt.2》《花骨朵》），身份未落实"),
    "茶理理": ("真人唱见", "B 站唱见"),
    "Reol": ("海外歌手", "日本创作歌手"),
    "RANASOL": ("海外唱见", "《Mystic Light Quest》等，feat. 署名"),
    "花筝Anly": ("待确认", "仅《海浪SeaWaves》1 首"),
    "米津玄師": ("海外歌手", "日本创作歌手"),
    "Mingai": ("待确认", "仅《Sky of Rainbows》1 首"),
    "铁痕电台-MSR": ("厂牌", "明日方舟 MSR 旗下电台/子厂牌条目"),
    "宴宁": ("真人唱见（待确认）", "《让风告诉你》等 6 首"),
    "Vivid BAD SQUAD": ("游戏企划组合", "《世界计划》组合"),
    "Madeon": ("海外制作人", "《Shelter》"),
    "Porter Robinson": ("海外制作人", "《Shelter》"),
    "flybanana": ("待确认", "仅《遥远小镇的我》1 首"),
    "浅游": ("待确认", "仅《星光筑造少女》1 首"),
    "陈秋桦": ("真人歌手（待确认）", "仅《那个夏天，我们还以为世界小得可怜》1 首"),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--top", type=int, default=25)
    args = ap.parse_args()

    rows = list(csv.DictReader(open(RANK_CSV, encoding="utf-8")))
    total_plays = sum(int(r["plays"]) for r in rows)  # 参与计，各艺人之和 > 13,879
    base = 13879  # 与 summary.json 的 total_plays 一致的播放基数

    sid_of = {}
    for r in csv.DictReader(open(MAP_CSV, encoding="utf-8")):
        sid_of[(r["artist"], r["song_name"])] = r["song_id"]

    # VTuber 兼创作者按 2026-12-27 口径从 P 主移到本榜（全量计播）
    excluded = (VIRTUAL_SINGERS | (set(P_MASTERS) - VTUBER_CREATORS) | set(PM_EXTRA))
    pool = [r for r in rows if r["artist"] not in excluded]
    pool.sort(key=lambda r: (-int(r["plays"]), -int(r["songs"]), r["artist"]))
    top = pool[:args.top]
    border = pool[args.top:]

    missing = [r["artist"] for r in top if r["artist"] not in CATEGORY]
    assert not missing, f"未给出类别判定：{missing}"

    out = []
    for i, r in enumerate(top, 1):
        cat, note = CATEGORY[r["artist"]]
        out.append({
            "rank": i,
            "artist": r["artist"],
            "plays": int(r["plays"]),
            "share_total_pct": round(int(r["plays"]) / base * 100, 2),
            "songs": int(r["songs"]),
            "avg_plays_per_song": r["avg_plays_per_song"],
            "top_song": r["top_song"],
            "top_song_id": sid_of.get((r["artist"], r["top_song"]), ""),
            "top_song_plays": int(r["top_song_plays"]),
            "category": cat,
            "note": note,
        })

    cols = ["rank", "artist", "plays", "share_total_pct", "songs", "avg_plays_per_song",
            "top_song", "top_song_id", "top_song_plays", "category", "note"]
    out_csv = OUT_DIR / f"non_pmaster_top{args.top}_2026.csv"
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(out)

    cat_n = collections.Counter(r["category"] for r in out)
    print(f"剔除声库 {len(VIRTUAL_SINGERS)} 类 / P 主 {len(set(P_MASTERS) | set(PM_EXTRA))} 位后，"
          f"候选池 {len(pool)} 位；取前 {args.top}")
    print("类别构成：" + "、".join(f"{k} {v}" for k, v in cat_n.most_common()))
    print(f"第 {args.top} 名 {out[-1]['artist']} {out[-1]['plays']} 播；"
          f"第 {args.top + 1} 名 {border[0]['artist']} {border[0]['plays']} 播")
    for r in out:
        print(f"  {r['rank']:>2}. {r['plays']:>4} ({r['share_total_pct']:>4.2f}%) "
              f"{r['songs']:>3}首 {r['category']:<12} {r['artist']} — {r['top_song']}"
              f"({r['top_song_plays']})")
    print(f"写出 {C.rel(out_csv)}")


if __name__ == "__main__":
    main()
