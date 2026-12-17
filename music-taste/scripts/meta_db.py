"""本地歌曲元数据库（SQLite）。

- 一次性导入 rpi-logs/song_meta.json 与 album_meta.json 作为种子。
- 每日把新出现/需要刷新的 songId 通过 /song/detail 批量补进来。
- 当前状态存 songs/artists/albums/song_artists；每日 pop/fee 存 song_metrics。
"""
import datetime
import json
import pathlib
import sqlite3

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "raw"
DB_PATH = RAW / "meta.sqlite3"
SEED_SONG = ROOT / "rpi-logs" / "song_meta.json"
SEED_ALBUM = ROOT / "rpi-logs" / "album_meta.json"

SCHEMA = """
CREATE TABLE IF NOT EXISTS songs (
  id INTEGER PRIMARY KEY,
  name TEXT,
  album_id INTEGER,
  duration_ms INTEGER,
  pop INTEGER,
  fee INTEGER,
  mv INTEGER,
  publish_time INTEGER,
  alias_json TEXT,
  first_seen TEXT,
  last_seen TEXT,
  updated_at TEXT,
  raw_json TEXT
);
CREATE TABLE IF NOT EXISTS artists (
  id INTEGER PRIMARY KEY,
  name TEXT,
  first_seen TEXT,
  last_seen TEXT,
  raw_json TEXT
);
CREATE TABLE IF NOT EXISTS song_artists (
  song_id INTEGER,
  artist_id INTEGER,
  position INTEGER,
  PRIMARY KEY (song_id, artist_id, position)
);
CREATE TABLE IF NOT EXISTS albums (
  id INTEGER PRIMARY KEY,
  name TEXT,
  publish_time TEXT,
  company TEXT,
  raw_json TEXT
);
CREATE TABLE IF NOT EXISTS song_metrics (
  song_id INTEGER,
  date TEXT,
  pop INTEGER,
  fee INTEGER,
  PRIMARY KEY (song_id, date)
);
CREATE TABLE IF NOT EXISTS song_sources (
  song_id INTEGER,
  source TEXT,
  first_seen TEXT,
  last_seen TEXT,
  PRIMARY KEY (song_id, source)
);
CREATE TABLE IF NOT EXISTS ingest_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  run_at TEXT,
  source TEXT,
  requested INTEGER,
  returned INTEGER,
  missing INTEGER,
  errors INTEGER
);
CREATE TABLE IF NOT EXISTS meta_state (
  key TEXT PRIMARY KEY,
  value TEXT
);
CREATE TABLE IF NOT EXISTS meta_missing (
  song_id INTEGER PRIMARY KEY,
  last_tried TEXT,
  tries INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS lyrics_credits (
  song_id INTEGER NOT NULL,
  role_key TEXT NOT NULL,
  role TEXT,
  key_text TEXT,
  raw TEXT,
  names_json TEXT,
  source TEXT,
  updated_at TEXT,
  PRIMARY KEY (song_id, role_key)
);
CREATE INDEX IF NOT EXISTS idx_lyrics_credits_role_key ON lyrics_credits(role_key);
"""


