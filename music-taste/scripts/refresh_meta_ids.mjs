// 局部重抓网易云歌曲元数据并修补 song_meta.json（只针对指定 id，避免全量改动影响其他口径）
// 用法: node refresh_meta_ids.mjs <包含 id 列表的 json> [json 里取 id 的字段路径，默认自动识别]
import { createRequire } from "module";
const require = createRequire("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api/package.json");
const api = require("@neteasecloudmusicapienhanced/api");
const fs = require("fs");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const OUT = "/home/dsy/Projects/temp/music-taste/rpi-logs";
const IN = process.argv[2];
if (!IN) { console.log("用法: node refresh_meta_ids.mjs <json>"); process.exit(1); }
const src = JSON.parse(fs.readFileSync(IN, "utf-8"));
const idSet = new Set();
const walk = (o) => {
  if (Array.isArray(o)) return o.forEach(walk);
  if (o && typeof o === "object") {
    if (typeof o.id === "number" && (o.name !== undefined || o.artists !== undefined)) idSet.add(o.id);
    for (const v of Object.values(o)) walk(v);
  }
};
walk(src);
const ids = [...idSet];
console.error(`待重抓 ${ids.length} 首`);

const metaPath = `${OUT}/song_meta.json`;
const meta = JSON.parse(fs.readFileSync(metaPath, "utf-8"));
const diffs = [];
const chunk = (a, n) => { const o = []; for (let i = 0; i < a.length; i += n) o.push(a.slice(i, i + n)); return o; };
for (const batch of chunk(ids, 100)) {
  let songs = [];
  try {
    const r = await api.song_detail({ ids: batch.join(",") });
    songs = r.body?.songs || [];
  } catch (e) { console.error(`批次失败: ${e.message}`); }
  await sleep(300);
  for (const s of songs) {
    const fresh = {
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
    const old = meta[String(s.id)];
    if (!old) { diffs.push({ id: s.id, type: "new", fresh }); meta[String(s.id)] = fresh; continue; }
    const changed = {};
    for (const k of ["name", "artists", "album", "album_id", "pop", "duration_ms", "fee"]) {
      const a = JSON.stringify(old[k]), b = JSON.stringify(fresh[k]);
      if (a !== b) changed[k] = { from: old[k], to: fresh[k] };
    }
    if (Object.keys(changed).length) {
      diffs.push({ id: s.id, type: "changed", name: fresh.name, changed });
      meta[String(s.id)] = fresh;
    }
  }
  console.error(`已处理 ${Math.min(ids.length, diffs.length + 0)} / 差异累计 ${diffs.length}`);
}

fs.writeFileSync(metaPath, JSON.stringify(meta), "utf-8");
fs.writeFileSync(`${OUT}/meta_refresh_log.json`, JSON.stringify({
  refreshedAt: new Date().toISOString(), source: IN, count: ids.length, changed: diffs.length, diffs,
}, null, 1));
console.log(`\n重抓 ${ids.length} 首，元数据变化 ${diffs.length} 首`);
for (const d of diffs) {
  console.log(`[${d.id}] ${d.type === "new" ? "新增" : d.name}`);
  if (d.changed) for (const [k, v] of Object.entries(d.changed)) console.log(`    ${k}: ${JSON.stringify(v.from)} → ${JSON.stringify(v.to)}`);
}
console.log(`\n已写 ${OUT}/meta_refresh_log.json，并更新 song_meta.json`);
