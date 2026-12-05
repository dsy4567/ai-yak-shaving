#!/usr/bin/env node
// 批量抓取全部歌曲的副标题（alia）。
// 用法：node scripts/fetch_subtitles.mjs
// 输出：rpi-logs/song_subtitle.json  { song_id: [副标题...] }
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { createRequire } from "module";
const require = createRequire("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api/package.json");
const { song_detail } = require("@neteasecloudmusicapienhanced/api");

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const OUT = path.join(ROOT, "rpi-logs", "song_subtitle.json");

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function main() {
  const songs = fs
    .readFileSync(path.join(ROOT, "rpi-logs", "songs.jsonl"), "utf-8")
    .split("\n")
    .filter(Boolean)
    .map((l) => JSON.parse(l));
  const ids = songs.map((s) => s.song_id);
  const out = {};
  const BATCH = 100;
  for (let i = 0; i < ids.length; i += BATCH) {
    const batch = ids.slice(i, i + BATCH);
    let got = null;
    for (let attempt = 0; attempt < 3 && !got; attempt++) {
      try {
        const r = await song_detail({ ids: batch.join(",") });
        got = r.body.songs || [];
      } catch (e) {
        console.error(`batch ${i} attempt ${attempt}: ${e.message}`);
        await sleep(2000);
      }
    }
    if (got) {
      for (const s of got) {
        const alia = (s.alia || []).filter(Boolean);
        if (alia.length) out[s.id] = alia;
      }
    }
    process.stdout.write(`\r${Math.min(i + BATCH, ids.length)}/${ids.length}  有副标题 ${Object.keys(out).length}`);
    await sleep(400);
  }
  fs.writeFileSync(OUT, JSON.stringify(out, null, 1));
  console.log(`\n完成：${ids.length} 首里 ${Object.keys(out).length} 首有副标题 → ${OUT}`);
}
main();
