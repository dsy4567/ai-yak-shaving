# AuthNative.so 静态分析

分析对象：`/data/dsy/dsy.local.share.osu/AuthNative.so`
分析方式：纯静态（readelf / objdump / strings / 熵分析），未运行样本。

## 1. 结论摘要

- 这是一个 **x86-64 的 C++ 共享库**，导出 3 个 C 接口：`Initialize` / `Sign` / `Unload`，从名字和内容看是一个「登录认证 / 本地签名」原生组件。
- 构建来源可从内嵌路径确认：GitHub Actions 上的项目 **`osu-auth-client`**（`/home/runner/work/osu-auth-client/osu-auth-client/...`），即某个 osu!lazer 的定制/私服客户端分支。
- 静态链接了 **Crypto++**（AES、RSA PKCS#1 v1.5、RSA-OAEP、HMAC-SHA1、MDC-SHA1、ASN.1），以及 libunwind / libc++abi。
- 存在**明显的代码保护**：`LOAD` 段被标记为 **RWE（可读写+可执行）**，`.text` 中约 **25%（约 1.24 MB）是高熵（≈8.0）区域**，最大一块连续约 1 MB；所有导出函数都是跳板，进入后是 **VM 风格的指令分派代码**。应用层字符串几乎全被抹掉。
- 明文可见的行为线索只有三条：**`/proc/self/exe`**、**`.require_update`**、**`lsblk -dno NAME`**，配合导入的 `popen/fgets/pclose`、`readlink`、`dladdr`。
- **安全判断（基于静态证据，不等于运行结论）**：
  - 没有导入任何网络 API（无 `socket/connect/send/recv`），库本身不直接联网；
  - 但导入了 `popen`，具备执行任意 shell 命令的能力（现有证据指向 `lsblk` 取磁盘名做机器标识）；
  - RWE 段 + 运行时解密使「静态可验证范围」非常有限，不能据此断言绝对无害；
  - 当前这套 osu 环境里没有发现它被引用的痕迹（见 §8）。

## 2. 文件与构建信息

| 项目 | 值 |
| --- | --- |
| 大小 | 5,813,784 字节（约 5.5 MiB） |
| mtime | 2025-08-25 |
| SHA-256 | `6d5ec170e52f6026d1a070e62d5d2b36ed95de870f67883fcfd27b20c65522da` |
| Build ID | `7e9424c9d9bdf6642dffd59fe45105735408fcb6` |
| 类型 | ELF 64-bit LSB shared object, x86-64, DYN (PIE), **stripped** |
| SONAME | `idden-lunwind`（形如 `hidden-lunwind` 被截掉首字母，疑似刻意改名规避冲突） |
| 符号版本 | 导出的 3 个符号都带版本名 `Options`（`.gnu.version_d` 里定义） |
| NEEDED | `libm.so.6`、`libc.so.6`、`ld-linux-x86-64.so.2` |
| glibc 要求 | ≥ 2.34（`pthread_create@2.34`、`dladdr@2.34`） |
| 编译器 | Ubuntu clang 19.1.7 + LLD 19.1.7（Ubuntu 22.04 环境）；Crypto++ 部分为 GCC 12.3 编译 |
| 构建路径 | `/home/runner/work/osu-auth-client/osu-auth-client/llvm/llvm-project-19.1.7.src/...` |

## 3. 导出接口

`readelf --dyn-syms` 中仅 3 个业务导出，全部是跳板：

```
Initialize  0xccde0  size 16   -> jmp 0x256533
Sign        0xcce90  size 178  -> jmp 0x25574f
Unload      0xccf50  size 104  -> jmp 0x23c152
```

- 无 JNI（`Java_*`）、无 C++ 修饰名导出，是标准 C ABI，供 .NET `DllImport`/`NativeLibrary` 之类的宿主调用。
- `Sign` 的存在表明核心职责是**对宿主传入的数据做签名/加解密**，网络请求应由托管层完成。

## 4. 链接进来的组件

### Crypto++（静态）
二进制里保留了完整的 C++ 类名（RTTI/异常表），可辨认出：

- 对称：`Rijndael`（AES）、`CBC/CFB` 模式、`AuthenticatedEncryptionFilter`（AEAD，GCM/CCM 一类）
- 摘要/MAC：`HMAC<MD5>`、`HMAC<SHA1>`、`MDC<SHA1>`
- 公钥：`RSA` + `PKCS1v15` 签名/验签、`RSAES<OAEP>` 加解密、`ASN1` 编解码
- 随机源：`AutoSeededRandomPool`（读 `/dev/urandom`）

