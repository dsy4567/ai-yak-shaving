#!/usr/bin/env python3
"""
手机相机照片批量压缩工具（Android / 任意目录通用）

工作流：
  1) scan      扫描目录，报告哪些文件会被处理、总体积
  2) estimate  不写盘，预估不同质量档位的压缩效果（用于决定质量参数）
  3) compress  真正压缩，输出到独立目录，保留 EXIF / ICC / 文件时间
  4) check     校验输出与输入一一对应、元数据完好

用法示例：
  python3 photo_compress.py scan     --src ~/photo_backup/Camera
  python3 photo_compress.py estimate --src ~/photo_backup/Camera --profiles "85:none,80:2560,70:1920"
  python3 photo_compress.py compress --src ~/photo_backup/Camera --out ./compressed --quality 85
  python3 photo_compress.py check    --src ~/photo_backup/Camera --out ./compressed

可选过滤：
  --min-size N      跳过小于 N 字节的文件（默认 150000，设 0 表示不跳过）
  --require-camera  只处理 EXIF 中带 Make/Model 的（默认开启，用 --no-require-camera 关闭）
  --allow-hdr       包含 Ultra HDR 照片（默认跳过，因为重编码会丢增益图）
"""

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image

EXTS = {".jpg", ".jpeg"}
Image.MAX_IMAGE_PIXELS = None  # 避免超大图警告，手机照片一般不会触发

MARKER_KEYS = (b"hdrgm", b"HDRGM", b"GContainer")


def log(*a):
    print(*a, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- 文件筛选

def _has_hdr_marker(path: Path) -> bool:
    """启发式检测 Ultra HDR：XMP 里的 hdrgm 命名空间 / GContainer 目录。
    只检查首尾 512KB，避免整文件读取的开销。"""
    size = path.stat().st_size
    with open(path, "rb") as f:
        head = f.read(512 * 1024)
        tail = b""
        if size > 512 * 1024 * 2:
            f.seek(-512 * 1024, os.SEEK_END)
            tail = f.read()
    blob = head + tail
    return any(k in blob for k in MARKER_KEYS)


def classify(path: Path, min_size: int, require_camera: bool, allow_hdr: bool) -> dict:
    """返回 {'ok': bool, 'reason': str, 'size': int, 'make': str, 'model': str}"""
    info = {"ok": False, "reason": "", "size": 0, "make": "", "model": ""}
    if path.suffix.lower() not in EXTS:
        info["reason"] = "非 JPEG（视频/其他文件）"
        return info
    try:
        st = path.stat()
    except OSError as e:
        info["reason"] = f"无法读取: {e}"
        return info
    info["size"] = st.st_size
    if st.st_size < min_size:
        info["reason"] = "体积已很小"
        return info

    if not allow_hdr and _has_hdr_marker(path):
        info["reason"] = "Ultra HDR（重编码会丢增益图）"
        return info

    try:
        with Image.open(path) as im:
            im.load()
            ex = im.getexif()
            info["make"] = str(ex.get(271, "")).strip()
            info["model"] = str(ex.get(272, "")).strip()
            if im.mode not in ("RGB", "L"):
                info["reason"] = f"非 RGB/L 模式({im.mode})，跳过以免意外"
                return info
    except Exception as e:
        info["reason"] = f"打不开: {type(e).__name__}"
        return info

    if require_camera and not (info["make"] or info["model"]):
        info["reason"] = "EXIF 无相机型号（疑似非相机拍摄）"
        return info

    info["ok"] = True
    return info


# ---------------------------------------------------------------- 编码核心

def _prepare(path: Path):
    im = Image.open(path)
    im.load()
    exif_bytes = im.info.get("exif")
    if not exif_bytes:
        try:
            exif_bytes = im.getexif().tobytes()
        except Exception:
            exif_bytes = None
    icc = im.info.get("icc_profile")
    mode = im.mode
    return im, exif_bytes, icc, mode


def _encode(im, exif_bytes, icc, mode, quality: int, max_side: int) -> tuple[bytes, tuple[int, int]]:
    w, h = im.size
    out = im
    if max_side and max(w, h) > max_side:
        r = max_side / max(w, h)
        out = im.resize((max(1, round(w * r)), max(1, round(h * r))), Image.LANCZOS)
    if mode not in ("RGB", "L"):
        out = out.convert("RGB")

    kw = dict(quality=quality, optimize=True, progressive=True, subsampling=2)
    if exif_bytes:
        kw["exif"] = exif_bytes
    if icc:
        kw["icc_profile"] = icc

    buf = io.BytesIO()
    # 不调用 auto-orient：保持像素不变、只保留 Orientation 标记，
    # 这样旋转显示依然正确，也不会因二次翻转导致方向错乱。
    out.save(buf, "JPEG", **kw)
    return buf.getvalue(), out.size


# ---------------------------------------------------------------- 工作进程

def estimate_one(task: dict) -> dict:
    src = Path(task["src"])
    try:
        im, exif_bytes, icc, mode = _prepare(src)
        results = []
        for prof in task["profiles"]:
            q, ms = prof
            data, size_px = _encode(im, exif_bytes, icc, mode, q, ms)
            results.append({"q": q, "max_side": ms, "out": len(data), "px": list(size_px)})
        in_px = list(im.size)
        im.close()
        return {"type": "ok", "src": str(src), "in": task["size"], "in_px": in_px, "profiles": results}
    except Exception as e:
        return {"type": "error", "src": str(src), "msg": f"{type(e).__name__}: {e}"}


def compress_one(task: dict) -> dict:
    src = Path(task["src"])
    dst = Path(task["dst"])
    try:
        im, exif_bytes, icc, mode = _prepare(src)
        data, size_px = _encode(im, exif_bytes, icc, mode, task["quality"], task["max_side"])
        im.close()

        if len(data) >= task["size"] and not task.get("force"):
            # 压缩后反而更大（照片本身已被压过），不落盘
            return {"type": "skip", "src": str(src), "reason": "压缩后更大",
                    "in": task["size"], "out": len(data)}

        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(dst.name + ".tmp")
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, dst)
        try:
            shutil.copystat(src, dst)  # 保留 mtime，避免相册按修改时间乱序
        except OSError:
            pass
        return {"type": "ok", "src": str(src), "dst": str(dst), "in": task["size"],
                "out": len(data), "px": list(size_px)}
    except Exception as e:
        return {"type": "error", "src": str(src), "msg": f"{type(e).__name__}: {e}"}


