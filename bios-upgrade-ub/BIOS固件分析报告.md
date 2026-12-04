# BIOS 固件分析报告

对象：`/home/dsy/Projects/temp/bios-upgrade-ub` 中解包出的 BIOS 固件
分析方式：静态解析（Flash Descriptor、UEFI FV/FFS、ME FPT/$MN2、UEFI Capsule、CPU 微码）
分析日期：2026-11-12

## 0. 结论摘要

- 三个固件镜像分别对应 **完整 8MB SPI 镜像**（PS-A13.BIN）、**3MB UEFI 胶囊**（PS-A13.CAP）、**7.4MB ME 更新镜像**（1416upd.BIN）。
- BIOS 为 **AMI Aptio 4** 架构，Dell "Rosa" 平台，固件内同时出现 `Vostro 270s`、`Inspiron 660s` 机型名，支持 Sandy Bridge / Ivy Bridge 两代 CPU。
- 8MB SPI 中：**BIOS 区 3MB（0x500000–0x7FFFFF）、ME 区约 5MB（0x001000–0x4FFFFF）**，无 GbE/Platform Data 区。
- ME 固件版本 **8.1.40.1416**；BIOS 内的 ME 区与 `1416upd.BIN` 中 ME 镜像的核心代码基本一致。
- BIOS 区由 3 个 FV 组成：128KB NVRAM 变量区、2MB 主 FV（内含 LZMA 压缩的 **7.3MB DXE 卷**）、640KB PEI 卷。
- `PS-A13.CAP` 的 BIOS 负载与 `PS-A13.BIN` 的 BIOS 区 **逐字节一致**；胶囊在偏移 0x1000 处对齐放置 BIOS 区，前面 0xFE4 字节为高熵 OEM 安全刷写元数据（疑似签名/摘要，未做密码学验证）。
- 固件具备 Secure Boot、TPM 1.2、VT-d、AMT/MEBx、CSM、Opal、安全刷写与胶囊恢复等能力；按可见模块名称判断，**未发现 TPM 2.0（Tcg2）与 BIOS Guard 类模块**。
- 主要风险集中在：ME 8.1.40.1416 属 2012 年旧版本、旧版微码（0x306A6 rev 0x04 / 0x306A9 rev 0x20）、仅 TPM 1.2、以及本次分析未能对 CAP/固件做签名校验。

## 1. 样本清单与方法

| 文件 | 含义 | 大小 | MD5 | SHA-256（前 32 位） |
|---|---|---|---|---|
| `overlay/entry13.bin` | PS-A13.BIN 完整 SPI 镜像 | 8,388,608 (8MB) | `0d2df1e4d3f575bc40a2b250f50319a2` | `7a3d4e21e50977b12ff852ce5860f011` |
| `overlay/entry14.bin` | PS-A13.CAP UEFI 胶囊 | 3,149,824 | `241084d40cd51f7d04d5ce232865054f` | `0ee3b07041631bf9779bca5b51c119f2` |
| `overlay/entry12.bin` | 1416upd.BIN ME 更新镜像 | 7,782,400 | `cfaec7e28fa787ce0479a3d0373da856` | `fde4c6f5f363cb44b1410222e1d20591` |
| `overlay/entry00.bin` | 启动/引导组件（ub.exe 相关） | 161,008 | `2da08b57075aaeb09c8e7631c1fd250c` | `4812a36c40f736beaeaec232bd550661` |

派生数据：

| 区域 | 大小 | MD5 | SHA-256（前 32 位） |
|---|---|---|---|
| BIOS 区（0x500000–0x800000） | 3,145,728 | `21f82ba69713a9cf156bb5548929c2fa` | `94916c97c571187308dcc5e257026295` |
| ME 区（0x001000–0x500000） | 5,238,784 | `dafb33e1e3c678c4f6e7b5a05b54f791` | `639227bd7b92e9a40587191e5b581bde` |
| 解压后的 DXE 卷 | 7,315,496 | `c5008dfba313a77250a59cbb4f2f0a11` | `e32ab657c99e52e745330bc2af62e301` |

