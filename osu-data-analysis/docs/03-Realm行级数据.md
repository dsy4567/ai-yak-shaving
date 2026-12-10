# 03 Realm 行级数据（收藏夹）

- 状态：**收藏夹已解析**；`Score` / `File` / `Skin` / `RulesetSetting` 尚未做行级解码
- 工具：[realm_rows.py](../tools/realm_rows.py)（只读，解析在 `/tmp` 副本上进行）
- 产物：`data/raw/pc/collections.json`、`data/raw/phone/collections.json`
- 术语与口径见 [00-公共说明](00-公共说明.md)

## 1 为什么先做收藏夹

- 收藏夹是**用户主观口味的最强信号**，且只存在于 Realm，API 与 `.osr` 都拿不到；
- `Score` 的精确时间/判定/Mods 已由 2626 个 `.osr` 覆盖（仅差 PC 2 条、手机 32 条无回放的成绩），边际收益低；
- `File` / 音频映射可由 `.osu` 的 `AudioFilename` 与文件仓库直接还原，不必依赖 Realm。

## 2 Realm v24 行级格式（本次逆向结论）

| 结构 | 位置 / 布局 |
| --- | --- |
| 文件头 | `0..7` 主 top ref，`8..15` 备用 top，`16..19` magic `T-DB`，`20` format=24 |
| group top | `[0]` 表名数组，`[1]` 表引用数组 |
| 表 top（14 槽） | `[0]` spec，`[2]` cluster tree 根 |
| spec | `[0]` 列类型（DataType），`[1]` 列名，`[5]` 列 key |
| Array header | 第 4 字节：bit7 inner、bit6 has_refs、bit3-4 wtype、bit0-2 宽度指数；元素宽度 `(1<<n)>>1` 字节；size 为第 5-7 字节大端 24 位 |
| cluster（紧凑） | `[tagged_size, 列0, 列1, ...]`，行数 = `tagged_size>>1`；一般格式 `[keys_ref, 列0, ...]`，行数 = `keys.size-1` |
| inner 节点 | is_inner=1，子节点从槽 3 开始 |
| 字符串列 | 无 has_refs → 定宽内联（末字节 = 补零数）；有 has_refs → 元素为 ref，指向 ArraySmallBlobs（`[offsets, blob, nulls]`） |
| 字符串数组 | ArraySmallBlobs 的 blob 以 `\0` 分隔，offset 每项 +33（32 字符 MD5 + 1 个 `\0`） |
| Timestamp | 外层 2 个 ref = `[seconds(ArrayIntNull), nanos(int32)]`；ArrayIntNull 槽 0 是 null 哨兵，值从槽 1 开始 |
| 列类型码 | 0 Int / 1 Bool / 2 String / 8 Timestamp / 17 UUID |

> 两端 Realm 同为 v24，以上布局一致；解析全程只读副本。

## 3 收藏夹内容

### PC（5 个，90 张）

| 名称 | 张数 | 最后修改（UTC） |
| --- | ---: | --- |
| play later | 33 | 2025-07-05 |
| 89% | 1 | 2025-07-05 |
| fc | 10 | 2025-07-19 |
| 94% | 42 | 2025-08-04 |
| ai | 4 | 2026-07-25 |

### 手机（9 个，769 张）

| 名称 | 张数 | 最后修改（UTC） |
| --- | ---: | --- |
| easy | 223 | 2025-01-23 |
| harder | 133 | 2025-01-23 |
| vc | 161 | 2025-03-02 |
| play later | 160 | 2025-03-09 |
| ht easy | 39 | 2025-03-15 |
| 89% | 27 | 2025-05-01 |
| 79% | 1 | 2025-05-02 |
| hide | 2 | 2025-05-02 |
| fc | 23 | 2025-05-03 |

- 两端合计 **14 个收藏夹 / 859 条记录**；同名（`play later`、`89%`、`fc`）是**各自独立的快照**，不合并。
- 手机端创建于入坑首日（2025-01-23），PC 端首次出现在 2025-07，与两端数据互不包含一致。
- 命名逻辑：`easy` / `harder` / `ht easy` 按难度与 HT；`89%` / `79%` / `94%` 按准确率区间；`fc` 冲 FC；`vc` 疑似 Vocaloid/虚拟歌手；`ai` 待确认。

## 4 与本地谱面库的对照

- 859 条记录全部是合法 32 位 MD5；其中 **787 条能在合并谱面库中找到**（72 条未下载/已删）。
- 命中记录的艺术家前列：HOYO-MiX 81、DECO*27 69、Icon For Hire 34、ChunBaiP 27、Yu-Peng Chen @HOYO-MiX 25、A Zhong Bu Dai Xi 19、Mili 18、泠鸢yousa 等 18、SAWTOWNE 16、Wowkie Zhang 15、Alastair Gavin 14、Alan Walker 12。
- 与游玩画像一致：HOYO-MiX 系 + Vocaloid + 欧美流行/摇滚（Icon For Hire、Alan Walker）+ 中文 Vocaloid。

## 5 校验与未完成

- 行数校验：PC 5 / 手机 9，与 Realm 表头计数一致；每个收藏夹名称、张数已与游戏 UI 语义对齐。
- 未解码：`Score`（时间/Mods/判定/online id）、`File` / `RealmNamedFileUsage`（音频映射）、`Skin`、`RulesetSetting`、`ModPreset`。原因见 §1；如后续需要在线成绩对账，再补 `Score` 的 Link 列解码。
- 收藏夹只含 MD5，不含谱面集归属；统计时按 MD5 关联本地库，未命中的 72 条不计入艺术家分布。