### 运行时
`libunwind` + `libc++abi` 静态链入（用于异常展开），因此 `.text` 里混杂大量 `DW_CFA_*`、demangle 相关字符串，属于噪声。

### 导入的可疑/关键函数（libc）

| 函数 | 含义 |
| --- | --- |
| `popen` / `fgets` / `pclose` | 执行 shell 命令并读取输出 |
| `readlink` | 解析 `/proc/self/exe` 等链接 |
| `realpath` / `stat` / `mkdir` / `remove` / `getcwd` / `getenv` | 文件与环境操作 |
| `dladdr` | 反查自身共享库路径（构造同目录文件路径） |
| `dl_iterate_phdr` / `dlsym` | 后者实际用于解析 `_dl_find_object`，属 libunwind 正常逻辑，非反调试 |
| `syscall` | 仅出现在 futex（202）调用点，属标准线程库实现 |

**没有任何网络相关导入**（无 socket/connect/getaddrinfo 等）。

## 5. 明文可见的应用逻辑

整个 `.rodata` 里与业务相关的明文字符串只有 3 条（其余全是 libc++/Crypto++/libunwind 的常量）：

| 字符串 | 地址 | 说明 |
| --- | --- | --- |
| `/proc/self/exe` | 0x52845 | 解析当前进程可执行文件 |
| `.require_update` | 0x52854 | 与自身目录拼接成标记文件（见下） |
| `lsblk -dno NAME` | 0x52507 | 枚举块设备名，典型机器指纹（HWID）手法 |

相关代码：

- `0x487700` 取 `.require_update`，调用 `0x487580`（内部用 `dladdr` 得到本 .so 路径）拼出 `<so 所在目录>/.require_update`，再交给 `0x4877a0` 做进一步处理（其中调用了长度 0x10 的运算，疑似派生 16 字节密钥/摘要）。
- `popen` / `readlink` 有导入、有 PLT，但**在可正常反汇编的代码里找不到直接调用点**——说明调用发生在加密/混淆区域内，这本身也印证了下文的保护机制。

## 6. 代码保护特征

1. **RWE 段**
   第二个 `LOAD` 段（0xcccb0，大小 0x4a5130）权限为 `RWE`。正常编译产物不会是「可写+可执行」，这是为运行时原地解密/自修改代码预留的。

2. **VM 风格跳板**
   三个导出函数本身只有一条 `jmp`，跳转目标处是大量无意义的 `push/pop/xor/movabs` 指令与计算型间接跳转（典型虚拟机混淆器的分派器特征）。真正的业务逻辑被编译成字节码/加密块，由分派器解释。

3. **高熵加密区**
   按 1 KB 窗口统计，`.text` 共 4,868,096 字节，其中约 **1,244,160 字节（25.6%）熵 > 7.7**；最大连续块为 **0x392000–0x486400（约 1 MB）**，熵接近 8.0（随机/加密数据），且内部**没有任何重定位项**，不符合正常数据或代码的特征。

4. **字符串抹除**
   应用层字符串几乎全部不可见，只有少量漏网常量；文件也被 strip。

综合看：这是一个商业化/自研的**虚拟化 + 代码加密保护**产物，目的就是阻止静态逆向。由于没有导入 `mprotect`，配合 RWE 段，解密是可以直接在原段上完成的。

## 7. 行为推断（证据 → 推断）

| 证据 | 推断 | 置信度 |
| --- | --- | --- |
| 导出 `Sign` + RSA PKCS1v15/HMAC-SHA1/AES | 对宿主传入的数据签名或加密（登录票据、挑战应答） | 高 |
| `lsblk -dno NAME` + popen/fgets | 采集磁盘设备名作为机器指纹 | 高 |
| `dladdr` + `.require_update` | 在 .so 同目录检查/写入「需要更新」标记 | 高 |
| `/proc/self/exe` + readlink | 识别宿主可执行文件（防替换/绑定客户端） | 中高 |
| 无网络导入 | 库本身不联网，联网由托管层完成 | 高（但不能排除 popen 执行 curl 等） |
| RWE + VM + 1 MB 加密块 | 存在运行时解密，静态无法完整审计 | 高 |

## 8. 与当前 osu 环境的关系

- `/data/dsy/dsy.local.share.osu/` 下的日志、`game.ini` 中均**没有** `AuthNative` / `osu-auth` 的身影。
- 它需要的 `.require_update` 标记文件**不存在**。
- 在 `osu.AppImage` 的可见字符串里也找不到对该库的引用（AppImage 是压缩镜像，不能完全排除，但至少没有明文引用）。

