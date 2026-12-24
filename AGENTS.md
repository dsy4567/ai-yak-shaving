## 这是什么

一个临时的项目，用于干各种杂活

> **版本说明**：全量版本位于 `dsy@dsy-pc`。如果你（agent）发现文档引用了不存在的文件、目录或脚本，说明当前拿到的是筛选后公开版本，属正常现象，不代表记录有误。若因为筛选导致某条工具链（脚本、依赖、二进制、配套仓库）缺失，可考虑按文档自行安装或重建，而不是判定记录有误。

## 公开仓库

本项目按 `upload-whitelist/` 的规则筛出可公开内容，发布在 https://github.com/dsy4567/ai-yak-shaving 。公开版本只包含分析报告、操作笔记与可复现脚本；个人数据、设备备份、第三方副本、原始 dump 与音视频素材不在其中，所以本机看到的目录不一定都出现在公开仓库。

## 分类存储

工作开始时，复用已有相关文件夹，或用一个单词/短语总结工作主题，并以此为名创建一个文件夹。

## 临时文件

对于可能有后续研究价值的文件，应该存储在本项目对应子文件夹下（而不是 `/tmp` 之类的地方）。

## 信息整理

任何略有深度的对话（符合的情形包括但不限于：需要做一定程度的研究/读取一定量代码文件），都应该在每次对话完后整理，以Markdown落盘到本项目对应子文件夹下。
 - 例外：分析内存占用、改配置、配简单环境等 之类的一次性任务，除非有重大发现，否则无需落盘
 - 敏感信息：确需落盘的真实值（学校名、设备型号、MAC/BSSID、内网 IP、账号@主机等）不要直接写进正文，统一写成 `{{UPPER_SNAKE}}` 占位符；在所在目录的 `敏感信息.private.md` 里按「占位符 | 真实值 | 发布值」三列登记。文件名含 `.private.` 的一律不发布，发布时由 `upload-whitelist/sync.py` 自动替换并扫描拦截。

## Git 提交

用户主动确认任务完成，且内容可公开后，按 `upload-whitelist/` 的流程进行提交。
 - 提交流程：用户确认任务完成后，先跑 `sync.py` 对账，有阻断就停下；需要发布时加 `--apply` 写入，再按目录/主题拆成独立提交；提交前给出信息草稿，提交后询问是否推送（默认不 push）
 - 格式：`<type>(<scope>): <摘要>`，空一行后写正文；示例 `feat(upload-whitelist): 新增镜像同步脚本与隐私门禁`
 - `type` 只用：`feat` 新功能/脚本、`fix` 修错、`docs` 文档/报告、`data` 数据整理、`chore` 同步/配置/清理、`refactor` 重构
 - 摘要 ≤ 50 字，写「做了什么」，不用「更新 / 修改 / 优化」这类空词；`scope` 用目录名
 - 正文写「为什么」和「影响面」：改了哪些目录、行为如何变化；纯同步提交写清「N 新增 / N 修改 / N 删除」并点出关键目录
 - 一个提交只做一件事，不混入无关改动
 - 提交信息里禁止出现真实敏感值（占位符键名可以）
 - 发布类提交前先跑 `python3 upload-whitelist/sync.py`，有阻断就不提交

## 外包任务

当任务需要你读取/home/dsy/Projects/dsh-outsource目录下的文件，且任务说明有明确外包特征，且没有额外明确的~/Projects/temp相关落盘要求，则不需要在 ~/Projects/temp 目录下落盘。

## 可用工具

 - `tools/chrome-devtools-mcp`：Google 官方的 MCP 服务器 / CLI，让 AI 通过 Chrome DevTools 协议操控真实 Chrome，完成页面自动化、网络与控制台调试、截图和性能分析。
 - `~/pyvenv`：Python 虚拟环境，解释器路径 `~/pyvenv/bin/python`，可直接使用
 - `/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api/public/docs/home.md`：网易云音乐 API Enhanced 的完整接口文档（本地 markdown，含接口说明、参数与示例），抓取网易云歌词 / 评论 / 歌曲信息前先查这里（可通过编程形式调用，这是个node库）
 - **3000 端口（网易云 API 服务）调用约束**：该接口无需cookie即可获取登录态（如遇技术问题，详见 ~/rpi-tools/NeteaseCloudMusicApi-hook/serveApi.example.js），**非必要不使用**。优先直接 `require` 该 Node.js 库在进程内调用，而不是请求本机 3000 端口的 HTTP 服务。若确需使用登录态，必须在**调接口前**向用户二次确认（说明用途与将读取的账号数据），用户明确同意后方可调用。

