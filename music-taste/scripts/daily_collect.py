#!/usr/bin/env python3
"""每日采集：播放历史增量、当日日推、私人雷达歌单、喜欢/歌单 diff、歌词署名、歌曲元数据、相似歌单。

依赖本机已登录的 NeteaseCloudMusicApi（默认 127.0.0.1:3000），
以及已应用 realtime_song_play_record_history_list.js 补丁。
歌词、元数据、相似歌单走 Node 模块，不需要登录态。

用法：
    python3 scripts/daily_collect.py
    python3 scripts/daily_collect.py --jobs recommend-songs,radar
    python3 scripts/daily_collect.py --date 2026-12-07
"""
import argparse
import datetime
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

import meta_db

API = "http://127.0.0.1:3000"
HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
RAW = ROOT / "raw"
DAILY = RAW / "daily"
HISTORY_DIR = RAW / "device-play-record" / "history"
LYRICS_CACHE = RAW / "lyrics-cache"
LYRICS_MISSING = DAILY / "lyrics-missing.jsonl"
# 歌词异常的重试间隔（天）：无歌词会随上架/版权变化，放长；占位与无时间轴次之；请求错误最短。
LYRICS_RETRY_NO_LYRIC = 365
LYRICS_RETRY_PLACEHOLDER = 90
LYRICS_RETRY_EMPTY = 7
LYRICS_RETRY_ERROR = 7
LYRICS_SCRIPT = HERE / "fetch_lyrics.js"
# 另外两批歌词来源：手机客户端缓存（JSON，署名是 yrc 的 tx 片段）和树莓派全量缓存（LRC）。
ANDROID_LYRICS_DIR = ROOT / "android-lyric-cache" / "LrcCache"
PI_LYRICS_DIR = RAW / "pi-lyrics"  # rsync 下来的 Pi 全量镜像
if not PI_LYRICS_DIR.is_dir():
    PI_LYRICS_DIR = pathlib.Path("/home/dsy/sshfs_rpi/rpi-tools/data/lyrics")
LIKES_DIR = DAILY / "likes"
LIKES_DIFF_DIR = DAILY / "likes-diff"
PLAYLIST_ID = "8219428260"
PLAYLIST_DIR = DAILY / f"playlist-{PLAYLIST_ID}"
PLAYLIST_DIFF_DIR = DAILY / f"playlist-{PLAYLIST_ID}-diff"
META_DB = RAW / "meta.sqlite3"
META_SCRIPT = HERE / "fetch_song_meta.js"
SIMI_PLAYLISTS = DAILY / "song-playlists.jsonl"
SIMI_MISSING = DAILY / "song-playlists-missing.jsonl"
SIMI_SCRIPT = HERE / "fetch_simi_playlists.js"
SIMI_RETRY_EMPTY = 30
SIMI_RETRY_ERROR = 7
TZ = datetime.timezone(datetime.timedelta(hours=8))

# 署名键别名。键里会出现别名混写（“作曲/编曲”）、单字缩写（“词曲”里的“词”“曲”）、
# 双语并列（“编曲 Arrangement”），所以不按整键匹配，而是把冒号前的键按空格与
# / ／ 、 & ＆ + ＋ 切成词，逐词查表；一个键命中几个角色就产几条署名，共用同一个值。
ROLE_ALIASES = {
    # 作词
    "作词": ("lyricist",),
    "词": ("lyricist",),
    "词作": ("lyricist",),
    "词曲": ("lyricist", "composer"),
    "lyrics": ("lyricist",),
    "lyric": ("lyricist",),
    "lyricist": ("lyricist",),
    "written": ("lyricist",),
    # 作曲
    "作曲": ("composer",),
    "曲": ("composer",),
    "composer": ("composer",),
    "composition": ("composer",),
    "composed": ("composer",),
    # 编曲
    "编曲": ("arranger",),
    "编": ("arranger",),
    "arranger": ("arranger",),
    "arrangement": ("arranger",),
    "arrange": ("arranger",),
    "arranged": ("arranger",),
    # 调教
    "调教": ("tuner",),
    "调校": ("tuner",),
    "调音": ("tuner",),
    "调声": ("tuner",),
    "调": ("tuner",),
    "tuning": ("tuner",),
    # 曲绘
    "曲绘": ("illustrator",),
    "绘": ("illustrator",),
    "illustration": ("illustrator",),
    "illustrator": ("illustrator",),
    # 混音 / 母带
    "混音": ("mixing",),
    "混": ("mixing",),
    "溷音": ("mixing",),  # “混音”的旧写法
    "调混": ("tuner", "mixing"),
    "mixing": ("mixing",),
    "mix": ("mixing",),
    "母带": ("mastering",),
    "mastering": ("mastering",),
    "master": ("mastering",),
    # 制作
    "制作人": ("producer",),
    "producer": ("producer",),
    "produced": ("producer",),
    "production": ("producer",),
    # 和声
    "和声": ("harmony",),
    "合音": ("harmony",),
    "harmony": ("harmony",),
    "和声编写": ("harmony_arrange",),
    # 人声
    "演唱": ("vocal",),
    "唱": ("vocal",),
    "原唱": ("vocal",),
    "vocal": ("vocal",),
    "vocals": ("vocal",),
    "人声本家": ("original_vocal",),
    # 视觉
    "视频": ("movie",),
    "视": ("movie",),
    "video": ("movie",),
    "movie": ("movie",),
    "pv": ("pv",),
    "封面": ("cover",),
    "cover": ("cover",),
    "题字": ("calligraphy",),
    "美工": ("art",),
    "art": ("art",),
    "设计": ("design",),
    "海报": ("design",),
    "logo设计": ("design",),
    "design": ("design",),
    # 演奏
    "吉他": ("guitar",),
    "guitar": ("guitar",),
    "贝斯": ("bass",),
    "bass": ("bass",),
    "鼓": ("drums",),
    "drums": ("drums",),
    "弦乐": ("strings",),
    "strings": ("strings",),
    "钢琴": ("instrument",),
    "二胡": ("instrument",),
    "古筝": ("instrument",),
    "笛子": ("instrument",),
    # 录音
    "录音": ("recording",),
    "录音师": ("recording",),
    "recording": ("recording",),
    "录音棚": ("studio",),
    "studio": ("studio",),
    # 统筹
    "策划": ("planner",),
    "企划": ("planner",),
    "planner": ("planner",),
    "统筹": ("coordinator",),
    "协调": ("coordinator",),
    "监制": ("supervisor",),
    "supervisor": ("supervisor",),
    "协力": ("assist",),
    "文案": ("copy",),
    "copy": ("copy",),
    # 出品 / 版权
    "出品": ("publisher",),
    "出品人": ("publisher",),
    "publisher": ("publisher",),
    "发行": ("distributor",),
    "distributor": ("distributor",),
    "op": ("copyright",),
    "sp": ("copyright",),
    "版权": ("copyright",),
    "版权声明": ("copyright",),
    "特别鸣谢": ("special_thanks",),
    "特别感谢": ("special_thanks",),
    # 派生/口语写法
    "后期": ("mixing",),
    "人声混音": ("mixing",),
    "伴奏混音": ("mixing",),
    "分轨混音": ("mixing",),
    "制作": ("producer",),
    "音乐制作": ("producer",),
    "配唱制作人": ("producer",),
    "executive": ("producer",),
    "音乐发行": ("distributor",),
    "歌手": ("vocal",),
    "伴唱": ("harmony",),
    "backing": ("harmony",),
    "艺人统筹": ("coordinator",),
    "画师": ("illustrator",),
    "视觉": ("art",),
    "电吉他": ("guitar",),
    "琵琶": ("instrument",),
    "曲编": ("composer", "arranger"),
    "engineer": ("recording",),
    "planning": ("planner",),
    "logo": ("design",),
    "歌姬": ("vocal",),
    "本家": ("original_vocal",),
    "键盘": ("instrument",),
    "木吉他": ("guitar",),
    "人声录音": ("recording",),
    "音乐总监": ("supervisor",),
    "音响总监": ("supervisor",),
    "改编": ("arranger",),
    "影像": ("movie",),
    "映像": ("movie",),
    "background": ("harmony",),
    "electric": ("guitar",),
    # 繁体写法
    "作詞": ("lyricist",),
    "編曲": ("arranger",),
    # 常见细分写法（来自手机缓存的更大语料）
    "混音师": ("mixing",),
    "录音室": ("studio",),
    "弦乐编写": ("strings",),
    "吉他实录": ("guitar",),
    "acoustic": ("guitar",),
    "笛箫": ("instrument",),
    "小提琴": ("instrument",),
    "尺八": ("instrument",),
    "音频编辑": ("editing",),
    "人声编辑": ("editing",),
    "人设": ("design",),
    "鸣谢": ("special_thanks",),
    "artist": ("vocal",),
}
# 单字缩写只在头部前 20 行生效：歌词里“洛：”“女：”“憨：”这类角色行与署名同形，
# 全文放开缩写会把台词当署名。
SHORT_ALIASES = {"词", "曲", "编", "调", "混", "唱", "绘", "视"}
# 复合键里的英文连接词，不算漏识别。
KEY_NOISE = {"by", "of", "and", "the", "feat", "ft", "music", "song"}
COLON_RE = re.compile(r"[:：]")
KEY_TOKEN_RE = re.compile(r"[^\s/／、&＆+＋\\]+")
# 键两端常见的装饰符号：歌词里常写成 “『PV：』”“【作词：】”“☆曲：”。
KEY_TRIM = " \t・·-—*()（）[]【】『』「」《》〈〉\"'“”\\☆★●○◎◇◆■□▲△▽※＊"


