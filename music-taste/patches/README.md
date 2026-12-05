# 逐条播放历史接口补丁

给原版 NeteaseCloudMusicApi 增加一个模块，把未文档化的「全部播放记录」接口暴露为本地路由：

```
GET /realtime/song/play/record/history/list
```

本补丁**只新增一个文件**，不修改任何现有模块，也不包含认证、代理或浏览器桥实现。登录态由 API 自身的 cookie 机制提供。

## 目标版本

| 包 | 版本 / commit | 说明 |
| --- | --- | --- |
| `@neteasecloudmusicapienhanced/api` | 4.40.1 | 推荐，仍在维护；上游 issue 优先提这里 |
| `NeteaseCloudMusicApi` | 4.25.0，commit `ed28a571a6965f7164fd81b5c4b41098dbe624d4` | 兼容目标 |

两个版本的 `module/` 布局和 `util/option.js` 签名一致，同一个 patch 均可应用。

## 文件

- `realtime-history.patch`：unified diff，新增下列文件。
- `module/realtime_song_play_record_history_list.js`：补丁对应的完整源文件，便于手工安装或贴进 PR。

## 应用方式

### A. git apply（源码目录）

```bash
cd /path/to/NeteaseCloudMusicApi
git apply /path/to/realtime-history.patch
```

先检查、不落盘：

```bash
git apply --check /path/to/realtime-history.patch
```

### B. pnpm patch（推荐，重装后可重放）

```bash
pnpm patch @neteasecloudmusicapienhanced/api
# 在 pnpm 给出的临时目录里执行：
git apply /path/to/realtime-history.patch
# 退出临时目录后：
pnpm patch-commit <临时目录>
```

提交生成的 `patches/*.patch`，并在 `package.json` 中保留 `pnpm.patchedDependencies` 条目。这样 `pnpm i` 会自动应用补丁。

### C. 手工复制

```bash
cp module/realtime_song_play_record_history_list.js \
   /path/to/NeteaseCloudMusicApi/module/
```

## 自检

启动 API 后请求一页：

```bash
curl -s 'http://127.0.0.1:3000/realtime/song/play/record/history/list?size=1'
```

成功时返回 `data.list` 与 `data.page`。常见失败：

| 现象 | 原因 |
| --- | --- |
| `404` | 补丁未应用，或 API 未重启 |
| `301` / `401` | 未登录，或 cookie 未传入 |
| 返回体缺少 `data.list` | 上游接口变更，需要更新契约 |

登录态传法：

- 4.25.0：查询参数 `cookie`。
- enhanced 4.40.1：查询参数 `cookie`，或环境变量 `NETEASE_COOKIE`。

## 接口契约（实测）

| 项 | 值 |
| --- | --- |
| 请求 | `GET /realtime/song/play/record/history/list` |
| `page` | JSON 字符串：`{"size":100,"cursor":"<毫秒时间戳或空串>"}` |
| 其他参数 | `songId=0`、`artistId=0`、`filterStartTime=` |
| 响应 | `data.list[]`、`data.page.more`、`data.page.cursor` |
| 结束 | `more=false`，或空列表，或 cursor 不再变化 |
| 主键 | `(songId, playTime, deviceName)` |

字段：

- `songId`、`deviceName`、`deviceId`、`date`、`ipLocation`。
- `playTime`：秒；**结束/暂停/切走时刻**，不是开始时间。
- `effective`：`false` 表示播放不足 30 秒；对应 `tags` 中的「播放不足30s」。
- `songData`：完整歌曲元数据，含 `dt`（毫秒时长）。

实测怪癖：

- `size=20`、`size=100` 正常；`size=500` 实际返回 334 条且 `data.page.size=200`。建议固定用 100。
- 历史保留期约 3 个月（实测 2026-09-03 → 2026-12-05，3,379 条，`more=false`）。
- 立即暂停可能不上报，因此短播率是下界。
- 同一首歌每次播放各占一条；这与 `/record/recent/song` 的按歌去重不同。

## 上游 issue 建议

- 目标仓库：`@neteasecloudmusicapienhanced/api`（4.40.1），并注明 4.25.0 兼容。
- 附：请求样例、脱敏响应、字段说明、30 秒阈值、`size=500` 异常、保留期、`cursor`/`more` 语义。
- 建议模块名：`realtime_song_play_record_history_list.js`。
- 附脱敏 fixture，便于维护者写测试。

## 注意

- 本补丁不包含 `module/scrobble.js` 的本地改动。
- 原始数据含 `ipLocation`、`deviceId` 等个人信息，不要直接提交到公开仓库。