## 软件安装

 - 不允许安装重量级工具（IDE、大型框架/运行时、CUDA 等）
 - 轻量工具（pip 包、cli、单文件二进制等）允许随时安装，无需事先询问

## 用户画像

 - 在校大学生
 - 具备一定计算机基础、web开发经验
 - 对其他领域底层知识了解较少。

> 如果任务有详细了解用户画像的要求，可选择读取本项目内其他文件夹，特别是：职业生涯规划书/ai工具聊天记录。

## 项目总览

> **维护要求（必须遵守）**：本表是顶层目录索引，只写「这个目录是干什么的」；具体文件、脚本、结论细节用 `ls`/`grep` 查，不入表。新增/删除/重命名顶层目录，或目录用途发生实质变化时，必须同步更新本表。

### 硬件 / 网络折腾

| 目录 | 内容 |
| --- | --- |
| `随身Wi-Fi/` | 随身 4G 路由器（mifi）接口逆向与模块/短信探测 |
| `usb-4g-modem/` | 合宙 Air780EX USB 4G 模块 AT 指令探测 |
| `android-hotspot/` | 华为手机 adb 飞行模式/热点开关脚本 |
| `iptv/` | IP108H 机顶盒调试（含外接无线网卡驱动排查） |
| `ntp-clock/` | 对时精度实测与 NTP 方案（抢票场景） |
| `ustc-speedtest/` | 无头 Chrome + CDP 跑测速 |
| `MiMouse/` | 咪鼠语音鼠标功能键在 Linux/Wayland 下失效排查 |
| `pc-power-diagnosis/` | 本机（Dell Vostro 270s）非正常断电事件诊断 |
| `bluetooth-dongle/` | USB 蓝牙棒（山寨 CSR8510 克隆）连接不稳定排障；DKMS 补丁驱动与 bredr 模式 |

### 逆向 / 安全分析

| 目录 | 内容 |
| --- | --- |
| `bios-upgrade-ub/` | Dell Vostro 270s BIOS 固件静态解析与安全评估 |
| `gjfzzx-fake/` | 伪造版「国家反诈中心」APK 静态分析 |
| `bu-dao-le-pao/` | 「步道乐跑」APK 分析与作弊可行性；Waydroid 运行实测 |
| `machinarium-static-analysis/` | 游侠网《机械迷城》启动器静态分析 |
| `swf-analysis/` | 某 SWF 游戏逆向 |
| `osu-analysis/` | osu!lazer 客户端架构技术分析 |
| `osu-update/` | osu!lazer 与规则集免交互更新 |
| `osu-anticheat/` | osu! 官方客户端反作弊与服务端校验分析 |
| `autovisor-analysis/` | 智慧树刷课工具 Autovisor 源码分析 |
| `pwn-ret2win/` | ret2win 栈溢出练习 |
| `self-taught-code-review/` | 本人 2020–2025 自学项目与代码能力复盘 |
| `github-profile-analysis/` | GitHub 账号画像分析 |
| `zyzh-apk-analysis/` | 「中语智汇」App 静态分析（含脱壳尝试） |
| `zyzh-web-analysis/` | 「中语智汇」Web 竞赛作答页前端分析、反作弊机制拆解 |
| `timing-analyzer-analysis/` | osu! BPM 工具 TimingAnlyz 逆向 |
| `seewo-manager-analysis/` | 希沃管家 Windows 版静态分析（设备管控、硬件通信、反篡改、HTTPS 拦截与供应链）、HugoAura 脱控工具与手段评估 |
| `vciyuan-analysis/` | 「V次元」（洛天依社区 `bbs.lty.fan`）抓包分析：接口面、内容模型与创作工程、推荐曝光回执、DPoP 鉴权；官方 APK 静态分析（native 签名与反调试、接口差集、SDK 与隐私） |
| `web-prank-scripts/` | 网页恶搞书签脚本（`happy.js` 全页旋转特效）的远程加载机制、行为时间线与供应链风险分析；`local/` 为去第三方的自托管复刻与本地测试页 |
| `android-root-vulns/` | 2025-09～2026-12 安卓可提权/root 的公开漏洞调研：GhostLock 内核 UAF、IonStack 远程链、Wacom/Infinity Core 等设备与内核漏洞及免解锁临时 root 工具生态 |

