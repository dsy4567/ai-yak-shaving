# machinarium.exe 静态分析（修改痕迹 + 资源加载逻辑）

- 分析对象：`/data/dsy/gannes/新建文件夹（副本）/machinarium.exe` 及同目录 `00/ 01/ 10/ 11/` 数据
- 分析方式：纯静态（PE 解析、SWF 结构解析、字符串/字节码关键片段提取），**未运行、未联网**
- 分析时间：2026-11-06

## 0. 结论

1. `machinarium.exe` 是 **Adobe Flash Player 10.0 r32 独立投影器（SAFlashPlayer.exe）**，文件尾部按 Flash“制作投影器”的标准方式**追加了 45,965 字节的游戏引导 SWF**（CWS v8）。不是壳、不是外挂加载器。
2. **EXE 与游戏主体为原版，但数据被 3DM 破解组改动过（此前结论有误，已修正）**：EXE（mtime 2009-10-11）、引导 SWF、各场景/背景/音乐均为 2009-09 原版；但 **3 组数据文件被 3DM 重新打包**——`00/00000000.000`（片头水印屏）、`01/11111000.101/.111`（菜单）、`01/11110000.101/.111`（440×320 小剪辑）。手法是向原 SWF 注入**中文字体子集 + `DefineText2` 矢量文字**“3DM工作室出品”，因此按明文字符串扫描会漏检。证据见 §5.1。
3. 游戏数据确认为 **2009 年 Amanita 原版资产**（文件时间 2009-03 ~ 2009-10，Flash CS4/Photoshop 元数据，捷克语内部命名）。本包带**两套完整美术**：`.101`（1000px 宽）与 `.111`（1250px 宽）；本 EXE 的引导舞台为 **1250×775**，即 HD（`.111`）构建。
4. 资源加载链路：投影器 → 引导 SWF → **`00/00000000.000`（片头）** → 场景 SWF（`00/<8位二进制场景号>.<变体>`）互相跳转；背景走 `10/`、存档缩略图走 `01/`、音乐走 `11/`。**全程本地相对路径，无任何联网逻辑。**
5. 主要风险不在“被篡改”，而在 **Flash Player 10.0 r32 本身（2009 年组件，已知漏洞极多）**：不要用它打开外来 SWF；来源不可信时先校验本报告给出的哈希。

---

## 1. 文件指纹与 PE 结构

| 项目 | 值 |
|---|---|
| 大小 | 4,478,861 字节 |
| MD5 | `16eeb05b52497bfe57aa1bdeddd4029c` |
| SHA-256 | `6f27920fe85095679756fd5eb4e36d4a2c2ad4d8de749838530c4d67984f8592` |
| 类型 | PE32 GUI，i386，6 节（未加壳） |
| 编译时间戳 | 2009-07-18 03:22:39 UTC（Flash 10.0 r32 发布期） |
| 文件 mtime | 2009-10-11（与 `00/11111100.*` 库文件同日） |
| 入口点 / 基址 | `0x328C8B` / `0x400000`；Subsystem=2（GUI）；DllCharacteristics=`0x8140` |
| 数字签名 | **无**（Security Directory 为 0；原版投影器通常也不签名，不能据此判定被改） |
| PE 校验和 | 存储值 0（Adobe 构建常见），计算值 `0x44A6D1` |
| Rich Header | 存在且 DanS 标记可正常解出（MSVC 工具链产物，未被抹除） |
| 调试/PDB | 无调试目录；代码中含 Flash Player 的构建期 PDB 路径字符串 |

节表：

| 节 | 原始偏移 | 虚拟大小 | 原始大小 | 熵 |
|---|---|---|---|---|
| .text | 0x400 | 0x3334CC | 0x333600 | 6.72 |
| .rdata | 0x333A00 | 0x7DEFA | 0x7E000 | 6.42 |
| .data | 0x3B1A00 | 0xF04DC | 0x1A800 | 6.19 |
| .rodata | 0x3CC200 | 0x5E0 | 0x600 | 5.43 |
| .rsrc | 0x3CC800 | 0x552BC | 0x55400 | 6.22 |
| .reloc | 0x421C00 | 0x18758 | 0x18800 | 5.98 |

- 无 `UPX0/UPX1` 等壳节，熵 5.4~6.7 属正常编译产物；`.text` 3.35MB 为 Flash Player 本体。
- **Overlay（0x43A400 之后）45,965 字节**，即追加的游戏引导 SWF（详见 §3）。

版本资源（RT_VERSION）：

