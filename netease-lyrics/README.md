# netease-lyrics

网易云专辑 / 歌单的歌词与热评抓取，统一脚本 + 按目标分目录存放产物。

## 结构与目标

| 子目录 | 类型 | ID | 产物 |
| --- | --- | --- | --- |
| `album-137388714-现实逃避Project/` | 专辑 | 137388714 | `现实逃避Project-歌词.txt`（排除 8 首伴奏 / Demo / 试听） |
| `album-3431057-时之歌Project/` | 专辑 | 3431057 | `时之歌Project-歌词.txt`（不过滤） |
| `album-35184113-从众效应/` | 专辑 | 35184113 | `从众效应-歌词.txt`（排除 instrumental 与 Backingtrack） |
| `playlist-2891403485-αrtist5/` | 歌单 | 2891403485 | `αrtist 5 塔与少女的无题诗 创作者的哀歌-歌词.txt`（不过滤） |
| `playlist-964364875-中华少女专辑系列/` | 歌单 | 964364875 | `中华少女专辑系列-歌词.txt`、`中华少女专辑系列-热评.txt`（含番外单曲） |
| `album-3077370-唱给雅音宫羽/` | 专辑 | 3077370 | `唱给雅音宫羽-歌词.txt`、`评论全量.json`、`唱给雅音宫羽-热评.txt`、`唱给雅音宫羽-歌词与评论分析.md`（三版歌词对照 + 4354 条评论分析）、`雅音宫羽-人物档案.md`（角色设定、谱系、时间线与事实核查） |
| `wangxiangzheng-妄想症系列/` | 歌单 | 14464613232 | `妄想症系列（已排序）-歌词.txt`、`妄想症系列-热门与最新评论.txt`，另含系列分析文档；声学分析见 `../artist-style-analysis/妄想症Paranoia/声学分析.md` |

## 脚本

全部通过 `@neteasecloudmusicapienhanced/api` 库直接调用接口（路径 `~/<站点目录>/node_modules/...`），不依赖本地 3000 端口服务。

### scripts/fetch-lyrics.js

```bash
node scripts/fetch-lyrics.js --album 137388714 --exclude-inst \
  --out "../album-137388714-现实逃避Project/现实逃避Project-歌词.txt"

node scripts/fetch-lyrics.js --playlist 14464613232 --exclude-inst --dedupe \
  --out "../wangxiangzheng-妄想症系列/妄想症系列（已排序）-歌词.txt"
```

参数：`--album <id>` / `--playlist <id>` 二选一；`--exclude-inst` 排除伴奏等；`--dedupe` 按歌名去重；`--out` 输出路径（默认当前目录下 `<名称>-歌词.txt`）。

### scripts/fetch-comments.js

```bash
node scripts/fetch-comments.js --playlist 964364875 \
  --extra 3409615113,1384560223,2045247729 --mode hot-all \
  --out "../playlist-964364875-中华少女专辑系列/中华少女专辑系列-热评.txt"

node scripts/fetch-comments.js --playlist 14464613232 --exclude-inst --dedupe \
  --mode hot-latest \
  --out "../wangxiangzheng-妄想症系列/妄想症系列-热门与最新评论.txt"
```

参数：`--mode hot-all` 逐首翻页抓全部热评；`--mode hot-latest` 单次请求取热门 + 20 条最新；`--extra` 追加单曲 ID；`--out` 输出路径。

### scripts/fetch-album-comments.js

专辑评论全量抓取：专辑页评论 + 每首曲目的热评与全量时间序评论。

```bash
node scripts/fetch-album-comments.js --album 3077370 \
  --json "../album-3077370-唱给雅音宫羽/评论全量.json" \
  --txt "../album-3077370-唱给雅音宫羽/唱给雅音宫羽-热评.txt"
```

参数：`--album <id>` 必填；`--json` 输出结构化数据（含时间、点赞、回复关系）；`--txt` 输出可读版（专辑页评论 + 各曲目热评 + 最新 30 条）。

### scripts/append-singles.js

一次性脚本，向中华少女歌词文件追加番外单曲（`--out` 不适用，路径固定在脚本内）。

## 说明

- 重跑脚本会覆盖对应 txt，文件头记录生成时间与收录统计。
- 歌单 `playlist_track_all` 按 `limit: 1000` 取全，超过则需分页扩展。
- 歌词清洗：去除 `[00:12.570]` 时间标签，过滤作词 / 作曲等署名行。
