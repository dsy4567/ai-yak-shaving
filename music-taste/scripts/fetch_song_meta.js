#!/usr/bin/env node
/**
 * 用 Node 版 NeteaseCloudMusicApi 模块批量取歌曲元数据，不经过 127.0.0.1:3000。
 *
 * 用法：
 *   echo '[347230, 347231]' | node fetch_song_meta.js --out /tmp/meta.json [--batch 100] [--sleep 300]
 *
 * 输出：
 *   { "requested": 2, "songs": [...], "missing": [..], "errors": [..] }
 */
const fs = require("fs");

const MODULE =
  process.env.NETEASE_API_MODULE ||
  "/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api";

let outPath = null;
let batchSize = 100;
let sleepMs = 300;
const argv = process.argv.slice(2);
for (let i = 0; i < argv.length; i += 1) {
  if (argv[i] === "--out") outPath = argv[++i];
  else if (argv[i] === "--batch") batchSize = Number(argv[++i]);
  else if (argv[i] === "--sleep") sleepMs = Number(argv[++i]);
}
if (!outPath) {
  process.stderr.write("missing --out\n");
  process.exit(2);
}

const { song_detail } = require(MODULE);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function fetchBatch(ids) {
  let lastError = "unknown";
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      const resp = await song_detail({ ids: ids.join(",") });
      const body = (resp && resp.body) || {};
      if (body.code === 200) return body.songs || [];
      lastError = `code ${body.code}`;
    } catch (err) {
      lastError = String(err && err.message ? err.message : err);
    }
    await sleep(1000);
  }
  throw new Error(lastError);
}

async function main() {
  const input = fs.readFileSync(0, "utf8").trim();
  const ids = input ? JSON.parse(input) : [];
  const songs = [];
  const missing = [];
  const errors = [];

  for (let start = 0; start < ids.length; start += batchSize) {
    const batch = ids.slice(start, start + batchSize);
    try {
      const got = await fetchBatch(batch);
      const gotIds = new Set(got.map((s) => Number(s.id)));
      songs.push(...got);
      for (const id of batch) if (!gotIds.has(Number(id))) missing.push(id);
    } catch (err) {
      errors.push({ ids: batch, error: String(err.message || err) });
    }
    process.stderr.write(
      `[${Math.min(start + batchSize, ids.length)}/${ids.length}] got ${songs.length}\n`
    );
    if (start + batchSize < ids.length) await sleep(sleepMs);
  }

  fs.writeFileSync(
    outPath,
    JSON.stringify({ requested: ids.length, songs, missing, errors }),
    "utf8"
  );
}

main().catch((err) => {
  process.stderr.write(`${err && err.stack ? err.stack : err}\n`);
  process.exit(1);
});