```
CompanyName      = Adobe Systems, Inc.
FileDescription  = Adobe Flash Player 10.0 r32
FileVersion      = 10,0,32,18
InternalName     = Adobe Flash Player 10.0
OriginalFilename = SAFlashPlayer.exe
ProductName      = Shockwave Flash
ProductVersion   = 10,0,32,18
LegalCopyright   = Adobe® Flash® Player. Copyright © 1996-2009 Adobe ...
```

资源类型：光标(1)、图标(3)、菜单(4)、对话框(5)、字符串表(6)、快捷键(9)、图标组(12/14)、版本(16)、Manifest(24) —— 全部是投影器标准资源，无第三方品牌图标/文案。

导入表（Flash Player 典型组合）：

```
WININET.dll(1)  CRYPT32.dll(7)  urlmon.dll(1)  VERSION.dll(3)  WINMM.dll(25)
OLEAUT32.dll(1) KERNEL32.dll(150) USER32.dll(113) GDI32.dll(71)  COMDLG32.dll(6)
ADVAPI32.dll(5) SHELL32.dll(7)  ole32.dll(13)  mscms.dll(5)     WS2_32.dll(35)
```

> 本次导入表中**没有** `CreateRemoteThread` / `WriteProcessMemory` / `VirtualAllocEx` 等注入类 API（与启动器的 aardio 库不同）。

---

## 2. 数据目录清单（209 个文件，357,160,588 字节 ≈ 340.6 MB）

| 目录 | 文件数 | 大小 | 实际类型 | 后缀分布 | 作用 |
|---|---|---|---|---|---|
| `00/` | 68 | 139,179,002 | 全部 SWF(CWS) | `.101`×33、`.111`×34、`.000`×1 | 各场景/关卡 SWF（含脚本、图形、音效） |
| `01/` | 44 | 4,578,278 | PNG×32、SWF×12 | `.000`×27、`.001`×3、`.010`×2、`.101`×6、`.111`×6 | 菜单/记忆小游戏 SWF + 存档缩略图 PNG |
| `10/` | 60 | 104,553,997 | PNG×58、SWF×2 | `.101`×30、`.111`×30 | 场景背景大图（两套分辨率） |
| `11/` | 37 | 108,849,311 | 全部 SWF(FWS，未压缩) | `.001`×29、`.000`×8 | 背景音乐（每文件仅一个 DefineSound） |

命名规则（由脚本硬编码字符串与跳转关系反推）：

```
<目录 2 位>/<8 位二进制场景号>.<3 位后缀>
后缀：.101 = 1000px 宽变体   .111 = 1250px 宽变体
      .000 = 存档缩略图 PNG（01/） 或 电台歌曲 SWF（11/）
      .001 = 关卡背景音乐 SWF（11/）
      .010 = 少量附加缩略图
```

- 场景号是 8 位二进制（如 `00000000`、`00000100`、`00010100`），按位表示关卡树路径；跳转目标多为同号 ±1/±2 的邻居节点。
- 两套美术严格 1.25 倍：`10/` 内同号 PNG 为 **1000×549** 与 **1250×686**；`00/` 场景舞台为 **1000×632** 与 **1250×790**；场景内嵌 JPEG 尺寸同样是 1.25 倍。
- `00/` 与 `10/` 的 `.101/.111` **成对完整**（33/34 与 30/30）。
- 例外（属设计，不是篡改）：
  - `00/01100101.111` 只有 `.111`，两套版本的场景脚本都以 `./00/01100101.111` 显式加载它（小游戏，分辨率无关）。
  - `01/11111000.101` 与 `.111` MD5 完全相同（该菜单不随分辨率变化）。

---

## 3. 引导 SWF（EXE 尾部追加数据）

| 项目 | 值 |
|---|---|
| 偏移 | 0x43A400 ~ 文件尾，45,965 字节 |
| 头 | `CWS`（zlib 压缩），SWF version **8** |
| 声明长度 | 126,387（= 解压后总长度，符合 CWS 规范） |
| MD5 | `b1a84e1638e953fc0f559d2a08aed874` |
| 舞台 / 帧率 / 帧数 | **1250×775** / 25 fps / 14 帧 |
| 解压后 | 126,379 字节，可完整解压，长度校验通过 |

这是“把主 SWF 追加到 SAFlashPlayer.exe 生成投影器”的标准结果：播放器启动后直接播放追加的 SWF，不存在额外的解包/解密层。

引导 SWF 里是**整套游戏壳与引擎类**（AVM1/AS2）：