分析脚本（已保存在同目录）：

- `fw_parse.py`：Descriptor、FV/FFS、ME FPT、Capsule 基础解析。
- `fw_deep.py`：递归解析 FV/FFS、LZMA 与 Tiano 解压、微码解析，输出 `fw_deep.txt`。
- `dxe_volume.bin`、`setup_module.bin`、`amitse_module.bin`：解压出的 DXE 卷与关键模块。
- `fw_bios.json`、`modules_named.txt`：结构化中间结果。

## 2. Flash Descriptor

偏移 0x10 处签名为 `5A A5 F0 0F`，Region Base Table 位于 0x40。

| 区域 | Base | Limit | 大小 | 说明 |
|---|---|---|---|---|
| Descriptor | 0x000000 | 0x000FFF | 4KB | 描述符 |
| BIOS | 0x500000 | 0x7FFFFF | 3MB | 本报告重点 |
| ME | 0x001000 | 0x4FFFFF | 4.996MB | Intel ME 固件 |
| GbE | — | — | 不存在 | 寄存器值 0x1FFF，视为禁用 |
| Platform Data | — | — | 不存在 | 同上 |

关键字段：`FLMAP0=0x02040003`、`FLMAP1=0x12100206`、`FLMAP2=0x00210120`、`FLMSTR1=0x00000025`、组件密度 `0x09300024`（8MB）。PCH strap 字段为 `0xFFFFFFFF`（该平台未使用）。

## 3. BIOS 区结构（3MB）

### 3.1 总体布局

| 偏移（SPI 绝对） | 大小 | 内容 |
|---|---|---|
| 0x500000–0x50FFFF | 64KB | `$TAG` 头（AMI 区域标识，含 CRC `B7BBA9E3`）＋全 0 保留区 |
| 0x510000–0x52FFFF | 128KB | FV#0：AMI NVRAM 变量存储（NVAR） |
| 0x550000–0x75EFFF | 2.06MB | FV#1：主固件卷，内含 LZMA 压缩的 DXE 卷、微码、S3Restore PEIM |
| 0x760000–0x7FFFFF | 640KB | FV#2：PEI 卷（61 个文件，末尾为 SEC/ResetVector） |

`$TAG` 头（0x500000）：`24 54 41 47 01 00 00 00`，后接若干 `FF` 字段、4 字节值 `E3 A9 BB B7`，其余到 64KB 边界基本为 0。

### 3.2 NVRAM 变量区（FV#0）

FV 属性 `0x3FEFF`，仅含一个 RAW 文件 `cef5b9a3-476d-497f-9fdc-e98143e0422c`（131,000 字节），文件头为 `NVAR`，即 AMI NVAR 变量存储。

从存储中可直接读出的变量名（节选）：

`StdDefaults`、`Setup`、`PlatformLang`（en-US）、`Timeout`、`AMITSESetup`、`UsbSupport`、`NetworkStackVar`、`PNP0510_0_NV`、`PNP0501_0_NV`、`IccAdvancedSetupDataVar`、`FixedBoot`、`FixedBootUEFI`、`TimeData`。

该区保存的是**出厂默认值/Setup 变量**，BIOS 首次启动或恢复默认时使用。

### 3.3 主固件卷（FV#1）与 DXE 卷

FV#1 位于 0x550000，大小 0x20F000，包含 4 个文件：

| 文件 GUID | 类型 | 大小 | 说明 |
|---|---|---|---|
| `ae717c2f-1a42-4f2b-8861-78b79ca07e07` | FV_IMAGE | 1,901,220 | LZMA 压缩的 DXE 固件卷 |
| `e4536585-7909-4a60-b5c6-ecdea6ebfb54` | PAD | 24 | 填充 |
| `17088572-377f-44ef-8f4e-b09fff46a070` | RAW | 120,856 | CPU 微码容器 |
| `efd652cc-0e99-40f0-96c0-e08c089070fc` | PEIM | 8,348 | `S3Restore` |

