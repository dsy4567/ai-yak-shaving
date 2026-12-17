#!/usr/bin/env node
/**
 * 用 Node 版 NeteaseCloudMusicApi 模块批量取「相似歌单」（song -> playlists），
 * 不经过 127.0.0.1:3000，也不需要登录态。
 *
 * 用法：
 *   echo '[415086297, 36894755]' | node fetch_simi_playlists.js --out /tmp/simi.json [--sleep 400]
 *
 * 输出：
 *   { "requested": 2,
 *     "results": [{ "song_id": 415086297, "ok": true, "code": 200,
 *                   "playlists": [{ "id": 8516495803, "name": "...", "trackCount": 238,
 *                                   "playCount": 108560, "tags": ["..."],
 *                                   "creator": { "userId": 1, "nickname": "..." } }] }],
 *     "errors": [{ "song_id": 1, "error": "..." }] }
 *
 * 说明：接口固定返回 3 个歌单，limit/offset 无效；同一首歌重复请求结果一致。
 */
const fs = require("fs");

const MODULE =
  process.env.NETEASE_API_MODULE ||
  "/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api";

let outPath = null;
let sleepMs = 400;
const argv = process.argv.slice(2);
for (let i = 0; i < argv.length; i += 1) {
  if (argv[i] === "--out") outPath = argv[++i];
  else if (argv[i] === "--sleep") sleepMs = Number(argv[++i]);
}
if (!outPath) {
  process.stderr.write("missing --out\n");
  process.exit(2);
}

const { simi_playlist } = require(MODULE);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function trimPlaylist(p) {
  return {
    id: p.id,
    name: p.name || "",
    trackCount: p.trackCount ?? null,
    playCount: p.playCount ?? p.playcount ?? null,
    tags: Array.isArray(p.tags) ? p.tags.slice(0, 5) : [],
    creator: p.creator
      ? { userId: p.creator.userId ?? null, nickname: p.creator.nickname || "" }
      : null,
  };
}

async function fetchOne(songId) {
  let lastError = "unknown";
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      const resp = await simi_playlist({ id: songId });
      const body = (resp && resp.body) || {};
      if (body.code === 200) {
        const list = body.playlists || (body.result && body.result.playlists) || [];
        return { ok: true, code: 200, playlists: list.map(trimPlaylist) };
      }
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
  const results = [];
  const errors = [];

  for (let i = 0; i < ids.length; i += 1) {
    const songId = Number(ids[i]);
    try {
      const got = await fetchOne(songId);
      results.push({ song_id: songId, ...got });
    } catch (err) {
      errors.push({ song_id: songId, error: String(err.message || err) });
    }
    process.stderr.write(`[${i + 1}/${ids.length}] ${songId}\n`);
    if (i + 1 < ids.length) await sleep(sleepMs);
  }

  fs.writeFileSync(
    outPath,
    JSON.stringify({ requested: ids.length, results, errors }),
    "utf8"
  );
}

main().catch((err) => {
  process.stderr.write(`${err && err.stack ? err.stack : err}\n`);
  process.exit(1);
});