```
GUI_Colors / GUI_StyleMaster / GUI_Core / GUI_ButtonCore / GUI_Button
KlikadloClass（点击物）、MasterKlikator（点击分发）
SlowAnim / SlowAnim60 / SlowAnim80 / SlowAnim200
imp_kursory（自定义光标）、Tween 控制器（$createTweenController）
Music 管理器（sndNum / initSound / level_music / ./11/... ）
```

初始化动作（已解出的字节码，节选）：

```
isDemo = false                       ← 完整版（非试玩）
Stage.scaleMode = "noScale"
Stage.showMenu  = false
Stage.align     = "TL"
GetURL("FSCommand:trapallkeys", "true")     ← 仅本地 fscommand，无外链
Machinarium_so = SharedObject.getLocal("Machinarium", 1)
createEmptyMovieClip("machinarium"); loadMovie("00/00000000.000", "machinarium")
Stage.onResize → 通过 "mach" + Math.round/Math.max 调整引导剪辑尺寸
Key.onKeyDown/onKeyUp：SPACE / ESCAPE → logo 的 gotoAndPlay / play
```

> 注意：引导 SWF 中的动作参数使用 **UI16 长度前缀**（而非标准 AVM1 的“计数 + 零结尾字符串”），全套数据文件风格一致。这说明资源由 Amanita 的**自定义编译管线**生成，属开发方特征，不是破解工具的痕迹。

---

## 4. 资源加载逻辑（完整链路）

```
machinarium.exe (Flash Player 10.0 r32 投影器)
└─ 播放追加的引导 SWF（1250×775）
   ├─ SharedObject "Machinarium" → 变量 Machinarium_so（存档/设置）
   ├─ 创建空剪辑 "machinarium"，loadMovie("00/00000000.000")   ← 1024×768 片头/引导动画
   │    └─ 片头/引导片段结束后进入场景（见下）
   ├─ 音乐管理器：
   │    ├─ 按场景/曲目查表（"01111" / "000" / "001" / "01110" / "00101" …）
   │    ├─ loadMovie("./11/" + 曲目ID + ".001") → 关卡背景音乐
   │    └─ 电台曲目 "./11/11110001.000" … "./11/11111000.000"（共 8 首）
   └─ 场景 SWF（00/<场景号>.<变体>）
        ├─ ImportAssets2：从 "00/11111100.<变体>" 导入符号 ROBInteraktivni（机器人角色/交互库）
        ├─ 跳转：硬编码下一场景，如 "00/00010110." + "101"（或 "111"）
        │         即 "00/<目标场景号>." + <本文件自身变体后缀>
        ├─ 菜单/小游戏："./01/11111000.<变体>"、"./01/11110000.<变体>"、
        │                "./00/01100101.111"（分辨率无关小游戏）
        ├─ 背景图：  "10/" + 场景号 + "." + <变体>   （PNG 1000×549 / 1250×686）
        ├─ 存档缩略图："01/" + 图片号 + ".000"        （PNG）
        └─ 额外插曲："./11/01110001.<变体>"、"./11/11001000/11001001.<变体>"
```

变体规则（实证）：

- 每个场景文件**自身写死后缀**：`.101` 场景只会加载 `".101"`，`.111` 场景只会加载 `".111"`；`ImportAssets2` 的目标也同名同变体。因此不存在运行期“按屏幕尺寸挑 .101/.111”的逻辑——两套是两份独立构建。
- 本 EXE 的引导舞台为 1250×775，与其 `.111` 场景舞台 1250×790 比例一致（1250/790 ≈ 1.582），判定本包是 **HD/1280 变体**；`.101` 是 1000×632（0.8 倍）的另一份完整构建。
- 存档/设置在 `SharedObject "Machinarium"` 中，键包括 `saves`、`states`、`volume`、`Fullscreen`、`MusicON`、`Total_saves`、`autosave level` 等；存档缩略图来自 `01/*.000`。

**网络行为：无。** 对全部 209 个数据文件扫描 `http://`、`www.`、`getURL`、`loadVariables`、`LoadVars`、`fscommand`、`exec`、`shell` 等：
- `http://` 命中仅出现在 JPEG/ICC/XMP 元数据（如 `IEC http://www.iec.ch`、Adobe XMP 命名空间），不是代码；
- 引导 SWF 内仅 `FSCommand:trapallkeys` / 全屏类本地命令；
- 无 XML.load、无 LoadVars、无外部 URL 跳转。

---

## 5. 修改痕迹逐项核查

