// 指定歌单 → 与本地曲库求交集 → 标出「元数据未署名初音」的漏计曲目，供人工复核
// 用法: node miku_playlist_review.mjs <歌单id,歌单id,...>
import { createRequire } from "module";
const require = createRequire("/home/dsy/dsy4567.github.io/node_modules/@neteasecloudmusicapienhanced/api/package.json");
const api = require("@neteasecloudmusicapienhanced/api");
const fs = require("fs");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

const OUT = "/home/dsy/Projects/temp/music-taste/rpi-logs";
const IDS = (process.argv[2] || "").split(",").map((s) => s.trim()).filter(Boolean);
if (!IDS.length) { console.log("用法: node miku_playlist_review.mjs <歌单id,...>"); process.exit(1); }

// 与 ip_analysis.py 一致的声库名单
const VSINGERS = [
  "洛天依", "言和", "乐正绫", "乐正龙牙", "徵羽摩柯", "墨清弦",
  "心华", "星尘", "初音未来", "初音ミク", "鏡音", "镜音", "巡音",
  "巡音ルカ", "MEIKO", "KAITO", "flower", "歌爱雪", "歌愛ユイ",
  "重音Teto", "重音テト", "GUMI", "诗岸", "苍穹", "海伊", "赤羽", "牧心",
];
const MIKU = /初音|ミク|miku|hatsune/i;
const MIKU_STRICT = /初音未来|初音ミク/;