DXE 卷的压缩参数可从节区头直接读出：

- 节区类型 `EFI_SECTION_COMPRESSION`，压缩类型 `2`（自定义）；
- LZMA 属性字节 `0x5D`（lc=3、lp=0、pb=2），字典 8MB，解压后长度 `0x6FA028`（7,315,496 字节）；
- 解压后得到 7.3MB 的 FV（含 205 个 FFS 文件），占用 flash 仅约 1.9MB。

> 说明：7.3MB 是**运行期映射到内存**的 DXE 卷大小，不代表 flash 需求；这类"压缩 FV + 运行时解压"是 AMI Aptio 4 的常见做法。

DXE 卷构成：205 个文件，其中 170 个 DRIVER、30 个 FREEFORM、8 个 RAW、1 个 DXE_CORE、2 个 SMM、1 个 COMBINED_SMM_DXE。整个镜像（DXE + PEI）可读出 UI 名称的模块共 255 个。

最大模块：

| 模块 | 类型 | 大小 |
|---|---|---|
| `CORE_DXE` | DXE_CORE | 1,390,185 |
| `AMITSE` | DRIVER | 720,461 |
| `CSMCORE` | DRIVER | 540,477 |
| `UefiPsaDxe` | DRIVER | 462,573 |
| `Setup` | DRIVER | 411,669 |
| `IntelGigabitLanx64` | DRIVER | 225,809 |
| `SataDriver` | DRIVER | 185,913 |
| `Mebx` | DRIVER | 130,413 |
| 启动 Logo（`7bb28b99-61bb-11d5-9a5d-0090273fc14d`） | FREEFORM | 121,177 |
| `Ip6Dxe` | DRIVER | 93,305 |
| `USBRT` | SMM | 79,489 |

按功能归类（均为 UI 名称）：

- 平台/CPU/内存：`CpuInitDxe`、`CpuDxe`、`CpuPolicyDxe`、`SaInitDxe`、`PchInitDxe`、`PciHostBridge`、`PciBus`、`PciExpressDxe`、`SmBiosMemory`、`ACPI`、`AcpiPlatform`。
- 显示：`IntelSnbGopDriver`、`IntelIvbGopDriver`、`IntelSaGopDriver`（Sandy/Ivy Bridge GOP）。
- 网络：`SnpDxe`、`Ip4Dxe`、`Ip4ConfigDxe`、`Ip6Dxe`、`TcpDxe`、`Dhcp4Dxe`、`Dhcp6Dxe`、`UefiPxeBcDxe`、`IntelGigabitLanx64`。
- 存储：`SataDriver`、`SataController`、`AHCI`、`AhciSmm`、`USBRT`、`UsbBotPeim`。
- 安全：`SecureBootMod`、`TcgDxe`、`TCGSmm`、`TcgLegacy`、`AmiTcgPlatformDxe`、`TcgPlatformSetupPolicy`、`OpalSecurity`、`IdeSecurity`。
- 固件更新：`SecFlashUpdDxe`、`SecSMIFlash`、`SMIFlash`、`ReFlash`、`MeFwDowngrade`。
- ME/AMT：`Mebx`、`MebxSetupBrowser`、`AmtWrapperDxe`、`AmtSetup`、`AmtSmbios`、`HeciSmm`、`MePlatformPolicy`、`MePciPlatform`。
- SMM：`SmmChildDispatcher`、`SmmControl`、`SmmAccess`、`SmmDisp`、`PchSpiSmm`、`PchPcieSmm`、`PchSmbusSmm`、`CmosManagerSmm`、`AhciSmm`、`USBRT`、`AcpiModeEnable`、`TCGSmm`。
- SMBIOS/Dell：`SMBios64`、`SmbiosDMIEdit`、`SmbiosGetFlashData64`、`SMBiosBoard`、`DellBiosDimmLocation`。
- 兼容/传统：`CSMCORE`、`TcgLegacy`、`USBINT13`。
- 启动 Logo：GUID `7bb28b99-61bb-11d5-9a5d-0090273fc14d`。

