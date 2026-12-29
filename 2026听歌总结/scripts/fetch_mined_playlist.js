#!/usr/bin/env node
/**
 * 抓取补关注试听歌单（12-07 歌单挖掘批次）→ data/novelty/mined_playlist_<pid>.json
 *
 * 匿名调用本地安装的 @neteasecloudmusicapienhanced/api（进程内 require，
 * 不走 3000 端口 HTTP，不涉及登录态），只读公开歌单。用户确认该歌单非私人。
 * 与 scripts/fetch_ip_playlists.js 同一调用模式。
 *
 * 用法：node scripts/fetch_mined_playlist.js [pid]   # 默认 18678282670
 */
const fs = require("fs");
const path = require("path");
const api = require("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api");

const PID = Number(process.argv[2] || 18678282670);
const OUT = path.resolve(__dirname, "..", "data", "novelty", `mined_playlist_${PID}.json`);
const PAGE = 1000;
const SLEEP = 700;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function nowShanghai() {
  const d = new Date(Date.now() + 8 * 3600 * 1000);
  return d.toISOString().replace(/\.\d{3}Z$/, "+08:00");
}

function slim(s) {
  return { id: s.id, name: s.name, dt: s.dt || null,
           artists: (s.ar || []).map((a) => ({ id: a.id, name: a.name })) };
}

async function withRetry(fn, label) {
  for (let i = 0; i < 3; i++) {
    try { return await fn(); } catch (e) {
      if (i === 2) throw e;
      console.log(`    重试 ${label}: ${e.message}`);
      await sleep(1500 * (i + 1));
    }
  }
}

async function main() {
  const detail = await withRetry(() => api.playlist_detail({ id: PID }), `detail ${PID}`);
  const pl = detail.body.playlist || {};
  let songs = [], offset = 0;
  while (true) {
    const t = await withRetry(() => api.playlist_track_all({ id: PID, limit: PAGE, offset }), `tracks@${offset}`);
    const page = t.body.songs || [];
    songs = songs.concat(page);
    if (page.length < PAGE) break;
    offset += PAGE;
    await sleep(SLEEP);
  }
  const rec = {
    playlist_id: PID, playlist_name: pl.name || "",
    creator: pl.creator ? pl.creator.nickname : "",
    track_count: songs.length, fetched_at: nowShanghai(),
    track_ids: songs.map((s) => s.id),
    songs: songs.map(slim),
  };
  fs.writeFileSync(OUT, JSON.stringify(rec, null, 0), "utf8");
  console.log(`${PID}  ${rec.playlist_name}  ${songs.length} 首  → ${path.relative(process.cwd(), OUT)}`);
}

main().then(() => console.log("done")).catch((e) => { console.error(e); process.exit(1); });
