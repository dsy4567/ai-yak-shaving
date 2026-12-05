# rpi-tools 日志 → 操作轨迹结构化分析

分析对象：`/home/dsy/rpi-tools/data/logs` 与 `music-taste/rpi-tools_dataBackup/logs`。
目标：把「只有效果、没有按键」的日志，还原成可回放的操作轨迹，并说明每条日志在什么条件下触发、前后通常跟着什么。

生成脚本：[convert_logs.py](file:///home/dsy/Projects/temp/music-taste/scripts/convert_logs.py)
输出目录：[rpi-logs/](file:///home/dsy/Projects/temp/music-taste/rpi-logs)

---

## 1. 数据清洗结果

| 指标 | 数值 |
| --- | --- |
| 唯一日志文件（按文件名去重，同名取较大者） | 1224 |
| 进程运行段（run） | 1633 |
| 规范化事件 | 686,184 |
| 重建动作 | 239,611 |
| 名义时间范围 | 2024-09-22 → 2026-11-19 |
| 异常的零长度/损坏文件播放死循环 | 1 次，11,100 轮，37 秒 |

### 关键清洗规则

1. **一个文件可能包含多个进程 run。** Pi 没有 RTC，开机时 `fake-hwclock` 会恢复上次关机时间；如果多次启动落在同一秒（崩溃重启、开机后 NTP 尚未同步），`date` 输出相同，日志会追加进同一个文件。
   - 因此不能把「文件」当会话，必须在 `config: 正在从 data/config.js 添加配置` 处切分 run。
2. **时间不是绝对时间。** `[<ms>]` 是进程内 `new Date() - D`，随系统时钟跳变；文件名时间只是首次写日志时的墙钟，树莓派无 RTC，经常滞后几天到两个月。
   - `runs.jsonl` 的 `time_confidence` 只是粗筛（411/1633 为 `high`），实际还原见 §6。
   - 有 6 个 run 内部出现 ms 回退（NTP 校时），相对间隔不可全信。
3. **同内容文件去重。** 备份目录与运行目录大量重叠；按 SHA1 去重，同名不同内容取较大文件（6 例）。
4. **死循环折叠。** 2024-12-10 一个 run 里，`选择性必修一单词音频` 等 3–4 个零长度/损坏文件互相触发 `结束 → 正在播放`，平均 3.4 ms 一轮，共 11,100 轮。已折叠为一条 `playback_loop`，不参与听歌统计。
5. **未记录输入。** 按键、搜索关键词、歌单 id 都不进日志；轨迹只能还原「做了什么」，不能还原「按了哪个键/输入了什么字」。

---

## 2. 日志触发机制（为什么会有这行）

### 2.1 启动与退出

| 日志 | 触发条件 | 前后关联 |
| --- | --- | --- |
| `config [当前配置 {...}]` | `require("./modules/utils")` 时读取配置，每个进程一次 | run 的第一行；紧随其后是 `main rpi-tools 已启动` |
| `main rpi-tools 已启动` | 主流程初始化完成 | 之后约 1–4 秒出现第一首 `正在播放` |
| `播放器 正在播放: X` | `updatePlayerStatus()` 拿到新 `nextPath` | 首次由模块加载时的 `switchPlaylist(0, false)` 触发（播放列表 0 = 全部，≥20 首会洗牌） |
| `播放器 播放` | mpg123 `resume` 事件 | 每首歌开始都会有一次；只有前一条是 `暂停` 时才是「用户继续播放」 |
| `播放器 暂停` | mpg123 `pause` 事件 | 空格 / MPRIS / 耳机键；日志本身不区分来源 |
| `播放器 结束` | mpg123 自然播放到 EOF | 之后通常自动切下一首；用户跳过时**没有**这一行 |
| `main 已退出, 代码: N` | 进程退出钩子 | run 的最后一行；崩溃时可能缺失 |
| `main 未捕获的异常: ...` | `uncaughtException` / `unhandledRejection` | 进程可能继续运行；267 次，见 §5 |

### 2.2 切歌与听歌历史（最重要的因果链）

`updatePlayerStatus(playing, ended, nextPath)` 的顺序是：

```
结束/跳过当前曲
  → ncm.updateNcmHistory(旧歌曲 id, 旧歌单 pid, 已听秒数)   // 延迟 500ms 才写日志
  → 设置新歌曲
  → log("正在播放: 新歌")
  → mpg123 播放 → log("播放")
```

因此日志里：

```
正在播放: 旧歌
播放
...
结束                      ← 自然播完才有
未更新听歌历史 <旧id> <pid> <秒>   ← 实际属于「旧歌」，约在新歌开始后 500ms
正在播放: 新歌
播放
```

- **自然播完**：`<秒>` = `mpgPlayer.length`（整首时长）。
- **用户跳过**：`<秒>` = 跳过时的进度秒数。
- 连续快速跳过时，500ms 防抖会取消前一次上报，只有最后一首有 history 行。
- `pid`：`0` = 全部/自定义，`-1` = 日推，`-2` = 喜欢，`-3` = 最喜欢，正数 = 网易云歌单。
- 这是事后补全「歌曲 id / 歌单 / 实际听了几秒」的唯一可靠来源。

### 2.3 菜单与选择器

- `menus menuState: X` 由 `pushMenuState(X)` 或 `popMenuState()` 产生；两者都会先写 `menuState: 新状态`，再 `tts(新状态)`。
  - `pushMenuState("chooseItem")` 后紧跟 `TTS chooseItem`，再跟 `TTS "提示词 当前项"`。
  - 选择器里按 n/b 只更新高亮项，日志是 `TTS <当前项>`（没有新 `menuState`）。
  - 确认/取消后 `popMenuState()` 写 `menuState: 父状态` + `TTS 父状态`。
  - 15 秒无操作自动 pop，表现为「最后一次 TTS 后约 15 秒出现 `menuState: 主页`」。
- 选择器的条目通常是：`["自定义"/"返回", ...实际条目]`；歌词/歌单名等条目直接把名字念出来。
- `TTS` 是唯一的「界面反馈」：菜单状态、当前高亮项、音量、点赞结果、下载进度、歌曲信息、网络质量、拍照结果都在这里。
- `i` 键（以及网易云菜单里的「歌曲信息」）会念 `<歌名>, 由 <歌手> 演唱, id <id>`；这条 TTS 也是回填歌曲 id 的辅助来源。

### 2.4 网易云与下载

| 日志 | 触发条件 |
| --- | --- |
| `开始加载网易云音乐 API` / `已加载, 用时` | 第一次需要网络的调用（切歌上报历史、登录、下载等）懒加载 |
| `登录成功 <昵称> <uid>` | 每次 API 加载后校验 cookie；不是用户主动登录 |
| `未登录` / `登录已失效` | cookie 缺失/过期；随后需要登录的操作会失败 |
| `已/未更新听歌历史 ...` | 每次切歌后 500ms |
| `正在获取播放列表内歌曲，第 N 首` | 下载/更新歌单时翻页 |
| `正在准备下载` → `正在下载: <歌手-歌名> <时长>` → `下载成功, 第 i 个, 共 n 个` | 下载任务 |
| `文件已存在` / `vip 音乐` / `付费专辑` / `无版权` / `下载失败, N 秒后重试` | 下载跳过或重试 |
| `下载完成, 共 N 首无法下载` | 一轮下载结束 |
| `已添加到喜欢 [ids]` | 同步「喜欢」歌单时批量补喜欢（ncm 模块，不是 TTS） |
| `无法获取歌词` | 歌词接口失败；4,081 次，多为网络问题 |

### 2.5 自定义命令与「地点线索」（不要当定位用）

`menus` 会原样记录自定义命令：

```
menus sudo nmcli,dev,wifi,connect,CMCC-xxx,password,xxx
menus 操作成功
```

**这些命令不能用来定位**，原因有三：

1. **Wi-Fi 自动连接是常态**，日志只在用户主动「确认网络状况」时才出现，总共只有 71 次 connect（失败 53 次、rescan 94 次），摊在两年多里。
2. **`wifi_school` 是随身 Wi-Fi**，可以带到任何地方，因此它不含位置信息。
3. **命令名改过名、SSID 还会复用**，同一个 SSID 在不同时期对应不同命令名：

| 时间 | 命令 → SSID |
| --- | --- |
| ≤ 2024-12-07 | `wifi_cmcc` → CMCC-SPeu；`wifi_school` → TP-LINK_30D1 |
| ≥ 2024-12-08 | `wifi_classroom` → CMCC-SPeu(wlan1)；`wifi_home` → CMCC-SPeu；`wifi_office` → TP-LINK_30D1；新增 `wifi_rescan0/1` |

实际语义（用户确认）：`office` = 在教室蹭老师办公室网，`classroom` = 教室电脑热点，`school` = 随身 Wi-Fi（主力上网设备），`home` = 家里路由器。注意 `classroom` 与 `home` 用的是**同一个 SSID**，日志层面无法区分；`office` 又沿用了老 `wifi_school` 的那条命令，若它确实是随身 Wi-Fi 的 SSID，则「办公室」这个标签不可信。**结论：这组日志只能说明「那一刻用户在手动查网络」，不能作为位置采样。**

可用的弱信号只有一个：`home` 命令出现的时刻必然在家。样本 3 次，只能做定性佐证（住宿生，周日晚回校、周五下午离校，偶尔请假）。

---

## 3. 输出文件与 schema

### 3.1 `events.jsonl.gz`

每行一条原始日志，已规范化：

```json
{"run":"2025年-12月-01日-星期一-065643-CST.log#1","file":"...","start":"2025-12-01 06:56:43",
 "idx":42,"ms":8156,"level":"I","module":"menus","msg":"menuState: chooseItem",
 "kind":"menu_state","fields":{"state":"chooseItem"},"ts":"2025-12-01 06:56:51.156000","detail":""}
```

- `kind`：`track_start` / `track_end` / `pause` / `resume` / `menu_state` / `chooser_echo` / `volume` / `history` / `download_*` / `login_*` / `custom_cmd` / `config_snapshot` 等。
- `detail`：多行异常的续行。

### 3.2 `runs.jsonl`

每个进程 run 一行：`run_id`、`nominal_start`、`time_confidence`、`duration_s`、`n_events`、`n_track_starts`、`first_song`、`clock_jump`。

### 3.3 `actions.jsonl`（核心）

按 `run` 分组、`t_ms` 升序、带 `seq`。字段：

| 字段 | 含义 |
| --- | --- |
| `run` / `seq` / `t_ms` / `ts` | run、序号、进程内毫秒、名义墙钟 |
| `action` | 动作类型（下表） |
| `context` | 前 2 个动作（`t_ms` + `action`），用于看因果 |
| `evidence` | 关键原始日志 |
| `confidence` | `high` / `medium` / `low` |

动作类型：

- 播放：`play_track`（含 `cause`、`song_id`、`pid`、`playlist`、`listened_sec`）、`track_finished`、`pause`、`resume`、`play_error`、`playback_loop`
- 音量：`volume`（`delta`、`repeats`，80ms 内的连续 TTS 视为一次长按）
- 菜单：`menu_choose`（`prompt`、`items`、`selected`、`outcome`、`dwell_ms`）、`menu_item_echo`
- 语义动作：`switch_playlist`、`update_playlist`、`like_intent`、`like_add`、`like_remove`、`add_to_other_playlist`、`search`、`download_menu`、`download_start`、`download_done`、`download_cancel`、`run_custom_command`、`custom_command`、`set_play_mode`、`transport`、`power_action`、`more_options`、`toggle_volume_lock`、`set_power_mode`、`fix_songs`、`confirm_delete`
- 系统：`app_start`、`app_exit`、`app_error`、`api_load`、`login_ok`、`login_required`、`query_song_info`、`query_network`、`camera`

`play_track.cause`：

| cause | 判定 |
| --- | --- |
| `startup_autoplay` | run 内第一首且 <10s |
| `auto_advance` | 前一个播放事件是 `结束` |
| `error_recovery` | 5 秒内出现过 `播放失败` |
| `playlist_switch` | 8 秒内确认过「选择播放列表」 |
| `skip` / `rapid_skip` | 其余手动切歌；间隔 <500ms 记为 rapid |
| `unknown` | 无前序信息（64 次） |

### 3.4 `loops.jsonl`

异常播放死循环（本轮只有 1 条）。

### 3.5 `playlist_snapshots.jsonl`（歌单成员快照时间线）

由 [extract_playlist_snapshots.py](file:///home/dsy/Projects/temp/music-taste/scripts/extract_playlist_snapshots.py) 生成，原理与验证见 §8。每行一个快照点，共 481 条，三种 `source`：

- `log_session`：从下载日志重建的成员快照（含 `t_real` 校正时间、`pid`、`ids`、`confidence`、`quality`）；
- `backup`：设备端 `ncmPlaylist-backup-*.json`（锚点，仅 5 份可解析）；
- `site`：网站端 `raw/playlist-<pid>.json`（日期取 `updateTime`）。

`quality`：`complete` / `incomplete`（未跑完）/ `suspicious`（提取数 < fetch 一半，疑截断，不参与增删统计）/ `mixed_multi_playlist`（「全部」模式一次更新多个歌单，成员是并集，pid 为空）。

### 3.6 `runs_timed.jsonl` / `time_report.json`

`runs.jsonl` 的时间字段不可直接用。`runs_timed.jsonl` 是同一批 run 的**时间校正版**，见 §6。

| 字段 | 含义 |
| --- | --- |
| `nominal_start` | 文件名时间（首次写日志时的墙钟），未校正 |
| `state` | `jumped` / `synced` / `stale`，见 §6.2 |
| `jumps` | 检测到的时钟跳变 `{at_ms, size_s, evidence}` |
| `real_start` / `real_end` | 校正后真实时间；`stale` 为 `null` |
| `bracket` / `bracket_days` | `stale` run 真实开始时间的区间与宽度（天） |
| `estimated_start` / `estimated_end` | `stale` run 的启发式猜测（低可信，见 §6.6） |
| `segments` | `[{from_ms, offset_s}]`，把 run 内任意 `t_ms` 映射回真实时间 |
| `duration_s` | 真实时长（已扣除跳变）；`duration_clamped` 表示被区间反证后截断 |

`time_report.json` 是生成时的汇总统计。

---

## 4. 如何复现轨迹

```python
import json
acts = [json.loads(l) for l in open("rpi-logs/actions.jsonl", encoding="utf-8")]
for a in acts:
    if a["run"] != "2025年-12月-01日-星期一-065643-CST.log#1":
        continue
    extra = a.get("song") or a.get("selected") or a.get("target") or a.get("item") or ""
    print(f'{a["t_ms"]/1000:8.1f}s  {a["action"]:22s} {extra}')
```

回放状态机只需维护：当前歌曲、播放/暂停、当前歌单（由 `pid`/`switch_playlist` 推断）、音量累计值、菜单栈。动作序列本身已按时间排序，可直接驱动一个 UI 或命令行播放器。

**注意**：`actions.jsonl` 是「效果级」轨迹，不是「按键级」轨迹。搜索词、歌单 id、输入框内容从未写日志，无法还原。

---

## 5. 轨迹统计与异常发现

### 5.1 使用结构

| 动作 | 次数 |
| --- | --- |
| `play_track` | 95,897 |
| `track_finished`（自然播完） | 31,408 |
| `query_song_info`（歌曲信息播报） | 25,948 |
| `volume`（音量长按/点按聚合） | 17,952 |
| `menu_choose`（选择器交互） | 16,612 |
| `pause` / `resume` | 8,908 / 6,123 |
| `switch_playlist` | 3,971 |
| `like_intent` / `like_add` | 2,232 / 2,151 |
| `login_ok`（自动校验，不是登录操作） | 1,713 |
| `set_play_mode` | 1,396 |
| `download_start` / `download_done` | 1,050 / 1,004 |

切歌原因：`skip` 53,697、`auto_advance` 19,919、`rapid_skip` 16,688、`playlist_switch` 3,516、`startup_autoplay` 1,552、`error_recovery` 461。**手动跳过远多于自然播完**，是典型的「歌单里不断挑歌」用法。

菜单选择结果：`select` 13,871、`cancel` 2,416、`timeout` 325。菜单取消率约 15%，超时 2%。

最常切换的歌单：`...`（439 首，1,108 次）、`喜欢`（562）、`日推`（502）、`aaa`（381）、`最喜欢`（340）、`自定义`（241）。

最常打开的子菜单：`更多选项` 611、`常用` 570、`上下一曲` 215、`网易云音乐` 111。更多选项里最常用：网络信息 187、自定义命令 158、拍照 76、锁定音量 58、音量调节 57；电源菜单里「定时关机」51 次。

### 5.2 稳定性问题（日志自己暴露的）

- 文件缺失 8,612 次、文件损坏 2,048 次；集中在少数歌单（下载/同步不完整）。
- 歌词接口失败 4,081 次。
- 下载跳过 1,913 次（VIP/付费/无版权），下载重试 229 次。
- 未捕获异常 267 次：`UnhandledPromiseRejection` 161、`ReferenceError: currentsec is not defined` 67、`TypeError: Cannot read properties of undefined` 13、音量越界 5、`ENOENT copyfile` 3。
- 1 次 11,100 轮的播放死循环（零长度文件）。

### 5.3 地点线索（弱）

自定义命令执行次数：`date` 182、connect 类 71（TP-LINK_30D1 49 / CMCC-SPeu 22）、rescan 类 94。见 §2.5：这些是手动查网动作，**不能反推位置**，只能说明用户很少需要手动干预网络（自动连接覆盖了绝大多数情况）。

### 5.4 可疑点

- `query_song_info` 25,948 次，且常以 1 秒左右的间隔连续出现（单 run 最多 578 次）。这不像「偶尔按 i 查歌」，更像按键重复、遥控/外部客户端轮询，或旧版本在切歌时自动播报。建议后续单独核实。
- 部分旧版本歌单名带 `-pid` 后缀（如 `中华少女Project-154154078`），是版本演进造成的命名差异，不影响回放顺序。

### 5.5 三类「看着能用、实际不能用」的信号（用户确认）

**1. 服务端听歌历史：2023-10 ~ 2026-05 系统性缺失**

网易云在 2023-10 加强风控，第三方客户端的 scrobble 会**静默失败**（HTTP 200 + `success`，后端不记账）。2026 年中用户自写 hook 才修好。本地日志的 `已更新听歌历史` 只表示「本地已登录且发起了请求」（[ncm.js](file:///home/dsy/rpi-tools/modules/music/ncm.js) 条件是 `loginStatus.logged && !doNotUpdateNcmHistory`），不代表服务端受理。

- 后果：`raw/record-all.json`、听歌排行、`ncm-history.json` 在这段时间不能作为真值，只能拿 2026-06 之后做交叉验证。
- 对本分析**无影响**：`song_id / pid / sec` 都是本地播放器的值，不经过服务端。
- 顺带：`未更新听歌历史` 全期占比很高，因为多数时刻 cookie 处于未登录（2024-11 ~ 2025-02 完全没有 `登录成功`，2025-02 起恢复）。

**2. VIP / 付费 / 「下载」标记不可用**

- 会员状态这几年变化大；
- 部分音频是用户从其他免费渠道获取、改名后写进数据目录，客户端只看到「文件已存在」；
- 还有 MV 转出来的音频。

因此 `fee`、`download_skip`（VIP/付费/无版权）都不能当口味信号。`文件已存在` 高达 **80,359 次**，其中大部分是外部文件，「下载歌单」只说明「这个歌单被同步过」，不能说明「用户主动下载了这首歌」。

**3. 时长口径要换**

MV 转音频后 `mpgPlayer.length` 与平台时长不一致，所以「听完率」不能用 `listened_sec / 平台时长`，只能用 `track_finished`（自然播完）事件。

---

## 6. 时间准确性评估与还原

### 6.1 结论先行

| 问题 | 答案 |
| --- | --- |
| 文件名时间是真实时间吗 | **不是。** 它只是开机时系统时钟的读数，滞后中位数 3.7 天，p90 达 29 天，最坏 65 天 |
| run 内的间隔准吗 | **准。** 除了发生校时跳变的那一下，`[ms]` 的差值就是真实经过时间 |
| 能不能还原绝对时间 | **能，89.4% 的运行时长还原到秒级**；剩余 10.6% 只能给时间区间（中位宽度 4.5 小时） |
| 哪些统计可以直接用 | 时段/作息分布影响很小（§6.7）；**日期、星期、月份、跨天连续使用必须用校正值**（原始数据 2024 年「星期三」一天都没有，星期日虚高 3 倍） |

生成脚本：[repair_time.py](file:///home/dsy/Projects/temp/music-taste/scripts/repair_time.py)（校正）、[validate_time.py](file:///home/dsy/Projects/temp/music-taste/scripts/validate_time.py)（校验）
输出：[runs_timed.jsonl](computer:///home/dsy/Projects/temp/music-taste/rpi-logs/runs_timed.jsonl)、[time_report.json](computer:///home/dsy/Projects/temp/music-taste/rpi-logs/time_report.json)

### 6.2 机制：为什么时间会错，又为什么能救回来

树莓派没有 RTC。开机时 `fake-hwclock` 把**上次保存的时间**写进系统时钟，`systemd-timesyncd` 要等网络可用才会校正。`/` 是 overlayfs 且经常断电重装，保存点会长期停在同一秒——于是**很多天后新建的日志文件，文件名还是同一个时间**。

`[<ms>]` 是 `Date.now() - D`，`D` 在模块加载时固定一次（[utils.js](file:///home/dsy/rpi-tools/modules/utils.js) 的 `dateForFileName`）。所以时钟被 NTP 拨快多少，`ms` 里就凭空多出多少——**跳变量被完整记录在 `ms` 里**，这就是能还原的原因。

```
real(ms) = 文件名时间 + ms + Σ(跳变点晚于 ms 的跳变量)
```

跳变前的事件整体偏早 Δ，跳变后的时间精确。

**证据**：`2025年-02月-12日-星期三-112125-CST.log` 里有 24 个 run，文件名全是 `11:21:25`（同一冻结秒）。按上式校正后：

| run | 名义开始 | 校正后开始 | 跳变量 |
| --- | --- | --- | --- |
| 1 | 02-12 11:21:25 | 02-12 15:48:51 | 0.2 天 |
| 4 | 02-12 11:21:25 | 02-16 21:37:39 | 4.4 天 |
| 10 | 02-12 11:21:25 | 02-21 11:55:42 | 9.0 天 |
| 16 | 02-12 11:21:25 | 02-25 11:37:34 | 13.0 天 |
| 24 | 02-12 11:21:25 | 03-04 21:36:25 | 20.4 天 |

跳变量单调递增（0.2 → 20.4 天，跨度 20 天），校正后时间严格递增，与「文件 append-only、同文件内 run 顺序即真实顺序」完全吻合。若模型错误，这 24 个值不可能同时落在单调序列上。

### 6.3 三类 run

| state | 判定 | runs | 时长占比 | 可信度 |
| --- | --- | --- | --- | --- |
| `jumped` | 检测到跳变（跳变总量 > 60 s） | 479 | 43.3% | 高：跳变量就是误差本身 |
| `synced` | 无跳变，但有网络成功事件 | 605 | 46.1% | 中：TLS 证书有效期长达数月，落后 20–40 天的时钟照样能登录，所以「有网」不等于「已校时」；靠 §6.5 的顺序校验兜底 |
| `stale` | 无跳变、无网络 | 555 | 10.6% | 低：只给区间 |

按年看，正好对应用户说的「2026 联网大幅改善」：

| 年 | runs | jumped / synced / stale | 滞后中位数 | 运行时长 |
| --- | --- | --- | --- | --- |
| 2024 | 294 | 99 / 18 / 177 | 3.1 天 | 331 h |
| 2025 | 850 | 350 / 181 / 319 | 5.3 天 | 1331 h |
| 2026 | 495 | 30 / 406 / 59 | 0.2 天 | 728 h |

2026 年 82% 的 run 有网络、无跳变，时间基本可信；2024 年 60% 的 run 只能靠推断。

### 6.4 跳变检测规则

| 证据 | 条件 | 说明 |
| --- | --- | --- |
| `api_load` | `网易云音乐 API 已加载, 用时 N ms` 且 N > 60 s | 加载是本地 `require`，正常 1–5 s；耗时异常 = 期间时钟被拨动。跳变量 = N − 3 s |
| `day_gap` | 相邻事件间隔 > 24 h | 单进程不可能静默一天。跳变量 = 间隔 − 1 h |
| `playback_gap` | 间隔 > 30 min 且跳变前 mpg123 正在播放 | 一首歌最多几十分钟，中间不可能空 30 min。跳变量 = 间隔 − 5 min |
| 无跳变 + 有网络 | 出现 `登录成功` / `已更新听歌历史` / `开始下载` / `签到成功` | 记为 `synced` |

`网易云音乐 API 已加载` 是最强证据：它把「网络可用」与「时钟被拨动」两件事同时钉在一个时间戳上。

### 6.5 自纠错：把说不通的结果降级

三条硬约束，违反者降为 `stale`（记录 `demoted` 原因）：

1. **单实例**：`run.sh` + lockfile 保证同一时刻只有一个 rpi-tools 进程，所以任意两个 run 的真实时间不能重叠。
2. **文件 append-only**：同一文件内 run N+1 不可能早于 run N 结束。
3. **区间反证**：若某 run 的时长比它能塞进的空档还长，说明漏检了一次跳变，`duration_s` 截断到空档宽度（76 个 run，`duration_clamped`）。

最终全部 1639 个 run 校正后**零重叠**。这一条是整模型最强的整体校验：如果跳变量估计系统性偏小或偏大，重叠会大量出现。

### 6.6 `stale` run 的区间

对没有跳变也没有网络的 run，只用两条单调性给上下界：

- 下界 = 名义开始时间（时钟只会偏慢，不会跑快），再往前推过任何占住该时刻的已知 run；
- 上界 = 之后第一个已知时间点的 run 开始时间。

| 区间宽度 | runs |
| --- | --- |
| < 1 h | 204 |
| 1 h – 1 天 | 300 |
| 1 – 7 天 | 29 |
| 7 – 30 天 | 17 |
| > 30 天 | 5 |
| 无界 | 0 |

91% 的 `stale` run 落在 1 天以内。`estimated_start` 在此基础上按作息窗（中午 11:50–14:00、晚自习前 19:00–19:40、晚自习 19:40–22:20、宿舍 22:20–02:00 等）吸附到最近的窗口起点，**仅供排序参考，不要当事实**。

### 6.7 校正效果校验

对 95,728 条有确定时间的 `track_start` 统计时段分布，原始 vs 校正后：

| 时段 | 原始 | 校正后 |
| --- | --- | --- |
| 11:50–14:00 中午 | 5.5% | 5.3% |
| 19:00–19:40 晚自习前 | 2.7% | 2.9% |
| 19:40–22:20 晚自习 | 17.6% | 18.3% |
| 22:20–02:00 宿舍 | 57.1% | 56.9% |
| 02:00–06:00 深夜 | 6.5% | 6.2% |
| 06:00–11:50 上午 | 2.0% | 1.9% |
| 14:00–19:00 下午 | 8.8% | 8.5% |

时段分布几乎不动，原因很有意思：冻结的时钟取自「上次关机时刻」，本身就落在使用时段附近，偏移 4.4 小时（中位）只是把「晚自习」挪进「宿舍」，正负互相抵消。**但这只对聚合作息成立**——星期分布就完全不同：

| 星期 | 原始 | 校正后 |
| --- | --- | --- |
| 一 | 150 | 150 |
| 二 | 211 | 176 |
| 三 | 224 | 154 |
| 四 | 211 | 169 |
| 五 | 186 | 163 |
| 六 | 189 | 106 |
| 日 | **468** | 166 |

原始数据里星期日占 28.6%，2024 年甚至**一个星期三都没有**——因为那段时间冻结时钟停在一个星期日。校正后星期六最少（106），与学生「周日晚回校、周五下午离校」的住宿作息一致，星期日的 166 主要是晚自习时段。

### 6.8 怎么用

```python
import json
from datetime import datetime, timedelta

runs = {r["run_id"]: r for r in map(json.loads, open("rpi-logs/runs_timed.jsonl", encoding="utf-8"))}

def real_time(r, ms):
    """run 内 t_ms → 真实时间；stale run 返回 None，只能看 r["bracket"]。"""
    if not r["segments"]:
        return None
    off = next(s["offset_s"] for s in reversed(r["segments"]) if s["from_ms"] <= ms)
    return datetime.fromisoformat(r["nominal_start"]) + timedelta(milliseconds=ms, seconds=off)
```

`real_time(r, r["first_ms"])` 与 `r["real_start"]` 对全部非 `stale` run 逐条一致（已校验）。

### 6.9 局限

1. 跳变量是从「异常间隔」倒推的，若时钟在两次事件之间缓慢漂移（而不是一次性跳变），会被漏检或摊薄。
2. `synced` 依赖「有网 ⇒ 时钟大致正确」，一个落后 40 天但 TLS 仍有效的时钟会被误判——已用顺序约束降级，但仍可能有漏网。
3. `stale` 的 `estimated_start` 是启发式，误差可达数小时。
4. 早期（2024-09 起）日志格式与今天差异较大，跳变检测的证据类型更少，那一段整体可信度最低。

---

## 7. 已知局限

1. 日志没有按键事件，动作是推断值；`confidence` 已标注。
2. 绝对时间按 §6 还原：89.4% 时长到秒级，10.6% 只有区间；run 内相对顺序始终可靠。
3. 6 个 run 出现时钟回跳，间隔计算已按文件顺序容错，但时长可能异常。
4. 连续快速跳过会取消听歌历史上报，部分曲目缺少 `song_id` / `listened_sec`。
5. 旧版本消息格式有差异（菜单名、歌单键、`currentsec` 变量名），分类器按前缀匹配，未覆盖的消息落为 `*_other`。

---

## 8. 歌单成员快照：用下载日志替代/加密 JSON 备份

问题：`ncmPlaylist-backup-*.json` 只有 17 份（可解析 5 份），两个锚点之间动辄隔一年，无法回答「某首歌何时加入/移出歌单」。
答案：**下载日志里藏着 298 次歌单级快照**，密度高两个数量级；单条 `文件已存在` 不行，但一次完整下载会话可以。

生成脚本：[extract_playlist_snapshots.py](file:///home/dsy/Projects/temp/music-taste/scripts/extract_playlist_snapshots.py)
输出：[playlist_snapshots.jsonl](computer:///home/dsy/Projects/temp/music-taste/rpi-logs/playlist_snapshots.jsonl)

### 8.1 机制（[ncm.js](file:///home/dsy/rpi-tools/modules/music/ncm.js#L397-L601)）

「更新歌单」= 服务器全量翻页拉取 + 对每首歌逐一留痕：

| 日志 | 带 id？ | 成员证据 |
| --- | --- | --- |
| `文件已存在 <歌名> <路径>` | ✅ 路径含 `id-歌手-歌名` | 主力（80,359 行，0 解析失败） |
| `下载成功 <路径>` | ✅ | 本地文件丢失后重下的歌 |
| `正在下载: 歌手-歌名` | ❌ 仅歌名 | VIP/付费/无版权歌的前一行 |
| `vip 音乐`/`付费专辑`/`无版权` | ❌ | 靠上一行定位，用备份建歌名→id 映射补齐 |

所以**一次完整下载会话 ≈ 该歌单当时的成员集合快照**（各证据取并集）。

### 8.2 管线

1. **会话切分**：`download_prepare → download_done` 为界，换 run 强制收尾；fetch 行先于 prepare，需向前归组。
2. **时间校正**：会话起点 ms 经 `runs_timed.jsonl` 的 segments 映射为真实时间（§6）。
3. **归属**（日志不直接写 pid）：
   - 会话按成员 Jaccard ≥ 0.75 聚成簇，簇内再按 fetch 数分组（规模不同不可能是同一歌单）；
   - 每组对 ±30 天内的锚点（设备备份 + 网站快照）投票，簇内共享判定；自身 Jaccard ≥ 0.8 的强锚点可推翻组判定；
   - 无锚点可依的落为 `未知歌单#n`（77 个，集中在备份空窗期 2024-11~2025-11）。
4. **质量标记**：提取数 < fetch 一半记 `suspicious`（截断会话，制造假删除）；「更新播放列表→全部」记 `mixed_multi_playlist`（101 个，成员是多歌单并集，不能归属单一 pid）。
5. **摘要统计的删除采用确认式口径**：缺席需延续到下一个完整快照，排除截断假删。

### 8.3 验证：日志快照 vs 备份锚点

| 对照 | 结果 |
| --- | --- |
| 2026-03-26 会话 vs 03-26 备份（8219428260） | **516 = 516**，完全一致 |
| 2025-12-12 会话 vs 12-11 备份 | 441 = 441 |
| 2025-12-13 会话 vs 12-13 备份 | 442 = 442 |
| 2025-12-02 会话 vs 12-01 备份 | 439 vs 438（同日新增 1 首，合理） |
| aaa 8219428260 之外的 12868634170 | 12-02 备份 242 = 会话 242；03-26 备份 355 = 会话 355 |

主力歌单 8219428260 序列平滑：240（2024-08 备份）→ 313（2025-03-04）→ 逐日 +2/+3 → 516（2026-03-26）→ 530（**2026-06-04，考前最后一次**）→ 656（站点 2026-12-01）。

### 8.4 产出规模

| 指标 | 数值 |
| --- | --- |
| 歌单级会话 | 298（混合 101、待归属 197） |
| 归属置信度 | high 39 / medium 3 / low 78 / none 77 |
| 时间线总条数 | 481（log 298 + 备份 172 + 站点 11） |
| 主力歌单 8219428260 | 74 个快照点，间隔中位 4 天（备份只有 2 个锚点） |
| aaa 12868634170 | 28 个有效点，2025-05 创建 → 2026-12，85 → 514 首，确认删 19 |
| 洛天依·无限乐章 4922674670 | 12 个点，+103 / -4 |

### 8.5 局限（为什么不是「完美替代」）

1. **只在用户触发「更新歌单」时有快照**，间隔不均（有的歌单 74 个点，有的 1 个）；2026-06~10 高考期本身空白。
2. **顺序信息丢失**：日志只有 id 集合，无位置。「新增插在头部/尾部」仍只有备份能证明。
3. **假删风险**：截断/取消的会话尾部缺席 → 已按 `suspicious` 标记 + 确认式删除缓解，但残缺会话仍可能漏报成员（如 VIP 歌恰逢文件丢失）。
4. **归属靠推断**：备份空窗期（2024-11~2025-11）无锚点，77 个会话归属为 none；已删除的歌单无法归属。
5. **盲区**：`喜欢`(pid=-2) 走 like_sync 路径没有此信号（其增删用 `like_add`/`已添加到喜欢` 事件另算）；`自定义` 本地歌单不经下载。
6. **「全部」混合会话**（101 个，含 2026-11-01 考后回归那次全量更新）成员是多歌单并集，只能当「本地文件全集参考」，不能当单一歌单快照。
7. fetch 计数跨版本语义不一（旧版本翻页行为不同），只用作规模分组特征，不当作歌单大小真值。

### 8.6 怎么用

```python
import json
from datetime import datetime

ents = [json.loads(l) for l in open("rpi-logs/playlist_snapshots.jsonl", encoding="utf-8")]
pts = []
for e in ents:
    if e.get("pid") != 8219428260 or e.get("quality") not in (None, "complete"):
        continue
    t = e.get("t_real") or e.get("date")   # stale run 的会话无真实时间，跳过
    if not t:
        continue
    pts.append((datetime.fromisoformat(t), set(e["ids"])))
pts.sort()
for (t0, a), (t1, b) in zip(pts, pts[1:]):
    if b - a or a - b:
        print(t1.date(), "新增", sorted(b - a), "移除", sorted(a - b))
```

最佳形态是「备份做锚点 + 日志做插值」：锚点给精确 id/顺序/命名，日志给月级甚至日级的增删时间点。
