# HSI 平台安全评估（Vostro 270s）

- 报告来源：`fwupdmgr security` / `fwupdmgr security --report`，生成于 2026-11-13 22:37，fwupd 2.0.20
- 硬件：Dell Vostro 270s，i5-3570（Ivy Bridge，2012），Debian 13 trixie
- 结论：**HSI:0!**

## 1. HSI 是什么

HSI（Host Security ID）是 fwupd 给"平台固件安全能力"打的等级分，范围 HSI:0 ~ HSI:5+。

打分是**逐级累加、必须整级通过**：

- 每一项测试有通过/失败两种结果；
- 只有 HSI-1 的**全部**测试通过，分数才是 1；HSI-1 全过且 HSI-2 全过才是 2，以此类推；
- 后缀 `!` 表示存在 critical 级别的失败项。

所以 HSI:0 不等于"机器被入侵"，而是"这台机器在固件层面不具备任何一项可被验证的现代安全基线"。对 2012 年的机器来说，这个分数基本是出厂设定。

## 2. 逐项解读

按"能不能改"分成三类。

### A. 硬件年代决定，改不了（占比最大）

| 测试 | 报告 | 原因 |
|---|---|---|
| TPM v2.0 | 未找到 | 该平台最多 TPM 1.2（见本目录《BIOS固件分析报告》：固件只有 TPM 1.2 模块，无 Tcg2），fwupd 的 HSI 只认 TPM 2.0 |
| Intel BootGuard | 未支持 | 第 4 代酷睿（Haswell）起才有，Ivy Bridge 无 |
| CET（控制流保护） | 未支持 | 11 代酷睿（Tiger Lake）起 |
| SMAP（内核访问用户内存限制） | 未支持 | Broadwell 起；Ivy Bridge 只有 SMEP |
| 加密内存（TME） | 未支持 | 10 代酷睿起 |
| UEFI 内存保护 | 未启用 | 需要固件提供 EFI 内存属性表（NX/只读页隔离），2018 年后固件才普遍支持 |
| Pre-boot DMA 保护 | 未启用 | 需要固件在 OS 加载前就启用 VT-d 的 DMA remapping，老固件只在 OS 起来后才启用；台式机没有 Thunderbolt，实际风险低 |

### B. 固件层，理论可改但基本改不动

| 测试 | 报告 | 含义 |
|---|---|---|
| UEFI Secure Boot | 未启用 | 固件支持（`SecureBootMod` 存在），但当前关闭 |
| UEFI Platform Key | 未验证 | 处于 Setup Mode：PK 未安装或不是受信 CA 签发。与上一条互为因果 |
| UEFI Bootservice Variables | 已锁定 | 这一项是好的：运行时变量被锁，不可被 OS 改写 |
| Firmware BIOS Region | 未锁定 | SPI BAR 未锁，**OS 层（root）可直接写 BIOS 区**，这是本报告里最实质的风险 |
| 固件写保护锁 | 未启用 | SMM/FLOCKDN 一类的写保护锁未生效，配合上一条等于"root 可刷固件" |
| BIOS Firmware Updates | 未启用 | 没有 ESRT 表 + 胶囊更新通道，fwupd 无法刷 BIOS。你的 Dell `.CAP` 是 OEM 自有封装，虽然内含标准 EFI 胶囊头，但没有 ESRT 条目，fwupd 不认 |
| Suspend To RAM / To Idle | 已启用 / 未启用 | fwupd 认为 S3 深睡眠不安全（内存明文驻留、可被冷启动/DMA 攻击），希望默认用 s2idle。台式机意义不大 |

指标解读提示：`固件写保护：Pass（未启用）` 与 `固件写保护锁：Fail（未启用）` 两条中文措辞互相矛盾，是 fwupd 本地化把 `not-supported` / `not-enabled` 都译成"未启用"导致的。看原始枚举值请用 `fwupdmgr security --json`。

### C. 系统层，可以自己改

| 测试 | 报告 | 含义 |
|---|---|---|
| Linux Swap | 未加密 | swap 明文落盘，其中可能有内存残留（含密钥）。**这是最容易落地的一项** |
| Linux Kernel Lockdown | 未启用 | 未启用 lockdown 时，root 可通过 `/dev/mem`、`kexec` 等直接改内核/固件 |
| Firmware Updater Verification | 未污染 | 好：fwupd 守护进程没被篡改 |
| Linux Kernel Verification | 未污染 | 好：内核没被 taint |
| UEFI db | 已验证 | db 里的签名证书链现在能验证到受信 CA |