# ---------------------------------------------------------------- 命令实现

def collect(src: Path, args) -> tuple[list, list]:
    files = sorted(p for p in src.rglob("*") if p.is_file())
    keep, skipped = [], []
    for p in files:
        info = classify(p, args.min_size, args.require_camera, args.allow_hdr)
        if info["ok"]:
            keep.append((p, info))
        else:
            skipped.append((p, info["reason"], info["size"]))
    return keep, skipped


def human(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


def dw(s: str) -> int:
    """按终端显示宽度计算字符串长度（中文算 2 列）"""
    import unicodedata
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def pad(s: str, width: int, align: str = "<") -> str:
    gap = max(0, width - dw(s))
    if align == ">":
        return " " * gap + s
    return s + " " * gap


def reason_summary(skipped) -> str:
    d = {}
    for _, reason, _ in skipped:
        key = reason.split("（")[0].split("(")[0].strip()
        d[key] = d.get(key, 0) + 1
    if not d:
        return "无"
    return "，".join(f"{k} × {v}" for k, v in sorted(d.items(), key=lambda x: -x[1]))


def cmd_scan(args):
    keep, skipped = collect(args.src, args)
    total = sum(i["size"] for _, i in keep)
    log(f"目录: {args.src}")
    log(f"文件总数: {len(keep) + len(skipped)}")
    log(f"将处理: {len(keep)} 张，总 {human(total)}")
    log(f"跳过: {len(skipped)} 个（{reason_summary(skipped)}）")

    others = [p for p, reason, _ in skipped if reason.startswith("非 JPEG")]
    if others:
        ext_count = {}
        for p in others:
            ext_count[p.suffix.lower() or "(无后缀)"] = ext_count.get(p.suffix.lower() or "(无后缀)", 0) + 1
        detail = "，".join(f"{k} {v} 个" for k, v in sorted(ext_count.items(), key=lambda x: -x[1]))
        log(f"非图片文件（不会被触碰）: {detail}")

    if keep:
        sizes = sorted(i["size"] for _, i in keep)
        log(f"单张体积: 最小 {human(sizes[0])} / 中位 {human(sizes[len(sizes)//2])} / 最大 {human(sizes[-1])}")
    return 0


def parse_profiles(spec: str) -> list[tuple[int, int]]:
    out = []
    for item in spec.split(","):
        item = item.strip()
        if not item:
            continue
        q, _, ms = item.partition(":")
        q = int(q)
        ms = 0 if ms.strip().lower() in ("", "none", "0", "no") else int(ms)
        out.append((q, ms))
    return out


def cmd_estimate(args):
    keep, skipped = collect(args.src, args)
    if not keep:
        log("没有可处理的文件")
        return 1
    profiles = parse_profiles(args.profiles)
    tasks = [{"src": str(p), "size": i["size"], "profiles": profiles} for p, i in keep]

    total_in = sum(i["size"] for _, i in keep)
    totals = [0] * len(profiles)
    errors = []
    t0 = time.time()

    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        for n, r in enumerate(ex.map(estimate_one, tasks), 1):
            if r["type"] == "ok":
                for idx, pr in enumerate(r["profiles"]):
                    totals[idx] += pr["out"]
            else:
                errors.append(r)
            if n % 50 == 0 or n == len(tasks):
                log(f"  进度 {n}/{len(tasks)}")

    log("")
    log(f"样本: {len(keep)} 张，原始总大小 {human(total_in)}，耗时 {time.time()-t0:.1f}s")
    log(f"跳过: {reason_summary(skipped)}")
    log("")
    log(f"{pad('参数', 18)}{pad('压缩后', 12, '>')}{pad('节省', 10, '>')}  说明")
    log("-" * 66)
    notes = {85: "通用推荐", 80: "手机查看足够", 70: "旧照归档"}
    for (q, ms), tot in zip(profiles, totals):
        if tot == 0:
            continue
        ratio = 1 - tot / total_in
        tag = f"q{q} " + (f"长边{ms}" if ms else "原尺寸")
        log(f"{pad(tag, 18)}{pad(human(tot), 12, '>')}{pad(f'{ratio*100:.1f}%', 10, '>')}  {notes.get(q, '')}")
    if errors:
        log(f"\n失败 {len(errors)} 张，例如: {errors[0]['src']} -> {errors[0]['msg']}")

    if args.report:
        Path(args.report).write_text(json.dumps({
            "source": str(args.src), "count": len(keep), "total_in": total_in,
            "profiles": [{"q": q, "max_side": ms, "total_out": t} for (q, ms), t in zip(profiles, totals)],
            "errors": errors[:50],
        }, ensure_ascii=False, indent=2))
        log(f"报告已写入 {args.report}")
    return 0


def cmd_compress(args):
    keep, skipped = collect(args.src, args)
    if not keep:
        log("没有可处理的文件")
        return 1

    state_path = args.out / ".compress-state.json"
    params = f"q{args.quality}-max{args.max_side}"
    state = {}
    if state_path.exists() and not args.redo:
        try:
            old = json.loads(state_path.read_text())
            if old.get("params") == params:
                state = old.get("files", {})
        except Exception:
            state = {}

    tasks, already = [], 0
    for p, info in keep:
        rel = str(p.relative_to(args.src))
        prev = state.get(rel)
        dst = args.out / rel
        if prev and prev.get("in") == info["size"] and (prev.get("skipped") or dst.exists()):
            already += 1
            continue
        tasks.append({"src": str(p), "dst": str(dst), "size": info["size"],
                      "quality": args.quality, "max_side": args.max_side,
                      "force": args.force})

    log(f"目标参数: 质量 {args.quality}, " + (f"长边 {args.max_side}" if args.max_side else "不缩放"))
    log(f"待处理 {len(tasks)} 张，已完成（断点跳过）{already} 张")

    total_in = total_out = 0
    done = skipped_bigger = 0
    errors = []
    grown = []
    t0 = time.time()

    with ProcessPoolExecutor(max_workers=args.workers) as ex:
        for n, r in enumerate(ex.map(compress_one, tasks), 1):
            if r["type"] == "ok":
                done += 1
                total_in += r["in"]
                total_out += r["out"]
                state[str(Path(r["src"]).relative_to(args.src))] = {"in": r["in"], "out": r["out"]}
            elif r["type"] == "skip":
                skipped_bigger += 1
                grown.append(r["src"])
                state[str(Path(r["src"]).relative_to(args.src))] = {"in": r["in"], "skipped": True}
            else:
                errors.append(r)
            if n % 50 == 0 or n == len(tasks):
                log(f"  进度 {n}/{len(tasks)}  已省 {human((total_in - total_out) or 0)}")
                state_path.parent.mkdir(parents=True, exist_ok=True)
                state_path.write_text(json.dumps({"params": params, "files": state}, ensure_ascii=False))

    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps({"params": params, "files": state}, ensure_ascii=False))

    log("")
    log(f"完成 {done} 张 | 跳过(压后更大) {skipped_bigger} 张 | 断点跳过 {already} 张 | 失败 {len(errors)} 张")
    if total_in:
        log(f"原始 {human(total_in)} -> 压缩后 {human(total_out)}，节省 {100*(1-total_out/total_in):.1f}%")
    if grown:
        log(f"示例(压后更大): {grown[0]}")
    if errors:
        log(f"示例错误: {errors[0]['src']} -> {errors[0]['msg']}")
    log(f"耗时 {time.time()-t0:.1f}s，输出目录 {args.out}")
    return 0 if not errors else 2


