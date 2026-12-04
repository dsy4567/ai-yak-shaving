# “国家反诈中心” fork 版 APK 静态分析报告

分析对象：`base (2).apk`（8278142 字节）
分析方式：纯静态（androguard 4.1.4 + 手工 smali 阅读），未运行。

---

## 1. 结论

| 判定项 | 结果 |
| --- | --- |
| 是否官方原包 | **否**。包名被改为 `com.hicorenational.antifraud.fork`，证书为个人自签名（CN=hao），与官方签名不一致 |
| 性质 | 基于官方客户端源码的**二次打包“演示/破解版”**：保留官方接口与资源，但登录、账号、设备标识被改成可任意伪造 |
| 是否有木马/后门特征 | **未发现**：无动态加载 dex、无短信/无障碍/设备管理/录屏窃取、无自建 C2 域名、assets 无隐藏载荷、无 native so |
| 综合风险 | **高**。虽无远控能力，但能伪造身份、明文保存身份证/手机号等隐私、全局允许明文流量并信任用户 CA；不适合处理真实个人信息 |

一句话：它是一个“能自己伪造账号登录”的国家反诈中心客户端改包，用于演示/绕过登录，而不是窃密木马。

---

## 2. 样本基本信息

| 项 | 值 |
| --- | --- |
| 文件名 | base (2).apk |
| 大小 | 8,278,142 B（解压后 17,234,491 B，共 1262 个条目） |
| MD5 | `903232aa6598562e04a7d3395a02f35b` |
| SHA-256 | `8c4f0ddd26494c676194bafa1714c862130fef01698e82a2fe32a19cd40b63e5` |
| 应用名 | 国家反诈中心 |
| 包名 | `com.hicorenational.antifraud.fork`（官方为 `com.hicorenational.antifraud`） |
| versionName / versionCode | 1.1.21 / 84（但代码里默认版本串是 **1.1.28 / 110**，见 3.5） |
| minSdk / targetSdk | 27 / 31 |
| 入口 Activity | `com.demo.antizha.ui.activity.MainActivity` |
| Application | `com.demo.antizha.ui.HiCore` |
| 签名 | 仅 v2；单签名者，自签名证书 |
| 证书 | Subject/Issuer 均为 `CN=hao`；序列号 `0x5aef1bfc`；有效期 2022-01-03 → 2046-12-28；SHA-256 `25:74:A8:2E:8F:12:F3:E4:F4:5D:4B:16:BA:B8:8C:38:98:6B:F2:A8:07:9F:93:CE:A7:BD:FE:35:D5:F0:6B:DE` |
| 构建信息 | D8 `3.1.51`，compilation-mode=release；AGP 7.1.1；渠道 `huawei` |
| 加固/壳 | 无（无 DexClassLoader、无 libjiagu/stub 类） |

证书 CN 是单人名“hao”，且只签 v2，典型的个人重打包签名。

---

## 3. 与官方版本的关键差异（改造点）

所有改造都在 Java/Kotlin 层（classes.dex 7995 个类 + classes2.dex 2103 个类，共 10098 个），没有加壳或二次 dex。

### 3.1 登录被改为纯本地“假登录”

`com/demo/antizha/ui/activity/LoginActivity`：

- 点击登录后只做一件事：`showProgressDialog("登录中...")` → `Handler.postDelayed(..., 500ms)` → 隐藏进度框 → `MainActivity.setCurrentPage(0)`。
- 全程**没有任何网络请求、验证码或服务端校验**（`initListener$lambda-1$lambda-0` 中只有页面跳转）。

### 3.2 本地自签 JWT，直接构造 Bearer 令牌

`com/demo/antizha/UserInfoBean->makeToken()`：

- 组装固定头 `{"alg":"HS256","typ":"JWT"}`；
- payload 包含：`clusterID=365268909`（硬编码）、`id=accountId`、`mobileNumber`、`regionCode`、`exp = 当前时间 + 30 天`、`iss=PreventFraudAPI`、`aud=PreventFraudAPP`；
- 用硬编码密钥 **`hicore2020051518`** 做 HMAC-SHA1，拼成 `Bearer <header>.<payload>.<sig>`。

即：不经过官方登录，自己签发一个“看起来合法”的令牌，再拿去请求官方接口。同一密钥还用于 `com/demo/antizha/util/UrlAES->urlDecrypt`；`RequestParamInterceptor->signStr` 另用硬编码 `hicore123` 做请求签名。

### 3.3 账号 ID / token 靠手工伪造

`com/demo/antizha/ui/activity/PersonalInfoAddActivity`（“基础信息”页）：

