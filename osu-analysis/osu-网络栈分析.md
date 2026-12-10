# osu! 网络栈分析

> 分析对象：`ppy/osu`，快照提交 `974f962`（2026-11-13），本地路径 [osu/](file:///home/dsy/Projects/temp/osu-analysis/osu)。
> 范围：客户端侧网络代码（REST、SignalR、WebSocket、下载通道），不含服务端实现。
> 关联文档：[osu-技术分析.md](file:///home/dsy/Projects/temp/osu-analysis/osu-技术分析.md)（第 7 节是本文的压缩版）。

---

## 1. 一句话结论

osu! 的在线架构是**「一个串行 REST 客户端 + 三条 SignalR 长连接 + 一条原生 WebSocket」**：

- **REST** 负责所有有明确请求/响应语义的操作（登录、谱面、成绩、聊天上行、下载），由一个独立线程按 FIFO 串行消费；
- **SignalR** 按业务拆成 spectator / multiplayer / metadata 三个 Hub，各自独立连接、独立重连，承载服务端推送与实时指令；
- **原生 WebSocket** 只有一条，承载通知与聊天下行，并兼作"会话被顶掉 / 被封禁"的控制通道；
- 三条长连接共享同一套连接器与退避策略，但业务层的重连语义（清空状态、重订阅、游标补偿）各自实现。

这套拆分的核心取向是**「把网络复杂度收敛到少量基础设施类，业务层只描述意图」**，代价是长连接数量偏多、部分状态补偿逻辑分散在各客户端里。

---

## 2. 全景：四条传输通道

| 通道 | 实现 | 端点（生产） | 方向 | 用途 |
|---|---|---|---|---|
| REST | `osu.Framework` 的 `WebRequest` 封装 | `https://osu.ppy.sh/api/v2/*`、`/oauth/token` | 请求/响应 | 登录、用户、谱面、成绩、聊天上行、下载 |
| SignalR #1 | `HubConnection`（MessagePack 协商） | `https://spectator.osu.ppy.sh/spectator` | 双向 | 观战：状态变更、回放帧流 |
| SignalR #2 | 同上 | `https://spectator.osu.ppy.sh/multiplayer` | 双向 | 多人房间、匹配、Ranked Play |
| SignalR #3 | 同上 | `https://spectator.osu.ppy.sh/metadata` | 双向 | 在线状态、谱面元数据增量、房间分数 |
| WebSocket | `System.Net.WebSockets.ClientWebSocket` | 由 `GET /notifications` 动态下发 | 双向 | 通知、聊天下行、强制下线 |
| 下载 | 独立线程上的 `FileWebRequest` | `/beatmapsets/{id}/download` 等 | 请求/响应 | 谱面包、回放、更新包 |

端点定义见 [ProductionEndpointConfiguration.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/ProductionEndpointConfiguration.cs#L8-L17) 与 [DevelopmentEndpointConfiguration.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/DevelopmentEndpointConfiguration.cs#L8-L17)。开发构建指向 `dev.ppy.sh` 的 `/signalr/*`，生产则拆分到 `spectator.osu.ppy.sh` 域名下。`osu.Game` 启动时把这些客户端缓存进依赖注入容器（[OsuGameBase.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/OsuGameBase.cs#L343-L345)）。

一个容易被忽略的点：**生产环境没有配置 `LivenessProbeUrl`**。也就是说，"服务端主动宣告宕机"这条链路在正式版里是关闭的，只在自建/开发环境可用。

---

## 3. REST 层

### 3.1 `APIAccess`：一个线程 + 一个队列

[APIAccess.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIAccess.cs)（755 行）是整个 REST 层的唯一入口。构造时起一个名为 `APIAccess` 的后台线程，主循环 [run()](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIAccess.cs#L179-L242) 每 50ms 做一轮：

1. 若状态是 `Failing`，先睡 5 秒，再打一次 liveness probe；探针明确说"挂了"就继续睡，否则走完整重连；
2. 没有凭据 → 置 `Offline`；
3. 不在 `Online` → `attemptConnect()`；
4. 拿不到 access token → 直接 `Logout()`；
5. 每满 1 分钟做一次 liveness probe，失败则 `triggerOutage()`；
6. `processQueuedRequests()` 把队列**同步、逐个、直到清空**地执行完。

关键点：

- **串行**。`processQueuedRequests()` 里 `handleRequest()` 是阻塞调用，`WebRequest.Perform()` 不返回就不会取下一个（[L301-L316](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIAccess.cs#L301-L316)）。好处是天然限流、天然保序、共享 token 简单；坏处是**队头阻塞**——一个慢请求会拖住后面所有请求。
- **FIFO 队列**。`Queue()` 只是加锁入队；未登录时直接以 `WebException("User not logged in")` 失败（[L658-L672](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIAccess.cs#L658-L672)）。
- **出队即执行，失败不自动重入队**。网络类异常只累加 `failureCount`，连续 3 次就切 `Failing` 并 `flushQueue()`，把所有在途请求以 `WebRequestFlushedException` 失败掉（[L644-L654](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIAccess.cs#L644-L654)）。重试责任被推给上层（例如频道列表失败后 60 秒重试，见 [ChannelManager.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Chat/ChannelManager.cs#L484-L489)）。

### 3.2 状态机

`APIState` 五态：`Offline / Failing / RequiresSecondFactorAuth / Connecting / Online`（[L728-L754](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIAccess.cs#L728-L754)）。

`attemptConnect()`（[L329-L462](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIAccess.cs#L329-L462)）的流程值得单独讲：

1. 若 `LocalUser` 还是默认值，先塞一个占位用户（用户名来自配置），保证启动早期 UI 和本地成绩能显示；
2. 非 2FA 等待状态下先探活；
3. 无有效 token → `password` grant 登录；登录异常一律当作凭据错误并 `Logout()`（源码里自己标了 `todo`：网络错误也被当成密码错误，见 [L359-L367](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIAccess.cs#L359-L367)）；
4. 2FA 分支：`POST /session/verify`，失败时回退到 `RequiresSecondFactorAuth` 并保留错误信息；
5. 普通分支：`GET /me/{ruleset}` 拉本地用户，成功后写入 `LocalUser`、好友、屏蔽、收藏，再根据服务端返回的 `SessionVerificationMethod` 决定进入 `Online` 还是等 2FA；
6. 最后**忙等** `State == Connecting`（500ms 一次），等主线程上的 `Success` 回调把状态改掉，避免连接循环里堆出一串请求（[L457-L461](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIAccess.cs#L457-L461)）。

### 3.3 请求对象

`APIRequest` 把"一次 HTTP 调用"抽象成对象，关键约定在 [Perform()](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIRequest.cs#L121-L163)：

- URL 默认拼 `{APIUrl}/api/v2/{Target}`；
- 统一加 `Accept-Language`、`x-api-version`、`Authorization: Bearer`；
- `AllowRetryOnTimeout = false`——**框架层不重试**，避免对非幂等接口重复提交；
- 成功/失败回调**统一 `Schedule` 回更新线程**（[L172-L200](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIRequest.cs#L172-L200)），业务代码不需要自己切线程；
- 失败时若响应体含 `"error"` 字段，会解析成 `APIException`，把服务端可读错误透传给 UI（[L204-L237](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIRequest.cs#L204-L237)）。

`x-api-version` 的取值有两种：部署构建用 `AssemblyVersion.Major * 10000 + Minor`，开发构建用当天日期 `yyyyMMdd`（[APIAccess.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIAccess.cs#L88-L94)）。这让服务端可以按"客户端能力版本"做灰度/兼容。

### 3.4 OAuth

[OAuth.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/OAuth.cs) 实现的是标准 OAuth2：

- **password grant** 拿首对 token（`scope=*`）；
- 过期前 30 秒视为无效（`IsValid => ExpiresIn > 30`，[OAuthToken.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/OAuthToken.cs#L28)）；
- token 失效时用 **refresh token** 续期，整个过程被 `access_token_retrieval_lock` 全局锁保护（[L122-L152](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/OAuth.cs#L122-L152)），保证并发请求不会同时触发多次刷新；
- 刷新时网络异常（`SocketException` / `HttpRequestException`）**保留 token**，其它异常**清空 token** 强制重新登录（[L84-L120](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/OAuth.cs#L84-L120)）。这个区分很实用：断网不该让用户重新输密码。
- token 以 `access|expiry|refresh` 的字符串形式持久化（[OAuthToken.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/OAuthToken.cs#L34-L52)），是否落盘由 `SavePassword` 决定（[APIAccess.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIAccess.cs#L161)）。

### 3.5 旁路：`PerformAsync`

下载、新闻、更新、评论等"慢且可并行"的请求走 `PerformAsync()`，实现是 `Task.Factory.StartNew(..., TaskCreationOptions.LongRunning)`（[L478-L479](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIAccess.cs#L478-L479)）。每次调用起一个专用线程，**完全绕开单线程队列**。

- 好处：大文件下载不会阻塞登录态检查、聊天上行等关键请求；
- 代价：没有并发上限，一次多选下载会起多个线程；也绕过了"未登录直接失败"的队列保护，只能靠请求自身失败。

### 3.6 其它 REST 细节

- 上传有独立的 `APIUploadRequest`，带进度回调（[APIUploadRequest.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/Requests/APIUploadRequest.cs)）；
- 谱面包下载 `DownloadBeatmapSetRequest` 把超时单独放宽到 60 秒，扩展名 `.osz`（[DownloadBeatmapSetRequest.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/Requests/DownloadBeatmapSetRequest.cs#L18-L27)）；回放下载走 `scores/{id}/download`（[DownloadReplayRequest.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/Requests/DownloadReplayRequest.cs)）；
- 成绩提交分两条路径：单机 `beatmaps/{beatmapId}/solo/scores/{scoreId}`，多人 `rooms/{roomId}/playlist/{playlistItemId}/scores/{scoreId}`（[SubmitSoloScoreRequest.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Solo/SubmitSoloScoreRequest.cs#L19)、[SubmitRoomScoreRequest.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Rooms/SubmitRoomScoreRequest.cs#L20)）；
- 谱面提交走独立的 `bss.ppy.sh`（Beatmap Submission Service），不与主 API 混用。

`osu.Game/Online/API/Requests` 下共有 **88 个**请求类，覆盖用户、谱面、成绩、评论、聊天、通知等。它们全部只是"声明 URL/参数/响应类型"，没有各自的网络逻辑——这是这套封装最大的价值。

---

## 4. 实时层：连接器

### 4.1 `PersistentEndpointClientConnector`

三条 SignalR 连接和通知 WebSocket 共用同一个基类 [PersistentEndpointClientConnector.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/PersistentEndpointClientConnector.cs)（235 行）。它解决的问题是：**连接生命周期与 API 登录状态耦合**。

- 构造时 `apiState.BindTo(api.State)`，`Start()` 后监听状态变化（[L54-L61](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/PersistentEndpointClientConnector.cs#L54-L61)）；
- `Failing` / `Offline` → 断开并停止重试；`Online` / `RequiresSecondFactorAuth` → 连接（后者允许 2FA 等待期间先连上 metadata/notifications）；
- 连接流程 [connect()](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/PersistentEndpointClientConnector.cs#L85-L139) 用 `SemaphoreSlim(1)` 加锁（10 秒超时），循环直到状态不再允许：
  1. 先 `disconnect(false)` 清掉旧连接；
  2. **每次尝试都重建连接对象**，以拿到最新 access token（[L112-L113](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/PersistentEndpointClientConnector.cs#L112-L113)）；
  3. 注册 `Closed` 回调，再 `ConnectAsync`；
- 退避策略在 [handleErrorAndDelay()](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/PersistentEndpointClientConnector.cs#L144-L155)：初始 3 秒，每次 ×1.5，上限 120 秒，并叠加 ±25% 随机抖动——注释里明确说这是为了避免大量客户端同时重连（参见旧版 `BanchoClient`）；
- 连接被服务端关闭时，`onConnectionClosed()` 先断开、再退避、再重连；若是因为本地主动取消（换号、登出），则不重连（[L163-L177](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/PersistentEndpointClientConnector.cs#L163-L177)）。

值得注意的是**没有使用 SignalR 自带的 `WithAutomaticReconnect`**，而是自己实现。原因从代码可推断：需要在每次重连时重建连接以刷新 token、需要与 `APIState` 联动、需要"服务端要求关闭时不要立刻重连"这类业务语义，框架自带的策略表达不了。

### 4.2 `HubClientConnector`

[HubClientConnector.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/HubClientConnector.cs) 在基类之上补了 SignalR 特有的东西：

- `AccessTokenProvider` 每次握手时取当前 token（[L62](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/HubClientConnector.cs#L62)）；
- 自定义头 `X-Osu-Version-Hash` 与 `X-Client-Session-ID`（后者是进程级 GUID，用于服务端识别"同一账号多端登录"）（[L19-L20](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/HubClientConnector.cs#L19-L20)、[L63-L64](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/HubClientConnector.cs#L63-L64)）；
- 统一注册 MessagePack 协议，并挂上自定义 resolver（[L67-L70](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/HubClientConnector.cs#L67-L70)）；
- 代理：桌面端用 `HttpClient.DefaultProxy`，iOS 上跳过（Xamarin 的历史问题）；
- `Disconnect()` 除了断开连接还会调用 `API.Logout()`（[L79-L83](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/HubClientConnector.cs#L79-L83)）——即"被踢下线"会级联到整个登录态。

### 4.3 断线语义：三种"关闭"

服务端可以通过 Hub 方法主动要求客户端动作，客户端用 `IStatefulUserHubClient` 统一暴露两个回调：

| 回调 | 含义 | 客户端行为 |
|---|---|---|
| `DisconnectRequested` | 账号在别处登录 / 被封禁 | 触发 `Disconnecting` 事件（UI 提示），断开连接 |
| `ServerShuttingDown` | 服务端滚动重启 | `ReconnectWhenReady`：等业务空闲后再重连 |
| 连接层 `Closed` | 网络/服务端异常 | 连接器退避重连 |

`ReconnectWhenReady`（[MultiplayerClientExtensions.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Multiplayer/MultiplayerClientExtensions.cs#L59-L83)）是一个很实用的模式：每 10 秒检查一次"是否空闲"，空闲才重连，并且如果期间已被其它路径重连则放弃。三个客户端的空闲条件分别是：

- 观战：没在打歌、没在看别人（[SpectatorClient.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Spectator/SpectatorClient.cs#L455-L459)）；
- 多人：不在房间里（[MultiplayerClient.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Multiplayer/MultiplayerClient.cs#L1252-L1256)）；
- 元数据：没有正在订阅的多人房间（[MetadataClient.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Metadata/MetadataClient.cs#L207-L211)）。

---

## 5. 观战 Hub：帧流设计

观战是整套网络栈里唯一的高频数据通道，也是最值得看的部分。

### 5.1 数据单元

- `SpectatorState`：谱面 ID、ruleset、mods、状态枚举、最大判定统计（[SpectatorState.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Spectator/SpectatorState.cs)）；
- `FrameHeader`：总分、准确率、连击、最大连击、判定统计、`ScoreProcessorStatistics`、接收时间、当前 mods、去掉 mod 倍率的总分、暂停时间点（[FrameHeader.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Spectator/FrameHeader.cs)）；
- `FrameDataBundle`：一个 `FrameHeader` + 一批 `LegacyReplayFrame`（[FrameDataBundle.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Spectator/FrameDataBundle.cs)）。

注意 payload 用的是**旧版回放帧格式**而不是各 ruleset 的原生帧，所有规则集统一转换成 legacy 帧再发（[SpectatorClient.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Spectator/SpectatorClient.cs#L255-L268)）。这样服务端和观战端都不需要理解每个 ruleset 的帧类型，代价是 mania/catch 等信息有损。

### 5.2 发送节流与背压

关键常量（[SpectatorClient.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Spectator/SpectatorClient.cs#L34)、[L102](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Spectator/SpectatorClient.cs#L102)）：

- `TIME_BETWEEN_SENDS = 200ms`：最多每 200ms 发一个 bundle；
- `max_pending_frames = 30`：本地最多攒 30 帧，超过立刻 flush。

发送链路是三层队列：

1. gameplay 每帧调 `HandleFrame()`，做**相邻帧去重**（等价帧直接替换上一帧，减少冗余）；
2. `purgePendingFrames()` 把攒下的帧打包成 `FrameDataBundle`，放入 `pendingFrameBundles`；
3. `sendNextBundleIfRequired()` **同一时刻只允许一个在途发送**；失败时不 Dequeue，下一个成功后继续，形成天然背压（[L403-L432](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Spectator/SpectatorClient.cs#L403-L432)）。

这里用的是 SignalR 的 `SendAsync`（fire-and-forget）而不是 `InvokeAsync`，所以帧流没有服务端确认；但客户端用"单在途 + 失败重发"补上了可靠性。

### 5.3 订阅与重连补偿

- 观战别人用引用计数 `watchedUsersRefCounts`：多个 UI 组件可以同时 `WatchUser`，最后一个释放才真正退订（[L321-L350](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Spectator/SpectatorClient.cs#L321-L350)）；
- 重连成功后自动重放所有订阅，并在自己正在打歌时重发 `BeginPlaying`（[L104-L133](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Spectator/SpectatorClient.cs#L104-L133)）。源码注释自己承认：**重连后 `BeginPlaying` 可能乱序**，这是已知 TODO；
- 服务端处理完成绩会推 `UserScoreProcessed`，客户端据此触发一次统计接口重取（[UserStatisticsWatcher.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/UserStatisticsWatcher.cs#L64-L77)）——把"成绩入库是异步的"这件事包装成了事件。

另外，观战只对 **legacy ruleset** 生效（[SpectatorClient.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Spectator/SpectatorClient.cs#L210-L211)），lazer 原生 ruleset 没有这套回放帧语义。

---

## 6. 多人 Hub：服务端权威状态机

[MultiplayerClient.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Multiplayer/MultiplayerClient.cs)（1260 行）本身是抽象类，`OnlineMultiplayerClient` 只负责把每个方法翻译成 `connection.InvokeAsync(...)`（[OnlineMultiplayerClient.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Multiplayer/OnlineMultiplayerClient.cs)）。

设计要点：

- **客户端不维护权威状态**。加入房间后拿一份 `MultiplayerRoom` 快照，之后所有变更都来自服务端事件（`RoomStateChanged`、`UserJoined`、`SettingsChanged`、`UserStateChanged`……），客户端只是把事件应用到本地视图并 `RoomUpdated` 通知 UI；
- **所有操作都是"意图"**：`CreateRoom`、`JoinRoomWithPassword`、`ChangeState`、`ChangeSettings`、`AddPlaylistItem`……服务端校验后再广播。客户端不能自行改房间状态；
- **`handleRoomRequest` 缓冲**（[L1065-L1077](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Multiplayer/MultiplayerClient.cs#L1065-L1077)）：如果事件到达时 `Room == null`（创建/加入的响应还没回来），事件先入 `pendingRequests`，等房间建立后统一回放。这是解决"快照与增量事件竞态"的典型手法；
- **断线即离房**：`IsConnected` 变 false 时，若还在房间里就主动 `LeaveRoom()`，并清空匹配队列状态（[L214-L227](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Multiplayer/MultiplayerClient.cs#L214-L227)）；
- **错误即文案**：`HubException` 的消息格式是 `"An unexpected error occurred invoking 'X' on the server.InvalidStateException: ..."`，客户端截取冒号后的部分直接展示给用户（[MultiplayerClientExtensions.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Multiplayer/MultiplayerClientExtensions.cs#L85-L94)）。服务端因此把异常消息当成用户可见文案来写；
- **服务端重启倒计时**：`ServerShuttingDownCountdown` 会作为房间状态的一部分下发，客户端 UI 可以显示"服务器将在 N 秒后重启"。

鉴权/权限也在服务端：`NotHostException`、`InvalidStateException`、`UserBlockedException` 等异常类型只用于把服务端拒绝翻译成 UI 提示（[Online/Multiplayer/](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Multiplayer)）。

---

## 7. 元数据 Hub：游标式增量同步

[OnlineMetadataClient.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Metadata/OnlineMetadataClient.cs) 承担三件事：

1. **谱面元数据增量**：服务端维护一个单调递增的 `queueId`，客户端把最后处理到的 ID 存进配置（`OsuSetting.LastProcessedMetadataId`）。重连后从该 ID 开始循环 `GetChangesSince(lastId)`，直到返回空数组，才认为追平（[L130-L163](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Metadata/OnlineMetadataClient.cs#L130-L163)）。这本质上是**基于游标的 pull + 实时 push 混合**：在线时收推送，离线期间漏掉的用游标补齐。
2. **在线状态（presence）**：`BeginWatchingUserPresence` 用引用计数控制订阅，重连后自动重新订阅（[MetadataClient.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Metadata/MetadataClient.cs#L100-L130)）。好友状态单独一条 `FriendPresenceUpdated`，避免为好友列表拉全量在线用户。
3. **多人房间观战**：`BeginWatchingMultiplayerRoom` 返回该房间所有 playlist item 的统计，之后分数更新通过 `MultiplayerRoomScoreSet` 推送。

断线时客户端会**主动清空** `userPresences`、`friendPresences`、`WatchedRooms`、`dailyChallengeInfo`（[L105-L119](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Metadata/OnlineMetadataClient.cs#L105-L119)）。宁可短暂显示"无人在线"，也不显示过期状态——这个取舍在多处重复出现。

---

## 8. 通知与聊天：一条原生 WebSocket

### 8.1 连接建立

[WebSocketNotificationsClientConnector](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Notifications/WebSocket/WebSocketNotificationsClientConnector.cs) 也继承 `PersistentEndpointClientConnector`，但 `BuildConnectionAsync` 做了一件特殊的事：

1. 先 `PerformAsync(new GetNotificationsRequest())` 拿 `GET /notifications` 的响应；
2. 从响应里取出**真实的 WebSocket 地址**；
3. 新建 `ClientWebSocket`，手动加 `Authorization: Bearer`，设置系统代理与默认凭据；
4. 包装成 `WebSocketNotificationsClient` 并连接。

也就是说，WebSocket 的 URL 是**一次性、动态下发**的，客户端不硬编码。这既方便服务端做灰度/迁移，也避免把长期 URL 写进客户端。

### 8.2 协议

[WebSocketNotificationsClient](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Notifications/WebSocket/WebSocketNotificationsClient.cs) 是手写实现：

- 只接受文本帧，二进制帧直接抛 `NotImplementedException`；
- 1KB 缓冲区循环 `ReceiveAsync`，按 `EndOfMessage` 拼接完整 JSON；
- 每条消息反序列化成 `SocketMessage { Event, Data, Error }`；
- 收到 `Error` 字段会打日志并 `break`（注意这里只是跳出 switch，不是断开连接）；
- 关闭帧 → 抛 `WebException` → 走连接器的重连。

### 8.3 事件语义

`APIAccess` 构造时订阅了通知流（[L137-L159](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIAccess.cs#L137-L159)）：

- `verified`：2FA 已通过 → `RequiresSecondFactorAuth` → `Online`；
- `logout`：服务端要求下线（账号在别处登录、被封禁等）→ `Logout()`。

聊天则完全复用这条连接（[WebSocketChatClient.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Chat/WebSocketChatClient.cs)）：

- 连上后发 `{"event":"chat.start"}`，服务端开始推送聊天；
- 下行事件：`chat.channel.join`、`chat.channel.part`、`chat.message.new`；
- 上行**不走 WebSocket**，而是 REST `POST /chat/channels/{id}/messages`（[PostMessageRequest.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/Requests/PostMessageRequest.cs)）；
- 重连后用 `GET /chat/updates?since=0` 拉一次频道和消息补课（[WebSocketChatClient.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Chat/WebSocketChatClient.cs#L77-L95)）；
- 每 60 秒 `POST /chat/ack` 心跳，服务端要求至少 10 分钟一次才能保持"在线可接收公共频道消息"（[ChannelManager.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Chat/ChannelManager.cs#L511-L545)）。

这是一个**混合式聊天**：发送走 HTTP（有确认、可重试、天然幂等 via uuid），接收走推送（低延迟），补课走拉取（可靠）。三者职责清晰。

---

## 9. 序列化：两套协议与一个 workaround

`osu.Game.csproj` 同时引用了：

- `Microsoft.AspNetCore.SignalR.Protocols.MessagePack`（10.0.13）
- `Microsoft.AspNetCore.SignalR.Protocols.NewtonsoftJson`（10.0.13）
- `MessagePack`（3.1.12）
- `Newtonsoft.Json`（13.0.4）

`HubClientConnector` 对所有 Hub 都注册了 MessagePack。但 `OnlineMultiplayerClient` 和 `OnlineMetadataClient` 的注释都明确写着"**这里有意不使用 MessagePack**，因为需要正确支持派生类序列化"（[OnlineMultiplayerClient.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Multiplayer/OnlineMultiplayerClient.cs#L46-L48)）。实际协议由 SignalR 握手协商，服务端可以只在 spectator 上启用 MessagePack；客户端代码本身是"两种都声明，谁被选中就用谁"。

无论选哪种，都有 `SignalRUnionWorkaroundResolver` 兜底（[SignalRUnionWorkaroundResolver.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/SignalRUnionWorkaroundResolver.cs)）。背景是 [dotnet/aspnetcore#7298](https://github.com/dotnet/aspnetcore/issues/7298)：SignalR 无法正确处理 `[Union]` 多态类型。osu! 的解法是**表驱动**：

- [SignalRWorkaroundTypes.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/SignalRWorkaroundTypes.cs) 列出所有"派生类型 → 基类型"的映射（`MatchUserRequest`、`MatchServerEvent`、`MultiplayerCountdown`、`UserActivity`、`MatchmakingQueueStatus` 等，共 30 多条）；
- `TypeRedirectingFormatter<TActual, TBase>` 序列化时把对象**当成基类型**写，反序列化时再转回派生类型；
- 为了让缓存命中，映射表还刻意把自己"基类→基类"再补一遍（[L30-L32](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/SignalRUnionWorkaroundResolver.cs#L30-L32)），源码注释直接写"不建议深究"。

这套东西的维护成本很直观：**每新增一个多态消息类型，都必须记得往映射表里加一行**，否则运行时才会炸。

---

## 10. 线程模型与调度

| 执行体 | 职责 | 注意事项 |
|---|---|---|
| `APIAccess` 线程 | 串行消费 REST 队列、token、liveness | 阻塞式 `WebRequest.Perform()` |
| 更新线程（update thread） | UI、Bindable、所有 `Success/Failure` 回调 | `Debug.Assert(ThreadSafety.IsUpdateThread)` 大量出现 |
| `Task.Run` / `PerformAsync` 线程 | SignalR 连接、下载、后台补偿 | 结果必须 `Schedule` 回更新线程 |
| SignalR 内部线程 | 消息收发 | 客户端一律在回调里 `Schedule` |

这条纪律在代码里执行得很彻底：`SpectatorClient`、`MultiplayerClient`、`MetadataClient` 的每个服务端回调第一件事都是 `Schedule(...)`。业务层因此可以放心用 `Bindable` 和 UI 组件，不需要自己加锁。

`PollingComponent`（[PollingComponent.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/PollingComponent.cs)）是残留的轮询基础设施，支持"上一次没跑完就不叠加"的语义，但当前在线主链路已经基本不用它——`ChannelManager` 的 ack 是 `Scheduler.AddDelayed`，元数据是推送+游标，排行榜是按需拉取。

---

## 11. 安全视角

1. **OAuth 客户端密钥内嵌在客户端**（[ProductionEndpointConfiguration.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/ProductionEndpointConfiguration.cs#L11-L12)）。这是公开客户端（public client）模型的常规做法，密钥本身不构成机密；真正的凭据是用户 token。
2. **token 明文存在配置里**，格式 `access|expiry|refresh`，`SavePassword` 关闭时不落盘。没有使用系统钥匙串/DPAPI（跨平台成本）。
3. **全链路 HTTPS**，但没有证书固定（certificate pinning）。对节奏游戏这种"成绩可被伪造"的场景，客户端本来就被视为不可信，TLS 只保证传输机密性。
4. **2FA 有独立状态机**：`RequiresSecondFactorAuth` 是一个正式状态，连 Hub 都允许在此状态下先建立（metadata/notifications），只有 REST 队列被阻塞。
5. **会话唯一性由服务端判定**：`X-Client-Session-ID` + `logout` 推送，客户端只负责响应。这也意味着**反作弊/风控的判断全在服务端**，客户端网络层没有任何"证明自己是官方客户端"的机制（版本 hash 只是头部信息，可伪造）。

---

## 12. 设计评价

### 做得好的

1. **请求对象化 + 统一回调线程**：88 个请求类没有一行网络代码，新增接口的成本极低，且不可能忘记切线程。
2. **连接器抽象**：三条 SignalR + 一条 WebSocket 共享同一套"状态联动 + 指数退避 + 重建取 token"逻辑，新增 Hub 只需实现 `BuildConnectionAsync`。
3. **背压明确**：观战帧流"单在途 + 失败重发 + 200ms 合批 + 30 帧上限"，在弱网下不会无限堆内存。
4. **补偿语义分三层**：实时推送、游标补齐（metadata）、全量重拉（chat updates）。不同数据按可靠性需求选择不同策略。
5. **离线可测**：`DummyAPIAccess` 让 4000+ 测试完全离线运行，这是测试比例能维持的前提（见技术分析文档）。

### 明显的债

1. **REST 单线程队头阻塞**：一个慢请求（例如评论列表）会拖住登录态检查和聊天发送。框架层没有优先级队列，也没有按域名/接口分流。
2. **`PerformAsync` 无并发上限**：`LongRunning` 每次起线程，批量下载时线程数与下载数线性相关。
3. **重试策略分裂**：REST 层"3 次失败就整体 Failing + flush"，连接层"指数退避"，聊天"5 秒/60 秒固定重试"。没有统一的策略配置。
4. **多态序列化靠手工映射表**：漏一行就是运行时错误，且错误往往只在特定房间/活动下出现。
5. **观战重连的乱序风险**（源码 TODO）：`BeginPlaying` 与帧流在重连窗口内可能乱序，服务端需要容忍。
6. **登录错误分类粗糙**：网络异常也会被当作密码错误并清空凭据（源码 TODO），弱网下体验不佳。
7. **长连接数量偏多**：三个 SignalR + 一个 WebSocket，移动端/弱网下握手与心跳开销叠加。把 multiplayer/metadata 合并成一个 Hub 在技术上完全可行。

### 可借鉴的

- "连接器负责生命周期，业务客户端只描述意图"的分层；
- "单在途 + 失败不 Dequeue"的轻量背压；
- 服务端重启时"等空闲再重连"的 `ReconnectWhenReady`；
- 游标式增量同步 + 实时推送的混合模型；
- 表驱动的多态序列化 workaround（虽然丑，但把所有脏东西集中在一个文件里）。

---

## 13. 案例：为什么浏览器搜谱面比客户端体验好（弱网）

> 现象：同样搜谱面，浏览器页面在弱网下"慢但能用"，客户端经常长时间转圈、整页突然出现、滚回去封面又没了。

结论先说：**服务端是同一套（API v2 / osu-web），差距几乎全在客户端把搜索塞进了一条「同步、无缓存、无错误态、整页渲染」的管道**。按影响从大到小：

### 13.1 搜索请求和所有其它 REST 请求共用一条串行线程

搜索走 `api.Queue()`，而队列由 `APIAccess` 单线程 FIFO 消费（见 §3.1）。浏览器里"搜索"是页面的一次独立导航，与其它 XHR 并行；客户端里它排在聊天 ack、好友列表、用户统计、token 刷新后面，**任何一个慢请求都会把搜索堵住**。弱网下 token 刷新或登录探测要几秒，搜索就白等几秒。

### 13.2 弱网时请求是"排队等"而不是"快速失败"

`APIAccess.run()` 在 `Failing` 分支里直接睡 5 秒后 `continue`，**不会处理队列**（[L188-L195](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIAccess.cs#L188-L195)）。而 `flushQueue()` 只在"连续第 3 次请求失败"那一刻触发。也就是说，断网/抖动期间新排进来的搜索既不出队、也不失败，UI 只能一直转圈。浏览器遇到断网会立刻给出 `ERR_INTERNET_DISCONNECTED`，恢复后用户自己重试。

### 13.3 搜索失败没有失败处理，转圈可能永不结束

[BeatmapListingFilterControl.performRequest()](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Overlays/BeatmapListing/BeatmapListingFilterControl.cs#L227-L282) 只挂了 `Success`：

- 成功时才 `getSetsRequest = null` 并 `onSearchFinished()`；
- 失败时没有任何 `Failure` 回调，`getSetsRequest` 保持非空，`FetchNextPage()` 永久短路，`Loading` 状态也没人收掉。

结果就是：弱网下一次超时，搜索框会一直显示加载态，直到用户**再次修改搜索词**触发 `resetSearch()`。这是体验差距里最"致命"的一条，且与带宽无关，纯属错误路径缺失。

### 13.4 每敲一个字就中止并重发

搜索有防抖（文本 500ms、筛选 100ms），但输入变化会 `Cancel()` 旧请求并重新排队（[queueUpdateSearch()](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Overlays/BeatmapListing/BeatmapListingFilterControl.cs#L212-L225)）。浏览器是**回车才提交一次**。弱网下反复中止/重发意味着：

- 每次重发都可能重新走 DNS/TCP/TLS（连接复用被打断）；
- 前一次已经传输的字节全部作废；
- 服务端要重复做多次搜索查询。

### 13.5 没有浏览器式 HTTP 缓存

- 搜索结果 JSON 每次全量重取，没有 `ETag` / `If-Modified-Since` / `304` 的概念；
- 封面图走 `LargeTextureStore`，只有**内存纹理缓存**；卡片滚出视野 1 秒后 `DelayedLoadUnloadWrapper` 会卸载（[UpdateableOnlineBeatmapSetCover.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Beatmaps/Drawables/UpdateableOnlineBeatmapSetCover.cs#L36-L53)），滚回来重新下载；
- 浏览器有磁盘 HTTP 缓存、CDN 边缘缓存、`304` 协商和 `srcset` 缩略图，二次访问几乎零流量。

客户端退出重开后，所有封面都要重新拉一遍——弱网下这是体感差距的主要来源之一。

### 13.6 渲染是"整页就绪才出现"

搜索成功后，**首屏（第 0 页）**会把整页卡片交给 `LoadComponentAsync`，等全部卡片（含纹理）加载完才替换内容区；"加载更多"也是等这一批全部加载完再一次性 `AddRange`（[BeatmapListingOverlay.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Overlays/BeatmapListingOverlay.cs#L175-L200)）。浏览器是流式 HTML + 渐进渲染：先出文字和骨架，图片后到。于是客户端表现为"先长时间白屏/转圈，然后整页闪出"，弱网下尤其明显。

### 13.7 载荷更重

API v2 的 `beatmapsets/search` 返回的是完整 `APIBeatmapSet`：包含每张谱面**全部难度**的完整字段（`APIBeatmapSet.Beatmaps`、ratings、availability、nominations 等，见 [APIBeatmapSet.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/Requests/Responses/APIBeatmapSet.cs)）。网页是服务端裁剪过的 HTML，只渲染当前页需要的字段。`JsonWebRequest` 又是"读完整个响应再反序列化"，没有流式解析，弱网下首字节到可用结果之间的空窗更长。

### 13.8 可用性耦合登录态

未登录或 API 处于 `Connecting`/`Failing` 时搜索直接不工作（`IsLoggedIn` 检查 + 队列不消费）。浏览器搜索不需要登录，匿名也能用，掉线也能刷新页面。

### 13.9 如果要改，优先级怎么排

1. 给搜索补 `Failure` 处理：清空请求、隐藏 Loading、显示错误与重试按钮（成本最低、收益最大）；
2. 给搜索设置更短超时，失败后自动重试一次，并在重试期间保留旧结果；
3. 把搜索从全局串行队列里拆出来，或给它更高优先级；
4. 引入 ETag/`If-None-Match` 与封面磁盘缓存；
5. 先渲染骨架屏，卡片逐张进场，而不是整页 `LoadComponentAsync`；
6. 封面改用列表缩略图 + `srcset` 式多分辨率，滚回时命中缓存。

一句话：**浏览器赢在"并行、可缓存、失败可见、渐进渲染"，而不是赢在服务器**。客户端这套网络栈为"保序与一致"做了很强的取舍，代价恰好都落在搜索这种"高频、可丢弃、弱网敏感"的交互上。

---

## 附录 A：关键文件索引

| 主题 | 文件 |
|---|---|
| REST 入口 / 状态机 / 队列 | [Online/API/APIAccess.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIAccess.cs) |
| 请求基类 | [Online/API/APIRequest.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/APIRequest.cs) |
| OAuth | [Online/API/OAuth.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/OAuth.cs)、[OAuthToken.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/API/OAuthToken.cs) |
| 连接器基类 | [Online/PersistentEndpointClientConnector.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/PersistentEndpointClientConnector.cs) |
| SignalR 连接 | [Online/HubClientConnector.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/HubClientConnector.cs)、[HubClient.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/HubClient.cs) |
| 观战 | [Online/Spectator/](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Spectator) |
| 多人 | [Online/Multiplayer/](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Multiplayer) |
| 元数据 | [Online/Metadata/](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Metadata) |
| 通知 WebSocket | [Online/Notifications/WebSocket/](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Notifications/WebSocket) |
| 聊天 | [Online/Chat/](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Chat) |
| 序列化 workaround | [Online/SignalRUnionWorkaroundResolver.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/SignalRUnionWorkaroundResolver.cs)、[SignalRWorkaroundTypes.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/SignalRWorkaroundTypes.cs) |
| 端点配置 | [Online/EndpointConfiguration.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/EndpointConfiguration.cs) 及两个子类 |
| 断线 UI | [Online/OnlineStatusNotifier.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/OnlineStatusNotifier.cs) |

## 附录 B：关键常量速查

| 常量 | 值 | 位置 |
|---|---|---|
| API 主循环间隔 | 50 ms | `APIAccess.run()` |
| Failing 重试间隔 | 5 s | `APIAccess.run()` |
| liveness 探测间隔 | 60 s | `APIAccess.run()` |
| 连续失败阈值 | 3 次 | `APIAccess.handleFailure()` |
| token 过期余量 | 30 s | `OAuthToken.IsValid` |
| 连接重试初始值 | 3 s | `PersistentEndpointClientConnector.retryDelay` |
| 重试增长因子 / 上限 | ×1.5 / 120 s | `handleErrorAndDelay()` |
| 重试抖动 | ±25% | 同上 |
| 观战发送间隔 | 200 ms | `SpectatorClient.TIME_BETWEEN_SENDS` |
| 观战本地帧上限 | 30 | `SpectatorClient.max_pending_frames` |
| 聊天 ack 心跳 | 60 s | `ChannelManager.SendAck()` |
| 谱面包下载超时 | 60 s | `DownloadBeatmapSetRequest` |
| REST 请求类数量 | 88 | `Online/API/Requests` |
| Online 目录代码量 | 约 23,570 行 | `find Online -name '*.cs'` |