const meta = JSON.parse(fs.readFileSync(`${OUT}/song_meta.json`, "utf-8"));
const libPlays = {};
const nameOnly = [];
for (const l of fs.readFileSync(`${OUT}/songs.jsonl`, "utf-8").split("\n")) {
  if (!l.trim()) continue;
  const s = JSON.parse(l);
  if (s.song_id) libPlays[s.song_id] = { plays: s.plays, name: s.name, liked: s.liked };
  else nameOnly.push({ name: s.name, plays: s.plays, liked: s.liked });
}
const libIds = new Set([...Object.keys(meta).map(Number), ...Object.keys(libPlays).map(Number)]);
const norm = (s) => (s || "").toLowerCase().replace(/[\s\u3000()（）【】\[\]「」『』・·,，.。!！?？"'“”‘’\-—_]/g, "");

const evById = new Map();   // trackId -> {pls:Map(name->playCount), info}
const nameIndex = new Map();
const plSummary = [];
for (const pid of IDS) {
  try {
    const d = await api.playlist_detail({ id: Number(pid) });
    const pl = d.body?.playlist;
    if (!pl) { console.error(`[${pid}] 无歌单数据`); continue; }
    const ids = (pl.trackIds || []).map((t) => t.id);
    const tinfo = new Map((pl.tracks || []).map((t) => [t.id, t]));
    let hit = 0;
    for (const id of ids) {
      const t = tinfo.get(id);
      if (t) {
        const n = norm(t.name);
        if (!nameIndex.has(n)) nameIndex.set(n, new Set());
        nameIndex.get(n).add(id);
      }
      if (!libIds.has(id)) continue;
      hit++;
      if (!evById.has(id)) evById.set(id, { pls: new Map(), info: t || null });
      evById.get(id).pls.set(`${pl.name}`, pl.playCount || 0);
    }
    plSummary.push({ id: pl.id, name: pl.name, creator: pl.creator?.nickname, playCount: pl.playCount,
      trackCount: ids.length, tracksReturned: (pl.tracks || []).length, libHits: hit });
    console.error(`[${pl.id}] ${pl.name} — ${ids.length}曲 (返回${(pl.tracks || []).length}) 库内命中 ${hit}`);
  } catch (e) { console.error(`[${pid}] 失败: ${e.message}`); }
  await sleep(200);
}

// 库里没 meta 的命中曲目 → 补 song_detail
const needDetail = [...evById.keys()].filter((id) => !meta[String(id)]);
if (needDetail.length) {
  try {
    const r = await api.song_detail({ ids: needDetail.join(",") });
    for (const s of r.body?.songs || []) {
      if (evById.has(s.id)) evById.set(s.id, { ...evById.get(s.id), info: s });
    }
  } catch (e) { console.error(`song_detail 失败: ${e.message}`); }
}

const rows = [];
for (const [sid, ev] of evById) {
  const m = meta[String(sid)];
  const t = ev.info;
  const name = (m && m.name) || (t && t.name) || (libPlays[sid] && libPlays[sid].name) || "";
  const artists = m ? (m.artists || []).filter(Boolean).join(",")
    : (t ? (t.artists || []).map((a) => a.name).join(",") : "");
  const album = m ? m.album || "" : (t && t.album ? t.album.name : "");
  const anyVsinger = VSINGERS.some((v) => artists.includes(v));
  const countedArtist = MIKU_STRICT.test(artists);
  const countedTitle = !anyVsinger && MIKU_STRICT.test(name);
  rows.push({
    id: sid, name, artists, album, hasMeta: !!m,
    plays: (libPlays[sid] && libPlays[sid].plays) || 0,
    liked: !!(libPlays[sid] && libPlays[sid].liked),
    mikuInArtists: MIKU.test(artists), mikuInTitle: MIKU.test(name),
    latinMikuInArtists: /miku|hatsune/i.test(artists),
    counted: countedArtist || countedTitle,
    countedBy: countedArtist ? "artists" : countedTitle ? "title" : null,
    evidence: [...ev.pls.keys()], evidenceCount: ev.pls.size,
  });
}
rows.sort((a, b) => b.plays - a.plays);
const missed = rows.filter((r) => !r.counted);
const counted = rows.filter((r) => r.counted);
const sum = (a) => a.reduce((s, r) => s + r.plays, 0);

const nameOnlyHits = [];
for (const s of nameOnly) {
  const ids = nameIndex.get(norm(s.name));
  if (!ids) continue;
  nameOnlyHits.push({ name: s.name, plays: s.plays, ids: [...ids] });
}

console.log(`\n===== 歌单 =====`);
for (const p of plSummary) console.log(`[${p.id}] ${p.name} — ${p.trackCount}曲 播放${p.playCount} 库内命中 ${p.libHits}`);
console.log(`\n===== 交集汇总 =====`);
console.log(`库内命中 ${rows.length} 首 / ${sum(rows)} 次`);
console.log(`  已计入初音: ${counted.length} 首 / ${sum(counted)} 次（歌手栏 ${counted.filter((r) => r.countedBy === "artists").length}，标题兜底 ${counted.filter((r) => r.countedBy === "title").length}）`);
console.log(`  未计入（漏计候选）: ${missed.length} 首 / ${sum(missed)} 次`);

console.log(`\n===== 漏计候选（按播放降序，供复核）=====`);
for (const r of missed) {
  const flags = [r.mikuInArtists ? "歌手栏含初音字样" : "", r.mikuInTitle ? "标题含初音" : "", r.latinMikuInArtists ? "拉丁miku" : "", !r.hasMeta ? "无meta" : ""].filter(Boolean).join(",");
  console.log(`${String(r.plays).padStart(4)}次${r.liked ? "♥" : " "} [${r.id}] ${r.name} — ${r.artists} | ${r.album}${flags ? " | " + flags : ""} | 证据: ${r.evidence.join(" / ")}`);
}
console.log(`\n===== 已计入（对照）=====`);
for (const r of counted) {
  console.log(`${String(r.plays).padStart(4)}次${r.liked ? "♥" : " "} [${r.id}] ${r.name} — ${r.artists} | ${r.album} | 计入口径:${r.countedBy}`);
}
console.log(`\n===== 无 song_id 条目按曲名命中 =====`);
for (const h of nameOnlyHits.sort((a, b) => b.plays - a.plays)) console.log(`${String(h.plays).padStart(4)}次 ${h.name} → ${h.ids.join(",")}`);

fs.writeFileSync(`${OUT}/miku_playlist_review.json`, JSON.stringify({
  generated: new Date().toISOString(), playlists: plSummary,
  summary: { hits: rows.length, hitPlays: sum(rows), counted: counted.length, countedPlays: sum(counted), missed: missed.length, missedPlays: sum(missed) },
  missed, counted, nameOnlyHits,
}, null, 1));
console.log(`\n已写 ${OUT}/miku_playlist_review.json`);