- `etAccountNum` 账号输入框可编辑；为空时点击弹出对话框：
  - 标题“关于账号ID”；
  - 正文原文：**“必须先使用官方软件注册一个账号，然后在手机的 /data/data/com.hicorenational.antifraud/shared_prefs/note_national.xml 中找到类似提示的字符串，当然这些可以在虚拟机中执行，如果在手机里操作的话，你还得有 root 权限，当然你也可以选择不填，只是部分功能会受限，你也可以随机生成一个，某些功能可能也能用”**；
  - 按钮：确定 / 取消 / **随机生成**。
- “随机生成”按模板 `1111aaaa-aaaa-aaaa-aaaa-aaaa11111111` 生成一个 GUID 形态的账号 ID。
- 该页面还能编辑 **APP 版本**，并有 **“原机IMEI”开关**：
  - 关闭时：用 `CRC64(android_id)` 转 hex 作为 imei；
  - 开启时：直接使用真实 `android_id`。

`UserInfoBean->getToken()` 会读取本应用外部目录下的 `note_national.xml`，解析其中的 `<string>` 节点当作账号 token：

- 实际路径是 `/sdcard/Android/data/com.hicorenational.antifraud.fork/files/note_national.xml`（`getExternalFilesDir(null)`）；
- 提示文案写的是官方应用私有目录，需要用户手动把官方 `note_national.xml` 复制进 fork 自己的外部目录才生效。

### 3.4 权限被裁剪，导致部分功能不可用

Manifest 只声明了 5 个权限：

```
android.permission.QUERY_ALL_PACKAGES
android.permission.PACKAGE_USAGE_STATS
android.permission.INTERNET
android.permission.READ_EXTERNAL_STORAGE
android.permission.ACCESS_NETWORK_STATE
```

而代码里的相机/相册/录音组件（`com.luck.picture.lib`、`com.just.agentweb`）会请求 `CAMERA`、`RECORD_AUDIO`、`WRITE_EXTERNAL_STORAGE`、`ACCESS_FINE_LOCATION`——这些权限**没有在 Manifest 中声明**，运行时必然被拒绝。因此拍照取证、录音、录像、选图等功能大概率不可用，与提示语“部分功能会受限”吻合。

### 3.5 版本信息不一致

- Manifest：`1.1.21 / 84`，`BuildConfig` 显示编译时间；
- `UserInfoBean->init()` 中 `version` 的默认值是 **`"1.1.28"`**、`innerVersion` 默认 **110**，只有取到空值才回落到 `1.1.21/84`。

说明源码基线更接近官方 1.1.28，而安装包对外标注 1.1.21/84，属于典型改包行为。

### 3.6 网络安全配置宽松

`res/4u.xml`（`@7F150001`）：

```xml
<network-security-config>
  <base-config cleartextTrafficPermitted="true">
    <trust-anchors>
      <certificates src="system"/>
      <certificates src="user"/>
    </trust-anchors>
  </base-config>
</network-security-config>
```

全局允许 HTTP 明文，且信任用户安装的 CA 证书——存在被中间人抓取/篡改流量的风险（虽然实际接口都走 HTTPS）。

### 3.7 包名相关标识全部替换

`authorities` 也都是 fork 名：`com.hicorenational.antifraud.fork.luckProvider`、`.AgentWebFileProvider`、`.androidx-startup`。

---

## 4. 组件与攻击面

| 类型 | 数量 | 说明 |
| --- | --- | --- |
| Activity | 49 | 只有 `MainActivity` 是 `exported=true`（MAIN/LAUNCHER），其余均未导出 |
| Service | 0 | 无后台服务 |
| BroadcastReceiver | 0 | 无接收器 |
| ContentProvider | 3 | `PictureFileProvider`、`AgentWebFileProvider`、`androidx.startup.InitializationProvider`，均 `exported=false` |
| 动态代码加载 | 无 | 无 DexClassLoader / PathClassLoader / InMemoryDexClassLoader |
| 原生库 | 无 | APK 内没有任何 `.so`（`extractNativeLibs=false`，`com.openssl.md.JniHand` 的 JNI 调用实际会失败） |

对外攻击面很小，没有可被外部应用直接拉起的敏感组件。

---

## 5. 权限使用与数据收集

### 5.1 已安装应用枚举（官方“APP 检测”功能）

- `com/demo/antizha/util/AppUtil->getAppinfos()` 调用 `PackageManager.getInstalledPackages()`；
- 配合 `QUERY_ALL_PACKAGES`（Android 11+ 全量可见）与 `PACKAGE_USAGE_STATS` 声明，可获取设备上安装应用清单，用于“检测应用/安装包”页面。
- `PACKAGE_USAGE_STATS` 在代码里未找到实际调用（声明但疑似未使用）。

### 5.2 实名信息本地明文落盘

`UserInfoBean->commit()` 写入 `SharedPreferences("setting", 0)`，键包括：

```
account, imei, originalimei, name, id, phone, region, adcode,
address, work, longitude, latitude, refTudeTime, version,
innerVersion, getVerTime
```

