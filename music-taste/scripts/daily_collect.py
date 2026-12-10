#!/usr/bin/env python3
"""每日采集：播放历史增量、当日日推、私人雷达歌单。

依赖本机已登录的 NeteaseCloudMusicApi（默认 127.0.0.1:3000），
以及已应用 realtime_song_play_record_history_list.js 补丁。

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
LYRICS_SCRIPT = HERE / "fetch_lyrics.js"
LIKES_DIR = DAILY / "likes"
LIKES_DIFF_DIR = DAILY / "likes-diff"
PLAYLIST_ID = "8219428260"
PLAYLIST_DIR = DAILY / f"playlist-{PLAYLIST_ID}"
PLAYLIST_DIFF_DIR = DAILY / f"playlist-{PLAYLIST_ID}-diff"
META_DB = RAW / "meta.sqlite3"
META_SCRIPT = HERE / "fetch_song_meta.js"
TZ = datetime.timezone(datetime.timedelta(hours=8))

ROLE_RE = re.compile(
    r"(作词|作曲|编曲|调音|调校|曲绘|混音|母带|制作人|和声|演唱|原唱|"
    r"PV|吉他|贝斯|鼓|弦乐|录音|策划|监制|出品|"
    r"Lyrics|Composer|Arranger|Producer|Mixing|Mastering|Vocal|"
    r"Tuning|Illustration|Guitar|Bass|Drums|Strings|Recording)\s*[:：]\s*"
)
ROLE_MAP = {
    "作词": "lyricist",
    "作曲": "composer",
    "编曲": "arranger",
    "调音": "tuner",
    "调校": "tuner",
    "曲绘": "illustrator",
    "混音": "mixing",
    "母带": "mastering",
    "制作人": "producer",
    "和声": "harmony",
    "演唱": "vocal",
    "原唱": "vocal",
    "PV": "pv",
    "吉他": "guitar",
    "贝斯": "bass",
    "鼓": "drums",
    "弦乐": "strings",
    "录音": "recording",
    "策划": "planner",
    "监制": "supervisor",
    "出品": "publisher",
    "Lyrics": "lyricist",
    "Composer": "composer",
    "Arranger": "arranger",
    "Producer": "producer",
    "Mixing": "mixing",
    "Mastering": "mastering",
    "Vocal": "vocal",
    "Tuning": "tuner",
    "Illustration": "illustrator",
    "Guitar": "guitar",
    "Bass": "bass",
    "Drums": "drums",
    "Strings": "strings",
    "Recording": "recording",
}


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


def strip_lrc_prefix(line: str) -> str:
    return re.sub(r"^\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\]\s*", "", line.strip())


def parse_credits(lrc: str):
    """解析 LRC 里的协作者行。

    部分歌曲的完整署名会放在间奏字幕里（例如 02:02–02:16），
    因此不能只扫开头。这里全文扫描，同一角色按出现顺序保留第一次，
    即头部优先、间奏只补充头部缺失的角色。
    """
    header = []
    credits = []
    seen_roles = set()

    def collect(line: str) -> bool:
        matches = list(ROLE_RE.finditer(line))
        if not matches:
            return False
        for i, match in enumerate(matches):
            role = match.group(1)
            role_key = ROLE_MAP.get(role, role)
            if role_key in seen_roles:
                continue
            start = match.end()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(line)
            value = line[start:end].strip(" /／、,，;；")
            if not value:
                continue
            names = [
                name.strip()
                for name in re.split(r"[/／、,，;；]", value)
                if name.strip()
            ]
            credits.append(
                {
                    "role": role,
                    "role_key": role_key,
                    "raw": value,
                    "names": names,
                }
            )
            seen_roles.add(role_key)
        return True

    lines = lrc.splitlines()
    for raw_line in lines[:20]:
        line = strip_lrc_prefix(raw_line)
        if line and collect(line):
            header.append(line)
        if len(header) >= 15:
            break
    for raw_line in lines[20:]:
        line = strip_lrc_prefix(raw_line)
        if line:
            collect(line)
    return header, credits


def write_text_atomic(path: pathlib.Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def job_lyrics(_api: str, day: str) -> dict:
    candidates = collect_lyrics_candidates(day)
    seen = seen_lyrics_ids()
    pending = [song_id for song_id in candidates if song_id not in seen]
    result = {
        "ok": True,
        "candidates": len(candidates),
        "pending": len(pending),
        "fetched": 0,
        "with_credit": 0,
        "no_lyric": 0,
        "errors": 0,
        "path": str((DAILY / "lyrics-credits.jsonl").relative_to(ROOT)),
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
    for item in results:
        song_id = item.get("id")
        try:
            song_id = int(song_id)
        except (TypeError, ValueError):
            continue
        meta = candidates.get(song_id) or {"name": "", "artists": [], "sources": []}
        if not item.get("ok"):
            result["errors"] += 1
            continue
        lrc = item.get("lrc") or ""
        has_lyric = bool(lrc.strip())
        header, credits = parse_credits(lrc) if has_lyric else ([], [])
        if has_lyric:
            write_text_atomic(LYRICS_CACHE / f"{song_id}.lrc", lrc)
        append_jsonl(
            credits_path,
            {
                "song_id": song_id,
                "name": meta["name"],
                "artists": meta["artists"],
                "sources": meta["sources"],
                "date": day,
                "fetched_at": datetime.datetime.now(TZ).isoformat(timespec="seconds"),
                "has_lyric": has_lyric,
                "has_credit": bool(credits),
                "lrc_chars": len(lrc),
                "credits": credits,
                "raw_header": header,
            },
        )
        result["fetched"] += 1
        result["with_credit"] += 1 if credits else 0
        result["no_lyric"] += 0 if has_lyric else 1
    return result


JOBS = {
    "history": job_history,
    "recommend-songs": job_recommend_songs,
    "radar": job_radar,
    "likes": job_likes,
    "playlist": job_playlist,
    "lyrics": job_lyrics,
    "meta": job_meta,
}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default=API, help="本地 API 根地址")
    ap.add_argument(
        "--jobs",
        default="history,recommend-songs,radar,likes,playlist,lyrics,meta",
        help="逗号分隔，可选 history / recommend-songs / radar / likes / playlist / lyrics / meta",
    )
    ap.add_argument("--date", default="", help="记录用日期，默认本机今天")
    ap.add_argument("--skip-login", action="store_true", help="跳过登录检查（调试用）")
    args = ap.parse_args()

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
                "meta",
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
