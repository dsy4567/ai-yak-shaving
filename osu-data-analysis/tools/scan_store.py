#!/usr/bin/env python3
"""只读扫描 osu!lazer 的 files/ 文件存储，提取 .osu 元数据与 .osr 回放头信息。

用法: python3 scan_store.py <osu数据目录> <输出目录>
不修改数据目录中的任何文件。
"""
import json
import os
import struct
import sys
import hashlib
import collections

TEXT_OSU = b"osu file format v"


def sniff(head: bytes) -> str:
    if head.startswith(TEXT_OSU) or head.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(TEXT_OSU):
        return "osu"
    if head.startswith(b"\x89PNG"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head[:4] == b"OggS":
        return "ogg"
    if head[:4] == b"fLaC":
        return "flac"
    if head[:3] == b"ID3":
        return "mp3"
    if head[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xf1"):
        return "mp3"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wav"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head.startswith(b"PK\x03\x04"):
        return "zip"
    if head[:4] in (b"\x1aE\xdf\xa3",):
        return "webm"
    if head[4:8] == b"ftyp":
        return "mp4"
    if head.startswith(b"[Events]"):
        return "osb?"
    if head.startswith(b"[Variables]") or head.startswith(b"[General]"):
        return "ini?"
    if head.startswith(b"7z\xbc\xaf"):
        return "7z"
    if head[:1] in (b"\x00", b"\x01", b"\x02", b"\x03"):
        return "osr?"
    return "other"


def decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "replace")


def parse_osu(text: str):
    info = {"format": None}
    section = None
    timing = []
    obj_times = []
    first_bpm = None
    mode = None
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("//"):
            continue
        if line.lower().startswith("osu file format"):
            parts = line.split("v")
            if len(parts) == 2:
                info["format"] = parts[1].strip()
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
            continue
        if section == "Metadata":
            if ":" in line:
                k, v = line.split(":", 1)
                info[k.strip()] = v.strip()
        elif section == "General":
            if ":" in line:
                k, v = line.split(":", 1)
                if k.strip() == "Mode":
                    mode = v.strip()
        elif section == "TimingPoints":
            parts = line.split(",")
            if len(parts) >= 2:
                try:
                    beat_len = float(parts[1])
                except ValueError:
                    continue
                # 正数 beatLength 为非继承 timing（BPM = 60000 / beatLength）
                if beat_len > 0 and first_bpm is None:
                    first_bpm = 60000.0 / beat_len
                    timing.append(beat_len)
        elif section == "HitObjects":
            parts = line.split(",")
            if len(parts) >= 3:
                try:
                    t = int(float(parts[2]))
                    end = t
                    if len(parts) >= 6 and parts[5] not in ("", "0"):
                        try:
                            end = max(end, int(float(parts[5])))
                        except ValueError:
                            pass
                    obj_times.append(end)
                except ValueError:
                    pass
    info["mode"] = mode
    info["bpm_first"] = round(first_bpm, 2) if first_bpm else None
    info["objects"] = len(obj_times)
    info["duration_ms"] = max(obj_times) if obj_times else None
    return info


def parse_osr_header(data: bytes):
    """解析 .osr 头部（不解析 LZMA 回放体）。返回 dict 或 None。"""
    if len(data) < 20:
        return None
    mode = data[0]
    if mode > 3:
        return None
    try:
        pos = 1
        version = struct.unpack_from("<i", data, pos)[0]
        pos += 4
        if not (0 < version <= 40000000):
            return None

        def read_varint():
            nonlocal pos
            shift = 0
            length = 0
            while True:
                if pos >= len(data) or shift > 28:
                    raise ValueError("bad varint")
                b = data[pos]
                pos += 1
                length |= (b & 0x7F) << shift
                if not (b & 0x80):
                    return length
                shift += 7

        def read_string():
            nonlocal pos
            # lazer 写出的 .osr 中每个字符串前有一个 0x0b 标记；stable 格式没有
            if pos < len(data) and data[pos] == 0x0B:
                pos += 1
            length = read_varint()
            if length < 0 or pos + length > len(data):
                raise ValueError("string out of range")
            s = data[pos:pos + length]
            pos += length
            return s

        beatmap_hash = read_string().decode("ascii", "replace")
        player = read_string().decode("utf-8", "replace")
        replay_hash = read_string().decode("ascii", "replace")
        (n300, n100, n50, geki, katu, miss) = struct.unpack_from("<6H", data, pos)
        pos += 12
        score = struct.unpack_from("<i", data, pos)[0]
        pos += 4
        maxcombo = struct.unpack_from("<H", data, pos)[0]
        pos += 2
        perfect = data[pos]
        pos += 1
        mods = struct.unpack_from("<i", data, pos)[0]
        pos += 4
        read_string()  # hp graph
        ticks = struct.unpack_from("<q", data, pos)[0]
        pos += 8
        # .NET ticks (100ns since 0001-01-01)
        unix_ms = int(ticks / 10000) - 62135596800000
        return {
            "mode": mode,
            "version": version,
            "beatmap_hash": beatmap_hash,
            "player": player,
            "replay_hash": replay_hash,
            "n300": n300, "n100": n100, "n50": n50,
            "geki": geki, "katu": katu, "miss": miss,
            "score": score,
            "maxcombo": maxcombo,
            "perfect": bool(perfect),
            "mods": mods,
            "unix_ms": unix_ms,
        }
    except (IndexError, struct.error, ValueError):
        return None


def main():
    root = sys.argv[1]
    outdir = sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    store = os.path.join(root, "files")
    kinds = collections.Counter()
    kind_bytes = collections.Counter()
    beatmaps = []
    replays = []
    others = []
    total_files = 0
    total_bytes = 0

    for dp, _, fns in os.walk(store):
        for fn in fns:
            p = os.path.join(dp, fn)
            size = os.path.getsize(p)
            total_files += 1
            total_bytes += size
            with open(p, "rb") as fh:
                head = fh.read(512)
            kind = sniff(head)
            if kind == "osr?":
                with open(p, "rb") as fh:
                    osr = parse_osr_header(fh.read(4096))
                if osr is None:
                    kind = "other"
                else:
                    kind = "osr"
                    osr["path"] = os.path.relpath(p, root)
                    osr["size"] = size
                    replays.append(osr)
            if kind == "osu":
                with open(p, "rb") as fh:
                    raw = fh.read()
                text = decode_text(raw)
                meta = parse_osu(text)
                meta["sha256"] = fn
                meta["md5"] = hashlib.md5(raw).hexdigest()
                meta["size"] = size
                beatmaps.append(meta)
            elif kind == "osb?" or kind == "ini?":
                others.append({"kind": kind, "path": os.path.relpath(p, root), "size": size})
            kinds[kind] += 1
            kind_bytes[kind] += size

    with open(os.path.join(outdir, "inventory.json"), "w", encoding="utf-8") as f:
        json.dump({
            "files": total_files,
            "bytes": total_bytes,
            "by_kind": dict(kinds),
            "bytes_by_kind": dict(kind_bytes),
        }, f, ensure_ascii=False, indent=2)
    with open(os.path.join(outdir, "beatmaps.jsonl"), "w", encoding="utf-8") as f:
        for m in beatmaps:
            f.write(json.dumps(m, ensure_ascii=False) + "\n")
    with open(os.path.join(outdir, "replays.jsonl"), "w", encoding="utf-8") as f:
        for r in replays:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(os.path.join(outdir, "others.jsonl"), "w", encoding="utf-8") as f:
        for o in others:
            f.write(json.dumps(o, ensure_ascii=False) + "\n")

    print("files", total_files, "bytes", total_bytes)
    for k, v in kinds.most_common():
        print(f"{k:8s} {v:6d} {kind_bytes[k]/1e6:10.1f} MB")
    print("beatmaps parsed:", len(beatmaps), "replays:", len(replays))


if __name__ == "__main__":
    main()