事件日志那一条（2026-08-18，UEFI db 从未验证→已验证）说明那次升级后 db 被写入了微软的 KEK/db 证书；但因为 PK 缺失、Secure Boot 关闭，**db 目前并不生效**。

## 3. 实际风险排序（家用台式机威胁模型）

1. **物理接触者**：机箱打开、拆硬盘、或用 USB 启动。无 Secure Boot + 无 BIOS 密码 = 可植入引导层后门。
2. **root 提权后持久化**：BIOS 区可写 + 写保护锁未开 → 刷入恶意固件，重装系统也无法清除。这是 HSI 0 分里唯一"真实且可利用"的项。
3. **磁盘被拆走**：swap 未加密、根分区若也未加密则全盘暴露。
4. 远程攻击者：**与 HSI 无关**，取决于 OS 补丁、浏览器、暴露的服务。

另外，本目录《BIOS固件分析报告》里提到 ME 8.1.40.1416 与旧微码，这类固件漏洞 HSI 不覆盖，但也不影响上面的排序。

## 4. 建议（按性价比）

明确一点：**这台机器 HSI 分数上不去**。HSI-1 需要同时满足 TPM 2.0、PK、BIOS 区锁定、写保护锁、胶囊更新、Secure Boot —— 前五项里至少三项硬件/固件根本不具备，所以即便开了 Secure Boot 仍是 0 分。不要为了分数折腾。

值得做的，按顺序：

1. **加密 swap**（半小时内可完成）
   - 方案一：`systemd-zram-generator` 用 zram 替代 swap 分区；
   - 方案二：`/etc/crypttab` 加一条 `cryptswap /dev/xxx /dev/urandom swap,cipher=aes-xts-plain64`。
2. **开启 kernel lockdown**（低成本）
   - 内核参数加 `lockdown=confidentiality`；
   - 先确认不依赖未签名内核模块（VirtualBox、nvidia 等会冲突），并用 `cat /sys/kernel/security/lockdown` 验证。
3. **物理层加固**：BIOS 设管理员密码、机箱挂锁、禁用 USB 启动（Setup 里有）。
4. **Secure Boot：可选，收益低于成本**
   - 先确认是否 UEFI 启动：`[ -d /sys/firmware/efi ] && echo UEFI || echo Legacy`；
   - 若为 Legacy（BIOS 模式装机的 Debian 很可能是），要转 UEFI 得建 ESP、装 `grub-efi-amd64`、改引导项，收益仅仅是"阻断 evil maid 类攻击"，且仍然 0 分；
   - 若已是 UEFI：进 Setup → Secure Boot → 恢复出厂密钥（Restore Factory Keys，装入 PK/KEK/db）→ 开启 Secure Boot。注意 `db` 已有微软证书，Debian 的 shim 应能正常引导。
5. **顺手检查 Setup 里的 "Firmware Update" 开关**：如果 A13 真的提供了 BIOS 胶囊更新开关，打开它可以让 `BIOS Firmware Updates` 一项变绿（仍不足以加分，但能让固件更新走签名校验通道）。
6. **BIOS 区写保护**：需要芯片组 PRR/FLOCKDN，用户侧无解；只能靠"不给 root"与物理隔离。也不要试图用 CH341A 改固件来关这项，成本与风险不成比例。

## 5. 可以自己复核的命令

```bash
fwupdmgr security --json            # 看原始枚举值，排除本地化误导
sudo dmidecode -t 1 -t 2            # 确认机型/固件版本
[ -d /sys/firmware/efi ] && echo UEFI || echo Legacy
ls /sys/class/tpm 2>/dev/null       # 有没有 TPM 设备节点
cat /proc/swaps; swapon --show
cat /sys/kernel/security/lockdown
```

## 6. 与其他分析的关系

- 与本目录《BIOS固件分析报告》结论一致：无 TPM 2.0、有 Secure Boot 模块、胶囊为 Dell 私有封装（因此 fwupd 报"未启用"）。
- 与《隐藏调优设置分析》结论一致：BIOS 写保护主要落在 Descriptor `FLREG/FLMSTR` 与 PRR 层，软件侧无法打开，属于"出厂如此"。
