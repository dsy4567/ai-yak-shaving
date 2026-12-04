#!/usr/bin/env python3
"""Waydroid 一键安装脚本（Debian 13 trixie / GNOME Wayland / GAPPS 离线镜像）

前提：
  - 免密 sudo（脚本内所有提权操作用 sudo -n）
  - 镜像 zip 放在本脚本同级的 images/ 目录
  - 桌面为 Wayland 会话

用法：
  ./setup_waydroid.py              # 完整流程
  ./setup_waydroid.py --dry-run    # 只打印将要执行的操作
  ./setup_waydroid.py --force      # 重新解压镜像并重新 init
  ./setup_waydroid.py --skip-session   # 只装到 init，不启动图形会话
"""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
IMAGES_SRC = HERE / "images"
LOG_DIR = HERE / "logs"
TARGET_IMAGES = Path("/etc/waydroid-extra/images")

# 官方 OTA 镜像（sha256 来自 https://ota.waydro.id）
IMAGES = [
    {
        "glob": "lineage-20.0-*-GAPPS-waydroid_x86_64-system.zip",
        "sha256": "1d79df0b17ab8f79d66fd3b5f94500cc02f1abe149cf8caa391380092ede6e2a",
        "out": "system.img",
        "min_size": 1_000_000_000,
    },
    {
        "glob": "lineage-20.0-*-MAINLINE-waydroid_x86_64-vendor.zip",
        "sha256": "91663c337013145208b6c533d7e1fa2a915a9864ddc8fc56966f40cd759648ac",
        "out": "vendor.img",
        "min_size": 400_000_000,
    },
]

MODPROBE_CONF = Path("/etc/modprobe.d/waydroid.conf")
MODULES_LOAD_CONF = Path("/etc/modules-load.d/waydroid.conf")
MODPROBE_CONTENT = 'options binder_linux devices="anbox-binder,anbox-vndbinder,anbox-hwbinder"\n'
MODULES_LOAD_CONTENT = "binder_linux\n"
BINDER_NODES = [Path("/dev/anbox-binder"), Path("/dev/anbox-vndbinder"), Path("/dev/anbox-hwbinder")]
WAYDROID_CFG = Path("/var/lib/waydroid/waydroid.cfg")

DRY = False


def log(msg):
    print(msg, flush=True)


def step(title):
    log(f"\n=== {title}")


def die(msg, hint=None):
    print(f"\n[失败] {msg}", file=sys.stderr)
    if hint:
        print(f"[提示] {hint}", file=sys.stderr)
    sys.exit(1)


def run(cmd, *, check=True, capture=False, sudo=False):
    """执行命令；sudo=True 时自动加 sudo -n（免密）"""
    argv = (["sudo", "-n"] + cmd) if sudo else cmd
    log("  $ " + " ".join(argv))
    if DRY:
        return subprocess.CompletedProcess(argv, 0, "", "")
    try:
        return subprocess.run(
            argv,
            check=check,
            text=True,
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.PIPE if capture else None,
        )
    except FileNotFoundError:
        die(f"命令不存在：{argv[0]}")
    except subprocess.CalledProcessError as e:
        detail = ""
        if capture and e.stderr:
            detail = e.stderr.strip()
        die(f"命令失败（退出码 {e.returncode}）：{' '.join(argv)}", detail or None)


def write_root_file(path: Path, content: str):
    log(f"  $ sudo tee {path}")
    if DRY:
        return
    subprocess.run(["sudo", "-n", "tee", str(path)], input=content, text=True,
                   stdout=subprocess.DEVNULL, check=True)
    subprocess.run(["sudo", "-n", "chmod", "644", str(path)], check=True)