Setup 模块中的能力字符串（UTF-16）显示，其选项覆盖 `Secure Boot`、`TPM`、`VT-d`、`Virtualization`、`UEFI/Legacy/CSM`、`Fast Boot`、`MEBx/AMT`、`Firmware Update` 等。

### 3.4 PEI 卷（FV#2）

位于 0x760000，长度 0xA0000（640KB），共 61 个文件。典型模块：

- `CORE_PEI`（PEI Core，53KB）
- `MemoryInit`（160KB）、`CpuInitPei`、`CpuS3Peim`、`CpuPolicyPei`、`SBPEI`、`NBPEI`
- `PchInitPeim`、`PchSpiPeim`、`PchResetPeim`、`SmBusPei`
- `SaInitPeim`、`TxtPei`、`TXTWrapperPei`
- `CryptoPei`、`Capsule`、`FwCapsuleRecoveryPPI`、`Recovery`
- `TcgPei`、`TcgPeiAfterMem`、`TcgPlatformSetupPeiPolicy`、`TcgPeiplatform`
- `HeciPei`、`MePeiPolicyInit`、`AmtPeiPolicyInit`、`PchMeUma`
- `iFfsPei`、`S3Restore`（在主 FV）、`SECURITY_CORE`（末尾，2,752 字节，ResetVector）

固件卷末尾 0x7FFF00 附近为复位向量代码（`90 90 E9 ...`），符合 x86 上电从 4GB-16 处取指的映射方式。

### 3.5 CPU 微码

微码文件 GUID `17088572-377f-44ef-8f4e-b09fff46a070` 在 FV#1 与 DXE 卷内各出现一次（共两份）。解析出 2 条记录：

| CPUID | 更新版本 | 日期（BCD） | Loader | 平台 Flags | 数据长度 | 总长度 |
|---|---|---|---|---|---|---|
| `0x000306A6` | `0x00000004` | 2011-11-14 | 1 | 0x12 | 8,144 | 8,192 |
| `0x000306A9` | `0x00000020` | 2018-04-10 | 1 | 0x12 | 13,264 | 13,312 |

`0x306A6` 为 2011 年的旧版本，`0x306A9` 是 Ivy Bridge 常用 CPUID（2018 年版本）；两者均非当前最新微码。

### 3.6 平台与版本标识

- 机型字符串：`Vostro 270s`、`Inspiron 660s`（同一 Rosa 平台的不同 SKU）。
- Setup 模块内的编译时间：`05/23/2018`、`17:18:25`；另有 AMI 项目代码 `1APTC`。
- `DellTagCheck` 字符串存在，说明 Dell 定制层会检查 SMBIOS/资产标签。
- 仅发现一个以 Dell 命名的 DXE 驱动：`DellBiosDimmLocation`。

## 4. ME 固件（Intel Management Engine）

### 4.1 FPT 与分区

ME 区起点 0x1000，`$FPT` 位于区偏移 0x10。FPT 头部：23 个表项、头部长度 0x20、Flash Cycle 0x10。23 个表项中包含 10 个 flash 分区、12 个 MFS 数据分区条目，以及 1 个头部保留项：

| 分区 | Owner | 偏移 | 大小 | 说明 |
|---|---|---|---|---|
| FOVD | KRID | 0x000400 | 0x0C00 | Flash Overflow Data |
| MDES | MDID | 0x001000 | 0x1000 | Manufacturing Descriptor |
| FCRS | OSID | 0x002000 | 0x1000 | 文件系统/配置 |
| EFFS | OSID | 0x003000 | 0xDC000 | ME 文件系统，含 `$MN2` 清单 |
| GLUT | — | 0x0DF000 | 0x4000 | 引导/工具 |
| LOCL | — | 0x0E3000 | 0x4000 | 本地化/策略 |
| WCOD | — | 0x0E7000 | 0x59000 | ME 代码段 |
| MDMV | — | 0x140000 | 0x40000 | ME 数据/版本区 |
| FTPR | — | 0x180000 | 0xCA000 | ME 主代码（ROM B） |
| NFTP | — | 0x24A000 | 0x25A000 | 恢复/备份代码 |