因此它不是随机残留：当前这套 AppImage 里的自定义程序集 `osu.Game.Auth.dll` 会通过 `dlopen/dlsym` 主动加载它（详见 §9）。运行时日志 `logs/*.auth.log` 中的 `Loading module... / Module initialized successfully.` 就是该加载器的输出。

## 9. 阶段二：托管层分析（AppImage 解包）

用 `osu.AppImage --appimage-extract` 解包到 `osu-anticheat/appimage-extract/squashfs-root`（315 MB）。

### 9.1 关键发现：存在自定义程序集 `osu.Game.Auth.dll`

`usr/bin/` 下有一个上游 osu! 没有的程序集 `osu.Game.Auth.dll`（228 KB，2025-11-10 构建，与 `osu.Game.dll` 同批产物）。其类型包括：

| 类型 | 作用 |
| --- | --- |
| `osu.Game.Auth.Loader` | 加载原生模块；P/Invoke 到 `libdl.so.2` 的 `dlopen/dlclose/dlsym/dlerror`（另有 macOS/Windows 分支 `libdl.dylib`、`ncrypt.dll`、`kernel32.dll`） |
| `osu.Game.Auth.Updater` / `UpdateRequest` / `UpdateResponse` | 联网检查更新（对应 auth.log 每分钟一次的 `Checking for any update (3430F71B...)` → `Already up to date.`） |
| `osu.Game.Auth.StartupLogger` | 写 `.auth_startup`（内容为 `log started\nauth loaded\n`） |
| `osu.Game.Auth.Medals.*Awarder` + `UnlockMedalRequest` | 奖章自动解锁相关 |

注意：**不是 `DllImport("AuthNative")`**，而是 `dlopen` + `dlsym("Initialize"/"Sign"/"Unload")` 动态解析，所以二进制里没有 `AuthNative` 字面量。程序集引用了 `System.Reflection.Emit`（把函数指针转 delegate）、`System.Security.Cryptography`、`System.Net.Http`、`System.Diagnostics.Process`。

### 9.2 该程序集本身也被轻度保护

- `#US` 字符串堆几乎为空，`TypeDef` 中有大量空名/单字符名的方法与字段（IL 里显示为 `method `、`field  `），可读的只有类型名与命名空间。
- 二进制里出现 `InitializeArray`，配合“字符串全空”是典型的**字符串/数组加密 + 运行时解密**手法。
- 用 `dnfile + dncil`（脚本 `il_dump.py`）可以反汇编方法体，但成员名和常量已被抹掉，需要 ILSpy/dnSpy 或先脱保护才能读出完整逻辑。

### 9.3 警告文案与成绩提交链路（在 `osu.Game.dll` / Resources 中）

`osu.Game.dll` 中含完整的成绩提交 token 流程字符串：

```
Beginning score submission (token: )...   missing token header
invalid client hash   invalid verification hash
invalid token   expired token   outdated client
invalid or missing beatmap_hash   version_hash   beatmap_hash
Score submission token retrieved   Score submission completed!
```

`osu.Game.Resources.dll` 里是 osu-web 的服务端文案（`Web.ScoreTokens`）：`score submission is disabled`、`invalid or missing beatmap_hash`。

结论：**“无法上传成绩/非官方客户端”来自成绩提交 token 校验失败**——服务端对 `client hash` / `verification hash` 做验证，原生模块 `Sign` 提供的正是这份证明；缺失模块时 token 为空或校验失败，客户端于是提示并禁用提交。

## 10. 静态分析的边界与后续可做的事

受 VM 混淆 + 1 MB 加密块限制，**具体签名算法参数、内嵌密钥、命令拼接方式无法通过纯静态方式确认**。若要继续：

1. **动态跟踪**：`strace -f -e trace=execve,open,readlink` 观察宿主加载它时到底执行了什么命令、读了哪些文件；
2. **Hook 关键函数**：用 `LD_PRELOAD` 拦截 `popen/readlink/dladdr`，直接打印调用参数（成本最低、收益最高）；
3. **内存转储**：在 `Initialize` 之后再 dump `.text`，对比文件内容即可还原被解密的区域；
4. **查找源码**：`osu-auth-client` 是公开构建路径对应的项目名，若能找到其仓库，可直接对照源码验证上述推断。

## 附：本次分析使用的命令

```bash
file /data/dsy/dsy.local.share.osu/AuthNative.so
readelf -h -d -lSW -V -rW --dyn-syms AuthNative.so
readelf -p .comment AuthNative.so
objdump -d -M intel AuthNative.so
strings -a -t x -n 8 AuthNative.so
# 熵分析：Python + collections.Counter，窗口 1 KB，阈值 7.7
```