def sha256sum(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def check_env():
    step("环境检查")
    if sys.platform != "linux":
        die("仅支持 Linux")
    if not DRY:
        r = subprocess.run(["sudo", "-n", "true"], capture_output=True)
        if r.returncode != 0:
            die("sudo 无法免密执行", "配好 NOPASSWD 或改用交互式流程（安装流程.md）")
    if not Path("/proc/filesystems").exists():
        die("找不到 /proc/filesystems")
    wayland = bool(os.environ.get("WAYLAND_DISPLAY"))
    log(f"  Wayland 会话：{'是' if wayland else '否（图形会话将无法启动，但安装可继续）'}")
    if shutil.disk_usage("/").free < 8 * 1024**3:
        die("根分区可用空间不足 8 GB")
    if not shutil.which("unzip"):
        die("缺少 unzip", "sudo apt install unzip")


def install_packages():
    step("安装 waydroid 及依赖")
    r = run(["apt-get", "install", "-y", "waydroid"], check=False, sudo=True)
    if not DRY and r.returncode != 0:
        log("  默认源安装失败，尝试显式指定 trixie-backports")
        run(["apt-get", "install", "-y", "-t", "trixie-backports", "waydroid"], sudo=True)
    if not DRY:
        v = run(["waydroid", "-V"], capture=True, check=False)
        log(f"  waydroid 版本：{(v.stdout or '').strip()}")


def configure_binder():
    step("配置 binder 节点（本机内核无 binderfs）")
    if not DRY and all(n.exists() for n in BINDER_NODES):
        log("  节点已存在，跳过")
        return
    write_root_file(MODPROBE_CONF, MODPROBE_CONTENT)
    write_root_file(MODULES_LOAD_CONF, MODULES_LOAD_CONTENT)
    run(["modprobe", "-r", "binder_linux"], check=False, sudo=True)
    run(["modprobe", "binder_linux"], sudo=True)
    if DRY:
        return
    missing = [str(n) for n in BINDER_NODES if not n.exists()]
    if missing:
        dmesg = run(["dmesg"], capture=True, check=False).stdout or ""
        die(f"未生成 binder 节点：{', '.join(missing)}",
            "检查 dmesg 中 binder 相关报错；若模块已被占用，重启后再跑本脚本\n" + dmesg[-800:])
    log("  binder 节点就绪：" + ", ".join(n.name for n in BINDER_NODES))


def stage_images(force: bool):
    step("校验并放置 Android 镜像")
    zips = []
    for spec in IMAGES:
        matches = sorted(IMAGES_SRC.glob(spec["glob"]))
        if not matches:
            die(f"images/ 下找不到 {spec['glob']}", "把官网下载的 zip 放进 images/")
        zips.append((matches[-1], spec))

    for path, spec in zips:
        size = path.stat().st_size
        log(f"  校验 {path.name}（{size / 1024**3:.2f} GiB）")
        digest = sha256sum(path)
        if digest != spec["sha256"]:
            die(f"{path.name} 校验失败", f"实际 sha256: {digest}")

    tgt = TARGET_IMAGES
    ready = all((tgt / spec["out"]).exists() and (tgt / spec["out"]).stat().st_size >= spec["min_size"]
                for _, spec in zips)
    if ready and not force:
        log(f"  {tgt} 已有完整镜像，跳过解压（--force 可强制重放）")
        return

    run(["mkdir", "-p", str(tgt)], sudo=True)
    for path, _ in zips:
        run(["unzip", "-o", "-q", str(path), "-d", str(tgt)], sudo=True)
    if not DRY:
        for _, spec in zips:
            img = tgt / spec["out"]
            if not img.exists():
                die(f"解压后缺少 {img}", "检查 zip 内容是否为 system.img / vendor.img")
            log(f"  {img}  {img.stat().st_size / 1024**3:.2f} GiB")


def init_waydroid(force: bool):
    step("初始化 Waydroid")
    if WAYDROID_CFG.exists() and not force:
        log("  已初始化，跳过（--force 可重新初始化）")
        return
    run(["waydroid", "init"] + (["-f"] if force else []), sudo=True)


def session_running() -> bool:
    r = run(["waydroid", "status"], capture=True, check=False)
    return "RUNNING" in (r.stdout or "")


def start_session(timeout=180):
    step("启动 Waydroid 会话")
    if session_running():
        log("  会话已在运行")
        return
    LOG_DIR.mkdir(exist_ok=True)
    logfile = (LOG_DIR / "session.log").open("w")
    log(f"  $ waydroid session start（日志：{logfile.name}）")
    if DRY:
        return
    subprocess.Popen(["waydroid", "session", "start"], stdout=logfile,
                     stderr=subprocess.STDOUT, start_new_session=True)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if session_running():
            log("  会话已就绪")
            return
        time.sleep(2)
    die("等待会话启动超时", "看 logs/session.log 和 waydroid log")


def detect_screen():
    """从 DRM 读已连接显示器的首选分辨率，失败则返回 None"""
    for status in sorted(Path("/sys/class/drm").glob("card*-*/status")):
        try:
            if status.read_text().strip() != "connected":
                continue
            mode = (status.parent / "modes").read_text().split("\n")[0].strip()
            w, h = mode.split("x")
            return int(w), int(h)
        except (OSError, ValueError):
            continue
    return None


def tune(height_offset=32, resolution=None, restart_after=True):
    step("基础调优（全屏分辨率 / 时区）")
    screen = detect_screen() or (1920, 1080)
    log(f"  显示器分辨率：{screen[0]}x{screen[1]}")
    if resolution:
        w, h = resolution
    else:
        # 最大化后窗口顶到 GNOME 顶栏下方，可用高度要减去顶栏（默认 32）
        w, h = screen[0], screen[1] - height_offset
    log(f"  Android 显示分辨率设为 {w}x{h}（高度已扣掉顶栏 {0 if resolution else height_offset}px）")

    tasks = [
        (["waydroid", "shell", "setprop", "persist.sys.timezone", "Asia/Shanghai"], True),
        (["waydroid", "prop", "set", "persist.waydroid.width", str(w)], False),
        (["waydroid", "prop", "set", "persist.waydroid.height", str(h)], False),
    ]
    changed = False
    for cmd, warn_only in tasks:
        r = run(cmd, capture=True, check=False)
        if not DRY and r.returncode != 0:
            log(f"  [警告] 执行失败（不影响使用）：{' '.join(cmd)}")
        elif not warn_only:
            changed = True

    if changed and restart_after:
        # 分辨率属性在会话启动时才生效，重启一次会话
        log("  重启会话使分辨率生效")
        run(["waydroid", "session", "stop"], check=False)
        start_session()
        log("  GNOME 不会自动最大化窗口：首次打开按 Super+↑；"
            "要每次自动铺满需装 Window Rules 扩展（class=Waydroid → 最大化）")
        log("  若最大化后底部导航栏仍被裁，把 --height-offset 调大（有标题栏时约 69）")


def main():
    global DRY
    ap = argparse.ArgumentParser(description="Waydroid 一键安装（离线 GAPPS 镜像）")
    ap.add_argument("--dry-run", action="store_true", help="只打印命令，不执行")
    ap.add_argument("--force", action="store_true", help="强制重新解压镜像并重新 init")
    ap.add_argument("--skip-session", action="store_true", help="不启动图形会话")
    ap.add_argument("--no-tune", action="store_true", help="跳过时区/分辨率调优")
    ap.add_argument("--height-offset", type=int, default=32,
                    help="Android 显示高度扣减量，默认 32（GNOME 顶栏）；有标题栏时用 69")
    ap.add_argument("--resolution", metavar="WxH",
                    help="手动指定 Android 分辨率，如 1920x1048，优先于自动计算")
    args = ap.parse_args()
    DRY = args.dry_run

    resolution = None
    if args.resolution:
        try:
            w, h = args.resolution.lower().split("x")
            resolution = (int(w), int(h))
        except ValueError:
            die(f"--resolution 格式错误：{args.resolution}", "示例：1920x1048")

    check_env()
    install_packages()
    configure_binder()
    stage_images(args.force)
    init_waydroid(args.force)

    if args.skip_session:
        log("\n完成（已跳过启动会话）。之后执行：waydroid session start & waydroid show-full-ui")
        return

    start_session()
    if not args.no_tune:
        tune(height_offset=args.height_offset, resolution=resolution)

    log("\n全部完成。启动界面：waydroid show-full-ui")
    log("装 APK：waydroid app install xxx.apk")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n已中断", file=sys.stderr)
        sys.exit(130)
