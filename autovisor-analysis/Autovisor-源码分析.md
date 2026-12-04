# Autovisor 源码分析

> 仓库：https://github.com/CXRunfree/Autovisor
> 本地克隆：`/home/dsy/Projects/temp/autovisor-analysis/repo`（含完整 git 历史）
> 分析版本：`3.18.4`（最后提交 2026-09-24，作者 CXRunfree）
> 分析方式：全量阅读源码 + 运行单元测试（未连接真实智慧树账号）

---

## 1. 一句话结论

这是一个**面向智慧树（zhihuishu.com）网课页面的浏览器自动化刷课工具**：用 Playwright 驱动真实 Chrome/Edge，配合 Cookie 复用、多后台轮询任务、四种课程页 DOM 适配、进度回退补报、OpenCV 滑块识别，把"登录 → 选课 → 逐课时播放 → 确认进度 → 下一课"做成无人值守流程。工程化程度在同类脚本中偏高（1.2k star、102 个单测、打包脚本、自动更新、macOS 一键部署），但本质上仍是对**易变的第三方网页结构**做硬编码适配，脆弱性和合规风险是它的固有属性。

---

## 2. 项目基本信息

| 项目 | 数据（2026-11 查询） |
|---|---|
| Stars / Forks | 1,221 / 113 |
| Open Issues | 80（大量是"新版课程页不支持"类反馈） |
| License | MIT |
| 创建时间 | 2023-12-09 |
| 提交数 | 198（133 次来自作者，其余为外部 PR） |
| 语言 / 规模 | Python，应用代码约 3.7k 行 + 测试约 1.4k 行 |
| 运行环境 | Windows 10+（发行版 exe）/ macOS 11+（源码 + uv）/ Python 3.10–3.13 |
| 核心依赖 | Playwright、requests、Pillow；opencv/numpy 仅用于滑块（可选）、pygetwindow 仅 Windows、sv-ttk 仅 GUI |

README 声明"仅供学习计算机原理，24h 内删除"。现实中这类工具**大概率违反智慧树用户协议**，存在账号风控、成绩作废等风险，分析归分析，不建议实际使用。

---

## 3. 目录与模块地图

```
Autovisor.py          CLI 入口：参数、配置、浏览器启动、登录、主课程循环
GUI.py                可选 Tkinter 图形界面（写 config.ini 后 os.system 调主程序）
build.py              PyInstaller 打包（onedir，排除 cv2/numpy，运行时再下载）
run_macos.sh          macOS 一键部署（装 uv → uv sync → 按需装 Chromium → 缓存指纹启动）
modules/
  configs.py          config.ini 解析、URL 提取、倍速/时长限值
  browser.py          浏览器会话抽象（launch / CDP attach），目前主要被诊断命令使用
  login.py            登录页判定、自动填表、协议勾选、等待离开登录域
  utils.py            Cookie 读写（原子写+0600）、窗口显隐、页面清理、视频属性读取
  tasks.py            4 个常驻后台任务：静音倍速、续播、弹题、安全验证
  lesson_navigation.py 四种课程目录的选择器定义、识别、课时进度解析、激活判定
  course_runner.py    单门课程的课时循环与结果状态机
  course_playback.py  learn_lesson / review_lesson：核心学习进度控制
  video_state.py      纯函数：时长合法性、是否播完、进度换算
  fusion_adapter.py   融合共享课补丁：展开折叠目录、AI 随堂练习自动提交、恢复播放
  slider.py           OpenCV 模板匹配 + 拟人轨迹过滑块
  installer.py        运行时下载 numpy/opencv wheel 到 packages/ 并改 sys.path
  updater.py          查 GitHub Release，比较版本，打印下载页
  logger.py           单例日志器：分级日志 + 事件行 + 运行上下文 + 节流
  progress.py         终端进度条
  diagnostics.py      --check-browser / --check-course 诊断命令
resources/            stealth.min.js（反自动化检测脚本）、图标、赞赏码
packages/             运行时依赖目录（仓库里还残留两个未被引用的 DLL）
tests/                13 个测试文件，102 个用例（unittest）
```

