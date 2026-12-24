#!/usr/bin/env node
/**
 * 抓取「精选歌单复听」所需的两张歌单并落盘到 data/replay/。
 *
 * - 精选歌单（现役）：PID 8219428260
 * - 已移除歌单：PID 18726345188（rm from ...，用户手动维护的来源）
 *
 * 匿名调用本地安装的 @neteasecloudmusicapienhanced/api（进程内 require，
 * 不走 3000 端口 HTTP），只读公开歌单信息，不涉及登录态。
 *
 * 用法：node scripts/fetch_replay_playlists.js
 */
const fs = require("fs");
const path = require("path");
const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const OUT_DIR = path.resolve(__dirname, "..", "data", "replay");
const PLAYLISTS = [
  { key: "current", id: 8219428260, file: "playlist_current.json" },
  { key: "removed", id: 18726345188, file: "playlist_removed.json" },
];

function nowShanghai() {
  const d = new Date(Date.now() + 8 * 3600 * 1000);
  return d.toISOString().replace(/\.\d{3}Z$/, "+08:00");
}

function isoFromMs(ms) {
  if (!ms) return null;
  const d = new Date(ms + 8 * 3600 * 1000);
  return d.toISOString().replace(/\.\d{3}Z$/, "+08:00");
}

async function fetchOne(id) {
  const detail = await api.playlist_detail({ id });
  const pl = detail.body.playlist;
  let songs = [];
  let offset = 0;
  while (true) {
    const t = await api.playlist_track_all({ id, limit: 1000, offset });
    const page = t.body.songs || [];
    songs = songs.concat(page);
    if (page.length < 1000) break;
    offset += 1000;
  }
  return {
    fetched_at: nowShanghai(),
    playlist_id: id,
    name: pl.name,
    creator: pl.creator ? pl.creator.nickname : null,
    track_count: pl.trackCount,
    create_time: isoFromMs(pl.createTime),
    update_time: isoFromMs(pl.updateTime),
    songs: songs.map((s) => ({
      id: s.id,
      name: s.name,
      artists: (s.ar || []).map((a) => a.name).filter(Boolean),
      album: (s.al && s.al.name) || "",
      duration_ms: s.dt,
      fee: s.fee,
      pop: s.pop,
    })),
  };
}

(async () => {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  for (const p of PLAYLISTS) {
    const data = await fetchOne(p.id);
    const out = path.join(OUT_DIR, p.file);
    fs.writeFileSync(out, JSON.stringify(data, null, 2) + "\n", "utf-8");
    console.log(`${p.key}: ${data.name} ${data.songs.length} 首 -> ${out}`);
  }
})();
