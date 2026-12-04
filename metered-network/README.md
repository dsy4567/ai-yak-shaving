# 按流量计费（metered）标记与本机响应情况

环境：Debian 13 (trixie) + GNOME 48 + NetworkManager

## 如何标记

```bash
nmcli connection modify <连接名> connection.metered yes
```

对当前活动连接即时生效（`nmcli -f GENERAL.METERED device show wlp3s0` 会立刻变），无需重连；
但标记按「连接配置」存储，切换到别的网络需要另设。

## 机制

NetworkManager 通过 D-Bus `GetMetered` 暴露该状态 → GLib `GNetworkMonitor::network-metered`
（本机后端 `GNetworkMonitorNM`，实测返回 `True`）。只有主动查询该属性的应用才会响应，
它不是一个全局流量闸门。

## 本机确实会响应的组件

| 组件 | 行为 | 备注 |
| --- | --- | --- |
| gnome-software 48.3 | 暂停自动检查/下载更新，界面显示 "Not getting updates on metered network" | 二进制内含 `GS_UPDATES_PAUSED_BANNER_FLAGS_METERED`；GNOME 偏好里也写明「计费网络/省电模式下暂停自动更新」 |
| flatpak（经 GNOME 软件触发） | 跟随 gnome-software 一起暂停 | flatpak CLI 自身不判断 metered；flathub 为 system remote |
| Evolution Data Server（Evolution / 在线账户的日历、通讯录、邮件） | 每个数据源有 `enabled-on-metered-network` 开关 | 默认仍允许在计费网络刷新，需手动关才省流量 |
| PackageKit 守护进程 | 引用了该 API | Debian 下 apt 主链路不依赖它 |
| Qt6 应用（QGlib networkinformation 插件） | 理论上可读取 | 实际应用很少用 |

## 明确不响应、在热点上照样跑流量的

- **unattended-upgrades 2.12 + apt-daily / apt-daily-upgrade.timer**：已启用，
  `/etc/apt/apt.conf.d/20auto-upgrades` 为 `Update-Package-Lists "1"` / `Unattended-Upgrade "1"`，
  会自动刷新索引并下载安装安全更新。这是最大的一处「漏流量」。
- fwupd 2.0.20：无 metered 判断（`fwupd-refresh.timer` 已启用，但只抓元数据）。
- flatpak CLI 手动 `flatpak update`、snap、Firefox/Chrome、Steam、Docker、Tailscale、NTP、各类下载器。

## 若要真正省流量

```bash
# 关闭 apt 自动下载安装（保留仅通知/手动）
sudo dpkg-reconfigure unattended-upgrades
# 或直接改 20auto-upgrades 里的 Unattended-Upgrade 为 "0"
```

GNOME 软件侧无需改动，计费网络下会自动暂停。