---

## 4. 启动与运行主线

入口 [Autovisor.py](file:///home/dsy/Projects/temp/autovisor-analysis/repo/Autovisor.py#L381-L472)，主流程在 [main()](file:///home/dsy/Projects/temp/autovisor-analysis/repo/Autovisor.py#L235-L357)：

```
cli()
 ├─ print_banner / Logger 初始化
 ├─ updater.check_for_update()        查 GitHub 最新 Release（失败不影响运行）
 ├─ installer.validate_python_version()
 ├─ Config(config.ini, data/mirrors.json)
 ├─ --import-cookies / --check-browser / --check-course 分支
 └─ main(config)
      ├─ [enableAutoCaptcha] installer.start()   Windows 下载 numpy/opencv
      ├─ load_cookies(data/cookies.json)
      ├─ init_page()  → chromium.launch(channel=edge/chrome)，注入 stealth.js
      ├─ ensure_login() → Cookie 校验 / 自动填表 / 滑块任务 / 等待离开登录域
      ├─ 起 4 个后台任务
      │    wait_for_verify   检测易盾验证码，暂停等待人工完成
      │    video_optimize    每 2s 强制静音、设置倍速、同步 UI 标签
      │    skip_questions    处理课中弹题/新版弹题/AI 随堂练习
      │    play_video        检测暂停→续播；有遮罩→暂停；切换课时时暂停
      ├─ [enableHideWindow] 把浏览器窗口 hide()（Windows）
      └─ for 每门课程:
           goto(URL) → 若跳登录页则重登
           detect_catalog_after_verification()  识别 4 种目录之一
           optimize_page()  关"学前必读"、旧版学习时长弹窗、AI 助手浮层
           run_course()     → 逐课时学习
```

`run_course()` [course_runner.py#L50-L170](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/course_runner.py#L50-L170) 的关键策略：

1. 先筛出**未完成**课时（`get_filtered_class`），有就"学习模式"，全完成则"复习模式"（从头重播刷习惯分）。
2. 逐课时：点击 → 等待 `active` 类名/内部激活节点 → 等 `<video>` 挂载 → 交给 `learn_lesson`。
3. 结果三态：`COMPLETED` / `TIME_LIMIT`（达到 `limitMaxTime`，进入下一门课）/ `FAILED`（**任意一课失败即整体中止**）。

---

## 5. 核心技术拆解

### 5.1 浏览器与反检测

- 启动参数 `--start-maximized --window-size=... --window-position=0,0`，且 `viewport=None`，避免 Playwright 默认视口覆盖最大化窗口（[Autovisor.py#L122-L141](file:///home/dsy/Projects/temp/autovisor-analysis/repo/Autovisor.py#L122-L141)）。
- 注入 `resources/stealth.min.js`（来自 puppeteer-extra 的 `extract-stealth-evasions`，文件生成于 **2020 年**），抹掉 `navigator.webdriver` 等特征。
- 默认超时被设为 **24 小时**，这是"无人值守"取向，但也意味着任何意外等待都可能长期挂起；后续用显式的短超时兜底（如 `OPTIONAL_POPUP_TIMEOUT_MS=20s`、课时点击 10s）。
- Windows 下通过 pygetwindow 改 `document.title` 找到窗口再 `hide()/show()`，实现后台刷课与验证码时自动弹回。

### 5.2 登录与凭证

- 登录成功判定不解析页面，而是**看 hostname 是否离开** `passport/login.zhihuishu.com`（[login.py#L12-L29](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/login.py#L12-L29)），简单可靠。
- Cookie 持久化做了几件正确的事：写临时文件再 `os.replace` 原子替换、POSIX 下 `0600`、内容签名去重（[utils.py#L43-L63](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/utils.py#L43-L63)、[Autovisor.py#L68-L101](file:///home/dsy/Projects/temp/autovisor-analysis/repo/Autovisor.py#L68-L101)）。
- `--import-cookies` 会过滤非 `zhihuishu.com` 域、过期项和仿冒域（`evilzhihuishu.com`），防误导入。

### 5.3 并发模型

"1 条主课程链 + 4 条常驻轮询任务"，用 `asyncio.Event` 协调（`playback_enabled` 控制切课时暂停）。`task_monitor` 每秒检查任务是否异常退出，异常只记日志不重启。设计简单直接，没有引入额外框架；缺点是任务之间隐含耦合（如 `skip_questions` 自己处理弹窗，而 `learn_lesson` 也在轮询弹窗），职责有重叠。

### 5.4 课程目录适配

在 [lesson_navigation.py#L21-L72](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/lesson_navigation.py#L21-L72) 定义了四套 `CatalogSelectors`：

| 类型 | 典型页面 | 课时节点 | 激活标识 | 完成标识 | 进度 |
|---|---|---|---|---|---|
| `wisdom` | 智慧共享课（studywisdomh5 等） | `.child-info.hasvideo` | `.current` | `.child-check` | `[role=progressbar] aria-valuenow` |
| `fusion` | 融合共享课（fusioncourseh5） | `.chapter-item` | 内部 `.chapter-content-second.current` | `.finish-icon` | `.el-progress aria-valuenow` |
| `hike` | hike.zhihuishu.com | `.file-item` | `.active` | `.icon-finish` | `.rate` 文本 |
| `legacy` | 旧版（studyvideoh5） | `.clearfix.video` | `.current_play` | `.time_icofinish` | `.progress-num` 文本 |

按 URL 域名决定候选顺序，再按节点是否存在逐个试探（[detect_catalog](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/lesson_navigation.py#L91-L116)）。`progress` 字段是精华：能读到**平台真实记录的中间百分比**，而不只是 0/100，这直接支撑了 5.5 的进度补报逻辑。

### 5.5 学习进度状态机（项目最有价值的部分）

`learn_lesson`（[course_playback.py#L67-L302](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/course_playback.py#L67-L302)）不是"播完就算"，而是围绕**平台回传进度**做闭环：

1. **等元数据**：30s 内等 `video.duration > 0`；期间遇到验证码/弹题的耗时不计入超时。
2. **读三路状态**：平台百分比（目录进度）、播放器 `currentTime`、`duration`。
3. **进度对齐**：若播放器比平台进度快 15s 以上，直接把 `currentTime` 拉回 `duration × 平台百分比`，让平台"重新采到"这段时间。
4. **播完但未 100%**：等 3s 后复查；仍不足则回退到对应时间点重播，最多重试 2 次，避免无限刷。
5. **停滞检测**：平台进度和播放器时间连续 120s 都不动 → 判定卡死，返回失败（宁可中止，也不空转）。
6. **复习模式**：`review_lesson` 直接把进度归零重播，按真实耗时累计，用于"习惯分"。

这套"读数—对齐—补报—限次"的状态机，比大多数同类脚本的"每 5 秒点一下播放"要稳健得多，也是它敢做无人值守的底气。

### 5.6 弹题 / 弹窗 / 安全验证

- `has_visible_element` 用一段 JS 综合判断 `display/visibility/opacity/几何尺寸/是否在视口内`，比 `is_visible()` 更抗"隐藏但占位"的节点 —— 这是为修复"已读的学前必读弹窗是隐藏节点导致卡死"的具体补丁（[tasks.py#L26-L62](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/tasks.py#L26-L62)）。
- 弹题处理分三条路：新版 `studywisdomh5` 只能人工；`hike` 直接放弃；旧版点第一个/前两个选项后关闭对话框（盲答）。
- 验证码检测覆盖易盾 `.yidun_popup`、`tcaptcha` 等，"检测到 → 暂停 → 提示人工 → 隐藏窗口时自动前置"。

### 5.7 滑块验证（OpenCV）

[slider.py](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/slider.py#L49-L140) 流程：下载背景图和拼图块 → 背景灰度+去噪+OTSU+Canny，拼图块反色+Canny → `cv2.matchTemplate(TM_CCOEFF_NORMED)` 取最佳位置 → **换算原图像素到 CSS 显示坐标** → 生成 30 段随机递增轨迹拖动 → 最多重试 3 次。其中 `offset=36px` 是针对当前组件几何布局校准的经验值，注释里写清了"组件改版需重新校准"。

### 5.8 依赖自举

发行版不打包 numpy/opencv（体积大、杀软敏感），而是首次运行时从镜像下载 wheel 解压到 `packages/`，再 `sys.path.insert` + Windows `os.add_dll_directory`（[installer.py#L199-L346](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/installer.py#L199-L346)）。还针对 Python 3.13 单独钉了 numpy 2.x / opencv 4.10.0.84 的 ABI 组合，并用 `pip/24.3.1` UA 绕过镜像对浏览器 UA 的 403——这些是很实操的坑。

### 5.9 日志

自定义单例 Logger（[logger.py](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/logger.py#L12-L198)）提供：自动记录调用位置（`模块.函数:行号`）、`event()` 结构化事件、`context()` 运行上下文（异常日志自动附带"当前课程/课时"）、`debug_throttled()` 轮询日志折叠。这套设计对排障非常友好，是同类项目里少见的。

### 5.10 发布与跨平台

- `build.py`：PyInstaller onedir + `--contents-directory=internal`，拷贝资源/配置模板，手动补 `python3.dll`（abi3 扩展需要），并校验构建解释器版本。
- `run_macos.sh`：自动装 uv、按配置是否启用滑块决定 `--extra captcha`、按 driver 决定是否 `playwright install chromium`，用 pyproject/lock/config 的哈希做"环境指纹"，环境不变就直接启动。
- CI 只有一个 macOS smoke workflow：跑单测 + 部署脚本幂等性验证；Windows 发布流程未入库。

---

## 6. 工程质量评估

**实测**：建 venv 安装 `playwright/httpx/pillow/requests` 后运行 `python -m unittest discover -s tests`，结果 `Ran 102 tests, OK (skipped=2)`。未装 Playwright 时会有 8 个导入错误，说明测试对运行环境有硬依赖，没有做 skip 兜底。

| 维度 | 评价 |
|---|---|
| 架构 | 分层清晰（入口/导航/播放/任务/工具），模块职责基本单一；但浏览器启动存在两套实现 |
| 可测试性 | 好。纯函数抽到 `video_state.py`，选择器/进度解析/配置/Cookie/更新检查都有单测 |
| 健壮性 | 中上。大量超时、停滞检测、限次重试；但任一课失败即整轮中止 |
| 可观测性 | 强。事件日志 + 上下文 + 节流，异常带堆栈与运行状态 |
| 安全 | 中。Cookie 0600/原子写/CDP 限 loopback 是好实践；但 TLS 降级、wheel 无哈希校验是短板 |
| 可维护性 | 中。选择器硬编码、常量魔法值多；对页面改版天然脆弱 |
| 文档 | 好。README 有功能、配置、FAQ、已知问题；代码注释解释"为什么"而非"做什么" |

主观评分（10 分制）：**架构 8 / 健壮性 7 / 安全 6 / 测试 8 / 可移植性 6 / 可维护性 6**。

---

## 7. 发现的问题与风险

### 高危 / 功能性

1. **`stealth.min.js` 路径写错，诊断模式反检测失效**
   [browser.py#L164](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/browser.py#L164) 用的是 `logger.runtime_root / "res" / "stealth.min.js"`，而仓库与打包产物里目录都叫 `resources/`。结果是 `--check-browser`、`--check-course` 以及 CDP 连接模式**静默不注入** stealth 脚本（`is_file()` 为假，不报错）。主流程 [Autovisor.py#L150](file:///home/dsy/Projects/temp/autovisor-analysis/repo/Autovisor.py#L150) 路径正确，所以问题只在诊断/附加模式暴露。

2. **`attachExistingChrome` 在主流程里是"死配置"**
   `config.attach_existing_chrome` / `cdpUrl` 只在 [diagnostics.py](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/diagnostics.py#L19-L40) 的 `create_browser_session` 中生效；`main()` 仍走 [init_page](file:///home/dsy/Projects/temp/autovisor-analysis/repo/Autovisor.py#L111-L156) 自己 launch 新浏览器。用户按 `config.macos.ini.example` 打开该开关刷课不会生效，也不会收到提示。

3. **任一时课失败即中止整轮课程**
   [course_runner.py#L145-L156](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/course_runner.py#L145-L156)：一个课时"未确认完成"就 `return FAILED`，外层直接 `break` 并退出所有课程。设计上是为了避免错误累积，但用户夜间挂机时，一集失败=整晚白跑，体验差。

### 中危 / 安全

4. **更新检查在证书错误时关闭 TLS 校验**
   [updater.py#L96-L106](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/updater.py#L96-L106)：`SSLError` 后用 `verify=False` 重试。虽然只取版本号和页面链接、且下载链接限定 GitHub 官方域名，但仍然给了中间人篡改"最新版本/下载页"的机会，属于用可用性换安全的折中，应改为提示用户或使用固定证书。

5. **wheel 下载无哈希/签名校验**
   [installer.py#L199-L248](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/installer.py#L199-L248)：从可配置镜像（`data/mirrors.json`）下载任意匹配 wheel 后解压并 `import`，镜像被劫持即可在用户机器上执行任意代码。至少应校验 pypi 的 sha256 或做包名白名单/签名验证。

6. **异步代码中调用同步 HTTP，且部分请求无超时**
   [slider.py#L24](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/slider.py#L24) 的 `requests.get(url)` 与 [installer.py#L205](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/installer.py#L205)、[L226](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/installer.py#L226) 均为同步阻塞调用。滑块图片下载没有 timeout，网络抽风会卡住整个事件循环（此时其他 4 个轮询任务也停摆）。镜像探测那处有 5s 超时，说明作者知道这个坑，但没推广到全部调用。

### 低危 / 代码质量

7. **两套浏览器启动实现**：`Autovisor.init_page` 与 `modules/browser.py` 的 launch/CDP 逻辑重复，参数（窗口尺寸、viewport、stealth 路径）已经不一致，是长期维护隐患。
8. **死代码/死状态**：`event_loop_verify`、`event_loop_answer` 只被 set/clear，没有任何 `await`；`httpx` 在 `pyproject.toml` 中声明但全仓库未使用；`packages/libiconv.dll`、`libzbar-64.dll` 已提交但无任何代码引用（疑似早期扫码/OCR 方案残留）。
9. **GUI 与主程序脱节**：`GUI.py` 用 `os.system('python Autovisor.py')` 启动，依赖系统 PATH 里的 python（打包 exe 场景多半不可用）；要求 `config.ini` 已存在且五个 section 齐全，否则 `config.set` 抛 `NoSectionError`；选项名大小写与示例文件不一致（configparser 会归一化，暂时能用）。
10. **配置热读取开销**：`limitMaxTime` 是 property，每次访问都重读整份 ini（[configs.py#L119-L122](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/configs.py#L119-L122)），而 `learn_lesson` 每 0.5s 轮询一次都会读——整门课下来是数千次磁盘 I/O。意图是"运行中改配置即时生效"，实现可以更轻（mtime 缓存）。
11. **魔法常量**：滑块 `offset=36`、非 Windows 固定 `1920×1080`、`15s` 进度对齐阈值、`120s` 停滞阈值、`1.0s` 播完容差等，均无集中配置；页面/分辨率变化时需要改代码。
12. **盲答弹题**：[tasks.py#L250-L262](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/tasks.py#L250-L262) 对每个题点选前两个选项，不看题干与选项含义。对"必须答对"的测验无效，只解决"弹窗挡住播放"。
13. **日志文件序号用目录条目数**：[logger.py#L29](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/logger.py#L29) `len(os.listdir(log_dir)) + 1`，若用户删过日志，新文件可能覆盖已有 `LogN.txt`。
14. **`page.set_default_timeout(10000)` 具有全局副作用**：[course_runner.py#L116](file:///home/dsy/Projects/temp/autovisor-analysis/repo/modules/course_runner.py#L116) 在首课后把默认超时从 24h 改成 10s，并延续到后续课程；后续代码若依赖默认超时会意外变短。当前调用点都显式传了 timeout，属于"刚好没出事"。
15. **`main()` 的兜底异常处理过于笼统**：目录识别超时等可恢复问题也会走到"程序运行时出现未处理异常"并退出，缺少重试/降级（[Autovisor.py#L442-L463](file:///home/dsy/Projects/temp/autovisor-analysis/repo/Autovisor.py#L442-L463)）。

### 外部风险（非代码缺陷）

- **页面结构强耦合**：80 个 open issue 里绝大多数是"新版 AI 课程/新版共享课不支持""不会自动跳下一集"。这类项目注定要与平台改版赛跑，`selectors` 一改就要发版。
- **平台风控**：长时间挂机会弹人机验证；程序暂停等待人工，这在无人值守场景下等于"卡住"。
- **非视频课时**（PPT/PDF）不处理，会卡住当前流程。

---

## 8. 值得借鉴的工程实践

1. **以平台真实进度为准的闭环控制**，而不是"播放器播完就切下一课"，并用"回退重播 + 限次"处理上报延迟。
2. **不可见的可选元素一律短超时 + 节流日志**，把"等待"分为"必须出现"和"可能不出现"两类。
3. **原子写 + 权限收紧的凭证持久化**（临时文件 → `os.replace` → `0600`）。
4. **结构化事件日志 + 运行上下文**，异常自动带上"当前课程/课时/序号"。
5. **环境指纹**（pyproject/lock/config 哈希）决定是否重新部署，避免每次启动都 `uv sync`。
6. **运行时自举依赖**，把体积大/杀软敏感的可选依赖（numpy/opencv）移出安装包，并按 Python 版本钉 ABI 兼容版本。
7. **纯函数下沉 + 单元测试**：`video_state.py` 这种"时长/百分比/结尾判断"逻辑独立成模块，测试不依赖浏览器。
8. **安全边界意识**：CDP 只允许 loopback、更新页链接校验官方域名、Cookie 导入过滤仿冒域。

---

## 9. 如果要继续研究 / 二次开发

- **想学浏览器自动化**：重点读 `course_playback.py` 的轮询与对齐逻辑、`lesson_navigation.py` 的选择器抽象，以及 `tests/` 如何用 fake page/locator 做单测。
- **想改造为通用网课框架**：第一步是把 `CatalogSelectors` 抽成配置/插件（YAML + 适配器注册），第二步把 `Autovisor.init_page` 与 `modules/browser.py` 合并成单一 `BrowserFactory`，第三步把 4 个后台任务改为基于事件的调度器（避免职责重叠）。
- **想提高稳定性**：给 `requests` 全部加 timeout 并迁到异步（或 `asyncio.to_thread`）；课时失败改为"跳过并记录，最后汇总"，而不是整轮中止；对 `--check-course` 产物目录做清理。
- **想提高安全性**：wheel 校验哈希、更新检查不降级 TLS、Windows 上给 `cookies.json` 设置 ACL。

---

## 10. 附：本次分析做了什么

1. `git clone` 并 `git fetch --unshallow` 获取 198 条完整历史、9 位贡献者、5 个 tag。
2. 通读全部应用源码（约 3.7k 行）与关键测试（13 个文件）。
3. 创建 `.venv` 安装 Playwright 等依赖后运行单元测试：**102 passed, 2 skipped**。
4. 通过 GitHub API 获取仓库元数据与高频 open issue，用于判断项目活跃度与主要痛点。
5. 结论均为静态阅读 + 单测验证，**未连接智慧树账号做端到端实测**；因此涉及页面行为的判断（如"进度回退补报是否有效"）只代表代码意图，未经线上验证。

---

*分析日期：2026-11-18*