另外 BIAL、BIEL、BIIS、NVCL、NVCM、NVCP、NVJC、NVKR、NVOS、NVSH、NVTD、PLDM 等表项偏移为 `0xFFFFFFFF`，属于 **MFS 数据分区条目**（内容位于 EFFS 文件系统内，不对应独立 flash 区间）。

### 4.2 版本

`FTPR` 起始处的 `$MN2` 清单版本字段为 **8.1.40.1416**；SPI 镜像中的 ME 区同样为 8.1.40.1416。

### 4.3 ME 更新镜像（1416upd.BIN）

- 大小 7,782,400 字节（0x76C000），以 16 字节前缀 + `$FPT` 开头，分区布局与 SPI 内 ME 区一致（FOVD/MDES/FCRS/EFFS/GLUT/LOCL/WCOD/MDMV/FTPR/NFTP）。
- 与 SPI ME 区前 0x4FF000 字节按 4KB 块比较：1239/1279 块完全相同，差异集中在 FPT 头、EFFS 清单区和 0x4A4000 之后。
- 0x4A4000 之后仍有约 2.9MB 数据，包含大量 4KB 对齐、带 `$MN2` 头的模块；从结构看属于 ME 更新镜像附带的额外模块/备份数据，不属于 FPT 直接寻址的分区。
- 结论：SPI 中已集成 8.1.40.1416，`1416upd.BIN` 是同一版本的 ME 更新包。

## 5. UEFI 胶囊（PS-A13.CAP）

### 5.1 头部

| 字段 | 值 |
|---|---|
| Capsule GUID | `4a3ca68b-7723-48fb-803d-578cc1fec44d` |
| Header Size | 0x1C |
| Flags | `0x00010001` |
| Capsule Image Size | `0x00301000`（3,149,824） |

### 5.2 布局

| 偏移 | 大小 | 内容 |
|---|---|---|
| 0x000–0x01B | 28 | EFI Capsule 头 |
| 0x01C–0x0FFF | 4,068 (0xFE4) | OEM 安全刷写元数据（高熵） |
| 0x1000–0x300FFF | 3,145,728 | BIOS 区，与 PS-A13.BIN 的 0x500000–0x7FFFFF 完全一致 |

`0x1C + 0xFE4 = 0x1000`，即 BIOS 负载按 4KB 边界对齐。前缀头部前 8 字节为 `00 10 58 04 28 02 00 00`（其中第二个 DWORD 为 0x228），其余为高熵数据，含 16 字节类 GUID 字段；未发现 PEM/X.509 证书或 ASN.1 结构，**推测为 RSA 签名/摘要 + OEM 元数据**，但本次未做密码学校验。

已验证：

- `SHA-256(BIOS 区) = 94916c97c571187308dcc5e257026295b1f850263ed3fd5cbf81b8ab5f25abd3`
- CAP 负载与 BIN 的 BIOS 区逐字节相同（`cmp` 级别一致）。

### 5.3 升级链推断

结合 `ub.exe` 分析报告与固件模块：

- `settings.ini` 的 `SecEn=0` 时走 DOS 刷写路径；
- `SecEn=1` 时使用 `PS-A13.CAP`，由 Windows 侧（Dell 更新程序 / UEFI capsule）交给固件；
- BIOS 内 `Capsule` PEIM、`FwCapsuleRecoveryPPI`、`CryptoPei`、`SecFlashUpdDxe`、`SecSMIFlash`、`SMIFlash`、`ReFlash` 共同构成"胶囊解析 → 校验 → SMI 安全刷写 → 失败恢复"链路。

## 6. 安全与兼容性评估

### 6.1 已具备的能力

