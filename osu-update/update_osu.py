#!/usr/bin/env python3
"""osu!lazer (AppImage) + 规则集更新脚本。

用法:
    python3 update_osu.py --check       # 只检查，不下载；有更新时退出码 1
    python3 update_osu.py               # 更新全部
    python3 update_osu.py --only osu    # 只更新 osu
    python3 update_osu.py --channel lazer   # 改用稳定版通道

配置：脚本顶部 DEFAULT_CONFIG，或用 --config 指定 JSON 文件覆盖（浅合并）。
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

API = "https://api.github.com"
UA = "osu-update-script/1.0"
VERSION_RE = re.compile(r"20\d{2}\.\d{3,4}\.\d{1,3}(?:\.\d+)?")
CHUNK = 1 << 20

DEFAULT_CONFIG = {
    "osu": {
        "repo": "ppy/osu",
        "channel": "tachyon",          # tachyon(最新) / lazer(稳定)
        "asset": r"^osu\.AppImage$",
        "target": "/data/dsy/appimage/osu.AppImage",
        "backup_dir": "/data/dsy/appimage/backup",
    },
    "ruleset_dir": "/data/dsy/dsy.local.share.osu/rulesets",
    "rulesets": [
        {
            "name": "Rush",
            "repo": "Beamographic/rush",
            "asset": r"osu\.Game\.Rulesets\.Rush\.dll$",
        },
        {
            "name": "Sentakki",
            "repo": "LumpBloom7/sentakki",
            "asset": r"osu\.Game\.Rulesets\.Sentakki\.dll$",
            "localization": r"sentakki-language-pack\.zip$",
        },
        {
            "name": "Tau",
            "repo": "taulazer/tau",
            "asset": r"osu\.Game\.Rulesets\.Tau\.dll$",
            "localization": r"Locali[sz]ations\.zip$",
        },
    ],
    "localization_cultures": ["zh*"],   # 只解压匹配的语言目录，[] 表示全部
    "backup_keep": 1,
    "state_file": str(Path(__file__).resolve().parent / "state.json"),
}


# --------------------------------------------------------------------------- 工具

def log(msg: str = "") -> None:
    print(msg, flush=True)


def parse_version(text: str | None) -> tuple[int, ...] | None:
    """从版本字符串中取出数字元组，用于比较。"""
    if not text:
        return None
    m = VERSION_RE.search(text)
    if not m:
        return None
    parts = m.group(0).split(".")
    return tuple(int(p) for p in parts[:3])


def dll_version(path: Path) -> str | None:
    """粗略读取 .NET 程序集版本（二进制中的 20xx.xxx.x 字符串）。"""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    m = VERSION_RE.search(data.decode("latin-1", "ignore"))
    return m.group(0) if m else None


def ini_version(ini: Path) -> str | None:
    try:
        for line in ini.read_text(errors="ignore").splitlines():
            key, _, value = line.partition("=")
            if key.strip().lower() == "version":
                return value.strip()
    except OSError:
        pass
    return None


def load_state(path: Path) -> dict:
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False))
    os.replace(tmp, path)


def gh_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "application/vnd.github+json",
    })
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def pick_asset(release: dict, pattern: str) -> dict | None:
    regex = re.compile(pattern, re.IGNORECASE)
    for asset in release.get("assets", []):
        if regex.search(asset["name"]):
            return asset
    return None


def latest_release(repo: str, channel: str | None = None) -> dict:
    releases = gh_json(f"{API}/repos/{repo}/releases?per_page=30")
    for rel in releases:
        tag = rel.get("tag_name", "")
        if channel == "tachyon":
            if tag.endswith("-tachyon"):
                return rel
        elif channel == "lazer":
            if not rel.get("prerelease"):
                return rel
        else:
            return rel
    raise SystemExit(f"未找到 {repo} 的可用 release（channel={channel}）")


def download(asset: dict, dest: Path, mirror: str | None, sha256: str | None) -> None:
    """下载 release 资源。直连 github.com 失败时回退到 API 资源地址。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    log(f"  下载 {dest.name} ...")

    browser_url = asset["browser_download_url"]
    candidates = [(f"{mirror.rstrip('/')}/{browser_url}" if mirror else browser_url, {})]
    if asset.get("url"):
        candidates.append((asset["url"], {"Accept": "application/octet-stream"}))

    digest = hashlib.sha256()
    error: Exception | None = None
    for url, extra_headers in candidates:
        for attempt in range(1, 3):
            digest = hashlib.sha256()
            done = 0
            started = time.time()
            last = 0.0
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA, **extra_headers})
                with urllib.request.urlopen(req, timeout=15) as resp, open(dest, "wb") as fh:
                    total = int(resp.headers.get("Content-Length") or 0)
                    while chunk := resp.read(CHUNK):
                        fh.write(chunk)
                        digest.update(chunk)
                        done += len(chunk)
                        now = time.time()
                        if now - last > 0.5:
                            last = now
                            speed = done / max(now - started, 0.001) / 1024 / 1024
                            pct = f"{done * 100 / total:5.1f}%" if total else f"{done / 1024 / 1024:6.1f}MB"
                            sys.stdout.write(f"\r  {pct}  {done / 1024 / 1024:6.1f}MB  {speed:5.1f}MB/s")
                            sys.stdout.flush()
                error = None
                break
            except (urllib.error.URLError, OSError, http.client.HTTPException) as exc:
                dest.unlink(missing_ok=True)
                error = exc
                if attempt == 1:
                    log(f"\n  下载中断（{exc}），2s 后重试 ...")
                    time.sleep(2)
        if error is None:
            break
        log("  切换备用下载地址 ...")
    if error is not None:
        raise SystemExit(f"下载失败: {error}")
    log()
    if sha256 and digest.hexdigest() != sha256:
        dest.unlink(missing_ok=True)
        raise SystemExit(f"校验失败: {dest.name} sha256 不匹配")
    if sha256:
        log("  sha256 校验通过")


