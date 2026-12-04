# ret2win 栈溢出练习记录（~/tmp）

> 源码随笔记收录：`vuln.c`（漏洞程序）、`gen.py`（payload 生成）。编译产物 `vuln`、`payload.bin` 不入库，按下面的命令可自行复现。

## 结论
`/home/dsy/tmp` 下的 `vuln` / `gen.py` / `payload.bin` 是一个最小化的 **ret2win 栈溢出** demo，利用成功：
运行 `./vuln < payload.bin` 输出 `>>> win() 被执行：控制流被劫持了！<<<`。

## 时间线（zsh history + 文件 mtime）
| 时间 | 动作 |
|---|---|
| 14:49:15 | `cd tmp` |
| 14:49:30 | `nano vuln.c`（写漏洞程序，mtime 14:49） |
| 14:50:10 | `gcc -O0 -g -fno-stack-protector -fno-omit-frame-pointer -no-pie vuln.c -o vuln`（mtime 14:50） |
| 14:50:35 | `objdump -d vuln \| sed -n '/<vulnerable>:/,/ret/p'` 看栈帧 |
| 14:51:00 | `nm vuln \| grep ' win'` → `0x401156` |
| 14:51:09 | `nano gen.py` |
| 14:51:35 | 第一次 `python3 gen.py` + `./vuln < payload.bin`（推测偏移写错，失败） |
| 14:53:49 | 改 `gen.py`（mtime 14:54） |
| 14:54:36 | 重新生成 payload（mtime 14:54，32 字节）并运行成功 |
| 14:56:33 | `node`（交互式，与本题无关） |
| 15:06:59 | `whereis ./gen.py` → 无输出 |
| 15:07:34 | `realpath ./gen.py` → `/home/dsy/tmp/gen.py` |

## 技术要点
- 栈帧：`sub $0x10,%rsp`，`lea -0x10(%rbp)` 是 buf，所以 buf 16 字节 + saved rbp 8 字节 = **返回地址偏移 24**。
  `-fno-omit-frame-pointer` 保证了 saved rbp 存在，否则偏移会是 16。
- 地址写死 `0x401156` 能成立是因为 `-no-pie`（`nm` / `objdump` 实测该符号就在 0x401156）。
- `read(0, buf, 64)` 允许越界写，`payload = b'A'*24 + p64(win)` 正好覆盖返回地址；文件 32 字节 < 64，合法。
- `printf("%s")` 会一直打印到 `\0`，payload 末尾地址的高位字节是 0，所以输出刚好截断，没崩溃。

## 实测边界（不同输入长度）
| 输入 | 覆盖范围 | 结果 |
|---|---|---|
| 16B | 仅 buf | 正常返回 main，exit 0（`printf` 无 `\0`，会继续打印栈上残留字节） |
| 24B | buf + saved rbp | 正常返回 main，exit 0（ret 用的 rsp 仍有效，ret 地址未被改） |
| 25B | + 返回地址第 1 字节 | SIGSEGV（exit 139） |
| 32B | + 完整返回地址 = win | 跳转 `win()`，利用成功 |

ELF 类型：`EXEC`（非 PIE），入口 0x401070；`win`/`vulnerable`/`main` = 0x401156 / 0x401173 / 0x4011af。

## 一个易错点
`whereis` 只按 **命令名** 在标准目录/PATH 中查找，不接受 `./xxx` 这种路径，所以对 `./gen.py` 必然无输出；查文件真实路径应该用 `realpath` 或 `ls -l`。