- **Secure Boot**：`SecureBootMod` 存在，Setup 中有 20 处 Secure Boot 相关字符串。
- **TPM 1.2**：`TcgDxe`、`TCGSmm`、`TcgLegacy`、`AmiTcgPlatformDxe`、`TcgPei` 等完整 TCG 1.2 栈；未发现 Tcg2/TPM 2.0 模块。
- **VT-d / 虚拟化**：Setup 中存在 `VT-d`、`Virtualization` 选项。
- **AMT / MEBx**：`Mebx`、`MebxSetupBrowser`、`AmtWrapperDxe`、`HeciSmm`、`MeFwDowngrade`（ME 降级保护）。
- **存储安全**：`OpalSecurity`（SED/Opal）、`IdeSecurity`（硬盘密码）。
- **安全刷写/恢复**：`SecFlashUpdDxe`、`SecSMIFlash`、`SMIFlash`、`ReFlash`、`Capsule`、`FwCapsuleRecoveryPPI`、`Recovery`。
- **传统兼容**：`CSMCORE`、`TcgLegacy`、`USBINT13`，支持 Legacy/CSM 启动。

### 6.2 风险与局限

1. **ME 版本陈旧**：8.1.40.1416 为 2012 年前后的 ME 8 固件。带 AMT 的 ME 8.x 属于 INTEL-SA-00075（2017 年 AMT 提权漏洞）影响范围；该固件还带 `AmtWrapperDxe`/`Mebx`，说明 AMT 代码路径存在。若机器启用了 AMT，应评估该风险。
2. **部分微码过旧**：`0x306A6` 仅 revision 4（2011-11-14），远低于后续修订，存在已知修复缺失的问题；Ivy Bridge 的 `0x306A9` rev 0x20（2018-04-10）也非最终版本。
3. **仅 TPM 1.2**：无 TPM 2.0/TCG2 模块，无法满足依赖 TPM 2.0 的现代安全启动/设备加密方案。
4. **未见硬件级固件完整性锚点**：按可读的 UI 名称与 GUID 判断，未发现 Intel BIOS Guard / Boot Guard 类模块；固件完整性主要依赖 OEM 安全刷写流程。
5. **CAP 前缀未验证**：本次仅做结构解析，未验证 `PS-A13.CAP` 的签名是否有效，也未验证其对 BIOS 区的实际覆盖范围（前缀高熵区疑似签名/摘要）。
6. **平台定位**：固件同时包含 `Vostro 270s` 与 `Inspiron 660s` 机型标识，说明是 Rosa 平台共用 BIOS；跨机型刷写需确认 Dell ID（`0574`/`0576`）与机型匹配，避免误刷。

## 7. 附录：关键偏移速查

| 项目 | SPI 绝对偏移 |
|---|---|
| Flash Descriptor | 0x000000 |
| ME `$FPT` | 0x001010 |
| ME `FTPR` 起始（`$MN2`） | 0x18101C |
| BIOS 区 `$TAG` | 0x500000 |
| NVRAM FV | 0x510000 |
| 主 FV | 0x550000 |
| LZMA 压缩节区数据 | 0x550069（属性 0x5D，字典 8MB） |
| 微码 RAW 文件（FV#1） | 0x720308 |
| PEI FV | 0x760000 |
| SEC/ResetVector 文件 | 0x7FF540（2752 字节） |
| CAP BIOS 负载 | 0x001000 |
| CAP 安全刷写前缀 | 0x00001C–0x000FFF |

## 8. 参考与复现

```bash
cd /home/dsy/Projects/temp/bios-upgrade-ub
python3 fw_parse.py overlay/entry13.bin > fw_bios.json
python3 fw_deep.py  overlay/entry13.bin > fw_deep.txt
python3 fw_parse.py overlay/entry12.bin   # ME
python3 fw_parse.py overlay/entry14.bin   # Capsule
```

> 注：`fw_deep.py` 使用 `uefi_firmware` 的 `efi_compressor` 完成 Tiano 解压；LZMA 节区使用 Python 标准库 `lzma` 的 RAW 模式解析。所有结论均来自静态数据，未在真机或模拟器中执行固件。