**该页对身份证、手机号做“简化”处理，并不要求完整号码**（布局 `res/dG.xml` 与校验函数可证）：

- 身份证：只需**首、末两位**（`stringIsUserID()` 正则 `^[1-6][0-9X]$`，提示语“填入首末数字即可（例如：32，5X）”）；
- 手机号：只需**前 3 后 2 共 5 位**（`stringIsMobileNumber()` 正则 `^1[0-9]{4}$`）；
- 姓名：提示“填姓，名用*代替，例如：张三可填‘张*’”；
- 若用户输入完整 18 位身份证或 11 位手机号，提交时 `editCompleteToSimplify()` 会按 `etSet`（身份证 [1,1,2,16,18]、手机号 [3,2,5,6,11]）自动裁剪为“首+末（2 位）”和“前 3+后 2（5 位）”。

**按完整内容保存的字段**：详细地址（`etAddress`）、紧急联系人姓名与手机号（11 位，`etName2/etPhone2`）、QQ/微信/邮箱。这些内容和脱敏后的姓名/证件号/手机号一起，以**明文**写入应用私有 prefs（无加密），`allowBackup=true`，支持 adb backup 的设备可被备份导出。

对应 UI 字段：姓名（脱敏）、身份证首末位、手机号前3后2、账号 ID、APP 版本、原机 IMEI、地区、详细地址、紧急联系人、QQ/微信/邮箱。

### 5.3 其他敏感调用

| 能力 | 位置 | 说明 |
| --- | --- | --- |
| 读取 android_id | `PersonalInfoAddActivity`、`UserInfoBean` | 作为设备标识，CRC64 混淆后当 imei 上报 |
| 写剪贴板 | `com/demo/antizha/util/Utils->copyToClipboard` | 复制链接等，正常用途 |
| WebView JS 桥 | `com/demo/antizha/ui/HiWebView->initWebView`（`addJavascriptInterface`） | 官方 H5 页面使用，需注意 H5 可控时的桥接口暴露 |
| 反射 | 101 处 `Class.forName` / 218 处 `Method.invoke` | 全部来自 androidx/gson/glide 等库，未见 App 自用恶意反射 |

---

## 6. 网络行为

### 6.1 所有域名均为官方域名

从 dex 字符串中提取到的全部 URL 主机只有三个：

```
fzapp.gjfzpt.cn      （主 API，https://fzapp.gjfzpt.cn/hicore/...）
fzapph5.gjfzpt.cn    （H5：协议/隐私政策、用户手册、二维码页）
oss.gjfzpt.cn        （静态资源/图片）
```

未发现任何第三方、境外或自建 C2 域名；字符串中的 IP 只有 `127.0.0.1`，无硬编码外联 IP。

### 6.2 接口清单（均为官方路径）

```
/api/Account/handshark
/api/AppConfig/getalldictionaryv3
/api/AppVersion/checkv2
/api/Banner/getbanners
/api/EvidenceType/getevidencetype
/api/EvidenceType/getpaymenttypesv2
/api/EvidenceType/getsocialaccounttypesv2
/api/file/upload
/api/home/getreadpointv2
/api/Information/querylatestcasesv2
/api/Notice/getlastestnoticeforuserv2
/api/Notice/getnoticelistforuserv2
/api/OpenScreenAdvertising/get
/api/QA/getqalistv2
/api/xc/getxccasecategorysv2
```

请求会带自签 Bearer 令牌与 `hicore123` 签名。由于令牌是本地伪造的，服务端是否接受取决于后端校验强度——多数需要真实账号的功能预计会失败或受限。

### 6.3 本地内置数据（assets）

`assets` 共 12 个文件，全部是可读 JSON/图片/Lottie，无加密载荷、无隐藏 dex/apk：

- `address.txt`（19,436 行行政区划经纬度）
- `bander.txt`、`noticelist.txt`、`qalist.txt`、`casecategorys.txt`、`xccasecategorys.txt`、`EvidenceType.txt`、`paymenttypes.txt`、`socialaccounttypes.txt`、`positions.txt`（官方内容缓存，公告/横幅时间为 2021-08 ~ 2022-05）
- `Images/img_0.png`（400×400 渐变占位图，非二维码）
- `lottie_on.json` / `lottie_off.json`

---

## 7. 明确未发现的高危行为

| 行为 | 结果 |
| --- | --- |
| Dex/插件动态加载 | 未发现（DexClassLoader 等 0 处调用） |
| 发送/拦截短信 | 未发现（无 SmsManager / sendTextMessage） |
| 无障碍窃听 | 未发现（无自定义 AccessibilityService；仅 androidx 兼容代码） |
| 设备管理器/锁屏勒索 | 未发现 |
| 屏幕录制窃取 | 未发现（无 MediaProjection 调用） |
| 通知监听 | 未发现 |
| 通讯录读取 | 未发现（仅 Glide 读取联系人头像 Uri） |
| 静默安装 | 未发现（无 PackageInstaller） |
| 命令执行 | 仅 `com.luck.picture.lib` / `com.yalantis.ucrop` 读取系统属性时的 `Runtime.exec`，属第三方库正常用法 |
| Root/反调试/加壳 | 未发现 |