def prune_backups(folder: Path, prefix: str, keep: int) -> None:
    if keep <= 0:
        return
    files = sorted(folder.glob(prefix + ".*"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[keep:]:
        old.unlink(missing_ok=True)


def install(src: Path, dst: Path, backup_dir: Path, old_version: str | None,
            keep: int, backup: bool, mode: int | None = None) -> None:
    if backup and dst.exists():
        backup_dir.mkdir(parents=True, exist_ok=True)
        bak = backup_dir / f"{dst.name}.{old_version or 'old'}"
        shutil.copy2(dst, bak)
        prune_backups(backup_dir, dst.name, keep)
        log(f"  已备份旧版 -> {bak}")
    if mode is None:
        mode = dst.stat().st_mode & 0o777 if dst.exists() else 0o644
    os.replace(src, dst)
    os.chmod(dst, mode)


def ensure_not_running(pattern: str, force: bool) -> None:
    try:
        out = subprocess.run(["pgrep", "-af", pattern], capture_output=True, text=True)
    except FileNotFoundError:
        return
    if out.stdout.strip() and not force:
        raise SystemExit(f"检测到相关进程正在运行，请先退出（或加 --force）:\n{out.stdout.strip()}")


# --------------------------------------------------------------------------- 更新项

def update_osu(cfg: dict, state: dict, args, mirror: str | None) -> bool:
    osu_cfg = cfg["osu"]
    target = Path(osu_cfg["target"])
    rel = latest_release(osu_cfg["repo"], osu_cfg["channel"])
    asset = pick_asset(rel, osu_cfg["asset"])
    if not asset:
        raise SystemExit(f"release {rel['tag_name']} 中没有匹配 {osu_cfg['asset']} 的资源")

    installed = state.get("osu", {}).get("version") or ini_version(
        Path(cfg["ruleset_dir"]).parent / "game.ini")
    fresh = parse_version(installed) is not None and \
        parse_version(installed) >= parse_version(rel["tag_name"])

    log(f"osu: 已安装 {installed or '未知'} -> 最新 {rel['tag_name']}")
    if fresh and not args.force:
        log("  已是最新，跳过")
        return False
    if args.check:
        return True

    ensure_not_running("osu.AppImage|osu-lazer|/osu$", args.force)

    tmp = target.with_name(target.name + ".new")
    sha = (asset.get("digest") or "").removeprefix("sha256:") or None
    download(asset, tmp, mirror, sha)

    head = tmp.read_bytes()[:4]
    if head != b"\x7fELF":
        tmp.unlink(missing_ok=True)
        raise SystemExit("下载的 AppImage 不是合法的 ELF 文件")

    install(tmp, target, Path(osu_cfg["backup_dir"]), installed, args.keep,
            not args.no_backup, mode=0o755)
    state.setdefault("osu", {}).update({
        "version": rel["tag_name"],
        "asset": asset["name"],
        "sha256": sha,
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    })
    log(f"  已更新 -> {target} ({rel['tag_name']})")
    return True


def update_ruleset(item: dict, cfg: dict, state: dict, args, mirror: str | None) -> bool:
    ruleset_dir = Path(cfg["ruleset_dir"])
    rel = latest_release(item["repo"])
    asset = pick_asset(rel, item["asset"])
    if not asset:
        raise SystemExit(f"{item['name']}: release {rel['tag_name']} 中没有匹配 {item['asset']} 的资源")

    target = ruleset_dir / asset["name"]
    installed = dll_version(target) if target.exists() else None
    fresh = parse_version(installed) is not None and \
        parse_version(installed) >= parse_version(rel["tag_name"])

    log(f"{item['name']}: 已安装 {installed or '未安装'} -> 最新 {rel['tag_name']}")
    if fresh and not args.force:
        log("  已是最新，跳过")
        return False
    if args.check:
        return True

    ensure_not_running("osu.AppImage|/osu$", args.force)

    backup_dir = ruleset_dir / "backup"
    tmp = target.with_name(target.name + ".new")
    sha = (asset.get("digest") or "").removeprefix("sha256:") or None
    download(asset, tmp, mirror, sha)
    install(tmp, target, backup_dir, installed, args.keep, not args.no_backup)

    # 语言包：下载并解压指定语言目录
    loc_pattern = item.get("localization")
    if loc_pattern:
        loc_asset = pick_asset(rel, loc_pattern)
        if loc_asset:
            loc_tmp = ruleset_dir / (loc_asset["name"] + ".new")
            loc_sha = (loc_asset.get("digest") or "").removeprefix("sha256:") or None
            download(loc_asset, loc_tmp, mirror, loc_sha)
            extract_cultures(loc_tmp, ruleset_dir, cfg.get("localization_cultures", []))
            loc_target = ruleset_dir / loc_asset["name"]
            install(loc_tmp, loc_target, backup_dir, installed, args.keep, not args.no_backup)

    state.setdefault("rulesets", {})[item["name"]] = {
        "version": rel["tag_name"],
        "asset": asset["name"],
        "sha256": sha,
        "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    log(f"  已更新 -> {target} ({rel['tag_name']})")
    return True


def extract_cultures(zip_path: Path, dest: Path, patterns: list[str]) -> None:
    if not patterns:
        return
    import fnmatch
    wanted = []
    with zipfile.ZipFile(zip_path) as zf:
        for name in zf.namelist():
            top = name.split("/")[0]
            if "/" in name and any(fnmatch.fnmatch(top, p) for p in patterns):
                wanted.append(name)
        for name in wanted:
            zf.extract(name, dest)
    if wanted:
        log(f"  语言包已解压: {', '.join(sorted({n.split('/')[0] for n in wanted}))}")


# --------------------------------------------------------------------------- 主流程

def main() -> int:
    parser = argparse.ArgumentParser(description="更新 osu!lazer AppImage 与规则集")
    parser.add_argument("--check", action="store_true", help="只检查是否有更新")
    parser.add_argument("--only", default="", help="只处理指定项，逗号分隔: osu,rush,sentakki,tau")
    parser.add_argument("--channel", choices=["tachyon", "lazer"], help="osu 通道，默认用配置值")
    parser.add_argument("--keep", type=int, help="保留的备份数量，默认用配置值")
    parser.add_argument("--no-backup", action="store_true", help="不备份旧文件")
    parser.add_argument("--force", action="store_true", help="版本相同也重新下载；忽略运行中检测")
    parser.add_argument("--mirror", help="GitHub 下载加速前缀，如 https://ghfast.top")
    parser.add_argument("--config", help="JSON 配置文件，覆盖默认配置")
    args = parser.parse_args()

    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    if args.config:
        with open(args.config) as fh:
            override = json.load(fh)
        cfg.update(override)
        if "osu" in override:
            cfg["osu"] = {**DEFAULT_CONFIG["osu"], **override["osu"]}
    if args.channel:
        cfg["osu"]["channel"] = args.channel
    if args.keep is not None:
        cfg["backup_keep"] = args.keep
    args.keep = cfg["backup_keep"]

    mirror = args.mirror or os.environ.get("OSU_MIRROR")
    state_path = Path(cfg["state_file"])
    state = load_state(state_path)

    only = {s.strip().lower() for s in args.only.split(",") if s.strip()}
    want_osu = not only or "osu" in only
    rulesets = [r for r in cfg["rulesets"]
                if not only or r["name"].lower() in only or "rulesets" in only]

    changed = False
    if want_osu:
        changed |= update_osu(cfg, state, args, mirror)
    for item in rulesets:
        changed |= update_ruleset(item, cfg, state, args, mirror)

    if not args.check:
        save_state(state_path, state)
        log("\n完成。" + ("已更新部分组件。" if changed else "所有组件均为最新。"))
        log(f"状态文件: {state_path}")
    else:
        log("\n检查完毕。" + ("有可用更新。" if changed else "全部为最新。"))
    return 1 if (args.check and changed) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