def cmd_check(args):
    problems, ok, kept_original = [], 0, []
    missing = []
    state = {}
    sp = args.out / ".compress-state.json"
    if sp.exists():
        try:
            state = json.loads(sp.read_text()).get("files", {})
        except Exception:
            state = {}
    keep, skipped = collect(args.src, args)
    log(f"应有输出 {len(keep)} 张（按当前过滤规则；跳过 {len(skipped)} 张）")
    for src, _info in keep:
        rel = str(src.relative_to(args.src))
        dst = args.out / rel
        if not dst.exists():
            if state.get(rel, {}).get("skipped"):
                kept_original.append(src.name)   # 压缩后更大，已按设计保留原图
            else:
                missing.append(src.name)
            continue
        try:
            with Image.open(dst) as im:
                ex = im.getexif()
                make, model = str(ex.get(271, "")), str(ex.get(272, ""))
                dto = ex.get_ifd(0x8769).get(36867) if 0x8769 in ex else None
                if not (make or model or dto):
                    problems.append(f"{dst.name}: 输出缺少相机/时间元数据")
                if dst.stat().st_size > src.stat().st_size:
                    problems.append(f"{dst.name}: 输出比原图大")
            ok += 1
        except Exception as e:
            problems.append(f"{dst.name}: 打不开 ({e})")

    log(f"配对成功 {ok} 张")
    if kept_original:
        log(f"按设计保留原图 {len(kept_original)} 张（压缩后更大，未生成输出）: {kept_original[:3]}")
    if missing:
        log(f"缺失 {len(missing)} 张，例如: {missing[:3]}")
    if problems:
        log(f"问题 {len(problems)} 项:")
        for p in problems[:20]:
            log("  " + p)
    if not missing and not problems:
        log("校验通过：输出与输入一一对应，元数据保留")
        return 0
    return 1