| 检查项 | 结果 | 证据 |
|---|---|---|
| 是否加壳/加密 | 否 | 节名标准、熵 5.4~6.7、无 UPX/ASProtect 特征、代码段可直接反汇编 |
| 是否有附加加载器 | 否 | Overlay 就是引导 SWF；投影器机制本身即“播放追加 SWF” |
| 数字签名 | 无 | 原版投影器通常无 Authenticode，不能单独作为篡改证据 |
| PE 校验和 / 时间戳 | 校验和 0；编译时间 2009-07-18 与 `10.0.32.18` 一致 | 与 Flash 10.0 r32 发布期吻合 |
| 版本资源 | 全部 Adobe 原版字段，无 Machinarium/ALI213 | 见 §1 |
| 资源品牌图 | 仅投影器标准资源 | 资源类型 1/3/4/5/6/9/12/14/16/24 |
| 导入表异常 | 无注入类 API | 见 §1 |
| 引导 SWF 内容 | 仅本地加载 + SharedObject + fscommand | 见 §3/§4：无 http、无 exec、无 shell |
| 数据 SWF 完整性 | 209 个文件声明长度 = 实际解压长度，全部通过 | 逐个校验 |
| 变体一致性 | `.101/.111` 成对；`ImportAssets` 目标同变体；尺寸严格 1.25× | §2/§4 |
| 文件时间 | 主体 2009-03-22 ~ 2009-10-11；**3 组文件为 2009-10-18 19:57~21:55**，晚于其余全部资产 | 见 §5.1 的 mtime 表，属发售后的重打包 |
| 汉化/破解组标记 | **发现**：3DM 水印以矢量字形嵌入，无明文字符串；`00/00000000.000` 内含 `書體坊顏體㊣`（numGlyphs=8）+ `DefineText2` | 字体/文本标签解析，见 §5.1 |
| 引导 SWF 的 `isDemo` | `false`（完整版） | 字节码：`Push "isDemo", false; SetVariable` |

**结论（修正）**：`machinarium.exe`、引导 SWF 以及 `00/ 10/ 11/` 的绝大多数文件为 **2009 年原版**；但 `00/00000000.000`、`01/11111000.101/.111`、`01/11110000.101/.111` 被 **3DM 破解组重打包**（注入中文字体与矢量水印，详见 §5.1）。`开始游戏.exe`（ALI213 启动器）是另外附带的第三方壳（另见 `静态分析报告.md`），与本 EXE/数据无关。

局限：未能与官方原始哈希样本做比对（无参考样本）；但 2009-10-18 的异常 mtime + 内嵌中文字体子集已足以定性。

---

## 5.1 修正：3DM 修改证据（2026-11-06 补）

此前“未发现修改痕迹”的结论**错误**。用户截图（黑底居中“3DM工作室出品”+ 红色瓢虫）与下列静态证据完全对应：

| 文件 | mtime | 大小 | 证据 |
|---|---|---|---|
| `00/00000000.000`（片头/水印屏） | **2009-10-18 19:57:14** | 904,314 | `DefineFont2` fontID 4，字体名 **`書體坊顏體㊣`**，numGlyphs = **8**；`DefineText2` charid 3，bounds `[0,220,0,62]`；FrameLabel `logo1/logo2/logo3`；全数据目录中唯一的 2009-10-18 19:57 时间戳 |
| `01/11111000.101` / `.111`（菜单） | **2009-10-18 21:08:50** | 4,762 / 4,762 | `DefineFont2` fontID 5，字体 **`方正静蕾简体`**，numGlyphs = **8**；`DefineText2` charid 4 `[0,182.25,0,119.2]`、charid 8 `[0,174,0,47.25]`；两变体 MD5 相同 |
| `01/11110000.101` / `.111`（440×320 小剪辑） | **2009-10-18 21:40:52 / 21:55:48** | 22,792 / 22,791 | `DefineFont2` fontID 6，字体 **`书体坊硬笔行书3500`**，numGlyphs = **85**；`DefineText2` charid 5/11/17/22/27/32/36/41，宽度至 445；9 帧、24 个 sprite |

判定依据：

