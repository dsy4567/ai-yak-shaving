# osu! (ppy/osu) 技术分析

> 分析对象：`https://github.com/ppy/osu`（osu!lazer 客户端）
> 克隆版本：commit `974f9621`（2026-11-13），浅克隆，`--depth 1`
> 本地路径：`/home/dsy/Projects/temp/osu-analysis/osu`
> 说明：本机未安装 .NET 10 SDK，未做编译/运行验证，结论基于静态阅读与代码统计。

---

## 1. 一句话结论

osu!lazer 是一个 **"自研游戏框架 + 领域核心 + 可插拔玩法"** 三层架构的跨平台节奏游戏客户端：

- 底层 `osu.Framework`（独立仓库、以 NuGet 方式引入）提供窗口、渲染、音频、输入、时钟、依赖注入、Drawable 树；
- 中层 `osu.Game` 承载全部游戏领域逻辑（谱面、判定、计分、UI、在线、存储），约 33 万行；
- 上层 4 个 `Ruleset` 以 **运行时插件** 形式接入，可被第三方 DLL 替换/扩展，并有显式的 API 版本门禁。

它的技术难点不在"图形"，而在 **时间精度、输入确定性、回放一致性、以及向后兼容**。这几个点上的设计是这份代码最值得读的部分。

---

## 2. 工程规模与结构

### 2.1 总体数字

| 指标 | 数值 |
|---|---|
| 仓库体积（工作区） | 91 MB |
| C# 文件数 | 4,931 |
| C# 总行数 | 603,426 |
| 产品代码行数 | 约 418,600 |
| 测试代码行数 | 约 189,800（≈ 产品的 45%） |
| `[Test]` 用例 | 4,237 |
| `TestScene*` 可视化测试类 | 908 |
| 项目数（.csproj） | 35 |
| 单文件 >1000 行的"巨类" | 18 |
| `#nullable disable` 文件（osu.Game） | 354 / 2,778（12.7%） |

### 2.2 项目矩阵

| 项目 | 职责 | 文件 | 行数 | TFM |
|---|---|---|---|---|
| `osu.Game` | 领域核心 + 全部 UI/玩法抽象 | 2,778 | 332,689 | net10.0 |
| `osu.Game.Rulesets.Osu` | 标准模式 | 275 | 32,302 | net10.0 |
| `osu.Game.Rulesets.Mania` | 下落式（键数变体） | 180 | 14,822 | net10.0 |
| `osu.Game.Rulesets.Taiko` | 太鼓 | 177 | 13,549 | net10.0 |
| `osu.Game.Rulesets.Catch` | 接水果 | 165 | 11,374 | net10.0 |
| `osu.Game.Tournament` | 赛事转播客户端（复用 Game） | 98 | 10,656 | net10.0 |
| `osu.Desktop` | 桌面 shell（更新器、IPC、平台适配） | 18 | 2,684 | net10.0 |
| `osu.Android` / `osu.iOS` | 移动 shell | 4 / 4 | 360 / 188 | net10.0-android / ios |
| `osu.Game.Tests` + 各 `*.Tests` | NUnit + 可视化测试 | 788+ | 138,349+ | net10.0 |
| `osu.Game.Benchmarks` | BenchmarkDotNet 基准 | 14 | 926 | net10.0 |
| `Templates/Rulesets/*` | 新 ruleset 模板工程 | - | - | net10.0 |

关键点：**平台 shell 极薄**（Desktop 仅 2.7k 行）。这是"核心与宿主解耦"做得比较彻底的证据——换平台不需要动游戏逻辑。

### 2.3 代码热点（按目录行数）

| 目录 | 行数 | 说明 |
|---|---|---|
| `Screens/OnlinePlay` | 40,390 | 多人/排位/每日挑战/Playlists |
| `Screens/Edit` | 26,614 | 谱面编辑器 |
| `Screens/Play` | 18,177 | 对局编排（时钟、HUD、失败/暂停） |
| `Screens/Select` | 16,545 | 选歌与 carousel |
| `Overlays/Settings` | 8,982 | 设置树 |
| `Skinning` | ~8,000 | 皮肤系统（含 Legacy 兼容） |

即：**"在线玩法 + 编辑器 + 对局 + 选歌"四块占了 UI 的绝大部分**，这也是 osu! 与一般小游戏最大的不同——它一半的复杂度在"客户端生态"。

---

## 3. 技术栈

### 3.1 语言与工具链