def connect(path: pathlib.Path = DB_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    return conn


def _file_date(path: pathlib.Path) -> str:
    try:
        return datetime.date.fromtimestamp(path.stat().st_mtime).isoformat()
    except OSError:
        return datetime.date.today().isoformat()


def _upsert_artist(conn, artist_id, name, day):
    if not artist_id:
        return
    conn.execute(
        """
        INSERT INTO artists(id, name, first_seen, last_seen, raw_json)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
          name=COALESCE(excluded.name, artists.name),
          first_seen=COALESCE(artists.first_seen, excluded.first_seen),
          last_seen=excluded.last_seen
        """,
        (int(artist_id), name, day, day, None),
    )


def _upsert_album(conn, album_id, name, publish_time=None, company=None, raw=None):
    if not album_id:
        return
    conn.execute(
        """
        INSERT INTO albums(id, name, publish_time, company, raw_json)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
          name=COALESCE(excluded.name, albums.name),
          publish_time=COALESCE(albums.publish_time, excluded.publish_time),
          company=COALESCE(albums.company, excluded.company),
          raw_json=COALESCE(excluded.raw_json, albums.raw_json)
        """,
        (int(album_id), name, publish_time, company, raw),
    )


def import_seed(conn, day: str) -> dict:
    state = conn.execute(
        "SELECT value FROM meta_state WHERE key='seed_imported'"
    ).fetchone()
    if state:
        return {"imported": False, "songs": 0, "albums": 0}

    songs = {}
    albums = {}
    if SEED_SONG.exists():
        songs = json.loads(SEED_SONG.read_text(encoding="utf-8"))
    if SEED_ALBUM.exists():
        albums = json.loads(SEED_ALBUM.read_text(encoding="utf-8"))

    seed_day = _file_date(SEED_SONG) if SEED_SONG.exists() else day
    for song_id, song in songs.items():
        try:
            song_id = int(song_id)
        except (TypeError, ValueError):
            continue
        artist_ids = song.get("artist_ids") or []
        artists = song.get("artists") or []
        conn.execute(
            """
            INSERT INTO songs(id, name, album_id, duration_ms, pop, fee, mv,
                              publish_time, alias_json, first_seen, last_seen,
                              updated_at, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
              name=COALESCE(excluded.name, songs.name),
              album_id=COALESCE(excluded.album_id, songs.album_id),
              duration_ms=COALESCE(excluded.duration_ms, songs.duration_ms),
              pop=COALESCE(excluded.pop, songs.pop),
              fee=COALESCE(excluded.fee, songs.fee),
              mv=COALESCE(excluded.mv, songs.mv),
              raw_json=COALESCE(excluded.raw_json, songs.raw_json)
            """,
            (
                song_id,
                song.get("name"),
                song.get("album_id"),
                song.get("duration_ms"),
                song.get("pop"),
                song.get("fee"),
                song.get("mv"),
                None,
                None,
                seed_day,
                seed_day,
                seed_day,
                json.dumps(song, ensure_ascii=False),
            ),
        )
        for position, name in enumerate(artists):
            artist_id = artist_ids[position] if position < len(artist_ids) else None
            if artist_id:
                _upsert_artist(conn, artist_id, name, seed_day)
                conn.execute(
                    "INSERT OR IGNORE INTO song_artists(song_id, artist_id, position) VALUES (?, ?, ?)",
                    (song_id, int(artist_id), position),
                )
        _upsert_album(conn, song.get("album_id"), song.get("album"))

    for album_id, album in albums.items():
        try:
            album_id = int(album_id)
        except (TypeError, ValueError):
            continue
        _upsert_album(
            conn,
            album_id,
            None,
            album.get("publish"),
            album.get("company"),
            json.dumps(album, ensure_ascii=False),
        )

    conn.execute(
        "INSERT OR REPLACE INTO meta_state(key, value) VALUES ('seed_imported', ?)",
        (day,),
    )
    conn.commit()
    return {"imported": True, "songs": len(songs), "albums": len(albums), "seed_day": seed_day}


def get_states(conn, ids) -> dict:
    ids = [int(x) for x in ids]
    states = {}
    for start in range(0, len(ids), 500):
        chunk = ids[start : start + 500]
        placeholders = ",".join("?" for _ in chunk)
        for row in conn.execute(
            f"SELECT id, updated_at FROM songs WHERE id IN ({placeholders})", chunk
        ):
            states[row["id"]] = row["updated_at"]
    return states


def needed_ids(conn, candidates: dict, day: str, refresh_days: int = 30) -> list:
    states = get_states(conn, candidates.keys())
    cutoff = (
        datetime.date.fromisoformat(day) - datetime.timedelta(days=refresh_days)
    ).isoformat()
    missing_cutoff = (
        datetime.date.fromisoformat(day) - datetime.timedelta(days=7)
    ).isoformat()
    recent_missing = {
        row[0]
        for row in conn.execute(
            "SELECT song_id FROM meta_missing WHERE last_tried >= ?",
            (missing_cutoff,),
        )
    }
    needed = []
    for song_id, meta in candidates.items():
        if song_id in recent_missing:
            continue
        updated = states.get(song_id)
        if updated is None:
            needed.append(song_id)
        elif meta.get("active") and updated != day:
            needed.append(song_id)
        elif updated < cutoff:
            needed.append(song_id)
    return needed


def upsert_song_details(conn, songs, day: str, candidates: dict) -> int:
    count = 0
    for song in songs:
        try:
            song_id = int(song.get("id"))
        except (TypeError, ValueError):
            continue
        meta = candidates.get(song_id) or {}
        ar = song.get("ar") or []
        al = song.get("al") or {}
        alias = song.get("alia") or song.get("alias") or []
        publish = song.get("publishTime") or song.get("publish_time")
        conn.execute(
            """
            INSERT INTO songs(id, name, album_id, duration_ms, pop, fee, mv,
                              publish_time, alias_json, first_seen, last_seen,
                              updated_at, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
              name=excluded.name,
              album_id=excluded.album_id,
              duration_ms=excluded.duration_ms,
              pop=excluded.pop,
              fee=excluded.fee,
              mv=excluded.mv,
              publish_time=COALESCE(excluded.publish_time, songs.publish_time),
              alias_json=excluded.alias_json,
              first_seen=COALESCE(songs.first_seen, excluded.first_seen),
              last_seen=excluded.last_seen,
              updated_at=excluded.updated_at,
              raw_json=excluded.raw_json
            """,
            (
                song_id,
                song.get("name"),
                al.get("id"),
                song.get("dt") or song.get("duration"),
                song.get("pop"),
                song.get("fee"),
                song.get("mv"),
                publish,
                json.dumps(alias, ensure_ascii=False),
                day,
                day,
                day,
                json.dumps(song, ensure_ascii=False),
            ),
        )
        conn.execute("DELETE FROM song_artists WHERE song_id=?", (song_id,))
        for position, artist in enumerate(ar):
            artist_id = artist.get("id")
            _upsert_artist(conn, artist_id, artist.get("name"), day)
            if artist_id:
                conn.execute(
                    "INSERT OR REPLACE INTO song_artists(song_id, artist_id, position) VALUES (?, ?, ?)",
                    (song_id, int(artist_id), position),
                )
        _upsert_album(conn, al.get("id"), al.get("name"))
        conn.execute(
            """
            INSERT INTO song_metrics(song_id, date, pop, fee)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(song_id, date) DO UPDATE SET
              pop=excluded.pop, fee=excluded.fee
            """,
            (song_id, day, song.get("pop"), song.get("fee")),
        )
        for source in meta.get("sources") or []:
            conn.execute(
                """
                INSERT INTO song_sources(song_id, source, first_seen, last_seen)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(song_id, source) DO UPDATE SET last_seen=excluded.last_seen
                """,
                (song_id, source, day, day),
            )
        count += 1
    return count


def tag_sources(conn, candidates: dict, day: str) -> int:
    existing = {row[0] for row in conn.execute("SELECT id FROM songs")}
    count = 0
    for song_id, meta in candidates.items():
        if song_id not in existing:
            continue
        for source in meta.get("sources") or []:
            conn.execute(
                """
                INSERT INTO song_sources(song_id, source, first_seen, last_seen)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(song_id, source) DO UPDATE SET last_seen=excluded.last_seen
                """,
                (song_id, source, day, day),
            )
            count += 1
    return count


def record_missing(conn, ids, day: str):
    for song_id in ids or []:
        try:
            song_id = int(song_id)
        except (TypeError, ValueError):
            continue
        conn.execute(
            """
            INSERT INTO meta_missing(song_id, last_tried, tries)
            VALUES (?, ?, 1)
            ON CONFLICT(song_id) DO UPDATE SET
              last_tried=excluded.last_tried,
              tries=meta_missing.tries + 1
            """,
            (song_id, day),
        )


def record_run(conn, run_at, requested, returned, missing, errors):
    conn.execute(
        "INSERT INTO ingest_runs(run_at, source, requested, returned, missing, errors) VALUES (?, ?, ?, ?, ?, ?)",
        (run_at, "song/detail", requested, returned, missing, errors),
    )


def replace_lyrics_credits(conn, song_id: int, credits: list, source: str, day: str) -> int:
    """整首替换署名，避免旧解析结果残留；同一 role_key 只保留一条。"""
    conn.execute("DELETE FROM lyrics_credits WHERE song_id=?", (int(song_id),))
    count = 0
    for credit in credits or []:
        role_key = credit.get("role_key")
        if not role_key:
            continue
        conn.execute(
            """
            INSERT OR REPLACE INTO lyrics_credits
              (song_id, role_key, role, key_text, raw, names_json, source, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                int(song_id),
                role_key,
                credit.get("role"),
                credit.get("key"),
                credit.get("raw"),
                json.dumps(credit.get("names") or [], ensure_ascii=False),
                source,
                day,
            ),
        )
        count += 1
    return count


def backup(day: str) -> str:
    """整库备份到 raw/_backup/<day>/，已存在则复用；返回相对路径。"""
    if not DB_PATH.exists():
        return ""
    dst = RAW / "_backup" / day / DB_PATH.name
    if dst.exists():
        return str(dst.relative_to(ROOT))
    dst.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(DB_PATH)
    out = sqlite3.connect(dst)
    try:
        with out:
            src.backup(out)
    finally:
        src.close()
        out.close()
    return str(dst.relative_to(ROOT))


def stats(conn) -> dict:
    return {
        "songs": conn.execute("SELECT COUNT(*) FROM songs").fetchone()[0],
        "artists": conn.execute("SELECT COUNT(*) FROM artists").fetchone()[0],
        "albums": conn.execute("SELECT COUNT(*) FROM albums").fetchone()[0],
        "metrics": conn.execute("SELECT COUNT(*) FROM song_metrics").fetchone()[0],
        "credits": conn.execute("SELECT COUNT(*) FROM lyrics_credits").fetchone()[0],
        "missing_total": conn.execute("SELECT COUNT(*) FROM meta_missing").fetchone()[0],
    }