1. **时间戳断层**：其余 204 个文件为 2009-03-22 ~ 2009-10-11（游戏 2009-10 发售期的母版时间），只有上述 5 个文件（3 组）集中在 **2009-10-18 晚间 3 小时内**被改写，明显是发售后另行加工。
2. **字形数量**：`numGlyphs = 8` 恰为 “3DM工作室出品” 的 3 个字母 + 5 个汉字（“3”/“D”/“M”/工/作/室/出/品）所需的 8 个字形；不是巧合。
3. **字体来源**：三处字体均为**商业中文字体**（书体坊颜体、方正静蕾、书体坊硬笔行书），而原版 Machinarium 使用矢量英文字形/位图，不会内嵌这类中文 TrueType 子集。
4. **位置**：全部出现在**片头 → 菜单 → 小游戏**这条启动链上，正是破解组放置“出品”水印与汉化入口的典型位置。

**为什么前一版漏检**：SWF 里的文字是 `DefineText2` + 内嵌字体**字形轮廓**，不是明文字符串；对二进制扫 `3DM`、中文关键词、`http` 都不会命中。我只能通过解析 `DefineFont2` 的 fontName/numGlyphs 与 `DefineText2` 的 charid/bounds 才能看到它们。前一版把 `2009-10-18` 误判为“发售补丁/设计如此”，未做字形核查，属于分析失误。

**未改动的部分**（仍为原版）：`machinarium.exe`（mtime 2009-10-11、Adobe FPS 10.0 r32 版本资源、无签名/壳/注入 API）、尾部引导 SWF、`00/00000000.101/.111`（起始场景，捷克语内部命名与动作脚本完好）、`00/11111100.*`（角色库）、`10/` 全部背景、`11/` 全部音乐、其余 `01/` 资源。

**性质**：这是**资源层重打包（注水印/中文片段）**，不是病毒行为；EXE 未植入代码、数据未联网。风险与建议同 §6。

---

## 6. 风险与建议

1. **投影器本身**：Flash Player 10.0 r32（2009）已停止维护，存在大量可被恶意 SWF 利用的漏洞。**不要用 `machinarium.exe` 打开来源不明的 SWF**。
2. **可被替换**：EXE 无签名，任何人可替换成同名程序；若来源不可信，先核对 §1 的 MD5/SHA-256。
3. 游戏**不联网**，单机运行风险低；建议断网或在沙箱中运行，尤其是与 `开始游戏.exe` 同目录时（启动器会联网、上报 MAC、远程执行 exe）。
4. 存档写入 Flash 的 SharedObject（通常在 `%APPDATA%\Macromedia\Flash Player\#SharedObjects\` 下按本地路径生成的目录），删除该目录可重置存档。
5. 若只想玩单机：直接运行 `machinarium.exe`（或建快捷方式）即可，无需 `开始游戏.exe`、无需随包的 Flash 10 ActiveX 安装包。

---

## 7. 附录：关键证据位置

**引导 SWF（EXE 尾部，0x43A400）关键字符串**

```
isDemo / Stage / scaleMode / noScale / showMenu / align / TL
Machinarium_so / Machinarium / SharedObject / getLocal / data / saves
volume / Fullscreen / MusicON / Total_saves / states / autosave / level
machinarium / createEmptyMovieClip / 00/00000000.000 / loadMovie / onResize / mach
Key / SPACE / ESCAPE / logo / gotoAndPlay
GUI_StyleMaster / GUI_Core / GUI_ButtonCore / KlikadloClass / MasterKlikator
SlowAnim / SlowAnim60 / SlowAnim80 / SlowAnim200 / $createTweenController
Music / sndNum / level10a_song / level10b_song / ./11/ / .001
```

**数据内资源路径（节选，均相对游戏目录）**

```
00/00000000.000          片头/引导动画（1024×768）
00/11111100.101|.111     角色/交互库（导出 ROBInteraktivni，被各场景 ImportAssets2 引用）
00/00000000.101|.111     起始场景（1000×632 / 1250×790）
01/11111000.101|.111     菜单（200×200，两变体相同）
01/11110000.101|.111     小游戏（440×320）
01/<图片号>.000           存档缩略图 PNG
10/<场景号>.101|.111      场景背景 PNG（1000×549 / 1250×686）
11/<关卡号>.001           背景音乐 SWF（FWS，DefineSound）
11/11110001..11111000.000 电台歌曲
00/01100101.111          分辨率无关小游戏（两套构建共用）
```

**提取/验证方法**

- 用 `pefile` 解析 PE、取 overlay；按 SWF CWS 头 `zlib.decompress(overlay[8:])` 得到引导 SWF；
- 用自写 SWF 标签解析器读取 `ImportAssets2(71)`、`DoAction(12)`、`DoInitAction(59)`、`DefineSound(14)`；
- 常量池/动作参数按本套文件的 **UI16 长度前缀** 方言解析（标准工具会误读该管线产物）。