---

## 8. 风险评价与建议

**风险点**

1. **身份伪造**：登录完全本地伪造，可随机或手工填入账号 ID，并用内嵌密钥自签 JWT；配合可改的 APP 版本与 IMEI 开关，可伪装成“另一个用户/另一台设备”。
2. **隐私明文落地**：姓名（脱敏）、身份证首末位、手机前3后2、**详细地址、紧急联系人全名与完整手机号**、QQ/微信/邮箱均明文存在 SharedPreferences，且 `allowBackup=true`。
3. **非官方分发**：个人自签证书（CN=hao），无法验证来源与完整性；一旦被替换/二次修改无法察觉。
4. **传输安全弱化**：全局允许明文 HTTP，信任用户 CA，存在中间人风险。
5. **权限裁剪**：拍照、录音、选图等功能实际不可用，行为与官方版本不一致。

**建议**

- 仅作为反诈宣传/演示用途，在隔离设备或虚拟机中运行；
- **不要输入真实的姓名、身份证号、手机号、住址**；
- 不要开启 `PACKAGE_USAGE_STATS`（“使用情况访问”），也不要安装自定义 CA；
- 需要真实反诈功能请使用应用商店的官方 1.1.x 版本（包名 `com.hicorenational.antifraud`）。

---

## 9. 分析范围与产物

- 工具：androguard 4.1.4（venv：`/home/dsy/pyvenv`），仅静态分析，未做动态沙箱验证。
- 中间产物（均在 `gjfzzx-fake/work/`）：
  - `manifest.xml`（解码后的完整 Manifest）
  - `dex_strings.txt`（136,413 条 dex 字符串）
  - `classes.txt`（10,100 个类名）
  - `api_hits.txt`（敏感 API 调用点清单）
  - `smali_personal.txt`、`smali_userinfo.txt`、`smali_login.txt`（关键类指令级反汇编）
  - `find_strings.py`、`find_host.py`、`scan_api.py`、`dump_smali.py`（分析脚本，可复跑）

**证据定位（类 → 方法）**

| 结论 | 证据 |
| --- | --- |
| 假登录 | `Lcom/demo/antizha/ui/activity/LoginActivity;->initListener$lambda-1$lambda-0` |
| 自签 JWT | `Lcom/demo/antizha/UserInfoBean;->makeToken()`（密钥 `hicore2020051518`） |
| 账号伪造/随机生成 | `Lcom/demo/antizha/ui/activity/PersonalInfoAddActivity;->initPage$lambda-5`、`initPage$lambda-5$lambda-4` |
| token 文件读取 | `Lcom/demo/antizha/UserInfoBean;->getToken()` |
| 实名信息明文落盘 | `Lcom/demo/antizha/UserInfoBean;->commit()` |
| 已安装应用枚举 | `Lcom/demo/antizha/util/AppUtil;->getAppinfos` |
| 明文流量 + 用户 CA | `res/4u.xml`（networkSecurityConfig @7F150001） |

---

## 10. 关于“手机管家报危险应用”

**这类告警通常属于“风险软件/仿冒应用（riskware / fake app）”，而不是“木马/间谍软件”。**

触发查杀的客观特征（本样本全部具备）：

1. 应用名、图标与官方“国家反诈中心”一致，但包名和签名不同 → 仿冒/重打包特征；
2. 自签名证书（CN=hao），非官方开发者签名；
3. 登录、账号、设备标识被改写（本地假登录、随机账号、可改 IMEI/版本）→ 行为与官方版本不符；
4. 声明 `QUERY_ALL_PACKAGES`、`PACKAGE_USAGE_STATS` 等高敏感权限；
5. `cleartextTrafficPermitted=true` 且信任用户 CA；
6. 版本号自相矛盾（对外 1.1.21，代码默认 1.1.28）。

但静态分析**未发现**下列真正“木马级”能力：自建 C2 域名、动态加载 dex、短信收发、无障碍窃听、设备管理、录屏窃取、通讯录上传、静默安装、native 后门。所有外联域名均为官方 `*.gjfzpt.cn`。

因此结论是：

- **对厂商/普通用户**：报“危险/仿冒”是合理的——来源不可信、可伪造身份、会把身份证/手机号等明文落盘，且可能被同签名二次覆盖升级；
- **对知情的研究者**：它更像“改包演示工具”，不是窃密木马；但仍不应输入真实个人信息，不应在联网主力机上长期使用。