def get_json(url: str, retries: int = 3, timeout: int = 30) -> dict:
    last = None
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as resp:
                return json.load(resp)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            last = e
        if attempt < retries:
            wait = 2 ** (attempt - 1)
            print(f"  请求失败（{last}），{wait}s 后重试 {attempt}/{retries}")
            time.sleep(wait)
    raise RuntimeError(f"请求失败：{url}\n{last}")


def atomic_write_json(path: pathlib.Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def hash_obj(obj) -> str:
    text = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def last_jsonl_record(path: pathlib.Path):
    """读 JSONL 最后一条，只看文件尾部，避免整文件读入。"""
    if not path.exists():
        return None
    with path.open("rb") as f:
        f.seek(0, os.SEEK_END)
        size = f.tell()
        f.seek(max(0, size - 2_000_000))
        chunk = f.read().decode("utf-8", "ignore")
    for line in reversed(chunk.splitlines()):
        line = line.strip()
        if not line:
            continue
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    return None


def append_jsonl(path: pathlib.Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def append_if_changed(path: pathlib.Path, record: dict, canonical) -> dict:
    """内容未变化时只返回 changed=false，不追加重复记录。"""
    sha = hash_obj(canonical)
    previous = last_jsonl_record(path)
    changed = previous is None or previous.get("sha256") != sha
    record["sha256"] = sha
    if changed:
        append_jsonl(path, record)
    return {"changed": changed, "sha256": sha, "path": str(path.relative_to(ROOT))}


def check_login(api: str) -> dict:
    payload = get_json(f"{api}/login/status")
    data = payload.get("data") or payload
    profile = data.get("profile") or {}
    if data.get("code") != 200 or not profile.get("userId"):
        raise RuntimeError("本地 API 未登录，请先恢复登录态")
    return {"uid": profile.get("userId"), "nickname": profile.get("nickname")}


def job_history(api: str) -> dict:
    """调用 collect_history.py 做增量回溯，命中已有记录即停。"""
    args = [
        sys.executable,
        str(HERE / "collect_history.py"),
        "--api",
        api,
        "--sleep",
        "1.0",
    ]
    since = None
    state_path = HISTORY_DIR / "collector-state.json"
    if state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
            max_ts = int(state.get("max_play_time") or 0)
            if max_ts:
                since = (
                    datetime.datetime.fromtimestamp(max_ts, TZ)
                    - datetime.timedelta(days=2)
                ).strftime("%Y-%m-%d")
                args += ["--since", since]
        except (json.JSONDecodeError, ValueError, OSError):
            pass

    proc = subprocess.run(
        args, cwd=str(ROOT), capture_output=True, text=True, timeout=1800
    )
    output = (proc.stdout + proc.stderr).strip()
    tail = output.splitlines()[-12:]
    new_match = re.search(r"新增 (\d+) 条", output)
    total_match = re.search(r"累计 (\d+) 条", output)
    return {
        "ok": proc.returncode == 0,
        "since": since,
        "returncode": proc.returncode,
        "new": int(new_match.group(1)) if new_match else None,
        "total": int(total_match.group(1)) if total_match else None,
        "tail": tail,
    }


def job_recommend_songs(api: str, day: str) -> dict:
    payload = get_json(f"{api}/recommend/songs")
    if payload.get("code") != 200:
        raise RuntimeError(f"/recommend/songs 返回异常：{payload.get('code')}")
    data = payload.get("data") or {}
    songs = data.get("dailySongs") or []
    song_ids = [s.get("id") for s in songs]
    path = DAILY / "recommend-songs.jsonl"
    written = append_if_changed(
        path,
        {
            "fetched_at": datetime.datetime.now(TZ).isoformat(timespec="seconds"),
            "date": day,
            "source": "recommend-songs",
            "count": len(songs),
            "song_ids": song_ids,
            "payload": payload,
        },
        canonical={"song_ids": song_ids},
    )
    return {"ok": True, "count": len(songs), **written}


def job_radar(api: str, day: str) -> dict:
    resource = get_json(f"{api}/recommend/resource")
    if resource.get("code") != 200:
        raise RuntimeError(f"/recommend/resource 返回异常：{resource.get('code')}")
    cards = resource.get("recommend") or []
    resource_written = append_if_changed(
        DAILY / "recommend-resource.jsonl",
        {
            "fetched_at": datetime.datetime.now(TZ).isoformat(timespec="seconds"),
            "date": day,
            "source": "recommend-resource",
            "count": len(cards),
            "payload": resource,
        },
        canonical=[
            (p.get("id"), p.get("name"), p.get("alg")) for p in cards
        ],
    )

    card = next((x for x in cards if x.get("alg") == "alg_mgc_red"), None)
    if card is None:
        card = next((x for x in cards if "雷达" in (x.get("name") or "")), None)
    if card is None:
        raise RuntimeError("推荐歌单里没有找到私人雷达卡片")

    pid = card.get("id")
    detail = get_json(f"{api}/playlist/detail?id={pid}")
    tracks_payload = get_json(f"{api}/playlist/track/all?id={pid}&limit=1000")
    songs = tracks_payload.get("songs") or []
    playlist = detail.get("playlist") or {}
    song_ids = [s.get("id") for s in songs]
    card_count = card.get("trackCount")
    # 卡片上的 trackCount 可能含不可播放曲目，歌单自身的 trackCount 才是实际内容量。
    playlist_count = playlist.get("trackCount")
    expected = playlist_count or card_count
    complete = bool(expected) and len(songs) >= int(expected)

    written = append_if_changed(
        DAILY / "radar.jsonl",
        {
            "fetched_at": datetime.datetime.now(TZ).isoformat(timespec="seconds"),
            "date": day,
            "source": "radar",
            "playlist_id": pid,
            "card": card,
            "playlist": playlist,
            "songs": songs,
            "count": len(songs),
            "card_track_count": card_count,
            "playlist_track_count": playlist_count,
            "complete": complete,
        },
        canonical={
            "playlist_id": pid,
            "playlist_name": playlist.get("name"),
            "song_ids": song_ids,
        },
    )
    return {
        "ok": True,
        "playlist_id": pid,
        "card_name": card.get("name"),
        "playlist_name": playlist.get("name"),
        "card_track_count": card_count,
        "playlist_track_count": playlist_count,
        "fetched": len(songs),
        "complete": complete,
        "resource_changed": resource_written["changed"],
        **written,
    }


def latest_for_day(path: pathlib.Path, day: str):
    if not path.exists():
        return None
    found = None
    with path.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if record.get("date") == day:
                found = record
    return found


def normalize_song_ids(items) -> list:
    ids = []
    for item in items or []:
        if isinstance(item, dict):
            item = item.get("id")
        try:
            ids.append(int(item))
        except (TypeError, ValueError):
            continue
    return ids


def latest_snapshot_before(directory: pathlib.Path, day: str):
    if not directory.exists():
        return None
    candidates = sorted(p for p in directory.glob("*.json") if p.stem < day)
    if not candidates:
        return None
    try:
        return json.loads(candidates[-1].read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None


def load_snapshot(directory: pathlib.Path, day: str):
    today = directory / f"{day}.json"
    if today.exists():
        try:
            return json.loads(today.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            pass
    return latest_snapshot_before(directory, day)


def job_likes(api: str, day: str) -> dict:
    status = get_json(f"{api}/login/status")
    profile = (status.get("data") or {}).get("profile") or {}
    uid = profile.get("userId")
    if not uid:
        raise RuntimeError("本地 API 未登录，无法读取喜欢列表")

    payload = get_json(f"{api}/likelist?uid={uid}")
    if payload.get("code") != 200:
        raise RuntimeError(f"/likelist 返回异常：{payload.get('code')}")
    ids = sorted(set(normalize_song_ids(payload.get("ids") or [])))
    snapshot = {
        "date": day,
        "fetched_at": datetime.datetime.now(TZ).isoformat(timespec="seconds"),
        "uid": uid,
        "count": len(ids),
        "ids": ids,
    }
    atomic_write_json(LIKES_DIR / f"{day}.json", snapshot)

    previous = latest_snapshot_before(LIKES_DIR, day)
    baseline = previous is None
    previous_ids = set(previous.get("ids") or []) if previous else set()
    current_ids = set(ids)
    added = [] if baseline else sorted(current_ids - previous_ids)
    removed = [] if baseline else sorted(previous_ids - current_ids)
    diff = {
        "date": day,
        "fetched_at": snapshot["fetched_at"],
        "baseline": baseline,
        "previous_date": previous.get("date") if previous else None,
        "added": added,
        "removed": removed,
        "added_count": len(added),
        "removed_count": len(removed),
        "count": len(ids),
    }
    atomic_write_json(LIKES_DIFF_DIR / f"{day}.json", diff)
    return {
        "ok": True,
        "uid": uid,
        "count": len(ids),
        "baseline": baseline,
        "added": len(added),
        "removed": len(removed),
        "changed": bool(added or removed),
        "snapshot": str((LIKES_DIR / f"{day}.json").relative_to(ROOT)),
        "diff": str((LIKES_DIFF_DIR / f"{day}.json").relative_to(ROOT)),
    }


def job_playlist(api: str, day: str) -> dict:
    detail = get_json(f"{api}/playlist/detail?id={PLAYLIST_ID}")
    playlist = detail.get("playlist") or {}
    if not playlist:
        raise RuntimeError(f"/playlist/detail 没有返回歌单 {PLAYLIST_ID}")
    track_ids = normalize_song_ids(playlist.get("trackIds"))
    track_count = playlist.get("trackCount") or 0
    if not track_ids or len(track_ids) < int(track_count):
        all_tracks = get_json(
            f"{api}/playlist/track/all?id={PLAYLIST_ID}&limit=5000"
        )
        fetched = normalize_song_ids(
            [song.get("id") for song in all_tracks.get("songs") or []]
        )
        if fetched:
            track_ids = fetched

    snapshot = {
        "date": day,
        "fetched_at": datetime.datetime.now(TZ).isoformat(timespec="seconds"),
        "id": int(PLAYLIST_ID),
        "name": playlist.get("name"),
        "track_count": track_count,
        "track_update_time": playlist.get("trackUpdateTime"),
        "update_time": playlist.get("updateTime"),
        "track_ids": track_ids,
    }
    atomic_write_json(PLAYLIST_DIR / f"{day}.json", snapshot)

    previous = latest_snapshot_before(PLAYLIST_DIR, day)
    baseline = previous is None
    previous_ids = previous.get("track_ids") or [] if previous else []
    previous_set = set(previous_ids)
    current_set = set(track_ids)
    added = (
        []
        if baseline
        else [
            {"id": song_id, "position": position}
            for position, song_id in enumerate(track_ids)
            if song_id not in previous_set
        ]
    )
    removed = (
        []
        if baseline
        else [
            {"id": song_id, "position": position}
            for position, song_id in enumerate(previous_ids)
            if song_id not in current_set
        ]
    )
    common_previous = [x for x in previous_ids if x in current_set]
    common_current = [x for x in track_ids if x in previous_set]
    moved_count = sum(
        1 for a, b in zip(common_previous, common_current) if a != b
    )
    name_changed = bool(previous and previous.get("name") != playlist.get("name"))
    changed = bool(added or removed or moved_count or name_changed)
    diff = {
        "date": day,
        "fetched_at": snapshot["fetched_at"],
        "baseline": baseline,
        "previous_date": previous.get("date") if previous else None,
        "name": playlist.get("name"),
        "name_changed": name_changed,
        "added": added,
        "removed": removed,
        "moved_count": moved_count,
        "count": len(track_ids),
        "order_changed": moved_count > 0,
    }
    atomic_write_json(PLAYLIST_DIFF_DIR / f"{day}.json", diff)
    return {
        "ok": True,
        "playlist_id": int(PLAYLIST_ID),
        "name": playlist.get("name"),
        "count": len(track_ids),
        "track_count": track_count,
        "baseline": baseline,
        "added": len(added),
        "removed": len(removed),
        "moved": moved_count,
        "changed": changed,
        "snapshot": str((PLAYLIST_DIR / f"{day}.json").relative_to(ROOT)),
        "diff": str((PLAYLIST_DIFF_DIR / f"{day}.json").relative_to(ROOT)),
    }


def collect_meta_candidates(day: str) -> dict:
    candidates = {}

    def add(song_id, source, active=False):
        try:
            song_id = int(song_id)
        except (TypeError, ValueError):
            return
        item = candidates.setdefault(song_id, {"sources": set(), "active": False})
        item["sources"].add(source)
        item["active"] = item["active"] or active

    events_path = HISTORY_DIR / "events.jsonl"
    if events_path.exists():
        with events_path.open(encoding="utf-8") as f:
            for line in f:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                add(event.get("songId"), "history", event.get("date") == day)

    recommend = latest_for_day(DAILY / "recommend-songs.jsonl", day)
    if recommend:
        for song in (recommend.get("payload") or {}).get("data", {}).get(
            "dailySongs"
        ) or []:
            add(song.get("id"), "daily-recommend", True)

    radar = latest_for_day(DAILY / "radar.jsonl", day)
    if radar:
        for song in radar.get("songs") or []:
            add(song.get("id"), "radar", True)

    lyrics_path = DAILY / "lyrics-credits.jsonl"
    if lyrics_path.exists():
        with lyrics_path.open(encoding="utf-8") as f:
            for line in f:
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                add(record.get("song_id"), "lyrics", record.get("date") == day)

    likes = load_snapshot(LIKES_DIR, day)
    if likes:
        for song_id in likes.get("ids") or []:
            add(song_id, "likes", False)
    likes_diff = load_snapshot(LIKES_DIFF_DIR, day)
    if likes_diff:
        for song_id in likes_diff.get("added") or []:
            add(song_id, "likes", True)

    playlist = load_snapshot(PLAYLIST_DIR, day)
    if playlist:
        for song_id in playlist.get("track_ids") or []:
            add(song_id, "playlist", False)
    playlist_diff = load_snapshot(PLAYLIST_DIFF_DIR, day)
    if playlist_diff:
        for item in playlist_diff.get("added") or []:
            add(item.get("id"), "playlist", True)

    for item in candidates.values():
        item["sources"] = sorted(item["sources"])
    return candidates


def job_meta(_api: str, day: str) -> dict:
    conn = meta_db.connect()
    try:
        seed = meta_db.import_seed(conn, day)
        candidates = collect_meta_candidates(day)
        needed = meta_db.needed_ids(conn, candidates, day)
        result = {
            "ok": True,
            "seed": seed,
            "candidates": len(candidates),
            "needed": len(needed),
            "upserted": 0,
            "missing": 0,
            "errors": 0,
            "db": str(META_DB.relative_to(ROOT)),
        }
        result["sources_tagged"] = meta_db.tag_sources(conn, candidates, day)
        conn.commit()
        if not needed:
            result.update(meta_db.stats(conn))
            return result

        fd, tmp_out = tempfile.mkstemp(prefix="song-meta-", suffix=".json")
        os.close(fd)
        try:
            proc = subprocess.run(
                [
                    "node",
                    str(META_SCRIPT),
                    "--out",
                    tmp_out,
                    "--batch",
                    "100",
                    "--sleep",
                    "300",
                ],
                input=json.dumps(needed),
                text=True,
                capture_output=True,
                timeout=1800,
                cwd=str(ROOT),
            )
            if proc.returncode != 0:
                raise RuntimeError(f"fetch_song_meta.js 失败：{proc.stderr[-800:]}")
            with open(tmp_out, encoding="utf-8") as f:
                payload = json.load(f)
        finally:
            try:
                os.unlink(tmp_out)
            except OSError:
                pass

        songs = payload.get("songs") or []
        result["upserted"] = meta_db.upsert_song_details(
            conn, songs, day, candidates
        )
        result["missing"] = len(payload.get("missing") or [])
        result["errors"] = len(payload.get("errors") or [])
        meta_db.record_missing(conn, payload.get("missing") or [], day)
        meta_db.record_run(
            conn,
            datetime.datetime.now(TZ).isoformat(timespec="seconds"),
            len(needed),
            len(songs),
            result["missing"],
            result["errors"],
        )
        conn.commit()
        result.update(meta_db.stats(conn))
        return result
    finally:
        conn.close()


def collect_lyrics_candidates(day: str) -> dict:
    candidates = {}

    def add(song_id, name, artists, source):
        try:
            song_id = int(song_id)
        except (TypeError, ValueError):
            return
        item = candidates.setdefault(
            song_id, {"name": name or "", "artists": artists or [], "sources": set()}
        )
        if name and not item["name"]:
            item["name"] = name
        item["sources"].add(source)

    events_path = HISTORY_DIR / "events.jsonl"
    if events_path.exists():
        with events_path.open(encoding="utf-8") as f:
            for line in f:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if event.get("date") != day:
                    continue
                song = event.get("songData") or {}
                add(
                    event.get("songId"),
                    song.get("name"),
                    [a.get("name") for a in (song.get("ar") or [])],
                    "history",
                )

    recommend = latest_for_day(DAILY / "recommend-songs.jsonl", day)
    if recommend:
        for song in (recommend.get("payload") or {}).get("data", {}).get("dailySongs") or []:
            add(
                song.get("id"),
                song.get("name"),
                [a.get("name") for a in (song.get("ar") or [])],
                "daily-recommend",
            )

    radar = latest_for_day(DAILY / "radar.jsonl", day)
    if radar:
        for song in radar.get("songs") or []:
            add(
                song.get("id"),
                song.get("name"),
                [a.get("name") for a in (song.get("ar") or [])],
                "radar",
            )

    for item in candidates.values():
        item["sources"] = sorted(item["sources"])
    return candidates


def seen_lyrics_ids() -> set:
    seen = set()
    path = DAILY / "lyrics-credits.jsonl"
    if not path.exists():
        return seen
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            song_id = record.get("song_id")
            if song_id is not None:
                try:
                    seen.add(int(song_id))
                except (TypeError, ValueError):
                    pass
    return seen


# 歌词接口常把「没有歌词」包装成有正文的占位行，只有头部几行能区分出来。
PLACEHOLDER_MARKERS = (
    "暂无歌词",
    "无歌词",
    "歌词加载中",
    "纯音乐",
    "没有填词的纯音乐",
    "此歌曲为没有填词的纯音乐",
)


def lyrics_issue(lrc: str):
    """判断返回的歌词能不能当正文用，返回 (原因, 说明)；None 表示可用。"""
    text = (lrc or "").strip()
    if not text:
        return "empty", ""
    head = [line for line in text.splitlines() if line.strip()][:5]
    for marker in PLACEHOLDER_MARKERS:
        if any(marker in line for line in head):
            return "placeholder", marker
    if not re.search(r"\[\d{1,3}:\d{2}", text):
        return "no_timeline", ""
    return None


def load_lyrics_retry() -> dict:
    """读取歌词异常记录，返回 song_id -> 可重试日期。"""
    retry = {}
    if not LYRICS_MISSING.exists():
        return retry
    with LYRICS_MISSING.open(encoding="utf-8") as f:
        for line in f:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            try:
                song_id = int(record.get("song_id"))
            except (TypeError, ValueError):
                continue
            retry[song_id] = str(record.get("retry_after") or "")
    return retry


def drop_lyrics_missing(song_ids: set) -> None:
    """抓成功后把对应异常记录删掉，避免文件只增不减。"""
    if not song_ids or not LYRICS_MISSING.exists():
        return
    kept = []
    with LYRICS_MISSING.open(encoding="utf-8") as f:
        for line in f:
            try:
                song_id = int(json.loads(line).get("song_id"))
            except (json.JSONDecodeError, TypeError, ValueError):
                kept.append(line)
                continue
            if song_id not in song_ids:
                kept.append(line)
    write_text_atomic(LYRICS_MISSING, "".join(kept))


def strip_lrc_prefix(line: str) -> str:
    return re.sub(r"^\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\]\s*", "", line.strip())


def alias_roles(token: str):
    return ROLE_ALIASES.get(token) or ROLE_ALIASES.get(token.lower())


def split_compound(token: str, allow_short: bool = True):
    """没有分隔符的连写键（“作曲编曲”“词曲编调混绘PV”）按别名表做整词覆盖拆分。"""
    if len(token) < 3 or not has_cjk(token):
        return ()
    aliases = sorted(
        (
            a
            for a in ROLE_ALIASES
            if len(a) >= 2 or (allow_short and a in SHORT_ALIASES)
        ),
        key=len,
        reverse=True,
    )
    rest, roles = token, []
    while rest:
        low = rest.lower()
        for alias in aliases:
            if low.startswith(alias.lower()):
                roles.extend(ROLE_ALIASES[alias])
                rest = rest[len(alias) :]
                break
        else:
            return ()
    return tuple(dict.fromkeys(roles))


def suffix_alias(token: str):
    """带装饰前缀的键（“高雅作曲”“实力演唱”“sv混音”）只取词尾的角色名。"""
    if len(token) < 3 or not has_cjk(token):
        return None
    for alias in sorted(
        (a for a in ROLE_ALIASES if len(a) >= 2 and has_cjk(a)), key=len, reverse=True
    ):
        if token.endswith(alias):
            return alias, ROLE_ALIASES[alias]
    return None


def has_cjk(text: str) -> bool:
    return bool(re.search(r"[\u3400-\u9fff]", text))


def scan_key_spans(line: str, allow_short: bool = True) -> list:
    """找出这一行里形如“键 : 值”的键位置。

    键取上一个冒号到当前冒号之间的片段，按空格与分隔符切词查别名表；
    命中至少一个角色才算署名键，返回首个命中词的起点用于切值。
    """
    spans = []
    prev_end = 0
    for match in COLON_RE.finditer(line):
        span_start = prev_end
        span = line[span_start : match.start()]
        prev_end = match.end()
        stripped = span.strip()
        if not stripped or len(stripped) > 60 or stripped.startswith("["):
            continue
        matched, unknown, first_off, cjk_matched = [], [], None, False
        for token_match in KEY_TOKEN_RE.finditer(span):
            token = token_match.group(0).strip(KEY_TRIM)
            if not token:
                continue
            display = token
            roles = alias_roles(token)
            if roles and token in SHORT_ALIASES and not allow_short:
                roles = None
            if not roles:
                roles = split_compound(token, allow_short)
            if not roles:
                suffixed = suffix_alias(token)
                if suffixed:
                    display, roles = suffixed
            if roles:
                if first_off is None:
                    first_off = token_match.start()
                cjk_matched = cjk_matched or has_cjk(token)
                matched.append((display, roles))
            elif (
                first_off is not None  # 首个命中词之前是上一段的值，不是键
                and len(token) >= 2
                and len(token) <= 12
                and token.lower() not in KEY_NOISE
                and not re.fullmatch(r"[\d.\-—]+", token)
            ):
                unknown.append(token)
        if not matched:
            continue
        # 双语并列键（“编曲 Arrangement”“出品 Produced by”）里英文只是译名，别重复算角色。
        if cjk_matched:
            matched = [(t, r) for t, r in matched if has_cjk(t)]
        spans.append(
            {
                "start": span_start + first_off,
                "end": match.end(),
                "key": stripped,
                "matched": matched,
                "unknown": unknown,
            }
        )
    return spans


def lonely_header_key(line: str):
    """头部完全没命中别名表的署名行，取出它的键做审计。"""
    if line.lstrip().startswith("["):  # LRC 标签或同行多个时间戳
        return None
    match = COLON_RE.search(line)
    if not match:
        return None
    key = line[: match.start()].strip()
    if not key or len(key) > 8 or re.search(r"[\s/／、&＆+＋]", key):
        return None
    token = key.strip(KEY_TRIM)
    if len(token) < 2 or alias_roles(token):
        return None
    value = line[match.end() :].strip()
    if not value or len(value) > 40 or re.search(r"[，。！？；,…]", value):
        return None
    return token


def spaced_key_line(line: str):
    """处理「作 曲 某某」这类键字之间带空格的写法，返回 (键, 角色, 值) 或 None。

    逐字累积开头的汉字做前缀匹配，只有后面紧跟空格或冒号时才算分隔，
    避免把「曲终人散」这类歌词误判成单字缩写键。
    """
    text = line.strip()
    best = None
    compact = ""
    for idx, ch in enumerate(text):
        if re.fullmatch(r"[\u4e00-\u9fff]", ch):
            compact += ch
            if len(compact) >= 2:
                roles = alias_roles(compact)
                nxt = text[idx + 1] if idx + 1 < len(text) else ""
                if roles and nxt in (" ", "\t", ":", "："):
                    value = text[idx + 1 :].lstrip(" \t:：").strip()
                    if value and len(value) <= 40:
                        best = (compact, roles, value)
            continue
        if ch in (" ", "\t"):
            continue
        break
    return best


def collect_spans(line: str, spans: list, seen_roles: set, credits: list, unmatched: list) -> None:
    for i, span in enumerate(spans):
        end = spans[i + 1]["start"] if i + 1 < len(spans) else len(line)
        value = line[span["end"] : end].strip(" \t/／、,，;；&＆+＋』】」〉》")
        unmatched.extend(span["unknown"])
        if not value:
            continue
        names = [name.strip() for name in re.split(r"[/／、,，;；&＆+＋]", value) if name.strip()]
        for token, roles in span["matched"]:
            for role_key in roles:
                if role_key in seen_roles:
                    continue
                credits.append(
                    {
                        "role": token,
                        "role_key": role_key,
                        "key": span["key"],
                        "raw": value,
                        "names": names,
                    }
                )
                seen_roles.add(role_key)


def parse_credits(lrc: str):
    """解析 LRC 里的协作者行。

    部分歌曲的完整署名会放在间奏字幕里（例如 02:02–02:16），
    因此不能只扫开头。这里全文扫描，同一角色按出现顺序保留第一次，
    即头部优先、间奏只补充头部缺失的角色。

    返回 (头部署名行, 结构化署名, 未识别键)。头部署名行会保留没解析出来的写法，
    配合未识别键就能看出词表缺了什么。
    """
    header = []
    credits = []
    unmatched = []
    seen_roles = set()

    lines = lrc.splitlines()
    for raw_line in lines[:20]:
        line = strip_lrc_prefix(raw_line).strip()
        if not line:
            continue
        spans = scan_key_spans(line, allow_short=True)
        if spans:
            header.append(line)
            collect_spans(line, spans, seen_roles, credits, unmatched)
        else:
            spaced = spaced_key_line(line)
            if spaced:
                key, roles, value = spaced
                header.append(line)
                names = [
                    name.strip()
                    for name in re.split(r"[/／、,，;；&＆+＋]", value)
                    if name.strip()
                ]
                for role_key in roles:
                    if role_key in seen_roles:
                        continue
                    credits.append(
                        {
                            "role": key,
                            "role_key": role_key,
                            "key": key,
                            "raw": value,
                            "names": names,
                        }
                    )
                    seen_roles.add(role_key)
            else:
                lonely = lonely_header_key(line)
                if lonely:
                    header.append(line)
                    unmatched.append(lonely)
        if len(header) >= 15:
            break
    for raw_line in lines[20:]:
        line = strip_lrc_prefix(raw_line).strip()
        if not line:
            continue
        spans = scan_key_spans(line, allow_short=False)
        if spans:
            collect_spans(line, spans, seen_roles, credits, unmatched)
    return header, credits, sorted(set(unmatched))


def write_text_atomic(path: pathlib.Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def job_lyrics(_api: str, day: str) -> dict:
    candidates = collect_lyrics_candidates(day)
    seen = seen_lyrics_ids()
    retry = load_lyrics_retry()
    pending = [
        song_id
        for song_id in candidates
        if song_id not in seen and day >= retry.get(song_id, "")
    ]
    deferred = sum(
        1
        for song_id in candidates
        if song_id not in seen and song_id in retry and day < retry[song_id]
    )
    result = {
        "ok": True,
        "candidates": len(candidates),
        "pending": len(pending),
        "deferred": deferred,
        "fetched": 0,
        "with_credit": 0,
        "no_credit": 0,
        "no_lyric": 0,
        "placeholder": 0,
        "no_timeline": 0,
        "empty": 0,
        "errors": 0,
        "path": str((DAILY / "lyrics-credits.jsonl").relative_to(ROOT)),
        "missing_path": str(LYRICS_MISSING.relative_to(ROOT)),
    }
    if not pending:
        return result

    fd, tmp_out = tempfile.mkstemp(prefix="lyrics-", suffix=".json")
    os.close(fd)
    try:
        proc = subprocess.run(
            ["node", str(LYRICS_SCRIPT), "--out", tmp_out, "--sleep", "500"],
            input=json.dumps(pending),
            text=True,
            capture_output=True,
            timeout=1800,
            cwd=str(ROOT),
        )
        if proc.returncode != 0:
            raise RuntimeError(f"fetch_lyrics.js 失败：{proc.stderr[-800:]}")
        with open(tmp_out, encoding="utf-8") as f:
            results = json.load(f)
    finally:
        try:
            os.unlink(tmp_out)
        except OSError:
            pass

    credits_path = DAILY / "lyrics-credits.jsonl"
    resolved = set()
    for item in results:
        song_id = item.get("id")
        try:
            song_id = int(song_id)
        except (TypeError, ValueError):
            continue
        meta = candidates.get(song_id) or {"name": "", "artists": [], "sources": []}
        lrc = item.get("lrc") or ""
        reason = None
        detail = ""
        retry_days = 0
        if not item.get("ok"):
            reason = "error"
            detail = str(item.get("error") or "unknown")
            retry_days = LYRICS_RETRY_ERROR
        elif item.get("nolyric") or item.get("uncollected"):
            reason = "no_lyric"
            detail = "nolyric" if item.get("nolyric") else "uncollected"
            retry_days = LYRICS_RETRY_NO_LYRIC
        else:
            issue = lyrics_issue(lrc)
            if issue:
                reason, detail = issue
                retry_days = (
                    LYRICS_RETRY_EMPTY
                    if reason == "empty"
                    else LYRICS_RETRY_PLACEHOLDER
                )
        if reason:
            result[reason] += 1
            append_jsonl(
                LYRICS_MISSING,
                {
                    "song_id": song_id,
                    "name": meta["name"],
                    "artists": meta["artists"],
                    "sources": meta["sources"],
                    "date": day,
                    "reason": reason,
                    "detail": detail,
                    "lrc_chars": len(lrc),
                    "retry_after": shift_date(day, retry_days),
                },
            )
            continue
        write_text_atomic(LYRICS_CACHE / f"{song_id}.lrc", lrc)
        header, credits, unmatched = parse_credits(lrc)
        append_jsonl(
            credits_path,
            {
                "song_id": song_id,
                "name": meta["name"],
                "artists": meta["artists"],
                "sources": meta["sources"],
                "date": day,
                "fetched_at": datetime.datetime.now(TZ).isoformat(timespec="seconds"),
                "has_lyric": True,
                "has_credit": bool(credits),
                "lrc_chars": len(lrc),
                "credits": credits,
                "unmatched_keys": unmatched,
                "raw_header": header,
            },
        )
        resolved.add(song_id)
        result["fetched"] += 1
        result["with_credit"] += 1 if credits else 0
        result["no_credit"] += 0 if credits else 1
    drop_lyrics_missing(resolved)
    return result


def android_lrc_text(raw: str) -> str:
    """手机缓存的 lrc 字段把 yrc 逐字行和普通 LRC 混在一起。

    逐字行形如 {"t":220,"c":[{"tx":"作曲: "},{"tx":"阿萨Aza"}]}，
    按 tx 顺序拼回“键: 值”；普通 [mm:ss] 行原样保留。
    """
    out = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped.startswith('{"t"'):
            out.append(line)
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError:
            continue
        text = "".join(seg.get("tx") or "" for seg in obj.get("c") or [])
        text = text.replace("\u3000", " ").strip()
        if text:
            out.append(text)
    return "\n".join(out)


def read_credits_jsonl() -> list:
    path = DAILY / "lyrics-credits.jsonl"
    if not path.exists():
        return []
    records = []
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def job_lyrics_reparse(_api: str, day: str) -> dict:
    """用本地 lrc 缓存重跑署名解析，修正历史记录里被丢掉的角色，不重新请求接口。"""
    path = DAILY / "lyrics-credits.jsonl"
    records = read_credits_jsonl()
    result = {
        "ok": True,
        "records": len(records),
        "changed": 0,
        "missing_cache": 0,
        "path": str(path.relative_to(ROOT)),
    }
    if not records:
        return result
    updated = []
    for record in records:
        try:
            song_id = int(record.get("song_id"))
        except (TypeError, ValueError):
            updated.append(record)
            continue
        cache = LYRICS_CACHE / f"{song_id}.lrc"
        if not cache.exists():
            result["missing_cache"] += 1
            updated.append(record)
            continue
        lrc = cache.read_text(encoding="utf-8", errors="replace")
        header, credits, unmatched = parse_credits(lrc)
        if credits != (record.get("credits") or []) or header != (record.get("raw_header") or []):
            result["changed"] += 1
        record.update(
            {
                "has_lyric": bool(lrc.strip()),
                "has_credit": bool(credits),
                "lrc_chars": len(lrc),
                "credits": credits,
                "unmatched_keys": unmatched,
                "raw_header": header,
            }
        )
        updated.append(record)
    tmp = path.with_suffix(".jsonl.tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for record in updated:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    os.replace(tmp, path)
    return result


CREDITS_SOURCE_PRIORITY = {"daily": 3, "android": 2, "pi": 1}


def iter_daily_credits():
    for record in read_credits_jsonl():
        try:
            song_id = int(record.get("song_id"))
        except (TypeError, ValueError):
            continue
        yield song_id, record.get("credits") or [], record.get("unmatched_keys") or []


def iter_android_credits():
    if not ANDROID_LYRICS_DIR.is_dir():
        return
    for path in sorted(ANDROID_LYRICS_DIR.iterdir()):
        if not path.is_file():
            continue
        try:
            song_id = int(path.name)
        except ValueError:
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except json.JSONDecodeError:
            continue
        text = android_lrc_text(payload.get("lrc") or "")
        if not text.strip():
            continue
        _header, credits, unmatched = parse_credits(text)
        if credits:
            yield song_id, credits, unmatched


def iter_pi_credits():
    if not PI_LYRICS_DIR.is_dir():
        return
    for path in sorted(PI_LYRICS_DIR.glob("*.lrc")):
        if path.name.endswith(".t.lrc"):
            continue
        try:
            song_id = int(path.stem)
        except ValueError:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if not text.strip():
            continue
        _header, credits, unmatched = parse_credits(text)
        if credits:
            yield song_id, credits, unmatched


def job_credits_ingest(_api: str, day: str) -> dict:
    """把三批歌词来源的署名合并进 meta.sqlite3 的 lyrics_credits 表。

    同一首歌多来源都有时取角色覆盖最多的那份，并列按 daily > android > pi。
    歌词正文不入库，仍留在 raw/lyrics-cache 与两处外来缓存目录。
    """
    loaders = (
        ("daily", iter_daily_credits),
        ("android", iter_android_credits),
        ("pi", iter_pi_credits),
    )
    best = {}
    counts = {"daily": 0, "android": 0, "pi": 0}
    unmatched_counter = {}
    for source, loader in loaders:
        for song_id, credits, unmatched in loader():
            counts[source] += 1
            for key in unmatched:
                unmatched_counter[key] = unmatched_counter.get(key, 0) + 1
            rank = CREDITS_SOURCE_PRIORITY[source]
            current = best.get(song_id)
            if current is None or (len(credits), rank) > (
                len(current[1]),
                CREDITS_SOURCE_PRIORITY[current[0]],
            ):
                best[song_id] = (source, credits)

    result = {
        "ok": True,
        "songs": len(best),
        "credits": 0,
        "by_source": counts,
        "backup": "",
        "unmatched_top": [],
    }
    if not best:
        return result
    conn = meta_db.connect()
    try:
        for song_id, (source, credits) in best.items():
            result["credits"] += meta_db.replace_lyrics_credits(conn, song_id, credits, source, day)
        conn.commit()
    finally:
        conn.close()
    result["unmatched_top"] = sorted(unmatched_counter.items(), key=lambda kv: -kv[1])[:20]
    return result


def shift_date(day: str, days: int) -> str:
    return (datetime.date.fromisoformat(day) + datetime.timedelta(days=days)).isoformat()


def collect_simi_candidates(day: str) -> dict:
    """当天活跃曲目：历史、日推、雷达，以及当天新增的喜欢/歌单曲目。

    不使用喜欢列表和 8219428260 的整份快照，避免首次运行时变相全库回填。
    """
    candidates = collect_lyrics_candidates(day)

    def add(song_id, source):
        try:
            song_id = int(song_id)
        except (TypeError, ValueError):
            return
        item = candidates.setdefault(
            song_id, {"name": "", "artists": [], "sources": set()}
        )
        if not isinstance(item["sources"], set):
            item["sources"] = set(item["sources"])
        item["sources"].add(source)

    likes_diff = load_snapshot(LIKES_DIFF_DIR, day)
    if likes_diff:
        for song_id in likes_diff.get("added") or []:
            add(song_id, "likes")
    playlist_diff = load_snapshot(PLAYLIST_DIFF_DIR, day)
    if playlist_diff:
        for item in playlist_diff.get("added") or []:
            add((item or {}).get("id"), "playlist")

    for item in candidates.values():
        item["sources"] = sorted(item["sources"])
    return candidates


def load_simi_state():
    """返回（已抓到的 song_id 集合，负缓存 song_id -> 可重试日期）。"""
    seen = set()
    if SIMI_PLAYLISTS.exists():
        with SIMI_PLAYLISTS.open(encoding="utf-8") as f:
            for line in f:
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                try:
                    seen.add(int(record.get("song_id")))
                except (TypeError, ValueError):
                    continue
    retry_after = {}
    if SIMI_MISSING.exists():
        with SIMI_MISSING.open(encoding="utf-8") as f:
            for line in f:
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                try:
                    retry_after[int(record.get("song_id"))] = record.get("retry_after") or ""
                except (TypeError, ValueError):
                    continue
    return seen, retry_after


def job_simi(_api: str, day: str) -> dict:
    candidates = collect_simi_candidates(day)
    seen, retry_after = load_simi_state()
    pending = [
        song_id
        for song_id in candidates
        if song_id not in seen and day >= retry_after.get(song_id, "")
    ]
    result = {
        "ok": True,
        "candidates": len(candidates),
        "pending": len(pending),
        "fetched": 0,
        "with_playlists": 0,
        "empty": 0,
        "errors": 0,
        "path": str(SIMI_PLAYLISTS.relative_to(ROOT)),
        "missing_path": str(SIMI_MISSING.relative_to(ROOT)),
    }
    if not pending:
        return result

    fd, tmp_out = tempfile.mkstemp(prefix="simi-", suffix=".json")
    os.close(fd)
    try:
        proc = subprocess.run(
            ["node", str(SIMI_SCRIPT), "--out", tmp_out, "--sleep", "400"],
            input=json.dumps(pending),
            text=True,
            capture_output=True,
            timeout=1800,
            cwd=str(ROOT),
        )
        if proc.returncode != 0:
            raise RuntimeError(f"fetch_simi_playlists.js 失败：{proc.stderr[-800:]}")
        with open(tmp_out, encoding="utf-8") as f:
            payload = json.load(f)
    finally:
        try:
            os.unlink(tmp_out)
        except OSError:
            pass

    now = datetime.datetime.now(TZ).isoformat(timespec="seconds")
    for item in payload.get("results") or []:
        try:
            song_id = int(item.get("song_id"))
        except (TypeError, ValueError):
            continue
        meta = candidates.get(song_id) or {"name": "", "artists": [], "sources": []}
        playlists = item.get("playlists") or []
        result["fetched"] += 1
        if playlists:
            append_jsonl(
                SIMI_PLAYLISTS,
                {
                    "song_id": song_id,
                    "name": meta["name"],
                    "artists": meta["artists"],
                    "sources": meta["sources"],
                    "date": day,
                    "fetched_at": now,
                    "code": item.get("code"),
                    "playlists": playlists,
                },
            )
            result["with_playlists"] += 1
        else:
            append_jsonl(
                SIMI_MISSING,
                {
                    "song_id": song_id,
                    "date": day,
                    "reason": "empty",
                    "retry_after": shift_date(day, SIMI_RETRY_EMPTY),
                },
            )
            result["empty"] += 1

    for item in payload.get("errors") or []:
        try:
            song_id = int(item.get("song_id"))
        except (TypeError, ValueError):
            continue
        append_jsonl(
            SIMI_MISSING,
            {
                "song_id": song_id,
                "date": day,
                "reason": "error",
                "error": str(item.get("error") or "")[:300],
                "retry_after": shift_date(day, SIMI_RETRY_ERROR),
            },
        )
        result["errors"] += 1
    return result


JOBS = {
    "history": job_history,
    "recommend-songs": job_recommend_songs,
    "radar": job_radar,
    "likes": job_likes,
    "playlist": job_playlist,
    "lyrics": job_lyrics,
    "lyrics-reparse": job_lyrics_reparse,
    "credits-ingest": job_credits_ingest,
    "meta": job_meta,
    "simi": job_simi,
}


def main() -> None:
    global ANDROID_LYRICS_DIR, PI_LYRICS_DIR
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default=API, help="本地 API 根地址")
    ap.add_argument(
        "--jobs",
        default="history,recommend-songs,radar,likes,playlist,lyrics,meta,simi",
        help="逗号分隔，可选 history / recommend-songs / radar / likes / playlist / lyrics / "
        "lyrics-reparse / credits-ingest / meta / simi",
    )
    ap.add_argument("--date", default="", help="记录用日期，默认本机今天")
    ap.add_argument("--skip-login", action="store_true", help="跳过登录检查（调试用）")
    ap.add_argument(
        "--android-lyrics-dir",
        default=str(ANDROID_LYRICS_DIR),
        help="手机客户端歌词缓存目录（默认 android-lyric-cache/LrcCache）",
    )
    ap.add_argument(
        "--pi-lyrics-dir",
        default=str(PI_LYRICS_DIR),
        help="树莓派歌词缓存目录（默认 raw/pi-lyrics 镜像，缺失时退回 sshfs 挂载点）",
    )
    args = ap.parse_args()

    ANDROID_LYRICS_DIR = pathlib.Path(args.android_lyrics_dir)
    PI_LYRICS_DIR = pathlib.Path(args.pi_lyrics_dir)

    names = [x.strip() for x in args.jobs.split(",") if x.strip()]
    unknown = [x for x in names if x not in JOBS]
    if unknown:
        raise SystemExit(f"未知任务：{', '.join(unknown)}")

    day = args.date or datetime.datetime.now(TZ).date().isoformat()
    manifest_path = DAILY / "manifests" / f"{day}.json"

    manifest = {
        "date": day,
        "run_at": datetime.datetime.now(TZ).isoformat(timespec="seconds"),
        "api": args.api,
        "jobs": {},
        "ok": True,
        "errors": [],
    }

    # 歌词和元数据走 Node 模块，不依赖 3000 登录态；登录失败时只跳过需要登录的任务。
    api_jobs = {"history", "recommend-songs", "radar", "likes", "playlist"}
    login_error = None
    if any(name in api_jobs for name in names) and not args.skip_login:
        try:
            manifest["account"] = check_login(args.api)
            print(f"登录态：{manifest['account']['nickname']} (uid {manifest['account']['uid']})")
        except Exception as e:
            login_error = str(e)
            manifest["ok"] = False
            manifest["errors"].append(f"login: {e}")
            print(f"登录态不可用：{e}；将跳过需要登录的任务")

    for name in names:
        print(f"[{name}] 开始")
        if name in api_jobs and login_error:
            result = {"ok": False, "error": f"登录态不可用: {login_error}"}
            manifest["jobs"][name] = result
            manifest["ok"] = False
            print(f"[{name}] 跳过：登录态不可用")
            continue
        try:
            if name in (
                "recommend-songs",
                "radar",
                "likes",
                "playlist",
                "lyrics",
                "lyrics-reparse",
                "credits-ingest",
                "meta",
                "simi",
            ):
                result = JOBS[name](args.api, day)
            else:
                result = JOBS[name](args.api)
            manifest["jobs"][name] = result
            print(f"[{name}] ok: {json.dumps(result, ensure_ascii=False)}")
        except Exception as e:
            manifest["jobs"][name] = {"ok": False, "error": str(e)}
            manifest["ok"] = False
            manifest["errors"].append(f"{name}: {e}")
            print(f"[{name}] 失败：{e}")

    # 同一天多次运行（如只补跑单个任务）时合并 manifest，不覆盖其他任务结果。
    if manifest_path.exists():
        try:
            previous = json.loads(manifest_path.read_text(encoding="utf-8"))
            merged = dict(previous.get("jobs") or {})
            merged.update(manifest["jobs"])
            manifest["jobs"] = merged
            manifest["errors"] = [
                f"{name}: {job['error']}"
                for name, job in merged.items()
                if not job.get("ok") and job.get("error")
            ]
            manifest["ok"] = not manifest["errors"]
        except (json.JSONDecodeError, OSError):
            pass

    manifest["finished_at"] = datetime.datetime.now(TZ).isoformat(timespec="seconds")
    atomic_write_json(manifest_path, manifest)
    print(f"落盘：{manifest_path}")
    raise SystemExit(0 if manifest["ok"] else 1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
