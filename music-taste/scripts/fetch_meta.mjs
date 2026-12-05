#!/usr/bin/env node
// Fetch song metadata (artist / album / popularity / duration) from the local
// @neteasecloudmusicapienhanced server, then album publish dates.
//
// Input : rpi-logs/songs.jsonl (song_id fields)
// Output: rpi-logs/song_meta.json, rpi-logs/album_meta.json
//
// Start the server first:
//   cd /home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api
//   PORT=3457 node app.js
import fs from "node:fs";

const BASE = process.env.NCM_BASE || "http://localhost:3457";
const ROOT = "/home/dsy/Projects/temp/music-taste/rpi-logs";
const IDS = fs
  .readFileSync(`${ROOT}/songs.jsonl`, "utf8")
  .trim()
  .split("\n")
  .map((l) => JSON.parse(l))
  .map((s) => s.song_id)
  .filter(Boolean);
const uniq = [...new Set(IDS)];
console.log(`songs with id: ${uniq.length}`);

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function getJSON(path, tries = 4) {
  for (let i = 0; i < tries; i++) {
    try {
      const r = await fetch(BASE + path);
      const j = await r.json();
      if (j.code === 200) return j;
      if (j.code === 429 || j.code === -460) {
        await sleep(1500 * (i + 1));
        continue;
      }
      return j;
    } catch (e) {
      await sleep(800 * (i + 1));
    }
  }
  return null;
}

function chunk(a, n) {
  const out = [];
  for (let i = 0; i < a.length; i += n) out.push(a.slice(i, i + n));
  return out;
}

const songs = {};
let done = 0;
for (const batch of chunk(uniq, 400)) {
  const j = await getJSON(`/song/detail?ids=${batch.join(",")}`);
  for (const s of j?.songs || []) {
    songs[s.id] = {
      id: s.id,
      name: s.name,
      artists: (s.ar || []).map((a) => a.name),
      artist_ids: (s.ar || []).map((a) => a.id),
      album_id: s.al?.id || null,
      album: s.al?.name || null,
      pop: s.pop ?? null,
      duration_ms: s.dt ?? null,
      fee: s.fee ?? null,
      mv: s.mv || 0,
    };
  }
  done += batch.length;
  process.stdout.write(`\rsong/detail ${done}/${uniq.length}`);
  await sleep(300);
}
console.log(`\nfetched ${Object.keys(songs).length} songs`);

const missing = uniq.filter((id) => !songs[id]);
if (missing.length) console.log(`missing: ${missing.length} (${missing.slice(0, 5).join(",")})`);

const albumIds = [...new Set(Object.values(songs).map((s) => s.album_id).filter(Boolean))];
console.log(`albums to resolve: ${albumIds.length}`);

const albums = {};
let n = 0;
// small worker pool
const queue = [...albumIds];
async function worker() {
  while (queue.length) {
    const id = queue.shift();
    const j = await getJSON(`/album?id=${id}`);
    if (j?.album) albums[id] = { id, publish: j.album.publishTime ?? null, company: j.album.company ?? null };
    n++;
    if (n % 100 === 0) process.stdout.write(`\ralbum ${n}/${albumIds.length}`);
  }
}
await Promise.all([worker(), worker(), worker()]);
console.log(`\nalbums resolved: ${Object.keys(albums).length}`);

fs.writeFileSync(`${ROOT}/song_meta.json`, JSON.stringify(songs), "utf8");
fs.writeFileSync(`${ROOT}/album_meta.json`, JSON.stringify(albums), "utf8");
console.log("written song_meta.json / album_meta.json");
