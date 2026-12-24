#!/usr/bin/env python3
"""公共路径与口径常量（所有脚本共用，保证截止线一致）。"""
import datetime
import hashlib
import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent          # 2026听歌总结/
PROJECT_ROOT = ROOT.parent                                      # 项目根目录
OLD_ROOT = PROJECT_ROOT / "music-taste"                         # 旧研究（只读）

DATA_DIR = ROOT / "data"
OFFICIAL_DIR = DATA_DIR / "official"

TZ = datetime.timezone(datetime.timedelta(hours=8))
# 全局截止线：所有统计/对账只取 date <= CUTOFF_DATE（Asia/Shanghai）
CUTOFF_DATE = datetime.date(2026, 12, 20)
CUTOFF_STR = CUTOFF_DATE.isoformat()
YEAR_START = datetime.date(2026, 1, 1)
YEAR_START_STR = YEAR_START.isoformat()

RPI_LOGS = OLD_ROOT / "rpi-logs"
RPI_ACTIONS = RPI_LOGS / "actions.jsonl"
RPI_RUNS = RPI_LOGS / "runs_timed.jsonl"
RPI_EVENTS_GZ = RPI_LOGS / "events.jsonl.gz"
RPI_SONG_META = RPI_LOGS / "song_meta.json"

HISTORY_DIR = OLD_ROOT / "raw" / "device-play-record" / "history"
HISTORY_EVENTS = HISTORY_DIR / "events.jsonl"
COLLECTOR_STATE = HISTORY_DIR / "collector-state.json"

META_DB = OLD_ROOT / "raw" / "meta.sqlite3"
OFFICIAL_ANNUAL_DIR = OLD_ROOT / "raw" / "official"


def rel(path: pathlib.Path) -> str:
    """相对 2026听歌总结/ 的路径，用于正文、raw_ref 与文档。"""
    return os.path.relpath(str(path), str(ROOT))


def now_iso() -> str:
    return datetime.datetime.now(TZ).replace(microsecond=0).isoformat()


def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def ms_to_date(ms: int) -> datetime.date:
    return datetime.datetime.fromtimestamp(ms / 1000, TZ).date()