### 个人数据 / 规划

| 目录 | 内容 |
| --- | --- |
| `deepseek-data-analysis/` | DeepSeek 历史会话导出的画像与兴趣演化分析 |
| `career-planning/` | 职业生涯规划大作业素材与成稿 |
| `class-schedule/` | 教务课表接口调研 + ICS 导入导出 |
| `travel-analysis/` | 两地行程的账单/导航记录分析与预算估算 |
| `game-play-analysis/` | 游戏游玩情况分析（崩铁登录记录、作息与内容消耗节奏） |
| `军事理论课作业/` | 大学军事理论课作业（国家安全形势与强军思想） |

### 工具 / 自动化

| 目录 | 内容 |
| --- | --- |
| `photo-compress/` | 手机照片 adb 拉取 → 压缩 → 回传 |
| `rime-sync/` | Rime 输入法跨设备数据同步 |
| `dev-sidecar-updater/` | dev-sidecar deb 重打包自更新 |
| `waydroid/` | Debian 13 + Wayland 下 Waydroid 安装、调优与机型伪装 |
| `android-as-webcam/` | 手机充当电脑摄像头/麦克风 |
| `dp-tutorial/` | 动态规划交互式讲解网页（单文件 HTML，可单步动画） |
| `upload-whitelist/` | 公开上传白名单：规则表、生成器与交互勾选页 |

### 系统 / 磁盘加密

| 目录 | 内容 |
| --- | --- |
| `home-luks-auto-unlock/` | `/home` 独立 LUKS2 + U 盘密钥自动解锁分析与 VM 复现 |

### 内容整理 / 归档

| 目录 | 内容 |
| --- | --- |
| `doc-repair/` | 下载断流导致的 docx/pdf 损坏诊断与重建（ZIP/PDF 残缺文件修复手法） |
| `cpp-contest-material/` | 大学生程序设计大赛纸质参考资料（速查卡、模板手册、策略与坑点清单，A4 可打印） |
| `wang-xuan-zhuan/` | 王选（汉字激光照排）资料汇编与读后感 |
| `trae-share-archive/` | Trae 会话分享页（share.traecontent.cn）正文抓取与 Markdown 归档 |
| `news/` | 科技新闻与动态追踪笔记 |
| `ai_image/` | 空目录（预留） |
| `tools/` | 通用工具（chrome-devtools-mcp、jadx 等） |

### 音乐 / 音频

| 目录 | 内容 |
| --- | --- |
| `artist-style-analysis/` | 歌手曲风/声学/唱功分析系列（多位歌手，通用流程见目录内文档） |
| `netease-lyrics/` | 网易云歌词与热评抓取（可复用脚本） |
| `netease-comments-analysis/` | 网易云评论区分析（`netease-fandistopia/`《反乌托邦》、`netease-huaguduo/`《花骨朵》与 825、`netease-yimengqianxiao/`《一梦千宵》） |
| `music-taste/` | 旧版听歌口味研究（2023–2026 演变、原始快照与规范化日志；2026 年度报告已弃用） |
| `2026听歌总结/` | 听歌口味重启研究（源自 `music-taste/`；树莓派日志 + 官方月报 + 官方逐条播放记录；文档、可复现脚本与处理后数据） |
| `osu-song-analysis/` | 单曲分析系列（《张士超…》《灰色鹦鹉》）的 osu!mania 谱面、声学、歌词与评论综合研究 |

> **注意**：`2026听歌总结/` 是源自 `music-taste/` 的项目；针对 `music-taste/` 做分析时，不要随意更改 `2026听歌总结/` 里的文件。

