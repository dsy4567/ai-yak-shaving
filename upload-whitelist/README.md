# upload-whitelist

本仓库的「哪些内容可以公开」的规则与勾选工具。

- `build.py` —— 规则表 + 扫描器，运行后生成 `index.html`
- `index.html` —— 单文件交互页，离线可用；由 `build.py` 本地生成，不进入公开仓库

## 判定口径

| 类别 | 收录 | 不收录 |
| --- | --- | --- |
| 逆向 / 安全 | 结论性报告（md） | 脚本、样本、dump、反汇编全文 |
| 技术折腾 | 文档 + 可复现脚本 | 备份镜像、日志、浏览器 profile |
| 内容整理 | 自写分析、抓取脚本、索引 | 歌词、热评、转载新闻、音频 |
| 个人数据 | —— | 全部，脱敏后再评估 |
| 低价值 | —— | 空目录、缓存、压缩包、第三方工具 |

三条例外原则：

1. 与本人直接相关的一律不收（判据是能否定位到具体的人、学校、设备、消费记录）
2. 逆向类只收结论，脚本即使无害也不收
3. 可从互联网重新获取的正文不收，避免版权问题与无意义体积

## 重新生成

```bash
python3 upload-whitelist/build.py
```

改规则只需编辑 `build.py` 顶部的 `GROUPS` / `ENTRIES`：每个条目声明 `group`、`verdict`、`note` 和若干子项（`S(key, label, patterns, default)`），`patterns` 按顺序匹配，先命中先归属；未命中的文件归入「未归类文件」，默认不勾选。

`verdict` 取值：`upload` 建议收录、`hold` 待脱敏、`skip` 暂不收录、`low` 不收录。只有子项的 `default=True` 才默认勾选，与 `verdict` 无关。

## 同步到公开仓库

`sync.py` 复用上面的规则引擎，把选中的文件镜像到 `~/Projects/temp-public`（可用 `--public` 指定）。

```bash
python3 upload-whitelist/sync.py                     # 只对账，不写文件
python3 upload-whitelist/sync.py --apply             # 复制新增/修改，删除已不在选择集的受管文件
python3 upload-whitelist/sync.py --apply --commit    # 再提交（默认不 push，需要时加 --push）
python3 upload-whitelist/sync.py --from-rules        # 忽略 selection.txt，用规则默认勾选
```

选择集默认取 `.backup/selection.txt`；报告里的「规则默认但未选」列出规则已覆盖但清单没勾的文件，用于发现清单过期。

### 提交前检查

`--apply --commit` 只保证文件与门禁通过，不判断叙述是否过期。每次提交前手动确认根目录 `README.md`：

- 「目录索引」是否已包含本次新增 / 改名的目录；
- 各行的收录状态（已收录 / 部分收录 / 未收录 / 待脱敏）是否仍准确；
- 受本次改动影响的条目描述、分组说明与「未收录的判定口径」是否已同步。

### 占位符与隐私门禁

- 文件名含 `.private.` 的一律不发布（硬编码，不受规则表影响）。
- 各目录的 `敏感信息.private.md` 用三列表格登记 `占位符 | 真实值 | 发布值`；`.md` 发布前会把 `{{KEY}}` 替换成发布值，正文里裸写真实值也会被兜底替换并告警。
- 门禁阻断：手机号、邮箱、MAC、私网 IP、映射表真实值；仅告警：绝对家目录、`账号@主机`（`--strict` 时也阻断）。
- 误报登记到 `privacy-allowlist.private.txt`，格式 `相对路径 : 规则名`。

## 页面用法

勾选后点「生成清单」，可切换分组清单 / 纯路径两种格式，复制后回传即可。选择会存在 localStorage，重开页面保留。

拿到纯路径清单后，可用 `tar -czf ../upload.tar.gz -T 清单文件` 打包，或按清单逐个复制到干净目录再提交。