def main():
    ap = argparse.ArgumentParser(description="手机相机照片批量压缩")
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--src", type=Path, required=True, help="源目录（如 ~/photo_backup/Camera）")
        p.add_argument("--min-size", type=int, default=150000, help="小于该字节数则跳过，0=不跳过")
        p.add_argument("--require-camera", dest="require_camera", action="store_true", default=True)
        p.add_argument("--no-require-camera", dest="require_camera", action="store_false")
        p.add_argument("--allow-hdr", action="store_true", default=False, help="包含 Ultra HDR 照片")
        p.add_argument("--workers", type=int, default=min(8, os.cpu_count() or 4))

    p = sub.add_parser("scan", help="统计可处理文件")
    common(p)
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("estimate", help="预估各档压缩效果（不写盘）")
    common(p)
    p.add_argument("--profiles", default="85:none,80:2560,70:1920",
                   help='"质量:长边,质量:长边"，长边 none 表示不缩放')
    p.add_argument("--report", default=None, help="把结果写成 JSON")
    p.set_defaults(func=cmd_estimate)

    p = sub.add_parser("compress", help="执行压缩")
    common(p)
    p.add_argument("--out", type=Path, required=True, help="输出目录（不要指向源目录）")
    p.add_argument("--quality", type=int, default=85)
    p.add_argument("--max-side", type=int, default=0, help="长边上限，0=不缩放")
    p.add_argument("--force", action="store_true", help="即使压缩后更大也写入")
    p.add_argument("--redo", action="store_true", help="忽略断点状态，全部重做")
    p.set_defaults(func=cmd_compress)

    p = sub.add_parser("check", help="校验输出")
    common(p)
    p.add_argument("--out", type=Path, required=True)
    p.set_defaults(func=cmd_check)

    args = ap.parse_args()
    if args.cmd == "compress" and args.out.resolve() == args.src.resolve():
        log("错误: --out 不能与 --src 相同")
        return 1
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
