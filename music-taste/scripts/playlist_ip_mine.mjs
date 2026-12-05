// 通用 IP 歌单交集挖掘：搜某 IP 的歌单 → 拉详情 → 与本地曲库求交集
// 用法: node playlist_ip_mine.mjs <IP名> <关键词1,关键词2,...> [每关键词歌单数=10]
import { createRequire } from "module";
const require = createRequire("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api/package.json");
const api = require("@neteasecloudmusicapienhanced/api");
const fs = require("fs");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const OUT = "/home/dsy/Projects/temp/music-taste/rpi-logs";
const [ipName, kwArg, perKwArg] = process.argv.slice(2);
if (!ipName || !kwArg) {
  console.log("用法: node playlist_ip_mine.mjs <IP名> <关键词1,关键词2,...> [每关键词歌单数=10]");
  process.exit(1);
}
const KWS = kwArg.split(",").map((s) => s.trim()).filter(Boolean);
const PER_KW = Number(perKwArg || 10);

// 本地曲库
const meta = JSON.parse(fs.readFileSync(`${OUT}/song_meta.json`, "utf-8"));
const plays = {};
for (const l of fs.readFileSync(`${OUT}/songs.jsonl`, "utf-8").split("\n")) {
  if (!l.trim()) continue;
  const s = JSON.parse(l);
  plays[s.song_id] = s.plays;
}
const libIds = new Set(Object.keys(meta).map(Number));

// 搜歌单 → 拉详情 → 记录收录
const seenPl = new Set();
const evidence = new Map(); // trackId -> Set(歌单名)
for (const kw of KWS) {
  let pls = [];
  try {
    const ps = await api.search({ keywords: kw, type: 1000, limit: 20 });
    pls = ps.body?.result?.playlists || [];
  } catch (e) { console.error(`搜「${kw}」失败: ${e.message}`); continue; }
  console.error(`搜「${kw}」: ${pls.length} 个歌单`);
  for (const p of pls.slice(0, PER_KW)) {
    if (seenPl.has(p.id)) continue;
    seenPl.add(p.id);
    await sleep(300);
    try {
      const d = await api.playlist_detail({ id: p.id });
      const ids = (d.body?.playlist?.trackIds || []).map((t) => t.id);
      let hit = 0;
      for (const id of ids) {
        if (!libIds.has(id)) continue;
        hit++;
        if (!evidence.has(id)) evidence.set(id, new Set());
        evidence.get(id).add(`${p.name}(播放${p.playCount || "?"})`);
      }
      console.error(`  [${p.id}] ${p.name} — ${ids.length}曲, 库内命中 ${hit}`);
    } catch (e) { console.error(`  [${p.id}] 详情失败: ${e.message}`); }
  }
}

// 汇总：按专辑聚合
const alb = new Map();
for (const [sid, ev] of evidence) {
  const m = meta[String(sid)];
  if (!m) continue;
  const a = m.album || "（无专辑）";
  if (!alb.has(a)) alb.set(a, { plays: 0, songs: 0, artist: "", ev: new Map(), sample: [] });
  const b = alb.get(a);
  b.plays += plays[sid] || 0;
  b.songs += 1;
  if (!b.artist) b.artist = (m.artists || []).filter(Boolean).join(",") || "";
  if (b.sample.length < 3) b.sample.push(m.name);
  for (const name of ev) b.ev.set(name, (b.ev.get(name) || 0) + 1);
}
const rows = [...alb.entries()].map(([album, b]) => ({
  album, plays: b.plays, songs: b.songs, artist: b.artist,
  sample: b.sample.join(" / "),
  evidence: [...b.ev.entries()].sort((x, y) => y[1] - x[1]).slice(0, 3).map(([n, c]) => `${n}x${c}`),
})).sort((x, y) => y.plays - x.plays);

console.log(`\n===== 「${ipName}」歌单交集：${rows.length} 张专辑 / 总播放 ${rows.reduce((s, r) => s + r.plays, 0)} =====`);
for (const r of rows.slice(0, 40)) {
  console.log(`${String(r.plays).padStart(5)}次 ${String(r.songs).padStart(2)}首 [${r.album}] ${r.artist} — 代表: ${r.sample} | 证据: ${r.evidence.join(" / ")}`);
}

fs.writeFileSync(`${OUT}/playlist_labels_${ipName}.json`, JSON.stringify(
  Object.fromEntries(rows.map((r) => [r.album, { ip: ipName, plays: r.plays, songs: r.songs, evidence: r.evidence }])),
  null, 1));
console.log(`\n已写 ${OUT}/playlist_labels_${ipName}.json（共 ${rows.length} 张专辑，供 ip_analysis.py 合并）`);
