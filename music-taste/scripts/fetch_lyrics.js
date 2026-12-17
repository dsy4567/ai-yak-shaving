#!/usr/bin/env node
/**
 * 用 Node 版 NeteaseCloudMusicApi 模块直接取歌词，不经过 127.0.0.1:3000。
 *
 * 用法：
 *   echo '[2677169098, 1300439712]' | node fetch_lyrics.js --out /tmp/lyrics.json [--sleep 500]
 *
 * 输出文件为 JSON 数组：
 *   [{ "id": 2677169098, "ok": true, "code": 200, "lrc": "..." }]
 *   [{ "id": 1300439712, "ok": false, "error": "..." }]
 */
const fs = require("fs");

const MODULE =
  process.env.NETEASE_API_MODULE ||
  "/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api";

let outPath = null;
let sleepMs = 500;
const argv = process.argv.slice(2);
for (let i = 0; i < argv.length; i += 1) {
  if (argv[i] === "--out") outPath = argv[++i];
  else if (argv[i] === "--sleep") sleepMs = Number(argv[++i]);
}
if (!outPath) {
  process.stderr.write("missing --out\n");
  process.exit(2);
}

const { lyric } = require(MODULE);
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function fetchOne(id) {
  let lastError = "unknown";
  for (let attempt = 0; attempt < 2; attempt += 1) {
    try {
      const resp = await lyric({ id });
      const body = (resp && resp.body) || {};
      if (body.code === 200) {
        const lrc = (body.lrc && body.lrc.lyric) || "";
        return {
          id,
          ok: true,
          code: 200,
          lrc,
          nolyric: Boolean(body.nolyric),
          uncollected: Boolean(body.uncollected),
        };
      }
      lastError = `code ${body.code}`;
    } catch (err) {
      lastError = String(err && err.message ? err.message : err);
    }
    await sleep(1000);
  }
  return { id, ok: false, error: lastError };
}

async function main() {
  const input = fs.readFileSync(0, "utf8").trim();
  const ids = input ? JSON.parse(input) : [];
  const results = [];
  for (let i = 0; i < ids.length; i += 1) {
    const id = ids[i];
    const result = await fetchOne(id);
    results.push(result);
    process.stderr.write(`[${i + 1}/${ids.length}] ${id} ${result.ok ? "ok" : "fail"}\n`);
    if (i < ids.length - 1) await sleep(sleepMs);
  }
  fs.writeFileSync(outPath, JSON.stringify(results), "utf8");
}

main().catch((err) => {
  process.stderr.write(`${err && err.stack ? err.stack : err}\n`);
  process.exit(1);
});