- **.NET 10**（`net10.0`），C# **14.0**，`Nullable=enable`（但存量代码大量用 `#nullable disable` 局部关闭），`AllowUnsafeBlocks`。
- `global.json` 固定 SDK `10.0.100`、`rollForward: latestFeature`。
- 代码分析：Roslyn analyzers + `BannedApiAnalyzers` + JetBrains InspectCode + 自定义 `codefilesanity` 工具；CI 里 `-warnaserror` 编译。
- 命名约定写在 [.editorconfig](file:///home/dsy/Projects/temp/osu-analysis/osu/.editorconfig)：公开成员 PascalCase（error 级）、私有成员 camelCase（warning 级）、4 空格、CRLF、BOM、统一 license header。

### 3.2 关键第三方依赖（osu.Game）

| 依赖 | 用途 |
|---|---|
| `ppy.osu.Framework` | 自研框架（渲染/音频/输入/DI/时钟/Drawable） |
| `ppy.osu.Game.Resources` | 字体、图标、默认资源 |
| `Realm` 20.x（+ Fody weaver） | 本地对象数据库（`client.realm`） |
| `Newtonsoft.Json` | API/持久化序列化 |
| `MessagePack` | SignalR 协议、回放/谱面高效序列化 |
| `Microsoft.AspNetCore.SignalR.Client` | 实时多人/观战/元数据 |
| `SharpCompress` / `TagLibSharp` / `HtmlAgilityPack` | 压缩包、音频标签、HTML 解析 |
| `Sentry` | 崩溃上报 |
| `ppy.LocalisationAnalyser` | 源生成式本地化（把 resx 生成强类型字符串类） |
| `Velopack`（Desktop） | 应用更新与打包 |
| `DiscordRichPresence`、`NVAPI`、`SDL3` | 平台集成 |

值得注意的是：**没有用 ASP.NET Core 的通用 DI，也没有用 EF Core/Dapper**。DI 和持久化都走了自己的/较少见的路线（见下）。

---

## 4. 运行时架构

### 4.1 分层与启动链

```
Program.Main (osu.Desktop)
  ├─ Velopack 自更新引导（必须先执行）
  ├─ Windows 版本/NVIDIA 兼容性检查、REGEX 超时兜底
  ├─ 解析 --tournament 等参数 → 选择 OsuGameTournament / OsuGameDesktop
  └─ DesktopGameHost.Run(game)
        └─ OsuGameBase  (领域基础设施装配)
              └─ OsuGame  (UI: ScreenStack + Overlays + Toolbar)
                    └─ OsuScreenStack → Screen 栈（Intro → Menu → SongSelect → Player …）
```

- [OsuGameBase.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/OsuGameBase.cs#L77-L112)：直接标注 `[Cached(typeof(OsuGameBase))]` 继承框架 `Game`，自身就是一个"依赖提供者"。
- [OsuGameBase.load()](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/OsuGameBase.cs#L266-L445)：整个装配过程集中在 `[BackgroundDependencyLoader]` 里，顺序有明确注释（例如 `ScoreManager` 必须在 `BeatmapManager` 之前，否则 Realm 外键清理会出问题）。
- [OsuGame.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/OsuGame.cs#L1123-L1187)：创建 `OsuScreenStack`，并在 `LoadComplete` 后推入 Loader → Intro。

### 4.2 依赖注入：不是容器，是"作用域化缓存"

osu.Framework 的 DI 与常见的构造函数注入不同：

- 每个 `Drawable` 有 `CreateChildDependencies(parent)`，形成**随 UI 树继承的依赖作用域**；
- `[Cached]` 把对象放入当前作用域，`[Resolved]` 从祖先作用域取；
- `[BackgroundDependencyLoader]` 标注的方法在加载时注入，可带 `CanBeNull`；
- 屏幕之间有 **lease（租约）** 机制：`CreateLeasedDependencies` 让 `Loader`/`Player` 这类屏幕独占依赖。

统计：`osu.Game` 中 **181 处 `[Cached]`、1,424 处 `[Resolved]`**。这说明"依赖通过树传递"是主要通信方式，而不是全局单例。

优点：热重载/测试隔离好（`OsuTestScene` 可以任意替换依赖）；代价：依赖关系隐式，跨层调试需要靠 `[Resolved]` 搜索。

### 4.3 数据流：Bindable 驱动

`Bindable<T>` / `IBindable<T>` 是框架提供的可观察值（含绑定、限幅、精度、弱引用事件）。全仓库 **1,725 处**使用。

典型链路：`OsuConfigManager`（配置）→ `Bindable<RulesetInfo>` / `SelectedMods` / `WorkingBeatmap` → 各 Screen/Overlay 响应；设置界面直接与 Bindable 双向绑定，几乎没有手写事件同步代码。

这是本项目"低耦合 UI"的核心机制，也是理解代码时最该先掌握的概念（先看 `Bindable`，再看任何 Screen）。

### 4.4 线程模型

osu.Framework 支持 **单线程 / 多线程（update 线程 + draw 线程）** 两种执行模式，CI 会分别在 `OSU_EXECUTION_MODE=SingleThread` 与 `MultiThreaded` 下跑全量测试（见 [ci.yml](file:///home/dsy/Projects/temp/osu-analysis/osu/.github/workflows/ci.yml#L66-L92)）。

游戏侧遵守三条纪律：

1. **所有 Drawable 状态变更必须在 update 线程**（Realm 对象则靠线程局部实例 + `RealmLive` 封装）；
2. 跨线程数据用 `Scheduler` 回到 update 线程；
3. 音频（BASS）有自己的时钟，游戏时钟只做"参考 + 校正"（见 5.2）。

### 4.5 UI 模型

不是立即模式 UI，而是一棵**保留式 Drawable 树**：`Drawable` 提供 `Update()`/`Draw()`、布局（RelativeSizeAxes、Anchor、Origin）、填充流（FillFlowContainer）、遮罩、变换（TransformTo）。

`Screen` 是 Drawable 的子类，`ScreenStack` 管理入栈/出栈与转场（带 `ParallaxContainer` 背景层，见 [OsuScreenStack.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Screens/OsuScreenStack.cs)）。

---

## 5. 玩法核心：节奏游戏真正难的地方

### 5.1 Ruleset 插件体系

[Ruleset.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Rulesets/Ruleset.cs#L40-L80) 是一个"抽象工厂 + 能力声明"基类，要求实现：

| 能力 | 方法 |
|---|---|
| 谱面转换 | `CreateBeatmapConverter` / `CreateBeatmapProcessor` |
| 可视化对局 | `CreateDrawableRulesetWith` |
| 判定与计分 | `CreateScoreProcessor` / `CreateHealthProcessor` |
| 难度与 pp | `CreateDifficultyCalculator` / `CreatePerformanceCalculator` |
| Mod | `GetModsFor` / `ConvertFromLegacyMods` |
| 编辑器 | `CreateHitObjectComposer` / `CreateBeatmapVerifier` |
| 皮肤 | `CreateSkinTransformer` |
| 输入 | `GetDefaultKeyBindings` / `GameplayVariants` |

**插件加载**（[RulesetStore.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Rulesets/RulesetStore.cs#L28-L48)）：

1. 扫 AppDomain 中 `osu.Game.Rulesets.*` 程序集；
2. 扫启动目录与 `rulesets/` 目录下的 `osu.Game.Rulesets.*.dll`（`Assembly.LoadFrom`）；
3. 挂 `AssemblyResolve` 解决"插件依赖 core 程序集"的问题；
4. 用 `RealmRulesetStore` 做一致性校验：类型是否存在、OnlineID 是否冲突、`RulesetAPIVersionSupported` 是否匹配 `CURRENT_RULESET_API_VERSION`（当前 `"2026.818.0"`），并**主动实例化所有 Mod/Icon** 以尽早暴露缺失实现。

失败时把 ruleset 标记为 `Available = false` 并记日志，而不是崩溃。这是一个相当成熟的"第三方插件 + 破坏性变更管理"方案：

- [RealmRulesetStore.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Rulesets/RealmRulesetStore.cs#L72-L141)
- [Ruleset.cs 的版本历史注释](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Rulesets/Ruleset.cs#L46-L58)（每次破坏性变更都记录在案）

四个内置 ruleset 均在 11k–32k 行之间，说明"写一个新玩法"的成本被压到了可控范围（模板工程 `Templates/Rulesets/ruleset-example` 约 20 个文件）。

### 5.2 时钟：全项目最精妙的部分

链路：

```
MasterGameplayClockContainer  （音频参考时钟 + 用户/平台 offset + rate + pause/skip）
  └─ GameplayClockContainer   （IGameplayClock：可暂停、可调速、可 seek）
      └─ FrameStabilityContainer （帧稳定化，对子树上锁）
          └─ DrawableRuleset / Playfield / HitObjectContainer
```

[FrameStabilityContainer.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Rulesets/UI/FrameStabilityContainer.cs#L20-L209) 解决三个现实问题：

1. **帧率无关的稳定推进**：即使系统卡顿，也保证"每音乐秒至少 50 次 update"，把大跳拆成小步；
2. **追帧预算**：`max_catchup_milliseconds = 10`，单个渲染帧内最多花 10ms 追时间，避免卡死后长时间冻结；
3. **音频时钟异常兜底**：BASS 偶发返回跳变时间，若与父时钟差 >500ms 且本帧耗时正常，则判定为无效时间并忽略（代码里附了 un4seen 论坛链接）。

它复写了 `UpdateSubTree()`，用 `do { updateClock(); base.UpdateSubTree(); } while (RequiresCatchUp)` 的自定义循环——这是少见的"框架层被业务层精确控制"的例子。

### 5.3 输入与回放确定性

回放不是"按时间插值播放"，而是**把回放当作输入源**：

[FramedReplayInputHandler.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Rulesets/Replays/FramedReplayInputHandler.cs#L127-L165) 的 `SetFrameFromTime` 可以返回 `null`，含义是"时间不允许推进，等待下一帧数据"。于是：

- 回放推进到按钮按下的关键帧时，强制对齐到该帧时间戳（不允许多走）；
- 数据流未到齐（观战场景）时暂停时间，而不是丢弃输入；
- `IsImportant()` 让 "按键保持期间" 走精确帧，其余时段允许平滑插值。

这样，**实时游玩、本地回放、观战流播放共用同一套输入管线**，判定结果才有可能一致。这也是节奏游戏做"判定可复现"的标准答案。

### 5.4 判定与计分

```
DrawableHitObject (可视化)
  └─ ApplyResult → JudgementResult → HitObjectContainer.NewResult
        └─ ScoreProcessor (JudgementProcessor)
              ├─ TotalScore (MAX_SCORE = 1,000,000)
              ├─ Accuracy / Combo / MaxCombo
              ├─ HitEvents（用于结算图表、pp 重算）
              └─ RevertResult（seek 回退时精确撤销）
```

- [ScoreProcessor.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Rulesets/Scoring/ScoreProcessor.cs#L24-L60)：`MAX_SCORE=1_000_000`、连击指数 `COMBO_EXPONENT=0.5`、ACC 分级阈值（95/90/80/70）。
- `TotalScoreWithoutMods` 的存在说明他们刻意把"mod 倍率"与"原始分"分离，以便未来无损重算。
- 判定结果类型是**跨 ruleset 的统一枚举** `HitResult`（Great/Ok/Meh/Miss + tick/bonus/ignore 等 15 种，带 `[Order]` 用于显示排序），ruleset 用 `GetValidHitResults()` 声明自己用哪些。
- `JudgementProcessor` 同时支持 `NewResult` 与 `RevertResult`，所以 **seek 回放、重试、失败重开**都能精确回滚分数。

### 5.5 Mod 体系

`Mod` 不是"标志位"，而是**可组合的行为对象**。`osu.Game/Rulesets/Mods` 下有 **19 个 `IApplicableTo*` 接口**，分别对应不同注入时机：

| 接口 | 作用点 |
|---|---|
| `IApplicableToBeatmap` / `IApplicableToBeatmapConverter` / `IApplicableAfterBeatmapConversion` | 谱面数据 |
| `IApplicableToDrawableRuleset` / `IApplicableToDrawableHitObject` / `IApplicableToHUD` / `IApplicableToPlayer` | 可视化 |
| `IApplicableToScoreProcessor` / `IApplicableToHealthProcessor` / `IApplicableToDifficulty` | 计分 |
| `IApplicableToAudio` / `IApplicableToTrack` / `IApplicableToRate` / `IApplicableToSample` | 音频/速度 |
| `IApplicableToHitObject` / `IApplicableToBeatmapProcessor` | 数据后处理 |
| `IApplicableFailOverride` / `IUpdatableByPlayfield` / `ICreateReplayData` | 特殊行为 |

配合 `MultiMod`（互斥组，如 DT/Nightcore）、`ModPreset`、Realm 持久化的 Mod 设置，形成一个"配置即代码"的体系。这是**开放封闭原则**在项目里贯彻得最好的一处：加一个 Mod 通常只需新建一个类，不动既有分支。

### 5.6 对象生命周期与池化

[DrawableHitObject](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Rulesets/Objects/Drawables/DrawableHitObject.cs#L33-L123) 由 `HitObjectLifetimeEntry` 驱动：

- `HitObject` 是**纯数据**（无 Drawable 依赖）→ 可被难度计算、编辑器、转换器复用；
- 进入 lifetime 窗口才创建/复用 Drawable，离开后回池（`PooledDrawableWithLifetimeContainer`）；
- `HitObjectContainer` 维护 `AliveEntries` 并按 `StartTime` 排序，只对存活对象做输入/更新；
- 嵌套对象（滑条头/尾/tick、转盘）是子 Drawable，各自有 `JudgementResult`。

一个 5000 对象的谱面因此不会创建 5000 个长期存活的可视化对象——这是长谱面不卡的关键之一。

---

## 6. 谱面 / 存储 / 皮肤 / 音频

### 6.1 谱面解码：静态注册表 + magic 前缀

[Decoder.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Beatmaps/Formats/Decoder.cs#L41-L112)：

- 按"首行前缀"选解码器（`osu file format v` → Legacy，`{` → JSON）；
- 无匹配则用 fallback（legacy）；
- **magic 行不消费**，交给解码器自己处理（JSON 的 `{` 就是结构的一部分）；
- 具体 hitobject 行交给 ruleset 的 `HitObjectParser`（`ConvertHitObjectParser`）。

优点：新增格式只需 `AddDecoder`；缺点：**静态可变全局状态**（`LegacyBeatmapDecoder.RulesetStore`），测试并行时是隐患，属于典型的历史包袱。

`LegacyBeatmapDecoder` 621 行，处理了 v4 以前的 24ms timing offset、sample 容差、mania 最大 18 键等一堆"stable 时代遗留规则"。

### 6.2 导入管线与存储

```
ImportTask (.osz/.olz/目录/剪贴板)
  └─ RealmArchiveModelImporter<T>
        ├─ 解包/读取（Archives/）
        ├─ 计算哈希（.osu 文件 sha256）→ 天然去重
        ├─ 写入 Realm（client.realm）
        └─ 文件写入 files/ 内容寻址目录（RealmFileStore）
```

- `ModelManager<TModel>` 统一 增/删/改/文件替换，`ISoftDelete` 支持软删除；
- `RealmAccess`（1,532 行）是唯一入口：**schema version 52**，每个版本一段迁移代码，迁移前先备份旧库（注释里保留 6→52 的完整变更日志）；
- `RealmLive<T>` 封装"跨线程访问同一个 Realm 对象"的问题：update 线程用本地实例，其他线程开新 Realm 并 detach/refresh；
- `BackgroundDataStoreProcessor`（893 行）在空闲时做重算（难度、谱面元数据、旧分数迁移），避免阻塞 UI。

这套设计比"一个 SQLite + 手写 SQL"复杂，但换来：**跨线程安全、软删除、内容去重、可迁移**——对长期运营的客户端是合算的。

### 6.3 皮肤

[ISkin.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Skinning/ISkin.cs)：只暴露 4 个查询（组件/纹理/音频/配置），并用 `ISkinSource` 做多来源合并（用户皮肤 → 谱面皮肤 → 默认皮肤 → ruleset 默认）。

- `ISkinTransformer` / `Ruleset.CreateSkinTransformer`：ruleset 可以"改写"任何皮肤，用于把 Legacy skin 映射成新玩法需要的元素（如 `OsuLegacySkinTransformer`）；
- 三套内置皮肤：Legacy（兼容 stable skin.ini / 目录结构）、Argon、Triangles；
- 皮肤编辑器基于 `ISerialisableDrawable`：UI 组件可以序列化进 `.osk`，这意味着这套 Drawable 系统同时充当了**可视化编辑器运行时**。

### 6.4 音频

- 框架层用 BASS（代码注释里直接引用 un4seen 论坛）；
- `MusicController` 统一管理全局曲目/预览音轨，`PreviewTrackManager` 限制并发；
- `SamplePlaybackHelper` / `PoolableSkinnableSample` 对 hitsound 做池化与去抖（`SAMPLE_DEBOUNCE_TIME = 20ms`，`SAMPLE_CONCURRENCY = 6`）；
- 全局轨道音量乘 0.8，给 UI 音效留 headroom（[OsuGameBase.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/OsuGameBase.cs#L371-L374)）。

---

## 7. 在线系统

| 模块 | 技术 |
|---|---|
| REST API | OAuth2（password grant + refresh token），`APIAccess` 755 行，自研请求基类 `APIRequest` |
| 实时观战 | SignalR Hub（`OnlineSpectatorClient`），回放帧流 |
| 多人房间 | SignalR Hub（`OnlineMultiplayerClient`），房间状态机 |
| 元数据 | SignalR Hub（`OnlineMetadataClient`） |
| 连接管理 | `PersistentEndpointClientConnector`：指数退避重连（初始 3s）、与 API 状态联动、连接锁 |
| 多端消息 | MessagePack + Newtonsoft 双协议（`SignalRUnionWorkaroundResolver` 处理多态序列化） |

值得一提的两个工程细节：

1. **dev/prod 端点分离**：`DevelopmentEndpointConfiguration` / `ProductionEndpointConfiguration`，debug 构建自动指向 dev 服务器（[OsuGameBase.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/OsuGameBase.cs#L107-L112)）；
2. **全部在线依赖可被 `DummyAPIAccess` 替换**，所以 4,237 个测试可以在完全离线、无账号的情况下跑——这是他们能维持 45% 测试代码比例的前提。

---

## 8. 构建与发布

- 解决方案筛选文件 `osu.Desktop.slnf` / `osu.Android.slnf` / `osu.iOS.slnf`：CI 只构建目标平台需要的项目。
- CI（[ci.yml](file:///home/dsy/Projects/temp/osu-analysis/osu/.github/workflows/ci.yml)）：
  1. `dotnet build -warnaserror`（代码风格即错误）；
  2. `codefilesanity`（自定义工具，检查文件名/编码/头注释）；
  3. ReSharper InspectCode 全量静态检查，结果上报 GitHub Security；
  4. Windows + Linux × 单线程/多线程 四组测试矩阵，NUnit 输出 trx 并汇总。
- 发布（[deploy.yml](file:///home/dsy/Projects/temp/osu-analysis/osu/.github/workflows/deploy.yml)）：打 tag → 人工审批 → 打包 NuGet（`ppy.osu.Game`、各 ruleset）+ Velopack 安装包；Discord 通知。
- 桌面更新：Velopack（`VelopackUpdateManager`），并保留 **Legacy TCP IPC** 与 stable 客户端通信（`osu://` 协议、难度计算请求）。
- 其他自动化：`update-web-mod-definitions.yml`（同步 web 端 mod 定义）、`diffcalc.yml`（pp/难度回归）。

---

## 9. 工程质量评估

### 9.1 做得好的地方

1. **抽象边界清晰**：`osu.Game` 里几乎没有平台 API 调用；`Ruleset` 的 API 面被显式版本化，破坏性变更写进注释 + wiki。
2. **测试即基础设施**：`TestScene` 是可交互的可视化测试（`VisualTestRunner`），不是"截图断言"；玩家/编辑器/多人各有专用测试基类（`PlayerTestScene`、`EditorTestScene`、`MultiplayerTestScene`）。
3. **时间与确定性被当成一等公民**：帧稳定、回放输入、`RevertResult`、`RevertResult` 后重算，这些是很多同类项目做不到的。
4. **兼容性策略成熟**：Legacy decoder、Legacy skin、Legacy score simulator、Legacy IPC 都独立成目录，新代码不必被旧规则污染。
5. **可观测性**：Sentry、`Logger` 分级、`FrameStatistics`、Benchmarks 项目覆盖解析/难度/Realm 读。

### 9.2 明显的技术债

| 问题 | 证据 | 影响 |
|---|---|---|
| 巨类 | `OsuGame.cs` 1,860 行、`RealmAccess.cs` 1,532 行、`Player.cs` 1,323 行、`SongSelect.cs` 1,305 行 | 修改风险高、review 困难 |
| 可空性半途而废 | 354 个文件仍 `#nullable disable` | 空引用只能靠测试兜底 |
| 静态全局状态 | `Decoder` 静态注册表 + `LegacyBeatmapDecoder.RulesetStore` | 测试隔离、并行加载隐患 |
| 隐式依赖 | 1,424 处 `[Resolved]`，无编译期校验 | 漏注入只能在运行时发现 |
| UI 与逻辑混写 | `Screens/*` 中大量业务逻辑直接写在 Drawable 里 | 难以单测，只能靠 TestScene |
| 平台特判散落 | Android/iOS 的路径、程序集加载、更新器均有 `if` 分支 | 新平台接入成本高 |
| Realm 单库锁 | 所有写入过 `RealmAccess` | 高并发导入/后台重算时是瓶颈 |

### 9.3 我认为最有借鉴价值的 6 个设计

1. **Drawable 树 + 作用域 DI**：UI 即对象图，依赖随树继承，测试可局部替换。
2. **Bindable 作为唯一数据流**：设置、状态、进度全部可观察，减少样板事件代码。
3. **时钟分层**（音频参考时钟 → 游戏时钟 → 帧稳定时钟 → 回放时钟），把"现实世界的不稳定"隔离在一层里。
4. **回放 = 输入源**，而不是录像播放。
5. **Ruleset 插件 + API 版本门禁 + 失败降级**（加载失败只禁用该 ruleset，不影响启动）。
6. **Mod 用能力接口而非枚举**，把"加功能"变成"加类"。

---

## 10. 如果你想自己动手

环境要求：.NET 10 SDK（`global.json` 锁 `10.0.100`）、桌面端还需要 SDL3 原生库（由框架包提供）。

```bash
# 仅构建桌面端与测试（CI 使用的入口）
dotnet build osu.Desktop.slnf -c Debug

# 跑测试（无头）
dotnet test osu.Desktop.slnf -- NUnit.ConsoleOut=0

# 以可视化测试浏览器启动（TestScene 可直接交互）
dotnet run --project osu.Game.Tests
```

建议阅读顺序（按"理解成本/收益"排序）：

1. `Bindable` 与 `[Cached]/[Resolved]` 的用法（随便挑一个 Overlay 看）；
2. [OsuGameBase.load()](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/OsuGameBase.cs#L266-L445)（全局装配图）；
3. [Ruleset.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Rulesets/Ruleset.cs) + [PippidonRuleset.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/Templates/Rulesets/ruleset-example/osu.Game.Rulesets.Pippidon/PippidonRuleset.cs)（最小玩法）；
4. [FrameStabilityContainer.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Rulesets/UI/FrameStabilityContainer.cs) + [FramedReplayInputHandler.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Rulesets/Replays/FramedReplayInputHandler.cs)（时间与确定性）；
5. [ScoreProcessor.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Rulesets/Scoring/ScoreProcessor.cs) + `DifficultyCalculator`（判定与 pp）；
6. [Decoder.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Beatmaps/Formats/Decoder.cs) + `RealmArchiveModelImporter`（内容管线）。

---

## 11. 规则集的能力边界与安全模型

### 11.1 显式扩展点（设计上允许的能力）

`Ruleset` / `DrawableRuleset` 暴露的接口远不止"玩法"，按层次可分 11 组：

| 组 | 扩展点 | 影响范围 |
|---|---|---|
| 身份 | `RulesetInfo`（Name / ShortName / OnlineID） | 在线分数、榜单、API 查询、数据库主键 |
| 谱面格式 | `CreateBeatmapConverter` / `CreateBeatmapProcessor` / `HitObjectParser` | 自己定义 `.osu` 行的语义与整张谱面的转换 |
| 对局呈现 | `CreateDrawableRulesetWith` 返回的 `DrawableRuleset` 控制 Playfield、`Cursor`、`Overlays`、`FrameStableComponents`、输入管理器、回放 handler/recorder、`ResumeOverlay`、`GameplayStartTime`、`RequiresPortraitOrientation` | 几乎整个对局画面与输入 |
| 判定/计分 | `CreateScoreProcessor` / `CreateHealthProcessor` / `GetValidHitResults` / `CreateScoreMultiplierCalculator` | 分数、连击、血条、评级 |
| 难度/pp | `CreateDifficultyCalculator`（Skill 模型）/ `CreatePerformanceCalculator` / `GetAdjustedDisplayDifficulty` / `GetBeatmapAttributesForDisplay` | 星数、pp、选歌界面属性列 |
| Mod | `GetModsFor` / `ConvertFromLegacyMods` | 整个 ruleset 的 mod 池由规则集自己定义 |
| 编辑器 | `CreateHitObjectComposer` / `CreateBeatmapVerifier` / `CreateEditorSetupSections` / `EditorShowScrollSpeed` / `EDITOR_VARIANT` 键位 | 谱面编辑器的工具、校验与设置页 |
| 皮肤 | `CreateSkinTransformer`（可改写任意皮肤查询）/ `CreateResourceStore` | 可以替换所有视觉元素 |
| 展示/检索 | `CreateIcon` / `PlayingVerb` / `CreateRulesetFilterCriteria` / `CreateStatisticsForScore` | 图标、Discord 状态、选歌过滤、结算图表 |
| 配置 | `CreateConfig`（Realm 持久化）/ `CreateSettings` / `GameplayVariants` / `GetDefaultKeyBindings` / `GetVariantForBeatmap` | 每规则集独立设置、键位、多玩法变体（如 mania 4K/7K） |
| 兼容 | `ILegacyRuleset.LegacyID` / `CreateLegacyScoreSimulator` / `CreateConvertibleReplayFrame` | stable 分数与回放迁移、在线 ID 映射 |

也就是说：**规则集可以决定这个模式"长什么样、怎么判定、怎么算分、怎么编辑、怎么显示、有哪些 Mod"**，是产品级的扩展面，而不只是"加一个玩法"。

### 11.2 隐式能力（因为它是同进程的原生代码）

加载方式决定了安全边界（[RulesetStore.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Rulesets/RulesetStore.cs#L28-L150)）：

- 扫描 `osu.Game.Rulesets.*.dll`（启动目录 + `rulesets/` 目录），`Assembly.LoadFrom` 直接载入当前进程；
- 挂 `AppDomain.AssemblyResolve` 解决依赖；
- 没有独立进程、没有 `AssemblyLoadContext` 隔离、没有权限声明。

规则集的 Drawable 位于整棵依赖树中，可以 `[Resolved]` 到：

| 依赖 | 可做的事 |
|---|---|
| `IAPIProvider` | 读取 `AccessToken`（明文属性），以用户身份调用 API |
| `OsuGame`（`[Cached(typeof(OsuGame))]`） | 操作 `ScreenStack`、Overlays、Toolbar，跳转/覆盖任意界面 |
| `RealmAccess` / `ScoreManager` / `BeatmapManager` | 读写本地数据库：删改分数、谱面、皮肤 |
| `Storage` | 读写用户目录任意文件 |
| `AudioManager` / `SkinManager` | 改音频、换皮肤、拦截资源 |
| `Scheduler` / `Clock` | 干扰时间推进与帧稳定逻辑 |

因此，"作弊/深度修改"不是漏洞，而是**必然结果**：一个恶意 DLL 可以静默自动判定、隐藏输入、伪造 HUD、修改分数库、窃取 token、联网外传、写入开机自启。其权限 ≈ 直接运行一个 exe。

### 11.3 现有机制盘点：哪些是"风控"，哪些只是"质量校验"

| 机制 | 位置 | 实际性质 |
|---|---|---|
| 只加载 `osu.Game.Rulesets.*.dll` | `RulesetStore.loadUserRulesets` | 命名约定，绕过成本极低 |
| `RulesetAPIVersionSupported` 门禁 | [RealmRulesetStore.cs#L90-L94](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Rulesets/RealmRulesetStore.cs#L90-L94) | 兼容性检查，防止旧插件崩溃 |
| OnlineID / ShortName 唯一性、主动实例化探测 | [RealmRulesetStore.cs#L72-L141](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Rulesets/RealmRulesetStore.cs#L72-L141) | 一致性校验；失败仅 `Available=false` |
| 非 legacy 规则集不请求在线分数 token | [SoloPlayer.cs#L37-L54](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Screens/Play/SoloPlayer.cs#L37-L54)、`RoomSubmittingPlayer` | **功能闸门**，防止自定义模式污染榜单，不是反作弊 |
| 提交 token 绑定 `beatmap_hash` + `ruleset_id` + `version_hash` | [CreateSoloScoreRequest.cs](file:///home/dsy/Projects/temp/osu-analysis/osu/osu.Game/Online/Solo/CreateSoloScoreRequest.cs#L26-L36) | 服务端校验的抓手 |
| 服务端只承认 ruleset id 0–3、重算 pp | 本仓库外（osu-web） | 真正的防线 |

**不存在的机制**（已用代码搜索确认）：

- 程序集签名 / 哈希白名单 / 公钥校验（无 Authenticode、X509、StrongName）；
- 客户端规则集黑名单或白名单（`blacklist`/`whitelist` 无匹配）；
- 权限沙箱、能力声明、独立进程隔离（.NET Core 已移除 CAS，进程内无法真正限制）；
- 游戏内规则集商店或安装入口——客户端没有下载/安装规则集的代码路径，只能手动放 DLL；
- "安全模式"启动参数。

### 11.4 结论

1. **能力上**：规则集是"玩法 + 编辑器 + 皮肤 + Mod + 计分 + 展示"的完整插件，产品扩展面很大。
2. **安全上**：它是**完全可信的原生代码**，没有任何隔离。对本地作弊与深度改装，客户端防线为零；这与"客户端开源、可自行编译"是一致的定位。
3. **在线公平性**：靠 `IsLegacyRuleset()`（OnlineID 0–3）闸门 + 服务端 token/重算，而不是靠规则集的可信度。
4. 若要做同类系统又要控风险，可行的顺序是：**签名 + 商店审核 + 权限清单 + 服务端权威校验**；`AssemblyLoadContext` 只能解决依赖冲突，不能提供安全隔离。

---

## 附录：本次统计命令

```bash
# 克隆（浅）
git clone --depth 1 --single-branch https://github.com/ppy/osu.git

# 代码规模
find . -name '*.cs' -not -path './.git/*' | wc -l
find . -name '*.cs' -not -path './.git/*' -exec cat {} + | wc -l

# 架构指标
grep -rn '^\s*\[Cached' --include='*.cs' osu.Game | wc -l     # 181
grep -rn '\[Resolved' --include='*.cs' osu.Game | wc -l       # 1424
grep -rn '#nullable disable' --include='*.cs' osu.Game | wc -l # 354
grep -rn '\[Test\]' --include='*.cs' . | wc -l                # 4237
```
