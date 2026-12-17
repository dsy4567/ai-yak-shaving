#!/usr/bin/env python3
"""署名人名归一：去括号标注、去空白、去分隔符、大小写折叠，并合并人工别名。

括号里的内容按项目约定当噪声剥离（`文驰Vinchi (HOYO-MiX)` → `文驰Vinchi`），
团体关系不进图。全角/半角、NBSP、错配括号（`(HOYO-MiX）`）都按同一规则处理。
"""
import json
import re
import unicodedata
from pathlib import Path

BRACKET_RE = re.compile(r"[（(][^（）()]*[）)]")
SPACE_RE = re.compile(r"\s+")
EDGE_TRIM = " \u3000,，、/／&＆+＋;；"
DROP_CHARS = ("・", "·", "‐", "-", "—", "–", "/", "\\")
# 歌词里常见的占位署名，不是人，进图和排行前要剔掉
JUNK_NAMES = {"无", "未知", "暂无", "N/A", "NA", "None", "-", "—", "--", "/", "?", "？"}


def is_junk(name: str) -> bool:
    return normalize_name(name) in {normalize_name(item) for item in JUNK_NAMES}


def strip_annotation(name: str) -> str:
    text = name or ""
    for _ in range(3):
        stripped = BRACKET_RE.sub("", text)
        if stripped == text:
            break
        text = stripped
    return text


def normalize_name(name: str) -> str:
    text = unicodedata.normalize("NFKC", name or "")
    text = strip_annotation(text)
    text = SPACE_RE.sub("", text)
    for ch in DROP_CHARS:
        text = text.replace(ch, "")
    return text.strip(EDGE_TRIM).casefold()


def load_overrides(path) -> dict:
    """读取人工别名表，返回 归一键 -> 目标归一键。"""
    path = Path(path)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
    aliases = data.get("aliases") if isinstance(data, dict) else None
    if not isinstance(aliases, dict):
        return {}
    out = {}
    for key, target in aliases.items():
        if not isinstance(target, str):
            continue
        nk, nt = normalize_name(key), normalize_name(target)
        if nk and nt:
            out[nk] = nt
    return out


def build_canonical(counter) -> dict:
    """归一键 -> 展示名：取出现次数最多的写法，同频取更短的。"""
    groups = {}
    for name, count in counter.items():
        key = normalize_name(name)
        if not key:
            continue
        groups.setdefault(key, []).append((name.strip(), count))
    canonical = {}
    for key, items in groups.items():
        items.sort(key=lambda kv: (-kv[1], len(kv[0]), kv[0]))
        best = items[0][0]
        # 展示名也去掉括号标注，避免把「文驰Vinchi (HOYO-MiX)」当成规范名
        canonical[key] = strip_annotation(best).strip() or best
    return canonical


def resolve_key(key: str, overrides: dict) -> str:
    return overrides.get(key, key)


def canonical_name(raw: str, canonical: dict, overrides: dict) -> str:
    key = normalize_name(raw)
    if not key:
        return ""
    return canonical.get(resolve_key(key, overrides), raw.strip())
